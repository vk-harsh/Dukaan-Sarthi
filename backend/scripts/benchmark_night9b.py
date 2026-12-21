"""
Night 9B forecast benchmark: the forecast a shopkeeper would have seen on each past day, scored against what
happened next and against simple rules anyone could use.

    python scripts/benchmark_night9b.py --backend <backend folder> --label 9B --out <file.json>

`--backend` picks the code under test, so the same script measures the Night 9A commit (from a separate checkout)
and the Night 9B code. Everything runs on synthetic data in temporary folders; nothing outside `--out` is written.
It never writes docs/night4/model_benchmark.json.

Sections:
- scenarios: the twelve generated series of the Night 4 benchmark (same seeds). At every origin the system picks
  its model from history only (its own selection folds and holdout live inside that history), then forecasts the
  next 1 or 7 days. Scored against the actual days, with the same-day-last-week, last-day and 7-day-average rules.
- shop: a 90-day seeded shop read through SQLite by the app's own forecast function, as of 14:00 on each of the
  last 28 days, while that day is still open. "Tomorrow" is two days past the last closed day.
- later_events: the series and a forecast as of an earlier day, before and after a later cancellation and return.
- empty_shelf: one product sold 5 a day, with 10 days out of stock, and its estimated daily demand.

Numbers are from synthetic data and say nothing about accuracy in a real shop.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import tempfile
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

SCENARIOS = [
    ("stable_daily", 90), ("growing_demand", 90), ("declining_demand", 90), ("weekend_heavy", 90),
    ("weekly_seasonality", 90), ("intermittent_demand", 90), ("sudden_spike", 90), ("temporary_closure", 90),
    ("stockout_period", 90), ("new_shop_short", 14), ("high_returns", 90), ("seasonal_180_365", 365),
]
RULES = {"same_weekday_last_week": "seasonal_naive_7", "last_day": "last_value", "average_7_days": "ma_7"}
SHOP_END = date(2026, 12, 21)


def _metrics(fe: Any, actual: List[float], pred: List[float]) -> Dict[str, Any]:
    import numpy as np
    m = fe.compute_metrics(np.array(actual, dtype=float), np.array(pred, dtype=float))
    return {k: m[k] for k in ("n_obs", "mae", "wape", "bias")}  # WAPE is null when every actual day was zero


def _interval(fe: Any, residuals: List[float]):
    """The live forecast's range: residual quantiles from the selection backtest, used only with 10 or more."""
    import numpy as np
    if len(residuals) < 10:
        return None
    lo, hi = np.quantile(np.array(residuals, dtype=float), [fe.TAIL, 1.0 - fe.TAIL])
    return min(float(lo), 0.0), max(float(hi), 0.0)


