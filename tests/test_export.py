import numpy as np
import pytest

from map_maker.presets import insert_playable, merge_world, shared_encoding
from map_maker.terrain import ElevationGrid, Encoding, cs2_import_settings, quantise_heightmap


def test_world_centre_preserves_boundary_crossing_slope():
    row, col = np.indices((32, 32), dtype="float32")
    world = 3 * row + 2 * col - 50
    fine = np.arange(32, dtype="float32") / 4 + 12 - 3/8
    playable = 3 * fine[:, None] + 2 * fine[None, :] - 50
    original = world.copy()
    insert_playable(world, playable)
    np.testing.assert_array_equal(world, original)
    encoding = shared_encoding(world, playable)
    world_codes = quantise_heightmap(ElevationGrid(world, np.isfinite(world)), encoding)
    fine_codes = quantise_heightmap(ElevationGrid(playable, np.isfinite(playable)), encoding)
    np.testing.assert_allclose(world_codes[12:20, 12:20], fine_codes.reshape(8, 4, 8, 4).mean((1, 3)), atol=1)


def test_world_rejects_unexplained_land():
    missing = np.ma.masked_all((1, 1))
    with pytest.raises(ValueError, match="land gaps"):
        merge_world(missing, missing, np.zeros((1, 1), dtype="uint8"))


def test_cs2_uses_default_import_scale_for_signed_elevation():
    from map_maker.terrain import cs2_encoding

    playable = np.array([[-13, 8.75, 65.91]], dtype="float32")
    world = np.array([[-5, 599]], dtype="float32")
    encoding = cs2_encoding(playable, world)
    assert encoding.span_metres == 4096
    assert encoding.min_metres == -16
    for metres in (playable, world):
        codes = quantise_heightmap(ElevationGrid(metres, np.isfinite(metres)), encoding)
        decoded = encoding.min_metres + codes.astype(float) * (4096 / 65535)
        np.testing.assert_allclose(decoded, metres, atol=4096 / 65535 / 2, rtol=0)


def test_cs2_refuses_relief_that_would_clip_at_default_scale():
    from map_maker.terrain import cs2_encoding

    with pytest.raises(ValueError, match="4096"):
        cs2_encoding(np.array([[-20, 4200]], dtype="float32"))

def test_cs2_zero_offset_keeps_water_reference_in_game_coordinates():
    settings = cs2_import_settings(Encoding(-16, 4096))
    assert settings == {
        "height_scale": 4096,
        "height_offset_metres": 0,
        "source_datum_elevation_in_game_metres": 16,
    }
    assert settings["source_datum_elevation_in_game_metres"] + 0.28 == pytest.approx(16.28)
    assert settings["source_datum_elevation_in_game_metres"] + 4.25 == pytest.approx(20.25)
