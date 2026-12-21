# Dukaan Sarthi · Current Assistant Audit (Pre-Night 5A)

## Active Execution Paths vs Legacy Modules
- **Active backend paths:**
  - `POST /api/intent/route` (`backend/main.py:1097`) → `bi_engine/intent_router.py:route_utterance` → optional `asistent/gemini_planner.py:plan_with_gemini`
  - `GET /api/intent/commands` (`backend/main.py:1090`) → `bi_engine/hinglish_lexicon.py` (`KIRANA_COMMAND_CATEGORIES` / `ENGLISH_COMMAND_CATEGORIES`)
  - `POST /api/asistent/voice` → `asistent/voice.py:VoiceCommandSkill` (Faster-Whisper STT, lazy-imported)
  - `POST /api/asistent/chat` → `asistent/router.py` (legacy NL2SQL/export fallback)
  - `backend/asistent/privacy_router.py:PrivacyRouterSkill` (manages `local_mode_enabled`)
  - `backend/asistent/safety.py` (safety helpers)
- **Active frontend paths:**
  - `desktop/src/components/AsistentPanel/AsistentPanel.tsx` (chat/voice panel; `voiceLang` kept separate from `uiLang`)
  - `desktop/src/components/AsistentPanel/useSarthi.ts` (typed `send`, mic `hear`, wake `hearWakeCommand`, cursor plan execution, confirm/cancel/kill)
  - `desktop/src/registry/actionRegistry.ts` (DOM action registry & RBAC helpers)
  - `desktop/src/components/SkydiveOverlay/` (virtual cursor & spotlight overlay)
- **Legacy / secondary modules (preserved untouched):**
  - `asistent/uia_driver.py`, `asistent/vision_driver.py` (desktop automation drivers disabled in `SUBMISSION_MODE` / `DUKAAN_DISABLE_OS_HOOKS=1`).

## Current Architecture

```mermaid
flowchart TD
    T[Typed Text] --> US[useSarthi.ts]
    M[Microphone Audio] --> STT[VoiceCommandSkill] --> FP{fast_path_action?}
    FP -->|yes| DIR[Direct UI Execute]
    FP -->|no| US
    W[Wake Word] --> US
    US --> API["POST /api/intent/route"]
    API --> IR["intent_router.route_utterance()"]
    IR -->|UNKNOWN + provider=gemini| GEM["gemini_planner.py<br/>(DEFECT: misses local_mode check!)"]
    IR --> PLAN[ui_plan JSON]
    PLAN --> LC["useSarthi.launchStep() / setTimeout(90)"]
    LC --> CONF["confirm() (DEFECT: spoken confirm bypasses flag!)"]
```

## Confirmed Defects Found During Audit
1. **Spoken confirmation bypass (`useSarthi.ts:283`):** `confirm_pending` calls `confirm()` unconditionally without checking `spoken_confirm_allowed === false` or input source (`microphone`/`wake_word`/conversational typed `"yes"`).
2. **Offline mode bypass (`backend/main.py:1112`):** `/api/intent/route` checks `_get_ai_provider() == "gemini"` without checking `privacy_router.is_local_mode()` or `is_submission_mode()`.
3. **Negation ignored (`intent_router.py`):** `"Do not open billing"`, `"Billing mat kholo"`, `"Bill save mat karo"`, and `"Udhaar mat likho"` can match affirmative substrings.
4. **No unified command/result contract or operation ID:** `useSarthi.ts` uses fixed `setTimeout(90)` / `setTimeout(40)` with no generation guard against stale responses after cancellation.
5. **Fast-path divergence (`useSarthi.ts:392`):** Voice `fast_path_action` bypasses the shared command processor.
6. **`billing.clear` risk misclassified (`actionRegistry.ts:171`):** Marked `safe_read_nav` instead of protecting unsaved bill items.
7. **Tomorrow forecast date bug (`forecast_eval.py:488`):** When today is open and `horizon=1`, `tomorrow` falls back to `days_out[0]` (today!).
8. **Customer credit ageing over-count (`bi_insights.py:157`):** Adds entire customer balance to 30+ day overdue when only part of the debt is ≥ 30 days old.
9. **Horizon evaluation mismatch (`forecast_eval.py:466`):** Evaluates `14`- and `30`-day forecasts using `horizon=min(horizon, 7)`.
10. **Inconsistent forecast source:** `/api/forecast/sales` (v1 `sales_forecast.py`) and `/api/forecast/evaluate` (`forecast_eval.py`) can return different tomorrow numbers on different screens.

## Target Night 5A Architecture
- Unified typed / mic / wake-word command contract (`asistent/contracts.py`) with strict validation, risk classes (Categories 1–5), stable error codes, and bound confirmation records.
- Single shared command processor enforcing: **validation → normalization → stop/cancel → negation scope → clarification → confirmation policy → draft correction → deterministic match → tool registry → RBAC → execution & verification → localized response**.
- Allowlisted Business Tool Registry (`asistent/tool_registry.py`) serving both deterministic commands now and Night 5B Gemini planning later.
- Effective-provider privacy gate (`effective_ai_provider()`) guaranteeing **zero** outbound calls in offline/submission mode.
