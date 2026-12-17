"""
Supervised Voice Khata Skill - Narrow, typed write API for udhaar / credit entries.
Never goes through NL-to-SQL. Always requires explicit confirmation and logs every write/undo.
"""

import difflib
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from bi_engine.ingestion import DataIngestionSkill, normalize_records, sanitize_identifier


class KhataSkill:
    """Manages supervised khata_entries and khata_audit_log tables in DuckDB."""

    def __init__(self, ingestion: DataIngestionSkill):
        self.ingestion = ingestion
        self._ensure_tables()

    def _ensure_tables(self) -> None:
        self.ingestion.conn.execute("""
            CREATE TABLE IF NOT EXISTS khata_entries (
                id INTEGER,
                created_at DOUBLE,
                customer VARCHAR,
                item VARCHAR,
                quantity DOUBLE,
                unit VARCHAR,
                action VARCHAR,
                amount DOUBLE
            )
        """)
        self.ingestion.conn.execute("""
            CREATE TABLE IF NOT EXISTS khata_audit_log (
                id INTEGER,
                created_at DOUBLE,
                op VARCHAR,
                entry_id INTEGER,
                details VARCHAR
            )
        """)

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
            k_cust = self.ingestion.execute_query("SELECT DISTINCT customer AS v FROM khata_entries LIMIT 200")
            customers.extend(str(r["v"]) for r in k_cust if r.get("v"))
        except Exception:
            pass
        return {
            "customers": sorted(set(customers)),
            "products": sorted(set(products)),
        }

    def parse_command(self, text: str, active_table: Optional[str] = None) -> Dict[str, Any]:
        """Parse a Hinglish/English khata command into structured preview with ambiguity detection."""
        raw = text.strip()
        q = raw.lower()
        aliases = self._load_aliases()
        entities = self._known_entities(active_table)

        # Action
        action = "payment_credit" if any(k in q for k in ("jama", "paid", "received", "diya", "clear")) else "udhaar_debit"

        # Quantity + unit
        qty_match = re.search(r"(\d+(?:\.\d+)?)\s*(kilo|kg|gram|g|ltr|liter|litre|pack|packet|piece|pcs|pc|bottle|box)?\b", q)
        quantity = float(qty_match.group(1)) if qty_match else 1.0
        unit = (qty_match.group(2) or "unit").lower()
        if unit == "kilo":
            unit = "kg"

        # Customer: text before "ko" / "ke" if present
        cust_raw = ""
        ko_match = re.match(r"^(.+?)\s+(?:ko|ke)\b", q)
        if ko_match:
            cust_raw = re.sub(r"\bji\b", "", ko_match.group(1)).strip()

        # Fuzzy/substring match customer
        cust_candidates: List[str] = []
        if cust_raw:
            cust_candidates = [c for c in entities["customers"] if cust_raw in c.lower()]
            if not cust_candidates and entities["customers"]:
                cust_candidates = difflib.get_close_matches(cust_raw, entities["customers"], n=3, cutoff=0.55)

        resolved_customer = cust_candidates[0] if len(cust_candidates) == 1 else (cust_raw.title() if cust_raw else "Walk-in Customer")

        # Item: check aliases or tokens after quantity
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

        preview = {
            "customer": resolved_customer,
            "item": resolved_item,
            "quantity": quantity,
            "unit": unit,
            "action": action,
            "amount": 0.0,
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
        unit: str,
        action: str = "udhaar_debit",
        amount: float = 0.0,
        confirmed: bool = False,
    ) -> Dict[str, Any]:
        if not confirmed:
            raise ValueError("Explicit owner confirmation (confirmed=True) is required before saving to khata.")
        self._ensure_tables()
        next_id_row = self.ingestion.execute_query("SELECT COALESCE(MAX(id), 0) + 1 AS nid FROM khata_entries")
        entry_id = int(next_id_row[0]["nid"])
        now = time.time()
        self.ingestion.conn.execute(
            "INSERT INTO khata_entries (id, created_at, customer, item, quantity, unit, action, amount) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [entry_id, now, customer, item, float(quantity), unit, action, float(amount)],
        )
        audit_id_row = self.ingestion.execute_query("SELECT COALESCE(MAX(id), 0) + 1 AS aid FROM khata_audit_log")
        audit_id = int(audit_id_row[0]["aid"])
        details = json.dumps({"customer": customer, "item": item, "quantity": quantity, "unit": unit, "action": action, "amount": amount})
        self.ingestion.conn.execute(
            "INSERT INTO khata_audit_log (id, created_at, op, entry_id, details) VALUES (?, ?, ?, ?, ?)",
            [audit_id, now, "INSERT", entry_id, details],
        )
        return {
            "saved": True,
            "entry": {"id": entry_id, "customer": customer, "item": item, "quantity": quantity, "unit": unit, "action": action, "amount": amount},
        }

    def undo_last_entry(self) -> Dict[str, Any]:
        self._ensure_tables()
        last = self.ingestion.execute_query("SELECT * FROM khata_entries ORDER BY id DESC LIMIT 1")
        if not last:
            return {"undone": False, "message": "No khata entries to undo."}
        entry = last[0]
        entry_id = int(entry["id"])
        self.ingestion.conn.execute("DELETE FROM khata_entries WHERE id = ?", [entry_id])
        audit_id_row = self.ingestion.execute_query("SELECT COALESCE(MAX(id), 0) + 1 AS aid FROM khata_audit_log")
        audit_id = int(audit_id_row[0]["aid"])
        self.ingestion.conn.execute(
            "INSERT INTO khata_audit_log (id, created_at, op, entry_id, details) VALUES (?, ?, ?, ?, ?)",
            [audit_id, time.time(), "UNDO", entry_id, json.dumps(normalize_records([entry])[0])],
        )
        return {"undone": True, "removed_entry": entry}

    def list_entries(self) -> Dict[str, Any]:
        self._ensure_tables()
        entries = self.ingestion.execute_query("SELECT * FROM khata_entries ORDER BY id DESC LIMIT 100")
        audit = self.ingestion.execute_query("SELECT * FROM khata_audit_log ORDER BY id DESC LIMIT 100")
        return {"entries": entries, "audit_log": audit}
