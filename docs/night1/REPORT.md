# Dukaan Sarthi · Night 1 Report

Visual review pending. All checks below are text-only (source, DOM measurements, test exit codes, Git diffs). No images were opened, analyzed, or sent to any model.

## Checkpoint Status

| ID | Unit of work | Status | Summary |
|---|---|---|---|
| A | Read rules, check branch/tooling, run baseline | DONE | Branch `codex/night1-home` created from `e3b818c`; baseline type-check, lint, web build, and `home_e2e.mjs` (57/57) passed. |
| B | Inventory Home actions, states, and data | DONE | Mapped 7 states and all selectors/destinations from source and `home_e2e.mjs`. |
| C | Persisted view switch and Simple Home | PENDING | In progress. |
| D | Professional Home and calculations | PENDING | Not started. |
| E | Flows, failure paths, and role transitions | PENDING | Not started. |
| F | 16 display combinations, keyboard, and 4 PNGs | PENDING | Not started. |
| G | English wording inventory | PENDING | Not started. |
| H | Final checks and morning handoff | PENDING | Not started. |

## Environment & Baseline (Checkpoint A)

- Start branch: `v2` at `e3b818c` (`Stop PowerShell windows and hardware scans on repeated wake-word checks`)
- Working branch: `codex/night1-home`
- Preserved pre-existing changes (untouched): `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`
- Tooling verified present: `rtk`, Git, Node `v26.13.0`, npm `11.12.1`, `backend/.venv/Scripts/python.exe`, `desktop/node_modules`, `desktop/e2e/home_e2e.mjs`, `desktop/e2e/keyboard_e2e.mjs`, `desktop/e2e/billing_e2e.mjs`, `desktop/e2e/maal_e2e.mjs`, `desktop/e2e/wave3_e2e.mjs`, `scripts/run_playwright_e2e.py`.
- Baseline did not already contain `desktop/e2e/home_modes_e2e.mjs`, `docs/night1/REPORT.md`, `docs/night1/ENGLISH.md`, or `docs/night1/screens/`.
- Baseline command results (isolated temp `DUKAAN_DATA_DIR`):
  - `rtk npm --prefix desktop run type-check`: exit 0
  - `rtk npm --prefix desktop run lint`: exit 0
  - `rtk npm --prefix desktop run build:web`: exit 0 (`HisaabScreen` 523.28 kB pre-existing Vite chunk warning; `postcss.config.js` module-type warning; CJS Vite Node API deprecation warning)
  - `rtk backend\.venv\Scripts\python.exe scripts/run_playwright_e2e.py home_e2e.mjs`: exit 0 (57/57 PASS)

## Home Inventory (Checkpoint B)

### State Differentiation (`HomeScreen.tsx` & `backend/bi_engine/home_summary.py`)

| State | Condition / Differentiating Field | Visible Output |
|---|---|---|
| Loading | `home === null && error === null` | `TodaySales` renders `—`; `Jobs` renders loading message; `Fact` rows and `WeekStrip` wait for `home`. |
| New shop (no products, no bills) | `khata_due === 0 && last_week_sales === null && last_7_days.every(total === 0)`, then `/api/bills?limit=1` returns `[]` and `/api/products?limit=1` returns `[]` | `newShop = { hasProducts: false }`; `FirstSteps` shows `home.first.maal` (owner only, primary) + `home.first.bill`; jobs/facts/week hidden. |
| Products exist, no bill | Same quiet check, `/api/bills?limit=1` returns `[]`, `/api/products?limit=1` non-empty | `newShop = { hasProducts: true }`; `FirstSteps` shows only `home.first.bill` (primary); jobs/facts/week hidden. |
| Established shop | `newShop === null && home !== null` | `TodaySales`, `home.new_bill` (primary), 4 quick actions, `Jobs`, 3 `Fact` rows, `WeekStrip`. |
| Quiet shop returning after a week | Same quiet check, `/api/bills?limit=1` non-empty | `newShop = null`; established view with ₹0 sales and `last_week_sales === null` (no comparison). |
| Jobs missing / failed | `jobsFailed === true` (`GET /api/home/jobs` rejected) | `data-testid="jobs-missing"` shown; sales, quick actions, facts, and week strip stay usable. |
| Summary failure | `error !== null` (`GET /api/home` or quiet check rejected) | `Notice kind="error"` with retry button (`Dobara koshish` / `दोबारा कोशिश`) incrementing `attempt`. |

### Controls & Selectors

| Selector | Role | Value / Destination |
|---|---|---|
| `data-sarthi-id="section.dashboard_kpis"` | all | Root Home container |
| `data-testid="home-sales"` | all | Net sales today (`home.sales`) via `rupees()` |
| `data-testid="home-comparison"` | all | Comparison vs `last_week_date` / `last_week_sales` |
| `data-testid="first-steps"` | all | Onboarding card when `newShop !== null` |
| `data-sarthi-id="home.first.maal"` | owner | `{ screen: 'maal', maal: { tab: 'stock' } }` |
| `data-sarthi-id="home.first.bill"` | all | `{ screen: 'bill' }` |
| `data-sarthi-id="home.new_bill"` | all | `{ screen: 'bill' }` (primary when `!newShop`) |
| `data-sarthi-id="home.add_udhaar"` | all | `{ screen: 'khata' }` |
| `data-sarthi-id="home.stock_in"` | owner | `{ screen: 'maal', maal: { tab: 'purchase' } }` |
| `data-sarthi-id="home.stock"` | staff | `{ screen: 'maal', maal: { tab: 'stock' } }` |
| `data-sarthi-id="home.speak"` | all | `onSpeak()` (opens assistant panel & triggers wake signal) |
| `data-testid="home-jobs"` / `data-testid="jobs-missing"` | all | Up to 3 server jobs with reasons, or missing-jobs fallback |
| `data-sarthi-id="home.job.${job.kind}"` | per server role | `onAction(job.action)` |
| `data-sarthi-id="home.cash"` | all | `home.cash_in_drawer` → `onOpenDaybook()` |
| `data-sarthi-id="home.khata"` | all | `home.khata_due` → `{ screen: 'khata' }` |
| `data-sarthi-id="home.low_stock"` | all | `home.low_stock_count` → `{ screen: 'maal', maal: { tab: 'stock' } }` |
| `data-sarthi-id="home.open_hisaab"` | all | `{ screen: 'hisaab' }` |

Notes from `home_e2e.mjs`:
- `home.cash`, `home.khata`, `home.low_stock` joined innerText must remain `'Galle mein aaj ka cash ₹1,200,Udhaar lena baaki ₹400,Maal khatam ya kam 1 cheez'`.
- `HisaabScreen` bundle must not load when Home opens.
- Owner/staff distinction relies strictly on `role` prop from server session; `home.stock_in` must never render for staff.

## Next Action

Implement Checkpoint C (persisted `dukaan_home_view_v1` mode switch and refined Simple Home layout).
