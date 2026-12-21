# Night 9C Release Checklist — Dukaan Sarthi `1.0.1`

- **Branch:** `codex/night9c-release` (local, branched from `codex/night9b-intelligence` @ `2360c3f`)
- **App commits:** `7d24253` (refund-date notes + clarification amount edits), `3a97748` (`1.0.1` metadata + PyInstaller hidden imports)
- **Signing status:** **Unsigned** local release candidate (`CSC_IDENTITY_AUTO_DISCOVERY=false`, `--publish never`)

## Build Artifacts (`release/night9c/`)

| Artifact | Size | SHA-256 |
|---|---:|---|
| `Dukaan Sarthi Setup 1.0.1.exe` | 383,588,906 bytes (365.82 MB) | `E8C11C3915664FA844D52F08B9D5727385F929007EF25E557F196635485207B4` |
| `win-unpacked/Dukaan Sarthi.exe` | 250,901,504 bytes (239.28 MB) | `BA148B5317C3235BF925ED5837A102C4EDF3512068154EA278E7EAF26EA25C38` |
| `win-unpacked/resources/backend/dukaan-backend.exe` | 20,719,595 bytes (19.76 MB) | `772CA966D9E175840A7222594A47FD9B47821F62DD2FFAF39BB8237D24BF18CE` |
| `win-unpacked/resources/app.asar` | 151,490,829 bytes (144.47 MB) | `0D2CFE3D396ED03C5D08E976E46529EFD7524E85BCA3D019105E39DC2EB82AB3` |

## Packaging Verification

- [x] Prior releases untouched (`Dukaan Sarthi Setup 1.0.0.exe`, `release/n7b/`, `release/night8/`, `release/win-unpacked/`, `release/wave3-screens/`).
- [x] Missing PyInstaller hidden imports added (`bi_engine.maintenance`, `bi_engine.spoken`, `routes.backups`).
- [x] Windowless backend (`runw.exe`, `console=False`).
- [x] Bundled Whisper `base` (`models--Systran--faster-whisper-base`, `model.bin` 145,217,532 bytes) + `NOTICE_WHISPER.txt` (1,460 bytes) placed outside `app.asar`.
- [x] Zero unintended `.env`, `.db`, `.sqlite`, `.duckdb`, `.log`, private `.key`, or `.pfx` files inside `resources/` (only public Mozilla CA bundle `certifi/cacert.pem`).
- [x] Packaged Electron app launches cleanly from neutral directory (`$env:TEMP`) under isolated `--user-data-dir`, spawns `dukaan-backend.exe` (`583.2 MB` total RSS across 6 processes), and shuts down with `0` lingering processes.
- [x] Packaged backend cold/warm startup verified: cold `1878 ms` (`126.2 MB` RSS), warm #1 `1862 ms` (`128.9 MB` RSS), post-restore warm #2 `1862 ms` (`128.2 MB` RSS), `/health` reports `"version": "1.0.1"`, `"local_mode": true`.
- [x] Packaged restart & recovery gate suite: **24/24 passed** (Tea ₹100 idempotent replay, 409 conflict, negative qty 400 + lookup empty, Coffee/Soap distinct receipts, Hindi & English A4 receipt preview, dual-DB backup, full PID exit + restart lookup without write, corrupt backup 400, wrong PIN 403, staff restore 403, preview `set_id` tamper check, owner restore with automatic safety backup & `shop_scope` rotation, exact post-restore bill count / stock / Ramesh ₹0 / reused invoice sequence).

## Verdicts (Separate by Readiness)

| Target | Verdict | Reason |
|---|---|---|
| **Offline university demo** | **READY** | Self-contained `win-unpacked` and NSIS `1.0.1` installer verified offline, deterministic 90-day synthetic demo, fast CPU-only forecasting, zero unsafe assistant turns on evaluation suites. |
| **Clean Windows install** | **MANUAL CHECK PENDING** | NSIS installer built (`--publish never`, unsigned), but no disposable authorized Windows VM/sandbox exists on this host to verify SmartScreen warning, install/relaunch/upgrade/uninstall end-to-end. |
| **Live production shop** | **NOT YET VERIFIED** | Requires physical mic + real-speech STT check, physical thermal/A4 printer check, 4 GB RAM low-spec PC test, code signing certificate, clean-install VM test, and live cloud/Ollama provider opt-in check if used. |

## Manual Clean-Install Checklist (for Disposable Windows VM)

1. Verify SHA-256 of `Dukaan Sarthi Setup 1.0.1.exe` matches table above.
2. Run installer as standard user (note expected unsigned SmartScreen warning).
3. Launch from Desktop shortcut; verify Setup wizard, Hindi/English/Hinglish switching, owner PIN creation, and recovery code display.
4. Create 1 product, 1 bill, 1 backup; exit completely and verify no lingering `Dukaan Sarthi.exe` / `dukaan-backend.exe` in Task Manager.
5. Relaunch; confirm product and bill persist.
6. Test uninstall (`deleteAppDataOnUninstall: false`); confirm shop data remains under `%APPDATA%` / `userData`.
7. Test upgrade install (`1.0.0` → `1.0.1` on synthetic profile only); verify existing DB opens cleanly.

## Pending Physical / Hardware Checks

- Real microphone recording and noisy-shop speech-to-text accuracy.
- Physical A4 / thermal 58mm / 80mm printer glyph rendering (especially Devanagari Hindi).
- Low-RAM (4 GB) and spinning-HDD target Windows machine startup/memory profiling.
- Code signing & Windows Defender SmartScreen reputation.
- Optional live Gemini / local Ollama end-to-end provider testing (no live cloud calls made).
