"""
Main FastAPI Server for Dukaan Sarthi + Asistent.
Provides REST API and WebSocket for the Electron/React frontend.
"""

import asyncio
import base64
import hmac
import io
import json
import logging
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

if sys.platform == "win32":
    # Python asks `cmd /c ver` for the Windows version the first time a library (speech, TLS) wants it,
    # which can flash a terminal over the shop screen. Windows gives the same answer without a process.
    _win = sys.getwindowsversion()
    platform._syscmd_ver = lambda *args, **kwargs: ("Microsoft Windows", str(_win.major), f"{_win.major}.{_win.minor}.{_win.build}")

# Ensure backend directory is importable regardless of launch CWD
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from asistent.command_policy import effective_ai_provider, scrub_sensitive_text
from asistent.command_service import DEFAULT_COMMAND_SERVICE
from asistent.gemini_planner import mask_api_key, names_to_hide, plan_bounded_with_gemini, plan_with_gemini, sanitize_api_error
from asistent.ollama_planner import (
    DEFAULT_OLLAMA_HOST,
    PREFERRED_OLLAMA_MODEL,
    is_eligible_text_model,
    list_ollama_models,
    plan_bounded_with_ollama,
)
from asistent.planner import execute_plan
from asistent.privacy_router import PrivacyRouterSkill, RequestType, create_privacy_router
from asistent.tool_registry import DEFAULT_TOOL_REGISTRY
from asistent.router import RouteResult, SpeedRouter, create_speed_router
from asistent.safety import (
    ApprovalDecision,
    ApprovalGate,
    HumanTakeover,
    TakeoverEvent,
    create_approval_gate,
    create_human_takeover,
)
from asistent.uia_driver import UIADriver, UIAResult, create_uia_driver
from asistent.vision_driver import VisionDriver, VisionResult, create_vision_driver
from asistent.voice import VoiceCommandSkill, VoiceResult, create_voice_skill
from bi_engine.backup import RestoreRecoveryError, recover_interrupted_restore, shop_scope
from bi_engine.hinglish_lexicon import ENGLISH_COMMAND_CATEGORIES, KIRANA_COMMAND_CATEGORIES
from bi_engine.ingestion import DataIngestionSkill, IngestionResult, create_ingestion_skill
from bi_engine.intent_router import route_utterance
from bi_engine.khata import KhataSkill
from bi_engine.live_analytics import LiveAnalytics
from bi_engine.insights import InsightAndExportSkill, InsightResult, create_insight_skill
from bi_engine.maintenance import MaintenanceGate, ShopBusy
from bi_engine.ml_engine import LocalMLEngine, create_ml_engine
from bi_engine.forecast_eval import ForecastCache
from bi_engine.nl_to_sql import NLToSQLResult, NLToSQLSkill, SQLValidationError, create_nl_to_sql_skill
from bi_engine.op_store import OperationalStore, StorageIntegrityError
from bi_engine.purchases import PurchaseService
from bi_engine.security import (
    PIIRedactingFilter,
    SessionAuthManager,
    configure_secure_logging,
    contains_cost_or_profit_column,
    get_or_create_launch_token,
    is_allowed_host,
    is_allowed_origin,
    redact_sensitive_fields,
    render_bill_html,
)
from bi_engine.shop_ops import ShopOperationsService
from capabilities.governor import ResourceGovernor
from capabilities.licensing import verify_offline_license
from capabilities.probe import probe_hardware
from capabilities.profiles import effective_features
from routes.backups import create_backups_router
from routes.core import create_core_router
from routes.home import create_home_router
from routes.packs import create_packs_router
from routes.returns import create_returns_router
from routes.today import create_today_router
from skills import SkillName, SkillRegistry, get_all_skill_definitions

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
LAUNCH_TOKEN = get_or_create_launch_token()


