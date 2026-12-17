# Dukaan Sarthi + Assistant

Windows-first, zero-setup local Business Intelligence engine paired with a voice and visual guidance copilot for small-business owners.

## Architecture
- **Frontend & Overlay (`desktop/`):** Electron + React + TypeScript + Tailwind CSS + Apache ECharts, featuring a transparent click-through Skydive overlay and global `Esc-Esc` / `>6px` mouse-move human takeover kill switch.
- **Local BI & Copilot Backend (`backend/`):** Python FastAPI + DuckDB + SQLGlot AST validator + 10 modular agent skills (`data_ingestion`, `nl_to_sql`, `insight_and_export`, `in_app_guide`, `windows_uia_control`, `vision_screen_inspect`, `voice_command`, `approval_gate`, `human_takeover`, `privacy_router`).
- **Packaging (`packaging/`):** PyInstaller spec (`dukaan-backend.exe`) + Electron Builder NSIS `.exe` installer config.

## Development Setup

### 1. Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Run tests:
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

### 2. Desktop Frontend & Electron
```powershell
cd desktop
npm run dev          # Vite React dev server (port 5173)
npm run dev:electron # Compiles electron/*.ts and launches Electron
```

Typecheck & build:
```powershell
cd desktop
npm run type-check
npm run build:web
npm run build:electron
```

### 3. Build Windows Installer (`.exe`)
```powershell
.\packaging\build.ps1
```

## Evaluation & Demo

### 1. Run Evaluation & Benchmark Scripts
```powershell
# NL-to-SQL self-written dev benchmark (rule-based offline parser; not independent held-out)
.\backend\.venv\Scripts\python.exe scripts\eval_nl2sql.py

# Held-out 31-question NL-to-SQL evaluation vs independent oracle
.\backend\.venv\Scripts\python.exe scripts\eval_heldout.py

# Rolling-origin 3-fold statistical forecast backtest + interval calibration
.\backend\.venv\Scripts\python.exe scripts\eval_forecast.py

# Full-app process-tree startup & RAM benchmark (Electron, Edge --app, Uvicorn)
.\backend\.venv\Scripts\python.exe scripts\bench_full_app.py

# Run complete release verification gate (builds + pytest + all scripts -> docs/EVAL.json)
powershell -ExecutionPolicy Bypass -File scripts\verify_all.ps1
```

### 2. Run the Demo
1. Double-click `Dukaan Sarthi.lnk` on the Desktop (or start backend `uvicorn main:app --port 8000` + `npm run dev` + `npm run dev:electron`).
2. Click **2-Yr Supermart** (labeled **Demo data** — 2,635 synthetic rows, 24 SKUs).
3. Try Hinglish/English queries (`Pichle mahine ki sales batao`, `Predict most selling product in March`, `cheeni kitni biki`) and click **Samjhao (Why?)** to inspect the SQLGlot AST explanation.
