"""
Step 3: Full-App Memory & Startup Benchmark (Backend Uvicorn + Electron Tree + Edge --app Shell).
Measures actual process-tree RSS (MiB) and startup time on this Windows host during:
1) Startup & Idle
2) 100k-row CSV Ingestion (POST /api/ingest)
3) Forecast execution (POST /api/ml/forecast)
Writes results/full_app_benchmark.json cleanly.
"""

from __future__ import annotations

import json
import os
import platform
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
DESKTOP_DIR = ROOT / "desktop"
sys.path.insert(0, str(BACKEND_DIR))

from capabilities.probe import probe_hardware


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _tree_rss_mb(root_pids: list[int], process_names: tuple[str, ...] = ()) -> tuple[float, int]:
    """Sum WorkingSetSize (MiB) for PIDs + any recursive child PIDs via PowerShell Win32_Process."""
    valid = [str(p) for p in root_pids if p and p > 0]
    if not valid:
        return 0.0, 0
    ps_script = f"""
$all = Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId, Name, WorkingSetSize
$seeds = @({','.join(valid)})
$seen = New-Object 'System.Collections.Generic.HashSet[int]'
foreach ($s in $seeds) {{ [void]$seen.Add([int]$s) }}
$changed = $true
while ($changed) {{
    $changed = $false
    foreach ($p in $all) {{
        if ($seen.Contains([int]$p.ParentProcessId) -and -not $seen.Contains([int]$p.ProcessId)) {{
            [void]$seen.Add([int]$p.ProcessId)
            $changed = $true
        }}
    }}
}}
$tot = 0L; $cnt = 0
foreach ($p in $all) {{
    if ($seen.Contains([int]$p.ProcessId)) {{
        $tot += [int64]$p.WorkingSetSize
        $cnt++
    }}
}}
Write-Output ("$tot,$cnt")
"""
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps_script],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=10,
        ).strip()
        parts = out.splitlines()[-1].split(",")
        return round(int(parts[0]) / (1024.0 * 1024.0), 1), int(parts[1])
    except Exception:
        return 0.0, 0


def _gen_100k_csv(dest: Path) -> None:
    rng = np.random.default_rng(42)
    n = 100_000
    products = [f"SKU_{i % 24:02d}" for i in range(n)]
    dates = [f"2026-{(i % 12) + 1:02d}-{(i % 28) + 1:02d}" for i in range(n)]
    qty = rng.integers(1, 10, size=n)
    price = rng.choice([25.0, 45.0, 120.0, 250.0], size=n)
    df = pd.DataFrame({
        "date": dates,
        "product_name": products,
        "quantity": qty,
        "unit_price": price,
        "total_amount": qty * price,
        "stock": rng.integers(5, 80, size=n),
    })
    df.to_csv(dest, index=False)


