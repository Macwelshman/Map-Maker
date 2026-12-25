# Map Maker Windows Support Design

**Date:** 2026-12-25  
**Status:** Proposed for implementation planning  
**Current revision reviewed:** `ba960b8` (`master`, one commit after tag `v0.1.0`)

## Intent

Map Maker currently ships as a macOS-only PySide6 application. The user wants a Windows version that preserves the existing Cities: Skylines II export behaviour while using the same Python codebase, data providers and project files.

I think the goal is to make Map Maker usable and distributable on ordinary Windows desktops without forking the application or changing the export engine.

## Current status

- The repository is on `master` at `ba960b8`, one commit after tag `v0.1.0`. Before this planning pass, the only working-tree change was an unrelated modified `.DS_Store`; this design and its implementation plan are new untracked files.
- The app is Python 3.12 with PySide6 6.12.1, rasterio 1.5.2, NumPy 2.5.5, Pillow 13.0.0, pyshp 3.1.10, Shapely 2.2.0, Fiona 1.10.1, pyproj 3.8.0 and mapbox-vector-tile 2.2.0.
- Packaging is macOS-only: `tools/build_macos.sh` builds `dist/Map Maker.app` with PyInstaller, updates `Info.plist`, and ad-hoc codesigns the bundle.
- The README is titled "Map Maker for macOS" and documents Apple silicon only.
- The core export, terrain, guide, project and download modules are already cross-platform Python. The main platform-specific code is:
  - `desktop_export.publish_package`, which uses Darwin `renamex_np` and a portable rename/backup fallback.
  - `desktop.MapMaker`, which derives a frozen cache base from macOS bundle depth and defaults the output destination to `~/Downloads`.
  - `worldmap.py` and `downloads.py`, which send macOS-specific user-agent strings.
- `downloads.py` imports `certifi` directly, but `pyproject.toml` does not declare it as a direct dependency.
- There is no Windows icon, Windows build script or Windows acceptance record.
- The test suite currently has 79 tests. On the macOS development machine, the non-Qt tests pass (`61 passed`), and the Qt desktop tests pass with `QT_QPA_PLATFORM=offscreen` (`18 passed`). Without that platform setting, the Qt test process aborts when creating a menu.

## Goals

- Produce a Windows x64 build of the existing desktop app.
- Keep the macOS build and all existing export behaviour unchanged.
- Use a PyInstaller one-dir portable output: `dist/Map Maker/Map Maker.exe`.
- Make desktop path and network-identity choices platform-neutral or Windows-correct.
- Provide a PowerShell build script analogous to `tools/build_macos.sh`.
- Declare the direct `certifi` dependency and add a Windows `.ico` icon.
- Document Windows development, build and clean-machine verification.
- Verify a packaged export on Windows and record the result.

## Non-goals

- No Windows ARM64 build in the first port.
- No installer, MSIX package, Microsoft Store listing or automatic update mechanism.
- No code-signing certificate or SmartScreen reputation work yet; the first Windows build will be unsigned.
- No changes to data providers, elevation catalogues, export algorithms or game-package formats.
- No CI pipeline yet; this repository has no configured remote or existing workflow.
- No rewrite of the PySide6 UI.

## Constraints

- Windows 10 or 11 x64 is the supported floor.
- Python 3.12 and the existing dependency pins remain unchanged, except adding the already-installed `certifi==2026.11.20` as a declared direct dependency.
- The Windows build must not require Fiona or pyproj at runtime; the macOS build already excludes them successfully.
- Package data must keep working under PyInstaller: `linz_tile_index.json` and `elevation_catalogue.json`.
- The existing macOS bundle layout and `parents[4]` frozen-cache behaviour must remain unchanged.
- Do not stage or commit the unrelated `.DS_Store` modification.
- The Windows build is expected to trigger SmartScreen until it is signed; documentation must say this plainly.

## Approaches considered

### 1. PyInstaller one-dir portable build (chosen)

Build `dist/Map Maker/Map Maker.exe` with the existing PyInstaller workflow. This reuses the macOS packaging model, avoids a new installer toolchain, keeps GDAL/PySide6 dependencies together, and has better startup and antivirus behaviour than one-file. The trade-off is a folder to copy rather than a single executable, and no automatic updates.

### 2. PyInstaller one-file executable

A single `.exe` is simpler to share, but extracts its payload at every launch, starts more slowly, and is more likely to be slowed or blocked by antivirus/SmartScreen. It also complicates cache and data-file paths. This is a worse fit for a GDAL/Qt desktop app.

### 3. Installer or MSIX package

An Inno Setup or MSIX installer would give a better install experience and a clearer upgrade path, but adds signing, update and packaging infrastructure that the project does not currently have. It should be a later distribution decision, not a prerequisite for a working Windows build.

## Chosen design

### Build output

`tools/build_windows.ps1` builds a one-dir application:

```text
dist/
  Map Maker/
    Map Maker.exe
    _internal/
```

The script is run from the repository root, assumes `.venv` already contains the `desktop`, `package` and `test` extras, reads the version from `pyproject.toml`, generates temporary Windows version metadata, and invokes PyInstaller with the same data collections and exclusions as the macOS script. It uses `;` as the PyInstaller `--add-data` separator on Windows.

### Identity and paths

- User-agent strings become platform-neutral: `Macwelshman-MapMaker/0.2 (Map Maker desktop)`.
- The packaged Windows source-cache default uses Qt's `AppLocalDataLocation`, matching the existing download-cache location, instead of the macOS bundle-depth calculation.
- The default export destination uses Qt's `DownloadLocation` when available and falls back to `Path.home() / "Downloads"`.
- macOS frozen behaviour remains unchanged.

### Package replacement

`desktop_export.publish_package` keeps the Darwin `renamex_np` path. Non-Darwin systems, including Windows, use the existing staging/backup fallback. A locked or inaccessible existing destination must raise an actionable `OSError` telling the user to close files in the existing export, rather than a bare Windows `PermissionError`.

### Packaging metadata

- Add `certifi==2026.11.20` to `pyproject.toml` because `downloads.py` imports it directly.
- Generate `docs/icons/MapMaker.ico` from the existing `docs/icons/MapMaker.icns` at sizes 16, 24, 32, 48, 64, 128 and 256.
- The Windows executable gets product name `Map Maker`, original filename `Map Maker.exe`, and file/product versions derived from `pyproject.toml`.

### Documentation and verification

The README becomes platform-neutral and gains Windows build commands. A new `docs/windows-acceptance.md` records the Windows version, test results, build result, packaged smoke export, package contents, and any SmartScreen or provider caveats.

## Verification

On Windows:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[desktop,package,test]"
.\.venv\Scripts\python -m pytest -q
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\build_windows.ps1
```

Then launch `dist\Map Maker\Map Maker.exe`, search for a location, export a small package, and confirm the output contains the expected terrain files and manifest. Record the result in `docs/windows-acceptance.md`.

On the current macOS development machine, keep using:

```sh
.venv/bin/python -m pytest tests --ignore=tests/test_project.py -q
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_project.py -q
```

## Open decisions

None block the first Windows port. The proposed defaults are Windows x64, one-dir portable output, no signing, no installer, and no ARM64. If a signed installer or Microsoft Store distribution is wanted later, it should be planned as a separate follow-up.
