"""
Expected sales per day, from the shop's own bills.

Method: recent sales level x weekday pattern. It was picked by the rolling backtest in tests/test_sales_forecast.py,
where it beats "same weekday last week", plain averages and a damped trend across seven kinds of shop.
The low-high range comes from how far the same method missed on this shop's own past days.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, Optional, Tuple

import numpy as np

from bi_engine.intent_router import format_inr
from bi_engine.op_store import OperationalStore

WEEK = 7
WINDOW_DAYS = 84
HISTORY_DAYS = 28
MIN_SALE_DAYS = 7
LOW_CONFIDENCE_DAYS = 14
LEVEL_HALF_LIFE = 10  # days: follows growth without chasing one good day
WEEKDAY_HALF_LIFE = 28
WEEKDAY_PRIOR = 2.0  # a weekday needs a few weeks of proof before it counts as special
SPIKE_CAP = 3.0  # a festival day counts as at most 3 normal days
CLOSED_WEEKS = 4  # a weekday with no sale in its last 4 turns is the weekly off
SHUTDOWN_DAYS = 14  # a longer break (holiday, repair) says nothing about normal sales
CHECK_DAYS = 42
TAIL = 0.09  # leaves about 80% of real days inside the range in the backtest
# Actual/expected ratios assumed until the shop has enough checks of its own.
PRIOR_RATIOS = np.linspace(0.3, 1.8, 7)

WEEKDAYS = {
    "hinglish": ("Somvaar", "Mangalvaar", "Budhvaar", "Guruvaar", "Shukravaar", "Shanivaar", "Ravivaar"),
    "hi": ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"),
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
}


def rupees(amount: float) -> str:
    return "₹" + format_inr(round(amount)).removeprefix("Rs ").removesuffix(".00")


def about(amount: float) -> str:
    """Two leading digits: an estimate must not look exact."""
    return rupees(float(f"{amount:.2g}"))


def drop_shutdowns(sales: np.ndarray) -> np.ndarray:
    """Cut long closed stretches in whole weeks, so every later day keeps its weekday."""
    keep = np.ones(len(sales), dtype=bool)
    start = 0
    for end in [*np.flatnonzero(sales > 0), len(sales)]:
        if end - start >= SHUTDOWN_DAYS:
            keep[start : start + (end - start) // WEEK * WEEK] = False
        start = end + 1
    return sales[keep]


def predict(sales: np.ndarray, days: int) -> np.ndarray:
    """Expected sales for the next `days`. `sales` holds one number per calendar day, oldest first, 0 = no sale."""
    n = len(sales)
    weekday = (np.arange(n) - n) % WEEK  # 0 = the weekday of the first predicted day
    closed = np.array([not (sales[weekday == w][-CLOSED_WEEKS:] > 0).any() for w in range(WEEK)])
    capped = np.minimum(sales, SPIKE_CAP * np.median(sales[sales > 0]))
    age = np.arange(n)[::-1]
    weight = 0.5 ** (age / WEEKDAY_HALF_LIFE) * ~closed[weekday]
    usual = (weight * capped).sum() / weight.sum()
    pattern = (np.bincount(weekday, weight * capped, WEEK) / usual + WEEKDAY_PRIOR) / (
        np.bincount(weekday, weight, WEEK) + WEEKDAY_PRIOR
    )
    recent = 0.5 ** (age / LEVEL_HALF_LIFE) * ~closed[weekday]
    level = (recent * capped / pattern[weekday]).sum() / recent.sum()
    return np.resize(level * pattern * ~closed, days)


def predict_range(sales: np.ndarray, days: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(low, expected, high) per day. The first day in `sales` must be one with a sale."""
    ratios = [PRIOR_RATIOS]
    for made_on in range(max(WEEK, len(sales) - CHECK_DAYS), len(sales)):
        actual = sales[made_on : made_on + WEEK]
        expected = predict(sales[:made_on], len(actual))
        ratios.append(actual[expected > 0] / expected[expected > 0])
    low, high = np.quantile(np.concatenate(ratios), [TAIL, 1 - TAIL])
    expected = predict(sales, days)
    return expected * min(low, 1.0), expected, expected * max(high, 1.0)


