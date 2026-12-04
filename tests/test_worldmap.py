import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QNativeGestureEvent, QPixmap, QPointingDevice, QWheelEvent
from PySide6.QtWidgets import QApplication

from map_maker.location import frame_at
from map_maker.worldmap import WorldMap


@pytest.fixture
def world_map(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("MAP_MAKER_CACHE_DIR", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    widget = WorldMap(frame_at(-3.18, 51.48))
    widget.resize(500, 400)
    widget.outlines = []
    widget.zoom = 8
    yield widget
    widget.close()
    app.processEvents()


def test_trackpad_and_pinch_zoom_preserve_pointer_anchor(world_map):
    pointer = QPointF(170, 120)
    x, y = world_map.origin()
    anchor = (x + pointer.x()) / world_map.scale, (y + pointer.y()) / world_map.scale

    wheel = QWheelEvent(pointer, pointer, QPoint(0, 20), QPoint(),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.ScrollUpdate, False)
    QApplication.sendEvent(world_map, wheel)
    assert world_map.zoom == pytest.approx(8 + 20/115)

    pinch = QNativeGestureEvent(Qt.NativeGestureType.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(),
                                2, pointer, pointer, pointer, .25, QPointF(), 1)
    scale = world_map.scale
    QApplication.sendEvent(world_map, pinch)
    assert world_map.scale == pytest.approx(scale * 1.25)
    x, y = world_map.origin()
    assert ((x + pointer.x()) / world_map.scale, (y + pointer.y()) / world_map.scale) == pytest.approx(anchor)


def test_fractional_zoom_requests_integer_tiles_and_draws_cached_parent(world_map, monkeypatch):
    requested = []
    monkeypatch.setattr(world_map, "load_tile", requested.append)
    world_map.centre = .5, .5
    world_map.zoom = 9.25
    tile = QPixmap(256, 256)
    tile.fill(QColor("#29834b"))
    world_map.tiles[(8, 128, 128)] = tile

    preview = world_map.grab().toImage()
    assert preview.pixelColor(270, 220) == QColor("#29834b")
    assert requested and {level for level, _, _ in requested} == {9}
