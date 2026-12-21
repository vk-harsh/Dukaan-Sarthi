# Dukaan Sarthi · Night 1 Report

Visual review pending. All checks below are text-only (source, DOM measurements, test exit codes, Git diffs). No images were opened, analyzed, or sent to any model.

## Checkpoint Status

| ID | Unit of work | Status | Summary |
|---|---|---|---|
| A | Read rules, check branch/tooling, run baseline | DONE | Branch `codex/night1-home` created from `e3b818c`; baseline type-check, lint, web build, and `home_e2e.mjs` (57/57) passed. |
| B | Inventory Home actions, states, and data | DONE | Mapped 7 states and all selectors/destinations from source and `home_e2e.mjs`. |
| C | Persisted view switch and Simple Home | DONE | Commit `4fb4d0f`: `dukaan_home_view_v1` preference, `home.mode.simple`/`home.mode.pro` toggles, visible `<h1>`, refined spacing. |
| D | Professional Home and calculations | DONE | Commit `4fe281f`: integer-paise average bill, signed last-week comparison with actual date, safe bar heights, 7-day accessible list. |
| E | Flows, failure paths, and role transitions | DONE | `home_modes_e2e.mjs` (`flows` group): 36/36 passed (empty, products-no-bills, established, 6 fixtures, stress cases, failures, storage guard, owner→staff). |
| F | 16 display combinations, keyboard, and 4 PNGs | DONE | `home_modes_e2e.mjs` (`layout` group): 22/22 passed (16 unique matrix cases + 1 large-text Hindi Pro case); 4 synthetic PNGs saved. |
| G | English wording inventory | DONE | `docs/night1/ENGLISH.md` covers Home & Sidebar completely, 10–12 labels each for Billing/Khata/Maal/Hisaab/Settings, server templates, and rollout checklist. |
| H | Final checks and morning handoff | DONE | Final build and all 7 E2E suites passed (`git diff --check` exit 0); pre-existing changes preserved; not pushed. |

## Branch & Commits

- Starting commit: `e3b818c` (`v2`: `Stop PowerShell windows and hardware scans on repeated wake-word checks`)
- Working branch: `codex/night1-home` (local only; not merged, not pushed)
- Implementation commits:
  - `4fb4d0f` — `Add persisted Home view mode switch and refine Simple Home`
  - `4fe281f` — `Add Professional Home view with paise-exact calculations and detailed 7-day list`
  - Final handoff commit — recorded in `git log -1 --oneline` (adds `desktop/e2e/home_modes_e2e.mjs`, `docs/night1/ENGLISH.md`, `docs/night1/REPORT.md`, `docs/night1/screens/*.png`)
- Preserved pre-existing uncommitted/untracked files (untouched, not staged): `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`

## Changed Files (This Assignment)

- `desktop/src/screens/home/HomeScreen.tsx`
- `desktop/src/screens/home/homeView.ts` (new pure helper)
- `desktop/e2e/home_modes_e2e.mjs` (new E2E suite; existing tests untouched)
- `docs/night1/ENGLISH.md` (new read-only English inventory)
- `docs/night1/REPORT.md` (this report)
- `docs/night1/screens/home_simple_1024_hinglish_light.png` (74,344 bytes)
- `docs/night1/screens/home_pro_1024_hi_dark.png` (117,266 bytes)
- `docs/night1/screens/home_simple_1280_hinglish_light.png` (75,284 bytes)
- `docs/night1/screens/home_pro_1280_hi_dark.png` (117,583 bytes)

No changes to backend, business logic, database code, dependencies, lockfiles, packaging, or existing E2E tests.

## Home Inventory (Checkpoint B)

### State Differentiation (`HomeScreen.tsx` & `backend/bi_engine/home_summary.py`)

| State | Condition / Differentiating Field | Visible Output |
|---|---|---|
| Loading | `home === null && error === null` | `TodaySales` renders `—`; `Jobs` renders loading message; `Fact` rows and `WeekStrip` wait for `home`. |
| New shop (no products, no bills) | `khata_due === 0 && last_week_sales === null && last_7_days.every(total === 0)`, then `/api/bills?limit=1` returns `[]` and `/api/products?limit=1` returns `[]` | `newShop = { hasProducts: false }`; `FirstSteps` shows `home.first.maal` (owner only, primary) + `home.first.bill`; jobs/facts/week hidden. |
| Products exist, no bill | Same quiet check, `/api/bills?limit=1` returns `[]`, `/api/products?limit=1` non-empty | `newShop = { hasProducts: true }`; `FirstSteps` shows only `home.first.bill` (primary); jobs/facts/week hidden. |
| Established shop | `newShop === null && home !== null` | `TodaySales`, `home.new_bill` (primary), 4 quick actions, 3 `Fact` rows, `Jobs`, `WeekStrip`. |
| Quiet shop returning after a week | Same quiet check, `/api/bills?limit=1` non-empty | `newShop = null`; established view with ₹0 sales and `last_week_sales === null` (no comparison). |
| Jobs missing / failed | `jobsFailed === true` (`GET /api/home/jobs` rejected) | `data-testid="jobs-missing"` shown; sales, quick actions, facts, and week strip stay usable. |
| Summary failure | `error !== null` (`GET /api/home` or quiet check rejected) | `Notice kind="error"` with retry button (`Dobara koshish` / `दोबारा कोशिश`) incrementing `attempt`. |