def _message(days: list, today: date, basis_days: int, low_confidence: bool, lang: str) -> str:
    hi = lang == "hi"
    en = lang == "en"
    best = max(days, key=lambda d: d["expected"])
    usual = sorted(d["expected"] for d in days if d["expected"])
    amount = about(best["expected"])
    # Too few past days for a range: say none, because "2,800 to 2,800" would look certain.
    known = best.get("interval_available", True)
    low, high = about(best["low"]), about(best["high"])
    span = (f" ({low} to {high})" if en else f" ({low} से {high} के बीच)" if hi else f" ({low} se {high} ke beech)") if known else ""
    when = date.fromisoformat(best["business_date"])
    if len(days) > 1 and best["expected"] < 1.1 * usual[len(usual) // 2]:
        if en:
            text = f"Expected about {amount}/day over the next {len(days)} days{span}"
        elif hi:
            text = f"अगले {len(days)} दिन रोज़ करीब {amount} की बिक्री हो सकती है{span}"
        else:
            text = f"Agle {len(days)} din roz karib {amount} ki bikri ho sakti hai{span}"
    else:
        near = {
            today: ("Aaj", "आज", "Today"),
            today + timedelta(days=1): ("Kal", "कल", "Tomorrow"),
        }.get(when)
        if en:
            day = near[2] if near else f"On {WEEKDAYS['en'][when.weekday()]}"
            most = "" if len(days) == 1 else " (highest)"
            text = f"{day}{most}, sales could be about {amount}{span}"
        else:
            day = near[int(hi)] if near else f"{WEEKDAYS['hi' if hi else 'hinglish'][when.weekday()]} {'को' if hi else 'ko'}"
            most = "" if len(days) == 1 else (" सबसे ज़्यादा," if hi else " sabse zyada,")
            text = (
                f"{day}{most} करीब {amount} की बिक्री हो सकती है{span}"
                if hi
                else f"{day}{most} karib {amount} ki bikri ho sakti hai{span}"
            )
    if low_confidence:
        if en:
            return text + f"; rough estimate with only {basis_days} day{'s' if basis_days != 1 else ''} of bills so far."
        return text + (
            f"; अभी सिर्फ़ {basis_days} दिन के बिल हैं, इसलिए अंदाज़ा कच्चा है।"
            if hi
            else f"; abhi sirf {basis_days} din ke bill hain, isliye andaza kaccha hai."
        )
    if en:
        return text + "; this is an estimate, not guaranteed."
    return text + ("; यह अंदाज़ा है, पक्का नहीं।" if hi else "; yeh andaza hai, pakka nahi.")


def forecast_sales(
    op_store: OperationalStore, days: int = 7, lang: str = "hinglish", now: Optional[datetime] = None
) -> Dict[str, Any]:
    today = (now or datetime.now()).date()
    since = today - timedelta(days=WINDOW_DAYS)
    with op_store._lock:
        totals = {
            date.fromisoformat(r["business_date"]): r["paise"] / 100
            for r in op_store.conn.execute(
                "SELECT business_date, SUM(total_paise - returned_paise) AS paise FROM bills "
                "WHERE business_date >= ? AND is_cancelled = 0 GROUP BY business_date",
                (since.isoformat(),),
            )
        }
        today_closed = op_store.conn.execute(
            "SELECT 1 FROM daybook_closures WHERE business_date = ? AND is_closed = 1", (today.isoformat(),)
        ).fetchone()
    # A day still open is not a full day: it is predicted, never learned from.
    start = today + timedelta(days=1) if today_closed else today
    first = min((d for d in totals if d < start), default=start)
    past = [first + timedelta(days=i) for i in range((start - first).days)]
    sales = np.array([totals.get(d, 0.0) for d in past])
    basis_days = int((sales > 0).sum())
    low_confidence = basis_days < LOW_CONFIDENCE_DAYS
    out: Dict[str, Any] = {
        "enough_data": basis_days >= MIN_SALE_DAYS,
        "basis_days": basis_days,
        "low_confidence": low_confidence,
        "history": [{"business_date": d.isoformat(), "total": totals.get(d, 0.0)} for d in past[-HISTORY_DAYS:]],
        "days": [],
    }
    if not out["enough_data"]:
        more = MIN_SALE_DAYS - basis_days
        if lang == "en":
            out["message"] = f"{more} more day{'s' if more != 1 else ''} of bills needed for a sales forecast."
        elif lang == "hi":
            out["message"] = f"अंदाज़ा लगाने के लिए अभी {more} दिन के बिल और चाहिए।"
        else:
            out["message"] = f"Andaza lagane ke liye abhi {more} din ke bill aur chahiye."
        return out
    for i, (low, expected, high) in enumerate(zip(*predict_range(drop_shutdowns(sales), days))):
        day = start + timedelta(days=i)
        sold = totals.get(day, 0.0)  # what is already billed today is certain
        out["days"].append({
            "business_date": day.isoformat(),
            "expected": round(max(expected, sold)),
            "low": round(max(low, sold)),
            "high": round(max(high, sold)),
        })
    out["message"] = _message(out["days"], today, basis_days, low_confidence, lang)
    return out
