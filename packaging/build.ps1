$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$DesktopDir = Join-Path $RepoRoot "desktop"
$DistBackend = Join-Path $PSScriptRoot "dist"

Write-Host "=== 1. Running Backend Pytest Suite ==="
Set-Location $BackendDir
& "$BackendDir\.venv\Scripts\python.exe" -m pytest tests/ -v --tb=short
if ($LASTEXITCODE -ne 0) { throw "Backend tests failed" }

Write-Host "=== 2. Building Python Backend Executable (PyInstaller) ==="
New-Item -ItemType Directory -Force -Path $DistBackend | Out-Null
& "$BackendDir\.venv\Scripts\pyinstaller.exe" --noconfirm --distpath $DistBackend --workpath "$PSScriptRoot\build" "$PSScriptRoot\pyinstaller.spec"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

Write-Host "=== 3. Typechecking & Building Frontend + Electron ==="
Set-Location $DesktopDir
npm run build:web
if ($LASTEXITCODE -ne 0) { throw "Frontend web build failed" }

npm run build:electron
if ($LASTEXITCODE -ne 0) { throw "Electron TS build failed" }

Write-Host "=== 4. Packaging Windows Installer (.exe) ==="
npx electron-builder --config ../packaging/electron-builder.yml
if ($LASTEXITCODE -ne 0) { throw "Electron Builder packaging failed" }

Write-Host "=== Build Complete! Check release/ directory ==="
