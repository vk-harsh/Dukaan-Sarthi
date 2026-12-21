"""
3-Tier Speed Router for Asistent.
Routes every request through: Tier 1 (In-App) -> Tier 2 (UIA) -> Tier 3 (Vision).
"""

import logging
import re
import time
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Dict, Optional

from .privacy_router import PrivacyRouterSkill, RequestType
from .safety import ApprovalDecision, ApprovalGate, HumanTakeover
from .uia_driver import UIADriver
from .vision_driver import VisionDriver
from .voice import VoiceCommandSkill

logger = logging.getLogger(__name__)


class RouteTier(Enum):
    TIER_1_IN_APP = "tier_1_in_app"
    TIER_2_UIA = "tier_2_uia"
    TIER_3_VISION = "tier_3_vision"


class ActionType(Enum):
    IN_APP_NAVIGATE = "in_app_navigate"
    IN_APP_CLICK = "in_app_click"
    IN_APP_FILTER = "in_app_filter"
    IN_APP_EXPORT = "in_app_export"
    IN_APP_QUERY = "in_app_query"
    IN_APP_GUIDE = "in_app_guide"
    EXTERNAL_CLICK = "external_click"
    EXTERNAL_TYPE = "external_type"
    EXTERNAL_SCROLL = "external_scroll"
    EXTERNAL_INSPECT = "external_inspect"


@dataclass
class RouteDecision:
    tier: RouteTier
    action: ActionType
    handler: str
    params: Dict[str, Any]
    confidence: float
    reasoning: str


@dataclass
class RouteResult:
    success: bool
    tier_used: RouteTier
    result: Any
    error: Optional[str] = None
    execution_ms: int = 0


