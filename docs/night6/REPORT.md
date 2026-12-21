# Night 6 Report — Optional Local AI with Ollama & Windows Reliability

**Branch:** `codex/night6-local-assistant` (branched from `codex/night5c-assistant-ui` @ `035b26d`)
**Codex Baseline Commit:** `0843132` (`Preserve Codex financial review and exact-body approval fixes`)
**Status:** Complete & locally committed (no push, no merge, no publish).

---

## 1. What Was Built & Preserved

1. **Preserved Codex's Baseline (`0843132`):**
   - Committed all 15 modified tracked files + new `desktop/src/hooks/useFinancialReview.ts` cleanly before editing any shared files.
   - Verified `test_night5c_approval.py` (`3/3`), `assistant_ui_e2e.mjs` (`14/14`), `billing_e2e.mjs`, `keyboard_e2e.mjs`, and `wave3_e2e.mjs` on top of the exact-body manual review architecture.
   - Left the 4 pre-existing unrelated files untouched (`.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`).

2. **Optional Loopback-Only Local Ollama Planner (`backend/asistent/ollama_planner.py`):**
   - **Loopback only:** Strictly validates plain HTTP on `127.0.0.1` or `localhost` (normalized to literal `http://127.0.0.1:{port}`); rejects HTTPS, remote hosts, IPv6 non-standard forms, userinfo, query strings, and unexpected paths.
   - **Zero proxy/redirect leakage:** Every `httpx.Client` uses `trust_env=False` and `follow_redirects=False` (HTTP `3xx` returns `redirect_blocked`).
   - **Eligible local text models only:** Rejects `:cloud`/`-cloud`, embedding, rerank, vision (`-vl`, `llava`, `moondream`), and audio/TTS models. Prefers `qwen2.5:3b` when installed.
   - **Narrow read-only bounded planner (`≤ 3` steps):** Excludes `prepare_purchase_list_draft` and all write, form-fill, PIN, approval, and preference actions. Rejects the entire plan atomically if ANY step (including step 2/3) is invalid — zero tools execute.
   - **Privacy reuse:** Reuses `sanitize_for_gemini()` so customer names, phones, emails, rupee amounts, PINs/OTPs, and long numeric IDs are redacted or kept completely local.
   - **Modest-laptop guardrails:** 1.5s connect timeout, 12s total deadline, zero automatic retries, max 1 concurrent local generation per session, zero startup inference, zero auto-polling.
   - **Strict policy gates (`backend/asistent/command_policy.py`):**
     - `SUBMISSION_MODE=1` → `"local"` (0 model calls, `/api/ollama/status` returns `404`).
     - `strict_offline=True` → `"local"` (0 model calls, even `?probe=1` discovery blocked).
     - `ai_provider="local"` (default) → `"local"` (0 model calls).
     - `local_mode=True` → blocks cloud Gemini while allowing explicit opt-in loopback Ollama.
     - Never silently switches Ollama↔Gemini on failure; re-checks provider, role, and cancellation before dispatch AND before executing any tool.

3. **Settings 3-Way Owner Choice (`desktop/src/components/SetupAssistant.tsx`):**
   - Clean 3-way selector: **On this computer** (default), **Local Ollama (optional)**, **Gemini AI**, plus **Strict offline** toggle.
   - Explicit **Check local Ollama** button (zero auto-polling on mount) + installed eligible model dropdown.
   - `SUBMISSION_MODE=1` hides the Ollama button/picker and omits Ollama wording (verified by `keyboard_e2e.mjs` leak check!).
   - Full EN, HI (Devanagari), and Hinglish localization (`check_i18n.mjs`: 0 missing/legacy translations).

4. **Windows Reliability & Packaging Fixes:**
   - **Subprocess console-flash audit:** `desktop/electron/main.ts` (`windowsHide: true, stdio: 'ignore'`) and `backend/capabilities/probe.py` (`CREATE_NO_WINDOW`) were already clean; `backend/asistent/voice.py` runs in-process. Fixed missing `creationflags=CREATE_NO_WINDOW` in `backend/voice_gateway/tls_cert.py`.
   - **PyInstaller completeness:** Updated `packaging/pyinstaller.spec` with all Night 4, 5A, 5B, and 6 hidden imports (`asistent.ollama_planner`, `asistent.command_service`, `bi_engine.forecast_eval`, `routes.*`, etc.); confirmed `console=False` (`runw.exe`).
   - **Real Windows packaging crash fixed (`backend/main.py`):** When `dukaan-backend.exe` (`console=False` / `runw.exe`) is spawned by Electron with `stdio: 'ignore'`, `sys.stdout`/`sys.stderr` are `None`, causing uvicorn's default formatter to crash on `isatty()` with exit code `1`. Fixed by redirecting `None` streams to `os.devnull` and passing `log_config=None, use_colors=False` when headless.