def _resolve_runtime_dir() -> Path:
    env_dir = os.getenv("DUKAAN_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    if getattr(sys, "frozen", False):
        appdata = os.getenv("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(appdata) / "DukaanSarthi"
    return BACKEND_DIR


def _resolve_sample_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / "sample_data"
        if candidate.exists():
            return candidate
    return BACKEND_DIR / "sample_data"


RUNTIME_DIR = _resolve_runtime_dir()
SAMPLE_DATA_DIR = _resolve_sample_dir()

ingestion_skill: Optional[DataIngestionSkill] = None
nl_to_sql_skill: Optional[NLToSQLSkill] = None
insight_skill: Optional[InsightAndExportSkill] = None
ml_engine: Optional[LocalMLEngine] = None
khata_skill: Optional[KhataSkill] = None
op_store: Optional[OperationalStore] = None
shop_ops: Optional[ShopOperationsService] = None
purchases: Optional[PurchaseService] = None
live_analytics: Optional[LiveAnalytics] = None
resource_governor: ResourceGovernor = ResourceGovernor()
maintenance: MaintenanceGate = MaintenanceGate()
# Why the shop may not be opened: an interrupted restore that could be neither finished nor undone.
_closed_reason: str = ""
# What the start-up did about an interrupted restore: "completed" or "rolled_back". Shown once to the owner.
_restore_outcome: Optional[str] = None
# Names the records that are open. Kept here because reading it would wait for the database during a backup.
_scope: str = ""
auth_manager: SessionAuthManager = SessionAuthManager()
privacy_router: Optional[PrivacyRouterSkill] = None
uia_driver: Optional[UIADriver] = None
vision_driver: Optional[VisionDriver] = None
voice_skill: Optional[VoiceCommandSkill] = None
approval_gate: Optional[ApprovalGate] = None
human_takeover: Optional[HumanTakeover] = None
speed_router: Optional[SpeedRouter] = None
skill_registry: Optional[SkillRegistry] = None

# Optional Multi-Engine AI state (API key in-memory only; never written to disk/logs)
_GEMINI_API_KEY: str = ""
_AI_PROVIDER: str = "local"
_OLLAMA_MODEL: str = ""
_STRICT_OFFLINE: bool = False


def _get_ai_provider() -> str:
    return _AI_PROVIDER if _AI_PROVIDER in ("local", "ollama", "gemini") else "local"


def _get_ollama_model() -> str:
    return _OLLAMA_MODEL.strip()


def _get_strict_offline() -> bool:
    return bool(_STRICT_OFFLINE)


def _get_gemini_key() -> str:
    return _GEMINI_API_KEY or os.getenv("DUKAAN_GEMINI_API_KEY", "").strip()

active_websockets: List[WebSocket] = []
main_loop: Optional[asyncio.AbstractEventLoop] = None


def _schedule_broadcast(message: Dict[str, Any]) -> None:
    """Thread-safe WebSocket broadcast helper for callbacks from OS threads."""
    if main_loop is None or main_loop.is_closed():
        return
    try:
        asyncio.run_coroutine_threadsafe(broadcast(message), main_loop)
    except Exception as e:
        logger.debug(f"Could not schedule WS broadcast: {e}")


_wake_word_proc: Optional[subprocess.Popen] = None


def _stop_wake_word_process() -> None:
    global _wake_word_proc
    if _wake_word_proc is not None:
        try:
            if _wake_word_proc.poll() is None:
                _wake_word_proc.terminate()
                _wake_word_proc.wait(timeout=2)
        except Exception:
            try:
                _wake_word_proc.kill()
            except Exception:
                pass
        finally:
            _wake_word_proc = None


def _save_auth(state: Dict[str, Any], event: str) -> None:
    with op_store.transaction() as conn:
        conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('owner_auth', ?)", (json.dumps(state),))
        op_store.audit(event, {"role": state["role"]})


def close_shop(reason: str) -> None:
    """With a reason, every request except the health check is refused and nothing more is written."""
    global _closed_reason
    _closed_reason = reason


def after_restore() -> None:
    """Nothing remembered about the old records may be used with the restored ones."""
    global _scope
    _scope = shop_scope(op_store)
    live_analytics.rebuild()
    auth_manager.save("RESTORE")
    khata_skill._pending_confirmations.clear()
    DEFAULT_COMMAND_SERVICE.context.forget_everyone()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.voice_hardware = None
    global ingestion_skill, nl_to_sql_skill, insight_skill, ml_engine, khata_skill, op_store, shop_ops, privacy_router, auth_manager
    global uia_driver, vision_driver, voice_skill, approval_gate, human_takeover, speed_router
    global skill_registry, main_loop, purchases, live_analytics

    main_loop = asyncio.get_running_loop()
    logger.info("Initializing Dukaan Sarthi backend...")

    data_dir = RUNTIME_DIR / "data"
    exports_dir = RUNTIME_DIR / "exports"
    logs_dir = RUNTIME_DIR / "logs"
    data_dir.mkdir(parents=True, exist_ok=True)
    exports_dir.mkdir(parents=True, exist_ok=True)
    configure_secure_logging(logs_dir)

    db_path = os.getenv("DUKAAN_DB_PATH", str(data_dir / "dukaan.duckdb"))
    op_db_path = os.getenv("DUKAAN_OP_DB_PATH", str(Path(db_path).parent / "dukaan_op.sqlite")) if db_path != ":memory:" else str(data_dir / "dukaan_op.sqlite")

    privacy_router = create_privacy_router(local_mode_enabled=True)
    global _restore_outcome
    close_shop("")
    _restore_outcome = None
    if db_path != ":memory:":
        try:
            _restore_outcome = recover_interrupted_restore(Path(db_path), Path(op_db_path))
        except RestoreRecoveryError as exc:
            logger.critical("Shop stays closed: %s", exc)
            close_shop(str(exc))
            yield
            return
    op_store = OperationalStore(op_db_path)
    op_store.check_clock_sanity()
    global _scope
    _scope = shop_scope(op_store)
    auth_manager = SessionAuthManager(
        initial_pin=os.getenv("DUKAAN_OWNER_PIN"), saved=_read_app_meta_json("owner_auth", None), on_change=_save_auth
    )
    ingestion_skill = create_ingestion_skill(db_path)
    nl_to_sql_skill = create_nl_to_sql_skill(ingestion_skill, privacy_router=privacy_router)
    insight_skill = create_insight_skill(str(exports_dir))
    ml_engine = create_ml_engine(ingestion_skill)
    ml_engine.own_stock = lambda: shop_ops.inventory.stock_status()["items"]
    khata_skill = KhataSkill(ingestion_skill, op_store=op_store)
    shop_ops = ShopOperationsService(op_store, ingestion_skill)
    purchases = PurchaseService(op_store, shop_ops.inventory, shop_ops)
    live_analytics = LiveAnalytics(ingestion_skill, op_store)
    live_analytics.rebuild()

    uia_driver = create_uia_driver()
    vision_driver = create_vision_driver()
    voice_skill = create_voice_skill()

    approval_gate = create_approval_gate(
        overlay_callback=lambda action, payload: _schedule_broadcast({"type": action, **payload})
    )
    human_takeover = create_human_takeover(
        on_takeover=lambda e: _schedule_broadcast({
            "type": "takeover",
            "reason": e.reason.value,
            "timestamp": e.timestamp,
        })
    )
    speed_router = create_speed_router(
        privacy_router, uia_driver, vision_driver, voice_skill, approval_gate, human_takeover
    )

    skill_registry = SkillRegistry(
        skills={
            "data_ingestion": ingestion_skill,
            "nl_to_sql": nl_to_sql_skill,
            "insight_and_export": insight_skill,
            "privacy_router": privacy_router,
            "uia_driver": uia_driver,
            "vision_driver": vision_driver,
            "voice_skill": voice_skill,
            "approval_gate": approval_gate,
            "human_takeover": human_takeover,
            "speed_router": speed_router,
        },
        guide_callback=lambda payload: _schedule_broadcast({"type": "show_spotlight", **payload}),
    )

    if os.getenv("DUKAAN_DISABLE_OS_HOOKS") != "1":
        human_takeover.start()

    try:
        saved_provider = _read_app_meta_json("ai_provider", "local")
        if saved_provider in ("local", "ollama", "gemini"):
            global _AI_PROVIDER
            _AI_PROVIDER = saved_provider
        saved_ollama_model = _read_app_meta_json("ollama_model", "")
        if isinstance(saved_ollama_model, str) and (not saved_ollama_model or is_eligible_text_model(saved_ollama_model)):
            global _OLLAMA_MODEL
            _OLLAMA_MODEL = saved_ollama_model.strip()
        saved_strict = _read_app_meta_json("strict_offline", False)
        if isinstance(saved_strict, bool):
            global _STRICT_OFFLINE
            _STRICT_OFFLINE = saved_strict
        saved_mode = _read_app_meta_json("preferred_copilot_mode", None)
        if saved_mode in ("guide", "approve", "handsfree"):
            speed_router.set_mode(saved_mode, confirmed=True, source="ui")
    except Exception:
        pass

    logger.info("Dukaan Sarthi backend ready")
    yield

    logger.info("Shutting down Dukaan Sarthi backend...")
    _stop_wake_word_process()
    if human_takeover:
        human_takeover.stop()
    if op_store:
        op_store.close()
    if ingestion_skill:
        ingestion_skill.close()


app = FastAPI(
    title="Dukaan Sarthi + Assistant API",
    description="Local BI Engine + Windows Assistant for Small Business",
    version="1.0.4",
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def friendly_unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "detail": "Kaam poora nahi ho paaya (internal error). Kripaya dobara koshish karein ya Support Report dekhein.",
        },
    )

@app.middleware("http")
async def security_guard_middleware(request: Request, call_next):
    """Enforce loopback Host, Origin allowlist, and per-launch token on every HTTP endpoint (B3)."""
    if not is_allowed_host(request.headers.get("host")):
        return JSONResponse(status_code=403, content={"detail": "Forbidden Host header"})
    if not is_allowed_origin(request.headers.get("origin")):
        return JSONResponse(status_code=403, content={"detail": "Forbidden Origin header"})

    if request.method == "OPTIONS":
        return await call_next(request)

    supplied = request.headers.get("x-dukaan-token") or request.query_params.get("token") or ""
    if not hmac.compare_digest(supplied, LAUNCH_TOKEN):
        return JSONResponse(status_code=401, content={"detail": "Missing or invalid launch token"})

    if request.url.path == "/health":
        return await call_next(request)
    if _closed_reason:
        return JSONResponse(status_code=423, content={"detail": f"UNSAFE: {_closed_reason}"})
    writes = request.method != "GET"
    try:
        async with maintenance.request(writes):
            # A window opened before a restore still holds products, bills and approvals of the old records.
            scope = request.headers.get("x-dukaan-shop")
            if writes and scope and scope != _scope:
                return JSONResponse(status_code=409, content={"detail": "SHOP_CHANGED: The shop data was restored. Open this window again."})
            return await call_next(request)
    except ShopBusy as exc:
        return JSONResponse(status_code=423, content={"detail": str(exc)})


# Register CORSMiddleware LAST so it wraps outermost and adds Access-Control-Allow-Origin
# headers even on 401/403 responses from allowed local origins (avoiding opaque browser "Network Error").
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(http://(localhost|127\.0\.0\.1)(:\d+)?|file://.*|app://.*|null)$",
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Dukaan-Token", "X-Dukaan-Session", "X-Dukaan-Shop"],
)


def _current_role(request: Request) -> str:
    return auth_manager.get_role(request.headers.get("x-dukaan-session"))


def _require_owner(request: Request) -> None:
    if _current_role(request) != "owner":
        raise HTTPException(status_code=403, detail="Owner permission required (Staff restricted).")


app.include_router(create_backups_router(lambda: sys.modules[__name__], _require_owner))
app.include_router(create_core_router(lambda: sys.modules[__name__], _require_owner, _current_role))
app.include_router(create_home_router(lambda: sys.modules[__name__], _current_role))
app.include_router(create_packs_router(lambda: sys.modules[__name__], _require_owner))
app.include_router(create_today_router(lambda: sys.modules[__name__], _current_role))


def is_submission_mode() -> bool:
    """Default ON ('1') on `submission` branch; hides unverified prototype features with 404."""
    return os.environ.get("SUBMISSION_MODE", "1").strip().lower() not in {"0", "false", "no", "off"}


def _require_not_submission(feature_name: str) -> None:
    if is_submission_mode():
        raise HTTPException(status_code=404, detail=f"{feature_name} is disabled in SUBMISSION_MODE.")


# ===== Pydantic Models =====

class IngestRequest(BaseModel):
    file_path: str
    table_name: Optional[str] = None
    sheet_name: Optional[str] = None


class SampleLoadRequest(BaseModel):
    filename: str
    table_name: Optional[str] = None


class NLToSQLRequest(BaseModel):
    question: str
    active_tables: List[str]
    max_rows: Optional[int] = 500


class QueryRequest(BaseModel):
    sql: str


class InsightRequest(BaseModel):
    rows: List[Dict[str, Any]]
    question: str
    currency: str = "INR"
    export_format: Optional[str] = "none"


class VoiceRequest(BaseModel):
    audio_base64: str
    language: str = "auto"


class UIARequest(BaseModel):
    window_title_regex: str
    action: str = "inspect"
    control_name: Optional[str] = None
    text: Optional[str] = None


class VisionRequest(BaseModel):
    goal: str
    region: Optional[Dict[str, int]] = None


class ApprovalResponse(BaseModel):
    decision: str


class ModeRequest(BaseModel):
    mode: str
    confirmed: bool = False
    source: str = "ui"


class ChatRequest(BaseModel):
    message: str
    context: Optional[Dict[str, Any]] = None


class GuideRequest(BaseModel):
    target_agent_id: str
    step_title: str
    instruction: str
    highlight_style: str = "circle"


class LocalModeRequest(BaseModel):
    enabled: bool


class ExplainRequest(BaseModel):
    sql: str


class KhataParseRequest(BaseModel):
    text: str
    active_table: Optional[str] = None


class KhataCommitRequest(BaseModel):
    customer: str
    item: str
    quantity: float
    unit: str = "unit"
    action: str = "udhaar_debit"
    amount: float = 0.0
    confirmed: bool = False
    idempotency_key: Optional[str] = None
    confirmation_id: Optional[str] = None
    assistant_approval: Optional[Dict[str, Any]] = None


class RoleSwitchRequest(BaseModel):
    role: str
    pin: Optional[str] = None


class OwnerPinRequest(BaseModel):
    pin: str
    current_pin: str = ""


class OwnerPinResetRequest(BaseModel):
    pin: str
    recovery_code: str


class ForecastRequest(BaseModel):
    table_name: str
    target_month: Optional[int] = None
    question: Optional[str] = None
    top_n: int = 10


# ===== WebSocket =====

async def broadcast(message: Dict[str, Any]) -> None:
    dead: List[WebSocket] = []
    for ws in list(active_websockets):
        try:
            await ws.send_json(message)
        except Exception:
            dead.append(ws)
    for ws in dead:
        if ws in active_websockets:
            active_websockets.remove(ws)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    if not is_allowed_host(websocket.headers.get("host")) or not is_allowed_origin(websocket.headers.get("origin")):
        await websocket.close(code=1008)
        return
    supplied = websocket.headers.get("x-dukaan-token") or websocket.query_params.get("token") or ""
    if not hmac.compare_digest(supplied, LAUNCH_TOKEN):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    active_websockets.append(websocket)
    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
            elif msg_type == "approval_response" and approval_gate:
                try:
                    approval_gate.respond(ApprovalDecision(data.get("decision")))
                except Exception:
                    pass
    except WebSocketDisconnect:
        if websocket in active_websockets:
            active_websockets.remove(websocket)


# ===== BI Engine Endpoints =====

@app.post("/api/ingest", response_model=Dict[str, Any])
async def ingest_file(request: IngestRequest):
    try:
        res = skill_registry.invoke(
            SkillName.DATA_INGESTION,
            {
                "file_path": request.file_path,
                "table_name": request.table_name,
                "sheet_name": request.sheet_name,
            },
        )
        return {"success": True, **res}
    except Exception as e:
        logger.error(f"Ingest error: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/ingest/upload", response_model=Dict[str, Any])
async def ingest_upload(
    file: UploadFile = File(...),
    table_name: Optional[str] = Form(None),
    sheet_name: Optional[str] = Form(None),
):
    tmp_path: Optional[str] = None
    try:
        suffix = Path(file.filename or "upload.csv").suffix or ".csv"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = tmp.name

        derived_name = table_name or Path(file.filename or "dataset").stem
        res = skill_registry.invoke(
            SkillName.DATA_INGESTION,
            {"file_path": tmp_path, "table_name": derived_name, "sheet_name": sheet_name},
        )
        return {"success": True, **res}
    except Exception as e:
        logger.error(f"Upload ingest error: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


@app.get("/api/sample-datasets")
async def list_sample_datasets():
    if not SAMPLE_DATA_DIR.exists():
        return {"datasets": []}
    files = sorted(
        f.name for f in SAMPLE_DATA_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in (".csv", ".xlsx", ".xls")
    )
    return {"datasets": files}


@app.post("/api/sample-datasets/load", response_model=Dict[str, Any])
async def load_sample_dataset(request: SampleLoadRequest):
    candidate = (SAMPLE_DATA_DIR / Path(request.filename).name).resolve()
    if not candidate.exists() or candidate.parent != SAMPLE_DATA_DIR.resolve():
        raise HTTPException(status_code=404, detail=f"Sample dataset not found: {request.filename}")
    try:
        res = skill_registry.invoke(
            SkillName.DATA_INGESTION,
            {"file_path": str(candidate), "table_name": request.table_name or candidate.stem},
        )
        return {"success": True, **res}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/sample-datasets/reset-demo", response_model=Dict[str, Any])
async def reset_demo_dataset():
    """Reload seeded synthetic demo dataset cleanly without touching real store tables (I3)."""
    candidate = (SAMPLE_DATA_DIR / "supermart_2yr_sales.csv").resolve()
    if not candidate.exists():
        raise HTTPException(status_code=404, detail="Demo CSV supermart_2yr_sales.csv not found.")
    try:
        res = skill_registry.invoke(
            SkillName.DATA_INGESTION,
            {"file_path": str(candidate), "table_name": "supermart_2yr_sales"},
        )
        return {"success": True, "demo_badge": "Demo Data (Synthetic Sample)", **res}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/tables")
async def list_tables():
    return {"tables": ingestion_skill.list_tables()}


@app.get("/api/tables/{table_name}/schema")
async def get_table_schema(table_name: str):
    try:
        return {"schema": ingestion_skill.get_table_schema(table_name)}
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/explain", response_model=Dict[str, Any])
async def explain_sql_endpoint(request: ExplainRequest, http_req: Request):
    try:
        role = _current_role(http_req)
        if role == "staff" and contains_cost_or_profit_column(request.sql):
            raise HTTPException(status_code=403, detail="Staff role cannot explain queries touching cost or profit columns.")
        nl_to_sql_skill._validate_sql(request.sql)
        return redact_sensitive_fields({"success": True, **nl_to_sql_skill.explain_sql(request.sql)}, role)
    except HTTPException:
        raise
    except SQLValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/nl2sql", response_model=Dict[str, Any])
async def nl_to_sql(request: NLToSQLRequest, http_req: Request):
    try:
        role = _current_role(http_req)
        q_l = request.question.lower()
        target_tbl = request.active_tables[0] if request.active_tables else ""

        if ml_engine and target_tbl:
            if not is_submission_mode() and any(k in q_l for k in ("diwali", "holi", "festival", "rakhi", "navratri", "eid")):
                t0 = time.perf_counter()
                fp = ml_engine.festival_planner(target_tbl, target_month=ml_engine.parse_target_month(request.question) if any(m in q_l for m in ("holi", "diwali")) else None)
                if "diwali" in q_l:
                    fp = ml_engine.festival_planner(target_tbl, target_month=11)
                elif "holi" in q_l:
                    fp = ml_engine.festival_planner(target_tbl, target_month=3)
                rows = fp["plans"]
                cols = list(rows[0].keys()) if rows else []
                elapsed_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
                return redact_sensitive_fields({
                    "success": True,
                    "sql": f"-- Indian Festival Demand Plan ({fp['festival']})",
                    "rows": rows,
                    "columns": cols,
                    "execution_ms": elapsed_ms,
                    "retries": 0,
                    "ml_summary": fp["summary"],
                    "interpreted_as": f"Festival stock plan for {fp['festival']}",
                }, role)

            if any(k in q_l for k in ("predict", "forecast", "agle mahine", "भविष्य", "बिकेगा", "expected sales")):
                t0 = time.perf_counter()
                m_num = ml_engine.parse_target_month(request.question)
                fc = ml_engine.forecast_monthly_demand(target_tbl, target_month=m_num)
                rows = fc["predictions"]
                cols = list(rows[0].keys()) if rows else []
                elapsed_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
                return redact_sensitive_fields({
                    "success": True,
                    "sql": f"-- Statistical Seasonal Forecast for {fc['target_month_name']} ({fc.get('months_analyzed', 0)} months history)",
                    "rows": rows,
                    "columns": cols,
                    "execution_ms": elapsed_ms,
                    "retries": 0,
                    "ml_summary": fc["summary"],
                    "interpreted_as": f"Statistical seasonal demand forecast for {fc['target_month_name']}",
                    "data_period": f"Forecast for {fc['target_month_name']} ({fc.get('months_analyzed', 0)} months history)",
                }, role)

            if not is_submission_mode() and any(k in q_l for k in ("pricing", "increase price", "decrease price", "price suggestion", "reprice", "daam", "कीमत बढ़ा")):
                t0 = time.perf_counter()
                pr = ml_engine.suggest_pricing(target_tbl)
                rows = pr["suggestions"]
                cols = list(rows[0].keys()) if rows else []
                elapsed_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
                return redact_sensitive_fields({
                    "success": True,
                    "sql": f"-- Supply-Demand Pricing Optimizer ({pr['counts']['increase']} increase, {pr['counts']['decrease']} decrease)",
                    "rows": rows,
                    "columns": cols,
                    "execution_ms": elapsed_ms,
                    "retries": 0,
                    "ml_summary": pr["summary"],
                    "interpreted_as": "Supply-demand dynamic pricing suggestions",
                }, role)

        res = skill_registry.invoke(
            SkillName.NL_TO_SQL,
            {
                "question": request.question,
                "active_tables": request.active_tables,
                "max_rows": request.max_rows,
            },
        )
        if role == "staff" and contains_cost_or_profit_column(str(res.get("sql", ""))):
            res = redact_sensitive_fields(res, role)
            if isinstance(res.get("rows"), list):
                res["rows"] = redact_sensitive_fields(res["rows"], role)
        return redact_sensitive_fields({"success": True, **res}, role)
    except SQLValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"NL2SQL error: {e}")
        raise HTTPException(status_code=400, detail=str(e))


# ===== ML & Smart Alerts Endpoints =====

@app.get("/api/ml/alerts/{table_name}")
async def ml_alerts(table_name: str, http_req: Request):
    try:
        role = _current_role(http_req)
        return redact_sensitive_fields({"success": True, **ml_engine.compute_alerts_and_reorder(table_name)}, role)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/ml/forecast")
async def ml_forecast(request: ForecastRequest, http_req: Request):
    try:
        role = _current_role(http_req)
        m_num = request.target_month
        if m_num is None and request.question:
            m_num = ml_engine.parse_target_month(request.question)
        return redact_sensitive_fields({"success": True, **ml_engine.forecast_monthly_demand(request.table_name, target_month=m_num, top_n=request.top_n)}, role)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/ml/pricing/{table_name}")
async def ml_pricing(table_name: str, http_req: Request):
    _require_not_submission("Pricing Optimizer")
    try:
        role = _current_role(http_req)
        res = ml_engine.suggest_pricing(table_name)
        return redact_sensitive_fields({"success": True, **res}, role)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/ml/segments/{table_name}")
async def ml_segments(table_name: str, http_req: Request):
    try:
        return redact_sensitive_fields({"success": True, **ml_engine.segment_abc_xyz(table_name)}, _current_role(http_req))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/ml/basket/{table_name}")
async def ml_basket(table_name: str, http_req: Request):
    try:
        return redact_sensitive_fields({"success": True, **ml_engine.market_basket(table_name)}, _current_role(http_req))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/ml/festivals/{table_name}")
async def ml_festivals(table_name: str, http_req: Request, target_month: Optional[int] = None):
    _require_not_submission("Festival Planner")
    try:
        return redact_sensitive_fields({"success": True, **ml_engine.festival_planner(table_name, target_month=target_month)}, _current_role(http_req))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/ml/clearance/{table_name}")
async def ml_clearance(table_name: str, http_req: Request):
    _require_not_submission("Clearance Combos")
    try:
        return redact_sensitive_fields({"success": True, **ml_engine.clearance_combos(table_name)}, _current_role(http_req))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/ml/gst/{table_name}")
async def ml_gst(table_name: str, http_req: Request):
    try:
        return redact_sensitive_fields({"success": True, **ml_engine.gst_summary(table_name)}, _current_role(http_req))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/ml/udhaar/{table_name}")
async def ml_udhaar(table_name: str, http_req: Request):
    try:
        return redact_sensitive_fields({"success": True, **ml_engine.udhaar_risk(table_name)}, _current_role(http_req))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/khata/parse", response_model=Dict[str, Any])
async def khata_parse(request: KhataParseRequest):
    try:
        return {"success": True, **khata_skill.parse_command(request.text, request.active_table)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


def _assistant_shop_id() -> str:
    """Strictly server-derived shop identity — never trust client-supplied shop_id."""
    return str(RUNTIME_DIR.name or "default").strip()[:64] or "default"


def _authorize_assistant_commit(
    http_req: Request,
    approval: Optional[Dict[str, Any]],
    kind: str,
    transaction: Dict[str, Any],
) -> Optional[str]:
    """
    Atomic one-use authorization gate called directly before committing an assistant-originated
    financial write. Returns the idempotency key to store, or None for ordinary manual saves
    where `approval` is omitted.

    The reviewed form's own key is used when it has one, so pressing Save again on the same form
    after a lost reply finds the first save instead of making a second one.
    """
    if approval is None:
        return None
    if not isinstance(approval, dict):
        raise HTTPException(status_code=409, detail="STALE_DRAFT")
    role = _current_role(http_req)
    shop_id = _assistant_shop_id()
    session_id = str(approval.get("session_id") or "").strip()
    if not session_id:
        raise HTTPException(status_code=403, detail="Missing scoped session_id for assistant approval.")
    input_source = str(approval.get("input_source") or "typed")
    if input_source in ("microphone", "wake_word"):
        raise HTTPException(status_code=403, detail="SPOKEN_CONFIRM_FORBIDDEN: explicit manual review click required.")
    op_id = str(approval.get("operation_id") or "").strip()
    if not op_id:
        raise HTTPException(status_code=409, detail="STALE_DRAFT: missing operation_id.")
    draft_id = str(approval["draft_id"]) if approval.get("draft_id") else None
    draft_rev = int(approval["draft_revision"]) if approval.get("draft_revision") is not None else None
    if input_source != "manual":
        raise HTTPException(status_code=409, detail="STALE_DRAFT: review required.")
    tok, err = DEFAULT_COMMAND_SERVICE.context.validate_confirmation(
        session_id=session_id,
        role=role,
        input_source=input_source,
        operation_id=op_id,
        expected_draft_revision=draft_rev,
        expected_draft_id=draft_id,
        expected_transaction={"kind": kind, "body": {k: v for k, v in transaction.items() if k != "assistant_approval"}},
        shop_id=shop_id,
        consume=True,
    )
    if err is not None or tok is None:
        code = err.value if err else "STALE_DRAFT"
        status = 403 if code in ("PERMISSION_REQUIRED", "SPOKEN_CONFIRM_FORBIDDEN") else 409
        raise HTTPException(status_code=status, detail=f"{code}: assistant approval rejected.")
    return str(transaction.get("idempotency_key") or f"asst:{tok.operation_id}")


@app.post("/api/khata/commit", response_model=Dict[str, Any])
async def khata_commit(http_req: Request, request: KhataCommitRequest):
    asst_idem = _authorize_assistant_commit(
        http_req,
        request.assistant_approval,
        "khata", request.model_dump(exclude_unset=True),
    )
    try:
        return {
            "success": True,
            **khata_skill.commit_entry(
                customer=request.customer,
                item=request.item,
                quantity=request.quantity,
                unit=request.unit,
                action=request.action,
                amount=request.amount,
                confirmed=request.confirmed,
                idempotency_key=asst_idem or request.idempotency_key,
                confirmation_id=request.confirmation_id,
            ),
        }
    except Exception as e:
        raise HTTPException(status_code=409 if str(e).startswith("SAVE_CONFLICT:") else 400, detail=str(e))


@app.post("/api/khata/undo", response_model=Dict[str, Any])
async def khata_undo():
    try:
        return {"success": True, **khata_skill.undo_last_entry()}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/khata/entries")
async def khata_entries():
    return {"success": True, **khata_skill.list_entries()}


@app.get("/api/system/clock-check")
async def system_clock_check():
    if not op_store:
        return {"clock_sane": True, "warnings": []}
    return op_store.check_clock_sanity(auto_update=False)


def _read_app_meta_json(key: str, default: Any) -> Any:
    if not op_store:
        return default
    with op_store._lock:
        row = op_store.conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value"])
    except Exception:
        return default


def _write_app_meta_json(key: str, value: Any) -> None:
    if not op_store:
        return
    with op_store.transaction() as conn:
        conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)", (key, json.dumps(value)))


def _build_capabilities_snapshot(*, for_voice: bool = False) -> Dict[str, Any]:
    data_dir = RUNTIME_DIR / "data"
    # Speech chunks reuse the last computer check. Always re-evaluate owner switches and licence.
    hw = getattr(app.state, "voice_hardware", None) if for_voice else None
    if hw is None:
        hw = probe_hardware(data_dir=data_dir)
        app.state.voice_hardware = hw
    lic_path = data_dir / "license.json"
    lic_doc = json.loads(lic_path.read_text(encoding="utf-8")) if lic_path.exists() else None
    meta_last = None
    trial_start = None
    if op_store:
        with op_store._lock:
            r1 = op_store.conn.execute("SELECT value FROM app_meta WHERE key = 'last_seen_epoch'").fetchone()
            if r1:
                meta_last = float(r1["value"])
            r2 = op_store.conn.execute("SELECT value FROM app_meta WHERE key = 'trial_started_epoch'").fetchone()
            if r2:
                trial_start = float(r2["value"])
            else:
                trial_start = time.time()
                with op_store.transaction() as conn:
                    conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('trial_started_epoch', ?)", (str(trial_start),))
    lic_status = verify_offline_license(
        lic_doc,
        machine_code=hw.machine_code,
        last_seen_epoch=meta_last,
        trial_started_epoch=trial_start,
    )
    switches = _read_app_meta_json("owner_switches", {})
    if lic_status.feature_overrides:
        merged_switches = {**lic_status.feature_overrides, **switches}
    else:
        merged_switches = switches
    resolved = effective_features(hw, lic_status.plan, merged_switches)
    resource_governor.apply_profile(resolved)
    setup_state = _read_app_meta_json("setup_state", {"completed": False, "language": "hinglish"})
    return {
        "success": True,
        "submission_mode": is_submission_mode(),
        "recommendation_only": is_submission_mode(),
        "hardware": hw.to_dict(),
        "license": lic_status.to_dict(),
        "resolved": resolved,
        "owner_switches": switches,
        "wake_word_active": bool(_wake_word_proc is not None and _wake_word_proc.poll() is None),
        "setup_state": setup_state,
    }


# The hardware check runs slow Windows commands. Plain `def` keeps those in a worker thread, away from the bill counter.
@app.get("/api/system/capabilities")
def get_system_capabilities():
    return _build_capabilities_snapshot()


@app.post("/api/system/setup")
def save_system_setup(http_req: Request, payload: Dict[str, Any] = Body(...)):
    _require_owner(http_req)
    switches = dict(_read_app_meta_json("owner_switches", {}))
    if isinstance(payload.get("owner_switches"), dict):
        switches.update({str(k): bool(v) for k, v in payload["owner_switches"].items()})
    mode_choice = payload.get("mode_choice")  # "keyboard" | "voice" | "all"
    if mode_choice == "keyboard":
        switches["voice_enabled"] = False
        switches["wake_word_enabled"] = False
        resource_governor.unload_voice_model()
    elif mode_choice in ("voice", "all"):
        switches["voice_enabled"] = True
    if "wake_word_enabled" in payload:
        switches["wake_word_enabled"] = bool(payload.get("wake_word_enabled"))
    if switches.get("voice_enabled") is False:
        resource_governor.unload_voice_model()
        switches["wake_word_enabled"] = False
    _write_app_meta_json("owner_switches", switches)

    setup_prev = _read_app_meta_json("setup_state", {"completed": False, "language": "hinglish"})
    setup_next = {
        "completed": bool(payload.get("completed", setup_prev.get("completed", True))),
        "language": str(payload.get("language", setup_prev.get("language", "hinglish"))),
        "mode_choice": str(mode_choice or setup_prev.get("mode_choice", "keyboard")),
        "data_source_choice": str(payload.get("data_source_choice", setup_prev.get("data_source_choice", "demo"))),
    }
    _write_app_meta_json("setup_state", setup_next)
    _stop_wake_word_process()  # the in-app listener (/api/asistent/wake-spot) replaced it
    return _build_capabilities_snapshot()


@app.post("/api/license/activate")
def activate_license(http_req: Request, license_doc: Dict[str, Any] = Body(...)):
    _require_not_submission("Offline Licence Activation")
    _require_owner(http_req)
    data_dir = RUNTIME_DIR / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    hw = probe_hardware(data_dir=data_dir)
    status = verify_offline_license(license_doc, machine_code=hw.machine_code)
    if not status.valid:
        raise HTTPException(status_code=400, detail=status.reason)
    (data_dir / "license.json").write_text(json.dumps(license_doc, indent=2), encoding="utf-8")
    return _build_capabilities_snapshot()


@app.get("/api/system/support-report")
def export_support_report():
    """Export E9 redacted diagnostics zip (hardware, versions, redacted logs, migration state — NO customer data)."""
    snap = _build_capabilities_snapshot()
    log_path = RUNTIME_DIR / "logs" / "dukaan_sarthi.log"
    redacted_lines: List[str] = []
    if log_path.exists():
        flt = PIIRedactingFilter()
        for line in log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]:
            rec = logging.LogRecord("support", logging.INFO, "", 0, line, (), None)
            flt.filter(rec)
            redacted_lines.append(rec.msg)
    mig_ver = op_store.current_version() if op_store else 0
    versions = {
        "python": sys.version,
        "platform": sys.platform,
        "migration_version": mig_ver,
        "app_version": "1.0.4",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("hardware_probe.json", json.dumps(snap["hardware"], indent=2))
        zf.writestr("license_status.json", json.dumps(snap["license"], indent=2))
        zf.writestr("resolved_profile.json", json.dumps(snap["resolved"], indent=2))
        zf.writestr("versions.json", json.dumps(versions, indent=2))
        zf.writestr("migration_state.json", json.dumps({"sqlite_schema_version": mig_ver}, indent=2))
        zf.writestr("redacted_logs.txt", "\n".join(redacted_lines) or "No logs recorded yet.")
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="dukaan_sarthi_support_report.zip"'},
    )


