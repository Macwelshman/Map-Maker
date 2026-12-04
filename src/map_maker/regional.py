"""Windowed access to the Welsh Government bare-earth elevation survey."""

import json
from concurrent.futures import ThreadPoolExecutor
from math import ceil, floor
from urllib.parse import urlencode

import numpy as np
import rasterio
from rasterio.transform import from_bounds as bounds_transform
from rasterio.windows import Window, from_bounds

from .catalogue import elevation_sources
from .location import frame_lonlat


WALES = elevation_sources()["wales-lidar"]
USGS = elevation_sources()["usgs-3dep"]


def has_usgs_provider(frame):
    lon, lat = frame_lonlat(frame)
    west, south, east, north = USGS["search_bounds"]
    return west <= lon <= east and south <= lat <= north


def download_usgs(frame, directory, fetch, progress):
    return download_image_server("usgs", USGS, frame, directory, fetch, progress)


def download_image_server(key, provider, frame, directory, fetch, progress):
    metadata = {}
    epsg = frame.crs.partition(":")[2]
    size = 2048

    def fetch_tile(tile):
        row, col, bounds = tile
        params = {"bbox": ",".join(map(str, bounds)), "bboxSR": epsg, "imageSR": epsg,
                            "size": f"{size},{size}", "format": "tiff", "pixelType": "F32",
                            "interpolation": "RSP_BilinearInterpolation", "f": "image"}
        if raster_function := provider.get("raster_function"):
            params["renderingRule"] = json.dumps({"rasterFunction": raster_function})
        with rasterio.MemoryFile(fetch(f"{provider['endpoint']}/exportImage?{urlencode(params)}")) as memory, memory.open() as source:
            if (source.count != 1 or source.crs != frame.crs or source.shape != (size, size)
                    or not np.allclose(source.bounds, bounds, rtol=0, atol=.03)):
                raise ValueError("Unexpected elevation format or bounds")
            return row, col, source.read(1, masked=True).filled(np.nan).astype("float32")

    errors = []
    for kind in ("playable", "world"):
        west, south, east, north = frame.grid(kind).bounds
        middle_x = (west+east)/2
        middle_y = (north+south)/2
        parts = [(row, col, (left, bottom, right, top))
                 for row, (bottom, top) in enumerate(((middle_y, north), (south, middle_y)))
                 for col, (left, right) in enumerate(((west, middle_x), (middle_x, east)))]
        path = directory / f"{key}-{kind}.tif"
        transform = bounds_transform(west, south, east, north, 2*size, 2*size)
        valid = False
        try:
            with ThreadPoolExecutor(max_workers=4) as executor, rasterio.open(
                path, "w", driver="GTiff", width=2*size, height=2*size, count=1, dtype="float32",
                nodata=np.nan, crs=frame.crs, transform=transform, tiled=True, compress="deflate", predictor=3
            ) as output:
                for number, (row, col, data) in enumerate(executor.map(fetch_tile, parts), 1):
                    valid |= np.isfinite(data).any()
                    if kind == "playable" and (row, col) == (1, 1):
                        metadata["survey_centre_covered"] = bool(np.isfinite(data[0, 0]))
                    output.write(data, 1, window=Window(col*size, row*size, size, size))
                    progress(f"{provider['name']} elevation for {kind} terrain {number}/{len(parts)}…")
                output.set_band_unit(1, "m")
        except (OSError, ValueError, rasterio.errors.RasterioError) as error:
            errors.append(f"{kind}: {error}")
            path.unlink(missing_ok=True)
            continue
        if valid:
            metadata[f"survey_{kind}"] = path.name
        else:
            path.unlink()
    if metadata.get("survey_playable") or metadata.get("survey_world"):
        metadata["regional_attribution"] = provider["attribution"]
    if errors:
        metadata["error"] = "; ".join(errors)
    return metadata


def has_regional_provider(frame):
    if frame.crs != WALES["search_crs"]:
        return False
    w, s, e, n = frame.grid("playable").bounds
    west, south, east, north = WALES["search_bounds"]
    return w < east and e > west and s < north and n > south


def frame_identity(frame):
    return frame.crs, frame.centre_easting, frame.centre_northing


def survey_window(src, bounds):
    window = from_bounds(*bounds, src.transform)
    x0 = max(0, floor(window.col_off))
    y0 = max(0, floor(window.row_off))
    x1 = min(src.width, ceil(window.col_off + window.width))
    y1 = min(src.height, ceil(window.row_off + window.height))
    if x1 <= x0 or y1 <= y0:
        return None
    return Window(x0, y0, x1-x0, y1-y0)


def download_regional(frame, directory, check_cancel, progress):
    result = {}
    for kind, overview in (("playable", {}), ("world", {"overview_level": 2})):
        check_cancel()
        progress(f"Reading Welsh LiDAR for {kind} terrain…")
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="20",
                          GDAL_HTTP_MAX_RETRY="2"), rasterio.open(WALES["endpoint"], **overview) as source:
            if source.crs != WALES["search_crs"] or source.dtypes != ("float32",) or source.nodata != -9999:
                raise ValueError("Unexpected Welsh LiDAR format")
            window = survey_window(source, frame.grid(kind).bounds)
            if window is None:
                continue
            path = directory / f"wales-{kind}.tif"
            measured = False
            with rasterio.open(path, "w", driver="GTiff", width=int(window.width), height=int(window.height),
                               count=1, dtype="float32", nodata=source.nodata, crs=source.crs,
                               transform=source.window_transform(window), tiled=True, compress="deflate",
                               predictor=3) as output:
                for offset in range(0, int(window.height), 512):
                    check_cancel()
                    height = min(512, int(window.height)-offset)
                    block = Window(window.col_off, window.row_off+offset, window.width, height)
                    values = source.read(1, window=block, masked=True)
                    measured |= values.count() > 0
                    output.write(values.filled(source.nodata), 1, window=Window(0, offset, window.width, height))
                output.set_band_unit(1, "m")
            if measured:
                result[f"survey_{kind}"] = path.name
            else:
                path.unlink()
    if result:
        result["regional_attribution"] = WALES["attribution"]
    # Distinguish a successful coverage check from a provider failure.
    result["regional_frame"] = frame_identity(frame)
    return result
