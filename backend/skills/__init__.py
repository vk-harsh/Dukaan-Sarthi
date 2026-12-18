"""
Modular Agent Skills for Asistent - 10 Skills Package.
Provides typed skill definitions, privacy enforcement, and execution audit logging.
"""

import logging
import time
from dataclasses import asdict, dataclass, is_dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from asistent.privacy_router import PrivacyDecision, PrivacyRouterSkill, RequestType, create_privacy_router
from asistent.router import ActionType, RouteResult, RouteTier, SpeedRouter, create_speed_router
from asistent.safety import (
    ApprovalDecision,
    ApprovalGate,
    HumanTakeover,
    TakeoverReason,
    create_approval_gate,
    create_human_takeover,
)
from asistent.uia_driver import UIAControl, UIADriver, UIAResult, create_uia_driver
from asistent.vision_driver import VisionDriver, VisionResult, create_vision_driver
from asistent.voice import VoiceCommandSkill, VoiceResult, create_voice_skill
from bi_engine.ingestion import DataIngestionSkill, IngestionResult, create_ingestion_skill
from bi_engine.insights import InsightAndExportSkill, InsightResult, create_insight_skill
from bi_engine.nl_to_sql import NLToSQLResult, NLToSQLSkill, create_nl_to_sql_skill

logger = logging.getLogger(__name__)


class SkillName(str, Enum):
    """Names of all 10 modular skills."""
    DATA_INGESTION = "data_ingestion"
    NL_TO_SQL = "nl_to_sql"
    INSIGHT_AND_EXPORT = "insight_and_export"
    IN_APP_GUIDE = "in_app_guide"
    WINDOWS_UIA_CONTROL = "windows_uia_control"
    VISION_SCREEN_INSPECT = "vision_screen_inspect"
    VOICE_COMMAND = "voice_command"
    APPROVAL_GATE = "approval_gate"
    HUMAN_TAKEOVER = "human_takeover"
    PRIVACY_ROUTER = "privacy_router"


@dataclass
class SkillDefinition:
    """Definition of a skill for the agent registry."""
    name: SkillName
    description: str
    input_schema: Dict[str, Any]
    output_schema: Dict[str, Any]
    handler: str


@dataclass
class SkillExecutionLog:
    skill_name: str
    timestamp: float
    duration_ms: int
    local_mode: bool
    success: bool
    error: Optional[str] = None


