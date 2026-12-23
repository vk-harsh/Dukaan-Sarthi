"""
Mirrors real bills and stock into DuckDB so charts, questions and forecasts read the shop's own sales.

SQLite stays the only source of truth. DuckDB holds a disposable copy in schema `live`, exposed as two views:
  shop_sales  one row per bill line, less what was returned (same column names an imported sales file has)
  shop_stock  one row per product
Each view exists only once it has something to show, so nobody opens the app on an empty chart.
"""

from __future__ import annotations

import logging
import threading
from typing import Iterable, List, Optional, Set

import pandas as pd

from bi_engine.ingestion import RESERVED_TABLES, DataIngestionSkill
from bi_engine.op_store import OperationalStore

logger = logging.getLogger(__name__)

SALES_VIEW, STOCK_VIEW = RESERVED_TABLES

_DDL = """
CREATE SCHEMA IF NOT EXISTS live;
CREATE OR REPLACE TABLE live.lines (
    date DATE, invoice_no VARCHAR, product_id BIGINT, product_name VARCHAR, customer_name VARCHAR, payment_mode VARCHAR,
    quantity DOUBLE, unit_price DOUBLE, gst_rate DOUBLE, total_amount DOUBLE, taxable_amount DOUBLE, cost_amount DOUBLE
);
CREATE OR REPLACE TABLE live.products (
    id BIGINT, product_name VARCHAR, category VARCHAR, unit VARCHAR, stock DOUBLE, reorder_level DOUBLE,
    unit_price DOUBLE, mrp DOUBLE, cost_price DOUBLE
);
"""

_SALES_SQL = f"""
CREATE OR REPLACE VIEW {SALES_VIEW} AS
SELECT l.date, l.invoice_no, l.product_name, COALESCE(NULLIF(p.category, ''), 'Other') AS category, l.customer_name,
       l.payment_mode, l.quantity, l.unit_price, l.gst_rate, l.total_amount, p.stock, p.reorder_level, p.mrp,
       l.cost_amount / NULLIF(l.quantity, 0) AS cost_price, l.taxable_amount - l.cost_amount AS profit_amount,
       l.taxable_amount, ROUND(l.total_amount - l.taxable_amount, 2) AS gst_amount
FROM live.lines l LEFT JOIN live.products p ON p.id = l.product_id
"""

_STOCK_SQL = f"""
CREATE OR REPLACE VIEW {STOCK_VIEW} AS
SELECT product_name, category, unit, stock, reorder_level, unit_price, mrp, cost_price
FROM live.products
"""

_LINES_SQL = """
SELECT b.business_date AS date, i.invoice_no, i.product_id, i.product_name, b.customer_name, b.payment_mode,
       (i.quantity_milli - i.returned_milli) / 1000.0 AS quantity, i.unit_price_paise / 100.0 AS unit_price, i.gst_rate,
       (i.total_paise - (2 * i.total_paise * i.returned_milli + i.quantity_milli) / (2 * i.quantity_milli)) / 100.0 AS total_amount,
       (i.taxable_paise - (2 * i.taxable_paise * i.returned_milli + i.quantity_milli) / (2 * i.quantity_milli)) / 100.0 AS taxable_amount,
       (i.cost_paise - (2 * i.cost_paise * i.returned_milli + i.quantity_milli) / (2 * i.quantity_milli)) / 100.0 AS cost_amount
FROM bill_items i JOIN bills b ON b.invoice_no = i.invoice_no
WHERE b.is_cancelled = 0 AND i.returned_milli < i.quantity_milli
"""

_PRODUCTS_SQL = """
SELECT id, name AS product_name, category, unit, CASE WHEN track_stock = 1 THEN stock_milli / 1000.0 END AS stock,
       reorder_level_milli / 1000.0 AS reorder_level, sale_price_paise / 100.0 AS unit_price,
       mrp_paise / 100.0 AS mrp, cost_price_paise / 100.0 AS cost_price
FROM products WHERE is_active = 1
"""


class LiveAnalytics:
    def __init__(self, ingestion: DataIngestionSkill, op_store: OperationalStore):
        self.ingestion = ingestion
        self.op_store = op_store
        self._lock = threading.Lock()
        self._views: Set[str] = set()

    def _copy(self, table: str, sql: str, params: tuple = ()) -> None:
        with self.op_store._lock:
            cur = self.op_store.conn.execute(sql, params)
            columns = [d[0] for d in cur.description]
            rows = [tuple(r) for r in cur.fetchall()]
        if not rows:
            return
        conn = self.ingestion.conn
        conn.register("_live_rows", pd.DataFrame(rows, columns=columns))
        try:
            conn.execute(f"INSERT INTO live.{table} BY NAME SELECT * FROM _live_rows")
        finally:
            conn.unregister("_live_rows")

    def _rebuild(self) -> None:
        with self.op_store._lock:
            has_products, has_bills = self.op_store.conn.execute(
                "SELECT EXISTS(SELECT 1 FROM products WHERE is_active = 1), EXISTS(SELECT 1 FROM bills WHERE is_cancelled = 0)"
            ).fetchone()
        conn = self.ingestion.conn
        conn.execute(f"DROP VIEW IF EXISTS {SALES_VIEW}")
        conn.execute(f"DROP VIEW IF EXISTS {STOCK_VIEW}")
        if not (has_products or has_bills):
            return
        conn.execute(_DDL)
        self._copy("products", _PRODUCTS_SQL)
        self._copy("lines", _LINES_SQL)
        if has_bills:
            conn.execute(_SALES_SQL)
            self._views.add(SALES_VIEW)
        if has_products:
            conn.execute(_STOCK_SQL)
            self._views.add(STOCK_VIEW)

    def rebuild(self) -> None:
        """Full copy. Used at startup, after a restore, and to recover from a failed update."""
        with self._lock:
            self._views.clear()
            try:
                self._rebuild()
            except Exception:
                logger.exception("Live analytics rebuild failed")

    def sync(self, invoice_no: Optional[str] = None, product_ids: Iterable[int] = ()) -> None:
        """Refresh one bill and/or some products. A saved bill must never fail because analytics did."""
        ids: List[int] = sorted({int(p) for p in product_ids})
        if (invoice_no and SALES_VIEW not in self._views) or (ids and STOCK_VIEW not in self._views):
            self.rebuild()
            return
        try:
            with self._lock:
                conn = self.ingestion.conn
                if invoice_no:
                    conn.execute("DELETE FROM live.lines WHERE invoice_no = ?", [invoice_no])
                    self._copy("lines", _LINES_SQL + " AND i.invoice_no = ?", (invoice_no,))
                if ids:
                    marks = ", ".join("?" * len(ids))
                    conn.execute(f"DELETE FROM live.products WHERE id IN ({marks})", ids)
                    self._copy("products", _PRODUCTS_SQL + f" AND id IN ({marks})", tuple(ids))
        except Exception:
            logger.exception("Live analytics update failed; rebuilding")
            self.rebuild()
