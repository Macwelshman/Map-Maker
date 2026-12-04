"""Convert visual world selections to local metre-based export grids."""

from math import asinh, atan, degrees, isfinite, pi, radians, sinh, tan

from rasterio.warp import transform

from .frame import MapFrame


MAX_LATITUDE = 85.05112878


def mercator_point(lon, lat):
    latitude = radians(min(MAX_LATITUDE, max(-MAX_LATITUDE, lat)))
    return (lon + 180) / 360, (1 - asinh(tan(latitude)) / pi) / 2


def point_lonlat(x, y):
    latitude = degrees(atan(sinh(pi * (1 - 2 * min(1, max(0, y))))))
    return (x * 360) % 360 - 180, min(MAX_LATITUDE, max(-MAX_LATITUDE, latitude))


def frame_at(lon, lat):
    if not all(map(isfinite, (lon, lat))) or not -180 <= lon <= 180 or abs(lat) > MAX_LATITUDE:
        raise ValueError("Location is outside the world map.")
    if -8 <= lon <= 2 and 49 <= lat <= 61:
        code = 27700
    elif lat < -80 or lat >= 84:
        code = 32661 if lat >= 0 else 32761
    else:
        zone = min(60, int((lon + 180) // 6) + 1)
        code = (32600 if lat >= 0 else 32700) + zone
    crs = f"EPSG:{code}"
    east, north = transform("EPSG:4326", crs, [lon], [lat])
    return MapFrame(crs, round(east[0], 2), round(north[0], 2))


def frame_lonlat(frame):
    lon, lat = transform(frame.crs, "EPSG:4326", [frame.centre_easting], [frame.centre_northing])
    return lon[0], lat[0]
