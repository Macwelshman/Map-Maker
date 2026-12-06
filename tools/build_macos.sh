#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
root="$PWD"
work="$(mktemp -d)"
version="$(sed -n 's/^version = "\(.*\)"$/\1/p' pyproject.toml | head -1)"
: "${version:?version not found in pyproject.toml}"
PYINSTALLER_CONFIG_DIR="$work/cache" .venv/bin/pyinstaller --noconfirm --windowed --name 'Map Maker' --icon "$root/docs/icons/MapMaker.icns" \
    --osx-bundle-identifier com.macwelshman.mapmaker \
    --paths "$root/src" \
    --collect-all rasterio --exclude-module pyproj --exclude-module fiona \
    --add-data "$root/src/map_maker/linz_tile_index.json:map_maker" \
    --add-data "$root/src/map_maker/elevation_catalogue.json:map_maker" \
    --add-data "$root/examples/cardiff/project.json:examples/cardiff" \
    --specpath "$work" --workpath "$work/build" --distpath "$root/dist" src/map_maker/desktop.py
plist="$root/dist/Map Maker.app/Contents/Info.plist"
plutil -replace CFBundleShortVersionString -string "$version" "$plist"
plutil -replace CFBundleVersion -string "$version" "$plist"
codesign --force --deep --sign - "$root/dist/Map Maker.app"
