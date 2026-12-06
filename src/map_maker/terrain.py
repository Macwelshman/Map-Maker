"""Signed terrain samples, metre-based resampling and final PNG quantisation."""

from contextlib import ExitStack
from dataclasses import dataclass
from math import floor, isfinite
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import Affine
from rasterio.warp import Resampling, calculate_default_transform, reproject

from .frame import GridSpec


# Some terrain tile mosaics contain isolated corrupt pixels far below any real
# seafloor. The deepest ocean is about 10,911 m, so treat anything below this
# as encoder noise and clamp it rather than letting it stretch the encoding.
PLAUSIBLE_MINIMUM_METRES = -1000.0


@dataclass(frozen=True)
class ElevationGrid:
    metres: np.ndarray
    valid: np.ndarray


@dataclass(frozen=True)
class Encoding:
    min_metres: float
    span_metres: float

    def __post_init__(self):
        if not all(map(isfinite, (self.min_metres, self.span_metres))) or self.span_metres <= 0:
            raise ValueError("Expected a finite minimum and a positive finite span")


def cs2_encoding(*elevations: np.ndarray) -> Encoding:
    """Fit the source elevations into CS2's default 4096 m height scale."""
    low = min(float(values.min()) for values in elevations)
    high = max(float(values.max()) for values in elevations)
    if high - low > 4096:
        raise ValueError("Elevation range exceeds 4096 m. Turn off the game default height scale option.")
    rounded_minimum = 16 * floor(low / 16)
    return Encoding(rounded_minimum if high <= rounded_minimum + 4096 else low, 4096)


def cs2_import_settings(encoding: Encoding) -> dict:
    return {"height_scale": encoding.span_metres, "height_offset_metres": 0,
            "source_datum_elevation_in_game_metres": -encoding.min_metres}


def warp_terrain(sources, grid: GridSpec, *, use_overviews=False, resampling=None) -> ElevationGrid:
    """Interpolate coarser inputs and average finer inputs. Earlier sources take precedence."""
    destination_transform = Affine.from_gdal(*grid.transform)
    destination_pixel_area = abs(destination_transform.determinant)
    metres = np.full(grid.shape, np.nan, dtype="float32")
    for path in sources:
        with ExitStack() as stack:
            src = stack.enter_context(rasterio.open(path))
            if src.count != 1 or src.crs is None:
                raise ValueError("Expected one georeferenced elevation band")
            if src.units[0] and src.units[0].casefold() not in ("m", "metre", "meter", "metres", "meters"):
                raise ValueError(f"Elevation units must be metres: {src.name}")
            source_transform = src.transform
            if src.crs != grid.crs:
                source_transform, _, _ = calculate_default_transform(
                    src.crs, grid.crs, src.width, src.height, *src.bounds
                )
            source_pixel_area = abs(source_transform.determinant)
            method = resampling if resampling is not None else (
                Resampling.bilinear if source_pixel_area > destination_pixel_area else Resampling.average)
            if use_overviews:
                ratio = (destination_pixel_area / source_pixel_area) ** .5
                usable = [level for level, factor in enumerate(src.overviews(1)) if factor <= ratio]
                if usable:
                    src = stack.enter_context(rasterio.open(path, overview_level=usable[-1]))
            layer = np.full_like(metres, np.nan)
            reproject(rasterio.band(src, 1), layer, dst_transform=destination_transform,
                      dst_crs=grid.crs, dst_nodata=np.nan, resampling=method)
            if src.scales[0] != 1 or src.offsets[0] != 0:
                layer *= src.scales[0]
                layer += src.offsets[0]
            np.copyto(metres, layer, where=~np.isfinite(metres))
    # Terrarium tile mosaics occasionally carry a handful of garbage pixels
    # below any real seafloor; clamping keeps them from stretching the shared
    # height encoding until the genuine relief is a fraction of the range.
    noise = metres < PLAUSIBLE_MINIMUM_METRES
    np.copyto(metres, PLAUSIBLE_MINIMUM_METRES, where=noise)
    return ElevationGrid(metres, np.isfinite(metres))


def fill_tidal_gaps(source, zones, baseline_metres):
    if zones.shape != source.metres.shape or not np.isin(zones, (0, 1, 2)).all():
        raise ValueError("Invalid tidal coverage mask")
    if np.any(~source.valid & (zones == 0)):
        raise ValueError("Missing elevation on land requires a compatible fallback")
    metres = np.where(source.valid, source.metres, baseline_metres)
    return ElevationGrid(metres, np.isfinite(metres))


def quantise_heightmap(elevation: ElevationGrid, encoding: Encoding) -> np.ndarray:
    metres = elevation.metres
    if not elevation.valid.all() or not np.isfinite(metres).all():
        raise ValueError("Elevation contains missing samples")
    if metres.min() < encoding.min_metres or metres.max() > encoding.min_metres + encoding.span_metres:
        raise ValueError("Elevation outside encoding range")
    codes = np.rint((metres.astype("float64") - encoding.min_metres) * (65535 / encoding.span_metres))
    return codes.astype("uint16")


def encode_heightmap(elevation, encoding: Encoding, destination: Path) -> Path:
    Image.fromarray(quantise_heightmap(elevation, encoding)).save(destination, format="PNG")
    return destination
