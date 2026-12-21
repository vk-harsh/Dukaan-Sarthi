"""
Optional Gemini AI Planner (BYOK) inspired by Jiwa's clean BYOK setup — strictly bounded
to Dukaan Sarthi's safety stack:
  - Local Offline (`ai_provider="local"`) is DEFAULT: zero network calls ever occur.
  - Only runs when Owner explicitly turns ON `Gemini AI` + sets a runtime API key.
  - Never touches screen capture, `koffi`, OS hooks, raw SQL execution, or direct DB writes.
  - Prompts include ONLY schema column names + allowed DOM `data-sarthi-id` registry (no row PII).
  - API keys are scrubbed from all logs & error strings.
  - Any network failure, timeout, invalid key, or bad JSON gracefully falls back to Offline rules.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional


GEMINI_ENDPOINT_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)

ALLOWED_GEMINI_TARGET_IDS = {
    "nav.dashboard",
    "nav.billing",
    "nav.khata",
    "nav.data_sources",
    "nav.insights",
    "nav.settings",
    "nav.help",
    "btn.export_pdf",
    "btn.export_excel",
    "btn.print_bill",
    "btn.cancel_bill",
    "input.ask_business",
    "form.khata_add",
    "billing.pos",
    "billing.clear",
    "billing.save",
    "scroll.main",
    "mode.guide",
    "mode.approve",
    "mode.auto",
    "role.staff",
    "role.owner",
    "lang.hi",
    "lang.hinglish",
    "lang.en",
}

OWNER_ONLY_TARGETS = {"nav.settings", "btn.cancel_bill", "role.owner"}


def sanitize_api_error(message: str, api_key: Optional[str] = None) -> str:
    """Scrub Gemini / Google API keys cleanly from any error string or log message."""
    out = str(message or "")
    if api_key and len(api_key) >= 8:
        out = out.replace(api_key, "[REDACTED_KEY]")
    out = re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "[REDACTED_KEY]", out)
    out = re.sub(r"([?&]key=)[^&\s]+", r"\1[REDACTED_KEY]", out)
    return out[:280]


def mask_api_key(api_key: Optional[str]) -> str:
    k = str(api_key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "*" * len(k)
    return f"{k[:4]}...{k[-4:]}"


def _build_planner_prompt(
    utterance: str,
    schema_tables: Dict[str, List[str]],
    role: str,
) -> str:
    schema_lines = [
        f"- {tbl}: {', '.join(cols[:30])}"
        for tbl, cols in (schema_tables or {}).items()
    ]
    schema_txt = "\n".join(schema_lines) if schema_lines else "- (no BI table loaded)"
    return (
        "You are Dukaan Sarthi's structured intent planner for an Indian kirana shopkeeper.\n"
        "Convert the user's Hindi/Hinglish/English command into ONE strict JSON object.\n"
        "Never include markdown fences. Never output unsafe SQL (no DROP/DELETE/UPDATE/INSERT/file reads).\n"
        f"Current role: {role}. Active schema (table -> columns only):\n{schema_txt}\n\n"
        f"Allowed DOM target_ids: {sorted(ALLOWED_GEMINI_TARGET_IDS)}\n\n"
        "JSON schema:\n"
        "{\n"
        '  "intent_type": "CONTROL" | "READ" | "WRITE" | "UNKNOWN",\n'
        '  "sub_intent": "switch_screen|export_pdf|export_excel|scroll_page|write_khata|write_bill|write_daybook|write_customer|nl2sql|set_copilot_mode|unknown",\n'
        '  "target_id": "<one allowed target_id or empty>",\n'
        '  "nl_question": "<clean Hinglish/English analytical question if intent_type=READ>",\n'
        '  "prefill": {"customer": "", "amount": 0, "entry_type": "debit|credit", "note": "", "items": [{"product_name": "", "quantity": 1, "unit_price": 0}]},\n'
        '  "reply_hinglish": "<short friendly 1-line Hinglish response>"\n'
        "}\n\n"
        f"User utterance: {utterance}\n"
    )


def validate_gemini_plan(
    raw_plan: Dict[str, Any],
    original_utterance: str,
    role: str,
) -> Dict[str, Any]:
    """Enforce role RBAC, registry allowlist, and mandatory Approve confirmation on WRITE plans."""
    intent_type = str(raw_plan.get("intent_type", "UNKNOWN")).upper()
    if intent_type not in ("CONTROL", "READ", "WRITE", "UNKNOWN"):
        intent_type = "UNKNOWN"

    sub_intent = str(raw_plan.get("sub_intent", "unknown")).strip() or "unknown"
    target_id = str(raw_plan.get("target_id", "")).strip()
    prefill = raw_plan.get("prefill") if isinstance(raw_plan.get("prefill"), dict) else {}
    reply = str(raw_plan.get("reply_hinglish", "")).strip()
    nl_question = str(raw_plan.get("nl_question") or original_utterance).strip()

    if intent_type == "CONTROL":
        if target_id and target_id not in ALLOWED_GEMINI_TARGET_IDS:
            return {"intent_type": "UNKNOWN", "sub_intent": "unknown", "clean_text": original_utterance, "requires_confirmation": False}
        if role == "staff" and target_id in OWNER_ONLY_TARGETS:
            raise PermissionError(f"Owner permission required for action: {target_id}")
        step = {
            "target_id": target_id or "nav.dashboard",
            "action": "click",
            "risk": "write_confirm" if target_id in ("btn.cancel_bill", "role.owner", "billing.clear", "billing.save") else "safe_read_nav",
            "allowed_roles": ["owner"] if target_id in OWNER_ONLY_TARGETS else ["owner", "staff"],
            "label": reply or f"Open {target_id}",
            "hinglish_label": reply or f"{target_id} kholein",
            "payload": {},
        }
        if target_id == "nav.billing":
            step["payload"] = {"tab": "billing"}
        elif target_id == "nav.khata":
            step["payload"] = {"tab": "khata"}
        return {
            "intent_type": "CONTROL",
            "sub_intent": sub_intent,
            "target_id": step["target_id"],
            "risk": step["risk"],
            "allowed_roles": step["allowed_roles"],
            "ui_plan": [step],
            "clean_text": original_utterance,
            "requires_confirmation": step["risk"] == "write_confirm",
            "message": reply,
            "ai_provider_used": "gemini",
        }

    if intent_type == "WRITE":
        cust = str(prefill.get("customer") or "").strip()
        try:
            amt = max(0.0, float(prefill.get("amount") or 0.0))
        except (TypeError, ValueError):
            amt = 0.0
        entry_type = "credit" if str(prefill.get("entry_type", "")).lower() in ("credit", "jama") else "debit"
        note = str(prefill.get("note") or "").strip()[:80]
        raw_items = prefill.get("items") if isinstance(prefill.get("items"), list) else []

        if sub_intent == "write_bill" or raw_items:
            items = [
                {
                    "product_name": str(it.get("product_name", "")).strip(),
                    "quantity": max(0.1, float(it.get("quantity") or 1)),
                    "unit_price": max(0.0, float(it.get("unit_price") or 0.0)),
                }
                for it in raw_items
                if isinstance(it, dict) and str(it.get("product_name", "")).strip()
            ]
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
                        "hinglish_label": "Billing screen kholein",
                        "payload": {},
                    },
                    {
                        "target_id": "billing.pos",
                        "action": "prefill_confirm",
                        "risk": "write_confirm",
                        "allowed_roles": ["owner", "staff"],
                        "label": "Pre-fill Bill Cart",
                        "hinglish_label": reply or "Bill cart taiyaar hai — Confirm [Enter]",
                        "payload": {"customer": cust or "Walk-in Customer", "items": items, "raw_text": original_utterance},
                    },
                ],
                "clean_text": original_utterance,
                "requires_confirmation": True,
                "confirmation_mode": "click_or_enter",
                "spoken_confirm_allowed": False,
                "ai_provider_used": "gemini",
            }

        return {
            "intent_type": "WRITE",
            "sub_intent": "write_khata" if sub_intent not in ("write_daybook", "write_customer") else sub_intent,
            "amount_hint": amt,
            "customer_hint": cust,
            "entry_type_hint": entry_type,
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
                    "hinglish_label": "Khata screen kholein",
                    "payload": {"tab": "khata"},
                },
                {
                    "target_id": "form.khata_add",
                    "action": "prefill_confirm",
                    "risk": "write_confirm",
                    "allowed_roles": ["owner", "staff"],
                    "label": f"Pre-fill Khata ({entry_type} Rs {amt:g})",
                    "hinglish_label": reply or f"{cust or 'Customer'} ke Rs {amt:g} {entry_type} bharein — Confirm [Enter]",
                    "payload": {"customer": cust, "amount": amt, "entry_type": entry_type, "note": note},
                },
            ],
            "clean_text": original_utterance,
            "requires_confirmation": True,
            "confirmation_mode": "click_or_enter",
            "spoken_confirm_allowed": False,
            "ai_provider_used": "gemini",
        }

    if intent_type == "READ":
        if role == "staff" and any(k in nl_question.lower() for k in ("cost_price", "cost", "profit", "munafa", "margin")):
            raise PermissionError("Owner permission required: Staff role cannot query cost, margin, or profit metrics.")
        return {
            "intent_type": "READ",
            "sub_intent": "nl2sql",
            "clean_text": nl_question,
            "requires_confirmation": False,
            "allowed_roles": ["owner"] if any(k in nl_question.lower() for k in ("cost", "profit", "munafa", "margin")) else ["owner", "staff"],
            "message": reply,
            "ai_provider_used": "gemini",
        }

    return {
        "intent_type": "UNKNOWN",
        "sub_intent": "unknown",
        "clean_text": original_utterance,
        "requires_confirmation": False,
        "ai_provider_used": "gemini",
    }


def plan_with_gemini(
    utterance: str,
    api_key: Optional[str],
    schema_tables: Dict[str, List[str]],
    role: str = "owner",
    model: str = "gemini-2.5-flash",
    timeout_sec: float = 8.0,
    known_names: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Call Gemini REST API ONLY when api_key is present. Returns structured plan or
    raises RuntimeError / PermissionError so callers can fall back to Local Offline.
    """
    clean_key = str(api_key or "").strip()
    if not clean_key:
        raise RuntimeError("Gemini API key is not configured.")

    sanitized, hidden, safe = sanitize_for_gemini(utterance, known_names=known_names)
    if not safe:
        raise RuntimeError("Request kept on this computer because it contains sensitive details.")
    url = GEMINI_ENDPOINT_TEMPLATE.format(model=model)
    prompt = _build_planner_prompt(sanitized, schema_tables, role)
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "maxOutputTokens": 512,
        },
    }
    try:
        import httpx
        with httpx.Client(timeout=timeout_sec) as client:
            resp = client.post(
                url,
                headers={"x-goog-api-key": clean_key, "Content-Type": "application/json"},
                json=body,
            )
            if resp.status_code >= 400:
                raise RuntimeError(sanitize_api_error(f"Gemini HTTP {resp.status_code}: {resp.text[:160]}", clean_key))
            data = resp.json()
    except PermissionError:
        raise
    except Exception as exc:
        raise RuntimeError(sanitize_api_error(str(exc), clean_key)) from exc

    try:
        cand_txt = data["candidates"][0]["content"]["parts"][0]["text"]
        for token, value in hidden.items():
            cand_txt = cand_txt.replace(token, json.dumps(value, ensure_ascii=False)[1:-1])
        # Strip accidental markdown code fences if model wraps JSON
        cand_txt = re.sub(r"^```(?:json)?|```$", "", cand_txt.strip(), flags=re.MULTILINE).strip()
        parsed = json.loads(cand_txt)
        if not isinstance(parsed, dict):
            raise ValueError("Gemini output was not a JSON object.")
    except Exception as exc:
        raise RuntimeError(f"Invalid Gemini structured plan: {sanitize_api_error(str(exc), clean_key)}") from exc

    return validate_gemini_plan(parsed, utterance, role)


