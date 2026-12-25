# Map Maker Windows acceptance

**Status:** Passed (2026-12-25)

## Machine

- Windows version: Windows 11, build 26200.9711 (UTM virtual machine, controlled headlessly via `utmctl`)
- Python version: 3.12.10
- Architecture: x64

## Development environment

Command:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[desktop,package,test]"
.\.venv\Scripts\python -m pytest -q
```

Result:

90 passed, 0 failed, 0 skipped in 6.08 s (run with `QT_QPA_PLATFORM=offscreen`). macOS collects 94 tests; the extra 4 are the `darwin`-platform variants of `test_confirmed_replacement_publishes_only_complete_package`, which `tests/test_project.py` parameterises only for `win32` on Windows by design. Verified by comparing test IDs. The only warnings were two expected `NotGeoreferencedWarning`s from rasterio test fixtures.

## Build

Command:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\build_windows.ps1
```

Result:

PyInstaller 6.22.3 on Python 3.12.10 produced a one-dir bundle at `dist\Map Maker\`: `Map Maker.exe` (6,519,784 bytes) plus `_internal` (42 entries, including the Qt runtime and the Windows Qt platform plugin, the LINZ tile index and the elevation catalogue). Exit code 0. "Library not found" log lines are standard PyInstaller noise for OS DLLs that resolve at runtime. The build is unsigned.

## Packaged launch and export

Steps and result:

1. Launch smoke: `Map Maker.exe` started and stayed alive for 6 s, then was terminated. Pass.
2. Created a London project `smoke.mapmaker` (EPSG:32630, easting 699316.2, northing 5710163.8) with the development venv.
3. Ran `"dist\Map Maker\Map Maker.exe" --smoke-test --smoke-project C:\dev\smoke.mapmaker --smoke-download --smoke-output C:\dev\smoke_export`. The packaged exe downloaded 110/110 terrain tiles and 110/110 road-and-water tiles, reported coverage (playable 100%, surrounding world 100%), rendered tracing guides and terrain, and exited with code 0.

## Output checks

- `Map Maker.exe` exists: yes — `dist\Map Maker\Map Maker.exe`, 6,519,784 bytes
- Package folder exists: yes — `dist\Map Maker\_internal`, 42 entries
- Terrain files exist: yes — `terrain-manifest.json`, `Heightmap.png`, `Worldmap.png`
- Manifest exists: yes — `terrain-manifest.json` (plus `project.json` and `guides-manifest.json`)
- Guides exist when requested: yes — the smoke export requested roads and water and produced `guides-manifest.json`, `Roads.png`, `Water.png` and `Water Setup.md`

## Installer

Command:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\package_windows_installer.ps1
```

Result:

Inno Setup 6.7.4 compiled `tools\windows-installer.iss` into `dist\installer\Map Maker-0.1.0-Setup.exe` (60,634,109 bytes) in 43.6 s, exit code 0. The setup is a per-user install (`PrivilegesRequired=lowest`), so it needs no administrator rights and shows no UAC prompt.

Install and verification in the same VM:

1. Silent install: `Map Maker-0.1.0-Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=C:\dev\MapMakerTest` exited 0 and produced `Map Maker.exe`, `_internal`, `unins000.exe` and `unins000.dat`. Pass.
2. Installed-app smoke: `"C:\dev\MapMakerTest\Map Maker.exe" --smoke-test --smoke-project C:\dev\smoke.mapmaker --smoke-download --smoke-output C:\dev\installed_smoke_export` exited 0. Coverage reported playable 100% and surrounding world 100%; the export wrote all eight expected files (`Heightmap.png`, `Worldmap.png`, `Roads.png`, `Water.png`, `Water Setup.md`, `guides-manifest.json`, `terrain-manifest.json`, `project.json`). Pass.
3. Silent uninstall: `unins000.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART` exited 0 and removed the installation directory completely. Pass.

The interactive wizard (folder choice, desktop-shortcut task, post-install run) and SmartScreen's reaction to a downloaded setup were not exercised; verification used silent flags and a headless SYSTEM session.

## Caveats

- The build is unsigned; SmartScreen may appear.
- Automatic downloads require network access to the configured public providers.
- Verification ran headlessly inside a UTM VM via `utmctl`: commands executed as SYSTEM (session 0) and Qt tests used `QT_QPA_PLATFORM=offscreen`. The GUI was not visually inspected on a desktop, and SmartScreen/UAC prompts were not exercised.
