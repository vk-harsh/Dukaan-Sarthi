# Dukaan Sarthi · Night 5A Confirmation & Permission Policy

Enforced centrally in `backend/asistent/command_policy.py`, `backend/asistent/context.py`, `backend/main.py`, `desktop/src/registry/actionRegistry.ts`, and `desktop/src/components/AsistentPanel/useSarthi.ts`.

## Risk Categories

| Category | Examples | Confirmation Required | Spoken/Wake-Word `"yes"` Allowed? |
| :---: | --- | :---: | :---: |
| 1 — Safe Read / Nav | Open Billing, Home, Reports, Forecast, Low Stock, Help | No | N/A |
| 2 — Draft / UI Pref | Language switch, theme, text size, Home mode, draft edits | No | N/A |
| 3 — Export / Clear | Export PDF/Excel, **`billing.clear`** | Yes for `billing.clear` | **No** |
| 4 — Financial Write | Save bill, Khata debit/credit, Daybook entry, new customer | **Yes** (`click_or_enter`) | **No (`SPOKEN_CONFIRM_FORBIDDEN`)** |
| 5 — High-Risk / Owner | Cancel bill, `get_owner_profit`, `nav.settings`, backup restore | **Yes + Owner role** | **No (`SPOKEN_CONFIRM_FORBIDDEN`)** |

## Bound Confirmation Tokens

Every financial write binds a short-lived `BoundConfirmation` (default TTL 60s) tied to:
- `operation_id`
- `action_type` and `target_id`
- Authenticated `role`
- `session_id`
- SHA-256 `args_digest`
- `draft_revision`
- Optional `amount_paise` and `customer_key`
- `spoken_confirm_allowed = False`

A confirmation is **immediately invalidated** (`STALE_DRAFT` / `PERMISSION_REQUIRED` / `ACTION_CANCELLED`) when:
- Its TTL expires.
- The active draft revision changes.
- The user switches between Owner and Staff roles.
- Stop / Cancel is triggered.
- Confirmation arrives from `microphone`, `wake_word`, or bare conversational `"yes"`.

## Role Derivation

`/api/intent/route`, `/api/assistant/tools`, `/api/assistant/draft`, and `/api/assistant/cancel` derive role strictly from the authenticated server session (`_current_role(http_req)`). Any `"role"` field supplied in client JSON payloads is ignored.