### Controls & Selectors

| Selector | Role | Value / Destination |
|---|---|---|
| `data-sarthi-id="section.dashboard_kpis"` | all | Root Home container |
| `data-sarthi-id="home.mode.simple"` | all | Mode toggle (`aria-pressed`), persists `'simple'` |
| `data-sarthi-id="home.mode.pro"` | all | Mode toggle (`aria-pressed`), persists `'pro'` |
| `data-testid="home-sales"` | all | Net sales today (`home.sales`) via `rupees()` |
| `data-testid="home-comparison"` | all | Comparison vs `last_week_date` / `last_week_sales` |
| `data-testid="home-avg-bill"` | all | Pro mode only: integer-paise average bill (`—` when 0 bills) |
| `data-testid="home-last-week"` | all | Pro mode only: `home.last_week_sales` (`—` when `null`) |
| `data-testid="home-week"` / `home-week-list` | all | 7-day strip; Pro mode adds exact daily list with `(abhi tak)` marker |
| `data-testid="first-steps"` | all | Onboarding card when `newShop !== null` (kept in both modes) |
| `data-sarthi-id="home.first.maal"` | owner | `{ screen: 'maal', maal: { tab: 'stock' } }` |
| `data-sarthi-id="home.first.bill"` | all | `{ screen: 'bill' }` |
| `data-sarthi-id="home.new_bill"` | all | `{ screen: 'bill' }` (primary when `!newShop`) |
| `data-sarthi-id="home.add_udhaar"` | all | `{ screen: 'khata' }` |
| `data-sarthi-id="home.stock_in"` | owner | `{ screen: 'maal', maal: { tab: 'purchase' } }` |
| `data-sarthi-id="home.stock"` | staff | `{ screen: 'maal', maal: { tab: 'stock' } }` |
| `data-sarthi-id="home.speak"` | all | `onSpeak()` (keyboard focus verified; mic not activated in tests) |
| `data-testid="home-jobs"` / `data-testid="jobs-missing"` | all | Up to 3 server jobs with reasons, or missing-jobs fallback |
| `data-sarthi-id="home.job.${job.kind}"` | per server role | `onAction(job.action)` |
| `data-sarthi-id="home.cash"` | all | `home.cash_in_drawer` → `onOpenDaybook()` |
| `data-sarthi-id="home.khata"` | all | `home.khata_due` → `{ screen: 'khata' }` |
| `data-sarthi-id="home.low_stock"` | all | `home.low_stock_count` → `{ screen: 'maal', maal: { tab: 'stock' } }` |
| `data-sarthi-id="home.open_hisaab"` | all | `{ screen: 'hisaab' }` |

## Final Verification Results (Isolated Temp `DUKAAN_DATA_DIR`)

| Command / Suite | Exit | Passed | Failed | Notes |
|---|---:|---:|---:|---|
| `rtk npm --prefix desktop run type-check` | 0 | — | 0 | Clean TypeScript check (web + electron). |
| `rtk npm --prefix desktop run lint` | 0 | — | 0 | Clean ESLint check. |
| `rtk npm --prefix desktop run build:web` | 0 | — | 0 | `index.js` 349.05 kB; `HisaabScreen` 523.28 kB (pre-existing Vite chunk warning + CJS/postcss warnings). |
| `home_e2e.mjs` | 0 | 57 | 0 | Baseline unchanged. |
| `keyboard_e2e.mjs` | 0 | — | 0 | Exited 0 (script uses its own step format rather than `PASS ` prefix). |
| `home_modes_e2e.mjs` (`NIGHT1_GROUP=flows`) | 0 | 36 | 0 | Covers onboarding, 6 literal fixtures, stress cases, failures, storage guard, owner→staff. |
| `home_modes_e2e.mjs` (`NIGHT1_GROUP=layout`) | 0 | 22 | 0 | 16 unique combinations + 1 large-text Hindi Pro check; all `overflow=0`, `vis=true`, `cov=false`, `small=0`, `clip=0`. |
| `billing_e2e.mjs` | 0 | 45 | 0 | Baseline unchanged. |
| `maal_e2e.mjs` | 0 | 46 | 0 | Baseline unchanged. |
| `wave3_e2e.mjs` | 0 | 8 | 0 | Baseline unchanged. |
| `rtk git diff --check` | 0 | — | 0 | No whitespace errors. |

