import json

import numpy as np
import rasterio
from rasterio.transform import from_origin

from map_maker.location import frame_at


def test_stac_discovery_uses_terrain_asset_and_keeps_collection_priority():
    from map_maker.regional_rasters import stac_assets

    def fetch(url):
        if "/fine/" in url and "bbox=" in url:
            items = {"features": [{"assets": {"dtm": {"href": "https://data.example/fine.tif"},
                                             "dsm": {"href": "https://data.example/canopy.tif"}}}],
                     "links": [{"rel": "next", "href": "?cursor=2"}]}
        elif "cursor=2" in url:
            items = {"features": [{"assets": {"dtm": {"href": "https://data.example/edge.tif"}}}]}
        else:
            items = {"features": [{"assets": {"dtm": {"href": "https://data.example/coarse.tif"}}}]}
        return json.dumps(items).encode()

    provider = {"endpoint": "https://data.example/collections", "collections": ["fine", "coarse"], "asset": "dtm"}
    assert stac_assets(provider, (-124, 49, -122, 50), fetch) == [
        "https://data.example/fine.tif", "https://data.example/edge.tif", "https://data.example/coarse.tif"
    ]


def test_regional_mosaic_preserves_priority_and_nodata(tmp_path):
    from map_maker.regional_rasters import write_mosaic

    grid = frame_at(-123.1, 49.25).grid("playable", 4)
    layers = [np.array([[10, 10, -9999, -9999]] * 4, dtype="float32"),
              np.array([[20, 20, 20, -9999]] * 4, dtype="float32")]
    paths = [tmp_path / name for name in ("fine.tif", "coarse.tif")]
    for file, layer in zip(paths, layers):
        with rasterio.open(file, "w", driver="GTiff", count=1, height=4, width=4, dtype="float32",
                           crs=grid.crs, transform=from_origin(grid.bounds[0], grid.bounds[3], 3584, 3584),
                           nodata=-9999) as raster:
            raster.write(layer, 1)
    target = tmp_path / "merged.tif"
    assert write_mosaic(paths, grid, target, lambda: None)
    with rasterio.open(target) as result:
        np.testing.assert_array_equal(result.read(1), [[10, 10, 20, np.nan]] * 4)


def test_atom_index_selects_only_intersecting_geotiffs():
    from map_maker.regional_rasters import atom_index

    response = b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry>
      <link bbox="4 51 5 52" href="./tile.tif" type="image/tiff"/>
      <link bbox="4 51 5 52" href="./preview.png" type="image/png"/>
      <link href="./index.json" type="application/json"/>
      </entry></feed>'''
    assert atom_index("https://data.example/index/feed.xml", lambda _: response) == [
        ((4, 51, 5, 52), "https://data.example/index/tile.tif")
    ]


def test_large_world_survey_keeps_playable_and_uses_global_fallback(tmp_path, monkeypatch):
    from map_maker import regional_rasters

    frame = frame_at(4.9, 52.37)
    playable = frame.grid("playable", 4)
    world = frame.grid("world", 4)
    grid_by_kind = {"playable": playable, "world": world}

    class SmallFrame:
        def grid(self, kind):
            return grid_by_kind[kind]

    path = tmp_path / "local.tif"
    with rasterio.open(path, "w", driver="GTiff", count=1, height=4, width=4, dtype="float32",
                       crs=playable.crs, transform=from_origin(playable.bounds[0], playable.bounds[3], 3584, 3584)) as raster:
        raster.write(np.full((4, 4), 20, dtype="float32"), 1)
    inside = (4.88, 52.36, 4.91, 52.38)
    outside = (4.60, 52.35, 4.62, 52.37)
    monkeypatch.setattr(regional_rasters, "atom_index", lambda *_: [
        (inside, path), (outside, "https://data.example/outside.tif")
    ])
    progress = []
    provider = {"name": "Test survey", "adapter": "atom-cog", "endpoint": "https://data.example/",
                "world_tile_limit": 1, "attribution": "Local test survey"}
    result = regional_rasters.download_rasters(
        "test", provider, SmallFrame(), tmp_path, None, lambda: None, progress.append)
    assert "survey_playable" in result and "survey_world" not in result
    assert "error" not in result
    assert any("global terrain" in message for message in progress)
