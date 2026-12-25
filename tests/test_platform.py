from pathlib import Path
from threading import Event

import pytest

pytest.importorskip("PySide6")

from map_maker import desktop, downloads, worldmap


def test_network_user_agents_are_platform_neutral():
    assert worldmap.USER_AGENT == b"Macwelshman-MapMaker/0.2 (Map Maker desktop)"


def test_download_request_uses_platform_neutral_user_agent(monkeypatch):
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def read(self):
            return b""

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, **kwargs):
        captured["request"] = request
        return Response()

    monkeypatch.setattr(downloads, "urlopen", fake_urlopen)
    downloads.fetch("https://example.com", Event())
    assert captured["request"].get_header("User-agent") == "Macwelshman-MapMaker/0.2 (Map Maker desktop)"


def test_default_download_folder_uses_qt_location(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop.QStandardPaths, "writableLocation",
                        staticmethod(lambda location: str(tmp_path / "Qt Downloads")))
    assert desktop.default_download_folder() == tmp_path / "Qt Downloads"


def test_default_download_folder_falls_back_when_qt_returns_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop.QStandardPaths, "writableLocation", staticmethod(lambda location: ""))
    monkeypatch.setattr(desktop.Path, "home", classmethod(lambda cls: tmp_path))
    assert desktop.default_download_folder() == tmp_path / "Downloads"


def test_default_source_cache_preserves_macos_frozen_bundle_depth(monkeypatch, tmp_path):
    executable = tmp_path / "a" / "b" / "c" / "d" / "e" / "Map Maker"
    executable.parent.mkdir(parents=True)
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    monkeypatch.setattr(desktop.sys, "frozen", True, raising=False)
    monkeypatch.setattr(desktop.sys, "executable", str(executable))
    assert desktop.default_source_cache() == Path(executable).resolve().parents[4] / "cache"


def test_default_source_cache_uses_app_local_data_on_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setattr(desktop.sys, "frozen", True, raising=False)
    monkeypatch.setattr(desktop.QStandardPaths, "writableLocation",
                        staticmethod(lambda location: str(tmp_path / "Map Maker")))
    assert desktop.default_source_cache() == tmp_path / "Map Maker"


def test_default_source_cache_uses_repository_root_when_not_frozen(monkeypatch):
    monkeypatch.setattr(desktop.sys, "frozen", False, raising=False)
    assert desktop.default_source_cache() == desktop.ROOT / "cache"