# ===== Phase 14 Core Shop Endpoints (F0-F6) =====

@app.get("/api/ai/config")
async def get_ai_config():
    key = _get_gemini_key()
    provider = _get_ai_provider()
    ollama_model = _get_ollama_model()
    strict_off = _get_strict_offline()
    local_on = privacy_router.is_local_mode() if privacy_router else True
    sub_on = is_submission_mode()
    eff_raw = effective_ai_provider(provider, local_mode=local_on, submission_mode=sub_on, strict_offline=strict_off)
    eff = "local" if (eff_raw == "gemini" and not key) else eff_raw
    ollama_allowed = not sub_on and not strict_off
    return {
        "success": True,
        "ai_provider": provider,
        "effective_provider": eff,
        "ollama_model": ollama_model,
        "preferred_ollama_model": PREFERRED_OLLAMA_MODEL,
        "ollama_host": DEFAULT_OLLAMA_HOST,
        "ollama_allowed": ollama_allowed,
        "strict_offline": strict_off,
        "local_mode": local_on,
        "submission_mode": sub_on,
        "has_key": bool(key),
        "masked_key": mask_api_key(key) if key else "",
        "privacy_notice": (
            "Submission mode is ON — 0 model calls (neither local Ollama nor cloud Gemini) are allowed."
            if sub_on
            else "Strict offline mode is ON — 0 model calls (including local Ollama discovery) are allowed."
            if strict_off
            else "Optional local Ollama is ON (loopback 127.0.0.1:11434 only, read-only, 0 cloud calls)."
            if eff == "ollama"
            else "Offline/Local mode is ON — 0 cloud calls are allowed."
            if local_on
            else "Built-in offline commands are default (0 model calls). Queries go to Google Gemini ONLY while Gemini AI is ON."
        ),
    }


