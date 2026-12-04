"""Estimate elevation coverage and describe the source grids before export."""

from math import sqrt

import numpy as np
import rasterio
from rasterio.warp import Resampling, calculate_default_transform

from .catalogue import elevation_sources
from .terrain import warp_terrain


SAMPLE_PIXELS = 512


def grid_spacings(paths, crs):
    spacings = []
    for path in paths:
        with rasterio.open(path) as src:
            transform = src.transform
            if src.crs != crs:
                transform, _, _ = calculate_default_transform(src.crs, crs, src.width, src.height, *src.bounds)
            spacings.append(sqrt(abs(transform.determinant)))
    if not spacings:
        return "grid spacing unknown"
    low, high = f"{min(spacings):.3g}", f"{max(spacings):.3g}"
    return f"{low} m grid" if low == high else f"{low}–{high} m grids"


def detail_source(path, grid):
    if path.name == "terrain-playable.tif":
        return f"Finer global tiles ({grid_spacings((path,), grid.crs)}; native detail varies)"
    key = path.stem.rsplit("-", 1)[0]
    key = {"wales": "wales-lidar", "usgs": "usgs-3dep"}.get(key, key)
    if provider := elevation_sources().get(key):
        resolution = provider["resolution"]
        if key == "wales-lidar" and path.stem.endswith("-world"):
            resolution += f" survey; {grid_spacings((path,), grid.crs)} overview"
        return f"{provider['name']} ({resolution})"
    return f"Detail elevation ({grid_spacings((path,), grid.crs)})"


def coverage_line(frame, kind, sources):
    grid = frame.grid(kind, SAMPLE_PIXELS)
    baseline = warp_terrain(sources.elevation, grid, resampling=Resampling.nearest).valid
    path = sources.survey_playable if kind == "playable" else sources.survey_world
    detail = (warp_terrain((path,), grid, resampling=Resampling.nearest).valid if path
              else np.zeros_like(baseline))
    if kind == "world":
        # Export overwrites this centre with the downsampled playable terrain.
        start, end = 3*SAMPLE_PIXELS//8, 5*SAMPLE_PIXELS//8
        outer = np.ones_like(baseline)
        outer[start:end, start:end] = False
        baseline, detail = baseline[outer], detail[outer]

    def percentage(mask):
        fraction = np.count_nonzero(mask) / mask.size
        if 0 < fraction < .001:
            return "<0.1%"
        if .999 <= fraction < 1:
            return ">99.9%"
        return f"{100 * fraction:.1f}".removesuffix(".0") + "%"

    descriptions = []
    if detail.any():
        descriptions.append(f"{percentage(detail)} {detail_source(path, grid)}")
    base_only = baseline & ~detail
    if base_only.any():
        spacing = grid_spacings(sources.elevation, grid.crs)
        label = (f"global fallback ({spacing}; native detail varies)" if "Mapzen Terrain Tiles" in sources.attribution
                 else f"base elevation ({spacing})")
        descriptions.append(f"{percentage(base_only)} {label}")
    missing = ~(baseline | detail)
    if missing.any():
        descriptions.append(f"{percentage(missing)} missing")
    return " · ".join(descriptions)


def terrain_quality(frame, sources, check_cancel=lambda: None):
    report = {}
    for kind in ("playable", "world"):
        check_cancel()
        try:
            report[kind] = coverage_line(frame, kind, sources)
        except (ValueError, OSError, rasterio.errors.RasterioError) as error:
            report[kind] = f"Could not check terrain ({error})."
    return report
