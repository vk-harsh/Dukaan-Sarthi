"""
Product-level demand forecasting and smart inventory/reorder recommendations.

Methods:
- Regular demand (ADI < 1.32): exponentially weighted daily mean + trend check (recent 14d vs prior 14d).
- Intermittent demand (ADI >= 1.32): Syntetos-Boylan Approximation (SBA), a classic bias-corrected
  Croston estimator for sporadic retail sales.
- Insufficient history (< 7 days): transparent fallback to observed average with low_confidence=True.

How many days are left, what to order and what is not selling are not worked out here: they come from
`InventoryService.stock_status`, the same numbers the Inventory page shows. Only a caller that names its own delivery
time and cover ("for 15 days") gets a separate calculation.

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
from bi_engine.inventory import REORDER_COVER_DAYS, SLOW_AFTER_DAYS, VELOCITY_WINDOW_DAYS, InventoryService
from bi_engine.op_store import OperationalStore

INTERMITTENT_ADI = 1.32  # Syntetos-Boylan cutoff: avg interval between non-zero demand days
MIN_HISTORY_DAYS = 7
SAFETY_Z = 1.28  # ~90% cycle service level assumption under approximate normality
DEFAULT_LEAD_TIME_DAYS = 3
DEFAULT_COVER_DAYS = 7
IDLE_AFTER_DAYS = 30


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
    level: Optional[float] = None,
) -> str:
    """Why this quantity. `level` is the shop's own low-stock level, given only when that, not sales, set the order."""
    d_txt = f"{daily:.2f}" if daily < 0.1 else f"{daily:.1f}" if daily < 10 else f"{round(daily)}"
    if stock is None:
        if lang == "hi":
            return f"{name} के लिए स्टॉक गिनती बंद है। हालिया बिक्री: लगभग {d_txt} {unit}/दिन।"
        if lang == "hinglish":
            return f"{name} ka stock track nahi hai. Haaliya bikri: lagbhag {d_txt} {unit}/din."
        return f"Stock tracking is off for {name}. Recent pace: about {d_txt} {unit}/day."
    if daily <= 0 and suggested > 0:
        if lang == "hi":
            return f"पिछले {VELOCITY_WINDOW_DAYS} दिन में {name} नहीं बिका। स्टॉक {stock:g} {unit} आपकी तय सीमा पर है; ज़रूरत हो तो {suggested:g} {unit} मँगाएँ।"
        if lang == "hinglish":
            return f"Pichhle {VELOCITY_WINDOW_DAYS} din mein {name} nahi bika. Stock {stock:g} {unit} aapki tay seema par hai; zaroorat ho to {suggested:g} {unit} mangwaayein."
        return f"No sales of {name} in the last {VELOCITY_WINDOW_DAYS} days. Stock is {stock:g} {unit}, at or below the level you set; order {suggested:g} {unit} if you still need it."
    if daily <= 0:
        if lang == "hi":
            return f"हाल में {name} की कोई बिक्री नहीं हुई। वर्तमान स्टॉक: {stock:g} {unit}।"
        if lang == "hinglish":
            return f"Haal mein {name} ki koi bikri nahi hui. Maujooda stock: {stock:g} {unit}."
        return f"No recent sales for {name}. Current stock: {stock:g} {unit}."
    days_s = f"{days_left:.0f}" if days_left is not None and days_left >= 1 else "<1"
    if suggested > 0 and level is not None:
        if lang == "hi":
            return (
                f"हालिया बिक्री के हिसाब से रोज़ लगभग {d_txt} {unit} बिकता है। बचा स्टॉक: {stock:g} {unit} (करीब {days_s} दिन)। "
                f"आपने {level:g} {unit} पर \"कम\" मानना तय किया है; उतना भरने के लिए {suggested:g} {unit} मँगाएँ।"
            )
        if lang == "hinglish":
            return (
                f"Haaliya bikri ke hisaab se roz lagbhag {d_txt} {unit} bikta hai. Bacha stock: {stock:g} {unit} (karib {days_s} din). "
                f"Aapne {level:g} {unit} par \"kam\" maanna tay kiya hai; utna bharne ke liye {suggested:g} {unit} mangwaayein."
            )
        return (
            f"Based on recent sales, you sell around {d_txt} {unit}/day. There are {stock:g} {unit} remaining (~{days_s} days). "
            f"Order {suggested:g} {unit} to get back to the low-stock level of {level:g} {unit} you set; recent sales alone need less."
        )
    if suggested > 0:
        if lang == "hi":
            return (
                f"हालिया बिक्री के हिसाब से रोज़ लगभग {d_txt} {unit} बिकता है। "
                f"बचा स्टॉक: {stock:g} {unit} (करीब {days_s} दिन)। {cover_days} दिन तक के लिए {suggested:g} {unit} मँगाएँ।"
            )
        if lang == "hinglish":
            return (
                f"Haaliya bikri ke hisaab se roz lagbhag {d_txt} {unit} bikta hai. "
                f"Bacha stock: {stock:g} {unit} (karib {days_s} din). {cover_days} din tak ke liye {suggested:g} {unit} mangwaayein."
            )
        return (
            f"Based on recent sales, you sell around {d_txt} {unit}/day. "
            f"There are {stock:g} {unit} remaining (~{days_s} days). Consider ordering {suggested:g} {unit} for up to {cover_days} days."
        )
    if lang == "hi":
        return f"रोज़ लगभग {d_txt} {unit} बिकता है। वर्तमान स्टॉक ({stock:g} {unit}) करीब {days_s} दिन चल सकता है।"
    if lang == "hinglish":
        return f"Roz lagbhag {d_txt} {unit} bikta hai. Maujooda stock ({stock:g} {unit}) karib {days_s} din chal sakta hai."
    return f"You sell around {d_txt} {unit}/day. Current stock ({stock:g} {unit}) may last approximately {days_s} days."


