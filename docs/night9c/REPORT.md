# Night 9C Report — Dukaan Sarthi `1.0.1` Windows Release Candidate

- **Branch:** `codex/night9c-release` (local, branched from `codex/night9b-intelligence` @ `2360c3f`)
- **App commits:**
  - `7d24253` — `night9c: explain refund-date difference and handle clarification amount edits`
  - `3a97748` — `night9c: bump version to 1.0.1 and add missing pyinstaller hidden imports`
- **Status:** Complete locally (no push, merge, tag, publish, or host install).

## 1. User-Facing Gaps Closed (Checkpoint B)

1. **Refund-date difference explanation & `undated_cancellations` (EN/HI/Hinglish):**
   - Verified accounting report (`/api/hisaab`) adjusts the **original sale date** for later refunds (`total_paise - returned_paise` on `bills.business_date`), while daily forecasting (`prepare_daily_sales`, `/api/forecast/sales`, `/api/forecast/evaluate`, assistant `get_sales_forecast`) subtracts refunds on the **actual refund business date** (`r.business_date`).
   - Surfaced read-only `undated_cancellations` from `forecast_with_selection()` (both `enough_data=False` and `enough_data=True`), `/api/forecast/sales`, `/api/forecast/evaluate`, and assistant tools (`get_sales_forecast`, `get_forecast_evaluation`).
   - Added concise EN/HI/Hinglish explanations in `HisaabScreen.tsx` (`data-testid="refund-date-note"`, conditional `undated-cancellations-note`) and `PredictiveInsights.tsx` (`data-testid="forecast-refund-date-note"`, conditional `forecast-undated-note`). Never invents dates for pre-9B undated credit cancellations.
2. **Safe amount correction while customer clarification is open:**
   - Added `AssistantContextStore.update_clarification()` (keeps candidates intact, refreshes expiry, increments context version, and **invalidates any pending confirmation / review origin**).
   - Added `DraftingMixin._try_clarification_amount_correction()` invoked before `resolve_clarification()` in `command_service.py`:
     - Handles EN/HI/Hinglish amount revisions (`"No, 350"`, `"Actually 350"`, `"No, it was ₹1,250.50"`, `"नहीं, 350"`, `"nahi, 350"`, `"nahi 350 rupaye"`) while keeping all matching customer candidates (`Meena Gupta`, `Meena Sharma`, etc.) visible.
     - Distinguishes ordinal choices (`"1"`, `"2"`, `"no 2"`, `"no. 2"`, `"option 2"`, `"pehli wali"`) from amounts, and asks cleanly on ambiguous comma+small-int (`"no, 2"` → choice 2 vs ₹2).
     - On invalid/ambiguous corrections (`"No, 0"`, `"No, -350"`, `"No, 350.123"`, `"No, three fifty"`, `"No, 350 or 400"`, `"nahi, galat rakam"`), **clears `amount_hint=None`** so a subsequent customer choice can **never** silently apply the stale ₹450.
     - Preserves `"मीना"` vs `"Meena"` non-merging, cancellation (`Rehne do`), new-topic escape, and zero automatic ledger writes.
3. **Visual polish caught during screenshot review (Checkpoint C):**
   - Inspecting `night9c_reports_hi_1024.png` caught stale English insights momentarily visible right after switching UI language to Hindi. Cleared `evalData`/`demand`/`insights` in `PredictiveInsights.tsx` when `uiLang` changes; re-captured Hindi screenshot confirmed pure Devanagari across all cards (`व्यापार के उपयोगी संकेत`, `स्टॉक की स्थिति`, `उधार की स्थिति`, `बिक्री का स्मार्ट अनुमान`).
   - Added independent full-cycle reconciliation test (`test_fresh_shop_full_cycle_independent_reconciliation`): product → ₹300 `udhaar` bill with ₹100 paid → ₹120 cash collection (`udhaar_received`) → 1-bag ₹100 restocked return (`khata_reduced=₹80`, `money_back=₹20`) → day close (`expected=₹200`, `difference=₹0`, `stock=18`, `balance=₹0`).

## 2. Build & Packaging (`1.0.1`, Checkpoint D)

- Bumped version metadata to `1.0.1` in `desktop/package.json`, `desktop/package-lock.json` (root entries only), and `backend/main.py` (`appId: com.dukaansarthi.app` and `userData` paths unchanged).
- Fixed 3 missing PyInstaller hidden imports in `packaging/pyinstaller.spec`: `bi_engine.maintenance`, `bi_engine.spoken`, `routes.backups`.
- Built fresh windowless backend (`runw.exe`, `console=False`), web bundle, Electron bundle, and unsigned NSIS installer into `release/night9c/` (all prior releases preserved untouched):
  - `release/night9c/Dukaan Sarthi Setup 1.0.1.exe` — `383,588,906` bytes (`365.82 MB`), SHA-256 `E8C11C3915664FA844D52F08B9D5727385F929007EF25E557F196635485207B4` (unsigned)
  - `release/night9c/win-unpacked/Dukaan Sarthi.exe` — `250,901,504` bytes (`239.28 MB`), SHA-256 `BA148B5317C3235BF925ED5837A102C4EDF3512068154EA278E7EAF26EA25C38`
  - `release/night9c/win-unpacked/resources/backend/dukaan-backend.exe` — `20,719,595` bytes (`19.76 MB`), SHA-256 `772CA966D9E175840A7222594A47FD9B47821F62DD2FFAF39BB8237D24BF18CE`
  - Bundled `faster-whisper-base` (`model.bin` `145,217,532` bytes) + `NOTICE_WHISPER.txt` outside `app.asar`.
  - Zero unintended `.env`, `.db`, `.duckdb`, `.log`, private `.key`, or `.pfx` files (only public Mozilla CA bundle `certifi/cacert.pem`).

