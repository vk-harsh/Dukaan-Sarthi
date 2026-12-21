# Dukaan Sarthi · Night 3 Report (Professional UI, BI, Analytics & Product Experience)

Visual review completed on key screenshots (`simple_home_light_1280`, `detailed_home_light_1280`, `detailed_home_dark_1280`, `detailed_home_1024x768`, `detailed_home_hi_1280`, `reports_90d_light_1280`, `reports_inventory_credit_1280`, `billing_multi_item_1280`, `inventory_stock_1280`, `customer_credit_1280`, `settings_light_1280`) — layout, contrast, Devanagari rendering, charts, badges, and empty states look crisp with zero clipping or horizontal overflow. All remaining screenshots were verified via DOM geometry/overflow/error assertions.

## Branch & Commits

- **Starting branch / commit:** `codex/night2-english` @ `4736468`
- **Final branch:** `codex/night3-professional-ui` (local only — **not merged, not pushed**)
- **Preserved pre-existing files (untouched, unstaged):** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`
- **Local commits:**
  1. `79629e1` — `Redesign design system, Sidebar shell, shared charts, and Home modes`
  2. `dbf00e6` — `Upgrade Reports analytics, Billing, Inventory badges, and Credit empty states`
  3. `7ed6031` — `Reorganize Settings and fix Night 2 voice routing, command help, and receipt lang`
  4. `1bb517c` — `Add deterministic 90-day synthetic demo dataset, reconciliation tests, and docs`
  5. Final handoff commit — polish fixes (44px targets, `InventoryHealthCard` sorting, duplicate delta removal, `OverlayWindow` duplicate effect fix, opening cash float in demo script), E2E test suites (`professional_ui_e2e.mjs`, `demo_screens_e2e.mjs`), `capture_night3_demo_screens.py`, 19 synthetic screenshots in `docs/night3/screens/`, and Night 3 documentation.

## First Things Codex Should Review

1. **`backend/bi_engine/home_summary.py:63` (`cash_in_drawer` opening balance):** Home calls `ops.daybook_summary(today.isoformat())["expected_cash"]` with default `opening_balance=0.0`, so an opening cash float saved via `set_opening()` is reflected in Daybook but not in Home's `Cash in drawer` card (showing `-₹1,710` in the synthetic demo after cash expenses). Documented in `REMAINING_ISSUES.md` — recommend deciding whether `home_summary` should read `daybook_status()["opening"]`.
2. **`home_modes_flows` aborted XHR check (`35/36`):** The single failure in `home_modes_e2e.mjs` is the pre-existing `no unexpected failed requests` listener catching `page.goto()` cancelling in-flight Detailed Home analytics requests (`GET /api/hisaab`, `/api/forecast/sales`, `/api/stock/status`, `/api/khata/balances`, `/api/bills`). Zero 4xx/5xx server errors and zero console/page errors occurred.
3. **Visual review of remaining screenshots:** Open `detailed_home_1366x768.png`, `detailed_home_1920x1080.png`, `detailed_home_hinglish_1280.png`, `empty_dashboard_light.png`, `single_day_report_light.png`, `simple_home_dark_1280.png`, `reports_sales_forecast_1280.png`, and `reports_payment_products_1280.png` in `docs/night3/screens/`.
4. **Receipt HTML localization (`backend/bi_engine/shop_ops.py` `render_bill_print`):** Verify Devanagari thermal receipt printing on physical hardware (`58mm`/`80mm`) before enabling localized thermal defaults in production.

## Architecture & Design Decisions

- **Zero new dependencies:** Reused bundled `echarts` (`^5.5.1`) and locally bundled `Noto Sans Devanagari`. Offline-first operation preserved 100%.
- **Shared design system (`desktop/src/ui/kit.tsx`, `index.css`):** Added `PageHeader`, `Badge`, `KpiCard`, `Skeleton`, `plural()`; refined CSS custom properties, solid surfaces only (no blur/glass/gradients for weak PCs), `prefers-reduced-motion` support, semantic emerald/amber/red/blue palette, `tabular-nums` alignment, and strict `min-h-[44px]` touch targets.
- **Vite code splitting (`desktop/vite.config.ts`):** Isolated `echarts` + `zrender` into a dedicated vendor chunk (`500.63 kB` / `168.21 kB` gzipped) and `react-icons` (`21.44 kB`), shrinking `HisaabScreen` from **524.97 kB** down to **31.20 kB** (`11.13 kB` gzipped). Did not raise `chunkSizeWarningLimit`.
- **Two distinct Home modes (`HomeScreen.tsx`):**
  - *Simple Home*: calm everyday shopkeeper screen — `Today's Sales`, 4 large action buttons, 3 operational KPIs, Today's Tasks, 7-day strip, and helpful onboarding with `"Try sample data"`.
  - *Detailed Home*: genuine business overview — period switcher (`7d` / `30d` / `90d`), balanced two-tier KPI grid (role-gated Gross Profit with cost-coverage % for owner only), ECharts Sales Trend + Forecast cone, Payment Mix, Today's Tasks, Top-Selling Items, Needs Attention (low stock + oldest credit dues), Recent Bills table, and 7-day ledger.
