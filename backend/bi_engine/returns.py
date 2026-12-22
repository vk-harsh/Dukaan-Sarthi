"""
Returning some items of a saved bill. The bill itself never changes; each return is its own numbered record.

A return first reduces what the customer still owes for that bill, and only the rest is paid back in money.
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from bi_engine.money import milli_to_qty, paise_to_rupees, to_milli
from bi_engine.shop_ops import ShopOperationsService

REFUND_MODES = ("cash", "upi", "bank", "khata")


def share_paise(total_paise: int, part_milli: int, whole_milli: int) -> int:
    """Rounded share of a line. Applied to running totals, so returning a line bit by bit adds up exactly."""
    return (2 * total_paise * part_milli + whole_milli) // (2 * whole_milli)


class ReturnService:
    def __init__(self, shop_ops: ShopOperationsService):
        self.shop_ops = shop_ops
        self.op_store = shop_ops.op_store

    def _active_bill(self, invoice_no: str) -> sqlite3.Row:
        row = self.op_store.conn.execute("SELECT * FROM bills WHERE invoice_no = ?", (invoice_no,)).fetchone()
        if not row:
            raise ValueError("Bill not found.")
        return row

    def _owed_for(self, bill: sqlite3.Row) -> int:
        """What is still unpaid for this bill. Later khata payments and earlier returns reduce it."""
        if bill["paid_paise"] is None:
            return 0
        credited = self.op_store.conn.execute(
            "SELECT COALESCE(SUM(amount_paise), 0) FROM khata_entries WHERE source_type = 'bill_return' AND source_ref = ?",
            (bill["invoice_no"],),
        ).fetchone()[0]
        due = int(bill["total_paise"]) - int(bill["paid_paise"]) - int(credited)
        if due <= 0:
            return 0
        name = str(bill["customer_name"]).strip().lower()
        balance = next((b["balance"] for b in self.shop_ops.khata_balances() if b["customer"].lower() == name), 0.0)
        return max(0, min(due, round(balance * 100)))

    def get_bill(self, invoice_no: str) -> Dict[str, Any]:
        with self.op_store._lock:
            bill = self._active_bill(invoice_no)
            lines = self.op_store.conn.execute(
                "SELECT * FROM bill_items WHERE invoice_no = ? ORDER BY line_no", (invoice_no,)
            ).fetchall()
            returns = self.op_store.conn.execute(
                "SELECT * FROM bill_returns WHERE invoice_no = ? ORDER BY id", (invoice_no,)
            ).fetchall()
            owed = self._owed_for(bill)
        return {
            "invoice_no": str(bill["invoice_no"]),
            "customer_name": str(bill["customer_name"]),
            "payment_mode": str(bill["payment_mode"]),
            "business_date": str(bill["business_date"]),
            "total": paise_to_rupees(bill["total_paise"]),
            "returned": paise_to_rupees(bill["returned_paise"]),
            "still_owed": paise_to_rupees(owed),
            "is_cancelled": bool(bill["is_cancelled"]),
            "lines": [
                {
                    "line_no": int(r["line_no"]),
                    "product_name": str(r["product_name"]),
                    "quantity": milli_to_qty(r["quantity_milli"]),
                    "returned_quantity": milli_to_qty(r["returned_milli"]),
                    "unit_price": paise_to_rupees(r["unit_price_paise"]),
                    "total": paise_to_rupees(r["total_paise"]),
                }
                for r in lines
            ],
            "returns": [self._return_dict(r) for r in returns],
        }

    @staticmethod
    def _return_dict(r: sqlite3.Row) -> Dict[str, Any]:
        return {
            "return_no": str(r["return_no"]),
            "invoice_no": str(r["invoice_no"]),
            "business_date": str(r["business_date"]),
            "total": paise_to_rupees(r["total_paise"]),
            "khata_reduced": paise_to_rupees(r["khata_paise"]),
            "money_back": paise_to_rupees(r["total_paise"] - r["khata_paise"]),
            "refund_mode": str(r["refund_mode"]),
            "reason": str(r["reason"]),
            "items": json.loads(r["items_json"]),
            "created_at": float(r["created_at"]),
        }

    def _plan(self, bill: sqlite3.Row, items: List[Dict[str, Any]], refund_mode: str) -> Dict[str, Any]:
        """Work out amounts without writing anything. Preview and save share this, so they cannot disagree."""
        if bill["is_cancelled"]:
            raise ValueError("This bill is cancelled; nothing is left to return.")
        if refund_mode not in REFUND_MODES:
            raise ValueError("Refund must be 'cash', 'upi', 'bank' or 'khata'.")
        lines = {
            int(r["line_no"]): r
            for r in self.op_store.conn.execute("SELECT * FROM bill_items WHERE invoice_no = ?", (bill["invoice_no"],))
        }
        planned, seen = [], set()
        for it in items:
            line_no, qty = int(it["line_no"]), to_milli(it["quantity"])
            row = lines.get(line_no)
            if row is None or line_no in seen:
                raise ValueError("Each returned item must be one line of this bill.")
            seen.add(line_no)
            whole, before = int(row["quantity_milli"]), int(row["returned_milli"])
            if qty <= 0:
                raise ValueError(f"{row['product_name']}: wapas quantity 0 se zyada honi chahiye.")
            if before + qty > whole:
                raise ValueError(f"{row['product_name']}: sirf {milli_to_qty(whole - before):g} wapas ho sakta hai.")
            after = before + qty
            planned.append(
                {
                    "row": row,
                    "qty": qty,
                    "restock": bool(it.get("restock", True)),
                    "total": share_paise(row["total_paise"], after, whole) - share_paise(row["total_paise"], before, whole),
                }
            )
        if not planned:
            raise ValueError("Choose at least one item to return.")
        total = sum(p["total"] for p in planned)
        anonymous = str(bill["customer_name"]).strip().lower() in self.shop_ops.ANONYMOUS_CUSTOMERS
        if refund_mode == "khata":
            if anonymous:
                raise ValueError("Khate mein jama karne ke liye bill par customer ka naam hona chahiye.")
            khata = total
        else:
            khata = min(total, self._owed_for(bill))
        return {"lines": planned, "total": total, "khata": khata}

    def preview(self, invoice_no: str, items: List[Dict[str, Any]], refund_mode: str = "cash") -> Dict[str, Any]:
        with self.op_store._lock:
            plan = self._plan(self._active_bill(invoice_no), items, refund_mode)
        return {
            "total": paise_to_rupees(plan["total"]),
            "khata_reduced": paise_to_rupees(plan["khata"]),
            "money_back": paise_to_rupees(plan["total"] - plan["khata"]),
        }

    def commit(
        self,
        invoice_no: str,
        items: List[Dict[str, Any]],
        refund_mode: str = "cash",
        reason: str = "",
        confirmed: bool = False,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not confirmed:
            raise ValueError("Return requires confirmation (confirmed=True).")
        if not str(reason or "").strip():
            raise ValueError("Maal wapas lene ka reason likhein.")
        with self.op_store.transaction() as conn:
            if idempotency_key:
                done = conn.execute("SELECT * FROM bill_returns WHERE idempotency_key = ?", (str(idempotency_key),)).fetchone()
                if done:
                    def what(lines: List[Dict[str, Any]]) -> list:
                        # Damaged goods stay out of stock, so that box is part of what was saved.
                        return sorted((int(i.get("line_no", -1)), to_milli(i.get("quantity")), bool(i.get("restock", True))) for i in lines)

                    asked, saved_lines = what(items), what(json.loads(done["items_json"]))
                    if (done["invoice_no"] != invoice_no or str(done["refund_mode"]) != str(refund_mode)
                            or str(done["reason"]) != str(reason).strip()[:200] or asked != saved_lines):
                        raise ValueError("SAVE_CONFLICT: This key already belongs to another return.")
                    return {**self._return_dict(done), "product_ids": [], "idempotent_replay": True}
            bill = self._active_bill(invoice_no)
            plan = self._plan(bill, items, refund_mode)
            customer, money = str(bill["customer_name"]), plan["total"] - plan["khata"]

            # After the day is closed this belongs to the next one, and on 31 March to the next year's numbers.
            day = self.shop_ops.next_open_date()
            series = f"CN-{self.shop_ops.current_fy_label(datetime.fromisoformat(day))}"
            seq_row = conn.execute("SELECT next_seq FROM bill_sequences WHERE fy_label = ?", (series,)).fetchone()
            seq = int(seq_row["next_seq"]) if seq_row else 1
            conn.execute("INSERT OR REPLACE INTO bill_sequences (fy_label, next_seq) VALUES (?, ?)", (series, seq + 1))
            return_no = f"{series}-{seq:05d}"

            product_ids = []
            for p in plan["lines"]:
                row = p["row"]
                conn.execute(
                    "UPDATE bill_items SET returned_milli = returned_milli + ? WHERE id = ?", (p["qty"], int(row["id"]))
                )
                product = self.shop_ops.inventory.find_row(row["product_id"]) if row["product_id"] is not None else None
                if product is not None:
                    product_ids.append(int(product["id"]))
                    if p["restock"] and product["track_stock"]:
                        self.shop_ops.inventory.move_stock(int(product["id"]), p["qty"], "sale_return", return_no)
            conn.execute("UPDATE bills SET returned_paise = returned_paise + ? WHERE invoice_no = ?", (plan["total"], invoice_no))
            if money:
                self.shop_ops.post_daybook(
                    "out", money, refund_mode, "sale_refund", customer, f"Maal wapas {invoice_no}", "bill_return", return_no,
                    business_date=day,
                )
            if plan["khata"]:
                self.shop_ops._post_khata(
                    customer, f"Maal wapas {return_no}", "payment_credit", plan["khata"], "bill_return", invoice_no
                )
            saved_items = [
                {
                    "line_no": int(p["row"]["line_no"]),
                    "product_name": str(p["row"]["product_name"]),
                    "quantity": milli_to_qty(p["qty"]),
                    "total": paise_to_rupees(p["total"]),
                    "restock": p["restock"],
                }
                for p in plan["lines"]
            ]
            cur = conn.execute(
                """
                INSERT INTO bill_returns (return_no, invoice_no, business_date, total_paise, khata_paise, refund_mode, reason, items_json, idempotency_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    return_no, invoice_no, day, plan["total"], plan["khata"], refund_mode,
                    str(reason).strip()[:200], json.dumps(saved_items, ensure_ascii=False),
                    str(idempotency_key) if idempotency_key else None, time.time(),
                ),
            )
            self.op_store.audit("BILL_RETURN", {"return_no": return_no, "invoice_no": invoice_no, "total_paise": plan["total"]})
            saved = conn.execute("SELECT * FROM bill_returns WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        return {**self._return_dict(saved), "product_ids": product_ids, "idempotent_replay": False}
