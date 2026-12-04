"""Cardiff world and general terrain presets with a shared vertical encoding."""

import json
from dataclasses import asdict, dataclass
from math import ceil, floor, log2
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject

from .frame import MapFrame
from .hydrology import PLAYABLE_EDGE_TRANSITION_METRES, BedSettings, condition_bed, water_bed_zones
from .sources import MapSources
from .terrain import ElevationGrid, Encoding, cs2_encoding, cs2_import_settings, encode_heightmap, fill_tidal_gaps, quantise_heightmap, warp_terrain


@dataclass(frozen=True)
class ExportRequest:
    cache: Path
    preset: str = "cs2"
    layers: tuple = ("terrain", "world")
    pixels: int = 4096
    format: str = "png"
    water_bed: BedSettings | None = None
    use_game_height_scale: bool = False
    sources: MapSources | None = None


def read_grid(path, grid):
    with rasterio.open(path) as src:
        if src.shape != grid.shape or src.crs != grid.crs or src.transform != Affine.from_gdal(*grid.transform):
            raise ValueError(f"Cached input does not match project frame: {path.name}")
        return src.read(1, masked=True)


def merge_world(wales, fallback, zones):
    measured = ~np.ma.getmaskarray(wales)
    has_fallback = ~np.ma.getmaskarray(fallback)
    # OS tidal polygons take priority over coarse heights. Beyond OS marine
    # mapping, retain surveyed OS land (including estuary islands).
    use_os = ~measured & has_fallback & ((zones == 0) | (zones == 3))
    tidal = ~measured & ~use_os & (zones != 0)
    if not (measured | use_os | tidal).all():
        raise ValueError("Unexplained world land gaps")
    values = np.full(zones.shape, -5.35, dtype="float32")
    values[use_os] = fallback.data[use_os]
    values[measured] = wales.data[measured]
    counts = {"welsh_lidar": int(measured.sum()), "os_terrain50": int(use_os.sum()),
              "estimated_tidal": int(tidal.sum()), "unexplained": 0}
    return values, counts


def insert_playable(world, playable):
    size = world.shape[0]
    if world.shape != playable.shape or world.shape != (size, size) or size % 8:
        raise ValueError("Expected equal square grids divisible by eight")
    width = size // 4
    start = (size - width) // 2
    world[start:start+width, start:start+width] = playable.reshape(width, 4, width, 4).mean(axis=(1, 3))


def shared_encoding(*arrays):
    low = min(float(a.min()) for a in arrays)
    high = max(float(a.max()) for a in arrays)
    offset = 16 * floor(low / 16)
    return Encoding(offset, 2 ** ceil(log2(max(1, high - offset))))