- **Reports & Analytics (`HisaabScreen.tsx`, `PaymentBreakdown.tsx`, `SalesChart.tsx`, `HeatGrid.tsx`):**
  - Added `Today` (`1`), `7 days`, `30 days`, `90 days`, `This month`.
  - Single-day summary card & empty state replace giant single-dot charts.
  - Removed duplicated low-confidence forecast warning.
  - Upgraded `HeatGrid` with readable AM/PM ticks (`8a`–`9p`), accessible `sr-only` labels, and empty-data guard.
  - Added live snapshot cards (`Inventory health` sorted by `byAttention`, `Customer credit snapshot`) explicitly labeled as current snapshots.
- **Night 2 fixes:** 12-variant voice language routing (`switch to hindi/hinglish/english`, `change language to ...`), verified `ENGLISH_COMMAND_CATEGORIES` tested against `route_utterance()`, singular/plural English grammar (`plural()`), optional `?lang=` on `/api/bills/{invoice_no}/print`, reorganized Settings sections, and Customer Credit `"All payments are settled."` empty state.
- **90-day synthetic demo (`backend/scripts/seed_demo_shop.py`):** Deterministic (`--seed 42`) Indian general store (`Sarthi General Store (Demo)`) using real domain services, protected by `.sarthi_demo_marker`, verified with full financial and stock-ledger reconciliation (`test_demo_seed.py`).

## New & Modified Core Files

- **Design system & shell:** `desktop/vite.config.ts`, `desktop/src/index.css`, `desktop/src/ui/kit.tsx`, `desktop/src/components/Shell/Sidebar.tsx`, `desktop/src/App.tsx`, `desktop/src/components/Shell/SettingsScreen.tsx`
- **Home & Reports:** `desktop/src/screens/home/HomeScreen.tsx`, `desktop/src/screens/home/homeView.ts`, `desktop/src/screens/hisaab/HisaabScreen.tsx`, `desktop/src/screens/hisaab/SalesChart.tsx`, `desktop/src/screens/hisaab/PaymentBreakdown.tsx`, `desktop/src/screens/hisaab/HeatGrid.tsx`, `desktop/src/screens/hisaab/conclusions.ts`
- **Operations screens:** `desktop/src/components/BillingPOS.tsx`, `desktop/src/screens/maal/StockRow.tsx`, `desktop/src/screens/maal/stockWords.ts`, `desktop/src/screens/khata/KhataScreen.tsx`
- **Backend:** `backend/bi_engine/hinglish_lexicon.py`, `backend/bi_engine/shop_ops.py`, `backend/main.py`, `backend/scripts/seed_demo_shop.py`
- **Tests & scripts:** `backend/tests/test_night3_fixes.py`, `backend/tests/test_demo_seed.py`, `desktop/e2e/professional_ui_e2e.mjs`, `desktop/e2e/demo_screens_e2e.mjs`, `scripts/capture_night3_demo_screens.py` (plus minor DOM-assertion updates in `home_e2e.mjs` and `english_e2e.mjs`)
- **Documentation:** `docs/night3/REPORT.md`, `docs/night3/PROGRESS.md`, `docs/night3/METRIC_DEFINITIONS.md`, `docs/night3/DEMO_GUIDE.md`, `docs/night3/USABILITY_REVIEW.md`, `docs/night3/REMAINING_ISSUES.md`

## Exact Test & Build Results (Isolated Temp `DUKAAN_DATA_DIR`)

