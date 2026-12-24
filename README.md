# Dukaan Sarthi + Assistant

An offline-first Windows app for Indian kirana shops. Create bills, track customer credit and stock, reconcile cash and explore sales forecasts in English, Hindi or Hinglish.

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
[![Build Windows Installer](../../actions/workflows/release-windows.yml/badge.svg)](../../actions/workflows/release-windows.yml)

---

## Version 1.0.5

To switch languages, open **Aur / और / More → Bhasha / भाषा / Language**. Try typing “2 kg sugar and 1 packet Parle-G” with those products in your inventory. Review the matched items and quantities before saving. The assistant can ask for clarification when several products match.

This checkout contains the 1.0.5 source. Check the version of any installer on [GitHub Releases](https://github.com/vk-harsh/Dukaan-Sarthi/releases) before downloading. Published binaries may be older. The local 1.0.5 build is unsigned.

See the [verification results](docs/night12/results/checks.json), [tested fixes](docs/night12/LIMITS.md), [typed assistant evaluation](docs/night12/LANGUAGE.md) and [forecast evaluation](docs/night12/FORECAST.md). The demo uses synthetic shop data. Hardware compatibility and everyday use in a real shop need separate validation.

---

## Key features

| Module | What It Does |
|---|---|
| **Dashboard ("Aaj ki Dukaan")** | Live Today's Sales, Cash in Galla, Pending Udhaar, Critical Low-Stock count, Urgent Action Alerts (`Kyun?` reasons), Quick Counter Shortcuts (`+ New Bill`, `+ Add Udhaar`, `+ Log Expense`), and Recent Today's Activity. |
| **Counter Billing POS** | Fast product search with stock badges, **MRP price-cap enforcement**, live cart with integer-paise **CGST + SGST** split, `Walk-in Cash` / `UPI` / `Customer Khata`, idempotent bill saving, **A4 Receipt Print Preview** (with Devanagari font support), and immutable Recent Bills reprint. |
| **Khata & Udhaar + Daybook** | SQLite WAL (`synchronous=FULL`) integer-paise customer credit/debit ledger, customer master, and daily cash *roznamcha* with append-only audit log and latest-entry undo. |
| **Insights & Charts ("Vyapaar Analysis")** | Visual Analytics (Apache ECharts), Hinglish/English NL-to-SQL via **DuckDB + SQLGlot AST read-only guard**, **"Samjhao (Why?)"** step-by-step SQL explainer, rolling-origin statistical forecasting (*approximate range*), ABC-XYZ segments, Market Basket, GST summary, and PDF/Excel/CSV export. |
| **Hinglish Voice & Copilot** | 100+ offline kirana spoken/typed phrases (`hinglish_lexicon.py`), clickable **"Bolne ke Tarike / Commands"** cheat sheet, local PC-mic Faster-Whisper + `"Sarthi"` wake word, Virtual Cursor (`Guide` / `Approve` / persistent in-app `Auto` where money writes always ask `Approve`), and `Esc` x2 / mouse-move kill switch. |
| **Assistant engines** | Built-in offline commands work without an API key. Optional configurations support local Ollama or Gemini with an owner-provided key. Submission mode keeps processing in the built-in engine. |
| **Role-Based Access (Owner vs. Staff)** | Server-side scrypt PIN sessions. **Staff** role can bill, log khata, and print receipts, but `cost_price`, `profit`, `margin`, bill cancellation, and Settings are strictly hidden/blocked (`HTTP 403`). |

---

## Wave 3 desktop screens

| Home | Khata |
|---|---|
| ![Home](docs/screenshots/home_1024.png) | ![Account history and balance](docs/screenshots/khata_1024.png) |
| **Stock** | **Hisaab** |
| ![Stock](docs/screenshots/maal_stock_1024.png) | ![Hisaab](docs/screenshots/hisaab_1024.png) |

Open Khata to sort dues by age or amount, check running balances, copy reminders or record a repayment. Cash repayments update the drawer. UPI and bank payments reduce the outstanding balance without adding cash. Owners can close the day from Roznamcha. An unfinished bill resumes when you return to the counter on the same desktop profile.

## Other screens

| Aaj ki Dukaan / Insights | Samjhao (SQL Explainer) |
|---|---|
| ![Dashboard & Insights](docs/screenshots/01_dashboard.png) | ![Samjhao Explanation](docs/screenshots/02_samjhao_explanation.png) |

| Counter Billing & Operations | A4 Receipt Print Preview |
|---|---|
| ![Shop Operations](docs/screenshots/03_shop_operations.png) | ![Bill Print Preview](docs/screenshots/04_bill_print_preview.png) |

| Computer Check & AI Connections | Staff RBAC View (Cost/Profit Hidden) |
|---|---|
| ![Setup Assistant](docs/screenshots/05_setup_assistant.png) | ![Staff View](docs/screenshots/06_staff_view.png) |

---

## Historical benchmarks from earlier versions

- **Backend & Security Suite:** `296 passed` (`pytest`), `0` false negatives across `66` SQL/NL + `10` mutation attacks, `0` outbound network calls in default `Local Offline` mode, and `0` lost commits across `6` forced power-cut process kills.
- **Browser checks** covered 18 keyboard steps, 57 Home checks, 45 billing checks, 46 Maal checks and 8 owner/staff walkthroughs. See [Wave 3 checks](docs/WAVE3.md) for coverage and limitations.
- **NL-to-SQL Honesty Note:** `48.4% (15/31)` on 31 unseen held-out questions (frozen parser); `96.8% (30/31)` after fixing those same questions (not an independent test).
- **Statistical Forecast (3-fold rolling-origin):** `seasonal_naive` WAPE `67.93%` on synthetic demo data (`supermart_2yr_sales.csv`, 2,635 rows, 24 SKUs) and `blended_seasonal` `41.03%` on public UCI Online Retail (#352); 80% split-conformal intervals are labeled **`approximate range (not a guarantee)`**.

Full details: [Dukaan_Sarthi_Full_Report.pdf](docs/Dukaan_Sarthi_Full_Report.pdf) | [Dukaan_Sarthi_Project_Dossier.pdf](docs/Dukaan_Sarthi_Project_Dossier.pdf)

---

## Obsidian daily notes

In the desktop app, open **More → Settings → Obsidian** as the owner. Choose **Auto-sync** and select a private folder inside your vault. Obsidian can be closed. The app remembers that folder for this shop and updates `Dukaan Sarthi YYYY-MM-DD - Live.md` with today's bill count, net sales, expected cash and outstanding Khata balance. Search Obsidian for `tag:#dukaan-sarthi`.

Sync runs on owner startup, after ledger changes and about every 30 seconds while the app is open in owner mode. It updates today's report only. Use **Sync now** before closing if you just made a change. Turning sync off forgets the folder and leaves notes in place. One-time export remains available for separate snapshots.

Write your comments under **Shop notes**. Only the marked totals table is managed. If you edit that table or delete its markers, sync stops updating that note. Rename it to keep your edits, then sync again to create a fresh report. Folder errors are retried automatically.

Sync is one-way. Editing a note never changes the shop database. Customer names and individual transactions are excluded. Anyone with access to the folder can read the totals, including through any vault sync service you enable.

## Development Setup

### 1. Backend (Python 3.10+)
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Run tests:
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests -q
```

### 2. Desktop Frontend & Electron (Node 20+)
```powershell
cd desktop
npm ci
npm run type-check
npm run lint
npm run build:web
npm run build:electron
```

### 3. Build Windows `.exe` Installer Locally

Run from the repository root after installing the dependencies above. To reproduce the offline speech bundle, provide the cached Faster Whisper base model under `backend/models/whisper/models--Systran--faster-whisper-base` with the revision and snapshot layout in [the packaging configuration](packaging/electron-builder.yml). Model weights are excluded from Git. See the [model notice](packaging/NOTICE_WHISPER.txt).

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Plan lite
```
The generated installer will be at `release\Dukaan Sarthi Setup *.exe`.

---

## Next Version / Future Scope (`SUBMISSION_MODE=1` Gated — HTTP `404`)
The following modules exist in the codebase behind `SUBMISSION_MODE=1` and are disabled for Prototype v1.0 until validated on real shop hardware:
- Phone-Mic LAN Gateway (`backend/voice_gateway/`)
- External Windows UIA / Vision automation (`backend/asistent/uia_driver.py`, `vision_driver.py`)
- Direct `58mm` / `80mm` thermal ESC/POS printing
- Price Optimizer, Festival Planner & Clearance Combos
- Offline Ed25519 Licence Activation & Commercial Plan Selling (`Lite / Plus / Pro`)
- Optional Local Ollama Hybrid SQL fallback (`NOT VERIFIED`)

---

## Third-Party Notices & Security
- See [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md) for dependency licences.
- See [docs/SECURITY.md](docs/SECURITY.md) and [docs/LIMITATIONS.md](docs/LIMITATIONS.md) for threat model and known boundaries.
