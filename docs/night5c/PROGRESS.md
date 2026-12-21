# Dukaan Sarthi · Night 5C Progress Tracker

- **Base branch:** `codex/night5b-gemini-planner` @ `3e9dfc8`
- **Working branch:** `codex/night5c-assistant-ui` (local only; never merge, never push)
- **Preserved pre-existing files:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`

## Checkpoints
- [x] **A** — Atomic financial approval path closed (fixed `shop_id=safe_shop` in `_wrap_legacy`, added `_authorize_assistant_commit()` on `/api/khata/commit`, `/api/daybook/entry`, `/api/bills/commit`, server-derived `shop_id`, per-window `sessionStorage` ID, explicit focused review box, correlated `sarthi:save-result`, `test_night5c_approval.py` `3/3`)
- [x] **B** — `home_modes_e2e.mjs` verified **`36/36` on 3 consecutive isolated runs** + **`22/22` layout** (no speculative `HomeScreen.tsx` change needed)
- [x] **C** — Floating compact capsule + expanded 380px panel inside single React tree, working empty-state quick actions, minimize preserves conversation+draft, close stops capture & clears pending approval, `44px` targets, reduced motion
- [x] **D** — Explicit voice capture state machine, real RMS level bar, permission race guard (`captureGenRef`), resource release on stop/discard/close/unmount
- [x] **E** — Gemini route readiness verified via mocked HTTP (`test_night5c_approval.py`), opt-in disabled smoke doc (`docs/night5c/GEMINI_LIVE_SMOKE.md`)
- [x] **F** — Full clean backend `pytest` (`385 passed, 0 failed`), `type-check`, `lint`, `build:web`, `build:electron`, `check_i18n`, `assistant_ui_e2e` `10/10`, `conversation_e2e` `7/7`, `assistant_foundation_e2e` `9/9`, `predictive_e2e` `6/6`, `keyboard_e2e` `18/18`, `home_modes` `36/36 ×3` + `22/22`, `english` `20/20` + `13/13`, `billing`, `maal`, `wave3`, `professional_ui` `27/27`, 5 inspected synthetic screenshots, `docs/night5c/REPORT.md`

## Status
- All checkpoints complete and ready for Codex review.