---

## 2. Verification Summary

### Automated Checks
- **Backend `pytest` (full suite):** `393 passed, 0 failed` (`99.95s`, 12 deprecation warnings from upstream `fastapi`/`mss`).
  - Includes `backend/tests/test_night6_ollama.py` (`8/8` passing) and `test_no_outbound_network.py::test_d2_static_url_scan_zero_cdns` (passing after literal IPv4 `127.0.0.1` fix).
- **Frontend & static checks:**
  - `npm run type-check`: PASS
  - `npm run lint`: PASS
  - `npm run build:web`: PASS (`5.18s`)
  - `npm run build:electron`: PASS
  - `node e2e/check_i18n.mjs`: PASS (`482 pick() occurrences, 23 3-arg t() aliases, 0 missing/legacy`)
  - `git diff --check`: PASS

### Browser E2E Suites (15/15 PASS, isolated temp `DUKAAN_DATA_DIR` per suite)
| Suite | Result | Notes |
|---|---|---|
| `local_provider_e2e.mjs` | **10/10 PASS** | Zero auto-polling, EN/HI/Hinglish 1024×768 & 1366×768 light/dark/large, explicit check, Strict offline toggle, 3× mic start/stop/discard/close cycles |
| `assistant_ui_e2e.mjs` | **14/14 PASS** | Codex exact-body Khata edit (`₹5,000`), separate bill approval, 1024/1366/1600 layout |
| `assistant_foundation_e2e.mjs` | **9/9 PASS** | Seeded 90-day demo (`seed=42`) |
| `conversation_e2e.mjs` | **7/7 PASS** | Seeded 90-day demo (`seed=42`) |
| `keyboard_e2e.mjs` | **18/18 PASS** | Confirmed `SUBMISSION_MODE=1` leaks 0 hidden Settings UI elements |
| `billing_e2e.mjs` | **PASS** | Unbound event blocked; 2,000 random lines match server |
| `maal_e2e.mjs` | **PASS** | Owner & staff cost masking |
| `wave3_e2e.mjs` | **PASS** | Unbound `sarthi:khata-submit` blocked |
| `predictive_e2e.mjs` | **6/6 PASS** | Seeded 90-day demo (`seed=42`) |
| `professional_ui_e2e.mjs` | **27/27 PASS** | Empty shop start → seeded flows |
| `home_e2e.mjs` | **PASS** | Full Home/Hisaab/PIN/recovery flow |
| `home_modes_e2e.mjs` (`flows`) | **36/36 PASS** | Simple/Pro calculations & resilience |
| `home_modes_e2e.mjs` (`layout`) | **22/22 PASS** | Responsive matrix incl. large Hindi 1024×768 |
| `english_e2e.mjs` (`flows`) | **20/20 PASS** | Full English flows & staff restrictions |
| `english_e2e.mjs` (`responsive`) | **13/13 PASS** | 9 lang × viewport cases |

### Packaging & Headless Smoke Test
- **PyInstaller rebuild (`packaging/dist/dukaan-backend`):** PASS (`runw.exe`, `console=False`, all Night 4–6 modules included).
- **Secret/DB/weights scan:** `0` unintended DBs, secrets, or model weights (only expected `_tcl_data/encoding/*.enc` and `certifi/cacert.pem`).
- **Unpacked Electron build (`electron-builder --dir --publish never`, `CSC_IDENTITY_AUTO_DISCOVERY=false`):** PASS (`29s`, `release/win-unpacked/Dukaan Sarthi.exe`, no signing, no publishing).
- **Headless `dukaan-backend.exe` smoke test (disposable temp `DUKAAN_DATA_DIR`, zero stdio redirection matching Electron):**
  - Before fix: `EXITED EARLY code=1` (`14.1s`) — uvicorn `isatty()` crash on `None` stdout/stderr.
  - After fix: **`SMOKE_PASS healthy=True startup_ms=6707 rss_mb=124.3 provider=local eff=local route_target=nav.billing ai_used=local`**.

