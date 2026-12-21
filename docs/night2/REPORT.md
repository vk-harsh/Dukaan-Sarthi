# Dukaan Sarthi · Night 2 Report (Complete English Implementation)

Visual review pending. Screenshots were generated via Playwright using synthetic data and checked with DOM assertions (`scrollWidth <= innerWidth`, button height `>= 44px`, no `NaN`/`Infinity`/`undefined`, zero Devanagari leaks in English mode). No images were opened or visually reviewed during this automated run.

## Branch & Commits

- Starting commit: `59a2d81` (`codex/night1-home`)
- Working branch: `codex/night2-english` (local only; not merged, not pushed)
- Commits (5-commit strategy):
  1. `11235cd` — `Extend localization infrastructure to support canonical 'en' language`
  2. `0a32aca` — `Translate all frontend screens, dialogs, and assistant UI to English`
  3. `1fd6e2b` — `Add English language support to backend jobs, forecast, and voice commands`
  4. `71260d6` — `Wire canonical 3-language setup selector, lang.en action, and responsive More menu`
  5. Final handoff commit — adds `backend/tests/test_english_i18n.py`, `desktop/e2e/english_e2e.mjs`, `desktop/e2e/check_i18n.mjs`, `docs/night2/*.md`, and `docs/night2/screens/*.png`
- Preserved pre-existing uncommitted/untracked files (untouched, not staged): `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`.
- Restored `results/powercut_test.json` and `results/url_scan.json` after `pytest` per `HANDOFF.md` (if modified).

## Architecture Decisions

1. **Canonical identifier `'en'` with safe migration**: `UI_LANGUAGES = ['hinglish', 'hi', 'en'] as const` in `desktop/src/i18n/strings.ts`. `parseSavedUiLang()` / `normalizeUiLang()` preserve existing `'hinglish'` and `'hi'`, migrate legacy `'english'` → `'en'` and `'hindi'` → `'hi'`, and safely fall back to `'hinglish'` for invalid/missing values.
2. **Compile-time enforcement of English translations**: `pick(lang, hinglish, hi, en)` requires the 4th `en: string` argument. TypeScript (`tsc --noEmit`) rejects any call site missing English. Paired with `node desktop/e2e/check_i18n.mjs` (scans all 80 source files for empty English literals, legacy 2-arg `t()` aliases, and hardcoded `'english'` strings).
3. **Frontend pack labels without schema breaks**: `desktop/src/i18n/packLabels.ts` maps server pack IDs and field keys to English display names (`Any kind of shop`, `Grocery / General store`, `Clothing shop`, `Mobile / Electronics`, `Warranty (months)`, etc.) so API schemas stay backwards-compatible.
4. **Live propagation to overlays & preservation of drafts**: `App.tsx` uses `parseSavedUiLang` in both `Shop` and `OverlayWindow`, plus a `storage` listener in `OverlayWindow` so language changes propagate immediately. Language toggles never remount Billing — verified unfinished bill draft survives `en → hi → hinglish → en`.
5. **Voice language kept distinct from UI language**: `AsistentPanel.tsx` keeps `voiceLang` (`'auto' | 'hi' | 'en'`) separate from `uiLang`. Backend `hinglish_lexicon.py` routes `"english karo"` → `lang.en` separately from `"hinglish karo"` → `lang.hinglish`, and `gemini_planner.py` allows `"lang.en"`.
6. **Indian formatting preserved**: `localeFor(lang)` returns `'hi-IN'` for `'hi'` and `'en-IN'` for both `'en'` and `'hinglish'`, keeping `₹` symbols, Indian digit grouping, and local dates without UTC shifts.

## Documentation

- [TRANSLATION_COVERAGE.md](TRANSLATION_COVERAGE.md) — module-by-module coverage table and intentionally untranslated data.
- [REMAINING_ISSUES.md](REMAINING_ISSUES.md) — remaining gaps (server print HTML, legacy narrative replies, spoken command cheat sheet, packaged `.exe` smoke test, human/visual QA).

## Final Verification Results (Isolated Temp `DUKAAN_DATA_DIR`)