def _api_call(port: int, token: str, method: str, path: str, body: dict | None = None, timeout: float = 60.0) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        headers={"Content-Type": "application/json", "X-Dukaan-Token": token},
        method=method,
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="dukaan_full_bench_"))
    csv_100k = tmp_dir / "bench_100k.csv"
    _gen_100k_csv(csv_100k)

    port = _free_port()
    token = "bench_step3_tok_999"
    py_exe = str(BACKEND_DIR / ".venv" / "Scripts" / "python.exe")
    env = os.environ.copy()
    env["DUKAAN_DATA_DIR"] = str(tmp_dir / "runtime")
    env["DUKAAN_LAUNCH_TOKEN"] = token
    env["DUKAAN_DISABLE_OS_HOOKS"] = "1"
    env["DUKAAN_BACKEND_PORT"] = str(port)

    t0 = time.perf_counter()
    be_proc = subprocess.Popen(
        [py_exe, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    edge_proc = None
    elec_proc = None

    try:
        # Wait up to 15s for backend /health (accept 200 or 401 as listening, check 200 with launch token)
        healthy = False
        for _ in range(150):
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/health",
                    headers={"X-Dukaan-Token": token},
                )
                with urllib.request.urlopen(req, timeout=0.5) as r:
                    if r.status == 200:
                        healthy = True
                        break
            except Exception:
                time.sleep(0.1)
        be_startup_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        be_idle_mb, be_procs = _tree_rss_mb([be_proc.pid])

        # Benchmark Edge --app shell (Lite shell, Option E7) using isolated temp profile
        edge_exe = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        if not edge_exe.exists():
            edge_exe = Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")
        edge_res = {"status": "NOT_AVAILABLE"}
        ui_html = DESKTOP_DIR / "dist" / "index.html"
        if edge_exe.exists() and ui_html.exists():
            te0 = time.perf_counter()
            edge_prof = tmp_dir / "edge_profile"
            edge_proc = subprocess.Popen(
                [
                    str(edge_exe),
                    f"--app={ui_html.as_uri()}",
                    f"--user-data-dir={edge_prof}",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(2.5)
            edge_startup_ms = round((time.perf_counter() - te0) * 1000.0, 1)
            edge_mb, edge_cnt = _tree_rss_mb([edge_proc.pid])
            if edge_mb > 0 and edge_proc.poll() is None:
                edge_res = {
                    "status": "MEASURED",
                    "shell_startup_wait_ms": edge_startup_ms,
                    "edge_tree_rss_mb": edge_mb,
                    "edge_process_count": edge_cnt,
                    "combined_lite_plus_backend_idle_mb": round(edge_mb + be_idle_mb, 1),
                }
            else:
                edge_res = {"status": "NOT VERIFIED", "reason": "Edge process exited immediately or absorbed into existing Edge host"}
            if edge_proc and edge_proc.poll() is None:
                subprocess.run(["taskkill", "/PID", str(edge_proc.pid), "/T", "/F"], capture_output=True)
                edge_proc = None

        # Benchmark Electron 31 process tree + backend on idle, 100k ingest, and forecast
        electron_exe = DESKTOP_DIR / "node_modules" / "electron" / "dist" / "electron.exe"
        electron_res: dict = {"status": "NOT_AVAILABLE"}
        if electron_exe.exists() and (DESKTOP_DIR / "dist-electron" / "main.js").exists():
            tel0 = time.perf_counter()
            e_env = env.copy()
            # Measure Electron shell rendering built index.html without double-spawning uvicorn
            elec_proc = subprocess.Popen(
                [str(electron_exe), str(DESKTOP_DIR)],
                cwd=str(DESKTOP_DIR),
                env=e_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(3.0)
            elec_startup_ms = round((time.perf_counter() - tel0) * 1000.0, 1)
            elec_idle_mb, elec_cnt = _tree_rss_mb([elec_proc.pid])

            # Execute 100k-row CSV ingest & measure combined backend + Electron tree RAM
            t_ing = time.perf_counter()
            _api_call(port, token, "POST", "/api/ingest", {"file_path": str(csv_100k), "table_name": "bench_100k"})
            ing_ms = round((time.perf_counter() - t_ing) * 1000.0, 1)
            be_ing_mb, _ = _tree_rss_mb([be_proc.pid])
            elec_ing_mb, _ = _tree_rss_mb([elec_proc.pid])

            # Execute Forecast on 100k table & measure combined RAM
            t_fc = time.perf_counter()
            _api_call(port, token, "POST", "/api/ml/forecast", {"table_name": "bench_100k", "target_month": 3, "top_n": 10})
            fc_ms = round((time.perf_counter() - t_fc) * 1000.0, 1)
            be_fc_mb, _ = _tree_rss_mb([be_proc.pid])
            elec_fc_mb, _ = _tree_rss_mb([elec_proc.pid])

            if elec_idle_mb > 0 and elec_proc.poll() is None:
                electron_res = {
                    "status": "MEASURED",
                    "electron_startup_wait_ms": elec_startup_ms,
                    "electron_idle_tree_rss_mb": elec_idle_mb,
                    "electron_process_count": elec_cnt,
                    "combined_electron_plus_backend_idle_mb": round(elec_idle_mb + be_idle_mb, 1),
                    "ingest_100k_ms": ing_ms,
                    "backend_after_100k_ingest_mb": be_ing_mb,
                    "combined_after_100k_ingest_mb": round(elec_ing_mb + be_ing_mb, 1),
                    "forecast_100k_ms": fc_ms,
                    "backend_after_forecast_mb": be_fc_mb,
                    "combined_after_forecast_mb": round(elec_fc_mb + be_fc_mb, 1),
                }
            else:
                electron_res = {
                    "status": "NOT VERIFIED",
                    "reason": "Electron GUI tree exited early; backend-only 100k measurements recorded.",
                    "backend_after_100k_ingest_mb": be_ing_mb,
                    "backend_after_forecast_mb": be_fc_mb,
                    "ingest_100k_ms": ing_ms,
                    "forecast_100k_ms": fc_ms,
                }
        hw = probe_hardware()
        out = {
            "machine": {
                "os": f"{platform.platform()} (Build {hw.os_build})",
                "cpu_model": hw.cpu_model,
                "cpu_cores": hw.cpu_cores,
                "installed_ram_gb": hw.installed_ram_gb,
                "available_ram_gb": hw.available_ram_gb,
                "disk_type": hw.disk_type,
            },
            "backend_uvicorn": {
                "healthy": healthy,
                "cold_startup_ms": be_startup_ms,
                "idle_rss_mb": be_idle_mb,
                "process_count": be_procs,
            },
            "edge_app_shell": edge_res,
            "electron_full_app": electron_res,
        }
        res_dir = ROOT / "results"
        res_dir.mkdir(exist_ok=True)
        (res_dir / "full_app_benchmark.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
        print(json.dumps(out, indent=2))
    finally:
        for p in (elec_proc, edge_proc, be_proc):
            if p is not None and p.poll() is None:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
