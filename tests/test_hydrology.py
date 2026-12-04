import numpy as np
import pytest

from map_maker.hydrology import BedSettings, condition_bed
from map_maker.terrain import ElevationGrid


def test_full_cut_at_banks_and_around_islands_and_barriers():
    metres = np.full((21, 21), 4, dtype="float32")
    source = ElevationGrid(metres, np.ones(metres.shape, dtype=bool))
    zones = np.zeros(metres.shape, dtype="uint8")
    zones[5:16, 5:16] = 1
    zones[10, 10] = 0  # island
    zones[8, 8] = 0  # protected barrage
    zones[15, 9] = 2
    zones[15, 10] = 3
    result = condition_bed(source, zones, BedSettings(), 3.5)
    for cell in ((5, 5), (7, 8), (10, 9), (12, 12)):
        assert result.metres[cell] == 1
    assert result.metres[15, 9] == -1 and result.metres[15, 10] == -4
    np.testing.assert_array_equal(result.metres[zones == 0], metres[zones == 0])
    assert source.metres.min() == 4
    assert condition_bed(source, zones, None, 3.5) is source


def test_map_edge_tapers_independently_of_water_boundary():
    metres = np.full((13, 13), 2, dtype="float32")
    source = ElevationGrid(metres, np.ones(metres.shape, dtype=bool))
    zones = np.zeros(metres.shape, dtype="uint8")
    zones[6, :] = 1  # one-pixel channel meets both playable edges
    result = condition_bed(source, zones, BedSettings(inland_depth=4), 3.5).metres
    np.testing.assert_array_equal(result[6, :6], [2, 1, 0, -1, -2, -2])
    np.testing.assert_array_equal(result[6, :6], result[6, -6:][::-1])
    np.testing.assert_array_equal(result[5, :], metres[5, :])


@pytest.mark.parametrize("values", [{"inland_depth": float("nan")}, {"tidal_depth": -1}])
def test_bad_water_settings_are_rejected(values):
    with pytest.raises(ValueError):
        BedSettings(**values)


def test_relative_lowering_preserves_local_channel_gradient_above_and_below_sea_level():
    metres = np.zeros((13, 13), dtype="float32")
    metres[6, 5:8] = [180, 3, -2]
    source = ElevationGrid(metres, np.ones(metres.shape, dtype=bool))
    zones = np.zeros(metres.shape, dtype="uint8")
    zones[6, 5:8] = 1
    result = condition_bed(source, zones, BedSettings(), 3.5)
    np.testing.assert_array_equal(result.metres[6, 5:8], [177, 0, -5])
    np.testing.assert_array_equal(np.diff(result.metres[6, 5:8]), np.diff(metres[6, 5:8]))


def test_automatic_bed_rejects_generic_cache_with_clear_message(tmp_path):
    from map_maker.frame import MapFrame
    from map_maker.hydrology import water_bed_zones

    frame = MapFrame("EPSG:32631", 500000, 4200000)
    (tmp_path / "vectors").mkdir()
    with pytest.raises(ValueError, match="water polygons"):
        water_bed_zones(tmp_path, frame)
