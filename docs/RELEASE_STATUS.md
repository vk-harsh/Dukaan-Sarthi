# Dukaan Sarthi + Assistant — Release Status Tracker

- **Step 0 Baseline:** PASS — `pre-final-hardening` tagged on `feat/p8-docs-report` (`155b7d9`), `74 passed` in `pytest`, `npm run type-check` exit `0`.
- **Rule:** No row may be `PASS` without saved evidence under `results/`, `docs/`, or `backend/tests/`.

| Item | Phase | Priority | Status | Evidence |
|---|---|---|---|---|
| Step0 | Step 0 | P0 | PASS | `git tag pre-final-hardening`; `pytest` 74 passed; `docs/AUDIT.md` |
| A1 | Phase 9 | P0 | PASS | Held-out baseline (15/31 = 48.4%) on frozen commit `789abde` saved in `results/nl2sql_heldout.json`; post-fix re-run (`30/31 = 96.8%`, labeled no longer held-out) in `results/nl2sql_heldout_postfix.json` |
| A2 | Phase 9 | P0 | PASS | `scripts/eval_perturbation.py` -> `results/nl2sql_perturbation.json`: 457/600 (76.2%) identical answers across casing/spaces/fillers/punctuation/roman/typos |
| A3 | Phase 9 | P0 | NOT VERIFIED | `scripts/check_ollama.py` -> `results/ollama_hybrid.json`: Ollama unreachable at `127.0.0.1:11434`; repro commands recorded; hybrid claims removed from docs |
| A4 | Phase 9 | P0 | PASS | `scripts/eval_forecast.py` -> `results/forecast_backtest.json`: 3-fold nested backtest (`seasonal_naive` 67.93% WAPE vs `auto_select` 76.4%, 80% calibration 38.2%, default set to `seasonal_naive`) + `test_forecast_backtest.py` |
| A5 | Phase 9 | P1 | NOT STARTED | P1 deferred until all P0 phases pass (Rule R8) |
| A6 | Phase 9 | P0 | PASS | `test_properties_a6_a7.py::test_a6_udhaar_score_bounds_monotonicity_and_bucket_partition` + transparent heuristic disclosure |
| A7 | Phase 9 | P0 | PASS | `backend/bi_engine/money.py` integer-paise GST & line items; `test_properties_a6_a7.py::test_a7_random_invoice_paise_and_gst_report_exactness` |
| A8 | Phase 9 | P0 | PASS | `scripts/bench_scale.py` -> `results/perf_scale.json`: 10k/100k/500k ingest/NL2SQL/alerts + RSS (`643.7 MiB` max) & cached Whisper `tiny`/`small` 5s latency |
| B1 | Phase 10 | P0 | NOT STARTED | Pending |
| B2 | Phase 10 | P0 | NOT STARTED | Pending |
| B3 | Phase 10 | P0 | NOT STARTED | Pending |
| B4 | Phase 10 | P0 | NOT STARTED | Pending |
| B5 | Phase 10 | P0 | NOT STARTED | Pending |
| B6 | Phase 10 | P0 | NOT STARTED | Pending |
| B7 | Phase 10 | P0 | NOT STARTED | Pending |
| B8 | Phase 10 | P0 | NOT STARTED | Pending |
| C1 | Phase 11 | P0 | NOT STARTED | Pending |
| C2 | Phase 11 | P0 | NOT STARTED | Pending |
| C3 | Phase 11 | P0 | NOT STARTED | Pending |
| C4 | Phase 11 | P0 | NOT STARTED | Pending |
| C5 | Phase 11 | P0 | NOT STARTED | Pending |
| C6 | Phase 11 | P0 | NOT STARTED | Pending |
| C7 | Phase 11 | P0 | NOT STARTED | Pending |
| C8 | Phase 11 | P0 | NOT STARTED | Pending |
| D1 | Phase 12 | P0 | NOT STARTED | Pending |
| D2 | Phase 12 | P0 | NOT STARTED | Pending |
| D3 | Phase 12 | P0 | NOT STARTED | Pending |
| E1 | Phase 13 | P0 | NOT STARTED | Pending |
| E2 | Phase 13 | P0 | NOT STARTED | Pending |
| E3 | Phase 13 | P0 | NOT STARTED | Pending |
| E4 | Phase 13 | P0 | NOT STARTED | Pending |
| E5 | Phase 13 | P0 | NOT STARTED | Pending |
| E6 | Phase 13 | P0 | NOT STARTED | Pending |
| E7 | Phase 13 | P0 | NOT STARTED | Pending |
| E8 | Phase 13 | P0 | NOT STARTED | Pending |
| E9 | Phase 13 | P0 | NOT STARTED | Pending |
| F0 | Phase 14 | P0 | NOT STARTED | Pending |
| F1 | Phase 14 | P0 | NOT STARTED | Pending |
| F2 | Phase 14 | P0 | NOT STARTED | Pending |
| F3 | Phase 14 | P0 | NOT STARTED | Pending |
| F4 | Phase 14 | P0 | NOT STARTED | Pending |
| F5 | Phase 14 | P0 | NOT STARTED | Pending |
| F6 | Phase 14 | P0 | NOT STARTED | Pending |
| G1 | Phase 15 | P1 | NOT STARTED | Pending |
| G2 | Phase 15 | P1 | NOT STARTED | Pending |
| G3 | Phase 15 | P1 | NOT STARTED | Pending |
| G4 | Phase 15 | P1 | NOT STARTED | Pending |
| H1 | Phase 16 | P1 | NOT STARTED | Pending |
| H2 | Phase 16 | P1 | NOT STARTED | Pending |
| H3 | Phase 16 | P1 | NOT STARTED | Pending |
| I1 | Phase 17 | P1 | NOT STARTED | Pending |
| I2 | Phase 17 | P1 | NOT STARTED | Pending |
| I3 | Phase 17 | P1 | NOT STARTED | Pending |
| I4 | Phase 17 | P1 | NOT STARTED | Pending |
| I5 | Phase 17 | P1 | NOT STARTED | Pending |
| I6 | Phase 17 | P2 | NOT STARTED | Pending |
| J1 | Phase 18 | P0 | NOT STARTED | Pending |
| J2 | Phase 18 | P0 | NOT STARTED | Pending |
| J3 | Phase 18 | P0 | NOT STARTED | Pending |
| J4 | Phase 18 | P0 | NOT STARTED | Pending |
| J5 | Phase 18 | P0 | NOT STARTED | Pending |
| J6 | Phase 18 | P0 | NOT STARTED | Pending |
| J7 | Phase 18 | P0 | NOT STARTED | Pending |
| K1 | Phase 19 | P0 | NOT STARTED | Pending |
| K2 | Phase 19 | P0 | NOT STARTED | Pending |
| K3 | Phase 19 | P0 | NOT STARTED | Pending |
| K4 | Phase 19 | P0 | NOT STARTED | Pending |
| K5 | Phase 19 | P0 | NOT STARTED | Pending |
| K6 | Phase 19 | P0 | NOT STARTED | Pending |