def scenario_block(fe: Any, gen: Any, seed_base: int = 100) -> List[Dict[str, Any]]:
    out = []
    for idx, (name, days) in enumerate(SCENARIOS):
        y = gen(name, seed=seed_base + idx, days=days)
        n = len(y)
        for horizon, step in ((1, 1), (7, 7)):
            first = max(7, n - 56)
            origins = list(range(first, n - horizon + 1, step))
            got: Dict[str, Dict[str, List[float]]] = {k: {"a": [], "p": []} for k in ["system", *RULES, *fe.ALL_MODEL_NAMES]}
            lead: Dict[int, Dict[str, List[float]]] = {}
            hits = covered_n = fallback = 0
            picks: Counter = Counter()
            t0 = time.perf_counter()
            for o in origins:
                hist, truth = y[:o], [float(v) for v in y[o:o + horizon]]
                sel = fe.evaluate_and_select(hist, horizon=horizon)
                picks[sel["selected_model"]] += 1
                fallback += sel["evaluation"] is None
                pred = [max(0.0, float(v)) for v in fe.MODELS[sel["selected_model"]](hist, len(truth))]
                got["system"]["a"] += truth
                got["system"]["p"] += pred
                for k, (a, p) in enumerate(zip(truth, pred), start=1):
                    lead.setdefault(k, {"a": [], "p": []})
                    lead[k]["a"].append(a)
                    lead[k]["p"].append(p)
                band = _interval(fe, sel.get("_residuals") or [])
                if band:
                    for a, p in zip(truth, pred):
                        covered_n += 1
                        hits += max(0.0, p + band[0]) <= a <= max(p, p + band[1])
                for label, model in [*RULES.items(), *((m, m) for m in fe.ALL_MODEL_NAMES)]:
                    got[label]["a"] += truth
                    got[label]["p"] += [max(0.0, float(v)) for v in fe.MODELS[model](hist, len(truth))]
            runtime = (time.perf_counter() - t0) * 1000.0
            scores = {k: _metrics(fe, v["a"], v["p"]) for k, v in got.items()}
            best_rule = min(RULES, key=lambda r: scores[r]["mae"] if scores[r]["mae"] is not None else float("inf"))
            out.append({
                "scenario": name, "history_days": n, "horizon": horizon, "origins": len(origins),
                "first_origin_day": first, "last_origin_day": origins[-1] if origins else None,
                "system": scores["system"], "rules": {r: scores[r] for r in RULES}, "best_rule": best_rule,
                "system_beats_best_rule": (scores["system"]["mae"] or 0) < (scores[best_rule]["mae"] or 0),
                "candidates_fixed": {m: scores[m] for m in fe.ALL_MODEL_NAMES},
                "by_lead_day": {str(k): _metrics(fe, v["a"], v["p"]) for k, v in lead.items()} if horizon > 1 else None,
                "range_coverage_pct": round(100.0 * hits / covered_n, 1) if covered_n else None,
                "range_nominal_pct": round(100.0 * (1 - 2 * fe.TAIL), 1),
                "range_days_scored": covered_n,
                "fallback_rate_pct": round(100.0 * fallback / len(origins), 1) if origins else None,
                "models_picked": dict(picks), "runtime_ms": round(runtime, 1),
                "runtime_ms_per_origin": round(runtime / max(1, len(origins)), 2),
            })
    return out


def _shop(tmp: Path) -> Any:
    from scripts.seed_demo_shop import generate_demo_shop
    from bi_engine.op_store import OperationalStore
    generate_demo_shop(tmp, seed=42, days=90, end_date=SHOP_END)
    return OperationalStore(str(tmp / "data" / "dukaan_op.sqlite"))


def shop_block(fe: Any, store: Any) -> Dict[str, Any]:
    from bi_engine.forecast_data import prepare_daily_sales
    final = prepare_daily_sales(store, now=datetime.combine(SHOP_END + timedelta(days=1), datetime.min.time()) + timedelta(hours=12))
    truth = dict(zip(final.dates, final.net_sales))
    rows = {"system_tomorrow": {"a": [], "p": []}, "system_today": {"a": [], "p": []}, **{r: {"a": [], "p": []} for r in RULES}}
    hits = scored = 0
    picks: Counter = Counter()
    t0 = time.perf_counter()
    # The seed draws its last day's bills from the wall clock, so that day is left out: tomorrow ends a day before it.
    origins = [SHOP_END - timedelta(days=k) for k in range(29, 1, -1)]
    for day in origins:
        now = datetime.combine(day, datetime.min.time()) + timedelta(hours=14)
        res = fe.forecast_with_selection(store, horizon=2, now=now, start_from_tomorrow=False)
        if not res.get("enough_data"):
            continue
        picks[res["selected_model"]] += 1
        tmr, today_entry = res["tomorrow"], res["days"][0]
        a_tmr, a_today = truth.get(day + timedelta(days=1)), truth.get(day)
        rows["system_tomorrow"]["a"].append(a_tmr)
        rows["system_tomorrow"]["p"].append(float(tmr["expected"]))
        rows["system_today"]["a"].append(a_today)
        rows["system_today"]["p"].append(float(today_entry["expected"]))
        if tmr["low"] is not None:
            scored += 1
            hits += tmr["low"] <= a_tmr <= tmr["high"]
        hist = prepare_daily_sales(store, now=now, include_partial_today=False).net_sales
        import numpy as np
        for rule, model in RULES.items():  # the same information: closed days only, two steps to tomorrow
            rows[rule]["a"].append(a_tmr)
            rows[rule]["p"].append(max(0.0, float(fe.MODELS[model](np.array(hist, dtype=float), 2)[1])))
    return {
        "as_of": "14:00 on each day, that day still open",
        "origin_dates": [origins[0].isoformat(), origins[-1].isoformat()], "origins": len(origins),
        "tomorrow": _metrics(fe, rows["system_tomorrow"]["a"], rows["system_tomorrow"]["p"]),
        "today": _metrics(fe, rows["system_today"]["a"], rows["system_today"]["p"]),
        "rules_for_tomorrow": {r: _metrics(fe, rows[r]["a"], rows[r]["p"]) for r in RULES},
        "tomorrow_range_coverage_pct": round(100.0 * hits / scored, 1) if scored else None,
        "tomorrow_range_days_scored": scored,
        "models_picked": dict(picks),
        "runtime_ms_per_forecast": round((time.perf_counter() - t0) * 1000.0 / max(1, len(origins)), 1),
    }