SKILL_DEFINITIONS: List[SkillDefinition] = [
    SkillDefinition(
        name=SkillName.DATA_INGESTION,
        description="Clean and load messy small-business spreadsheets into local DuckDB.",
        input_schema={
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "table_name": {"type": "string"},
                "sheet_name": {"type": "string"},
            },
            "required": ["file_path"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "table_name": {"type": "string"},
                "row_count": {"type": "integer"},
                "columns": {"type": "array"},
                "sample_rows": {"type": "array"},
            },
        },
        handler="bi_engine.ingestion.DataIngestionSkill.ingest_file",
    ),
    SkillDefinition(
        name=SkillName.NL_TO_SQL,
        description="Convert plain English or Hinglish business questions into safe, verified DuckDB SQL.",
        input_schema={
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "active_tables": {"type": "array", "items": {"type": "string"}},
                "max_rows": {"type": "integer", "default": 500},
            },
            "required": ["question", "active_tables"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "sql": {"type": "string"},
                "rows": {"type": "array"},
                "columns": {"type": "array"},
                "execution_ms": {"type": "integer"},
            },
        },
        handler="bi_engine.nl_to_sql.NLToSQLSkill.generate_sql",
    ),
    SkillDefinition(
        name=SkillName.INSIGHT_AND_EXPORT,
        description="Turn query results into visual ECharts config, KPI cards, takeaways, and PDF/XLSX/CSV exports.",
        input_schema={
            "type": "object",
            "properties": {
                "rows": {"type": "array"},
                "question": {"type": "string"},
                "currency": {"type": "string", "default": "INR"},
                "export_format": {"type": "string", "enum": ["none", "pdf", "xlsx", "csv"], "default": "none"},
            },
            "required": ["rows", "question"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "chart_spec": {"type": "object"},
                "kpi_cards": {"type": "array"},
                "insights": {"type": "array"},
                "export_path": {"type": "string"},
            },
        },
        handler="bi_engine.insights.InsightAndExportSkill.generate_insights",
    ),
    SkillDefinition(
        name=SkillName.IN_APP_GUIDE,
        description="Visually guide the user inside Dukaan Sarthi via spotlight tooltips on data-agent-id targets.",
        input_schema={
            "type": "object",
            "properties": {
                "target_agent_id": {"type": "string"},
                "step_title": {"type": "string"},
                "instruction": {"type": "string"},
                "highlight_style": {"type": "string", "enum": ["circle", "box", "arrow"], "default": "circle"},
            },
            "required": ["target_agent_id", "step_title", "instruction"],
        },
        output_schema={"type": "object", "properties": {"rendered": {"type": "boolean"}, "bounds": {"type": "object"}}},
        handler="asistent.router.SpeedRouter.route_text_command",
    ),
    SkillDefinition(
        name=SkillName.WINDOWS_UIA_CONTROL,
        description="Inspect or interact with external Windows apps (Excel, File Explorer, Tally) using UIA.",
        input_schema={
            "type": "object",
            "properties": {
                "window_title_regex": {"type": "string"},
                "action": {"type": "string", "enum": ["inspect", "highlight", "click", "type"]},
                "control_name": {"type": "string"},
                "text": {"type": "string"},
            },
            "required": ["window_title_regex", "action"],
        },
        output_schema={"type": "object", "properties": {"matched_control": {"type": "string"}, "bounds": {"type": "object"}, "executed": {"type": "boolean"}}},
        handler="asistent.uia_driver.UIADriver.execute_action",
    ),
    SkillDefinition(
        name=SkillName.VISION_SCREEN_INSPECT,
        description="Fallback visual grounding via change-gated mss capture and qwen3-vl / cloud vision.",
        input_schema={
            "type": "object",
            "properties": {"goal": {"type": "string"}, "region": {"type": "object"}},
            "required": ["goal"],
        },
        output_schema={"type": "object", "properties": {"target_bounds": {"type": "object"}, "confidence": {"type": "number"}, "explanation": {"type": "string"}}},
        handler="asistent.vision_driver.VisionDriver.inspect_screen",
    ),
    SkillDefinition(
        name=SkillName.VOICE_COMMAND,
        description="Low-latency voice input with Faster-Whisper STT and fast-path regex intent matching.",
        input_schema={
            "type": "object",
            "properties": {"audio_stream_chunk": {"type": "string"}, "language": {"type": "string", "enum": ["en", "hi", "auto"], "default": "auto"}},
            "required": ["audio_stream_chunk"],
        },
        output_schema={"type": "object", "properties": {"transcript": {"type": "string"}, "fast_path_action": {"type": "string"}}},
        handler="asistent.voice.VoiceCommandSkill.transcribe_audio",
    ),
    SkillDefinition(
        name=SkillName.APPROVAL_GATE,
        description="Pause external actions and display overlay confirmation bar until user responds.",
        input_schema={
            "type": "object",
            "properties": {
                "action_summary": {"type": "string"},
                "target_bounds": {"type": "object"},
                "risk_level": {"type": "string", "enum": ["low", "medium", "high"]},
            },
            "required": ["action_summary", "risk_level"],
        },
        output_schema={"type": "object", "properties": {"decision": {"type": "string", "enum": ["approved", "cancelled", "switch_to_guide"]}}},
        handler="asistent.safety.ApprovalGate.request_approval",
    ),
    SkillDefinition(
        name=SkillName.HUMAN_TAKEOVER,
        description="Instant hardware kill switch on double-Esc within 500ms or >6px mouse move.",
        input_schema={"type": "object", "properties": {"double_esc_window": {"type": "number", "default": 0.5}, "mouse_move_threshold": {"type": "integer", "default": 6}}},
        output_schema={"type": "object", "properties": {"interrupted": {"type": "boolean"}, "reason": {"type": "string"}}},
        handler="asistent.safety.HumanTakeover.is_triggered",
    ),
    SkillDefinition(
        name=SkillName.PRIVACY_ROUTER,
        description="Guarantee financial data stays private. When local_mode_enabled=True, blocks cloud calls.",
        input_schema={
            "type": "object",
            "properties": {"local_mode_enabled": {"type": "boolean", "default": True}, "request_type": {"type": "string", "enum": ["llm", "vision", "stt"]}},
            "required": ["request_type"],
        },
        output_schema={"type": "object", "properties": {"provider": {"type": "string"}, "network_allowed": {"type": "boolean"}}},
        handler="asistent.privacy_router.PrivacyRouterSkill.route_request",
    ),
]


