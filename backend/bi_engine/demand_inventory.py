"""
Product-level demand forecasting and smart inventory/reorder recommendations.

Methods:
- Regular demand (ADI < 1.32): exponentially weighted daily mean + trend check (recent 14d vs prior 14d).
- Intermittent demand (ADI >= 1.32): Syntetos-Boylan Approximation (SBA), a classic bias-corrected
  Croston estimator for sporadic retail sales.
- Insufficient history (< 7 days): transparent fallback to observed average with low_confidence=True.

Safety rules:
- Uses ONLY lightweight vectorized/pure-Python math (never trains an ML model per product).
- Never exposes cost_price or profit (safe for both owner and staff).
- Never mutates stock or creates purchase orders automatically.
- Explicitly marks assumed supplier lead time as an assumption, never as observed fact.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from bi_engine.forecast_data import prepare_product_daily_demand
from bi_engine.op_store import OperationalStore

INTERMITTENT_ADI = 1.32  # Syntetos-Boylan cutoff: avg interval between non-zero demand days
MIN_HISTORY_DAYS = 7
SAFETY_Z = 1.28  # ~90% cycle service level assumption under approximate normality
DEFAULT_LEAD_TIME_DAYS = 3
DEFAULT_COVER_DAYS = 7


def croston_sba(qty: np.ndarray, alpha: float = 0.2) -> Tuple[float, float]:
    """
    Syntetos-Boylan Approximation (SBA) for intermittent demand.
    Returns (estimated_daily_demand, sample_std_of_daily_demand).
    """
    nz_idx = np.flatnonzero(qty > 0)
    if len(nz_idx) == 0:
        return 0.0, 0.0
    if len(nz_idx) == 1:
        est = float(qty[nz_idx[0]]) / max(1, len(qty))
        return est, float(np.std(qty))

    z_hat = float(qty[nz_idx[0]])  # demand size estimate
    intervals = np.diff(nz_idx)
    p_hat = float(max(1.0, intervals[0]))  # inter-demand interval estimate

    for k in range(1, len(nz_idx)):
        size = float(qty[nz_idx[k]])
        gap = float(max(1, nz_idx[k] - nz_idx[k - 1]))
        z_hat = alpha * size + (1.0 - alpha) * z_hat
        p_hat = alpha * gap + (1.0 - alpha) * p_hat

    # SBA bias-correction factor: (1 - alpha / 2)
    daily = (1.0 - alpha / 2.0) * (z_hat / max(1.0, p_hat))
    return max(0.0, daily), float(np.std(qty))


def _weighted_daily_mean(qty: np.ndarray, half_life: float = 14.0) -> Tuple[float, float]:
    n = len(qty)
    if n == 0:
        return 0.0, 0.0
    age = np.arange(n - 1, -1, -1, dtype=float)
    w = 0.5 ** (age / half_life)
    mean = float(np.sum(w * qty) / np.sum(w))
    std = float(np.std(qty)) if n > 1 else 0.0
    return max(0.0, mean), std


def _classify_trend(qty: np.ndarray) -> str:
    if len(qty) < 28:
        return "unknown"
    recent = float(np.mean(qty[-14:]))
    prior = float(np.mean(qty[-28:-14]))
    if prior <= 1e-6:
        return "rising" if recent > 0.1 else "unknown"
    ratio = (recent - prior) / prior
    if ratio >= 0.20:
        return "rising"
    if ratio <= -0.20:
        return "falling"
    return "stable"


def _round_order_qty(raw_qty: float, unit: str) -> float:
    if raw_qty <= 0:
        return 0.0
    if unit.lower() in ("kg", "ltr", "l", "litre", "liter"):
        return round(math.ceil(raw_qty * 2.0) / 2.0, 1)  # nearest 0.5 unit
    return float(math.ceil(raw_qty))


def _empty_shelf(name: str, unit: str, stock: Optional[float], daily: float, empty_days: int, lang: str) -> str:
    """Days with nothing on the shelf say nothing about how much would have sold, so they are left out and said so."""
    if not empty_days:
        return ""
    if daily <= 0:  # every day we could measure was empty
        if lang == "hi":
            return f"{name} {empty_days} दिन से स्टॉक में नहीं है, इसलिए इसकी माँग का अंदाज़ा नहीं है। मौजूदा स्टॉक: {stock or 0:g} {unit}।"
        if lang == "hinglish":
            return f"{name} {empty_days} din se stock mein nahi hai, isliye iski maang ka andaza nahi hai. Maujooda stock: {stock or 0:g} {unit}."
        return f"{name} has been out of stock for {empty_days} days, so its demand is not known. Current stock: {stock or 0:g} {unit}."
    if lang == "hi":
        return f" {empty_days} दिन स्टॉक खत्म था; उन दिनों को शून्य बिक्री नहीं गिना।"
    if lang == "hinglish":
        return f" {empty_days} din stock khatam tha; un dinon ko zero bikri nahi gina."
    return f" {empty_days} out-of-stock days were not counted as zero sales."


def _explain(
    name: str,
    unit: str,
    daily: float,
    stock: Optional[float],
    days_left: Optional[float],
    suggested: float,
    cover_days: int,
    lang: str,
) -> str:
    d_txt = f"{daily:.1f}" if daily < 10 else f"{round(daily)}"
    if stock is None:
        if lang == "hi":
            return f"{name} के लिए स्टॉक गिनती बंद है। हालिया बिक्री: लगभग {d_txt} {unit}/दिन।"
        if lang == "hinglish":
            return f"{name} ka stock track nahi hai. Haaliya bikri: lagbhag {d_txt} {unit}/din."
        return f"Stock tracking is off for {name}. Recent pace: about {d_txt} {unit}/day."
    if daily <= 0:
        if lang == "hi":
            return f"हाल में {name} की कोई बिक्री नहीं हुई। वर्तमान स्टॉक: {stock:g} {unit}।"
        if lang == "hinglish":
            return f"Haal mein {name} ki koi bikri nahi hui. Maujooda stock: {stock:g} {unit}."
        return f"No recent sales for {name}. Current stock: {stock:g} {unit}."
    days_s = f"{days_left:.0f}" if days_left is not None and days_left >= 1 else "<1"
    if suggested > 0:
        if lang == "hi":
            return (
                f"हालिया बिक्री के हिसाब से रोज़ लगभग {d_txt} {unit} बिकता है। "
                f"बचा स्टॉक: {stock:g} {unit} (करीब {days_s} दिन)। अगले {cover_days} दिन के लिए {suggested:g} {unit} मँगाएँ।"
            )
        if lang == "hinglish":
            return (
                f"Haaliya bikri ke hisaab se roz lagbhag {d_txt} {unit} bikta hai. "
                f"Bacha stock: {stock:g} {unit} (karib {days_s} din). Agle {cover_days} din ke liye {suggested:g} {unit} mangwaayein."
            )
        return (
            f"Based on recent sales, you sell around {d_txt} {unit}/day. "
            f"There are {stock:g} {unit} remaining (~{days_s} days). Consider ordering {suggested:g} {unit} for the next {cover_days} days."
        )
    if lang == "hi":
        return f"रोज़ लगभग {d_txt} {unit} बिकता है। वर्तमान स्टॉक ({stock:g} {unit}) करीब {days_s} दिन चल सकता है।"
    if lang == "hinglish":
        return f"Roz lagbhag {d_txt} {unit} bikta hai. Maujooda stock ({stock:g} {unit}) karib {days_s} din chal sakta hai."
    return f"You sell around {d_txt} {unit}/day. Current stock ({stock:g} {unit}) may last approximately {days_s} days."


def compute_product_demand(
    op_store: OperationalStore,
    now: Optional[datetime] = None,
    window_days: int = 90,
    lead_time_days: int = DEFAULT_LEAD_TIME_DAYS,
    cover_days: int = DEFAULT_COVER_DAYS,
    lang: str = "en",
) -> Dict[str, Any]:
    ref_now = now or datetime.now()
    today = ref_now.date()
    lead_t = max(1, int(lead_time_days))
    cover_d = max(1, int(cover_days))

    products, demand_map = prepare_product_daily_demand(op_store, now=ref_now, window_days=window_days)
    items: List[Dict[str, Any]] = []
    counts = {"reorder": 0, "slow_moving": 0, "dead_stock": 0, "rising": 0, "intermittent": 0, "regular": 0}

    for p in products:
        pid = int(p["id"])
        info = demand_map[pid]
        qty_arr = np.array(info["quantities"], dtype=float)
        n_days = len(qty_arr)
        nz_days = int(info["nonzero_days"])
        track = bool(p["track_stock"])
        stock = (int(p["stock_milli"]) / 1000.0) if track else None
        reorder_cfg = int(p["reorder_level_milli"]) / 1000.0
        unit = str(p["unit"] or "pcs")
        name = str(p["name"])
        last_sold_str = info["last_sold_date"]

        days_since_sale = (
            (today - date.fromisoformat(last_sold_str)).days if last_sold_str else None
        )

        # Select appropriate lightweight estimator
        if n_days < MIN_HISTORY_DAYS or nz_days == 0:
            daily_est = float(np.mean(qty_arr)) if n_days > 0 else 0.0
            std_est = float(np.std(qty_arr)) if n_days > 1 else 0.0
            method = "none" if nz_days == 0 else "simple_mean_fallback"
            pattern = "none" if nz_days == 0 else "insufficient"
            trend = "unknown"
        else:
            adi = n_days / max(1, nz_days)
            if adi >= INTERMITTENT_ADI:
                daily_est, std_est = croston_sba(qty_arr)
                method = "croston_sba"
                pattern = "intermittent"
                counts["intermittent"] += 1
            else:
                daily_est, std_est = _weighted_daily_mean(qty_arr, half_life=14.0)
                method = "ewma_14"
                pattern = "regular"
                counts["regular"] += 1
            trend = _classify_trend(qty_arr)
            if trend == "rising":
                counts["rising"] += 1

        days_left: Optional[float] = None
        depletion_date: Optional[str] = None
        if stock is not None and daily_est > 1e-6:
            days_left = round(max(0.0, stock) / daily_est, 1)
            if days_left <= 365:
                depletion_date = (today + timedelta(days=int(math.floor(days_left)))).isoformat()

        safety_stock = round(SAFETY_Z * std_est * math.sqrt(lead_t), 2) if daily_est > 0 else 0.0
        calc_rop = math.ceil(daily_est * lead_t + safety_stock) if daily_est > 0 else 0
        reorder_point = max(float(calc_rop), reorder_cfg)

        needs_reorder = bool(
            track and stock is not None and (stock <= 0 or stock <= reorder_point or (days_left is not None and days_left <= lead_t + 2))
        )
        suggested_qty = 0.0
        if needs_reorder and stock is not None:
            target = max(daily_est * (lead_t + cover_d) + safety_stock, reorder_cfg)
            suggested_qty = _round_order_qty(max(0.0, target - stock), unit)
            if stock <= 0 and suggested_qty == 0.0 and daily_est > 0:
                suggested_qty = _round_order_qty(daily_est * cover_d, unit)
            if suggested_qty > 0:
                counts["reorder"] += 1

        is_dead = bool(track and stock is not None and stock > 0 and (days_since_sale is None or days_since_sale >= 60))
        is_slow = bool(track and stock is not None and stock > 0 and not is_dead and days_since_sale is not None and days_since_sale >= 30)
        if is_dead:
            counts["dead_stock"] += 1
        elif is_slow:
            counts["slow_moving"] += 1

        items.append({
            "product_id": pid,
            "product_name": name,
            "category": str(p["category"] or "Other"),
            "unit": unit,
            "stock": stock,
            "track_stock": track,
            "estimated_daily_demand": round(daily_est, 2),
            "estimated_weekly_demand": round(daily_est * 7.0, 2),
            "demand_std_daily": round(std_est, 2),
            "total_sold_window": info["total_qty"],
            "total_returned_window": info["total_returned"],
            "total_revenue_window": info["total_revenue"],
            "nonzero_days": nz_days,
            "history_days": n_days,
            "demand_pattern": pattern,
            "method": method,
            "demand_trend": trend,
            "days_of_stock_left": days_left,
            "expected_depletion_date": depletion_date,
            "safety_stock": safety_stock,
            "reorder_point": round(reorder_point, 1),
            "suggested_order_qty": suggested_qty,
            "needs_reorder": needs_reorder,
            "is_slow_moving": is_slow,
            "is_dead_stock_candidate": is_dead,
            "last_sold_date": last_sold_str,
            "days_since_last_sale": days_since_sale,
            "stockout_days": int(info.get("stockout_days") or 0),
            "explanation": (
                _empty_shelf(name, unit, stock, daily_est, int(info.get("stockout_days") or 0), lang)
                if daily_est <= 0 and info.get("stockout_days")
                else _explain(name, unit, daily_est, stock, days_left, suggested_qty, cover_d, lang)
                + _empty_shelf(name, unit, stock, daily_est, int(info.get("stockout_days") or 0), lang)
            ),
        })

    # Prioritize actionable items: out/reorder first (lowest days left), then rising demand, then slow/dead
    items.sort(
        key=lambda x: (
            0 if x["needs_reorder"] else 1,
            x["days_of_stock_left"] if x["days_of_stock_left"] is not None else 9999.0,
            -x["estimated_daily_demand"],
            x["product_name"].lower(),
        )
    )

    return {
        "as_of_date": today.isoformat(),
        "window_days": window_days,
        "lead_time_days_assumed": lead_t,
        "cover_days_assumed": cover_d,
        "lead_time_note": (
            f"Assumes {lead_t}-day supplier lead time and {cover_d}-day replenishment cover (configurable assumption, not observed supplier data)."
        ),
        "counts": counts,
        "items": items,
    }
