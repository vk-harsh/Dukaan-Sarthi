# Manual Checks Checklist — Pending Human / Hardware Verification (Night 7B)

These checks require physical hardware, a clean Windows VM, live external services, or real shopkeeper speech and **were NOT claimed as passed by automation**.

## 1. Clean Windows VM Installer Check (Unsigned Local RC)
Installer: `release/n7b/Dukaan Sarthi Setup 1.0.0.exe` (`365.77 MB`, SHA-256 `C782A7D691C7A58DBD5934226F68232ECA1875C2591CC93A2DEA7E8CBC728BD0`, **unsigned**).
- [ ] Run installer on a clean disposable Windows 10/11 VM (no Python, no Node, no internet).
- [ ] Confirm SmartScreen warning notes unsigned build (expected until a code-signing certificate is obtained).
- [ ] Install to default per-user path (and verify custom path option works).
- [ ] Launch from Desktop shortcut with Wi-Fi OFF.
- [ ] Complete setup, create a bill, add a Khata entry, check Reports & forecast, close app, relaunch, confirm all records persist.
- [ ] Confirm no black console/terminal window flashes at startup OR while pressing the microphone button.
- [ ] Uninstall app; confirm `%APPDATA%\DukaanSarthi` shop data is **preserved** (`deleteAppDataOnUninstall: false`).

## 2. Physical Microphone & Noisy-Shop Speech
- [ ] Record real Hinglish, Hindi (Devanagari output), and English commands with a real USB/laptop mic in a quiet room AND with background shop noise.
- [ ] Confirm no terminal window flashes during repeated mic start/stop/discard.
- [ ] Check accuracy on numbers, customer surnames, product sizes, and corrections (`"Nahi, 350"`).
- [ ] Confirm permission-denied flow shows clear message and typing keeps working.

## 3. Physical Printing
- [ ] Print an A4 invoice preview in English, Hindi, and Hinglish on a real printer (check Devanagari glyph shaping, margins, ₹ symbol, totals, GST breakdown, invoice number).
- [ ] (Outside `SUBMISSION_MODE=1`) Test 58 mm and 80 mm thermal printers if targeted.

## 4. Low-Memory PC (4 GB RAM / HDD)
- [ ] Test cold launch, opening Billing, Reports, and first voice transcription on a real 4 GB RAM Windows laptop (development PC measurements do NOT predict 4 GB performance — packaged backend alone rises from ~125 MB to ~315 MB RSS once Whisper `base` is loaded).

## 5. Optional Live AI Engines
- [ ] **Live Ollama (`qwen2.5:3b`):** On a PC already running Ollama at `http://127.0.0.1:11434`, launch with `SUBMISSION_MODE=0`, go to **Settings → Assistant AI engine → Check local Ollama**, select `qwen2.5:3b`, test `"anything running scarce on shelves"` (`ai_used: "ollama"`), save a bill while it thinks, press **Stop** mid-question, turn on **Strict offline** and verify the Ollama daemon log shows zero new requests.
- [ ] **Live Gemini BYOK:** Only with owner-entered API key and synthetic shop data (never real customer records).

## 6. UI Restore Button (Future Improvement)
- [ ] `POST /api/restore` is tested and working, and `SettingsScreen.tsx` currently provides **Back up now** only (no visual restore picker). Consider adding an Owner-PIN-confirmed Restore button in a future phase before general commercial release.
