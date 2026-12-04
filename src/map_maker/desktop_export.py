"""Build one desktop package via the same writers used by the command line."""

import ctypes
import errno
import json
import os
import shutil
import stat
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from threading import Event

from .guides import export_guides
from .presets import export_project
from .project import save_project


class ExportCancelled(Exception):
    """The user cancelled before the output package was published."""


def export_destination_version(destination):
    """Identify the directory the user agreed to replace without following symlinks."""
    try:
        info = destination.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(info.st_mode):
        raise FileExistsError(f"{destination.name} is a file or link. Choose a different package name.")
    return destination, info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns


def check_destination(destination, replacement):
    current = export_destination_version(destination)
    if current != replacement:
        raise FileExistsError(f"{destination.name} exists or changed. Check the destination and try again.")


def publish_package(package, destination, replacement):
    check_destination(destination, replacement)
    if sys.platform == "darwin":
        rename = ctypes.CDLL(None, use_errno=True).renamex_np
        rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
        rename.restype = ctypes.c_int
        rename_swap, rename_exclusive = 0x02, 0x04
        flag = rename_swap if replacement is not None else rename_exclusive
        if rename(os.fsencode(package), os.fsencode(destination), flag) == 0:
            return
        error = ctypes.get_errno()
        if error not in (errno.ENOTSUP, errno.ENOSYS):
            raise OSError(error, os.strerror(error), destination)

    if replacement is None:
        check_destination(destination, None)
        package.rename(destination)
        return

    # Some volumes cannot atomically exchange directories. Keep the original
    # outside the staging directory so a failed rollback cannot discard it.
    backup = Path(mkdtemp(prefix=".map-maker-backup-", dir=destination.parent))
    previous = backup / destination.name
    try:
        check_destination(destination, replacement)
        destination.rename(previous)
        try:
            check_destination(destination, None)
            package.rename(destination)
        except OSError:
            try:
                check_destination(destination, None)
                previous.rename(destination)
            except OSError as error:
                raise OSError(f"Could not restore the original export. It is saved at {previous}.") from error
            raise
        shutil.rmtree(previous)
    finally:
        if not previous.exists():
            backup.rmdir()


def export_selected(frame, request, destination: Path, cancelled: Event, progress, *, replacement=None):
    def check_cancelled():
        if cancelled.is_set():
            raise ExportCancelled()

    check_destination(destination, replacement)
    if request.preset == "cs2" and not {"terrain", "world"}.issubset(request.layers):
        raise ValueError("A Cities: Skylines II export requires both playable and world terrain.")
    with TemporaryDirectory(prefix=".map-maker-", dir=destination.parent) as directory:
        work = Path(directory)
        project = work / "project.json"
        save_project(frame, project, request.sources)
        package = work / "package"
        package.mkdir()
        shutil.copy2(project, package)
        terrain = tuple(k for k in request.layers if k in ("terrain", "world"))
        guides = tuple(k for k in request.layers if k in ("roads", "water"))
        if guides:
            check_cancelled()
            progress("Rendering tracing guides…")
            guide_folder = work / "guides"
            guides = export_guides(project, request.cache, guide_folder, guides, 4096, custom=request.sources,
                                   skip_empty=True)
            if guides:
                for item in guide_folder.iterdir():
                    item.rename(package / ("guides-manifest.json" if item.name == "manifest.json" else item.name))
        if not (guides or terrain):
            raise ValueError("No requested maps contain data for the playable area.")
        if terrain:
            check_cancelled()
            progress("Rendering terrain…")
            export_project(project, replace(request, layers=terrain), work / "terrain")
            for item in (work / "terrain").iterdir():
                item.rename(package / ("terrain-manifest.json" if item.name == "manifest.json" else item.name))
        if request.preset == "cs2":
            write_water_setup(package, frame, terrain, "water" in guides)
        check_cancelled()
        publish_package(package, destination, replacement)


def write_water_setup(package, frame, terrain, has_water_guide):
    text = "# Set up water in Cities: Skylines II\n\n"
    if has_water_guide:
        text += "Use the water PNG as a tracing guide in the editor. "
    text += """The terrain PNGs define channel and seabed elevations. Set the sea level and place water sources using the editor's Water tools.

1. Import the matching terrain files and confirm the editor’s Height Scale and offset.
2. For coastal maps, set the sea level to match the intended shoreline and use **Apply Sea Level** if available.
3. Add Constant Level sources for lake and reservoir levels, and flow sources for rivers that need inflow.
4. Let the simulation settle and inspect the banks, barriers and outflows.

[Cities: Skylines II map editor](https://colossalorder.fi/news/development-diary-map-editor/)
"""
    if terrain:
        manifest = json.loads((package / "terrain-manifest.json").read_text())
        settings = manifest["cs2_import"]
        zero = settings["source_datum_elevation_in_game_metres"]
        text += (f"\nThis export uses **Height Scale {settings['height_scale']:g}** and **Offset 0 m**. "
                 f"Add **{zero:+g} m** to a water elevation measured in the source datum "
                 "to obtain the corresponding absolute game elevation.\n")
        if frame.crs == "EPSG:27700" and (frame.centre_easting, frame.centre_northing) == (315550, 177700):
            text += (f"\nFor the Cardiff sample, start at **{zero + .28:.2f} m** outside the Barrage "
                     f"and **{zero + 4.25:.2f} m** inside Cardiff Bay in absolute game coordinates.\n")
    (package / "Water Setup.md").write_text(text)
