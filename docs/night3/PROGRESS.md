# Dukaan Sarthi · Night 3 Progress Tracker

- **Starting branch:** `codex/night2-english`
- **Starting commit:** `4736468`
- **Working branch:** `codex/night3-professional-ui` (local only; never merge, never push)
- **Preserved pre-existing files:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`

## Checkpoints
- [x] **Checkpoint A** — Repo audit, architecture review, branch creation (`codex/night3-professional-ui`), `PROGRESS.md` created
- [ ] **Checkpoint B** — Design system (`tailwind.config.js`, `index.css`, `ui/kit.tsx`), Vite code splitting (`echarts` manual chunk), Sidebar & lightweight page shell
- [ ] **Checkpoint C** — Simple Home polish + Detailed/Professional Home redesign (KPIs, Sales Trend, Payment Breakdown, Business Health, Recent Activity, role-gated profit)
- [ ] **Checkpoint D** — Reports / Hisaab redesign (Today/7/30/90/This month periods, single-day & empty handling, duplicate warning fix, Payment donut/bar with %, Inventory Health, Customer Credit summary, improved HeatGrid AM/PM labels, accessible data tables)
- [ ] **Checkpoint E** — Billing, Inventory & Customer Credit visual/UX polish (empty state when all payments settled, prominent search & payment hierarchy, clean stock badges, readable tables)
- [ ] **Checkpoint F** — Settings reorganization & Night 2 fixes (voice language routing for Hindi/Hinglish/English variants, pluralization, duplicated low-confidence warning, tested English voice command cheat sheet, optional `?lang=` receipt HTML, masked screenshots)
- [ ] **Checkpoint G** — Deterministic 90-day synthetic retail demo dataset (`Sarthi General Store`) + safe launcher + `docs/night3/DEMO_GUIDE.md`
- [ ] **Checkpoint H** — Responsive design checks (`1024x768`, `1280x720`, `1366x768`, `1440x900`, `1920x1080`, light/dark, large text, owner/staff, en/hi/hinglish) + simulated first-time shopkeeper walkthrough (`USABILITY_REVIEW.md`)
- [ ] **Checkpoint I** — New Night 3 E2E suites + full regression run (type-check, lint, build:web, build:electron, check_i18n, pytest, all existing E2E suites, `git diff --check`)
- [ ] **Checkpoint J** — Screenshots (`docs/night3/screens/`), `REPORT.md`, `METRIC_DEFINITIONS.md`, `REMAINING_ISSUES.md`, final local commits & Codex handoff

## Key Design Decisions
- Keep **zero new charting/font dependencies**: reuse bundled `echarts` (`^5.5.1`) and bundled `Noto Sans Devanagari`.
- Split `echarts` into a dedicated Rollup chunk in `vite.config.ts` so `HisaabScreen` shrinks far below Vite's 500 kB warning limit without raising limits.
- Preserve every `data-sarthi-id`, `data-agent-id`, `data-testid`, keyboard shortcut, draft persistence key, and backend API schema contract.
- Use integer-paise math and Indian digit grouping (`en-IN` / `hi-IN`, `₹`) everywhere; never invent figures or use `Math.random()`.
- Role enforcement: staff never see gross profit, purchase cost, or cost-coverage data in UI or API.
- Visual tone: calm commercial ledger/admin palette (slate surfaces, deep navy ink, brand blue `#2563eb` primary accent, emerald positive, amber warning, red urgent/destructive only), solid surfaces only (no blur/glass/gradients for weak Windows PCs).

## Commits
_(Updated as each milestone is committed.)_
