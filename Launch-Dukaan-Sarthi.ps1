$ErrorActionPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $Root 'backend'
$DesktopDir = Join-Path $Root 'desktop'
$PyExe = Join-Path $BackendDir '.venv\Scripts\python.exe'
$ElectronExe = Join-Path $DesktopDir 'node_modules\electron\dist\electron.exe'

# 1. Start Vite frontend server if port 5173 is not listening
$viteUp = (Get-NetTCPConnection -LocalPort 5173 -State Listen | Measure-Object).Count -gt 0
if (-not $viteUp) {
    Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', 'npm run dev' -WorkingDirectory $DesktopDir -WindowStyle Hidden
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 300
        if ((Get-NetTCPConnection -LocalPort 5173 -State Listen | Measure-Object).Count -gt 0) { break }
    }
}

# 2. Launch Electron desktop app (Electron spawns & authenticates its single embedded backend on a free port)
if (Test-Path $ElectronExe) {
    Start-Process -FilePath $ElectronExe -ArgumentList '.' -WorkingDirectory $DesktopDir
}
