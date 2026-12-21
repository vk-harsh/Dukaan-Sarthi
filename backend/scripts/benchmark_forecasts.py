"""
Reproducible synthetic benchmark suite for Night 4 ML evaluation and performance measurement.

Evaluates all 9 forecasting models across 12 distinct synthetic retail demand scenarios
using strict chronological rolling-origin backtesting + separate held-out final windows.
Outputs machine-readable JSON to docs/night4/model_benchmark.json.

IMPORTANT: All numbers are from SYNTHETIC benchmark data only — never presented as
real-world validated shop accuracy.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.demand_inventory import compute_product_demand
from bi_engine.forecast_data import prepare_daily_sales
from bi_engine.forecast_eval import ALL_MODEL_NAMES, ForecastCache, backtest_model, evaluate_and_select
from scripts.seed_demo_shop import generate_demo_shop


def _gen_scenario(name: str, seed: int, days: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(days, dtype=float)
    wd = t.astype(int) % 7
    if name == "stable_daily":
        y = 3500.0 + rng.normal(0, 320, days)
    elif name == "growing_demand":
        y = 2500.0 + 18.0 * t + rng.normal(0, 280, days)
    elif name == "declining_demand":
        y = np.maximum(600.0, 5200.0 - 16.0 * t + rng.normal(0, 260, days))
    elif name == "weekend_heavy":
        mult = np.where(np.isin(wd, [5, 6]), 1.65, 0.85)
        y = 3200.0 * mult + rng.normal(0, 280, days)
    elif name == "weekly_seasonality":
        pat = np.array([0.85, 0.9, 1.0, 1.05, 1.2, 1.55, 1.35])
        y = 3800.0 * pat[wd] + rng.normal(0, 250, days)
    elif name == "intermittent_demand":
        mask = rng.random(days) < 0.35
        y = np.where(mask, rng.uniform(900, 4200, days), 0.0)
    elif name == "sudden_spike":
        y = 3200.0 + rng.normal(0, 260, days)
        if days > 30:
            y[days // 2 : days // 2 + 3] *= 3.2
    elif name == "temporary_closure":
        y = 3400.0 + rng.normal(0, 250, days)
        if days > 50:
            y[25:42] = 0.0  # 17-day closure
    elif name == "stockout_period":
        y = 3600.0 + rng.normal(0, 260, days)
        if days > 40:
            y[18:24] *= 0.25
    elif name == "new_shop_short":
        y = 2800.0 + rng.normal(0, 300, min(days, 14))
    elif name == "high_returns":
        y = 3500.0 + rng.normal(0, 350, days)
        idx = rng.choice(days, size=max(1, days // 12), replace=False)
        y[idx] -= rng.uniform(1200, 2800, size=len(idx))
    elif name == "seasonal_180_365":
        annual = 1.0 + 0.25 * np.sin(2.0 * np.pi * t / 365.0)
        pat = np.array([0.9, 0.92, 0.98, 1.0, 1.15, 1.45, 1.3])
        y = 4000.0 * annual * pat[wd] + rng.normal(0, 300, days)
    else:
        raise ValueError(name)
    return np.maximum(0.0, np.round(y, 2))


def run_benchmark() -> Dict[str, Any]:
    scenarios = [
        ("stable_daily", 90),
        ("growing_demand", 90),
        ("declining_demand", 90),
        ("weekend_heavy", 90),
        ("weekly_seasonality", 90),
        ("intermittent_demand", 90),
        ("sudden_spike", 90),
        ("temporary_closure", 90),
        ("stockout_period", 90),
        ("new_shop_short", 14),
        ("high_returns", 90),
        ("seasonal_180_365", 365),
    ]

    scenario_results: List[Dict[str, Any]] = []
    # Detailed candidate table on canonical 90-day weekly_seasonality + growing_demand
    detailed_tables: Dict[str, List[Dict[str, Any]]] = {}

    for idx, (sc_name, sc_days) in enumerate(scenarios):
        series = _gen_scenario(sc_name, seed=100 + idx, days=sc_days)
        t0 = time.perf_counter()
        sel = evaluate_and_select(series, horizon=7)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        sel.pop("_residuals", None)
        scenario_results.append({
            "scenario": sc_name,
            "days": sc_days,
            "selected_model": sel["selected_model"],
            "selection_reason": sel["selection_reason"],
            "evaluation": sel["evaluation"],
            "baseline_comparison": sel["baseline_comparison"],
            "interval_coverage_pct": sel["interval_coverage_pct"],
            "eval_runtime_ms": elapsed_ms,
        })
        if sc_name in ("weekly_seasonality", "growing_demand", "stable_daily", "intermittent_demand", "seasonal_180_365"):
            detailed_tables[sc_name] = sel["candidates"]

    # End-to-end runtime benchmark on real 90-day SQLite synthetic shop
    with tempfile.TemporaryDirectory(prefix="dukaan_n4_bench_") as tmp:
        data_dir = Path(tmp)
        seed_t0 = time.perf_counter()
        summary = generate_demo_shop(data_dir, seed=42, days=90, end_date=date(2026, 12, 21))
        seed_ms = round((time.perf_counter() - seed_t0) * 1000.0, 1)

        from bi_engine.op_store import OperationalStore
        store = OperationalStore(str(data_dir / "data" / "dukaan_op.sqlite"))
        try:
            prep_t0 = time.perf_counter()
            ds = prepare_daily_sales(store, window_days=366)
            prep_ms = round((time.perf_counter() - prep_t0) * 1000.0, 2)

            cache = ForecastCache()
            cold_t0 = time.perf_counter()
            fc_cold = cache.get_or_compute(store, horizon=7)
            cold_ms = round((time.perf_counter() - cold_t0) * 1000.0, 2)

            warm_t0 = time.perf_counter()
            fc_warm = cache.get_or_compute(store, horizon=7)
            warm_ms = round((time.perf_counter() - warm_t0) * 1000.0, 2)

            dem_t0 = time.perf_counter()
            dem = compute_product_demand(store, window_days=90)
            dem_ms = round((time.perf_counter() - dem_t0) * 1000.0, 2)

            perf = {
                "seed_90d_ms": seed_ms,
                "bills_count": summary["bills"],
                "products_count": summary["products"],
                "daily_sales_prep_ms": prep_ms,
                "daily_series_len": len(ds.net_sales),
                "forecast_cold_eval_ms": cold_ms,
                "forecast_warm_cache_ms": warm_ms,
                "cache_hit_on_second_call": fc_warm.get("cache_hit", False),
                "product_demand_72_items_ms": dem_ms,
                "demo_selected_model": fc_cold["selected_model"],
                "demo_evaluation": fc_cold["evaluation"],
                "demo_interval_coverage_pct": fc_cold["interval_coverage_pct"],
                "demo_candidates": fc_cold["candidates"],
            }
        finally:
            store.close()

    # Check multi-history horizon scaling (7, 14, 30, 90, 180, 365 days)
    horizon_scaling = []
    for n_days in (7, 14, 30, 90, 180, 365):
        s = _gen_scenario("seasonal_180_365", seed=777, days=n_days)
        t0 = time.perf_counter()
        sel = evaluate_and_select(s, horizon=7)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        horizon_scaling.append({
            "history_days": n_days,
            "selected_model": sel["selected_model"],
            "eval_mae": sel["evaluation"]["mae"] if sel["evaluation"] else None,
            "eval_wape": sel["evaluation"]["wape"] if sel["evaluation"] else None,
            "runtime_ms": elapsed_ms,
        })

    report = {
        "disclaimer": "SYNTHETIC BENCHMARK ONLY — not real-world validated shop accuracy.",
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "python_version": sys.version.split()[0],
        },
        "models_evaluated": list(ALL_MODEL_NAMES),
        "scenarios": scenario_results,
        "detailed_tables": detailed_tables,
        "horizon_scaling": horizon_scaling,
        "demo_shop_performance": perf,
    }
    out_path = REPO_ROOT / "docs" / "night4" / "model_benchmark.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_benchmark()
    print(f"Wrote docs/night4/model_benchmark.json")
    print(f"Demo shop ({rep['demo_shop_performance']['bills_count']} bills):")
    print(f"  Selected: {rep['demo_shop_performance']['demo_selected_model']}")
    print(f"  Eval: {rep['demo_shop_performance']['demo_evaluation']}")
    print(f"  Cold eval: {rep['demo_shop_performance']['forecast_cold_eval_ms']} ms | Warm cache: {rep['demo_shop_performance']['forecast_warm_cache_ms']} ms")
    print(f"  Product demand (72 items): {rep['demo_shop_performance']['product_demand_72_items_ms']} ms")
