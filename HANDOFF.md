# Handoff: finish wave 3, then stop

Offline Windows shop app: Electron + React/TypeScript (`desktop/`), FastAPI + SQLite + DuckDB (`backend/`).
Users are Indian shopkeepers with little computer experience and weak PCs.

## Rules from the owner
- Work on local branch `v2`. **No push.** Replacing the GitHub repo needs the owner's explicit go-ahead.
- Stop when wave 3 is done. No new features.
- Read `docs/CONTRACT.md` (API), `docs/PERMISSIONS.md`, `desktop/src/api/contract.ts` and `desktop/src/ui/kit.tsx` first.
- UI: 16px text, 44px buttons, one language at a time via `pick(uiLang, hinglish, hindi)`, red only for something to act
  on today, no jargon, gradients or blur, fits 1024x768. Keep every `data-sarthi-id`, `data-agent-id`, `data-testid`.
- Money is integer paise, quantity integer milli. Sales are net: `total_paise - returned_paise`.

## State at commit f88c9ed
Waves 1 and 2 are merged: billing, returns, Maal (stock, purchases, suppliers), shop types, Home, Hisaab, forecast,
today's jobs, owner PIN with recovery code, desktop shell fixes.

Last checks: 290 backend tests and the keyboard, home (57), billing (44) and maal (46) browser tests passed at 2185d05.
f88c9ed changed only the desktop shell, packaging and npm packages; type-check, lint and `electron_e2e.mjs` passed. The
browser tests and a fresh web build were not rerun after it.

Uncommitted in the main folder, not made or reviewed by Claude: an Obsidian daily export (`desktop/electron/obsidian.ts`,
`main.ts`, `preload.ts`, `vite-env.d.ts`, `backend/main.py`). `results/secret_scan.json` was already changed before this
work began.

## Left to do, in this order
1. **Khata screen.** Replace `components/ShopOperations.tsx` with `screens/khata/`: total udhaar on top, customers sorted by
   oldest and largest due, one customer's entries with running balance, "Paisa mila" and "Udhaar likho", copyable reminder,
   daybook with day close (reuse `screens/hisaab/CloseDay.tsx`). Keep the events `sarthi:shop-tab` and
   `sarthi:khata-prefill`. Branch `worktree-agent-ae4f8db0e234451a7` (d44ad22) has partial backend routes for this,
   **unreviewed and untested**; no screen yet.
2. **Plain words** in `components/SetupAssistant.tsx` (now says BYOK, SQLGlot, Tier) and `components/SkydiveOverlay/*`.
   Remove blur; keep the confirm bar and the double-Esc stop as safe as they are.
3. **`App.tsx` start-up.** The window now opens before the server is ready, so the first failed try can show a red error.
   Show "Dukaan khul rahi hai…" for about the first 20 s and retry every 500 ms (`BACKEND_RETRY_MS` is 3000).
4. **Half-made bill is lost** on leaving billing. Save it as `screens/maal/purchaseDraft.ts` does.
5. **Bug hunt** (started, no results saved): random mixed operations checked against a simple model; midnight and closed
   days; simultaneous and repeated requests; bad input on every route (4xx, never 500); every route as staff against
   PERMISSIONS.md; opening a v1.0.0 database; damaged backups; CSV formula injection.
6. **First-time user run-through** (started, no results saved): kirana, clothes, mobile shop, staff, a careless user, and
   voice only, at 1024x768 and 1280x720, in Hinglish and Hindi.
7. **Server start.** Importing `main` took about 4 s here (measured with import timing on). Load `pywinauto`, `ollama` and
   `httpx` only when used.
8. **Installer.** `npm run build` failed because electron-builder 24 needed symbolic links. Now on 26.18.1, **not yet
   tried**. Full build: `packaging/build.ps1`. Then run `node e2e/electron_e2e.mjs <path to the unpacked .exe>`.
9. Full check below, then update the test counts and screens in README.md and PROJECT.md.

Known limits: never tried on a real 4 GB PC, with a real printer, microphone, live Gemini or real shop data. The same IMEI
on two bills is stopped only within one bill. `v1.0.0` on GitHub still has the Gemini crash.

## Commands
Set `DUKAAN_DATA_DIR` to a temporary folder for every manual run, so real data is never touched.

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -q
cd desktop; npx tsc --noEmit; npm run lint; npm run build:web; npm run build:electron
backend\.venv\Scripts\python.exe scripts\run_playwright_e2e.py keyboard_e2e.mjs   # also home, billing, maal
cd desktop; node e2e/electron_e2e.mjs
```

pytest rewrites `results/powercut_test.json` and `results/url_scan.json`: restore them with `git checkout --` afterwards.