| Suite / Check | Result | Notes |
|---|---|---|
| `npm --prefix desktop run type-check` | **PASS (exit 0)** | Web & Electron TS strict check. |
| `npm --prefix desktop run build:web` | **PASS (exit 0)** | `HisaabScreen` 31.20 kB; isolated `echarts` chunk 500.63 kB. |
| `npm --prefix desktop run build:electron` | **PASS (exit 0)** | Electron main/preload compiled cleanly. |
| `npm --prefix desktop run lint` | **PASS (exit 0)** | Zero ESLint errors. |
| `node desktop/e2e/check_i18n.mjs` | **PASS (exit 0)** | 81 source files, 481 `pick()`, 22 3-arg `t()`, 0 issues. |
| Backend `pytest -q` (full suite) | **319 passed, 0 failed** | 12 pre-existing warnings; includes `test_night3_fixes.py` (14) & `test_demo_seed.py` (2). |
| `capture_night3_demo_screens.py` | **15/15 PASS** | 90-day demo (`953` bills, `72` products, `30` customers), `overflow=0`, 0 errors. |
| `professional_ui_e2e.mjs` | **27/27 PASS** | Walkthrough, empty/single-day, staff, draft, 5-viewport matrix, HI/Hinglish large text. |
| `english_e2e.mjs` (`flows`) | **20/20 PASS** | All Night 2 English flows unchanged. |
| `english_e2e.mjs` (`responsive`) | **13/13 PASS** | `overflow=0, small=0, badText=false` across all 9 `lang × viewport` cases. |
| `home_e2e.mjs` | **57/57 PASS** | Full baseline preserved (3 updated DOM-text checks documented). |
| `home_modes_e2e.mjs` (`layout`) | **22/22 PASS** | All 16 matrix cases + large text Hindi Pro `1024x768`: `overflow=0, small=0, clip=0`. |
| `home_modes_e2e.mjs` (`flows`) | **35 passed, 1 failed** | Functional assertions all pass; `requestfailed` caught 5 `page.goto()`-aborted analytics XHRs (see Review #2). |
| `billing_e2e.mjs` | **45/45 PASS** | Existing billing & returns baseline. |
| `maal_e2e.mjs` | **46/46 PASS** | Existing inventory, purchase & staff baseline. |
| `wave3_e2e.mjs` | **8/8 PASS** | Existing Wave 3 layout matrix. |
| `keyboard_e2e.mjs` | **18 steps PASS** | Keyboard-only workflow. |
| `git diff --check` | **PASS (exit 0)** | Zero whitespace/conflict markers. |

## Screenshots (`docs/night3/screens/` — 19 Synthetic PNGs, No Secrets/PINs/Machine IDs)

1. `simple_home_light_1280.png` (89,543 bytes)
2. `simple_home_dark_1280.png` (90,708 bytes)
3. `detailed_home_light_1280.png` (263,149 bytes)
4. `detailed_home_dark_1280.png` (266,421 bytes)
5. `detailed_home_1024x768.png` (97,594 bytes)
6. `detailed_home_1366x768.png` (113,999 bytes)
7. `detailed_home_1920x1080.png` (184,024 bytes)
8. `detailed_home_hi_1280.png` (105,256 bytes)
9. `detailed_home_hinglish_1280.png` (99,411 bytes)
10. `empty_dashboard_light.png` (53,511 bytes)
11. `single_day_report_light.png` (92,056 bytes)
12. `reports_90d_light_1280.png` (300,018 bytes)
13. `reports_sales_forecast_1280.png` (105,533 bytes)
14. `reports_payment_products_1280.png` (77,771 bytes)
15. `reports_inventory_credit_1280.png` (83,108 bytes)
16. `billing_multi_item_1280.png` (107,635 bytes)
17. `inventory_stock_1280.png` (77,432 bytes)
18. `customer_credit_1280.png` (78,697 bytes)
19. `settings_light_1280.png` (74,159 bytes)

## Documentation Links
- [PROGRESS.md](PROGRESS.md)
- [METRIC_DEFINITIONS.md](METRIC_DEFINITIONS.md)
- [DEMO_GUIDE.md](DEMO_GUIDE.md)
- [USABILITY_REVIEW.md](USABILITY_REVIEW.md)
- [REMAINING_ISSUES.md](REMAINING_ISSUES.md)