def _order_rule(lead_time: Optional[int], cover: int, lang: str) -> str:
    """How the suggested orders were worked out."""
    level = {
        "hi": " जहाँ आपकी तय \"कम माल\" की सीमा इससे ज़्यादा है, वहाँ उस सीमा तक।",
        "hinglish": " Jahan aapki tay \"kam maal\" ki seema isse zyada hai, wahan us seema tak.",
    }.get(lang, " If the low-stock level you set is higher, it fills up to that level.")
    if lead_time is not None:
        return {
            "hi": f"{lead_time} दिन डिलीवरी और {cover} दिन के स्टॉक के हिसाब से।",
            "hinglish": f"{lead_time} din delivery aur {cover} din ke stock ke hisaab se.",
        }.get(lang, f"Allows {lead_time} days for delivery and {cover} days of stock.") + level
    return {
        "hi": f"पिछले {VELOCITY_WINDOW_DAYS} दिन की बिक्री के हिसाब से {cover} दिन तक का माल; जितना इन दिनों में बिका, उससे ज़्यादा नहीं।",
        "hinglish": f"Pichhle {VELOCITY_WINDOW_DAYS} din ki bikri ke hisaab se {cover} din tak ka maal; jitna in dinon mein bika, usse zyada nahi.",
    }.get(lang, f"Enough for up to {cover} days at the pace of the last {VELOCITY_WINDOW_DAYS} days, and never more than sold in that time.") + level


