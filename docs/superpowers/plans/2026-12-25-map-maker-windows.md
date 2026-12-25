# Map Maker Windows Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a portable Windows x64 version of Map Maker that preserves the existing macOS behavior, export engine, project files and providers.

**Architecture:** Keep the current Python/PySide6 codebase and add only the platform decisions the design pins down: platform-neutral network identity, Qt-based default paths on Windows, an actionable Windows replacement error, declared `certifi`, a Windows icon, and a PowerShell PyInstaller build. The macOS bundle path and export behavior stay as they are; Windows gets a one-dir portable output at `dist/Map Maker/Map Maker.exe`.

**Tech Stack:** Python 3.12, PySide6 6.12.1, rasterio 1.5.2, NumPy 2.5.5, Pillow 13.0.0, pyshp 3.1.10, Shapely 2.2.0, Fiona 1.10.1, pyproj 3.8.0, mapbox-vector-tile 2.2.0, certifi 2026.11.20, PyInstaller 6.22.3, pytest 9.2.0, PowerShell.

**Spec:** `docs/superpowers/specs/2026-12-25-map-maker-windows-design.md`

## Global Constraints

- Supported target is Windows 10 or 11 x64 only. Do not add ARM64, an installer, MSIX, Microsoft Store packaging, automatic updates, code signing, or CI in this plan.
- Keep `requires-python = ">=3.12"` and every existing dependency pin unchanged, except add `"certifi==2026.11.20"` to `[project].dependencies`.
- Both network user agents must be exactly `Macwelshman-MapMaker/0.2 (Map Maker desktop)`.
- The default Windows frozen source cache must use `QStandardPaths.StandardLocation.AppLocalDataLocation`. The default export destination must use `QStandardPaths.StandardLocation.DownloadLocation` and fall back to `Path.home() / "Downloads"` when Qt returns no location.
- Keep macOS frozen source-cache behavior unchanged: `Path(sys.executable).resolve().parents[4] / "cache"`.
- The Windows build must remain a PyInstaller one-dir build. Do not add `--onefile`. The output must be `dist/Map Maker/Map Maker.exe`.
- Do not require Fiona or pyproj at Windows runtime; keep `--exclude-module pyproj --exclude-module fiona`.
- Package data must remain available under PyInstaller: `src/map_maker/linz_tile_index.json` and `src/map_maker/elevation_catalogue.json`.
- Keep the tests present at the start of this plan passing. On macOS, run the non-Qt suite and the offscreen Qt suite separately; do not use a single unguarded full-suite command as the macOS verification command.
- Do not modify, stage, restore, or commit the unrelated `.DS_Store` working-tree change.
- The first Windows build is unsigned. Documentation must say plainly that SmartScreen may appear and that signing/reputation is deferred.

## Review Focus

- A macOS frozen app with a different bundle depth must keep the existing `parents[4] / "cache"` behavior instead of switching to an app-data path; pinned by `test_default_source_cache_preserves_macos_frozen_bundle_depth` in Task 1.
- A packaged Windows app has no macOS `.app` bundle depth and must use Qt's `AppLocalDataLocation` for its default source cache; pinned by `test_default_source_cache_uses_app_local_data_on_windows` in Task 1.
- Qt may report no writable download location, so the default export destination must fall back to the user's `Downloads` folder; pinned by `test_default_download_folder_falls_back_when_qt_returns_empty` in Task 1.
- A Windows export destination can be locked by an open file in the existing package, so replacement must raise an actionable `OSError` containing `Close files` and leave the old package intact; pinned by `test_replacement_reports_locked_destination` in Task 2.
- A clean Windows build can omit the icon, certifi, or required data files, so the packaging task pins the direct dependency and icon sizes, and the build task pins the portable output, exclusions, version metadata, and `;`-separated data paths; pinned by Task 3 and Task 4 tests.

## File Structure

