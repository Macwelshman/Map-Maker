import pytest

from map_maker.location import frame_at, frame_lonlat, mercator_point, point_lonlat


@pytest.mark.parametrize("lon,lat,crs", [(-3.18, 51.48, "EPSG:27700"), (151.2, -33.87, "EPSG:32756"),
                                        (179.9, 45, "EPSG:32660"), (30, -82, "EPSG:32761")])
def test_location_uses_local_metre_grid(lon, lat, crs):
    frame = frame_at(lon, lat)
    assert frame.crs == crs
    assert frame_lonlat(frame) == pytest.approx((lon, lat), abs=0.000002)
    assert point_lonlat(*mercator_point(lon, lat)) == pytest.approx((lon, lat))
    west, south, east, north = frame.grid("world").bounds
    assert east - west == north - south == 57344
