# Night 6 Progress — Optional Local AI with Ollama & Windows Reliability

**Branch:** `codex/night6-local-assistant` (branched from `codex/night5c-assistant-ui` @ `035b26d`)
**Codex Baseline Commit:** `0843132` — `Preserve Codex financial review and exact-body approval fixes` (16 files)

## Checkpoints
- [x] **A. Preserve Codex baseline & branch:** Committed Codex's 15 modified + 1 new (`desktop/src/hooks/useFinancialReview.ts`) fixes as `0843132`. Left `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md` untouched. Verified `test_night5c_approval.py`: `3 passed`.
- [x] **B. Assistant routing trace & routing table:** Traced typed, mic, wake-word, Settings AI config, `privacy_router`, `submission_mode`, and legacy `/api/asistent/chat`. Documented current vs proposed routing table below.
- [x] **C. Optional loopback-only Ollama adapter & 3-way owner choice:** Implemented `backend/asistent/ollama_planner.py`, extended `command_policy.py`, `main.py`, `useApi.ts`, `App.tsx`, `useSarthi.ts`, `AsistentPanel.tsx`, and `SetupAssistant.tsx` (3-way choice, explicit Check button, model picker preferring `qwen2.5:3b`, strict offline toggle, `SUBMISSION_MODE=1` clean hide).
- [x] **D. Responsiveness, Windows terminal-flash audit & benchmarks:** Confirmed `desktop/electron/main.ts` (`windowsHide: true`) & `capabilities/probe.py` (`CREATE_NO_WINDOW`); fixed missing `CREATE_NO_WINDOW` in `backend/voice_gateway/tls_cert.py`. Measured cold startup (`1.51s` Python / `6.71s` packaged exe), warm built-in route (`2.89 ms` avg, `3.38 ms` p95, `n=100`), packaged RSS (`124.3 MB`). Live Ollama probe confirmed daemon not running locally (mocked tests used; live trial marked pending).
- [x] **E. Backend & browser verification:** `393 passed, 0 failed` backend `pytest`; `type-check`, `lint`, `build:web`, `build:electron`, `check_i18n.mjs`, `git diff --check` all passed; `15/15` isolated browser E2E suites passed; 4 card-only Settings screenshots visually inspected (`docs/night6/screens/`).
- [x] **F. Packaging rebuild, headless bug fix & report:** Updated `packaging/pyinstaller.spec` with all Night 4–6 hidden imports, rebuilt `packaging/dist/dukaan-backend` + `release/win-unpacked` (`--publish never`), caught & fixed a real `runw.exe` headless crash (`sys.stdout`/`sys.stderr` is `None` → uvicorn `isatty()` crash exit 1), verified `SMOKE_PASS healthy=True startup_ms=6707 rss_mb=124.3`, scanned 0 unintended DBs/secrets/weights, and wrote `REPORT.md`.

## Routing Table (Current vs Night 6)

| Input / Setting | Baseline (`0843132`) | Night 6 Final |
|---|---|---|
| Typed, mic, wake-word transcripts | `useSarthi.ts -> runSentence() -> POST /api/intent/route` (`planner_mode: 'bounded'`). | Same unified pipeline. |
| Recognized deterministic command, negated/quoted/how-to, stop/cancel | Local `AssistantCommandService.process()` (`allow_ai_fallback=False`). | Same; zero Ollama or Gemini calls (even discovery). |
| `SUBMISSION_MODE=1` | `effective_ai_provider()` returns `"local"`; `/api/ollama/status` returns 404. | Same; Settings hides Ollama controls & omits Ollama wording. |
| `strict_offline=True` | Not present. | Blocks both Ollama (including `?probe=1` discovery) and Gemini. |
| `ai_provider='local'` (default) | Built-in offline commands only; zero model calls. | Same default. |
| `ai_provider='ollama'` (explicit opt-in) | Rejected (`400`). | Loopback-only `http://127.0.0.1:11434` (`trust_env=False`, `follow_redirects=False`, 12s deadline, 0 retries, max 1 concurrent/session). Read-only bounded planner (`≤ 3` steps, excludes `prepare_purchase_list_draft`). Re-checks provider/role/cancel before dispatch AND before executing any tool. |
| `ai_provider='gemini'` (existing opt-in) | Allowed only when `local_mode=False`, `submission_mode=False`, key set. | Preserved unchanged; never silently swaps with Ollama. |
| Legacy `POST /api/asistent/chat` | `speed_router.route_text_command()`; zero cloud calls. | Same; zero Ollama/Gemini calls. |
| Financial approval (`billing`, `payment`, `khata`) | Exact rendered body bound by `useFinancialReview.ts` + `review_draft()`; single-use manual approval token. | Preserved completely; Ollama cannot write or prepare drafts. |

## Unrelated Dirty Files Preserved (Never Staged)
- `.gitignore`
- `results/secret_scan.json`
- `NIGHT_1_FCC.md`
- `TRY_IT.md`
