"""Searchable world basemap for selecting a metre-based map frame."""

import json
import os
import time
from collections import OrderedDict
from math import floor, log2
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QStandardPaths, Qt, QUrl, QUrlQuery, Signal
from PySide6.QtGui import QColor, QInputDevice, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkDiskCache, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget
from rasterio.warp import transform

from .location import frame_lonlat, mercator_point, point_lonlat


USER_AGENT = b"Macwelshman-MapMaker/0.2 (macOS desktop map editor)"
TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


def request_for(url):
    request = QNetworkRequest(QUrl(url))
    request.setRawHeader(b"User-Agent", USER_AGENT)
    request.setTransferTimeout(15000)
    return request


class WorldMap(QWidget):
    picked = Signal(float, float)
    tile_error = Signal()

    def __init__(self, frame, tile_url=TILES):
        super().__init__()
        self.tile_url = tile_url
        self.centre = mercator_point(*frame_lonlat(frame))
        self.zoom = 9
        self.tiles = OrderedDict()
        self.pending = set()
        self.failed = set()
        self.drag_start = None
        self.dragged = False
        self.outlines = []
        self.network = QNetworkAccessManager(self)
        disk = QNetworkDiskCache(self.network)
        cache = Path(os.environ.get("MAP_MAKER_CACHE_DIR") or
                     QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation))
        disk.setCacheDirectory(str(cache / "world-map"))
        disk.setMaximumCacheSize(64 * 1024**2)
        self.network.setCache(disk)
        self.setMinimumSize(410, 390)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setAccessibleName("World map. Drag to pan and click to set the map centre.")
        self.set_frame(frame)

    @property
    def scale(self):
        return 256 * (2**self.zoom)

    def origin(self):
        return self.centre[0] * self.scale - self.width()/2, self.centre[1] * self.scale - self.height()/2

    def set_frame(self, frame, focus=False):
        centre_x, centre_y = mercator_point(*frame_lonlat(frame))
        if focus:
            self.centre = centre_x, centre_y
        self.outlines = []
        for kind, color in (("world", "#f8b948"), ("playable", "#13dc99")):
            west, south, east, north = frame.grid(kind).bounds
            corners = [(west, north), (east, north), (east, south), (west, south), (west, north)]
            points = [(x + (a-x)*i/8, y + (b-y)*i/8)
                      for (x,y), (a,b) in zip(corners,corners[1:]) for i in range(8)]
            x, y = zip(*points)
            lon, lat = transform(frame.crs, "EPSG:4326", x, y)
            projected = []
            for longitude, latitude in zip(lon, lat):
                px, py = mercator_point(longitude, latitude)
                px = centre_x + (px-centre_x+.5) % 1 - .5
                projected.append((px,py))
            self.outlines.append((color, projected))
        if focus:
            self.fit_world()
        self.update()

    def fit_world(self):
        _, world = self.outlines[0]
        cx, cy = self.centre
        span_x = 2 * max(abs((x-cx+.5) % 1-.5) for x, _ in world)
        span_y = 2 * max(abs(y-cy) for _, y in world)
        width = max(self.width(), self.minimumWidth()) - 40
        height = max(self.height(), self.minimumHeight()) - 40
        fit = min(width / max(span_x, 1e-9), height / max(span_y, 1e-9))
        self.zoom = max(2, min(17, floor(log2(fit / 256))))
        self.update()

    def load_tile(self, key):
        if key in self.pending or key in self.failed or len(self.pending) >= 18:
            return
        self.pending.add(key)
        z, x, y = key
        request = request_for(self.tile_url.format(z=z, x=x, y=y))
        reply = self.network.get(request)
        reply.finished.connect(lambda: self.tile_finished(key, reply))

    def tile_finished(self, key, reply):
        self.pending.discard(key)
        pixmap = QPixmap()
        if reply.error() == QNetworkReply.NetworkError.NoError and pixmap.loadFromData(reply.readAll()):
            self.tiles[key] = pixmap
            if len(self.tiles) > 96:
                self.tiles.popitem(last=False)
        else:
            self.failed.add(key)
            self.tile_error.emit()
        reply.deleteLater()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#dbe5e9"))
        x0, y0 = self.origin()
        level = floor(self.zoom)
        count = 2**level
        size = self.scale / count
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for row in range(max(0, floor(y0/size)), min(count, floor((y0+self.height())/size)+1)):
            for col in range(floor(x0/size), floor((x0+self.width())/size)+1):
                key = level, col % count, row
                target = QRectF(col*size-x0, row*size-y0, size, size)
                if key in self.tiles:
                    self.tiles.move_to_end(key)
                    image = self.tiles[key]
                    painter.drawPixmap(target, image, QRectF(image.rect()))
                else:
                    self.paint_cached_tile(painter, target, key)
                    if self.drag_start is None:
                        self.load_tile(key)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for color, points in self.outlines:
            wrap = round(self.centre[0] - points[0][0])
            for offset in (wrap-1, wrap, wrap+1):
                path = QPainterPath()
                for index,(x,y) in enumerate(points):
                    point = QPointF((x+offset)*self.scale-x0,y*self.scale-y0)
                    if index == 0:
                        path.moveTo(point)
                    else:
                        path.lineTo(point)
                path.closeSubpath()
                painter.setPen(QPen(QColor("#293535"), 4))
                painter.drawPath(path)
                painter.setPen(QPen(QColor(color), 2))
                painter.drawPath(path)

    def paint_cached_tile(self, painter, target, key):
        level, x, y = key
        for parent_level in range(level-1, 1, -1):
            factor = 2**(level-parent_level)
            parent_key = parent_level, x//factor, y//factor
            image = self.tiles.get(parent_key)
            if image is not None:
                self.tiles.move_to_end(parent_key)
                width, height = image.width()/factor, image.height()/factor
                source = QRectF((x % factor)*width, (y % factor)*height, width, height)
                painter.drawPixmap(target, image, source)
                return

        width, height = target.width()/2, target.height()/2
        for row in range(2):
            for col in range(2):
                child_key = level+1, x*2+col, y*2+row
                image = self.tiles.get(child_key)
                if image is not None:
                    self.tiles.move_to_end(child_key)
                    child_area = QRectF(target.x()+col*width, target.y()+row*height, width, height)
                    painter.drawPixmap(child_area, image, QRectF(image.rect()))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start = event.position()
            self.dragged = False
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag_start is None:
            return
        delta = event.position() - self.drag_start
        if self.dragged or delta.manhattanLength() >= 4:
            self.dragged = True
            self.centre = (self.centre[0] - delta.x()/self.scale) % 1, min(1, max(0, self.centre[1] - delta.y()/self.scale))
            self.drag_start = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.drag_start is None:
            return
        if not self.dragged:
            x, y = self.origin()
            self.picked.emit(*point_lonlat((x+event.position().x())/self.scale, (y+event.position().y())/self.scale))
        self.drag_start = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()

    def zoom_by(self, amount, point=None):
        if point is None:
            point = QPointF(self.width()/2, self.height()/2)
        dx, dy = point.x()-self.width()/2, point.y()-self.height()/2
        x, y = self.centre[0]+dx/self.scale, self.centre[1]+dy/self.scale
        self.zoom = min(17, max(2, self.zoom+amount))
        self.centre = (x-dx/self.scale) % 1, min(1, max(0, y-dy/self.scale))
        self.update()

    def wheelEvent(self, event):
        if event.phase() in (Qt.ScrollPhase.ScrollMomentum, Qt.ScrollPhase.ScrollEnd):
            event.accept()
            return

        pixels = event.pixelDelta()
        trackpad = event.pointingDevice().type() == QInputDevice.DeviceType.TouchPad
        if not pixels.isNull():
            amount = pixels.y() / 115
        else:
            amount = event.angleDelta().y() / (240 if trackpad else 120)
        if amount:
            self.zoom_by(amount, event.position())
        event.accept()

    def event(self, event):
        if (event.type() == QEvent.Type.NativeGesture
                and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture):
            self.zoom_by(log2(max(.05, 1 + event.value())), event.position())
            event.accept()
            return True
        return super().event(event)


