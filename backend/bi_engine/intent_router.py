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

from bi_engine.hinglish_lexicon import (
    ANALYTICS_READ_HINTS,
    EXACT_OR_SUBSTRING_CONTROLS,
    devanagari_word_replacer,
    join_digit_groups,
    normalize_devanagari_text,
    normalize_indian_numbers_and_units,
    normalize_phonetic_tokens,
    strip_conversational_fillers,
)
from bi_engine.spoken import spoken_numbers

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


_DEVANAGARI_KEYWORD_MAP = {
    "बिलिंग": "billing",
    "खाता": "khata",
    "डेबुक": "daybook",
    "कस्टमर": "customer",
    "ग्राहक": "customer",
    "डैशबोर्ड": "dashboard",
    "सेटिंग्स": "settings",
    "सेटिंग": "settings",
    "डेटा सोर्स": "data sources",
    "डेटा": "data",
    "इनसाइट्स": "insights",
    "खोलो": "kholo",
    "खोलिए": "kholo",
    "दिखाओ": "dikhao",
    "दिखाइए": "dikhao",
    "जाओ": "jao",
    "जाइए": "jao",
    "नीचे": "neeche",
    "ऊपर": "upar",
    "स्क्रॉल": "scroll",
    "पीडीएफ": "pdf",
    "एक्सेल": "excel",
    "एक्सपोर्ट": "export",
    "निकालो": "nikalo",
    "उधार": "udhaar",
    "उधर": "udhaar",
    "जमा": "jama",
    "लिख दो": "likh do",
    "लिखो": "likho",
    "बनाओ": "banao",
    "बिल": "bill",
    "प्रिंट": "print",
    "कैंसल": "cancel",
    "कंफर्म": "confirm",
    "कन्फर्म": "confirm",
    "कंफ़र्म": "confirm",
    "कन्फ़र्म": "confirm",
    "कॉन्फर्म": "confirm",
    "कॉन्फ़र्म": "confirm",
    "कनफर्म": "confirm",
    "सेव": "save",
    "रद्द": "cancel",
    "कर दो": "kar do",
    "करो": "karo",
    "हाँ": "haan",
    "हां": "haan",
    "नहीं": "nahi",
    "मत": "mat",
    "सेल्स": "sales",
    "बिक्री": "bikri",
    "पिछले": "pichle",
    "साल": "saal",
    "महीने": "mahine",
    "स्टॉक": "stock",
    "कमाई": "kamai",
    "जी": "ji",
    "को": "ko",
    "के": "ke",
    "रुपये": "rupaye",
    "रुपए": "rupaye",
}


# Transliterate common Hindi Devanagari shop/UI words to Roman Hinglish for routing.
_normalize_devanagari_keywords = devanagari_word_replacer(_DEVANAGARI_KEYWORD_MAP)

_ASKS_WHETHER = r"(?:kya|is|are|was|were|did|does|do\s+we|has|have)\b"  # "Did Ramesh pay 500?" is a question, not an entry
_CREDIT_WORD_RE = re.compile(r"\b(?:udhaar|udhar|baki|baaki|credit)\b")
_PAID_RE = re.compile(
    r"\b(?:jama|received|wapas|vasool\w*|wasool\w*|paid|repaid|payment|chuka\w*|lauta\w*|returned|mile|mila|aay[aei]|aa\s+gay[aei]|settled)\b"
)


def khata_direction(ql: str) -> Optional[str]:
    """Who the money moved to: 'credit' = the customer paid, 'debit' = the customer owes more, None = it could be either."""
    if re.search(r"\bko\b.*\bwapas\b.*\bdiy[ae]\b", ql):
        return None  # money given back to a customer: neither a payment from them nor clearly new credit
    if _PAID_RE.search(ql):
        return "credit"
    if re.search(r"\b(?:liya|liye|le\s+gay[aei]|took|borrowed|owes)\b", ql):
        return "debit"
    credit_word = bool(_CREDIT_WORD_RE.search(ql))
    if re.search(r"\b(?:diya|diye|gave)\b", ql):
        if re.search(r"\bko\b", ql):
            return "debit"
        if re.search(r"\bne\b", ql):
            return None if credit_word else "credit"
        return "debit" if credit_word else None
    if re.search(r"\bne\b", ql) and not credit_word:
        return None
    return "debit"


def khata_amount(ql_num: str) -> Optional[float]:
    """The rupees in a khata sentence. '2 packet biscuit ke 20' is ₹20; two bare numbers are nobody's guess."""
    num = r"(\d+(?:\.\d+)?)"
    marked = re.search(rf"(?:₹|\brs\.?|\binr)\s*{num}|{num}\s*(?:rupaye|rupay|rupees|rs|inr)\b", ql_num)
    if marked:
        return float(marked.group(1) or marked.group(2))
    units = r"kilo|kgs?|grams?|gm|g|ltr|lit(?:er|re)s?|l|ml|dozen|darjan|pack(?:et)?s?|pieces?|pcs|pc|bottles?|box|bags?|quintal|din|days?"
    bare = [m.group(1) for m in re.finditer(rf"(?<![\d.]){num}(?![\d.])(?!\s*(?:{units})\b)", ql_num) if len(m.group(1)) < 10]
    if len(bare) > 1:
        tied = re.findall(rf"{num}\s+(?:ka\s+|ke\s+)?(?:udhaar|udhar|baki|jama|likh|chadha|vasool|on\s+credit)", ql_num)
        bare = tied if len(tied) == 1 else []
    return float(bare[0]) if bare else None