def export_project(project, request, destination):
    frame = MapFrame.from_project(json.loads(Path(project).read_text()))
    destination = Path(destination)
    layers = set(request.layers)
    if not layers or not layers <= {"terrain", "world"}:
        raise ValueError("Expected terrain or world")
    if request.preset == "cs2":
        if request.pixels != 4096 or request.format != "png":
            raise ValueError("CS2 requires 4096 pixel PNGs")
    elif request.preset != "general" or layers != {"terrain"} or request.pixels not in (1024,2048,4096,8192) or request.format not in ("png","tif"):
        raise ValueError("Invalid general terrain request")
    if request.use_game_height_scale and request.preset != "cs2":
        raise ValueError("The game default height scale option requires the Cities: Skylines II preset")
    if request.water_bed and request.preset != "cs2":
        raise ValueError("Water deepening is available only for the Cities: Skylines II preset")
    if destination.exists():
        raise FileExistsError(destination)
    cache = Path(request.cache)
    playable = frame.grid("playable")
    custom = request.sources
    playable_detail = {}
    world_detail = {}
    if custom is None:
        source = warp_terrain([cache / "welsh-dtm-window.tif"], playable)
        baseline = fill_tidal_gaps(source, read_grid(cache / "coast-zones.tif", playable).data, -5.35)
    else:
        baseline = custom.terrain_for(playable, detail_report=playable_detail)
    native = baseline.metres
    bed_report = {"mode": "baseline"}
    if request.water_bed:
        zones = water_bed_zones(cache, frame, custom)
        native = condition_bed(baseline, zones, request.water_bed, playable.transform[1]).metres
        difference = baseline.metres - native
        bed_report = {"mode": "estimated", "reference": "Existing elevation at each water pixel",
                      "settings": asdict(request.water_bed),
                      "playable_edge_transition_metres": PLAYABLE_EDGE_TRANSITION_METRES,
                      "changed_pixels": int(np.count_nonzero(difference)),
                      "maximum_lowering_metres": float(difference.max()),
                      "mask": "© OpenStreetMap contributors (ODbL) and OS VectorMap District (OGL v3.0).",
                      "protection": "25 m buffer around the mapped Cardiff Bay Barrage road."}
        if custom is not None:
            bed_report["mask"] = custom.metadata()
            bed_report["protection"] = "Imported protected shapes" if custom.barriers else "No protected shapes supplied"
    arrays = {"terrain": native}
    grids = {"terrain": playable}
    manifest = {"preset": request.preset, "layers": sorted(layers), "game_import": "pending"}
    if custom is None:
        manifest.update({"source_detail": "Playable baseline 3.5 m, aggregated from 1 m Welsh Government LiDAR.",
                "vertical_reference": "Working ODN interpretation, supported by NRW report 453 and local OS Terrain 50 comparison; source file omits vertical CRS.",
                "vertical_evidence": "https://cdn.naturalresources.wales/e3cee2t3/r4537_vol1_coastal-squeeze-methodology_final.pdf#page=87",
                "sources": ["Welsh Government LiDAR (Open Government Licence v3.0), https://datamap.gov.wales/maps/lidar-data-download/",
                            "Contains Ordnance Survey data © Crown copyright and database right 2026. OS VectorMap District, OGL v3.0."],
                "estimated_tidal_bed_metres": -5.35})
    else:
        manifest["sources"] = custom.metadata()
        manifest["vertical_reference"] = "Source elevations in metres. Inputs must use the same vertical datum."
    manifest["water_bed"] = bed_report
    if "world" in layers:
        grid = frame.grid("world")
        if custom is None:
            inputs = cache / "world"
            wales, fallback, zones = [read_grid(inputs / name, grid) for name in
                                      ("wales-14m.tif", "terrain50-14m.tif", "zones.tif")]
            world, manifest["world_coverage_before_centre_replacement"] = merge_world(wales, fallback, zones.data)
            manifest["sources"] += [
                "OS Terrain 50, May 2026 grid, OGL v3.0. Contains Ordnance Survey data © Crown copyright and database right 2026.",
                "Natural Earth 1:10m ocean, public domain, https://www.naturalearthdata.com/"]
            manifest["world_source_detail"] = ("Welsh DTM ~8 m overview averaged to 14 m. OS 50 m fallback bilinearly resampled. "
                                               "Ocean interior more than 500 m inside Natural Earth shoreline used only where OS elevation and tidal mapping both end.")
        else:
            world = custom.terrain_for(grid, kind="world", detail_report=world_detail).metres
        insert_playable(world, native)
        arrays["world"], grids["world"] = world, grid
        manifest["world_centre"] = "World rows and columns [1536,2560) are 4 by 4 means of the playable samples before encoding."
    elif request.pixels != 4096:
        grid = frame.grid("playable", request.pixels)
        result = np.empty(grid.shape, dtype="float32")
        reproject(native,result,src_transform=Affine.from_gdal(*playable.transform),src_crs=playable.crs,
                  dst_transform=Affine.from_gdal(*grid.transform),dst_crs=grid.crs,
                  resampling=Resampling.average if request.pixels < 4096 else Resampling.bilinear)
        arrays["terrain"], grids["terrain"] = result,grid
    if playable_detail or world_detail:
        manifest["elevation_coverage"] = {kind: report for kind, report in (
            ("playable", playable_detail), ("world_before_playable_replacement", world_detail)
        ) if report}
        manifest["vertical_reference"] = ("Finer elevation and global fallback heights in source metres. "
                                          "Local datum compatibility was estimated from overlap.")
    encoder = cs2_encoding if request.use_game_height_scale else shared_encoding
    encoding = encoder(*arrays.values())
    manifest["encoding"] = asdict(encoding)
    if request.preset == "cs2":
        manifest["cs2_import"] = cs2_import_settings(encoding)
    manifest["grids"] = {k: asdict(grids[k]) for k in layers}
    manifest["peak_memory_estimate_MiB"] = ceil((4096**2 * (28 if "world" in layers else 12) + request.pixels**2 * 30)/2**20)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        folder = Path(temp) / "package"
        folder.mkdir()
        for kind in sorted(layers):
            a, g = arrays[kind], grids[kind]
            name = "Heightmap" if kind == "terrain" else "Worldmap"
            if custom is None:
                name = f"Cardiff_{name}"
            if request.format == "png":
                path = encode_heightmap(ElevationGrid(a,np.isfinite(a)), encoding, folder / (name+".png"))
                with Image.open(path) as image:
                    samples = np.asarray(image)
                    if samples.shape != g.shape or samples.dtype != np.uint16:
                        raise ValueError("Unexpected PNG grid or sample type")
                    error = np.max(np.abs(samples.astype("float64")*(encoding.span_metres/65535)+encoding.min_metres-a))
                    if error > encoding.span_metres/131070 + 1e-10:
                        raise ValueError("PNG readback failed")
                manifest.setdefault("max_decode_error_metres", {})[kind] = float(error)
            else:
                with rasterio.open(folder / (name+".tif"), "w", driver="GTiff", count=1, width=g.shape[1],
                                   height=g.shape[0],dtype="uint16",crs=g.crs,transform=Affine.from_gdal(*g.transform),
                                   compress="deflate", tiled=True) as dst:
                    dst.write(quantise_heightmap(ElevationGrid(a, np.isfinite(a)), encoding), 1)
                    dst.scales = (encoding.span_metres / 65535,)
                    dst.offsets = (encoding.min_metres,)
                    dst.set_band_unit(1, "m")
                manifest["tiff_samples"] = "UInt16 with band scale and offset to decode signed metres"
        (folder / "manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
        folder.rename(destination)
    return manifest
