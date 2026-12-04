import io
from threading import Event

import mapbox_vector_tile
import numpy as np
import pytest
from PIL import Image
from shapely.geometry import LineString, Polygon

from map_maker import downloads
from map_maker.location import frame_at


def test_terrarium_signed_metres():
    pixels = np.array([[[128, 10, 128], [127, 254, 0]]], dtype="uint8")
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "PNG")
    np.testing.assert_array_equal(downloads.decode_terrarium(stream.getvalue()), [[10.5, -2]])


def test_tile_selection_wraps_and_bounds_requests():
    frame = frame_at(179.99, 39)
    x, y = downloads.frame_tiles(frame, "world", 12)
    assert x.start < 4096 < x.stop and len(x) < 20 and len(y) < 20
    zoom, x, y = downloads.bounded_tiles(frame_at(0, 83), "playable", 14)
    assert zoom < 14 and len(x) * len(y) <= 128


def test_vector_tile_conversion_preserves_roads_and_water_holes():
    polygon = Polygon([(0,0), (1000,0), (1000,1000), (0,1000)],
                      holes=[[(100,100), (300,100), (300,300), (100,300)]])
    data = mapbox_vector_tile.encode([
        {"name": "transportation", "features": [
            {"geometry": LineString([(0,0), (1200,1200)]), "properties": {"class":"primary"}},
            {"geometry": LineString([(0,30), (1200,300)]), "properties": {"class":"rail"}}]},
        {"name": "water", "features": [{"geometry": polygon, "properties": {"class":"lake"}}]},
    ])
    results = list(downloads.tile_features(data, 14, 8000, 6000))
    assert [item[0] for item in results] == ["roads", "water_polygons"]
    assert results[0][2].length > 0 and len(results[1][2].interiors) == 1


def test_download_retries_only_missing_provider(tmp_path, monkeypatch):
    calls = []

    def terrain(frame, output, cancelled, progress):
        calls.append("terrain")
        (output / "dem.tif").touch()
        return {"elevation": ["dem.tif"], "attribution": "terrain"}

    def guides(frame, output, cancelled, progress):
        calls.append("guides")
        raise OSError("offline")

    monkeypatch.setattr(downloads, "terrain_download", terrain)
    monkeypatch.setattr(downloads, "vector_download", guides)
    monkeypatch.setattr(downloads, "download_detail", lambda *_: {})
    frame = frame_at(-105.24,40.05)
    for _ in range(2):
        sources, errors = downloads.download_sources(frame, tmp_path, Event(), lambda _: None)
        assert sources.elevation[0].is_file() and "offline" in errors[0]
    assert calls == ["terrain", "guides", "guides"]
    cancelled = Event()
    cancelled.set()
    with pytest.raises(downloads.DownloadCancelled):
        downloads.download_sources(frame, tmp_path, cancelled, lambda _: None)


def test_terrain_mosaic_at_antimeridian_has_no_split_pixel_gap(tmp_path, monkeypatch):
    from map_maker.sources import MapSources

    image = Image.new("RGB", (256, 256), (128, 20, 0))
    stream = io.BytesIO()
    image.save(stream, "PNG")

    def tiles(url, zoom, xs, ys, cancelled, progress, label):
        for x in xs:
            for y in ys:
                yield x, y, stream.getvalue()

    monkeypatch.setattr(downloads, "tiles", tiles)
    frame = frame_at(179.95, -16.84)
    metadata = downloads.terrain_download(frame, tmp_path, Event(), lambda _: None)
    sources = MapSources.from_dict(metadata, tmp_path)
    assert len(sources.elevation) == 1
    world = sources.terrain_for(frame.grid("world", 256))
    np.testing.assert_allclose(world.metres, 20, atol=.01)


