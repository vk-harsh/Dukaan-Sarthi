# Dukaan Sarthi · Night 5A Privacy & Offline Enforcement

## Centralized Privacy Gate

`effective_ai_provider(configured_provider, local_mode, submission_mode)` in `backend/asistent/command_policy.py` is the single gate for **both** `/api/ai/config` and `/api/intent/route`:

- If `local_mode=True` **OR** `submission_mode=True` → returns `"local"`. **Zero** outbound Gemini API calls can occur, even if an API key is configured.
- Even when both privacy flags are explicitly disabled, `/api/intent/route` still blocks Gemini fallback whenever `allow_ai_fallback=False` (which covers all negated commands, quoted speech, how-to questions, stops, confirmations, clarifications, and allowlisted business/prediction queries).

Verified by automated spy tests in `backend/tests/test_assistant_api_integration.py` asserting `plan_with_gemini` call count is strictly `0` under:
1. `local_mode=True`, `submission_mode=False`, `ai_provider="gemini"`
2. `local_mode=False`, `submission_mode=True`, `ai_provider="gemini"`
3. Negated command `"Do not open billing"` with both flags off and `ai_provider="gemini"`

## Secret & PII Scrubbing

`scrub_sensitive_text()` removes:
- Explicit runtime API keys
- `AIza...` Google API key patterns
- `?key=...` / `&key=...` URL query secrets
- `Bearer ...` tokens
- `PIN: 1234` patterns
- Raw Python `Traceback (most recent call last):...` blocks

## Windows Process & Microphone Hygiene

- Verified `desktop/electron/main.ts` passes `windowsHide: true` on both packaged executable and Python backend spawns.
- Verified `backend/asistent/voice.py` does not spawn external console subprocesses and does not auto-enable microphone or wake-word listening at startup.
- Physical microphone hardware testing was **not** performed in this automated environment.
