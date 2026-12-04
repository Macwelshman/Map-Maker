import numpy as np
import pytest
import rasterio
from rasterio.transform import from_bounds

from map_maker.location import frame_at
from map_maker.project import load_project, load_project_sources, save_project
from map_maker.sources import MapSources


def test_imported_sources_follow_non_cardiff_project_and_report_coverage(tmp_path):
    frame = frame_at(-105.24, 40.05)
    playable = frame.grid("playable", 32)
    raster = tmp_path / "local-dem.tif"
    with rasterio.open(raster, "w", driver="GTiff", count=1, width=32, height=32, dtype="uint16",
                       crs=frame.crs, transform=from_bounds(*playable.bounds, 32, 32)) as dst:
        dst.write(np.full((32, 32), 500, dtype="uint16"), 1)
        dst.scales = (0.25,)
        dst.offsets = (1440.0,)
        dst.set_band_unit(1, "m")
    source = MapSources((raster,), attribution="Test terrain")
    project = tmp_path / "project.json"
    save_project(frame, project, source)
    assert load_project(project) == frame
    assert load_project_sources(project) == source
    assert source.readiness(frame) == {"terrain": True, "world": False, "roads": False, "water": False}
    np.testing.assert_array_equal(source.terrain_for(playable).metres, np.full(playable.shape, 1565))
    with pytest.raises(ValueError, match="coverage is incomplete"):
        source.terrain_for(frame.grid("world", 32))


def test_custom_guide_exports_use_supplied_shapes_and_attribution(tmp_path):
    import json
    from PIL import Image
    import shapefile

    from map_maker.guides import export_guides

    frame = frame_at(-105.24, 40.05)
    x, y = frame.centre_easting, frame.centre_northing
    roads, water = tmp_path / "roads.shp", tmp_path / "water.shp"
    with shapefile.Writer(roads, shapeType=shapefile.POLYLINE) as writer:
        writer.field("label", "C")
        writer.line([[(x - 8000, y + 2000), (x + 8000, y + 2000)]])
        writer.record("Test road")
    with shapefile.Writer(water, shapeType=shapefile.POLYGON) as writer:
        writer.field("label", "C")
        writer.poly([[(x-1000, y-1000), (x-1000, y+1000), (x+1000, y+1000),
                      (x+1000, y-1000), (x-1000, y-1000)]])
        writer.record("Test lake")
    for path in (roads, water):
        path.with_suffix(".prj").write_text(rasterio.crs.CRS.from_string(frame.crs).to_wkt())
    sources = MapSources(roads=roads, water_polygons=water, attribution="Test vectors")
    ready = sources.readiness(frame, include_bed=True)
    assert ready["roads"] and ready["water"] and ready["water_bed"]
    lines_only = MapSources(water_lines=roads).readiness(frame, include_bed=True)
    assert lines_only["water"] and not lines_only["water_bed"]
    project = tmp_path / "project.json"
    save_project(frame, project, sources)
    destination = tmp_path / "guides"
    export_guides(project, tmp_path, destination, ("roads", "water"), 128, custom=sources)
    for name in ("Roads", "Water"):
        with Image.open(destination / f"{name}.png") as image:
            assert image.mode == "RGBA" and image.getchannel("A").getbbox() is not None
    manifest = json.loads((destination / "manifest.json").read_text())
    assert manifest["sources"]["attribution"] == "Test vectors"
    assert "osm_source" not in manifest

    from map_maker.vectors import load_layers
    classified = load_layers({"tidal": water}, frame, ("water_bed",))
    assert classified.water_polygons[0][0] == "tidal"


def test_regional_survey_retains_measured_detail_and_only_blends_coverage_fringe():
    from map_maker.sources import merge_survey
    from map_maker.terrain import ElevationGrid

    # A supplied survey has a narrow coverage edge and well-defined inland relief.
    fallback = ElevationGrid(np.full((9, 9), 4, dtype="float32"), np.ones((9, 9), dtype=bool))
    survey = np.tile(np.arange(9, dtype="float32") + 12, (9, 1))
    valid = np.ones((9, 9), dtype=bool)
    valid[:, :2] = False
    merged, report = merge_survey(fallback, ElevationGrid(survey, valid))
    np.testing.assert_allclose(merged.metres[:, :2], 4)
    np.testing.assert_allclose(merged.metres[:, 4:], survey[:, 4:])
    assert merged.metres[4, 2] < survey[4, 2] and merged.metres[4, 3] < survey[4, 3]
    assert report["detail_pixels"] == 63 and report["fallback_pixels"] == 18


def test_regional_survey_round_trips_with_project(tmp_path):
    from map_maker.regional import frame_identity

    frame = frame_at(-3.18, 51.48)
    sources = MapSources(elevation=(tmp_path / "global.tif",),
                         survey_playable=tmp_path / "wales-playable.tif",
                         survey_world=tmp_path / "wales-world.tif",
                         regional_frame=frame_identity(frame),
                         regional_attribution="Welsh LiDAR")
    path = tmp_path / "project.json"
    save_project(frame, path, sources)
    assert load_project_sources(path) == sources
