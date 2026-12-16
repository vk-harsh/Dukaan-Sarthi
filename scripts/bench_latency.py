"""
Latency benchmark script for Dukaan Sarthi + Assistant.
Measures real median and p95 latency (ms) across 30 runs per endpoint using FastAPI TestClient.
"""

import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))


def _percentile(sorted_vals, pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def main(runs: int = 30) -> None:
    tmp = tempfile.mkdtemp(prefix="dukaan_bench_")
    os.environ["DUKAAN_DATA_DIR"] = tmp
    os.environ["DUKAAN_DB_PATH"] = str(Path(tmp) / "bench.duckdb")
    os.environ["DUKAAN_DISABLE_OS_HOOKS"] = "1"

    from fastapi.testclient import TestClient
    import main as backend_main

    with TestClient(backend_main.app) as client:
        load_res = client.post("/api/sample-datasets/load", json={"filename": "supermart_2yr_sales.csv"})
        assert load_res.status_code == 200
        table = load_res.json()["table_name"]

        benchmarks = [
            ("POST /api/nl2sql (top selling)", lambda: client.post("/api/nl2sql", json={"question": "Top selling products", "active_tables": [table]})),
            ("POST /api/nl2sql (pichle mahine)", lambda: client.post("/api/nl2sql", json={"question": "pichle mahine ki sales", "active_tables": [table]})),
            ("POST /api/ml/forecast", lambda: client.post("/api/ml/forecast", json={"table_name": table, "target_month": 3, "top_n": 10})),
            ("GET /api/ml/alerts", lambda: client.get(f"/api/ml/alerts/{table}")),
            ("GET /api/ml/pricing", lambda: client.get(f"/api/ml/pricing/{table}")),
        ]

        print(f"Benchmarking {runs} runs per endpoint on {table} ({load_res.json()['row_count']} rows):")
        print("| Endpoint | Median (ms) | p95 (ms) | Min (ms) | Max (ms) |")
        print("|---|---:|---:|---:|---:|")
        for label, fn in benchmarks:
            # Warmup
            fn()
            samples = []
            for _ in range(runs):
                t0 = time.perf_counter()
                resp = fn()
                assert resp.status_code == 200
                samples.append((time.perf_counter() - t0) * 1000.0)
            samples.sort()
            med = statistics.median(samples)
            p95 = _percentile(samples, 95)
            print(f"| {label} | {med:.2f} | {p95:.2f} | {samples[0]:.2f} | {samples[-1]:.2f} |")


if __name__ == "__main__":
    main()
