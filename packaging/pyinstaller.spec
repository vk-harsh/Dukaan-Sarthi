# -*- mode: python ; coding: utf-8 -*-
# Phase 13 E6 / Phase 18 J4: ONEDIR build (avoids slow per-launch temp unpacking on weak HDD PCs)
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

block_cipher = None
BACKEND_ROOT = Path(SPECPATH).resolve().parent / "backend"

datas = [
    (str(BACKEND_ROOT / "sample_data"), "sample_data"),
    (str(BACKEND_ROOT / "config"), "config"),
]
binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "bi_engine",
    "bi_engine.backup",
    "bi_engine.bi_insights",
    "bi_engine.bill_draft",
    "bi_engine.demand_inventory",
    "bi_engine.forecast_data",
    "bi_engine.forecast_eval",
    "bi_engine.hinglish_lexicon",
    "bi_engine.home_summary",
    "bi_engine.ingestion",
    "bi_engine.insights",
    "bi_engine.intent_router",
    "bi_engine.inventory",
    "bi_engine.khata",
    "bi_engine.live_analytics",
    "bi_engine.maintenance",
    "bi_engine.ml_engine",
    "bi_engine.money",
    "bi_engine.nl_to_sql",
    "bi_engine.op_store",
    "bi_engine.packs",
    "bi_engine.purchases",
    "bi_engine.returns",
    "bi_engine.sales_forecast",
    "bi_engine.security",
    "bi_engine.shop_ops",
    "bi_engine.spoken",
    "bi_engine.today",
    "routes",
    "routes.backups",
    "routes.core",
    "routes.home",
    "routes.packs",
    "routes.returns",
    "routes.today",
    "capabilities",
    "capabilities.probe",
    "capabilities.profiles",
    "capabilities.licensing",
    "capabilities.ed25519_pure",
    "capabilities.governor",
    "asistent",
    "asistent.command_policy",
    "asistent.command_service",
    "asistent.context",
    "asistent.contracts",
    "asistent.drafting",
    "asistent.entity_resolution",
    "asistent.gemini_planner",
    "asistent.ollama_planner",
    "asistent.phrasing",
    "asistent.planner",
    "asistent.privacy_router",
    "asistent.router",
    "asistent.safety",
    "asistent.tool_registry",
    "asistent.uia_driver",
    "asistent.vision_driver",
    "asistent.voice",
    "skills",
]

for pkg in ("duckdb", "sqlglot", "fpdf", "openpyxl", "faster_whisper"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

a = Analysis(
    [str(BACKEND_ROOT / "main.py")],
    pathex=[str(BACKEND_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="dukaan-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="dukaan-backend",
)
