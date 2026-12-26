#!/bin/sh
# Package dist/Map Maker.app into a distributable DMG.
# Run tools/build_macos.sh first. Output: dist/Map Maker-<version>.dmg
set -eu
cd "$(dirname "$0")/.."
root="$PWD"
version="$(sed -n 's/^version = "\(.*\)"$/\1/p' pyproject.toml | head -1)"
: "${version:?version not found in pyproject.toml}"

app="$root/dist/Map Maker.app"
if [ ! -d "$app" ]; then
    echo "error: dist/Map Maker.app not found; run tools/build_macos.sh first" >&2
    exit 1
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
stage="$work/dmg"
mkdir -p "$stage"
cp -R "$app" "$stage/"
ln -s /Applications "$stage/Applications"

dmg="$root/dist/Map Maker-$version.dmg"
hdiutil create -volname "Map Maker" -srcfolder "$stage" -ov -format UDZO "$dmg"
echo "created $dmg"
