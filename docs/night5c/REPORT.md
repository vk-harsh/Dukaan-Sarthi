# Dukaan Sarthi · Night 5C Final Report (Floating Assistant, Voice UX & Atomic Approvals)

- **Branch:** `codex/night5c-assistant-ui` (branched from `codex/night5b-gemini-planner` @ `3e9dfc8`)
- **Preserved pre-existing files untouched:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`
- **No pushes, no merges, no live Gemini calls, no Obsidian edits, no real hardware capture, no real shop data accessed.**

## Checkpoints Completed

### A — Atomic Financial Approval Path Closed End-to-End
- **Server-derived `shop_id` & per-window `session_id`:**
  - [main.py](../../backend/main.py): Added `_assistant_shop_id()` derived strictly from `RUNTIME_DIR.name` (ignores any client-supplied `shop_id`).
  - [useApi.ts](../../desktop/src/hooks/useApi.ts): Added `getWindowSessionId()` persisted in `sessionStorage` so two open windows/tabs never share approvals or memory.
- **Bug caught & fixed during real-command integration testing:**
  - [command_service.py](../../backend/asistent/command_service.py): `_wrap_legacy()` previously omitted `shop_id=safe_shop` when calling `bind_confirmation(...)`, binding tokens under `"default"` instead of the active shop ID. Fixed so real command paths bind to the authoritative shop ID.
- **Atomic single-use commit gate:**
  - [main.py](../../backend/main.py) & [context.py](../../backend/asistent/context.py): Added `_authorize_assistant_commit()` called directly before SQLite writes on `/api/khata/commit`, `/api/daybook/entry`, and `/api/bills/commit` (only when `assistant_approval` is present — ordinary manual saves remain untouched). Rechecks server role, shop, session, operation ID, draft revision, exact `amount_paise`, and `customer_key`; rejects `microphone`/`wake_word`, edits (₹500 → ₹5,000), replay/double-click, cross-session, and role switch before touching SQLite, returning deterministic idempotency key `asst:<operation_id>`.
- **Explicit focused review & correlated save result:**
  - [VirtualCursor.tsx](../../desktop/src/components/SkydiveOverlay/VirtualCursor.tsx): Displays customer, ₹ amount, entry direction, and payment mode inside `[data-testid="sarthi-review-box"]`; focuses **`Approve & Save`**; unfocused `Enter` (chat/scanner) never confirms financial writes while still allowing normal keyboard `Enter` on unrelated buttons like `Talk to Sarthi`.
  - [KhataScreen.tsx](../../desktop/src/screens/khata/KhataScreen.tsx), [BillingPOS.tsx](../../desktop/src/components/BillingPOS.tsx), [useSarthi.ts](../../desktop/src/components/AsistentPanel/useSarthi.ts): Emit and await correlated `sarthi:save-result` (`ok`, `reference`, `error`). Assistant reports **`Saved (<ref>)`** only after durable DB success, keeps drafts intact on failure, and reports uncertain outcome on timeout.

### B — Recurring Home Regression (`home_modes_e2e.mjs`)
- Re-tested cleanly in isolation with **zero speculative `HomeScreen.tsx` changes**:
  - `home_modes_flows` Run 1: **`36/36 PASS`**
  - `home_modes_flows` Run 2: **`36/36 PASS`**
  - `home_modes_flows` Run 3: **`36/36 PASS`**
  - `home_modes_layout`: **`22/22 PASS`**
- Result confirms the prior Night 5B `35/36` aborted `GET /api/hisaab` occurred under concurrent `pytest` CPU load rather than a reproducible `HomeScreen.tsx` bug.

### C & D — Floating Compact/Expanded Assistant & Voice State Machine
- [AsistentPanel.tsx](../../desktop/src/components/AsistentPanel/AsistentPanel.tsx) & [App.tsx](../../desktop/src/App.tsx):
  - **Single React tree, single `useSarthi` hook, zero duplicate microphones.**
  - **Compact floating capsule** (`[data-testid="assistant-compact-capsule"]`): anchored bottom-right on Billing without covering Total, barcode search, or Save bill (`F9`); shows mic icon, status in words, latest reply line, **Expand**, and **Stop** while active. Quiet when idle (no pulsing).
  - **Expanded panel** (`w-[380px] max-w-[calc(100vw-24px)]`): `Sarthi` header, processing source badge, **Minimize** (preserves conversation + draft), **Close** (stops active capture & cancels pending approval), 3 working empty-state quick actions (`Today's sales`, `Low stock`, `Tomorrow's forecast`), `44px` interactive targets, `motion-reduce:transition-none`.
  - **Explicit voice state machine:** `idle | requesting_permission | listening | transcribing | error`, real RMS audio level meter bar (`[data-testid="mic-level-bar"]`), separate **Discard/Stop** button, `captureGenRef` permission race guard, full `MediaStream`/`AudioContext`/`ScriptProcessor` cleanup on stop/error/close/unmount.

### E — Gemini Readiness
- Verified live `/api/intent/route` (`planner_mode="bounded"`) with mocked HTTP in [test_night5c_approval.py](../../backend/tests/test_night5c_approval.py): exact 1 outbound mock call, zero financial writes, mid-flight `local_mode` toggle discards response, `429` scrubs key and falls back cleanly, immediate offline follow-up works.
- Documented disabled-by-default opt-in procedure in [GEMINI_LIVE_SMOKE.md](./GEMINI_LIVE_SMOKE.md).

## Verification Results (Final Code)

| Check | Exact Result |
| --- | --- |
| Full backend `pytest -q` (single clean run) | **`385 passed, 0 failed, 12 warnings`** (`107.91s`) |
| `test_night5c_approval.py` (atomic commits + Gemini route) | **3 / 3 passed** (included in the 385) |
| `npm run type-check` (web + electron) | **PASS** (exit `0`) |
| `npm run lint` | **PASS** (exit `0`) |
| `npm run build:web` | **PASS** (`5.22s`) |
| `npm run build:electron` | **PASS** (exit `0`) |
| `node e2e/check_i18n.mjs` | **PASS** (82 files, 482 `pick()`, 23 `t()`, 0 issues) |
| `assistant_ui_e2e.mjs` (new Night 5C) | **10 / 10 passed**, 0 console/page errors |
| `conversation_e2e.mjs` (Night 5B) | **7 / 7 passed**, 0 console/page errors |
| `assistant_foundation_e2e.mjs` (Night 5A) | **9 / 9 passed**, 0 console/page errors (after deterministic reply wait) |
| `predictive_e2e.mjs` (Night 4) | **6 / 6 passed**, 0 console/page errors |
| `keyboard_e2e.mjs` | **18 / 18 steps passed** (updated to assert correlated `Save ho gaya` / `Saved (`) |
| `home_modes_e2e.mjs` (`flows` × 3 isolated) | **36/36**, **36/36**, **36/36** (all `RC=0`) |
| `home_modes_e2e.mjs` (`layout`) | **22 / 22 passed** (`RC=0`) |
| `english_e2e.mjs` (`flows` + `responsive`) | **20/20** + **13/13** (both `RC=0`) |
| `billing_e2e.mjs` | **PASS** (`RC=0`, 2,000 random lines agree) |
| `maal_e2e.mjs` | **PASS** (`RC=0`) |
| `wave3_e2e.mjs` | **PASS** (`RC=0`) |
| `professional_ui_e2e.mjs` | **27 / 27 passed** (`RC=0`) |

## Synthetic Screenshots (`docs/night5c/screens/`)
All 5 visually inspected via `read_file`:
- `n5c_compact_on_billing_1366.png` — Compact capsule tucked cleanly below `Save bill (F9)` without blocking total/search/save.
- `n5c_editable_order_list.png` — Expanded 380px panel with editable 3-item unsaved purchase draft.
- `n5c_simulated_listening.png` — Listening state, header `Stop`, live RMS level bar + `Discard`.
- `n5c_manual_review.png` — Amber highlight + explicit `Customer: Sharma / Amount: ₹500 / Entry: Credit given` review box with `Approve & Save`.
- `n5c_dark_hindi_clarification.png` — 1024×768 dark mode Hindi selectable clarification buttons, zero overflow.

## Remaining Limitations & Unverified Hardware
- Live Google Gemini API call quality (opt-in procedure documented in [GEMINI_LIVE_SMOKE.md](./GEMINI_LIVE_SMOKE.md); all tests mocked).
- Physical microphone capture in a noisy shop, thermal printer hardware, Windows installer packaging, and 4 GB RAM target PC performance remain unverified.
- Legacy `SpeedRouter` (`/api/asistent/chat`) and `plan_with_gemini` (when `planner_mode != "bounded"`) remain preserved behind `effective_ai_provider()` and `scrub_sensitive_text()`.
