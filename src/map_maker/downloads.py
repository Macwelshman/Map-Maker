"""Fetch selected-area terrain and OpenStreetMap tracing data."""

import codecs
import gzip
import io
import json
import ssl
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from datetime import date
from functools import cache as memoise
from hashlib import sha256
from math import floor, pi
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import certifi
import mapbox_vector_tile
import numpy as np
import rasterio
import shapefile
from PIL import Image
from rasterio.transform import from_origin
from rasterio.warp import transform
from shapely import make_valid, orient_polygons
from shapely.affinity import affine_transform
from shapely.geometry import box, mapping, shape

from .catalogue import elevation_sources
from .location import frame_lonlat, mercator_point
from .regional import (download_image_server, download_regional, download_usgs, frame_identity,
                       has_regional_provider, has_usgs_provider)
from .regional_rasters import download_rasters, geographic_bounds, intersects
from .sources import MapSources


# Initialize Python's hostname codec before Qt or the tile pool starts a network worker.
codecs.lookup("idna")

HALF_WORLD = 6378137 * pi
MAPZEN = elevation_sources()["mapzen"]
TERRAIN_URL = MAPZEN["endpoint"]
TERRAIN_CREDIT = MAPZEN["attribution"]
VECTOR_INDEX = "https://tiles.openfreemap.org/planet"
VECTOR_CREDIT = ("OpenFreeMap · © OpenMapTiles · © OpenStreetMap contributors, ODbL. "
                 "https://www.openstreetmap.org/copyright")
ROAD_CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary", "minor", "service", "residential",
                "unclassified", "living_street", "track", "path"}
SHAPE_TYPES = {"roads": shapefile.POLYLINE, "water_lines": shapefile.POLYLINE,
               "water_polygons": shapefile.POLYGON, "tidal": shapefile.POLYGON}


class DownloadCancelled(Exception):
    pass


def check_cancel(cancelled):
    if cancelled.is_set():
        raise DownloadCancelled()


def frame_tiles(frame, kind, zoom):
    """Tile indices with unwrapped x, so frames at ±180° stay contiguous."""
    west, south, east, north = frame.grid(kind).bounds
    x, y = zip(*[(x, b) for x in np.linspace(west, east, 17) for b in (north, south)],
               *[(a, y) for y in np.linspace(south, north, 17) for a in (west, east)])
    lon, lat = transform(frame.crs, "EPSG:4326", x, y)
    if max(lat) > 85 or min(lat) < -85:
        raise ValueError("Automatic data requires a frame within 85° of the equator. Attach local files for polar areas.")
    centre_x, _ = mercator_point(*frame_lonlat(frame))
    projected = [mercator_point(a, b) for a, b in zip(lon, lat)]
    number = 2**zoom
    xs = [centre_x + (x-centre_x+.5) % 1 - .5 for x, _ in projected]
    ys = [y for _, y in projected]
    return range(floor(min(xs)*number), floor(max(xs)*number)+1), range(floor(min(ys)*number), floor(max(ys)*number)+1)


def bounded_tiles(frame, kind, zoom):
    xs, ys = frame_tiles(frame, kind, zoom)
    while len(xs) * len(ys) > 128:
        zoom -= 1
        xs, ys = frame_tiles(frame, kind, zoom)
    return zoom, xs, ys


@memoise
def tls_context():
    return ssl.create_default_context(cafile=certifi.where())


def fetch(url, cancelled, *, empty_tile=False, timeout=12):
    request = Request(url, headers={"User-Agent": "Macwelshman-MapMaker/0.2 (Map Maker desktop)"})
    for attempt in range(2):
        check_cancel(cancelled)
        try:
            with urlopen(request, timeout=timeout, context=tls_context()) as response:
                data = response.read()
                return gzip.decompress(data) if data.startswith(b"\x1f\x8b") else data
        except HTTPError as error:
            if empty_tile and error.code == 404:
                return b""
            if attempt or error.code < 500:
                raise
        except (URLError, TimeoutError):
            if attempt:
                raise
    raise RuntimeError("No response from map data provider")


def tiles(url, zoom, xs, ys, cancelled, progress, label, *, empty_tiles=False):
    coords = [(x, y) for y in ys for x in xs]
    number = 2**zoom

    def get_tile(coordinates):
        x, y = coordinates
        return fetch(url.format(z=zoom, x=x % number, y=y), cancelled, empty_tile=empty_tiles)

    with ThreadPoolExecutor(max_workers=8) as pool:
        pending = {pool.submit(get_tile, coord): coord for coord in coords}
        try:
            for index, future in enumerate(as_completed(pending), 1):
                check_cancel(cancelled)
                x, y = pending[future]
                data = future.result()
                if index == 1 or index % 8 == 0 or index == len(coords):
                    progress(f"{label} {index}/{len(coords)}…")
                yield x, y, data
        finally:
            for future in pending:
                future.cancel()


def decode_terrarium(data):
    with Image.open(io.BytesIO(data)) as image:
        rgb = np.asarray(image.convert("RGB"), dtype="float32")
    red, green, blue = np.moveaxis(rgb, -1, 0)
    return red * 256 + green + blue / 256 - 32768


