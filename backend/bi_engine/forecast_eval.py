"""
Pure-NumPy sales forecasting suite, chronological rolling-origin backtesting,
unbiased model selection, residual prediction intervals, and safe JSON metadata cache.

Zero external ML frameworks, zero GPU, zero network calls, zero pickle/exec.
All models are strictly causal: predictions at origin t only ever see sales[:t].
"""

from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np

from bi_engine.forecast_data import compute_data_fingerprint, prepare_daily_sales
from bi_engine.op_store import OperationalStore
from bi_engine.sales_forecast import CLOSED_WEEKS, drop_shutdowns, predict as existing_level_weekday

WEEK = 7
# Target central coverage is 90%. Report measured coverage separately.
TAIL = 0.05
MIN_SALE_DAYS = 7
LOW_CONFIDENCE_DAYS = 14
CHALLENGER_MIN_GAIN = 0.02  # challenger must beat best simple baseline MAE by >= 2%

ModelFn = Callable[[np.ndarray, int], np.ndarray]

BASELINE_MODELS = ("last_value", "historical_mean", "ma_7", "seasonal_naive_7", "level_weekday_existing")
ALL_MODEL_NAMES = (
    "last_value",
    "historical_mean",
    "ma_7",
    "seasonal_naive_7",
    "level_weekday_existing",
    "wma_7",
    "ses",
    "holt_damped",
    "ridge_lags",
    "robust_weekly",
    "median_28",
)

MODEL_DISPLAY_NAMES = {
    "last_value": "Last day value (baseline)",
    "historical_mean": "Historical average (baseline)",
    "ma_7": "7-day moving average (baseline)",
    "seasonal_naive_7": "Same weekday last week (baseline)",
    "level_weekday_existing": "Weighted weekday × level (v1)",
    "wma_7": "Weighted 7-day average",
    "ses": "Simple exponential smoothing",
    "holt_damped": "Holt damped trend smoothing",
    "median_28": "Four-week median",
    "robust_weekly": "Robust weekly level and trend",
    "ridge_lags": "Ridge lag regression",
}


# ----------------------------------------------------------------------
# Candidate Models (all strictly causal: use only `sales` history!)
# ----------------------------------------------------------------------

def _clip_nonneg(arr: np.ndarray) -> np.ndarray:
    return np.maximum(0.0, np.asarray(arr, dtype=float))


def model_last_value(sales: np.ndarray, horizon: int) -> np.ndarray:
    val = float(sales[-1]) if len(sales) else 0.0
    return _clip_nonneg(np.full(horizon, val, dtype=float))


def model_historical_mean(sales: np.ndarray, horizon: int) -> np.ndarray:
    val = float(np.mean(sales)) if len(sales) else 0.0
    return _clip_nonneg(np.full(horizon, val, dtype=float))


def model_ma_7(sales: np.ndarray, horizon: int) -> np.ndarray:
    window = sales[-7:] if len(sales) >= 7 else sales
    val = float(np.mean(window)) if len(window) else 0.0
    return _clip_nonneg(np.full(horizon, val, dtype=float))


def model_seasonal_naive_7(sales: np.ndarray, horizon: int) -> np.ndarray:
    if len(sales) == 0:
        return np.zeros(horizon, dtype=float)
    if len(sales) < WEEK:
        return model_historical_mean(sales, horizon)
    last_week = sales[-WEEK:]
    return _clip_nonneg(np.resize(last_week, horizon))


def model_median_28(sales: np.ndarray, horizon: int) -> np.ndarray:
    """Robust level for sparse demand or isolated sale and refund spikes."""
    level = max(0., float(np.median(sales[-28:]))) if len(sales) else 0.
    return np.full(horizon, level)


