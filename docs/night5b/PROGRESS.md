# Dukaan Sarthi · Night 5B Progress Tracker (Sarthi AI 2.0)

- **Base branch:** `codex/night5a-assistant-foundation` @ `637d0d6`
- **Working branch:** `codex/night5b-gemini-planner` (local only; never merge, never push)
- **Preserved pre-existing files:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`

## Checkpoints
- [x] **A** — Night 5A integration gaps closed (draft sync + monotonic `client_seq` + one-time `POST /api/assistant/confirm`, unified `/api/forecast/sales` backed by `ForecastCache` with strict `SalesForecast` contract parity, live DB product & customer ambiguity with masked phone labels & ordinal recheck)
- [x] **B** — Bounded multi-step planner & local sequential executor (`backend/asistent/planner.py`, `PLANNER_SAFE_TOOLS`, `rank_products_by_velocity`, `prepare_purchase_list_draft`, legacy `/api/asistent/chat` privacy guard)
- [x] **C** — Short session-scoped offline conversation memory isolated by `(session_id, shop_id, role)` with bounded turn ring, result ID cap, TTL, 3-turn low-stock→fastest→top-3 unsaved draft, compound forecast+order list, `kal` tense tests
- [x] **D** — Optional privacy-strict Gemini planner adapter (`sanitize_for_gemini`, `plan_bounded_with_gemini`, single mocked HTTP call, zero retries, `429`/`401`/timeout/`SAFETY`/malformed handling, pre- and post-call privacy recheck)
- [x] **E** — Existing Night 3 assistant panel integration (status badge, `Stop`, selectable clarifications, editable unsaved purchase-list draft card, 1024×768 & 1366×768 light/dark verified)
- [x] **F** — Full verification (`382 passed, 0 failed` single clean `pytest`, `type-check`, `lint`, `build:web`, `build:electron`, `check_i18n`, `git diff --check`, 9/10 E2E green + `home_modes_e2e` 35/36 noted honestly), `docs/night5b/REPORT.md`, 3 inspected synthetic screenshots, local commits

## Current Status
- All checkpoints complete and ready for Codex review.
- Final commit immediately follows this update.