def later_events_block(fe: Any, tmp: Path) -> Dict[str, Any]:
    """A cutoff 10 days back. Then a bill from 12 days back is cancelled and one from 14 days back partly returned, today."""
    from scripts.seed_demo_shop import generate_demo_shop
    from bi_engine.forecast_data import prepare_daily_sales, prepare_product_daily_demand
    from bi_engine.ingestion import create_ingestion_skill
    from bi_engine.op_store import OperationalStore
    from bi_engine.returns import ReturnService
    from bi_engine.shop_ops import ShopOperationsService

    end = date.today() - timedelta(days=1)  # the later events are saved today, after every seeded day
    generate_demo_shop(tmp, seed=42, days=90, end_date=end)
    store = OperationalStore(str(tmp / "data" / "dukaan_op.sqlite"))
    ops = ShopOperationsService(store, create_ingestion_skill(str(tmp / "data" / "dukaan.duckdb")))
    cutoff = datetime.combine(end - timedelta(days=10), datetime.min.time()) + timedelta(hours=20)

    def snapshot():
        s = prepare_daily_sales(store, now=cutoff)
        _, demand = prepare_product_daily_demand(store, now=cutoff)
        f = fe.forecast_with_selection(store, horizon=7, now=cutoff, start_from_tomorrow=True)
        return s, demand, f

    s0, d0, f0 = snapshot()
    pick = lambda back: store.conn.execute(  # noqa: E731
        "SELECT invoice_no FROM bills WHERE business_date = ? AND is_cancelled = 0 AND returned_paise = 0 ORDER BY total_paise DESC LIMIT 1",
        ((end - timedelta(days=back)).isoformat(),)).fetchone()[0]
    cancelled, returned = pick(12), pick(14)
    ops.cancel_bill(cancelled, "benchmark: later cancellation")
    line = store.conn.execute("SELECT line_no, quantity_milli FROM bill_items WHERE invoice_no = ? ORDER BY line_no LIMIT 1", (returned,)).fetchone()
    ReturnService(ops).commit(
        invoice_no=returned, items=[{"line_no": int(line[0]), "quantity": 1, "restock": True}], refund_mode="cash", reason="benchmark: later return", confirmed=True,
    )
    s1, d1, f1 = snapshot()
    changed_days = [d.isoformat() for d, a, b in zip(s0.dates, s0.net_sales, s1.net_sales) if abs(a - b) > 1e-6]
    changed_products = sorted(pid for pid in d0 if d0[pid]["quantities"] != d1.get(pid, {}).get("quantities"))
    preds0 = [d["expected"] for d in f0.get("days", [])]
    preds1 = [d["expected"] for d in f1.get("days", [])]
    return {
        "cutoff": cutoff.isoformat(timespec="minutes"),
        "later_events": {"cancelled_bill_day": (end - timedelta(days=12)).isoformat(), "returned_bill_day": (end - timedelta(days=14)).isoformat(), "saved_on": date.today().isoformat()},
        "days_changed_before_cutoff": changed_days,
        "products_with_changed_history": len(changed_products),
        "forecast_changed": preds0 != preds1,
        "forecast_before": preds0, "forecast_after": preds1,
    }


