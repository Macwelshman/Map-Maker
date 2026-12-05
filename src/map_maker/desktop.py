"""Map Maker's macOS desktop window."""

import json
import os
import sys
from pathlib import Path
from threading import Event

from PySide6.QtCore import QEventLoop, QSettings, QStandardPaths, QThread, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from map_maker.desktop_export import ExportCancelled, export_destination_version, export_selected
from map_maker.downloads import (
    DownloadCancelled, check_cancel, detail_cache_folder, download_sources, read_source_manifest,
)
from map_maker.frame import MapFrame
from map_maker.hydrology import BedSettings
from map_maker.location import frame_at, frame_lonlat
from map_maker.presets import ExportRequest
from map_maker.project import (load_project, load_project_advanced, load_project_export,
                              load_project_sources, save_project, source_status)
from map_maker.regional import frame_identity
from map_maker.sources import MapSources
from map_maker.terrain_quality import terrain_quality
from map_maker.worldmap import LocationPicker


ROOT = Path(__file__).resolve().parents[2]
RESOURCES = Path(getattr(sys, "_MEIPASS", ROOT))
LAYER_TITLES = {"terrain": "Playable terrain", "world": "World terrain",
                "roads": "Roads guide", "water": "Water guide"}


class ExportWorker(QThread):
    progress = Signal(str)
    result = Signal(str, str)

    def __init__(self, frame, request, destination, replacement=None):
        super().__init__()
        self.frame, self.request, self.destination = frame, request, destination
        self.replacement = replacement
        self.cancelled = Event()

    def run(self):
        try:
            export_selected(self.frame, self.request, self.destination, self.cancelled, self.progress.emit,
                            replacement=self.replacement)
        except ExportCancelled:
            self.result.emit("cancelled", "Export cancelled.")
        except Exception as error:
            self.result.emit("error", str(error))
        else:
            self.result.emit("success", str(self.destination))


class DownloadWorker(QThread):
    progress = Signal(str)
    result = Signal(object, object, object)

    def __init__(self, frame, directory, export_after=False, replacement=None):
        super().__init__()
        self.frame, self.directory = frame, directory
        self.export_after = export_after
        self.replacement = replacement
        self.cancelled = Event()

    def run(self):
        try:
            sources, warnings = download_sources(self.frame, self.directory, self.cancelled, self.progress.emit)
        except DownloadCancelled:
            self.result.emit(self.frame, None, ["Download cancelled."])
        except Exception as error:
            self.result.emit(self.frame, None, [str(error)])
        else:
            self.result.emit(self.frame, sources, warnings)


class TerrainQualityWorker(QThread):
    result = Signal(object, object)

    def __init__(self, frame, sources):
        super().__init__()
        self.frame, self.sources = frame, sources
        self.cancelled = Event()

    def run(self):
        try:
            report = terrain_quality(self.frame, self.sources, lambda: check_cancel(self.cancelled))
            check_cancel(self.cancelled)
        except DownloadCancelled:
            report = {}
        self.result.emit(self.frame, report)