# ── Night 5B: Privacy-Strict Bounded Multi-Step Planner Adapter ────────────

MAX_GEMINI_RESPONSE_CHARS = 8192
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_RUPEE_AMT_RE = re.compile(r"(?:₹|rs\.?|inr)\s*\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s*(?:rupaye|rupees|rs|inr)\b", flags=re.IGNORECASE)
# \b fails after a Devanagari vowel sign, so word edges are spelled out.
_WORD = r"\w\u0900-\u0963\u0966-\u097F"
_BARE_NUMBER_RE = re.compile(r"(?<![\w.])\d[\d,]{2,}(?:\.\d+)?(?![\w])")
_PIN_RE = re.compile(r"(?i)\b(?:pin|otp|password)\s*(?:is|:|=)?\s*\d{4,8}\b")


def sanitize_for_gemini(
    utterance: str,
    known_names: Optional[List[str]] = None,
) -> tuple[str, Dict[str, str], bool]:
    """
    Replace private customer/entity names, phone numbers, emails, rupee amounts, and PINs
    with opaque local placeholders before sending anything to Gemini.
    Returns (sanitized_text, redaction_map, confident_safe).
    """
    text = str(utterance or "").strip()
    if not text or len(text) > 400:
        return "", {}, False

    mapping: Dict[str, str] = {}
    out = text

    # PIN/OTP/password queries must never go to cloud AI at all!
    if _PIN_RE.search(out):
        return "", {}, False

    def _sub_all(pattern: re.Pattern[str], prefix: str, src: str) -> str:
        idx = 1
        def _rep(m: re.Match[str]) -> str:
            nonlocal idx
            tok = f"<{prefix}_{idx}>"
            mapping[tok] = m.group(0)
            idx += 1
            return tok
        return pattern.sub(_rep, src)

    out = _sub_all(_EMAIL_RE, "EMAIL", out)
    out = _sub_all(_PHONE_RE, "PHONE", out)
    out = _sub_all(_RUPEE_AMT_RE, "AMT", out)

    if known_names:
        # Longest names first to prevent partial replacements
        cleaned = sorted({str(n).strip() for n in known_names if len(str(n).strip()) >= 3}, key=len, reverse=True)
        idx = 1
        for name in cleaned:
            if name.lower() not in out.lower():
                continue
            pat = re.compile(rf"(?<![{_WORD}]){re.escape(name)}(?![{_WORD}])", flags=re.IGNORECASE)
            if pat.search(out):
                tok = f"<ENTITY_{idx}>"
                mapping[tok] = name
                out = pat.sub(tok, out)
                idx += 1

    # Conservative uncertainty check: long digit sequences (account/ID/Aadhaar-like) keep request local
    if re.search(r"\b\d{6,}\b", out):
        return "", mapping, False

    # "Sharma 500" carries an amount without a rupee word.
    out = _BARE_NUMBER_RE.sub("<NUMBER>", out)
    return out, mapping, True


