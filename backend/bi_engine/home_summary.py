"""
Numbers for the Home and Hisaab screens, read from the shop's own bills.

Bill totals, hours and payments come from SQLite. Product, category and profit totals come from the `shop_sales` view,
which is a live copy of the same bill lines. Cancelled bills are never counted, and returned items are taken off the
bill they were sold on. Field names: docs/CONTRACT.md.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from bi_engine.ingestion import DataIngestionSkill
from bi_engine.live_analytics import SALES_VIEW
from bi_engine.money import paise_to_rupees
from bi_engine.shop_ops import ShopOperationsService

QUARTER_HOUR_S = 900  # every time zone's local hour starts on a quarter hour
TOP_PRODUCTS = 10
NET = "total_paise - returned_paise"


def _day_totals(paise: Dict[str, int], first: date, days: int) -> List[Dict[str, Any]]:
    """Every day in the range, with zero for the days without bills."""
    dates = [(first + timedelta(days=n)).isoformat() for n in range(days)]
    return [{"business_date": d, "total": paise_to_rupees(paise.get(d, 0))} for d in dates]


def home_summary(ops: ShopOperationsService, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or datetime.now()
    today = now.date()
    last_week = today - timedelta(days=7)
    with ops.op_store._lock:
        conn = ops.op_store.conn
        per_day = {
            str(r["business_date"]): (int(r["paise"]), int(r["bills"]))
            for r in conn.execute(
                f"""
                SELECT business_date, SUM({NET}) AS paise, COUNT(*) AS bills FROM bills
                WHERE is_cancelled = 0 AND business_date BETWEEN ? AND ? GROUP BY business_date
                """,
                (last_week.isoformat(), today.isoformat()),
            )
        }
        last_week_paise = conn.execute(
            f"""
            SELECT COALESCE(SUM({NET}), 0) FROM bills
            WHERE is_cancelled = 0 AND business_date = ? AND created_at <= ?
            """,
            (last_week.isoformat(), (now - timedelta(days=7)).timestamp()),
        ).fetchone()[0]
    sales, bills = per_day.get(today.isoformat(), (0, 0))
    stock = ops.inventory.stock_status()["counts"]
    return {
        "business_date": today.isoformat(),
        "as_of_at": now.timestamp(),
        "sales": paise_to_rupees(sales),
        "bills": bills,
        "last_week_sales": paise_to_rupees(last_week_paise) if last_week.isoformat() in per_day else None,
        "last_week_date": last_week.isoformat(),
        "cash_in_drawer": ops.daybook_summary(today.isoformat())["expected_cash"],
        "khata_due": round(sum(max(0.0, b["balance"]) for b in ops.khata_balances(now.timestamp())), 2),
        "low_stock_count": stock["out"] + stock["low"],
        "last_7_days": _day_totals({d: p for d, (p, _) in per_day.items()}, today - timedelta(days=6), 7),
    }


def hisaab(
    ops: ShopOperationsService,
    ingestion: DataIngestionSkill,
    days: int = 30,
    include_profit: bool = False,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = now or datetime.now()
    today = now.date()
    first = today - timedelta(days=days - 1)
    previous_first = first - timedelta(days=days)
    with ops.op_store._lock:
        conn = ops.op_store.conn
        groups = conn.execute(
            f"""
            SELECT business_date, payment_mode, CAST(created_at / {QUARTER_HOUR_S} AS INTEGER) AS slot, COUNT(*) AS bills,
                   SUM({NET}) AS paise,
                   SUM(MIN({NET}, COALESCE(paid_paise, CASE WHEN payment_mode = 'udhaar' THEN 0 ELSE total_paise END))) AS paid
            FROM bills WHERE is_cancelled = 0 AND business_date BETWEEN ? AND ?
            GROUP BY business_date, payment_mode, slot
            """,
            (first.isoformat(), today.isoformat()),
        ).fetchall()
        # Today is not over, so the earlier period also stops at this clock time on its last day.
        previous = conn.execute(
            f"SELECT SUM({NET}) FROM bills WHERE is_cancelled = 0 AND business_date BETWEEN ? AND ? AND created_at <= ?",
            (previous_first.isoformat(), (first - timedelta(days=1)).isoformat(), (now - timedelta(days=days)).timestamp()),
        ).fetchone()[0]
        first_bill = conn.execute("SELECT MIN(created_at) FROM bills WHERE is_cancelled = 0").fetchone()[0]

    by_day: Counter = Counter()
    by_hour: Counter = Counter()
    by_payment: Counter = Counter()
    for g in groups:
        paise, paid = int(g["paise"]), int(g["paid"])
        by_day[str(g["business_date"])] += paise
        start = datetime.fromtimestamp(int(g["slot"]) * QUARTER_HOUR_S)
        by_hour[(start.weekday(), start.hour)] += paise
        # Money taken against an udhaar bill goes into the drawer, the same as in the daybook. A return first reduces
        # what was still owed on the bill, so `paid` shrinks only once nothing is owed.
        by_payment["cash" if g["payment_mode"] == "udhaar" else str(g["payment_mode"])] += paid
        by_payment["udhaar"] += paise - paid

    # A shop that opened last week must not have its averages divided by a whole month.
    open_from = max(first, datetime.fromtimestamp(first_bill).date()) if first_bill else first
    weekdays = Counter((open_from + timedelta(days=n)).weekday() for n in range((today - open_from).days + 1))
    total = sum(by_day.values())
    result: Dict[str, Any] = {
        "from_date": first.isoformat(),
        "to_date": today.isoformat(),
        "total": paise_to_rupees(total),
        "previous_total": paise_to_rupees(previous) if previous is not None else None,
        "bills": sum(int(g["bills"]) for g in groups),
        "by_day": _day_totals(by_day, first, days),
        "by_hour": [
            {"weekday": weekday, "hour": hour, "total": paise_to_rupees(round(paise / max(1, weekdays[weekday])))}
            for (weekday, hour), paise in sorted(by_hour.items()) if paise
        ],
        "by_payment": [{"name": m, "total": paise_to_rupees(p)} for m, p in by_payment.most_common() if p],
        "top_products": [],
        "by_category": [],
    }
    profit: Dict[str, Any] = {"profit": None, "profit_covers_pct": 0.0}
    if groups:
        period = f"FROM {SALES_VIEW} WHERE date BETWEEN DATE '{first.isoformat()}' AND DATE '{today.isoformat()}'"
        result["top_products"] = ingestion.execute_query(
            f"SELECT product_name, ROUND(SUM(quantity), 3) AS quantity, ROUND(SUM(total_amount), 2) AS total {period} "
            f"GROUP BY product_name ORDER BY SUM(total_amount) DESC, product_name LIMIT {TOP_PRODUCTS}"
        )
        result["by_category"] = ingestion.execute_query(
            f"SELECT category AS name, ROUND(SUM(total_amount), 2) AS total {period} "
            "GROUP BY category ORDER BY SUM(total_amount) DESC, category"
        )
        if include_profit:
            row = ingestion.execute_query(
                "SELECT ROUND(SUM(profit_amount), 2) AS profit, SUM(total_amount) AS sold, "
                f"SUM(total_amount) FILTER (WHERE profit_amount IS NOT NULL) AS known {period}"
            )[0]
            if row["profit"] is not None and row["sold"]:
                profit = {"profit": row["profit"], "profit_covers_pct": round(100 * row["known"] / row["sold"], 1)}
    if include_profit:
        result.update(profit)
    return result
