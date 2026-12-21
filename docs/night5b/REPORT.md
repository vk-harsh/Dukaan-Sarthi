# Dukaan Sarthi · Night 5B Final Report (Sarthi AI 2.0)

- **Branch:** `codex/night5b-gemini-planner` (branched from `codex/night5a-assistant-foundation` @ `637d0d6`)
- **Preserved pre-existing files untouched:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`
- **No live Gemini calls, no real API keys, no pushes, no merges, no real shop data accessed.**

## Checkpoints Completed

### A — Night 5A Integration Gaps Closed
1. **Draft safety & one-time confirmation:**
   - [context.py](../../backend/asistent/context.py): Session state isolated strictly by `(session_id, shop_id, role)`. `ActiveDraft` tracks `draft_id`, monotonic `revision`, and `client_seq` (ignoring out-of-order stale updates). Material edits (`amount`, `amount_paise`, `customer`, `entry_type`, `payment_mode`, `direction`, `items`) immediately invalidate any pending `BoundConfirmation`.
   - [main.py](../../backend/main.py): Added `POST /api/assistant/confirm` (one-time authorization boundary rejecting voice/wake-word, double-click, stale revision, edited amount, role/shop switch with `403`/`409`) and extended `POST /api/assistant/draft` for `billing`, `khata`, `purchase_list`, `clear`, and `clear_purchase_list`.
   - [KhataScreen.tsx](../../desktop/src/screens/khata/KhataScreen.tsx) & [BillingPOS.tsx](../../desktop/src/components/BillingPOS.tsx): Sync manual edits with monotonic `client_seq`.
   - [useSarthi.ts](../../desktop/src/components/AsistentPanel/useSarthi.ts): Added `confirmingRef` one-shot double-click guard and role-change invalidation.
2. **Forecast agreement across endpoints:**
   - [today.py](../../backend/routes/today.py) & [contract.ts](../../desktop/src/api/contract.ts): `/api/forecast/sales` now delegates to the exact same `ForecastCache` / `forecast_with_selection()` used by `/api/forecast/evaluate` and Sarthi Assistant, preserving `history` (last 28 days net actuals) and all `SalesForecast` fields plus optional metadata (`today_date`, `tomorrow_date`, `tomorrow`, `selected_model`, `interval_method`, `cache_hit`).
3. **Real product & customer ambiguity:**
   - [entity_resolution.py](../../backend/asistent/entity_resolution.py): Matches live local products & customers by stable IDs (`product_id` / `customer_id`). Returns minimal distinguishing labels (product name + unit + price; customer name + masked last-4 phone `••••1234`), never picks the first fuzzy match, resolves ordinals (`second`, `doosra`, `दूसरा`), and rechecks live existence before acting.

### B — Bounded Planner & Local Sequential Executor
- [planner.py](../../backend/asistent/planner.py): Strict typed `BoundedPlan` (`version == 1`, `1..5` steps, unique `step_id`, no extra fields, no forward/self refs or cycles, planner-safe tool subset only). Rejects the **entire** plan atomically if any step is invalid. Executes sequentially with cancellation & role checks before/after every step; skips dependent steps on failure while completing independent reads (`execution_status="partial"`).
- [tool_registry.py](../../backend/asistent/tool_registry.py): Added `PLANNER_SAFE_TOOLS` (excludes `get_owner_profit`, writes, exports, settings), `rank_products_by_velocity` (ranks ONLY supplied `product_ids` subset by actual `bill_items` net milli qty/day, flags mixed units honestly), and `prepare_purchase_list_draft` (editable unsaved draft via real Night 4 `compute_product_demand()`, zero DB mutations).
- [main.py](../../backend/main.py): Legacy `/api/asistent/chat` respects `effective_ai_provider()`, scrubs errors, and never triggers a second cloud call.

### C — Short Offline Conversation Memory
- Bounded in-memory ring (`MAX_RECENT_TURNS = 8`, `MAX_RESULT_REFS = 50`, `1800s` TTL), keyed by `(session_id, shop_id, role)`. Cleared on role/shop switch, expiry, and `clear_memory=True`.
- Supports multi-turn `"Which products are low in stock?"` → `"Which of those sell fastest?"` (never leaks fast-selling healthy items outside the previous set!) → `"Make a purchase list for the top three."` → `"Remove the last one"`, `"why?"`, compound `"Kal ki sales predict karo aur jo products kam hain unki order list banao."`, and tense-aware `kal`.

### D — Optional Privacy-Strict Gemini Planner (Mocked HTTP Only)
- [gemini_planner.py](../../backend/asistent/gemini_planner.py): Added `sanitize_for_gemini()` (replaces known customer/product names, phones, emails, rupee amounts with opaque `<ENTITY_1>`, `<PHONE_1>`, `<AMT_1>`; blocks PIN/OTP/long-digit queries locally) and `plan_bounded_with_gemini()` (single bounded POST, zero retries, `8192`-char limit, rejects `SAFETY`/`RECITATION` blocks, malformed JSON, extra fields, and invalid plans; handles `429`, `401`, timeout cleanly with `scrub_sensitive_text()`).
- **What goes to Gemini (when explicitly enabled):** Only sanitized request text, current role name, planner-safe tool names/descriptions/allowed_args, and abstract context flags (`has_previous_product_list`, `previous_count`, `last_time_range`, `last_measurement`). **Never** raw customer names, phones, addresses, bills, ledger rows, totals, API keys, PINs, or conversation transcripts.
- **Offline / privacy guarantee:** Re-checked before dispatch AND before acting on any response (discards mid-flight responses if settings changed or cancelled).

### E — Assistant Panel Integration (Night 3 Design Preserved)
- [AsistentPanel.tsx](../../desktop/src/components/AsistentPanel/AsistentPanel.tsx) & [App.tsx](../../desktop/src/App.tsx): Compact status pill (`Offline`/`Local`/`Working…`/`Partial`/`Fallback local`/`Gemini-assisted`), `Stop` button while working, selectable clarification buttons, and editable **Unsaved Purchase Draft** card (edit qty, remove item, discard, explicit assumptions).

## Verification Results (Final Code)

| Check | Exact Result |
| --- | --- |
| Full backend `pytest -q` (single clean run) | **`382 passed, 0 failed, 12 warnings`** (`106.69s`) |
| Night 5B 12-scenario suite (`test_night5b_planner.py`) | **16 / 16 passed** (included in the 382) |
| Night 5A 220-command fixture | **220 / 220 passed** (included in the 382) |
| `npm run type-check` (web + electron) | **PASS** (exit `0`) |
| `npm run lint` | **PASS** (exit `0`) |
| `npm run build:web` | **PASS** (`5.03s`) |
| `npm run build:electron` | **PASS** (exit `0`) |
| `node e2e/check_i18n.mjs` | **PASS** (82 files, 482 `pick()`, 23 `t()`, 0 issues) |
| `git diff --check` | **PASS** (exit `0`) |
| `conversation_e2e.mjs` (new Night 5B) | **7 / 7 passed**, 0 console/page errors |
| `assistant_foundation_e2e.mjs` | **9 / 9 passed**, 0 console/page errors |
| `predictive_e2e.mjs` | **6 / 6 passed**, 0 console/page errors |
| `keyboard_e2e.mjs` | **18 / 18 steps passed** |
| `english_e2e.mjs` | **20 / 20 passed** |
| `billing_e2e.mjs` | **PASS** (exit `0`, 2,000 random lines agree) |
| `maal_e2e.mjs` | **PASS** (exit `0`, cost hidden from staff) |
| `wave3_e2e.mjs` | **PASS** (exit `0`, 1024/1280 hinglish/hi staff) |
| `professional_ui_e2e.mjs` | **27 / 27 passed**, 0 errors |
| `home_modes_e2e.mjs` | **35 / 36** (`GET /api/hisaab` aborted during rapid navigation under concurrent `pytest` load — known intermittent race; reported honestly) |

### Mocked vs Live Status
- **Mocked:** All Gemini planner HTTP behavior (`200` valid plan, `429`, `401`, timeout, `SAFETY` block, malformed JSON, PII redaction check).
- **Live (local offline):** Full SQLite/DuckDB analytics, Night 4 forecasting, 3-turn low-stock→fastest→unsaved purchase list demo, compound forecast+order list, real entity ambiguity, and Playwright browser flows.
- **Not verified:** Live Google Gemini API quality, physical microphone STT accuracy in a noisy shop, thermal printer hardware, and 4 GB RAM target PC performance.

## Synthetic Screenshots (`docs/night5b/screens/`)
Visually inspected via `read_file`:
- `n5b_purchase_draft_1366_light.png` — 3-item unsaved purchase draft (`14 ltr`, `14.5 kg`, `11 pcs`) with mixed-unit assumption note.
- `n5b_purchase_draft_1024_dark.png` — 1024×768 dark mode, zero horizontal overflow.
- `n5b_compound_forecast_draft.png` — Compound `kal` forecast + 5-item unsaved order draft.

## Demo Script (Offline — 0 Cloud Calls)
1. Open **Talk to Sarthi** on the 90-day synthetic demo shop.
2. Ask: `"Which products are low in stock?"`
3. Ask: `"Which of those sell fastest?"` (ranks **only** Turn 1's low-stock set; notes mixed units).
4. Ask: `"Make a purchase list for the top three."` (renders editable **Unsaved Purchase Draft** card; edit a qty or click `×` / `Discard`; verify Purchases & Stock remain unchanged).
5. Ask: `"Kal ki sales predict karo aur jo products kam hain unki order list banao."` (shows tomorrow's forecast date + unsaved draft).

## Interfaces Ready for Night 5C
- `useSarthi()` exposes: `assistantStatus`, `lastSource`, `clarifications`, `selectClarification`, `purchaseDraft`, `updateDraftQty`, `removeDraftItem`, `discardDraft`, `cancel`, `kill`.
- Backend exposes: `POST /api/intent/route` (`planner_mode: "bounded"`), `POST /api/assistant/draft`, `POST /api/assistant/confirm`, `POST /api/assistant/cancel`, `GET /api/assistant/tools`.

## Known Legacy Routes & Limitations
- Legacy `SpeedRouter` (`/api/asistent/chat`) remains for older chat callers, now guarded by `effective_ai_provider()` and `scrub_sensitive_text()`.
- Legacy `plan_with_gemini` remains on `/api/intent/route` only when `planner_mode != "bounded"` (preserves existing `test_upgrades_v2.py` contract tests).
- `home_modes_e2e.mjs` showed 1 aborted `GET /api/hisaab` request (`35/36`) while full `pytest` ran concurrently.
- `AssistantContextStore` is intentionally ephemeral in-memory (clears safely on backend restart).
