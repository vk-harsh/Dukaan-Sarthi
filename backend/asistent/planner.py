"""
Night 5B Bounded Multi-Step Planner & Local Sequential Executor.

Strict safety guarantees:
  - One plan per turn, 1..5 steps, version == 1.
  - Planner-safe tools ONLY (reads + reversible unsaved purchase-list draft).
    ZERO financial commits, destructive ops, privilege changes, exports, or external comms.
  - Rejects the ENTIRE plan before running step 1 if ANY step has:
      * unknown/extra fields
      * non-allowlisted tool name
      * invalid or out-of-bounds arguments
      * forward reference, self-reference, unknown ref, or cycle
      * role/approval assertions or unsafe strings
  - Executes sequentially with cancellation & role checks before and after every step.
  - On step failure, skips dependent steps while completing safe independent reads ("partial").
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from asistent.context import AssistantContextStore
from asistent.contracts import ErrorCode, ExecutionStatus, localized_error
from asistent.tool_registry import DEFAULT_TOOL_REGISTRY, PLANNER_SAFE_TOOLS, ToolRegistry

PLAN_VERSION = 1
MAX_PLAN_STEPS = 5
MAX_PLAN_SECONDS = 15.0

_ALLOWED_PLAN_KEYS = frozenset({"version", "steps"})
_ALLOWED_STEP_KEYS = frozenset({"step_id", "tool", "args", "ref_product_ids_from"})
_STEP_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,24}$")
_UNSAFE_STR_RE = re.compile(
    r"(?i)\b(drop|delete|truncate|alter|insert|update|pragma|attach|exec|eval|system|cmd|powershell)\b|[\\/]etc[\\/]|win\.ini|\.\.[/\\]|\{\{|\}\}"
)


@dataclass
class PlanStep:
    step_id: str
    tool: str
    args: Dict[str, Any] = field(default_factory=dict)
    ref_product_ids_from: Optional[str] = None


@dataclass
class BoundedPlan:
    version: int
    steps: List[PlanStep]


def _validate_arg_value(tool: str, key: str, val: Any) -> Tuple[bool, str]:
    if isinstance(val, str):
        if len(val) > 80 or _UNSAFE_STR_RE.search(val):
            return False, f"unsafe_string:{key}"
    if key == "horizon":
        if not isinstance(val, int) or isinstance(val, bool) or not (1 <= val <= 30):
            return False, "invalid_horizon"
    elif key == "limit" or key == "top_n":
        if not isinstance(val, int) or isinstance(val, bool) or not (1 <= val <= 10):
            return False, f"invalid_{key}"
    elif key in ("days", "window_days"):
        if not isinstance(val, int) or isinstance(val, bool) or not (1 <= val <= 90):
            return False, f"invalid_{key}"
    elif key == "lead_time_days":
        if not isinstance(val, int) or isinstance(val, bool) or not (1 <= val <= 30):
            return False, "invalid_lead_time_days"
    elif key == "cover_days":
        if not isinstance(val, int) or isinstance(val, bool) or not (1 <= val <= 60):
            return False, "invalid_cover_days"
    elif key == "start_from_tomorrow":
        if not isinstance(val, bool):
            return False, "invalid_start_from_tomorrow"
    elif key == "metric":
        if val not in ("all", "bills", "cash"):
            return False, "invalid_metric"
    elif key == "focus":
        if val not in ("reorder", "runout", "rising", "slow", "dead"):
            return False, "invalid_focus"
    elif key == "product_ids":
        if not isinstance(val, list) or len(val) > 50:
            return False, "invalid_product_ids"
        if not all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in val):
            return False, "invalid_product_id_elem"
    return True, "ok"


def validate_plan(
    raw_plan: Any,
    role: str,
    registry: ToolRegistry = DEFAULT_TOOL_REGISTRY,
) -> Tuple[Optional[BoundedPlan], str]:
    """Validate an entire plan atomically. Returns (BoundedPlan, 'ok') or (None, reason)."""
    if not isinstance(raw_plan, dict):
        return None, "plan_not_object"
    extra = set(raw_plan.keys()) - _ALLOWED_PLAN_KEYS
    if extra:
        return None, f"extra_plan_keys:{sorted(extra)}"
    ver = raw_plan.get("version")
    if ver != PLAN_VERSION or isinstance(ver, bool):
        return None, "invalid_plan_version"
    raw_steps = raw_plan.get("steps")
    if not isinstance(raw_steps, list) or not (1 <= len(raw_steps) <= MAX_PLAN_STEPS):
        return None, "invalid_step_count"

    permitted = {t["name"]: set(t["allowed_args"]) for t in registry.list_tools(role, planner_safe_only=True)}
    seen_ids: set[str] = set()
    parsed: List[PlanStep] = []

    for idx, rs in enumerate(raw_steps):
        if not isinstance(rs, dict):
            return None, f"step_{idx}_not_object"
        s_extra = set(rs.keys()) - _ALLOWED_STEP_KEYS
        if s_extra:
            return None, f"extra_step_keys:{sorted(s_extra)}"
        sid = rs.get("step_id")
        if not isinstance(sid, str) or not _STEP_ID_RE.match(sid):
            return None, f"invalid_step_id:{idx}"
        if sid in seen_ids:
            return None, f"duplicate_step_id:{sid}"
        tool = rs.get("tool")
        if not isinstance(tool, str) or tool not in PLANNER_SAFE_TOOLS or tool not in permitted:
            return None, f"disallowed_tool:{tool}"
        args = rs.get("args") if rs.get("args") is not None else {}
        if not isinstance(args, dict):
            return None, f"invalid_args_object:{sid}"
        bad_keys = set(args.keys()) - permitted[tool]
        if bad_keys:
            return None, f"disallowed_arg_keys:{sorted(bad_keys)}"
        for k, v in args.items():
            ok, reason = _validate_arg_value(tool, k, v)
            if not ok:
                return None, f"{sid}:{reason}"
        ref = rs.get("ref_product_ids_from")
        if ref is not None:
            if not isinstance(ref, str) or ref not in seen_ids:
                # Rejects forward refs, self-refs, unknown refs, and cycles!
                return None, f"invalid_ref:{ref}"
            if "product_ids" not in permitted[tool]:
                return None, f"tool_does_not_accept_product_ids:{tool}"
        seen_ids.add(sid)
        parsed.append(PlanStep(step_id=sid, tool=tool, args=dict(args), ref_product_ids_from=ref))

    return BoundedPlan(version=PLAN_VERSION, steps=parsed), "ok"


def execute_plan(
    plan: BoundedPlan,
    ctx: Any,
    role: str,
    lang: str,
    context_store: AssistantContextStore,
    session_id: str,
    operation_id: str,
    shop_id: str = "default",
    registry: ToolRegistry = DEFAULT_TOOL_REGISTRY,
    max_seconds: float = MAX_PLAN_SECONDS,
) -> Dict[str, Any]:
    """Execute a validated plan sequentially with cancellation, partial-result, and draft-safety handling."""
    t_start = time.monotonic()
    outputs: Dict[str, Dict[str, Any]] = {}
    step_reports: List[Dict[str, Any]] = []
    summaries: List[str] = []
    draft_data: Optional[Dict[str, Any]] = None
    last_product_ids: Optional[List[int]] = None
    last_result_kind: Optional[str] = None
    last_measurement: Optional[str] = None
    any_failed = False
    cancelled = False

    for step in plan.steps:
        if (time.monotonic() - t_start) > max_seconds:
            any_failed = True
            step_reports.append({"step_id": step.step_id, "tool": step.tool, "status": "failed", "reason": "timeout"})
            continue
        if context_store.is_cancelled(session_id, role, operation_id, shop_id):
            cancelled = True
            step_reports.append({"step_id": step.step_id, "tool": step.tool, "status": "cancelled"})
            break

        eff_args = dict(step.args)
        if step.ref_product_ids_from:
            prev = outputs.get(step.ref_product_ids_from)
            if prev is None or prev.get("status") != "succeeded":
                any_failed = True
                step_reports.append({
                    "step_id": step.step_id,
                    "tool": step.tool,
                    "status": "skipped",
                    "reason": f"dependency_failed:{step.ref_product_ids_from}",
                })
                continue
            prev_data = prev.get("data") or {}
            pids = prev_data.get("product_ids")
            if not isinstance(pids, list):
                pids = [int(x["product_id"]) for x in (prev_data.get("items") or []) if isinstance(x, dict) and x.get("product_id")]
            eff_args["product_ids"] = pids

        res = registry.execute(step.tool, eff_args, ctx, role=role, lang=lang)
        if context_store.is_cancelled(session_id, role, operation_id, shop_id):
            cancelled = True
            step_reports.append({"step_id": step.step_id, "tool": step.tool, "status": "cancelled"})
            break

        if not res.get("ok") or res.get("error_code") is not None:
            any_failed = True
            ec = res.get("error_code") or ErrorCode.OPERATION_FAILED
            step_reports.append({"step_id": step.step_id, "tool": step.tool, "status": "failed", "error_code": ec.value if hasattr(ec, "value") else str(ec)})
            outputs[step.step_id] = {"status": "failed", "data": None}
            summaries.append(str(res.get("summary") or res.get("message") or localized_error(ErrorCode.OPERATION_FAILED, lang)))
            continue

        data = res.get("data") or {}
        outputs[step.step_id] = {"status": "succeeded", "data": data}
        step_reports.append({
            "step_id": step.step_id,
            "tool": step.tool,
            "status": "succeeded",
            "latency_ms": res.get("latency_ms"),
            "error_code": res["error_code"].value if res.get("error_code") else None,
        })
        if res.get("summary"):
            summaries.append(str(res["summary"]))
        if isinstance(data.get("product_ids"), list):
            last_product_ids = [int(x) for x in data["product_ids"]]
            last_result_kind = str(data.get("kind") or step.tool)
            last_measurement = str(data.get("measurement") or "")
        if step.tool == "prepare_purchase_list_draft" and data.get("unsaved"):
            draft_data = data
            context_store.set_draft(session_id, role, "purchase_list", data, draft_id=data.get("draft_id"), shop_id=shop_id)

    succeeded_count = sum(1 for r in step_reports if r["status"] == "succeeded")
    if cancelled:
        overall = ExecutionStatus.CANCELLED
    elif succeeded_count == 0:
        overall = ExecutionStatus.FAILED
    elif any_failed:
        overall = ExecutionStatus.UNDERSTOOD  # API exposes execution_status="partial" explicitly
    else:
        overall = ExecutionStatus.SUCCEEDED

    status_label = (
        "cancelled" if cancelled else
        "failed" if succeeded_count == 0 else
        "partial" if any_failed else
        "succeeded"
    )

    return {
        "status_enum": overall,
        "execution_status": status_label,
        "cancelled": cancelled,
        "steps": step_reports,
        "outputs": outputs,
        "summary": "\n\n".join(summaries).strip(),
        "draft_data": draft_data,
        "last_product_ids": last_product_ids,
        "last_result_kind": last_result_kind,
        "last_measurement": last_measurement,
    }
