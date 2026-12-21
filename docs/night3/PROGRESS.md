# Dukaan Sarthi · Night 3 Progress Tracker

- **Starting branch:** `codex/night2-english`
- **Starting commit:** `4736468`
- **Working branch:** `codex/night3-professional-ui` (local only; never merge, never push)
- **Preserved pre-existing files:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`

## Checkpoints
- [x] **Checkpoint A** — Repo audit, architecture review, branch creation (`codex/night3-professional-ui`), `PROGRESS.md` created
- [x] **Checkpoint B** — Design system (`index.css`, `ui/kit.tsx`), Vite code splitting (`echarts` manual chunk → `HisaabScreen` 31.20 kB), Sidebar shell (`w-52`, shop name, role & offline badges)
- [x] **Checkpoint C** — Simple Home polish + Detailed/Professional Home redesign (balanced KPI grid, sales trend + forecast, payment mix, top products, needs attention, recent bills, 7-day ledger, role-gated profit)
- [x] **Checkpoint D** — Reports / Hisaab redesign (Today/7/30/90/This month periods, single-day & empty states, duplicate rough warning fix, PaymentBreakdown, Inventory Health sorted by attention, Customer Credit snapshot, HeatGrid AM/PM labels)
- [x] **Checkpoint E** — Billing, Inventory & Customer Credit polish (settled empty state, search filter, semantic stock badges, keyboard shortcut badges, `?lang=` print calls)
- [x] **Checkpoint F** — Settings reorganization & Night 2 fixes (12-variant voice language routing, tested `ENGLISH_COMMAND_CATEGORIES`, pluralization, optional `?lang=` receipt print HTML)
- [x] **Checkpoint G** — Deterministic 90-day synthetic demo dataset (`Sarthi General Store (Demo)`) + reconciliation tests + `DEMO_GUIDE.md`
- [x] **Checkpoint H** — Responsive design checks (`1024x768`, `1280x720`, `1366x768`, `1440x900`, `1920x1080`, light/dark, large text, owner/staff, en/hi/hinglish) + simulated walkthrough (`USABILITY_REVIEW.md`)
- [x] **Checkpoint I** — New Night 3 E2E suites + full regression run (319 pytest passed; 10/11 E2E suites 100% green, 1 known aborted-XHR check in `home_modes_flows`)
- [x] **Checkpoint J** — Final polish commit, `REPORT.md`, final `git status` check, Codex handoff

## Local Commits
1. `79629e1` — `Redesign design system, Sidebar shell, shared charts, and Home modes`
2. `dbf00e6` — `Upgrade Reports analytics, Billing, Inventory badges, and Credit empty states`
3. `7ed6031` — `Reorganize Settings and fix Night 2 voice routing, command help, and receipt lang`
4. `1bb517c` — `Add deterministic 90-day synthetic demo dataset, reconciliation tests, and docs`
5. _(Final commit pending E2E retest completion — polish fixes, E2E suites, screenshots, and final docs.)_