def terrain_download(frame, directory, cancelled, progress, *, kind="world", max_zoom=12, filename="terrain.tif"):
    zoom, xs, ys = bounded_tiles(frame, kind, max_zoom)
    number = 2**zoom
    tile_size = HALF_WORLD * 2 / number
    values = np.empty((256*len(ys), 256*len(xs)), dtype="float32")
    for x, y, data in tiles(TERRAIN_URL, zoom, xs, ys, cancelled, progress, "Terrain tiles"):
        row, col = (y-ys.start)*256, (x-xs.start)*256
        values[row:row+256, col:col+256] = decode_terrarium(data)
    crs = "EPSG:3857"
    left = -HALF_WORLD + xs.start * tile_size
    if xs.start < 0 or xs.stop > number:
        # Centre the source projection on the antimeridian so GDAL can
        # resample across the join without a gap between two source rasters.
        seam = 0 if xs.start < 0 else number
        left = (xs.start - seam) * tile_size
        crs = "+proj=merc +a=6378137 +b=6378137 +lon_0=180 +units=m +nadgrids=@null +no_defs"
    transform_ = from_origin(left, HALF_WORLD - ys.start*tile_size, tile_size/256, tile_size/256)
    path = directory / filename
    with rasterio.open(path, "w", driver="GTiff", width=values.shape[1], height=values.shape[0], count=1,
                       dtype="float32", crs=crs, transform=transform_, compress="deflate", tiled=True) as out:
        out.write(values, 1)
        out.set_band_unit(1, "metre")
    return {"elevation": [path.name], "attribution": TERRAIN_CREDIT + f" Accessed {date.today()}. Zoom {zoom}.",
            "tile_zoom": zoom}


def tile_features(data, zoom, x, y):
    size = HALF_WORLD * 2 / (2**zoom)
    left, top = -HALF_WORLD+(x % (2**zoom))*size, HALF_WORLD-y*size
    tile_box = box(left, top-size, left+size, top)
    features = mapbox_vector_tile.decode(data, default_options={"y_coord_down": True})
    for layer in ("transportation", "waterway", "water"):
        tile_layer = features.get(layer)
        if not tile_layer:
            continue
        unit = size / tile_layer["extent"]
        for feature in tile_layer["features"]:
            category = feature["properties"].get("class", "")
            if layer == "transportation" and category not in ROAD_CLASSES:
                continue
            geometry = shape(feature["geometry"])
            if geometry.is_empty:
                continue
            if not geometry.is_valid:
                geometry = make_valid(geometry)
            geometry = affine_transform(geometry, (unit, 0, 0, -unit, left, top)).intersection(tile_box)
            if layer == "transportation":
                key = "roads"
            elif layer == "waterway":
                key = "water_lines"
            else:
                key = "tidal" if category in {"ocean", "sea", "strait"} else "water_polygons"
            yield key, category, geometry


def matching_parts(geometry, polygon):
    if geometry.is_empty:
        return
    if geometry.geom_type in (("Polygon", "MultiPolygon") if polygon else ("LineString", "MultiLineString")):
        yield orient_polygons(geometry, exterior_cw=True) if polygon else geometry
    elif geometry.geom_type == "GeometryCollection":
        for part in geometry.geoms:
            yield from matching_parts(part, polygon)


def vector_download(frame, directory, cancelled, progress):
    tile_index = json.loads(fetch(VECTOR_INDEX, cancelled))
    url = tile_index["tiles"][0]
    zoom, xs, ys = bounded_tiles(frame, "playable", min(14, int(tile_index["maxzoom"])))
    with ExitStack() as stack:
        writers = {}
        for key, kind in SHAPE_TYPES.items():
            writer = stack.enter_context(shapefile.Writer(directory / (key+".shp"), shapeType=kind))
            writer.field("fclass", "C", size=32)
            writers[key] = writer
        for x, y, data in tiles(url, zoom, xs, ys, cancelled, progress, "Road and water tiles", empty_tiles=True):
            if data:
                for key, category, geometry in tile_features(data, zoom, x, y):
                    for part in matching_parts(geometry, SHAPE_TYPES[key] == shapefile.POLYGON):
                        writers[key].shape(mapping(part))
                        writers[key].record(category)
        names = {key: f"{key}.shp" for key, writer in writers.items() if writer.shpNum}
    wkt = rasterio.crs.CRS.from_epsg(3857).to_wkt()
    for name in names.values():
        (directory / name).with_suffix(".prj").write_text(wkt)
    return {**names, "attribution": f"{VECTOR_CREDIT} Tile snapshot: {url}. Zoom {zoom}."}


def catalogue_providers(frame):
    bounds = geographic_bounds(frame.grid("playable"))
    for key, provider in elevation_sources().items():
        if key == "usgs-3dep" or provider.get("adapter") not in ("arcgis-image-server", "stac-items", "indexed-cog", "atom-cog"):
            continue
        search_areas = [provider["search_bounds"]]
        if alternate := provider.get("alternate_search_bounds"):
            search_areas.append(alternate)
        if any(intersects(area, selection) for area in search_areas for selection in bounds):
            yield key, provider


