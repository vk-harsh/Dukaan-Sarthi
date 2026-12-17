"""
Phase 9 A8: Performance & Scalability Benchmark across 10k, 100k, and 500k rows.
Measures cold ingestion, NL-to-SQL latency (median & p95), alerts latency, peak RSS memory,
and checks whether any Whisper models are cached locally without network downloads.
Writes results/perf_scale.json.
"""

import csv
import ctypes
import ctypes.wintypes
import json
import os
import platform
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.ml_engine import create_ml_engine
from bi_engine.nl_to_sql import create_nl_to_sql_skill


def _get_rss_mb() -> float:
    """Return current process PeakWorkingSetSize in MiB using Win32 K32GetProcessMemoryInfo."""
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.wintypes.DWORD),
                ("PageFaultCount", ctypes.wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.wintypes.HANDLE
        handle = k32.GetCurrentProcess()
        fn = getattr(k32, "K32GetProcessMemoryInfo", None) or ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), ctypes.wintypes.DWORD]
        fn.restype = ctypes.wintypes.BOOL
        if fn(handle, ctypes.byref(pmc), pmc.cb):
            return round(pmc.PeakWorkingSetSize / (1024 * 1024), 1)
    except Exception:
        pass
    return 0.0


def _machine_specs() -> dict:
    mem_gb = None
    avail_gb = None
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.wintypes.DWORD),
                ("dwMemoryLoad", ctypes.wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        ms = MEMORYSTATUSEX()
        ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            mem_gb = round(ms.ullTotalPhys / (1024 ** 3), 2)
            avail_gb = round(ms.ullAvailPhys / (1024 ** 3), 2)
    except Exception:
        pass
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "machine": platform.machine(),
        "total_ram_gb": mem_gb,
        "available_ram_gb": avail_gb,
    }


def _generate_rows_csv(path: Path, n_rows: int) -> None:
    rng = random.Random(42)
    products = [
        ("Aashirvaad Atta 5kg", "Staples", 240.0),
        ("Tata Salt 1kg", "Staples", 28.0),
        ("Amul Ghee 500ml", "Dairy", 310.0),
        ("Fortune Mustard Oil 1L", "Oils", 155.0),
        ("Maggi Noodles 70g", "Instant", 14.0),
        ("Parle-G Family Pack", "Snacks", 95.0),
        ("Dettol Soap Pack of 4", "Personal Care", 148.0),
        ("Tata Tea Gold 250g", "Beverages", 165.0),
    ]
    customers = ["Sharma Ji", "Verma Stores", "Patel Mart", "Gupta Traders", "Walk-in"]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "invoice_no", "customer_name", "product_name", "category", "payment_mode", "payment_status", "due_days", "due_amount", "quantity", "unit_price", "total_amount", "gst_rate", "gst_amount", "margin_pct", "stock"])
        for i in range(n_rows):
            p, cat, price = products[i % len(products)]
            qty = (i % 5) + 1
            tot = round(price * qty, 2)
            gst = round(tot * 0.05, 2)
            yr = 2025 if i % 2 == 0 else 2026
            mo = (i % 12) + 1
            dy = (i % 28) + 1
            due_d = (i % 45) if (i % 7 == 0) else 0
            due_a = tot if due_d > 0 else 0.0
            w.writerow([
                f"{yr}-{mo:02d}-{dy:02d}",
                f"INV-{i:07d}",
                customers[i % len(customers)],
                p,
                cat,
                "Cash" if i % 3 else "UPI",
                "Overdue" if due_d > 0 else "Paid",
                due_d,
                due_a,
                qty,
                price,
                tot,
                5,
                gst,
                18.0,
                rng.randint(0, 80),
            ])


