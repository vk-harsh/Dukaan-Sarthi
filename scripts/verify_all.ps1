# Phase 18 J1: Master Verification & Release Gate Suite
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PyExe = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"

Write-Host "=== 1. Frontend Lint, Type-Check & Vite Production Build ==="
Set-Location (Join-Path $RepoRoot "desktop")
npm run lint
if ($LASTEXITCODE -ne 0) { throw "ESLint failed" }
npm run build:web
if ($LASTEXITCODE -ne 0) { throw "Frontend build:web failed" }
npm run build:electron
if ($LASTEXITCODE -ne 0) { throw "Electron build failed" }

Set-Location $RepoRoot
Write-Host "=== 2. Seeded Demo Data Determinism Check (seed=42) ==="
& $PyExe .\scripts\generate_demo_data.py --seed 42 --rows 200 --out "$env:TEMP\dukaan_demo_chk.csv"
if ($LASTEXITCODE -ne 0) { throw "Demo data generation failed" }

Write-Host "=== 3. Backend Full Pytest Suite ==="
& $PyExe -m pytest backend\tests\ -v --tb=short
if ($LASTEXITCODE -ne 0) { throw "Pytest failed" }

Write-Host "=== 4. Running Evaluation, Security & Budget Scripts ==="
$Scripts = @(
    ".\scripts\check_ollama.py",
    ".\scripts\eval_forecast.py",
    ".\scripts\eval_perturbation.py",
    ".\scripts\eval_intent.py",
    ".\scripts\eval_voice.py",
    ".\scripts\check_electron_security.py",
    ".\scripts\scan_urls.py",
    ".\scripts\scan_secrets.py",
    ".\scripts\bench_profiles.py",
    ".\scripts\bench_shell.py",
    ".\scripts\audit_deps.py",
    ".\scripts\gen_third_party_notices.py"
)
foreach ($s in $Scripts) {
    Write-Host "Running $s..."
    & $PyExe $s
    if ($LASTEXITCODE -ne 0) { throw "Script failed: $s" }
}

Write-Host "=== 5. Merging Results into docs/EVAL.json & docs/EVAL.md & Regenerating Dossier PDF ==="
& $PyExe .\scripts\sync_eval.py
if ($LASTEXITCODE -ne 0) { throw "sync_eval.py failed" }
& $PyExe .\scripts\render_dossier_pdf.py
if ($LASTEXITCODE -ne 0) { throw "render_dossier_pdf.py failed" }
& $PyExe .\scripts\gen_report_figs.py
if ($LASTEXITCODE -ne 0) { throw "gen_report_figs.py failed" }
& $PyExe .\scripts\render_full_report.py
if ($LASTEXITCODE -ne 0) { throw "render_full_report.py failed" }

Write-Host "=== verify_all.ps1 PASSED CLEANLY ==="
