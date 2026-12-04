"""Generate the Stage 2 Cardiff package from its cached survey and tidal mask."""

import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import Affine

from .frame import MapFrame
from .terrain import Encoding, cs2_encoding, cs2_import_settings, encode_heightmap, fill_tidal_gaps, warp_terrain


def export_cardiff(project: Path, cache: Path, destination: Path, *, use_game_height_scale=False):
    frame = MapFrame.from_project(json.loads(project.read_text()))
    grid = frame.grid("playable")
    with rasterio.open(cache / "coast-zones.tif") as mask:
        if mask.shape != grid.shape or mask.crs != grid.crs or mask.transform != Affine.from_gdal(*grid.transform):
            raise ValueError("Tidal mask must match the project frame exactly")
        zones = mask.read(1)
    source = warp_terrain([cache / "welsh-dtm-window.tif"], grid)
    missing = ~source.valid
    terrain = fill_tidal_gaps(source, zones, -5.35)
    encoding = cs2_encoding(terrain.metres) if use_game_height_scale else Encoding(-16, 512)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(f"Choose a new output folder: {destination}")
    with TemporaryDirectory(dir=destination.parent) as temp:
        package = Path(temp) / "Cardiff"
        package.mkdir()
        png = encode_heightmap(terrain, encoding, package / "Cardiff_Heightmap.png")
        with rasterio.open(png) as readback:
            if (readback.count, readback.shape, readback.dtypes) != (1, grid.shape, ("uint16",)):
                raise ValueError("Heightmap failed its PNG format check")
            decoded = encoding.min_metres + readback.read(1).astype("float64") * (encoding.span_metres / 65535)
            error = float(np.abs(decoded - terrain.metres).max())
            if error > encoding.span_metres / 131070 + 1e-10:
                raise ValueError("Heightmap failed its precision check")
        coverage = np.where(missing, zones, 0).astype("uint8")
        img = Image.fromarray(coverage).convert("P")
        img.putpalette([150, 157, 124, 49, 107, 150, 230, 174, 78])
        img.save(package / "Cardiff_Coverage.png")
        # Rows increase southward. Light comes from the northwest at 45 degrees.
        south, east = np.gradient(terrain.metres, grid.transform[1])
        light = (.5 * east + .5 * south + np.sqrt(.5)) / np.sqrt(1 + east**2 + south**2)
        Image.fromarray((255 * np.clip(light, 0, 1)).astype("uint8")).save(package / "Cardiff_Hillshade.png")
        manifest = {
            "grid": asdict(grid), "transform_order": "GDAL", "encoding": asdict(encoding),
            "cs2_import": cs2_import_settings(encoding),
            "decode_metres": "min_metres + sample * span_metres / 65535",
            "survey": "Welsh Government LiDAR, 1 m Float32 DTM, nodata -9999; area-average of valid samples",
            "source": "https://dmwproductionblob.blob.core.windows.net/cogs/lidar/wales_dtm_32bit_cog.tif",
            "vertical_reference": "Provider vertical datum unconfirmed. Source-relative baseline only.",
            "licence": "Contains public sector information licensed under the Open Government Licence v3.0",
            "tidal_mask": "OS VectorMap District ST, TidalWater and Foreshore. Contains Ordnance Survey data © Crown copyright and database right 2026.",
            "tidal_mask_source": "https://api.os.uk/downloads/v1/products/VectorMapDistrict/downloads?area=ST",
            "ogl_url": "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
            "coverage_legend": {"green": "observed", "blue": "tidal-water placeholder", "amber": "foreshore placeholder"},
            "observed_pixels": int(source.valid.sum()),
            "missing_by_zone": dict(zip(("land", "tidal_water", "foreshore"),
                                        np.bincount(zones[missing], minlength=3).tolist())),
            "gap_fill_metres": -5.35, "bed": "Flat estimate for missing tidal samples only",
            "observed_range_metres": [float(np.nanmin(source.metres)), float(np.nanmax(source.metres))],
            "max_decode_error_metres": error, "in_game_verification": "pending",
        }
        (package / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        package.rename(destination)
    return manifest

# Public request-based entry point for world and general terrain exports.
from .presets import ExportRequest, export_project