Exact failed assertions: **None.**

### Display Matrix (16 Unique Cases + Large Text Hindi)

| Case | Overflow | Primary (`x,y,w×h`) | Visible | Covered | `<44px` btns | Clipped | OK |
|---|---:|---|---|---|---|---|---|
| `simple\|hinglish\|light\|1024x768` | 0 | `616,86,190x88` | true | false | 0 | 0 | true |
| `simple\|hinglish\|light\|1280x720` | 0 | `744,86,254x88` | true | false | 0 | 0 | true |
| `simple\|hinglish\|dark\|1024x768` | 0 | `616,86,190x88` | true | false | 0 | 0 | true |
| `simple\|hinglish\|dark\|1280x720` | 0 | `744,86,254x88` | true | false | 0 | 0 | true |
| `simple\|hi\|light\|1024x768` | 0 | `616,86,190x88` | true | false | 0 | 0 | true |
| `simple\|hi\|light\|1280x720` | 0 | `744,86,254x88` | true | false | 0 | 0 | true |
| `simple\|hi\|dark\|1024x768` | 0 | `616,86,190x88` | true | false | 0 | 0 | true |
| `simple\|hi\|dark\|1280x720` | 0 | `744,86,254x88` | true | false | 0 | 0 | true |
| `pro\|hinglish\|light\|1024x768` | 0 | `616,86,190x122` | true | false | 0 | 0 | true |
| `pro\|hinglish\|light\|1280x720` | 0 | `744,86,254x110` | true | false | 0 | 0 | true |
| `pro\|hinglish\|dark\|1024x768` | 0 | `616,86,190x122` | true | false | 0 | 0 | true |
| `pro\|hinglish\|dark\|1280x720` | 0 | `744,86,254x110` | true | false | 0 | 0 | true |
| `pro\|hi\|light\|1024x768` | 0 | `616,86,190x110` | true | false | 0 | 0 | true |
| `pro\|hi\|light\|1280x720` | 0 | `744,86,254x110` | true | false | 0 | 0 | true |
| `pro\|hi\|dark\|1024x768` | 0 | `616,86,190x110` | true | false | 0 | 0 | true |
| `pro\|hi\|dark\|1280x720` | 0 | `744,86,254x110` | true | false | 0 | 0 | true |
| `large_text\|pro\|hi\|light\|1024x768` | 0 | `632,92,180x139` | true | false | 0 | 0 | true |

## Operator & Staff Review

- **New operator**: First open defaults to Simple (`Seedha`/`सरल`). Empty shop and products-without-bills states both show `FirstSteps` in either mode; `home.new_bill` is clearly highlighted once established. Corrupt or blocked `localStorage` for `dukaan_home_view_v1` degrades safely to in-memory state without blocking billing.
- **Staff user**: Switching owner→staff while `pro` is active keeps `home.stock_in` hidden (`count === 0`), shows `home.stock`, and displays zero cost/profit/supplier/PIN information.
- **No extra fetches or writes**: Verified 5 consecutive mode toggles trigger 0 `/api/home` requests and 0 non-GET `/api/*` requests.

## Screenshots (Visual Review Pending)

1. `docs/night1/screens/home_simple_1024_hinglish_light.png` (74,344 bytes)
2. `docs/night1/screens/home_pro_1024_hi_dark.png` (117,266 bytes)
3. `docs/night1/screens/home_simple_1280_hinglish_light.png` (75,284 bytes)
4. `docs/night1/screens/home_pro_1280_hi_dark.png` (117,583 bytes)

None of the screenshots capture PIN or recovery screens. All four use synthetic seeded data only.

## Missing Tests, Remaining Risks & First Item for Codex

- **Visual review pending**: Inspect the 4 PNGs in `docs/night1/screens/` for visual balance, bar spacing, Devanagari glyph alignment, and contrast in dark mode — especially `home_pro_1024_hi_dark.png`.
- **Minor layout note**: In Pro mode at `1024x768`, `BigButton` height expanded from `88px` to `122px` (Hinglish) / `110px` (Hindi) because `TodaySales` renders the extra average-bill / last-week breakdown inside the shared 2-column grid row. All buttons stay fully above the fold; check visually whether you prefer `items-start` on the quick-action grid or matched row height.
- **Not tested tonight**: Electron desktop wrapper (`electron_e2e.mjs`), backend `pytest` (no backend files changed), real microphone activation, and actual human usability testing.
- **English rollout note**: `SetupAssistant.tsx:429` compares `lang === 'english'` (instead of `'en'`); flagged in `docs/night1/ENGLISH.md`.
- **First item Codex should inspect**: Open the 4 PNGs in `docs/night1/screens/` alongside `desktop/src/screens/home/HomeScreen.tsx` and confirm the Pro mode summary breakdown and `WeekStrip` daily list look crisp at `1024×768` before reviewing `docs/night1/ENGLISH.md` for the next wave.