def bench_size(n_rows: int, tmp_root: Path) -> dict:
    print(f"Running scale benchmark for {n_rows:,} rows...", flush=True)
    csv_path = tmp_root / f"scale_{n_rows}.csv"
    _generate_rows_csv(csv_path, n_rows)

    t_cold0 = time.perf_counter()
    ing = create_ingestion_skill(str(tmp_root / f"scale_{n_rows}.duckdb"))
    ing.ingest_file(str(csv_path), table_name="scale_sales")
    ingest_ms = round((time.perf_counter() - t_cold0) * 1000, 1)

    nl = create_nl_to_sql_skill(ing)
    ml = create_ml_engine(ing)

    queries = ["Top 5 selling products", "total sales by category", "pichle mahine ki sales", "overdue payments"]
    lat_ms = []
    for _ in range(5):
        for q in queries:
            t0 = time.perf_counter()
            nl.generate_sql(q, active_tables=["scale_sales"])
            lat_ms.append((time.perf_counter() - t0) * 1000)

    t_a0 = time.perf_counter()
    ml.compute_alerts_and_reorder("scale_sales")
    alerts_ms = round((time.perf_counter() - t_a0) * 1000, 1)

    lat_ms.sort()
    p95_idx = min(len(lat_ms) - 1, int(0.95 * len(lat_ms)))
    return {
        "rows": n_rows,
        "cold_ingest_ms": ingest_ms,
        "nl2sql_median_ms": round(statistics.median(lat_ms), 2),
        "nl2sql_p95_ms": round(lat_ms[p95_idx], 2),
        "alerts_ms": alerts_ms,
        "peak_rss_mb": _get_rss_mb(),
    }


def _check_local_whisper_cache(tmp_root: Path) -> dict:
    """Check HF / Whisper local cache ONLY (no downloads) and benchmark tiny/base/small if cached."""
    import wave
    import numpy as np

    hf_cache = Path.home() / ".cache" / "huggingface" / "hub"
    found = []
    if hf_cache.exists():
        for d in hf_cache.iterdir():
            if "whisper" in d.name.lower():
                found.append(d.name)

    wav_path = tmp_root / "clip_5s.wav"
    sr = 16000
    t = np.linspace(0, 5.0, sr * 5, endpoint=False)
    tone = (np.sin(2 * np.pi * 440.0 * t) * 1200).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(tone.tobytes())

    timings = {}
    for model_name in ("tiny", "base", "small"):
        cache_match = any(f"whisper-{model_name}" in name.lower() for name in found)
        if not cache_match:
            timings[model_name] = {"status": "NOT CACHED (skipped download)"}
            continue
        try:
            from faster_whisper import WhisperModel
            t0 = time.perf_counter()
            model = WhisperModel(model_name, device="cpu", compute_type="int8", local_files_only=True)
            load_ms = round((time.perf_counter() - t0) * 1000, 1)
            t1 = time.perf_counter()
            segs, _ = model.transcribe(str(wav_path), language="hi", beam_size=1)
            list(segs)
            trans_ms = round((time.perf_counter() - t1) * 1000, 1)
            timings[model_name] = {"status": "MEASURED", "load_ms": load_ms, "transcribe_5s_ms": trans_ms, "rss_after_mb": _get_rss_mb()}
            del model
        except Exception as exc:
            timings[model_name] = {"status": f"ERROR: {exc}"}

    return {
        "whisper_models_cached": found,
        "whisper_timings_5s": timings,
        "whisper_latency_status": "MEASURED (offline local_files_only)" if any(v.get("status") == "MEASURED" for v in timings.values()) else "NOT VERIFIED",
    }


def main() -> None:
    tmp_root = Path(tempfile.mkdtemp(prefix="dukaan_scale_"))
    t_import0 = time.perf_counter()
    import main as _m  # noqa: F401
    cold_import_ms = round((time.perf_counter() - t_import0) * 1000, 1)

    benchmarks = [bench_size(n, tmp_root) for n in (10_000, 100_000, 500_000)]
    out = {
        "machine": _machine_specs(),
        "backend_cold_import_ms": cold_import_ms,
        "benchmarks": benchmarks,
        "whisper_check": _check_local_whisper_cache(tmp_root),
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "perf_scale.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
