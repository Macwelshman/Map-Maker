"""Shared versioned project files and the source checks used by the desktop."""

import json
from pathlib import Path

import rasterio
from rasterio.transform import Affine

from .frame import MapFrame
from .sources import MapSources


def load_project(path: Path) -> MapFrame:
    return MapFrame.from_project(json.loads(path.read_text(encoding="utf-8")))


def load_project_sources(path: Path) -> MapSources | None:
    data = json.loads(path.read_text(encoding="utf-8"))
    return MapSources.from_dict(data["sources"], path.parent) if "sources" in data else None


def save_project(frame: MapFrame, path: Path, sources: MapSources | None = None,
                 export: dict | None = None, advanced: dict | None = None,
                 name: str = "") -> None:
    data = frame.to_project()
    if name:
        data["name"] = name
    if sources is not None:
        data["sources"] = sources.serialise()
    if export:
        data["export"] = export
    if advanced:
        data["advanced"] = advanced
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def load_project_export(path: Path) -> dict:
    """The optional export settings (package name and destination) saved with a project."""
    data = json.loads(path.read_text(encoding="utf-8"))
    export = data.get("export") or {}
    return {"name": export.get("name", ""), "destination": export.get("destination", "")}


def load_project_advanced(path: Path) -> dict:
    """The optional export options saved with a project; older files return an empty dict."""
    return json.loads(path.read_text(encoding="utf-8")).get("advanced") or {}


def load_project_name(path: Path) -> str:
    """The project's own name, or an empty string for older files without one."""
    return json.loads(path.read_text(encoding="utf-8")).get("name", "")


def source_status(cache: Path, frame: MapFrame, cardiff_frame: MapFrame) -> dict:
    playable, world = (frame.grid(kind) for kind in ("playable", "world"))

    def matches(name, grid, exact=False):
        try:
            with rasterio.open(cache / name) as source:
                if source.crs != grid.crs:
                    return False
                if exact:
                    return source.shape == grid.shape and source.transform == Affine.from_gdal(*grid.transform)
                west, south, east, north = grid.bounds
                return source.bounds.left <= west and source.bounds.bottom <= south and source.bounds.right >= east and source.bounds.top >= north
        except (rasterio.errors.RasterioIOError, OSError):
            return False

    terrain = matches("welsh-dtm-window.tif", playable) and matches("coast-zones.tif", playable, exact=True)
    vectors = cache / "vectors"
    return {
        "terrain": terrain,
        "world": terrain and all(matches(f"world/{name}.tif", world, exact=True)
                                 for name in ("wales-14m", "terrain50-14m", "zones")),
        "roads": frame == cardiff_frame and (vectors / "gis_osm_roads_free_1.shp").is_file(),
        "water": frame == cardiff_frame and all((vectors / f"{name}.shp").is_file() for name in
                  ("gis_osm_waterways_free_1", "gis_osm_water_a_free_1", "ST_TidalWater")),
    }
