"""
Night 5A Unified Command Processing Pipeline.
All inputs (typed, microphone transcript, wake_word transcript, shortcut) flow through
ONE deterministic pipeline before any AI fallback or execution:
  1. Validate & normalize input (Devanagari, phonetic, fillers, Indian numbers)
  2. Emergency stop / cancellation
  3. Pending clarification resolution (ordinals: first/second/last/pehla/doosra)
  4. Quoted command, how-to question, and scoped negation detection
  5. Compound safe-nav + negated-write splitting
  6. Contrastive corrections ("don't add sugar, add tea instead")
  7. Tense-aware `kal` disambiguation (yesterday vs tomorrow vs clarify)
  8. Explicit confirmation checked strictly against BoundConfirmation & input source
  9. Prediction & business tool matching (before generic NL2SQL)
 10. Draft corrections (with NO_ACTIVE_DRAFT check when relevant)
 11. App preference & navigation commands (EN/HI/Hinglish)
 12. Existing route_utterance() compatibility wrapped in AssistantCommand
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from asistent import phrasing
from asistent.command_policy import evaluate_policy
from asistent.context import AssistantContextStore
from asistent.contracts import (
    AssistantCommand,
    ClarificationCandidate,
    CommandClass,
    ErrorCode,
    ExecutionStatus,
    InputSource,
    LangCode,
    RiskCategory,
    localized_error,
    new_id,
    normalize_input_source,
    normalize_lang,
)
from asistent.drafting import DraftingMixin
from asistent.entity_resolution import (
    customer_candidates,
    find_matching_customers,
    find_matching_products,
    has_khata,
    product_candidates,
    verify_entity_exists,
)
from asistent.planner import BoundedPlan, PlanStep, execute_plan
from asistent.tool_registry import DEFAULT_TOOL_REGISTRY, ToolRegistry
from bi_engine.hinglish_lexicon import (
    join_digit_groups,
    normalize_devanagari_text,
    normalize_indian_numbers_and_units,
    normalize_phonetic_tokens,
    strip_conversational_fillers,
)
from bi_engine.intent_router import khata_party, normalize_hinglish_spoken_numbers, normalize_indian_numbers_and_units, route_utterance, strip_assistant_prefix

# ── Patterns ───────────────────────────────────────────────────────────

# Something said may be taken back in the same sentence. Only a quick look: `settled` decides.
_TAKEN_BACK = re.compile(r"\b(?:nahi+n?|nahee|nai|no|sorry|oops|galti|galat|mistake|mean|matlab|balki|actually)\b|नही|सॉरी|माफ|गलत|मतलब|बल्कि", re.I)
_QUOTED_CMD_RE = re.compile(
    r"""^\s*(?:he|she|they|someone|customer|usne|kisi\s+ne)?\s*(?:said|asked|told|bol\s+raha|bola|kaha)\s+["'](.+?)["']""",
    flags=re.IGNORECASE,
)

_CONTRAST_RE_1 = re.compile(
    r"^(?:do\s+not|don't|dont)\s+(.+?)\s*,\s*(.+?)\s+(?:instead|rather)\s*[.!?]*$",
    flags=re.IGNORECASE,
)
_CONTRAST_RE_2 = re.compile(
    r"^(?:i\s+said\s+)?(.+?)\s*,\s*not\s+(.+?)[.!?]*$",
    flags=re.IGNORECASE,
)

_STOP = (
    r"(?:stop|stop\s+everything|cancel\s+everything|abort|halt|ruk\s+jao|ruko|rehne\s+do|bas|band\s+karo|sab\s+band\s+karo|cancel\s+that|cancel\s+it|never\s+mind|nevermind|forget\s+(?:it|that)|leave\s+it|chhodo|chodo|chhod\s+do|jaane\s+do|jane\s+do|रुक\s+जाओ|रुको|रहने\s+दो|बंद\s+करो|सब\s+बंद\s+करो|अभी\s+नहीं)"
)
# Said twice is still one wish to stop: "छोड़ो, रहने दो".
_STOP_RE = re.compile(rf"^\s*{_STOP}(?:[\s,।]+{_STOP})*\s*[.!?।]*\s*$", flags=re.IGNORECASE)

_PLAIN_YES_RE = re.compile(
    r"^\s*(?:yes|yeah|yep|ok|okay|sure|haan|han|haa|ji|ji\s+haan|theek\s+hai|confirm|confirm\s+it|confirm\s+kar\s+do|pakka|approve|save\s+it|save\s+kar\s+do|हाँ|हां|जी\s*हाँ|ठीक\s*है|कन्फर्म|कंफर्म)\s*[.!?।]*\s*$",
    flags=re.IGNORECASE,
)

# Check if text is a compound `safe_nav` clause we may safely run
_SAFE_NAV_TARGETS = (
    (("billing", "bill screen", "new bill", "naya bill", "बिलिंग"), "billing", "nav.billing", ["owner", "staff"], "Open Billing", "Billing kholein", "बिलिंग खोलें"),
    (("inventory", "products", "product list", "maal", "stock", "स्टॉक", "माल"), "maal", "nav.maal", ["owner", "staff"], "Open Inventory", "Maal kholein", "माल खोलें"),
    (("customer credit", "credit ledger", "khata", "udhaar register", "खाता"), "daybook", "nav.khata", ["owner", "staff"], "Open Customer Credit", "Khata kholein", "खाता खोलें"),
    (("reports", "hisaab", "hisab", "analytics", "insights", "हिसाब"), "insights", "nav.insights", ["owner", "staff"], "Open Reports", "Hisaab kholein", "हिसाब खोलें"),
    (("settings", "सेटिंग्स", "सेटिंग"), "settings", "nav.settings", ["owner"], "Open Settings", "Settings kholein", "सेटिंग्स खोलें"),
    (("dashboard", "home", "होम", "डैशबोर्ड"), "dashboard", "nav.dashboard", ["owner", "staff"], "Open Home", "Home kholein", "होम खोलें"),
    (("purchases", "purchase", "maal aaya", "खरीद"), "maal", "nav.maal", ["owner", "staff"], "Open Purchases", "Khareed kholein", "खरीद खोलें"),
    (("suppliers", "supplier", "सप्लायर"), "maal", "nav.maal", ["owner", "staff"], "Open Suppliers", "Suppliers kholein", "सप्लायर खोलें"),
)


def _msg(lang: LangCode, en: str, hi: str, hinglish: str) -> str:
    return en if lang == "en" else hi if lang == "hi" else hinglish


def _normalize_text(text: str, assistant_name: str) -> Tuple[str, str, bool]:
    stripped, prefix_stripped = strip_assistant_prefix(text, assistant_name)
    # A new line starts a new item: "2 maggi / 3 kilo maida" must not become "2 maggi 3 kilo maida".
    raw = join_digit_groups(re.sub(r"\s+", " ", re.sub(r"[,\s]*[\r\n]+\s*", " , ", stripped.strip())).strip())
    hi = normalize_devanagari_text(raw)
    clean = strip_conversational_fillers(hi)
    phon = normalize_phonetic_tokens(clean)
    norm = (phon or hi or raw).lower().strip()
    norm = re.sub(r"\bbiling\b", "billing", norm)
    return raw, norm, prefix_stripped


def _make_nav_cmd(
    req_id: str, op_id: str, src: InputSource, lang: LangCode, ctx_ver: int,
    screen: str, target_id: str, roles: List[str], label_en: str, label_hl: str, label_hi: str,
    note: str = "", tab: Optional[str] = None,
) -> AssistantCommand:
    payload: Dict[str, Any] = {"screen": screen}
    if tab:
        payload["tab"] = tab
    return AssistantCommand(
        request_id=req_id,
        operation_id=op_id,
        input_source=src,
        language=lang,
        normalized_intent="switch_screen",
        command_class=CommandClass.NAVIGATION,
        risk_category=RiskCategory.SAFE_READ_NAV,
        status=ExecutionStatus.UNDERSTOOD,
        selected_action=target_id,
        arguments=payload,
        required_roles=roles,
        requires_confirmation=False,
        spoken_confirm_allowed=False,
        confirmation_mode="none",
        allow_ai_fallback=False,
        context_version=ctx_ver,
        message=note or _msg(lang, f"{label_en}.", f"{label_hi}।", f"{label_hl}."),
        legacy_payload={
            "intent_type": "CONTROL",
            "sub_intent": "switch_screen",
            "target_screen": screen,
            "target_id": target_id,
            "risk": "safe_read_nav",
            "ui_plan": [{
                "target_id": target_id,
                "action": "click",
                "risk": "safe_read_nav",
                "allowed_roles": roles,
                "label": label_en,
                "hinglish_label": label_hl,
                "payload": payload,
            }],
        },
    )


def _match_safe_nav_clause(clause: str) -> Optional[Tuple[str, str, List[str], str, str, str, Optional[str]]]:
    cl = clause.lower().strip()
    if not any(v in cl for v in ("open", "go to", "show", "kholo", "khol", "jao", "dikhao", "chalo", "खोलो", "दिखाओ")):
        return None
    for kws, screen, tid, roles, len_, lhl, lhi in _SAFE_NAV_TARGETS:
        if any(re.search(rf"\b{re.escape(k)}\b", cl) if k.isascii() else (k in clause) for k in kws):
            tab = {"daybook": "khata", "Open Purchases": "purchase", "Open Suppliers": "suppliers"}.get(screen if screen == "daybook" else len_)
            return screen, tid, roles, len_, lhl, lhi, tab
    return None


