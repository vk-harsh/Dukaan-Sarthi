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
from typing import Any, Callable, Dict, Optional, Set, Tuple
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
    "total_profit",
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
    Who is using the app: owner or staff. The owner's PIN and a written-down recovery code are kept only as salted
    scrypt hashes. Five wrong tries start a growing wait. `on_change(state, event)` saves the state, so the PIN and the
    staff role survive a restart.
    """

    def __init__(
        self,
        initial_pin: Optional[str] = None,
        saved: Optional[Dict[str, Any]] = None,
        on_change: Optional[Callable[[Dict[str, Any], str], None]] = None,
    ):
        saved = saved or {}
        self._pin: Optional[Dict[str, str]] = saved.get("pin")
        self._recovery: Optional[Dict[str, str]] = saved.get("recovery")
        if self._pin is None and initial_pin:
            self._pin = self._seal(initial_pin)
        self._on_change = on_change
        self.sessions: Dict[str, Dict[str, Any]] = {}
        self.default_role: str = "staff" if saved.get("role") == "staff" and self._pin else "owner"
        self.failed_attempts: int = 0
        self.lockout_until: float = 0.0

    @property
    def pin_is_set(self) -> bool:
        return self._pin is not None

    @staticmethod
    def _hash(secret: str, salt: str) -> str:
        return hashlib.scrypt(secret.encode("utf-8"), salt=bytes.fromhex(salt), n=16384, r=8, p=1, dklen=32).hex()

    def _seal(self, secret: str) -> Dict[str, str]:
        salt = secrets.token_hex(16)
        return {"salt": salt, "hash": self._hash(secret, salt)}

    def save(self, event: str) -> None:
        if self._on_change:
            self._on_change({"pin": self._pin, "recovery": self._recovery, "role": self.default_role}, event)

    def _check(self, sealed: Optional[Dict[str, str]], candidate: str, wrong: str) -> None:
        now = time.monotonic()
        if now < self.lockout_until:
            wait_s = int(max(1, self.lockout_until - now))
            raise PermissionError(f"PIN temporarily locked after repeated failures. Retry in {wait_s}s.")
        if sealed and hmac.compare_digest(self._hash(str(candidate or ""), sealed["salt"]), sealed["hash"]):
            self.failed_attempts = 0
            self.lockout_until = 0.0
            return
        self.failed_attempts += 1
        if self.failed_attempts >= 5:
            self.lockout_until = now + min(300, 15 * (2 ** (self.failed_attempts - 5)))
        raise PermissionError(wrong)

    def check_pin(self, pin: str) -> None:
        """Ask for the PIN again before something that cannot be undone. Wrong tries count towards the same lock."""
        self._check(self._pin, pin, "Invalid owner PIN")

    def _set_pin(self, new_pin: str, event: str) -> str:
        """Returns the new recovery code. It is shown once and cannot be read back."""
        code = f"{secrets.randbelow(10**8):08d}"
        self._pin, self._recovery = self._seal(new_pin), self._seal(code)
        self.save(event)
        return f"{code[:4]}-{code[4:]}"

    @staticmethod
    def _valid_new_pin(pin: str) -> str:
        if not re.fullmatch(r"[0-9]{4,6}", pin or ""):
            raise ValueError("PIN must be 4 to 6 digits.")
        if len(set(pin)) == 1 or pin in "0123456789":
            raise ValueError("This PIN is too easy to guess.")
        return pin

    def set_pin(self, new_pin: str, current_pin: str = "") -> str:
        new_pin = self._valid_new_pin(new_pin)
        if self._pin:
            self._check(self._pin, current_pin, "Invalid owner PIN")
        return self._set_pin(new_pin, "OWNER_PIN_SET")

    def reset_pin(self, recovery_code: str, new_pin: str, session_id: Optional[str] = None) -> Tuple[str, str]:
        """For a forgotten PIN. Returns (session id, new recovery code); the session is the owner's."""
        new_pin = self._valid_new_pin(new_pin)
        self._check(self._recovery, re.sub(r"[^0-9]", "", recovery_code or ""), "Invalid recovery code")
        sid = self._start("owner", session_id)
        return sid, self._set_pin(new_pin, "OWNER_PIN_RESET")

    def _start(self, role: str, session_id: Optional[str]) -> str:
        sid = session_id or secrets.token_urlsafe(24)
        self.sessions[sid] = {"role": role, "updated_at": time.time()}
        self.default_role = role
        return sid

    def switch_role(self, target_role: str, pin: str = "", session_id: Optional[str] = None) -> Tuple[str, str]:
        role = target_role.lower().strip()
        if role not in ("owner", "staff"):
            raise ValueError("Role must be 'owner' or 'staff'")
        if role == "staff" and not self._pin:
            raise ValueError("Set an owner PIN first, or staff could switch back to owner.")
        if role == "owner" and self._pin:
            self._check(self._pin, pin, "Invalid owner PIN")
        sid = self._start(role, session_id)
        self.save("ROLE_SWITCH")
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
