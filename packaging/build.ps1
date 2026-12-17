param(
    [ValidateSet("lite", "plus", "pro")]
    [string]$Plan = "lite"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$DesktopDir = Join-Path $RepoRoot "desktop"
$DistBackend = Join-Path $PSScriptRoot "dist"

$env:DUKAAN_BUILD_PLAN = $Plan
Write-Host "=== Building Dukaan Sarthi [$Plan] (--onedir single-source matrix) ==="

Write-Host "=== 1. Running Backend Pytest Suite ==="
Set-Location $BackendDir
& "$BackendDir\.venv\Scripts\python.exe" -m pytest tests/ -v --tb=short
if ($LASTEXITCODE -ne 0) { throw "Backend tests failed" }

Write-Host "=== 2. Building Python Backend Executable (PyInstaller --onedir) ==="
New-Item -ItemType Directory -Force -Path $DistBackend | Out-Null
& "$BackendDir\.venv\Scripts\pyinstaller.exe" --noconfirm --distpath $DistBackend --workpath "$PSScriptRoot\build" "$PSScriptRoot\pyinstaller.spec"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

# Optional offline voice pack component ONLY bundled on Plus/Pro if cached locally
$VoiceOut = Join-Path $DistBackend "dukaan-backend\voice_models"
if ($Plan -eq "lite") {
    Write-Host "Lite build: omitting voice models completely."
} else {
    $HfHub = Join-Path $env:USERPROFILE ".cache\huggingface\hub"
    $TargetModel = if ($Plan -eq "pro") { "models--Systran--faster-whisper-small" } else { "models--Systran--faster-whisper-tiny" }
    $SrcModel = Join-Path $HfHub $TargetModel
    if (Test-Path $SrcModel) {
        New-Item -ItemType Directory -Force -Path $VoiceOut | Out-Null
        Copy-Item -Recurse -Force $SrcModel (Join-Path $VoiceOut $TargetModel)
        Write-Host "Bundled offline voice pack: $TargetModel"
    } else {
        Write-Warning "Cached voice pack $TargetModel not found locally; installer excludes optional model weights."
    }
}

Write-Host "=== 3. Typechecking & Building Frontend + Electron ==="
Set-Location $DesktopDir
npm run build:web
if ($LASTEXITCODE -ne 0) { throw "Frontend web build failed" }

npm run build:electron
if ($LASTEXITCODE -ne 0) { throw "Electron TS build failed" }

Write-Host "=== 4. Packaging Windows NSIS Installer ($Plan) ==="
npx electron-builder --config ../packaging/electron-builder.yml
if ($LASTEXITCODE -ne 0) { throw "Electron Builder packaging failed" }

$InstallerFiles = Get-ChildItem -Path (Join-Path $RepoRoot "release") -Filter "*.exe" -ErrorAction SilentlyContinue |
    Select-Object Name, @{N="SizeMB";E={[math]::Round($_.Length / 1MB, 2)}}
Write-Host "=== Build Complete ($Plan)! Installers ==="
$InstallerFiles | Format-Table -AutoSize
