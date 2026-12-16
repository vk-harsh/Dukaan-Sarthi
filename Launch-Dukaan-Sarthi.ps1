$ErrorActionPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $Root 'backend'
$DesktopDir = Join-Path $Root 'desktop'
$PyExe = Join-Path $BackendDir '.venv\Scripts\python.exe'
$ElectronExe = Join-Path $DesktopDir 'node_modules\electron\dist\electron.exe'

# 1. Start FastAPI backend if port 8000 is not listening
$backendUp = (Get-NetTCPConnection -LocalPort 8000 -State Listen | Measure-Object).Count -gt 0
if (-not $backendUp -and (Test-Path $PyExe)) {
    Start-Process -FilePath $PyExe -ArgumentList '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', '8000' -WorkingDirectory $BackendDir -WindowStyle Hidden
}

# 2. Start Vite frontend server if port 5173 is not listening
$viteUp = (Get-NetTCPConnection -LocalPort 5173 -State Listen | Measure-Object).Count -gt 0
if (-not $viteUp) {
    Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', 'npm run dev' -WorkingDirectory $DesktopDir -WindowStyle Hidden
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 300
        if ((Get-NetTCPConnection -LocalPort 5173 -State Listen | Measure-Object).Count -gt 0) { break }
    }
}

# 3. Launch Electron desktop app
if (Test-Path $ElectronExe) {
    Start-Process -FilePath $ElectronExe -ArgumentList '.' -WorkingDirectory $DesktopDir
}