class LocationPicker(QWidget):
    picked = Signal(float, float)
    searching = Signal(bool)

    def __init__(self, frame, settings):
        super().__init__()
        self.settings = settings
        self.last_query = -float("inf")
        self.place_name = ""
        self.search_network = QNetworkAccessManager(self)
        self.map = WorldMap(frame, settings.value("tileUrl", TILES))
        self.map.picked.connect(self.map_pick)
        self.map.tile_error.connect(self.show_tile_error)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        toolbar = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search for a town, city or landmark")
        self.query.setAccessibleName("Place search")
        self.query.returnPressed.connect(self.search)
        self.search_button = QPushButton("Search")
        self.search_button.clicked.connect(self.search)
        toolbar.addWidget(self.query, 1)
        toolbar.addWidget(self.search_button)
        for label, delta in (("−", -1), ("+", 1)):
            button = QPushButton(label)
            button.setFixedWidth(32)
            button.setAccessibleName("Zoom in" if delta > 0 else "Zoom out")
            button.clicked.connect(lambda checked=False, value=delta: self.map.zoom_by(value))
            toolbar.addWidget(button)
        layout.addLayout(toolbar)
        self.results = QComboBox()
        self.results.setAccessibleName("Search results")
        self.results.activated.connect(self.choose_result)
        self.results.hide()
        layout.addWidget(self.results)
        self.status = QLabel()
        self.status.hide()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addWidget(self.map, 1)
        footer = QLabel('Drag to pan · Click to set centre &nbsp; | &nbsp; <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>')
        footer.setOpenExternalLinks(True)
        layout.addWidget(footer)

    def map_pick(self, lon, lat):
        self.place_name = ""
        self.picked.emit(lon, lat)

    def show_status(self, text):
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def show_tile_error(self):
        if not self.status.isVisible():
            self.show_status("Some map tiles are unavailable. You can still select a location with Search.")

    def search(self):
        query = " ".join(self.query.text().split())
        if not query or not self.search_button.isEnabled():
            return
        key = "search/" + query.casefold()
        cached = self.settings.value(key, "")
        if cached:
            try:
                self.show_results(json.loads(cached))
                return
            except (TypeError, ValueError, KeyError):
                self.settings.remove(key)
        if time.monotonic() - self.last_query < 1:
            self.show_status("Wait a moment before searching again.")
            return
        self.last_query = time.monotonic()
        url = QUrl(self.settings.value("searchUrl", "https://nominatim.openstreetmap.org/search"))
        params = QUrlQuery()
        for name, value in (("q", query), ("format", "jsonv2"), ("limit", "6")):
            params.addQueryItem(name, value)
        url.setQuery(params)
        self.results.hide()
        self.show_status("Searching OpenStreetMap…")
        self.search_button.setEnabled(False)
        self.searching.emit(True)
        reply = self.search_network.get(request_for(url))
        reply.finished.connect(lambda: self.search_finished(reply, key))

    def search_finished(self, reply, key):
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise ValueError()
            results = json.loads(bytes(reply.readAll()))
            if not isinstance(results, list):
                raise ValueError()
            self.show_results(results)
            self.settings.setValue(key, json.dumps(results))
        except (ValueError, TypeError, KeyError):
            self.show_status("Place search is unavailable. You can still choose a location on the map.")
        finally:
            self.search_button.setEnabled(True)
            self.searching.emit(False)
            reply.deleteLater()

    def show_results(self, results):
        self.results.clear()
        for item in results:
            self.results.addItem(item["display_name"], (float(item["lon"]), float(item["lat"])))
        self.results.setVisible(bool(results))
        self.show_status("" if results else "No places found.")
        if results:
            self.results.setCurrentIndex(0)
            self.choose_result(0)

    def choose_result(self, index):
        if index >= 0:
            lon, lat = self.results.itemData(index)
            self.place_name = self.results.itemText(index).split(",", 1)[0].strip()
            self.map.centre = mercator_point(lon, lat)
            self.picked.emit(lon, lat)
            self.map.fit_world()
