import json
from pathlib import Path

import pytest

from map_maker.frame import MapFrame


frame = MapFrame("EPSG:27700", 316500, 179500)


def test_native_grids():
    playable = frame.grid("playable", 4096)
    world = frame.grid("world", 4096)
    assert playable.shape == world.shape == (4096, 4096)
    assert playable.bounds == (309332, 172332, 323668, 186668)
    assert playable.transform == (309332, 3.5, 0, 186668, 0, -3.5)
    assert world.transform == (287828, 14, 0, 208172, 0, -14)
    assert world.corner(1536, 1536) == playable.corner(0, 0)
    assert world.corner(2560, 2560) == playable.corner(4096, 4096)
    assert playable.corner(2048, 2048) == world.corner(2048, 2048) == (316500, 179500)


def test_asymmetric_points_and_general_resolution():
    grid = frame.grid("playable", 2048)
    assert grid.corner(13, 100) == (309423, 185968)
    assert grid.corner(1500, 1900) == (319832, 173368)
    assert grid.bounds == frame.grid("playable", 4096).bounds


def cardiff_project():
    return json.loads((Path(__file__).parents[1] / "examples/cardiff/project.json").read_text())


def test_selected_cardiff_extent():
    selected = MapFrame.from_project(cardiff_project())
    playable = selected.grid("playable")
    world = selected.grid("world")
    assert playable.bounds == (308382, 170532, 322718, 184868)
    assert world.corner(1536, 1536) == playable.corner(0, 0)
    assert world.corner(2560, 2560) == playable.corner(4096, 4096)


def test_saved_project_round_trip():
    data = cardiff_project()
    assert MapFrame.from_project(data).to_project() == data
    with pytest.raises(ValueError):
        MapFrame.from_project(dict(data, version=999))


@pytest.mark.parametrize("kind,pixels", [("city", 4096), ("world", 0), ("playable", 3.5)])
def test_invalid_grid(kind, pixels):
    with pytest.raises(ValueError):
        frame.grid(kind, pixels)
