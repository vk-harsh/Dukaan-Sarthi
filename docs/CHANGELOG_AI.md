# AI Engineering Changelog

## Step 0 — Baseline Audit
- **Changed:** Created `docs/AUDIT.md`, `docs/CHANGELOG_AI.md`, and `docs/QUESTIONS.md`. No application code modified.
- **Verified:** `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `43 passed, 1 warning in 80.62s`.
- **Not verified:** Live Ollama LLM hybrid path (Ollama service not running during baseline check); live Windows UIA / `pynput` hardware hooks (disabled in test fixture via `DUKAAN_DISABLE_OS_HOOKS=1`).
