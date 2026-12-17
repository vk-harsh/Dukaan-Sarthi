# Performance, Accuracy & Security Claims Audit (`docs/CLAIMS_TABLE.md`, Submission Audit)

Generated across `README.md`, `docs/*.md`, and `desktop/src/*`. No hand-typed numbers are permitted without a reproducible script under `scripts/` saving JSON into `results/`. In **Prototype v1.0 (`SUBMISSION_MODE=1`)**, unvalidated features return HTTP `404` and are hidden in the UI.

| Claim | Where It Appears | Evidence File | Verdict | Action Taken / Label Applied |
|---|---|---|---|---|
| **NL-to-SQL accuracy: `48.4%` vs `96.8%`** | `EVAL.md`, `Dossier`, `Full Report`, `VIVA_QA.md` | `results/nl2sql_heldout.json`, `results/nl2sql_heldout_postfix.json` | **Needs label** | Standardized headline everywhere to: *"48.4% on 31 unseen questions (frozen parser); 96.8% after fixing those same questions, which is NOT a fair test."* |
| **NL-to-SQL perturbation robustness (`88.7%`)** | `EVAL.md`, `Dossier`, `Full Report` | `results/nl2sql_perturbation.json` | **Supported (synthetic dev)** | Explicitly labeled as `532/600` seeded perturbations across self-authored 100-question dev set (`seed=42`). |
| **`eval_nl2sql.py` 100-question accuracy** | `README.md`, `Full Report` | `scripts/eval_nl2sql.py` | **Needs label** | Clarified `100` dev questions are self-written (`rule-only`), with held-out `eval_heldout.py` cited alongside. |
| **Intent router `64/64 (100.0%)` & Voice H2/H3** | `EVAL.md`, `Dossier`, `RELEASE_STATUS.md` | `results/intent_eval.json`, `results/voice_eval.json` | **Needs label** | Labeled **"self-written test set, not independent"** until human grading (`human_intents.txt` & 30 voice clips) finishes; PC-mic voice active in v1.0. |
| **Electron 45 Full-App RAM (`459.0 MiB`) vs `18 MiB / 62 ms`** | `DEMO_SCRIPT.md`, `EVAL.md`, `Dossier`, `VIVA_QA.md` | `results/profile_benchmarks.json`, `results/full_app_benchmark.json` | **Replaced / Labeled** | Full running Electron 45 + Backend idle = `459.0 MiB` (`478.0 MiB` @ 100k forecast); `18.0 MiB / 62.1 ms` strictly labeled **"backend Python import overhead only"**. |
| **Forecast `seasonal_naive 67.93%` & Split-Conformal Range** | `EVAL.md`, `Dossier`, `Full Report`, `VIVA_QA.md` | `results/forecast_backtest.json`, `results/real_retail_backtest.json` | **Updated** | Calibrated `50%/80%/90%` per ABC tier: synthetic 80% = `84.4%`; UCI real retail 80% = `69.0%`. Always labeled **`approximate range (not a guarantee)`**. |
| **Offline proof & zero outbound calls** | `OFFLINE_PROOF.md`, `Dossier`, `Full Report` | `results/url_scan.json`, `test_no_outbound_network.py` | **Supported (test-scoped)** | Python socket guard blocks external connections; `wa.me` links open only on user click. |
| **`SUBMISSION_MODE=1` HTTP 404 & UI Hide Gates** | `README.md`, `Dossier`, `Full Report`, `VIVA_QA.md` | `backend/tests/test_submission_mode.py`, `results/e2e_keyboard_report.json` | **Supported (Prototype v1.0)** | Proved all 6 hidden feature groups return `404` and `count() === 0` in built React DOM. |

## Next Version / Future Scope (`SUBMISSION_MODE=1` Disabled Claims)
All items below are excluded from Prototype v1.0 and permitted only under **Next version / Future scope**:
- **Phone-Mic LAN Gateway:** *designed and unit-tested over loopback, not validated on real hardware* (`BLOCKED-ON-HUMAN`).
- **Auto Mode (UI Automation / Takeover):** *designed and unit-tested with mock OS hooks, not validated on real hardware*.
- **Thermal `58 mm` / `80 mm` Receipt Printing:** *designed and unit-tested via HTML endpoints, not validated on real hardware* (A4, Print Preview, and Save PDF remain enabled).
- **Pricing Optimizer, Festival Planner & Clearance Combos:** *designed and unit-tested on synthetic data, not validated on real hardware* / merchant trials.
- **Ed25519 Licence Activation & `Lite / Plus / Pro` Commercial Selling:** *designed and unit-tested, not validated on real hardware* / merchant trials (Setup Assistant PC check remains UI **recommendation only**).
- **Ollama Hybrid LLM Option:** *optional local interface stub; not verified against a live Ollama daemon (`NOT VERIFIED`)*.