@app.post("/api/ai/config")
async def set_ai_config(http_req: Request, payload: Dict[str, Any] = Body(...)):
    global _AI_PROVIDER, _GEMINI_API_KEY, _OLLAMA_MODEL, _STRICT_OFFLINE
    _require_owner(http_req)
    provider = str(payload.get("ai_provider", _AI_PROVIDER)).strip().lower()
    if provider not in ("local", "ollama", "gemini"):
        raise HTTPException(status_code=400, detail="ai_provider must be 'local', 'ollama', or 'gemini'")
    if "api_key" in payload:
        new_key = str(payload.get("api_key") or "").strip()
        _GEMINI_API_KEY = new_key
    elif payload.get("clear_key"):
        _GEMINI_API_KEY = ""
    if "ollama_model" in payload:
        raw_model = str(payload.get("ollama_model") or "").strip()
        if raw_model and not is_eligible_text_model(raw_model):
            raise HTTPException(status_code=400, detail="Selected Ollama model is not an eligible local text model.")
        _OLLAMA_MODEL = raw_model
        _write_app_meta_json("ollama_model", raw_model)
    if "strict_offline" in payload:
        _STRICT_OFFLINE = bool(payload.get("strict_offline"))
        _write_app_meta_json("strict_offline", _STRICT_OFFLINE)

    key = _get_gemini_key()
    if provider == "gemini" and not key:
        _AI_PROVIDER = "local"
        _write_app_meta_json("ai_provider", "local")
        raise HTTPException(status_code=400, detail="Gemini API key required before switching to Gemini AI mode.")

    _AI_PROVIDER = provider
    _write_app_meta_json("ai_provider", provider)
    local_on = privacy_router.is_local_mode() if privacy_router else True
    sub_on = is_submission_mode()
    eff_raw = effective_ai_provider(_AI_PROVIDER, local_mode=local_on, submission_mode=sub_on, strict_offline=_STRICT_OFFLINE)
    eff = "local" if (eff_raw == "gemini" and not key) else eff_raw
    return {
        "success": True,
        "ai_provider": _AI_PROVIDER,
        "effective_provider": eff,
        "ollama_model": _OLLAMA_MODEL,
        "preferred_ollama_model": PREFERRED_OLLAMA_MODEL,
        "ollama_host": DEFAULT_OLLAMA_HOST,
        "ollama_allowed": not sub_on and not _STRICT_OFFLINE,
        "strict_offline": _STRICT_OFFLINE,
        "local_mode": local_on,
        "submission_mode": sub_on,
        "has_key": bool(key),
        "masked_key": mask_api_key(key) if key else "",
    }


@app.get("/api/intent/commands")
async def get_intent_commands(lang: Optional[str] = None):
    if lang == "en":
        return {"success": True, "categories": ENGLISH_COMMAND_CATEGORIES}
    return {"success": True, "categories": KIRANA_COMMAND_CATEGORIES}


# Shared between requests; entries are keyed by date and by the state of the bills.
_FORECAST_CACHE = ForecastCache()


class _ServicesAdapter:
    """Lightweight adapter exposing active shop services to allowlisted assistant tools."""
    def __init__(self, ops: Any, ing: Any) -> None:
        self.shop_ops = ops
        self.ingestion_skill = ing
        self.forecast_cache = _FORECAST_CACHE


@app.get("/api/assistant/tools")
async def list_assistant_tools(http_req: Request):
    role = _current_role(http_req)
    return {"success": True, "role": role, "tools": DEFAULT_TOOL_REGISTRY.list_tools(role)}


@app.post("/api/assistant/cancel")
async def cancel_assistant_operation(http_req: Request, payload: Dict[str, Any] = Body(default={})):
    role = _current_role(http_req)
    session_id = str(payload.get("session_id") or "default")
    clear_memory = bool(payload.get("clear_memory", False))
    shop_id = _assistant_shop_id()
    stopped = str(payload.get("operation_id") or "")[:64] or None
    info = DEFAULT_COMMAND_SERVICE.context.cancel_all(session_id, role, shop_id=shop_id, clear_memory=clear_memory, operation_id=stopped)
    return {"success": True, **info}


