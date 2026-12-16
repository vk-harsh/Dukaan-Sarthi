# Dukaan Sarthi + Asistent

Windows-first, zero-setup local Business Intelligence engine paired with a 3-tier Skydive-style voice and visual guidance copilot for small-business owners.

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