class SkillRegistry:
    """Executes any of the 10 modular skills with privacy checks, logging, and structured JSON output."""

    def __init__(self, skills: Dict[str, Any], guide_callback: Optional[Callable[[Dict[str, Any]], None]] = None):
        self.skills = skills
        self.guide_callback = guide_callback
        self.execution_logs: List[SkillExecutionLog] = []

    def invoke(self, skill_name: SkillName, params: Dict[str, Any]) -> Dict[str, Any]:
        start = time.perf_counter()
        privacy: PrivacyRouterSkill = self.skills["privacy_router"]
        local_mode = privacy.is_local_mode()

        try:
            result = self._dispatch(skill_name, params)
            duration_ms = int((time.perf_counter() - start) * 1000)
            self._record(skill_name.value, duration_ms, local_mode, True, None)
            return result
        except Exception as e:
            duration_ms = int((time.perf_counter() - start) * 1000)
            self._record(skill_name.value, duration_ms, local_mode, False, str(e))
            raise

    def _record(self, name: str, duration_ms: int, local_mode: bool, success: bool, error: Optional[str]) -> None:
        entry = SkillExecutionLog(
            skill_name=name,
            timestamp=time.time(),
            duration_ms=duration_ms,
            local_mode=local_mode,
            success=success,
            error=error,
        )
        self.execution_logs.append(entry)
        if len(self.execution_logs) > 200:
            self.execution_logs = self.execution_logs[-200:]
        logger.info(f"[skill:{name}] success={success} local_mode={local_mode} duration_ms={duration_ms}")

    def _serialize(self, obj: Any) -> Dict[str, Any]:
        if isinstance(obj, dict):
            return obj
        if is_dataclass(obj):
            raw = asdict(obj)
            for k, v in list(raw.items()):
                if isinstance(v, Enum):
                    raw[k] = v.value
            return raw
        return {"value": obj}

    def _dispatch(self, skill_name: SkillName, params: Dict[str, Any]) -> Dict[str, Any]:
        if skill_name == SkillName.DATA_INGESTION:
            res = self.skills["data_ingestion"].ingest_file(
                params["file_path"], params.get("table_name"), params.get("sheet_name")
            )
            return self._serialize(res)

        if skill_name == SkillName.NL_TO_SQL:
            res = self.skills["nl_to_sql"].generate_sql(
                params["question"], params["active_tables"], params.get("max_rows")
            )
            return self._serialize(res)

        if skill_name == SkillName.INSIGHT_AND_EXPORT:
            res = self.skills["insight_and_export"].generate_insights(
                params["rows"], params["question"], params.get("currency", "INR"), params.get("export_format", "none")
            )
            return self._serialize(res)

        if skill_name == SkillName.IN_APP_GUIDE:
            payload = {
                "rendered": True,
                "target_agent_id": params["target_agent_id"],
                "step_title": params["step_title"],
                "instruction": params["instruction"],
                "highlight_style": params.get("highlight_style", "circle"),
                "bounds": params.get("bounds", {"x": 0, "y": 0, "w": 0, "h": 0}),
            }
            if self.guide_callback:
                self.guide_callback(payload)
            return payload

        if skill_name == SkillName.WINDOWS_UIA_CONTROL:
            res = self.skills["uia_driver"].execute_action(
                params["window_title_regex"], params["action"], params.get("control_name"), params.get("text")
            )
            return self._serialize(res)

        if skill_name == SkillName.VISION_SCREEN_INSPECT:
            privacy: PrivacyRouterSkill = self.skills["privacy_router"]
            decision = privacy.route_request(RequestType.VISION)
            if not decision.network_allowed and decision.provider.value != "local_ollama":
                raise PermissionError("Cloud vision blocked in Local Mode")
            res = self.skills["vision_driver"].inspect_screen(params["goal"], params.get("region"))
            return self._serialize(res)

        if skill_name == SkillName.VOICE_COMMAND:
            import base64
            import numpy as np
            raw_b64 = params.get("audio_stream_chunk") or params.get("audio_base64", "")
            audio_bytes = base64.b64decode(raw_b64) if raw_b64 else b""
            if len(audio_bytes) % 2 == 1:
                audio_bytes = audio_bytes[:-1]
            audio_arr = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            if params.get("wake_fast"):
                res = self.skills["voice_skill"].spot_wake_word(audio_arr)
            else:
                res = self.skills["voice_skill"].transcribe_audio(audio_arr, params.get("language", "auto"))
            return self._serialize(res)

        if skill_name == SkillName.APPROVAL_GATE:
            decision = self.skills["approval_gate"].request_approval(
                params["action_summary"], params.get("target_bounds"), params.get("risk_level", "medium")
            )
            return {"decision": decision.value}

        if skill_name == SkillName.HUMAN_TAKEOVER:
            ht: HumanTakeover = self.skills["human_takeover"]
            return {"interrupted": ht.is_triggered(), "reason": ht.get_last_reason()}

        if skill_name == SkillName.PRIVACY_ROUTER:
            pr: PrivacyRouterSkill = self.skills["privacy_router"]
            if "local_mode_enabled" in params:
                pr.set_local_mode(bool(params["local_mode_enabled"]))
            dec = pr.route_request(RequestType(params["request_type"]))
            return {"provider": dec.provider.value, "network_allowed": dec.network_allowed, "reason": dec.reason}

        raise ValueError(f"Unsupported skill: {skill_name}")

    def get_execution_logs(self) -> List[Dict[str, Any]]:
        return [asdict(entry) for entry in self.execution_logs]