- Modify: `src/map_maker/worldmap.py` — platform-neutral basemap user agent.
- Modify: `src/map_maker/downloads.py` — platform-neutral provider user agent.
- Modify: `src/map_maker/desktop.py` — platform-neutral window docstring and default source-cache/download-folder helpers.
- Modify: `src/map_maker/desktop_export.py` — actionable non-Darwin replacement failure.
- Create: `tests/test_platform.py` — network identity and default-path contracts.
- Modify: `tests/test_project.py` — replacement contract across the Windows fallback and a locked destination.
- Modify: `pyproject.toml` — declare direct `certifi==2026.11.20`.
- Create: `docs/icons/MapMaker.ico` — Windows icon generated from the existing `.icns`.
- Create: `tests/test_packaging.py` — dependency, icon, and Windows build-script contracts.
- Create: `tools/build_windows.ps1` — Windows PyInstaller one-dir build.
- Modify: `README.md` — platform-neutral project description and macOS/Windows build commands.
- Create: `docs/windows-acceptance.md` — Windows clean-machine verification record.

---

### Task 1: Platform-Neutral Identity and Default Paths

**Files:**
- Modify: `src/map_maker/worldmap.py`
- Modify: `src/map_maker/downloads.py`
- Modify: `src/map_maker/desktop.py`
- Create: `tests/test_platform.py`

**Interfaces:**
- Consumes: PySide6 `QStandardPaths.writableLocation`, existing `ROOT`, `QSettings`, `Path.home`, and the current frozen-app detection pattern.
- Produces: `map_maker.worldmap.USER_AGENT: bytes`; `map_maker.downloads.fetch` sends the same platform-neutral user-agent string; `map_maker.desktop.default_download_folder() -> Path`; `map_maker.desktop.default_source_cache() -> Path`.

- [ ] **Step 1: Write the failing network-identity tests**

Create `tests/test_platform.py` with:

```python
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
```

- [ ] **Step 2: Write the failing default-path tests**

Add these tests to the same file:

```python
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
```

- [ ] **Step 3: Run the new tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_platform.py -q`

Expected: FAIL because `default_download_folder` and `default_source_cache` do not exist, and the user-agent strings still contain macOS wording or the short downloads identity.

- [ ] **Step 4: Implement the exact user-agent strings**

In `src/map_maker/worldmap.py`, set:

```python
USER_AGENT = b"Macwelshman-MapMaker/0.2 (Map Maker desktop)"
```

In `src/map_maker/downloads.py`, change the `Request` header to the same string:

```python
request = Request(url, headers={"User-Agent": "Macwelshman-MapMaker/0.2 (Map Maker desktop)"})
```

- [ ] **Step 5: Implement the desktop path helpers**

In `src/map_maker/desktop.py`, replace the macOS-specific module docstring with `"""Map Maker's desktop window."""`. Add these module-level helpers after `RESOURCES`:

```python
def default_download_folder() -> Path:
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return Path(location) if location else Path.home() / "Downloads"


def default_source_cache() -> Path:
    if getattr(sys, "frozen", False) and sys.platform == "darwin":
        return Path(sys.executable).resolve().parents[4] / "cache"
    if getattr(sys, "frozen", False):
        location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        if location:
            return Path(location)
    return ROOT / "cache"
```

Use the helpers in both existing frozen-cache locations:

```python
self.cache = Path(self.settings.value("cache", str(default_source_cache())))
self.destination = Path(self.settings.value("destination", str(default_download_folder())))
```

- [ ] **Step 6: Run the new tests and the current non-Qt suite**

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_platform.py -q`

Expected: PASS.

Run: `.venv/bin/python -m pytest tests --ignore=tests/test_project.py -q`

Expected: PASS. The existing `test_project.py` is excluded here because it contains Qt menu construction that is run in the next step.

