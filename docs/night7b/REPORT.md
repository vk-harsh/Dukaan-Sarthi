# Night 7B Report — Windows Release Candidate & Shopkeeper Reliability

**Branch:** `codex/night7b-release` (branched from `codex/night7a-opus-audit` @ `9bba0b2`, last code `d776fdf`)
**Code commits:** `a2db2f1`, `9f7de89`, `98bb7bc`
**Prior outputs preserved:** Older `release/Dukaan Sarthi Setup 1.0.0.exe` untouched; Night 7B artifacts staged at `release/n7b/`.
**No push, merge, publish, global install, or real shop access was performed.**

---

## Verdicts (Separate by Readiness Level)

| Scope | Verdict | Rationale |
|---|---|---|
| **Offline Demo** | **Ready** | Verified end-to-end offline: 2-minute demo (`13/13`), uncertain mid-save recovery (`17/17`), `502/502` backend tests, `18/18` browser E2E suites, packaged backend + bundled Whisper `base` work from empty CWD with zero network. |
| **Clean Windows Installation** | **Pending Manual VM Check** | Unsigned NSIS installer built (`365.77 MB`), contents scanned clean, packaged backend + offline speech smoke-tested. Clean Windows VM install/relaunch/uninstall & SmartScreen check remain manual (`MANUAL_CHECKS.md`). |
| **Real-Shop Daily Use** | **Not Yet Proven (Manual Hardware Pending)** | Automation cannot verify physical microphone accuracy in shop noise, real A4/thermal printer glyph shaping, 4 GB RAM laptop memory pressure, live Ollama/Gemini, or owner UI restore workflow. |

---

## 1. Confirmed Defects Found & Fixed

| Area | Defect Reproduced / Found | Fix | Commit |
|---|---|---|---|
| Uncertain saves | Leaving `BillingPOS` mid-save dropped the `Saved (DS-...)` / error message on unmount (reproduced: `banner1Visible: false`). | Added read-only `GET /api/saves/lookup?kind=...&key=...`, preserved HTTP `status` in `useApi.ts`, added role-scoped `usePendingSaves.ts` + `PendingSavesBanner.tsx` in `App.tsx` (persists across nav & reload via `sessionStorage`, never auto-retries writes). | `a2db2f1` |
| Khata mid-save | `KhataScreen` kept its `idempotency_key` only in a local `useRef`; leaving mid-save or reloading lost the draft and minted a new UUID on retry. | Persisted `{ key, customer, amount, note, mode, credit }` in `localStorage` (`dukaan.khata.v1`), cleared only after confirmed durable save or reconciled `found: true`. | `a2db2f1` |
| Backup & restore | `backup_duckdb` lacked a mutex lock & atomic manifest write; `restore_duckdb` did not snapshot SQLite before overwriting, risking partial rollback on interruption. | Added `_BACKUP_LOCK`, `.tmp` manifest replace, and `:memory:` SQLite pre-restore rollback snapshot alongside DuckDB `pre_restore`. | `9f7de89` |
| Offline speech packaging | `voice.py` defaulted to relative `./models/whisper`, and PyInstaller omitted `faster_whisper` (lazy import inside `_load_model_locked`). | Added `_resolve_whisper_root()` (`DUKAAN_WHISPER_DIR` → `<exe_dir>/models/whisper` → `_MEIPASS` → dev tree), added `faster_whisper` to `pyinstaller.spec`, bundled MIT-licensed `Systran/faster-whisper-base` + `NOTICE_WHISPER.txt` outside `app.asar`. | `9f7de89` |

---

## 2. Build Artifacts (Unsigned Local RC, Publishing Disabled)

| Artifact | Size | SHA-256 | Signing |
|---|---|---|---|
| `release/n7b/Dukaan Sarthi Setup 1.0.0.exe` | `365.77 MB` | `C782A7D691C7A58DBD5934226F68232ECA1875C2591CC93A2DEA7E8CBC728BD0` | Unsigned (skipped) |
| `release/n7b/Dukaan Sarthi Setup 1.0.0.exe.blockmap` | `0.38 MB` | `723EB765D0BFF51C66CCF54BE809078D63D14D1E5684E17E220DE7EB6F6FF1C2` | — |
| `release/n7b/win-unpacked/resources/backend/dukaan-backend.exe` | bundled | `875A18318A6F71BB899E34C12080BD82947AC58575364BFF532417569073DE5B` | Unsigned (skipped) |
| `release/n7b/win-unpacked/resources/backend/models/whisper/models--Systran--faster-whisper-base/` | `~141 MB` | MIT attribution in `NOTICE_WHISPER.txt` (`True`) | Outside `app.asar` |

**Build commands:**
```powershell
cd desktop; npm run build:web; npm run build:electron
cd ..\backend; .\.venv\Scripts\pyinstaller.exe --noconfirm --distpath ..\packaging\dist --workpath ..\packaging\build ..\packaging\pyinstaller.spec
cd ..\desktop; $env:CSC_IDENTITY_AUTO_DISCOVERY="false"; npx electron-builder --win nsis --publish never --config ../packaging/electron-builder.yml --config.directories.output=../release/n7b
```
**Packaged content scan:** `0` unintended DBs, secrets, credentials, or unrelated weights (only expected `_tcl_data/encoding/*.enc`, `certifi/cacert.pem`, `faster_whisper/assets/silero_vad*`, and `models--Systran--faster-whisper-base/snapshots/*`).

