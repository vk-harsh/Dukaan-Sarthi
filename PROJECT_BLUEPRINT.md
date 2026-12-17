# Master Build Prompt & System Blueprint: Dukaan Sarthi + Assistant

> **Historical Blueprint Notice:** This document was the initial Phase 0 build prompt used to scaffold the repository. For the complete, up-to-date project specification covering the shipped **Prototype v1.0 (`submission` branch, `SUBMISSION_MODE=1`)**, dual DuckDB + SQLite WAL architecture, security boundaries, empirical benchmarks from `docs/EVAL.json`, and Next-Version gated features, see **[`PROJECT.md`](PROJECT.md)**.

---

## 1. Project Identity & Vision

- **Project Name:** **Dukaan Sarthi**
- **AI Copilot Name:** **Asistent**
- **Target Audience:** New and small business owners (retail shops, kirana stores, cafes, small distributors, local e-commerce) on **Windows 10/11** who do not know SQL, Docker, or complex BI tools.
- **Core Concept:** Combine a lightweight, zero-setup Business Intelligence engine (inspired by **Helical Insight**) with a fast, Windows-native **Skydive-style** voice + screen-guiding copilot (inspired by open-source patterns from `Valen-Team/open-skydive`, `saadkamal/opensky`, and `walidboulanouar/freefall`).
- **Primary Value Proposition:** Drop in an Excel, CSV, or Tally export -> get instant plain-language business insights, interactive charts, and a visual on-screen guide (**Asistent**) that circles buttons, walks owners through tasks, or automates repetitive steps safely.

---

## 2. Architecture & Tech Stack (Windows-First, Zero-Setup)

Ship as a single **Windows desktop application** (`.exe` installer) with an embedded local Python backend—no Docker, Java, or external database setup required for the end user.

| Layer | Technology | Role |
| :--- | :--- | :--- |
| **Desktop Shell & Overlay** | **Electron** + **React (TypeScript)** + **Tailwind CSS** | Main BI workspace + click-through transparent Windows overlay (`alwaysOnTop: true`, `transparent: true`, `setIgnoreMouseEvents(true)`). |
| **Charts & Exports** | **Apache ECharts** + Browser Print-to-PDF / **WeasyPrint** | Interactive dashboards, KPI cards, and one-click PDF/Excel business reports. |
| **Local BI & Data Engine** | **Python (FastAPI)** + **DuckDB** + **SQLGlot** | Queries CSV, `.xlsx`, SQLite, and Tally exports locally; validates read-only SQL and enforces row limits. |
| **Windows Automation** | **`pywinauto` / `uiautomation`** + **`mss`** | Fast Windows UI Automation (UIA) for external apps (Excel, File Explorer, Tally) + change-gated screen capture. |
| **Voice & AI Models** | **Faster-Whisper** + **Ollama (`qwen3-vl:2b-instruct` / local LLM)** + Optional Cloud API (Gemini Live / OpenAI Realtime) | Local-first offline speech-to-text, NL-to-SQL, and compact vision grounding, with an optional Fast Cloud Mode. |

---

## 3. Repository Folder Structure

```text
dukaan-sarthi/
├── desktop/                        # Electron + React frontend
│   ├── electron/
│   │   ├── main.ts                 # Main window + transparent Skydive overlay window
│   │   ├── preload.ts              # Safe IPC bridge
│   │   └── input-hooks.ts          # Global Esc-Esc & >6px mouse-move kill switch
│   └── src/
│       ├── components/
│       │   ├── Dashboard/          # KPI cards, ECharts, Quick Insights
│       │   ├── AsistentPanel/      # Docked chat, voice orb, Mode Switcher
│       │   └── SkydiveOverlay/     # SVG spotlights, trajectory arrows, approval bar
│       ├── registry/
│       │   └── semanticIds.ts      # data-agent-id registry for Tier-1 instant control
│       └── App.tsx
├── backend/                        # FastAPI local engine
│   ├── main.py                     # API + WebSocket server for Asistent
│   ├── bi_engine/
│   │   ├── ingestion.py            # Excel/CSV/Tally cleaner -> DuckDB
│   │   ├── nl_to_sql.py            # Schema-aware SQL generator + SQLGlot validator
│   │   └── insights.py             # KPI math, low-stock alerts, GST/margin summaries
│   ├── asistent/
│   │   ├── router.py               # 3-Tier Speed Router (In-App -> UIA -> Vision)
│   │   ├── uia_driver.py           # Windows UI Automation (pywinauto)
│   │   ├── vision_driver.py        # Change-gated mss capture + Qwen3-VL / Realtime API
│   │   ├── voice.py                # Faster-Whisper + fast regex intent matcher
│   │   └── safety.py               # Approval gate, dry-run, privacy router
│   └── skills/                     # Modular skill definitions (JSON/Python tools)
└── packaging/                      # PyInstaller + Electron Builder (.exe config)
```

