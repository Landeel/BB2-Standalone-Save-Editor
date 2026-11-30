# One-time setup: makes .venv-build with a PyInstaller whose bootloader is compiled on this machine.
# Needs Visual Studio Build Tools with the "Desktop development with C++" workload.
param([string]$Version = "6.22.3")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $root ".venv-build"
$work = Join-Path $root "build\pyinstaller-src"

if (-not (Test-Path $venv)) { python -m venv $venv }
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install --upgrade pip wheel setuptools | Out-Null
& $py -m pip install pillow | Out-Null

if (Test-Path $work) { Remove-Item -Recurse -Force $work }
New-Item -ItemType Directory -Force $work | Out-Null
& $py -m pip download "pyinstaller==$Version" --no-binary pyinstaller --no-deps -d $work
$tgz = Get-ChildItem $work -Filter "pyinstaller-*.tar.gz" | Select-Object -First 1
& $py -c "import sys, tarfile; tarfile.open(sys.argv[1]).extractall(sys.argv[2], filter='data')" $tgz.FullName $work
if ($LASTEXITCODE -ne 0) { throw "extract failed" }
$src = Get-ChildItem $work -Directory | Select-Object -First 1

Push-Location (Join-Path $src.FullName "bootloader")
try {
    & $py ./waf distclean all --target-arch=64bit
    if ($LASTEXITCODE -ne 0) { throw "bootloader build failed" }
} finally { Pop-Location }

& $py -m pip install $src.FullName
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
Write-Host "PyInstaller with a locally built bootloader is ready in $venv"
