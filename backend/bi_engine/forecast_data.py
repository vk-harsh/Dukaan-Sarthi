"""
Daily historical data preparation for sales forecasting, product demand,
and inventory recommendations.

Rules enforced here:
- SQLite is the single source of truth; monetary totals stay in integer paise until final output.
- Cancelled bills are excluded from sales and demand.
- Daily sales recognize returns on the return business date, so a later refund cannot
  change an earlier forecast training prefix. Product demand remains a separate metric.
- Genuine negative net sales (e.g. heavy returns) are preserved, never clamped to zero.
- Missing calendar dates inside an open stretch are represented as explicit zero-sales days.
- Long zero stretches (>= 14 consecutive days) are flagged `in_shutdown=True` so models can
  distinguish shop closures / renovations from normal quiet trading days.
- An unclosed current day is marked `is_partial_today=True` and excluded from training arrays
  by default so morning sales never look like a collapse in demand.
"""

from __future__ import annotations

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
                FROM bills WHERE is_cancelled = 0 AND business_date BETWEEN ? AND ?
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
            (earliest_allowed.isoformat(), cutoff_date.isoformat()) * 2,
        ).fetchall()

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
    )


def prepare_product_daily_demand(
    op_store: OperationalStore,
    now: Optional[datetime] = None,
    window_days: int = 90,
) -> Tuple[List[Dict[str, Any]], Dict[int, Dict[str, Any]]]:
    """
    Build per-product net daily demand series (quantities in float units with milli precision preserved)
    excluding cancelled bills and subtracting partial/full returns.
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
        products = [
            dict(r)
            for r in conn.execute(
                "SELECT id, name, category, unit, sale_price_paise, mrp_paise, reorder_level_milli, "
                "stock_milli, track_stock, created_at FROM products WHERE is_active = 1 ORDER BY name COLLATE NOCASE"
            ).fetchall()
        ]
        line_rows = conn.execute(
            """
            SELECT i.product_id, b.business_date,
                   SUM(i.quantity_milli - i.returned_milli) AS net_milli,
                   SUM(i.returned_milli) AS ret_milli,
                   SUM(i.total_paise) AS gross_paise
            FROM bills b
            JOIN bill_items i ON i.invoice_no = b.invoice_no
            WHERE b.is_cancelled = 0
              AND i.product_id IS NOT NULL
              AND b.business_date BETWEEN ? AND ?
            GROUP BY i.product_id, b.business_date
            ORDER BY i.product_id, b.business_date
            """,
            (since.isoformat(), end_day.isoformat()),
        ).fetchall()

        last_sold_rows = conn.execute(
            """
            SELECT i.product_id, MAX(b.business_date) AS last_date
            FROM bills b JOIN bill_items i ON i.invoice_no = b.invoice_no
            WHERE b.is_cancelled = 0 AND i.product_id IS NOT NULL
              AND (i.quantity_milli - i.returned_milli) > 0
            GROUP BY i.product_id
            """
        ).fetchall()

    last_sold_map = {int(r["product_id"]): str(r["last_date"]) for r in last_sold_rows}
    first_sale_map: Dict[int, date] = {}
    daily_qty_map: Dict[int, Dict[date, float]] = {}
    daily_ret_map: Dict[int, Dict[date, float]] = {}
    daily_rev_map: Dict[int, Dict[date, float]] = {}

    for r in line_rows:
        pid = int(r["product_id"])
        d = date.fromisoformat(str(r["business_date"]))
        qty = max(0.0, int(r["net_milli"] or 0) / 1000.0)
        ret = max(0.0, int(r["ret_milli"] or 0) / 1000.0)
        rev = max(0.0, int(r["gross_paise"] or 0) / 100.0)
        if pid not in first_sale_map or d < first_sale_map[pid]:
            first_sale_map[pid] = d
        daily_qty_map.setdefault(pid, {})[d] = qty
        daily_ret_map.setdefault(pid, {})[d] = ret
        daily_rev_map.setdefault(pid, {})[d] = rev

    result: Dict[int, Dict[str, Any]] = {}
    for p in products:
        pid = int(p["id"])
        prod_created = datetime.fromtimestamp(float(p["created_at"])).date()
        start_d = max(since, min(prod_created, first_sale_map.get(pid, prod_created)))
        if start_d > end_day:
            series_qty: List[float] = []
            series_dates: List[date] = []
        else:
            n_days = (end_day - start_d).days + 1
            series_dates = [start_d + timedelta(days=i) for i in range(n_days)]
            series_qty = [daily_qty_map.get(pid, {}).get(d, 0.0) for d in series_dates]

        result[pid] = {
            "dates": series_dates,
            "quantities": series_qty,
            "total_qty": round(sum(series_qty), 3),
            "total_returned": round(sum(daily_ret_map.get(pid, {}).values()), 3),
            "total_revenue": round(sum(daily_rev_map.get(pid, {}).values()), 2),
            "last_sold_date": last_sold_map.get(pid),
            "nonzero_days": sum(1 for q in series_qty if q > 0),
        }
    return products, result