---

## 4. The 3-Tier Speed Routing Engine (Asistent)

To stay fast on standard Windows laptops, **Asistent** must **never** default to full-screen vision screenshots for simple tasks. Route every user request through three tiers in order:

1. **Tier 1 — In-App Native Copilot (~50–200ms, 99% reliable):**
   - Every button, filter, chart, and dropzone inside Dukaan Sarthi has a `data-agent-id` (e.g., `data-agent-id="export-pdf"`).
   - Asistent invokes internal JSON/MCP actions directly and draws SVG spotlights/tooltips on the in-app overlay.
2. **Tier 2 — Windows UI Automation & Local Voice Intents (~200–400ms):**
   - Instant commands (`"scroll down"`, `"export"`, `"undo"`, `"stop"`) are matched locally after Faster-Whisper transcription without calling an LLM.
   - External Windows apps (Excel, File Explorer, Tally) are inspected and controlled via **Windows UI Automation (`pywinauto`)** to read exact control names and bounding boxes.
3. **Tier 3 — Change-Gated Vision Fallback (~1.0–1.5s):**
   - Triggered only when UIA cannot read an element (legacy apps, scanned PDFs, canvas UIs).
   - Uses `mss` with pixel-diff change detection so frames are only sent when the screen changes.
   - Grounded via local **Ollama (`qwen3-vl:2b-instruct`)** in Local Mode, or Gemini Live / OpenAI Realtime in Cloud Mode.

---

## 5. Modular Agent Skills for Asistent

Implement the following **10 modular skills** as typed tool definitions exposed to **Asistent**. Every skill must log its execution, respect the active **Privacy Mode**, and return structured JSON.

### A. BI & Analytics Skills (Helical Insight Lite)

#### 1. `data_ingestion`
- **Purpose:** Clean and load messy small-business spreadsheets into local DuckDB.
- **Inputs:** `{ file_path: string, table_name?: string, sheet_name?: string }`
- **Behavior:** Auto-detects header rows, strips currency symbols (`₹`, `$`, `,`), normalizes dates, infers numeric types, and creates a DuckDB table.
- **Outputs:** `{ table_name: string, row_count: number, columns: { name: string, type: string }[], sample_rows: object[] }`

