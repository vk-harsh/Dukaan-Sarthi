"""
Daily historical data preparation for sales forecasting, product demand,
and inventory recommendations.

Rules enforced here:
- SQLite is the single source of truth; monetary totals stay in integer paise until final output.
- A return or a cancellation is recognised on its own business date, in sales and in product demand,
  so nothing that happens later can change a day that has already passed.
- A cancellation from before Night 9B with no dated record is left out entirely, and counted
  (`undated_cancellations`), because when it became known cannot be told.
- Product demand leaves out days on which a tracked product was out of stock and sold nothing:
  an empty shelf is not evidence of zero demand.
- Genuine negative net sales (e.g. heavy returns) are preserved, never clamped to zero.
- Missing calendar dates inside an open stretch are represented as explicit zero-sales days.
- Long zero stretches (>= 14 consecutive days) are flagged `in_shutdown=True` so models can
  distinguish shop closures / renovations from normal quiet trading days.
- An unclosed current day is marked `is_partial_today=True` and excluded from training arrays
  by default so morning sales never look like a collapse in demand.
"""

from __future__ import annotations

import json

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from bi_engine.op_store import OperationalStore

SHUTDOWN_STREAK_DAYS = 14


@dataclass(frozen=True)
class DailySeries:
    as_of_date: date
    today_closed: bool
    rows: List[Dict[str, Any]]
    # Convenient numeric lists aligned with `rows` (excluding partial today unless requested)
    dates: List[date]
    net_sales: List[float]
    bills: List[int]
    avg_bills: List[float]
    basis_days: int  # distinct days with non-zero sales
    undated_cancellations: int = 0  # cancelled bills in the window with no known cancellation date, left out


def compute_data_fingerprint(op_store: OperationalStore) -> str:
    """Fast SQLite signature that changes whenever bills, returns, cancellations, or day closes change, or a backup is restored."""
    with op_store._lock:
        e = op_store.conn.execute("SELECT value FROM app_meta WHERE key = 'data_epoch'").fetchone()
        b = op_store.conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(SUM(total_paise), 0), "
            "COALESCE(SUM(returned_paise), 0), COALESCE(SUM(is_cancelled), 0) FROM bills"
        ).fetchone()
        r = op_store.conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(id), 0) FROM bill_returns"
        ).fetchone()
        c = op_store.conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(business_date), ''), COALESCE(SUM(is_closed), 0) FROM daybook_closures"
        ).fetchone()
    return f"e:{e[0] if e else ''}|b:{b[0]}:{b[1]}:{b[2]}:{b[3]}:{b[4]}|r:{r[0]}:{r[1]}|c:{c[0]}:{c[1]}:{c[2]}"


