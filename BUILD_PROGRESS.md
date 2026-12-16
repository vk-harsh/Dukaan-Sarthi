# Dukaan Sarthi + Assistant — Build Status

## Completed Modules
- **Backend (`backend/`):**
  - `main.py` — FastAPI server + WebSocket `/ws` + thread-safe `ApprovalGate`/`HumanTakeover` broadcasts + `/api/sample-datasets`, `/api/skills`, `/api/asistent/guide`
  - `bi_engine/ingestion.py` — CSV/XLSX/Tally cleaner (`csv.reader` header detection, ₹/$ stripping, date normalization, JSON-safe DuckDB loading)
  - `bi_engine/nl_to_sql.py` — Privacy-aware NL/Hinglish-to-SQL, SQLGlot AST read-only validation + AST `LIMIT` enforcement, deterministic multi-table fallback, 2-retry self-correction
  - `bi_engine/insights.py` — ECharts config builder, monetary-aware KPI cards, business insights, CSV/XLSX/pure-Python `fpdf2` PDF exports
  - `asistent/router.py` — 3-Tier Speed Router enforcing `Guide` (default, no external clicks), `Approve` (`ApprovalGate`), and `Hands-Free` (`HumanTakeover` armed)
  - `asistent/uia_driver.py` — Windows UI Automation (`pywinauto` + deterministic `mock_mode` for tests)
  - `asistent/vision_driver.py` — Thread-safe `mss` screen capture + pixel-diff change gate + Ollama `qwen3-vl:2b-instruct` / fallback
  - `asistent/voice.py` — Faster-Whisper STT (auto CUDA/CPU fallback) + English/Hindi punctuation-aware fast-path regex intents
  - `asistent/safety.py` — `ApprovalGate` + `HumanTakeover` (`Esc-Esc` <=500ms, Euclidean `>6px` mouse move)
  - `asistent/privacy_router.py` — Enforces `local_mode_enabled=True` blocking outbound cloud APIs
  - `skills/__init__.py` — All 10 typed skill definitions + `SkillRegistry` execution audit logger
  - `sample_data/` — `sales_data.csv`, `inventory.xlsx`, `tally_export.csv`
- **Desktop & Electron (`desktop/`):**
  - `electron/main.ts`, `electron/preload.ts`, `electron/input-hooks.ts` — Main window, transparent click-through Skydive overlay, global kill switch, embedded backend launcher
  - `src/components/Dashboard/Dashboard.tsx`, `src/components/AsistentPanel/AsistentPanel.tsx`, `src/components/SkydiveOverlay/SkydiveOverlay.tsx`, `src/App.tsx`
  - `src/registry/semanticIds.ts`, `src/hooks/useApi.ts`, `src/hooks/useOverlay.ts`
- **Packaging (`packaging/`):**
  - `pyinstaller.spec`, `electron-builder.yml`, `build.ps1`, `desktop/resources/icon.ico`, `README.md`
