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
from typing import Any, Dict, List, Optional, Tuple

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
from asistent.tool_registry import DEFAULT_TOOL_REGISTRY, ToolRegistry
from bi_engine.hinglish_lexicon import (
    normalize_devanagari_text,
    normalize_indian_numbers_and_units,
    normalize_phonetic_tokens,
    strip_conversational_fillers,
)
from bi_engine.intent_router import route_utterance, strip_assistant_prefix

# ── Patterns ───────────────────────────────────────────────────────────

_HOW_TO_RE = re.compile(
    r"^\s*(?:how\s+(?:do|can|to)\s+i|what\s+happens\s+if\s+i|can\s+you\s+(?:show|tell)\s+me\s+how\s+to|kaise\s+|kya\s+hoga\s+agar)\b",
    flags=re.IGNORECASE,
)

_QUOTED_CMD_RE = re.compile(
    r"""^\s*(?:he|she|they|someone|customer|usne|kisi\s+ne)?\s*(?:said|asked|told|bol\s+raha|bola|kaha)\s+["'](.+?)["']""",
    flags=re.IGNORECASE,
)

_NEGATION_RE = re.compile(
    r"(?:\b(?:do\s+not|don't|dont|never|stop\s+before|not\s+now|no\s+need\s+to)\b|\bmat\s+(?:karo|karna|kholo|banao|save|likho|daalo|jodo|cancel|delete|radd|hatao)\b|\b(?:nahi|nahin)\s+(?:karna|karo|chahiye|kholna|banana|likhna)\b|मत\s*(?:करो|करना|खोलो|बनाओ|सेव|लिखो|डालो|जोड़ो|रद्द|हटाओ|कैंसल)|अभी\s*नहीं)",
    flags=re.IGNORECASE,
)

_COMPOUND_BUT_RE = re.compile(r"\b(?:lekin|magar|par|but|however)\b|लेकिन|मगर|पर", flags=re.IGNORECASE)

_CONTRAST_RE_1 = re.compile(
    r"^(?:do\s+not|don't|dont)\s+(.+?)\s*,\s*(.+?)\s+(?:instead|rather)\s*[.!?]*$",
    flags=re.IGNORECASE,
)
_CONTRAST_RE_2 = re.compile(
    r"^(?:i\s+said\s+)?(.+?)\s*,\s*not\s+(.+?)[.!?]*$",
    flags=re.IGNORECASE,
)

_STOP_RE = re.compile(
    r"^\s*(?:stop|stop\s+everything|cancel\s+everything|abort|halt|ruk\s+jao|ruko|rehne\s+do|bas|band\s+karo|sab\s+band\s+karo|cancel\s+that|cancel\s+it|never\s+mind|nevermind|रुक\s+जाओ|रुको|रहने\s+दो|बंद\s+करो|सब\s+बंद\s+करो|अभी\s+नहीं)\s*[.!?।]*\s*$",
    flags=re.IGNORECASE,
)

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
    raw = re.sub(r"\s+", " ", stripped).strip()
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
            tab = "daybook" if screen == "daybook" else None
            if screen == "daybook":
                tab = "khata"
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


