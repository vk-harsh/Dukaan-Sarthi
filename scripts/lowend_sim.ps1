# Phase 13 E8: Simulated Low-End PC Benchmark (2 cores, BelowNormal priority, 1.5 GB working-set cap)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PyExe = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"
$TempScript = Join-Path $env:TEMP "dukaan_lowend_bench_worker.py"

$WorkerCode = @"
import ctypes, json, os, sys, tempfile, time
from pathlib import Path
repo = Path(r"$RepoRoot")
sys.path.insert(0, str(repo / "backend"))
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.nl_to_sql import create_nl_to_sql_skill

t0 = time.perf_counter()
tmp = Path(tempfile.mkdtemp(prefix="dukaan_sim_s_"))
os.environ["DUKAAN_DUCKDB_MEM_LIMIT"] = "256MB"
os.environ["DUKAAN_DUCKDB_THREADS"] = "1"
ing = create_ingestion_skill(str(tmp / "s.duckdb"))
ing.ingest_file(str(repo / "backend" / "sample_data" / "supermart_2yr_sales.csv"), table_name="s")
nl = create_nl_to_sql_skill(ing)
ingest_ms = round((time.perf_counter() - t0) * 1000, 1)

lat = []
for _ in range(10):
    t1 = time.perf_counter()
    nl.generate_sql("top 5 selling products", ["s"])
    lat.append((time.perf_counter() - t1) * 1000)
lat.sort()
out = {
    "status": "SIMULATED (2 cores affinity + BelowNormal priority + 1.5GB MaxWorkingSet; real weak PC is BLOCKED-ON-HUMAN)",
    "simulated_constraints": {"cores": 2, "priority": "BelowNormal", "max_working_set_mb": 1536, "duckdb_mem_limit": "256MB"},
    "cold_ingest_2yr_ms": ingest_ms,
    "nl2sql_median_ms": round(lat[len(lat)//2], 2),
    "nl2sql_p95_ms": round(lat[min(len(lat)-1, int(0.95*len(lat)))], 2),
}
(repo / "results" / "lowend_sim.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print(json.dumps(out, indent=2))
"@
Set-Content -Path $TempScript -Value $WorkerCode -Encoding UTF8

$proc = Start-Process -FilePath $PyExe -ArgumentList $TempScript -PassThru -NoNewWindow
try {
    $proc.ProcessorAffinity = [IntPtr]3       # Cap to 2 logical cores (CPU0 + CPU1)
    $proc.PriorityClass = 'BelowNormal'
    $proc.MaxWorkingSet = [IntPtr](1536MB)
} catch {
    Write-Warning "Could not apply all OS throttle caps: $_"
}
$proc.WaitForExit()
Remove-Item $TempScript -ErrorAction SilentlyContinue
if ($proc.ExitCode -ne 0) { exit $proc.ExitCode }
