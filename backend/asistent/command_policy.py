"""
Night 5A Centralized Assistant Policy & Offline Privacy Enforcement.
Single source of truth for:
  - effective_ai_provider(): guarantees zero outbound cloud calls when local_mode or submission_mode is ON
  - risk/confirmation evaluation across input sources (typed, microphone, wake_word, shortcut)
  - RBAC enforcement derived strictly from authenticated role (never from AI/client payloads)
  - scrubbing API keys, PINs, tokens, and raw tracebacks from error strings
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional

from asistent.contracts import CommandClass, RiskCategory

OWNER_ONLY_ACTIONS = frozenset({
    "nav.settings",
    "btn.cancel_bill",
    "role.owner",
    "get_owner_profit",
    "backup_restore",
    "delete_product",
    "settings.owner_pin",
})

# Actions where spoken or conversational typed "yes" must NEVER bypass explicit confirmation button/Enter
NO_SPOKEN_CONFIRM_ACTIONS = frozenset({
    "billing.pos",
    "billing.save",
    "billing.clear",
    "form.khata_add",
    "btn.cancel_bill",
    "btn.undo_last",
    "write_bill",
    "write_khata",
    "write_daybook",
    "write_customer",
    "cancel_bill",
    "clear_cart",
})


def effective_ai_provider(
    configured_provider: str,
    local_mode: bool = True,
    submission_mode: bool = True,
    strict_offline: bool = False,
) -> str:
    """
    Single privacy gate for ALL assistant routes.
    - submission_mode OR strict_offline: zero model calls (neither cloud Gemini nor loopback Ollama).
    - local_mode=True: cloud Gemini is strictly forbidden; explicit opt-in loopback 'ollama' remains allowed.
    - local_mode=False & submission_mode=False: 'gemini' (explicit opt-in) or 'ollama' or 'local'.
    """
    if submission_mode or strict_offline:
        return "local"
    p = str(configured_provider or "").strip().lower()
    if p == "ollama":
        return "ollama"
    if local_mode:
        return "local"
    return "gemini" if p == "gemini" else "local"


def is_cloud_allowed(configured_provider: str, local_mode: bool = True, submission_mode: bool = True, strict_offline: bool = False) -> bool:
    return effective_ai_provider(configured_provider, local_mode=local_mode, submission_mode=submission_mode, strict_offline=strict_offline) == "gemini"


def is_ollama_allowed(configured_provider: str, submission_mode: bool = True, strict_offline: bool = False) -> bool:
    return effective_ai_provider(configured_provider, local_mode=True, submission_mode=submission_mode, strict_offline=strict_offline) == "ollama"


@dataclass
class PolicyDecision:
    allowed: bool
    required_roles: list[str]
    requires_confirmation: bool
    spoken_confirm_allowed: bool
    confirmation_mode: str  # "none" | "click_or_enter"
    reason: str = ""


def evaluate_policy(
    command_class: CommandClass,
    risk: RiskCategory,
    action_id: Optional[str],
    role: str,
    input_source: str,
    requested_spoken_confirm: bool = False,
) -> PolicyDecision:
    aid = str(action_id or "").strip()
    is_owner_only = aid in OWNER_ONLY_ACTIONS or risk == RiskCategory.HIGH_RISK_OWNER
    req_roles = ["owner"] if is_owner_only else ["owner", "staff"]
    if role not in req_roles:
        return PolicyDecision(
            allowed=False,
            required_roles=req_roles,
            requires_confirmation=True,
            spoken_confirm_allowed=False,
            confirmation_mode="click_or_enter",
            reason="owner_only",
        )

    needs_confirm = (
        risk in (RiskCategory.FINANCIAL_WRITE, RiskCategory.HIGH_RISK_OWNER)
        or command_class == CommandClass.FINANCIAL_WRITE
        or aid in NO_SPOKEN_CONFIRM_ACTIONS
    )
    # Never allow spoken/wake_word confirmation on financial writes, high-risk actions, or cart clears
    spoken_ok = bool(requested_spoken_confirm) and not needs_confirm and input_source not in ("microphone", "wake_word")
    return PolicyDecision(
        allowed=True,
        required_roles=req_roles,
        requires_confirmation=needs_confirm,
        spoken_confirm_allowed=spoken_ok,
        confirmation_mode="click_or_enter" if needs_confirm else "none",
        reason="ok",
    )


def scrub_sensitive_text(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Remove API keys, bearer tokens, query keys, and overly long stack traces before logging or displaying."""
    out = str(text or "")
    for secret in extra_secrets:
        s = str(secret or "")
        if len(s) >= 6:
            out = out.replace(s, "[REDACTED]")
    out = re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "[REDACTED_KEY]", out)
    out = re.sub(r"([?&]key=)[^&\s]+", r"\1[REDACTED_KEY]", out)
    out = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}", r"\1[REDACTED_TOKEN]", out)
    out = re.sub(r"(?i)(pin[\s:=]+)\d{4,8}", r"\1[REDACTED_PIN]", out)
    out = re.sub(r"(?s)Traceback \(most recent call last\):.*", "Internal error occurred.", out)
    return out.strip()[:280]