_UNIT_WORDS = (r"kilo|kgs?|grams?|gm|g|ltr|lit(?:er|re)s?|l|ml|dozen|darjan|pack(?:et)?s?|pkt|pieces?|pcs|pc|bottles?|box|bags?|quintal|din|days?|saal|mahine"
               r"|किलो|ग्राम|लीटर|एमएल|पैकेट|दर्जन|बोतल|डिब्बा|डिब्बे|पीस|दिन|साल|महीने")


def khata_party(text: str) -> str:
    """The customer named in a khata sentence, in Latin or Devanagari letters."""
    name = r"([^\W\d_][^\d,.]{0,38}?)"
    s = re.sub(r"^(?:aaj|kal|abhi|and|aur|haan|ok)\s+", "", re.sub(r"\s+", " ", text).strip(), flags=re.I)
    m = (
        re.match(rf"^{name}\s+(?:ji\s+)?(?:ko|ke|ka|ki|ne|se)\b", s, flags=re.I)
        or re.match(rf"^{name}\s+(?:has\s+)?(?:paid|repaid|gave|returned|took|borrowed|owes)\b", s, flags=re.I)
        or re.search(rf"\b(?:for|from|to)\s+{name}(?=\s+(?:on|of|rs|as)\b|\s*\d|\s*$)", s, flags=re.I)
        # Amount first: "280 rupaye Meena se aaye", "₹500 Ramesh ke udhaar". A name, not "2 packet doodh".
        or re.match(r"^(?:(?:₹|rs\.?)\s*)?\d[\d,]*(?:\.\d+)?\s*(?:rupaye|rupay|rupees|rupee|rs|रुपये|रुपए|रुपया)?\s+"
                    rf"(?!(?:{_UNIT_WORDS})\b)([^\W\d_][^\s\d,.]*(?:\s+[^\W\d_][^\s\d,.]*){{0,2}}?)\s+(?:ji\s+)?(?:ko|ke|ka|ki|ne|se|को|के|का|की|ने|से)(?=\s|$)", s, flags=re.I)
    )
    found = re.sub(r"\s+ji$", "", m.group(1).strip(), flags=re.I) if m else ""
    return "" if found.lower() in ("we", "i", "maine", "humne", "credit", "khata", "udhaar", "customer", "grahak") else found.title()


