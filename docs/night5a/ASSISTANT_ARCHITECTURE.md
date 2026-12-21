# Dukaan Sarthi · Night 5A Assistant Architecture (Sarthi AI 2.0 Foundation)

This document defines the unified, deterministic assistant foundation built on top of Night 1–4. It does **not** implement the Night 5B conversational Gemini agent, Night 5C Jiwa visual shell, or Night 6 local LLM integration.

## Unified Pipeline

```mermaid
flowchart LR
  T["Typed Input"] --> P["AssistantCommandService.process()"]
  M["Microphone Transcript"] --> P
  W["Wake-Word Transcript"] --> P
  S["Shortcut"] --> P

  P --> N["1. Normalize (EN/HI/Hinglish/Fillers)"]
  N --> C["2. Stop / Cancel (Immediate)"]
  C --> CL["3. Clarification Ordinal Resolution"]
  CL --> Q["4. Quoted / How-To / Contrastive / Negation"]
  Q --> CF["5. Bound Confirmation Check"]
  CF --> K["6. Tense-Aware kal Disambiguation"]
  K --> TR["7. Allowlisted Business & ML Tool Registry"]
  TR --> DR["8. Draft Correction (Active Draft Guard)"]
  DR --> LEG["9. Legacy Intent Router Wrapper"]

  TR --> SVC["Real Services (Night 4 Forecasts, FIFO Ageing, Home, Inventory)"]
  LEG --> POL["Centralized Policy & Privacy Gate"]
  POL --> UI["UI Action Plan / Chat Reply"]
```

## Core Modules (`backend/asistent/`)

| Module | Responsibility |
| --- | --- |
| `contracts.py` | Strongly-typed `AssistantCommand`, `BoundConfirmation`, `ClarificationCandidate`, `InputSource`, `CommandClass`, `ExecutionStatus`, `RiskCategory` (1–5), `ErrorCode`, and EN/HI/Hinglish localized error helpers. |
| `context.py` | Thread-safe in-memory `AssistantContextStore` with TTL expiry for bound confirmations, clarification candidate lists (ordinal resolution), active draft revisions, and operation-ID cancellation tracking. Cleared on cancel, expiry, or role change. |
| `command_policy.py` | Single source of truth for `effective_ai_provider()`, RBAC owner-only gating, `NO_SPOKEN_CONFIRM_ACTIONS`, and `scrub_sensitive_text()`. |
| `tool_registry.py` | Strictly allowlisted business & prediction tools backed by real Night 4/5A services (`home_summary`, `hisaab`, `shop_ops.khata_ageing`, `forecast_eval.ForecastCache`, `demand_inventory.compute_product_demand`, `bi_insights.generate_bi_insights`). |
| `command_service.py` | Single deterministic routing pipeline shared across typed, microphone, wake-word, and shortcut inputs. |

## Night 4 Defects Resolved Before Integration

1. **Tomorrow forecast date (`backend/bi_engine/forecast_eval.py`)**: `tomorrow` is always `today + 1` and never substituted with `today`. Added `start_from_tomorrow` query support across `ForecastCache` and `GET /api/forecast/evaluate`.
2. **Exact FIFO credit ageing (`backend/bi_engine/shop_ops.py` & `bi_insights.py`)**: Added `khata_ageing()` using integer-paise FIFO allocation with mutually exclusive buckets (`0_7`, `8_30`, `31_60`, `61_90`, `over_90`) and strict `> 30` day parity for `overdue_30_plus`.
3. **Horizon-honest evaluation (`forecast_eval.py`)**: Records both `requested_horizon` and `evaluated_horizon` so a 7-day evaluation is never represented as a 30-day validation.
4. **Localization (`forecast_eval.py`, `bi_insights.py`)**: Localized selection reasons and low-margin evidence across `en`, `hi`, and `hinglish`.

## Frontend Integration (`desktop/src/`)

- `desktop/src/registry/actionRegistry.ts`: Reclassified `billing.clear` from `safe_read_nav` to `write_confirm` to protect unsaved bills.
- `desktop/src/hooks/useApi.ts`: Extended `routeIntent()` to pass `input_source`, `lang`, `session_id`, and `operation_id`.
- `desktop/src/components/AsistentPanel/useSarthi.ts`:
  - Added monotonic `opSeq` cancellation guard so stopped/superseded async calls cannot overwrite or resume actions.
  - Enforced `spoken_confirm_allowed === false` so voice/wake-word/conversational `"yes"` cannot confirm financial writes.
  - Unified voice `hear()` transcripts through `runSentence(res.transcript, 'microphone')` instead of bypassing via `fast_path_action`.
  - Invalidates pending plans automatically on role change.
