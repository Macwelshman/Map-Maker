import tomllib
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def test_certifi_is_declared_direct_dependency():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert "certifi==2026.11.20" in data["project"]["dependencies"]


def test_windows_icon_contains_required_sizes():
    with Image.open(ROOT / "docs/icons/MapMaker.ico") as icon:
        assert set(icon.info["sizes"]) == {(16, 16), (24, 24), (32, 32), (48, 48),
                                            (64, 64), (128, 128), (256, 256)}


def test_windows_build_script_pins_portable_output_and_dependencies():
    script = (ROOT / "tools/build_windows.ps1").read_text()
    required = [
        "$ErrorActionPreference = 'Stop'",
        "Set-StrictMode",
        "--windowed",
        "--name 'Map Maker'",
        "docs\\icons\\MapMaker.ico",
        "--version-file",
        "ProductName', 'Map Maker'",
        "OriginalFilename', 'Map Maker.exe'",
        "--collect-all rasterio",
        "--exclude-module pyproj",
        "--exclude-module fiona",
        "linz_tile_index.json;map_maker",
        "elevation_catalogue.json;map_maker",
        "--distpath",
        "dist\\Map Maker\\Map Maker.exe",
    ]
    for fragment in required:
        assert fragment in script
