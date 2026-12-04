from dataclasses import replace

import numpy as np
import rasterio
from rasterio.transform import from_bounds

from map_maker.location import frame_at
from map_maker.sources import MapSources


def write_raster(path, crs, bounds, data):
    rows, cols = data.shape
    with rasterio.open(path, "w", driver="GTiff", dtype="float32", count=1, crs=crs,
                       width=cols, height=rows, transform=from_bounds(*bounds, cols, rows),
                       nodata=-9999) as raster:
        raster.write(data.astype("float32"), 1)


def test_quality_reports_regional_coverage_and_global_world_fallback(tmp_path):
    from map_maker.terrain_quality import terrain_quality

    frame = frame_at(4.9, 52.37)
    baseline, survey = tmp_path / "terrain.tif", tmp_path / "netherlands-ahn-playable.tif"
    write_raster(baseline, frame.crs, frame.grid("world").bounds, np.full((64, 64), 5))
    elevations = np.full((64, 64), 10)
    elevations[:, 32:] = -9999
    write_raster(survey, frame.crs, frame.grid("playable").bounds, elevations)
    sources = MapSources((baseline,), survey_playable=survey, attribution="Mapzen Terrain Tiles")
    result = terrain_quality(frame, sources)
    assert "50%" in result["playable"] and "0.5 m" in result["playable"]
    assert "50% global fallback" in result["playable"]
    assert "100% global fallback" in result["world"]
    assert "896 m" in result["world"]

    manual = terrain_quality(frame, replace(sources, survey_playable=None, attribution="Custom"))
    assert "100% base elevation" in manual["playable"]
    assert "fallback" not in manual["playable"]


def test_quality_reports_uncovered_elevation(tmp_path):
    from map_maker.terrain_quality import terrain_quality

    frame = frame_at(4.9, 52.37)
    baseline = tmp_path / "partial.tif"
    write_raster(baseline, frame.crs, frame.grid("playable").bounds, np.full((4, 4), 5))
    result = terrain_quality(frame, MapSources((baseline,)))
    assert "100% missing" in result["world"]
