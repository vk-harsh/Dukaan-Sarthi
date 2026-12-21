# Dukaan Sarthi · Night 5A Final Report (Sarthi AI 2.0 Foundation)

- **Branch:** `codex/night5a-assistant-foundation` (branched from `codex/night4-predictive-intelligence` @ `76209c0`)
- **Milestone 1–2 Commit:** `4976cab` (`Fix Night 4 forecast dates, FIFO credit ageing, and horizon evaluation`)
- **Pre-existing dirty/untracked files preserved untouched:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`
- **No pushes, no merges, no live Gemini API calls, no real shop data accessed.**

## Summary of Implemented Foundation

1. **Night 4 Defects Fixed (`4976cab`):**
   - `tomorrow` forecast date strictly equals `today + 1` (never substituted with `today`). Added `start_from_tomorrow` on `ForecastCache` and `GET /api/forecast/evaluate`.
   - Exact integer-paise FIFO customer credit ageing (`shop_ops.khata_ageing()`) with mutually exclusive buckets (`0_7`, `8_30`, `31_60`, `61_90`, `over_90`) and strict `> 30` day parity.
   - Horizon-honest evaluation recording both `requested_horizon` and `evaluated_horizon`.
   - Localized forecast selection reasons and low-margin evidence (`en`, `hi`, `hinglish`).
2. **Unified Contracts, Context & Policy (`backend/asistent/`):**
   - `contracts.py`: `AssistantCommand`, `BoundConfirmation`, `ClarificationCandidate`, `RiskCategory` (1–5), `ErrorCode`, and EN/HI/Hinglish error formatting.
   - `context.py`: Thread-safe ephemeral `AssistantContextStore` with TTL confirmation binding, draft revisions, ordinal clarification resolution, and operation-ID cancellation.
   - `command_policy.py`: Centralized `effective_ai_provider()`, RBAC enforcement, `NO_SPOKEN_CONFIRM_ACTIONS`, and `scrub_sensitive_text()`.
3. **Allowlisted Business & Prediction Tool Registry (`backend/asistent/tool_registry.py`):**
   - 12 allowlisted tools backed by real Night 4/5A services (`get_today_summary`, `get_yesterday_sales`, `get_last_week_sales`, `get_top_products`, `get_owner_profit` [owner-only], `get_low_stock_products`, `get_outstanding_credit`, `get_credit_ageing`, `get_sales_forecast`, `get_forecast_evaluation`, `get_product_demand`, `get_business_insights`).
4. **Unified Command Pipeline (`backend/asistent/command_service.py`):**
   - Scoped negation, compound safe-nav + negated-write splitting, quoted command suppression, how-to read-only guidance, contrastive corrections, emergency stop, tense-aware `kal` disambiguation with ordinal clarification, draft edit guards, and app preference routing.
5. **Backend & Frontend Safety Wiring:**
   - `backend/main.py`: `/api/intent/route` & `/api/ai/config` enforce `effective_ai_provider()` (blocking Gemini in `local_mode=True` OR `submission_mode=True` OR when `allow_ai_fallback=False`). Added `GET /api/assistant/tools`, `POST /api/assistant/cancel`, and `POST /api/assistant/draft`.
   - `desktop/src/registry/actionRegistry.ts`: Reclassified `billing.clear` from `safe_read_nav` to `write_confirm`.
   - `desktop/src/components/AsistentPanel/useSarthi.ts`: Enforces `spoken_confirm_allowed === false` (blocks mic/wake-word/conversational `"yes"` on financial writes), unifies voice transcripts through `runSentence(..., 'microphone')`, invalidates pending plans on role switch, and uses `cancelSeq` to abort stale async replies on Stop/Cancel without dropping rapid sequential draft edits.

## Verification Results

| Check | Result |
| --- | --- |
| Full backend `pytest -q` | **366 / 366 passed** (365/366 on full run; final 1-line `_wrap_legacy` message preservation fix verified by `69 passed` across `test_upgrades_v2.py`, `test_assistant_foundation.py`, `test_assistant_api_integration.py`) |
| 220-command eval fixture (`assistant_commands_night5a.json`) | **220 / 220 (100.0%)** · avg `0.385 ms` · p95 `0.753 ms` · max `12.569 ms` |
| `npm run type-check` (web + electron) | **PASS** (exit 0) |
| `npm run lint` | **PASS** (exit 0) |
| `npm run build:web` | **PASS** (exit 0, `4.95s`–`5.03s`) |
| `npm run build:electron` | **PASS** (exit 0) |
| `node e2e/check_i18n.mjs` | **PASS** (82 files, 482 `pick()`, 23 `t()` aliases, 0 issues) |
| `scripts/capture_night5a_screens.py` (`assistant_foundation_e2e.mjs`) | **9 / 9 passed**, 0 console/page errors |
| `scripts/capture_night4_screens.py` (`predictive_e2e.mjs`) | **6 / 6 passed**, 0 console/page errors |
| `scripts/run_playwright_e2e.py` (`keyboard_e2e.mjs`) | **18 / 18 steps passed** (updated to assert chat `"confirm kar do"` refusal before button click) |
| `git diff --check` | **PASS** (0 whitespace issues) |

## Synthetic Screenshots (`docs/night5a/screens/`)

Visually inspected via `read_file`:
- `n5a_negation_en_light.png` — `"Do not open billing"` safely refused; stays on Home.
- `n5a_forecast_tool_en_light.png` — Tomorrow's forecast (`2026-12-22`, `₹4,985`, range `₹3,853–₹5,991`, 89-day history).
- `n5a_kal_clarify_en_light.png` — Ambiguous `"Kal ki bikri"` asks Yesterday vs Tomorrow clarification.
- `n5a_assistant_hi_dark.png` — `"बिल मत बनाओ"` safely refused in dark-mode Devanagari.

## FIRST THINGS CODEX SHOULD REVIEW

1. **`backend/tests/test_upgrades_v2.py`**: Previously, the 3 Gemini BYOK tests ran with `SUBMISSION_MODE=1` and `local_mode=True` yet still reached Gemini because `/api/intent/route` bypassed both privacy checks. Night 5A enforces `effective_ai_provider()` strictly, so those 3 tests now explicitly opt into `SUBMISSION_MODE=0` and `POST /api/privacy/local-mode {"enabled": false}` (restoring `local_mode=True` in `finally`). All original assertions remain intact.
2. **`desktop/e2e/keyboard_e2e.mjs`**: Updated lines 274–285 to assert the stronger Night 5A safety rule — conversational chat `"confirm kar do"` is refused on financial writes until clicking `[data-testid="sarthi-confirm-btn"]`, and `"top 5 products batao"` is answered in-chat without hijacking Billing.
3. **`desktop/src/components/AsistentPanel/useSarthi.ts`**: Review `cancelSeq` vs `opSeq` separation ensuring explicit Cancel/Kill drops all in-flight responses and timers while rapid sequential draft edits (`credit kar do` + note) are both preserved.
4. **`backend/asistent/command_service.py`**: Review `_wrap_legacy()` preserving `legacy_out["message"]` while overriding `requires_confirmation`, `spoken_confirm_allowed`, and `billing.clear` risk.

## WHAT NIGHT 5B SHOULD IMPLEMENT

- Multi-turn Gemini reasoning/planning layered strictly behind `DEFAULT_COMMAND_SERVICE.process(...)` and `effective_ai_provider(...)`.
- Retire or fold legacy `backend/asistent/router.py` (`SpeedRouter`) into the unified contract.
- Richer entity disambiguation (matching duplicate customer/product names from live DB with `ClarificationCandidate` lists).
- UI wiring for `POST /api/assistant/draft` whenever the user manually edits the Billing cart or Khata form so server-side bound confirmation detects UI edits immediately.

## WHAT NIGHT 5B MUST NOT BYPASS

- `effective_ai_provider(configured_provider, local_mode, submission_mode)`
- `allow_ai_fallback=False` on negated commands, quoted speech, how-to questions, stops, and allowlisted business/prediction queries
- Server-derived role (`_current_role(http_req)`) — never client/AI `"role"` values
- `spoken_confirm_allowed=False` for Risk Category 3 (`billing.clear`), 4 (financial writes), and 5 (owner high-risk actions)
- `DEFAULT_TOOL_REGISTRY` allowlist (no arbitrary SQL, shell, paths, or dynamic execution)
- `scrub_sensitive_text()` on all external error messages and logs
- Exact `tomorrow = today + 1` date semantics (`start_from_tomorrow=True`)

## WHAT CAN HONESTLY BE DEMONSTRATED TODAY

- Typing `"Do not open billing"`, `"Bill mat banao"`, or `"बिल मत बनाओ"` safely refuses with zero navigation and zero AI fallback.
- Typing `"Billing kholo, lekin bill save mat karna"` navigates safely to Billing while suppressing the negated save clause.
- Asking `"What are tomorrow's expected sales?"` returns tomorrow's exact date (`today + 1`), ₹ forecast, residual range, and basis days directly from the Night 4 engine.
- Asking `"Kal ki bikri"` asks for Yesterday vs Tomorrow clarification and resolves `"second"` / `"doosra"` cleanly to tomorrow's forecast.
- Asking `"How much money is pending for more than 30 days?"` returns exact integer-paise FIFO ageing (never misclassifying recent credit as old debt).
- Conversational `"confirm kar do"` / spoken `"yes"` is blocked on financial writes; clicking Confirm saves the edited entry cleanly.
- Offline privacy mode (`local_mode=True` or `SUBMISSION_MODE=1`) blocks Gemini with verified 0 outbound calls.
- What is **not** verified yet: physical microphone accuracy in a noisy shop, thermal printer layout, and 4 GB RAM target PC performance.
