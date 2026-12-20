"""
Security Primitives for Dukaan Sarthi + Assistant (Phase 10 B3, B4, B7, B8).
Provides:
- Per-launch bearer token & Host/Origin validation (B3)
- Server-side session RBAC + salted scrypt PIN hashing + 5-failure lockout + staff redaction (B4)
- Rotating PII-redacting log filter (B7)
- Strict HTML escaping for reports and printed bills (B8)
"""

from __future__ import annotations

import hashlib
import hmac
import html
import logging
import os
import re
import secrets
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict, Optional, Set, Tuple
from urllib.parse import urlparse

SENSITIVE_COST_PROFIT_KEYS: Set[str] = {
    "cost",
    "cost_price",
    "cost_amount",
    "unit_cost",
    "landing_cost",
    "purchase_price",
    "profit",
    "profit_amount",
    "net_profit",
    "projected_profit_per_unit",
    "projected_margin_pct",
    "margin",
    "margin_pct",
    "avg_margin",
}


def get_or_create_launch_token() -> str:
    tok = os.getenv("DUKAAN_LAUNCH_TOKEN", "").strip()
    if tok:
        return tok
    generated = secrets.token_urlsafe(32)
    os.environ["DUKAAN_LAUNCH_TOKEN"] = generated
    return generated


def is_allowed_host(host_header: Optional[str]) -> bool:
    if not host_header:
        return True
    hostname = host_header.split(":")[0].strip().lower()
    return hostname in {"127.0.0.1", "localhost", "testserver", "::1"}


def is_allowed_origin(origin_header: Optional[str]) -> bool:
    if not origin_header:
        return True
    origin = origin_header.strip()
    if origin in {"null", "file://", "app://"} or origin.startswith(("file://", "app://")):
        return True
    parsed = urlparse(origin)
    return parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() in {"127.0.0.1", "localhost", "testserver"}


class SessionAuthManager:
    """
    Server-side RBAC session manager with salted scrypt PIN hashing,
    constant-time verification, and 5-failure lockout/backoff (Phase 10 B4).
    """

    def __init__(self, initial_pin: Optional[str] = None):
        raw_pin = initial_pin or os.getenv("DUKAAN_OWNER_PIN", "1234")
        self._pin_salt: bytes = secrets.token_bytes(16)
        self._pin_hash: bytes = self._hash_pin(raw_pin, self._pin_salt)
        self.sessions: Dict[str, Dict[str, Any]] = {}
        self.default_role: str = "owner"
        self.failed_attempts: int = 0
        self.lockout_until: float = 0.0

    @staticmethod
    def _hash_pin(pin: str, salt: bytes) -> bytes:
        return hashlib.scrypt(pin.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)

    def verify_pin(self, candidate_pin: str) -> Tuple[bool, Optional[str]]:
        now = time.monotonic()
        if now < self.lockout_until:
            wait_s = int(max(1, self.lockout_until - now))
            return False, f"PIN temporarily locked after repeated failures. Retry in {wait_s}s."
        cand_hash = self._hash_pin(str(candidate_pin or ""), self._pin_salt)
        if hmac.compare_digest(cand_hash, self._pin_hash):
            self.failed_attempts = 0
            self.lockout_until = 0.0
            return True, None
        self.failed_attempts += 1
        if self.failed_attempts >= 5:
            backoff_s = min(300, 15 * (2 ** (self.failed_attempts - 5)))
            self.lockout_until = now + backoff_s
        return False, "Invalid owner PIN"

    def rotate_pin(self, new_pin: str) -> None:
        self._pin_salt = secrets.token_bytes(16)
        self._pin_hash = self._hash_pin(new_pin, self._pin_salt)
        self.failed_attempts = 0
        self.lockout_until = 0.0

    def switch_role(self, target_role: str, pin: str = "", session_id: Optional[str] = None) -> Tuple[str, str]:
        role = target_role.lower().strip()
        if role not in ("owner", "staff"):
            raise ValueError("Role must be 'owner' or 'staff'")
        if role == "owner":
            ok, err = self.verify_pin(pin)
            if not ok:
                raise PermissionError(err or "Invalid owner PIN")
        sid = session_id or secrets.token_urlsafe(24)
        self.sessions[sid] = {"role": role, "updated_at": time.time()}
        self.default_role = role
        return sid, role

    def get_role(self, session_id: Optional[str] = None) -> str:
        if session_id and session_id in self.sessions:
            return self.sessions[session_id]["role"]
        return self.default_role