| Check / Suite | Exit | Passed | Failed | Notes |
|---|---:|---:|---:|---|
| `npm --prefix desktop run type-check` | 0 | — | 0 | Strict 4-arg `pick()` enforced across web & Electron TS. |
| `npm --prefix desktop run lint` | 0 | — | 0 | Clean ESLint. |
| `npm --prefix desktop run build:web` | 0 | — | 0 | Built cleanly (`HisaabScreen` 524.97 kB pre-existing Vite chunk warning). |
| `npm --prefix desktop run build:electron` | 0 | — | 0 | Electron TS compiled cleanly. |
| `node desktop/e2e/check_i18n.mjs` | 0 | — | 0 | 80 files scanned, 367 `pick()`, 22 3-arg `t()`, 0 issues. |
| `backend` `pytest -q` (full suite) | 0 | 303 | 0 | 12 pre-existing deprecation warnings; includes 5 new tests in `test_english_i18n.py`. |
| `english_e2e.mjs` (`NIGHT2_GROUP=flows`) | 0 | 20 | 0 | Covers setup picker, 3-lang switch, reload persistence, Simple/Pro Home, unfinished bill draft, Billing, Inventory, Credit, Reports/forecast, staff restrictions, invalid/legacy storage, backend `/api/home/jobs?lang=en`. |
| `english_e2e.mjs` (`NIGHT2_GROUP=responsive`) | 0 | 13 | 0 | All 9 `lang × viewport` cases (`1024×768`, `1280×720`, `1366×768`), English Pro large text `1024×768`, 3-button More menu fit check. |
| `home_e2e.mjs` | 0 | 57 | 0 | Existing baseline unchanged. |
| `home_modes_e2e.mjs` (`NIGHT1_GROUP=flows`) | 0 | 36 | 0 | Night 1 flows & fixtures unchanged. |
| `home_modes_e2e.mjs` (`NIGHT1_GROUP=layout`) | 0 | 22 | 0 | Night 1 16-case matrix + large text Hindi unchanged. |
| `keyboard_e2e.mjs` | 0 | 18 steps | 0 | Passed cleanly on immediate retest (1 transient timeout waiting for `section.dashboard_kpis` occurred during the first sequential run; no code change needed). |
| `billing_e2e.mjs` | 0 | 45 | 0 | Existing baseline unchanged. |
| `maal_e2e.mjs` | 0 | 46 | 0 | Existing baseline unchanged. |
| `wave3_e2e.mjs` | 0 | 8 | 0 | Existing baseline unchanged. |

## Screenshots (`docs/night2/screens/` — Synthetic Data Only, Visual Review Pending)

1. `docs/night2/screens/en_home_simple_light_1280.png` (79,251 bytes)
2. `docs/night2/screens/en_home_pro_dark_1280.png` (103,392 bytes)
3. `docs/night2/screens/en_home_pro_large_1024.png` (124,228 bytes)
4. `docs/night2/screens/en_billing_light_1280.png` (81,763 bytes)
5. `docs/night2/screens/en_inventory_light_1280.png` (53,663 bytes)
6. `docs/night2/screens/en_credit_light_1280.png` (38,737 bytes)
7. `docs/night2/screens/en_reports_light_1280.png` (96,696 bytes)
8. `docs/night2/screens/en_settings_setup_light_1280.png` (158,714 bytes)

No PIN, recovery code, credentials, API keys, or real shop records appear in any screenshot.

## Recommended Next Improvements for Codex Review

1. Visually inspect the 8 PNGs in `docs/night2/screens/` (especially `en_home_pro_large_1024.png`, `en_billing_light_1280.png`, and `en_settings_setup_light_1280.png`) for spacing and wrapping.
2. Review the 12-line change in `backend/bi_engine/hinglish_lexicon.py` (`lang.en` vs `lang.hinglish`) and confirm voice-driven language switching matches expectations.
3. Decide whether to add `?lang=hi|hinglish|en` support to server-rendered receipt HTML (`GET /api/bills/{invoice_no}/print`) and English voice command examples to `/api/intent/commands`.
