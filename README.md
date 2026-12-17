# Dukaan Sarthi + Assistant (Prototype v1.0)

Offline-first local Business Intelligence, GST billing (A4 / Print Preview / Save PDF), *khata* (credit/debit), *daybook*, and local PC-mic voice assistant for Indian retail shops (`SUBMISSION_MODE=1` enabled by default on the `submission` branch).

## Prototype v1.0 Scope
- **Desktop Frontend (`desktop/`):** Electron 45 + React 18 + TypeScript + Tailwind CSS + Apache ECharts. Renders BI dashboards, deterministic **Samjhao** SQL breakdowns, **Kyun?** alert rationales, statistical demand forecasting (*approximate range*), ABC-XYZ segments, Market Basket combos, GST summary, *udhaar* risk buckets, keyboard-first POS Billing (`A4`, Print Preview, Save PDF), Customers, Daybook, Staff/Owner RBAC (`cost`/`profit` redacted), and Hardware Speed Check (**recommendation only**).
- **Local Backend (`backend/`):** FastAPI (`127.0.0.1` loopback + `X-Dukaan-Token`), DuckDB + SQLGlot read-only AST validator, SQLite WAL (`synchronous=FULL`) integer-paise operations ledger, and local PC-microphone speech via Faster-Whisper (`Guide` and `Approve` modes).
- **Packaging (`packaging/`):** PyInstaller spec (`dukaan-backend.exe`) + Electron Builder config.

## Development Setup

### 1. Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Run tests (`SUBMISSION_MODE=1` default returns `404` on unvalidated routes while unit-testing gated modules under `SUBMISSION_MODE=0`):
```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\ -v
```

### 2. Desktop Frontend & Electron
```powershell
cd desktop
npm run lint
npm run type-check
npm run build:web
npm run build:electron
```

### 3. Build Windows Package
```powershell
.\packaging\build.ps1
```

## Evaluation & Demo

### 1. Run Evaluation & Verification Scripts
```powershell
# NL-to-SQL self-written dev benchmark (rule-based offline parser; not independent held-out)
.\backend\.venv\Scripts\python.exe scripts\eval_nl2sql.py

# Held-out 31-question NL-to-SQL evaluation vs independent oracle
.\backend\.venv\Scripts\python.exe scripts\eval_heldout.py

# Rolling-origin 3-fold statistical forecast backtest + split-conformal calibration
.\backend\.venv\Scripts\python.exe scripts\eval_forecast.py

# Full-app process-tree startup & RAM benchmark (Electron 45, Edge --app, Uvicorn)
.\backend\.venv\Scripts\python.exe scripts\bench_full_app.py

# Run complete release verification gate (builds + pytest + all scripts -> docs/EVAL.json)
powershell -ExecutionPolicy Bypass -File scripts\verify_all.ps1
```

### 2. Run the Prototype v1.0 Demo
1. Start the backend (`uvicorn main:app --host 127.0.0.1 --port 8000`) and launch the built desktop app or dev UI (`npm run dev` / Electron).
2. Click **Reset Demo** or load **2-Yr Supermart** (labeled **Demo Data** — 2,635 synthetic rows, 24 SKUs).
3. Ask Hinglish/English queries (`Pichle mahine ki sales batao`, `jinka stock kam hai unki list dikhao`), inspect **Samjhao (Why?)**, test **PC Microphone voice**, create an **A4** bill draft, and switch Owner -> Staff to verify cost/profit redaction.

## Next Version / Future Scope (`SUBMISSION_MODE=1` Gated — HTTP `404` & Hidden in UI)
The following capabilities exist behind `SUBMISSION_MODE=1` (disabled for Prototype v1.0 submission) and are deferred to future validation:
- **Phone-Mic LAN Gateway (`Phase 15`):** designed and unit-tested over loopback/TestClient, **not validated on real hardware** (physical Android Chrome / iPhone Safari over shop Wi-Fi/hotspot).
- **Auto Mode & Desktop UI Automation (`Phase 7/10`):** designed and unit-tested with mock OS hooks (`double_esc`, `>6px` mouse halt), **not validated on real hardware**.
- **Thermal `58 mm` / `80 mm` Direct Printing (`Phase 14`):** CSS receipt layouts designed and unit-tested in HTML endpoints, **not validated on real hardware** (physical thermal receipt printers).
- **MRP-Capped Price Optimizer, Festival Planner & Clearance Combos:** statistical heuristics designed and unit-tested against synthetic data, **not validated on real hardware** / live kirana pricing trials.
- **Offline Ed25519 Licence Activation & Commercial Plan Selling (`Lite / Plus / Pro`):** cryptography & gating designed and unit-tested (RFC 8032 §7.1 + PyInstaller check), **not validated on real hardware** / commercial shop deployments (Prototype v1.0 keeps the Setup Assistant PC check as **recommendation only**).
- **Ollama Hybrid SQL Fallback (`Phase 9 A3`):** optional local LLM interface stub; **NOT VERIFIED** (no live Ollama daemon evaluated).
