"""
Phase 14 Shop Operations Store (F2 Customers, F3 Daybook, F4 Billing & Printing, F5 Shop/Assistant Profile).
All tables live inside OperationalStore (SQLite WAL + synchronous=FULL) using integer paise.
Writes log cleanly to khata_audit_log; Bills are immutable once confirmed (cancel only with reason).
"""

from __future__ import annotations

import difflib
import json
import math
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from bi_engine.ingestion import DataIngestionSkill
from bi_engine.bill_draft import parse_bill_text, plain_order, settled
from bi_engine.intent_router import format_inr, parse_indian_mobile, validate_assistant_name
from bi_engine.inventory import InventoryService
from bi_engine.money import compute_invoice_line_paise, milli_to_qty, paise_to_rupees, to_milli, to_paise
from bi_engine.op_store import OperationalStore
from bi_engine.packs import BILL_FIELD_LABELS
from bi_engine.security import escape_html_text

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
DAYS_TO_CLOSE = 7  # how far back an unclosed day is still offered; "Aaj ke 3 kaam" looks at the same days


class ShopOperationsService:
    """Manages Customers, Daybook, Immutable FY Billing, Print CSS, and Shop Profile."""

    VALID_DAYBOOK_CATS = {
        "sale", "udhaar_received", "expense", "supplier_payment", "owner_withdrawal", "sale_refund", "other"
    }
    ANONYMOUS_CUSTOMERS = {"", "walk-in", "walk in", "walkin", "walk-in customer", "customer", "cash"}

    def __init__(self, op_store: OperationalStore, ingestion: Optional[DataIngestionSkill] = None):
        self.op_store = op_store
        self.ingestion = ingestion
        self.inventory = InventoryService(op_store)
        self._ensure_tables()

    def _ensure_tables(self) -> None:
        with self.op_store._lock:
            self.op_store.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS customers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    mobile TEXT NOT NULL UNIQUE,
                    address TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    credit_limit_paise INTEGER NOT NULL DEFAULT 0,
                    is_deleted INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS daybook_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    business_date TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    amount_paise INTEGER NOT NULL,
                    mode TEXT NOT NULL,
                    category TEXT NOT NULL,
                    party_name TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS daybook_closures (
                    business_date TEXT PRIMARY KEY,
                    opening_paise INTEGER NOT NULL,
                    total_in_paise INTEGER NOT NULL,
                    total_out_paise INTEGER NOT NULL,
                    expected_cash_paise INTEGER NOT NULL,
                    counted_cash_paise INTEGER NOT NULL,
                    diff_paise INTEGER NOT NULL,
                    closed_at REAL NOT NULL,
                    is_closed INTEGER NOT NULL DEFAULT 1,
                    reopened_reason TEXT
                );
                CREATE TABLE IF NOT EXISTS bill_sequences (
                    fy_label TEXT PRIMARY KEY,
                    next_seq INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS bills (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice_no TEXT NOT NULL UNIQUE,
                    fy_label TEXT NOT NULL,
                    customer_name TEXT NOT NULL,
                    payment_mode TEXT NOT NULL,
                    doc_type TEXT NOT NULL,
                    taxable_paise INTEGER NOT NULL,
                    gst_paise INTEGER NOT NULL,
                    total_paise INTEGER NOT NULL,
                    items_json TEXT NOT NULL,
                    shop_snapshot_json TEXT NOT NULL,
                    is_cancelled INTEGER NOT NULL DEFAULT 0,
                    cancel_reason TEXT,
                    print_count INTEGER NOT NULL DEFAULT 0,
                    idempotency_key TEXT,
                    created_at REAL NOT NULL
                );
                """
            )
            try:
                self.op_store.conn.execute("ALTER TABLE bills ADD COLUMN idempotency_key TEXT")
            except sqlite3.OperationalError:
                pass
            self.op_store.conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_bills_idem ON bills(idempotency_key) WHERE idempotency_key IS NOT NULL"
            )
            for table, column, ddl in (
                ("bills", "business_date", "TEXT NOT NULL DEFAULT ''"),
                ("bills", "paid_paise", "INTEGER"),
                ("bills", "returned_paise", "INTEGER NOT NULL DEFAULT 0"),
                # When a cancellation became known. NULL on old bills whose cancellation left no dated record.
                ("bills", "cancelled_at", "REAL"),
                ("bills", "cancel_business_date", "TEXT"),
                ("daybook_entries", "source_type", "TEXT NOT NULL DEFAULT ''"),
                ("daybook_entries", "source_ref", "TEXT NOT NULL DEFAULT ''"),
                ("daybook_entries", "idempotency_key", "TEXT"),
            ):
                have = {r["name"] for r in self.op_store.conn.execute(f"PRAGMA table_info({table})")}
                if column not in have:
                    self.op_store.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
            self.op_store.conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_daybook_idem ON daybook_entries(idempotency_key) WHERE idempotency_key IS NOT NULL"
            )
            self.op_store.conn.execute("CREATE INDEX IF NOT EXISTS idx_bills_created ON bills(created_at)")
            self.op_store.conn.execute("CREATE INDEX IF NOT EXISTS idx_bills_date ON bills(business_date)")
            self._backfill_old_bills()
            self._date_old_cancellations()

    def _date_old_cancellations(self) -> None:
        """Older cancellations only get a date from a dated record of the same event: the cash or UPI reversal in the daybook.
        A cancelled credit bill from before this column has no such record and stays undated. No date is guessed."""
        with self.op_store.transaction() as conn:
            conn.execute(
                """
                UPDATE bills SET cancel_business_date = (
                    SELECT MIN(d.business_date) FROM daybook_entries d
                    WHERE d.source_type = 'bill_cancel' AND d.source_ref = bills.invoice_no)
                WHERE is_cancelled = 1 AND cancel_business_date IS NULL
                """
            )

    def _backfill_old_bills(self) -> None:
        """Bills saved before bill_items existed still belong in charts. Their stock and cash are left alone."""
        with self.op_store.transaction() as conn:
            conn.execute(
                "UPDATE bills SET business_date = date(created_at, 'unixepoch', 'localtime') WHERE business_date = ''"
            )
            old = conn.execute(
                "SELECT invoice_no, items_json FROM bills WHERE invoice_no NOT IN (SELECT invoice_no FROM bill_items)"
            ).fetchall()
            for r in old:
                self._insert_bill_items(str(r["invoice_no"]), json.loads(r["items_json"]), {})

    def _insert_bill_items(self, invoice_no: str, items: List[Dict[str, Any]], costs: Dict[int, int]) -> None:
        for n, it in enumerate(items):
            self.op_store.conn.execute(
                """
                INSERT INTO bill_items (invoice_no, line_no, product_id, product_name, quantity_milli, unit_price_paise, gst_rate, taxable_paise, total_paise, cost_paise)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    invoice_no, n, it.get("product_id"), it["product_name"], to_milli(it["quantity"]), to_paise(it["unit_price"]),
                    float(it.get("gst_rate") or 0), int(it["taxable_paise"]), int(it["total_paise"]), costs.get(n),
                ),
            )

    # ------------------------------------------------------------------
    # F5: Shop Profile & Assistant Name
    # ------------------------------------------------------------------
    def get_shop_profile(self) -> Dict[str, Any]:
        with self.op_store._lock:
            r1 = self.op_store.conn.execute("SELECT value FROM app_meta WHERE key = 'shop_profile'").fetchone()
            r2 = self.op_store.conn.execute("SELECT value FROM app_meta WHERE key = 'assistant_name'").fetchone()
        profile = json.loads(r1["value"]) if r1 else {
            "shop_name": "Apni Kirana Dukaan",
            "address": "Main Market, India",
            "phone": "",
            "gstin": "",
            "bill_footer": "Dhanyavaad! Phir aayein.",
        }
        profile["assistant_name"] = json.loads(r2["value"]) if r2 else "Sarthi"
        return profile

    def update_shop_profile(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        cur = self.get_shop_profile()
        if "assistant_name" in payload and payload["assistant_name"] is not None:
            cur["assistant_name"] = validate_assistant_name(str(payload["assistant_name"]))
        for k in ("shop_name", "address", "phone", "gstin", "bill_footer", "logo_data_url"):
            if k in payload and payload[k] is not None:
                cur[k] = str(payload[k]).strip()[:200]
        if not cur["shop_name"]:
            raise ValueError("Shop name is required.")
        now = time.time()
        with self.op_store.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('assistant_name', ?)",
                (json.dumps(cur["assistant_name"]),),
            )
            prof_only = {k: v for k, v in cur.items() if k != "assistant_name"}
            conn.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('shop_profile', ?)",
                (json.dumps(prof_only),),
            )
            conn.execute(
                "INSERT INTO khata_audit_log (created_at, op, entry_id, details) VALUES (?, 'SHOP_PROFILE', NULL, ?)",
                (now, json.dumps({"shop_name": cur["shop_name"], "assistant_name": cur["assistant_name"]})),
            )
        return cur

    # ------------------------------------------------------------------
    # F2: Customers Master + Draft Parser + Fuzzy Dedup + Soft Delete
    # ------------------------------------------------------------------
    def parse_customer_draft(self, text: str) -> Dict[str, Any]:
        mob = parse_indian_mobile(text)
        name_clean = re.sub(r"^(naya customer|new customer|add customer|customer jodo)\s*", "", text.strip(), flags=re.IGNORECASE)
        name_clean = re.split(r"\b(?:mobile|phone|number|no\.?)\b", name_clean, flags=re.IGNORECASE)[0].strip(" ,:-")
        dups = self.find_customer_duplicates(name_clean, mob["digits"] if mob["valid"] else "")
        return {
            "draft": {
                "name": name_clean.title() if name_clean else "",
                "mobile": mob["digits"],
                "mobile_valid": mob["valid"],
                "mobile_readback": mob["readback"],
                "mobile_error": mob["error"],
                "address": "",
                "note": "",
                "credit_limit": 0.0,
            },
            "possible_duplicates": dups,
            "requires_confirmation": True,
        }

    def find_customer_duplicates(self, name: str, mobile: str = "") -> List[Dict[str, Any]]:
        matches: List[Dict[str, Any]] = []
        with self.op_store._lock:
            rows = self.op_store.conn.execute("SELECT * FROM customers WHERE is_deleted = 0").fetchall()
        for r in rows:
            if mobile and r["mobile"] == mobile:
                matches.append({"id": r["id"], "name": r["name"], "mobile": r["mobile"], "reason": "exact_mobile"})
            elif name and difflib.SequenceMatcher(None, name.lower(), r["name"].lower()).ratio() >= 0.78:
                matches.append({"id": r["id"], "name": r["name"], "mobile": r["mobile"], "reason": "fuzzy_name"})
        return matches

    def create_customer(
        self,
        name: str,
        mobile: str,
        address: str = "",
        note: str = "",
        credit_limit: float = 0.0,
        confirmed: bool = False,
    ) -> Dict[str, Any]:
        if not confirmed:
            raise ValueError("Customer creation requires explicit owner confirmation.")
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("Customer name is required.")
        mob = parse_indian_mobile(mobile)
        if not mob["valid"]:
            raise ValueError(mob["error"])
        limit_p = max(0, to_paise(credit_limit))
        now = time.time()
        with self.op_store.transaction() as conn:
            self._refuse_taken_mobile(mob["digits"])
            # A removed customer keeps the mobile number in the table, so adding them again brings that row back.
            conn.execute(
                """
                INSERT INTO customers (name, mobile, address, note, credit_limit_paise, is_deleted, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(mobile) DO UPDATE SET name = excluded.name, address = excluded.address, note = excluded.note,
                    credit_limit_paise = excluded.credit_limit_paise, is_deleted = 0, updated_at = excluded.updated_at
                """,
                (clean_name, mob["digits"], address.strip(), note.strip(), limit_p, now, now),
            )
            row = conn.execute("SELECT * FROM customers WHERE mobile = ?", (mob["digits"],)).fetchone()
            self.op_store.audit("CUSTOMER_CREATE", {"name": clean_name, "mobile_last4": mob["digits"][-4:]}, int(row["id"]))
        return self._customer_dict(row)

    def _refuse_taken_mobile(self, digits: str, own_id: int = 0) -> None:
        taken = self.op_store.conn.execute(
            "SELECT name FROM customers WHERE mobile = ? AND is_deleted = 0 AND id != ?", (digits, own_id)
        ).fetchone()
        if taken:
            raise ValueError(f"Duplicate mobile number: already assigned to '{taken['name']}'.")

    @staticmethod
    def _customer_dict(r: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": int(r["id"]),
            "name": str(r["name"]),
            "mobile": str(r["mobile"]),
            "address": str(r["address"]),
            "note": str(r["note"]),
            "credit_limit": paise_to_rupees(int(r["credit_limit_paise"])),
        }

    @staticmethod
    def _name_key(name: Any) -> str:
        """Khata has no customer id: entries belong together when their names match this way."""
        return str(name).strip().lower()

    def update_customer(self, customer_id: int, changes: Dict[str, Any]) -> Dict[str, Any]:
        """Change only the fields that were sent."""
        with self.op_store.transaction() as conn:
            row = conn.execute("SELECT * FROM customers WHERE id = ? AND is_deleted = 0", (int(customer_id),)).fetchone()
            if not row:
                raise ValueError(f"Active customer {customer_id} not found.")
            name = str(changes.get("name", row["name"]) or "").strip()
            if not name:
                raise ValueError("Customer name is required.")
            if self._name_key(name) != self._name_key(row["name"]):
                # Bills and returns find the khata by this name, so a new name would split one account into two.
                names = {self._name_key(r["customer"]) for r in conn.execute("SELECT DISTINCT customer FROM khata_entries WHERE is_undone = 0")}
                if self._name_key(row["name"]) in names:
                    raise ValueError("This customer already has khata entries, so the name cannot change.")
                if self._name_key(name) in names:
                    raise ValueError("Another khata already uses this name.")
            mobile = str(row["mobile"])
            if "mobile" in changes:
                mob = parse_indian_mobile(str(changes["mobile"] or ""))
                if not mob["valid"]:
                    raise ValueError(mob["error"])
                mobile = mob["digits"]
            if mobile != row["mobile"]:
                self._refuse_taken_mobile(mobile, int(row["id"]))
                # Only a removed customer can still hold it. Free the number; their khata and bills are kept by name.
                conn.execute("DELETE FROM customers WHERE mobile = ? AND is_deleted = 1", (mobile,))
            conn.execute(
                "UPDATE customers SET name = ?, mobile = ?, address = ?, note = ?, updated_at = ? WHERE id = ?",
                (
                    name, mobile, str(changes.get("address", row["address"]) or "").strip(),
                    str(changes.get("note", row["note"]) or "").strip(), time.time(), int(row["id"]),
                ),
            )
            self.op_store.audit("CUSTOMER_UPDATE", {"fields": sorted(changes)}, int(row["id"]))
            return self._customer_dict(conn.execute("SELECT * FROM customers WHERE id = ?", (int(row["id"]),)).fetchone())

    def list_customers(self) -> List[Dict[str, Any]]:
        with self.op_store._lock:
            rows = self.op_store.conn.execute("SELECT * FROM customers WHERE is_deleted = 0 ORDER BY id DESC").fetchall()
        return [self._customer_dict(r) for r in rows]

    def soft_delete_customer(self, customer_id: int, reason: str = "owner_removed") -> Dict[str, Any]:
        now = time.time()
        with self.op_store.transaction() as conn:
            res = conn.execute(
                "UPDATE customers SET is_deleted = 1, updated_at = ? WHERE id = ? AND is_deleted = 0",
                (now, customer_id),
            )
            if res.rowcount != 1:
                raise ValueError(f"Active customer {customer_id} not found.")
            conn.execute(
                "INSERT INTO khata_audit_log (created_at, op, entry_id, details) VALUES (?, 'CUSTOMER_SOFT_DELETE', ?, ?)",
                (now, customer_id, json.dumps({"reason": reason})),
            )
        return {"deleted": True, "id": customer_id}

    # ------------------------------------------------------------------
    # F3: Daybook (Cash In/Out, Atomic Customer Payment, Day Close)
    # ------------------------------------------------------------------
    @staticmethod
    def _today_str(business_date: Optional[str] = None) -> str:
        return business_date or datetime.now().date().isoformat()

    def _ensure_day_open(self, bdate: str) -> None:
        row = self.op_store.conn.execute("SELECT is_closed FROM daybook_closures WHERE business_date = ?", (bdate,)).fetchone()
        if row and int(row["is_closed"]) == 1:
            raise ValueError(f"Daybook for {bdate} is CLOSED. Reopen with a reason before adding entries.")

    def next_open_date(self) -> str:
        """Today, or the next day that is not closed. The counter keeps billing after the day is closed."""
        d = date.fromisoformat(self._today_str())
        closed = {
            str(r["business_date"])
            for r in self.op_store.conn.execute(
                "SELECT business_date FROM daybook_closures WHERE is_closed = 1 AND business_date >= ?", (d.isoformat(),)
            )
        }
        while d.isoformat() in closed:
            d += timedelta(days=1)
        return d.isoformat()

    def post_daybook(
        self, direction: str, amount_paise: int, mode: str, category: str, party_name: str, note: str, source_type: str, source_ref: str,
        *, business_date: Optional[str] = None,
    ) -> int:
        """Automatic daybook line for a bill or purchase. Call inside op_store.transaction()."""
        cur = self.op_store.conn.execute(
            """
            INSERT INTO daybook_entries (business_date, direction, amount_paise, mode, category, party_name, note, created_at, source_type, source_ref)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (business_date or self.next_open_date(), direction, amount_paise, mode, category, party_name, note, time.time(), source_type, source_ref),
        )
        return int(cur.lastrowid)

    def _post_khata(self, customer: str, item: str, action: str, amount_paise: int, source_type: str, source_ref: str) -> int:
        cur = self.op_store.conn.execute(
            """
            INSERT INTO khata_entries (created_at, customer, item, quantity, unit, action, amount_paise, is_undone, base_quantity, base_unit, source_type, source_ref)
            VALUES (?, ?, ?, 1, 'unit', ?, ?, 0, 1, 'unit', ?, ?)
            """,
            (time.time(), customer, item, action, amount_paise, source_type, source_ref),
        )
        return int(cur.lastrowid)

    def khata_balances(self, now: Optional[float] = None) -> List[Dict[str, Any]]:
        """Who owes the shop, oldest first. Payments clear the oldest udhaar first."""
        now = now if now is not None else time.time()
        with self.op_store._lock:
            rows = self.op_store.conn.execute("SELECT * FROM khata_entries WHERE is_undone = 0 ORDER BY id").fetchall()
            mobiles = {
                str(r["name"]).strip().lower(): str(r["mobile"])
                for r in self.op_store.conn.execute("SELECT name, mobile FROM customers WHERE is_deleted = 0")
            }
        accounts: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            key = str(r["customer"]).strip().lower()
            acc = accounts.setdefault(key, {"customer": str(r["customer"]).strip(), "debits": [], "paid": 0})
            if r["action"] == "udhaar_debit":
                acc["debits"].append((float(r["created_at"]), int(r["amount_paise"])))
            else:
                acc["paid"] += int(r["amount_paise"])
        out = []
        for key, acc in accounts.items():
            balance = sum(a for _, a in acc["debits"]) - acc["paid"]
            oldest, left = None, acc["paid"]
            for when, amt in acc["debits"]:
                if amt > left:
                    oldest = when
                    break
                left -= amt
            out.append({
                "customer": acc["customer"],
                "mobile": mobiles.get(key, ""),
                "balance": paise_to_rupees(balance),
                "balance_formatted": format_inr(paise_to_rupees(balance)),
                "oldest_due_days": int((now - oldest) // 86400) if balance > 0 and oldest is not None else 0,
            })
        out.sort(key=lambda a: (-a["oldest_due_days"], -a["balance"]))
        return out

    def khata_ageing(self, now: Optional[float] = None) -> Dict[str, Any]:
        """Exact FIFO credit ageing in integer paise. Partial repayments clear oldest debits first.
        Never misclassifies recent credit as overdue debt merely because an older balance exists."""
        now_ts = now if now is not None else time.time()
        with self.op_store._lock:
            rows = self.op_store.conn.execute(
                "SELECT customer, action, amount_paise, created_at FROM khata_entries WHERE is_undone = 0 ORDER BY created_at, id"
            ).fetchall()

        accounts: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            key = str(r["customer"]).strip().lower()
            if not key:
                continue
            acc = accounts.setdefault(key, {"customer": str(r["customer"]).strip(), "debits": [], "paid_paise": 0})
            amt_p = int(r["amount_paise"] or 0)
            if amt_p <= 0:
                continue
            if r["action"] == "udhaar_debit":
                acc["debits"].append((float(r["created_at"]), amt_p))
            else:
                acc["paid_paise"] += amt_p

        buckets_p = {"0_7": 0, "8_30": 0, "31_60": 0, "61_90": 0, "over_90": 0}
        total_outstanding_p = 0
        overdue_30_plus_p = 0
        overdue_30_accounts = 0
        advance_p = 0
        per_customer = []

        for acc in accounts.values():
            paid_left = acc["paid_paise"]
            cust_buckets = {"0_7": 0, "8_30": 0, "31_60": 0, "61_90": 0, "over_90": 0}
            cust_overdue_30 = 0
            cust_bal = 0
            oldest_age = 0
            has_unpaid = False
            for when, amt_p in acc["debits"]:
                if paid_left >= amt_p:
                    paid_left -= amt_p
                    continue
                rem = amt_p - paid_left
                paid_left = 0
                age_days = max(0, int((now_ts - when) // 86400))
                if not has_unpaid or age_days > oldest_age:
                    oldest_age = age_days
                    has_unpaid = True
                cust_bal += rem
                if age_days <= 7:
                    cust_buckets["0_7"] += rem
                elif age_days <= 30:
                    cust_buckets["8_30"] += rem
                elif age_days <= 60:
                    cust_buckets["31_60"] += rem
                elif age_days <= 90:
                    cust_buckets["61_90"] += rem
                else:
                    cust_buckets["over_90"] += rem
                if age_days > 30:
                    cust_overdue_30 += rem

            if paid_left > 0:
                advance_p += paid_left
            if cust_bal > 0:
                total_outstanding_p += cust_bal
                for k, v in cust_buckets.items():
                    buckets_p[k] += v
                if cust_overdue_30 > 0:
                    overdue_30_plus_p += cust_overdue_30
                    overdue_30_accounts += 1
                per_customer.append({
                    "customer": acc["customer"],
                    "balance": paise_to_rupees(cust_bal),
                    "overdue_30_plus": paise_to_rupees(cust_overdue_30),
                    "oldest_due_days": oldest_age,
                    "buckets": {k: paise_to_rupees(v) for k, v in cust_buckets.items()},
                })

        per_customer.sort(key=lambda x: (-x["overdue_30_plus"], -x["oldest_due_days"], -x["balance"]))
        return {
            "total_outstanding": paise_to_rupees(total_outstanding_p),
            "overdue_30_plus": paise_to_rupees(overdue_30_plus_p),
            "overdue_30_plus_accounts": overdue_30_accounts,
            "advance_credit": paise_to_rupees(advance_p),
            "buckets": {k: paise_to_rupees(v) for k, v in buckets_p.items()},
            "bucket_labels": {
                "0_7": "0–7 days",
                "8_30": "8–30 days",
                "31_60": "31–60 days",
                "61_90": "61–90 days",
                "over_90": "Over 90 days",
            },
            "allocation_method": "fifo",
            "customers": per_customer,
        }

    def khata_account(self, customer: str) -> Dict[str, Any]:
        """One customer's entries, oldest first, with the balance after each. A new name gives an empty account."""
        key = self._name_key(customer)
        if not key:
            raise ValueError("Customer name is required.")
        with self.op_store._lock:
            rows = [
                r for r in self.op_store.conn.execute("SELECT * FROM khata_entries WHERE is_undone = 0 ORDER BY id")
                if self._name_key(r["customer"]) == key
            ]
            known = next((c for c in self.list_customers() if self._name_key(c["name"]) == key), None)
            summary = next((b for b in self.khata_balances() if self._name_key(b["customer"]) == key), None)
        entries, balance = [], 0
        for r in rows:
            amount = int(r["amount_paise"])
            balance += amount if r["action"] == "udhaar_debit" else -amount
            kind = str(r["source_type"])
            entries.append({
                "id": int(r["id"]),
                "created_at": float(r["created_at"]),
                "action": str(r["action"]),
                "item": str(r["item"]),
                "amount": paise_to_rupees(amount),
                "balance": paise_to_rupees(balance),
                "source_type": kind,
                "invoice_no": str(r["source_ref"]) if kind.startswith("bill") else "",
            })
        return {
            "customer": summary["customer"] if summary else known["name"] if known else str(customer).strip(),
            "customer_id": known["id"] if known else None,
            "mobile": known["mobile"] if known else "",
            "address": known["address"] if known else "",
            "balance": paise_to_rupees(balance),
            "oldest_due_days": summary["oldest_due_days"] if summary else 0,
            "entries": entries,
        }

    def add_daybook_entry(
        self,
        direction: str,
        amount: float,
        mode: str = "cash",
        category: str = "other",
        party_name: str = "",
        note: str = "",
        business_date: Optional[str] = None,
        confirmed: bool = False,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not confirmed:
            raise ValueError("Daybook write requires confirmation (confirmed=True).")
        dir_c = direction.lower().strip()
        if dir_c not in ("in", "out"):
            raise ValueError("Direction must be 'in' or 'out'.")
        mode_c = mode.lower().strip()
        if mode_c not in ("cash", "upi", "bank"):
            raise ValueError("Mode must be 'cash', 'upi', or 'bank'.")
        cat_c = category.lower().strip()
        if cat_c not in self.VALID_DAYBOOK_CATS:
            cat_c = "other"
        amt_p = to_paise(amount)
        if amt_p <= 0:
            raise ValueError("Amount must be greater than 0.")
        party, text = party_name.strip(), note.strip()
        pays_udhaar = dir_c == "in" and cat_c == "udhaar_received" and bool(party)
        key = str(idempotency_key) if idempotency_key else None
        now = time.time()

        with self.op_store.transaction() as conn:
            if key:
                done = conn.execute("SELECT * FROM daybook_entries WHERE idempotency_key = ?", (key,)).fetchone()
                if done:
                    prior = tuple(done[k] for k in ("direction", "amount_paise", "mode", "category", "party_name", "note"))
                    if prior != (dir_c, amt_p, mode_c, cat_c, party, text) or (business_date and done["business_date"] != business_date):
                        raise ValueError("SAVE_CONFLICT: This key already belongs to another entry.")
                    return {**self._daybook_saved(done), "idempotent_replay": True}
            # Customers still pay after the day is closed. That money goes to the next day, as bills do.
            bdate = self.next_open_date() if pays_udhaar and not business_date else self._today_str(business_date)
            self._ensure_day_open(bdate)
            cur = conn.execute(
                """
                INSERT INTO daybook_entries (business_date, direction, amount_paise, mode, category, party_name, note, created_at, idempotency_key)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (bdate, dir_c, amt_p, mode_c, cat_c, party, text, now, key),
            )
            did = int(cur.lastrowid)
            if pays_udhaar:
                khata_id = self._post_khata(party, text or "Udhaar Payment", "payment_credit", amt_p, "daybook", str(did))
                self.op_store.audit("PAYMENT_ATOMIC", {"daybook_id": did, "party": party, "amount_paise": amt_p}, khata_id)
            self.op_store.audit("DAYBOOK_ADD", {"direction": dir_c, "category": cat_c, "amount_paise": amt_p}, did)
            saved = conn.execute("SELECT * FROM daybook_entries WHERE id = ?", (did,)).fetchone()
            return {**self._daybook_saved(saved), "idempotent_replay": False}

    def _daybook_saved(self, r: sqlite3.Row) -> Dict[str, Any]:
        khata = self.op_store.conn.execute(
            "SELECT id FROM khata_entries WHERE source_type = 'daybook' AND source_ref = ?", (str(r["id"]),)
        ).fetchone()
        return {
            "id": int(r["id"]),
            "khata_entry_id": int(khata["id"]) if khata else None,
            "business_date": str(r["business_date"]),
            "direction": str(r["direction"]),
            "amount": paise_to_rupees(int(r["amount_paise"])),
            "amount_paise": int(r["amount_paise"]),
            "mode": str(r["mode"]),
            "category": str(r["category"]),
            "party_name": str(r["party_name"]),
            "note": str(r["note"]),
        }

    def daybook_status(self, business_date: Optional[str] = None) -> Dict[str, Any]:
        """What the drawer started with, whether the day is closed, and which earlier days were never closed."""
        today = self._today_str()
        bdate = self._today_str(business_date)
        since = (date.fromisoformat(today) - timedelta(days=DAYS_TO_CLOSE)).isoformat()
        with self.op_store._lock:
            conn = self.op_store.conn
            day = conn.execute("SELECT * FROM daybook_closures WHERE business_date = ?", (bdate,)).fetchone()
            last = conn.execute(
                "SELECT * FROM daybook_closures WHERE business_date < ? AND is_closed = 1 ORDER BY business_date DESC LIMIT 1", (bdate,)
            ).fetchone()
            # Count only cash between the latest explicit opening/count and this
            # day. A saved zero is a reset, not a missing opening.
            if day is None:
                anchor = conn.execute(
                    "SELECT * FROM daybook_closures WHERE business_date < ? ORDER BY business_date DESC LIMIT 1",
                    (bdate,),
                ).fetchone()
                anchor_date = anchor["business_date"] if anchor else ""
                closed_anchor = bool(anchor and anchor["is_closed"])
                moved = conn.execute(
                    "SELECT COALESCE(SUM(CASE WHEN direction='in' THEN amount_paise ELSE -amount_paise END),0) "
                    "FROM daybook_entries WHERE mode='cash' AND business_date < ? "
                    "AND (business_date > ? OR (business_date = ? AND ?))",
                    (bdate, anchor_date, anchor_date, not closed_anchor),
                ).fetchone()[0]
            unclosed = conn.execute(
                """
                SELECT DISTINCT business_date FROM daybook_entries
                WHERE business_date >= ? AND business_date < ?
                  AND business_date NOT IN (SELECT business_date FROM daybook_closures WHERE is_closed = 1)
                ORDER BY business_date
                """,
                (since, today),
            ).fetchall()
        closed = bool(day and int(day["is_closed"]) == 1)
        if day:
            opening, opening_from = int(day["opening_paise"]), bdate
        else:
            opening = int(last["counted_cash_paise"]) if last else 0
            opening_from = last["business_date"] if last else None
        # Uncounted money is an estimate; never silently turn it into an opening count.
        estimated = opening if day else int(moved) + (
            int(anchor["counted_cash_paise" if closed_anchor else "opening_paise"]) if anchor else 0
        )
        return {
            "business_date": bdate,
            "is_closed": closed,
            "opening": paise_to_rupees(opening),
            "opening_from": opening_from,
            "estimated_opening": paise_to_rupees(estimated) if estimated != opening else None,
            "counted_cash": paise_to_rupees(int(day["counted_cash_paise"])) if closed else None,
            "difference": paise_to_rupees(int(day["diff_paise"])) if closed else None,
            "unclosed_days": [str(r["business_date"]) for r in unclosed],
        }

    def set_opening(self, opening_balance: float, business_date: Optional[str] = None) -> Dict[str, Any]:
        """Remember what was in the drawer in the morning. The row is not a closed day until close_day replaces it."""
        opening_p = to_paise(opening_balance)
        if opening_p < 0:
            raise ValueError("Opening cash cannot be negative.")
        bdate = self._today_str(business_date)
        with self.op_store.transaction() as conn:
            self._ensure_day_open(bdate)
            conn.execute(
                """
                INSERT INTO daybook_closures
                    (business_date, opening_paise, total_in_paise, total_out_paise, expected_cash_paise, counted_cash_paise, diff_paise, closed_at, is_closed)
                VALUES (?, ?, 0, 0, 0, 0, 0, ?, 0)
                ON CONFLICT(business_date) DO UPDATE SET opening_paise = excluded.opening_paise
                """,
                (bdate, opening_p, time.time()),
            )
            self.op_store.audit("DAY_OPENING", {"business_date": bdate, "opening_paise": opening_p})
        return self.daybook_status(bdate)

    def daybook_summary(self, business_date: Optional[str] = None, opening_balance: Optional[float] = None) -> Dict[str, Any]:
        bdate = self._today_str(business_date)
        status = self.daybook_status(bdate) if opening_balance is None else None
        if status is not None:
            opening_p = to_paise(status["opening"])
        else:
            opening_p = to_paise(opening_balance)
        with self.op_store._lock:
            rows = self.op_store.conn.execute(
                "SELECT * FROM daybook_entries WHERE business_date = ? ORDER BY id DESC", (bdate,)
            ).fetchall()
            closure = self.op_store.conn.execute(
                "SELECT * FROM daybook_closures WHERE business_date = ?", (bdate,)
            ).fetchone()
        in_p = sum(int(r["amount_paise"]) for r in rows if r["direction"] == "in")
        out_p = sum(int(r["amount_paise"]) for r in rows if r["direction"] == "out")
        cash_in_p = sum(int(r["amount_paise"]) for r in rows if r["direction"] == "in" and r["mode"] == "cash")
        cash_out_p = sum(int(r["amount_paise"]) for r in rows if r["direction"] == "out" and r["mode"] == "cash")
        closing_p = opening_p + in_p - out_p
        expected_cash_p = opening_p + cash_in_p - cash_out_p
        return {
            "business_date": bdate,
            "opening": paise_to_rupees(opening_p),
            "total_in": paise_to_rupees(in_p),
            "total_out": paise_to_rupees(out_p),
            "closing": paise_to_rupees(closing_p),
            "expected_cash": paise_to_rupees(expected_cash_p),
            "estimated_opening": status["estimated_opening"] if status else None,
            "closing_formatted": format_inr(paise_to_rupees(closing_p)),
            "is_closed": bool(closure and int(closure["is_closed"]) == 1),
            "entries": [
                {
                    "id": int(r["id"]),
                    "direction": str(r["direction"]),
                    "amount": paise_to_rupees(int(r["amount_paise"])),
                    "mode": str(r["mode"]),
                    "category": str(r["category"]),
                    "party_name": str(r["party_name"]),
                    "note": str(r["note"]),
                }
                for r in rows
            ],
        }

    def close_day(self, counted_cash: Optional[float], opening_balance: Optional[float] = None, business_date: Optional[str] = None) -> Dict[str, Any]:
        """Freeze one day. Repeating the same close is harmless; changing a closed day needs reopen_day first."""
        bdate = self._today_str(business_date)
        for amount in (counted_cash, opening_balance):
            if amount is not None and not (math.isfinite(amount) and amount >= 0):
                raise ValueError("Cash in the drawer cannot be less than 0.")
        if counted_cash is None:
            raise ValueError("Count the cash in the drawer before closing the day.")
        cnt_p = to_paise(counted_cash)
        now = time.time()
        with self.op_store.transaction() as conn:
            summ = self.daybook_summary(bdate, opening_balance=opening_balance)
            effective_opening_p = to_paise(summ["opening"])
            exp_p = to_paise(summ["expected_cash"])
            diff_p = cnt_p - exp_p
            done = conn.execute("SELECT * FROM daybook_closures WHERE business_date = ? AND is_closed = 1", (bdate,)).fetchone()
            if done and (int(done["counted_cash_paise"]), int(done["opening_paise"])) != (cnt_p, effective_opening_p):
                raise ValueError(f"{bdate} is already closed. Reopen it with a reason before changing the count.")
            conn.execute(
                """
                INSERT OR REPLACE INTO daybook_closures
                    (business_date, opening_paise, total_in_paise, total_out_paise, expected_cash_paise, counted_cash_paise, diff_paise, closed_at, is_closed, reopened_reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, NULL)
                """,
                (bdate, effective_opening_p, to_paise(summ["total_in"]), to_paise(summ["total_out"]), exp_p, cnt_p, diff_p, now),
            )
            self.op_store.audit(
                "DAY_CLOSE", {"business_date": bdate, "expected_paise": exp_p, "counted_paise": cnt_p, "diff_paise": diff_p}
            )
        return {
            "closed": True,
            "business_date": bdate,
            "expected_cash": paise_to_rupees(exp_p),
            "counted_cash": paise_to_rupees(cnt_p),
            "difference": paise_to_rupees(diff_p),
        }

    def reopen_day(self, business_date: Optional[str] = None, reason: str = "") -> Dict[str, Any]:
        if not str(reason or "").strip():
            raise ValueError("Reopening a closed day requires an explicit reason.")
        bdate = self._today_str(business_date)
        with self.op_store.transaction() as conn:
            conn.execute(
                "UPDATE daybook_closures SET is_closed = 0, reopened_reason = ? WHERE business_date = ?",
                (reason.strip(), bdate),
            )
            self.op_store.audit("DAY_REOPEN", {"business_date": bdate, "reason": reason.strip()})
        return {"reopened": True, "business_date": bdate, "reason": reason.strip()}

    # ------------------------------------------------------------------
    # F4: Immutable FY Billing, Stock Check, 58mm/80mm/A4 Print Layouts
    # ------------------------------------------------------------------
    @staticmethod
    def current_fy_label(dt: Optional[datetime] = None) -> str:
        d = dt or datetime.now()
        yr = d.year if d.month >= 4 else d.year - 1
        return f"{str(yr)[2:]}{str(yr + 1)[2:]}"

    def _load_product_catalog_map(self, active_table: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        """The shop's own product list. Until it has one, fall back to the imported file."""
        catalog: Dict[str, Dict[str, Any]] = {
            p["product_name"]: {
                "id": p["id"], "price": p["unit_price"], "mrp": p["mrp"], "gst": p["gst_rate"], "stock": p["stock"],
                "unit": p["unit"], "barcode": p["barcode"], "category": p["category"],
            }
            for p in self.inventory.list_products()
        }
        if catalog or not self.ingestion or not active_table:
            return catalog
        try:
            schema = self.ingestion.get_table_schema(active_table)
            cols = {c["name"].lower(): c["name"] for c in schema}
            prod_col = cols.get("product_name") or cols.get("product") or cols.get("item")
            price_col = cols.get("unit_price") or cols.get("selling_price") or cols.get("price")
            gst_col = cols.get("gst_rate") or cols.get("gst")
            stock_col = cols.get("stock") or cols.get("current_stock") or cols.get("stock_qty")
            mrp_col = cols.get("mrp")
            if not prod_col or not price_col:
                return catalog
            mrp_sel = f'MAX(CAST("{mrp_col}" AS DOUBLE)) AS mrp_val' if mrp_col else "NULL AS mrp_val"
            gst_sel = f'MAX(CAST("{gst_col}" AS DOUBLE)) AS gst' if gst_col else "NULL AS gst"
            stk_sel = f'MIN(CAST("{stock_col}" AS DOUBLE)) AS s' if stock_col else "NULL AS s"
            rows = self.ingestion.execute_query(
                f'SELECT "{prod_col}" AS pname, MAX(CAST("{price_col}" AS DOUBLE)) AS p, {gst_sel}, {stk_sel}, {mrp_sel} '
                f'FROM "{active_table}" GROUP BY "{prod_col}" LIMIT 300'
            )
            for r in rows:
                pname = str(r.get("pname") or "").strip()
                if not pname:
                    continue
                up = float(r.get("p") or 0.0)
                raw_mrp = r.get("mrp_val")
                mrp_val = float(raw_mrp) if raw_mrp is not None and float(raw_mrp) > 0 else None
                catalog[pname] = {
                    "price": round(up, 2),
                    "mrp": round(mrp_val, 2) if mrp_val is not None else None,
                    "gst": round(float(r.get("gst") or 0.0), 2),
                    "stock": round(float(r["s"]), 2) if r.get("s") is not None else None,
                }
        except Exception:
            pass
        return catalog

    def list_bill_catalog(self, active_table: Optional[str] = None) -> List[Dict[str, Any]]:
        """Public catalog for Billing POS (never includes wholesale cost_price or profit margin)."""
        cmap = self._load_product_catalog_map(active_table)
        return [
            {
                "product_id": v.get("id"),
                "product_name": k,
                "category": v.get("category", ""),
                "unit": v.get("unit", "pcs"),
                "barcode": v.get("barcode"),
                "unit_price": v["price"],
                "mrp": v["mrp"],
                "gst_rate": v["gst"],
                "stock": v["stock"],
            }
            for k, v in sorted(cmap.items(), key=lambda kv: kv[0].lower())
        ]

    @staticmethod
    def product_aliases() -> Dict[str, str]:
        path = CONFIG_DIR / "product_aliases.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def build_bill_draft(self, text: str, active_table: Optional[str] = None) -> Dict[str, Any]:
        catalog = self._load_product_catalog_map(active_table)
        return self._as_bill_draft(parse_bill_text(text, catalog, self.product_aliases(), self._people()))

    def plain_order_draft(self, text: str) -> Optional[Dict[str, Any]]:
        """The same for a sentence that does not mention a bill. None when it is not plainly an order."""
        parsed = plain_order(text, self._load_product_catalog_map(), self.product_aliases(), self._people)
        return {**self._as_bill_draft(parsed), "goods": parsed["goods"]} if parsed else None

    def settled(self, text: str) -> Optional[str]:
        """"2 Tetley tea, no, make it 3" as "3 tetley tea". None when no amount of goods was taken back."""
        return settled(text, self._load_product_catalog_map(), self.product_aliases())

    def _people(self) -> List[str]:
        return [str(c["name"]) for c in self.list_customers()]

    @staticmethod
    def _as_bill_draft(parsed: Dict[str, Any]) -> Dict[str, Any]:
        items_out = parsed["items"]
        return {
            "draft": {
                "customer_name": parsed["customer_name"],
                "payment_mode": parsed["payment_mode"] or "cash",
                "items": items_out,
                "gst_inclusive": False,
                "confirmed": False,
            },
            "payment_said": parsed["payment_mode"] is not None,
            "ambiguous_items": [f"{u['said']}: {', '.join(u['names'][:5])}" for u in parsed["unclear"]],
            "unclear": parsed["unclear"],
            "skipped": parsed["skipped"],
            "missing_prices": [i["product_name"] for i in items_out if i["unit_price"] <= 0],
            "requires_confirmation": True,
        }

    def commit_bill(self, *args: Any, idempotency_key: Optional[str] = None, **kwargs: Any) -> Dict[str, Any]:
        """
        Save a bill, or answer with the one already saved under this key. See _save_bill.
        Prices and products can change between a save and its retry. The retry may then be refused, but never as if
        nothing had been saved: that would invite a second bill for the same goods.
        """
        try:
            return self._save_bill(*args, idempotency_key=idempotency_key, **kwargs)
        except ValueError as exc:
            if idempotency_key and not str(exc).startswith("SAVE_CONFLICT:"):
                with self.op_store._lock:
                    saved = self.op_store.conn.execute(
                        "SELECT 1 FROM bills WHERE idempotency_key = ?", (str(idempotency_key),)
                    ).fetchone()
                if saved:
                    raise ValueError("SAVE_CONFLICT: This key already belongs to another bill.") from exc
            raise

    def _save_bill(
        self,
        customer_name: str,
        items: List[Dict[str, Any]],
        payment_mode: str = "cash",
        gst_inclusive: bool = False,
        confirmed: bool = False,
        active_table: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        amount_paid: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Save a bill and everything it changes: stock, khata, daybook. All of it, or none of it.
        amount_paid below the total puts the rest on the customer's khata.
        """
        if not confirmed:
            raise ValueError("Bill save requires explicit confirmation (cannot print or save unconfirmed draft).")
        if not items:
            raise ValueError("Bill must contain at least one item.")
        pm = payment_mode.lower().strip()
        if pm not in ("cash", "upi", "udhaar", "bank"):
            raise ValueError("Invalid payment mode.")

        # With a product list, price limits come from each product row; the imported file is only the fallback.
        catalog = {} if self.inventory.has_products() else self._load_product_catalog_map(active_table)
        stock_warnings: List[str] = []
        taxable_p = 0
        gst_p = 0
        cgst_p = 0
        sgst_p = 0
        total_p = 0
        computed_items: List[Dict[str, Any]] = []
        products: List[Optional[sqlite3.Row]] = []

        for it in items:
            pname = str(it.get("product_name") or it.get("item") or "").strip() or "Item"
            product = self.inventory.find_row(it.get("product_id"), pname)
            if product is None and it.get("product_id") is not None:
                raise ValueError(f"'{pname}' is no longer in the product list.")
            if product is not None:
                pname = str(product["name"])
            products.append(product)
            qty = float(it.get("quantity") if it.get("quantity") is not None else it.get("qty", 1.0))
            if qty <= 0:
                raise ValueError(f"Quantity for '{pname}' must be > 0.")
            up = float(it.get("unit_price") if it.get("unit_price") is not None else it.get("rate", 0.0))
            if up < 0:
                raise ValueError(f"Unit price for '{pname}' cannot be negative.")
            # MRP cap enforcement (when MRP is known on line item or catalog)
            item_mrp = it.get("mrp")
            if product is not None and product["mrp_paise"] is not None:
                item_mrp = paise_to_rupees(product["mrp_paise"])
            elif pname in catalog and catalog[pname].get("mrp") is not None:
                item_mrp = catalog[pname]["mrp"]
            if item_mrp is not None and float(item_mrp) > 0 and up > float(item_mrp) + 1e-6:
                raise ValueError(f"Unit price ₹{up:.2f} exceeds MRP ₹{float(item_mrp):.2f} for '{pname}'.")

            rate = float(it["gst_rate"] if it.get("gst_rate") is not None else (product["gst_rate"] if product else 0.0))
            disc = float(it.get("discount_pct", 0.0))
            # MRP includes all taxes, so GST added on top may not push the customer's price past it. 1 paisa is rounding.
            with_gst = up * (1 - disc / 100) * (1 + rate / 100)
            if not gst_inclusive and item_mrp is not None and float(item_mrp) > 0 and with_gst > float(item_mrp) + 0.01:
                raise ValueError(f"'{pname}' with GST is ₹{with_gst:.2f}, above its MRP ₹{float(item_mrp):.2f}.")
            line = compute_invoice_line_paise(up, qty, rate, disc, gst_inclusive=gst_inclusive)
            taxable_p += line["taxable_paise"]
            gst_p += line["gst_paise"]
            cgst_p += line["cgst_paise"]
            sgst_p += line["sgst_paise"]
            total_p += line["total_paise"]
            computed_items.append({
                "product_id": int(product["id"]) if product else None,
                "product_name": pname,
                "quantity": qty,
                "unit_price": up,
                "mrp": float(item_mrp) if item_mrp is not None else None,
                "gst_rate": rate,
                "discount_pct": disc,
                "taxable_paise": line["taxable_paise"],
                "cgst_paise": line["cgst_paise"],
                "sgst_paise": line["sgst_paise"],
                "total_paise": line["total_paise"],
                "attributes": {
                    str(k)[:40]: str(v).strip()[:120] for k, v in (it.get("attributes") or {}).items() if str(v or "").strip()
                },
            })

            if product is None and self.ingestion and active_table:
                try:
                    s_rows = self.ingestion.conn.execute(
                        f'SELECT MIN(stock) FROM "{active_table}" WHERE LOWER(CAST(product_name AS VARCHAR)) = ?',
                        [pname.lower()],
                    ).fetchone()
                    if s_rows and s_rows[0] is not None and float(s_rows[0]) < qty:
                        stock_warnings.append(f"Low/negative stock warning: {pname} had {s_rows[0]} left, billed {qty}.")
                except Exception:
                    pass

        shop = self.get_shop_profile()
        has_gst = bool(shop.get("gstin")) or gst_p > 0
        doc_type = "Tax Invoice" if has_gst else "Bill of Supply"
        now = time.time()

        customer = " ".join(str(customer_name or "").split()) or "Walk-in"
        if amount_paid is None:
            paid_p = 0 if pm == "udhaar" else total_p
        else:
            paid_p = to_paise(amount_paid)
        if not 0 <= paid_p <= total_p:
            raise ValueError("Amount paid must be between 0 and the bill total.")
        due_p = total_p - paid_p
        if due_p and customer.lower() in self.ANONYMOUS_CUSTOMERS:
            raise ValueError("Udhaar ke liye customer ka naam likhein. (Udhaar needs a customer name.)")

        with self.op_store.transaction() as conn:
            if idempotency_key:
                existing = conn.execute("SELECT * FROM bills WHERE idempotency_key = ?", (str(idempotency_key),)).fetchone()
                if existing:
                    if (existing["customer_name"] != customer or existing["payment_mode"] != pm
                            or existing["paid_paise"] != paid_p or existing["total_paise"] != total_p
                            or json.loads(existing["items_json"]) != computed_items):
                        raise ValueError("SAVE_CONFLICT: This key already belongs to another bill.")
                    return self._bill_result(existing, replay=True)
            bill_date = self.next_open_date()
            fy = self.current_fy_label(datetime.fromisoformat(bill_date))
            seq_row = conn.execute("SELECT next_seq FROM bill_sequences WHERE fy_label = ?", (fy,)).fetchone()
            seq_num = int(seq_row["next_seq"]) if seq_row else 1
            conn.execute("INSERT OR REPLACE INTO bill_sequences (fy_label, next_seq) VALUES (?, ?)", (fy, seq_num + 1))
            inv_no = f"DS-{fy}-{seq_num:05d}"
            cur = conn.execute(
                """
                INSERT INTO bills (
                    invoice_no, fy_label, customer_name, payment_mode, doc_type,
                    taxable_paise, gst_paise, total_paise, items_json, shop_snapshot_json,
                    is_cancelled, print_count, idempotency_key, created_at, business_date, paid_paise
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?)
                """,
                (
                    inv_no, fy, customer, pm, doc_type, taxable_p, gst_p, total_p, json.dumps(computed_items), json.dumps(shop),
                    str(idempotency_key) if idempotency_key else None, now, bill_date, paid_p,
                ),
            )
            bid = int(cur.lastrowid)

            costs: Dict[int, int] = {}
            for n, (line, product) in enumerate(zip(computed_items, products)):
                if product is None:
                    continue
                qty_milli = to_milli(line["quantity"])
                if product["cost_price_paise"] is not None:
                    costs[n] = round(int(product["cost_price_paise"]) * qty_milli / 1000)
                if product["track_stock"]:
                    after = self.inventory.move_stock(int(product["id"]), -qty_milli, "sale", inv_no)
                    if after < 0:
                        stock_warnings.append(
                            f"{line['product_name']}: stock ab {milli_to_qty(after):g} hai. Maal ginkar sahi karein."
                        )
            self._insert_bill_items(inv_no, computed_items, costs)
            if paid_p:
                self.post_daybook("in", paid_p, "cash" if pm == "udhaar" else pm, "sale", customer, f"Bill {inv_no}", "bill", inv_no, business_date=bill_date)
            if due_p:
                self._post_khata(customer, f"Bill {inv_no}", "udhaar_debit", due_p, "bill", inv_no)
            self.op_store.audit("BILL_SAVE", {"invoice_no": inv_no, "total_paise": total_p, "due_paise": due_p}, bid)
            row = conn.execute("SELECT * FROM bills WHERE id = ?", (bid,)).fetchone()
        return self._bill_result(row, replay=False, stock_warnings=stock_warnings)

    @staticmethod
    def _bill_result(row: sqlite3.Row, replay: bool, stock_warnings: Optional[List[str]] = None) -> Dict[str, Any]:
        items = json.loads(row["items_json"])
        total = paise_to_rupees(int(row["total_paise"]))
        paid_p = int(row["paid_paise"]) if row["paid_paise"] is not None else int(row["total_paise"])
        return {
            "saved": True,
            "idempotent_replay": replay,
            "id": int(row["id"]),
            "invoice_no": str(row["invoice_no"]),
            "customer_name": str(row["customer_name"]),
            "fy_label": str(row["fy_label"]),
            "business_date": str(row["business_date"]),
            "doc_type": str(row["doc_type"]),
            "taxable": paise_to_rupees(int(row["taxable_paise"])),
            "gst": paise_to_rupees(int(row["gst_paise"])),
            "cgst": paise_to_rupees(sum(int(i.get("cgst_paise", 0)) for i in items)),
            "sgst": paise_to_rupees(sum(int(i.get("sgst_paise", 0)) for i in items)),
            "total": total,
            "total_formatted": format_inr(total),
            "amount_paid": paise_to_rupees(paid_p),
            "amount_due": paise_to_rupees(int(row["total_paise"]) - paid_p),
            "items": items,
            "stock_warnings": stock_warnings or [],
        }

    def list_bills(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self.op_store._lock:
            rows = self.op_store.conn.execute(
                "SELECT * FROM bills ORDER BY id DESC LIMIT ?", (max(1, min(200, int(limit))),)
            ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            items = json.loads(r["items_json"])
            cgst_p = sum(int(it.get("cgst_paise", 0)) for it in items)
            sgst_p = sum(int(it.get("sgst_paise", 0)) for it in items)
            tot_r = paise_to_rupees(int(r["total_paise"]))
            out.append({
                "id": int(r["id"]),
                "invoice_no": str(r["invoice_no"]),
                "fy_label": str(r["fy_label"]),
                "customer_name": str(r["customer_name"]),
                "payment_mode": str(r["payment_mode"]),
                "doc_type": str(r["doc_type"]),
                "taxable": paise_to_rupees(int(r["taxable_paise"])),
                "gst": paise_to_rupees(int(r["gst_paise"])),
                "cgst": paise_to_rupees(cgst_p),
                "sgst": paise_to_rupees(sgst_p),
                "total": tot_r,
                "total_formatted": format_inr(tot_r),
                "amount_paid": paise_to_rupees(int(r["paid_paise"] if r["paid_paise"] is not None else r["total_paise"])),
                "returned": paise_to_rupees(int(r["returned_paise"])),
                "business_date": str(r["business_date"]),
                "items_count": len(items),
                "is_cancelled": bool(r["is_cancelled"]),
                "cancel_reason": r["cancel_reason"],
                "print_count": int(r["print_count"]),
                "created_at": float(r["created_at"]),
            })
        return out

    def get_dashboard_summary(self, active_table: Optional[str] = None, ml_engine: Any = None) -> Dict[str, Any]:
        """Operational 'Aaj ki Dukaan' live summary (zero cost/profit PII)."""
        bdate = self._today_str()
        with self.op_store._lock:
            bill_rows = self.op_store.conn.execute(
                "SELECT * FROM bills WHERE is_cancelled = 0 AND business_date = ? ORDER BY id DESC",
                (bdate,),
            ).fetchall()
            recent_bill_rows = self.op_store.conn.execute(
                "SELECT * FROM bills ORDER BY id DESC LIMIT 6"
            ).fetchall()
            khata_rows = self.op_store.conn.execute(
                "SELECT * FROM khata_entries WHERE is_undone = 0 ORDER BY id DESC"
            ).fetchall()
        todays_sales_p = sum(int(r["total_paise"]) - int(r["returned_paise"]) for r in bill_rows)
        db_sum = self.daybook_summary(business_date=bdate)

        khata_net_r = sum(max(0.0, acc["balance"]) for acc in self.khata_balances())
        table_due_r = 0.0
        critical_low_stock = 0
        if ml_engine and active_table:
            try:
                al = ml_engine.compute_alerts_and_reorder(active_table)
                critical_low_stock = int(al.get("counts", {}).get("critical", 0)) + int(al.get("counts", {}).get("high", 0))
                table_due_r = sum(float(p.get("due_amount", 0.0)) for p in al.get("overdue_payments", []))
            except Exception:
                pass

        if self.inventory.has_products():
            counts = self.inventory.stock_status()["counts"]
            critical_low_stock = counts["out"] + counts["low"]

        total_pending_udhaar = round(khata_net_r + table_due_r, 2)
        recent_activity: List[Dict[str, Any]] = []
        for r in recent_bill_rows:
            recent_activity.append({
                "kind": "bill",
                "title": f"{r['invoice_no']} · {r['customer_name']}",
                "subtitle": f"{str(r['payment_mode']).upper()}{' · CANCELLED' if r['is_cancelled'] else ''}",
                "amount_formatted": format_inr(paise_to_rupees(int(r["total_paise"]))),
                "created_at": float(r["created_at"]),
            })
        for r in khata_rows[:4]:
            recent_activity.append({
                "kind": "khata",
                "title": f"{r['customer']} · {r['item']}",
                "subtitle": "Udhaar (Debit)" if r["action"] == "udhaar_debit" else "Jama (Credit)",
                "amount_formatted": format_inr(paise_to_rupees(int(r["amount_paise"]))),
                "created_at": float(r["created_at"]),
            })
        for e in (db_sum.get("entries") or [])[:4]:
            recent_activity.append({
                "kind": "daybook",
                "title": f"{e.get('category', 'expense').title()} · {e.get('note') or e.get('party_name') or 'Cash'}",
                "subtitle": "Cash In" if e.get("direction") == "in" else "Cash Out",
                "amount_formatted": format_inr(float(e.get("amount", 0.0))),
                "created_at": float(e.get("created_at", 0.0)),
            })
        recent_activity.sort(key=lambda x: x["created_at"], reverse=True)

        return {
            "business_date": bdate,
            "todays_sales": paise_to_rupees(todays_sales_p),
            "todays_sales_formatted": format_inr(paise_to_rupees(todays_sales_p)),
            "todays_bills_count": len(bill_rows),
            "cash_in_galla": float(db_sum["expected_cash"]),
            "cash_in_galla_formatted": format_inr(float(db_sum["expected_cash"])),
            "pending_udhaar": total_pending_udhaar,
            "pending_udhaar_formatted": format_inr(total_pending_udhaar),
            "critical_low_stock_count": critical_low_stock,
            "recent_activity": recent_activity[:10],
        }

    def cancel_bill(self, invoice_no: str, reason: str) -> Dict[str, Any]:
        if not str(reason or "").strip():
            raise ValueError("Cancelling a bill requires a reason (bills are immutable and never deleted).")
        with self.op_store.transaction() as conn:
            if conn.execute("SELECT 1 FROM bill_returns WHERE invoice_no = ?", (invoice_no,)).fetchone():
                raise ValueError("Is bill ka kuch maal wapas ho chuka hai. Baaki maal bhi wapas karein, cancel nahi ho sakta.")
            res = conn.execute(
                "UPDATE bills SET is_cancelled = 1, cancel_reason = ?, cancelled_at = ?, cancel_business_date = ? "
                "WHERE invoice_no = ? AND is_cancelled = 0",
                (reason.strip(), time.time(), self.next_open_date(), invoice_no),
            )
            if res.rowcount != 1:
                raise ValueError(f"Active invoice '{invoice_no}' not found or already cancelled.")
            # Reverse only what this bill posted. Bills from before the connected core posted nothing.
            product_ids = self.inventory.reverse_movements(invoice_no, "sale", "sale_cancel")
            for r in conn.execute(
                "SELECT * FROM daybook_entries WHERE source_type = 'bill' AND source_ref = ?", (invoice_no,)
            ).fetchall():
                self.post_daybook(
                    "out", int(r["amount_paise"]), str(r["mode"]), "sale_refund", str(r["party_name"]),
                    f"Cancelled {invoice_no}", "bill_cancel", invoice_no,
                )
            for r in conn.execute(
                "SELECT * FROM khata_entries WHERE source_type = 'bill' AND source_ref = ?", (invoice_no,)
            ).fetchall():
                self._post_khata(
                    str(r["customer"]), f"Cancelled {invoice_no}", "payment_credit", int(r["amount_paise"]), "bill_cancel", invoice_no
                )
            self.op_store.audit("BILL_CANCEL", {"invoice_no": invoice_no, "reason": reason.strip()})
        return {"cancelled": True, "invoice_no": invoice_no, "reason": reason.strip(), "product_ids": product_ids}

    def render_bill_print(self, invoice_no: str, layout: str = "80mm", lang: Optional[str] = None) -> str:
        """Render 58mm, 80mm, or A4 print-CSS bill (marks reprint as DUPLICATE; bundles Devanagari fonts).
        Optional `lang` ('en' | 'hi' | 'hinglish') localizes labels while keeping default output unchanged when omitted."""
        if layout not in ("58mm", "80mm", "a4"):
            raise ValueError("Print layout must be '58mm', '80mm', or 'a4'.")
        labels_by_lang = {
            "en": {
                "inv": "Inv",
                "customer": "Customer",
                "mode": "Mode",
                "item": "Item",
                "qty": "Qty",
                "amt": "Amt",
                "taxable": "Taxable",
                "gst": "GST",
                "total": "Total",
                "paid": "Paid",
                "due": "Credit due",
                "returned": "Returned",
                "due_less": "Credit reduced",
                "discount": "Discount",
                "duplicate": "DUPLICATE",
                "cancelled": "CANCELLED",
                "assistant": "Assistant",
            },
            "hi": {
                "inv": "बिल सं.",
                "customer": "ग्राहक",
                "mode": "भुगतान",
                "item": "सामान",
                "qty": "मात्रा",
                "amt": "रकम",
                "taxable": "कर-योग्य",
                "gst": "GST",
                "total": "कुल",
                "paid": "प्राप्त",
                "due": "उधार बाकी",
                "returned": "वापस",
                "due_less": "उधार कम",
                "discount": "छूट",
                "duplicate": "डुप्लिकेट",
                "cancelled": "रद्द",
                "assistant": "सहायक",
            },
            "hinglish": {
                "inv": "Inv",
                "customer": "Customer",
                "mode": "Mode",
                "item": "Item",
                "qty": "Qty",
                "amt": "Amt",
                "taxable": "Taxable",
                "gst": "GST",
                "total": "Total",
                "paid": "Paid",
                "due": "Udhaar",
                "returned": "Returned",
                "due_less": "Udhaar less",
                "discount": "Discount",
                "duplicate": "DUPLICATE",
                "cancelled": "CANCELLED",
                "assistant": "Assistant",
            },
        }
        lbl = labels_by_lang.get(lang or "hinglish", labels_by_lang["hinglish"])
        with self.op_store.transaction() as conn:
            row = conn.execute("SELECT * FROM bills WHERE invoice_no = ?", (invoice_no,)).fetchone()
            if not row:
                raise ValueError(f"Confirmed invoice '{invoice_no}' not found.")
            is_duplicate = int(row["print_count"]) >= 1
            conn.execute(
                "UPDATE bills SET print_count = print_count + 1 WHERE id = ?", (int(row["id"]),)
            )
            returns = conn.execute(
                "SELECT return_no, total_paise, khata_paise FROM bill_returns WHERE invoice_no = ? ORDER BY id", (invoice_no,)
            ).fetchall()

        def money(paise: int) -> str:
            return escape_html_text(format_inr(paise_to_rupees(paise)))

        shop = json.loads(row["shop_snapshot_json"])
        items = json.loads(row["items_json"])
        width_css = "58mm" if layout == "58mm" else ("80mm" if layout == "80mm" else "210mm")
        font_px = "11px" if layout == "58mm" else ("12px" if layout == "80mm" else "14px")

        item_rows = []
        for it in items:
            details = "".join(
                f"<br><small>{escape_html_text(BILL_FIELD_LABELS.get(k, k))}: {escape_html_text(v)}</small>"
                for k, v in it.get("attributes", {}).items()
            )
            if it.get("discount_pct"):
                details += f"<br><small>{lbl['discount']} {float(it['discount_pct']):g}%</small>"
            item_rows.append(
                f"<tr><td>{escape_html_text(it['product_name'])}{details}</td>"
                f"<td>{escape_html_text(it['quantity'])}</td>"
                f"<td>{escape_html_text(format_inr(paise_to_rupees(it['total_paise'])))}</td></tr>"
            )

        due_paise = int(row["total_paise"]) - int(row["paid_paise"] if row["paid_paise"] is not None else row["total_paise"])
        settled = f"<p>{lbl['paid']}: {money(row['paid_paise'])} | <strong>{lbl['due']}: {money(due_paise)}</strong></p>" if due_paise > 0 else ""
        for ret in returns:
            off_khata = f" ({lbl['due_less']} {money(ret['khata_paise'])})" if ret["khata_paise"] else ""
            settled += f"<p>{lbl['returned']} {escape_html_text(ret['return_no'])}: {money(ret['total_paise'])}{off_khata}</p>"

        dup_badge = f"<div class='badge'>{lbl['duplicate']}</div>" if is_duplicate else ""
        cancel_badge = f"<div class='badge'>{lbl['cancelled']}: {escape_html_text(row['cancel_reason'])}</div>" if int(row["is_cancelled"]) else ""
        return (
            f"<!DOCTYPE html><html><head><meta charset='UTF-8'><style>"
            f"@page{{size:{width_css} auto;margin:4mm}}"
            f"body{{font-family:'Nirmala UI','Noto Sans Devanagari','Segoe UI',sans-serif;width:{width_css};font-size:{font_px};margin:0;padding:4mm;box-sizing:border-box;word-break:break-word}}"
            f"table{{width:100%;border-collapse:collapse}}th,td{{padding:2px 4px;border-bottom:1px dashed #ccc;text-align:left}}"
            f".badge{{border:1px solid #000;padding:2px 4px;font-weight:bold;display:inline-block;margin:4px 0}}"
            f"</style></head><body>"
            f"<h3>{escape_html_text(shop.get('shop_name',''))}</h3>"
            f"<div>{escape_html_text(shop.get('address',''))} {escape_html_text(shop.get('gstin',''))}</div>"
            f"<div><strong>{escape_html_text(row['doc_type'])}</strong> | {lbl['inv']}: {escape_html_text(row['invoice_no'])}</div>"
            f"{dup_badge}{cancel_badge}"
            f"<div>{lbl['customer']}: {escape_html_text(row['customer_name'])} | {lbl['mode']}: {escape_html_text(row['payment_mode'].upper())}</div>"
            f"<table><thead><tr><th>{lbl['item']}</th><th>{lbl['qty']}</th><th>{lbl['amt']}</th></tr></thead>"
            f"<tbody>{''.join(item_rows)}</tbody></table>"
            f"<p><strong>{lbl['taxable']}:</strong> {escape_html_text(format_inr(paise_to_rupees(row['taxable_paise'])))} | "
            f"<strong>{lbl['gst']}:</strong> {escape_html_text(format_inr(paise_to_rupees(row['gst_paise'])))}</p>"
            f"<h4>{lbl['total']}: {escape_html_text(format_inr(paise_to_rupees(row['total_paise'])))}</h4>"
            f"{settled}"
            f"<small>{escape_html_text(shop.get('bill_footer',''))} | {lbl['assistant']}: {escape_html_text(shop.get('assistant_name','Sarthi'))}</small>"
            f"</body></html>"
        )