def test_welsh_survey_provider_attaches_detail_without_replacing_fallback(tmp_path, monkeypatch):
    from map_maker.regional import frame_identity

    frame = frame_at(-3.18, 51.48)
    calls = []
    monkeypatch.setattr(downloads, "terrain_download", lambda *_: {"elevation": ["base.tif"]})
    monkeypatch.setattr(downloads, "vector_download", lambda *_: {})

    def regional(frame, folder, check_cancel, progress):
        check_cancel()
        calls.append(frame)
        return {"survey_playable": "lidar.tif", "regional_frame": frame_identity(frame),
                "regional_attribution": "Welsh LiDAR"}

    monkeypatch.setattr(downloads, "download_regional", regional)
    for _ in range(2):
        sources, errors = downloads.download_sources(frame, tmp_path, Event(), lambda _: None)
        assert not errors and sources.elevation[0].name == "base.tif"
        assert sources.survey_playable.name == "lidar.tif" and sources.regional_frame == frame_identity(frame)
    assert calls == [frame]


def test_fine_playable_grid_is_requested_outside_regional_survey_areas(tmp_path, monkeypatch):
    calls = []
    def terrain(frame, directory, event, progress, **options):
        calls.append(options)
        return {"elevation": [options["filename"]], "attribution": "Global elevation"}

    monkeypatch.setattr(downloads, "terrain_download", terrain)
    frame = frame_at(151.2, -33.87)
    output = downloads.download_detail(frame, tmp_path, Event(), lambda _: None)
    assert output["survey_playable"] == "terrain-playable.tif"
    assert "Native detail varies" in output["regional_attribution"]
    assert calls == [{"kind": "playable", "max_zoom": 14, "filename": "terrain-playable.tif"}]


def test_usgs_failure_falls_back_to_finer_global_grid(tmp_path, monkeypatch):
    def unavailable(*args):
        raise OSError("provider unavailable")

    monkeypatch.setattr(downloads, "download_usgs", unavailable)
    monkeypatch.setattr(downloads, "terrain_download",
                        lambda *args, **options: {"elevation": [options["filename"]], "attribution": "Global elevation"})
    output = downloads.download_detail(frame_at(-105.24,40.05), tmp_path, Event(), lambda _: None)
    assert output["survey_playable"] == "terrain-playable.tif"
    assert "provider unavailable" in output["notice"]


def test_catalogue_supplies_automatic_sources_and_keeps_reference_sources_separate():
    from map_maker.catalogue import elevation_sources
    from map_maker.regional import has_regional_provider, has_usgs_provider

    sources = elevation_sources()
    assert len(sources) >= 20
    assert {key for key, value in sources.items() if "adapter" in value} == {
        "wales-lidar", "usgs-3dep", "mapzen", "canada-hrdem", "norway-dtm1",
        "linz-lidar", "netherlands-ahn", "czechia-cuzk-dmr5g"
    }
    assert all(source["reference_url"].startswith("https://") for source in sources.values())
    assert downloads.TERRAIN_URL == sources["mapzen"]["endpoint"]
    assert has_regional_provider(frame_at(-3.18, 51.48))
    assert has_usgs_provider(frame_at(-105.24, 40.05))
    assert "linz-lidar" in sources and not has_usgs_provider(frame_at(174.76, -36.85))


