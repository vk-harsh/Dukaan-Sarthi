"""Verification tests for the deterministic 90-day synthetic retail demo dataset."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import pytest

from bi_engine.home_summary import hisaab, home_summary
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.op_store import OperationalStore
from bi_engine.sales_forecast import forecast_sales
from bi_engine.shop_ops import ShopOperationsService
from scripts.seed_demo_shop import MARKER_FILE, generate_demo_shop


def test_demo_seed_refuses_to_overwrite_unmarked_db(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    db_file = data_dir / "dukaan_op.sqlite"
    store = OperationalStore(str(db_file))
    store.close()
    assert not (tmp_path / MARKER_FILE).exists()

    with pytest.raises(RuntimeError, match="Refusing to overwrite"):
        generate_demo_shop(tmp_path, seed=42, days=7, reset=False)

    with pytest.raises(RuntimeError, match="marker is missing"):
        generate_demo_shop(tmp_path, seed=42, days=7, reset=True)


def test_demo_seed_reconciles_financials_stock_and_analytics(tmp_path: Path):
    end = date(2026, 12, 21)
    noon = datetime(2026, 12, 21, 12)  # the seed ends on a fixed day, so the reports must be read on that day too
    summary = generate_demo_shop(tmp_path, seed=42, days=90, end_date=end)
    assert summary["products"] >= 60
    assert summary["customers"] >= 25
    assert summary["suppliers"] >= 5
    assert summary["bills"] >= 500
    assert summary["returns"] >= 1
    assert summary["cancellations"] >= 1

    store = OperationalStore(str(tmp_path / "data" / "dukaan_op.sqlite"))
    ingestion = create_ingestion_skill(str(tmp_path / "data" / "dukaan.duckdb"))
    ops = ShopOperationsService(store, ingestion)

    try:
        # 1. Every bill total reconciles with its line items
        bad_bills = store.conn.execute(
            """
            SELECT b.invoice_no, b.total_paise, COALESCE(SUM(i.total_paise), 0) AS line_sum
            FROM bills b LEFT JOIN bill_items i ON i.invoice_no = b.invoice_no
            GROUP BY b.invoice_no
            HAVING b.total_paise != line_sum
            """
        ).fetchall()
        assert bad_bills == [], f"Bill/item mismatch: {bad_bills}"

        # 2. Returned paise never exceed bill total
        bad_ret = store.conn.execute(
            "SELECT invoice_no FROM bills WHERE returned_paise < 0 OR returned_paise > total_paise"
        ).fetchall()
        assert bad_ret == []

        # 3. Stock cache reconciles with sum of stock_movements
        bad_stock = store.conn.execute(
            """
            SELECT p.id, p.name, p.stock_milli, COALESCE(SUM(m.delta_milli), 0) AS mov_sum
            FROM products p LEFT JOIN stock_movements m ON m.product_id = p.id
            GROUP BY p.id
            HAVING p.stock_milli != mov_sum
            """
        ).fetchall()
        assert bad_stock == [], f"Stock ledger mismatch: {bad_stock}"

        # 4. Real backend analytics & ML forecast run cleanly on the 90-day dataset
        hs = home_summary(ops, now=noon)
        assert hs["low_stock_count"] >= 1

        rep = hisaab(ops, ingestion, days=90, include_profit=True, now=noon)
        assert rep["total"] > 0
        assert rep["bills"] > 0
        assert rep["profit"] is not None
        assert rep["profit_covers_pct"] == 100.0
        assert len(rep["top_products"]) >= 5
        assert len(rep["by_category"]) >= 5

        rep_staff = hisaab(ops, ingestion, days=90, include_profit=False, now=noon)
        assert "profit" not in rep_staff

        fc = forecast_sales(store, days=7, lang="en", now=noon)
        assert fc["enough_data"] is True
        assert len(fc["days"]) == 7
        assert not fc["low_confidence"]

        # 5. Per-date consistency: no historical bill's cancellation/purchase movement leaks into today
        today_s = end.isoformat()
        leaked_cancel = store.conn.execute(
            """
            SELECT m.source_ref, date(m.created_at, 'unixepoch', 'localtime') AS mdate, b.business_date
            FROM stock_movements m JOIN bills b ON b.invoice_no = m.source_ref
            WHERE m.reason = 'sale_cancel' AND mdate != b.business_date
            """
        ).fetchall()
        assert leaked_cancel == [], f"Cancellation stock movement date mismatch: {leaked_cancel}"

        leaked_purchase = store.conn.execute(
            """
            SELECT p.id, p.business_date, date(m.created_at, 'unixepoch', 'localtime') AS mdate
            FROM stock_movements m JOIN purchases p ON m.source_ref = 'purchase:' || p.id
            WHERE m.reason = 'purchase' AND mdate != p.business_date
            """
        ).fetchall()
        assert leaked_purchase == [], f"Purchase stock movement date mismatch: {leaked_purchase}"

        leaked_daybook = store.conn.execute(
            """
            SELECT d.id, d.business_date, date(d.created_at, 'unixepoch', 'localtime') AS ddate
            FROM daybook_entries d
            WHERE d.business_date != ? AND ddate = ?
            """,
            (today_s, today_s),
        ).fetchall()
        assert leaked_daybook == [], f"Historical daybook entry timestamp leaked into today: {leaked_daybook}"

        # 6. Home cash in drawer matches daybook summary (including opening float)
        db_today = ops.daybook_summary(today_s)
        assert hs["cash_in_drawer"] == db_today["expected_cash"]
    finally:
        store.close()
        ingestion.close()
