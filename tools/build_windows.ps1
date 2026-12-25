#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Build the Windows portable (one-dir) package of Map Maker.
# Output: <repository root>\dist\Map Maker\Map Maker.exe

$root = @(Split-Path -Parent $PSScriptRoot)[0]
Set-Location -LiteralPath $root

# --- Version from pyproject.toml ------------------------------------------------
$pyproject = Join-Path $root 'pyproject.toml'
if (-not (Test-Path -LiteralPath $pyproject)) {
    throw "pyproject.toml was not found at $pyproject"
}
$versionMatch = Select-String -LiteralPath $pyproject -Pattern '^\s*version\s*=\s*"([^"]+)"' | Select-Object -First 1
if (-not $versionMatch) {
    throw ('No version = "..." line was found in ' + $pyproject)
}
$version = $versionMatch.Matches[0].Groups[1].Value

$parts = @($version.Split('.'))
while ($parts.Count -lt 4) {
    $parts += '0'
}
$versionTuple = '({0}, {1}, {2}, {3})' -f $parts[0], $parts[1], $parts[2], $parts[3]
$versionString = '{0}.{1}.{2}.{3}' -f $parts[0], $parts[1], $parts[2], $parts[3]

# --- Temporary work directory ----------------------------------------------------
$work = Join-Path ([System.IO.Path]::GetTempPath()) ('map-maker-build-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$env:PYINSTALLER_CONFIG_DIR = Join-Path $work 'cache'

# --- PyInstaller version file ----------------------------------------------------
$versionFile = Join-Path $work 'version_info.txt'
$versionText = @"
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=$versionTuple,
    prodvers=$versionTuple,
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        '040904B0',
        [StringStruct('ProductName', 'Map Maker'),
        StringStruct('OriginalFilename', 'Map Maker.exe'),
        StringStruct('FileVersion', '$versionString'),
        StringStruct('ProductVersion', '$versionString')])
      ]
    ),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@
[System.IO.File]::WriteAllText($versionFile, $versionText)

# --- PyInstaller -----------------------------------------------------------------
$pyinstaller = Join-Path $root '.venv\Scripts\pyinstaller.exe'
if (-not (Test-Path -LiteralPath $pyinstaller)) {
    throw "PyInstaller was not found at $pyinstaller. Create the venv with 'py -3.12 -m venv .venv' and install the package extras first."
}

& $pyinstaller --noconfirm --windowed --name 'Map Maker' `
  --icon "$root\docs\icons\MapMaker.ico" `
  --version-file $versionFile `
  --paths "$root\src" `
  --collect-all rasterio --exclude-module pyproj --exclude-module fiona `
  --add-data "$root\src\map_maker\linz_tile_index.json;map_maker" `
  --add-data "$root\src\map_maker\elevation_catalogue.json;map_maker" `
  --specpath $work --workpath "$work\build" --distpath "$root\dist" `
  "$root\src\map_maker\desktop.py"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller exited with status $LASTEXITCODE"
}

# --- Verify the output and clean up ----------------------------------------------
$exe = Join-Path $root 'dist\Map Maker\Map Maker.exe'
if (-not (Test-Path -LiteralPath $exe)) {
    throw "The build did not produce $exe"
}

Remove-Item -LiteralPath $work -Recurse -Force
Write-Host "Built $exe"
