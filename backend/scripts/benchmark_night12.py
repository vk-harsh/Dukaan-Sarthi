"""Night 12: the sales forecast a shopkeeper sees, scored on the seven-day path itself. Synthetic series only.

    python scripts/benchmark_night12.py dev     <out.json>    series used while choosing
    python scripts/benchmark_night12.py unseen  <out.json>    run once, after docs/night12/FORECAST_PLAN.md is frozen

At every origin the app's own selector (`evaluate_and_select`) sees only the days before it. Nothing here is accuracy in a real shop.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, List

import numpy as np

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from bi_engine import forecast_eval as fe  # noqa: E402

PATTERNS = ("stable", "weekend_heavy", "trend_up", "trend_down", "payday_season", "intermittent", "low_data", "outliers",
            "weekly_off", "long_closure", "returns", "short_stockout", "new_level")
LAST_DAYS = 70  # origins fall in the last ten weeks
PER_PATTERN = {"dev": 3, "unseen": 4}
SEEDS = {"dev": 1200, "unseen": 88000}
SHOPS = {"dev": (42, 7), "unseen": (1201, 1202, 1203)}


def series(name: str, rng: np.random.Generator) -> np.ndarray:
    """One shop. Level, noise, weekday shape and length are drawn, so no two series share them."""
    n = int(rng.integers(100, 260)) if name != "low_data" else int(rng.integers(24, 42))
    t = np.arange(n)
    level = float(rng.uniform(1200, 9000))
    noise = rng.uniform(0.06, 0.28)
    week = np.ones(7) + rng.normal(0, 0.06, 7)
    if name == "weekend_heavy":
        week[[5, 6]] += rng.uniform(0.35, 0.9)
    y = level * week[t % 7]
    if name in ("trend_up", "trend_down"):
        y = y * (1 + (1 if name == "trend_up" else -0.7) * rng.uniform(0.3, 0.9) * t / n)
    if name == "payday_season":
        y = y * (1 + rng.uniform(0.15, 0.4) * (t % 30 < 7))
    y = y * np.exp(rng.normal(0, noise, n) - noise ** 2 / 2)
    if name == "intermittent":
        y = np.where(rng.random(n) < rng.uniform(0.3, 0.55), y * rng.uniform(0.5, 2.0, n), 0.0)
    if name == "outliers":
        for k in rng.choice(n, max(2, n // 25), replace=False):
            y[k] *= rng.uniform(2.2, 5.0)
    if name == "weekly_off":
        y[t % 7 == int(rng.integers(0, 7))] = 0.0
    if name == "long_closure":
        start = n - int(rng.integers(35, 60))
        y[start:start + int(rng.integers(15, 24))] = 0.0
    if name == "returns":
        for k in rng.choice(n, n // 10, replace=False):
            y[k] -= level * rng.uniform(0.4, 1.3)
    if name == "short_stockout":
        start = n - int(rng.integers(16, 50))
        y[start:start + int(rng.integers(4, 8))] *= rng.uniform(0.1, 0.4)
    if name == "new_level":
        y[n - int(rng.integers(25, 55)):] *= rng.choice([0.55, 0.7, 1.4, 1.8])
    return np.round(y, 2)


def seeded_shop(seed: int) -> np.ndarray:
    from bi_engine.forecast_data import prepare_daily_sales
    from bi_engine.op_store import OperationalStore
    from scripts.seed_demo_shop import generate_demo_shop

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        generate_demo_shop(Path(tmp), seed=seed, days=120, end_date=date(2026, 12, 21))
        store = OperationalStore(str(Path(tmp) / "data" / "dukaan_op.sqlite"))
        try:
            return np.array(prepare_daily_sales(store, now=datetime(2026, 12, 22, 9)).net_sales, dtype=float)
        finally:
            store.close()


def all_series(which: str) -> Dict[str, np.ndarray]:
    out = {f"{p}:{k}": series(p, np.random.default_rng([SEEDS[which], i, k])) for i, p in enumerate(PATTERNS) for k in range(PER_PATTERN[which])}
    out.update({f"seeded_shop:{s}": seeded_shop(s) for s in SHOPS[which]})
    return out


def weekday_median(y: np.ndarray, h: int) -> np.ndarray:
    """Median of the same weekday over the last four weeks."""
    n = len(y)
    return np.array([max(0.0, float(np.median(y[[i for i in range(n - 1, -1, -1) if (n + k - i) % 7 == 0][:4] or [n - 1]]))) for k in range(h)])


RULES: Dict[str, Callable[[np.ndarray, int], np.ndarray]] = {
    "last_day": fe.MODELS["last_value"], "mean_7": fe.MODELS["ma_7"],
    "mean_28": lambda y, h: np.full(h, max(0.0, float(np.mean(y[-28:])))),
    "mean_all": fe.MODELS["historical_mean"], "same_weekday": fe.MODELS["seasonal_naive_7"], "weekday_median_4w": weekday_median,
}


def _remember(models: Dict[str, Any]) -> Dict[str, Any]:
    """The same models, each answered once per history. A longer path starts with the shorter one, so 14 days serve every horizon."""
    def wrap(fn: Any) -> Any:
        seen: Dict[bytes, np.ndarray] = {}

        def call(y: np.ndarray, h: int) -> np.ndarray:
            key = y.tobytes()
            if key not in seen or len(seen[key]) < h:
                seen[key] = fn(y, max(14, h))
            return seen[key][:h].copy()
        return call
    return {k: wrap(v) for k, v in models.items()}


def production(y: np.ndarray, single: bool) -> Dict[str, Any]:
    """What the app predicts from this history: its own choice, its own method, its own range. `single` is the app before Night 12."""
    keep = fe.AVERAGE_OF
    try:
        fe.AVERAGE_OF = 99 if single else keep  # never that many methods, so the best single one is used all the way through
        sel = fe.evaluate_and_select(y, horizon=7)
    finally:
        fe.AVERAGE_OF = keep
    return {"pred": np.maximum(0.0, fe.predict_with(sel["methods"], y, 7)), "band": fe.residual_band(sel.get("_residuals") or [])}


def score(which: str, methods: Dict[str, Callable[[np.ndarray], Dict[str, Any]]]) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    for name, y in all_series(which).items():
        n, h = len(y), 7
        scale = float(np.mean(np.abs(y[7:] - y[:-7]))) or None
        for origin in range(max(14, n - LAST_DAYS), n - h + 1):
            truth = y[origin:origin + h]
            for m, fn in methods.items():
                t0 = time.perf_counter()
                got = fn(y[:origin].copy())
                ms = 1000 * (time.perf_counter() - t0)
                e = got["pred"] - truth
                row = {"series": name, "origin": origin, "own_week": (n - origin) % 7 == 0, "method": m, "abs": np.abs(e).round(2).tolist(),
                       "err": float(e.sum()), "actual": float(np.abs(truth).sum()), "scale": scale, "ms": ms}
                if got.get("band"):
                    low, high = np.maximum(0, got["pred"] + got["band"][0]), got["pred"] + got["band"][1]
                    row.update(inside=int(((truth >= low) & (truth <= high)).sum()), width=float((high - low).mean()))
                rows.append(row)
    return {"rows": rows}


def summary(rows: List[Dict[str, Any]], base: str = "app") -> Dict[str, Any]:
    names = sorted({r["series"] for r in rows})
    out: Dict[str, Any] = {}
    # per[method][series]: mean daily error, first-day error, error of the seven-day total
    per: Dict[str, Dict[str, Dict[str, float]]] = {}
    for m in dict.fromkeys(r["method"] for r in rows):
        mine = [r for r in rows if r["method"] == m]
        per[m] = {}
        for s in names:
            r = [x for x in mine if x["series"] == s]
            mae = float(np.mean([x["abs"] for x in r]))
            per[m][s] = {"mae": mae, "first": float(np.mean([x["abs"][0] for x in r])), "week": float(np.mean([abs(x["err"]) for x in r])),
                         "mase": mae / r[0]["scale"] if r[0]["scale"] else float("nan")}
        actual = sum(x["actual"] for x in mine)
        banded = [x for x in mine if "inside" in x]
        out[m] = {
            "origins": len(mine), "mae_by_day": np.mean([x["abs"] for x in mine], axis=0).round(1).tolist(),
            "wape_pct": round(100 * sum(sum(x["abs"]) for x in mine) / actual, 2) if actual else None,
            "bias_per_day": round(sum(x["err"] for x in mine) / (7 * len(mine)), 1),
            "mean_mase": round(float(np.nanmean([v["mase"] for v in per[m].values()])), 3),
            "median_ms": round(float(np.median([x["ms"] for x in mine])), 1),
            "coverage_pct": round(100 * sum(x["inside"] for x in banded) / (7 * len(banded)), 1) if banded else None,
            "mean_width": round(float(np.mean([x["width"] for x in banded])), 0) if banded else None,
        }
    rng = np.random.default_rng(12)
    for m in out:
        if m == base:
            continue
        shown = np.array([np.log((per[m][s][p] + 1e-9) / (per[base][s][p] + 1e-9)) for s in names for p in ("first", "week")]).reshape(-1, 2).mean(axis=1)
        picks = np.exp(np.array([rng.choice(shown, len(shown)).mean() for _ in range(4000)]))
        out[m].update(
            primary=round(float(np.exp(shown.mean())), 4), primary_90pct=[round(float(q), 4) for q in np.quantile(picks, [0.05, 0.95])],
            better_worse=[int((shown < 0).sum()), int((shown > 0).sum())],
            primary_by_pattern={p: round(float(np.exp(np.mean([v for s, v in zip(names, shown) if s.startswith(p + ":")]))), 3)
                                for p in dict.fromkeys(s.split(":")[0] for s in names)})
        for part in ("mae", "first", "week"):
            logs = np.array([np.log((per[m][s][part] + 1e-9) / (per[base][s][part] + 1e-9)) for s in names])
            out[m][f"{part}_ratio"] = round(float(np.exp(logs.mean())), 4)
    for m in out:
        out[m]["per_series"] = {s: [round(per[m][s][p], 1) for p in ("mae", "first", "week")] for s in names}
    return out


def main() -> None:
    which, target = sys.argv[1], Path(sys.argv[2])
    fe.MODELS.update(_remember(dict(fe.MODELS)))
    methods: Dict[str, Any] = {"app": lambda y: production(y, single=True), "average_of_three": lambda y: production(y, single=False)}
    methods.update({k: (lambda y, f=f: {"pred": f(y, 7)}) for k, f in RULES.items()})
    rows = score(which, methods)["rows"]
    report = {"set": which, "date": date.today().isoformat(), "series": len({r["series"] for r in rows}),
              "every_origin": summary(rows), "separate_weeks_only": summary([r for r in rows if r["own_week"]])}
    target.write_text(json.dumps(report, indent=1), encoding="utf-8")
    for m, v in report["every_origin"].items():
        print(m, {k: x for k, x in v.items() if k not in ("primary_by_pattern", "per_series")})


if __name__ == "__main__":
    main()
