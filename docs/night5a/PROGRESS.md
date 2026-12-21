# Dukaan Sarthi · Night 5A Progress Tracker (Sarthi AI 2.0 Foundation)

- **Starting branch:** `codex/night4-predictive-intelligence`
- **Starting commit:** `76209c0`
- **Working branch:** `codex/night5a-assistant-foundation` (local only; never merge, never push)
- **Preserved pre-existing files:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`
- **Scope boundary:** Foundation only (NO full Gemini conversational agent, NO Jiwa visual redesign, NO Ollama installs, NO computer vision, NO live Gemini API calls).

## Milestones
- [x] **M1** — Repository inspection, branch creation (`codex/night5a-assistant-foundation`), active-vs-legacy audit (`CURRENT_ASSISTANT_AUDIT.md`)
- [x] **M2** — Night 4 defects fixed: tomorrow forecast date, FIFO credit ageing + buckets (`>30` boundary aligned), horizon-specific evaluation, consistent forecast source, Hindi/Hinglish localization (`51 passed` in `test_forecast_date_semantics.py`, `test_credit_ageing.py`, `test_night4_ml.py`, `test_sales_forecast.py`, `test_today.py`)
- [x] **M3** — Unified assistant command contracts, error codes, policy & execution results (`backend/asistent/contracts.py`, `context.py`)
- [x] **M4** — Unified typed/mic/wake-word pipeline + negation detection + multilingual/date parsing (`kal` tense handling)
- [x] **M5** — Allowlisted business tool registry (`backend/asistent/tool_registry.py`) connected to real Night 4 forecast/demand/BI services
- [x] **M6** — Role permissions & financial confirmation enforcement (spoken/typed `"yes"` cannot bypass `spoken_confirm_allowed=False`, bound confirmation records, `billing.clear` safety)
- [x] **M7** — Draft corrections & session-scoped ambiguity clarification (ordinals: first/second/last/pehla/doosra)
- [x] **M8** — Action verification, operation-ID/`cancelSeq` cancellation & emergency stop (stale response guard without dropping rapid sequential draft patches)
- [x] **M9** — Offline privacy enforcement (`effective_ai_provider` respecting `local_mode` + `submission_mode`) & Windows hidden-process check
- [x] **M10** — 220-command eval dataset (`220/220`), comprehensive backend (`366` tests) & Playwright E2E regression (`assistant_foundation_e2e` `9/9`, `predictive_e2e` `6/6`, `keyboard_e2e` `18/18`), latency benchmark (`0.385 ms` avg), `NIGHT5B_INTEGRATION_CONTRACT.md`, docs, 4 synthetic screenshots & Codex handoff

## Local Commits
- `4976cab` — Fix Night 4 forecast dates, FIFO credit ageing, and horizon evaluation (M1 + M2)
- _(Final Night 5A M3–M10 commit immediately following this update.)_