## 3. Verification Results (Checkpoints E & F)

| Check | Exact Result | Notes |
|---|---|---|
| Full backend `pytest` (detached worktree @ `3a97748`) | **682 passed**, 0 failed | +19 new tests in `tests/test_night9c.py` (up from Night 9B's 663) |
| Assistant evaluation (`night9b_eval.py --set final --transport route`) | **57/68**, **0 unsafe** | Matches Night 9B tuned baseline (`en: 19/20`, `hinglish: 21/21`, `hi: 17/27`, `median: 5.2 ms`, `p95: 10.9 ms`, `11` needless questions on Devanagari sound-alike rule). Night 9B untouched holdout baseline remains `14/20` (`1` unsafe before `025bb35`), `15/20` (`0` unsafe after). |
| Synthetic forecast benchmark (`benchmark_night9b.py --label 9C`) | **24 scenarios**, `9/24` beat best naive rule | Median 5th–95th residual range coverage **`76.8%`** (min `62.5%`, max `85.7%`). *Synthetic data only — not real-shop accuracy.* |
| Packaged backend restart & recovery gates (`release/night9c/.../dukaan-backend.exe`) | **24/24 passed** | Cold `1878 ms` (`126.2 MB` RSS), warm #1 `1862 ms` (`128.9 MB`), post-restore warm #2 `1862 ms` (`128.2 MB`). Includes Tea ₹100 replay, 409 conflict, negative-qty 400 + empty lookup, Coffee/Soap distinct receipts, HI/EN A4 receipt preview, dual-DB backup, full PID exit & restart lookup, corrupt backup 400, wrong PIN 403, staff restore 403, preview `set_id` check, owner restore with safety backup & `shop_scope` rotation, exact bill/stock/₹0 balance/invoice-sequence restore, Whisper bundle presence. |
| Packaged Electron launch & clean shutdown (`Dukaan Sarthi.exe`) | **Passed** | Launched from `$env:TEMP` with isolated `--user-data-dir`; spawned `dukaan-backend.exe`; `6` procs, `583.2 MB` total RSS; `0` remaining after shutdown. |
| Desktop checks (`type-check`, `lint`, `check_i18n.mjs`, `build:web`, `build:electron`) | **All passed** | `0` lint errors, `0` missing/legacy translations (`497` `pick()`, `25` 3-arg `t()`). |
| Playwright E2E Batch 1 (15 default configs incl. `night9b` & `night9c`) | **15/15 passed** | `billing`, `maal`, `wave3`, `professional_ui`, `home`, `keyboard`, `assistant_ui`, `uncertain_saves`, `shopkeeper_demo`, `night7a`, `night8_saves`, `night8_restore`, `night8_language`, `night9b`, `night9c` |
| Playwright E2E Batch 2 (9 env-specific configs) | **9/9 passed** | `conversation_90`, `assistant_foundation_90`, `predictive_90`, `night8_demo_90`, `local_provider_sub0`, `home_modes_flows`, `home_modes_layout`, `english_flows`, `english_responsive` |
| `night9c_e2e.mjs` fresh shop (`<7 days`) | **16/16 passed** | Verifies insufficient-history fallback cleanly |

## 4. Screenshots (`docs/night9c/screens/`)

- `night9c_reports_en_1366.png` — English Reports with `"How was this calculated?"` refund-date explanation & 90-day forecast.
- `night9c_reports_hi_1024.png` — Hindi Reports at `1024×768` after fixing stale-language flash in `PredictiveInsights.tsx`.
- `night9c_khata_clarify_350.png` — Open Meena customer clarification updated to `₹350 (was ₹450)` with all 3 choices preserved and empty form behind it.

## 5. Verdicts & Remaining Risks

- **Offline university demo:** **READY**
- **Clean Windows install:** **MANUAL CHECK PENDING** (no disposable Windows VM/sandbox available on this host; installer is unsigned)
- **Live shop production:** **NOT YET VERIFIED** (requires real mic/noisy-shop STT testing, physical A4/thermal printer check with Hindi glyphs, 4 GB RAM/HDD target PC test, code signing certificate, clean-install VM test, and optional live provider checks)
- **Known limitation:** Thermal `58mm`/`80mm` print endpoints are intentionally disabled when `SUBMISSION_MODE=1` (A4 HTML preview verified in EN/HI).
- **Pre-existing owner files preserved untouched:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`.
- **Stop after Night 9C.**