---

## 3. Measured Performance & Machine Details
- **Machine:** `Windows-10-10.0.26300-SP0`, `Intel64 Family 6 Model 165 Stepping 2, GenuineIntel`, 8 logical CPUs, Python `3.10.11`.
- **Backend cold import (dev venv):** `1,430.6 ms`
- **Backend cold startup total (dev venv, SQLite + DuckDB + LiveAnalytics):** `1,513.3 ms`
- **Warm built-in `POST /api/intent/route` (100 samples, EN/HI/Hinglish):** avg `2.89 ms`, p50 `2.82 ms`, p95 `3.38 ms`, max `3.87 ms` (0 model calls).
- **Packaged `dukaan-backend.exe` cold startup (disposable profile):** `6,707 ms`, Working Set RSS `124.3 MB`.
- **Live Ollama inference:** **PENDING** — probe of `http://127.0.0.1:11434/api/tags` timed out (Ollama daemon not running on this machine). All Ollama tests used mocked `httpx` responses.

---

## 4. Screenshots (Card-Only — Zero Machine/LAN IDs)
Located in `docs/night6/screens/`:
- `n6_settings_en_light_1024.png` — English, Light, `1024×768`
- `n6_settings_en_light_1366.png` — English, Light, `1366×768`
- `n6_settings_hi_dark_large_1024.png` — Hindi, Dark, Large Text, `1024×768`
- `n6_settings_hinglish_dark_1366.png` — Hinglish, Dark, `1366×768`

---

## 5. 2-Minute Offline Demo Script
1. Launch Dukaan Sarthi with **no internet and no Ollama running** (default: **On this computer**).
2. Home shows today's sales, cash, credit, and quick actions immediately with zero waiting.
3. Open **Talk to Sarthi** and try:
   - `"open billing"` → navigates instantly (~3 ms).
   - `"Sharma ji ke 500 udhaar likh do"` → opens Khata, shows focused exact-body review card (manual edit updates the revision immediately; Save requires manual click/Enter).
   - `"do not cancel the bill"` → cancelled locally, zero mutation.
   - `"which products are low in stock?"` → exact DB list with zero model calls.
4. Open **More → Settings → Assistant AI engine** to show the 3-way owner choice (**On this computer** / **Local Ollama** / **Gemini AI**), **Strict offline** toggle, and explicit **Check local Ollama** button.

---

## 6. Owner Guide: Optional Local Ollama & Recovery
- **Keep it OFF (default):** Leave **On this computer** selected — all billing, reports, forecasts, and built-in voice/text commands work completely offline with zero extra software.
- **Enable Ollama (optional):** Install Ollama yourself on the same Windows PC, pull a small local text model (recommended: `qwen2.5:3b`), start Ollama so it listens on `http://127.0.0.1:11434`, then open **Settings → Assistant AI engine → Check local Ollama**, pick a model, and click **Local Ollama (optional)**.
- **Disable / recover immediately:** Click **On this computer** (or turn on **Strict offline: ON** to block even discovery probes). If Ollama stops or hangs, Dukaan Sarthi times out within 12s and stays on built-in offline commands without crashing or switching to Gemini.

---

## 7. Remaining Risks & Manual Verification Checklist for Codex
- **Live Ollama trial pending:** Not run because no local Ollama daemon was running. Test 1 EN + 1 HI + 1 Hinglish paraphrase + 1 ambiguous query against real `qwen2.5:3b` when available.
- **Live Gemini BYOK smoke test pending:** Never called live per safety rules.
- **NSIS installer (`Dukaan Sarthi Setup 1.0.0.exe`):** Only `--dir` (`release/win-unpacked`) was rebuilt; full NSIS installer rebuild and clean Windows VM install remain manual checks.
- **Hardware/peripheral checks pending:** Physical microphone recording quality, real thermal/A4 printer output, and 4 GB RAM laptop testing were not available in this session.
- **Unrelated pre-existing working tree items:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, and `TRY_IT.md` were intentionally left unstaged and untouched.
- **Subtle `packaging/electron-builder.yml` note:** `author` field missing warning from `electron-builder` (harmless for local builds).
