"""Rasterize tracing guides against the terrain grid, preserving polygon holes."""

import numpy as np
from PIL import Image
from rasterio.features import rasterize
from rasterio.transform import Affine

from .vectors import VectorLayers


def make_water_mask(layers: VectorLayers, grid):
    polygons = [g for _, g in layers.water_polygons if g.area > 0]
    if not polygons:
        return np.zeros(grid.shape, dtype="uint8")
    return rasterize(polygons, out_shape=grid.shape, transform=Affine.from_gdal(*grid.transform), dtype="uint8")


def render_overlay(layers, grid, kind, destination):
    canvas = Image.new("RGBA", grid.shape[::-1])
    if kind == "water":
        canvas.paste((37, 150, 218, 160), mask=Image.fromarray(make_water_mask(layers, grid) * 255))
        styles = [(layers.water_lines, 5.5, (22, 129, 210, 235))]
    elif kind == "roads":
        groups = [[], [], [], [], []]
        for category, geom in layers.roads:
            base = category.removesuffix("_link")
            if base in ("path", "track", "footway", "steps", "cycleway", "bridleway") or base.startswith("track_grade"):
                continue
            rank = {"motorway": 4, "trunk": 3, "primary": 3, "secondary": 2, "tertiary": 2,
                    "service": 0}.get(base, 1)
            groups[rank].append((category, geom))
        styles = list(zip(groups, (3, 5, 8, 13, 19), [(246, 236, 209, 120), (251, 244, 220, 210),
                          (255, 211, 110, 240), (252, 149, 62, 250), (226, 79, 48, 255)]))
    else:
        raise ValueError("Choose roads or water")
    for features, metres, colour in styles:
        strokes = [g.buffer(metres / 2, quad_segs=2) for _, g in features if not g.is_empty and g.length > 0]
        if strokes:
            mask = rasterize(strokes, out_shape=grid.shape, transform=Affine.from_gdal(*grid.transform),
                             all_touched=True, dtype="uint8")
            canvas.paste(colour, mask=Image.fromarray(mask * 255))
    canvas.save(destination)
    return destination