@app.post("/api/assistant/draft")
async def sync_assistant_draft(http_req: Request, payload: Dict[str, Any] = Body(...)):
    role = _current_role(http_req)
    session_id = str(payload.get("session_id") or "default")
    shop_id = _assistant_shop_id()
    kind = str(payload.get("kind") or "").strip().lower()
    if kind in ("clear", "clear_purchase_list"):
        DEFAULT_COMMAND_SERVICE.context.clear_draft(
            session_id, role, kind="purchase_list" if kind == "clear_purchase_list" else None, shop_id=shop_id
        )
        return {"success": True, "active": False}
    if kind == "close":  # the form was saved, emptied or left, so "make it 5" must not edit it any more
        dropped = DEFAULT_COMMAND_SERVICE.context.drop_draft(session_id, role, str(payload.get("draft_id") or ""), shop_id=shop_id)
        return {"success": True, "active": False, "dropped": dropped}
    if kind not in ("billing", "khata", "purchase_list"):
        raise HTTPException(status_code=400, detail="kind must be 'billing', 'khata', 'purchase_list', 'clear', or 'clear_purchase_list'")
    draft_id = str(payload["draft_id"]) if payload.get("draft_id") else None
    client_seq = int(payload["client_seq"]) if payload.get("client_seq") is not None else None
    draft, accepted = DEFAULT_COMMAND_SERVICE.context.set_draft(
        session_id, role, kind, dict(payload.get("data") or {}),
        draft_id=draft_id, client_seq=client_seq, shop_id=shop_id,
    )
    review = payload.get("review")
    if review is not None:
        if not isinstance(review, dict) or not isinstance(review.get("body"), dict):
            raise HTTPException(status_code=400, detail="Invalid review.")
        if review.get("kind") not in (("khata", "payment") if kind == "khata" else ("billing",)):
            raise HTTPException(status_code=409, detail="STALE_DRAFT")
        if not accepted or not DEFAULT_COMMAND_SERVICE.context.review_draft(
            session_id, role, shop_id, str(payload.get("operation_id") or ""), draft, review
        ):
            raise HTTPException(status_code=409, detail="STALE_DRAFT")
    return {
        "success": True,
        "accepted": accepted,
        "active": True,
        "kind": draft.kind,
        "draft_id": draft.draft_id,
        "revision": draft.revision,
        "client_seq": draft.client_seq,
    }


@app.post("/api/assistant/confirm")
async def confirm_assistant_operation(http_req: Request, payload: Dict[str, Any] = Body(...)):
    """One-time trusted confirmation boundary: rejects double-click, stale revision, edited draft, role/shop switch, or voice source."""
    role = _current_role(http_req)
    session_id = str(payload.get("session_id") or "default")
    shop_id = _assistant_shop_id()
    input_source = str(payload.get("input_source") or "typed")
    operation_id = str(payload["operation_id"]) if payload.get("operation_id") else None
    draft_id = str(payload["draft_id"]) if payload.get("draft_id") else None
    draft_rev = int(payload["draft_revision"]) if payload.get("draft_revision") is not None else None

    if input_source in ("microphone", "wake_word"):
        return JSONResponse(
            status_code=403,
            content={"success": False, "authorized": False, "error_code": "SPOKEN_CONFIRM_FORBIDDEN", "detail": "Explicit manual button or Enter confirmation is required."},
        )

    tok, err = DEFAULT_COMMAND_SERVICE.context.validate_confirmation(
        session_id=session_id,
        role=role,
        input_source=input_source,
        operation_id=operation_id,
        expected_draft_revision=draft_rev,
        expected_draft_id=draft_id,
        shop_id=shop_id,
        consume=True,
    )
    if err is not None or tok is None:
        code = err.value if err else "STALE_DRAFT"
        status = 403 if code in ("PERMISSION_REQUIRED", "SPOKEN_CONFIRM_FORBIDDEN") else 409
        return JSONResponse(
            status_code=status,
            content={"success": False, "authorized": False, "error_code": code, "detail": f"Confirmation rejected: {code}."},
        )
    return {"success": True, "authorized": True, "operation_id": tok.operation_id, "draft_revision": tok.draft_revision, "confirmation": tok.to_dict()}


@app.post("/api/intent/route")
async def unified_intent_route(http_req: Request, payload: Dict[str, Any] = Body(...)):
    text = str(payload.get("text", "")).strip()
    input_source = str(payload.get("input_source") or "typed")
    lang = str(payload.get("lang") or "hinglish")
    session_id = str(payload.get("session_id") or "default")
    shop_id = _assistant_shop_id()
    operation_id = str(payload["operation_id"]) if payload.get("operation_id") else None
    planner_mode = str(payload.get("planner_mode") or "legacy").strip().lower()
    prof = shop_ops.get_shop_profile() if shop_ops else {"assistant_name": "Sarthi"}
    max_voice = float(payload.get("voice_confirm_max_rupees", 500.0))
    # Role is ALWAYS derived from the authenticated request session, never client payload.
    role = _current_role(http_req)
    svc_ctx = _ServicesAdapter(shop_ops, ingestion_skill) if shop_ops else None
    cmd = await run_in_threadpool(
        DEFAULT_COMMAND_SERVICE.process,
        text,
        role=role,
        input_source=input_source,
        lang=lang,
        session_id=session_id,
        shop_id=shop_id,
        assistant_name=prof.get("assistant_name", "Sarthi"),
        voice_confirm_max_rupees=max_voice,
        services_ctx=svc_ctx,
        operation_id=operation_id,
    )
    routed = cmd.to_dict()
    if routed.get("execution_status_override"):
        routed["execution_status"] = routed.pop("execution_status_override")

    fallback_to_local = False
    fallback_reason = ""
    ai_used = "local"

    local_on = privacy_router.is_local_mode() if privacy_router else True
    sub_on = is_submission_mode()
    strict_off = _get_strict_offline()
    eff_provider = effective_ai_provider(_get_ai_provider(), local_mode=local_on, submission_mode=sub_on, strict_offline=strict_off)
    model_used = ""

    def model_still_allowed(provider: str) -> bool:
        """The owner may switch provider, role or strict offline, or press Stop, while a model is answering."""
        return (
            effective_ai_provider(
                _get_ai_provider(),
                local_mode=privacy_router.is_local_mode() if privacy_router else True,
                submission_mode=is_submission_mode(),
                strict_offline=_get_strict_offline(),
            )
            == provider
            and _current_role(http_req) == role
            and not DEFAULT_COMMAND_SERVICE.context.is_cancelled(session_id, role, cmd.operation_id, shop_id=shop_id)
        )

    known_names: list[str] = []
    if routed.get("intent_type") == "UNKNOWN" and routed.get("allow_ai_fallback", False) and eff_provider != "local" and shop_ops:
        try:
            known_names = await run_in_threadpool(
                lambda: names_to_hide(
                    [str(c["name"]) for c in shop_ops.list_customers()],
                    [str(p["product_name"]) for p in shop_ops.inventory.list_products(include_cost=False)],
                )
            )
        except Exception:
            # Without the names nothing can be hidden, so nothing is sent.
            logger.exception("Names could not be read; no model was asked.")
            eff_provider = "local"
            fallback_to_local = True
            fallback_reason = "Names could not be hidden, so no model was asked."

    # Strictly block model fallback on negated/blocked commands, submission_mode, strict_offline, or local default!
    if (
        routed.get("intent_type") == "UNKNOWN"
        and routed.get("allow_ai_fallback", False)
        and eff_provider == "ollama"
        and svc_ctx is not None
    ):
        # Night 6 loopback-only local Ollama read-only bounded planner (<= 3 steps, zero writes/drafts)
        mem_ol = DEFAULT_COMMAND_SERVICE.context.get_memory(session_id, role, shop_id=shop_id)
        abstract_ctx_ol = {
            "has_previous_product_list": bool(mem_ol.last_product_ids),
            "previous_count": len(mem_ol.last_product_ids),
            "last_time_range": mem_ol.last_time_range,
            "last_measurement": mem_ol.last_measurement,
        }
        if not model_still_allowed("ollama"):
            fallback_to_local = True
            fallback_reason = "Privacy or cancellation state changed; local Ollama skipped."
        else:
            ol_res = await run_in_threadpool(
                plan_bounded_with_ollama,
                text,
                role,
                session_id,
                _get_ollama_model() or None,
                DEFAULT_OLLAMA_HOST,
                known_names,
                abstract_ctx_ol,
                12.0,
                lambda: DEFAULT_COMMAND_SERVICE.context.is_cancelled(session_id, role, cmd.operation_id, shop_id=shop_id),
            )
            # Checked again: the answer is dropped if anything changed meanwhile.
            if not model_still_allowed("ollama"):
                fallback_to_local = True
                fallback_reason = "Privacy, role, or cancellation state changed; local Ollama response discarded."
            elif ol_res.get("ok") and ol_res.get("kind") == "plan":
                ai_used = "ollama"
                model_used = str(ol_res.get("model_used") or "")
                p_res = await run_in_threadpool(
                    execute_plan,
                    ol_res["plan"], svc_ctx, role, lang,
                    DEFAULT_COMMAND_SERVICE.context, session_id, cmd.operation_id, shop_id,
                )
                routed["execution_status"] = p_res["execution_status"]
                routed["cancelled"] = p_res["cancelled"]
                routed["message"] = p_res["summary"]
                routed["plan_steps"] = p_res["steps"]
                routed["intent_type"] = "READ"
                routed["sub_intent"] = "bounded_ollama_plan"
                routed["tool_name"] = "bounded_plan"
                if p_res["last_product_ids"]:
                    DEFAULT_COMMAND_SERVICE.context.record_turn(
                        session_id, role, text, p_res["summary"], shop_id=shop_id,
                        result_kind=p_res["last_result_kind"], product_ids=p_res["last_product_ids"],
                        measurement=p_res["last_measurement"], tool_name="bounded_plan",
                    )
            elif ol_res.get("ok") and ol_res.get("kind") in ("clarify", "unsupported"):
                ai_used = "ollama"
                model_used = str(ol_res.get("model_used") or "")
                routed["execution_status"] = "needs_clarification" if ol_res["kind"] == "clarify" else "unsupported"
                routed["message"] = ol_res.get("reason") or routed.get("message")
                routed["sub_intent"] = ol_res["kind"]
            else:
                fallback_to_local = True
                fallback_reason = scrub_sensitive_text(str(ol_res.get("error") or "Local Ollama unavailable; staying on built-in commands."))
    elif (
        routed.get("intent_type") == "UNKNOWN"
        and routed.get("allow_ai_fallback", False)
        and eff_provider == "gemini"
    ):
        key = _get_gemini_key()
        if key and planner_mode == "bounded" and svc_ctx is not None:
            # Night 5B privacy-strict bounded multi-step planner path
            mem = DEFAULT_COMMAND_SERVICE.context.get_memory(session_id, role, shop_id=shop_id)
            abstract_ctx = {
                "has_previous_product_list": bool(mem.last_product_ids),
                "previous_count": len(mem.last_product_ids),
                "last_time_range": mem.last_time_range,
                "last_measurement": mem.last_measurement,
            }
            g_res = await run_in_threadpool(
                plan_bounded_with_gemini, text, key, role, known_names, abstract_ctx
            )
            if not model_still_allowed("gemini"):
                fallback_to_local = True
                fallback_reason = "Privacy or cancellation state changed; model response discarded."
            elif g_res.get("ok") and g_res.get("kind") == "plan":
                ai_used = "gemini"
                p_res = await run_in_threadpool(
                    execute_plan,
                    g_res["plan"], svc_ctx, role, lang,
                    DEFAULT_COMMAND_SERVICE.context, session_id, cmd.operation_id, shop_id,
                )
                routed["execution_status"] = p_res["execution_status"]
                routed["cancelled"] = p_res["cancelled"]
                routed["message"] = p_res["summary"]
                routed["plan_steps"] = p_res["steps"]
                routed["draft_preview"] = p_res["draft_data"]
                routed["intent_type"] = "READ"
                routed["sub_intent"] = "bounded_gemini_plan"
                routed["tool_name"] = "bounded_plan"
                if p_res["last_product_ids"]:
                    DEFAULT_COMMAND_SERVICE.context.record_turn(
                        session_id, role, text, p_res["summary"], shop_id=shop_id,
                        result_kind=p_res["last_result_kind"], product_ids=p_res["last_product_ids"],
                        measurement=p_res["last_measurement"], tool_name="bounded_plan",
                    )
            elif g_res.get("ok") and g_res.get("kind") in ("clarify", "unsupported"):
                ai_used = "gemini"
                routed["execution_status"] = "needs_clarification" if g_res["kind"] == "clarify" else "unsupported"
                routed["message"] = g_res.get("reason") or routed.get("message")
                routed["sub_intent"] = g_res["kind"]
            else:
                fallback_to_local = True
                fallback_reason = scrub_sensitive_text(str(g_res.get("error") or "Gemini unavailable; staying local."), (key,))
        elif key:
            try:
                # Schema names only (never row values); threadpool keeps the event loop free during the HTTP call.
                schema_tables = {
                    t: [c["name"] for c in ingestion_skill.get_table_schema(t)]
                    for t in ingestion_skill.list_tables()
                }
                plan = await run_in_threadpool(plan_with_gemini, text, key, schema_tables, role, known_names=known_names)
                if not model_still_allowed("gemini"):
                    fallback_to_local = True
                    fallback_reason = "Privacy settings changed; model response discarded."
                elif plan.get("intent_type") != "UNKNOWN":
                    routed = {**routed, **plan}
                    ai_used = "gemini"
            except PermissionError as e:
                raise HTTPException(status_code=403, detail=scrub_sensitive_text(str(e), (key,)))
            except Exception as e:
                fallback_to_local = True
                fallback_reason = scrub_sensitive_text(
                    sanitize_api_error(str(e) or "Gemini fallback to Local Offline", key),
                    (key,),
                )

    allowed_roles = routed.get("allowed_roles") or ["owner", "staff"]
    if role not in allowed_roles:
        raise HTTPException(
            status_code=403,
            detail=f"Owner permission required for action: {routed.get('target_id') or routed.get('sub_intent')}. Staff role cannot open or trigger Owner controls.",
        )
    return {
        "success": True,
        "role": role,
        "ai_used": ai_used,
        "model_used": model_used,
        "effective_provider": eff_provider,
        "fallback_to_local": fallback_to_local,
        "fallback_reason": fallback_reason,
        **routed,
    }


