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
    zones[8, 8] = 0  # protected barrier
    zones[15, 10] = 3
    result = condition_bed(source, zones, BedSettings(), 3.5)
    for cell in ((5, 5), (7, 8), (10, 9), (12, 12), (15, 9)):
        assert result.metres[cell] == 1
    assert result.metres[15, 10] == -4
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


def test_water_bed_requires_attached_sources():
    from map_maker.frame import MapFrame
    from map_maker.hydrology import water_bed_zones

    frame = MapFrame("EPSG:32631", 500000, 4200000)
    with pytest.raises(ValueError, match="water polygons"):
        water_bed_zones(frame, None)


def test_world_ring_deepening_tapers_at_the_playable_seam():
    from map_maker.hydrology import condition_bed_world

    metres = np.full((16, 16), 4, dtype="float32")
    source = ElevationGrid(metres, np.ones(metres.shape, dtype=bool))
    zones = np.zeros(metres.shape, dtype="uint8")
    zones[7:10, :] = 1  # channel crossing both seams of the centre columns [4, 12)
    zones[13, 4] = 3  # tidal pool beyond the seam
    result = condition_bed_world(source, zones, BedSettings(inland_depth=4, tidal_depth=6), 14,
                                 centre=(4, 12)).metres
    # The first ring pixel keeps the uncut seam value; full depth begins one
    # transition distance further out.
    assert result[8, 3] == 4 and result[8, 12] == 4
    assert result[8, 2] == 0 and result[8, 13] == 0
    assert result[13, 4] == -2  # full tidal cut beyond the seam
    assert result[8, 7] == 4  # centre samples are replaced after conditioning
    assert source.metres.min() == 4
    assert condition_bed_world(source, zones, None, 14, centre=(4, 12)) is source


def test_world_bed_rejects_invalid_masks():
    from map_maker.hydrology import condition_bed_world

    metres = np.zeros((16, 16), dtype="float32")
    source = ElevationGrid(metres, np.ones(metres.shape, dtype=bool))
    bad = np.full(metres.shape, 4, dtype="uint8")
    with pytest.raises(ValueError, match="Invalid water bed mask"):
        condition_bed_world(source, bad, BedSettings(), 14, centre=(4, 12))


def test_water_bed_zones_use_the_requested_grid(tmp_path):
    import rasterio
    import shapefile

    from map_maker.frame import MapFrame
    from map_maker.hydrology import water_bed_zones
    from map_maker.sources import MapSources

    frame = MapFrame("EPSG:32631", 500000, 4200000)
    x, y = frame.centre_easting, frame.centre_northing
    water = tmp_path / "water.shp"
    with shapefile.Writer(water, shapeType=shapefile.POLYGON) as writer:
        writer.field("fclass", "C")
        # A river reach inside the world extent but beyond the playable edge.
        writer.poly([[(x + 9000, y - 500), (x + 9000, y + 500), (x + 20000, y + 500),
                      (x + 20000, y - 500), (x + 9000, y - 500)]])
        writer.record("Reach")
    water.with_suffix(".prj").write_text(rasterio.crs.CRS.from_string(frame.crs).to_wkt())
    sources = MapSources(water_polygons=water)
    with pytest.raises(ValueError, match="playable area"):
        water_bed_zones(frame, sources)
    zones = water_bed_zones(frame, sources, kind="world")
    assert zones.shape == frame.grid("world").shape
    assert zones.max() == 1


def test_sea_level_estimate_uses_the_percentile_under_mapped_water():
    from map_maker.hydrology import sea_level_estimate

    metres = np.zeros((8, 8), dtype="float32")
    metres[0, 0] = 10
    mask = np.zeros(metres.shape, dtype="uint8")
    mask[0:2, 0:2] = 1
    # p95 of [0, 0, 0, 10] interpolates to 8.5.
    assert sea_level_estimate(metres, mask) == pytest.approx(8.5)
    assert sea_level_estimate(metres, np.zeros_like(mask)) is None


