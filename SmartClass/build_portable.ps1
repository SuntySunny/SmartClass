param(
    [string]$OutputDir = "portable"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$distDir = Join-Path $root "dist"
$buildDir = Join-Path $root "build"
$portableDir = Join-Path $root $OutputDir
$appDistDir = Join-Path $distDir "SmartClass"

if (Test-Path $portableDir) {
    Remove-Item -LiteralPath $portableDir -Recurse -Force
}

python -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --name SmartClass `
    --add-data "smartclass.db;." `
    --add-data "reports;reports" `
    main.py

if (-not (Test-Path $appDistDir)) {
    throw "PyInstaller did not create $appDistDir"
}

New-Item -ItemType Directory -Path $portableDir -Force | Out-Null
Copy-Item -Path (Join-Path $appDistDir "*") -Destination $portableDir -Recurse -Force

Write-Host "Portable build created at $portableDir"