def prepare_daily_sales(
    op_store: OperationalStore,
    now: Optional[datetime] = None,
    window_days: int = 366,
    include_partial_today: bool = False,
) -> DailySeries:
    """
    Build a contiguous, chronological daily sales dataset strictly up to `now.date()`.
    Excludes the incomplete current day from training unless today is closed or requested.
    """
    ref_now = now or datetime.now()
    today = ref_now.date()
    earliest_allowed = today - timedelta(days=max(1, window_days))

    with op_store._lock:
        conn = op_store.conn
        closed_row = conn.execute(
            "SELECT 1 FROM daybook_closures WHERE business_date = ? AND is_closed = 1",
            (today.isoformat(),),
        ).fetchone()
        today_closed = bool(closed_row)

        cutoff_date = today if (today_closed or include_partial_today) else (today - timedelta(days=1))
        rows_db = conn.execute(
            """
            WITH events AS (
                SELECT business_date, payment_mode, total_paise, 0 AS returned_paise, 1 AS issued
                FROM bills WHERE (is_cancelled = 0 OR cancel_business_date IS NOT NULL) AND business_date BETWEEN ? AND ?
                UNION ALL
                SELECT cancel_business_date, payment_mode, 0, total_paise - returned_paise, -1
                FROM bills WHERE is_cancelled = 1 AND cancel_business_date BETWEEN ? AND ?
                UNION ALL
                SELECT r.business_date, b.payment_mode, 0, r.total_paise, 0
                FROM bill_returns r JOIN bills b ON b.invoice_no = r.invoice_no
                WHERE b.is_cancelled = 0 AND r.business_date BETWEEN ? AND ?
            )
            SELECT business_date,
                   SUM(issued) AS bills,
                   SUM(total_paise) AS gross_paise,
                   SUM(returned_paise) AS returned_paise,
                   SUM(total_paise - returned_paise) AS net_paise,
                   SUM(CASE WHEN payment_mode = 'cash' THEN total_paise - returned_paise ELSE 0 END) AS cash_paise,
                   SUM(CASE WHEN payment_mode = 'upi' THEN total_paise - returned_paise ELSE 0 END) AS upi_paise,
                   SUM(CASE WHEN payment_mode = 'bank' THEN total_paise - returned_paise ELSE 0 END) AS bank_paise,
                   SUM(CASE WHEN payment_mode = 'udhaar' THEN total_paise - returned_paise ELSE 0 END) AS udhaar_paise
            FROM events
            GROUP BY business_date
            ORDER BY business_date
            """,
            (earliest_allowed.isoformat(), cutoff_date.isoformat()) * 3,
        ).fetchall()
        undated = int(conn.execute(
            "SELECT COUNT(*) FROM bills WHERE is_cancelled = 1 AND cancel_business_date IS NULL AND business_date BETWEEN ? AND ?",
            (earliest_allowed.isoformat(), cutoff_date.isoformat()),
        ).fetchone()[0])

        closed_dates = {
            str(r["business_date"])
            for r in conn.execute(
                "SELECT business_date FROM daybook_closures WHERE is_closed = 1 AND business_date BETWEEN ? AND ?",
                (earliest_allowed.isoformat(), cutoff_date.isoformat()),
            ).fetchall()
        }

    by_date: Dict[date, Dict[str, Any]] = {}
    for r in rows_db:
        d = date.fromisoformat(str(r["business_date"]))
        net_p = int(r["net_paise"] or 0)
        gross_p = int(r["gross_paise"] or 0)
        ret_p = int(r["returned_paise"] or 0)
        bills_n = int(r["bills"] or 0)
        by_date[d] = {
            "bills": bills_n,
            "gross_sales": gross_p / 100.0,
            "returns_total": ret_p / 100.0,
            "net_sales": net_p / 100.0,
            "cash_sales": int(r["cash_paise"] or 0) / 100.0,
            "upi_sales": int(r["upi_paise"] or 0) / 100.0,
            "bank_sales": int(r["bank_paise"] or 0) / 100.0,
            "udhaar_sales": int(r["udhaar_paise"] or 0) / 100.0,
        }

    if not by_date:
        return DailySeries(
            as_of_date=today,
            today_closed=today_closed,
            rows=[],
            dates=[],
            net_sales=[],
            bills=[],
            avg_bills=[],
            basis_days=0,
            undated_cancellations=undated,
        )

    first_day = min(by_date.keys())
    span = (cutoff_date - first_day).days + 1
    out_rows: List[Dict[str, Any]] = []
    dates: List[date] = []
    net_sales: List[float] = []
    bills_list: List[int] = []
    avg_bills: List[float] = []

    for i in range(max(0, span)):
        d = first_day + timedelta(days=i)
        rec = by_date.get(d)
        net = rec["net_sales"] if rec else 0.0
        b_cnt = rec["bills"] if rec else 0
        avg_b = round(net / b_cnt, 2) if b_cnt > 0 else 0.0
        row = {
            "business_date": d.isoformat(),
            "weekday": d.weekday(),
            "is_weekend": d.weekday() in (5, 6),
            "bills": b_cnt,
            "gross_sales": rec["gross_sales"] if rec else 0.0,
            "returns_total": rec["returns_total"] if rec else 0.0,
            "net_sales": net,
            "avg_bill": avg_b,
            "cash_sales": rec["cash_sales"] if rec else 0.0,
            "upi_sales": rec["upi_sales"] if rec else 0.0,
            "bank_sales": rec["bank_sales"] if rec else 0.0,
            "udhaar_sales": rec["udhaar_sales"] if rec else 0.0,
            "is_zero_sales": b_cnt == 0,
            "is_closed_day": d.isoformat() in closed_dates,
            "is_partial_today": (d == today and not today_closed),
            "in_shutdown": False,
        }
        out_rows.append(row)
        dates.append(d)
        net_sales.append(net)
        bills_list.append(b_cnt)
        avg_bills.append(avg_b)

    # Flag contiguous zero-sales stretches >= SHUTDOWN_STREAK_DAYS as likely closures/renovations
    streak_start = None
    for idx, r in enumerate(out_rows):
        if r["bills"] == 0:
            if streak_start is None:
                streak_start = idx
        else:
            if streak_start is not None and (idx - streak_start) >= SHUTDOWN_STREAK_DAYS:
                for k in range(streak_start, idx):
                    out_rows[k]["in_shutdown"] = True
            streak_start = None
    if streak_start is not None and (len(out_rows) - streak_start) >= SHUTDOWN_STREAK_DAYS:
        for k in range(streak_start, len(out_rows)):
            out_rows[k]["in_shutdown"] = True

    basis_days = sum(1 for v in net_sales if v > 0)
    return DailySeries(
        as_of_date=today,
        today_closed=today_closed,
        rows=out_rows,
        dates=dates,
        net_sales=net_sales,
        bills=bills_list,
        avg_bills=avg_bills,
        basis_days=basis_days,
        undated_cancellations=undated,
    )


