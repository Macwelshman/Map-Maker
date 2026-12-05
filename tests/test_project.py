from threading import Event

import pytest

from map_maker import desktop_export
from map_maker.frame import MapFrame
from map_maker.presets import ExportRequest
from map_maker.project import (load_project, load_project_advanced, load_project_export, load_project_name,
                               save_project, source_status)


CARDIFF = MapFrame("EPSG:27700", 315550, 177700)


def test_project_round_trip_and_empty_cache(tmp_path):
    selected = MapFrame(CARDIFF.crs, 315200.25, 178050.5)
    project = tmp_path / "project.json"
    save_project(selected, project)
    assert load_project(project) == selected
    assert not any(source_status(tmp_path, selected, CARDIFF).values())


def test_project_export_settings_round_trip(tmp_path):
    project = tmp_path / "with-export.json"
    save_project(CARDIFF, project, export={"name": "Lisbon Maps",
                                           "destination": str(tmp_path / "out")})
    export = load_project_export(project)
    assert export == {"name": "Lisbon Maps", "destination": str(tmp_path / "out")}


def test_project_without_export_settings_defaults_to_empty(tmp_path):
    project = tmp_path / "plain.json"
    save_project(CARDIFF, project)
    assert load_project_export(project) == {"name": "", "destination": ""}


def test_project_advanced_settings_round_trip(tmp_path):
    advanced = {"preset": 1, "pixels": "2048", "format": "16-bit GeoTIFF",
                "guides": {"roads": False, "water": True},
                "game_height_scale": True, "deepen_water": True,
                "bed_depths": {"inland": 2, "bay": 4, "tidal": 6}}
    project = tmp_path / "advanced.json"
    save_project(CARDIFF, project, export={"name": "Coastal", "destination": str(tmp_path)},
                 advanced=advanced)
    assert load_project_advanced(project) == advanced
    assert load_project_export(project) == {"name": "Coastal", "destination": str(tmp_path)}


def test_project_without_advanced_settings_defaults_to_empty(tmp_path):
    project = tmp_path / "old.json"
    save_project(CARDIFF, project)
    assert load_project_advanced(project) == {}


def test_project_name_round_trip_is_independent_of_export_name(tmp_path):
    project = tmp_path / "Tenerife Project.json"
    save_project(CARDIFF, project, export={"name": "Tenerife Maps", "destination": str(tmp_path)},
                 name="Tenerife Project")
    assert load_project_name(project) == "Tenerife Project"
    assert load_project_export(project) == {"name": "Tenerife Maps", "destination": str(tmp_path)}


def test_project_name_defaults_to_empty_for_older_files(tmp_path):
    project = tmp_path / "legacy.json"
    save_project(CARDIFF, project, export={"name": "Lisbon Maps", "destination": str(tmp_path)})
    assert load_project_name(project) == ""


@pytest.mark.parametrize("interrupt", ["cancel", "failure"])
def test_interrupted_export_keeps_existing_package(tmp_path, monkeypatch, interrupt):
    previous = tmp_path / "existing"
    previous.mkdir()
    (previous / "keep.png").write_bytes(b"earlier export")
    cancelled = Event()

    def write_partial(project, request, staging):
        staging.mkdir()
        (staging / "Cardiff_Heightmap.png").touch()
        if interrupt == "cancel":
            cancelled.set()
        else:
            raise OSError("write failed")

    monkeypatch.setattr(desktop_export, "export_project", write_partial)
    expected = desktop_export.ExportCancelled if interrupt == "cancel" else OSError
    with pytest.raises(expected):
        desktop_export.export_selected(CARDIFF, ExportRequest(tmp_path, preset="general", layers=("terrain",)),
                                       tmp_path / "new", cancelled, lambda _: None)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["existing"]
    assert (previous / "keep.png").read_bytes() == b"earlier export"

def test_cs2_water_setup_keeps_cardiff_advice_out_of_generic_exports(tmp_path, monkeypatch):
    """The Cardiff sea-level advice must only appear for the sample frame.

    The gate is an exact frame check (EPSG:27700 centre 315550/177700), which
    is the sample frame itself, so a generic frame never receives the text.
    """
    import json

    from map_maker.sources import MapSources

    def terrain(project, request, output):
        output.mkdir()
        (output / "Heightmap.png").touch()
        (output / "Worldmap.png").touch()
        (output / "manifest.json").write_text(json.dumps({
            "cs2_import": {"height_scale": 1024, "source_datum_elevation_in_game_metres": 16}
        }))

    monkeypatch.setattr(desktop_export, "export_project", terrain)
    # A generic coastal city frame in UTM zone 30N, e.g. near Barcelona.
    generic = MapFrame("EPSG:32631", 461000, 4590000)
    output = tmp_path / "map"
    desktop_export.export_selected(generic, ExportRequest(tmp_path, layers=("terrain", "world"),
                                                          sources=MapSources()), output, Event(),
                                   lambda _: None)
    setup = (output / "Water Setup.md").read_text()
    assert "Cardiff" not in setup
    assert "Barrage" not in setup


