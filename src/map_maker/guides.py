"""Cardiff OSM tracing-guide package and optional terrain review composite."""

import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from .frame import MapFrame
from .overlays import render_overlay
from .vectors import load_layers


def export_guides(project, cache, destination, kinds, pixels, hillshade=None, *, custom=None, skip_empty=False):
    frame = MapFrame.from_project(json.loads(project.read_text()))
    grid = frame.grid("playable", pixels)
    sources = {k: cache / "vectors" / f"{v}.shp" for k, v in
               dict(roads="gis_osm_roads_free_1", water_lines="gis_osm_waterways_free_1",
                    water_polygons="gis_osm_water_a_free_1", tidal="ST_TidalWater").items()}
    prefix = "Cardiff_" if custom is None else ""
    layers = load_layers(sources if custom is None else custom.vectors(), frame, kinds)
    if skip_empty:
        available = {"roads": bool(layers.roads), "water": bool(layers.water_polygons or layers.water_lines)}
        kinds = tuple(kind for kind in kinds if available[kind])
        if not kinds:
            return kinds
    elif custom is not None:
        if "roads" in kinds and not layers.roads:
            raise ValueError("No road lines found inside the playable frame")
        if "water" in kinds and not (layers.water_polygons or layers.water_lines):
            raise ValueError("No water features found inside the playable frame")
    if destination.exists():
        raise FileExistsError(f"Choose a new output folder: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        folder = Path(temp) / "package"
        folder.mkdir()
        for kind in kinds:
            render_overlay(layers, grid, kind, folder / f"{prefix}{kind.title()}.png")
        if hillshade:
            with Image.open(hillshade) as source:
                preview = source.convert("RGBA").resize(grid.shape[::-1], Image.Resampling.LANCZOS)
            for kind in ("water", "roads"):
                if kind in kinds:
                    with Image.open(folder / f"{prefix}{kind.title()}.png") as overlay:
                        preview.alpha_composite(overlay)
            preview.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            preview.save(folder / f"{prefix}Review.png")
        manifest = {"grid": asdict(grid), "layers": kinds,
                    "osm_source": "https://download.geofabrik.de/europe/united-kingdom/wales-261130-free.shp.zip",
                    "osm_attribution": "© OpenStreetMap contributors · https://www.openstreetmap.org/copyright · ODbL 1.0",
                    "tidal_water": "OS VectorMap District ST. Contains Ordnance Survey data © Crown copyright and database right 2026. OGL v3.0.",
                    "hillshade_source": "Welsh Government LiDAR (OGL v3.0)" if hillshade else None,
                    "feature_counts": {k: len(v) for k,v in vars(layers).items()},
                    "water_lines": "Symbolic channel centrelines. Polygon footprints alone define the water mask."}
        if custom is not None:
            for key in ("osm_source", "osm_attribution", "tidal_water", "hillshade_source"):
                manifest.pop(key)
            manifest["sources"] = custom.metadata()
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        folder.rename(destination)
    return kinds