---

## 3. Verification Matrix & Exact Counts

### Backend & Static Checks
| Check | Result |
|---|---|
| Full backend `pytest` (fresh detached worktree @ `98bb7bc`) | **502 passed, 0 failed** (`138.79s`, 13 deprecation warnings) |
| `test_night7b_backup_recovery.py` (Shop A→B + 6 failure/rollback drills) | **1 passed** (included in 502) |
| `test_night7b_hindi_sample.py` (unseen Devanagari first run, untuned) | **9/10 matched, 0 unsafe** (included in 502) |
| `tsc --noEmit` & `build:electron` | **PASS** |
| `eslint src --ext ts,tsx` | **PASS** |
| `node e2e/check_i18n.mjs` | **PASS** (`85` files, `491` `pick()`, `24` `t()`, 0 issues) |
| `npm run build:web` | **PASS** (`5.10s`) |
| `git diff --check` | **PASS** |

### Browser E2E Matrix (18/18 Final Pass via `scripts/run_playwright_e2e.py`)
Initial batch result: **15/18 passed**. The 3 failures were:
- `night7a_e2e.mjs` & `assistant_ui_e2e.mjs`: Playwright strict-mode duplicate-text matches because the new `PendingSavesBanner` displays the exact same durable outcome message alongside the inline alert / chat bubble (scoped strictly to the alert / assistant panel → both passed!).
- `keyboard_e2e.mjs`: passed `18 steps` cleanly when re-run individually (no app defect).

| Suite | Extra Env | Final Result |
|---|---|---|
| `night7a` | none | **26/26 PASS** |
| `uncertain_saves` (new) | none | **17/17 PASS** |
| `shopkeeper_demo` (new) | none | **13/13 PASS** |
| `assistant_ui` | none | **14/14 PASS** |
| `keyboard` | none | **18 steps PASS** |
| `billing`, `maal`, `wave3`, `home` | none | **PASS** |
| `professional_ui` | none | **27/27 PASS** |
| `conversation` | `E2E_SEED_DAYS=90` | **7/7 PASS** |
| `assistant_foundation` | `E2E_SEED_DAYS=90` | **9/9 PASS** |
| `predictive` | `E2E_SEED_DAYS=90` | **6/6 PASS** |
| `local_provider` | `SUBMISSION_MODE=0` | **10/10 PASS** |
| `home_modes` (`flows` / `layout`) | `NIGHT1_GROUP` | **36/36** & **22/22 PASS** |
| `english` (`flows` / `responsive`) | `NIGHT2_GROUP` | **20/20** & **13/13 PASS** |

---

## 4. Measured Performance (Packaged `dukaan-backend.exe`)
- **Machine:** `Windows-10-10.0.26300-SP0`, Intel 8 logical CPUs, Python `3.10.11`. Do **not** extrapolate to 4 GB RAM / HDD hardware.
- **Conditions:** Empty disposable `CWD` + disposable `DUKAAN_DATA_DIR`, `SUBMISSION_MODE=1`, `DUKAAN_DISABLE_OS_HOOKS=1`, single run.
- **Cold startup to `/health`:** `1,731 ms` (`124.7 MB` RSS)
- **Warm restart to `/health`:** `1,556 ms` (`127.4 MB` RSS; bill `DS-2627-00001` persisted)
- **Offline Whisper `base` first load + 1s synthetic WAV tone:** `831 ms` (`314.9 MB` RSS post-voice, `VOICE_OK=True`, `VOICE_ERR=`)

---

## 5. Simulated vs Physical vs Skipped
- **Simulated / Automated:** Lost mid-save responses, delayed saves, Shop A→B backup/restore, corrupted backups, bundled offline Whisper synthetic tone, receipt preview HTML (EN/HI/Hinglish), `1024×768` large Hindi cashier (`docs/night7b/screens/n7b_cashier_hi_large_1024.png`).
- **Physical / Pending Human Check:** Clean Windows VM install/relaunch/uninstall, physical mic in noisy shop, real A4/thermal printing, 4 GB RAM PC. See [MANUAL_CHECKS.md](MANUAL_CHECKS.md).
- **Skipped:** Live Ollama (daemon not running), live Gemini (mocked only), code signing, remote publishing.

## 6. Known Remaining Risks for Codex
1. No visual Restore button in `SettingsScreen.tsx` yet (Owner-only `POST /api/restore` API is tested and documented in [RECOVERY.md](RECOVERY.md)).
2. First-run unseen Devanagari Hindi assistant accuracy is `9/10` on this small sample (and `7/13` on Night 7A's second set); zero unsafe turns in both.
3. Installer is unsigned (`365.77 MB` due to bundled `faster-whisper-base` ~141 MB outside `app.asar`).
4. Post-voice packaged backend RSS reaches ~315 MB once Whisper `base` loads — verify on a real 4 GB RAM laptop before claiming low-memory support.
5. Pre-existing owner files left untouched & unstaged: `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`.