def route_utterance(
    utterance: str,
    assistant_name: str = "Sarthi",
    voice_confirm_max_rupees: float = 500.0,
) -> Dict[str, Any]:
    """
    F0: Single unified router for BOTH typed and spoken commands.
    Returns intent_type ('READ'|'WRITE'|'CONTROL'|'UNKNOWN'), sub_intent, entities, requires_confirmation.
    """
    raw_clean = re.sub(r"[.!?,।\s]+", " ", str(utterance or "")).strip().lower()
    asst_l = (assistant_name or "sarthi").strip().lower()
    if re.fullmatch(
        rf"(?:hey|hello|hi|ok|haan|ji)?\s*(?:{re.escape(asst_l)}|sarthi|sarti|saathi|saarthi|सारथी|सार्थी)",
        raw_clean,
    ):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "wake_greeting",
            "clean_text": str(utterance or "").strip(),
            "requires_confirmation": False,
            "prefix_stripped": True,
        }

    stripped, prefix_stripped = strip_assistant_prefix(utterance, assistant_name)
    q_raw = join_digit_groups(re.sub(r"\s+", " ", stripped).strip())
    q_hi = normalize_devanagari_text(_normalize_devanagari_keywords(q_raw))
    q_clean = strip_conversational_fillers(q_hi)
    q_phon = normalize_phonetic_tokens(q_clean)
    q = q_phon or q_hi or q_raw
    ql = q.lower().strip()

    if not ql or len(ql) < 2:
        return {"intent_type": "UNKNOWN", "sub_intent": "empty", "clean_text": q, "requires_confirmation": False, "prefix_stripped": prefix_stripped}

    # Check explicit READ-only udhaar/account queries FIRST to prevent READ vs WRITE confusion (F0)
    is_udhaar_read = (
        any(k in ql for k in ("udhaar", "udhar", "baki", "baaki", "due", "pending", "balance", "ruke"))
        and any(k in ql for k in ("kitna", "kitni", "kiska", "kisko", "kiske", "kis kis", "list", "dikhao", "batao", "show", "how much", "check"))
        and not any(k in ql for k in ("likh", "likho", "chadha", "jama", "add", "mile", "received", "vasooli", "aayi"))
    )
    if is_udhaar_read:
        return {
            "intent_type": "READ",
            "sub_intent": "nl2sql",
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    # READ: Today's galla / bills count ("aaj ka galla dikhao", "aaj kitne bill kate")
    if any(k in ql for k in ("aaj ka galla", "galla dikhao", "aaj kitne bill", "kitne bill kate")):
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
            "target_id": "btn.print_bill",
            "risk": "safe_read_nav",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "nav.billing",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Open Billing & Print",
                    "hinglish_label": "Billing screen kholein",
                    "payload": {"tab": "billing"},
                },
                {
                    "target_id": "btn.print_bill",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Print / Preview Bill",
                    "hinglish_label": "Bill print preview kholein",
                    "payload": {},
                },
            ],
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    # Owner-only sensitive control (RBAC check target)
    if re.search(r"\b(?:cancel|delete)\s+(?:the|this|that|my|last)\s+(?:last\s+)?bill\b", ql) or any(k in ql for k in ("cancel bill", "bill cancel", "delete bill", "invoice delete", "bill delete", "bill radd")):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "cancel_bill",
            "target_id": "btn.cancel_bill",
            "risk": "write_confirm",
            "allowed_roles": ["owner"],
            "ui_plan": [
                {
                    "target_id": "nav.billing",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner"],
                    "label": "Open Billing",
                    "hinglish_label": "Billing screen kholein",
                    "payload": {"tab": "billing"},
                },
                {
                    "target_id": "btn.cancel_bill",
                    "action": "prefill_confirm",
                    "risk": "write_confirm",
                    "allowed_roles": ["owner"],
                    "label": "Cancel Bill (Owner Only)",
                    "hinglish_label": "Bill cancel karne ke liye Confirm karein",
                    "payload": {"note": q},
                },
            ],
            "clean_text": q,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "prefix_stripped": prefix_stripped,
        }

    # Declarative app controls (modes, roles, language, daybook close, cart save/clear)
    for hints, cfg in EXACT_OR_SUBSTRING_CONTROLS:
        if any(h in ql for h in hints):
            step = {
                "target_id": cfg["target_id"],
                "action": "prefill_confirm" if cfg["risk"] == "write_confirm" else "click",
                "risk": cfg["risk"],
                "allowed_roles": cfg["allowed_roles"],
                "label": cfg["label"],
                "hinglish_label": cfg["hinglish_label"],
                "payload": dict(cfg.get("payload") or {}),
            }
            out_ctrl: Dict[str, Any] = {
                "intent_type": "CONTROL",
                "sub_intent": cfg["sub_intent"],
                "target_id": cfg["target_id"],
                "risk": cfg["risk"],
                "allowed_roles": cfg["allowed_roles"],
                "ui_plan": [step],
                "clean_text": q,
                "requires_confirmation": cfg["risk"] == "write_confirm",
                "prefix_stripped": prefix_stripped,
            }
            if cfg.get("target_screen"):
                out_ctrl["target_screen"] = cfg["target_screen"]
            return out_ctrl

    ql_num = normalize_indian_numbers_and_units(normalize_hinglish_spoken_numbers(ql)).lower()

    names_khata = bool(re.search(r"\b(?:khate?|udhaar|udhar|baki|credit)\b", ql_num))

    # WRITE 1b: Navigation shortcut vs POS Billing Cart creation ("naya bill banana hai", "parchi kato", "2 kilo chini bill mein daalo")
    has_qty_or_item_for_bill = (
        any(k in ql_num for k in ("bill banao", "bill bana", "make bill", "create bill", "invoice banao", "naya bill", "bill mein daalo", "parchi mein daalo"))
        or (re.search(r"\d", ql_num) and re.search(r"\b(?:add|put)\b.*\b(?:to|in|on)\s+(?:(?:the|this|my)\s+)?bill\b|\bbill\s+(?:mein|me)\b.*\b(?:jod|jodo|daal|daalo|dalo|add|likho|likh)\b", ql_num))
        or (any(k in ql_num for k in ("jodo", "daalo", "likho", "bill")) and bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:kilo|kg|gram|gm|litre|ltr|pack|packet|pcs|rupaye|rs|amul|tata|fortune|chini|tel|aata|butter|milk)\b", ql_num)))
    )
    if re.fullmatch(r"(?:naya bill banana hai|parchi kato|parchi kaato|parchi kholo|bill banana hai|naya bill kholo)", ql):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "switch_screen",
            "target_screen": "billing",
            "target_id": "nav.billing",
            "risk": "safe_read_nav",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "nav.billing",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Open Billing Counter",
                    "hinglish_label": "Billing screen kholein",
                    "payload": {"screen": "billing"},
                }
            ],
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    says_bill = bool(re.search(r"\b(?:bill|parchi)\b", ql_num)) and "bijli" not in ql_num
    if has_qty_or_item_for_bill and not re.match(_ASKS_WHETHER, ql_num) and "kharcha" not in ql_num and (says_bill or not (names_khata or re.search(r"chai|bijli", ql_num))):
        return {
            "intent_type": "WRITE",
            "sub_intent": "write_bill",
            "target_id": "billing.pos",
            "risk": "write_confirm",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "nav.billing",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Open Billing Counter",
                    "hinglish_label": "Billing form kholein",
                    "payload": {"screen": "billing"},
                },
                {
                    "target_id": "billing.pos",
                    "action": "prefill_confirm",
                    "risk": "write_confirm",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Pre-fill Bill Cart",
                    "hinglish_label": f"Bill cart taiyaar hai ({q[:45]}) — Confirm [Enter]",
                    "payload": {"raw_text": ql_num},
                },
            ],
            "clean_text": q,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "spoken_confirm_allowed": False,
            "prefix_stripped": prefix_stripped,
        }

    # WRITE 2: New Customer registration
    if any(k in ql for k in ("naya customer", "new customer", "add customer", "customer add", "customer jodo")):
        dictated_c = extract_dictated_fields(q)
        return {
            "intent_type": "WRITE",
            "sub_intent": "write_customer",
            "target_id": "nav.khata",
            "risk": "write_confirm",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "nav.khata",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Open Customers Tab",
                    "hinglish_label": "Customers form kholein",
                    "payload": {
                        "tab": "customers",
                        "customer": dictated_c.get("entity") or "",
                        "mobile": dictated_c.get("mobile") or "",
                    },
                },
            ],
            "clean_text": q,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "spoken_confirm_allowed": False,
            "prefix_stripped": prefix_stripped,
        }

    # WRITE 3: Daybook cash in/out ("500 rupaye chai ke kharche mein gaye", "200 chai pani kharcha likho", "bijli ka bill 1500 kharcha daalo")
    # Whole words only. "Gaye" alone also says that people left or that eggs broke, so it needs a word for money.
    spent = re.search(r"\b(?:kharch\w*|expenses?|chai|bijli|rent|salary|bhada)\b", ql_num) or (
        re.search(r"\bgaye\b", ql_num) and re.search(r"\b(?:rupaye|rupay|rupees?|rs|inr|paise|paisa|cash)\b|₹", ql_num))
    broke = re.search(r"\b(?:too?t\w*|phoo?t\w*|phat\w*|broke\w*|kharab|damaged?|expired?|sad\s+ga\w*|gir\s+ga\w*|chori|kho\s+ga\w*)\b", ql_num)
    is_daybook_out = bool(spent and re.search(r"\d+", ql_num)) and not (broke and not re.search(r"\b(?:rupaye|rupay|rupees?|rs|inr|kharch\w*|expenses?)\b|₹", ql_num))
    # "Meena se 280 aaye" or "280 Meena se aaye". Without a word for receiving, "delhi se 3 dabbe" would be cash.
    is_daybook_in = bool(re.search(r"\b(?:se|from)\b.*\d+|\d+.*\b(?:se|from)\b", ql_num)) and bool(re.search(
        r"\b(?:mil[aei]|mil\s+ga\w+|aa?y[aei]|aa\s+ga\w+|received|got|took|collected|jama|vasool\w*|vasuli)\b", ql_num))
    if (is_daybook_out or is_daybook_in) and not (names_khata and khata_party(q)) and not any(k in ql_num for k in ("udhaar likh", "vasooli", "kilo", "kg", "packet", "chini")):
        amt_m = re.search(r"(\d+(?:\.\d+)?)", ql_num)
        amt = float(amt_m.group(1)) if amt_m else 0.0
        direction = "in" if is_daybook_in else "out"
        return {
            "intent_type": "WRITE",
            "sub_intent": "write_daybook",
            "direction": direction,
            "amount": amt,
            "target_id": "nav.khata",
            "risk": "write_confirm",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "nav.khata",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Open Daybook",
                    "hinglish_label": "Daybook kholein",
                    "payload": {"tab": "daybook", "direction": direction, "amount": amt, "note": q},
                },
            ],
            "clean_text": q,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "spoken_confirm_allowed": amt <= voice_confirm_max_rupees and False,
            "prefix_stripped": prefix_stripped,
        }

    # WRITE 4: Khata debit/credit & vasooli ("Sharma ji ke 500 udhaar likh do", "Ramesh ka 250 baaki chadha do", "Verma ji se 500 vasooli aayi")
    # A mobile number or a day of the month said with the entry is neither the name nor the amount.
    phone = r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)"
    day = (r"\b\d{1,2}\s*(?:tareekh|tarikh|taarikh|तारीख़?)(?:\s+(?:ko|को))?(?=\s|$)|\b(?:on\s+)?(?:the\s+)?\d{1,2}(?:st|nd|rd|th)\b"
           r"|\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b")
    said_day = re.search(day, ql_num)
    q_np, ql_np = re.sub(day, " ", re.sub(phone, " ", q)), re.sub(day, " ", re.sub(phone, " ", ql_num))
    party = khata_party(q_np)
    if bool(re.search(r"\d", ql_np)) and not re.match(_ASKS_WHETHER, ql_num) and (
        (
            any(k in ql_num for k in ("udhaar", "udhar", "baki", "likh do", "likho", "likh lo", "chadha", "jama", "credit", "vasooli"))
            and (party or re.search(r"\b(?:ko|ke|ka|ne|se|add|write|record)\b|lik|chadha|jama|vasooli", ql_num))
        )
        or (party and re.search(r"\bne\b.*\bdiy[ae]\b|\b(?:paid|repaid|gave|received|borrowed|owes|chuka\w*|lauta\w*|wapas)\b", ql_num) and "supplier" not in ql_num)
    ):
        amt = khata_amount(ql_np) or 0.0
        customer = party
        direction = khata_direction(ql_np)
        entry_type = direction or "debit"
        item_m = re.search(
            r"(\d+(?:\.\d+)?\s*(?:kilo|kg|gram|gm|packet|pack|litre|ltr|dozen)\s+[a-z\u0900-\u097F]+)",
            ql_num,
        )
        clean_note = item_m.group(1).strip() if item_m else ("Vasooli / Jama" if entry_type == "credit" else "")
        if said_day:  # the entry is saved today; the day the person named stays visible in the note
            clean_note = " · ".join(x for x in (clean_note, said_day.group(0).strip()) if x)
        return {
            "intent_type": "WRITE",
            "sub_intent": "write_khata",
            "amount_hint": amt,
            "customer_hint": customer,
            "entry_type_hint": entry_type,
            "entry_type_unclear": direction is None,
            "target_id": "form.khata_add",
            "risk": "write_confirm",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "nav.khata",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Open Khata & Daybook",
                    "hinglish_label": "Khata & Udhaar register kholein",
                    "payload": {"tab": "khata"},
                },
                {
                    "target_id": "form.khata_add",
                    "action": "prefill_confirm",
                    "risk": "write_confirm",
                    "allowed_roles": ["owner", "staff"],
                    "label": f"Pre-fill Khata ({entry_type} Rs {amt:g})",
                    "hinglish_label": f"{customer or 'Customer'} ke Rs {amt:g} {entry_type} bharein — Confirm [Enter]",
                    "payload": {
                        "customer": customer,
                        "amount": amt,
                        "entry_type": entry_type,
                        "note": clean_note,
                    },
                },
            ],
            "clean_text": q,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "spoken_confirm_allowed": False,
            "prefix_stripped": prefix_stripped,
        }

    # CONTROL commands (navigation, undo, export, scroll, confirm/cancel pending)
    if re.fullmatch(r"(undo|pichli entry hatao|wapas lo)", ql) or ql.startswith("undo "):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "undo_last",
            "target_id": "btn.undo_last",
            "risk": "write_confirm",
            "allowed_roles": ["owner", "staff"],
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    is_simple_confirm = (
        any(k in ql for k in ("confirm", "conform", "kanfarm", "pakka", "approve"))
        and not any(k in ql for k in ("udhaar", "udhar", "sales", "product", "stock", "bill", "gst"))
        and not re.search(r"\d{2,}", ql)
        and len(ql.split()) <= 7
    )
    if is_simple_confirm or re.fullmatch(
        r"(?:haan|yes|ok|ji|please|ise|isko|use)?\s*(?:save)\s*(?:kar do|kardo|karo|kariye|it|this|entry|khata)?",
        ql,
    ):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "confirm_pending",
            "clean_text": q_raw,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    if re.fullmatch(
        r"(?:nahi|no|mat|please)?\s*(?:cancel|abort|stop|rehne do|mat karo|hatao)(?:\s+(?:kar do|kardo|karo|it|this))?",
        ql,
    ):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "cancel_pending",
            "clean_text": q_raw,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    # Live partial edits to the open Khata draft (Description / Credit-Debit / Name / Amount)
    patch: Dict[str, Any] = {}
    is_analytics_phrase = any(
        k in ql
        for k in ("sales", "product", "stock", "list", "kitna", "kiska", "report", "summary", "gst", "payment mode", "upi", "cash")
    )
    if not is_analytics_phrase:
        if re.search(r"\b(?:credit|jama|lena hai|lena)\b", ql_num) and not re.search(r"\d{2,}", ql_num):
            patch["entry_type"] = "credit"
        elif re.search(r"\b(?:debit|dena hai|dena|udhaar mein|udhar mein)\b", ql_num) and not re.search(r"\d{2,}", ql_num):
            patch["entry_type"] = "debit"
        elif re.search(r"\b(?:udhaar kar do|udhar kar do|udhaar karo)\b", ql_num):
            patch["entry_type"] = "debit"

    m_desc = re.search(
        r"(?:iske baare mein|uske baare mein|baare mein|description|detail|note)\s*(?:mein\s*)?(?:likh do|likho|likh|kar do|kardo|change kar do|badal do|daal do|set karo|hai|:)?\s*(?:ki\s+)?(?:yeh\s+|ye\s+)?(.+)",
        q_raw,
        flags=re.IGNORECASE,
    )
    if m_desc and not any(k in ql for k in ("sales", "product", "stock")):
        desc_val = re.sub(r"\s+(?:ka|ke|ki)\s+(?:udhaar\s+)?hai[.?!]*$", "", m_desc.group(1).strip(), flags=re.IGNORECASE)
        desc_val = desc_val.strip(" .:-")
        if desc_val:
            patch["note"] = desc_val[:100]
    elif re.search(r"^(?:yeh|ye)\s+(.+?)\s+(?:ka|ke|ki)\s+(?:udhaar\s+)?hai[.?!]*$", ql, flags=re.IGNORECASE):
        m_yeh = re.search(r"^(?:yeh|ye)\s+(.+?)\s+(?:ka|ke|ki)\s+(?:udhaar\s+)?hai[.?!]*$", q_raw, flags=re.IGNORECASE)
        if m_yeh:
            patch["note"] = m_yeh.group(1).strip()[:100]

    m_name = re.search(
        r"\b(?:customer|naam|name)\s+(?:(?:change\s+(?:karke|kar\s+do)|badal\s+(?:ke|do)|karke)\s+)?([a-z][a-z\s]{1,30}?)\s+(?:kar do|kardo|likh do|rakh do)\b",
        ql,
        flags=re.IGNORECASE,
    )
    if m_name:
        cand_name = m_name.group(1).strip()
        if cand_name not in ("change", "kar do", "badal do", "edit", "batao", "dikhao"):
            patch["customer"] = cand_name.title()

    m_replace = re.search(
        r"\b([a-z0-9]{2,25})\s+(?:ki jagah|ke jagah|nahi)\s+([a-z0-9][a-z0-9\s]{1,25}?)\s+(?:kar do|kardo|kar de|karde|likh do|likho|rakh do)\b",
        ql,
        flags=re.IGNORECASE,
    )
    if m_replace and not is_analytics_phrase:
        src_w = m_replace.group(1).strip()
        dst_w = m_replace.group(2).strip()
        if src_w not in ("uski", "iski", "kisi") and dst_w:
            patch["replace_from"] = src_w
            patch["replace_to"] = dst_w.title() if dst_w.isalpha() else dst_w

    m_amt = re.search(
        r"\b(?:amount|raashi|paisa|paise|rupaye)\s+(?:change karke|change kar do|badal ke|badal do|karke|hai)?\s*(\d+(?:\.\d+)?)\b",
        ql_num,
        flags=re.IGNORECASE,
    )
    if m_amt:
        patch["amount"] = float(m_amt.group(1))

    if patch:
        return {
            "intent_type": "CONTROL",
            "sub_intent": "update_khata_draft",
            "patch": patch,
            "clean_text": q_raw,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    # Export PDF / Excel
    if re.search(r"\b(pdf|report)\b", ql) and any(k in ql for k in ("export", "nikalo", "download", "save", "banao")):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "export_pdf",
            "target_id": "btn.export_pdf",
            "risk": "safe_read_nav",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "btn.export_pdf",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Export PDF Report",
                    "hinglish_label": "PDF report download karein",
                    "payload": {},
                }
            ],
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    if re.search(r"\b(excel|xlsx|csv)\b", ql) and any(k in ql for k in ("export", "nikalo", "download", "save", "banao")):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "export_excel",
            "target_id": "btn.export_excel",
            "risk": "safe_read_nav",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "btn.export_excel",
                    "action": "click",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Export Excel",
                    "hinglish_label": "Excel sheet download karein",
                    "payload": {},
                }
            ],
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    # Scroll up / down
    if any(k in ql for k in ("neeche scroll", "scroll down", "niche scroll", "neeche jao", "niche jao", "thoda neeche", "page down")):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "scroll_page",
            "target_id": "scroll.main",
            "risk": "safe_read_nav",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "scroll.main",
                    "action": "scroll",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Scroll Down",
                    "hinglish_label": "Page neeche scroll karein",
                    "payload": {"direction": "down", "amount": 480},
                }
            ],
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    if any(k in ql for k in ("upar jao", "upar scroll", "scroll up", "top pe jao", "upar chalo", "page up")):
        return {
            "intent_type": "CONTROL",
            "sub_intent": "scroll_page",
            "target_id": "scroll.main",
            "risk": "safe_read_nav",
            "allowed_roles": ["owner", "staff"],
            "ui_plan": [
                {
                    "target_id": "scroll.main",
                    "action": "scroll",
                    "risk": "safe_read_nav",
                    "allowed_roles": ["owner", "staff"],
                    "label": "Scroll Up",
                    "hinglish_label": "Page upar scroll karein",
                    "payload": {"direction": "up", "amount": 480},
                }
            ],
            "clean_text": q,
            "requires_confirmation": False,
            "prefix_stripped": prefix_stripped,
        }

    # Navigation screen map -> maps target_screen to DOM data-sarthi-id & RBAC
    screen_routes = (
        ("maal", "maal", "nav.maal", ["owner", "staff"], None, "Open Stock", "Maal kholein"),
        ("stock", "maal", "nav.maal", ["owner", "staff"], None, "Open Stock", "Maal kholein"),
        ("hisaab", "insights", "nav.insights", ["owner", "staff"], None, "Open Hisaab", "Hisaab kholein"),
        ("hisab", "insights", "nav.insights", ["owner", "staff"], None, "Open Hisaab", "Hisaab kholein"),
        ("data sources", "data", "nav.data_sources", ["owner", "staff"], None, "Open Data Sources", "Data Sources kholein"),
        ("data screen", "data", "nav.data_sources", ["owner", "staff"], None, "Open Data Sources", "Data Sources kholein"),
        ("excel upload", "data", "nav.data_sources", ["owner", "staff"], None, "Open Data Sources", "Excel/CSV upload kholein"),
        ("bill screen", "billing", "nav.billing", ["owner", "staff"], None, "Open Billing", "Billing screen kholein"),
        ("billing", "billing", "nav.billing", ["owner", "staff"], None, "Open Billing", "Billing screen kholein"),
        ("customers", "customers", "nav.khata", ["owner", "staff"], "customers", "Open Customers", "Customers tab kholein"),
        ("customer", "customers", "nav.khata", ["owner", "staff"], "customers", "Open Customers", "Customers tab kholein"),
        ("daybook", "daybook", "nav.khata", ["owner", "staff"], "daybook", "Open Daybook", "Daybook kholein"),
        ("cashbook", "daybook", "nav.khata", ["owner", "staff"], "daybook", "Open Daybook", "Daybook kholein"),
        ("udhaar wala", "daybook", "nav.khata", ["owner", "staff"], "khata", "Open Khata & Udhaar", "Udhaar register kholein"),
        ("khata", "daybook", "nav.khata", ["owner", "staff"], "khata", "Open Khata", "Khata form kholein"),
        ("dashboard", "dashboard", "nav.dashboard", ["owner", "staff"], None, "Open Dashboard", "Dashboard kholein"),
        ("home", "dashboard", "nav.dashboard", ["owner", "staff"], None, "Open Dashboard", "Dashboard kholein"),
        ("insights", "insights", "nav.insights", ["owner", "staff"], None, "Open Insights", "Insights & Charts kholein"),
        ("charts", "insights", "nav.insights", ["owner", "staff"], None, "Open Insights", "Insights & Charts kholein"),
        ("settings", "settings", "nav.settings", ["owner"], None, "Open Settings (Owner Only)", "Settings kholein (Sirf Owner)"),
        ("help", "help", "nav.help", ["owner", "staff"], None, "Open Help & Shortcuts", "Help page kholein"),
        ("data", "data", "nav.data_sources", ["owner", "staff"], None, "Open Data Sources", "Data Sources kholein"),
    )
    nav_verbs = (
        "kholo", "kolo", "kulu", "khulo", "khul", "khol",
        "open", "switch to", "go to", "pe jao", "par jao", "jao", "chalo",
        "dikhao", "dikharo", "dhikharo", "dikaro", "dikao", "show screen", "karna hai",
    )
    is_nav_phrase = any(k in ql for k in nav_verbs)
    # "maal" and "hisaab" are everyday words, so they open a screen only when nothing else is said:
    # "maal kholo" does, "kaunsa maal khatam hai dikhao" and "Ramesh ka hisaab kholo" do not.
    is_shop_screen = re.fullmatch(
        r"(?:open )?(?:maal|stock|hisaab|hisab)(?: wal[ai])?(?: page| screen)?(?: (?:kholo|khol do|open(?: karo)?|pe jao|par jao))?", ql
    )
    # Guard: never hijack analytical queries ("stock list dikhao", "daily sales trend dikhao", "pending balance dikhao")
    looks_like_analytics = any(
        k in ql for k in ("list", "sales", "bikri", "trend", "stock", "gst", "margin", "profit", "munafa", "top ", "kitna", "kiska", "kiske", "pending", "overdue", "galla", "dead stock")
    )
    if is_nav_phrase and (is_shop_screen or not looks_like_analytics):
        for kw, target, sarthi_id, roles, sub_tab, label, hi_label in screen_routes:
            if re.search(rf"\b{re.escape(kw)}\b", ql):
                if kw in ("maal", "stock", "hisaab", "hisab") and not is_shop_screen:
                    continue
                # Extra guard: if verb is only "dikhao"/"dikharo" and kw is "data", skip
                if kw == "data" and any(v in ql for v in ("dikhao", "dikharo", "dhikharo")) and not any(v in ql for v in ("kholo", "kolo", "kulu", "khulo", "open", "jao", "switch")):
                    continue
                payload: Dict[str, Any] = {"screen": target}
                if sub_tab:
                    payload["tab"] = sub_tab
                return {
                    "intent_type": "CONTROL",
                    "sub_intent": "switch_screen",
                    "target_screen": target,
                    "target_id": sarthi_id,
                    "risk": "safe_read_nav",
                    "allowed_roles": roles,
                    "ui_plan": [
                        {
                            "target_id": sarthi_id,
                            "action": "click",
                            "risk": "safe_read_nav",
                            "allowed_roles": roles,
                            "label": label,
                            "hinglish_label": hi_label,
                            "payload": payload,
                        }
                    ],
                    "clean_text": q,
                    "requires_confirmation": False,
                    "prefix_stripped": prefix_stripped,
                }

    # Analytical READ vs UNKNOWN check (note: bare greeting/weather words without retail terms stay UNKNOWN)
    read_hints = tuple(dict.fromkeys((
        "sale", "sales", "sels", "bikri", "bikne", "bikta", "bika", "kamai", "revenue",
        "top", "least", "lowest", "highest", "sbse", "sabse",
        "expensive", "cheapest", "mehenga", "sasta", "stock", "reorder", "gst", "tax",
        "margin", "profit", "munafa", "category", "payment", "upi", "cash", "dues", "udhaar", "udhar",
        "month", "mahine", "yesterday", "kal ki", "aaj ki", "average", "avg", "count",
        "how many", "kitne", "predict", "forecast", "diwali", "holi", "festival", "pricing",
        "samjhao", "explain", "drop", "delete", "truncate", "read_csv", "win.ini", "/etc/",
        "product", "prodct", "units sold",
        *ANALYTICS_READ_HINTS,
    )))
    if any(h in ql for h in read_hints):
        is_owner_only_metric = any(k in ql for k in ("munafa", "profit", "margin", "cost"))
        return {
            "intent_type": "READ",
            "sub_intent": "nl2sql",
            "clean_text": q,
            "requires_confirmation": False,
            "allowed_roles": ["owner"] if is_owner_only_metric else ["owner", "staff"],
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


_SPOKEN_SMALL_NUMS = {
    "aadha": "0.5", "half": "0.5", "ek": "1", "ik": "1", "one": "1",
    "do": "2", "two": "2", "teen": "3", "tin": "3", "three": "3",
    "chaar": "4", "char": "4", "four": "4", "panch": "5", "paanch": "5", "five": "5",
    "chhe": "6", "che": "6", "six": "6", "saat": "7", "seven": "7",
    "aath": "8", "eight": "8", "nau": "9", "nine": "9", "das": "10", "ten": "10",
    "gyarah": "11", "barah": "12", "pandrah": "15", "bees": "20", "pachis": "25",
    "tees": "30", "chalis": "40", "pachas": "50", "saath": "60", "sattar": "70",
    "assi": "80", "nabbe": "90", "dedh": "1.5", "dhai": "2.5",
}


def normalize_hinglish_spoken_numbers(text: str) -> str:
    """
    Normalize spoken Hindi/Hinglish quantities and rupee amounts into Arabic digits
    (e.g. 'do kilo' -> '2 kilo', 'panch sau rupaye' -> '500 rupaye', 'do hazaar' -> '2000').
    Leaves mobile-number digit strings untouched when 'mobile'/'phone' cue is present.
    """
    raw = str(text or "").strip()
    if not raw:
        return ""
    if re.search(r"\b(?:mobile|phone|number|no\.?)\b", raw, flags=re.IGNORECASE):
        return raw

    out = spoken_numbers(raw)
    # Handle multiplier forms like "panch sau", "do hazaar", "dedh sau"
    def _mult_repl(m: re.Match) -> str:
        w = m.group(1).lower()
        unit = m.group(2).lower()
        base = float(_SPOKEN_SMALL_NUMS.get(w, w if w.replace(".", "", 1).isdigit() else "1"))
        scale = 100.0 if unit in ("sau", "so", "hundred") else 1000.0
        val = base * scale
        return str(int(val)) if val.is_integer() else str(val)

    out = re.sub(
        r"\b([a-z0-9.]+)\s+(sau|so|hundred|hazaar|hazar|thousand)\b",
        _mult_repl,
        out,
        flags=re.IGNORECASE,
    )
    # Bare standalone "sau" -> 100, "hazaar" -> 1000 before rupaye/kg/units
    out = re.sub(r"\b(?:ek\s+)?(sau|hundred)\b", "100", out, flags=re.IGNORECASE)
    out = re.sub(r"\b(?:ek\s+)?(hazaar|hazar|thousand)\b", "1000", out, flags=re.IGNORECASE)

    # Small quantity words immediately followed by retail units or currency
    unit_pat = (
        r"(kilo|kg|kgs|gram|grams|gm|g|ltr|liter|litre|ml|dozen|darjan|"
        r"pack|packet|packets|piece|pieces|pcs|pc|bottle|box|bag|quintal|"
        r"rupaye|rupaiye|rupees|rs|inr)"
    )
    def _qty_repl(m: re.Match) -> str:
        w = m.group(1).lower()
        return f"{_SPOKEN_SMALL_NUMS.get(w, m.group(1))} {m.group(2)}"

    out = re.sub(
        rf"\b({'|'.join(_SPOKEN_SMALL_NUMS.keys())})\s+{unit_pat}\b",
        _qty_repl,
        out,
        flags=re.IGNORECASE,
    )
    return out


def extract_dictated_fields(text: str) -> Dict[str, Any]:
    """
    Phase 16 H3: Structured dictation extractor for spoken/Whisper amounts, quantities,
    units, entity names, and 10-digit Indian mobile numbers.
    """
    raw = str(text or "").strip()
    mob_res = parse_indian_mobile(raw)
    mobile = mob_res["digits"] if mob_res.get("valid") else None

    norm = normalize_hinglish_spoken_numbers(raw)
    ql = norm.lower()

    qty_m = re.search(
        r"(\d+(?:\.\d+)?)\s*(kilo|kg|kgs|gram|grams|gm|g|ltr|liter|litre|ml|dozen|darjan|pack|packet|packets|piece|pieces|pcs|pc|bottle|box|bag|quintal)\b",
        ql,
    )
    quantity = float(qty_m.group(1)) if qty_m else None
    raw_unit = qty_m.group(2).lower() if qty_m else None
    unit_map = {
        "kilo": "kg", "kgs": "kg", "grams": "gram", "gm": "gram", "g": "gram",
        "ltr": "litre", "liter": "litre", "darjan": "dozen", "pack": "packet", "packets": "packet",
        "pieces": "piece", "pcs": "piece", "pc": "piece",
    }
    unit = unit_map.get(raw_unit, raw_unit) if raw_unit else None

    amt_m = re.search(r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*(?:rupaye|rupaiye|rupees|rs\.?|inr)?\b", ql)
    amount = None
    # Prefer explicit currency marker or standalone monetary number distinct from quantity/mobile
    cur_m = re.search(r"(?:₹|rs\.?|inr)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:rupaye|rupaiye|rupees|rs|inr)\b", ql)
    if cur_m:
        amount = float(cur_m.group(1) or cur_m.group(2))
    elif mobile is None and amt_m and (qty_m is None or amt_m.start() != qty_m.start()):
        amount = float(amt_m.group(1))

    # Extract entity name cleanly ("Sharma ji ko ...", "naya customer Ramesh Gupta ...", "Ramesh se ...")
    entity = None
    m_cust = re.search(r"(?:naya customer|new customer|add customer)\s+([a-z][a-z\s]{1,30}?)(?:\s+(?:mobile|phone|number|ko|se|,)|$)", norm, flags=re.I)
    if m_cust:
        entity = m_cust.group(1).strip().title()
    else:
        m_party = re.match(r"^([A-Za-z][A-Za-z\s]{1,30}?)\s+(?:ji\s+)?(?:ko|ke|se|ka)\b", norm.strip(), flags=re.I)
        if m_party:
            entity = re.sub(r"\s+ji$", "", m_party.group(1).strip(), flags=re.I).title()

    return {
        "normalized_text": norm,
        "amount": amount,
        "quantity": quantity,
        "unit": unit,
        "entity": entity,
        "mobile": mobile,
    }