class MapMaker(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Map Maker")
        self.resize(990, 670)
        self.settings = QSettings("Map Maker", "Map Maker")
        self.cardiff = None
        base = Path(sys.executable).resolve().parents[4] if getattr(sys, "frozen", False) else ROOT
        self.cache = Path(self.settings.value("cache", str(base / "cache")))
        self.destination = Path(self.settings.value("destination", str(Path.home() / "Downloads")))
        self.frame = frame_at(0, 20)
        self.has_location = False
        self.search_in_progress = False
        self.regional_notice = ""
        self.suggested_name = "Map Export"
        self.sources = MapSources()
        self.worker = None
        self.download_worker = None
        self.checked_frame = None
        self.skipped_guides = ()
        self.download_cache = Path(os.environ.get("MAP_MAKER_DATA_DIR") or
                                   QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)).resolve()
        self.bed_settings = BedSettings()
        self.last_export = None
        self.project_path = None

        content = QWidget()
        layout = QHBoxLayout(content)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(22)
        self.setCentralWidget(content)
        map_column = QVBoxLayout()
        self.location_picker = LocationPicker(self.frame, self.settings)
        self.location_picker.picked.connect(self.choose_location)
        self.location_picker.searching.connect(self.set_search_state)
        map_column.addWidget(self.location_picker, 1)
        legend = QLabel("Green · Playable 14.336 km     Gold · World 57.344 km")
        map_column.addWidget(legend)
        layout.addLayout(map_column, 1)

        panel = QWidget()
        panel.setFixedWidth(320)
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)
        scroll_panel = QWidget()
        sidebar = QVBoxLayout(scroll_panel)
        sidebar.setContentsMargins(0, 0, 0, 0)
        sidebar.setSpacing(10)
        self.heading = QLabel("Export maps")
        heading_font = self.heading.font()
        heading_font.setPointSize(22)
        heading_font.setBold(True)
        self.heading.setFont(heading_font)
        sidebar.addWidget(self.heading)
        self.location_label = QLabel("Search or click the map to select a location.")
        self.location_label.setWordWrap(True)
        sidebar.addWidget(self.location_label)
        self.package_contents = QLabel()
        self.package_contents.setWordWrap(True)
        sidebar.addWidget(self.package_contents)
        coordinates = QWidget()
        form = QFormLayout(coordinates)
        self.easting = self.coordinate_control()
        self.northing = self.coordinate_control()
        form.addRow("Easting (m)", self.easting)
        form.addRow("Northing (m)", self.northing)
        self.frame_label = QLabel()
        form.addRow(self.frame_label)
        buttons = QHBoxLayout()
        for label, action in (("New Project", self.new_project), ("Open Project", self.open_project),
                              ("Save Project", self.save_frame)):
            button = QPushButton(label)
            button.clicked.connect(action)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            buttons.addWidget(button)
        buttons.setSpacing(6)
        sidebar.addLayout(buttons)
        self.advanced_toggle = QPushButton("Advanced Options")
        self.advanced_toggle.setCheckable(True)
        sidebar.addWidget(self.advanced_toggle)
        self.advanced_panel = QWidget()
        advanced = QVBoxLayout(self.advanced_panel)
        advanced.setContentsMargins(0, 0, 0, 0)
        advanced.addWidget(coordinates)
        self.advanced_panel.hide()
        self.advanced_toggle.toggled.connect(self.advanced_panel.setVisible)
        sidebar.addWidget(self.advanced_panel)
        self.cache_label = QLabel()
        self.cache_label.setWordWrap(True)
        advanced.addWidget(self.cache_label)
        sources_button = QPushButton("Data Sources…")
        sources_button.clicked.connect(self.choose_sources)
        advanced.addWidget(sources_button)
        self.cache_button = QPushButton("Choose source cache…")
        cache_button = self.cache_button
        cache_button.clicked.connect(self.choose_cache)
        advanced.addWidget(cache_button)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        advanced.addWidget(line)
        advanced.addWidget(QLabel("<b>Export maps</b>"))
        self.check_maps = QPushButton("Check map availability")
        self.check_maps.clicked.connect(lambda: self.start_download(export_after=False))
        advanced.addWidget(self.check_maps)
        self.quality_label = QLabel()
        self.quality_label.setWordWrap(True)
        self.quality_label.setTextFormat(Qt.TextFormat.PlainText)
        self.quality_label.hide()
        advanced.addWidget(self.quality_label)
        self.preset = QComboBox()
        self.preset.addItems(["Cities: Skylines II", "General terrain"])
        self.preset.currentIndexChanged.connect(self.refresh)
        advanced.addWidget(self.preset)
        self.terrain_status = QLabel()
        self.terrain_status.setWordWrap(True)
        advanced.addWidget(self.terrain_status)
        self.guide_options = {}
        for key in ("roads", "water"):
            box = QCheckBox(LAYER_TITLES[key])
            box.setChecked(True)
            box.toggled.connect(self.update_export_button)
            advanced.addWidget(box)
            self.guide_options[key] = box
        self.use_game_height_scale = QCheckBox("Use game default height scale (4096)")
        self.use_game_height_scale.setToolTip("Encode terrain for the editor’s default Height Scale. Leave unchecked for finer vertical precision.")
        advanced.addWidget(self.use_game_height_scale)
        bed_row = QHBoxLayout()
        self.deepen_water = QCheckBox("Deepen mapped water")
        self.deepen_water.setToolTip("Subtract the chosen depth from each channel’s existing elevation.")
        self.deepen_water.toggled.connect(self.update_export_button)
        self.bed_options = QPushButton("Depths…")
        self.bed_options.clicked.connect(self.configure_depths)
        bed_row.addWidget(self.deepen_water)
        bed_row.addWidget(self.bed_options)
        advanced.addLayout(bed_row)
        self.bed_note = QLabel()
        self.bed_note.setWordWrap(True)
        advanced.addWidget(self.bed_note)
        self.general = QWidget()
        general = QFormLayout(self.general)
        self.pixels = QComboBox()
        self.pixels.addItems(["1024", "2048", "4096", "8192"])
        self.pixels.setCurrentText("4096")
        self.format = QComboBox()
        self.format.addItems(["16-bit PNG", "16-bit GeoTIFF"])
        general.addRow("Resolution", self.pixels)
        general.addRow("Format", self.format)
        advanced.addWidget(self.general)
        scroll = QScrollArea()
        scroll.setWidget(scroll_panel)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll, 1)
        bottom = QVBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(10)
        bottom.addWidget(QLabel("Package name"))
        self.name = QLineEdit(self.suggested_name)
        self.name.setPlaceholderText("Export package name")
        self.name.textChanged.connect(self.update_export_button)
        bottom.addWidget(self.name)
        destination_row = QHBoxLayout()
        destination_row.addWidget(QLabel("Save to"))
        self.destination_label = QLabel()
        self.destination_label.setWordWrap(True)
        destination_row.addWidget(self.destination_label, 1)
        self.folder_button = QPushButton("Choose…")
        self.folder_button.setAccessibleName("Choose output folder")
        self.folder_button.clicked.connect(self.choose_destination)
        destination_row.addWidget(self.folder_button)
        bottom.addLayout(destination_row)
        self.export_button = QPushButton("Export Maps")
        self.export_button.setMinimumHeight(36)
        self.export_button.setDefault(True)
        self.export_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_button.clicked.connect(self.start_export)
        bottom.addWidget(self.export_button)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        bottom.addWidget(self.progress)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel_export)
        self.reveal_button = QPushButton("Open Output")
        self.reveal_button.clicked.connect(self.reveal)
        bottom.addWidget(self.cancel_button)
        bottom.addWidget(self.reveal_button)
        self.status = QLabel()
        self.status.setWordWrap(True)
        bottom.addWidget(self.status)
        outer.addLayout(bottom)
        layout.addWidget(panel, 1)
        self.set_frame(self.frame, selected=False)
        self.location_picker.map.zoom = 2
        self.location_picker.map.outlines = []
        file_menu = self.menuBar().addMenu("&File")
        new_action = file_menu.addAction("New Project", self.new_project)
        new_action.setShortcut("Cmd+N")
        open_action = file_menu.addAction("Open Project…", self.open_project)
        open_action.setShortcut("Cmd+O")
        save_action = file_menu.addAction("Save Project", self.save_frame)
        save_action.setShortcut("Cmd+S")

    def coordinate_control(self):
        control = QDoubleSpinBox()
        control.setRange(-1000000, 11000000)
        control.setDecimals(2)
        control.setKeyboardTracking(False)
        control.valueChanged.connect(self.edit_coordinates)
        return control

    def set_frame(self, frame, focus=True, selected=True):
        self.has_location = selected
        self.frame = frame
        self.set_coordinates(frame.centre_easting, frame.centre_northing)
        if focus:
            self.location_picker.map.set_frame(frame, focus=True)

    def choose_location(self, lon, lat):
        try:
            frame = frame_at(lon, lat)
            place = self.location_picker.place_name
            project = self.project_name()
            if project:
                self.suggested_name = project
                self.name.setText(project)
            elif self.name.text() == self.suggested_name:
                self.suggested_name = f"{place} Maps".replace("/", "-").replace(":", "-") if place else "Map Export"
                self.name.setText(self.suggested_name)
            self.set_frame(frame, focus=False)
            if place:
                self.location_label.setText(place)
        except ValueError as error:
            self.location_picker.show_status(str(error))


    def set_coordinates(self, east, north):
        for control, value in ((self.easting, east), (self.northing, north)):
            control.blockSignals(True)
            control.setValue(value)
            control.blockSignals(False)
        self.coordinates_changed()

    def set_search_state(self, pending):
        self.search_in_progress = pending
        self.update_export_button()

    def edit_coordinates(self):
        self.has_location = True
        self.coordinates_changed()

    def coordinates_changed(self):
        self.frame = MapFrame(self.frame.crs, self.easting.value(), self.northing.value())
        if self.checked_frame != self.frame:
            self.checked_frame = None
            self.quality_label.hide()
        self.frame_label.setText(f"<b>Map frame · {self.frame.crs}</b>")
        if self.has_location:
            lon, lat = frame_lonlat(self.frame)
            self.location_label.setText(f"{lat:.4f}°, {lon:.4f}°")
        self.location_picker.map.set_frame(self.frame)
        self.refresh()

    def refresh(self):
        general = bool(self.preset.currentIndex())
        self.general.setVisible(general)
        if self.sources is None:
            self.cache_label.setText(f"Source cache · {self.cache.name}")
            self.cache_label.setToolTip(str(self.cache))
        else:
            count = len(self.sources.elevation) + len(self.sources.vectors())
            self.cache_label.setText(f"{count} source files attached" if count else "Add elevation or vector files for this frame.")
            self.cache_label.setToolTip("")
        self.cache_button.setVisible(self.sources is None)
        self.destination_label.setText(self.destination.name or str(self.destination))
        self.destination_label.setToolTip(str(self.destination))
        if self.sources is None:
            ready = (source_status(self.cache, self.frame, self.cardiff) if self.cardiff is not None
                     else MapSources().readiness(self.frame, include_bed=True))
        else:
            ready = self.sources.readiness(self.frame, include_bed=True)
        self.ready_layers = {key for key in LAYER_TITLES if ready[key]}
        checked = self.checked_frame == self.frame
        if not general:
            status = "Playable and world terrain are included."
            if checked and self.missing_terrain():
                status = "Required terrain unavailable: " + ", ".join(self.missing_terrain()) + "."
            self.terrain_status.setText(status)
        self.terrain_status.setVisible(not general)
        for key, box in self.guide_options.items():
            title = LAYER_TITLES[key]
            box.setVisible(not general)
            box.setEnabled(ready[key] or not checked)
            box.setText(title if ready[key] or not checked else f"{title} (unavailable)")
            box.setToolTip("Data available" if ready[key] else
                           "No data found for this frame" if checked else "Data will be checked during export")
        self.bed_sources_ready = (ready["water"] and ready["roads"] if self.sources is None else ready["water_bed"])
        self.use_game_height_scale.setVisible(not general)
        self.deepen_water.setVisible(not general)
        self.bed_options.setVisible(not general)
        self.update_export_button()

    def required_layers(self):
        return ("terrain",) if self.preset.currentIndex() else ("terrain", "world")

    def missing_terrain(self):
        return [LAYER_TITLES[key] for key in self.required_layers() if key not in self.ready_layers]

    def requested_layers(self):
        if self.preset.currentIndex():
            return self.required_layers()
        return (*self.required_layers(), *(key for key, box in self.guide_options.items() if box.isChecked()
                                          and (self.checked_frame != self.frame or key in self.ready_layers)))

    def selected_layers(self):
        return tuple(key for key in self.requested_layers() if key in self.ready_layers)

    def update_export_button(self):
        name = self.name.text().strip()
        operation = self.worker or self.download_worker
        busy = operation is not None
        actionable = self.has_location and not busy and not self.search_in_progress
        self.name.setEnabled(not busy)
        self.folder_button.setEnabled(not busy)
        self.advanced_panel.setEnabled(not busy)
        self.check_maps.setEnabled(actionable)
        self.progress.setVisible(busy)
        self.cancel_button.setVisible(busy)
        self.reveal_button.setVisible(self.last_export is not None and not busy)
        self.package_contents.setText(" · ".join(LAYER_TITLES[key] for key in self.requested_layers()))
        ready = bool(name) and name not in (".", "..") and "/" not in name and ":" not in name
        self.export_button.setEnabled(actionable and ready)
        if actionable and ready:
            self.export_button.setStyleSheet(
                "QPushButton { background: #1b6fd8; color: white; font-weight: 600; border: none;"
                " border-radius: 6px; }"
                "QPushButton:hover { background: #2a7de6; }"
                "QPushButton:pressed { background: #145cb8; }")
        else:
            self.export_button.setStyleSheet("")
        cs2_terrain_ready = not self.preset.currentIndex() and not self.missing_terrain()
        self.use_game_height_scale.setEnabled(cs2_terrain_ready and not busy)
        bed_available = cs2_terrain_ready and self.bed_sources_ready
        self.deepen_water.setEnabled(bed_available and not busy)
        self.bed_note.setVisible(not self.preset.currentIndex() and not bed_available)
        if not self.bed_sources_ready:
            self.bed_note.setText("Deepening needs water polygons in the playable area. Check map availability or add polygons in Data Sources.")
        else:
            self.bed_note.setText("Terrain data is needed for water deepening.")
        self.bed_options.setEnabled(self.deepen_water.isEnabled() and self.deepen_water.isChecked())
        self.cancel_button.setEnabled(busy and not operation.cancelled.is_set())
        self.reveal_button.setEnabled(self.last_export is not None)

    def open_cardiff(self):
        self.cardiff = load_project(RESOURCES / "examples/cardiff/project.json")
        base = Path(sys.executable).resolve().parents[4] if getattr(sys, "frozen", False) else ROOT
        self.cache = Path(self.settings.value("cache", str(base / "cache/cardiff")))
        self.quality_label.hide()
        self.sources = None
        self.suggested_name = "Cardiff Maps"
        self.name.setText(self.suggested_name)
        self.set_frame(self.cardiff)
        self.location_label.setText("Cardiff Sample")

    def new_project(self):
        """Reset to a fresh, unnamed project and prompt for its name."""
        if self.worker is not None or self.download_worker is not None:
            return
        self.project_path = None
        self.cardiff = None
        self.sources = MapSources()
        self.quality_label.hide()
        self.checked_frame = None
        self.skipped_guides = ()
        self.last_export = None
        self.bed_settings = BedSettings()
        self.preset.setCurrentIndex(0)
        self.pixels.setCurrentText("4096")
        self.format.setCurrentIndex(0)
        for box in self.guide_options.values():
            box.setChecked(True)
        self.use_game_height_scale.setChecked(False)
        self.deepen_water.setChecked(False)
        self.suggested_name = "Map Export"
        self.name.setText(self.suggested_name)
        self.heading.setText("Export maps")
        self.location_label.setText("Search or click the map to select a location.")
        self.status.setText("")
        self.set_frame(frame_at(0, 20))
        self.location_picker.map.zoom = 2
        self.location_picker.map.outlines = []
        self.refresh()
        self.choose_project_name("Map Export", "New Project")

    def choose_project_name(self, name, title):
        """Ask for the project name and show it as the sidebar heading and package name."""
        text, accepted = QInputDialog.getText(self, title, "Project name:", text=name)
        if accepted and (cleaned := text.strip()):
            self.heading.setText(cleaned)
            self.name.setText(cleaned)
            self.suggested_name = cleaned
        self.update_export_button()

    def project_name(self):
        """The project name from the heading, or an empty string for a fresh project."""
        text = self.heading.text().strip()
        return "" if text in ("", "Export maps") else text

    def advanced_settings(self):
        return {"preset": self.preset.currentIndex(), "pixels": self.pixels.currentText(),
                "format": self.format.currentText(),
                "guides": {key: box.isChecked() for key, box in self.guide_options.items()},
                "game_height_scale": self.use_game_height_scale.isEnabled() and self.use_game_height_scale.isChecked(),
                "deepen_water": self.deepen_water.isEnabled() and self.deepen_water.isChecked(),
                "bed_depths": {"inland": self.bed_settings.inland_depth,
                               "bay": self.bed_settings.bay_depth,
                               "tidal": self.bed_settings.tidal_depth}}

    def apply_advanced_settings(self, data):
        self.preset.setCurrentIndex(int(data.get("preset", 0)))
        self.pixels.setCurrentText(str(data.get("pixels", "4096")))
        self.format.setCurrentIndex(1 if data.get("format") == "16-bit GeoTIFF" else 0)
        for key, box in self.guide_options.items():
            box.setChecked(bool(data.get("guides", {}).get(key, True)))
        self.use_game_height_scale.setChecked(bool(data.get("game_height_scale", False)))
        self.deepen_water.setChecked(bool(data.get("deepen_water", False)))
        depths = data.get("bed_depths") or {}
        try:
            self.bed_settings = BedSettings(float(depths.get("inland", 3)), float(depths.get("bay", 5)),
                                            float(depths.get("tidal", 8)))
        except ValueError:
            self.bed_settings = BedSettings()

    def open_project(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Open Map Maker Project", "", "Map Maker Project (*.json)")
        if filename:
            try:
                path = Path(filename)
                frame = load_project(path)
                self.sources = load_project_sources(path)
                self.quality_label.hide()
                if self.sources is None:
                    self.sources = MapSources()
                export = load_project_export(path)
                self.apply_advanced_settings(load_project_advanced(path))
                self.project_path = path
                self.suggested_name = export["name"] or path.stem
                self.name.setText(self.suggested_name)
                self.heading.setText(self.suggested_name)
                if export["destination"]:
                    self.destination = Path(export["destination"])
                self.set_frame(frame)
            except (ValueError, OSError, TypeError, KeyError) as error:
                QMessageBox.warning(self, "Could not open project", str(error))

    def save_frame(self):
        if self.project_path is not None:
            filename = str(self.project_path)
        else:
            filename, _ = QFileDialog.getSaveFileName(self, "Save Map Maker Project", "Map Project.json", "JSON (*.json)")
        if filename:
            try:
                export = {"name": self.name.text().strip(), "destination": str(self.destination)}
                advanced = self.advanced_settings()
                path = Path(filename)
                save_project(self.frame, path, self.sources, export=export, advanced=advanced)
                self.project_path = path
                self.heading.setText(self.name.text().strip() or path.stem)
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Could not save project", str(error))

    def start_download(self, *, export_after=False, replacement=None):
        if not self.has_location or self.search_in_progress or self.download_worker or self.worker:
            return
        worker = DownloadWorker(self.frame, self.download_cache, export_after, replacement)
        worker.progress.connect(self.status.setText)
        worker.result.connect(self.download_result)
        worker.finished.connect(self.finish_download)
        self.download_worker = worker
        self.quality_label.hide()
        self.regional_notice = ""
        self.status.setText("Downloading missing map data…")
        self.update_export_button()
        worker.start()

    def finish_download(self):
        download = self.download_worker
        proceed = download.frame == self.frame and not download.cancelled.is_set()
        download.deleteLater()
        self.download_worker = None
        self.update_export_button()
        if not proceed:
            return
        if download.export_after:
            if not self.missing_terrain():
                self.start_export(allow_download=False, replacement=download.replacement)
        elif self.checked_frame == self.frame and self.sources is not None:
            self.check_terrain_quality()

    def check_terrain_quality(self):
        worker = TerrainQualityWorker(self.frame, self.sources)
        worker.result.connect(self.show_terrain_quality)
        worker.finished.connect(self.finish_export)
        self.worker = worker
        self.quality_label.setText("Estimating terrain quality…")
        self.quality_label.show()
        self.update_export_button()
        worker.start()

    def show_terrain_quality(self, frame, report):
        if frame != self.frame or not report:
            self.quality_label.hide()
            return
        self.quality_label.setText(
            f"Estimated terrain coverage\n\nPlayable: {report['playable']}\n\n"
            f"Surrounding world: {report['world']}"
        )

    def download_result(self, frame, sources, warnings):
        if frame == self.frame:
            self.regional_notice = next((warning for warning in warnings if warning.startswith(("Regional unavailable", "Regional survey unavailable"))), "")
        if sources is None:
            self.status.setText(" ".join(warnings) or "No data found for this frame.")
            return
        if frame != self.frame:
            self.status.setText("Data saved for the previous frame. Select that frame and click Export Maps to use it.")
            return
        current = self.sources or MapSources()
        manual_elevation = tuple(path for path in current.elevation if not path.is_relative_to(self.download_cache))
        manual_vectors = {key: path for key, path in current.vectors().items()
                          if not path.is_relative_to(self.download_cache)}
        credits = [sources.attribution]
        if (manual_elevation or manual_vectors) and current.attribution:
            credits.insert(0, current.attribution)
        vectors = {**sources.vectors(), **manual_vectors}
        regional = {} if manual_elevation else {
            "survey_playable": sources.survey_playable, "survey_world": sources.survey_world,
            "regional_attribution": sources.regional_attribution, "regional_frame": sources.regional_frame}
        self.sources = MapSources(manual_elevation or sources.elevation or current.elevation, **vectors,
                                  attribution="\n".join(dict.fromkeys(credits)), **regional)
        self.checked_frame = frame
        self.refresh()
        missing_guides = [LAYER_TITLES[key] for key in self.guide_options if key not in self.ready_layers]
        missing_terrain = self.missing_terrain()
        message = "Map data ready."
        if missing_terrain:
            message = "Required terrain unavailable: " + ", ".join(missing_terrain) + "."
        elif missing_guides and not self.preset.currentIndex():
            message = "Terrain ready. Unavailable guides: " + ", ".join(missing_guides) + "."
        self.status.setText(" ".join([message, *warnings]))

    def choose_sources(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Map Data Sources")
        dialog.setMinimumWidth(580)
        form = QFormLayout(dialog)
        note = QLabel("Add elevation GeoTIFFs in metres and any shapefiles you want to export. "
                      "Elevation files should share a vertical datum and cover the full selected area.")
        note.setWordWrap(True)
        form.addRow(note)
        current = self.sources or MapSources()
        paths = {key: [str(path)] for key, path in current.vectors().items()}
        paths["elevation"] = [str(path) for path in current.elevation]
        for key, title in (("elevation", "Elevation rasters"), ("roads", "Road lines"),
                           ("water_lines", "Water lines"), ("water_polygons", "Water polygons"),
                           ("tidal", "Tidal water polygons"), ("barriers", "Protected shapes")):
            group = QHBoxLayout()
            label = QLabel()
            label.setMinimumWidth(160)
            choose = QPushButton("Choose…")
            clear = QPushButton("Clear")
            choose.clicked.connect(lambda _, k=key, name=title, l=label:
                                   self.select_source_files(dialog, k, name, l, paths))
            clear.clicked.connect(lambda _, k=key, l=label:
                                  self.show_source_files(l, paths, k, []))
            for element in (label, choose, clear):
                group.addWidget(element)
            form.addRow(title, group)
            self.show_source_files(label, paths, key, paths.get(key, []))
        attribution = QLineEdit(current.attribution)
        attribution.setPlaceholderText("Data providers and licences")
        form.addRow("Attribution", attribution)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            vectors = {key: Path(values[0]) for key, values in paths.items() if key != "elevation" and values}
            elevation = tuple(map(Path, paths["elevation"]))
            detail = {}
            if elevation == current.elevation:
                detail = {"survey_playable": current.survey_playable, "survey_world": current.survey_world,
                          "regional_attribution": current.regional_attribution, "regional_frame": current.regional_frame}
            self.sources = MapSources(elevation, **vectors, attribution=attribution.text().strip(), **detail)
            self.quality_label.hide()
            if self.cardiff is not None and self.name.text() == "Cardiff Maps" and self.frame != self.cardiff:
                self.name.setText("Map Export")
            self.refresh()

    def select_source_files(self, dialog, key, title, label, paths):
        if key == "elevation":
            files, _ = QFileDialog.getOpenFileNames(dialog, title, "", "Elevation GeoTIFF (*.tif *.tiff)")
        else:
            file, _ = QFileDialog.getOpenFileName(dialog, title, "", "ESRI Shapefile (*.shp)")
            files = [file] if file else []
        if files:
            self.show_source_files(label, paths, key, files)

    @staticmethod
    def show_source_files(label, paths, key, files):
        paths[key] = files
        label.setText("No file selected" if not files else Path(files[0]).name if len(files) == 1
                      else f"{len(files)} files selected")
        label.setToolTip("\n".join(files))

    def choose_cache(self):
        path = QFileDialog.getExistingDirectory(self, "Choose Source Cache", str(self.cache.parent))
        if path:
            self.cache = Path(path)
            self.settings.setValue("cache", path)
            self.refresh()

    def choose_destination(self):
        path = QFileDialog.getExistingDirectory(self, "Choose Output Folder", str(self.destination))
        if path:
            self.destination = Path(path)
            self.settings.setValue("destination", path)
            self.refresh()

    def configure_depths(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("CS2 Water Depths")
        form = QFormLayout(dialog)
        note = QLabel("Set how much to lower the existing bed up to the mapped water boundary.")
        note.setWordWrap(True)
        form.addRow(note)
        fields = {}
        for key, title in (("inland_depth", "Rivers and lakes"),
                           ("bay_depth", "Cardiff Bay"), ("tidal_depth", "Tidal water")):
            if key == "bay_depth" and (self.sources is not None or self.cardiff is None):
                continue
            field = QDoubleSpinBox()
            field.setRange(0, 100)
            field.setSuffix(" m")
            field.setValue(getattr(self.bed_settings, key))
            fields[key] = field
            form.addRow(title, field)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            self.bed_settings = BedSettings(**{key: field.value() for key, field in fields.items()})

    def needs_regional_terrain(self, layers):
        sources = self.sources
        if (not {"terrain", "world"}.intersection(layers) or sources is None
                or any(not file.is_relative_to(self.download_cache) for file in sources.elevation)):
            return False
        if sources.regional_frame != frame_identity(self.frame):
            return True
        folder = detail_cache_folder(self.frame)
        for file in (sources.survey_playable, sources.survey_world):
            if file is None:
                continue
            if not file.is_file():
                return True
            if file.is_relative_to(self.download_cache):
                if file.parent.name not in (folder, f"{folder}-recovered"):
                    return True
                try:
                    if read_source_manifest(file.parent).get("notice"):
                        return True
                except (OSError, ValueError):
                    return True
        return False

    def start_export(self, *, allow_download=True, replacement=None):
        if not self.export_button.isEnabled():
            return
        if allow_download:
            self.regional_notice = ""
        destination = self.destination / self.name.text().strip()
        try:
            current = export_destination_version(destination)
        except OSError as error:
            self.status.setText(str(error))
            return
        if current is not None and current != replacement:
            prompt = QMessageBox(QMessageBox.Icon.Warning, "Replace existing export?",
                                 "The selected output folder already exists.", parent=self)
            prompt.setInformativeText(f"Replace the entire folder and all its contents?\n\n{destination}")
            replace_button = prompt.addButton("Replace", QMessageBox.ButtonRole.DestructiveRole)
            cancel_button = prompt.addButton(QMessageBox.StandardButton.Cancel)
            prompt.setDefaultButton(cancel_button)
            prompt.setEscapeButton(cancel_button)
            prompt.exec()
            if prompt.clickedButton() != replace_button:
                self.status.setText("Export cancelled.")
                return
        replacement = current
        requested = self.requested_layers()
        if allow_download and (not set(requested) <= self.ready_layers or self.needs_regional_terrain(requested)):
            self.start_download(export_after=True, replacement=replacement)
            return
        if missing := self.missing_terrain():
            self.status.setText("Required terrain unavailable: " + ", ".join(missing) + ".")
            return
        self.skipped_guides = tuple(LAYER_TITLES[key] for key, box in self.guide_options.items()
                                    if box.isChecked() and key not in self.ready_layers and not self.preset.currentIndex())
        general = bool(self.preset.currentIndex())
        request = ExportRequest(self.cache, "general" if general else "cs2", self.selected_layers(),
                                int(self.pixels.currentText()) if general else 4096,
                                "tif" if general and self.format.currentIndex() else "png",
                                self.bed_settings if self.deepen_water.isEnabled() and self.deepen_water.isChecked() else None,
                                self.use_game_height_scale.isEnabled() and self.use_game_height_scale.isChecked(),
                                self.sources)
        worker = ExportWorker(self.frame, request, destination, replacement)
        worker.progress.connect(self.status.setText)
        worker.result.connect(self.show_result)
        worker.finished.connect(self.finish_export)
        self.worker = worker
        self.status.setText("Preparing export…")
        self.update_export_button()
        worker.start()

    def cancel_export(self):
        if self.download_worker is not None:
            self.download_worker.cancelled.set()
            self.status.setText("Cancelling download…")
        elif self.worker is not None:
            self.worker.cancelled.set()
            self.status.setText("Cancelling after the current layer finishes…")
        self.update_export_button()

    def finish_export(self):
        self.worker.deleteLater()
        self.worker = None
        self.update_export_button()

    def show_result(self, status, message):
        if status == "success":
            self.last_export = Path(message)
            text = f"Exported {self.last_export.name}."
            manifest = self.last_export / "terrain-manifest.json"
            if manifest.is_file():
                metadata = json.loads(manifest.read_text())
                coverage = metadata.get("elevation_coverage", {}).get("playable")
                if coverage and coverage["detail_pixels"]:
                    count = coverage["detail_pixels"] + coverage["fallback_pixels"]
                    text += f"\nFiner elevation grid covers {coverage['detail_pixels'] / count:.0%} of playable terrain."
                settings = metadata.get("cs2_import")
                if settings:
                    text += (f"\nCS2 Height Scale {settings['height_scale']:g} · Offset 0 m"
                             f"\nSource zero corresponds to {settings['source_datum_elevation_in_game_metres']:+g} m in game")
            if self.skipped_guides:
                text += "\nUnavailable guides omitted: " + ", ".join(self.skipped_guides) + "."
            if self.regional_notice:
                text += ("\nA regional survey was unavailable. See the export manifest for the sources used.")
            self.status.setText(text)
        else:
            self.status.setText(message)

    def reveal(self):
        if self.last_export:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_export)))

    def closeEvent(self, event):
        if self.worker is not None or self.download_worker is not None:
            self.cancel_export()
            event.ignore()
            return
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Map Maker")
    window = MapMaker()
    if "--smoke-test" in sys.argv:
        if "--smoke-project" in sys.argv:
            project_path = Path(sys.argv[sys.argv.index("--smoke-project") + 1])
            window.sources = load_project_sources(project_path)
            window.set_frame(load_project(project_path))
            if "--smoke-download" in sys.argv:
                loop = QEventLoop()
                failures = []
                window.check_maps.click()
                worker = window.download_worker
                assert worker is not None
                worker.progress.connect(print)
                worker.result.connect(lambda _, __, warnings: failures.extend(warnings))
                worker.finished.connect(loop.quit)
                loop.exec()
                assert not failures, failures
                if window.worker is not None:
                    window.worker.finished.connect(loop.quit)
                    loop.exec()
                    print(window.quality_label.text())
            assert {"terrain", "world"} <= set(window.selected_layers())
        else:
            window.open_cardiff()
            assert all(source_status(window.cache, window.cardiff, window.cardiff).values())
        if "--smoke-output" in sys.argv:
            destination = Path(sys.argv[sys.argv.index("--smoke-output") + 1])
            water_bed = BedSettings() if "--smoke-deepen-water" in sys.argv else None
            request = ExportRequest(window.cache, layers=window.selected_layers(), water_bed=water_bed,
                                    use_game_height_scale="--smoke-use-game-height-scale" in sys.argv,
                                    sources=window.sources)
            export_selected(window.frame, request, destination, Event(), print)
        return 0
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