- [ ] **Step 7: Run the Qt desktop suite**

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_project.py -q`

Expected: PASS with 18 tests.

- [ ] **Step 8: Commit**

```bash
git add src/map_maker/worldmap.py src/map_maker/downloads.py src/map_maker/desktop.py tests/test_platform.py
git commit -m "make desktop identity and default paths portable"
```

### Task 2: Windows-Safe Package Replacement

**Files:**
- Modify: `src/map_maker/desktop_export.py`
- Modify: `tests/test_project.py`

**Interfaces:**
- Consumes: `export_destination_version(destination) -> tuple | None`, `check_destination(destination, replacement) -> None`, and the existing `publish_package(package, destination, replacement)` flow.
- Produces: the same `publish_package(package: Path, destination: Path, replacement: tuple | None) -> None` behavior on Windows, plus `move_existing_package(destination: Path, previous: Path) -> None` for the actionable locked-destination error.

- [ ] **Step 1: Parameterize the replacement test for the Windows fallback**

Add `import sys` to `tests/test_project.py`. Above the existing replacement test, define:

```python
REPLACEMENT_PLATFORMS = ["win32"] if sys.platform == "win32" else ["win32", sys.platform]
```

Change the decorator and signature to:

```python
@pytest.mark.parametrize("platform", REPLACEMENT_PLATFORMS)
@pytest.mark.parametrize("interrupt", [None, "cancel", "failure", "changed"])
def test_confirmed_replacement_publishes_only_complete_package(tmp_path, monkeypatch, interrupt, platform):
    monkeypatch.setattr(desktop_export.sys, "platform", platform)
```

Keep the rest of the test unchanged. On macOS this runs the existing Darwin path and the Windows fallback; on Windows it runs the fallback only.

- [ ] **Step 2: Write the failing locked-destination test**

Add this test after the parameterized replacement test:

```python
def test_replacement_reports_locked_destination(tmp_path, monkeypatch):
    destination = tmp_path / "current"
    destination.mkdir()
    (destination / "earlier.txt").write_text("old export")
    package = tmp_path / "package"
    package.mkdir()
    (package / "Heightmap.png").write_text("new export")
    approval = desktop_export.export_destination_version(destination)

    original_rename = Path.rename

    def locked_rename(path, target):
        if path == destination:
            raise PermissionError(13, "Access is denied", str(path))
        return original_rename(path, target)

    monkeypatch.setattr(desktop_export.sys, "platform", "win32")
    monkeypatch.setattr(Path, "rename", locked_rename)

    with pytest.raises(OSError, match="Close files"):
        desktop_export.publish_package(package, destination, approval)

    assert (destination / "earlier.txt").read_text() == "old export"
    assert (package / "Heightmap.png").is_file()
```

- [ ] **Step 3: Run the tests to verify the new case fails**

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_project.py::test_replacement_reports_locked_destination -q`

Expected: FAIL with the bare `PermissionError` message, not an actionable `OSError` containing `Close files`.

- [ ] **Step 4: Implement the actionable replacement helper**

In `src/map_maker/desktop_export.py`, add:

```python
def move_existing_package(destination: Path, previous: Path) -> None:
    try:
        destination.rename(previous)
    except OSError as error:
        raise OSError(
            f"Could not replace {destination.name}. Close files in the existing export and try again."
        ) from error
```

In `publish_package`, replace the fallback's direct `destination.rename(previous)` call with:

```python
move_existing_package(destination, previous)
```

Leave the Darwin `renamex_np` branch and the existing rollback behavior unchanged.