def contains_cost_or_profit_column(sql: str) -> bool:
    sql_l = sql.lower()
    return any(re.search(rf"\b{re.escape(col)}\b", sql_l) for col in SENSITIVE_COST_PROFIT_KEYS)


def redact_sensitive_fields(data: Any, role: str) -> Any:
    """Recursively strip cost/profit/margin values when active session role is 'staff'."""
    if role != "staff":
        return data
    if isinstance(data, dict):
        out: Dict[str, Any] = {}
        for k, v in data.items():
            if str(k).lower() in SENSITIVE_COST_PROFIT_KEYS:
                out[k] = None
            elif k == "columns" and isinstance(v, list):
                out[k] = [c for c in v if str(c).lower() not in SENSITIVE_COST_PROFIT_KEYS]
            else:
                out[k] = redact_sensitive_fields(v, role)
        return out
    if isinstance(data, list):
        return [redact_sensitive_fields(item, role) for item in data]
    return data


class PIIRedactingFilter(logging.Filter):
    """Mask mobile numbers, currency amounts, and explicit customer/PIN tokens in logs (B7)."""

    _PHONE_RE = re.compile(r"\b(\+91[-\s]?)?[6-9]\d{9}\b")
    _AMT_RE = re.compile(r"₹\s?\d[\d,]*(?:\.\d+)?")
    _PIN_RE = re.compile(r"(?i)(pin|password|secret)\s*[:=]\s*['\"]?[^\s,'\"&]+['\"]?")

    def filter(self, record: logging.LogRecord) -> bool:
        if os.getenv("DUKAAN_DEBUG_PII") == "1":
            return True
        try:
            msg = record.getMessage()
            msg = self._PHONE_RE.sub("[PHONE_REDACTED]", msg)
            msg = self._AMT_RE.sub("₹[AMT_REDACTED]", msg)
            msg = self._PIN_RE.sub(r"\1=[REDACTED]", msg)
            record.msg = msg
            record.args = ()
        except Exception:
            pass
        return True


def configure_secure_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "dukaan_sarthi.log"
    root = logging.getLogger()
    pii_filter = PIIRedactingFilter()
    for h in root.handlers:
        h.addFilter(pii_filter)
    existing_rot = any(isinstance(h, RotatingFileHandler) for h in root.handlers)
    if not existing_rot:
        handler = RotatingFileHandler(str(log_file), maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        handler.addFilter(pii_filter)
        root.addHandler(handler)


def escape_html_text(value: Any) -> str:
    """Strictly HTML-escape untrusted user data (shop/assistant/customer/product/notes)."""
    return html.escape(str(value or ""), quote=True)


def render_bill_html(
    shop_name: str,
    assistant_name: str,
    customer_name: str,
    items: list,
    notes: str = "",
    invoice_no: str = "",
    total_rupees: float = 0.0,
) -> str:
    """Render an XSS-safe printable bill HTML fragment where every string is escaped as data."""
    rows_html = []
    for it in items:
        pname = escape_html_text(it.get("product_name", ""))
        qty = escape_html_text(it.get("quantity", 1))
        amt = escape_html_text(f"{float(it.get('total', 0.0)):,.2f}")
        rows_html.append(f"<tr><td>{pname}</td><td>{qty}</td><td>&#8377;{amt}</td></tr>")
    return (
        "<!DOCTYPE html><html><head><meta charset='UTF-8'></head><body>"
        f"<header><h2>{escape_html_text(shop_name)}</h2>"
        f"<small>Assistant: {escape_html_text(assistant_name)}</small></header>"
        f"<p><strong>Invoice:</strong> {escape_html_text(invoice_no)} | "
        f"<strong>Customer:</strong> {escape_html_text(customer_name)}</p>"
        "<table><thead><tr><th>Item</th><th>Qty</th><th>Amount</th></tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody></table>"
        f"<p><strong>Total:</strong> &#8377;{escape_html_text(f'{total_rupees:,.2f}')}</p>"
        f"<p class='notes'>{escape_html_text(notes)}</p>"
        "</body></html>"
    )
