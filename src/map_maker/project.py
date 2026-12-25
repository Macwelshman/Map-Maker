"""Shared versioned project files."""

import json
from pathlib import Path

from .frame import MapFrame
from .sources import MapSources


def load_project(path: Path) -> MapFrame:
    return MapFrame.from_project(json.loads(path.read_text(encoding="utf-8")))


def load_project_sources(path: Path) -> MapSources | None:
    data = json.loads(path.read_text(encoding="utf-8"))
    return MapSources.from_dict(data["sources"], path.parent) if "sources" in data else None


def save_project(frame: MapFrame, path: Path, sources: MapSources | None = None,
                 export: dict | None = None, advanced: dict | None = None,
                 name: str = "") -> None:
    data = frame.to_project()
    if name:
        data["name"] = name
    if sources is not None:
        data["sources"] = sources.serialise()
    if export:
        data["export"] = export
    if advanced:
        data["advanced"] = advanced
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def load_project_export(path: Path) -> dict:
    """The optional export settings (package name and destination) saved with a project."""
    data = json.loads(path.read_text(encoding="utf-8"))
    export = data.get("export") or {}
    return {"name": export.get("name", ""), "destination": export.get("destination", "")}


def load_project_advanced(path: Path) -> dict:
    """The optional export options saved with a project; older files return an empty dict."""
    return json.loads(path.read_text(encoding="utf-8")).get("advanced") or {}


def load_project_name(path: Path) -> str:
    """The project's own name, or an empty string for older files without one."""
    return json.loads(path.read_text(encoding="utf-8")).get("name", "")