def model_robust_weekly(sales: np.ndarray, horizon: int) -> np.ndarray:
    """Pool matching weekdays, shrinking weak seasonality toward a robust local level."""
    weeks = min(8, len(sales) // WEEK)
    if weeks < 2:
        return model_ma_7(sales, horizon)
    grid = sales[-weeks * WEEK:].reshape(weeks, WEEK)
    # Trim one high and low day per week to limit isolated spikes and closures.
    levels = np.sort(grid, axis=1)[:, 1:-1].mean(axis=1)
    x = np.arange(weeks)
    center = float(np.median(levels))
    i, j = np.triu_indices(weeks, 1)
    # With four weeks, one week of empty shelves is in half of the pairs and reads as sales falling for good.
    slope = float(np.median((levels[j] - levels[i]) / (j - i))) if weeks >= 5 else 0.
    scatter = float(np.median(np.abs(levels - center)))
    if abs(slope) * (weeks - 1) < 2 * scatter:
        slope = 0.
    slope = float(np.clip(slope, -abs(center) / weeks, abs(center) / weeks))
    level = float(np.median(levels + slope * (weeks - x)))
    differences = grid - levels[:, None]
    profile = np.median(differences, axis=0)
    noise = float(np.median(np.abs(differences - profile)))
    strength = float(np.sqrt(np.mean(profile ** 2)))
    weight = strength ** 2 / (strength ** 2 + noise ** 2 + 1e-9)
    future = np.arange(horizon)
    return _clip_nonneg(level + weight * profile[future % WEEK] + slope * np.minimum(future // WEEK, 2))


def residual_band(residuals: List[float]) -> Optional[Tuple[float, float]]:
    """Finite-sample absolute error rank. Empirical only, with no IID guarantee."""
    n = len(residuals)
    if n < 10:
        return None
    rank = min(n, math.ceil((n + 1) * (1 - 2 * TAIL)))
    radius = float(np.partition(np.abs(residuals), rank - 1)[rank - 1])
    return -radius, radius


def model_existing(sales: np.ndarray, horizon: int) -> np.ndarray:
    if len(sales) == 0 or not np.any(sales > 0):
        return np.zeros(horizon, dtype=float)
    cleaned = drop_shutdowns(sales)
    if len(cleaned) == 0 or not np.any(cleaned > 0):
        return np.zeros(horizon, dtype=float)
    return _clip_nonneg(existing_level_weekday(cleaned, horizon))


def model_wma_7(sales: np.ndarray, horizon: int) -> np.ndarray:
    window = sales[-7:] if len(sales) >= 7 else sales
    if len(window) == 0:
        return np.zeros(horizon, dtype=float)
    weights = np.arange(1, len(window) + 1, dtype=float)
    val = float(np.dot(window, weights) / np.sum(weights))
    return _clip_nonneg(np.full(horizon, val, dtype=float))


def _ses_sse(sales: np.ndarray, alpha: float) -> Tuple[float, float]:
    level = float(sales[0])
    sse = 0.0
    for y in sales[1:]:
        err = float(y) - level
        sse += err * err
        level = alpha * float(y) + (1.0 - alpha) * level
    return sse, level


def model_ses(sales: np.ndarray, horizon: int) -> np.ndarray:
    if len(sales) < 3:
        return model_ma_7(sales, horizon)
    best_level = float(sales[-1])
    best_sse = float("inf")
    for alpha in (0.15, 0.25, 0.35, 0.5, 0.7):
        sse, level = _ses_sse(sales, alpha)
        if sse < best_sse:
            best_sse = sse
            best_level = level
    return _clip_nonneg(np.full(horizon, best_level, dtype=float))


def model_holt_damped(sales: np.ndarray, horizon: int) -> np.ndarray:
    if len(sales) < 10:
        return model_ses(sales, horizon)
    best_sse = float("inf")
    best_state = (float(sales[-1]), 0.0, 0.85)
    for alpha in (0.2, 0.35, 0.5):
        for beta in (0.05, 0.15):
            for phi in (0.8, 0.9):
                level = float(sales[0])
                trend = float(np.mean(sales[1:min(4, len(sales))]) - sales[0]) if len(sales) >= 4 else 0.0
                sse = 0.0
                for y in sales[1:]:
                    yhat = level + phi * trend
                    err = float(y) - yhat
                    sse += err * err
                    new_level = alpha * float(y) + (1.0 - alpha) * (level + phi * trend)
                    trend = beta * (new_level - level) + (1.0 - beta) * phi * trend
                    level = new_level
                if sse < best_sse:
                    best_sse = sse
                    best_state = (level, trend, phi)
    level, trend, phi = best_state
    preds = []
    damp_sum = 0.0
    for h in range(1, horizon + 1):
        damp_sum += phi ** h
        preds.append(level + damp_sum * trend)
    return _clip_nonneg(np.array(preds, dtype=float))


def _ridge_features(history: List[float], idx: int, day_offset_from_end: int) -> List[float]:
    """Strictly causal feature row for position `idx` using only `history[:idx]`."""
    lag1 = history[idx - 1]
    lag7 = history[idx - 7] if idx >= 7 else lag1
    lag14 = history[idx - 14] if idx >= 14 else lag7
    w7 = history[max(0, idx - 7):idx]
    mean7 = float(np.mean(w7))
    med7 = float(np.median(w7))
    std7 = float(np.std(w7)) if len(w7) > 1 else 0.0
    dow = (idx % WEEK)
    angle = 2.0 * math.pi * dow / WEEK
    is_weekend = 1.0 if ((day_offset_from_end % 7) in (5, 6)) else 0.0
    return [lag1, lag7, lag14, mean7, med7, std7, math.sin(angle), math.cos(angle), is_weekend]


def model_ridge_lags(sales: np.ndarray, horizon: int) -> np.ndarray:
    """
    Closed-form L2-regularized Ridge regression with recursive multi-step rollout.
    Uses only strictly lagged features and training-only standardization (zero leakage).
    """
    n = len(sales)
    if n < 28:
        return model_existing(sales, horizon)
    start = 14
    hist = sales.astype(float).tolist()
    X_rows = [_ridge_features(hist, t, t) for t in range(start, n)]
    y_vec = np.array(hist[start:n], dtype=float)
    X = np.array(X_rows, dtype=float)

    # Standardize strictly using training prefix statistics only
    mu = np.mean(X, axis=0)
    sigma = np.std(X, axis=0)
    sigma[sigma < 1e-8] = 1.0
    Xs = (X - mu) / sigma
    Xb = np.hstack([np.ones((Xs.shape[0], 1)), Xs])

    lam = 10.0
    reg = np.eye(Xb.shape[1]) * lam
    reg[0, 0] = 0.0  # do not regularize intercept
    try:
        weights = np.linalg.solve(Xb.T @ Xb + reg, Xb.T @ y_vec)
    except np.linalg.LinAlgError:
        return model_existing(sales, horizon)

    # Recursive causal rollout — each predicted step appends to a local copy of history
    roll = list(hist)
    preds: List[float] = []
    # Cap wild extrapolation by keeping predictions within [0, 3 * p95]
    cap = max(float(np.percentile(sales[sales > 0], 95)) * 2.5 if np.any(sales > 0) else 0.0, float(np.max(sales)) * 1.5)
    for _ in range(horizon):
        t = len(roll)
        feat = np.array(_ridge_features(roll, t, t), dtype=float)
        fs = (feat - mu) / sigma
        fb = np.concatenate([[1.0], fs])
        yhat = float(np.clip(fb @ weights, 0.0, cap))
        preds.append(yhat)
        roll.append(yhat)
    return np.array(preds, dtype=float)


MODELS: Dict[str, ModelFn] = {
    "last_value": model_last_value,
    "historical_mean": model_historical_mean,
    "ma_7": model_ma_7,
    "seasonal_naive_7": model_seasonal_naive_7,
    "level_weekday_existing": model_existing,
    "wma_7": model_wma_7,
    "ses": model_ses,
    "holt_damped": model_holt_damped,
    "median_28": model_median_28,
    "robust_weekly": model_robust_weekly,
    "ridge_lags": model_ridge_lags,
}


AVERAGE_OF = 3
AVERAGE_NAME = "average_of_three"


def predict_with(methods: Sequence[str], sales: np.ndarray, horizon: int) -> np.ndarray:
    """One method as it is; several as their plain average, with the shop's weekly closed day kept at zero."""
    if len(methods) == 1:
        return MODELS[methods[0]](sales, horizon)
    path = np.mean([np.maximum(0.0, MODELS[m](sales, horizon)) for m in methods], axis=0)
    n = len(sales)
    if n >= CLOSED_WEEKS * WEEK:
        off = np.array([not np.any(sales[[n + k - WEEK * back for back in range(1, CLOSED_WEEKS + 1)]]) for k in range(WEEK)])
        if off.any() and not off.all():
            path[off[np.arange(horizon) % WEEK]] = 0.0
    return path


# ----------------------------------------------------------------------
# Metrics (safe zero handling — never outputs NaN, Infinity, or "100 - WAPE")
# ----------------------------------------------------------------------

def compute_metrics(actuals: np.ndarray, preds: np.ndarray, naive_scale: Optional[float] = None) -> Dict[str, Any]:
    a = np.asarray(actuals, dtype=float)
    p = np.asarray(preds, dtype=float)
    n = int(len(a))
    if n == 0:
        return {"n_obs": 0, "mae": None, "rmse": None, "wape": None, "bias": None, "mase": None}
    errors = p - a
    abs_err = np.abs(errors)
    mae = float(np.mean(abs_err))
    rmse = float(np.sqrt(np.mean(errors ** 2)))
    bias = float(np.mean(errors))
    denom = float(np.sum(np.abs(a)))
    wape = round(100.0 * float(np.sum(abs_err)) / denom, 2) if denom > 1e-9 else None
    mase = round(mae / naive_scale, 3) if (naive_scale is not None and naive_scale > 1e-9) else None
    return {
        "n_obs": n,
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "wape": wape,
        "bias": round(bias, 2),
        "mase": mase,
    }


@dataclass
class BacktestResult:
    model: str
    horizon: int
    n_windows: int
    n_obs: int
    mae: Optional[float]
    rmse: Optional[float]
    wape: Optional[float]
    bias: Optional[float]
    mase: Optional[float]
    runtime_ms: float
    residuals: List[float]
    by_horizon_abs_rel: Dict[int, List[float]]


def backtest_model(
    model_name: Union[str, Sequence[str]],
    sales: np.ndarray,
    horizon: int = 7,
    step: int = 7,
    min_train: Optional[int] = None,
    max_origins: int = 12,
) -> BacktestResult:
    """
    Strict chronological expanding-window rolling-origin backtest.
    At every origin `t`, the model receives ONLY `sales[:t]` and predicts `horizon` steps ahead.
    """
    methods = (model_name,) if isinstance(model_name, str) else tuple(model_name)
    model_name = methods[0] if len(methods) == 1 else AVERAGE_NAME
    n = len(sales)
    if min_train is None:
        min_train = max(14, min(42, n // 2))
    if n <= min_train:
        return BacktestResult(model_name, horizon, 0, 0, None, None, None, None, None, 0.0, [], {})

    origins = list(range(min_train, n, max(1, step)))
    if len(origins) > max_origins:
        origins = origins[-max_origins:]

    # In-sample seasonal/lag-1 naive scale for MASE computed strictly before first evaluation origin
    first_orig = origins[0]
    if first_orig > WEEK:
        naive_scale = float(np.mean(np.abs(sales[WEEK:first_orig] - sales[:first_orig - WEEK])))
    elif first_orig > 1:
        naive_scale = float(np.mean(np.abs(sales[1:first_orig] - sales[:first_orig - 1])))
    else:
        naive_scale = None

    actuals: List[float] = []
    preds: List[float] = []
    residuals: List[float] = []
    by_h: Dict[int, List[float]] = {}
    t0 = time.perf_counter()
    windows = 0
    for orig in origins:
        h_eff = min(horizon, n - orig)
        if h_eff <= 0:
            continue
        yhat = predict_with(methods, sales[:orig], h_eff)
        ytrue = sales[orig:orig + h_eff]
        windows += 1
        for k in range(h_eff):
            a_val = float(ytrue[k])
            p_val = float(yhat[k])
            actuals.append(a_val)
            preds.append(p_val)
            residuals.append(a_val - p_val)  # signed residual: actual - pred
            if p_val > 1e-9:
                by_h.setdefault(k + 1, []).append(a_val / p_val)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    m = compute_metrics(np.array(actuals), np.array(preds), naive_scale=naive_scale)
    return BacktestResult(
        model=model_name,
        horizon=horizon,
        n_windows=windows,
        n_obs=m["n_obs"],
        mae=m["mae"],
        rmse=m["rmse"],
        wape=m["wape"],
        bias=m["bias"],
        mase=m["mase"],
        runtime_ms=round(elapsed_ms, 2),
        residuals=residuals,
        by_horizon_abs_rel=by_h,
    )


def evaluate_and_select(
    sales: np.ndarray,
    horizon: int = 7,
    holdout_days: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Two-stage unbiased evaluation:
    1. Evaluates candidates at the requested `horizon` (falling back honestly to a smaller
       evaluated horizon only when history is too short, recording both explicitly).
    2. When enough history exists (>= 42 days), reserves the final `holdout_days` strictly
       for reporting unbiased performance of the selected model (never used for selection!).
    3. Names the best single method: a simple baseline unless a more complex challenger improves MAE by >= 2%.
    4. Predicts with the average of the three methods with the lowest past error (docs/night12/FORECAST_PLAN.md).
       `methods` holds what to pass to `predict_with`; `best_single` is step 3.
    """
    n = len(sales)
    req_h = max(1, int(horizon))
    eval_h = req_h if n >= (req_h + 21) else min(req_h, max(1, min(7, n // 4)))
    if holdout_days is None:
        holdout_days = min(max(7, eval_h), max(7, n // 5)) if n >= 42 else 0
        if n - holdout_days < 28:
            holdout_days = min(7, max(0, n - 28))

    sel_sales = sales[:n - holdout_days] if holdout_days > 0 else sales
    eligible = [m for m in ALL_MODEL_NAMES if (m != "ridge_lags" or len(sel_sales) >= 35)]

    candidates: List[Dict[str, Any]] = []
    bt_map: Dict[str, BacktestResult] = {}
    for name in eligible:
        try:
            bt = backtest_model(name, sel_sales, horizon=eval_h, step=max(1, min(7, eval_h)))
            bt_map[name] = bt
            candidates.append({
                "model": name,
                "display_name": MODEL_DISPLAY_NAMES[name],
                "is_baseline": name in BASELINE_MODELS,
                "n_windows": bt.n_windows,
                "n_obs": bt.n_obs,
                "mae": bt.mae,
                "rmse": bt.rmse,
                "wape": bt.wape,
                "bias": bt.bias,
                "mase": bt.mase,
                "runtime_ms": bt.runtime_ms,
            })
        except Exception:
            continue

    scored = [c for c in candidates if c["mae"] is not None]
    if not scored:
        # Cold-start / too short for rolling-origin evaluation -> safe established fallback
        return {
            "selected_model": "level_weekday_existing",
            "methods": ["level_weekday_existing"],
            "best_single": "level_weekday_existing",
            "display_name": MODEL_DISPLAY_NAMES["level_weekday_existing"],
            "selection_reason": "Insufficient history for rolling-origin backtest; using established weekday×level fallback.",
            "requested_horizon": req_h,
            "evaluated_horizon": eval_h,
            "holdout_days": 0,
            "evaluation": None,
            "baseline_comparison": None,
            "interval_coverage_pct": None,
            "candidates": candidates,
        }

    # A tie goes to the earlier, simpler model in the fixed list. Breaking it on measured runtime made the
    # same data pick different models from one run to the next.
    scored_baselines = sorted([c for c in scored if c["is_baseline"]], key=lambda x: x["mae"])
    best_base = scored_baselines[0] if scored_baselines else sorted(scored, key=lambda x: x["mae"])[0]
    best_overall = sorted(scored, key=lambda x: x["mae"])[0]

    if best_overall["is_baseline"]:
        chosen = best_overall
        reason = f"Selected baseline '{chosen['model']}' (lowest MAE {chosen['mae']})."
    elif best_base["mae"] > 0 and (best_base["mae"] - best_overall["mae"]) / best_base["mae"] >= CHALLENGER_MIN_GAIN:
        gain_pct = round(100.0 * (best_base["mae"] - best_overall["mae"]) / best_base["mae"], 1)
        chosen = best_overall
        reason = f"Selected '{chosen['model']}' ({gain_pct}% lower MAE than best baseline '{best_base['model']}')."
    else:
        chosen = best_base
        reason = (
            f"Retained simpler baseline '{chosen['model']}' (challenger '{best_overall['model']}' "
            f"did not beat baseline MAE by >={int(CHALLENGER_MIN_GAIN * 100)}%)."
        )

    best_single = chosen["model"]
    methods = [best_single]
    if len(scored) >= AVERAGE_OF:
        # sorted() is stable, so a tie again goes to the earlier, simpler method.
        methods = [c["model"] for c in sorted(scored, key=lambda x: x["mae"])[:AVERAGE_OF]]
        joint = backtest_model(methods, sel_sales, horizon=eval_h, step=max(1, min(7, eval_h)))
        names = ", ".join(MODEL_DISPLAY_NAMES[m] for m in methods)
        chosen = {"model": AVERAGE_NAME, "display_name": f"Average of: {names}", **{
            k: getattr(joint, k) for k in ("n_windows", "n_obs", "mae", "rmse", "wape", "bias", "mase")}}
        reason = f"Average of the {AVERAGE_OF} methods with the lowest past error: {names}."
        bt_map[AVERAGE_NAME] = joint

    # Calibrate a one-day range with a longer error history.
    calibration = bt_map[chosen["model"]]
    if eval_h == 1 and calibration.n_windows == 12:
        calibration = backtest_model(methods, sel_sales, horizon=1, step=1, max_origins=35)

    # Final unbiased held-out evaluation (ONLY evaluated on the untouched tail!)
    holdout_metrics: Optional[Dict[str, Any]] = None
    base_seen: Dict[str, Any] = best_base
    interval_coverage_pct: Optional[float] = None
    if holdout_days > 0 and n > holdout_days:
        train_tail = sales[:n - holdout_days]
        actual_tail = sales[n - holdout_days:]
        sel_bt = calibration
        pred_tail = predict_with(methods, train_tail, len(actual_tail))
        naive_scale = float(np.mean(np.abs(train_tail[WEEK:] - train_tail[:-WEEK]))) if len(train_tail) > WEEK else None
        hm = compute_metrics(actual_tail, pred_tail, naive_scale=naive_scale)
        # The simple rule is scored on the same days. Its error on earlier, easier days beside ours looked like a win for it.
        base_seen = compute_metrics(actual_tail, predict_with([best_base["model"]], train_tail, len(actual_tail)), naive_scale=naive_scale)
        holdout_metrics = {
            "evaluation_set": "held_out",
            "requested_horizon": req_h,
            "evaluated_horizon": eval_h,
            "n_obs": hm["n_obs"],
            "n_windows": 1,
            "mae": hm["mae"],
            "rmse": hm["rmse"],
            "wape": hm["wape"],
            "bias": hm["bias"],
            "mase": hm["mase"],
        }
        # Measure empirical coverage of our residual interval on the held-out tail
        band = residual_band(sel_bt.residuals)
        if band is not None:
            lo_q, hi_q = band
            covered = sum(
                1 for a_val, p_val in zip(actual_tail, pred_tail)
                if (p_val + lo_q) <= a_val <= (p_val + hi_q)
            )
            interval_coverage_pct = round(100.0 * covered / len(actual_tail), 1)

    eval_summary = holdout_metrics or {
        "evaluation_set": "rolling_origin",
        "requested_horizon": req_h,
        "evaluated_horizon": eval_h,
        "n_obs": chosen["n_obs"],
        "n_windows": chosen["n_windows"],
        "mae": chosen["mae"],
        "rmse": chosen["rmse"],
        "wape": chosen["wape"],
        "bias": chosen["bias"],
        "mase": chosen["mase"],
    }

    return {
        "selected_model": chosen["model"],
        "methods": methods,
        "best_single": best_single,
        "display_name": chosen["display_name"],
        "selection_reason": reason,
        "requested_horizon": req_h,
        "evaluated_horizon": eval_h,
        "holdout_days": holdout_days,
        "evaluation": eval_summary,
        "baseline_comparison": {
            "best_baseline": best_base["model"],
            "best_baseline_name": MODEL_DISPLAY_NAMES[best_base["model"]].replace(" (baseline)", ""),
            "best_baseline_mae": base_seen["mae"],
            "best_baseline_wape": base_seen["wape"],
        },
        "interval_coverage_pct": interval_coverage_pct,
        "candidates": candidates,
        "_residuals": calibration.residuals,
    }


def _localize_selection_reason(reason: str, model: Optional[str], lang: str, more_days: Optional[int] = None) -> str:
    if more_days is not None:
        if lang == "hi":
            return f"अनुमान के लिए अभी {more_days} दिन के बिल और चाहिए।"
        if lang == "hinglish":
            return f"Andaza lagane ke liye abhi {more_days} din ke bill aur chahiye."
        return f"{more_days} more day{'s' if more_days != 1 else ''} of sales needed before forecasting."
    if not model:
        return reason
    if lang == "hi":
        return f"पिछले ऐतिहासिक त्रुटि मूल्यांकन के आधार पर '{model}' चुना गया।"
    if lang == "hinglish":
        return f"Pichhle backtest ke aadhar par '{model}' chuna gaya."
    return reason


@lru_cache(maxsize=4)
def _choose(history: bytes) -> Dict[str, Any]:
    """The choice depends on finished days only, so a bill saved this morning does not repeat the whole comparison."""
    return evaluate_and_select(np.frombuffer(history, dtype=float), horizon=WEEK)


def forecast_with_selection(
    op_store: OperationalStore,
    horizon: int = 7,
    now: Optional[datetime] = None,
    lang: str = "en",
    start_from_tomorrow: bool = False,
) -> Dict[str, Any]:
    """
    Generate sales forecasts for `horizon` days (1, 7, 14, 30) using the automatically selected
    methods and empirical residual-calibrated prediction intervals.

    There is one forecast path per shop and day. The methods are always chosen on their seven-day error, and any horizon is
    the first part (or the continuation) of that same path. So "tomorrow" is one number, whoever asks and for how many days.
    `week` is always the seven days from tomorrow; `days_total` is the sum of `days`. Both are added up before rounding.

    Date semantics:
    - Training strictly excludes an unclosed current day (`include_partial_today=False`).
    - `tomorrow` ALWAYS represents `today + timedelta(days=1)` — NEVER substituted with today!
    - When `start_from_tomorrow=True`, `days` starts directly on `today + 1` (so horizon=1 returns [tomorrow]).
    - When `start_from_tomorrow=False` and today is open, `days` starts on `today` (includes_today=True)
      and we generate at least 2 recursive steps internally so `tomorrow` is always accurate.
    """
    ref_now = now or datetime.now()
    series = prepare_daily_sales(op_store, now=ref_now, window_days=366, include_partial_today=False)
    horizon = max(1, min(30, int(horizon)))
    today = series.as_of_date
    tomorrow_date = today + timedelta(days=1)
    start_day = tomorrow_date if (series.today_closed or start_from_tomorrow) else today
    includes_today = start_day == today

    sales_arr = np.array(series.net_sales, dtype=float)
    basis_days = series.basis_days
    low_confidence = basis_days < LOW_CONFIDENCE_DAYS

    if basis_days < MIN_SALE_DAYS:
        more = MIN_SALE_DAYS - basis_days
        return {
            "enough_data": False,
            "basis_days": basis_days,
            "undated_cancellations": int(series.undated_cancellations),
            "low_confidence": True,
            "horizon": horizon,
            "today_date": today.isoformat(),
            "tomorrow_date": tomorrow_date.isoformat(),
            "includes_today": includes_today,
            "target_date_start": start_day.isoformat(),
            "target_date_end": (start_day + timedelta(days=horizon - 1)).isoformat(),
            "selected_model": None,
            "display_name": None,
            "selection_reason": _localize_selection_reason("", None, lang, more_days=more),
            "evaluation": None,
            "interval_coverage_pct": None,
            "baseline_comparison": None,
            "evaluated_at": ref_now.isoformat(timespec="seconds"),
            "tomorrow": None,
            "week": None,
            "days_total": None,
            "days": [],
            "candidates": [],
        }

    sel = _choose(sales_arr.tobytes())
    chosen_name = sel["selected_model"]
    # Generate enough steps from the first predicted date (today if open, else tomorrow) so tomorrow is exact
    base_pred_start = tomorrow_date if series.today_closed else today
    steps_needed = (start_day - base_pred_start).days + horizon
    steps_needed = max(steps_needed, (tomorrow_date - base_pred_start).days + WEEK)
    all_preds = predict_with(sel["methods"], sales_arr, steps_needed)
    # What is already sold today is certain, so today's estimate is never below it.
    sold_today = 0.0
    if includes_today:
        running = prepare_daily_sales(op_store, now=ref_now, window_days=1, include_partial_today=True)
        sold_today = running.net_sales[-1] if running.dates and running.dates[-1] == today else 0.0

    residuals = sel.get("_residuals") or []
    band = residual_band(residuals)
    if band is not None:
        lo_offset, hi_offset = band
        interval_method = "empirical_residuals"
    else:
        lo_offset, hi_offset = None, None
        interval_method = "preliminary_unavailable"

    def _value(day_date: date) -> float:
        value = max(0.0, float(all_preds[(day_date - base_pred_start).days]))
        return max(value, sold_today) if day_date == today else value

    def _sum(first: date, count: int) -> Dict[str, Any]:
        total = sum(_value(first + timedelta(days=i)) for i in range(count))
        return {"from": first.isoformat(), "to": (first + timedelta(days=count - 1)).isoformat(), "days": count,
                "expected": round(total), "daily_mean": round(total / count)}

    def _entry_for(day_date: date) -> Dict[str, Any]:
        exp_val = _value(day_date)
        if lo_offset is not None and hi_offset is not None:
            low_val = max(0.0, exp_val + lo_offset, sold_today if day_date == today else 0.0)
            high_val = max(exp_val, exp_val + hi_offset)
        else:
            low_val = None
            high_val = None
        return {
            "business_date": day_date.isoformat(),
            "expected": round(exp_val),
            "low": round(low_val) if low_val is not None else None,
            "high": round(high_val) if high_val is not None else None,
        }

    days_out = [_entry_for(start_day + timedelta(days=i)) for i in range(horizon)]
    tomorrow_entry = _entry_for(tomorrow_date)

    return {
        "enough_data": True,
        "basis_days": basis_days,
        "undated_cancellations": int(series.undated_cancellations),
        "history_days": len(sales_arr),
        "history_end": series.dates[-1].isoformat() if series.dates else None,  # the last day the forecast learned from
        "low_confidence": low_confidence,
        "horizon": horizon,
        "requested_horizon": horizon,
        "evaluated_horizon": sel["evaluated_horizon"],
        "today_date": today.isoformat(),
        "tomorrow_date": tomorrow_date.isoformat(),
        "includes_today": includes_today,
        "target_date_start": days_out[0]["business_date"],
        "target_date_end": days_out[-1]["business_date"],
        "selected_model": chosen_name,
        "methods": sel["methods"],
        "display_name": sel["display_name"],
        "selection_reason": _localize_selection_reason(sel["selection_reason"], chosen_name, lang),
        "interval_method": interval_method,
        "interval_coverage_pct": sel["interval_coverage_pct"],
        "evaluation": sel["evaluation"] and {**sel["evaluation"], "requested_horizon": horizon},
        "baseline_comparison": sel["baseline_comparison"],
        "evaluated_at": ref_now.isoformat(timespec="seconds"),
        "tomorrow": tomorrow_entry,
        "week": _sum(tomorrow_date, WEEK),
        "days_total": _sum(start_day, horizon),
        "days": days_out,
        "candidates": sel["candidates"],
    }


# ----------------------------------------------------------------------
# Thread-safe, fingerprint-invalidated cache (pure JSON metadata only)
# ----------------------------------------------------------------------

class ForecastCache:
    """Reuses evaluated forecasts until bills/returns/cancellations/day-closes change."""

    def __init__(self, cache_path: Optional[Path] = None):
        self._lock = threading.Lock()
        self._mem: Dict[str, Tuple[str, Dict[str, Any]]] = {}
        self._cache_path = cache_path

    def get_or_compute(
        self,
        op_store: OperationalStore,
        horizon: int = 7,
        now: Optional[datetime] = None,
        lang: str = "en",
        start_from_tomorrow: bool = False,
    ) -> Dict[str, Any]:
        today_key = (now or datetime.now()).date().isoformat()
        fp = compute_data_fingerprint(op_store)
        key = f"{op_store.db_path}:{today_key}:{horizon}:{lang}:{int(start_from_tomorrow)}"
        with self._lock:
            hit = self._mem.get(key)
            if hit and hit[0] == fp:
                return {**hit[1], "cache_hit": True}
            result = forecast_with_selection(op_store, horizon=horizon, now=now, lang=lang, start_from_tomorrow=start_from_tomorrow)
            self._mem[key] = (fp, result)
            if self._cache_path:
                try:
                    self._cache_path.parent.mkdir(parents=True, exist_ok=True)
                    meta = {
                        "fingerprint": fp,
                        "key": key,
                        "selected_model": result.get("selected_model"),
                        "evaluated_at": result.get("evaluated_at"),
                        "evaluation": result.get("evaluation"),
                    }
                    self._cache_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
                except Exception:
                    pass
            return {**result, "cache_hit": False}

    def invalidate(self) -> None:
        with self._lock:
            self._mem.clear()
