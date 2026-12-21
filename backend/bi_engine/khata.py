"""
Supervised Voice Khata Skill - Narrow, typed ACID write API for udhaar / credit entries.
Backed by OperationalStore (stdlib SQLite WAL + synchronous=FULL) in Phase 11 (C1, C6).
Never goes through NL-to-SQL. Always requires non-expired explicit confirmation and logs every write/undo.
"""

from __future__ import annotations

import difflib
import json
import re
import sqlite3
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from bi_engine.ingestion import DataIngestionSkill, normalize_records, sanitize_identifier
from bi_engine.money import paise_to_rupees, to_paise
from bi_engine.op_store import OperationalStore, StorageIntegrityError, _translate_os_db_error

UNIT_ALIASES: Dict[str, str] = {
    "unit": "unit",
    "pcs": "pcs",
    "piece": "pcs",
    "pieces": "pcs",
    "pc": "pcs",
    "kg": "kg",
    "kilo": "kg",
    "kgs": "kg",
    "kilogram": "kg",
    "gram": "g",
    "grams": "g",
    "g": "g",
    "gm": "g",
    "ltr": "ltr",
    "liter": "ltr",
    "litre": "ltr",
    "l": "ltr",
    "ml": "ml",
    "dozen": "dozen",
    "darjan": "dozen",
    "pack": "pack",
    "packet": "pack",
    "packets": "pack",
    "bottle": "bottle",
    "box": "box",
    "bag": "bag",
    "quintal": "quintal",
}

UNIT_CONVERSIONS_TO_BASE: Dict[str, Tuple[str, float]] = {
    "kg": ("kg", 1.0),
    "g": ("kg", 0.001),
    "quintal": ("kg", 100.0),
    "ltr": ("ltr", 1.0),
    "ml": ("ltr", 0.001),
    "pcs": ("pcs", 1.0),
    "dozen": ("pcs", 12.0),
    "unit": ("unit", 1.0),
    "pack": ("pack", 1.0),
    "bottle": ("bottle", 1.0),
    "box": ("box", 1.0),
    "bag": ("bag", 1.0),
}


def normalize_unit(unit: str) -> str:
    cleaned = str(unit or "").strip().lower()
    if cleaned not in UNIT_ALIASES:
        raise ValueError(f"Unknown unit '{unit}'. Supported units: {', '.join(sorted(set(UNIT_ALIASES.values())))}")
    return UNIT_ALIASES[cleaned]


def convert_unit(quantity: float, from_unit: str, to_unit: str) -> float:
    f_norm = normalize_unit(from_unit)
    t_norm = normalize_unit(to_unit)
    f_base, f_mult = UNIT_CONVERSIONS_TO_BASE[f_norm]
    t_base, t_mult = UNIT_CONVERSIONS_TO_BASE[t_norm]
    if f_base != t_base:
        raise ValueError(f"Cannot convert '{from_unit}' to incompatible unit '{to_unit}'.")
    return round(float(quantity) * f_mult / t_mult, 6)