def _match_business_tool(ql: str, raw: str) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Match deterministic prediction & business questions to allowlisted tools BEFORE generic NL2SQL."""
    # Prediction / forecast questions
    if re.search(r"\b(?:how\s+reliable|how\s+accurate|reliability|accuracy|kitna\s+bharosa|kitna\s+sahi|model\s+error|mae|wape|why\s+is\s+this\s+product\s+recommended)\b", ql):
        return "get_forecast_evaluation", {"horizon": 7}

    if re.search(r"\b(?:tomorrow|kal)\b", ql) and re.search(r"\b(?:expected|forecast|predict|prediction|umeed|ho\s+sakti|hone\s+ki|andaza|kitni\s+bikri\s+ho)\b", ql):
        return "get_sales_forecast", {"horizon": 1, "start_from_tomorrow": True}
    if ("कल" in raw) and any(k in raw for k in ("उम्मीद", "अनुमान", "अंदाज़ा", "हो सकती", "होगी")):
        return "get_sales_forecast", {"horizon": 1, "start_from_tomorrow": True}

    if re.search(r"\b(?:30[\s-]*day|next\s+30\s+days|agle\s+30\s+din|next\s+month\s+forecast)\b", ql) and re.search(r"\b(?:forecast|predict|prediction|expected|sales|bikri|andaza)\b", ql):
        return "get_sales_forecast", {"horizon": 30, "start_from_tomorrow": True}
    if re.search(r"\b(?:14[\s-]*day|next\s+14\s+days|agle\s+14\s+din|two\s+weeks?)\b", ql) and re.search(r"\b(?:forecast|predict|prediction|expected|sales|bikri|andaza)\b", ql):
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

    # Owner-only profit
    if re.search(r"\b(?:profit|munafa|margin|gross\s+profit|kamai)\b", ql) and re.search(r"\b(?:month|mahine|this|last|my|kitna|what|show|batao|dikhao)\b", ql):
        days = 7 if "week" in ql or "haft" in ql else 30
        return "get_owner_profit", {"days": days}

    # Yesterday / last week / top products / today
    if re.search(r"\b(?:yesterday|beete\s+kal|kal\s+ki\s+bikri\s+hui|kal\s+kitni\s+bikri\s+hui|kal\s+ka\s+galla)\b", ql) or ("कल" in raw and any(k in raw for k in ("हुई", "था", "थी", "बिका"))):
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
    has_sales = bool(re.search(r"\b(?:bikri|sale|sales|galla|business|dhandha)\b", ql)) or ("बिक्री" in raw)
    if not has_sales:
        return False
    has_past = bool(re.search(r"\b(?:hui|tha|thi|bika|the|yesterday|actual)\b", ql)) or any(k in raw for k in ("हुई", "था", "थी", "बिका"))
    has_future = bool(re.search(r"\b(?:hogi|hoga|ho\s+sakti|hone|expected|forecast|predict|umeed|andaza|tomorrow)\b", ql)) or any(k in raw for k in ("होगी", "उम्मीद", "अनुमान", "अंदाज़ा", "हो सकती"))
    return not has_past and not has_future


def _detect_draft_correction(ql: str, raw: str) -> Optional[Dict[str, Any]]:
    ql_num = normalize_indian_numbers_and_units(ql)
    m_qty = re.search(r"\b(?:actually\s+)?(?:make\s+(?:it|that)|change\s+(?:qty|quantity)\s+to|set\s+(?:qty|quantity)\s+to)\s+(\d+(?:\.\d+)?)(?:\s*(?:packets?|pack|kg|kilo|pcs|pieces?|litres?|ltr))?\b", ql_num)
    if m_qty:
        return {"op": "set_quantity", "quantity": float(m_qty.group(1))}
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
    if m_sw:
        return {"op": "replace_party", "replace_from": m_sw.group(1).strip().title(), "replace_to": m_sw.group(2).strip().title()}
    return None


class AssistantCommandService:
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
        assistant_name: str = "Sarthi",
        voice_confirm_max_rupees: float = 500.0,
        services_ctx: Any = None,
        operation_id: Optional[str] = None,
    ) -> AssistantCommand:
        req_id = new_id("req")
        src = normalize_input_source(input_source)
        lk = normalize_lang(lang)
        safe_role = "owner" if role == "owner" else "staff"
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

        raw, ql, prefix_stripped = _normalize_text(raw_input, assistant_name)

        # 1. Emergency stop / cancellation (ALWAYS immediate, never blocked, never sent to Gemini)
        if _STOP_RE.match(raw) or _STOP_RE.match(ql):
            info = self.context.cancel_all(session_id, safe_role)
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

        op_id, ctx_ver = self.context.begin_operation(session_id, safe_role, operation_id=operation_id)

        # 2. Pending clarification resolution (ordinals: first / second / last / pehla / doosra)
        chosen_clar = self.context.resolve_clarification(session_id, safe_role, raw_input)
        if chosen_clar is not None:
            resolved_tool = chosen_clar.payload.get("tool_name")
            if resolved_tool and services_ctx is not None:
                return self._run_tool_cmd(req_id, op_id, src, lk, safe_role, ctx_ver, resolved_tool, chosen_clar.payload.get("args") or {}, services_ctx)
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="clarification_resolved", command_class=CommandClass.CLARIFICATION,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.SUCCEEDED,
                selected_action=chosen_clar.stable_id, arguments=chosen_clar.payload,
                allow_ai_fallback=False, context_version=ctx_ver,
                message=_msg(lk, f"Selected: {chosen_clar.label}.", f"चुना गया: {chosen_clar.label}।", f"Chuna gaya: {chosen_clar.label}."),
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "clarification_resolved", "selected": chosen_clar.to_dict()},
            )

        # 3. Quoted commands — never execute reported speech!
        if _QUOTED_CMD_RE.search(raw_input):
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
        if _HOW_TO_RE.search(raw_input):
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="help_guidance", command_class=CommandClass.READ,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.SUCCEEDED,
                allow_ai_fallback=False, context_version=ctx_ver,
                message=_msg(
                    lk,
                    "To do that safely, open the matching screen and use its button directly. I have not changed any data.",
                    "इसे सुरक्षित रूप से करने के लिए संबंधित स्क्रीन खोलकर बटन का उपयोग करें। मैंने कोई डेटा नहीं बदला है।",
                    "Ise safely karne ke liye sahi screen kholkar button dabaiye. Maine koi data nahi badla hai.",
                ),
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
                    f"Got it — skip \"{m_c1.group(1).strip()}\" and prepare \"{positive_clause}\" instead. Please confirm on the open screen.",
                    f"ठीक है — \"{m_c1.group(1).strip()}\" छोड़ें और \"{positive_clause}\" तैयार करें। कृपया स्क्रीन पर जाँचकर कन्फर्म करें।",
                    f"Theek hai — \"{m_c1.group(1).strip()}\" chhodkar \"{positive_clause}\" taiyaar karein. Screen par check karke confirm karein.",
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
        if _NEGATION_RE.search(raw_input) or _NEGATION_RE.search(ql):
            parts = _COMPOUND_BUT_RE.split(raw_input, maxsplit=1)
            if len(parts) == 2:
                left, right = parts[0].strip(), parts[1].strip()
                if not _NEGATION_RE.search(left) and _NEGATION_RE.search(right):
                    nav = _match_safe_nav_clause(left)
                    if nav:
                        note = _msg(
                            lk,
                            f"{nav[3]}. I did not run the negated step (\"{right}\").",
                            f"{nav[5]}। मैंने मना किया गया काम नहीं किया (\"{right}\")।",
                            f"{nav[4]}. Maine mana kiya gaya kaam nahi kiya (\"{right}\").",
                        )
                        return _make_nav_cmd(req_id, op_id, src, lk, ctx_ver, *nav[:6], note=note, tab=nav[6])
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="negated_command", command_class=CommandClass.CANCELLATION,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.CANCELLED,
                cancelled=True, allow_ai_fallback=False, context_version=ctx_ver,
                error_code=ErrorCode.NEGATED_COMMAND,
                message=localized_error(ErrorCode.NEGATED_COMMAND, lk),
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "negated_command", "clean_text": raw},
            )

        # 7. Confirmation tokens checked strictly against BoundConfirmation & input source
        if _PLAIN_YES_RE.match(raw_input) or _PLAIN_YES_RE.match(ql):
            tok, err = self.context.validate_confirmation(session_id, safe_role, src)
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

        # 9. Tense-aware `kal` disambiguation
        if _is_ambiguous_kal(ql, raw_input):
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
            self.context.set_clarification(session_id, safe_role, "kal_tense", prompt, cands, original_text=raw_input)
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="clarify_kal_tense", command_class=CommandClass.CLARIFICATION,
                risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.NEEDS_CLARIFICATION,
                allow_ai_fallback=False, context_version=ctx_ver,
                error_code=ErrorCode.AMBIGUOUS_TIME_REFERENCE,
                message=prompt, clarification_options=cands,
                legacy_payload={"intent_type": "READ", "sub_intent": "clarify_kal_tense", "clean_text": raw},
            )

        # 10. Dedicated prediction & business tool matching (before generic NL2SQL!)
        tool_match = _match_business_tool(ql, raw_input)
        if tool_match is not None:
            tname, targs = tool_match
            if services_ctx is not None:
                return self._run_tool_cmd(req_id, op_id, src, lk, safe_role, ctx_ver, tname, targs, services_ctx)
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
            active = self.context.get_draft(session_id, safe_role)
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
            new_data = {**active.data, **dcorr}
            updated = self.context.set_draft(session_id, safe_role, active.kind, new_data)
            return AssistantCommand(
                request_id=req_id, operation_id=op_id, input_source=src, language=lk,
                normalized_intent="update_draft", command_class=CommandClass.EDIT_DRAFT,
                risk_category=RiskCategory.DRAFT_OR_UI, status=ExecutionStatus.SUCCEEDED,
                arguments=dcorr, allow_ai_fallback=False, context_version=ctx_ver,
                message=_msg(lk, "Draft updated. Please review before saving.", "ड्राफ़्ट अपडेट किया गया। सेव करने से पहले जाँच लें।", "Draft update ho gaya. Save karne se pehle check karein."),
                legacy_payload={"intent_type": "CONTROL", "sub_intent": "update_khata_draft" if active.kind == "khata" else "update_bill_draft", "patch": dcorr, "draft_revision": updated.revision},
            )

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

        # 12. Existing deterministic router compatibility (wrapped cleanly in unified contract)
        legacy = route_utterance(raw_input, assistant_name=assistant_name, voice_confirm_max_rupees=voice_confirm_max_rupees)
        return self._wrap_legacy(req_id, op_id, src, lk, safe_role, session_id, ctx_ver, legacy)

    def _run_tool_cmd(
        self, req_id: str, op_id: str, src: InputSource, lk: LangCode, role: str, ctx_ver: int,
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
        return AssistantCommand(
            request_id=req_id, operation_id=op_id, input_source=src, language=lk,
            normalized_intent=tool_name, command_class=CommandClass.READ,
            risk_category=RiskCategory.SAFE_READ_NAV, status=ExecutionStatus.SUCCEEDED,
            selected_action=tool_name, arguments=args, allow_ai_fallback=False,
            context_version=ctx_ver, tool_name=tool_name, result_data=res["data"],
            error_code=res.get("error_code"),
            message=res["summary"],
            legacy_payload={"intent_type": "READ", "sub_intent": tool_name, "tool_name": tool_name, "latency_ms": res["latency_ms"], "allowed_roles": ["owner", "staff"]},
        )

    def _wrap_legacy(
        self, req_id: str, op_id: str, src: InputSource, lk: LangCode, role: str, session_id: str, ctx_ver: int,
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
