"""
Product master and stock ledger.

Every stock change is one row in stock_movements; products.stock_milli is only a cache of their sum and is
updated in the same transaction. Nothing else may write stock_milli.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from bi_engine.money import milli_to_qty, to_milli, to_paise
from bi_engine.op_store import OperationalStore

VELOCITY_WINDOW_DAYS = 30
SLOW_AFTER_DAYS = 60
LOW_STOCK_DAYS = 7
REORDER_COVER_DAYS = 21
MIN_RATE_DAYS = 7
DAY_S = 86400.0


class InventoryService:
    def __init__(self, op_store: OperationalStore):
        self.op_store = op_store

    # ------------------------------------------------------------------ products
    @staticmethod
    def product_dict(r: sqlite3.Row, include_cost: bool = False) -> Dict[str, Any]:
        out = {
            "id": int(r["id"]),
            "product_name": str(r["name"]),
            "sku": str(r["sku"]),
            "barcode": r["barcode"],
            "category": str(r["category"]),
            "unit": str(r["unit"]),
            "hsn": str(r["hsn"]),
            "gst_rate": float(r["gst_rate"]),
            "unit_price": r["sale_price_paise"] / 100,
            "mrp": r["mrp_paise"] / 100 if r["mrp_paise"] is not None else None,
            "reorder_level": r["reorder_level_milli"] / 1000,
            "stock": r["stock_milli"] / 1000 if r["track_stock"] else None,
            "track_stock": bool(r["track_stock"]),
            "attributes": json.loads(r["attributes_json"]) if r["attributes_json"] != "{}" else {},
        }
        if include_cost:
            out["cost_price"] = r["cost_price_paise"] / 100 if r["cost_price_paise"] is not None else None
        return out

    def has_products(self) -> bool:
        with self.op_store._lock:
            return self.op_store.conn.execute("SELECT 1 FROM products WHERE is_active = 1 LIMIT 1").fetchone() is not None

    def find_row(self, product_id: Optional[int] = None, name: str = "") -> Optional[sqlite3.Row]:
        with self.op_store._lock:
            if product_id is not None:
                return self.op_store.conn.execute(
                    "SELECT * FROM products WHERE id = ? AND is_active = 1", (int(product_id),)
                ).fetchone()
            return self.op_store.conn.execute(
                "SELECT * FROM products WHERE name = ? COLLATE NOCASE AND is_active = 1", (name.strip(),)
            ).fetchone()

    def list_products(self, query: str = "", include_cost: bool = False, limit: int = 5000) -> List[Dict[str, Any]]:
        q = query.strip()
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        with self.op_store._lock:
            rows = self.op_store.conn.execute(
                """
                SELECT * FROM products
                WHERE is_active = 1 AND (name LIKE ? ESCAPE '\\' OR sku LIKE ? ESCAPE '\\' OR barcode = ?)
                ORDER BY name COLLATE NOCASE LIMIT ?
                """,
                (like, like, q, int(limit)),
            ).fetchall()
        return [self.product_dict(r, include_cost) for r in rows]

    @staticmethod
    def _columns(payload: Dict[str, Any]) -> Dict[str, Any]:
        """Validate the fields present in payload and map them to table columns."""
        cols: Dict[str, Any] = {}
        if "product_name" in payload:
            name = " ".join(str(payload["product_name"] or "").split())[:120]
            if not name:
                raise ValueError("Product name is required.")
            cols["name"] = name
        for key, size in (("sku", 40), ("category", 60), ("unit", 20), ("hsn", 12)):
            if payload.get(key) is not None:
                cols[key] = str(payload[key]).strip()[:size]
        if "unit" in cols and not cols["unit"]:
            cols["unit"] = "pcs"
        if "barcode" in payload:
            cols["barcode"] = str(payload["barcode"] or "").strip()[:60] or None
        if payload.get("gst_rate") is not None:
            rate = float(payload["gst_rate"])
            if not 0 <= rate <= 100:
                raise ValueError("GST rate must be between 0 and 100.")
            cols["gst_rate"] = rate
        for key, col in (("unit_price", "sale_price_paise"), ("cost_price", "cost_price_paise"), ("mrp", "mrp_paise")):
            if key in payload:
                blank = payload[key] is None or payload[key] == ""
                if blank and key == "unit_price":
                    continue
                cols[col] = None if blank else to_paise(payload[key])
                if cols[col] is not None and cols[col] < 0:
                    raise ValueError(f"{key} cannot be negative.")
        if payload.get("reorder_level") is not None:
            cols["reorder_level_milli"] = to_milli(payload["reorder_level"])
            if cols["reorder_level_milli"] < 0:
                raise ValueError("Reorder level cannot be negative.")
        if payload.get("track_stock") is not None:
            cols["track_stock"] = int(bool(payload["track_stock"]))
        if payload.get("attributes") is not None:
            if not isinstance(payload["attributes"], dict):
                raise ValueError("attributes must be an object.")
            cols["attributes_json"] = json.dumps(payload["attributes"], ensure_ascii=False)
        return cols

    @staticmethod
    def _check_mrp(sale_price_paise: int, mrp_paise: Optional[int]) -> None:
        if mrp_paise and sale_price_paise > mrp_paise:
            raise ValueError("Selling price cannot be more than MRP.")

    def create_product(self, payload: Dict[str, Any], reason: str = "opening") -> Dict[str, Any]:
        cols = self._columns({"product_name": "", **payload})
        self._check_mrp(cols.get("sale_price_paise", 0), cols.get("mrp_paise"))
        opening = to_milli(payload.get("opening_stock") or 0)
        if opening < 0:
            raise ValueError("Opening stock cannot be negative.")
        now = time.time()
        cols.update(created_at=now, updated_at=now)
        try:
            with self.op_store.transaction() as conn:
                cur = conn.execute(
                    f"INSERT INTO products ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values())
                )
                pid = int(cur.lastrowid)
                if opening:
                    self.move_stock(pid, opening, reason)
                self.op_store.audit("PRODUCT_ADD", {"product_id": pid, "name": cols["name"]}, pid)
        except sqlite3.IntegrityError as exc:
            raise ValueError(self._duplicate_message(exc)) from exc
        return self.product_dict(self.find_row(pid), include_cost=True)

    def update_product(self, product_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        cols = self._columns(payload)
        try:
            with self.op_store.transaction() as conn:
                row = self.find_row(product_id)
                if not row:
                    raise ValueError("Product not found.")
                self._check_mrp(
                    cols.get("sale_price_paise", row["sale_price_paise"]), cols.get("mrp_paise", row["mrp_paise"])
                )
                if cols:
                    cols["updated_at"] = time.time()
                    conn.execute(
                        f"UPDATE products SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?",
                        (*cols.values(), int(product_id)),
                    )
                    self.op_store.audit("PRODUCT_EDIT", {"product_id": int(product_id), "fields": sorted(cols)}, int(product_id))
        except sqlite3.IntegrityError as exc:
            raise ValueError(self._duplicate_message(exc)) from exc
        return self.product_dict(self.find_row(product_id), include_cost=True)

    @staticmethod
    def _duplicate_message(exc: sqlite3.IntegrityError) -> str:
        if "barcode" in str(exc):
            return "Another product already uses this barcode."
        return "A product with this name already exists."

    def remove_product(self, product_id: int) -> Dict[str, Any]:
        """Hide a product. Its bills and stock history stay."""
        with self.op_store.transaction() as conn:
            if not self.find_row(product_id):
                raise ValueError("Product not found.")
            conn.execute("UPDATE products SET is_active = 0, updated_at = ? WHERE id = ?", (time.time(), int(product_id)))
            self.op_store.audit("PRODUCT_REMOVE", {"product_id": int(product_id)}, int(product_id))
        return {"removed": True, "id": int(product_id)}

    def import_rows(self, rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
        """Create products that do not exist yet. Existing ones are never overwritten."""
        created: List[int] = []
        skipped = 0
        errors: List[str] = []
        with self.op_store.transaction():
            for row in rows:
                name = str(row.get("product_name") or "").strip()
                if not name:
                    continue
                if self.find_row(name=name):
                    skipped += 1
                    continue
                try:
                    created.append(self.create_product(row)["id"])
                except ValueError as exc:
                    errors.append(f"{name}: {exc}")
        return {"created": len(created), "skipped_existing": skipped, "errors": errors[:20], "created_ids": created}

    # ------------------------------------------------------------------ stock
    def move_stock(self, product_id: int, delta_milli: int, reason: str, source_ref: str = "", note: str = "") -> int:
        """Record one movement and return the new stock (milli). Call inside a transaction when part of a larger write."""
        with self.op_store.transaction() as conn:
            conn.execute(
                "INSERT INTO stock_movements (product_id, delta_milli, reason, source_ref, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (int(product_id), int(delta_milli), reason, source_ref, note, time.time()),
            )
            conn.execute("UPDATE products SET stock_milli = stock_milli + ? WHERE id = ?", (int(delta_milli), int(product_id)))
            return int(conn.execute("SELECT stock_milli FROM products WHERE id = ?", (int(product_id),)).fetchone()[0])

    def reverse_movements(self, source_ref: str, reason: str, new_reason: str) -> List[int]:
        """Undo every movement of one bill or purchase. Returns the affected product ids."""
        with self.op_store.transaction() as conn:
            rows = conn.execute(
                "SELECT product_id, SUM(delta_milli) AS d FROM stock_movements WHERE source_ref = ? AND reason = ? GROUP BY product_id",
                (source_ref, reason),
            ).fetchall()
            for r in rows:
                self.move_stock(r["product_id"], -int(r["d"]), new_reason, source_ref)
        return [int(r["product_id"]) for r in rows]

    def set_counted_stock(self, product_id: int, counted: float, note: str) -> Dict[str, Any]:
        """Physical count: store the difference, with the reason the owner gave."""
        if not str(note or "").strip():
            raise ValueError("Stock correction needs a reason.")
        target = to_milli(counted)
        if target < 0:
            raise ValueError("Counted stock cannot be negative.")
        with self.op_store.transaction():
            row = self.find_row(product_id)
            if not row:
                raise ValueError("Product not found.")
            if not row["track_stock"]:
                raise ValueError("Stock is not tracked for this product.")
            delta = target - int(row["stock_milli"])
            if delta:
                self.move_stock(product_id, delta, "count", note=str(note).strip()[:200])
                self.op_store.audit("STOCK_COUNT", {"product_id": int(product_id), "delta_milli": delta}, int(product_id))
        return {"id": int(product_id), "stock": milli_to_qty(target), "change": milli_to_qty(delta)}

    def movements(self, product_id: int, limit: int = 100) -> List[Dict[str, Any]]:
        with self.op_store._lock:
            rows = self.op_store.conn.execute(
                "SELECT * FROM stock_movements WHERE product_id = ? ORDER BY id DESC LIMIT ?", (int(product_id), int(limit))
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "change": milli_to_qty(r["delta_milli"]),
                "reason": str(r["reason"]),
                "source_ref": str(r["source_ref"]),
                "note": str(r["note"]),
                "created_at": float(r["created_at"]),
            }
            for r in rows
        ]

    def _empty_shelf_gaps(self, since: float) -> Dict[int, List[Tuple[Optional[float], float]]]:
        """Per product, the (sold out at, refilled at) times of refills that came when nothing was left."""
        gaps: Dict[int, List[Tuple[Optional[float], float]]] = {}
        # Walking back by id reads only the recent movements; created_at has no index.
        for r in self.op_store.conn.execute(
            """
            SELECT m.product_id, m.created_at AS refilled_at,
                   (SELECT e.created_at FROM stock_movements e
                    WHERE e.product_id = m.product_id AND e.id < m.id ORDER BY e.id DESC LIMIT 1) AS emptied_at
            FROM stock_movements m JOIN products p ON p.id = m.product_id
            WHERE m.id > COALESCE((SELECT id FROM stock_movements WHERE created_at < ? ORDER BY id DESC LIMIT 1), 0)
              AND m.delta_milli > 0 AND m.reason IN ('purchase', 'count')
              AND p.stock_milli <= (SELECT SUM(l.delta_milli) FROM stock_movements l
                                    WHERE l.product_id = m.product_id AND l.id >= m.id)
            """,
            (since,),
        ):
            gaps.setdefault(int(r["product_id"]), []).append((r["emptied_at"], float(r["refilled_at"])))
        return gaps

    def stock_status(self, include_cost: bool = False, now: Optional[float] = None) -> Dict[str, Any]:
        """
        The one place that decides days left, what is low, what is not selling and how much to order. Inventory, Home,
        Reports and Sarthi all read it, so they cannot disagree. Rates come from real bills of the last 30 days.

        The daily rate counts only days the product was on the shelf. A young shop is never told to keep more than it
        has already seen sell, so one sale on the first day cannot become a three-week order.
        """
        now = now if now is not None else time.time()
        since = now - VELOCITY_WINDOW_DAYS * DAY_S
        with self.op_store._lock:
            conn = self.op_store.conn
            first = conn.execute("SELECT MIN(created_at) FROM bills WHERE is_cancelled = 0").fetchone()[0]
            # CROSS JOIN keeps SQLite starting from the recent bills, so years of history cost nothing.
            products = conn.execute(
                """
                WITH recent AS (
                    SELECT i.product_id, MIN(b.created_at) AS first_sold,
                           MAX(CASE WHEN i.returned_milli < i.quantity_milli THEN b.created_at END) AS last_sold,
                           SUM(i.quantity_milli - i.returned_milli) AS sold_milli
                    FROM bills b CROSS JOIN bill_items i ON i.invoice_no = b.invoice_no
                    WHERE b.created_at >= ? AND b.is_cancelled = 0 AND i.product_id IS NOT NULL
                    GROUP BY i.product_id
                )
                SELECT p.*, r.first_sold, COALESCE(r.sold_milli, 0) AS sold_milli,
                       COALESCE(r.last_sold, (
                           SELECT b.created_at FROM bill_items i JOIN bills b ON b.invoice_no = i.invoice_no
                           WHERE i.product_id = p.id AND b.is_cancelled = 0 AND i.returned_milli < i.quantity_milli ORDER BY i.id DESC LIMIT 1
                       )) AS last_sold
                FROM products p LEFT JOIN recent r ON r.product_id = p.id
                WHERE p.is_active = 1 ORDER BY p.name COLLATE NOCASE
                """,
                (since,),
            ).fetchall()
            gaps = self._empty_shelf_gaps(since)
        # A shop that started billing 5 days ago has 5 days of evidence, not 30.
        basis_days = max(1, min(VELOCITY_WINDOW_DAYS, math.ceil((now - first) / DAY_S))) if first else 0

        items: List[Dict[str, Any]] = []
        counts = dict.fromkeys(("out", "low", "slow", "ok", "untracked"), 0)
        for p in products:
            item = self.product_dict(p, include_cost)
            stock, last_sold, sold = item["stock"], p["last_sold"], p["sold_milli"] / 1000
            per_day = 0.0
            if sold:
                on_shelf_from = max(since, first, min(p["created_at"], p["first_sold"]))
                on_shelf_to = (last_sold or now) if stock is not None and stock <= 0 else now
                shelf_s = on_shelf_to - on_shelf_from
                for emptied, refilled in gaps.get(p["id"], ()):
                    shelf_s -= max(0.0, min(refilled, on_shelf_to) - max(emptied or on_shelf_from, on_shelf_from))
                shelf_days = int(shelf_s // DAY_S) + 1
                per_day = sold / max(shelf_days, min(basis_days, MIN_RATE_DAYS))
            days_left = round(max(stock, 0) / per_day, 1) if stock is not None and per_day > 0 else None
            # Not selling is counted in calendar days since the last sale. An item never sold counts from when it came
            # onto the shelf, so a product added this week, or refilled this week after standing empty, is not "slow".
            on_sale_since = max([last_sold or p["created_at"], *(refilled for _, refilled in gaps.get(p["id"], ()))])
            idle_days = max(0, (date.fromtimestamp(now) - date.fromtimestamp(on_sale_since)).days)
            if stock is None:
                status = "untracked"
            elif stock <= 0:
                status = "out"
            elif stock <= item["reorder_level"] or (days_left is not None and days_left <= LOW_STOCK_DAYS and stock <= sold):
                status = "low"
            elif idle_days >= SLOW_AFTER_DAYS:
                status = "slow"
            else:
                status = "ok"
            suggested, fills_level = 0, False
            if status in ("out", "low"):
                by_sales = math.ceil(min(per_day * REORDER_COVER_DAYS, sold) - stock)
                by_level = math.ceil(item["reorder_level"] - stock)
                suggested, fills_level = max(by_sales, by_level, 1), by_level > max(by_sales, 0)
            item.update(
                avg_daily_sales=round(per_day, 2),
                days_left=days_left,
                last_sold_at=last_sold,
                idle_days=idle_days,
                status=status,
                suggested_order_qty=suggested,
                order_fills_level=fills_level,  # the shop's own low-stock level asked for more than recent sales did
            )
            items.append(item)
            counts[status] += 1
        return {"items": items, "counts": counts, "basis_days": basis_days, "low_confidence": basis_days < 14}