- [ ] **Step 5: Run the replacement tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_project.py -k replacement -q`

Expected: PASS for every platform/interrupt combination and the locked-destination test.

- [ ] **Step 6: Run the full Qt desktop suite**

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_project.py -q`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add src/map_maker/desktop_export.py tests/test_project.py
git commit -m "report locked Windows export destinations clearly"
```

### Task 3: Packaging Prerequisites

**Files:**
- Modify: `pyproject.toml`
- Create: `docs/icons/MapMaker.ico`
- Create: `tests/test_packaging.py`

**Interfaces:**
- Consumes: the existing `docs/icons/MapMaker.icns`, Pillow's ICO writer, and `tomllib` for reading `pyproject.toml`.
- Produces: a declared direct `certifi==2026.11.20` dependency and `docs/icons/MapMaker.ico` containing the sizes required by the Windows build.

- [ ] **Step 1: Write the failing packaging tests**

Create `tests/test_packaging.py` with:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_packaging.py -q`

Expected: FAIL because `certifi` is not declared and `docs/icons/MapMaker.ico` does not exist.

- [ ] **Step 3: Declare the direct certifi dependency**

In `pyproject.toml`, add `"certifi==2026.11.20"` to the existing `[project].dependencies` list. Do not reorder or change the other pins.

- [ ] **Step 4: Generate the Windows icon**

Run:

```bash
.venv/bin/python -c "from PIL import Image; Image.open('docs/icons/MapMaker.icns').convert('RGBA').save('docs/icons/MapMaker.ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"
```

- [ ] **Step 5: Run the packaging tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_packaging.py -q`

Expected: PASS.

- [ ] **Step 6: Run the full non-Qt suite**

Run: `.venv/bin/python -m pytest tests --ignore=tests/test_project.py -q`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml docs/icons/MapMaker.ico tests/test_packaging.py
git commit -m "declare certifi and add Windows icon"
```

### Task 4: Windows Build Workflow and Documentation

**Files:**
- Create: `tools/build_windows.ps1`
- Modify: `README.md`
- Modify: `tests/test_packaging.py`

**Interfaces:**
- Consumes: `.venv` with the `desktop`, `package`, and `test` extras, `pyproject.toml`, `docs/icons/MapMaker.ico`, the packaged JSON data files.
- Produces: `tools/build_windows.ps1`, which writes `dist/Map Maker/Map Maker.exe`; a platform-neutral README with macOS and Windows commands; and a static build-script contract test.

- [ ] **Step 1: Write the failing Windows build-script test**

Add this test to `tests/test_packaging.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_packaging.py::test_windows_build_script_pins_portable_output_and_dependencies -q`

Expected: FAIL because `tools/build_windows.ps1` does not exist.

- [ ] **Step 3: Create the PowerShell build script**

Create `tools/build_windows.ps1` with these exact behaviors:

1. Start with `#Requires -Version 5.1`, `$ErrorActionPreference = 'Stop'`, and `Set-StrictMode -Version Latest`.
2. Set the working directory to the repository root using `$PSScriptRoot`.
3. Read the version from the first `version = "..."` line in `pyproject.toml`; fail if it is missing.
4. Create a unique temporary work directory and set `$env:PYINSTALLER_CONFIG_DIR` to a `cache` directory inside it.
5. Require `.venv\Scripts\pyinstaller.exe`; fail with a clear message if it is missing.
6. Write a temporary PyInstaller version file whose product name is `Map Maker`, original filename is `Map Maker.exe`, and whose file/product version strings and four-part version tuple come from `pyproject.toml`.
7. Invoke PyInstaller with this command shape, using `;` as the `--add-data` separator:

```powershell
& $pyinstaller --noconfirm --windowed --name 'Map Maker' `
  --icon "$root\docs\icons\MapMaker.ico" `
  --version-file $versionFile `
  --paths "$root\src" `
  --collect-all rasterio --exclude-module pyproj --exclude-module fiona `
  --add-data "$root\src\map_maker\linz_tile_index.json;map_maker" `
  --add-data "$root\src\map_maker\elevation_catalogue.json;map_maker" `
  --specpath $work --workpath "$work\build" --distpath "$root\dist" `
  "$root\src\map_maker\desktop.py"
```

8. After the build, require `dist\Map Maker\Map Maker.exe`; fail if it is missing.
9. Remove the temporary work directory only after the executable check succeeds.

