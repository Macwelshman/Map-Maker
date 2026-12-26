"""World and general terrain presets with a shared vertical encoding."""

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
from .hydrology import (PLAYABLE_EDGE_TRANSITION_METRES, BedSettings, condition_bed,
                        condition_bed_world, protected_shapes, sea_level_estimate, water_bed_zones)
from .sources import MapSources
from .terrain import ElevationGrid, Encoding, cs2_encoding, cs2_import_settings, encode_heightmap, quantise_heightmap


@dataclass(frozen=True)
class ExportRequest:
    preset: str = "cs2"
    layers: tuple = ("terrain", "world")
    pixels: int = 4096
    format: str = "png"
    water_bed: BedSettings | None = None
    use_game_height_scale: bool = False
    sources: MapSources | None = None


def playable_centre(size):
    """Rows and columns of the playable insert inside an equal-sized world grid."""
    width = size // 4
    start = (size - width) // 2
    return start, start + width


def insert_playable(world, playable):
    size = world.shape[0]
    if world.shape != playable.shape or world.shape != (size, size) or size % 8:
        raise ValueError("Expected equal square grids divisible by eight")
    start, stop = playable_centre(size)
    width = stop - start
    world[start:stop, start:stop] = playable.reshape(width, 4, width, 4).mean(axis=(1, 3))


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
    custom = request.sources
    if custom is None:
        raise ValueError("Attach elevation sources to export terrain for this project.")
    playable = frame.grid("playable")
    playable_detail = {}
    world_detail = {}
    baseline = custom.terrain_for(playable, detail_report=playable_detail)
    native = baseline.metres
    bed_report = {"mode": "baseline"}
    if request.water_bed:
        zones = water_bed_zones(frame, custom)
        sea_level = sea_level_estimate(baseline.metres, zones)
        native = condition_bed(baseline, zones, request.water_bed, playable.transform[1]).metres
        difference = baseline.metres - native
        bed_report = {"mode": "estimated", "reference": "Existing elevation at each water pixel",
                      "settings": asdict(request.water_bed),
                      "playable_edge_transition_metres": PLAYABLE_EDGE_TRANSITION_METRES,
                      "changed_pixels": int(np.count_nonzero(difference)),
                      "maximum_lowering_metres": float(difference.max()),
                      "mask": custom.metadata(),
                      "protection": "Imported protected shapes" if custom.barriers else "No protected shapes supplied"}
    arrays = {"terrain": native}
    grids = {"terrain": playable}
    manifest = {"preset": request.preset, "layers": sorted(layers), "game_import": "pending",
                "sources": custom.metadata(),
                "vertical_reference": "Source elevations in metres. Inputs must use the same vertical datum."}
    manifest["water_bed"] = bed_report
    if "world" in layers:
        grid = frame.grid("world")
        world_source = custom.terrain_for(grid, kind="world", detail_report=world_detail)
        world = world_source
        if request.water_bed:
            zones = water_bed_zones(frame, custom, kind="world")
            protected = protected_shapes(frame, custom, kind="world")
            world = condition_bed_world(world_source, zones, request.water_bed, grid.transform[1],
                                         centre=playable_centre(grid.shape[0]),
                                         sea_level=sea_level, protected=protected)
            difference = world_source.metres - world.metres
            bed_report["world_changed_pixels"] = int(np.count_nonzero(difference))
            bed_report["world_maximum_lowering_metres"] = float(difference.max())
            bed_report["world_sea_level_metres"] = sea_level
            bed_report["world_coverage"] = ("Deepened across the world grid; the ring's own water below the "
                                             "estimated sea level joins the cut, and the centre keeps the "
                                             "conditioned playable samples.")
        insert_playable(world.metres, native)
        arrays["world"], grids["world"] = world.metres, grid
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