#### 2. `nl_to_sql`
- **Purpose:** Convert plain English or Hinglish business questions into safe, verified DuckDB SQL.
- **Inputs:** `{ question: string, active_tables: string[], max_rows?: number }`
- **Behavior:**
  - Injects table schemas and 3 sample rows into the LLM prompt.
  - Parses generated SQL with **SQLGlot**: rejects any `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, or `ATTACH` statements; enforces `LIMIT` (default `500`).
  - If DuckDB throws a syntax/column error, automatically feeds the error back to the LLM for up to 2 self-correction retries.
- **Outputs:** `{ sql: string, rows: object[], columns: string[], execution_ms: number }`

#### 3. `insight_and_export`
- **Purpose:** Turn query results into a visual chart, plain-language business takeaways, and exportable reports.
- **Inputs:** `{ rows: object[], question: string, currency?: string, export_format?: "none" | "pdf" | "xlsx" | "csv" }`
- **Behavior:**
  - Selects an ECharts configuration (bar, line, grouped bar, pie, KPI card) with consistent currency formatting (e.g., `₹` on all axes and tooltips—never mixed symbols).
  - Generates 2–3 concise, actionable bullets (e.g., top seller, margin shift, low-stock warning).
  - Optionally renders a clean PDF or Excel file.
- **Outputs:** `{ chart_spec: object, kpi_cards: object[], insights: string[], export_path?: string }`

---

### B. Skydive Windows Copilot Skills

#### 4. `in_app_guide`
- **Purpose:** Visually guide the user inside Dukaan Sarthi without taking over their mouse.
- **Inputs:** `{ target_agent_id: string, step_title: string, instruction: string, highlight_style?: "circle" | "box" | "arrow" }`
- **Behavior:** Queries the DOM bounding box of `data-agent-id` and renders a glowing spotlight + tooltip on the in-app overlay.
- **Outputs:** `{ rendered: boolean, bounds: { x: number, y: number, w: number, h: number } }`

#### 5. `windows_uia_control`
- **Purpose:** Inspect or interact with external Windows apps (Excel, File Explorer, Tally) using Windows UI Automation.
- **Inputs:** `{ window_title_regex: string, action: "inspect" | "highlight" | "click" | "type", control_name?: string, text?: string }`
- **Behavior:** Uses `pywinauto` to locate controls by accessibility name. In **Guide Mode**, only returns coordinates to draw on the transparent overlay; in **Approve/Hands-Free Mode**, executes after safety checks.
- **Outputs:** `{ matched_control: string, bounds: { x: number, y: number, w: number, h: number }, executed: boolean }`

#### 6. `vision_screen_inspect`
- **Purpose:** Fallback visual grounding when UIA labels are unavailable.
- **Inputs:** `{ goal: string, region?: { x: number, y: number, w: number, h: number } }`
- **Behavior:** Captures screen via `mss`, skips inference if unchanged, sends to local `qwen3-vl:2b-instruct` (or cloud vision if Local Mode is off), and returns target coordinates + confidence score.
- **Outputs:** `{ target_bounds: { x: number, y: number, w: number, h: number }, confidence: number, explanation: string }`

#### 7. `voice_command`
- **Purpose:** Low-latency voice input and instant command routing.
- **Inputs:** `{ audio_stream_chunk: bytes, language?: "en" | "hi" | "auto" }`
- **Behavior:** Transcribes locally with Faster-Whisper; checks fast-path regex commands (`stop`, `cancel`, `approve`, `scroll`, `export pdf`) before routing complex questions to the LLM.
- **Outputs:** `{ transcript: string, fast_path_action?: string }`

---

### C. Safety, Control & Privacy Skills

#### 8. `approval_gate`
- **Purpose:** Prevent unauthorized external clicks, file moves, or exports.
- **Inputs:** `{ action_summary: string, target_bounds?: object, risk_level: "low" | "medium" | "high" }`
- **Behavior:** Draws a target highlight on the Windows overlay and displays the bottom confirmation bar: `[ ✓ Approve (Enter) ] [ ✕ Cancel ] [ Guide Only (Esc) ]`. Blocks execution until user responds.
- **Outputs:** `{ decision: "approved" | "cancelled" | "switch_to_guide" }`

#### 9. `human_takeover`
- **Purpose:** Instant hardware kill switch so the user always feels in control.
- **Inputs:** Global OS keyboard & mouse listener.
- **Behavior:** If the user presses `Esc` twice within 500ms OR moves the physical mouse more than `6px` during an automated action, immediately cancels all queued clicks/keystrokes, clears the overlay, and sets Asistent to `Idle`.
- **Outputs:** `{ interrupted: boolean, reason: "double_esc" | "mouse_move" }`

#### 10. `privacy_router`
- **Purpose:** Guarantee small-business financial data stays private.
- **Inputs:** `{ local_mode_enabled: boolean, request_type: "llm" | "vision" | "stt" }`
- **Behavior:** When `local_mode_enabled === true` (default), blocks all outbound cloud API calls and routes strictly to local DuckDB + Ollama + Faster-Whisper.
- **Outputs:** `{ provider: "local_ollama" | "local_whisper" | "cloud_api", network_allowed: boolean }`

---

## 6. UX Modes for Beginners

Asistent must expose three clear modes in the right-hand companion panel:
1. **Guide Mode (Default):** Never clicks on its own. Draws glowing circles, trajectory arrows, and short tooltips so the shop owner learns by doing.
2. **Approve Mode:** Highlights the exact target and pauses at `approval_gate` before every external action.
3. **Hands-Free Mode:** Runs multi-step workflows automatically with `human_takeover` armed at all times.

---

## 7. Step-by-Step Build Plan & Verification Checklist

### Build Phases
1. **Phase 1 — Local BI Core:** Scaffold FastAPI + DuckDB + SQLGlot (`data_ingestion`, `nl_to_sql`, `insight_and_export`) and the React dashboard with drag-and-drop Excel/CSV support.
2. **Phase 2 — In-App Asistent:** Add `data-agent-id` tags, the docked Asistent panel, `in_app_guide` SVG overlay, and `privacy_router`.
3. **Phase 3 — Windows Skydive Layer:** Wrap in Electron, add the click-through transparent Windows overlay window, wire `windows_uia_control`, `vision_screen_inspect`, and `voice_command`.
4. **Phase 4 — Safety & Packaging:** Implement `approval_gate`, `human_takeover` (double-`Esc` / >6px mouse move), pre-loaded sample retail datasets, and build the single Windows `.exe` installer.

### Post-Build Verification Checklist
- [ ] **Zero-Setup Check:** App launches on a fresh Windows 11 PC without installing Docker, Java, or PostgreSQL.
- [ ] **Data Accuracy Check:** Currency symbols (`₹`), axis scales, and table totals match the underlying DuckDB query with 0% hallucinated math.
- [ ] **SQL Safety Check:** Prompting `"delete all sales rows"` is blocked by SQLGlot before reaching DuckDB.
- [ ] **Latency Check:** Tier-1 in-app highlights render in `<200ms`; Tier-2 UIA actions in `<400ms`.
- [ ] **Safety Check:** Moving the mouse >6px or double-tapping `Esc` immediately halts any active automation.
- [ ] **Offline Check:** Disconnecting Wi-Fi while **Local Mode** is active still allows Excel ingestion, NL-to-SQL, voice commands, and PDF export.