- [ ] **Step 4: Run the build-script test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_packaging.py::test_windows_build_script_pins_portable_output_and_dependencies -q`

Expected: PASS.

- [ ] **Step 5: Make the README platform-neutral and document both builds**

Change the README title to `# Map Maker`. Replace Apple-silicon-only wording with a description of the desktop app. In **Develop and build**, keep the macOS commands but use the platform-specific test commands:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop,package,test]'
.venv/bin/python -m map_maker.desktop
sh tools/build_macos.sh
.venv/bin/python -m pytest tests --ignore=tests/test_project.py -q
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_project.py -q
```

Add a Windows section with these commands and the one-dir output path:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[desktop,package,test]"
.\.venv\Scripts\python -m pytest -q
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\build_windows.ps1
```

State that the Windows build is unsigned and that SmartScreen may appear; signing and reputation work are deferred.

- [ ] **Step 6: Run the complete macOS verification**

Run: `.venv/bin/python -m pytest tests --ignore=tests/test_project.py -q`

Expected: PASS.

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_project.py -q`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add tools/build_windows.ps1 README.md tests/test_packaging.py
git commit -m "add Windows portable build workflow"
```

### Task 5: Windows Clean-Machine Verification

**Files:**
- Create: `docs/windows-acceptance.md`

**Interfaces:**
- Consumes: the Windows build script, the packaged `dist\Map Maker\Map Maker.exe`, and a Windows 10/11 x64 machine with Python 3.12 available for the development setup.
- Produces: an acceptance record with the Windows version, Python version, test result, build result, packaged launch/export result, output-file checks, and unsigned/SmartScreen caveats.

This task is manual and requires a Windows machine. If no Windows machine is available, create the record with the pending status left visible; do not claim the Windows build is verified.

- [ ] **Step 1: Create the acceptance record**

Create `docs/windows-acceptance.md` with these sections and placeholders:

````markdown
# Map Maker Windows acceptance

**Status:** Pending

## Machine

- Windows version:
- Python version:
- Architecture: x64

## Development environment

Command:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[desktop,package,test]"
.\.venv\Scripts\python -m pytest -q
```

Result:

## Build

Command:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\build_windows.ps1
```

Result:

## Packaged launch and export

Steps and result:

## Output checks

- `Map Maker.exe` exists:
- Package folder exists:
- Terrain files exist:
- Manifest exists:
- Guides exist when requested:

## Caveats

- The build is unsigned; SmartScreen may appear.
- Automatic downloads require network access to the configured public providers.
````

- [ ] **Step 2: Run the Windows development and build commands**

On the Windows machine, run the README commands from the repository root. Record the exact output counts and any failure. Do not continue to packaged-export claims if the test suite or build fails.

- [ ] **Step 3: Launch the packaged app and export a small package**

Launch `dist\Map Maker\Map Maker.exe`. Search for a location, select a frame, choose an output folder, export a package, and wait for completion. Record whether the app starts, whether the map renders, whether search works, and whether export finishes.

The packaged smoke test can also be used: `--smoke-test` without `--smoke-project` prints a usage message to stderr and exits with status 2, so pass an explicit `--smoke-project` and `--smoke-output` path.

- [ ] **Step 4: Inspect the exported package**

Confirm the output contains the expected terrain files, manifest, and any requested road/water guides. Record the file names and any missing expected files. If the export fails, record the status text and stop before marking acceptance complete.

- [ ] **Step 5: Record caveats and set the status**

Record the SmartScreen behavior, any unsigned-build warning, provider/network failures, and whether the package was accepted for use. Set **Status:** to `Passed` only when the development tests, build, packaged launch, and export checks all pass. Otherwise leave it `Pending` or `Failed` and describe the blocker.

- [ ] **Step 6: Commit**

```bash
git add docs/windows-acceptance.md
git commit -m "record Windows acceptance evidence"
```