def get_skill_definition(name: SkillName) -> SkillDefinition:
    for skill in SKILL_DEFINITIONS:
        if skill.name == name:
            return skill
    raise ValueError(f"Skill not found: {name}")


def get_all_skill_definitions() -> List[SkillDefinition]:
    return SKILL_DEFINITIONS


def create_all_skills(db_path: str = "./data/dukaan.duckdb", export_dir: str = "./exports") -> Dict[str, Any]:
    ingestion = create_ingestion_skill(db_path)
    privacy = create_privacy_router(True)
    nl_to_sql = create_nl_to_sql_skill(ingestion, privacy_router=privacy)
    insights = create_insight_skill(export_dir)
    uia = create_uia_driver()
    vision = create_vision_driver()
    voice = create_voice_skill()
    approval = create_approval_gate()
    takeover = create_human_takeover()
    router = create_speed_router(privacy, uia, vision, voice, approval, takeover)

    return {
        "data_ingestion": ingestion,
        "nl_to_sql": nl_to_sql,
        "insight_and_export": insights,
        "privacy_router": privacy,
        "uia_driver": uia,
        "vision_driver": vision,
        "voice_skill": voice,
        "approval_gate": approval,
        "human_takeover": takeover,
        "speed_router": router,
    }


__all__ = [
    "SkillName",
    "SkillDefinition",
    "SkillExecutionLog",
    "SkillRegistry",
    "SKILL_DEFINITIONS",
    "get_skill_definition",
    "get_all_skill_definitions",
    "create_all_skills",
    "DataIngestionSkill",
    "IngestionResult",
    "NLToSQLSkill",
    "NLToSQLResult",
    "InsightAndExportSkill",
    "InsightResult",
    "PrivacyRouterSkill",
    "PrivacyDecision",
    "RequestType",
    "SpeedRouter",
    "RouteResult",
    "RouteTier",
    "ActionType",
    "UIADriver",
    "UIAResult",
    "UIAControl",
    "VisionDriver",
    "VisionResult",
    "VoiceCommandSkill",
    "VoiceResult",
    "ApprovalGate",
    "HumanTakeover",
    "ApprovalDecision",
    "TakeoverReason",
]