class KhataSkill:
    """Manages ACID supervised khata_entries and append-only khata_audit_log in SQLite WAL."""

    def __init__(
        self,
        ingestion: DataIngestionSkill,
        op_store: Optional[OperationalStore] = None,
        confirmation_ttl_s: float = 120.0,
    ):
        self.ingestion = ingestion
        self.confirmation_ttl_s = confirmation_ttl_s
        if op_store is not None:
            self.op_store = op_store
        elif ingestion.db_path == ":memory:":
            tmp_dir = Path(tempfile.mkdtemp(prefix="dukaan_op_"))
            self.op_store = OperationalStore(tmp_dir / "dukaan_op.sqlite")
        else:
            db_parent = Path(ingestion.db_path).parent
            self.op_store = OperationalStore(db_parent / "dukaan_op.sqlite")

        self._pending_confirmations: Dict[str, Dict[str, Any]] = {}
        self._migrate_legacy_duckdb_khata()

    def _migrate_legacy_duckdb_khata(self) -> None:
        """One-time safe copy of any legacy DuckDB khata_entries into SQLite WAL (C6/J7)."""
        try:
            tables = {t.lower() for t in self.ingestion.list_tables()}
            if "khata_entries" not in tables:
                return
            with self.op_store._lock:
                existing = self.op_store.conn.execute("SELECT COUNT(*) AS c FROM khata_entries").fetchone()["c"]
                if existing > 0:
                    return
                legacy_rows = self.ingestion.execute_query("SELECT * FROM khata_entries ORDER BY id ASC")
                if not legacy_rows:
                    return
                self.op_store.conn.execute("BEGIN IMMEDIATE")
                for r in legacy_rows:
                    amt_p = to_paise(r.get("amount", 0.0))
                    u = UNIT_ALIASES.get(str(r.get("unit", "unit")).lower(), "unit")
                    b_u, mult = UNIT_CONVERSIONS_TO_BASE.get(u, ("unit", 1.0))
                    qty = float(r.get("quantity", 1.0))
                    self.op_store.conn.execute(
                        """
                        INSERT INTO khata_entries (created_at, customer, item, quantity, unit, action, amount_paise, base_quantity, base_unit)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            float(r.get("created_at") or time.time()),
                            str(r.get("customer") or "Walk-in Customer"),
                            str(r.get("item") or "Item"),
                            qty,
                            u,
                            str(r.get("action") or "udhaar_debit"),
                            amt_p,
                            round(qty * mult, 6),
                            b_u,
                        ),
                    )
                self.op_store.conn.execute("COMMIT")
        except Exception:
            pass

    def _load_aliases(self) -> Dict[str, str]:
        alias_path = Path(__file__).resolve().parent.parent / "config" / "product_aliases.json"
        if alias_path.exists():
            try:
                return json.loads(alias_path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _known_entities(self, active_table: Optional[str] = None) -> Dict[str, List[str]]:
        customers: List[str] = []
        products: List[str] = []
        if active_table:
            safe = sanitize_identifier(active_table)
            try:
                cols = [c["name"] for c in self.ingestion.get_table_schema(safe)]
                cust_col = next((c for c in cols if any(k in c.lower() for k in ("customer", "party", "client"))), None)
                prod_col = next((c for c in cols if any(k in c.lower() for k in ("product", "item", "sku"))), None)
                if cust_col:
                    rows = self.ingestion.execute_query(f'SELECT DISTINCT CAST("{cust_col}" AS VARCHAR) AS v FROM "{safe}" LIMIT 500')
                    customers.extend(str(r["v"]) for r in rows if r.get("v"))
                if prod_col:
                    rows = self.ingestion.execute_query(f'SELECT DISTINCT CAST("{prod_col}" AS VARCHAR) AS v FROM "{safe}" LIMIT 500')
                    products.extend(str(r["v"]) for r in rows if r.get("v"))
            except Exception:
                pass
        try:
            with self.op_store._lock:
                k_rows = self.op_store.conn.execute("SELECT DISTINCT customer FROM khata_entries WHERE is_undone = 0 LIMIT 200").fetchall()
                customers.extend(str(r["customer"]) for r in k_rows if r["customer"])
        except Exception:
            pass
        return {
            "customers": sorted(set(customers)),
            "products": sorted(set(products)),
        }

    def parse_command(
        self,
        text: str,
        active_table: Optional[str] = None,
        _now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Parse a Hinglish/English khata command into structured preview with ambiguity detection & confirmation TTL."""
        from bi_engine.intent_router import khata_direction, normalize_hinglish_spoken_numbers

        raw = text.strip()
        q = normalize_hinglish_spoken_numbers(raw).lower()
        aliases = self._load_aliases()
        entities = self._known_entities(active_table)

        action = "payment_credit" if khata_direction(q) == "credit" or re.search(r"\bclear\b", q) else "udhaar_debit"

        qty_match = re.search(
            r"(-?\d+(?:\.\d+)?)\s*(kilo|kg|kgs|gram|grams|gm|g|ltr|liter|litre|ml|dozen|darjan|pack|packet|packets|piece|pieces|pcs|pc|bottle|box|bag|quintal)?\b",
            q,
        )
        quantity = float(qty_match.group(1)) if qty_match else 1.0
        raw_unit = (qty_match.group(2) or "unit").lower()
        unit = UNIT_ALIASES.get(raw_unit, raw_unit)

        cust_raw = ""
        ko_match = re.match(r"^(.+?)\s+(?:ko|ke)\b", q)
        if ko_match:
            cust_raw = re.sub(r"\bji\b", "", ko_match.group(1)).strip()

        cust_candidates: List[str] = []
        if cust_raw:
            cust_candidates = [c for c in entities["customers"] if cust_raw in c.lower()]
            if not cust_candidates and entities["customers"]:
                cust_candidates = difflib.get_close_matches(cust_raw, entities["customers"], n=3, cutoff=0.55)

        resolved_customer = cust_candidates[0] if len(cust_candidates) == 1 else (cust_raw.title() if cust_raw else "Walk-in Customer")

        item_raw = ""
        if qty_match:
            after = q[qty_match.end():]
            after = re.sub(r"\b(udhaar|likh\s*do|likho|jama|kar\s*do|add|please)\b", "", after).strip()
            item_raw = after

        item_candidates: List[str] = []
        canonical_hint = None
        for ak, av in aliases.items():
            if re.search(rf"\b{re.escape(ak.lower())}\b", q):
                canonical_hint = av
                break

        search_term = (canonical_hint or item_raw).lower().strip()
        if search_term and entities["products"]:
            item_candidates = [p for p in entities["products"] if search_term in p.lower()]
            if not item_candidates:
                item_candidates = difflib.get_close_matches(search_term, entities["products"], n=3, cutoff=0.5)

        resolved_item = item_candidates[0] if len(item_candidates) == 1 else (canonical_hint or item_raw.title() or "Item")

        ambiguous = len(cust_candidates) > 1 or len(item_candidates) > 1
        clarification = None
        if len(cust_candidates) > 1:
            clarification = f"Multiple customers match '{cust_raw}': {', '.join(cust_candidates)}. Which one?"
        elif len(item_candidates) > 1:
            clarification = f"Multiple products match '{search_term}': {', '.join(item_candidates)}. Which one?"

        now_ts = float(_now if _now is not None else time.time())
        conf_id = uuid.uuid4().hex
        expires_at = now_ts + self.confirmation_ttl_s
        self._pending_confirmations[conf_id] = {"expires_at": expires_at, "used": False}

        preview = {
            "customer": resolved_customer,
            "item": resolved_item,
            "quantity": quantity,
            "unit": unit,
            "action": action,
            "amount": 0.0,
            "confirmation_id": conf_id,
            "expires_at": expires_at,
        }
        return {
            "raw_text": raw,
            "preview": preview,
            "ambiguous": ambiguous,
            "customer_candidates": cust_candidates,
            "item_candidates": item_candidates,
            "clarification_question": clarification,
            "requires_confirmation": True,
        }

    def commit_entry(
        self,
        customer: str,
        item: str,
        quantity: float,
        unit: str = "unit",
        action: str = "udhaar_debit",
        amount: float = 0.0,
        confirmed: bool = False,
        idempotency_key: Optional[str] = None,
        confirmation_id: Optional[str] = None,
        _now: Optional[float] = None,
    ) -> Dict[str, Any]:
        if not confirmed:
            raise ValueError("Explicit owner confirmation (confirmed=True) is required before saving to khata.")

        now = float(_now if _now is not None else time.time())

        if confirmation_id is not None:
            meta = self._pending_confirmations.get(confirmation_id)
            if meta is None:
                raise ValueError("Pending confirmation not found or already cleared.")
            if now > meta["expires_at"]:
                self._pending_confirmations.pop(confirmation_id, None)
                raise ValueError("Pending khata confirmation expired. Please re-confirm the entry.")

        if quantity <= 0 or quantity > 100_000:
            raise ValueError(f"Invalid quantity {quantity}: must be > 0 and <= 100,000.")
        if amount < 0 or amount > 10_000_000:
            raise ValueError(f"Invalid amount {amount}: must be between 0 and 10,000,000.")
        if action not in ("udhaar_debit", "payment_credit"):
            raise ValueError(f"Invalid khata action '{action}'.")

        norm_u = normalize_unit(unit)
        b_unit, mult = UNIT_CONVERSIONS_TO_BASE[norm_u]
        base_qty = round(float(quantity) * mult, 6)
        amount_paise = to_paise(amount)
        safe_customer = str(customer or "").strip() or "Walk-in Customer"
        safe_item = str(item or "").strip() or "Item"

        def check_replay(row):
            prior = tuple(row[k] for k in ("customer", "item", "quantity", "unit", "action", "amount_paise"))
            if prior != (safe_customer, safe_item, float(quantity), norm_u, action, amount_paise):
                raise ValueError("SAVE_CONFLICT: This key already belongs to another credit entry.")

        with self.op_store._lock:
            try:
                if idempotency_key:
                    dup = self.op_store.conn.execute(
                        "SELECT * FROM khata_entries WHERE idempotency_key = ?",
                        (idempotency_key,),
                    ).fetchone()
                    if dup:
                        check_replay(dup)
                        if confirmation_id:
                            self._pending_confirmations.pop(confirmation_id, None)
                        return {
                            "saved": True,
                            "idempotent_replay": True,
                            "entry": self._row_to_entry_dict(dup),
                        }

                self.op_store.conn.execute("BEGIN IMMEDIATE")
                cur = self.op_store.conn.execute(
                    """
                    INSERT INTO khata_entries
                        (created_at, customer, item, quantity, unit, action, amount_paise, idempotency_key, is_undone, base_quantity, base_unit)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        now,
                        safe_customer,
                        safe_item,
                        float(quantity),
                        norm_u,
                        action,
                        amount_paise,
                        idempotency_key,
                        base_qty,
                        b_unit,
                    ),
                )
                entry_id = int(cur.lastrowid)
                details = json.dumps({
                    "customer": safe_customer,
                    "item": safe_item,
                    "quantity": float(quantity),
                    "unit": norm_u,
                    "base_quantity": base_qty,
                    "base_unit": b_unit,
                    "action": action,
                    "amount_paise": amount_paise,
                    "amount": paise_to_rupees(amount_paise),
                    "idempotency_key": idempotency_key,
                })
                self.op_store.conn.execute(
                    "INSERT INTO khata_audit_log (created_at, op, entry_id, details) VALUES (?, 'INSERT', ?, ?)",
                    (now, entry_id, details),
                )
                self.op_store.conn.execute("COMMIT")
            except ValueError:
                if self.op_store.conn.in_transaction:
                    self.op_store.conn.rollback()
                raise
            except sqlite3.IntegrityError:
                try:
                    self.op_store.conn.execute("ROLLBACK")
                except Exception:
                    pass
                if idempotency_key:
                    dup = self.op_store.conn.execute(
                        "SELECT * FROM khata_entries WHERE idempotency_key = ?",
                        (idempotency_key,),
                    ).fetchone()
                    if dup:
                        check_replay(dup)
                        return {"saved": True, "idempotent_replay": True, "entry": self._row_to_entry_dict(dup)}
                raise
            except Exception as exc:
                try:
                    self.op_store.conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise _translate_os_db_error(exc, self.op_store.db_path) from exc

        if confirmation_id:
            self._pending_confirmations.pop(confirmation_id, None)

        return {
            "saved": True,
            "idempotent_replay": False,
            "entry": {
                "id": entry_id,
                "customer": safe_customer,
                "item": safe_item,
                "quantity": float(quantity),
                "unit": norm_u,
                "base_quantity": base_qty,
                "base_unit": b_unit,
                "action": action,
                "amount": paise_to_rupees(amount_paise),
                "amount_paise": amount_paise,
            },
        }

    @staticmethod
    def _row_to_entry_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": int(row["id"]),
            "created_at": float(row["created_at"]),
            "customer": str(row["customer"]),
            "item": str(row["item"]),
            "quantity": float(row["quantity"]),
            "unit": str(row["unit"]),
            "base_quantity": float(row["base_quantity"]),
            "base_unit": str(row["base_unit"]),
            "action": str(row["action"]),
            "amount_paise": int(row["amount_paise"]),
            "amount": paise_to_rupees(int(row["amount_paise"])),
            "idempotency_key": row["idempotency_key"],
            "is_undone": bool(row["is_undone"]),
        }

    def undo_last_entry(self) -> Dict[str, Any]:
        """Undo ONLY the latest non-undone entry cleanly while keeping append-only audit log."""
        with self.op_store._lock:
            row = self.op_store.conn.execute(
                "SELECT * FROM khata_entries WHERE is_undone = 0 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not row:
                return {"undone": False, "message": "No active khata entries to undo."}
            if str(row["source_type"]).startswith("bill"):
                return {
                    "undone": False,
                    "message": f"This khata entry belongs to bill {row['source_ref']}. Cancel the bill instead.",
                }
            if str(row["source_type"]) == "daybook":
                # Undoing only this side would bring the debt back while the money stays in the drawer.
                return {
                    "undone": False,
                    "message": "This payment is also in the daybook. Write a daybook entry for the money given back instead.",
                }
            entry = self._row_to_entry_dict(row)
            entry_id = entry["id"]
            now = time.time()
            try:
                self.op_store.conn.execute("BEGIN IMMEDIATE")
                updated = self.op_store.conn.execute(
                    "UPDATE khata_entries SET is_undone = 1 WHERE id = ? AND is_undone = 0",
                    (entry_id,),
                )
                if updated.rowcount != 1:
                    self.op_store.conn.execute("ROLLBACK")
                    return {"undone": False, "message": "Entry already undone."}
                self.op_store.conn.execute(
                    "INSERT INTO khata_audit_log (created_at, op, entry_id, details) VALUES (?, 'UNDO', ?, ?)",
                    (now, entry_id, json.dumps(entry)),
                )
                self.op_store.conn.execute("COMMIT")
            except Exception as exc:
                try:
                    self.op_store.conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise _translate_os_db_error(exc, self.op_store.db_path) from exc
            return {"undone": True, "removed_entry": entry}

    def list_entries(self, include_undone: bool = False) -> Dict[str, Any]:
        with self.op_store._lock:
            where = "" if include_undone else "WHERE is_undone = 0"
            e_rows = self.op_store.conn.execute(f"SELECT * FROM khata_entries {where} ORDER BY id DESC LIMIT 100").fetchall()
            a_rows = self.op_store.conn.execute("SELECT * FROM khata_audit_log ORDER BY id DESC LIMIT 100").fetchall()
        entries = [self._row_to_entry_dict(r) for r in e_rows]
        audit = [
            {
                "id": int(r["id"]),
                "created_at": float(r["created_at"]),
                "op": str(r["op"]),
                "entry_id": r["entry_id"],
                "details": str(r["details"]),
            }
            for r in a_rows
        ]
        return {"entries": entries, "audit_log": audit}
