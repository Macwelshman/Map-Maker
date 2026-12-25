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
