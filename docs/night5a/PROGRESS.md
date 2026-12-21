# Dukaan Sarthi · Night 5A Progress Tracker (Sarthi AI 2.0 Foundation)

- **Starting branch:** `codex/night4-predictive-intelligence`
- **Starting commit:** `76209c0`
- **Working branch:** `codex/night5a-assistant-foundation` (local only; never merge, never push)
- **Preserved pre-existing files:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`
- **Scope boundary:** Foundation only (NO full Gemini conversational agent, NO Jiwa visual redesign, NO Ollama installs, NO computer vision, NO live Gemini API calls).

## Milestones
- [x] **M1** — Repository inspection, branch creation (`codex/night5a-assistant-foundation`), active-vs-legacy audit (`CURRENT_ASSISTANT_AUDIT.md`)
- [x] **M2** — Night 4 defects fixed: tomorrow forecast date, FIFO credit ageing + buckets (`>30` boundary aligned), horizon-specific evaluation, consistent forecast source, Hindi/Hinglish localization (`51 passed` in `test_forecast_date_semantics.py`, `test_credit_ageing.py`, `test_night4_ml.py`, `test_sales_forecast.py`, `test_today.py`)
- [ ] **M3** — Unified assistant command contracts, error codes, policy & execution results (`backend/asistent/contracts.py`, `context.py`)
- [ ] **M4** — Unified typed/mic/wake-word pipeline + negation detection + multilingual/date parsing (`kal` tense handling)
- [ ] **M5** — Allowlisted business tool registry (`backend/asistent/tool_registry.py`) connected to real Night 4 forecast/demand/BI services
- [ ] **M6** — Role permissions & financial confirmation enforcement (spoken/typed `"yes"` cannot bypass `spoken_confirm_allowed=False`, bound confirmation records, `billing.clear` safety)
- [ ] **M7** — Draft corrections & session-scoped ambiguity clarification (ordinals: first/second/last/pehla/doosra)
- [ ] **M8** — Action verification, operation-ID cancellation & emergency stop (stale response guard)
- [ ] **M9** — Offline privacy enforcement (`effective_provider` respecting `local_mode` + `submission_mode`) & Windows mic reliability verification
- [ ] **M10** — 200+ command eval dataset, comprehensive backend & Playwright E2E regression tests, performance benchmark, `NIGHT5B_INTEGRATION_CONTRACT.md`, docs, synthetic screenshots & Codex handoff

## Local Commits
_(Updated after each milestone commit.)_