def names_to_hide(customers: List[str], products: List[str]) -> List[str]:
    """Full names, plus each word of a customer's name: people say "Sharma", not "Ramesh Sharma"."""
    parts = [w for name in customers for w in str(name).split() if len(w) >= 3]
    return [*customers, *products, *parts]


def _build_bounded_plan_prompt(
    sanitized_text: str,
    safe_tools: List[Dict[str, Any]],
    role: str,
    abstract_context: Optional[Dict[str, Any]] = None,
) -> str:
    tool_lines = [
        f"- {t['name']}: {t['description']} | allowed_args={t['allowed_args']}"
        for t in safe_tools
    ]
    ctx_summary = ""
    if abstract_context:
        safe_keys = {
            k: abstract_context[k]
            for k in ("has_previous_product_list", "previous_count", "last_time_range", "last_measurement")
            if k in abstract_context
        }
        if safe_keys:
            ctx_summary = f"Abstract context (no entity names/rows): {json.dumps(safe_keys)}\n"
    return (
        "You are Dukaan Sarthi's strict bounded planner. Output ONE JSON object only.\n"
        "Allowed response shapes:\n"
        '1. {"version": 1, "steps": [{"step_id": "s1", "tool": "<tool_name>", "args": {}, "ref_product_ids_from": "<optional prior step_id>"}]}\n'
        '2. {"version": 1, "status": "needs_clarification", "reason": "<short reason>"}\n'
        '3. {"version": 1, "status": "unsupported", "reason": "<short reason>"}\n'
        "Rules: 1 to 5 steps max. Only use listed tools and allowed_args. No SQL, no code, no invented numbers, no financial commits, no extra keys.\n"
        f"Role: {role}\n{ctx_summary}Allowed tools:\n" + "\n".join(tool_lines) + "\n\n"
        f"Sanitized request: {sanitized_text}\n"
    )