@app.get("/api/shop/profile")
async def get_shop_profile():
    return {"success": True, **shop_ops.get_shop_profile()}


@app.post("/api/shop/profile")
async def update_shop_profile(http_req: Request, payload: Dict[str, Any] = Body(...)):
    _require_owner(http_req)
    try:
        return {"success": True, **shop_ops.update_shop_profile(payload)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


_PHONE_GATEWAY: Any = None


def _get_or_create_phone_gateway():
    global _PHONE_GATEWAY
    if _PHONE_GATEWAY is None:
        from voice_gateway.gateway import PhoneMicGateway

        def _handle_phone_audio(raw_bytes: bytes, fmt: str) -> str:
            if fmt != "wav" or voice_cmd is None:
                return ""
            import wave
            with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
                frames = wf.readframes(wf.getnframes())
                pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
                if wf.getnchannels() == 2:
                    pcm = pcm.reshape(-1, 2).mean(axis=1)
                rate = wf.getframerate()
                if rate != 16000 and len(pcm) > 0:
                    x_old = np.linspace(0, 1, len(pcm))
                    x_new = np.linspace(0, 1, max(1, int(len(pcm) * 16000 / rate)))
                    pcm = np.interp(x_new, x_old, pcm).astype(np.float32)
            res = voice_cmd.transcribe_audio(pcm, language="auto")
            return res.transcript if res else ""

        def _handle_phone_transcript(text: str, source: str) -> Dict[str, Any]:
            prof = shop_ops.get_shop_profile() if shop_ops else {"assistant_name": "Sarthi"}
            routed = route_utterance(text, assistant_name=prof.get("assistant_name", "Sarthi"), voice_confirm_max_rupees=0.0)
            routed["source"] = source
            return routed

        prof = shop_ops.get_shop_profile() if shop_ops else {"assistant_name": "Sarthi"}
        _PHONE_GATEWAY = PhoneMicGateway(
            cert_dir=RUNTIME_DIR / "phone_certs",
            on_audio=_handle_phone_audio,
            on_transcript=_handle_phone_transcript,
            assistant_name=prof.get("assistant_name", "Sarthi"),
        )
    return _PHONE_GATEWAY


@app.get("/api/phone-mic/status")
async def phone_mic_status():
    _require_not_submission("Phone Mic Gateway")
    if _PHONE_GATEWAY is None:
        return {"success": True, "enabled": False, "connected": False, "mic_active": False}
    return {"success": True, **_PHONE_GATEWAY.status_snapshot()}


@app.post("/api/phone-mic/start")
async def phone_mic_start(http_req: Request, payload: Dict[str, Any] = Body(...)):
    _require_not_submission("Phone Mic Gateway")
    _require_owner(http_req)
    bind_ip = str(payload.get("bind_ip") or "").strip()
    port = int(payload.get("port", 8443))
    text_fallback = bool(payload.get("text_fallback_enabled", False))
    allow_loopback = bool(payload.get("allow_loopback", False))
    try:
        gw = _get_or_create_phone_gateway()
        info = gw.start_server(
            bind_ip=bind_ip,
            port=port,
            allow_loopback=allow_loopback,
            text_fallback_enabled=text_fallback,
            use_tls=bool(payload.get("use_tls", True)),
        )
        return {
            "success": True,
            **info,
            "firewall_note": (
                "Windows Firewall: Allow Python/Dukaan Sarthi on PRIVATE networks only (never Public). "
                "No Wi-Fi router? Turn on Windows Mobile Hotspot or connect PC to your Phone Hotspot and choose that private IP."
            ),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not start Phone Mic Gateway: {e}")


@app.post("/api/phone-mic/disconnect")
async def phone_mic_disconnect(http_req: Request):
    _require_not_submission("Phone Mic Gateway")
    _require_owner(http_req)
    if _PHONE_GATEWAY is None:
        return {"success": True, "connected": False}
    return {"success": True, **_PHONE_GATEWAY.disconnect_device()}


@app.post("/api/phone-mic/stop")
async def phone_mic_stop(http_req: Request):
    _require_not_submission("Phone Mic Gateway")
    _require_owner(http_req)
    if _PHONE_GATEWAY is not None:
        _PHONE_GATEWAY.stop_server()
    return {"success": True, "enabled": False, "connected": False}


@app.post("/api/customers/parse")
async def customers_parse(payload: Dict[str, Any] = Body(...)):
    return {"success": True, **shop_ops.parse_customer_draft(str(payload.get("text", "")))}


@app.post("/api/customers")
async def customers_create(payload: Dict[str, Any] = Body(...)):
    try:
        return {
            "success": True,
            **shop_ops.create_customer(
                name=payload.get("name", ""),
                mobile=payload.get("mobile", ""),
                address=payload.get("address", ""),
                note=payload.get("note", ""),
                credit_limit=float(payload.get("credit_limit", 0.0)),
                confirmed=bool(payload.get("confirmed", False)),
            ),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/customers")
async def customers_list():
    return {"success": True, "customers": shop_ops.list_customers()}


@app.delete("/api/customers/{customer_id}")
async def customers_delete(customer_id: int, http_req: Request, reason: str = "owner_removed"):
    _require_owner(http_req)
    try:
        return {"success": True, **shop_ops.soft_delete_customer(customer_id, reason=reason)}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/daybook/entry")
async def daybook_add(http_req: Request, payload: Dict[str, Any] = Body(...)):
    import math
    try:
        raw_amount = payload.get("amount")
        amount = float(raw_amount)
        if isinstance(raw_amount, bool) or not math.isfinite(amount) or amount <= 0:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        raise HTTPException(status_code=400, detail="Enter a positive daybook amount.")
    asst_idem = _authorize_assistant_commit(
        http_req,
        payload.get("assistant_approval"),
        "payment", payload,
    )
    try:
        return {
            "success": True,
            **shop_ops.add_daybook_entry(
                direction=payload.get("direction", "out"),
                amount=amount,
                mode=payload.get("mode", "cash"),
                category=payload.get("category", "other"),
                party_name=payload.get("party_name", ""),
                note=payload.get("note", ""),
                business_date=payload.get("business_date"),
                confirmed=bool(payload.get("confirmed", False)),
                idempotency_key=asst_idem or payload.get("idempotency_key"),
            ),
        }
    except ValueError as e:
        raise HTTPException(status_code=409 if str(e).startswith("SAVE_CONFLICT:") else 400, detail=str(e))


@app.get("/api/daybook/summary")
async def daybook_get_summary(business_date: Optional[str] = None, opening_balance: Optional[float] = None):
    return {"success": True, **shop_ops.daybook_summary(business_date=business_date, opening_balance=opening_balance)}


@app.post("/api/daybook/close")
async def daybook_close(http_req: Request, payload: Dict[str, Any] = Body(...)):
    _require_owner(http_req)
    try:
        raw_opening, raw_counted = (payload.get(k) for k in ("opening_balance", "counted_cash"))
        return {
            "success": True,
            **shop_ops.close_day(
                counted_cash=None if raw_counted is None or raw_counted == "" else float(raw_counted),
                opening_balance=None if raw_opening is None or raw_opening == "" else float(raw_opening),
                business_date=payload.get("business_date"),
            ),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/daybook/reopen")
async def daybook_reopen(http_req: Request, payload: Dict[str, Any] = Body(...)):
    _require_owner(http_req)
    try:
        return {"success": True, **shop_ops.reopen_day(business_date=payload.get("business_date"), reason=payload.get("reason", ""))}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/obsidian/daily")
async def obsidian_daily(http_req: Request):
    _require_owner(http_req)
    summary = shop_ops.get_dashboard_summary()
    # Exclude recent activity, customer names and imported datasets.
    return {key: summary[key] for key in (
        "business_date", "todays_sales", "todays_bills_count", "cash_in_galla", "pending_udhaar"
    )}


@app.get("/api/dashboard/summary")
async def dashboard_summary(table: Optional[str] = Query(None)):
    return {
        "success": True,
        **shop_ops.get_dashboard_summary(active_table=table, ml_engine=ml_engine),
    }


@app.get("/api/bills/catalog")
async def bills_catalog(table: Optional[str] = Query(None)):
    return {
        "success": True,
        "items": shop_ops.list_bill_catalog(active_table=table),
    }


@app.get("/api/bills")
async def bills_list(limit: int = Query(50, ge=1, le=200)):
    return {
        "success": True,
        "bills": shop_ops.list_bills(limit=limit),
    }


@app.post("/api/bills/draft")
async def bills_draft(payload: Dict[str, Any] = Body(...)):
    return {"success": True, **shop_ops.build_bill_draft(str(payload.get("text", "")), active_table=payload.get("active_table"))}


@app.post("/api/bills/commit")
async def bills_commit(http_req: Request, payload: Dict[str, Any] = Body(...)):
    import math
    lines = payload.get("items")
    if not isinstance(lines, list) or not lines:
        raise HTTPException(status_code=400, detail="Bill items required.")
    for line in lines:
        try:
            raw = line.get("quantity", line.get("qty")) if isinstance(line, dict) else None
            qty = float(raw)
            if isinstance(raw, bool) or not math.isfinite(qty) or qty <= 0:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            raise HTTPException(status_code=400, detail="Positive quantity required for each bill item.")
    asst_idem = _authorize_assistant_commit(
        http_req,
        payload.get("assistant_approval"),
        "billing", payload,
    )
    try:
        bill = shop_ops.commit_bill(
            customer_name=payload.get("customer_name", "Walk-in"),
            items=list(payload.get("items", [])),
            payment_mode=payload.get("payment_mode", "cash"),
            gst_inclusive=bool(payload.get("gst_inclusive", False)),
            confirmed=bool(payload.get("confirmed", False)),
            active_table=payload.get("active_table"),
            idempotency_key=asst_idem or payload.get("idempotency_key"),
            amount_paid=payload.get("amount_paid"),
        )
        live_analytics.sync(bill["invoice_no"], [i["product_id"] for i in bill["items"] if i.get("product_id")])
        return {"success": True, **bill}
    except ValueError as e:
        raise HTTPException(status_code=409 if str(e).startswith("SAVE_CONFLICT:") else 400, detail=str(e))


@app.post("/api/bills/{invoice_no}/cancel")
async def bills_cancel(invoice_no: str, http_req: Request, payload: Dict[str, Any] = Body(...)):
    _require_owner(http_req)
    try:
        result = shop_ops.cancel_bill(invoice_no, reason=payload.get("reason", ""))
        live_analytics.sync(invoice_no, result.pop("product_ids"))
        return {"success": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/saves/lookup")
async def lookup_saved_transaction(
    http_req: Request,
    kind: str = Query(..., pattern="^(bill|khata|payment|purchase|supplier_payment|refund)$"),
    key: str = Query(..., min_length=4, max_length=120),
    role: str = Query(..., pattern="^(owner|staff)$"),
    scope: str = Query(..., max_length=64),
):
    """
    Read-only answer to "was this save written?", by the exact idempotency key of one kind of save.
    `role` and `scope` are those of the window that tried to save. "Not found" is only true for the same records,
    so after a role switch or a restore this refuses to answer.
    """
    if role != _current_role(http_req):
        raise HTTPException(status_code=403, detail="ROLE_CHANGED: This save was started in another role.")
    if scope != _scope:
        raise HTTPException(status_code=409, detail="SHOP_CHANGED: The shop data was restored after this save was tried.")
    clean_key = key.strip()
    if kind in ("purchase", "supplier_payment", "refund"):
        _require_owner(http_req)
        with op_store._lock:
            if kind == "purchase":
                row = op_store.conn.execute(
                    "SELECT p.id, s.name, p.total_paise, p.is_cancelled FROM purchases p "
                    "JOIN suppliers s ON p.supplier_id=s.id WHERE p.idempotency_key=?", (clean_key,)
                ).fetchone()
            elif kind == "supplier_payment":
                row = op_store.conn.execute(
                    "SELECT l.id, s.name, -l.amount_paise, 0 FROM supplier_ledger l "
                    "JOIN suppliers s ON l.supplier_id=s.id WHERE l.kind='payment' AND l.source_ref=?",
                    ("payment:" + clean_key,)
                ).fetchone()
            else:
                row = op_store.conn.execute(
                    "SELECT return_no, invoice_no, total_paise, 0 FROM bill_returns WHERE idempotency_key=?", (clean_key,)
                ).fetchone()
        if row is None:
            return {"success": True, "found": False}
        return {"success": True, "found": True, "kind": kind, "reference": str(row[0]),
                "customer": row[1], "amount": row[2] / 100, "cancelled": bool(row[3])}
    with op_store._lock:
        if kind == "bill":
            row = op_store.conn.execute(
                "SELECT invoice_no, customer_name, total_paise, business_date, is_cancelled FROM bills WHERE idempotency_key = ? LIMIT 1",
                (clean_key,),
            ).fetchone()
            if not row:
                return {"success": True, "found": False}
            return {
                "success": True,
                "found": True,
                "kind": "bill",
                "reference": str(row["invoice_no"]),
                "customer": str(row["customer_name"] or ""),
                "amount": round(int(row["total_paise"] or 0) / 100.0, 2),
                "business_date": str(row["business_date"] or ""),
                "cancelled": bool(row["is_cancelled"]),
            }
        if kind == "khata":
            row = op_store.conn.execute(
                "SELECT id, customer, amount_paise, created_at, is_undone FROM khata_entries WHERE idempotency_key = ? LIMIT 1",
                (clean_key,),
            ).fetchone()
            if not row:
                return {"success": True, "found": False}
            return {
                "success": True,
                "found": True,
                "kind": "khata",
                "reference": f"KH-{int(row['id'])}",
                "customer": str(row["customer"] or ""),
                "amount": round(int(row["amount_paise"] or 0) / 100.0, 2),
                "business_date": time.strftime("%Y-%m-%d", time.localtime(float(row["created_at"]))),
                "cancelled": bool(row["is_undone"]),
            }
        row = op_store.conn.execute(
            "SELECT id, party_name, amount_paise, business_date FROM daybook_entries WHERE idempotency_key = ? LIMIT 1",
            (clean_key,),
        ).fetchone()
        if not row:
            return {"success": True, "found": False}
        return {
            "success": True,
            "found": True,
            "kind": "payment",
            "reference": f"DB-{int(row['id'])}",
            "customer": str(row["party_name"] or ""),
            "amount": round(int(row["amount_paise"] or 0) / 100.0, 2),
            "business_date": str(row["business_date"] or ""),
            "cancelled": False,
        }


@app.get("/api/bills/{invoice_no}/print")
async def bills_print(invoice_no: str, layout: Optional[str] = None, lang: Optional[str] = None):
    effective_layout = layout or ("a4" if is_submission_mode() else "80mm")
    if is_submission_mode() and effective_layout.lower() in ("58mm", "80mm"):
        raise HTTPException(status_code=404, detail="Thermal 58/80 mm print layouts are disabled in SUBMISSION_MODE.")
    try:
        html_out = shop_ops.render_bill_print(invoice_no, layout=effective_layout, lang=lang)
        return HTMLResponse(content=html_out)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# After /api/bills/catalog and friends: its /api/bills/{invoice_no} would otherwise catch them.
app.include_router(create_returns_router(lambda: sys.modules[__name__], _require_owner))


@app.post("/api/pricing/adjust")
async def adjust_price(http_req: Request, payload: Dict[str, Any] = Body(...)):
    _require_not_submission("Pricing Adjust")
    role = _current_role(http_req)
    old_p = float(payload.get("current_price", 0.0))
    new_p = float(payload.get("new_price", 0.0))
    pct_diff = abs(new_p - old_p) / max(1e-9, old_p) * 100.0 if old_p > 0 else 100.0
    if role == "staff" and pct_diff > 5.0:
        raise HTTPException(status_code=403, detail="Staff cannot change prices by more than 5% (Owner required).")
    return {"success": True, "product_name": payload.get("product_name"), "new_price": new_p, "change_pct": round(pct_diff, 2)}


@app.get("/api/asistent/action-log")
async def get_action_log():
    _require_not_submission("Auto Mode Action Log")
    return {"success": True, "action_log": getattr(speed_router, "action_log", [])}


@app.post("/api/auth/role")
async def set_auth_role(request: RoleSwitchRequest, http_req: Request):
    sid_in = http_req.headers.get("x-dukaan-session")
    try:
        sid, role = auth_manager.switch_role(request.role, request.pin or "", session_id=sid_in)
        return {"success": True, "role": role, "session_id": sid}
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/auth/role")
async def get_auth_role(http_req: Request):
    return {"role": _current_role(http_req), "pin_is_set": auth_manager.pin_is_set}


@app.post("/api/auth/pin")
async def set_owner_pin(request: OwnerPinRequest, http_req: Request):
    _require_owner(http_req)
    try:
        return {"success": True, "recovery_code": auth_manager.set_pin(request.pin, request.current_pin)}
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/auth/pin/reset")
async def reset_owner_pin(request: OwnerPinResetRequest, http_req: Request):
    """Forgotten PIN: the recovery code written down when the PIN was made opens the owner role again."""
    try:
        sid, code = auth_manager.reset_pin(request.recovery_code, request.pin, http_req.headers.get("x-dukaan-session"))
        return {"success": True, "role": "owner", "session_id": sid, "recovery_code": code}
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/insights", response_model=Dict[str, Any])
async def generate_insights(request: InsightRequest, http_req: Request):
    try:
        role = _current_role(http_req)
        safe_rows = redact_sensitive_fields(request.rows, role)
        res = skill_registry.invoke(
            SkillName.INSIGHT_AND_EXPORT,
            {
                "rows": safe_rows,
                "question": request.question,
                "currency": request.currency,
                "export_format": request.export_format or "none",
            },
        )
        export_path = res.get("export_path")
        export_filename = Path(export_path).name if export_path else None
        return redact_sensitive_fields({"success": True, **res, "export_filename": export_filename}, role)
    except Exception as e:
        logger.error(f"Insights error: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/query")
async def execute_query(http_req: Request, request: Optional[QueryRequest] = Body(None), sql: Optional[str] = Query(None)):
    raw_sql = (request.sql if request else sql) or ""
    try:
        role = _current_role(http_req)
        if role == "staff" and contains_cost_or_profit_column(raw_sql):
            raise HTTPException(status_code=403, detail="Staff role cannot query cost or profit columns.")
        nl_to_sql_skill._validate_sql(raw_sql, require_schema=True)
        bounded = nl_to_sql_skill._enforce_limit(raw_sql)
        rows = ingestion_skill.execute_restricted_query(bounded)
        return {"success": True, "sql": bounded, "rows": redact_sensitive_fields(rows, role)}
    except HTTPException:
        raise
    except SQLValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Query error: {e}")
        raise HTTPException(status_code=400, detail=str(e))


# ===== Asistent Endpoints =====

@app.post("/api/asistent/chat", response_model=Dict[str, Any])
async def asistent_chat(http_req: Request, request: ChatRequest):
    # Legacy chat endpoint: never bypasses privacy mode or performs a second cloud call.
    try:
        local_on = privacy_router.is_local_mode() if privacy_router else True
        sub_on = is_submission_mode()
        eff = effective_ai_provider(_get_ai_provider(), local_mode=local_on, submission_mode=sub_on, strict_offline=_get_strict_offline())
        result: RouteResult = speed_router.route_text_command(
            request.message, request.context, allow_external=not sub_on and not _get_strict_offline()
        )
        return {
            "success": result.success,
            "tier": result.tier_used.value,
            "effective_provider": eff,
            "result": result.result,
            "error": scrub_sensitive_text(result.error) if result.error else None,
            "execution_ms": result.execution_ms,
        }
    except Exception as e:
        logger.error("Chat error: %s", scrub_sensitive_text(str(e)))
        raise HTTPException(status_code=400, detail=scrub_sensitive_text(str(e)))


@app.post("/api/asistent/guide", response_model=Dict[str, Any])
async def asistent_guide(request: GuideRequest):
    res = skill_registry.invoke(
        SkillName.IN_APP_GUIDE,
        {
            "target_agent_id": request.target_agent_id,
            "step_title": request.step_title,
            "instruction": request.instruction,
            "highlight_style": request.highlight_style,
        },
    )
    return {"success": True, **res}


@app.post("/api/asistent/voice", response_model=Dict[str, Any])
async def asistent_voice(request: VoiceRequest):
    try:
        # Speech takes seconds; in a worker thread it cannot hold up a bill being saved.
        voice_res = await run_in_threadpool(
            skill_registry.invoke,
            SkillName.VOICE_COMMAND,
            {"audio_stream_chunk": request.audio_base64, "language": request.language},
        )
        # Do NOT invoke Tier-2 UIA / Tier-3 Ollama Vision on ordinary voice transcripts (avoids ~4.2s connect timeout);
        # App.tsx routes transcripts directly via /api/intent/route + /api/nl2sql.
        fast_act = voice_res.get("fast_path_action")
        if fast_act or not is_submission_mode():
            route_result: RouteResult = speed_router.route_voice_command(
                voice_res.get("transcript", ""),
                {"fast_path_action": fast_act},
                allow_external=not is_submission_mode() and not _get_strict_offline(),
            )
            rr_dict = {
                "success": route_result.success,
                "tier": route_result.tier_used.value,
                "result": route_result.result,
                "error": route_result.error,
                "execution_ms": route_result.execution_ms,
            }
        else:
            rr_dict = {
                "success": True,
                "tier": "tier_1_in_app",
                "result": {"transcript": voice_res.get("transcript", "")},
                "error": None,
                "execution_ms": 0,
            }
        return {
            "success": True,
            **voice_res,
            "route_result": rr_dict,
        }
    except Exception as e:
        logger.error(f"Voice error: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/asistent/uia", response_model=Dict[str, Any])
async def asistent_uia(request: UIARequest):
    _require_not_submission("Auto Mode UIA")
    try:
        route_result: RouteResult = speed_router.route_external_action(
            request.window_title_regex,
            request.action,
            request.control_name,
            request.text,
        )
        payload = route_result.result if isinstance(route_result.result, dict) else {}
        return {
            "success": route_result.success,
            "tier": route_result.tier_used.value,
            "matched_control": payload.get("matched_control"),
            "bounds": payload.get("bounds", {}),
            "control_info": payload.get("control_info"),
            "guide_only": payload.get("guide_only", False),
            "error": route_result.error or payload.get("error"),
        }
    except Exception as e:
        logger.error(f"UIA error: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/asistent/uia/windows")
async def list_uia_windows():
    _require_not_submission("Auto Mode UIA Windows")
    return {"windows": uia_driver.list_windows()}


@app.post("/api/asistent/vision", response_model=Dict[str, Any])
async def asistent_vision(request: VisionRequest):
    _require_not_submission("Auto Mode Vision")
    try:
        res = skill_registry.invoke(
            SkillName.VISION_SCREEN_INSPECT,
            {"goal": request.goal, "region": request.region},
        )
        return {"success": True, **res}
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except Exception as e:
        logger.error(f"Vision error: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/asistent/mode")
async def set_mode(request: ModeRequest):
    req_mode = request.mode.strip().lower()
    if req_mode == "auto":
        req_mode = "handsfree"
    # Option A (SUBMISSION_MODE=1): safe in-app `handsfree` (Auto) is allowed via explicit UI click,
    # executing ONLY safe_read_nav DOM actions and auto-downgrading writes to Approve mode.
    # External OS automation/UIA/vision/takeover routes remain gated at 404.
    try:
        speed_router.set_mode(req_mode, confirmed=request.confirmed, source=request.source)
        if request.confirmed and request.source == "ui":
            _write_app_meta_json("preferred_copilot_mode", req_mode)
        return {
            "success": True,
            "mode": req_mode,
            "auto_mode_enabled": speed_router.auto_mode_enabled,
            "in_app_only": is_submission_mode(),
        }
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


_WAKE_WORD_RE = re.compile(
    r"(?:^|(?<=\s))(?:(?:hey|hello|hi|ok|haan|ji)\s+)?(sarthi|saarthi|sarti|saathi|sarthy|सारथी|सार्थी|सार्ती)(?=\s|[.,!?।]|$)[.,!?\s।]*",
    flags=re.IGNORECASE,
)


def _extract_sarthi_wake(transcript: str) -> tuple[bool, str]:
    raw = str(transcript or "").strip()
    if not raw:
        return False, ""
    m = _WAKE_WORD_RE.search(raw)
    if not m:
        return False, ""
    remainder = (raw[:m.start()] + " " + raw[m.end():]).strip(" .,!?।\n\t")
    if len(remainder) <= 2 or remainder.lower() in {"ji", "haan", "hello", "hey", "hi", "ok"}:
        remainder = ""
    return True, remainder


@app.post("/api/asistent/wake")
async def trigger_wake_word(http_req: Request, payload: Optional[Dict[str, Any]] = Body(default=None)):
    """Opt-in local wake word trigger ('Sarthi') for Plus/Pro tiers."""
    switches = _read_app_meta_json("owner_switches", {})
    if not switches.get("wake_word_enabled", False):
        raise HTTPException(
            status_code=403,
            detail="Wake word is disabled. Enable 'Sarthi' wake word in Computer Check first.",
        )
    snap = await run_in_threadpool(_build_capabilities_snapshot, for_voice=True)
    feats = ((snap.get("resolved") or {}).get("effective_features")) or {}
    if not feats.get("voice_pc", False):
        raise HTTPException(
            status_code=403,
            detail="Wake word requires Plus/Pro voice capability (not available in Lite mode).",
        )
    phrase = str((payload or {}).get("phrase", "Sarthi"))[:60]
    await broadcast({
        "type": "wake_triggered",
        "phrase": phrase,
        "chime": True,
    })
    return {"success": True, "triggered": True, "phrase": phrase}


@app.post("/api/asistent/wake-spot")
async def spot_sarthi_wake_word(request: VoiceRequest):
    """Offline Faster-Whisper wake-word spotter for 'Sarthi' / 'सारथी' (Plus/Pro opt-in only)."""
    switches = _read_app_meta_json("owner_switches", {})
    if not switches.get("wake_word_enabled", False):
        raise HTTPException(
            status_code=403,
            detail="Wake word is disabled. Enable 'Sarthi' wake word in Computer Check first.",
        )
    snap = await run_in_threadpool(_build_capabilities_snapshot, for_voice=True)
    feats = ((snap.get("resolved") or {}).get("effective_features")) or {}
    if not feats.get("voice_pc", False):
        raise HTTPException(
            status_code=403,
            detail="Wake word requires Plus/Pro voice capability (not available in Lite mode).",
        )
    voice_res = await run_in_threadpool(
        skill_registry.invoke,
        SkillName.VOICE_COMMAND,
        {"audio_stream_chunk": request.audio_base64, "language": request.language, "wake_fast": True},
    )
    transcript = str(voice_res.get("transcript", "")).strip()
    woken, inline_cmd = _extract_sarthi_wake(transcript)
    return {
        "success": True,
        "woken": woken,
        "transcript": transcript,
        "inline_command": inline_cmd,
    }


@app.post("/api/bill/preview-html")
async def bill_preview_html(payload: Dict[str, Any] = Body(...)):
    """Render an HTML-escaped bill preview safe against XSS in shop/customer/product/notes (B8)."""
    html_out = render_bill_html(
        shop_name=str(payload.get("shop_name", "Dukaan")),
        assistant_name=str(payload.get("assistant_name", "Sarthi")),
        customer_name=str(payload.get("customer_name", "Walk-in")),
        items=list(payload.get("items", [])),
        notes=str(payload.get("notes", "")),
        invoice_no=str(payload.get("invoice_no", "")),
        total_rupees=float(payload.get("total_rupees", 0.0)),
    )
    return HTMLResponse(content=html_out)


@app.get("/api/asistent/mode")
async def get_mode():
    return {"mode": speed_router.current_mode}


@app.post("/api/asistent/approval")
async def approval_response(response: ApprovalResponse):
    try:
        decision = ApprovalDecision(response.decision)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid decision")
    approval_gate.respond(decision)
    return {"success": True, "decision": decision.value}


@app.get("/api/asistent/approval/pending")
async def pending_approval():
    return {"pending": approval_gate.get_pending()}


@app.get("/api/asistent/takeover/status")
async def takeover_status():
    _require_not_submission("Auto Mode Takeover")
    return {
        "triggered": human_takeover.is_triggered(),
        "reason": human_takeover.get_last_reason(),
        "automating": human_takeover._is_automating,
    }


@app.post("/api/asistent/takeover/trigger")
async def takeover_trigger(reason: str = Query("double_esc")):
    """Allow Electron global OS hooks to notify backend takeover state."""
    _require_not_submission("Auto Mode Takeover")
    if reason == "mouse_move":
        human_takeover.set_automating(True, initial_pos=(0, 0))
        human_takeover.handle_mouse_move(20, 20)
    else:
        human_takeover.set_automating(True)
        human_takeover.handle_esc_press(100.0)
        human_takeover.handle_esc_press(100.1)
    return {"success": True, "triggered": human_takeover.is_triggered(), "reason": human_takeover.get_last_reason()}


@app.post("/api/asistent/takeover/reset")
async def takeover_reset():
    _require_not_submission("Auto Mode Takeover")
    human_takeover.reset()
    return {"success": True}


# ===== Skills Registry Endpoints =====

@app.get("/api/skills")
async def list_skills():
    return {
        "skills": [
            {
                "name": s.name.value,
                "description": s.description,
                "input_schema": s.input_schema,
                "output_schema": s.output_schema,
            }
            for s in get_all_skill_definitions()
        ],
        "recent_executions": skill_registry.get_execution_logs()[-20:],
    }


# ===== Privacy Endpoints =====

@app.get("/api/privacy/status")
async def privacy_status():
    st = privacy_router.get_status()
    return {**st, "submission_mode": is_submission_mode()}


@app.post("/api/privacy/local-mode")
async def set_local_mode(request: Optional[LocalModeRequest] = Body(None), enabled: Optional[bool] = Query(None)):
    _require_not_submission("Hybrid / Local-Mode Override")
    flag = request.enabled if request is not None else enabled
    if flag is None:
        raise HTTPException(status_code=400, detail="Missing 'enabled' boolean")
    privacy_router.set_local_mode(flag)
    return {"success": True, "local_mode": flag}


@app.get("/api/ollama/status")
async def ollama_status(probe: int = Query(0)):
    _require_not_submission("Ollama Hybrid")
    strict_off = _get_strict_offline()
    if strict_off or probe != 1:
        return {
            "status": "blocked_strict_offline" if strict_off else "optional",
            "allowed": not strict_off,
            "available": False,
            "probed": False,
            "local_host": DEFAULT_OLLAMA_HOST,
            "models": [],
            "eligible_models": [],
            "preferred_model": PREFERRED_OLLAMA_MODEL,
            "selected_model": _get_ollama_model(),
        }
    info = await run_in_threadpool(list_ollama_models, DEFAULT_OLLAMA_HOST, 1.5)
    return {
        "status": "available" if info["available"] else "unavailable",
        "allowed": True,
        "probed": True,
        "local_host": DEFAULT_OLLAMA_HOST,
        "selected_model": _get_ollama_model(),
        **info,
    }


@app.post("/api/nl2sql/hybrid")
async def nl2sql_hybrid_endpoint():
    _require_not_submission("Ollama Hybrid NL-to-SQL")
    return {"status": "optional"}


# ===== Export Endpoints =====

@app.get("/api/exports/{filename}")
async def download_export(filename: str):
    safe_name = Path(filename).name
    exports_dir = (RUNTIME_DIR / "exports").resolve()
    path = (exports_dir / safe_name).resolve()
    if not path.exists() or path.parent != exports_dir:
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, filename=safe_name)


# ===== Health Check =====

@app.get("/health")
async def health_check():
    if _closed_reason:
        return {"status": "closed", "version": "1.0.4", "submission_mode": is_submission_mode(), "local_mode": True, "detail": _closed_reason}
    return {
        "status": "healthy",
        "shop_scope": _scope,
        "restore_outcome": _restore_outcome,
        "version": "1.0.4",
        "submission_mode": is_submission_mode(),
        "local_mode": privacy_router.is_local_mode() if privacy_router else True,
        "skills_count": len(get_all_skill_definitions()),
    }


if __name__ == "__main__":
    import uvicorn

    # PyInstaller console=False (runw.exe) launched with stdio='ignore' sets stdout/stderr to None,
    # causing uvicorn's default formatter to crash on isatty() with exit code 1.
    headless_stdio = sys.stdout is None or sys.stderr is None
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    port = int(os.getenv("DUKAAN_BACKEND_PORT", "8000"))
    run_kwargs: Dict[str, Any] = {"host": "127.0.0.1", "port": port}
    if headless_stdio:
        run_kwargs["log_config"] = None
        run_kwargs["use_colors"] = False
    uvicorn.run(app, **run_kwargs)
