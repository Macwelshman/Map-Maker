import numpy as np
import pytest
from PIL import Image
from shapely.geometry import LineString, Polygon

from map_maker.frame import MapFrame
from map_maker.overlays import make_water_mask, render_overlay
from map_maker.vectors import VectorLayers


@pytest.mark.parametrize("pixels", [128, 256])
def test_independent_georeferenced_guides(tmp_path, pixels):
    grid = MapFrame("EPSG:27700", 0, 0).grid("playable", pixels)
    lake = Polygon([(-3000,-3000),(3000,-3000),(3000,3000),(-3000,3000)],
                   holes=[[(-500,-500),(500,-500),(500,500),(-500,500)]])
    river = LineString([(-4000,-7000),(-4000,7000)])
    road = LineString([(-9000,4000),(9000,4000)])
    layers = VectorLayers([("motorway", road)], [("stream", river)], [("water", lake)])
    mask = make_water_mask(layers, grid)
    def cell(x,y):
        return int((7168-y)/14336*pixels), int((x+7168)/14336*pixels)
    assert mask[cell(0,0)] == mask[cell(-4000,0)] == 0
    assert mask[cell(1700,0)] == 1
    for kind in ("water", "roads"):
        path = tmp_path / f"{kind}.png"
        render_overlay(layers, grid, kind, path)
        with Image.open(path) as img:
            assert img.mode == "RGBA" and img.size == (pixels,pixels)
            alpha = np.asarray(img)[:,:,3]
        assert alpha[cell(0,0)] == 0
        assert (alpha[cell(-4000,-1800)] > 0) == (kind == "water")
        assert (alpha[cell(-7167,4000)] > 0) == (kind == "roads")
        assert alpha[cell(0,-4000)] == 0