class SpeedRouter:
    """
    3-Tier Speed Router for Asistent.
    Tier 1 (~50-200ms): In-app native copilot - uses data-agent-id for direct JSON actions
    Tier 2 (~200-400ms): Windows UI Automation - pywinauto for external apps
    Tier 3 (~1-1.5s): Change-gated Vision - mss + qwen3-vl fallback
    """

    FAST_PATH_COMMANDS = {
        "stop": ActionType.IN_APP_CLICK,
        "cancel": ActionType.IN_APP_CLICK,
        "approve": ActionType.IN_APP_CLICK,
        "confirm": ActionType.IN_APP_CLICK,
        "scroll up": ActionType.EXTERNAL_SCROLL,
        "scroll down": ActionType.EXTERNAL_SCROLL,
        "scroll left": ActionType.EXTERNAL_SCROLL,
        "scroll right": ActionType.EXTERNAL_SCROLL,
        "export pdf": ActionType.IN_APP_EXPORT,
        "export excel": ActionType.IN_APP_EXPORT,
        "export csv": ActionType.IN_APP_EXPORT,
        "undo": ActionType.IN_APP_CLICK,
        "redo": ActionType.IN_APP_CLICK,
        "refresh": ActionType.IN_APP_CLICK,
        "back": ActionType.IN_APP_NAVIGATE,
        "home": ActionType.IN_APP_NAVIGATE,
        "mode guide": ActionType.IN_APP_CLICK,
        "mode approve": ActionType.IN_APP_CLICK,
        "voice on": ActionType.IN_APP_CLICK,
        "voice off": ActionType.IN_APP_CLICK,
    }

    ALLOWED_PROCESS_NAMES = {
        "excel.exe", "tally.exe", "tallyprime.exe", "notepad.exe", "explorer.exe", "dukaan-sarthi.exe",
    }
    ALLOWED_WINDOW_KEYWORDS = ("excel", "tally", "notepad", "dukaan sarthi", "explorer")

    IN_APP_AGENTS = {
        "export-pdf": ActionType.IN_APP_EXPORT,
        "export-excel": ActionType.IN_APP_EXPORT,
        "export-csv": ActionType.IN_APP_EXPORT,
        "filter-data": ActionType.IN_APP_FILTER,
        "refresh-data": ActionType.IN_APP_CLICK,
        "new-chart": ActionType.IN_APP_CLICK,
        "voice-toggle": ActionType.IN_APP_CLICK,
        "asistent-voice-btn": ActionType.IN_APP_CLICK,
        "asistent-mode-guide": ActionType.IN_APP_CLICK,
        "asistent-mode-approve": ActionType.IN_APP_CLICK,
        "asistent-mode-handsfree": ActionType.IN_APP_CLICK,
        "nl-query-input": ActionType.IN_APP_GUIDE,
        "drop-zone": ActionType.IN_APP_GUIDE,
        "settings-local-mode": ActionType.IN_APP_NAVIGATE,
        "nav-dashboard": ActionType.IN_APP_NAVIGATE,
        "nav-data": ActionType.IN_APP_NAVIGATE,
        "nav-insights": ActionType.IN_APP_NAVIGATE,
        "nav-settings": ActionType.IN_APP_NAVIGATE,
        "nav-help": ActionType.IN_APP_NAVIGATE,
    }

    BI_QUERY_HINTS = (
        "sales", "revenue", "bikri", "stock", "inventory", "reorder",
        "gst", "tax", "margin", "profit", "munafa", "top", "best",
        "expensive", "cheapest", "price", "pricing", "cost", "mehenga", "sasta",
        "predict", "forecast", "agle mahine", "bikega", "due", "overdue", "alert",
        "bundle", "combo", "chart", "category", "store", "product", "tally",
        "daily", "monthly", "show", "total", "count", "how many", "average",
    )

    def __init__(
        self,
        privacy_router: PrivacyRouterSkill,
        uia_driver: UIADriver,
        vision_driver: VisionDriver,
        voice_skill: VoiceCommandSkill,
        approval_gate: ApprovalGate,
        human_takeover: HumanTakeover,
    ):
        self.privacy = privacy_router
        self.uia = uia_driver
        self.vision = vision_driver
        self.voice = voice_skill
        self.approval = approval_gate
        self.takeover = human_takeover
        self.current_mode = "guide"  # guide (default), approve, handsfree
        self.auto_mode_enabled = False  # Phase 10 B6: Auto mode OFF by default

    def set_mode(self, mode: str, confirmed: bool = True, source: str = "ui") -> None:
        if mode not in ("guide", "approve", "handsfree"):
            raise ValueError(f"Unsupported mode: {mode}")
        if mode == "handsfree":
            if source == "voice":
                raise PermissionError("Auto mode cannot be enabled by voice alone; requires UI click or typed confirmation.")
            if not confirmed:
                raise PermissionError("Enabling Auto mode requires explicit confirmation.")
            self.auto_mode_enabled = True
        else:
            self.auto_mode_enabled = False
        self.current_mode = mode
        logger.info(f"Assistant mode changed to: {mode} (source={source})")

    def route_text_command(self, command: str, context: Optional[Dict[str, Any]] = None, allow_external: bool = True) -> RouteResult:
        """Route through Tier 1 -> Tier 2 -> Tier 3; only Tier 1 when allow_external is off."""
        start = time.perf_counter()
        context = context or {}
        command_clean = re.sub(r"[.?!,]+$", "", command.lower().strip()).strip()

        # 1. Exact or whole-phrase fast-path match (Tier 1)
        for fast_cmd, action_type in self.FAST_PATH_COMMANDS.items():
            if command_clean == fast_cmd or re.search(rf"\b{re.escape(fast_cmd)}\b", command_clean):
                # Avoid misfiring "stop" inside unrelated phrases like "stop-loss"
                if fast_cmd in ("stop", "cancel", "approve") and len(command_clean.split()) > 2:
                    continue
                return self._execute_tier1(action_type, {"command": fast_cmd, "mode": self.current_mode}, start)

        # 2. Direct data-agent-id match (Tier 1)
        for agent_id, action_type in self.IN_APP_AGENTS.items():
            if agent_id in command_clean or agent_id.replace("-", " ") in command_clean:
                return self._execute_tier1(
                    action_type,
                    {
                        "agent_id": agent_id,
                        "target_agent_id": agent_id,
                        "step_title": f"Use {agent_id}",
                        "instruction": command,
                        "highlight_style": "circle",
                    },
                    start,
                )

        target_app = context.get("target_app", "in_app")

        # 3. Tier 1 in-app BI / guide routing
        if target_app == "in_app" and not context.get("force_uia") and not context.get("force_vision"):
            decision = self._decide_tier1(command, context)
            if decision:
                return self._execute_tier1(decision.action, decision.params, start)

        if not allow_external:
            return RouteResult(
                success=False,
                tier_used=RouteTier.TIER_1_IN_APP,
                result=None,
                error="Controlling other programs and reading the screen are turned off.",
                execution_ms=int((time.perf_counter() - start) * 1000),
            )

        # 4. Tier 2 UIA for external Windows apps
        if target_app != "in_app" or context.get("force_uia"):
            decision = self._decide_tier2(command, context)
            if decision:
                tier2_res = self._execute_tier2(decision, start)
                if tier2_res.success:
                    return tier2_res

        # 5. Tier 3 Vision fallback
        return self._execute_tier3(command, context, start)

    def route_voice_command(self, transcript: str, context: Optional[Dict[str, Any]] = None, allow_external: bool = True) -> RouteResult:
        t_low = transcript.lower()
        if any(k in t_low for k in ("handsfree", "auto mode", "automode")):
            return RouteResult(
                success=False,
                tier_used=RouteTier.TIER_1_IN_APP,
                result=None,
                error="Auto mode cannot be enabled by voice alone; click or confirm in UI.",
                execution_ms=0,
            )
        fast_action = context.get("fast_path_action") if context else None
        if fast_action and fast_action in self.FAST_PATH_COMMANDS:
            return self._execute_tier1(
                self.FAST_PATH_COMMANDS[fast_action],
                {"command": fast_action, "voice": True, "mode": self.current_mode},
                time.perf_counter(),
            )
        return self.route_text_command(transcript, context, allow_external)

    def route_external_action(
        self,
        window_title: str,
        action: str,
        control_name: Optional[str] = None,
        text: Optional[str] = None,
        process_name: Optional[str] = None,
    ) -> RouteResult:
        """Route external Windows app action enforcing Guide / Approve / Hands-Free safety."""
        start = time.perf_counter()

        if self.takeover.is_triggered():
            return RouteResult(
                success=False,
                tier_used=RouteTier.TIER_2_UIA,
                result=None,
                error="Human takeover triggered - automation halted",
                execution_ms=int((time.perf_counter() - start) * 1000),
            )

        if not hasattr(self, "action_log"):
            self.action_log: List[Dict[str, Any]] = []
        if not hasattr(self, "_run_steps"):
            self._run_steps = 0

        # Target-app allowlist check for external actions (process_name AND window_title)
        win_l = (window_title or "").lower()
        proc_l = (process_name or "").lower().strip()
        win_ok = any(allowed in win_l for allowed in self.ALLOWED_WINDOW_KEYWORDS)
        proc_ok = (not proc_l) or (proc_l in self.ALLOWED_PROCESS_NAMES)
        if not (win_ok and proc_ok):
            msg = f"Target app (window='{window_title}', process='{process_name or 'unspecified'}') is not in the allowed automation allowlist."
            self.action_log.append({"ts": time.time(), "window": window_title, "process": process_name, "action": action, "status": "blocked_allowlist", "detail": msg})
            return RouteResult(
                success=False,
                tier_used=RouteTier.TIER_2_UIA,
                result=None,
                error=msg,
                execution_ms=int((time.perf_counter() - start) * 1000),
            )

        # Max steps per run cap in Approve / Auto mode
        if self.current_mode in ("approve", "handsfree") and action in ("click", "type"):
            if self._run_steps >= 10:
                msg = "Maximum automation steps per run (10) reached. Reset run to continue."
                self.action_log.append({"ts": time.time(), "window": window_title, "action": action, "status": "blocked_max_steps", "detail": msg})
                return RouteResult(
                    success=False,
                    tier_used=RouteTier.TIER_2_UIA,
                    result=None,
                    error=msg,
                    execution_ms=int((time.perf_counter() - start) * 1000),
                )
            self._run_steps += 1

        self.action_log.append({"ts": time.time(), "window": window_title, "action": action, "control": control_name, "mode": self.current_mode, "status": "started"})

        effective_action = action
        guide_only = False

        # Guide Mode (default) NEVER clicks or types externally; only inspects/highlights
        if self.current_mode == "guide" and action in ("click", "type"):
            effective_action = "highlight" if control_name else "inspect"
            guide_only = True

        # Approve Mode pauses at approval_gate before external actions
        elif self.current_mode == "approve" and action in ("click", "type"):
            preview = self.uia.execute_action(window_title, "highlight" if control_name else "inspect", control_name)
            risk = "high" if action in ("click", "type") else "medium"
            decision = self.approval.request_approval(
                f"External {action} on '{control_name or window_title}'",
                target_bounds=preview.bounds or None,
                risk_level=risk,
            )
            if decision == ApprovalDecision.SWITCH_TO_GUIDE:
                self.set_mode("guide")
                return RouteResult(
                    success=True,
                    tier_used=RouteTier.TIER_2_UIA,
                    result={"guide_only": True, "switched_to_guide": True, "bounds": preview.bounds},
                    execution_ms=int((time.perf_counter() - start) * 1000),
                )
            if decision != ApprovalDecision.APPROVED:
                return RouteResult(
                    success=False,
                    tier_used=RouteTier.TIER_2_UIA,
                    result={"decision": decision.value},
                    error=f"Action cancelled ({decision.value})",
                    execution_ms=int((time.perf_counter() - start) * 1000),
                )

        # Execute Tier 2 UIA with human takeover armed when mutating
        arm_takeover = effective_action in ("click", "type")
        if arm_takeover:
            self.takeover.set_automating(True)

        try:
            if self.takeover.is_triggered():
                return RouteResult(
                    success=False,
                    tier_used=RouteTier.TIER_2_UIA,
                    result=None,
                    error="Human takeover triggered before execution",
                    execution_ms=int((time.perf_counter() - start) * 1000),
                )
            uia_res = self.uia.execute_action(window_title, effective_action, control_name, text)
            if uia_res.executed:
                payload = asdict(uia_res)
                payload["guide_only"] = guide_only
                return RouteResult(
                    success=True,
                    tier_used=RouteTier.TIER_2_UIA,
                    result=payload,
                    execution_ms=int((time.perf_counter() - start) * 1000),
                )

            logger.info(f"UIA did not execute ({uia_res.error}), falling back to Tier 3 Vision")
            return self._execute_tier3(
                f"{effective_action} {control_name or ''} in {window_title}",
                {"window_title": window_title, "action": effective_action},
                start,
            )
        finally:
            if arm_takeover:
                self.takeover.set_automating(False)

    def _decide_tier1(self, command: str, context: Dict[str, Any]) -> Optional[RouteDecision]:
        target_id = context.get("target_agent_id")
        if target_id and target_id in self.IN_APP_AGENTS:
            return RouteDecision(
                tier=RouteTier.TIER_1_IN_APP,
                action=self.IN_APP_AGENTS[target_id],
                handler="in_app_guide",
                params={"target_agent_id": target_id, "step_title": "Suggested Action", "instruction": command},
                confidence=0.95,
                reasoning="Direct in-app agent ID match",
            )

        cmd_l = command.lower()
        if any(k in cmd_l for k in ("help", "guide", "how do i", "where is", "kaha")):
            suggested_id = "drop-zone" if any(k in cmd_l for k in ("upload", "file", "excel", "csv")) else "nl-query-input"
            if "pdf" in cmd_l:
                suggested_id = "export-pdf"
            elif "excel" in cmd_l:
                suggested_id = "export-excel"
            elif "privacy" in cmd_l or "local" in cmd_l:
                suggested_id = "settings-local-mode"
            return RouteDecision(
                tier=RouteTier.TIER_1_IN_APP,
                action=ActionType.IN_APP_GUIDE,
                handler="in_app_guide",
                params={"target_agent_id": suggested_id, "step_title": "Step Guide", "instruction": command, "highlight_style": "circle"},
                confidence=0.9,
                reasoning="Matched in-app guide request",
            )

        if any(kw in cmd_l for kw in self.BI_QUERY_HINTS):
            return RouteDecision(
                tier=RouteTier.TIER_1_IN_APP,
                action=ActionType.IN_APP_QUERY,
                handler="nl_to_sql",
                params={"question": command, "target_agent_id": "nl-query-input"},
                confidence=0.88,
                reasoning="Matched in-app business intelligence question",
            )

        return None

    def _decide_tier2(self, command: str, context: Dict[str, Any]) -> Optional[RouteDecision]:
        target_app = context.get("target_app")
        if not target_app or target_app == "in_app":
            return None

        uia_apps = ["excel", "explorer", "tally", "notepad", "chrome", "edge", "word", "calc", "mock"]
        if any(app in target_app.lower() for app in uia_apps) or context.get("force_uia"):
            return RouteDecision(
                tier=RouteTier.TIER_2_UIA,
                action=ActionType.EXTERNAL_INSPECT,
                handler="windows_uia_control",
                params={
                    "window_title_regex": target_app,
                    "action": context.get("action", "inspect"),
                    "control_name": context.get("control_name"),
                    "text": context.get("text"),
                },
                confidence=0.85,
                reasoning=f"Known UIA-compatible app: {target_app}",
            )
        return None

    def _execute_tier1(self, action: ActionType, params: Dict[str, Any], start: float) -> RouteResult:
        return RouteResult(
            success=True,
            tier_used=RouteTier.TIER_1_IN_APP,
            result={"action": action.value, "params": params},
            execution_ms=int((time.perf_counter() - start) * 1000),
        )

    def _execute_tier2(self, decision: RouteDecision, start: float) -> RouteResult:
        try:
            uia_res = self.uia.execute_action(
                decision.params.get("window_title_regex", ""),
                decision.params.get("action", "inspect"),
                decision.params.get("control_name"),
                decision.params.get("text"),
            )
            return RouteResult(
                success=uia_res.executed,
                tier_used=RouteTier.TIER_2_UIA,
                result=asdict(uia_res),
                error=uia_res.error,
                execution_ms=int((time.perf_counter() - start) * 1000),
            )
        except Exception as e:
            return RouteResult(
                success=False,
                tier_used=RouteTier.TIER_2_UIA,
                result=None,
                error=str(e),
                execution_ms=int((time.perf_counter() - start) * 1000),
            )

    def _execute_tier3(self, command: str, context: Dict[str, Any], start: float) -> RouteResult:
        privacy_decision = self.privacy.route_request(RequestType.VISION)
        if not privacy_decision.network_allowed and privacy_decision.provider.value != "local_ollama":
            return RouteResult(
                success=False,
                tier_used=RouteTier.TIER_3_VISION,
                result=None,
                error="Vision requires cloud but local mode is enabled",
                execution_ms=int((time.perf_counter() - start) * 1000),
            )
        try:
            region = context.get("region")
            vis_res = self.vision.inspect_screen(command, region)
            return RouteResult(
                success=True,
                tier_used=RouteTier.TIER_3_VISION,
                result=asdict(vis_res),
                execution_ms=int((time.perf_counter() - start) * 1000),
            )
        except Exception as e:
            return RouteResult(
                success=False,
                tier_used=RouteTier.TIER_3_VISION,
                result=None,
                error=str(e),
                execution_ms=int((time.perf_counter() - start) * 1000),
            )


def create_speed_router(
    privacy_router: PrivacyRouterSkill,
    uia_driver: UIADriver,
    vision_driver: VisionDriver,
    voice_skill: VoiceCommandSkill,
    approval_gate: ApprovalGate,
    human_takeover: HumanTakeover,
) -> SpeedRouter:
    return SpeedRouter(privacy_router, uia_driver, vision_driver, voice_skill, approval_gate, human_takeover)
