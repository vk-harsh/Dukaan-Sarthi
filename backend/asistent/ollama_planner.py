"""
Night 6 Optional Loopback-Only Local Ollama Planner.

Strict safety & privacy guarantees:
  - Loopback ONLY (http://127.0.0.1:11434 or explicit loopback host/port); remote hosts rejected.
  - Env proxies disabled (trust_env=False) and HTTP redirects disabled (follow_redirects=False).
  - No shell calls, no daemon/service installs, no model pulls, no cloud tags (:cloud / -cloud).
  - Zero automatic retries; max 1 concurrent local generation per session; 12s total deadline.
  - Reuses sanitize_for_gemini() so customer names, phones, emails, rupee amounts, PINs/OTPs,
    and long digit IDs are redacted or kept completely local.
  - Narrow read-only bounded planner: 1..3 steps max, ZERO writes, form fills, purchase drafts,
    PINs, approvals, preferences, or owner-only tools for staff.
  - Atomic validation: if ANY step (including step 2 or 3) is invalid, ZERO tools execute.
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from asistent.command_policy import scrub_sensitive_text
from asistent.gemini_planner import sanitize_for_gemini
from asistent.planner import BoundedPlan, validate_plan
from asistent.tool_registry import DEFAULT_TOOL_REGISTRY, PLANNER_SAFE_TOOLS, ToolRegistry

DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
PREFERRED_OLLAMA_MODEL = "qwen2.5:3b"
MAX_OLLAMA_PLAN_STEPS = 3
MAX_OLLAMA_RESPONSE_CHARS = 8192
MAX_OLLAMA_DEADLINE_SEC = 12.0
OLLAMA_CONNECT_TIMEOUT_SEC = 1.5

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})

# Strictly read-only: exclude prepare_purchase_list_draft so Ollama never creates/edits drafts or writes.
OLLAMA_READ_ONLY_TOOLS = frozenset(PLANNER_SAFE_TOOLS - {"prepare_purchase_list_draft"})

_INELIGIBLE_MODEL_RE = re.compile(
    r"(?i)(?:[:/\-_]cloud\b|\bcloud\b|embed|bge-|nomic|minilm|rerank|whisper|piper|tts|audio|llava|moondream|[:\-_]vl\b|vision)"
)

_ACTIVE_LOCK = threading.Lock()
_ACTIVE_SESSIONS: set[str] = set()


def validate_loopback_host(host: str = DEFAULT_OLLAMA_HOST) -> Tuple[Optional[str], str]:
    """Validate that host is a plain HTTP loopback origin with no userinfo, path, or query."""
    raw = str(host or DEFAULT_OLLAMA_HOST).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme != "http":
        return None, "non_http_scheme"
    if parsed.username or parsed.password:
        return None, "userinfo_forbidden"
    if parsed.query or parsed.fragment or (parsed.path not in ("", "/")):
        return None, "unexpected_path_or_query"
    hostname = (parsed.hostname or "").lower()
    if hostname not in _LOOPBACK_HOSTS:
        return None, "non_loopback_host"
    port = parsed.port or 11434
    if not (1 <= port <= 65535):
        return None, "invalid_port"
    # Always pin literal IPv4 loopback (verifiable statically and safe against DNS hijacking).
    return f"http://127.0.0.1:{port}", "ok"


def is_eligible_text_model(model_name: str) -> bool:
    """Allow local general text/instruct models only; reject cloud, embedding, vision, or audio models."""
    name = str(model_name or "").strip()
    if not name or len(name) > 120:
        return False
    if re.search(r"\s|[\x00-\x1f]", name):
        return False
    if _INELIGIBLE_MODEL_RE.search(name):
        return False
    return True


def select_preferred_model(eligible_models: List[str], requested: Optional[str] = None) -> Optional[str]:
    if not eligible_models:
        return None
    req = str(requested or "").strip()
    if req and req in eligible_models:
        return req
    for m in eligible_models:
        if m == PREFERRED_OLLAMA_MODEL or m.startswith(f"{PREFERRED_OLLAMA_MODEL}-"):
            return m
    return eligible_models[0]


def _make_client(total_timeout: float, connect_timeout: float = OLLAMA_CONNECT_TIMEOUT_SEC):
    import httpx
    timeout = httpx.Timeout(timeout=min(MAX_OLLAMA_DEADLINE_SEC, max(0.2, total_timeout)), connect=min(connect_timeout, max(0.2, total_timeout)))
    return httpx.Client(
        timeout=timeout,
        trust_env=False,
        follow_redirects=False,
    )


def _post_within(url: str, body: Dict[str, Any], seconds: float, is_cancelled: Optional[Callable[[], bool]]):
    """POST with a deadline for the whole answer. httpx only limits each read, so a slow trickle never times out."""
    done = threading.Event()
    box: Dict[str, Any] = {}

    def work() -> None:
        try:
            with _make_client(seconds, connect_timeout=min(OLLAMA_CONNECT_TIMEOUT_SEC, seconds)) as client:
                box["resp"] = client.post(url, json=body)
        except Exception as exc:
            box["error"] = exc
        finally:
            done.set()

    threading.Thread(target=work, name="ollama-request", daemon=True).start()
    ends = time.monotonic() + seconds
    while not done.wait(0.05):
        if is_cancelled and is_cancelled():
            return None
        if time.monotonic() >= ends:
            raise TimeoutError("Local Ollama request timed out.")
    if "error" in box:
        raise box["error"]
    return box["resp"]


def list_ollama_models(
    host: str = DEFAULT_OLLAMA_HOST,
    timeout_sec: float = 1.5,
) -> Dict[str, Any]:
    """
    Explicit on-demand discovery of installed local Ollama text models.
    Never called automatically at startup or in background polling loops.
    """
    base, reason = validate_loopback_host(host)
    if not base:
        return {
            "available": False,
            "host": "",
            "models": [],
            "eligible_models": [],
            "preferred_model": None,
            "error_kind": "blocked_host",
            "error": f"Blocked non-loopback host ({reason}).",
        }
    try:
        with _make_client(timeout_sec, connect_timeout=min(1.0, timeout_sec)) as client:
            resp = client.get(f"{base}/api/tags")
            if 300 <= resp.status_code < 400:
                return {
                    "available": False, "host": base, "models": [], "eligible_models": [],
                    "preferred_model": None, "error_kind": "redirect_blocked",
                    "error": "Redirect from local Ollama endpoint was blocked.",
                }
            if resp.status_code >= 400:
                return {
                    "available": False, "host": base, "models": [], "eligible_models": [],
                    "preferred_model": None, "error_kind": "unavailable",
                    "error": f"Local Ollama returned HTTP {resp.status_code}.",
                }
            data = resp.json()
    except Exception as exc:
        ename = type(exc).__name__.lower()
        kind = "timeout" if "timeout" in ename else "unavailable"
        return {
            "available": False, "host": base, "models": [], "eligible_models": [],
            "preferred_model": None, "error_kind": kind,
            "error": "Local Ollama is not running on 127.0.0.1:11434.",
        }

    raw_models = data.get("models") if isinstance(data, dict) else None
    all_names: List[str] = []
    if isinstance(raw_models, list):
        for entry in raw_models:
            if isinstance(entry, dict):
                nm = str(entry.get("name") or entry.get("model") or "").strip()
                if nm and nm not in all_names:
                    all_names.append(nm)
    eligible = [m for m in all_names if is_eligible_text_model(m)]
    return {
        "available": True,
        "host": base,
        "models": all_names,
        "eligible_models": eligible,
        "preferred_model": select_preferred_model(eligible),
        "error_kind": None,
        "error": "",
    }


def _build_ollama_prompt(
    sanitized_text: str,
    read_only_tools: List[Dict[str, Any]],
    role: str,
    abstract_context: Optional[Dict[str, Any]] = None,
) -> str:
    tool_lines = [
        f"- {t['name']}: {t['description']} | allowed_args={t['allowed_args']}"
        for t in read_only_tools
    ]
    ctx_summary = ""
    if abstract_context:
        safe_keys = {
            k: abstract_context[k]
            for k in ("has_previous_product_list", "previous_count", "last_time_range", "last_measurement")
            if k in abstract_context
        }
        if safe_keys:
            ctx_summary = f"Abstract context (no names/rows): {json.dumps(safe_keys)}\n"
    return (
        "You are Dukaan Sarthi's strict read-only bounded planner. Output ONE JSON object only.\n"
        "Allowed response shapes:\n"
        '1. {"version": 1, "steps": [{"step_id": "s1", "tool": "<tool_name>", "args": {}, "ref_product_ids_from": "<optional prior step_id>"}]}\n'
        '2. {"version": 1, "status": "needs_clarification", "reason": "<short reason>"}\n'
        '3. {"version": 1, "status": "unsupported", "reason": "<short reason>"}\n'
        "Rules: 1 to 3 steps MAX. Read-only listed tools and allowed_args ONLY. "
        "No SQL, no code, no writes, no form fills, no drafts, no PINs, no approvals, no preferences, no extra keys.\n"
        f"Role: {role}\n{ctx_summary}Allowed read-only tools:\n" + "\n".join(tool_lines) + "\n\n"
        f"Sanitized request: {sanitized_text}\n"
    )


def _validate_ollama_plan(
    parsed: Any,
    role: str,
    registry: ToolRegistry = DEFAULT_TOOL_REGISTRY,
) -> Tuple[Optional[BoundedPlan], str]:
    plan, reason = validate_plan(parsed, role=role, registry=registry)
    if plan is None:
        return None, reason
    if len(plan.steps) > MAX_OLLAMA_PLAN_STEPS:
        return None, "exceeds_ollama_step_limit"
    for step in plan.steps:
        if step.tool not in OLLAMA_READ_ONLY_TOOLS:
            return None, f"ollama_disallowed_tool:{step.tool}"
    return plan, "ok"


def plan_bounded_with_ollama(
    utterance: str,
    role: str = "staff",
    session_id: str = "default",
    model: Optional[str] = None,
    host: str = DEFAULT_OLLAMA_HOST,
    known_names: Optional[List[str]] = None,
    abstract_context: Optional[Dict[str, Any]] = None,
    timeout_sec: float = MAX_OLLAMA_DEADLINE_SEC,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> Dict[str, Any]:
    """
    Single bounded local Ollama planner call (no retries, max 1 concurrent per session, 12s deadline).
    Returns:
      {"ok": True, "kind": "plan", "plan": BoundedPlan, "model_used": str, "sanitized_text": str, "latency_ms": float}
      {"ok": True, "kind": "clarify" | "unsupported", "reason": str, "model_used": str, "sanitized_text": str, "latency_ms": float}
      {"ok": False, "error_kind": str, "error": str}
    """
    base, reason = validate_loopback_host(host)
    if not base:
        return {"ok": False, "error_kind": "blocked_host", "error": f"Blocked non-loopback Ollama host ({reason})."}

    if is_cancelled and is_cancelled():
        return {"ok": False, "error_kind": "cancelled", "error": "Request cancelled."}

    # Reuse Gemini's strict PII/secret/PIN sanitizer: zero customer names/phones/emails/amounts/PINs leave the DB layer.
    sanitized, _mapping, safe = sanitize_for_gemini(utterance, known_names=known_names)
    if not safe:
        return {"ok": False, "error_kind": "unsafe_pii", "error": "Request kept to built-in rules because it contains sensitive details."}

    # Single active generation per session prevents request pile-ups on modest laptops.
    sess_key = str(session_id or "default")
    with _ACTIVE_LOCK:
        if sess_key in _ACTIVE_SESSIONS:
            return {"ok": False, "error_kind": "busy", "error": "A local AI check is already running for this window."}
        _ACTIVE_SESSIONS.add(sess_key)

    t0 = time.monotonic()
    deadline = min(MAX_OLLAMA_DEADLINE_SEC, max(0.3, float(timeout_sec)))
    try:
        # Resolve installed eligible model (prefer qwen2.5:3b if none explicitly picked).
        chosen = str(model or "").strip()
        if chosen:
            if not is_eligible_text_model(chosen):
                return {"ok": False, "error_kind": "missing_model", "error": "Selected Ollama model is not an eligible local text model."}
        else:
            disc = list_ollama_models(host=base, timeout_sec=min(1.5, deadline))
            if not disc["available"]:
                return {"ok": False, "error_kind": disc["error_kind"] or "unavailable", "error": disc["error"]}
            chosen = disc["preferred_model"] or ""
            if not chosen:
                return {"ok": False, "error_kind": "missing_model", "error": "No eligible local text model is installed in Ollama."}

        if is_cancelled and is_cancelled():
            return {"ok": False, "error_kind": "cancelled", "error": "Request cancelled."}

        remaining = deadline - (time.monotonic() - t0)
        if remaining <= 0.2:
            return {"ok": False, "error_kind": "timeout", "error": "Local Ollama request timed out."}

        safe_tools = [
            t for t in DEFAULT_TOOL_REGISTRY.list_tools(role, planner_safe_only=True)
            if t["name"] in OLLAMA_READ_ONLY_TOOLS
        ]
        prompt = _build_ollama_prompt(sanitized, safe_tools, role, abstract_context=abstract_context)
        body = {
            "model": chosen,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {
                "temperature": 0.0,
                "num_predict": 320,
            },
        }

        resp = _post_within(f"{base}/api/generate", body, remaining, is_cancelled)
        if resp is None:
            return {"ok": False, "error_kind": "cancelled", "error": "Request cancelled."}
        if 300 <= resp.status_code < 400:
            return {"ok": False, "error_kind": "redirect_blocked", "error": "Local Ollama redirect was blocked."}
        if resp.status_code == 404:
            return {"ok": False, "error_kind": "missing_model", "error": f"Model '{chosen}' is not installed in local Ollama."}
        if resp.status_code >= 400:
            return {"ok": False, "error_kind": "unavailable", "error": scrub_sensitive_text(f"Local Ollama HTTP {resp.status_code}.")}
        if len(resp.text or "") > MAX_OLLAMA_RESPONSE_CHARS * 4:
            return {"ok": False, "error_kind": "malformed_plan", "error": "Local Ollama response exceeded size limit."}
        outer = resp.json()

        if is_cancelled and is_cancelled():
            return {"ok": False, "error_kind": "cancelled", "error": "Request cancelled."}

        raw_txt = outer.get("response") if isinstance(outer, dict) else None
        if not isinstance(raw_txt, str) or len(raw_txt) > MAX_OLLAMA_RESPONSE_CHARS:
            return {"ok": False, "error_kind": "malformed_plan", "error": "Local Ollama returned an invalid response."}
        raw_txt = re.sub(r"^```(?:json)?|```$", "", raw_txt.strip(), flags=re.MULTILINE).strip()
        parsed = json.loads(raw_txt)
        if not isinstance(parsed, dict):
            return {"ok": False, "error_kind": "malformed_plan", "error": "Local Ollama output was not a JSON object."}
    except json.JSONDecodeError:
        return {"ok": False, "error_kind": "malformed_plan", "error": "Local Ollama returned invalid JSON."}
    except Exception as exc:
        ename = type(exc).__name__.lower()
        kind = "timeout" if "timeout" in ename or "timeout" in str(exc).lower() else "unavailable"
        return {"ok": False, "error_kind": kind, "error": "Local Ollama could not be reached. Staying on built-in offline commands."}
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE_SESSIONS.discard(sess_key)

    latency_ms = round((time.monotonic() - t0) * 1000.0, 1)

    if parsed.get("version") == 1 and parsed.get("status") in ("needs_clarification", "unsupported"):
        if set(parsed.keys()) - {"version", "status", "reason"}:
            return {"ok": False, "error_kind": "malformed_plan", "error": "Unexpected fields in local Ollama response."}
        return {
            "ok": True,
            "kind": "clarify" if parsed["status"] == "needs_clarification" else "unsupported",
            "reason": scrub_sensitive_text(str(parsed.get("reason") or "")[:140]),
            "model_used": chosen,
            "sanitized_text": sanitized,
            "latency_ms": latency_ms,
        }

    plan, p_reason = _validate_ollama_plan(parsed, role=role, registry=DEFAULT_TOOL_REGISTRY)
    if plan is None:
        return {"ok": False, "error_kind": "malformed_plan", "error": f"Rejected unsafe local model plan: {p_reason}"}
    return {
        "ok": True,
        "kind": "plan",
        "plan": plan,
        "model_used": chosen,
        "sanitized_text": sanitized,
        "latency_ms": latency_ms,
    }
