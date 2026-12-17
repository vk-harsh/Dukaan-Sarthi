"""
Phase 13 E4: Offline Signed Licensing (Ed25519).
- Embeds public key ONLY in app code (private key is NEVER stored in the repository).
- Invalid, tampered, expired, or clock-rolled-back licences NEVER delete or lock shop data;
  they cleanly fall back to Lite tier so billing, khata, daybook, and exports keep working.
- Security note: offline client-side licence verification is a business convenience,
  not an unbreakable DRM barrier.
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from capabilities.ed25519_pure import L as _ED25519_L, verify as ed25519_pure_verify

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey as _CryptoEd25519Pub
except ImportError:
    _CryptoEd25519Pub = None


def verify_ed25519_signature(pk_bytes: bytes, msg_bytes: bytes, sig_bytes: bytes) -> bool:
    """
    Verify Ed25519 signature using vetted `cryptography` (OpenSSL/Rust) when available,
    enforcing canonical scalar S < L and falling back to tested `ed25519_pure` if needed.
    """
    if len(pk_bytes) != 32 or len(sig_bytes) != 64:
        return False
    if int.from_bytes(sig_bytes[32:], "little") >= _ED25519_L:
        return False
    if _CryptoEd25519Pub is not None:
        try:
            _CryptoEd25519Pub.from_public_bytes(pk_bytes).verify(sig_bytes, msg_bytes)
            return True
        except Exception:
            return False
    return ed25519_pure_verify(pk_bytes, msg_bytes, sig_bytes)

# Public verification key (hex) for vendor-issued offline licences; private key lives outside git.
EMBEDDED_VENDOR_PUBLIC_KEY_HEX = "ada422067a99dff6aa71aa2c2486a2c795096ef336f504a6aaa5449bf04f8bd5"


@dataclass
class LicenseStatus:
    valid: bool
    plan: str  # "lite" | "plus" | "pro"
    reason: str
    customer_id: Optional[str] = None
    feature_overrides: Dict[str, bool] = None
    expires_at: Optional[str] = None
    machine_bound: bool = False
    is_trial: bool = False

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["feature_overrides"] = d["feature_overrides"] or {}
        return d


def _canonical_payload_bytes(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_offline_license(
    license_doc: Optional[Dict[str, Any]],
    machine_code: str = "",
    public_key_hex: Optional[str] = None,
    now_epoch: Optional[float] = None,
    last_seen_epoch: Optional[float] = None,
    trial_started_epoch: Optional[float] = None,
    trial_days: int = 14,
) -> LicenseStatus:
    """Verify an offline Ed25519 signed licence dict, falling back cleanly to 'lite'."""
    now = float(now_epoch if now_epoch is not None else time.time())

    # Clock rollback check prevents extending expired licences by setting system date backwards
    if last_seen_epoch is not None and (now + 300.0) < last_seen_epoch:
        return LicenseStatus(
            valid=False,
            plan="lite",
            reason="System clock rolled back; paid licence paused cleanly onto Lite plan.",
        )

    if not license_doc:
        # Optional configurable offline trial before reverting cleanly to Lite
        if trial_started_epoch is not None and trial_days > 0:
            elapsed_days = (now - trial_started_epoch) / 86400.0
            if 0 <= elapsed_days <= trial_days:
                return LicenseStatus(
                    valid=True,
                    plan="plus",
                    reason=f"Offline trial active ({max(0, int(trial_days - elapsed_days))} days left).",
                    is_trial=True,
                )
        return LicenseStatus(
            valid=True,
            plan="lite",
            reason="No paid licence installed; running free Lite edition.",
        )

    if not isinstance(license_doc, dict) or "payload" not in license_doc or "signature" not in license_doc:
        return LicenseStatus(valid=False, plan="lite", reason="Malformed licence file; using Lite features.")

    payload = license_doc["payload"]
    sig_b64 = str(license_doc["signature"])
    try:
        pk_bytes = bytes.fromhex((public_key_hex or EMBEDDED_VENDOR_PUBLIC_KEY_HEX).strip())
        sig_bytes = base64.b64decode(sig_b64.encode("ascii"))
        msg_bytes = _canonical_payload_bytes(payload)
        if not verify_ed25519_signature(pk_bytes, msg_bytes, sig_bytes):
            return LicenseStatus(valid=False, plan="lite", reason="Licence signature invalid or file tampered; fallen back to Lite.")
    except Exception:
        return LicenseStatus(valid=False, plan="lite", reason="Corrupted licence signature encoding; using Lite.")

    # Optional machine binding check
    bound_mc = payload.get("machine_code")
    if bound_mc and machine_code and str(bound_mc).strip().upper() != machine_code.strip().upper():
        return LicenseStatus(
            valid=False,
            plan="lite",
            reason="Licence is bound to another PC machine code; fallen back to Lite.",
            machine_bound=True,
        )

    # Optional expiry check
    exp_str = payload.get("expires_at")
    if exp_str:
        try:
            exp_dt = datetime.fromisoformat(str(exp_str).replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if now > exp_dt.timestamp():
                return LicenseStatus(
                    valid=False,
                    plan="lite",
                    reason=f"Licence expired on {exp_str}; fallen back to Lite (all shop data & exports remain accessible).",
                    customer_id=payload.get("customer_id"),
                    expires_at=str(exp_str),
                )
        except Exception:
            return LicenseStatus(valid=False, plan="lite", reason="Invalid expiry timestamp; fallen back to Lite.")

    plan_name = str(payload.get("plan", "lite")).lower().strip()
    if plan_name not in ("lite", "plus", "pro"):
        plan_name = "lite"
    overrides = payload.get("feature_overrides") or {}
    if not isinstance(overrides, dict):
        overrides = {}

    return LicenseStatus(
        valid=True,
        plan=plan_name,
        reason="Offline licence verified.",
        customer_id=payload.get("customer_id"),
        feature_overrides={str(k): bool(v) for k, v in overrides.items()},
        expires_at=exp_str,
        machine_bound=bool(bound_mc),
    )