def plan_bounded_with_gemini(
    utterance: str,
    api_key: Optional[str],
    role: str = "staff",
    known_names: Optional[List[str]] = None,
    abstract_context: Optional[Dict[str, Any]] = None,
    model: str = "gemini-2.5-flash",
    timeout_sec: float = 6.0,
) -> Dict[str, Any]:
    """
    Single bounded Gemini planner call (zero retries). Returns:
      {"ok": True, "kind": "plan", "plan": BoundedPlan, "sanitized_text": str}
      {"ok": True, "kind": "clarify" | "unsupported", "reason": str, "sanitized_text": str}
      {"ok": False, "error_kind": "missing_key"|"unsafe_pii"|"rate_limited"|"timeout"|"unavailable"|"invalid_key"|"malformed_plan"|"blocked", "error": str}
    """
    from asistent.command_policy import scrub_sensitive_text
    from asistent.planner import validate_plan
    from asistent.tool_registry import DEFAULT_TOOL_REGISTRY

    clean_key = str(api_key or "").strip()
    if not clean_key:
        return {"ok": False, "error_kind": "missing_key", "error": "Gemini API key is not configured."}

    sanitized, _mapping, safe = sanitize_for_gemini(utterance, known_names=known_names)
    if not safe:
        return {"ok": False, "error_kind": "unsafe_pii", "error": "Request kept local because it could not be safely sanitized."}

    safe_tools = DEFAULT_TOOL_REGISTRY.list_tools(role, planner_safe_only=True)
    prompt = _build_bounded_plan_prompt(sanitized, safe_tools, role, abstract_context=abstract_context)
    url = GEMINI_ENDPOINT_TEMPLATE.format(model=model)
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
            "maxOutputTokens": 512,
        },
    }

    try:
        import httpx
        with httpx.Client(timeout=timeout_sec) as client:
            resp = client.post(
                url,
                headers={"x-goog-api-key": clean_key, "Content-Type": "application/json"},
                json=body,
            )
            if resp.status_code == 429:
                return {"ok": False, "error_kind": "rate_limited", "error": "Gemini rate limit reached. Answering locally."}
            if resp.status_code in (401, 403):
                return {"ok": False, "error_kind": "invalid_key", "error": "Gemini API key was rejected. Check Settings."}
            if resp.status_code >= 500:
                return {"ok": False, "error_kind": "unavailable", "error": "Gemini service is temporarily unavailable."}
            if resp.status_code >= 400:
                return {"ok": False, "error_kind": "unavailable", "error": scrub_sensitive_text(f"HTTP {resp.status_code}", (clean_key,))}
            if len(resp.text or "") > MAX_GEMINI_RESPONSE_CHARS:
                return {"ok": False, "error_kind": "malformed_plan", "error": "Gemini response exceeded size limit."}
            data = resp.json()
    except Exception as exc:
        ename = type(exc).__name__.lower()
        err_kind = "timeout" if "timeout" in ename or "timeout" in str(exc).lower() else "unavailable"
        return {"ok": False, "error_kind": err_kind, "error": scrub_sensitive_text(str(exc), (clean_key,))}

    try:
        cands = data.get("candidates")
        if not isinstance(cands, list) or not cands:
            return {"ok": False, "error_kind": "blocked", "error": "Gemini returned no usable plan."}
        cand = cands[0]
        finish = str(cand.get("finishReason") or "").upper()
        if finish in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST"):
            return {"ok": False, "error_kind": "blocked", "error": "Gemini blocked the request."}
        raw_txt = cand["content"]["parts"][0]["text"]
        if not isinstance(raw_txt, str) or len(raw_txt) > MAX_GEMINI_RESPONSE_CHARS:
            return {"ok": False, "error_kind": "malformed_plan", "error": "Gemini output was invalid."}
        raw_txt = re.sub(r"^```(?:json)?|```$", "", raw_txt.strip(), flags=re.MULTILINE).strip()
        parsed = json.loads(raw_txt)
        if not isinstance(parsed, dict):
            return {"ok": False, "error_kind": "malformed_plan", "error": "Gemini output was not an object."}
    except Exception:
        return {"ok": False, "error_kind": "malformed_plan", "error": "Gemini returned malformed JSON."}

    if parsed.get("version") == 1 and parsed.get("status") in ("needs_clarification", "unsupported"):
        if set(parsed.keys()) - {"version", "status", "reason"}:
            return {"ok": False, "error_kind": "malformed_plan", "error": "Unexpected fields in Gemini response."}
        return {
            "ok": True,
            "kind": "clarify" if parsed["status"] == "needs_clarification" else "unsupported",
            "reason": scrub_sensitive_text(str(parsed.get("reason") or "")[:140], (clean_key,)),
            "sanitized_text": sanitized,
        }

    plan, reason = validate_plan(parsed, role=role, registry=DEFAULT_TOOL_REGISTRY)
    if plan is None:
        return {"ok": False, "error_kind": "malformed_plan", "error": f"Rejected invalid model plan: {reason}"}
    return {"ok": True, "kind": "plan", "plan": plan, "sanitized_text": sanitized}
