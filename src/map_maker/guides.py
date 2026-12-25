"""Tracing-guide package and optional terrain review composite."""

import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from .frame import MapFrame
from .overlays import render_overlay
from .vectors import load_layers


def export_guides(project, destination, kinds, pixels, hillshade=None, *, custom, skip_empty=False):
    frame = MapFrame.from_project(json.loads(project.read_text()))
    grid = frame.grid("playable", pixels)
    layers = load_layers(custom.vectors(), frame, kinds)
    if skip_empty:
        available = {"roads": bool(layers.roads), "water": bool(layers.water_polygons or layers.water_lines)}
        kinds = tuple(kind for kind in kinds if available[kind])
        if not kinds:
            return kinds
    else:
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
            render_overlay(layers, grid, kind, folder / f"{kind.title()}.png")
        if hillshade:
            with Image.open(hillshade) as source:
                preview = source.convert("RGBA").resize(grid.shape[::-1], Image.Resampling.LANCZOS)
            for kind in ("water", "roads"):
                if kind in kinds:
                    with Image.open(folder / f"{kind.title()}.png") as overlay:
                        preview.alpha_composite(overlay)
            preview.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            preview.save(folder / "Review.png")
        manifest = {"grid": asdict(grid), "layers": kinds,
                    "feature_counts": {k: len(v) for k, v in vars(layers).items()},
                    "water_lines": "Symbolic channel centrelines. Polygon footprints alone define the water mask.",
                    "sources": custom.metadata()}
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        folder.rename(destination)
    return kinds
