# Handoff to Night 7B

Start from the tip of `codex/night7a-opus-audit`; the last code change is `d776fdf`. Nothing was pushed or merged.
Leave `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md` and `TRY_IT.md` alone: they are the owner's own edits.

## Prerequisites

`backend/.venv`, `desktop/node_modules`, Playwright Chromium. Port 11434 free unless testing Ollama.
Voice needs a Whisper model in `backend/models/whisper` (`base` is there on the development PC). **The app no longer
downloads one by itself**, so 7B must decide how the installer supplies it.

## Test commands

Full backend suite, in a separate worktree because it rewrites `results/*.json` (PowerShell, from the project root):

```powershell
git worktree add --detach "$env:TEMP\n7b" HEAD
```
```powershell
$py = "$PWD\backend\.venv\Scripts\python.exe"; $env:DUKAAN_DATA_DIR = "$env:TEMP\n7b-data"; $env:DUKAAN_DISABLE_OS_HOOKS = "1"; Push-Location "$env:TEMP\n7b\backend"; & $py -m pytest -q; Pop-Location
```

Desktop (from `desktop/`): `npx tsc --noEmit`, `npx eslint src --ext ts,tsx`, `node e2e/check_i18n.mjs`,
`npm run build:web`, `npm run build:electron`.

Browser suites (from the project root, after `build:web`): set `E2E_OUT` to a temporary folder, then
`backend/.venv/Scripts/python.exe scripts/run_playwright_e2e.py <name>_e2e.mjs`. Each run has its own server and data.

| Suite | Extra environment |
|---|---|
| night7a, assistant_ui, keyboard, billing, maal, wave3, professional_ui, home | none |
| conversation, assistant_foundation, predictive | `E2E_SEED_DAYS=90` |
| local_provider | `SUBMISSION_MODE=0` |
| home_modes | `NIGHT1_GROUP=flows`, then `layout` |
| english | `NIGHT2_GROUP=flows`, then `responsive` |

Without those settings three suites fail for lack of history or because the engine card is hidden, not because of a defect.

## Two-minute offline demo

Wi-Fi off. Add Soap ₹30, Amul Taaza 500ml ₹28, Amul Taaza 1L ₹56, and customers Ramesh Sharma and Suresh Sharma.

1. Bill → Sarthi, Approve mode. Type `2 Soap bill mein daalo`. It lands in the open bill.
2. `What did we sell today?` The answer comes and the bill stays.
3. `2 Amul Taaza bill mein daalo`. It asks which size; choose 500ml.
4. `Rehne do`, then `Sharma ji ke 500 udhaar likho`. It asks which Sharma; `doosra wala`.
5. `Nahi, 350`. The form and the review both change. Click Approve: one entry.

## Left for 7B

- Installer, clean Windows install, backup and restore drills, printer, low-memory PC.
- Physical microphone, and watching for a terminal window during voice use in the packaged app.
- Live Gemini, with a key the owner enters and synthetic data only.
- Live Ollama, only on a PC that already runs it with `qwen2.5:3b`: start with `SUBMISSION_MODE=0`; Settings → AI →
  check, then choose Ollama; ask "anything running scarce on shelves"; expect `ai_used: "ollama"` in the reply of
  `/api/intent/route`. Save a bill while it thinks. Press Stop during a second question. Turn on strict offline and
  confirm the daemon log shows no new request.
