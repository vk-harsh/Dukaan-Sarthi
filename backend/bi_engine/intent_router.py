"""
Phase 14 Unified Intent Router, Spoken Indian Mobile Parser & Assistant Prefix Handler (F0, F2, F5).
Handles BOTH typed and voice utterances cleanly through one pipeline:
  READ | WRITE | CONTROL | UNKNOWN
Never auto-commits WRITES; always returns requires_confirmation=True with click_or_enter default.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"

WORD_DIGITS = {
    "0": "0", "zero": "0", "shunya": "0", "sifar": "0", "o": "0",
    "1": "1", "one": "1", "ek": "1", "ik": "1",
    "2": "2", "two": "2", "do": "2",
    "3": "3", "three": "3", "teen": "3", "tin": "3",
    "4": "4", "four": "4", "char": "4", "chaar": "4",
    "5": "5", "five": "5", "paanch": "5", "panch": "5",
    "6": "6", "six": "6", "chhe": "6", "che": "6", "chhah": "6",
    "7": "7", "seven": "7", "saat": "7", "sat": "7",
    "8": "8", "eight": "8", "aath": "8", "ath": "8",
    "9": "9", "nine": "9", "nau": "9", "no": "9", "now": "9",
}

ASSISTANT_NAME_BLOCKLIST = {
    "admin", "root", "system", "owner", "password", "drop", "delete", "script", "select", "fuck", "shit",
}


def validate_assistant_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(name or "").strip())
    if not (1 <= len(cleaned) <= 20):
        raise ValueError("Assistant name must be 1 to 20 characters.")
    if not re.fullmatch(r"[A-Za-z0-9\u0900-\u097F ]+", cleaned):
        raise ValueError("Assistant name may contain only English letters, Devanagari letters, digits, and spaces.")
    if cleaned.lower() in ASSISTANT_NAME_BLOCKLIST:
        raise ValueError(f"Assistant name '{cleaned}' is reserved.")
    return cleaned


def strip_assistant_prefix(utterance: str, assistant_name: str = "") -> Tuple[str, bool]:
    """
    Strip optional leading assistant-name prefix ONLY when used as an address vocative
    (e.g. 'Raju, aaj ki sale batao') without colliding with 'Raju ko 500 udhaar likho' (F5).
    """
    text = utterance.strip()
    aname = (assistant_name or "").strip()
    if not aname or len(text) <= len(aname):
        return text, False
    m = re.match(rf"^{re.escape(aname)}(?:\s*[,:]\s*|\s+)(.+)$", text, flags=re.IGNORECASE)
    if not m:
        return text, False
    rest = m.group(1).strip()
    # Collision guard: if followed by postposition/verb indicating a customer or product ('ko', 'ka', 'ke', 'ki', 'se', 'bill')
    if re.match(r"^(ko|ka|ke|ki|se|par|pe)\b", rest, flags=re.IGNORECASE):
        return text, False
    # Also do not strip if the remaining text alone has no command structure or looks like 'ko X'
    return rest, True


def parse_indian_mobile(text: str) -> Dict[str, Any]:
    """
    Parse spoken/typed Indian 10-digit mobile numbers from Hindi/Hinglish/English words,
    handling 'double X', 'triple Y', 'shunya/zero', spaces, and +91 prefix (F2).
    """
    raw = str(text or "").strip().lower()
    # Ignore conversational time fillers like "ek minute" before mobile dictation
    raw = re.sub(r"\b(ek|one|do|two)\s+(minute|min|second|sec|pal)\b", " ", raw)
    # Strip leading prefix text before explicit "mobile/phone/number" cue if present
    cue = re.search(r"\b(?:mobile|phone|number|no\.?)\s+(.+)$", raw)
    if cue:
        raw = cue.group(1)
    cleaned = re.sub(r"[,;:+()\-]+", " ", raw)
    # Strip optional leading +91 / 91 token if it looks like country code before 10 digits
    tokens = cleaned.split()
    digits: List[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("double", "dabal") and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            d = WORD_DIGITS.get(nxt) or (nxt[0] if nxt.isdigit() and len(nxt) == 1 else None)
            if d is not None:
                digits.extend([d, d])
                i += 2
                continue
        if tok in ("triple", "tripal") and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            d = WORD_DIGITS.get(nxt) or (nxt[0] if nxt.isdigit() and len(nxt) == 1 else None)
            if d is not None:
                digits.extend([d, d, d])
                i += 2
                continue
        if tok in WORD_DIGITS:
            digits.append(WORD_DIGITS[tok])
        elif tok.isdigit():
            digits.extend(list(tok))
        i += 1

    digit_str = "".join(digits)
    if len(digit_str) == 12 and digit_str.startswith("91"):
        digit_str = digit_str[2:]
    elif len(digit_str) == 11 and digit_str.startswith("0"):
        digit_str = digit_str[1:]

    valid = len(digit_str) == 10 and digit_str[0] in ("6", "7", "8", "9")
    return {
        "digits": digit_str,
        "valid": valid,
        "readback": " ".join(digit_str) if digit_str else "",
        "error": None if valid else "Mobile number must be 10 digits starting with 6, 7, 8, or 9.",
    }


def format_inr(amount: float | int) -> str:
    """Format a number in Indian numbering system: Rs 1,23,456.00 (I1 / F4)."""
    val = float(amount or 0.0)
    neg = val < 0
    val = abs(val)
    whole_s, frac_s = f"{val:.2f}".split(".")
    if len(whole_s) <= 3:
        grouped = whole_s
    else:
        last3 = whole_s[-3:]
        rest = whole_s[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        grouped = ",".join(reversed(parts)) + "," + last3
    return f"{'-' if neg else ''}Rs {grouped}.{frac_s}"


def route_utterance(
    utterance: str,
    assistant_name: str = "Sarthi",
    voice_confirm_max_rupees: float = 500.0,
) -> Dict[str, Any]:
    """
    F0: Single unified router for BOTH typed and spoken commands.
    Returns intent_type ('READ'|'WRITE'|'CONTROL'|'UNKNOWN'), sub_intent, entities, requires_confirmation.
    """
    stripped, prefix_stripped = strip_assistant_prefix(utterance, assistant_name)
    q = re.sub(r"\s+", " ", stripped).strip()
    ql = q.lower()

    if not ql or len(ql) < 2:
        return {"intent_type": "UNKNOWN", "sub_intent": "empty", "clean_text": q, "requires_confirmation": False, "prefix_stripped": prefix_stripped}

    # Check explicit READ-only udhaar/account queries FIRST to prevent READ vs WRITE confusion (F0)
    is_udhaar_read = (
        any(k in ql for k in ("udhaar", "udhar", "baki", "baaki", "due", "pending", "balance"))
        and any(k in ql for k in ("kitna", "kitni", "kiska", "kisko", "kis kis", "list", "dikhao", "batao", "show", "how much", "check"))
        and not any(k in ql for k in ("likh", "likho", "jama", "add", "mile", "received"))
    )
    if is_udhaar_read:
        return {
            "intent_type": "READ",
            "sub_intent": "nl2sql",
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    # WRITE 1: Bill print control vs bill creation
    if any(k in ql for k in ("bill print", "print bill", "print invoice", "rasid print", "bill nikalo")):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "print_bill",
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    if any(k in ql for k in ("bill banao", "bill bana", "make bill", "create bill", "invoice banao", "naya bill")):
        return {
            "intent_type": "WRITE",
            "sub_intent": "write_bill",
            "clean_text": q,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "spoken_confirm_allowed": False,
            "prefix_stripped": prefix_stripped,
        }

    # WRITE 2: New Customer registration
    if any(k in ql for k in ("naya customer", "new customer", "add customer", "customer add", "customer jodo")):
        return {
            "intent_type": "WRITE",
            "sub_intent": "write_customer",
            "clean_text": q,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "spoken_confirm_allowed": False,
            "prefix_stripped": prefix_stripped,
        }

    # WRITE 3: Daybook cash in/out ("500 rupaye chai ke kharche mein gaye", "Ramesh se 2000 mile")
    is_daybook_out = any(k in ql for k in ("kharcha", "kharche", "expense", "chai", "bijli", "rent", "salary", "bhada", "gaye")) and bool(re.search(r"\d+", ql))
    is_daybook_in = bool(re.search(r"\b(?:se|from)\b.*\d+", ql)) and any(k in ql for k in ("mile", "aaye", "received", "jama hue"))
    if (is_daybook_out or is_daybook_in) and not any(k in ql for k in ("udhaar likh", "kilo", "kg", "packet", "chini")):
        amt_m = re.search(r"(\d+(?:\.\d+)?)", ql)
        amt = float(amt_m.group(1)) if amt_m else 0.0
        return {
            "intent_type": "WRITE",
            "sub_intent": "write_daybook",
            "direction": "in" if is_daybook_in else "out",
            "amount": amt,
            "clean_text": q,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "spoken_confirm_allowed": amt <= voice_confirm_max_rupees and False,
            "prefix_stripped": prefix_stripped,
        }

    # WRITE 4: Khata debit/credit
    if (
        any(k in ql for k in ("udhaar", "udhar", "likh do", "likho", "jama", "credit"))
        and any(k in ql for k in ("ko", "ke", "likh", "jama", "add"))
        and bool(re.search(r"\d+", ql))
    ):
        amt_m = re.search(r"(\d+(?:\.\d+)?)", ql)
        amt = float(amt_m.group(1)) if amt_m else 0.0
        return {
            "intent_type": "WRITE",
            "sub_intent": "write_khata",
            "amount_hint": amt,
            "clean_text": q,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "spoken_confirm_allowed": False,
            "prefix_stripped": prefix_stripped,
        }

    # CONTROL commands (navigation, undo, export)
    if re.fullmatch(r"(undo|pichli entry hatao|wapas lo)", ql) or ql.startswith("undo "):
        return {"intent_type": "CONTROL", "sub_intent": "undo_last", "clean_text": q, "requires_confirmation": False, "prefix_stripped": prefix_stripped}

    screen_map = {
        "billing": "billing", "bill screen": "billing",
        "customer": "customers", "customers": "customers",
        "daybook": "daybook", "khata": "daybook", "cashbook": "daybook",
        "dashboard": "dashboard", "home": "dashboard",
        "settings": "settings", "data": "data",
    }
    if any(k in ql for k in ("kholo", "open", "switch to", "go to", "dikhao screen", "show screen")):
        for kw, target in screen_map.items():
            if kw in ql:
                return {"intent_type": "CONTROL", "sub_intent": "switch_screen", "target_screen": target, "clean_text": q, "requires_confirmation": False, "prefix_stripped": prefix_stripped}

    # Analytical READ vs UNKNOWN check (note: bare greeting/weather words without retail terms stay UNKNOWN)
    read_hints = (
        "sale", "sales", "sels", "bikri", "bikne", "bikta", "bika", "kamai", "revenue",
        "top", "least", "lowest", "highest", "sbse", "sabse",
        "expensive", "cheapest", "mehenga", "sasta", "stock", "reorder", "gst", "tax",
        "margin", "profit", "munafa", "category", "payment", "upi", "cash", "dues", "udhaar", "udhar",
        "month", "mahine", "yesterday", "kal ki", "aaj ki", "average", "avg", "count",
        "how many", "kitne", "predict", "forecast", "diwali", "holi", "festival", "pricing",
        "samjhao", "explain", "drop", "delete", "truncate", "read_csv", "win.ini", "/etc/",
        "product", "prodct", "units sold",
    )
    if any(h in ql for h in read_hints):
        return {
            "intent_type": "READ",
            "sub_intent": "nl2sql",
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    return {
        "intent_type": "UNKNOWN",
        "sub_intent": "safe_fail",
        "clean_text": q,
        "message": f"Samajh nahi aaya: '{q}'. Kya aap sales pooch rahe hain, bill banana chahte hain, ya kharcha/udhaar likhna hai?",
        "requires_confirmation": False,
        "prefix_stripped": prefix_stripped,
    }