@pytest.mark.parametrize("layers", [("terrain", "world"), ("terrain", "world", "water")])
def test_cs2_exports_terrain_without_mapped_water(tmp_path, monkeypatch, layers):
    import json

    from map_maker.sources import MapSources

    def terrain(project, request, output):
        assert request.layers == ("terrain", "world")
        output.mkdir()
        (output / "Heightmap.png").touch()
        (output / "Worldmap.png").touch()
        (output / "manifest.json").write_text(json.dumps({
            "cs2_import": {"height_scale": 1024, "source_datum_elevation_in_game_metres": 16}
        }))

    monkeypatch.setattr(desktop_export, "export_project", terrain)
    request = ExportRequest(tmp_path, layers=layers, sources=MapSources())
    output = tmp_path / "map"
    desktop_export.export_selected(CARDIFF, request, output, Event(), lambda _: None)
    assert (output / "Heightmap.png").is_file() and (output / "Worldmap.png").is_file()
    assert not (output / "Water.png").exists()
    setup = (output / "Water Setup.md").read_text()
    assert "16.28 m" in setup and "20.25 m" in setup
    assert "water PNG" not in setup


def test_desktop_cs2_requires_both_terrain_maps(tmp_path):
    with pytest.raises(ValueError, match="both playable and world terrain"):
        desktop_export.export_selected(CARDIFF, ExportRequest(tmp_path, layers=("terrain",)),
                                       tmp_path / "map", Event(), lambda _: None)


@pytest.mark.parametrize("interrupt", [None, "cancel", "failure", "changed"])
def test_confirmed_replacement_publishes_only_complete_package(tmp_path, monkeypatch, interrupt):
    destination = tmp_path / "current"
    destination.mkdir()
    original = destination / "earlier.txt"
    original.write_text("old export")
    approval = desktop_export.export_destination_version(destination)
    cancelled = Event()

    def write_terrain(project, request, staging):
        assert original.read_text() == "old export"
        staging.mkdir()
        (staging / "Heightmap.png").write_text("new export")
        if interrupt == "cancel":
            cancelled.set()
        elif interrupt == "failure":
            raise OSError("write failed")
        elif interrupt == "changed":
            (destination / "outside.txt").touch()

    monkeypatch.setattr(desktop_export, "export_project", write_terrain)
    request = ExportRequest(tmp_path, preset="general", layers=("terrain",))
    with pytest.raises(FileExistsError):
        desktop_export.export_selected(CARDIFF, request, destination, cancelled, lambda _: None)

    if interrupt is None:
        desktop_export.export_selected(CARDIFF, request, destination, cancelled, lambda _: None,
                                       replacement=approval)
        assert not original.exists()
        assert (destination / "Heightmap.png").read_text() == "new export"
    else:
        expected = {"cancel": desktop_export.ExportCancelled, "failure": OSError, "changed": FileExistsError}
        with pytest.raises(expected[interrupt]):
            desktop_export.export_selected(CARDIFF, request, destination, cancelled, lambda _: None,
                                           replacement=approval)
        assert original.read_text() == "old export"
        assert not (destination / "Heightmap.png").exists()


def test_file_menu_has_standard_shortcuts():
    """The File menu actions carry the standard New/Open/Save shortcuts."""
    from PySide6.QtWidgets import QApplication

    from map_maker.desktop import MapMaker

    app = QApplication.instance() or QApplication([])
    window = MapMaker()
    try:
        file_menu = window.menuBar().actions()[0].menu()
        shortcuts = {action.text(): action.shortcut() for action in file_menu.actions()}
    finally:
        window.close()
        window.deleteLater()
    from PySide6.QtGui import QKeySequence

    assert shortcuts["New Project"] == QKeySequence(QKeySequence.StandardKey.New)
    assert shortcuts["Open Project…"] == QKeySequence(QKeySequence.StandardKey.Open)
    assert shortcuts["Save Project"] == QKeySequence(QKeySequence.StandardKey.Save)
    for shortcut in shortcuts.values():
        assert not shortcut.isEmpty(), "shortcut must be set, not silently dropped"


def test_fresh_project_heading_is_app_name():
    """A fresh, unnamed session shows 'Map Maker' and has no project name."""
    from PySide6.QtWidgets import QApplication

    from map_maker.desktop import MapMaker

    QApplication.instance() or QApplication([])
    window = MapMaker()
    try:
        assert window.heading.text() == "Map Maker"
        assert window.project_name() == ""
    finally:
        window.close()
        window.deleteLater()
