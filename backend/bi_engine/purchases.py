"""
Suppliers and purchases. One purchase updates stock, cost price, what the shop owes the supplier, and the
daybook in a single transaction.

Supplier ledger sign: positive = shop owes the supplier, negative = paid or returned.
"""

from __future__ import annotations

import json
import sqlite3
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from bi_engine.intent_router import format_inr
from bi_engine.inventory import InventoryService
from bi_engine.money import compute_invoice_line_paise, milli_to_qty, paise_to_rupees, to_milli, to_paise
from bi_engine.op_store import OperationalStore

if TYPE_CHECKING:
    from bi_engine.shop_ops import ShopOperationsService

PAY_MODES = ("cash", "upi", "bank")


class PurchaseService:
    def __init__(self, op_store: OperationalStore, inventory: InventoryService, shop_ops: "ShopOperationsService"):
        self.op_store = op_store
        self.inventory = inventory
        self.shop_ops = shop_ops

    # ------------------------------------------------------------------ suppliers
    def list_suppliers(self) -> List[Dict[str, Any]]:
        with self.op_store._lock:
            rows = self.op_store.conn.execute(
                """
                SELECT s.*, COALESCE((SELECT SUM(amount_paise) FROM supplier_ledger l WHERE l.supplier_id = s.id), 0) AS bal
                FROM suppliers s ORDER BY s.name COLLATE NOCASE
                """
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "name": str(r["name"]),
                "mobile": str(r["mobile"]),
                "gstin": str(r["gstin"]),
                "address": str(r["address"]),
                "balance_due": paise_to_rupees(r["bal"]),
            }
            for r in rows
        ]

    def create_supplier(self, name: str, mobile: str = "", gstin: str = "", address: str = "") -> Dict[str, Any]:
        clean = " ".join(str(name or "").split())[:100]
        if not clean:
            raise ValueError("Supplier name is required.")
        try:
            with self.op_store.transaction() as conn:
                cur = conn.execute(
                    "INSERT INTO suppliers (name, mobile, gstin, address, created_at) VALUES (?, ?, ?, ?, ?)",
                    (clean, str(mobile or "").strip()[:20], str(gstin or "").strip().upper()[:15], str(address or "").strip()[:200], time.time()),
                )
                sid = int(cur.lastrowid)
                self.op_store.audit("SUPPLIER_ADD", {"supplier_id": sid, "name": clean}, sid)
        except sqlite3.IntegrityError as exc:
            raise ValueError("A supplier with this name already exists.") from exc
        return {"id": sid, "name": clean}

    def _resolve_supplier(self, supplier_id: Optional[int], supplier_name: str) -> sqlite3.Row:
        conn = self.op_store.conn
        if supplier_id is not None:
            row = conn.execute("SELECT * FROM suppliers WHERE id = ?", (int(supplier_id),)).fetchone()
            if not row:
                raise ValueError("Supplier not found.")
            return row
        clean = " ".join(str(supplier_name or "").split())
        row = conn.execute("SELECT * FROM suppliers WHERE name = ? COLLATE NOCASE", (clean,)).fetchone()
        if row:
            return row
        sid = self.create_supplier(clean)["id"]
        return conn.execute("SELECT * FROM suppliers WHERE id = ?", (sid,)).fetchone()

    def _post_ledger(self, supplier_id: int, kind: str, amount_paise: int, ref: str = "", note: str = "") -> int:
        cur = self.op_store.conn.execute(
            "INSERT INTO supplier_ledger (supplier_id, kind, amount_paise, source_ref, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (supplier_id, kind, amount_paise, ref, note, time.time()),
        )
        return int(cur.lastrowid)

    def pay_supplier(
        self,
        supplier_id: int,
        amount: float,
        mode: str = "cash",
        note: str = "",
        confirmed: bool = False,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not confirmed:
            raise ValueError("Supplier payment requires confirmation (confirmed=True).")
        if mode not in PAY_MODES:
            raise ValueError("Mode must be 'cash', 'upi', or 'bank'.")
        amt = to_paise(amount)
        if amt <= 0:
            raise ValueError("Amount must be greater than 0.")
        note = str(note or "").strip()[:200]
        ref = f"payment:{idempotency_key}" if idempotency_key else ""
        with self.op_store.transaction() as conn:
            sup = self._resolve_supplier(supplier_id, "")
            replay = ref and conn.execute(
                "SELECT l.supplier_id, l.amount_paise, l.note, d.mode FROM supplier_ledger l LEFT JOIN daybook_entries d "
                "ON d.source_type = 'supplier_payment' AND d.source_ref = CAST(l.id AS TEXT) "
                "WHERE l.kind = 'payment' AND l.source_ref = ?", (ref,)
            ).fetchone()
            if replay:
                if tuple(replay) != (int(sup["id"]), -amt, note, mode):
                    raise ValueError("SAVE_CONFLICT: This key already belongs to another supplier payment.")
            else:
                lid = self._post_ledger(int(sup["id"]), "payment", -amt, ref, note)
                self.shop_ops.post_daybook("out", amt, mode, "supplier_payment", str(sup["name"]), note, "supplier_payment", str(lid))
                self.op_store.audit("SUPPLIER_PAY", {"supplier_id": int(sup["id"]), "amount_paise": amt}, lid)
            bal = conn.execute("SELECT SUM(amount_paise) FROM supplier_ledger WHERE supplier_id = ?", (int(sup["id"]),)).fetchone()[0]
        return {"paid": True, "supplier_id": int(sup["id"]), "balance_due": paise_to_rupees(bal)}

    # ------------------------------------------------------------------ purchases
    @staticmethod
    def _requested_prices(items: List[Dict[str, Any]]) -> List[List[Optional[int]]]:
        # Current catalog prices can change independently after the purchase.
        return [[to_paise(item[k]) if item.get(k) is not None else None for k in ("unit_price", "mrp")]
                for item in items]

    def commit_purchase(
        self,
        items: List[Dict[str, Any]],
        supplier_id: Optional[int] = None,
        supplier_name: str = "",
        bill_no: str = "",
        paid_amount: float = 0.0,
        payment_mode: str = "cash",
        cost_includes_gst: bool = False,
        confirmed: bool = False,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not confirmed:
            raise ValueError("Purchase save requires confirmation (confirmed=True).")
        if not items:
            raise ValueError("Purchase must contain at least one item.")
        if payment_mode not in PAY_MODES:
            raise ValueError("Mode must be 'cash', 'upi', or 'bank'.")
        paid_p = to_paise(paid_amount)
        # A shop without a GSTIN cannot claim input tax back, so the GST is part of its cost.
        gst_is_cost = not self.shop_ops.get_shop_profile().get("gstin")
        bill_no = str(bill_no or "").strip()[:40]

        try:
            with self.op_store.transaction() as conn:
                if idempotency_key:
                    dup = conn.execute("SELECT id FROM purchases WHERE idempotency_key = ?", (str(idempotency_key),)).fetchone()
                    if dup:
                        self._check_same_purchase(int(dup["id"]), items, supplier_id, supplier_name, bill_no, paid_p, payment_mode,
                                                  cost_includes_gst)
                        return {**self.get_purchase(int(dup["id"])), "saved": True, "idempotent_replay": True}
                sup = self._resolve_supplier(supplier_id, supplier_name)

                lines = []
                for it in items:
                    name = " ".join(str(it.get("product_name") or "").split())
                    row = self.inventory.find_row(it.get("product_id"), name)
                    if row is None and it.get("product_id") is not None:
                        raise ValueError("Product not found.")
                    qty = to_milli(it.get("quantity"))
                    cost_p = to_paise(it.get("unit_cost"))
                    if qty <= 0:
                        raise ValueError(f"Quantity for '{name or row['name']}' must be more than 0.")
                    if cost_p < 0:
                        raise ValueError(f"Cost for '{name or row['name']}' cannot be negative.")
                    rate = float(it["gst_rate"] if it.get("gst_rate") is not None else (row["gst_rate"] if row else 0))
                    is_new = row is None
                    if is_new:
                        fields = {k: it[k] for k in ("unit_price", "mrp", "unit", "category", "hsn", "barcode", "sku", "attributes") if it.get(k) is not None}
                        created = self.inventory.create_product({**fields, "product_name": name, "gst_rate": rate})
                        row = self.inventory.find_row(created["id"])
                    else:
                        changes = {k: it[k] for k in ("unit_price", "mrp") if it.get(k) is not None}
                        if changes:
                            self.inventory.update_product(int(row["id"]), changes)
                    amounts = compute_invoice_line_paise(
                        paise_to_rupees(cost_p), milli_to_qty(qty), rate, 0, gst_inclusive=cost_includes_gst
                    )
                    lines.append({"row": row, "qty": qty, "cost_p": cost_p, "rate": rate, "is_new": is_new, **amounts})

                taxable = sum(x["taxable_paise"] for x in lines)
                gst = sum(x["gst_paise"] for x in lines)
                total = sum(x["total_paise"] for x in lines)
                if not 0 <= paid_p <= total:
                    raise ValueError("Paid amount must be between 0 and the purchase total.")

                bdate = self.shop_ops.next_open_date()
                cur = conn.execute(
                    """
                    INSERT INTO purchases (supplier_id, bill_no, business_date, taxable_paise, gst_paise, total_paise, paid_paise, idempotency_key, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (int(sup["id"]), bill_no, bdate, taxable, gst, total, paid_p, str(idempotency_key) if idempotency_key else None, time.time()),
                )
                pid = int(cur.lastrowid)
                ref = f"purchase:{pid}"
                for x in lines:
                    prod_id = int(x["row"]["id"])
                    conn.execute(
                        """
                        INSERT INTO purchase_items (purchase_id, product_id, product_name, quantity_milli, unit_cost_paise, gst_rate, total_paise)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (pid, prod_id, str(x["row"]["name"]), x["qty"], x["cost_p"], x["rate"], x["total_paise"]),
                    )
                    self._update_average_cost(prod_id, x["qty"], x["total_paise"] if gst_is_cost else x["taxable_paise"])
                    if x["row"]["track_stock"]:
                        self.inventory.move_stock(prod_id, x["qty"], "purchase", ref)
                self._post_ledger(int(sup["id"]), "purchase", total, ref)
                if paid_p:
                    self._post_ledger(int(sup["id"]), "payment", -paid_p, ref)
                    self.shop_ops.post_daybook(
                        "out", paid_p, payment_mode, "supplier_payment", str(sup["name"]), f"Purchase {bill_no or pid}", "purchase", str(pid),
                        business_date=bdate,
                    )
                self.op_store.audit("PURCHASE_SAVE", {"purchase_id": pid, "total_paise": total,
                                                     "requested_prices": self._requested_prices(items)}, pid)
        except sqlite3.IntegrityError as exc:
            if "purchases" in str(exc):
                raise ValueError(f"Bill {bill_no} from this supplier is already saved.") from exc
            raise
        return {
            **self.get_purchase(pid),
            "saved": True,
            "idempotent_replay": False,
            "new_products": [str(x["row"]["name"]) for x in lines if x["is_new"]],
        }

    def _check_same_purchase(
        self, purchase_id: int, items: List[Dict[str, Any]], supplier_id: Optional[int], supplier_name: str,
        bill_no: str, paid_p: int, payment_mode: str, cost_includes_gst: bool,
    ) -> None:
        """A retry may only be answered "already saved" when it asks for what was saved. Writes nothing."""
        conn = self.op_store.conn
        saved = conn.execute(
            "SELECT p.supplier_id, s.name, p.bill_no, p.paid_paise FROM purchases p JOIN suppliers s ON s.id = p.supplier_id WHERE p.id = ?",
            (purchase_id,),
        ).fetchone()
        audit = conn.execute(
            "SELECT details FROM khata_audit_log WHERE op='PURCHASE_SAVE' AND entry_id=? ORDER BY id DESC LIMIT 1",
            (purchase_id,),
        ).fetchone()
        prices = json.loads(audit["details"]).get("requested_prices") if audit else None
        requested = self._requested_prices(items)
        if prices is None:
            # Legacy purchases did not record explicit price changes. Do not attest to them.
            prices = [[None, None] for _ in items]
        same_supplier = (
            int(supplier_id) == saved["supplier_id"] if supplier_id is not None
            else " ".join(str(supplier_name or "").split()).lower() == str(saved["name"]).lower()
        )
        paid_by = conn.execute(
            "SELECT mode FROM daybook_entries WHERE source_type = 'purchase' AND source_ref = ?", (str(purchase_id),)
        ).fetchone()
        rows = conn.execute("SELECT * FROM purchase_items WHERE purchase_id = ? ORDER BY id", (purchase_id,)).fetchall()

        def same_line(asked: Dict[str, Any], row: sqlite3.Row) -> bool:
            name = " ".join(str(asked.get("product_name") or "").split()).lower()
            product = (
                int(asked["product_id"]) == row["product_id"] if asked.get("product_id") is not None
                else name == str(row["product_name"]).lower()
            )
            rate = float(row["gst_rate"] if asked.get("gst_rate") is None else asked["gst_rate"])
            line = compute_invoice_line_paise(
                paise_to_rupees(to_paise(asked.get("unit_cost"))), milli_to_qty(to_milli(asked.get("quantity"))), rate, 0,
                gst_inclusive=cost_includes_gst,
            )
            return (product and to_milli(asked.get("quantity")) == row["quantity_milli"]
                    and to_paise(asked.get("unit_cost")) == row["unit_cost_paise"]
                    and rate == float(row["gst_rate"]) and line["total_paise"] == row["total_paise"])

        if not (
            prices == requested and same_supplier and bill_no == saved["bill_no"] and paid_p == saved["paid_paise"]
            and (paid_by is None or paid_by["mode"] == payment_mode)
            and len(items) == len(rows) and all(same_line(i, r) for i, r in zip(items, rows))
        ):
            raise ValueError("SAVE_CONFLICT: This key already belongs to another purchase.")

    def _update_average_cost(self, product_id: int, qty_milli: int, line_cost_paise: int) -> None:
        """Moving weighted average. Stock at or below zero carries no old cost forward."""
        conn = self.op_store.conn
        row = conn.execute("SELECT stock_milli, cost_price_paise FROM products WHERE id = ?", (product_id,)).fetchone()
        old_qty = max(0, int(row["stock_milli"])) if row["cost_price_paise"] is not None else 0
        # paise per unit = total paise / (milli / 1000)
        numerator = old_qty * int(row["cost_price_paise"] or 0) + line_cost_paise * 1000
        denominator = old_qty + qty_milli
        conn.execute(
            "UPDATE products SET cost_price_paise = ?, updated_at = ? WHERE id = ?",
            ((2 * numerator + denominator) // (2 * denominator), time.time(), product_id),
        )

    def get_purchase(self, purchase_id: int) -> Dict[str, Any]:
        with self.op_store._lock:
            r = self.op_store.conn.execute(
                "SELECT p.*, s.name AS supplier_name FROM purchases p JOIN suppliers s ON s.id = p.supplier_id WHERE p.id = ?",
                (int(purchase_id),),
            ).fetchone()
            if not r:
                raise ValueError("Purchase not found.")
            items = self.op_store.conn.execute(
                "SELECT * FROM purchase_items WHERE purchase_id = ? ORDER BY id", (int(purchase_id),)
            ).fetchall()
        return {
            **self._summary(r),
            "items": [
                {
                    "product_id": int(i["product_id"]),
                    "product_name": str(i["product_name"]),
                    "quantity": milli_to_qty(i["quantity_milli"]),
                    "unit_cost": paise_to_rupees(i["unit_cost_paise"]),
                    "gst_rate": float(i["gst_rate"]),
                    "total": paise_to_rupees(i["total_paise"]),
                }
                for i in items
            ],
        }

    @staticmethod
    def _summary(r: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": int(r["id"]),
            "supplier_id": int(r["supplier_id"]),
            "supplier_name": str(r["supplier_name"]),
            "bill_no": str(r["bill_no"]),
            "business_date": str(r["business_date"]),
            "taxable": paise_to_rupees(r["taxable_paise"]),
            "gst": paise_to_rupees(r["gst_paise"]),
            "total": paise_to_rupees(r["total_paise"]),
            "total_formatted": format_inr(paise_to_rupees(r["total_paise"])),
            "paid": paise_to_rupees(r["paid_paise"]),
            "is_cancelled": bool(r["is_cancelled"]),
            "cancel_reason": r["cancel_reason"],
            "created_at": float(r["created_at"]),
        }

    def list_purchases(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self.op_store._lock:
            rows = self.op_store.conn.execute(
                "SELECT p.*, s.name AS supplier_name FROM purchases p JOIN suppliers s ON s.id = p.supplier_id ORDER BY p.id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [self._summary(r) for r in rows]

    def cancel_purchase(self, purchase_id: int, reason: str) -> Dict[str, Any]:
        """Reverse stock and the amount owed. Money already paid stays as an advance with the supplier."""
        if not str(reason or "").strip():
            raise ValueError("Cancelling a purchase requires a reason.")
        with self.op_store.transaction() as conn:
            row = conn.execute("SELECT * FROM purchases WHERE id = ? AND is_cancelled = 0", (int(purchase_id),)).fetchone()
            if not row:
                raise ValueError("Active purchase not found.")
            conn.execute(
                "UPDATE purchases SET is_cancelled = 1, cancel_reason = ? WHERE id = ?", (str(reason).strip()[:200], int(purchase_id))
            )
            ref = f"purchase:{int(purchase_id)}"
            product_ids = self.inventory.reverse_movements(ref, "purchase", "purchase_cancel")
            self._post_ledger(int(row["supplier_id"]), "purchase_cancel", -int(row["total_paise"]), ref)
            self.op_store.audit("PURCHASE_CANCEL", {"purchase_id": int(purchase_id), "reason": str(reason).strip()[:200]}, int(purchase_id))
        return {"cancelled": True, "id": int(purchase_id), "product_ids": product_ids}
