"""Build the two Stage 2 inputs from the locked Cardiff project (run from project root)."""

import hashlib
import io
import json
import shutil
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import rasterio
import shapefile
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.windows import Window, from_bounds

from map_maker.frame import MapFrame


CACHE = Path("cache/cardiff")
DTM = "https://dmwproductionblob.blob.core.windows.net/cogs/lidar/wales_dtm_32bit_cog.tif"
OS_PRODUCT = "https://api.os.uk/downloads/v1/products/VectorMapDistrict/downloads?area=ST"
OS_MD5 = "20e81cda13fbaa8746782df3a71e2afb"


def cache_survey(grid):
    path = CACHE / "welsh-dtm-window.tif"
    if path.exists():
        with rasterio.open(path) as src:
            if tuple(src.bounds) == grid.bounds and src.res == (1, 1) and src.crs == grid.crs:
                return
        raise ValueError("Cached terrain does not match the frame")
    partial = path.with_suffix(".tif.part")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3"), rasterio.open(DTM) as src:
        if src.crs != grid.crs or src.res != (1, 1) or src.dtypes != ("float32",) or src.nodata != -9999:
            raise ValueError("Unexpected Welsh Government DTM metadata")
        window = from_bounds(*grid.bounds, src.transform)
        with rasterio.open(partial, "w", driver="GTiff", width=int(window.width), height=int(window.height),
                           count=1, dtype="float32", nodata=src.nodata, transform=src.window_transform(window),
                           crs=src.crs, tiled=True, compress="deflate", predictor=3) as dst:
            for row in range(0, dst.height, 512):
                height = min(512, dst.height - row)
                block = Window(window.col_off, window.row_off + row, dst.width, height)
                dst.write(src.read(1, window=block), 1, window=Window(0, row, dst.width, height))
    partial.replace(path)


def cache_zones(grid):
    archive = CACHE / "vmdvec_st.zip"
    if not archive.exists():
        with urlopen(OS_PRODUCT) as response:
            item = next(x for x in json.load(response) if x["format"] == "ESRI® Shapefile")
        if item["md5"] != OS_MD5:
            raise ValueError("OS has revised this product. Review the new shoreline before updating the cache.")
        partial = archive.with_suffix(".zip.part")
        with urlopen(item["url"]) as response, partial.open("wb") as target:
            shutil.copyfileobj(response, target)
        partial.replace(archive)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "md5").hexdigest() != OS_MD5:
            raise ValueError("OS shoreline archive checksum mismatch")
    shapes = []
    with ZipFile(archive) as z:
        for value, layer in [(1, "TidalWater"), (2, "Foreshore")]:
            name = next(n for n in z.namelist() if n.endswith(f"_{layer}.shp"))
            prj = z.read(name[:-3] + "prj").decode()
            if rasterio.crs.CRS.from_wkt(prj) != grid.crs:
                raise ValueError("Unexpected OS shoreline CRS")
            with shapefile.Reader(shp=io.BytesIO(z.read(name)), shx=io.BytesIO(z.read(name[:-3] + "shx"))) as reader:
                shapes.extend((s.__geo_interface__, value) for s in reader.iterShapes(bbox=grid.bounds))
    transform = Affine.from_gdal(*grid.transform)
    mask = rasterize(shapes, out_shape=grid.shape, transform=transform, dtype="uint8")
    partial = CACHE / "coast-zones.tif.part"
    with rasterio.open(partial, "w", driver="GTiff", dtype="uint8", width=grid.shape[1], height=grid.shape[0],
                       count=1, transform=transform, crs=grid.crs, compress="deflate") as dst:
        dst.write(mask, 1)
    partial.replace(CACHE / "coast-zones.tif")


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    grid = MapFrame.from_project(json.loads(Path("examples/cardiff/project.json").read_text())).grid("playable")
    cache_survey(grid)
    cache_zones(grid)