def detail_cache_folder(frame):
    # Existing global fallbacks in these regions predate the integrated surveys.
    keys = {key for key, _ in catalogue_providers(frame)}
    if "czechia-cuzk-dmr5g" in keys:
        return "regional-v4"
    return "regional-v3" if keys else "regional"


def download_detail(frame, directory, cancelled, progress):
    """Prefer measured regional terrain, with a finer global grid available everywhere."""
    errors = []
    metadata = {}

    def checked():
        check_cancel(cancelled)

    def load(url):
        return fetch(url, cancelled, timeout=35)

    if has_regional_provider(frame):
        providers = [("wales-lidar", elevation_sources()["wales-lidar"])]
    else:
        providers = list(catalogue_providers(frame))
        if has_usgs_provider(frame):
            providers.append(("usgs-3dep", elevation_sources()["usgs-3dep"]))
    for key, provider in providers:
        checked()
        try:
            if key == "wales-lidar":
                result = download_regional(frame, directory, checked, progress)
            elif key == "usgs-3dep":
                result = download_usgs(frame, directory, load, progress)
            elif provider["adapter"] == "arcgis-image-server":
                result = download_image_server(key, provider, frame, directory, load, progress)
            else:
                result = download_rasters(key, provider, frame, directory, load, checked, progress)
        except (OSError, ValueError, KeyError, TypeError, rasterio.errors.RasterioError) as error:
            errors.append(f"{provider['name']}: {error}")
            continue
        if error := result.pop("error", None):
            errors.append(f"{provider['name']}: {error}")
        # Prefer coverage at the selected centre when both services can reach the frame.
        # Keep both grids on one survey datum and use global terrain for gaps.
        centre_covered = result.pop("survey_centre_covered", True)
        if result.get("survey_playable"):
            if centre_covered or not metadata.get("survey_playable"):
                metadata = result
            if centre_covered:
                break
        elif result.get("survey_world") and not metadata:
            metadata = result

    if not metadata.get("survey_playable"):
        try:
            global_detail = terrain_download(frame, directory, cancelled, progress,
                                             kind="playable", max_zoom=14, filename="terrain-playable.tif")
        except (OSError, ValueError, rasterio.errors.RasterioError) as error:
            errors.append(f"Finer global terrain: {error}")
        else:
            metadata["survey_playable"] = global_detail["elevation"][0]
            global_credit = global_detail["attribution"] + " Native detail varies by location."
            metadata["regional_attribution"] = " ".join(
                credit for credit in (metadata.get("regional_attribution"), global_credit) if credit
            )
    metadata["regional_frame"] = frame_identity(frame)
    if errors:
        metadata["notice"] = "Regional survey unavailable (" + "; ".join(errors) + ")."
    return metadata


def read_source_manifest(directory):
    return json.loads((directory / "sources.json").read_text())


def download_sources(frame, cache, cancelled, progress):
    """Cache each provider independently so a retry can reuse successful work."""
    key = sha256(json.dumps(frame.to_project(), sort_keys=True).encode()).hexdigest()[:16]
    root = cache / "automatic-v2" / key
    root.mkdir(parents=True, exist_ok=True)
    absent = []
    attributes = []
    fields = {}
    providers = [("terrain", terrain_download), ("guides", vector_download), ("regional", download_detail)]
    for kind, callback in providers:
        check_cancel(cancelled)
        destination = root / (detail_cache_folder(frame) if kind == "regional" else kind)
        try:
            if kind == "regional" and destination.is_dir() and read_source_manifest(destination).get("notice"):
                # Older versions cached temporary failures in the normal directory.
                destination = destination.with_name(f"{destination.name}-recovered")
            if not destination.exists():
                with TemporaryDirectory(dir=root) as temporary:
                    package = Path(temporary) / "package"
                    package.mkdir()
                    metadata = callback(frame, package, cancelled, progress)
                    check_cancel(cancelled)
                    if kind == "regional" and metadata.get("notice"):
                        available = "-".join(kind for kind in ("playable", "world") if metadata.get(f"survey_{kind}"))
                        fallback = f"{destination.name}-fallback"
                        destination = destination.with_name(f"{fallback}-{available}" if available else fallback)
                        metadata.pop("regional_frame", None)
                    (package / "sources.json").write_text(json.dumps(metadata))
                    try:
                        package.rename(destination)
                    except OSError:
                        if not destination.is_dir():
                            raise
            metadata = read_source_manifest(destination)
            paths = MapSources.from_dict(metadata, destination)
            fields.update(paths.vectors())
            if paths.elevation:
                fields["elevation"] = paths.elevation
            if paths.attribution:
                attributes.append(paths.attribution)
            if metadata.get("notice"):
                absent.append(metadata["notice"])
            if kind == "regional":
                fields.update(survey_playable=paths.survey_playable, survey_world=paths.survey_world,
                              regional_attribution=paths.regional_attribution, regional_frame=paths.regional_frame)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, rasterio.errors.RasterioError) as error:
            absent.append(f"{kind.title()} unavailable ({error}).")
    downloaded = MapSources(**fields, attribution="\n".join(attributes))
    return downloaded, absent
