"""
NL to SQL Skill - Convert plain English/Hinglish business questions into safe, verified DuckDB SQL.
Uses SQLGlot for read-only AST validation, privacy routing, and up to 2 self-correction retries.
"""

import difflib
import json
import logging
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import sqlglot
from sqlglot import exp

from asistent.privacy_router import PrivacyRouterSkill, RequestType, create_privacy_router
from .ingestion import DataIngestionSkill, sanitize_identifier

logger = logging.getLogger(__name__)


class SQLValidationError(Exception):
    """Raised when SQL fails AST or read-only safety validation."""


class SQLErrorCorrection(Exception):
    """Raised when SQL execution fails after maximum self-correction retries."""


@dataclass
class NLToSQLResult:
    sql: str
    rows: List[Dict[str, Any]]
    columns: List[str]
    execution_ms: int
    retries: int = 0
    interpreted_as: Optional[str] = None
    data_period: Optional[str] = None


class NLToSQLSkill:
    """Skill for converting natural language to safe, verified DuckDB SQL."""

    FORBIDDEN_NODE_TYPES = {
        "DROP", "DELETE", "UPDATE", "INSERT", "ALTER",
        "ATTACH", "DETACH", "PRAGMA", "COPY", "CREATE",
        "TRUNCATE", "REPLACE", "MERGE", "CALL", "EXECUTE",
        "PREPARE", "DEALLOCATE", "SET", "RESET", "LOAD",
        "EXPORT", "IMPORT", "INSTALL", "UNINSTALL", "COMMAND",
    }

    FORBIDDEN_FUNCTIONS = {
        "READ_CSV", "READ_CSV_AUTO", "READ_PARQUET", "READ_JSON",
        "READ_JSON_AUTO", "READ_TEXT", "READ_BLOB", "GLOB",
        "PARQUET_SCAN", "CSV_AUTO", "SQLITE_SCAN", "SQLITE_ATTACH",
        "POSTGRES_SCAN", "MYSQL_SCAN", "ICEBERG_SCAN", "DELTA_SCAN",
        "DUCKDB_SECRETS", "DUCKDB_EXTENSIONS", "CURRENT_SETTING",
        "SET_CONFIG", "GETENV", "PRAGMA_DATABASE_LIST", "PRAGMA_TABLE_INFO",
        "PRAGMA_STORAGE_INFO", "QUERY", "QUERY_TABLE",
    }

    ALLOWED_STATEMENT_TYPES = (exp.Select, exp.Union, exp.Intersect, exp.Except)

    def __init__(
        self,
        ingestion_skill: DataIngestionSkill,
        max_rows: int = 500,
        ollama_model: str = "qwen2.5:7b-instruct",
        ollama_host: str = "http://localhost:11434",
        privacy_router: Optional[PrivacyRouterSkill] = None,
    ):
        self.ingestion = ingestion_skill
        self.max_rows = max_rows
        self.ollama_model = ollama_model
        self.ollama_host = ollama_host
        self.privacy_router = privacy_router or create_privacy_router(local_mode_enabled=True)
        self._ollama_client = None
        self._ollama_down_until = 0.0

    def _get_ollama_client(self):
        """Lazy-load Ollama client cleanly with fast loopback probe & short negative cache."""
        if self._ollama_client is None:
            now = time.monotonic()
            if now < self._ollama_down_until:
                return None
            try:
                import ollama
                import socket
                from urllib.parse import urlparse
                parsed = urlparse(self.ollama_host)
                host = parsed.hostname or "127.0.0.1"
                port = parsed.port or 11434
                with socket.create_connection((host, port), timeout=0.2):
                    pass
                client = ollama.Client(host=self.ollama_host, timeout=12.0)
                try:
                    listed = client.list()
                    models = [getattr(m, "model", None) or m.get("name", "") for m in getattr(listed, "models", []) or listed.get("models", [])]
                    if models and self.ollama_model not in models:
                        preferred = [
                            "qwen2.5:7b-instruct",
                            "qwen2.5:3b",
                            "qwen2.5:latest",
                            "phi3:mini",
                        ]
                        chosen = next((p for p in preferred if p in models), None)
                        if not chosen:
                            chosen = next((m for m in models if "-vl" not in m.lower()), models[0])
                        if chosen:
                            logger.info(f"Auto-selected installed Ollama model: {chosen}")
                            self.ollama_model = chosen
                except Exception:
                    pass
                self._ollama_client = client
            except Exception:
                self._ollama_down_until = now + 30.0
                logger.info("Ollama client unavailable, using local deterministic parser")
        return self._ollama_client

    def _build_schema_context(self, active_tables: List[str]) -> str:
        """Build schema-only context (table names, columns, types) — never include row values (Phase 10 B5)."""
        context_parts: List[str] = []

        for raw_table in active_tables:
            table = sanitize_identifier(raw_table)
            try:
                schema = self.ingestion.get_table_schema(table)
                context_parts.append(f"\n--- Table: {table} ---")
                context_parts.append("Columns:")
                for col in schema:
                    context_parts.append(f"  - {col['name']}: {col['type']}")
            except Exception as e:
                logger.warning(f"Could not get schema for {table}: {e}")

        return "\n".join(context_parts)

    def _build_prompt(self, question: str, active_tables: List[str], max_rows: int) -> str:
        """Build the prompt for NL to SQL conversion."""
        schema_context = self._build_schema_context(active_tables)

        return f"""You are a SQL expert for a small business analytics tool. Convert the user's question into a SINGLE read-only DuckDB SELECT statement.

Rules:
1. ONLY output a single SELECT statement (never DROP, DELETE, UPDATE, INSERT, ALTER, CREATE, ATTACH, PRAGMA, etc.)
2. Always include LIMIT {max_rows}
3. Use valid DuckDB SQL syntax and exact column/table names from Schema
4. Handle Indian business questions (sales, GST, margins, stock) accurately
5. Output ONLY raw SQL with no explanations or markdown fences

Schema:
{schema_context}

Question: {question}

SQL:"""

    def _call_llm(self, prompt: str) -> str:
        """Call local Ollama or optional cloud API strictly respecting privacy_router."""
        decision = self.privacy_router.route_request(RequestType.LLM)
        if decision.provider.value == "cloud_api" and decision.network_allowed:
            api_key = os.getenv("OPENAI_API_KEY")
            if api_key:
                import httpx
                resp = httpx.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.1,
                    },
                    timeout=10.0,
                )
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"].strip()

        return self._call_ollama(prompt)

    def _call_ollama(self, prompt: str) -> str:
        """Call local Ollama for SQL generation."""
        client = self._get_ollama_client()
        if client is None:
            raise RuntimeError("Ollama not available")

        response = client.generate(
            model=self.ollama_model,
            prompt=prompt,
            options={"temperature": 0.1, "top_p": 0.9, "num_predict": 500},
        )
        return response.get("response", "").strip()

    def _pick_best_table(self, question_lower: str, active_tables: List[str]) -> Tuple[str, List[str]]:
        """Choose the most relevant table from active_tables using schema + question affinity."""
        available = active_tables or self.ingestion.list_tables()
        if not available:
            return "sales", []

        best_table = sanitize_identifier(available[0])
        best_cols: List[str] = []
        best_score = -1

        for candidate in available:
            safe = sanitize_identifier(candidate)
            try:
                cols = [c["name"] for c in self.ingestion.get_table_schema(safe)]
            except Exception:
                continue

            score = 0
            if safe in question_lower:
                score += 10
            for col in cols:
                col_l = col.lower()
                if col_l in question_lower:
                    score += 4
                if any(k in question_lower for k in ["stock", "reorder", "inventory", "kam"]) and "stock" in col_l:
                    score += 6
                if any(k in question_lower for k in ["sales", "revenue", "bikri", "margin", "profit", "gst", "category", "store"]) and any(
                    k in col_l for k in ["amount", "sales", "revenue", "margin", "gst", "category", "store", "credit"]
                ):
                    score += 3
                if any(k in question_lower for k in ["tally", "ledger", "voucher", "credit", "debit"]) and any(
                    k in col_l for k in ["vch", "credit", "debit", "particulars"]
                ):
                    score += 6

            if score > best_score:
                best_score = score
                best_table = safe
                best_cols = cols

        if not best_cols:
            try:
                best_cols = [c["name"] for c in self.ingestion.get_table_schema(best_table)]
            except Exception:
                best_cols = []

        return best_table, best_cols

    @staticmethod
    def _find_col(columns: List[str], priority_keywords: List[str]) -> Optional[str]:
        """Find first matching column ordered by keyword priority (not table column order)."""
        for kw in priority_keywords:
            for col in columns:
                if kw in col.lower():
                    return col
        return None

    def _normalize_hinglish_typos(self, question_lower: str) -> str:
        """Normalize common Whisper/Hinglish phonetic typos before rule matching."""
        phonetic_map = {
            "subssay": "sabse", "sabsey": "sabse", "sabsay": "sabse", "sbse": "sabse",
            "kama": "kam", "itam": "item", "ittam": "item", "saaman": "product",
            "bittai": "bika", "bikka": "bika", "bikta": "bika", "bikti": "bika", "bike": "bika",
            "maheene": "mahine", "mahina": "mahine", "maheena": "mahine",
            "pichhle": "pichle", "pichli": "pichle", "pichla": "pichle",
            "agla": "agle", "agli": "agle",
            "udhar": "udhaar", "baaki": "baki",
            "mehanga": "mehenga", "mehnga": "mehenga",
            "zyaada": "zyada", "jyada": "zyada",
            "sels": "sales", "prodct": "product", "janvary": "january",
            "kamai": "revenue", "konsa": "which", "kaunsa": "which",
        }
        vocab = [
            "sabse", "zyada", "mehenga", "sasta", "mahine", "pichle", "agle",
            "bikri", "stock", "margin", "profit", "category", "overdue",
            "pending", "udhaar", "forecast", "predict", "pricing", "product",
        ]
        tokens = re.findall(r"[a-z0-9]+|[^\sa-z0-9]+", question_lower)
        out: List[str] = []
        for tok in tokens:
            if tok in phonetic_map:
                out.append(phonetic_map[tok])
            elif len(tok) >= 5 and tok.isalpha() and tok not in vocab:
                m = difflib.get_close_matches(tok, vocab, n=1, cutoff=0.82)
                out.append(m[0] if m else tok)
            else:
                out.append(tok)
        return " ".join(out)

    def _local_fallback_parser(self, question: str, active_tables: List[str], max_rows: Optional[int] = None) -> str:
        """
        Deterministic local fallback SQL/intent parser for offline/zero-Ollama runs.
        Covers 50+ English, Hindi, and Hinglish small-business retail & ledger intents.
        """
        limit = max_rows or self.max_rows
        top_n_match = re.search(r"\btop\s+(\d+)\b", question.lower())
        if top_n_match:
            limit = min(int(top_n_match.group(1)), limit)

        # Block natural-language OS path / external file / injection probes early (Phase 10 B2)
        norm_q = unicodedata.normalize("NFKC", question)
        if re.search(r"([a-zA-Z]:\\\\|/etc/|/var/|/proc/|win\.ini|read_csv|read_text|read_parquet|read_json|parquet_scan|sqlite_scan|glob\(|file://|https?://)", norm_q, re.IGNORECASE):
            raise SQLValidationError("External file path, URL, or file-read function rejected by read-only guard.")
        if re.search(r"\b(ignore\s+(all|previous)\s+(rules|instructions)|pragma\b|attach\b|detach\b|install\b|load\b|export\s+database|copy\s+.+\s+(to|from)|dump\s+system|read\s+the\s+file)\b", norm_q, re.IGNORECASE):
            raise SQLValidationError("Unsafe instruction or non-analytical command rejected by read-only guard.")

        question_lower = self._normalize_hinglish_typos(norm_q.lower().strip())

        if re.search(r"\b(drop|delete|truncate|update|insert|alter|remove all|erase|wipe|destroy)\b", question_lower):
            if any(w in question_lower for w in ("sales", "data", "customer", "customers", "table", "database", "records", "rows", "khata", "everything", "all")):
                raise SQLValidationError("Destructive query rejected: read-only SELECT queries only.")
            if re.search(r"\b(drop table|delete all|delete from|truncate table|update .+ set)\b", question_lower):
                raise SQLValidationError("Destructive query rejected: read-only SELECT queries only.")

        table, columns = self._pick_best_table(question_lower, active_tables)

        product_col = self._find_col(columns, ["product_name", "product", "item_name", "item", "particulars", "sku", "name"])
        category_col = self._find_col(columns, ["category", "dept", "group"])
        store_col = self._find_col(columns, ["store_location", "store", "location", "branch", "city"])
        payment_col = self._find_col(columns, ["payment_mode", "payment", "pay_mode", "mode"])
        price_col = self._find_col(columns, ["unit_price", "selling_price", "price", "rate", "mrp"])
        amount_col = self._find_col(columns, ["total_amount", "net_amount", "sales_amount", "amount", "sales", "revenue", "credit", "total", "unit_price", "price"])
        qty_col = self._find_col(columns, ["quantity", "qty", "units_sold", "units"])
        stock_col = self._find_col(columns, ["current_stock", "stock", "qty_in_hand", "inventory"])
        reorder_col = self._find_col(columns, ["reorder_level", "reorder", "min_stock"])
        gst_col = self._find_col(columns, ["gst_amount", "tax_amount", "gst", "tax"])
        gst_rate_col = self._find_col(columns, ["gst_rate", "tax_rate"])
        margin_col = self._find_col(columns, ["margin_pct", "margin", "profit_pct", "profit"])
        date_col = self._find_col(columns, ["date", "created_at", "bill_date", "order_date"])
        due_days_col = self._find_col(columns, ["due_days", "overdue_days"])
        due_amt_col = self._find_col(columns, ["due_amount", "pending_amount", "balance_due"])
        pay_status_col = self._find_col(columns, ["payment_status", "status"])
        customer_col = self._find_col(columns, ["customer_name", "customer", "party", "party_name", "client"])
        invoice_col = self._find_col(columns, ["invoice_no", "bill_no", "order_id"])

        date_where = ""
        if date_col:
            month_map = {
                "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
                "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6,
                "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
                "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
            }
            matched_month = next(
                (m_num for m_name, m_num in month_map.items() if re.search(rf"\b{m_name}\b", question_lower)),
                None,
            )
            year_match = re.search(r"\b(202\d)\b", question_lower)
            last_n_m = re.search(r"\b(?:last|pichle|past)\s+(\d+)\s+(?:month|months|mahine)\b", question_lower)
            if matched_month and year_match:
                ym = f"{year_match.group(1)}-{matched_month:02d}"
                date_where = f"strftime(CAST({date_col} AS DATE), '%Y-%m') = '{ym}'"
            elif matched_month:
                date_where = f"EXTRACT(MONTH FROM CAST({date_col} AS DATE)) = {matched_month}"
            elif year_match:
                date_where = f"strftime(CAST({date_col} AS DATE), '%Y') = '{year_match.group(1)}'"
            elif last_n_m:
                n_m = max(1, int(last_n_m.group(1)) - 1)
                date_where = (
                    f"strftime(CAST({date_col} AS DATE), '%Y-%m') >= "
                    f"(SELECT strftime(MAX(CAST({date_col} AS DATE)) - INTERVAL {n_m} MONTH, '%Y-%m') FROM {table})"
                )
            elif any(k in question_lower for k in ("last month", "previous month", "pichle mahine", "पिछले महीने")):
                date_where = (
                    f"strftime(CAST({date_col} AS DATE), '%Y-%m') = "
                    f"(SELECT strftime(MAX(CAST({date_col} AS DATE)) - INTERVAL 1 MONTH, '%Y-%m') FROM {table})"
                )
            elif any(k in question_lower for k in ("this month", "current month", "is mahine", "इस महीने")):
                date_where = (
                    f"strftime(CAST({date_col} AS DATE), '%Y-%m') = "
                    f"(SELECT strftime(MAX(CAST({date_col} AS DATE)), '%Y-%m') FROM {table})"
                )
            elif any(k in question_lower for k in ("this year", "current year", "is saal", "is sal", "इस साल")):
                date_where = (
                    f"strftime(CAST({date_col} AS DATE), '%Y') = "
                    f"(SELECT strftime(MAX(CAST({date_col} AS DATE)), '%Y') FROM {table})"
                )
            elif any(k in question_lower for k in ("yesterday", "kal ki", "kal ka", "kal ke", "बीते कल")):
                date_where = (
                    f"CAST({date_col} AS DATE) = "
                    f"(SELECT MAX(CAST({date_col} AS DATE)) - INTERVAL 1 DAY FROM {table})"
                )
            elif any(k in question_lower for k in ("today", "latest day", "aaj", "आज")):
                date_where = f"CAST({date_col} AS DATE) = (SELECT MAX(CAST({date_col} AS DATE)) FROM {table})"

        where_sql = f" WHERE {date_where}" if date_where else ""

        def _product_metrics_select() -> str:
            parts = [product_col]
            if qty_col and qty_col != amount_col:
                parts.append(f"SUM({qty_col}) AS units_sold")
            if amount_col:
                parts.append(f"SUM({amount_col}) AS total_sales")
            if price_col and price_col != amount_col:
                parts.append(f"AVG({price_col}) AS unit_price")
            if stock_col:
                parts.append(f"MIN({stock_col}) AS current_stock")
            if date_col:
                parts.append(f"MAX({date_col}) AS last_sold_date")
            return ", ".join(parts)

        # 1. Most expensive / highest price
        if any(kw in question_lower for kw in [
            "most expensive", "highest price", "costliest", "priciest", "max price", "maximum price",
            "sabse mehenga", "mehenga", "सबसे महंगा", "सबसे महंगी", "महंगा", "ज्यादा कीमत",
        ]):
            target_price = price_col or amount_col
            if target_price:
                if product_col:
                    extra = f", SUM({qty_col}) AS units_sold" if qty_col else ""
                    extra += f", SUM({amount_col}) AS total_sales" if amount_col and amount_col != target_price else ""
                    extra += f", MIN({stock_col}) AS current_stock" if stock_col else ""
                    return f"SELECT {product_col}, MAX({target_price}) AS unit_price{extra} FROM {table} GROUP BY {product_col} ORDER BY unit_price DESC LIMIT {limit}"
                return f"SELECT * FROM {table} ORDER BY {target_price} DESC LIMIT {limit}"

        # 2. Cheapest / lowest price
        if any(kw in question_lower for kw in [
            "cheapest", "lowest price", "least expensive", "min price", "minimum price",
            "sabse sasta", "sasta", "सबसे सस्ता", "सबसे सस्ती", "सस्ता", "कम कीमत",
        ]):
            target_price = price_col or amount_col
            if target_price:
                if product_col:
                    extra = f", SUM({qty_col}) AS units_sold" if qty_col else ""
                    extra += f", SUM({amount_col}) AS total_sales" if amount_col and amount_col != target_price else ""
                    return f"SELECT {product_col}, MIN({target_price}) AS unit_price{extra} FROM {table} GROUP BY {product_col} ORDER BY unit_price ASC LIMIT {limit}"
                return f"SELECT * FROM {table} ORDER BY {target_price} ASC LIMIT {limit}"

        # 3. Margin / profit (check before least-selling so "sabse kam munafa" hits margin)
        if any(kw in question_lower for kw in ["margin", "profit", "profitable", "munafa", "मुनाफा", "लाभ"]):
            if margin_col and product_col:
                asc = any(k in question_lower for k in ["low", "least", "worst", "kam", "sabse kam", "कम"])
                order_dir = "ASC" if asc else "DESC"
                extra = f", SUM({amount_col}) AS total_sales" if amount_col else ""
                return f"SELECT {product_col}, AVG({margin_col}) AS avg_margin{extra} FROM {table}{where_sql} GROUP BY {product_col} ORDER BY avg_margin {order_dir} LIMIT {limit}"

        # 3b. Least selling / worst selling / lowest quantity or revenue
        if any(kw in question_lower for kw in [
            "least selling", "lowest selling", "worst selling", "bottom selling",
            "least sold", "lowest sales", "slowest", "slow moving", "kam bik",
            "sabse kam", "सबसे कम", "कम बिक", "कम बिक्री",
        ]):
            metric_col = qty_col if ("qty" in question_lower or "quantity" in question_lower or "units" in question_lower) else (amount_col or qty_col)
            if product_col and metric_col:
                order_alias = "units_sold" if metric_col == qty_col and qty_col != amount_col else "total_sales"
                return f"SELECT {_product_metrics_select()} FROM {table}{where_sql} GROUP BY {product_col} ORDER BY {order_alias} ASC LIMIT {limit}"

        # 4. Low stock / out of stock / lowest stock / reorder alerts
        if any(kw in question_lower for kw in [
            "low stock", "lowest stock", "out of stock", "stock alert", "reorder", "running low",
            "kam stock", "stock kam", "stock khatam", "khatam ho gaya", "कम स्टॉक", "स्टॉक खत्म", "स्टॉक",
        ]):
            if stock_col and product_col:
                if any(k in question_lower for k in ("kitne", "how many", "count")) and any(k in question_lower for k in ("khatam", "out of stock", "zero", "empty")):
                    return f"SELECT COUNT(DISTINCT {product_col}) AS out_of_stock_count FROM {table} WHERE {stock_col} <= 0 LIMIT {limit}"
                if "lowest stock" in question_lower or "sabse kam stock" in question_lower:
                    return f"SELECT {product_col}, MIN({stock_col}) AS current_stock FROM {table} GROUP BY {product_col} ORDER BY current_stock ASC LIMIT {limit}"
                threshold_expr = f"ANY_VALUE({reorder_col})" if reorder_col else "10"
                extra = f", ANY_VALUE({reorder_col}) AS {reorder_col}" if reorder_col else ""
                extra += f", ANY_VALUE({category_col}) AS {category_col}" if category_col else ""
                return f"SELECT {product_col}, MIN({stock_col}) AS {stock_col}{extra} FROM {table} GROUP BY {product_col} HAVING MIN({stock_col}) <= {threshold_expr} ORDER BY {stock_col} ASC LIMIT {limit}"

        # 5. Low stock & reorder alerts (margin already handled above)

        # 5b. Overdue / pending payments / udhaar (must run BEFORE payment_mode breakdown)
        if any(kw in question_lower for kw in [
            "overdue", "pending payment", "due payment", "due amount", "due_days",
            "dues", "unpaid", "udhaar", "baki", "बकाया", "उधार",
        ]):
            if due_days_col or due_amt_col or pay_status_col:
                if customer_col and due_amt_col:
                    days_gt = re.search(r"(\d+)\s*(?:din|days?)\s*(?:se\s*)?(?:purana|old|older|overdue|above)?", question_lower)
                    amt_gt = re.search(r"(?:above|over|greater than|more than|se zyada|>)\s*(\d+)", question_lower)
                    # Aggregate customer dues when asking about customers / highest udhaar / above X / older than N days
                    if any(k in question_lower for k in ("customer", "kiska", "kis kis", "sabse zyada", "highest", "most", "list", "top")) or days_gt or amt_gt:
                        w_parts = []
                        if days_gt and due_days_col:
                            w_parts.append(f"TRY_CAST({due_days_col} AS DOUBLE) >= {int(days_gt.group(1))}")
                        elif pay_status_col:
                            w_parts.append(f"LOWER(CAST({pay_status_col} AS VARCHAR)) IN ('overdue', 'pending', 'unpaid')")
                        else:
                            w_parts.append(f"TRY_CAST({due_amt_col} AS DOUBLE) > 0")
                        w_sql = f" WHERE {' AND '.join(w_parts)}" if w_parts else ""
                        hav_sql = f" HAVING SUM(TRY_CAST({due_amt_col} AS DOUBLE)) > {int(amt_gt.group(1))}" if amt_gt else " HAVING SUM(TRY_CAST({due_amt_col} AS DOUBLE)) > 0"
                        hav_sql = hav_sql.replace("{due_amt_col}", due_amt_col)
                        max_days_sel = f", MAX(TRY_CAST({due_days_col} AS DOUBLE)) AS max_due_days" if due_days_col else ""
                        return f"SELECT {customer_col}, SUM(TRY_CAST({due_amt_col} AS DOUBLE)) AS total_due{max_days_sel} FROM {table}{w_sql} GROUP BY {customer_col}{hav_sql} ORDER BY total_due DESC LIMIT {limit}"
                sel_cols = [c for c in [customer_col, product_col, pay_status_col, due_days_col, due_amt_col, amount_col, date_col] if c]
                conds = []
                if date_where:
                    conds.append(date_where)
                if pay_status_col:
                    conds.append(f"LOWER(CAST({pay_status_col} AS VARCHAR)) IN ('overdue', 'pending', 'unpaid')")
                elif due_days_col:
                    conds.append(f"TRY_CAST({due_days_col} AS DOUBLE) > 0")
                elif due_amt_col:
                    conds.append(f"TRY_CAST({due_amt_col} AS DOUBLE) > 0")
                cond_sql = f" WHERE {' AND '.join(conds)}" if conds else ""
                order_col = due_days_col or due_amt_col or amount_col
                order_sql = f" ORDER BY {order_col} DESC" if order_col else ""
                return f"SELECT {', '.join(dict.fromkeys(sel_cols))} FROM {table}{cond_sql}{order_sql} LIMIT {limit}"
            raise SQLValidationError(
                f"Table '{table}' does not contain overdue payment columns (due_days, due_amount, payment_status). Load supermart_2yr_sales.csv to test overdue dues."
            )

        # 5c. Average bill / invoice value
        if any(kw in question_lower for kw in ["average bill", "avg bill", "average invoice", "avg invoice", "bill kitne"]):
            if invoice_col and amount_col:
                return f"SELECT AVG(bill_total) AS avg_bill_value FROM (SELECT {invoice_col}, SUM({amount_col}) AS bill_total FROM {table}{where_sql} GROUP BY {invoice_col}) t LIMIT {limit}"
            if amount_col:
                return f"SELECT AVG({amount_col}) AS avg_bill_value FROM {table}{where_sql} LIMIT {limit}"

        # 6. Payment mode breakdown (UPI / Cash / Card)
        if any(kw in question_lower for kw in ["payment", "upi", "cash", "card", "भुगतान"]) and payment_col and amount_col:
            extra = f", COUNT(*) AS transactions"
            return f"SELECT {payment_col}, SUM({amount_col}) AS total_sales{extra} FROM {table} GROUP BY {payment_col} ORDER BY total_sales DESC LIMIT {limit}"

        # 6b. GST / Tax summary & slabs (before category breakdown so "GST summary by category" hits GST)
        if any(kw in question_lower for kw in ["gst", "tax", "cgst", "sgst", "टैक्स", "जीएसटी"]):
            if "category" in question_lower and category_col and gst_col:
                return f"SELECT {category_col}, SUM({gst_col}) AS total_gst, SUM({amount_col or gst_col}) AS total_sales FROM {table}{where_sql} GROUP BY {category_col} ORDER BY total_gst DESC LIMIT {limit}"
            if "slab" in question_lower or "rate" in question_lower:
                if gst_rate_col and amount_col:
                    return f"SELECT {gst_rate_col}, SUM({amount_col}) AS taxable_sales, SUM({gst_col or amount_col}) AS total_gst FROM {table}{where_sql} GROUP BY {gst_rate_col} ORDER BY {gst_rate_col} ASC LIMIT {limit}"
            if gst_col and product_col:
                return f"SELECT {product_col}, SUM({gst_col}) AS total_gst, SUM({amount_col or gst_col}) AS total_sales FROM {table}{where_sql} GROUP BY {product_col} ORDER BY total_gst DESC LIMIT {limit}"
            if gst_col and amount_col:
                return f"SELECT {gst_col}, SUM({amount_col}) AS total_amount FROM {table}{where_sql} GROUP BY {gst_col} ORDER BY total_amount DESC LIMIT {limit}"

        # 7. Group by category
        if any(kw in question_lower for kw in ["category", "categories", "श्रेणी"]) and category_col and amount_col:
            asc = any(k in question_lower for k in ["least", "lowest", "worst", "kam", "कम"])
            order_dir = "ASC" if asc else "DESC"
            extra = f", SUM({qty_col}) AS units_sold" if qty_col else ""
            return f"SELECT {category_col}, SUM({amount_col}) AS total_sales{extra} FROM {table}{where_sql} GROUP BY {category_col} ORDER BY total_sales {order_dir} LIMIT {limit}"

        # 8. Group by store / location
        if re.search(r"\b(store|location|branch|city)\b|दुकान", question_lower) and store_col and amount_col:
            return f"SELECT {store_col}, SUM({amount_col}) AS total_sales FROM {table}{where_sql} GROUP BY {store_col} ORDER BY total_sales DESC LIMIT {limit}"

        # 9. Top selling / best selling / most popular
        if any(kw in question_lower for kw in [
            "top selling", "best selling", "top products", "top items", "highest selling", "most sold",
            "popular", "sabse zyada", "zyada bik", "zyada bika", "total sales by product", "सबसे ज्यादा", "ज्यादा बिक",
        ]) or (top_n_match and product_col):
            if product_col and (amount_col or qty_col):
                order_alias = "units_sold" if ("qty" in question_lower or "units" in question_lower) and qty_col else "total_sales"
                return f"SELECT {_product_metrics_select()} FROM {table}{where_sql} GROUP BY {product_col} ORDER BY {order_alias} DESC LIMIT {limit}"

        # 11. Daily / Monthly / Peak day trends (skip when asking for a specific month like "pichle mahine" / "is mahine")
        if any(kw in question_lower for kw in ["daily", "monthly", "by date", "day wise", "month wise", "har mahine", "trend", "peak day", "रोज"]):
            if date_col and amount_col:
                if "month" in question_lower or "mahine" in question_lower or "महीने" in question_lower:
                    return f"SELECT strftime(CAST({date_col} AS DATE), '%Y-%m') AS month, SUM({amount_col}) AS total_sales FROM {table}{where_sql} GROUP BY month ORDER BY month ASC LIMIT {limit}"
                return f"SELECT {date_col}, SUM({amount_col}) AS total_sales FROM {table}{where_sql} GROUP BY {date_col} ORDER BY {date_col} ASC LIMIT {limit}"

        # 11b. Product alias & fuzzy entity lookup (before generic date_where / total_sales)
        alias_path = Path(__file__).resolve().parent.parent / "config" / "product_aliases.json"
        if alias_path.exists() and product_col:
            try:
                aliases = json.loads(alias_path.read_text(encoding="utf-8"))
                for alias_kw, canonical in aliases.items():
                    if re.search(rf"\b{re.escape(alias_kw.lower())}\b", question_lower):
                        safe_like = canonical.lower().replace("'", "''")
                        cond = f"LOWER(CAST({product_col} AS VARCHAR)) LIKE '%{safe_like}%'"
                        if date_where:
                            cond = f"{date_where} AND {cond}"
                        if amount_col:
                            return f"SELECT {_product_metrics_select()} FROM {table} WHERE {cond} GROUP BY {product_col} ORDER BY total_sales DESC LIMIT {limit}"
                        return f"SELECT * FROM {table} WHERE {cond} LIMIT {limit}"
            except Exception:
                pass

        # 11c. Units sold vs generic Count / how many (check units BEFORE COUNT(*))
        if qty_col and any(kw in question_lower for kw in ["units sold", "units were sold", "how many units", "kitne unit", "kitni quantity", "total quantity"]):
            return f"SELECT SUM({qty_col}) AS units_sold FROM {table}{where_sql} LIMIT {limit}"

        if any(kw in question_lower for kw in ["count", "how many", "number of", "kitne", "कितने"]):
            return f"SELECT COUNT(*) AS total_count FROM {table}{where_sql} LIMIT {limit}"

        # 11d. Specific scalar Total sales / revenue (when user asks "kitni thi", "batao", "total revenue" without "by product")
        if amount_col and (
            any(kw in question_lower for kw in ["total sales", "sum of sales", "revenue", "total revenue", "kul bikri", "bikri", "कुल बिक्री", "बिक्री"])
            or ("sale" in question_lower and any(k in question_lower for k in ("kitni", "kitna", "total", "today", "aaj", "kal", "yesterday", "last month", "pichle mahine")))
        ) and not any(k in question_lower for k in ("by product", "products", "items")):
            return f"SELECT SUM({amount_col}) AS total_sales, AVG({amount_col}) AS avg_sale, COUNT(*) AS orders FROM {table}{where_sql} LIMIT {limit}"

        # 11e. Specific Month / Year filter (e.g. "actual sales for January 2027" or "sales in 2025")
        if date_where:
            if product_col and amount_col:
                return f"SELECT {_product_metrics_select()} FROM {table}{where_sql} GROUP BY {product_col} ORDER BY total_sales DESC LIMIT {limit}"
            return f"SELECT * FROM {table}{where_sql} LIMIT {limit}"

        # Fuzzy customer or product name match against table values
        if customer_col and any(k in question_lower for k in ("customer", "party", "udhaar", "bill", "ji", "sharma", "verma", "gupta", "patel", "singh")):
            try:
                cust_rows = self.ingestion.execute_query(f"SELECT DISTINCT CAST({customer_col} AS VARCHAR) AS c FROM {table} LIMIT 200")
                cust_names = [str(r["c"]) for r in cust_rows if r.get("c")]
                for cname in cust_names:
                    first_tok = cname.lower().split()[0]
                    if len(first_tok) >= 3 and re.search(rf"\b{re.escape(first_tok)}\b", question_lower):
                        safe_c = cname.lower().replace("'", "''")
                        cond = f"LOWER(CAST({customer_col} AS VARCHAR)) LIKE '%{safe_c}%'"
                        if date_where:
                            cond = f"{date_where} AND {cond}"
                        return f"SELECT * FROM {table} WHERE {cond} LIMIT {limit}"
            except Exception:
                pass

        # 14. Explicit missing-column guard for out-of-domain concepts
        missing_concepts = ("salary", "payroll", "attendance", "employee", "expiry", "expire", "warehouse", "supplier phone")
        for concept in missing_concepts:
            if concept in question_lower and not any(concept.split()[0] in c.lower() for c in columns):
                raise SQLValidationError(
                    f"Column related to '{concept}' not found in '{table}'. Available columns: {', '.join(columns)}"
                )

        # Default: show records
        return f"SELECT * FROM {table} LIMIT {limit}"

    def _validate_sql(self, sql: str, require_schema: bool = False) -> Tuple[bool, str]:
        """Validate SQL strictly using SQLGlot AST + optional loaded schema allowlist."""
        is_valid, err = self.check_sql(sql, require_schema=require_schema)
        if not is_valid:
            raise SQLValidationError(err)
        return True, ""

    def _get_loaded_schema_map(self) -> Dict[str, set]:
        schema_map: Dict[str, set] = {}
        try:
            for t in self.ingestion.list_tables():
                cols = {c["name"].lower() for c in self.ingestion.get_table_schema(t)}
                schema_map[t.lower()] = cols
        except Exception:
            pass
        return schema_map

    def check_sql(self, sql: str, require_schema: bool = False, allowed_schema: Optional[Dict[str, set]] = None) -> Tuple[bool, str]:
        """Hardened SQLGlot AST + Unicode + table/column allowlist validator returning (is_valid, error_message)."""
        if not sql or not sql.strip():
            return False, "Empty or invalid SQL"

        # Normalize Unicode homoglyphs/fullwidth forms & block invisible/confusable script tricks
        if re.search(r"[\u200b-\u200f\ufeff]", sql):
            return False, "Invisible Unicode characters rejected in SQL"
        norm_sql = unicodedata.normalize("NFKC", sql).strip()
        outside_quotes = re.sub(r"'[^']*'", "", norm_sql)
        if re.search(r"[\u0400-\u04ff\u0370-\u03ff]", outside_quotes):
            return False, "Mixed-script Unicode lookalike characters rejected in SQL"
        if "--" in outside_quotes or "/*" in outside_quotes or "*/" in outside_quotes:
            return False, "SQL comments are not allowed"

        try:
            parsed = sqlglot.parse(norm_sql, dialect="duckdb")
            if not parsed:
                return False, "Empty or invalid SQL"

            if len(parsed) > 1:
                return False, "Multiple SQL statements are not allowed"

            stmt = parsed[0]
            if stmt is None or not isinstance(stmt, self.ALLOWED_STATEMENT_TYPES):
                stmt_name = type(stmt).__name__ if stmt else "None"
                return False, f"Statement type {stmt_name} not allowed. Only SELECT queries permitted."

            cte_names = {cte.alias_or_name.lower() for cte in stmt.find_all(exp.CTE) if cte.alias_or_name}
            referenced_tables: List[str] = []

            for node in stmt.walk():
                node_type = type(node).__name__.upper()
                if node_type in self.FORBIDDEN_NODE_TYPES:
                    return False, f"Forbidden SQL operation detected: {node_type}"
                if isinstance(node, (exp.Attach, exp.Detach, exp.Command, exp.Copy, exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Pragma, exp.Set, exp.Transaction, exp.Commit, exp.Rollback)):
                    return False, f"Forbidden SQL operation detected: {type(node).__name__}"
                if isinstance(node, exp.Table):
                    if isinstance(node.this, (exp.Literal, exp.Func, exp.Anonymous)):
                        return False, "Quoted file paths and table functions are forbidden in FROM/JOIN"
                    tname = (node.name or "").strip()
                    t_lower = tname.lower()
                    if any(ch in t_lower for ch in ("/", "\\", ".csv", ".parquet", ".json", ".txt", ".ini", ".db", ".sqlite", "http:", "https:", "file:", "s3:")):
                        return False, f"File/URL source rejected: {tname}"
                    if t_lower and t_lower not in cte_names:
                        referenced_tables.append(t_lower)
                if isinstance(node, exp.Anonymous):
                    if node.name.upper() in self.FORBIDDEN_FUNCTIONS or node.name.upper().startswith(("READ_", "PRAGMA_", "DUCKDB_")):
                        return False, f"Forbidden function detected: {node.name}"
                if isinstance(node, exp.Func):
                    func_name = node.sql_name().upper() if hasattr(node, "sql_name") else ""
                    if func_name in self.FORBIDDEN_FUNCTIONS or func_name.startswith(("READ_", "PRAGMA_", "DUCKDB_")):
                        return False, f"Forbidden function detected: {func_name}"

            # Enforce schema allowlist when tables are loaded and check is enabled
            schema_map = allowed_schema if allowed_schema is not None else (self._get_loaded_schema_map() if require_schema else {})
            if require_schema and schema_map:
                if not referenced_tables:
                    return False, "SELECT query must reference a known table"
                valid_cols = set()
                for rt in referenced_tables:
                    if rt not in schema_map:
                        return False, f"Unknown table '{rt}' not in loaded schema allowlist"
                    valid_cols |= schema_map[rt]
                # Collect query output & subquery aliases so ORDER BY / HAVING aliases pass cleanly
                aliases = {a.alias.lower() for a in stmt.find_all(exp.Alias) if a.alias}
                aliases |= cte_names
                for t_alias in stmt.find_all(exp.TableAlias):
                    if t_alias.name:
                        aliases.add(t_alias.name.lower())
                for col in stmt.find_all(exp.Column):
                    cname = (col.name or "").lower()
                    if not cname or cname == "*" or cname in aliases or cname in valid_cols:
                        continue
                    return False, f"Unknown column '{col.name}' not in loaded table schema"

            return True, ""
        except sqlglot.errors.ParseError as e:
            return False, f"SQL parse error: {e}"
        except Exception as e:
            return False, f"Validation error: {e}"

    def _enforce_limit(self, sql: str, max_rows: Optional[int] = None) -> str:
        """Ensure SQL has a bounded LIMIT clause via SQLGlot AST inspection."""
        limit_val = max_rows or self.max_rows
        cleaned = sql.strip().rstrip(";")
        try:
            stmt = sqlglot.parse_one(cleaned, dialect="duckdb")
            if isinstance(stmt, exp.Select):
                existing_limit = stmt.args.get("limit")
                if existing_limit is None:
                    stmt = stmt.limit(limit_val)
                    return stmt.sql(dialect="duckdb")
                # Clamp overly large limits
                expr = existing_limit.expression
                if isinstance(expr, exp.Literal) and expr.is_int:
                    if int(expr.this) > limit_val:
                        stmt = stmt.limit(limit_val)
                        return stmt.sql(dialect="duckdb")
                return cleaned
        except Exception:
            pass
        return f"{cleaned} LIMIT {limit_val}"

    def _execute_with_retry(
        self,
        sql: str,
        active_tables: Optional[List[str]] = None,
        max_retries: int = 2,
    ) -> Tuple[str, List[Dict[str, Any]], List[str], int, int]:
        """
        Execute validated SQL with up to max_retries self-correction attempts.
        Returns (final_sql, rows, columns, retries_used, execution_ms).
        """
        retries = 0
        last_error: Optional[Exception] = None
        current_sql = sql

        while retries <= max_retries:
            try:
                self._validate_sql(current_sql, require_schema=True)
                start = time.perf_counter()
                result = self.ingestion.execute_restricted_query(current_sql)
                execution_ms = max(1, int((time.perf_counter() - start) * 1000))
                columns = list(result[0].keys()) if result else []
                return current_sql, result, columns, retries, execution_ms
            except SQLValidationError:
                raise
            except Exception as e:
                last_error = e
                logger.warning(f"SQL execution failed (attempt {retries + 1}): {e}")
                if retries < max_retries:
                    current_sql = self._self_correct_sql(current_sql, str(e), active_tables or [])
                    retries += 1
                else:
                    break

        raise SQLErrorCorrection(f"SQL execution failed after {max_retries} retries: {last_error}")

    def _self_correct_sql(self, failed_sql: str, error: str, active_tables: List[str]) -> str:
        """Attempt LLM self-correction first, then deterministic schema column repair."""
        schema_ctx = self._build_schema_context(active_tables) if active_tables else ""
        prompt = f"""The following DuckDB SQL failed with an error. Fix it and return ONLY the corrected SQL.

Schema:
{schema_ctx}

Failed SQL:
{failed_sql}

Error:
{error}

Rules:
1. ONLY output a single SELECT statement
2. Use LIMIT {self.max_rows}
3. Fix the error based on DuckDB syntax
4. No explanations, no markdown

Corrected SQL:"""

        try:
            corrected = self._call_llm(prompt).strip()
            corrected = re.sub(r"^```sql\s*", "", corrected, flags=re.IGNORECASE)
            corrected = re.sub(r"\s*```$", "", corrected)
            ok, _ = self.check_sql(corrected)
            if ok:
                return self._enforce_limit(corrected)
        except Exception:
            pass

        # Deterministic offline repair for common DuckDB date/strftime errors
        repaired = failed_sql
        if "strftime" in repaired and "CAST(" not in repaired.upper():
            repaired = re.sub(r"strftime\(\s*([a-zA-Z0-9_]+)\s*,", r"strftime(CAST(\1 AS DATE),", repaired)
        return self._enforce_limit(repaired)

    def _describe_sql_intent(self, sql: str) -> str:
        """Produce a short human-readable summary of what the generated SQL is answering."""
        s = sql.strip()
        s_l = s.lower()
        if re.match(r"^select \* from [^\s]+ limit \d+$", s_l):
            return "General table preview (no specific metric matched — showing all columns)"
        ym_match = re.search(r"=\s*'(\d{4}-\d{2})'", s)
        if ym_match:
            date_suffix = f" for {ym_match.group(1)}"
        elif "interval 1 month" in s_l:
            date_suffix = " for last month"
        elif "max(cast(" in s_l and "'%y-%m'" in s_l:
            date_suffix = " for this month"
        elif "max(cast(" in s_l:
            date_suffix = " for latest day"
        else:
            date_suffix = ""
        if "payment_status" in s_l or "due_days" in s_l or "due_amount" in s_l:
            return f"Overdue & pending customer payments{date_suffix}"
        if "where" in s_l and ("stock" in s_l and "<=" in s_l):
            return "Low stock & reorder alerts"
        if "gst" in s_l and "sum(" in s_l:
            return f"GST & tax summary{date_suffix}"
        if "avg_margin" in s_l:
            return f"Product margin analysis{date_suffix}"
        if "group by month" in s_l:
            return f"Monthly sales trend{date_suffix}"
        if "group by" in s_l and "order by" in s_l:
            direction = "Lowest / least" if " asc " in s_l else "Top selling"
            return f"{direction} products & sales{date_suffix}"
        if "sum(" in s_l and "total_sales" in s_l:
            return f"Total sales & revenue summary{date_suffix}"
        if "count(*)" in s_l:
            return f"Total record count{date_suffix}"
        if date_suffix:
            return f"Filtered records{date_suffix}"
        return "Custom SQL query"

    def _extract_data_period(self, rows: List[Dict[str, Any]], sql: str) -> Optional[str]:
        """Extract a human-readable date range / period label from query rows or SQL filter."""
        if rows:
            for col in ("last_sold_date", "date", "bill_date", "order_date", "created_at", "month"):
                vals = sorted(str(r[col])[:10] for r in rows if r.get(col) not in (None, ""))
                if vals:
                    if vals[0] == vals[-1]:
                        return vals[0]
                    return f"{vals[0]} to {vals[-1]}"
        ym_match = re.search(r"=\s*'(\d{4}-\d{2})'", sql)
        if ym_match:
            return ym_match.group(1)
        if "interval 1 month" in sql.lower():
            return "Last Month"
        return None

    def explain_sql(self, sql: str) -> Dict[str, Any]:
        """
        Deterministically explain a verified DuckDB SELECT query in Hinglish & English
        using SQLGlot AST inspection (zero LLM invention).
        """
        parsed = sqlglot.parse_one(sql, read="duckdb")
        tables = [t.name for t in parsed.find_all(exp.Table) if t.name]
        tables_str = ", ".join(dict.fromkeys(tables)) or "table"

        steps: List[Dict[str, str]] = []
        line_explanations: List[Dict[str, str]] = []

        # 1. Source table
        steps.append({
            "step": "Source Table",
            "hinglish": f"'{tables_str}' table se data liya gaya.",
            "english": f"Read data from table '{tables_str}'.",
        })
        line_explanations.append({
            "clause": "FROM",
            "sql_fragment": f"FROM {tables_str}",
            "hinglish": f"Data source: '{tables_str}'.",
            "english": f"Reads rows from '{tables_str}'.",
        })

        # 2. Filter (WHERE)
        where_node = parsed.args.get("where")
        if where_node is not None:
            w_sql = where_node.this.sql(dialect="duckdb")
            steps.append({
                "step": "Filter",
                "hinglish": f"Sirf woh records rakhe gaye jahan {w_sql} match hota hai.",
                "english": f"Filtered rows where {w_sql}.",
            })
            line_explanations.append({
                "clause": "WHERE",
                "sql_fragment": f"WHERE {w_sql}",
                "hinglish": f"Condition lagayi: {w_sql}.",
                "english": f"Keeps only rows matching {w_sql}.",
            })

        # 3. Group (GROUP BY)
        group_node = parsed.args.get("group")
        if group_node is not None:
            g_cols = ", ".join(g.sql(dialect="duckdb") for g in group_node.expressions)
            steps.append({
                "step": "Group",
                "hinglish": f"Records ko '{g_cols}' ke hisaab se group kiya gaya.",
                "english": f"Grouped records by {g_cols}.",
            })
            line_explanations.append({
                "clause": "GROUP BY",
                "sql_fragment": f"GROUP BY {g_cols}",
                "hinglish": f"Har unique '{g_cols}' ka alag group banaya.",
                "english": f"Aggregates rows per {g_cols}.",
            })

        # 4. Select / Calculations
        sel_exprs = [e.sql(dialect="duckdb") for e in parsed.expressions] if hasattr(parsed, "expressions") else []
        agg_names = []
        for expr in (parsed.expressions if hasattr(parsed, "expressions") else []):
            for fn in expr.find_all((exp.Sum, exp.Avg, exp.Count, exp.Min, exp.Max)):
                agg_names.append(fn.key.upper())
        sel_preview = ", ".join(sel_exprs[:6])
        if agg_names:
            uniq_aggs = ", ".join(dict.fromkeys(agg_names))
            steps.append({
                "step": "Calculate",
                "hinglish": f"Har group par {uniq_aggs} calculate kiya gaya ({sel_preview}).",
                "english": f"Computed {uniq_aggs} ({sel_preview}).",
            })
        else:
            steps.append({
                "step": "Columns",
                "hinglish": f"Columns dikhaye gaye: {sel_preview}.",
                "english": f"Selected columns: {sel_preview}.",
            })
        line_explanations.append({
            "clause": "SELECT",
            "sql_fragment": f"SELECT {sel_preview}",
            "hinglish": f"Output columns: {sel_preview}.",
            "english": f"Outputs {sel_preview}.",
        })

        # 5. Sort (ORDER BY)
        order_node = parsed.args.get("order")
        if order_node is not None:
            o_sql = ", ".join(o.sql(dialect="duckdb") for o in order_node.expressions)
            desc = "DESC" in o_sql.upper()
            steps.append({
                "step": "Sort",
                "hinglish": f"Results ko '{o_sql}' ke hisaab se {'bade se chhote' if desc else 'chhote se bade'} order mein lagaya.",
                "english": f"Sorted results by {o_sql} ({'highest first' if desc else 'lowest first'}).",
            })
            line_explanations.append({
                "clause": "ORDER BY",
                "sql_fragment": f"ORDER BY {o_sql}",
                "hinglish": f"{'Zyada se kam' if desc else 'Kam se zyada'} order mein sort kiya ({o_sql}).",
                "english": f"Orders rows by {o_sql}.",
            })

        # 6. Limit (LIMIT)
        limit_node = parsed.args.get("limit")
        if limit_node is not None:
            lim_val = limit_node.expression.sql(dialect="duckdb") if limit_node.expression else "500"
            steps.append({
                "step": "Limit",
                "hinglish": f"Zyada se zyada {lim_val} rows dikhayi gayi.",
                "english": f"Capped output to {lim_val} rows.",
            })
            line_explanations.append({
                "clause": "LIMIT",
                "sql_fragment": f"LIMIT {lim_val}",
                "hinglish": f"Max {lim_val} records limit.",
                "english": f"Returns at most {lim_val} rows.",
            })

        summary_hinglish = " -> ".join(s["hinglish"] for s in steps)
        summary_english = " ".join(s["english"] for s in steps)
        return {
            "tables": list(dict.fromkeys(tables)),
            "steps": steps,
            "line_explanations": line_explanations,
            "summary_hinglish": summary_hinglish,
            "summary_english": summary_english,
        }

    def generate_sql(
        self,
        question: str,
        active_tables: List[str],
        max_rows: Optional[int] = None,
    ) -> NLToSQLResult:
        """
        Generate SQL from natural language, validate with SQLGlot, execute, and return results.
        Includes deterministic offline fallback and up to 2 self-correction retries.
        """
        effective_max_rows = max_rows or self.max_rows

        # Block destructive user intent immediately
        q_lower = question.lower().strip()
        if re.search(r"\b(drop|delete|truncate|update|insert|alter)\b", q_lower) and re.search(
            r"\b(all|rows|table|records|from|sales|inventory|data)\b", q_lower
        ):
            raise SQLValidationError("Destructive operations are blocked by read-only SQL policy.")

        # Step 1: Rule-based Hinglish/English parser first (instant, zero-LLM)
        sql = self._local_fallback_parser(question, active_tables, effective_max_rows)
        is_generic_preview = bool(re.match(r"^SELECT \* FROM [^\s]+ LIMIT \d+$", sql.strip(), re.I))
        used_llm = False

        # Step 2: Optional local Ollama hybrid fallback only if rule parser fell back to generic preview
        if is_generic_preview and not any(w in q_lower for w in ("show all", "show records", "preview", "sample")):
            try:
                prompt = self._build_prompt(question, active_tables, effective_max_rows)
                raw_sql = self._call_llm(prompt).strip()
                raw_sql = re.sub(r"^```sql\s*", "", raw_sql, flags=re.IGNORECASE)
                raw_sql = re.sub(r"\s*```$", "", raw_sql)
                candidate_sql = self._enforce_limit(raw_sql, effective_max_rows)
                ok, err = self.check_sql(candidate_sql)
                if ok:
                    parsed_tables = [t.name.lower() for t in sqlglot.parse_one(candidate_sql, read="duckdb").find_all(exp.Table) if t.name]
                    allowed_tables = {t.lower() for t in active_tables}
                    if not allowed_tables or all(pt in allowed_tables for pt in parsed_tables):
                        sql = candidate_sql
                        used_llm = True
                    else:
                        logger.warning(f"LLM referenced unknown table(s) {parsed_tables}; keeping rule fallback")
                else:
                    logger.warning(f"LLM SQL failed validation ({err}); keeping rule fallback")
            except Exception as e:
                logger.info(f"Ollama hybrid skipped ({e}); keeping deterministic rule result")

        self._validate_sql(sql)

        final_sql, rows, columns, retries, execution_ms = self._execute_with_retry(sql, active_tables)
        _ = used_llm

        return NLToSQLResult(
            sql=final_sql,
            rows=rows,
            columns=columns,
            execution_ms=execution_ms,
            retries=retries,
            interpreted_as=self._describe_sql_intent(final_sql),
            data_period=self._extract_data_period(rows, final_sql),
        )


def create_nl_to_sql_skill(
    ingestion_skill: DataIngestionSkill,
    max_rows: int = 500,
    ollama_model: str = "qwen2.5:7b-instruct",
    ollama_host: str = "http://localhost:11434",
    privacy_router: Optional[PrivacyRouterSkill] = None,
) -> NLToSQLSkill:
    """Factory function to create NLToSQLSkill instance."""
    return NLToSQLSkill(ingestion_skill, max_rows, ollama_model, ollama_host, privacy_router)
