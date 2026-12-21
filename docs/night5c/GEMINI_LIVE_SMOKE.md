# Opt-In Live Gemini Smoke Test Procedure (DISABLED BY DEFAULT)

> **Status:** Not executed during Night 5A–5C. All automated tests used mocked HTTP only.
> Live Gemini calls are **disabled by default** (`local_mode=True`, `SUBMISSION_MODE=1`, `ai_provider="local"`).

## Prerequisites (Requires Explicit Separate Owner Authorization)
1. A deliberately provisioned, disposable test Gemini API key (never commit or log it).
2. A fresh temporary `DUKAAN_DATA_DIR` containing **only synthetic demo data** (never real shop records).
3. Explicit opt-out of both offline guards for the isolated test process only:
   - `SUBMISSION_MODE=0`
   - `POST /api/privacy/local-mode` with `{"enabled": false}`
   - `POST /api/ai/config` with `{"ai_provider": "gemini", "api_key": "<TEST_KEY>"}`

## Single Harmless Read-Only Check
1. Send one safe, non-financial paraphrase with `planner_mode: "bounded"`:
   `POST /api/intent/route` → `{"text": "Are any shelf items running scarce?", "planner_mode": "bounded", "lang": "en"}`
2. Verify:
   - Response has `ai_used: "gemini"`, `execution_status: "succeeded"` (or honest `"fallback_to_local": true` if rate-limited).
   - No customer names, phone numbers, ledger rows, bills, or API keys appear in outbound prompt logs or error messages.
   - `bills`, `khata_entries`, and `purchases` row counts are completely unchanged.
3. Immediately restore offline defaults:
   - `POST /api/ai/config` with `{"ai_provider": "local", "clear_key": true}`
   - `POST /api/privacy/local-mode` with `{"enabled": true}`
   - Delete the temporary `DUKAAN_DATA_DIR`.
