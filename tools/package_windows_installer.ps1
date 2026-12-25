#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Package the Windows portable (one-dir) build into an Inno Setup installer.
# Run tools/build_windows.ps1 first. Requires Inno Setup 6 (ISCC.exe).
# Output: <repository root>\dist\installer\Map Maker-<version>-Setup.exe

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

# --- Inputs ----------------------------------------------------------------------
$exe = Join-Path $root 'dist\Map Maker\Map Maker.exe'
if (-not (Test-Path -LiteralPath $exe)) {
    throw "The portable build was not found at $exe. Run tools/build_windows.ps1 first."
}

$iscc = $null
foreach ($candidate in @(
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'))) {
    if (Test-Path -LiteralPath $candidate) {
        $iscc = $candidate
        break
    }
}
if (-not $iscc) {
    $command = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($command) {
        $iscc = $command.Source
    }
}
if (-not $iscc) {
    throw 'Inno Setup 6 was not found. Install it from https://jrsoftware.org/inno-setup/downloads and run this script again.'
}

# --- Compile ---------------------------------------------------------------------
$iss = Join-Path $PSScriptRoot 'windows-installer.iss'
& $iscc ("/DMyAppVersion=" + $version) $iss
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup compiler exited with status $LASTEXITCODE"
}

$installer = Join-Path $root ('dist\installer\Map Maker-' + $version + '-Setup.exe')
if (-not (Test-Path -LiteralPath $installer)) {
    throw "The installer build did not produce $installer"
}
Write-Host "Built $installer"