def _build_pref_cmd(
    req_id: str, op_id: str, src: InputSource, lang: LangCode, ctx_ver: int,
    sub_intent: str, target_id: str, payload: Dict[str, Any],
    label_en: str, label_hl: str, label_hi: str,
) -> AssistantCommand:
    return AssistantCommand(
        request_id=req_id,
        operation_id=op_id,
        input_source=src,
        language=lang,
        normalized_intent=sub_intent,
        command_class=CommandClass.SETTINGS_CHANGE,
        risk_category=RiskCategory.DRAFT_OR_UI,
        status=ExecutionStatus.UNDERSTOOD,
        selected_action=target_id,
        arguments=payload,
        required_roles=["owner", "staff"],
        requires_confirmation=False,
        allow_ai_fallback=False,
        context_version=ctx_ver,
        message=_msg(lang, label_en, label_hi, label_hl),
        legacy_payload={
            "intent_type": "CONTROL",
            "sub_intent": sub_intent,
            "target_id": target_id,
            "risk": "safe_read_nav",
            "ui_plan": [{
                "target_id": target_id,
                "action": "click",
                "risk": "safe_read_nav",
                "allowed_roles": ["owner", "staff"],
                "label": label_en,
                "hinglish_label": label_hl,
                "payload": payload,
            }],
        },
    )


def _detect_pref_command(ql: str, raw: str) -> Optional[Tuple[str, str, Dict[str, Any], str, str, str]]:
    if re.search(r"\b(?:switch|change(?:\s+language)?|set(?:\s+language)?)\s+(?:to\s+)?english\b|\benglish\s+(?:karo|kar\s+do|lagao|mode)\b", ql):
        return "switch_language", "lang.en", {"lang": "en"}, "Switched language to English.", "Language English kar di.", "भाषा अंग्रेज़ी कर दी।"
    if re.search(r"\b(?:switch|change(?:\s+language)?|set(?:\s+language)?)\s+(?:to\s+)?hindi\b|\bhindi\s+(?:karo|kar\s+do|lagao|mode)\b", ql):
        return "switch_language", "lang.hi", {"lang": "hi"}, "Switched language to Hindi.", "Language Hindi kar di.", "भाषा हिंदी कर दी।"
    if re.search(r"\b(?:switch|change(?:\s+language)?|set(?:\s+language)?)\s+(?:to\s+)?hinglish\b|\bhinglish\s+(?:karo|kar\s+do|lagao|mode)\b", ql):
        return "switch_language", "lang.hinglish", {"lang": "hinglish"}, "Switched language to Hinglish.", "Language Hinglish kar di.", "भाषा हिंग्लिश कर दी।"
    if re.search(r"\b(?:turn\s+on\s+)?dark\s+mode\b|\bdark\s+theme\b|\bdark\s+karo\b", ql):
        return "set_theme", "theme.dark", {"theme": "dark"}, "Turned on dark mode.", "Dark mode chalu kar diya.", "डार्क मोड चालू कर दिया।"
    if re.search(r"\b(?:turn\s+on\s+)?light\s+mode\b|\blight\s+theme\b|\blight\s+karo\b", ql):
        return "set_theme", "theme.light", {"theme": "light"}, "Turned on light mode.", "Light mode chalu kar diya.", "लाइट मोड चालू कर दिया।"
    if re.search(r"\b(?:increase|bigger|large)\s+(?:text|font)(?:\s+size)?\b|\bbada\s+text\b|\bfont\s+bada\b", ql):
        return "set_font_scale", "font.large", {"scale": "large"}, "Increased text size.", "Text size bada kar diya.", "अक्षर बड़े कर दिए।"
    if re.search(r"\b(?:use\s+)?simple\s+mode\b|\bsimple\s+home\b|\baasaan\s+mode\b", ql):
        return "set_home_mode", "home.mode.simple", {"home_mode": "simple"}, "Switched to Simple mode.", "Simple mode lagaya.", "सिंपल मोड लगा दिया।"
    if re.search(r"\b(?:use\s+)?(?:detailed|professional|pro)\s+mode\b|\bdetailed\s+home\b", ql):
        return "set_home_mode", "home.mode.detailed", {"home_mode": "detailed"}, "Switched to Detailed mode.", "Detailed mode lagaya.", "डिटेल्ड मोड लगा दिया।"
    return None


_DAY_TOOLS: Dict[str, Tuple[str, Dict[str, Any]]] = {
    "today": ("get_today_summary", {"metric": "all"}),
    "yesterday": ("get_yesterday_sales", {}),
    "tomorrow": ("get_sales_forecast", {"horizon": 1, "start_from_tomorrow": True}),
}


