"""Optional estimated water beds for the Cities: Skylines II terrain pair."""

from dataclasses import dataclass
from math import isfinite

import numpy as np
from rasterio.features import rasterize
from rasterio.transform import Affine

from .terrain import ElevationGrid
from .vectors import load_layers


PLAYABLE_EDGE_TRANSITION_METRES = 14


@dataclass(frozen=True)
class BedSettings:
    inland_depth: float = 3
    bay_depth: float = 5
    tidal_depth: float = 8

    def __post_init__(self):
        depths = (self.inland_depth, self.bay_depth, self.tidal_depth)
        if not all(isfinite(value) and 0 <= value <= 100 for value in depths):
            raise ValueError("Water depths must be between 0 and 100 metres")


def water_bed_zones(cache, frame, custom=None):
    if custom is None:
        vectors = cache / "vectors"
        names = {"water_polygons": "gis_osm_water_a_free_1", "tidal": "ST_TidalWater",
                 "protection": "gis_osm_roads_free_1"}
        sources = {key: vectors / f"{name}.shp" for key, name in names.items()}
        missing = [path for path in sources.values() if not path.with_suffix(".shp").is_file()]
        if missing:
            # The automatic zone path only understands the Cardiff sample cache;
            # any other location must attach its own sources.
            raise ValueError("Attach water polygons through Data Sources… to deepen water for this location.")
        layers = load_layers(sources, frame, ("water_bed", "protection"))
        if not layers.roads:
            raise ValueError("The mapped Cardiff Bay Barrage is required to deepen the Cardiff bed")
    else:
        layers = load_layers(custom.vectors(), frame, ("water_bed", "barriers"))
    categories = {"water": 1, "riverbank": 1, "reservoir": 1, "bay": 2, "tidal": 3}
    shapes = [(geom, categories.get(kind, 1)) for kind, geom in layers.water_polygons
              if (kind in categories or custom is not None) and geom.area > 0]
    shapes.sort(key=lambda entry: entry[1])
    if not shapes:
        raise ValueError("Add water polygons inside the playable area to deepen mapped water.")
    # Buffer the road and lock corridor that separates Bay water from the estuary.
    shapes.extend((geom if geom.area > 0 else geom.buffer(25), 0) for _, geom in layers.roads if geom.length > 0)
    grid = frame.grid("playable")
    return rasterize(shapes, out_shape=grid.shape, transform=Affine.from_gdal(*grid.transform), dtype="uint8")


def condition_bed(elevation: ElevationGrid, water_mask, settings: BedSettings | None, pixel_metres):
    if settings is None:
        return elevation
    if water_mask.shape != elevation.metres.shape or np.any(water_mask > 3) or np.any(water_mask < 0):
        raise ValueError("Invalid water bed mask")
    cuts = np.asarray([0.0, settings.inland_depth, settings.bay_depth, settings.tidal_depth], dtype="float32")
    depth = np.where(elevation.valid, cuts[water_mask], 0)
    # The cut is full at the water mask boundary. Fade only where the
    # conditioned playable raster meets the surrounding world raster.
    rows, cols = (np.arange(size, dtype="float32") for size in depth.shape)
    row_edge = np.minimum(rows, rows[-1] - rows)[:, np.newaxis]
    col_edge = np.minimum(cols, cols[-1] - cols)[np.newaxis, :]
    metres_from_edge = np.minimum(row_edge, col_edge) * pixel_metres
    depth *= np.minimum(1, metres_from_edge / PLAYABLE_EDGE_TRANSITION_METRES)
    return ElevationGrid(elevation.metres - depth, elevation.valid)
