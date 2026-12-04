"""User-supplied map inputs, independent of the bundled Cardiff sample."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
import shapefile
from rasterio.warp import transform_bounds

from .terrain import ElevationGrid, warp_terrain
from .vectors import load_layers


@dataclass(frozen=True)
class MapSources:
    elevation: tuple[Path, ...] = ()
    roads: Path | None = None
    water_lines: Path | None = None
    water_polygons: Path | None = None
    tidal: Path | None = None
    barriers: Path | None = None
    attribution: str = ""
    survey_playable: Path | None = None
    survey_world: Path | None = None
    regional_attribution: str = ""
    regional_frame: tuple[str, float, float] | None = None

    def vectors(self):
        return {key: path for key in ("roads", "water_lines", "water_polygons", "tidal", "barriers")
                if (path := getattr(self, key)) is not None}

    def serialise(self):
        survey = {key: str(path) for key in ("survey_playable", "survey_world")
                  if (path := getattr(self, key)) is not None}
        return {"elevation": [str(path) for path in self.elevation],
                **{key: str(path) for key, path in self.vectors().items()}, **survey,
                "attribution": self.attribution, "regional_attribution": self.regional_attribution,
                "regional_frame": self.regional_frame}

    @classmethod
    def from_dict(cls, values, directory):
        paths = {key: (directory / values[key]).resolve()
                 for key in ("roads", "water_lines", "water_polygons", "tidal", "barriers", "survey_playable", "survey_world")
                 if values.get(key)}
        return cls(tuple((directory / name).resolve() for name in values.get("elevation", ())),
                   **paths, attribution=values.get("attribution", ""),
                   regional_attribution=values.get("regional_attribution", ""),
                   regional_frame=tuple(values["regional_frame"]) if values.get("regional_frame") else None)

    def readiness(self, frame, *, include_bed=False):
        footprints = []
        for path in self.elevation:
            try:
                with rasterio.open(path) as src:
                    if src.count == 1 and src.crs:
                        footprints.append(transform_bounds(src.crs, frame.crs, *src.bounds))
            except (OSError, ValueError, rasterio.errors.RasterioError):
                continue

        def bounds_may_cover(kind):
            if not footprints:
                return False
            west, south, east, north = frame.grid(kind).bounds
            # This is a coarse preflight for tiled inputs. Export validates every grid pixel.
            limits = np.asarray(footprints)
            tolerance = 0.05
            return bool(limits[:, 0].min() <= west + tolerance and limits[:, 1].min() <= south + tolerance
                        and limits[:, 2].max() >= east - tolerance and limits[:, 3].max() >= north - tolerance)

        def has_vector(key):
            path = getattr(self, key)
            if not path or not all(path.with_suffix(ext).is_file() for ext in (".shp", ".shx", ".dbf", ".prj")):
                return False
            try:
                with shapefile.Reader(path) as source:
                    crs = rasterio.crs.CRS.from_wkt(path.with_suffix(".prj").read_text())
                    if not source.numRecords:
                        return False
                    west, south, east, north = transform_bounds(crs, frame.crs, *source.bbox)
                w, s, e, n = frame.grid("playable").bounds
                if not (west < e and east > w and south < n and north > s):
                    return False
                layers = load_layers({key: path}, frame, ("roads",) if key == "roads" else ("water",))
                return bool(layers.roads or layers.water_polygons or layers.water_lines)
            except (OSError, ValueError, shapefile.ShapefileException, rasterio.errors.RasterioError):
                return False

        polygons = has_vector("water_polygons") or has_vector("tidal")
        ready = {"terrain": bounds_may_cover("playable"), "world": bounds_may_cover("world"),
                 "roads": has_vector("roads"), "water": polygons or has_vector("water_lines")}
        if include_bed:
            ready["water_bed"] = polygons
        return ready

    def terrain_for(self, grid, *, kind="playable", detail_report=None):
        result = warp_terrain(self.elevation, grid)
        survey_path = self.survey_playable if kind == "playable" else self.survey_world
        if survey_path is not None:
            survey = warp_terrain([survey_path], grid)
            result, statistics = merge_survey(result, survey)
            if detail_report is not None:
                detail_report.update(statistics)
        missing = result.valid.size - int(result.valid.sum())
        if missing:
            raise ValueError(f"Elevation coverage is incomplete ({missing:,} pixels). "
                             "Add data covering the full selected square, including its water areas.")
        return result

    def metadata(self):
        files = [*self.elevation, *self.vectors().values()]
        files.extend(path for path in (self.survey_playable, self.survey_world) if path)
        return {"files": [path.name for path in files], "attribution": self.attribution,
                "regional_attribution": self.regional_attribution}


def merge_survey(fallback, survey):
    overlap = survey.valid & fallback.valid
    metres = np.where(survey.valid, survey.metres, fallback.metres)
    report = {"detail_pixels": int(survey.valid.sum()), "fallback_pixels": int((~survey.valid & fallback.valid).sum()),
              "seam_blend_pixels": 2}
    if overlap.any():
        offsets = np.subtract(survey.metres[::8, ::8], fallback.metres[::8, ::8])[overlap[::8, ::8]]
        if offsets.size:
            report["median_detail_minus_fallback_metres"] = float(np.median(offsets))
        # Feather only the source-coverage seam. Deepening and water boundaries
        # are handled separately by the hydrology exporter.
        inside = survey.valid.copy()
        for survey_weight in (1/3, 2/3):
            interior = inside.copy()
            interior[1:, :] &= inside[:-1, :]
            interior[:-1, :] &= inside[1:, :]
            interior[:, 1:] &= inside[:, :-1]
            interior[:, :-1] &= inside[:, 1:]
            fringe = inside & ~interior & overlap
            metres[fringe] = (survey_weight * survey.metres[fringe] +
                              (1-survey_weight) * fallback.metres[fringe])
            inside = interior
    return ElevationGrid(metres, survey.valid | fallback.valid), report
