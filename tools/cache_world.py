"""Prepare the Cardiff world grid from the national LiDAR overview and OS OpenData."""

import io
import json
import shutil
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import fiona
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import Affine, from_origin
from rasterio.warp import reproject, Resampling

from cache_cardiff import CACHE, DTM
from map_maker.frame import MapFrame

WORLD = CACHE / "world"
SQUARES = {"SS": (200000, 100000), "ST": (300000, 100000),
           "SN": (200000, 200000), "SO": (300000, 200000)}


def write_grid(path, values, grid, nodata=None):
    with rasterio.open(path, "w", driver="GTiff", width=grid.shape[1], height=grid.shape[0],
                       count=1, dtype=values.dtype, crs=grid.crs, transform=Affine.from_gdal(*grid.transform),
                       compress="deflate", tiled=True, nodata=nodata) as dst:
        dst.write(values, 1)


def os_archive(product, area, format_name, path):
    import hashlib
    import shutil
    root = f"https://api.os.uk/downloads/v1/products/{product}/downloads?area={area}"
    with urlopen(root) as r:
        item = next(x for x in json.load(r) if x["format"] == format_name)
    if not path.exists():
        part = path.with_suffix(".part")
        with urlopen(item["url"]) as response, part.open("wb") as f:
            shutil.copyfileobj(response, f)
        part.replace(path)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "md5").hexdigest() != item["md5"]:
            raise ValueError(f"Archive differs from OS catalogue: {path}")
    return item


def main():
    WORLD.mkdir(parents=True, exist_ok=True)
    g = MapFrame.from_project(json.loads(Path("examples/cardiff/project.json").read_text())).grid("world")
    tf = Affine.from_gdal(*g.transform)
    path = WORLD / "wales-14m.tif"
    if not path.exists():
        vals = np.full(g.shape, -9999, dtype="float32")
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open(DTM, overview_level=2) as src:
            reproject(rasterio.band(src, 1), vals, dst_transform=tf, dst_crs=g.crs, dst_nodata=-9999,
                      resampling=Resampling.average)
        write_grid(path, vals, g, -9999)
    archives = []
    shapes = []
    for zone in SQUARES:
        z = CACHE / "vmdvec_st.zip" if zone == "ST" else WORLD / f"vmdvec_{zone}.zip"
        archives.append(os_archive("VectorMapDistrict", zone, "ESRI® Shapefile", z))
        with ZipFile(z) as archive:
            for key, layer in ((1, "TidalWater"), (2, "Foreshore")):
                names = [n for n in archive.namelist() if n.endswith(f"_{layer}.shp")]
                for name in names:
                    with fiona.open(f"zip://{z.resolve()}!{name}") as src:
                        if src.crs.to_epsg() != 27700:
                            raise ValueError("Unexpected tidal polygon CRS")
                        shapes.extend((f.geometry, key) for f in src.filter(bbox=g.bounds))
    # VMD polygons stop at the edges of some offshore map sheets. A conservative
    # interior of the Natural Earth ocean supplies context beyond those sheets.
    from shapely.geometry import box, shape
    from shapely.ops import transform as project_shape
    from pyproj import Transformer
    ocean_path = WORLD / "ne_10m_ocean.zip"
    if not ocean_path.exists():
        with urlopen("https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_ocean.zip") as response, ocean_path.open("wb") as f:
            shutil.copyfileobj(response, f)
    interior = []
    to_bng = Transformer.from_crs(4326, g.crs, always_xy=True)
    with fiona.open(f"zip://{ocean_path.resolve()}") as ocean:
        for f in ocean.filter(bbox=(-5, 50, -2, 53)):
            clipped = shape(f.geometry).intersection(box(-5, 50, -2, 53))
            if not clipped.is_empty:
                interior.append((project_shape(to_bng.transform, clipped).buffer(-500), 3))
    write_grid(WORLD / "zones.tif", rasterize(interior + sorted(shapes, key=lambda x:x[1]),
               out_shape=g.shape, transform=tf, dtype="uint8"), g)
    z = WORLD / "terrain50.zip"
    archives.append(os_archive("Terrain50", "GB", "ASCII Grid and GML (Grid)", z))
    west,south,east,north = g.bounds
    x0,y0 = int(west//10000)*10000,int(np.ceil(north/10000))*10000
    mosaic = np.full(((y0-int(south//10000)*10000)//50,(int(np.ceil(east/10000))*10000-x0)//50), -9999, dtype="float32")
    with ZipFile(z) as archive:
        for name in archive.namelist():
            code = Path(name).name[:4].upper()
            if code[:2] not in SQUARES or not code[2:].isdigit() or not name.endswith(".zip"):
                continue
            ox,oy = SQUARES[code[:2]]
            x,y = ox+int(code[2])*10000,oy+int(code[3])*10000
            if x>=east or x+10000<=west or y>=north or y+10000<=south:
                continue
            with ZipFile(io.BytesIO(archive.read(name))) as tile:
                with rasterio.MemoryFile(tile.read(f"{code}.asc")) as mem, mem.open() as src:
                    row,col=(y0-y-10000)//50,(x-x0)//50
                    mosaic[row:row+200,col:col+200]=src.read(1,masked=True).filled(-9999)
    result=np.empty(g.shape,dtype="float32")
    reproject(mosaic,result,src_transform=from_origin(x0,y0,50,50),src_crs=g.crs,src_nodata=-9999,
              dst_transform=tf,dst_crs=g.crs,dst_nodata=-9999,resampling=Resampling.bilinear)
    write_grid(WORLD / "terrain50-14m.tif",result,g,-9999)
    (WORLD / "os-archives.json").write_text(json.dumps(archives,indent=2)+"\n")


if __name__ == "__main__":
    main()