@pytest.mark.parametrize(("longitude", "latitude", "key"), [
    (-123.12, 49.28, "canada-hrdem"),
    (10.75, 59.92, "norway-dtm1"),
    (174.76, -36.85, "linz-lidar"),
    (4.9, 52.37, "netherlands-ahn"),
    (14.42, 50.08, "czechia-cuzk-dmr5g"),
])
def test_catalogue_download_replaces_old_fallback_cache(tmp_path, monkeypatch, longitude, latitude, key):
    import hashlib
    import json

    frame = frame_at(longitude, latitude)
    frame_key = hashlib.sha256(json.dumps(frame.to_project(), sort_keys=True).encode()).hexdigest()[:16]
    old = tmp_path / "automatic-v2" / frame_key / "regional"
    old.mkdir(parents=True)
    (old / "sources.json").write_text(json.dumps({"survey_playable": "old-global.tif"}))
    calls = []

    def regional(provider_key, provider, *_):
        calls.append(provider_key)
        return {"survey_playable": "new-survey.tif", "regional_attribution": provider["attribution"]}

    monkeypatch.setattr(downloads, "download_image_server", regional)
    monkeypatch.setattr(downloads, "download_rasters", regional)
    monkeypatch.setattr(downloads, "terrain_download", lambda *_: {})
    monkeypatch.setattr(downloads, "vector_download", lambda *_: {})
    for _ in range(2):
        result, warnings = downloads.download_sources(frame, tmp_path, Event(), lambda _: None)
        assert not warnings
        assert result.survey_playable.name == "new-survey.tif"
    assert calls == [key]
    assert (old / "sources.json").is_file()


def test_border_uses_regional_provider_covering_selected_centre(tmp_path, monkeypatch):
    monkeypatch.setattr(downloads, "download_rasters", lambda *_: {
        "survey_playable": "canada-edge.tif", "survey_centre_covered": False
    })
    monkeypatch.setattr(downloads, "download_usgs", lambda *_: {
        "survey_playable": "detroit.tif", "survey_world": "detroit-world.tif", "survey_centre_covered": True
    })
    detail = downloads.download_detail(frame_at(-83.05, 42.33), tmp_path, Event(), lambda _: None)
    assert detail["survey_playable"] == "detroit.tif"
    assert detail["survey_world"] == "detroit-world.tif"


def test_export_keeps_baseline_when_both_preferred_sources_fail(tmp_path, monkeypatch):
    def fine_tiles(*args, **kwargs):
        raise OSError("finer tiles offline")

    def survey(*args):
        raise OSError("survey unavailable")

    monkeypatch.setattr(downloads, "terrain_download", fine_tiles)
    monkeypatch.setattr(downloads, "download_usgs", survey)
    detail = downloads.download_detail(frame_at(-105.24, 40.05), tmp_path, Event(), lambda _: None)
    assert "survey_playable" not in detail
    assert "finer tiles offline" in detail["notice"]


def test_export_retries_temporary_survey_failure_and_reuses_baseline(tmp_path, monkeypatch):
    used = []

    def terrain(frame, directory, *args):
        used.append("baseline")
        (directory / "base.tif").touch()
        return {"elevation": ["base.tif"]}

    def detail(frame, directory, *args):
        used.append("survey")
        if used.count("survey") == 1:
            (directory / "backup.tif").touch()
            return {"survey_playable": "backup.tif", "notice": "Regional survey unavailable"}
        (directory / "survey.tif").touch()
        return {"survey_playable": "survey.tif", "regional_frame": downloads.frame_identity(frame)}

    monkeypatch.setattr(downloads, "terrain_download", terrain)
    monkeypatch.setattr(downloads, "vector_download", lambda *_: {})
    monkeypatch.setattr(downloads, "download_detail", detail)
    frame = frame_at(-105.24, 40.05)
    first, warnings = downloads.download_sources(frame, tmp_path, Event(), lambda _: None)
    second, final_warnings = downloads.download_sources(frame, tmp_path, Event(), lambda _: None)
    assert first.survey_playable.name == "backup.tif" and first.survey_playable.is_file()
    assert warnings and first.regional_frame is None
    assert second.survey_playable.name == "survey.tif" and not final_warnings
    assert used == ["baseline", "survey", "survey"]


def test_downloads_loads_idna_before_starting_workers():
    import subprocess
    import sys
    from pathlib import Path

    subprocess.run([sys.executable, "-c", """
import sys
sys.path.insert(0, sys.argv[1])
import map_maker.downloads
assert 'encodings.idna' in sys.modules, 'IDNA must be loaded before any network worker runs'
""", str(Path(downloads.__file__).resolve().parents[1])], check=True, capture_output=True, text=True)
