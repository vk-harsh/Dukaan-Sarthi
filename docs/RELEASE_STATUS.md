# Dukaan Sarthi + Assistant — Release Status Tracker

- **Step 0 Baseline:** PASS — `pre-final-hardening` tagged on `feat/p8-docs-report` (`155b7d9`), `74 passed` in `pytest`, `npm run type-check` exit `0`.
- **Rule:** No row may be `PASS` without saved evidence under `results/`, `docs/`, or `backend/tests/`.

| Item | Phase | Priority | Status | Evidence |
|---|---|---|---|---|
| Step0 | Step 0 | P0 | PASS | `git tag pre-final-hardening`; `pytest` 74 passed; `docs/AUDIT.md` |
| A1 | Phase 9 | P0 | PASS | Held-out baseline (15/31 = 48.4%) on frozen commit `789abde` saved in `results/nl2sql_heldout.json`; post-fix re-run (`30/31 = 96.8%`, labeled no longer held-out) in `results/nl2sql_heldout_postfix.json` |
| A2 | Phase 9 | P0 | PASS | `scripts/eval_perturbation.py` -> `results/nl2sql_perturbation.json`: 532/600 (88.7%) identical answers across casing/spaces/fillers/punctuation/roman/typos |
| A3 | Phase 9 | P0 | NOT VERIFIED | `scripts/check_ollama.py` -> `results/ollama_hybrid.json`: Ollama unreachable at `127.0.0.1:11434`; repro commands recorded; hybrid claims removed from docs |
| A4 | Phase 9 / Step 2 | P0 | PASS | `scripts/eval_forecast.py` -> `results/forecast_backtest.json`: 3-fold nested backtest (`seasonal_naive` 67.93% WAPE vs `auto_select` 76.4%, default `seasonal_naive`); split-conformal 50/80/90% coverage `66.7%/84.4%/95.8%`, labeled `approximate range (not a guarantee)` (`test_forecast_backtest.py`) |
| A5 | Phase 9 | P1 | PASS | `scripts/eval_real_retail.py` -> `results/real_retail_backtest.json`: UCI Online Retail (ID 352, CC BY 4.0, 58,849 cleaned top-50 SKU rows) -> `blended_seasonal` 41.03% WAPE, `auto_select` 42.36%, `seasonal_naive` 45.54% |
| A6 | Phase 9 | P0 | PASS | `test_properties_a6_a7.py::test_a6_udhaar_score_bounds_monotonicity_and_bucket_partition` + transparent heuristic disclosure |
| A7 | Phase 9 | P0 | PASS | `backend/bi_engine/money.py` integer-paise GST & line items; `test_properties_a6_a7.py::test_a7_random_invoice_paise_and_gst_report_exactness` |
| A8 | Phase 9 | P0 | PASS | `scripts/bench_scale.py` -> `results/perf_scale.json`: 10k/100k/500k ingest/NL2SQL/alerts + RSS (`643.7 MiB` max) & cached Whisper `tiny`/`small` 5s latency |
| B1 | Phase 10 | P0 | PASS | `ingestion.py` DuckDB `enable_external_access=false`, `allow_unsigned_extensions=false`, `lock_configuration=true`, interrupt timeout + `test_b1_duckdb_external_access_locked_and_timeout` & `docs/SECURITY.md` |
| B2 | Phase 10 | P0 | PASS | Hardened SQLGlot AST/Unicode/schema allowlist (`nl_to_sql.py`); 111-case `attack_corpus.jsonl` (66 attacks -> 0 false negatives) in `test_b2_attack_corpus_zero_false_negatives` |
| B3 | Phase 10 | P0 | PASS | Per-launch `X-Dukaan-Token`, `Host`/`Origin` middleware, WebSocket check, Electron CSP/sandbox/navigation/wa.me audit (`scripts/check_electron_security.py` + `test_b3_api_token_host_origin_and_electron_audit`) |
| B4 | Phase 10 | P0 | PASS | Salted scrypt PIN (`SessionAuthManager`), 5-attempt lockout, server session RBAC + cost/profit redaction across endpoints (`test_b4_scrypt_pin_lockout_and_staff_redaction`) |
| B5 | Phase 10 | P0 | PASS | Removed row values from `_build_schema_context` (`test_b5_prompt_injection_schema_only_no_row_values`) |
| B6 | Phase 10 | P0 | PASS | `router.py` Auto mode OFF by default, voice enable rejected `403`, process+window allowlist (`test_b6_auto_mode_default_off_voice_refused_and_process_allowlist`) |
| B7 | Phase 10 | P0 | PASS | `PIIRedactingFilter` + `RotatingFileHandler` (`test_b7_log_pii_redaction`) |
| B8 | Phase 10 | P0 | PASS | Strict `html.escape` in `render_bill_html` & report HTML (`test_b8_xss_escaped_in_bills_and_reports`) |
| C1 | Phase 11 | P0 | PASS | `khata.py` integer paise, `idempotency_key`, unit normalization/conversion, 120s confirmation TTL, concurrency locks & append-only undo (`test_c1_khata_paise_idempotency_concurrency_units_expiry`) |
| C2 | Phase 11 | P0 | PASS | `ingestion.py` Excel serial dates, cp1252, UTF-8 BOM, empty/bad-ext errors, Devanagari, 100k ingest (`test_c2_ingestion_torture_fixtures`) |
| C3 | Phase 11 | P0 | PASS | `backup.py` SHA-256 manifest, corrupted-backup rejection without data loss, companion folder / pen-drive copy (`test_c3_backup_checksum_corrupt_rejection_and_pendrive_copy`) |
| C4 | Phase 11 | P0 | PASS | `scripts/test_powercut.py` (6 force-kill cycles -> `results/powercut_test.json`: `747` acked, `752` durable DB entries, `0` missing, `0` half entries, `integrity_check=ok`) |
| C5 | Phase 11 | P0 | PASS | `op_store.py::check_clock_sanity` detects rollback/bad year & logs `CLOCK_WARNING` (`test_c5_c7_c8_clock_sanity_disk_errors_and_migrations`) |
| C6 | Phase 11 | P0 | PASS | `docs/adr/0001-operational-store-sqlite.md` + `op_store.py` stdlib `sqlite3` WAL + `synchronous=FULL` + legacy DuckDB khata auto-migration |
| C7 | Phase 11 | P0 | PASS | `_translate_os_db_error` & `check_free_disk_mb` (`test_c5_c7_c8_clock_sanity_disk_errors_and_migrations`) |
| C8 | Phase 11 | P0 | PASS | `OperationalStore.migrate_to` with pre-migration backup & v2->v1->v2 rollback (`test_c5_c7_c8_clock_sanity_disk_errors_and_migrations`) |
| D1 | Phase 12 | P0 | PASS | `backend/tests/test_no_outbound_network.py::test_d1_strict_no_outbound_network_full_flows` blocks all non-loopback sockets across full backend & WAV workflows |
| D2 | Phase 12 | P0 | PASS | `scripts/scan_urls.py` (`results/url_scan.json`) + `docs/OFFLINE_PROOF.md`; Google Fonts CDN removed cleanly from `desktop/index.html`, OpenAI cloud call removed from `nl_to_sql.py` |
| D3 | Phase 12 | P0 | PASS | `test_d3_whatsapp_templates_polite_no_threats_no_autosend` + polite `final` tone + zero telemetry & DPDP Act 2023 guidance in `docs/OFFLINE_PROOF.md` |
| E1 | Phase 13 | P0 | PASS | `backend/capabilities/probe.py` (Win32 RAM/disk/CPU/audio/printers/RFC1918 IPv4/clock/injectable) + `test_e1_real_and_injected_probe` |
| E2 | Phase 13 | P0 | PASS | `docs/SUPPORT_MATRIX.md` + measured `backend/config/hardware_profiles.json` (`S`/`M`/`L` from A8 RSS measurements) |
| E3 | Phase 13 | P0 | PASS | Pure `effective_features` resolver + all 9 scenario matrix tests (`test_e3_effective_features_matrix`) |
| E4 | Phase 13 / Step 5 | P0 | PASS | Editable `plans.json`; `docs/adr/0004-licence-crypto.md` upgraded primary verifier/signer to `cryptography 51.0.1` Ed25519 (verified PyInstaller `--onedir`), keeping `ed25519_pure.py` (all 4 RFC 8032 §7.1 vectors + canonical `S < L`) as tested fallback (`test_crypto_rfc8032_step5.py` + `test_e4`) |
| E5 | Phase 13 | P0 | PASS | Hinglish Setup Assistant & Computer/Plan settings (`desktop/src/components/SetupAssistant.tsx`, `/api/system/capabilities`, `/api/system/setup`, `/api/license/activate`) |
| E6 | Phase 13 | P0 | PASS | `ResourceGovernor` + lazy `asistent/voice.py` import; `bench_profiles.py` -> `results/profile_benchmarks.json` (`63.1 ms`, `0` heavy imports, `0.0%` idle CPU, `18.4 MiB` RSS) + `perf_budget.json` |
| E7 | Phase 13 | P0 | PASS | `docs/adr/0002-shell-selection.md` + `scripts/bench_shell.py` (`results/shell_benchmark.json`: Edge `--app` 0 MB vs Electron 258 MB) |
| E8 | Phase 13 | P0 | BLOCKED-ON-HUMAN | Simulated low-end test (`scripts/lowend_sim.ps1` -> `results/lowend_sim.json`: 172.9 ms ingest, 6.97 ms median NL2SQL); real 4 GB/HDD PC documented in `docs/HUMAN_TODO.md` |
| E9 | Phase 13 | P0 | PASS | `GET /api/system/support-report` ZIP verified zero customer PII (`test_e5_e6_e9_setup_governor_and_support_report_zip`) |
| F0 | Phase 14 | P0 | PASS | `bi_engine/intent_router.py` + `POST /api/intent/route` + `scripts/eval_intent.py` (`results/intent_eval.json`: 64/64 = 100.0%, 0 READ/WRITE confusions) |
| F1 | Phase 14 | P0 | PASS | Keyboard-first `ShopOperations.tsx` (`Ctrl+K`, `Alt+1..3`, font toggle, focus rings) verified end-to-end against built `desktop/dist` via `@playwright/test` (`devDependency` only) in `scripts/run_playwright_e2e.py` -> `results/e2e_keyboard_report.json` (`10` steps, 0 mouse clicks: new bill, print preview, add customer, daybook, stock check, Samjhao, Staff redaction) & 6 screenshots in `docs/screenshots/` |
| F2 | Phase 14 | P0 | PASS | `shop_ops.py` customers master, fuzzy/mobile dedup, soft delete & 50-case spoken Indian mobile parser (`test_f2_spoken_indian_mobile_parser_50_utterances`) |
| F3 | Phase 14 | P0 | PASS | `shop_ops.py` cash/UPI/bank daybook, atomic customer payment -> khata + daybook, day close/reopen (`test_f2_f3_f4_f6_end_to_end_shop_ops_and_permissions_matrix`) |
| F4 | Phase 14 | P0 | PASS | `shop_ops.py` immutable FY bills, concurrency-safe sequence, Tax Invoice/Bill of Supply, 58/80/A4 print CSS & DUPLICATE reprint (CA review in `HUMAN_TODO.md`) |
| F5 | Phase 14 | P0 | PASS | `validate_assistant_name` + Devanagari + blocklist + `"Raju,"` vs `"Raju ko"` collision test (`test_f5_assistant_name_validation_and_collision`) |
| F6 | Phase 14 | P0 | PASS | `docs/PERMISSIONS.md` + `_require_owner` + endpoint tests across Owner vs Staff (`test_f2_f3_f4_f6_end_to_end_shop_ops_and_permissions_matrix`) |
| G1 | Phase 15 | P1 | PASS | `docs/adr/0003-phone-mic.md` (Win32 .NET P-256 TLSv1.3 spike measured cleanly; Option A primary HTTPS QR, Option B rejected/future, Option C text-box OFF by default with cloud warning) |
| G2 | Phase 15 | P1 | PASS | `backend/voice_gateway/` + `main.py` (`/api/phone-mic/*`): OFF by default, RFC1918 bind only, isolated routes, 1-time QR token/expiry/rate-limit/single device/auto-off/1MiB+15s cap + `docs/SECURITY.md` |
| G3 | Phase 15 | P1 | PASS | Phone Push-to-Talk mobile UI (`gateway.py` wakeLock, pointerdown/up, Hinglish help) + PC Settings QR/Fingerprint/"Phone connected"/"Phone hatao" controls (`SetupAssistant.tsx`) |
| G4 | Phase 15 | P1 | BLOCKED-ON-HUMAN | Loopback HTTPS/TLS/fuzz/replay/rate-limit suite passes (`test_phone_mic_phase15.py`, 5 passed); physical Android Chrome & iPhone Safari mic tests listed in `docs/HUMAN_TODO.md` |
| H1 | Phase 16 | P1 | BLOCKED-ON-HUMAN | `scripts/eval_voice.py` (WER, intent accuracy, 20/10/5 dB SNR noise mixing, tiny/base/small compare & phone path) + `docs/VOICE_RECORDING_GUIDE.md` ready; awaits 30 real WAV clips in `docs/HUMAN_TODO.md` |
| H2 | Phase 16 | P1 | PASS | `asistent/voice.py` RMS silence gate + YouTube/low-speech hallucination filter (`_WHISPER_HALLUCINATIONS`), non-command chatter rejection (`6/6`), phonetic table tests (`test_voice_eval_phase16.py`) |
| H3 | Phase 16 | P1 | PASS | `intent_router.py` (`normalize_hinglish_spoken_numbers`, `extract_dictated_fields`, `parse_indian_mobile`) + `eval_voice.py` (`results/voice_eval.json`: 100% per-field across 8 dictation test utterances) |
| I1 | Phase 17 | P1 | PASS | `bi_engine/intent_router.py::format_inr`, `bi_engine/insights.py` (INR L/Cr/Indian commas + Excel `"₹"##,##0.00`), `desktop/src/utils/formatters.ts` (`en-IN`), verified in `test_i1_indian_numbering_across_formatter_and_excel_export` |
| I2 | Phase 17 | P1 | PASS | `desktop/src/i18n/strings.ts` (central Hinglish/Devanagari table + `sanitizeUiError`), global FastAPI exception sanitizer in `backend/main.py` |
| I3 | Phase 17 | P1 | PASS | `POST /api/sample-datasets/reset-demo`, amber `Demo Data (Synthetic Sample)` pill, `Reset Demo` & 4-step `Quick Tour` dialog in `desktop/src/App.tsx` (`test_i3_reset_demo_endpoint_reloads_synthetic_dataset`) |
| I4 | Phase 17 | P1 | PASS | `:focus-visible` keyboard outlines (`index.css`), global `Text Size: A / A+` scale toggle (`100%`/`115%`) in `App.tsx`, `eslint` + `test_i2_i4_i5_bundled_devanagari_font_and_i18n_string_table` |
| I5 | Phase 17 | P1 | PASS | Bundled `NotoSansDevanagari-Regular.ttf` (`SIL OFL 1.1`, `219 KB` in `desktop/public/fonts/` & `THIRD_PARTY_NOTICES.md`), `@font-face` in `index.css`, live `हिंदी (Devanagari)` UI toggle in `App.tsx` |
| I6 | Phase 17 | P2 | NOT STARTED | Omitted cleanly per Rule R6/R8 (no licensed offline Hindi/English TTS engine bundled; documented in `docs/FUTURE_SCOPE.md`) |
| J1 | Phase 18 | P0 | PASS | `scripts/verify_all.ps1` & `.sh` + `scripts/generate_demo_data.py` (`seed=42`) -> `docs/EVAL.json` & `docs/EVAL.md` with commit/machine/tool versions |
| J2 | Phase 18 / Step 5 | P0 | PASS | `backend/requirements.lock.txt`, `package-lock.json`, Electron `31.0.2 -> ^45.8.1`; `scripts/audit_deps.py` -> `results/dependency_audit.json` (`npm audit --omit=dev`: `1` shipped moderate `echarts` vs `28` full; `pip-audit`: `3` flagged where `filelock`/`pillow` fixes require Python >=3.11; documented in `docs/SECURITY.md`) |
| J3 | Phase 18 | P0 | PASS | `scripts/gen_third_party_notices.py` -> `docs/THIRD_PARTY_NOTICES.md` (`23` JS + `83` Python packages inspected from metadata; restrictive/unknown flagged `NOT VERIFIED`) |
| J4 | Phase 18 | P0 | NOT VERIFIED | Config hardened (`packaging/pyinstaller.spec` `--onedir`, `build.ps1 -Plan lite/plus/pro`, `%APPDATA%`, single-instance lock, free-port, crash recovery in `test_release_phase18.py`); live NSIS `.exe` install test `BLOCKED-ON-HUMAN` |
| J5 | Phase 18 | P0 | PASS | `scripts/scan_secrets.py` (`results/secret_scan.json`: `172` tracked files, 0 secrets, 0 hardcoded dev paths, 0 binaries >5MB) + `.gitignore` hardened |
| J6 | Phase 18 | P0 | BLOCKED-ON-HUMAN | SmartScreen guidance added to `docs/SELLER_GUIDE.md`; paid OV/EV code signing listed in `docs/HUMAN_TODO.md` |
| J7 | Phase 18 | P0 | PASS | `test_release_phase18.py::test_j7_upgrade_path_preserves_data_with_backup` (v1 fixture -> v2 migration with backup + 100% data preserved) |
| K1 | Phase 19 | P0 | PASS | `scripts/render_dossier_pdf.py` generated `docs/Dukaan_Sarthi_Project_Dossier.md` & `.pdf` from `docs/EVAL.json`; rendered both pages to PNG via `render_pdf_pages.ps1` and inspected visually (all Key Files inline code intact, 0 orphan headings, 0 blank pages) |
| K2 | Phase 19 | P0 | PASS | `docs/DEMO_SCRIPT.md` (5-min viva flow with typed fallbacks, pre-warm, Wi-Fi off, and Lite weak-PC segment) |
| K3 | Phase 19 / Step 8 | P0 | PASS | `docs/VIVA_QA.md` (57 hard viva questions citing live `docs/EVAL.json`, `48.4%` vs `96.8%` story, Electron 45 `459 MiB`, conformal range & MRP/RBAC) |
| K4 | Phase 19 | P0 | PASS | `docs/LIMITATIONS.md`, `docs/FUTURE_SCOPE.md`, `docs/MANUAL_TEST_CHECKLIST.md` (13 real-hardware checks with Expected + Pass/Fail) |
| K5 | Phase 19 | P0 | PASS | `docs/SELLER_GUIDE.md` (Hinglish & English install, SmartScreen bypass, offline `.lic`, WhatsApp Support Report, UPS + pen-drive backups) |
| K6 | Phase 19 | P0 | PASS | `docs/HUMAN_TODO.md` (all hardware, voice clips, phone mic, printer, CA, pricing, EULA, and code-signing items consolidated) |
| P20-S0 | Step 0 | P0 | PASS | Linear ancestry verified; `v1-rc1` tagged; external git bundle + zip saved to `Documents\dukaan-backups\` |
| P20-S1 | Step 1 | P0 | PASS | `docs/GUARD_REVIEW.md` + 3 guard tightenings + `test_guard_mutations_step1.py` (13 mutation self-tests) |
| P20-S2 | Step 2 | P0 | PASS | Split-conformal per-tier calibration (`50%/80%/90%`) + property tests + `"approximate range (not a guarantee)"` |
| P20-S3 | Step 3 | P0 | PASS | `docs/CLAIMS_TABLE.md` + `scripts/bench_full_app.py` (`results/full_app_benchmark.json`: Electron 45 + BE `459.0 MiB` idle) |
| P20-S4 | Step 4 | P0 | BLOCKED-ON-HUMAN | `scripts/human_review.py` & `human_review_intents.py` + `docs/HUMAN_GRADING_GUIDE.md` ready for owner grading |
| P20-S5 | Step 5 | P0 | PASS | Electron `45.8.1`, `npm audit`/`pip-audit` triage (`docs/SECURITY.md`), `cryptography` RFC 8032 ADR `0004` |
| P20-S6 | Step 6 | P1 | PASS | Keyboard Playwright E2E (`results/e2e_keyboard_report.json`: 10/10) + Staff redaction fix + 6 UI PNGs (`docs/screenshots/`) |
| P20-S7 | Step 7 | P0 | PASS | `docs/Dukaan_Sarthi_Full_Report.pdf` (29p), `Dukaan_Sarthi_Viva_Slides.pptx` (14 slides), `docs/REPORT_AND_SLIDES_REVIEW.md` |
| P20-S8 | Step 8 | P0 | PASS | `Asistent` UI cleanup (`App.tsx`), `VIVA_QA.md` (57 Qs), `DEMO_SCRIPT.md`, `RELEASE_STATUS.md`, `WHEN_HARSH_RETURNS.md` |