def compute_product_demand(
    op_store: OperationalStore,
    now: Optional[datetime] = None,
    window_days: int = 90,
    lead_time_days: Optional[int] = None,
    cover_days: Optional[int] = None,
    lang: str = "en",
) -> Dict[str, Any]:
    ref_now = now or datetime.now()
    today = ref_now.date()
    asked = lead_time_days is not None or cover_days is not None  # the caller named its own delivery time or cover
    lead_t = max(1, int(lead_time_days or DEFAULT_LEAD_TIME_DAYS))
    cover_d = max(1, int(cover_days or DEFAULT_COVER_DAYS)) if asked else REORDER_COVER_DAYS
    status = {i["id"]: i for i in InventoryService(op_store).stock_status(now=ref_now.timestamp())["items"]}

    products, demand_map = prepare_product_daily_demand(op_store, now=ref_now, window_days=window_days)
    items: List[Dict[str, Any]] = []
    counts = {"reorder": 0, "slow_moving": 0, "dead_stock": 0, "rising": 0, "intermittent": 0, "regular": 0}

    for p in products:
        pid = int(p["id"])
        if pid not in status:
            continue  # added between the two reads
        info, shelf = demand_map[pid], status[pid]
        qty_arr = np.array(info["quantities"], dtype=float)
        n_days = len(qty_arr)
        nz_days = int(info["nonzero_days"])
        track = bool(p["track_stock"])
        stock = shelf["stock"]
        reorder_cfg = int(p["reorder_level_milli"]) / 1000.0
        unit = str(p["unit"] or "pcs")
        name = str(p["name"])
        last_sold = date.fromtimestamp(shelf["last_sold_at"]) if shelf["last_sold_at"] else None
        per_day = shelf["avg_daily_sales"]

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

        days_left: Optional[float] = shelf["days_left"]
        depletion_date: Optional[str] = None
        if days_left is not None and days_left <= 365:
            depletion_date = (today + timedelta(days=int(math.floor(days_left)))).isoformat()

        needs_reorder = shelf["status"] in ("out", "low")
        suggested_qty, fills_level = float(shelf["suggested_order_qty"]), shelf["order_fills_level"]
        safety_stock = round(SAFETY_Z * std_est * math.sqrt(lead_t), 2) if daily_est > 0 else 0.0
        reorder_point = max(float(math.ceil(daily_est * lead_t + safety_stock)) if daily_est > 0 else 0.0, reorder_cfg)
        if asked and stock is not None:
            by_sales = per_day * (lead_t + cover_d) + safety_stock
            target, fills_level = max(by_sales, reorder_cfg), reorder_cfg > by_sales
            suggested_qty = _round_order_qty(max(0.0, target - stock), unit) if needs_reorder or stock <= reorder_point else 0.0
            needs_reorder = suggested_qty > 0
        if needs_reorder and suggested_qty > 0:
            counts["reorder"] += 1

        # One item, one list: what is already on the order list is not also called unsold.
        is_dead = shelf["status"] == "slow"
        is_slow = shelf["status"] == "ok" and shelf["idle_days"] >= IDLE_AFTER_DAYS
        counts["dead_stock"] += is_dead
        counts["slow_moving"] += is_slow

        items.append({
            "product_id": pid,
            "product_name": name,
            "category": str(p["category"] or "Other"),
            "unit": unit,
            "stock": stock,
            "track_stock": track,
            "avg_daily_sales": per_day,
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
            "last_sold_date": last_sold.isoformat() if last_sold else None,
            "days_since_last_sale": (today - last_sold).days if last_sold else None,
            "idle_days": shelf["idle_days"],
            "stockout_days": int(info.get("stockout_days") or 0),
            "explanation": (
                _empty_shelf(name, unit, stock, daily_est, int(info.get("stockout_days") or 0), lang)
                if daily_est <= 0 and per_day <= 0 and info.get("stockout_days")
                else _explain(name, unit, per_day, stock, days_left, suggested_qty, cover_d, lang, reorder_cfg if fills_level else None)
                + _empty_shelf(name, unit, stock, per_day or daily_est, int(info.get("stockout_days") or 0), lang)
            ),
        })

    # Prioritize actionable items: out/reorder first (lowest days left), then rising demand, then slow/dead
    items.sort(
        key=lambda x: (
            0 if x["needs_reorder"] else 1,
            x["days_of_stock_left"] if x["days_of_stock_left"] is not None else 9999.0,
            -x["avg_daily_sales"],
            x["product_name"].lower(),
        )
    )

    return {
        "as_of_date": today.isoformat(),
        "window_days": window_days,
        "lead_time_days_assumed": lead_t if asked else None,
        "cover_days_assumed": cover_d,
        "idle_after_days": IDLE_AFTER_DAYS,
        "dead_after_days": SLOW_AFTER_DAYS,
        "lead_time_note": _order_rule(lead_t if asked else None, cover_d, lang),
        "counts": counts,
        "items": items,
    }
