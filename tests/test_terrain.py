import numpy as np
import pytest
import rasterio

from map_maker.terrain import ElevationGrid, Encoding, encode_heightmap, fill_tidal_gaps


def elevation(values):
    a = np.array(values, dtype="float32")
    return ElevationGrid(a, np.isfinite(a))


@pytest.mark.parametrize("values", [[[-6.1, 0, 306.76]], [[12.5, 12.5]]])
def test_signed_and_flat_round_trip(tmp_path, values):
    enc = Encoding(-16, 512)
    path = encode_heightmap(elevation(values), enc, tmp_path / "terrain.png")
    with rasterio.open(path) as src:
        assert src.count == 1 and src.dtypes == ("uint16",)
        decoded = enc.min_metres + src.read(1).astype(float) * enc.span_metres / 65535
    assert np.max(np.abs(decoded - values)) <= enc.span_metres / 65535 / 2


@pytest.mark.parametrize("value", [np.nan, -16.01, 496.01])
def test_encoder_refuses_invalid_samples(tmp_path, value):
    with pytest.raises(ValueError):
        encode_heightmap(elevation([[value]]), Encoding(-16, 512), tmp_path / "bad.png")


def test_tidal_policy_preserves_observations_and_rejects_land_gaps():
    source = elevation([[np.nan, np.nan, -4.8]])
    result = fill_tidal_gaps(source, np.array([[1, 2, 1]]), -5.35)
    assert np.allclose(result.metres, [[-5.35, -5.35, -4.8]])
    with pytest.raises(ValueError, match="land"):
        fill_tidal_gaps(source, np.array([[1, 0, 1]]), -5.35)


def test_implausible_tile_pixels_are_clamped_before_encoding(tmp_path):
    """A handful of corrupt terrarium pixels must not stretch the encoding.

    Rio de Janeiro's zoom-14 global tiles carried a few pixels near -17 km,
    which compressed the real relief into under one percent of the range.
    """
    from rasterio.transform import from_origin

    from map_maker.frame import GridSpec
    from map_maker.terrain import PLAUSIBLE_MINIMUM_METRES, cs2_encoding, warp_terrain

    path = tmp_path / "coastal.tif"
    surface = np.full((8, 8), 12.0, dtype="float32")
    surface[3, 5] = -17336.1  # garbage RGB triplet seen in tile 14/6225/9260
    surface[6, 2] = -11000.0
    with rasterio.open(path, "w", driver="GTiff", width=8, height=8, count=1, dtype="float32",
                       crs="EPSG:3857", transform=from_origin(0, 0, 16, 16)) as source:
        source.write(surface, 1)
    grid = GridSpec("EPSG:3857", (0, -128, 128, 0), (8, 8), (0, 16, 0, 0, 0, -16))
    values = warp_terrain([path], grid)
    assert values.valid.all()
    assert float(values.metres.min()) == PLAUSIBLE_MINIMUM_METRES
    # The genuine coastal relief still drives a usable encoding range.
    encoding = cs2_encoding(values.metres)
    assert encoding.span_metres == 4096 and encoding.min_metres > -1024


def test_upsampling_coarse_terrain_interpolates_instead_of_repeating_source_cells(tmp_path):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from map_maker.frame import GridSpec
    from map_maker.terrain import warp_terrain

    path = tmp_path / "slope.tif"
    with rasterio.open(path, "w", driver="GTiff", width=4, height=4, count=1, dtype="float32",
                       crs="EPSG:27700", transform=from_origin(300000, 180000, 8, 8)) as source:
        source.write(np.tile(np.array([0, 8, 16, 24], dtype="float32"), (4, 1)), 1)
    grid = GridSpec("EPSG:27700", (300000, 179968, 300032, 180000),
                    (16, 16), (300000, 2, 0, 180000, 0, -2))
    values = warp_terrain([path], grid)
    assert values.valid.all()
    np.testing.assert_allclose(np.diff(values.metres[8, 2:14]), 2)

    coarse = GridSpec("EPSG:27700", grid.bounds, (2, 2), (300000, 16, 0, 180000, 0, -16))
    np.testing.assert_allclose(warp_terrain([path], coarse).metres, [[4, 20], [4, 20]])
