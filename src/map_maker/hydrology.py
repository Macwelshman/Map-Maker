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
    tidal_depth: float = 8

    def __post_init__(self):
        depths = (self.inland_depth, self.tidal_depth)
        if not all(isfinite(value) and 0 <= value <= 100 for value in depths):
            raise ValueError("Water depths must be between 0 and 100 metres")


def water_bed_zones(frame, custom, kind="playable"):
    if custom is None:
        raise ValueError("Attach water polygons to deepen water for this location.")
    layers = load_layers(custom.vectors(), frame, ("water_bed", "barriers"), kind)
    categories = {"water": 1, "riverbank": 1, "reservoir": 1, "tidal": 3}
    shapes = [(geom, categories.get(zone, 1)) for zone, geom in layers.water_polygons if geom.area > 0]
    shapes.sort(key=lambda entry: entry[1])
    if not shapes:
        raise ValueError(f"Add water polygons inside the {kind} area to deepen mapped water.")
    # Buffer protected barriers so the cut never crosses them.
    shapes.extend((geom if geom.area > 0 else geom.buffer(25), 0) for _, geom in layers.roads if geom.length > 0)
    grid = frame.grid(kind)
    return rasterize(shapes, out_shape=grid.shape, transform=Affine.from_gdal(*grid.transform), dtype="uint8")


def condition_bed(elevation: ElevationGrid, water_mask, settings: BedSettings | None, pixel_metres):
    if settings is None:
        return elevation
    if water_mask.shape != elevation.metres.shape or np.any(water_mask > 3) or np.any(water_mask < 0):
        raise ValueError("Invalid water bed mask")
    cuts = np.asarray([0.0, settings.inland_depth, settings.inland_depth, settings.tidal_depth], dtype="float32")
    depth = np.where(elevation.valid, cuts[water_mask], 0)
    # The cut is full at the water mask boundary. Fade only where the
    # conditioned playable raster meets the surrounding world raster.
    rows, cols = (np.arange(size, dtype="float32") for size in depth.shape)
    row_edge = np.minimum(rows, rows[-1] - rows)[:, np.newaxis]
    col_edge = np.minimum(cols, cols[-1] - cols)[np.newaxis, :]
    metres_from_edge = np.minimum(row_edge, col_edge) * pixel_metres
    depth *= np.minimum(1, metres_from_edge / PLAYABLE_EDGE_TRANSITION_METRES)
    return ElevationGrid(elevation.metres - depth, elevation.valid)


def protected_shapes(frame, custom, kind="world"):
    """Raster of protected barriers and roads, buffered so cuts never cross them."""
    layers = load_layers(custom.vectors(), frame, ("barriers",), kind)
    grid = frame.grid(kind)
    shapes = [(geom if geom.area > 0 else geom.buffer(25), 1) for _, geom in layers.roads if geom.length > 0]
    if not shapes:
        return None
    return rasterize(shapes, out_shape=grid.shape, transform=Affine.from_gdal(*grid.transform), dtype="uint8")


def _components_touching(water: np.ndarray, seed: np.ndarray) -> np.ndarray:
    """Boolean mask of water pixels in 4-connected components that contain seed pixels.

    Run-length union-find keeps this cheap on 4096x4096 grids without scipy.
    """
    height, width = water.shape
    parent: list = []

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    runs = []  # (row, start, stop, run id)
    active = []  # previous row's (start, stop, run id)
    seeded = set()
    for row in range(height):
        line = water[row]
        if not line.any():
            active = []
            continue
        steps = np.diff(line.astype(np.int8))
        starts = np.flatnonzero(steps == 1) + 1
        stops = np.flatnonzero(steps == -1) + 1
        if line[0]:
            starts = np.r_[0, starts]
        if line[-1]:
            stops = np.r_[stops, width]
        current = []
        j = 0
        for start, stop in zip(starts, stops):
            start, stop = int(start), int(stop)
            rid = len(parent)
            parent.append(rid)
            while j < len(active) and active[j][1] <= start:
                j += 1
            k = j
            while k < len(active) and active[k][0] < stop:
                union(rid, active[k][2])
                k += 1
            if seed[row, start:stop].any():
                seeded.add(rid)
            current.append((start, stop, rid))
        runs.append((row, [(start, stop, rid) for start, stop, rid in current]))
        active = current
    if not seeded:
        return np.zeros_like(water)
    roots = {find(rid) for rid in seeded}
    keep = np.zeros_like(water)
    for row, row_runs in runs:
        for start, stop, rid in row_runs:
            if find(rid) in roots:
                keep[row, start:stop] = True
    return keep


def sea_level_estimate(elevation_metres, water_mask):
    """Estimate sea level from the mapped water itself: the 95th percentile of
    the natural bed elevation under the water polygons. Keeps the estimate on
    the source datum instead of assuming 0 m."""
    samples = elevation_metres[water_mask > 0]
    if not samples.size:
        return None
    return float(np.percentile(samples, 95))


def condition_bed_world(elevation: ElevationGrid, water_mask, settings: BedSettings | None, pixel_metres,
                        centre, sea_level=None, protected=None):
    """Deepen the world ring around the playable insert.

    The cut is zero at the seam where the conditioned playable samples are
    inserted and reaches full depth one transition distance further out, so
    the ring continues the playable raster's edge fade instead of stepping at
    the boundary. Water beyond the playable area keeps its full cut.

    When sea_level is given, the ring's own water is deepened too: pixels
    below the estimated sea level, connected to the mapped water and outside
    protected shapes, join the mask as tidal water.
    """
    if settings is None:
        return elevation
    if water_mask.shape != elevation.metres.shape or np.any(water_mask > 3) or np.any(water_mask < 0):
        raise ValueError("Invalid water bed mask")
    mask = water_mask
    if sea_level is not None:
        derived = (elevation.metres < sea_level) & (water_mask == 0)
        if protected is not None:
            derived &= protected == 0
        if derived.any():
            seed = water_mask > 0
            keep = _components_touching(derived | seed, seed)
            mask = np.where(derived & keep, 3, water_mask)
    cuts = np.asarray([0.0, settings.inland_depth, settings.inland_depth, settings.tidal_depth], dtype="float32")
    depth = np.where(elevation.valid, cuts[mask], 0)
    start, stop = centre
    rows = np.arange(depth.shape[0], dtype="float32")
    cols = np.arange(depth.shape[1], dtype="float32")
    row_out = np.maximum(np.maximum(start - rows, rows - (stop - 1)), 0)
    col_out = np.maximum(np.maximum(start - cols, cols - (stop - 1)), 0)
    # Ring pixels sit one or more pixels outside the centre; the first ring
    # pixel touches the seam and keeps the uncut value.
    metres_from_seam = (np.maximum(row_out[:, np.newaxis], col_out[np.newaxis, :]) - 1) * pixel_metres
    depth *= np.clip(metres_from_seam / PLAYABLE_EDGE_TRANSITION_METRES, 0, 1)
    return ElevationGrid(elevation.metres - depth, elevation.valid)