def test_world_ring_deepens_connected_sea_below_the_estimated_sea_level():
    from map_maker.hydrology import condition_bed_world

    metres = np.full((16, 16), 4, dtype="float32")
    metres[12:16, 6:10] = 0  # natural sea bed below the estimated sea level
    source = ElevationGrid(metres, np.ones(metres.shape, dtype=bool))
    zones = np.zeros(metres.shape, dtype="uint8")
    zones[7:12, 6:10] = 1  # mapped water reaching down to the sea bed
    result = condition_bed_world(source, zones, BedSettings(inland_depth=4, tidal_depth=6), 14,
                                 centre=(4, 12), sea_level=2.0).metres
    # The derived sea joins the cut as tidal water, with the seam taper kept.
    assert result[12, 7] == 0   # first ring pixel keeps the uncut seam value
    assert result[13, 7] == -6  # full tidal cut beyond the transition
    assert result[15, 7] == -6
    assert source.metres.min() == 0  # inputs are never mutated


def test_world_ring_leaves_disconnected_basins_untouched():
    from map_maker.hydrology import condition_bed_world

    metres = np.full((16, 16), 4, dtype="float32")
    metres[13:16, 13:16] = 0  # low basin far from the mapped water
    source = ElevationGrid(metres, np.ones(metres.shape, dtype=bool))
    zones = np.zeros(metres.shape, dtype="uint8")
    zones[7:12, 6:10] = 1
    result = condition_bed_world(source, zones, BedSettings(inland_depth=4, tidal_depth=6), 14,
                                 centre=(4, 12), sea_level=2.0).metres
    np.testing.assert_array_equal(result[13:16, 13:16], metres[13:16, 13:16])
    # Without a sea level the derived water is never cut (previous behaviour).
    legacy = condition_bed_world(source, zones, BedSettings(inland_depth=4, tidal_depth=6), 14,
                                 centre=(4, 12)).metres
    np.testing.assert_array_equal(legacy[13:16, 13:16], metres[13:16, 13:16])


def test_world_ring_respects_protected_shapes():
    from map_maker.hydrology import condition_bed_world

    metres = np.full((16, 16), 4, dtype="float32")
    metres[12:16, 6:10] = 0
    source = ElevationGrid(metres, np.ones(metres.shape, dtype=bool))
    zones = np.zeros(metres.shape, dtype="uint8")
    zones[7:12, 6:10] = 1
    protected = np.zeros(metres.shape, dtype="uint8")
    protected[14, 6:10] = 1  # barrier splits the sea bed in two
    result = condition_bed_world(source, zones, BedSettings(inland_depth=4, tidal_depth=6), 14,
                                 centre=(4, 12), sea_level=2.0, protected=protected).metres
    assert result[13, 7] == -6  # the side touching the mapped water is cut
    assert result[15, 7] == 0   # the sealed-off side keeps its bed


def test_protected_shapes_rasterises_only_when_barriers_exist(tmp_path):
    import rasterio
    import shapefile

    from map_maker.frame import MapFrame
    from map_maker.hydrology import protected_shapes
    from map_maker.sources import MapSources

    frame = MapFrame("EPSG:32631", 500000, 4200000)
    assert protected_shapes(frame, MapSources()) is None
    x, y = frame.centre_easting, frame.centre_northing
    barriers = tmp_path / "barriers.shp"
    with shapefile.Writer(barriers, shapeType=shapefile.POLYLINE) as writer:
        writer.field("fclass", "C")
        writer.line([[(x - 100, y - 100), (x + 100, y + 100)]])
        writer.record("Wall")
    barriers.with_suffix(".prj").write_text(rasterio.crs.CRS.from_string(frame.crs).to_wkt())
    protected = protected_shapes(frame, MapSources(barriers=barriers))
    assert protected is not None and protected.max() == 1