def prepare_product_daily_demand(
    op_store: OperationalStore,
    now: Optional[datetime] = None,
    window_days: int = 90,
) -> Tuple[List[Dict[str, Any]], Dict[int, Dict[str, Any]]]:
    """
    Per-product daily units sold, as they were known on each day: sales on the bill's date, returns on the
    return's date, cancellations on the cancellation's date. A later return never rewrites an earlier day.
    A day on which a tracked product was out of stock and sold nothing is reported in `stockout_dates`
    and left out of `quantities`, because nobody could buy it then.
    Returns (active_products_list, demand_by_product_id).
    """
    ref_now = now or datetime.now()
    today = ref_now.date()
    since = today - timedelta(days=max(1, window_days - 1))

    with op_store._lock:
        conn = op_store.conn
        closed_today = bool(
            conn.execute("SELECT 1 FROM daybook_closures WHERE business_date = ? AND is_closed = 1", (today.isoformat(),)).fetchone()
        )
        end_day = today if closed_today else (today - timedelta(days=1))
        span = (since.isoformat(), end_day.isoformat())
        products = [
            dict(r)
            for r in conn.execute(
                "SELECT id, name, category, unit, sale_price_paise, mrp_paise, reorder_level_milli, "
                "stock_milli, track_stock, created_at FROM products WHERE is_active = 1 ORDER BY name COLLATE NOCASE"
            ).fetchall()
        ]
        events = [(int(r[0]), str(r[1]), int(r[2] or 0), int(r[3] or 0)) for r in conn.execute(
            """
            SELECT i.product_id, b.business_date, SUM(i.quantity_milli), SUM(i.total_paise)
            FROM bills b JOIN bill_items i ON i.invoice_no = b.invoice_no
            WHERE i.product_id IS NOT NULL AND (b.is_cancelled = 0 OR b.cancel_business_date IS NOT NULL)
              AND b.business_date BETWEEN ? AND ?
            GROUP BY i.product_id, b.business_date
            UNION ALL
            SELECT i.product_id, b.cancel_business_date, -SUM(i.quantity_milli - i.returned_milli), -SUM(i.total_paise)
            FROM bills b JOIN bill_items i ON i.invoice_no = b.invoice_no
            WHERE i.product_id IS NOT NULL AND b.is_cancelled = 1 AND b.cancel_business_date BETWEEN ? AND ?
            GROUP BY i.product_id, b.cancel_business_date
            """,
            span * 2,
        ).fetchall()]
        returned: List[Tuple[int, str, int]] = []
        line_product = {}
        for r in conn.execute(
            """
            SELECT r.business_date, r.invoice_no, r.items_json FROM bill_returns r JOIN bills b ON b.invoice_no = r.invoice_no
            WHERE b.is_cancelled = 0 AND r.business_date BETWEEN ? AND ?
            """,
            span,
        ).fetchall():
            for line in json.loads(r["items_json"] or "[]"):
                key = (str(r["invoice_no"]), int(line.get("line_no", -1)))
                if key not in line_product:
                    row = conn.execute(
                        "SELECT product_id FROM bill_items WHERE invoice_no = ? AND line_no = ?", key
                    ).fetchone()
                    line_product[key] = None if row is None or row[0] is None else int(row[0])
                if line_product[key] is not None:
                    returned.append((line_product[key], str(r["business_date"]), int(round(float(line.get("quantity", 0)) * 1000))))
        stock_end_ts = datetime.combine(end_day + timedelta(days=1), datetime.min.time()).timestamp()
        moves = conn.execute(
            "SELECT product_id, delta_milli, created_at FROM stock_movements WHERE created_at >= ? ORDER BY created_at",
            (datetime.combine(since, datetime.min.time()).timestamp(),),
        ).fetchall()
        later_moves = {
            int(r[0]): int(r[1] or 0)
            for r in conn.execute(
                "SELECT product_id, SUM(delta_milli) FROM stock_movements WHERE created_at >= ? GROUP BY product_id", (stock_end_ts,)
            ).fetchall()
        }

    daily_qty_map: Dict[int, Dict[date, int]] = {}
    daily_ret_map: Dict[int, Dict[date, int]] = {}
    daily_rev_map: Dict[int, Dict[date, int]] = {}
    for pid, d_str, qty_m, rev_p in events:
        d = date.fromisoformat(d_str)
        daily_qty_map.setdefault(pid, {})[d] = daily_qty_map.get(pid, {}).get(d, 0) + qty_m
        daily_rev_map.setdefault(pid, {})[d] = daily_rev_map.get(pid, {}).get(d, 0) + rev_p
    for pid, d_str, qty_m in returned:
        d = date.fromisoformat(d_str)
        daily_qty_map.setdefault(pid, {})[d] = daily_qty_map.get(pid, {}).get(d, 0) - qty_m
        daily_ret_map.setdefault(pid, {})[d] = daily_ret_map.get(pid, {}).get(d, 0) + qty_m

    # Stock at the start of each day, walked back from the stock as it stood at the end of `end_day`.
    moves_by_day: Dict[int, Dict[date, int]] = {}
    for r in moves:
        if float(r[2]) < stock_end_ts:
            d = datetime.fromtimestamp(float(r[2])).date()
            moves_by_day.setdefault(int(r[0]), {})[d] = moves_by_day.get(int(r[0]), {}).get(d, 0) + int(r[1] or 0)

    result: Dict[int, Dict[str, Any]] = {}
    for p in products:
        pid = int(p["id"])
        prod_created = datetime.fromtimestamp(float(p["created_at"])).date()
        sold_days = [d for d, q in daily_qty_map.get(pid, {}).items() if q > 0]
        start_d = max(since, min([prod_created, *sold_days]))
        all_dates = [start_d + timedelta(days=i) for i in range((end_day - start_d).days + 1)] if start_d <= end_day else []
        stockouts: List[date] = []
        if p["track_stock"] and all_dates:
            level = int(p["stock_milli"] or 0) - later_moves.get(pid, 0)  # end of end_day
            day_moves = moves_by_day.get(pid, {})
            start_levels = {}
            for d in reversed(all_dates):
                level -= day_moves.get(d, 0)
                start_levels[d] = level
            stockouts = [d for d in all_dates if start_levels[d] <= 0 and daily_qty_map.get(pid, {}).get(d, 0) <= 0]
        out = set(stockouts)
        series_dates = [d for d in all_dates if d not in out]
        series_qty = [daily_qty_map.get(pid, {}).get(d, 0) / 1000.0 for d in series_dates]
        last = max(sold_days, default=None)
        result[pid] = {
            "dates": series_dates,
            "quantities": series_qty,
            "total_qty": round(sum(daily_qty_map.get(pid, {}).get(d, 0) for d in all_dates) / 1000.0, 3),
            "total_returned": round(sum(daily_ret_map.get(pid, {}).values()) / 1000.0, 3),
            "total_revenue": round(sum(daily_rev_map.get(pid, {}).values()) / 100.0, 2),
            "last_sold_date": last.isoformat() if last else None,
            "nonzero_days": sum(1 for q in series_qty if q > 0),
            "stockout_days": len(stockouts),
            "stockout_dates": [d.isoformat() for d in stockouts],
        }
    return products, result
