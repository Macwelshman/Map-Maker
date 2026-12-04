"""Find regional bare-earth rasters and crop them to the selected grids."""

import json
from functools import cache
from importlib.resources import files
from urllib.parse import urlencode, urljoin, urlsplit
from xml.etree import ElementTree

import rasterio
from rasterio.transform import Affine
from rasterio.windows import Window
from rasterio.warp import transform_bounds

from .terrain import warp_terrain


def intersects(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def geographic_bounds(grid):
    bounds = transform_bounds(grid.crs, "EPSG:4326", *grid.bounds)
    if bounds[0] > bounds[2]:
        return [(bounds[0], bounds[1], 180, bounds[3]), (-180, bounds[1], bounds[2], bounds[3])]
    return [bounds]


def stac_assets(provider, bounds, fetch):
    assets = []
    for collection in provider["collections"]:
        url = f"{provider['endpoint']}/{collection}/items?"
        url += urlencode({"bbox": ",".join(map(str, bounds)), "limit": 100})
        origin = urlsplit(url).netloc
        seen = set()
        while url:
            if (url in seen or len(seen) >= 20 or urlsplit(url).scheme != "https"
                    or urlsplit(url).netloc != origin):
                raise ValueError("Unexpected regional catalogue pagination")
            seen.add(url)
            page = json.loads(fetch(url))
            if not isinstance(page.get("features"), list):
                raise ValueError("Regional catalogue returned an invalid STAC response")
            for feature in page["features"]:
                asset = feature.get("assets", {}).get(provider["asset"], {}).get("href")
                if asset:
                    href = urljoin(url, asset)
                    if urlsplit(href).scheme != "https":
                        raise ValueError("Regional catalogue asset must use HTTPS")
                    assets.append(href)
            next_link = next((link["href"] for link in page.get("links", []) if link.get("rel") == "next"), "")
            url = urljoin(url, next_link) if next_link else ""
    return list(dict.fromkeys(assets))


@cache
def tile_index(name):
    resource = files("map_maker").joinpath(name)
    return json.loads(resource.read_text(encoding="utf-8"))["tiles"]


def atom_index(url, fetch):
    try:
        root = ElementTree.fromstring(fetch(url))
    except ElementTree.ParseError as error:
        raise ValueError("Regional catalogue returned an invalid Atom feed") from error
    tiles = []
    for link in root.findall(".//{http://www.w3.org/2005/Atom}link"):
        if link.get("type") != "image/tiff" or not link.get("bbox") or not link.get("href"):
            continue
        bounds = tuple(map(float, link.get("bbox").split()))
        href = urljoin(url, link.get("href"))
        if len(bounds) == 4 and urlsplit(href).scheme == "https":
            tiles.append((bounds, href))
    if not tiles:
        raise ValueError("Regional Atom feed contains no elevation tiles")
    return tiles


def write_mosaic(assets, grid, output, check_cancel, tile_progress=None):
    def checked_assets():
        for index, asset in enumerate(assets, 1):
            check_cancel()
            if tile_progress is not None:
                tile_progress(index)
            yield asset

    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="20",
                      GDAL_HTTP_MAX_RETRY="2"):
        result = warp_terrain(checked_assets(), grid, use_overviews=True)
    check_cancel()
    if not result.valid.any():
        return False
    with rasterio.open(output, "w", driver="GTiff", count=1, height=grid.shape[0], width=grid.shape[1],
                       crs=grid.crs, transform=Affine.from_gdal(*grid.transform), dtype="float32",
                       nodata=float("nan"), tiled=True, compress="deflate", predictor=3) as raster:
        raster.write(result.metres, 1)
        raster.set_band_unit(1, "m")
    return True


def download_rasters(key, provider, frame, directory, fetch, check_cancel, progress):
    metadata = {}
    tile_assets = None
    if provider["adapter"] == "indexed-cog":
        tile_assets = [(bounds, urljoin(provider["endpoint"], href))
                       for bounds, href in tile_index(provider["index"]).values()]
    elif provider["adapter"] == "atom-cog":
        tile_assets = atom_index(provider["endpoint"], fetch)
    failures = []
    world_used_global = False
    for kind in ("playable", "world"):
        check_cancel()
        grid = frame.grid(kind)
        progress(f"Checking {provider['name']} for {kind} terrain…")
        try:
            assets = []
            for bounds in geographic_bounds(grid):
                if tile_assets is None:
                    assets.extend(stac_assets(provider, bounds, fetch))
                else:
                    assets.extend(href for extent, href in tile_assets if intersects(extent, bounds))
            assets = tuple(dict.fromkeys(assets))
            if not assets:
                continue
            if kind == "world" and len(assets) > provider.get("world_tile_limit", len(assets)):
                progress(f"Using global terrain around the playable area ({len(assets)} regional world tiles).")
                world_used_global = True
                continue
            path = directory / f"{key}-{kind}.tif"

            def show_tile(index):
                progress(f"Reading {provider['name']} for {kind} terrain · tile {index}/{len(assets)}…")

            if write_mosaic(assets, grid, path, check_cancel, show_tile):
                metadata[f"survey_{kind}"] = path.name
                if kind == "playable":
                    row, col = (value // 2 for value in grid.shape)
                    with rasterio.open(path) as raster:
                        center = raster.read(1, window=Window(col, row, 1, 1), masked=True)
                        metadata["survey_centre_covered"] = bool(center.count())
        except (OSError, ValueError, rasterio.errors.RasterioError) as error:
            failures.append(f"{kind}: {error}")
    if metadata:
        metadata["regional_attribution"] = provider["attribution"]
        if world_used_global:
            metadata["regional_attribution"] += " Regional terrain used in the playable area. Global terrain used around it."
    if failures:
        metadata["error"] = "; ".join(failures)
    return metadata