def empty_shelf_block(tmp: Path) -> Dict[str, Any]:
    """Sold 5 a day for 20 days, empty for 10, restocked, sold 5 a day for 10 more. The true pace is 5 a day."""
    from scripts.seed_demo_shop import _backdate_bill
    from bi_engine.demand_inventory import compute_product_demand
    from bi_engine.ingestion import create_ingestion_skill
    from bi_engine.op_store import OperationalStore
    from bi_engine.shop_ops import ShopOperationsService

    (tmp / "data").mkdir(parents=True, exist_ok=True)
    store = OperationalStore(str(tmp / "data" / "dukaan_op.sqlite"))
    ops = ShopOperationsService(store, create_ingestion_skill(str(tmp / "data" / "dukaan.duckdb")))
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=39)
    p = ops.inventory.create_product({"product_name": "Atta 5kg", "unit": "packet", "unit_price": 250, "opening_stock": 100, "track_stock": True})
    pid = int(p["id"])
    ts = lambda d, h=10: datetime.combine(d, datetime.min.time()).timestamp() + h * 3600  # noqa: E731
    with store.transaction() as conn:
        conn.execute("UPDATE products SET created_at = ? WHERE id = ?", (ts(start, 8), pid))
        conn.execute("UPDATE stock_movements SET created_at = ? WHERE product_id = ?", (ts(start, 8), pid))
    for k in range(40):
        day = start + timedelta(days=k)
        if 20 <= k < 30:
            continue  # the shelf is empty
        if k == 30:
            ops.inventory.set_counted_stock(pid, 100, "benchmark restock")
            with store.transaction() as conn:
                conn.execute("UPDATE stock_movements SET created_at = ? WHERE id = (SELECT MAX(id) FROM stock_movements WHERE product_id = ?)", (ts(day, 8), pid))
        bill = ops.commit_bill(customer_name="Walk-in", items=[{"product_id": pid, "product_name": "Atta 5kg", "quantity": 5.0, "unit_price": 250, "gst_rate": 0, "discount_pct": 0}],
                               payment_mode="cash", confirmed=True)
        with store.transaction() as conn:
            _backdate_bill(conn, bill["invoice_no"], day.isoformat(), ts(day))
    item = next(x for x in compute_product_demand(store, now=datetime.combine(end + timedelta(days=1), datetime.min.time()) + timedelta(hours=9), window_days=40)["items"] if x["product_id"] == pid)
    return {
        "true_daily_demand": 5.0,
        "estimated_daily_demand": item["estimated_daily_demand"],
        "method": item["method"], "history_days": item["history_days"], "nonzero_days": item["nonzero_days"],
        "stockout_days_left_out": item.get("stockout_days"),
        "stock": item["stock"], "suggested_order_qty": item["suggested_order_qty"], "needs_reorder": item["needs_reorder"],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = Path(args.out).resolve()
    if out.name == "model_benchmark.json" and out.parent.name == "night4":
        raise SystemExit("Refusing to overwrite the Night 4 benchmark.")
    backend = Path(args.backend).resolve()
    here = Path(__file__).resolve().parent
    sys.path[:] = [str(backend)] + [p for p in sys.path if Path(p or ".").resolve() != here]  # the code under test only
    os.environ["DUKAAN_DISABLE_OS_HOOKS"] = "1"
    from bi_engine import forecast_eval as fe
    from scripts.benchmark_forecasts import _gen_scenario

    t0 = time.perf_counter()
    report: Dict[str, Any] = {
        "label": args.label,
        "disclaimer": "Synthetic data only. Not accuracy in a real shop.",
        "machine": {"platform": platform.platform(), "cpu_count": os.cpu_count(), "python": sys.version.split()[0]},
        "models": list(fe.ALL_MODEL_NAMES), "rules": RULES,
    }
    report["scenarios"] = scenario_block(fe, _gen_scenario)
    for name, block in (("shop", None), ("later_events", later_events_block), ("empty_shelf", empty_shelf_block)):
        with tempfile.TemporaryDirectory(prefix=f"dukaan_n9b_{name}_", ignore_cleanup_errors=True) as tmp:
            os.environ["DUKAAN_DATA_DIR"] = tmp
            try:
                if name == "shop":
                    store = _shop(Path(tmp))
                    report[name] = shop_block(fe, store)
                    store.close()
                else:
                    report[name] = block(fe, Path(tmp)) if name == "later_events" else block(Path(tmp))
            except Exception as exc:  # a section that cannot run on old code is reported, not hidden
                report[name] = {"error": f"{type(exc).__name__}: {exc}"}
    report["total_runtime_s"] = round(time.perf_counter() - t0, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(f"{args.label}: wrote {out} in {report['total_runtime_s']} s")


if __name__ == "__main__":
    main()