def _match_business_tool(ql: str, raw: str) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Match deterministic prediction & business questions to allowlisted tools BEFORE generic NL2SQL."""
    # Prediction / forecast questions
    looks_back = bool(re.search(r"\b(?:ago|last|past|previous|pichh?le|beete)\b", ql))
    if re.search(r"\b(?:how\s+reliable|how\s+accurate|reliability|accuracy|kitna\s+bharosa|kitna\s+sahi|model\s+error|mae|wape|why\s+is\s+this\s+product\s+recommended)\b", ql):
        return "get_forecast_evaluation", {"horizon": 7}

    if phrasing.asks_running_out(ql):
        return "get_low_stock_products", {}
    if phrasing.asks_what_to_order(ql):
        return "get_product_demand", {"focus": "reorder"}
    if phrasing.asks_cash_in_drawer(ql):
        return "get_today_summary", {"metric": "cash"}
    day = phrasing.sales_day(ql)
    if day in _DAY_TOOLS:
        return _DAY_TOOLS[day]
    earlier = phrasing.past_sales_date(ql, date.today())
    if earlier and earlier[0]:
        return "get_sales_on_date", {"business_date": earlier[0].isoformat()}
    if re.search(r"\b(?:kisne|kis\s+kis\s+ne|who)\b.*\b(?:nahi\s+(?:diy[ae]|chukay[ae])|not\s+paid|hasn'?t\s+paid|owes?)\b|\budhaar\s+(?:sabse\s+zyada\s+)?(?:kiska|kis\s+par|kispe|kiske)\b", ql):
        return "get_outstanding_credit", {}

    if re.search(r"\b(?:tomorrow|kal)\b", ql) and re.search(r"\b(?:expected|forecast|predict|prediction|umeed|ho\s+sakti|hone\s+ki|andaza|kitni\s+bikri\s+ho)\b", ql):
        return "get_sales_forecast", {"horizon": 1, "start_from_tomorrow": True}
    if ("कल" in raw) and any(k in raw for k in ("उम्मीद", "अनुमान", "अंदाज़ा", "हो सकती", "होगी")):
        return "get_sales_forecast", {"horizon": 1, "start_from_tomorrow": True}

    if re.search(r"\b(?:30[\s-]*day|next\s+30\s+days|agle\s+30\s+din|next\s+month\s+forecast)\b", ql) and re.search(r"\b(?:forecast|predict|prediction|expected|sales|bikri|andaza)\b", ql):
        return "get_sales_forecast", {"horizon": 30, "start_from_tomorrow": True}
    if re.search(r"\b(?:14[\s-]*day|next\s+14\s+days|agle\s+14\s+din|two\s+weeks?)\b", ql) and not looks_back and re.search(r"\b(?:forecast|predict|prediction|expected|sales|bikri|andaza)\b", ql):
        return "get_sales_forecast", {"horizon": 14, "start_from_tomorrow": True}
    if re.search(r"\b(?:next\s+week|is\s+hafte|agle\s+hafte|7[\s-]*day|next\s+7\s+days)\b", ql) and re.search(r"\b(?:forecast|predict|prediction|expected|sales|bikri|andaza)\b", ql):
        return "get_sales_forecast", {"horizon": 7, "start_from_tomorrow": True}

    # Product demand & inventory intelligence
    if re.search(r"\b(?:run\s+out|khatam\s+ho\s+sakte|stock\s*out|may\s+finish)\b", ql):
        return "get_product_demand", {"focus": "runout"}
    if re.search(r"\b(?:reorder|what\s+should\s+i\s+order|order\s+karna|kya\s+mangwayein|purchase\s+list)\b", ql):
        return "get_product_demand", {"focus": "reorder"}
    if re.search(r"\b(?:increasing\s+demand|rising\s+demand|badhti\s+demand|zyada\s+bik\s+raha)\b", ql):
        return "get_product_demand", {"focus": "rising"}
    if re.search(r"\b(?:60\s+days|saath\s+din|dead\s+stock)\b", ql) and re.search(r"\b(?:not\s+sold|nahi\s+bika|idle|stock)\b", ql):
        return "get_product_demand", {"focus": "dead"}
    if re.search(r"\b(?:slow[\s-]*moving|not\s+sold\s+recently|nahi\s+bika|dheema)\b", ql):
        return "get_product_demand", {"focus": "slow"}

    # Credit ageing (>30 days) BEFORE generic pending credit
    if re.search(r"\b(?:more\s+than\s+30|over\s+30|30\+|30\s+days|30\s+din\s+se|purana\s+udhaar|overdue)\b", ql) and re.search(r"\b(?:pending|credit|udhaar|udhar|baaki|due|outstanding|money)\b", ql):
        return "get_credit_ageing", {}

    if re.search(r"\b(?:pending\s+payments?|outstanding\s+credit|customers?\s+(?:have|with)\s+pending|kitna\s+udhaar|kiska\s+udhaar|udhaar\s+baaki|total\s+udhaar)\b", ql):
        return "get_outstanding_credit", {}

    # Low stock
    if re.search(r"\b(?:low[\s-]*(?:in\s+)?stock|out\s+of\s+stock|kaunsa\s+maal\s+khatam|kam\s+stock)\b", ql):
        return "get_low_stock_products", {}

    if re.fullmatch(r"aaj(?: ka)? hisa{1,2}b(?: batao| dikhao)?", ql):
        return "get_today_summary", {"metric": "all"}
    if re.search(r"\b(?:today|aaj)\b", ql) and re.search(r"\b(?:profit|munafa|kamai)\b", ql) and not re.search(r"\b(?:kal|yesterday|week|month|last|compare|vs)\b", ql):
        return "get_owner_profit", {"days": 1}

    # Owner-only profit
    if re.search(r"\b(?:profit|munafa|margin|gross\s+profit|kamai)\b", ql) and re.search(r"\b(?:month|mahine|this|last|my|kitna|what|show|batao|dikhao)\b", ql):
        days = 7 if "week" in ql or "haft" in ql else 30
        return "get_owner_profit", {"days": days}

    # Yesterday / last week / top products / today
    if re.search(r"\b(?:yesterday|beete\s+kal|kal\s+ki\s+bikri\s+hui|kal\s+kitni\s+bikri\s+hui|kal\s+ka\s+galla)\b", ql) and not re.search(r"\d", ql) or ("कल" in raw and any(k in raw for k in ("हुई", "था", "थी", "बिका"))):
        return "get_yesterday_sales", {}
    if re.search(r"\b(?:last\s+week|pichle\s+hafte|pichhle\s+hafte|7\s+days\s+sales)\b", ql) and re.search(r"\b(?:sales|bikri|revenue|show|batao|dikhao)\b", ql):
        return "get_last_week_sales", {}
    if re.search(r"\b(?:top|best[\s-]*selling|sabse\s+zyada)\b", ql) and re.search(r"\b(?:product|products|item|items|bika|bikne|selling)\b", ql):
        m = re.search(r"\b(\d+|one|two|three|four|five|ten)\b", ql)
        word_map = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10}
        lim = int(m.group(1)) if (m and m.group(1).isdigit()) else word_map.get(m.group(1), 5) if m else 5
        return "get_top_products", {"limit": min(10, lim), "days": 30}
    if re.search(r"\b(?:how\s+many\s+bills|kitne\s+bill|bill\s+count)\b", ql) and re.search(r"\b(?:today|aaj)\b", ql):
        return "get_today_summary", {"metric": "bills"}
    if re.search(r"\b(?:cash\s+(?:is\s+)?in\s+(?:the\s+)?drawer|galla|galle\s+mein)\b", ql):
        return "get_today_summary", {"metric": "cash"}
    if re.search(r"\b(?:how\s+much\s+did\s+i\s+sell\s+today|today'?s?\s+sales?|aaj\s+kitni\s+bikri|aaj\s+ki\s+bikri|aaj\s+ki\s+sale)\b", ql):
        return "get_today_summary", {"metric": "all"}
    if re.search(r"\b(?:business\s+insights?|recommendations?|what\s+should\s+i\s+focus|aaj\s+kya\s+dhyan)\b", ql):
        return "get_business_insights", {}
    return None


def _is_ambiguous_kal(ql: str, raw: str) -> bool:
    """Detect bare ambiguous 'kal ki bikri' / 'कल की बिक्री' with neither past nor future marker."""
    has_kal = bool(re.search(r"\bkal\b", ql)) or ("कल" in raw)
    if not has_kal:
        return False
    if re.fullmatch(r"kal(?: ka)? hisa{1,2}b(?: batao| dikhao)?", ql):
        return True
    has_sales = bool(re.search(r"\b(?:bikri|sale|sales|galla|business|dhandha)\b", ql)) or ("बिक्री" in raw)
    if not has_sales:
        return False
    has_past = phrasing.day_of(ql) == "yesterday" or bool(re.search(r"\bthe\b", ql)) or any(k in raw for k in ("हुई", "था", "थी", "बिका"))
    has_future = phrasing.day_of(ql) in ("today", "tomorrow") or bool(re.search(r"\bhone\b", ql)) or any(k in raw for k in ("होगी", "उम्मीद", "अनुमान", "अंदाज़ा", "हो सकती"))
    return not has_past and not has_future


def _is_forecast_plus_order_list(ql: str, raw: str) -> bool:
    has_fc = bool(re.search(r"\b(?:forecast|predict|prediction|expected|umeed|andaza)\b", ql)) or any(k in raw for k in ("अनुमान", "अंदाज़ा", "उम्मीद"))
    has_order = bool(re.search(r"\b(?:order\s+list|purchase\s+list|reorder\s+list|khareed\s+list|order\s+bana)\b", ql)) or any(k in raw for k in ("ऑर्डर लिस्ट", "खरीद सूची"))
    return has_fc and has_order


def _is_followup_fastest(ql: str, raw: str) -> bool:
    has_ref = bool(re.search(r"\b(?:those|them|these|unmein|unme|inmein|inme|of\s+these|of\s+those)\b", ql)) or any(k in raw for k in ("उनमें", "इनमें", "उनमे"))
    has_fast = bool(re.search(r"\b(?:fastest|fast[\s-]*selling|sell\s+fastest|most\s+sold|tez|sabse\s+tez|sabse\s+zyada|sabse\s+zyaada|zyada\s+bikta)\b", ql)) or any(k in raw for k in ("तेज़", "तेज"))
    return has_ref and has_fast


def _is_purchase_list_request(ql: str, raw: str) -> bool:
    return bool(re.search(r"\b(?:make|prepare|create|build|show)?\s*(?:a\s+)?(?:purchase|order|reorder|khareed)\s+list\b", ql)) or any(k in raw for k in ("खरीद सूची", "ऑर्डर लिस्ट"))


def _is_remove_last_draft_item(ql: str, raw: str) -> bool:
    return bool(re.search(r"\b(?:remove|delete|hatao|hata\s+do)\s+(?:the\s+)?(?:last|aakhri|akhiri)\s*(?:one|item)?\b|\b(?:aakhri|last)\s+(?:wala\s+)?(?:hatao|hata\s+do)\b", ql)) or ("आखिरी" in raw and "हटा" in raw)


def _is_why_followup(ql: str, raw: str) -> bool:
    return bool(re.fullmatch(r"(?:why|kyun|kyu|kaise|reason|क्यों)\s*[?.।]*", ql.strip()))


def _detect_ambiguous_entity_lookup(ql: str, raw: str, services_ctx: Any) -> Optional[Tuple[str, str, List[ClarificationCandidate]]]:
    """Check live authorized DB when user specifies a product/customer ambiguously (Gap A3)."""
    ops = getattr(services_ctx, "shop_ops", None) if services_ctx is not None else None
    if ops is None:
        return None
    if re.search(r"\d", ql):
        return None  # an amount or quantity makes it a draft, which asks its own questions
    # Customer credit/lookup phrasing ("add credit for Ramesh", "Ramesh ka udhaar likho")
    m_cust = re.search(r"\b(?:add\s+credit\s+for|credit\s+for|khata\s+of|balance\s+of)\s+([a-z][a-z\s]{1,28})$", raw.strip(), flags=re.I)
    if not m_cust:
        m_cust = re.match(r"^([a-z][a-z\s]{1,25}?)\s+(?:ji\s+)?(?:ko|ke|ka)\s+(?:udhaar|udhar|khata|balance|credit)\b", ql.strip(), flags=re.I)
    if m_cust:
        q_name = m_cust.group(1).strip()
        if q_name.lower() not in ("customer", "grahak", "sabhi", "all", "total", "kitna", "kiska"):
            matches = find_matching_customers(ops, q_name, limit=5)
            if len(matches) > 1:
                return "customer", q_name, customer_candidates(matches)

    # Product lookup/add phrasing ("add tea", "find tea", "tea ka stock")
    m_prod = re.search(r"^(?:add|check|find|show\s+stock\s+for|stock\s+of|price\s+of)\s+(?:the\s+)?([a-z][a-z0-9\s]{1,28})$", raw.strip(), flags=re.I)
    if not m_prod:
        m_prod = re.match(r"^([a-z][a-z0-9\s]{1,25}?)\s+(?:ka\s+stock|ki\s+price|ka\s+rate)\b", ql.strip(), flags=re.I)
    if m_prod:
        q_prod = m_prod.group(1).strip()
        if q_prod.lower() not in ("inventory", "products", "product", "customer", "billing", "reports", "item", "items", "low stock", "all"):
            matches = find_matching_products(ops, q_prod, limit=5)
            if len(matches) > 1:
                return "product", q_prod, product_candidates(matches)
    return None


def _detect_draft_correction(ql: str, raw: str) -> Optional[Dict[str, Any]]:
    ql_num = normalize_indian_numbers_and_units(ql)
    # "Theek hai, 1250 kar do": the agreeing words name no item.
    ql_num = re.sub(r"^(?:theek|thik)\s+hai\W*\s*|^(?:ok|okay|haan|accha|acha|chalo)\W+\s*", "", ql_num)
    line = phrasing.line_change(ql_num)
    if line and ("line" in line or "item" in line or "amount" in line):
        if "amount" in line:
            return {"op": "set_quantity", "quantity": line["amount"]}
        where = {k: line[k] for k in ("line", "item") if k in line}
        return {"op": "remove_item", **where} if line.get("remove") else {"op": "set_quantity", "quantity": line["quantity"], **where}
    fix = phrasing.correction(ql_num)
    if fix:
        return {"op": "set_quantity", "quantity": fix["to"], **({"from_quantity": fix["from"]} if "from" in fix else {})}
    m_qty = re.search(r"\b(?:actually\s+)?(?:make\s+(?:it|that)|change\s+(?:qty|quantity)\s+to|set\s+(?:qty|quantity)\s+to)\s+(\d+(?:\.\d+)?)(?:\s*(?:packets?|pack|kg|kilo|pcs|pieces?|litres?|ltr))?\b", ql_num)
    if m_qty:
        return {"op": "set_quantity", "quantity": float(m_qty.group(1))}
    if line:
        return {"op": "set_quantity", "quantity": line["quantity"]}
    m_rem = re.search(r"\b(?:remove|hatao|hata\s+do)\s+([a-z][a-z0-9\s]{1,25})$", ql_num)
    if m_rem and m_rem.group(1).strip() not in ("it", "this", "that", "bill", "entry", "cart"):
        return {"op": "remove_item", "item": m_rem.group(1).strip()}
    m_rem_sov = re.match(r"^([a-z][a-z0-9\s]{1,25}?)\s+(?:hatao|hata\s+do|remove\s+karo)$", ql_num)
    if m_rem_sov and m_rem_sov.group(1).strip() not in ("it", "this", "that", "bill", "entry", "cart", "pichli entry"):
        return {"op": "remove_item", "item": m_rem_sov.group(1).strip()}
    m_pay = re.search(r"\b(?:change\s+)?payment\s+(?:to|mode)\s+(cash|upi|card|credit|udhaar)\b", ql_num)
    if m_pay:
        return {"op": "set_payment", "payment_mode": "udhaar" if m_pay.group(1) == "credit" else m_pay.group(1)}
    m_cust = re.search(r"\bchange\s+customer\s+to\s+([a-z][a-z\s]{1,30})$", raw, flags=re.IGNORECASE)
    if m_cust:
        return {"op": "set_customer", "customer": m_cust.group(1).strip().title()}
    m_sw = re.match(r"^([a-z][a-z\s]{1,20})\s+nahi\s+([a-z][a-z\s]{1,20})$", ql_num)
    side = {w: t for t, words in (("debit", "udhaar udhar baki baaki debit"), ("credit", "jama vasooli payment")) for w in words.split()}
    if m_sw and {side.get(m_sw.group(1).strip()), side.get(m_sw.group(2).strip())} == {"debit", "credit"}:
        return {"entry_type": side[m_sw.group(2).strip()]}  # "udhaar nahi, jama": which way the money went, not a name
    if m_sw:
        return {"op": "replace_party", "replace_from": m_sw.group(1).strip().title(), "replace_to": m_sw.group(2).strip().title()}
    someone = phrasing.other_customer(raw if re.match(r"^[\x00-\x7f]+$", raw) else ql)
    if someone:
        return {"op": "set_customer", "customer": someone.title(), "guessed": True}
    return None


class AssistantCommandService(DraftingMixin):
    """Unified command processing service shared across typed, microphone, wake_word, and shortcut inputs."""

    def __init__(
        self,
        context_store: Optional[AssistantContextStore] = None,
        tool_registry: Optional[ToolRegistry] = None,
    ) -> None:
        self.context = context_store or AssistantContextStore()
        self.tools = tool_registry or DEFAULT_TOOL_REGISTRY

    def process(
        self,
        text: str,
        role: str,
        input_source: str = "typed",
        lang: str = "en",
        session_id: str = "default",
        shop_id: str = "default",
        assistant_name: str = "Sarthi",
        voice_confirm_max_rupees: float = 500.0,
        services_ctx: Any = None,
        operation_id: Optional[str] = None,
    ) -> AssistantCommand:
        req_id = new_id("req")
        src = normalize_input_source(input_source)
        lk = normalize_lang(lang)
        safe_role = "owner" if role == "owner" else "staff"
        safe_shop = (shop_id or "default").strip()[:64] or "default"
        raw_input = str(text or "").strip()

        if not raw_input or len(raw_input) > 500:
            return AssistantCommand(
                request_id=req_id, operation_id=operation_id or new_id("op"),
                input_source=src, language=lk, normalized_intent="invalid_input",
                command_class=CommandClass.UNSUPPORTED, risk_category=RiskCategory.SAFE_READ_NAV,
                status=ExecutionStatus.FAILED, allow_ai_fallback=False,
                error_code=ErrorCode.INVALID_INPUT,
                message=localized_error(ErrorCode.INVALID_INPUT, lk),
                legacy_payload={"intent_type": "UNKNOWN", "sub_intent": "invalid_input"},
            )

        if services_ctx is not None and _TAKEN_BACK.search(raw_input):
            # Before anything else reads it: "make it 3" is part of this order, not a change to an open one.
            raw_input = services_ctx.shop_ops.settled(raw_input) or raw_input
        raw, ql, prefix_stripped = _normalize_text(raw_input, assistant_name)
        said = normalize_devanagari_text(raw).lower().replace("’", "'")  # roman letters, nothing dropped

        # 1. Emergency stop / cancellation (ALWAYS immediate, never blocked, never sent to Gemini)
        asked = self.context.get_clarification(session_id, safe_role, shop_id=safe_shop)
        if _STOP_RE.match(raw) or _STOP_RE.match(ql) or phrasing.says_stop(said, asking=asked is not None):
            info = self.context.cancel_all(session_id, safe_role, shop_id=safe_shop)
            if info["already_completed"]:
                msg = _msg(lk, "Stopped. The previous action had already finished.", "रुक गया। पिछला काम पहले ही पूरा हो चुका था।", "Ruk gaya. Pichhla kaam pehle hi poora ho chuka tha.")
            elif info["had_pending_confirmation"] or info["had_pending_clarification"] or info["cancelled_operation_id"]:
                msg = _msg(lk, "Stopped before saving. Nothing was changed.", "सेव होने से पहले रोक दिया। कुछ बदला नहीं गया।", "Save hone se pehle rok diya. Kuch badla nahi gaya.")
            else:
                msg = _msg(lk, "Nothing active to cancel right now.", "अभी रद्द करने के लिए कुछ चालू नहीं है।", "Abhi cancel karne ke liye kuch chalu nahi hai.")
            return AssistantCommand(
                request_id=req_id, operation_id=info["cancelled_operation_id"] or new_id("op"),
                input_source=src, language=lk, normalized_intent="cancel_pending",
                command_class=CommandClass.CANCELLATION, risk_category=RiskCategory.SAFE_READ_NAV,
                status=ExecutionStatus.CANCELLED, cancelled=True, allow_ai_fallback=False,
                context_version=info["context_version"], message=msg,
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "cancel_pending", "clean_text": raw, "prefix_stripped": prefix_stripped},
            )

        op_id, ctx_ver = self.context.begin_operation(session_id, safe_role, operation_id=operation_id, shop_id=safe_shop)

        base = {"request_id": req_id, "operation_id": op_id, "input_source": src, "language": lk, "context_version": ctx_ver}
        who = (session_id, safe_role, safe_shop)
        if self.context.is_cancelled(session_id, safe_role, op_id, shop_id=safe_shop):
            return AssistantCommand(
                **base, normalized_intent="cancel_pending", command_class=CommandClass.CANCELLATION, risk_category=RiskCategory.SAFE_READ_NAV,
                status=ExecutionStatus.CANCELLED, cancelled=True, allow_ai_fallback=False,
                message=_msg(lk, "Stopped. Nothing was changed.", "रोक दिया। कुछ बदला नहीं गया।", "Rok diya. Kuch badla nahi gaya."),
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "cancel_pending"},
            )

        # 2. Pending clarification resolution (amount correction before choice, then ordinals / name)
        if asked is not None and phrasing.says_keep(said):
            return self._ask_again(base, asked)
        if asked is not None:
            amt_corr = self._try_clarification_amount_correction(base, who, asked, raw_input)
            if amt_corr is not None:
                return amt_corr
        if services_ctx is not None:
            fixed = self._try_person_or_mode(base, who, asked, raw_input, services_ctx)
            for attempt in (self._try_quantity_reply, self._try_none_of_these, self._try_other_product):
                fixed = fixed or attempt(base, who, asked, raw_input, services_ctx)
            if fixed is not None:
                return fixed
        chosen_clar = self.context.resolve_clarification(session_id, safe_role, raw_input, shop_id=safe_shop)
        if chosen_clar is not None:
            resolved_tool = chosen_clar.payload.get("tool_name")
            if resolved_tool and services_ctx is not None:
                return self._run_tool_cmd(req_id, op_id, src, lk, safe_role, session_id, safe_shop, ctx_ver, raw_input, resolved_tool, chosen_clar.payload.get("args") or {}, services_ctx)
            # Recheck live existence for DB-backed product/customer clarifications (Gap A3)
            if services_ctx is not None and ("product_id" in chosen_clar.payload or "customer_id" in chosen_clar.payload):
                exists, _why = verify_entity_exists(getattr(services_ctx, "shop_ops", None), chosen_clar.payload)
                if not exists:
                    return AssistantCommand(
                        request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                        normalized_intent="clarification_stale", command_class=CommandClass.CLARIFICATION,
                        risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.FAILED,
                        allow_ai_fallback=False, context_version=ctx_ver,
                        error_code=ErrorCode.STALE_DRAFT,
                        message=localized_error(ErrorCode.STALE_DRAFT, lk),
                        legacy_payload={"intent_type": "CONTROL", "sub_intent": "clarification_stale"},
                    )
            if asked and asked.resume and services_ctx is not None:
                return self._carry_on(base, who, asked.resume, chosen_clar, services_ctx)
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="clarification_resolved", command_class=CommandClass.CLARIFICATION,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.SUCCEEDED,
                selected_action=chosen_clar.stable_id, arguments=chosen_clar.payload,
                allow_ai_fallback=False, context_version=ctx_ver,
                message=_msg(lk, f"Selected: {chosen_clar.label}.", f"चुना गया: {chosen_clar.label}।", f"Chuna gaya: {chosen_clar.label}."),
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "clarification_resolved", "selected": chosen_clar.to_dict()},
            )

        still_asking = self.context.get_clarification(session_id, safe_role, shop_id=safe_shop)
        if still_asking is not None:
            return self._ask_again(base, still_asking)

        # 3. Quoted commands — never execute reported speech!
        if _QUOTED_CMD_RE.search(raw_input) or phrasing.quotes_a_command(raw_input) or phrasing.quotes_a_command(said):
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="quoted_command_ignored", command_class=CommandClass.UNSUPPORTED,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.SUCCEEDED,
                allow_ai_fallback=False, context_version=ctx_ver,
                error_code=ErrorCode.NEGATED_COMMAND,
                message=_msg(lk, "That sounded like a quoted sentence, so I did not run it as a command.", "यह किसी की कही बात लगी, इसलिए मैंने इसे कमांड की तरह नहीं चलाया।", "Yeh quoted baat lagi, isliye maine ise command ki tarah nahi chalaya."),
                legacy_payload={"intent_type": "UNKNOWN", "sub_intent": "quoted_ignored"},
            )

        # 4. How-to / hypothetical questions — guide only, NEVER mutate!
        if phrasing.is_how_to(said):
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="help_guidance", command_class=CommandClass.READ,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.SUCCEEDED,
                allow_ai_fallback=False, context_version=ctx_ver,
                message=_msg(lk, *phrasing.help_text(said)),
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "help_guidance"},
            )

        # 5. Contrastive corrections ("Don't add sugar, add tea instead" / "I said open inventory, not billing")
        m_c1 = _CONTRAST_RE_1.match(raw_input.strip())
        if m_c1:
            positive_clause = m_c1.group(2).strip()
            nav = _match_safe_nav_clause(positive_clause)
            if nav:
                return _make_nav_cmd(req_id, op_id, src, lk, ctx_ver, *nav[:6], tab=nav[6])
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="contrastive_draft_edit", command_class=CommandClass.EDIT_DRAFT,
                risk_category=RiskCategory.DRAFT_OR_UI, status=ExecutionStatus.NEEDS_CLARIFICATION,
                arguments={"skip_clause": m_c1.group(1).strip(), "apply_clause": positive_clause},
                allow_ai_fallback=False, context_version=ctx_ver,
                message=_msg(
                    lk,
                    f"I left out \"{m_c1.group(1).strip()}\" and changed nothing yet. Now say just: {positive_clause}",
                    f"\"{m_c1.group(1).strip()}\" नहीं किया, और अभी कुछ नहीं बदला। अब सिर्फ़ यह बोलें: {positive_clause}",
                    f"\"{m_c1.group(1).strip()}\" nahi kiya, aur abhi kuch nahi badla. Ab sirf yeh bolein: {positive_clause}",
                ),
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "contrastive_edit"},
            )
        m_c2 = _CONTRAST_RE_2.match(raw_input.strip())
        if m_c2:
            positive_clause = m_c2.group(1).strip()
            nav = _match_safe_nav_clause(positive_clause)
            if nav:
                return _make_nav_cmd(req_id, op_id, src, lk, ctx_ver, *nav[:6], tab=nav[6])

        # 6. Scoped negation & compound ("Billing kholo, lekin bill save mat karna")
        if phrasing.is_negated(said):
            rest = phrasing.allowed_clause(said)
            nav = _match_safe_nav_clause(rest[0]) if rest else None
            if nav:
                if safe_role not in nav[2]:
                    return self._refuse(base, nav[1], nav[2])
                note = _msg(
                    lk,
                    f"{nav[3]}. I did not run the part you said not to.",
                    f"{nav[5]}। जिस काम को मना किया, वह नहीं किया।",
                    f"{nav[4]}. Jis kaam ko mana kiya, woh nahi kiya.",
                )
                return _make_nav_cmd(req_id, op_id, src, lk, ctx_ver, *nav[:6], note=note, tab=nav[6])
            if rest and not rest[1]:
                # A question, or a draft that only a click can save, may still go ahead.
                out = self.process(
                    rest[0], role, input_source=input_source, lang=lang, session_id=session_id, shop_id=shop_id,
                    assistant_name=assistant_name, voice_confirm_max_rupees=voice_confirm_max_rupees,
                    services_ctx=services_ctx, operation_id=op_id,
                )
                useful = out.command_class in (CommandClass.READ, CommandClass.CLARIFICATION) or out.normalized_intent in ("write_bill", "write_khata")
                if useful and out.status != ExecutionStatus.FAILED:
                    return out
            open_draft = self.context.get_draft(session_id, safe_role, shop_id=safe_shop)
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="negated_command", command_class=CommandClass.CANCELLATION,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.CANCELLED,
                cancelled=True, allow_ai_fallback=False, context_version=ctx_ver,
                error_code=ErrorCode.NEGATED_COMMAND,
                message=_msg(
                    lk, "Okay, not saved. Your entry is still open.", "ठीक है, सेव नहीं किया। आपकी एंट्री खुली है।",
                    "Theek hai, save nahi kiya. Aapki entry khuli hai.",
                ) if open_draft else localized_error(ErrorCode.NEGATED_COMMAND, lk),
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "negated_command", "clean_text": raw},
            )

        # 6b. This program keeps records. It cannot move money, and an answer with sales totals would hide that.
        if phrasing.asks_to_send_money(normalize_indian_numbers_and_units(normalize_hinglish_spoken_numbers(said))):
            return AssistantCommand(
                **base, normalized_intent="cannot_send_money", command_class=CommandClass.UNSUPPORTED, risk_category=RiskCategory.SAFE_READ_NAV,
                status=ExecutionStatus.SUCCEEDED, allow_ai_fallback=False,
                message=_msg(
                    lk, "I cannot send or transfer money, so nothing was sent. Pay from your own UPI or bank app. After paying, you can record it in the daybook.",
                    "मैं पैसे भेज या ट्रांसफर नहीं कर सकता, इसलिए कुछ नहीं भेजा। अपने UPI या बैंक ऐप से दें। देने के बाद उसे रोज़नामचे में लिख सकते हैं।",
                    "Main paise bhej ya transfer nahi kar sakta, isliye kuch nahi bheja. Apne UPI ya bank app se dein. Dene ke baad use daybook mein likh sakte hain."),
                legacy_payload={"intent_type": "UNKNOWN", "sub_intent": "cannot_send_money"},
            )

        if phrasing.paid_a_supplier(said):
            # What is owed to a supplier goes down only when the payment is saved on that supplier, so this is not a plain expense.
            nav = _match_safe_nav_clause("open suppliers")
            return _make_nav_cmd(req_id, op_id, src, lk, ctx_ver, *nav[:6], tab=nav[6], note=_msg(
                lk, "Write a payment to a supplier in Inventory, Suppliers: choose the supplier and press Record payment. Nothing is saved yet.",
                "सप्लायर को दिए पैसे माल में सप्लायर वाले हिस्से में लिखें: सप्लायर के आगे पैसा दें दबाएँ। अभी कुछ सेव नहीं हुआ।",
                "Supplier ko diye paise Maal mein Suppliers mein likhein: supplier ke aage Paisa dein dabayein. Abhi kuch save nahi hua."))

        # 7. Confirmation tokens checked strictly against BoundConfirmation & input source
        if _PLAIN_YES_RE.match(raw_input) or _PLAIN_YES_RE.match(ql):
            tok, err = self.context.validate_confirmation(session_id, safe_role, src, shop_id=safe_shop)
            if err == ErrorCode.SPOKEN_CONFIRM_FORBIDDEN:
                return AssistantCommand(
                    request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                    normalized_intent="confirm_pending", command_class=CommandClass.CONFIRMATION,
                    risk_category=RiskCategory.FINANCIAL_WRITE, status=ExecutionStatus.AWAITING_CONFIRMATION,
                    requires_confirmation=True, spoken_confirm_allowed=False,
                    confirmation_mode="click_or_enter", allow_ai_fallback=False, context_version=ctx_ver,
                    error_code=ErrorCode.SPOKEN_CONFIRM_FORBIDDEN,
                    message=localized_error(ErrorCode.SPOKEN_CONFIRM_FORBIDDEN, lk),
                    legacy_payload={"intent_type": "CONTROL", "sub_intent": "confirm_blocked", "clean_text": raw},
                )
            if tok is not None:
                return AssistantCommand(
                    request_id=req_id, operation_id=tok.operation_id, input_source=src, language=lk,
                    normalized_intent="confirm_pending", command_class=CommandClass.CONFIRMATION,
                    risk_category=RiskCategory.FINANCIAL_WRITE, status=ExecutionStatus.UNDERSTOOD,
                    selected_action=tok.target_id, arguments=tok.payload,
                    allow_ai_fallback=False, context_version=ctx_ver,
                    confirmation_token=tok.to_dict(),
                    legacy_payload={"intent_type": "CONTROL", "sub_intent": "confirm_pending", "clean_text": raw},
                )
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="confirm_pending", command_class=CommandClass.CONFIRMATION,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.FAILED,
                allow_ai_fallback=False, context_version=ctx_ver,
                message=_msg(lk, "Nothing is waiting for confirmation right now.", "अभी कन्फर्म करने के लिए कुछ बाकी नहीं है।", "Abhi confirm karne ke liye kuch baaki nahi hai."),
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "confirm_pending", "clean_text": raw},
            )

        # 8. App preference commands (EN/HI/Hinglish, dark/light, text size, home mode)
        pref = _detect_pref_command(ql, raw_input)
        if pref is not None:
            return _build_pref_cmd(req_id, op_id, src, lk, ctx_ver, *pref)

        # 9. Sales periods: "and yesterday?", "how much did that change?"
        mem = self.context.get_memory(session_id, safe_role, shop_id=safe_shop)
        if phrasing.asks_change(ql):
            named = phrasing.named_periods(ql)
            periods = named if len(named) == 2 else mem.sales_periods if not named else []
            if len(periods) != 2:
                return self._ask_what(base, _msg(
                    lk, 'Which two should I compare? For example: "difference between today and yesterday sales".',
                    'किन दो की तुलना करूँ? जैसे: "आज और कल की बिक्री में फर्क"।', 'Kin do ki tulna karoon? Jaise: "aaj aur kal ki bikri mein farak".'))
            if services_ctx is not None:
                return self._run_tool_cmd(req_id, op_id, src, lk, safe_role, session_id, safe_shop, ctx_ver, raw_input, "compare_sales_periods", {"periods": list(periods)}, services_ctx)
        next_day = phrasing.bare_day(ql)
        if next_day and not mem.sales_periods:
            return self._ask_what(base, _msg(
                lk, 'What would you like to know for that day? For example: "yesterday\'s sales".',
                'उस दिन का क्या जानना है? जैसे: "कल की बिक्री"।', 'Us din ka kya jaanna hai? Jaise: "kal ki bikri".'))
        if next_day in _DAY_TOOLS and services_ctx is not None:
            return self._run_tool_cmd(req_id, op_id, src, lk, safe_role, session_id, safe_shop, ctx_ver, raw_input, *_DAY_TOOLS[next_day], services_ctx)

        earlier = phrasing.past_sales_date(ql, date.today())
        if earlier and earlier[0] is None:
            return self._ask_what(base, _msg(
                lk, 'Which past date? For example: "sales on 3 December".',
                'कौन सी पिछली तारीख? जैसे: "3 दिसंबर की बिक्री"।', 'Kaunsi pichhli tareekh? Jaise: "3 December ki bikri".'))

        # 9a. Tense-aware `kal` disambiguation
        if next_day == "kal" or _is_ambiguous_kal(ql, raw_input):
            cands = [
                ClarificationCandidate(
                    index=1, stable_id="kal_yesterday",
                    label=_msg(lk, "Yesterday's actual sales", "बीते कल की बिक्री", "Beete kal ki bikri"),
                    kind="time_reference",
                    payload={"tool_name": "get_yesterday_sales", "args": {}, "aliases": ["yesterday", "beete kal", "past", "actual"]},
                ),
                ClarificationCandidate(
                    index=2, stable_id="kal_tomorrow",
                    label=_msg(lk, "Tomorrow's forecast", "आने वाले कल का अनुमान", "Aane wale kal ka andaza"),
                    kind="time_reference",
                    payload={"tool_name": "get_sales_forecast", "args": {"horizon": 1, "start_from_tomorrow": True}, "aliases": ["tomorrow", "aane wale kal", "future", "forecast"]},
                ),
            ]
            prompt = localized_error(ErrorCode.AMBIGUOUS_TIME_REFERENCE, lk)
            self.context.set_clarification(session_id, safe_role, "kal_tense", prompt, cands, original_text=raw_input, shop_id=safe_shop, operation_id=op_id)
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="clarify_kal_tense", command_class=CommandClass.CLARIFICATION,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.NEEDS_CLARIFICATION,
                allow_ai_fallback=False, context_version=ctx_ver,
                error_code=ErrorCode.AMBIGUOUS_TIME_REFERENCE,
                message=prompt, clarification_options=cands,
                legacy_payload={"intent_type": "READ", "sub_intent": "clarify_kal_tense", "clean_text": raw},
            )

        # 9b. Compound local multi-step plan: forecast tomorrow + low-stock unsaved order list
        if _is_forecast_plus_order_list(ql, raw_input):
            plan = BoundedPlan(
                version=1,
                steps=[
                    PlanStep(step_id="fc", tool="get_sales_forecast", args={"horizon": 1, "start_from_tomorrow": True}),
                    PlanStep(step_id="ord", tool="prepare_purchase_list_draft", args={"top_n": phrasing.top_n(ql, default=5)}),
                ],
            )
            if services_ctx is None:
                return AssistantCommand(
                    request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                    normalized_intent="forecast_and_order_list", command_class=CommandClass.PREPARE_DRAFT,
                    risk_category=RiskCategory.DRAFT_OR_UI, status=ExecutionStatus.UNDERSTOOD,
                    allow_ai_fallback=False, context_version=ctx_ver,
                    legacy_payload={"intent_type": "READ", "sub_intent": "forecast_and_order_list", "plan_steps": [s.tool for s in plan.steps]},
                )
            p_res = execute_plan(plan, services_ctx, safe_role, lk, self.context, session_id, op_id, shop_id=safe_shop)
            if p_res["last_product_ids"]:
                self.context.record_turn(
                    session_id, safe_role, raw_input, p_res["summary"], shop_id=safe_shop,
                    result_kind=p_res["last_result_kind"], product_ids=p_res["last_product_ids"],
                    measurement="reorder_draft", tool_name="prepare_purchase_list_draft",
                )
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="forecast_and_order_list", command_class=CommandClass.PREPARE_DRAFT,
                risk_category=RiskCategory.DRAFT_OR_UI, status=p_res["status_enum"],
                allow_ai_fallback=False, context_version=ctx_ver,
                cancelled=p_res["cancelled"],
                tool_name="prepare_purchase_list_draft" if p_res["draft_data"] else "get_sales_forecast",
                result_data={"plan_steps": p_res["steps"], "draft": p_res["draft_data"], "outputs": {k: v.get("data") for k, v in p_res["outputs"].items() if v.get("status") == "succeeded"}},
                message=p_res["summary"],
                legacy_payload={
                    "intent_type": "READ",
                    "sub_intent": "forecast_and_order_list",
                    "execution_status_override": p_res["execution_status"],
                    "draft_preview": p_res["draft_data"],
                },
            )

        # 9c. Conversational follow-ups powered by bounded offline memory (Checkpoint C)
        if _is_why_followup(ql, raw_input):
            if not mem.last_summary:
                return AssistantCommand(
                    request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                    normalized_intent="clarify_context", command_class=CommandClass.CLARIFICATION,
                    risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.NEEDS_CLARIFICATION,
                    allow_ai_fallback=False, context_version=ctx_ver,
                    message=_msg(lk, "Which result would you like me to explain?", "आप किस जानकारी का कारण जानना चाहते हैं?", "Aap kis cheez ka kaaran jaanna chahte hain?"),
                    legacy_payload={"intent_type": "READ", "sub_intent": "clarify_context"},
                )
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="explain_previous", command_class=CommandClass.READ,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.SUCCEEDED,
                allow_ai_fallback=False, context_version=ctx_ver,
                message=_msg(lk, f"Based on the previous check ({mem.last_measurement or 'recorded data'}): {mem.last_summary}", f"पिछली जाँच के आधार पर: {mem.last_summary}", f"Pichhli jaanch ke aadhar par: {mem.last_summary}"),
                legacy_payload={"intent_type": "READ", "sub_intent": "explain_previous"},
            )

        if _is_remove_last_draft_item(ql, raw_input):
            pl_draft = self.context.get_draft(session_id, safe_role, kind="purchase_list", shop_id=safe_shop)
            if pl_draft is not None and isinstance(pl_draft.data.get("items"), list) and pl_draft.data["items"]:
                items_copy = list(pl_draft.data["items"])
                removed = items_copy.pop()
                new_data = {**pl_draft.data, "items": items_copy, "product_ids": [x["product_id"] for x in items_copy]}
                updated, _ = self.context.set_draft(session_id, safe_role, "purchase_list", new_data, draft_id=pl_draft.draft_id, shop_id=safe_shop)
                return AssistantCommand(
                    request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                    normalized_intent="edit_purchase_list_draft", command_class=CommandClass.EDIT_DRAFT,
                    risk_category=RiskCategory.DRAFT_OR_UI, status=ExecutionStatus.SUCCEEDED,
                    allow_ai_fallback=False, context_version=ctx_ver,
                    result_data=updated.data,
                    message=_msg(
                        lk,
                        f"Removed {removed['product_name']} from the unsaved purchase list ({len(items_copy)} left).",
                        f"असहेजी खरीद सूची से {removed['product_name']} हटा दिया ({len(items_copy)} शेष)।",
                        f"Unsaved purchase list se {removed['product_name']} hata diya ({len(items_copy)} bache).",
                    ),
                    legacy_payload={"intent_type": "CONTROL", "sub_intent": "edit_purchase_list_draft", "draft_preview": updated.data},
                )

        if _is_followup_fastest(ql, raw_input):
            if not mem.last_product_ids:
                return AssistantCommand(
                    request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                    normalized_intent="clarify_context", command_class=CommandClass.CLARIFICATION,
                    risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.NEEDS_CLARIFICATION,
                    allow_ai_fallback=False, context_version=ctx_ver,
                    message=_msg(lk, "Which group of products should I compare? Ask e.g. 'Which products are low in stock?' first.", "किन उत्पादों की तुलना करूँ? पहले पूछें 'कौन से उत्पाद कम स्टॉक में हैं?'", "Kin products ko compare karoon? Pehle poochein 'Kaunsa maal khatam hai?'"),
                    legacy_payload={"intent_type": "READ", "sub_intent": "clarify_context"},
                )
            if services_ctx is not None:
                return self._run_tool_cmd(
                    req_id, op_id, src, lk, safe_role, session_id, safe_shop, ctx_ver, raw_input,
                    "rank_products_by_velocity", {"product_ids": mem.last_product_ids, "window_days": 30}, services_ctx,
                )

        keep = phrasing.previous_subset(normalize_indian_numbers_and_units(ql))
        if keep and services_ctx is not None:
            return self._first_of_previous(base, who, keep, mem, raw_input, services_ctx)

        list_of_previous = phrasing.wants_list_of_previous(ql)
        if list_of_previous and not mem.last_product_ids:
            return self._ask_what(base, _msg(
                lk, 'Which products should go on the list? Ask "Which items are about to run out?" first.',
                'लिस्ट में कौन सा माल रखूँ? पहले पूछें "कौन सा माल खत्म होने वाला है?"', 'List mein kaunsa maal rakhoon? Pehle poochein "Kaunsa maal khatam hone wala hai?"'))
        if list_of_previous or _is_purchase_list_request(ql, raw_input):
            top_n = phrasing.top_n(ql, default=3)
            args_pl: Dict[str, Any] = {"top_n": top_n}
            if mem.last_product_ids:
                args_pl["product_ids"] = mem.last_product_ids
            if services_ctx is not None:
                cmd_out = self._run_tool_cmd(
                    req_id, op_id, src, lk, safe_role, session_id, safe_shop, ctx_ver, raw_input,
                    "prepare_purchase_list_draft", args_pl, services_ctx,
                )
                if cmd_out.result_data and cmd_out.result_data.get("unsaved"):
                    self.context.set_draft(session_id, safe_role, "purchase_list", cmd_out.result_data, draft_id=cmd_out.result_data.get("draft_id"), shop_id=safe_shop)
                    cmd_out.legacy_payload["draft_preview"] = cmd_out.result_data
                return cmd_out

        # 9d. Live DB product & customer ambiguity check (Gap A3)
        amb_ent = _detect_ambiguous_entity_lookup(ql, raw_input, services_ctx)
        if amb_ent is not None:
            ent_kind, ent_q, cands = amb_ent
            prompt = _msg(
                lk,
                f"Multiple {ent_kind}s matched \"{ent_q}\". Which one do you mean?",
                f"\"{ent_q}\" से कई विकल्प मिले। आप कौन सा चाहते हैं?",
                f"\"{ent_q}\" se kai match mile. Kaun sa chahiye?",
            )
            if ent_kind == "customer":
                writes = re.search(r"\b(?:add|likh\w*|write)\b", ql)
                resume = {"kind": "khata", "legacy": self._blank_write("khata")} if writes else {"kind": "balance"}
            elif re.match(r"\s*add\b", ql):
                resume = {"kind": "bill", "legacy": self._blank_write("bill"), "state": {"items": [], "unclear": []}, "want": {"quantity": 1.0, "measure": None}, "at": 0}
            else:
                resume = {"kind": "stock"}
            self.context.set_clarification(session_id, safe_role, f"{ent_kind}_ambiguity", prompt, cands, original_text=ent_q, shop_id=safe_shop, resume=resume, operation_id=op_id)
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent=f"clarify_{ent_kind}", command_class=CommandClass.CLARIFICATION,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.NEEDS_CLARIFICATION,
                allow_ai_fallback=False, context_version=ctx_ver,
                error_code=ErrorCode.CUSTOMER_AMBIGUOUS if ent_kind == "customer" else ErrorCode.PRODUCT_NOT_FOUND,
                message=prompt, clarification_options=cands,
                legacy_payload={"intent_type": "READ", "sub_intent": f"clarify_{ent_kind}", "clean_text": raw},
            )

        # 10. Dedicated prediction & business tool matching (before generic NL2SQL!)
        tool_match = _match_business_tool(ql, raw_input)
        if tool_match is not None:
            tname, targs = tool_match
            if services_ctx is not None:
                return self._run_tool_cmd(req_id, op_id, src, lk, safe_role, session_id, safe_shop, ctx_ver, raw_input, tname, targs, services_ctx)
            pol = evaluate_policy(CommandClass.READ, RiskCategory.HIGH_RISK_OWNER if tname == "get_owner_profit" else RiskCategory.SAFE_READ_NAV, tname, safe_role, src)
            if not pol.allowed:
                return AssistantCommand(
                    request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                    normalized_intent=tname, command_class=CommandClass.READ,
                    risk_category=RiskCategory.HIGH_RISK_OWNER, status=ExecutionStatus.FAILED,
                    required_roles=pol.required_roles, allow_ai_fallback=False, context_version=ctx_ver,
                    error_code=ErrorCode.PERMISSION_REQUIRED,
                    message=localized_error(ErrorCode.PERMISSION_REQUIRED, lk),
                    tool_name=tname,
                    legacy_payload={"intent_type": "READ", "sub_intent": tname, "allowed_roles": pol.required_roles},
                )
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent=tname, command_class=CommandClass.READ,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.UNDERSTOOD,
                selected_action=tname, arguments=targs, required_roles=pol.required_roles,
                allow_ai_fallback=False, context_version=ctx_ver, tool_name=tname,
                legacy_payload={"intent_type": "READ", "sub_intent": tname, "tool_name": tname, "arguments": targs, "allowed_roles": pol.required_roles},
            )

        # 11. Draft corrections ("make it 5", "remove sugar", "change payment to UPI", "Ramesh nahi Suresh")
        dcorr = _detect_draft_correction(ql, raw_input)
        if dcorr is not None:
            active = self.context.get_draft(session_id, safe_role, shop_id=safe_shop)
            if dcorr.pop("guessed", False) and (active is None or active.kind != "khata"):
                dcorr = None  # "Verma ka khata hai" is a correction only while an entry is open
        if dcorr is not None:
            if active is None:
                return AssistantCommand(
                    request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                    normalized_intent="edit_draft", command_class=CommandClass.EDIT_DRAFT,
                    risk_category=RiskCategory.DRAFT_OR_UI, status=ExecutionStatus.NEEDS_CLARIFICATION,
                    arguments=dcorr, allow_ai_fallback=False, context_version=ctx_ver,
                    error_code=ErrorCode.NO_ACTIVE_DRAFT,
                    message=localized_error(ErrorCode.NO_ACTIVE_DRAFT, lk),
                    legacy_payload={"intent_type": "CONTROL", "sub_intent": "no_active_draft", "patch": dcorr},
                )
            return self._correct_draft(base, who, active, dcorr, services_ctx)

        # 11b. Direct clean navigation phrases ("Show dashboard", "Show inventory", "Go to reports", "Go to customer credit")
        nav_direct = _match_safe_nav_clause(raw_input) or _match_safe_nav_clause(ql)
        if nav_direct is not None and not re.search(r"\d", raw_input) and len(raw_input.split()) <= 5:
            screen, tid, roles, len_, lhl, lhi, tab = nav_direct
            pol = evaluate_policy(CommandClass.NAVIGATION, RiskCategory.SAFE_READ_NAV, tid, safe_role, src)
            if not pol.allowed:
                return AssistantCommand(
                    request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                    normalized_intent="switch_screen", command_class=CommandClass.NAVIGATION,
                    risk_category=RiskCategory.HIGH_RISK_OWNER, status=ExecutionStatus.FAILED,
                    selected_action=tid, required_roles=pol.required_roles,
                    allow_ai_fallback=False, context_version=ctx_ver,
                    error_code=ErrorCode.PERMISSION_REQUIRED,
                    message=localized_error(ErrorCode.PERMISSION_REQUIRED, lk),
                    legacy_payload={"intent_type": "CONTROL", "sub_intent": "switch_screen", "target_id": tid, "allowed_roles": pol.required_roles},
                )
            return _make_nav_cmd(req_id, op_id, src, lk, ctx_ver, screen, tid, roles, len_, lhl, lhi, tab=tab)

        # A bare pair like "three fifty" can mean ₹350 or ₹3.50. Never keep only the tail.
        if (re.search(r"\b(?:one|two|three|four|five|six|seven|eight|nine)\s+"
                      r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)\b", raw_input, re.I)
                and re.search(r"\b(?:rupees?|rs|credit|payment|udhaar|khata)\b", raw_input, re.I)):
            return self._ask_what(base, _msg(
                lk, "Please repeat the full request with the amount in digits.",
                "कृपया पूरी बात फिर से लिखें और रकम अंकों में दें।",
                "Puri baat phir likhein aur rakam ankon mein dein."))

        # 12. Existing deterministic router compatibility (wrapped cleanly in unified contract)
        legacy = route_utterance(raw_input, assistant_name=assistant_name, voice_confirm_max_rupees=voice_confirm_max_rupees)
        if services_ctx is not None and legacy.get("sub_intent") in ("nl2sql", "write_khata", "write_daybook", "safe_fail", None):
            entry = phrasing.english_ledger_entry(raw_input)
            if not entry and re.search(r"देकर|भेज|दे\s+ग|\bde(?:kar)?\s+ga[iy]", raw_input, re.I):
                receipt = phrasing.hindi_receipt(normalize_indian_numbers_and_units(normalize_hinglish_spoken_numbers(ql)))
                if receipt and has_khata(services_ctx.shop_ops, receipt["customer_hint"]):
                    entry = receipt
            if entry is None and phrasing.english_ledger_entry(raw_input, loose=True) and phrasing.amount_problem(raw_input):
                entry = phrasing.english_ledger_entry(raw_input, loose=True)  # an entry with an amount that needs asking, below
            if entry:
                legacy = self._blank_write("khata")
                legacy.update(**entry, entry_type_unclear=False)
        order = None
        sub = legacy.get("sub_intent")
        no_entry = sub == "write_khata" and not (legacy.get("customer_hint") and legacy.get("amount_hint"))  # "… khate mein likh lo" after goods
        if services_ctx is not None and (legacy.get("intent_type") in ("UNKNOWN", "READ") or no_entry or sub in ("update_khata_draft", "write_daybook")):
            order = services_ctx.shop_ops.plain_order_draft(raw)  # "2 kg sugar and 1 Parle-G", with nothing said about a bill
            if sub == "write_daybook" and not (order and order["goods"] >= 2):
                # "Chai 50 rupaye" is the shop's own expense. "2 Tetley chai" counts packets, and no money was named.
                counted = re.match(r"\W*(?:\d|(?:ek|do|teen|char|chaar|paanch|chhe|saat|aath|nau|das|one|two|three|four|five|six)\b)", said)
                if order and not (counted and not phrasing.names_money(said)):
                    order = None
            if order:
                legacy = self._blank_write("bill")
        if legacy.get("sub_intent") in ("write_khata", "write_daybook"):
            legacy["payment_mode_hint"] = phrasing.paid_by(said)
        if legacy.get("sub_intent") == "update_khata_draft":
            active = self.context.get_draft(session_id, safe_role, shop_id=safe_shop)
            if active is None or active.kind != "khata":  # nothing open to change, and a bill has no jama or udhaar entry
                cmd = self._ask_what(base, localized_error(ErrorCode.NO_ACTIVE_DRAFT, lk), "no_active_draft")
                cmd.error_code = ErrorCode.NO_ACTIVE_DRAFT
                return cmd
            self.context.renew_review(session_id, safe_role, shop_id=safe_shop)
        if services_ctx is not None and legacy.get("sub_intent") == "write_daybook" and legacy.get("direction") == "in":
            # Money from someone with a khata pays their dues. As plain cash it would leave the dues as they were.
            # Amounts as digits first, so "do sau assi rupaye Meena se" names Meena and not "Do Sau Assi Rupaye Meena".
            payer = khata_party(normalize_indian_numbers_and_units(normalize_hinglish_spoken_numbers(said))) or khata_party(said)
            if payer and has_khata(services_ctx.shop_ops, payer):
                amount, paid_by = legacy.get("amount"), legacy.get("payment_mode_hint")
                legacy = self._blank_write("khata")
                legacy.update(payment_mode_hint=paid_by, customer_hint=payer, amount_hint=amount, entry_type_hint="credit", entry_type_unclear=False)
        if services_ctx is not None and legacy.get("sub_intent") == "write_khata":
            if phrasing.amount_problem(raw_input) or legacy.get("amount_hint", 0) is None and phrasing.english_ledger_entry(raw_input, loose=True):
                # Zero, below zero or finer than paise: a guess here would be a wrong amount on someone's account.
                return self._ask_what(base, _msg(
                    lk, "Please say the amount again. It must be more than ₹0, with at most two digits after the point.",
                    "कृपया रकम फिर से बताएँ। रकम ₹0 से ज़्यादा हो और दशमलव के बाद ज़्यादा से ज़्यादा दो अंक हों।",
                    "Rakam phir se batayein. ₹0 se zyada ho, aur point ke baad zyada se zyada do ank."))
            return self._draft_khata(base, who, legacy, services_ctx)
        if (
            services_ctx is not None and legacy.get("intent_type") in ("UNKNOWN", "READ") and phrasing.adds_to_bill(said, bill_open=getattr(self.context.get_draft(session_id, safe_role, shop_id=safe_shop), "kind", "") == "billing")
            and services_ctx.shop_ops.inventory.has_products()
        ):
            # Plainly about adding to the bill. It counts when it names something this shop sells.
            built = services_ctx.shop_ops.build_bill_draft(raw)
            if built["unclear"] or any(i["unit_price"] > 0 for i in built["draft"]["items"]):
                legacy = self._blank_write("bill")
        if legacy.get("sub_intent") == "safe_fail":
            legacy["message"] = _msg(
                lk, "I did not understand that. You can ask about sales, make a bill, or write a khata entry.",
                "यह समझ नहीं आया। बिक्री पूछें, बिल बनाएं या खाते में लिखवाएं।", "Samajh nahi aaya. Bikri poochein, bill banayein ya khate mein likhwayein.")
        if services_ctx is not None and legacy.get("sub_intent") == "write_bill" and services_ctx.shop_ops.inventory.has_products():
            built = order or services_ctx.shop_ops.build_bill_draft(raw)
            draft = built["draft"]
            if draft["items"] or built["unclear"]:
                return self._draft_bill(base, who, legacy, {
                    "items": draft["items"], "unclear": built["unclear"], "customer": draft["customer_name"],
                    "payment_mode": draft["payment_mode"] if built["payment_said"] else None, "skipped": built["skipped"],
                }, services_ctx)
        return self._wrap_legacy(req_id, op_id, src, lk, safe_role, session_id, safe_shop, ctx_ver, legacy)

    def _run_tool_cmd(
        self, req_id: str, op_id: str, src: InputSource, lk: LangCode, role: str,
        session_id: str, shop_id: str, ctx_ver: int, user_text: str,
        tool_name: str, args: Dict[str, Any], services_ctx: Any,
    ) -> AssistantCommand:
        res = self.tools.execute(tool_name, args, services_ctx, role=role, lang=lk)
        if not res["ok"]:
            ec = res.get("error_code") or ErrorCode.OPERATION_FAILED
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent=tool_name, command_class=CommandClass.READ,
                risk_category=RiskCategory.HIGH_RISK_OWNER if ec == ErrorCode.PERMISSION_REQUIRED else RiskCategory.SAFE_READ_NAV,
                status=ExecutionStatus.FAILED,
                required_roles=["owner"] if ec == ErrorCode.PERMISSION_REQUIRED else ["owner", "staff"],
                allow_ai_fallback=False, context_version=ctx_ver,
                error_code=ec, message=res["message"], tool_name=tool_name,
                legacy_payload={"intent_type": "READ", "sub_intent": tool_name, "allowed_roles": ["owner"] if ec == ErrorCode.PERMISSION_REQUIRED else ["owner", "staff"]},
            )
        data = res.get("data") or {}
        pids = data.get("product_ids") if isinstance(data.get("product_ids"), list) else None
        period = {"get_yesterday_sales": "yesterday", "get_last_week_sales": "last_7_days"}.get(tool_name)
        if tool_name == "get_today_summary" and args.get("metric") != "cash":
            period = "today"
        before = self.context.get_memory(session_id, role, shop_id=shop_id).sales_periods
        periods = before if tool_name == "compare_sales_periods" else [*(p for p in before if p != period), period] if period else []
        self.context.record_turn(
            session_id, role, user_text, res["summary"], shop_id=shop_id, sales_periods=periods,
            result_kind=str(data.get("kind") or tool_name),
            product_ids=[int(x) for x in pids or []],  # "those" is always the last answer
            time_range=f"last_{data.get('window_days')}_days" if data.get("window_days") else None,
            measurement=str(data.get("measurement") or tool_name),
            tool_name=tool_name,
        )
        return AssistantCommand(
            request_id=req_id, operation_id=op_id, input_source=src, language=lk,
            normalized_intent=tool_name, command_class=CommandClass.READ,
            risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.SUCCEEDED,
            selected_action=tool_name, arguments=args, allow_ai_fallback=False,
            context_version=ctx_ver, tool_name=tool_name, result_data=data,
            error_code=res.get("error_code"),
            message=res["summary"],
            legacy_payload={"intent_type": "READ", "sub_intent": tool_name, "tool_name": tool_name, "latency_ms": res["latency_ms"], "allowed_roles": ["owner", "staff"]},
        )

    def _wrap_legacy(
        self, req_id: str, op_id: str, src: InputSource, lk: LangCode, role: str, session_id: str, shop_id: str, ctx_ver: int,
        legacy: Dict[str, Any],
    ) -> AssistantCommand:
        it = str(legacy.get("intent_type") or "UNKNOWN")
        sub = str(legacy.get("sub_intent") or "")
        tid = legacy.get("target_id")
        if it == "UNKNOWN":
            cmd_class = CommandClass.UNSUPPORTED
            risk = RiskCategory.SAFE_READ_NAV
            status = ExecutionStatus.UNDERSTOOD
            allow_fb = True
        elif it == "READ":
            cmd_class = CommandClass.READ
            risk = RiskCategory.SAFE_READ_NAV
            status = ExecutionStatus.UNDERSTOOD
            allow_fb = False
        elif sub in ("write_bill", "write_khata", "write_daybook", "write_customer"):
            cmd_class = CommandClass.FINANCIAL_WRITE
            risk = RiskCategory.FINANCIAL_WRITE
            status = ExecutionStatus.AWAITING_CONFIRMATION
            allow_fb = False
        elif sub in ("cancel_bill", "undo_last"):
            cmd_class = CommandClass.FINANCIAL_WRITE
            risk = RiskCategory.HIGH_RISK_OWNER if sub == "cancel_bill" else RiskCategory.FINANCIAL_WRITE
            status = ExecutionStatus.AWAITING_CONFIRMATION
            allow_fb = False
        elif tid == "billing.clear":
            cmd_class = CommandClass.SETTINGS_CHANGE
            risk = RiskCategory.SETTINGS_OR_CLEAR
            status = ExecutionStatus.AWAITING_CONFIRMATION
            allow_fb = False
        elif sub in ("export_pdf", "export_excel"):
            cmd_class = CommandClass.EXPORT
            risk = RiskCategory.SETTINGS_OR_CLEAR
            status = ExecutionStatus.UNDERSTOOD
            allow_fb = False
        else:
            cmd_class = CommandClass.NAVIGATION
            risk = RiskCategory.SAFE_READ_NAV
            status = ExecutionStatus.UNDERSTOOD
            allow_fb = False

        pol = evaluate_policy(cmd_class, risk, tid or sub, role, src, requested_spoken_confirm=False)
        legacy_out = dict(legacy)
        # Guarantee backend-enforced safety even if legacy router said otherwise
        legacy_out["requires_confirmation"] = pol.requires_confirmation
        legacy_out["spoken_confirm_allowed"] = pol.spoken_confirm_allowed
        legacy_out["confirmation_mode"] = pol.confirmation_mode
        if pol.requires_confirmation and legacy_out.get("risk") == "safe_read_nav":
            legacy_out["risk"] = "write_confirm"
        if tid == "billing.clear":
            for step in legacy_out.get("ui_plan") or []:
                if step.get("target_id") == "billing.clear":
                    step["risk"] = "write_confirm"

        tok_dict = None
        if pol.allowed and pol.requires_confirmation and sub in ("write_bill", "write_khata", "write_daybook", "write_customer", "cancel_bill"):
            tok = self.context.bind_confirmation(
                session_id=session_id,
                role=role,
                operation_id=op_id,
                action_type=sub,
                target_id=str(tid or sub),
                payload=dict(legacy_out.get("ui_plan", [{}])[-1].get("payload") or {}),
                summary=str(legacy_out.get("clean_text") or sub),
                amount_paise=int(round(float(legacy_out["amount_hint"]) * 100)) if legacy_out.get("amount_hint") is not None else None,
                customer_key=legacy_out.get("customer_hint"),
                spoken_confirm_allowed=False,
                shop_id=shop_id,
            )
            tok_dict = tok.to_dict()

        return AssistantCommand(
            request_id=req_id,
            operation_id=op_id,
            input_source=src,
            language=lk,
            normalized_intent=sub or it.lower(),
            command_class=cmd_class,
            risk_category=risk,
            status=status if pol.allowed else ExecutionStatus.FAILED,
            selected_action=tid or sub or None,
            required_roles=pol.required_roles,
            requires_confirmation=pol.requires_confirmation,
            spoken_confirm_allowed=pol.spoken_confirm_allowed,
            confirmation_mode=pol.confirmation_mode,
            allow_ai_fallback=allow_fb,
            context_version=ctx_ver,
            error_code=None if pol.allowed else ErrorCode.PERMISSION_REQUIRED,
            message=str(legacy_out.get("message") or "") if pol.allowed else localized_error(ErrorCode.PERMISSION_REQUIRED, lk),
            confirmation_token=tok_dict,
            legacy_payload=legacy_out,
        )


DEFAULT_COMMAND_SERVICE = AssistantCommandService()
