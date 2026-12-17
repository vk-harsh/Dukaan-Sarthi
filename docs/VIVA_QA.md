# Viva Q&A Pack — 57 Examiner Questions & Honest Answers (`docs/VIVA_QA.md`)

Product: **Dukaan Sarthi + Assistant** | Plans: **Lite / Plus / Pro**
All quantitative claims cite measured artifacts from `docs/EVAL.json`. Unverified or human-blocked items are disclosed explicitly.

### A. Forecasting & Analytics
1. **Why did simple `seasonal_naive` beat your blended/auto-select method?**
   Across 3 rolling folds (`results/forecast_backtest.json`), `seasonal_naive` scored **67.93% WAPE** (vs **75.0%** blended seasonal, **76.4%** nested `auto_select`, **118.04%** `croston_sba`, **126.27%** 3M moving average). Synthetic noise favors same-month-last-year seasonality over noisy short trends, so the engine sets `seasonal_naive` as default per Rule R1.
2. **Where is the "AI" in this project, and what is deterministic?**
   Speech-to-text uses local Faster-Whisper (`tiny`: 6,484 ms / `small`: 30,103 ms for a 5s clip). Question understanding (`nl_to_sql.py`), SQL validation (`SQLGlot` AST), explainability (`Samjhao`), unified intent routing (`64/64 = 100%`), forecasting (`seasonal_naive`/`Croston`), and udhaar scoring (`0-100` heuristic) are deterministic offline algorithms. Optional Ollama LLM SQL fallback (`A3`) is **NOT VERIFIED** because Ollama was not running.
3. **Why did `croston_sba` exist if overall WAPE was 118.04%?**
   On slow intermittent **Tier C** items, `croston_sba` achieved **109.32% WAPE** (bias `+5.53%`), outperforming `seasonal_naive` (**117.83%**) and `moving_avg_3m` (**128.26%**).
4. **How do you prevent future data leakage in backtests?**
   Every fold (`T-6..T-5`, `T-4..T-3`, `T-2..T-1`) slices `series[series.index < cutoff]` strictly before fold evaluation, computes ABC tiers using pre-cutoff volumes only, and verified via `test_backtest_no_future_leakage_and_wape_zero_months` (inflating future month sales to 9,999 leaves prior predictions identical).
5. **Why use WAPE instead of MAPE?**
   Kirana SKUs frequently have zero-sale months (`0` denominator breaks MAPE / gives infinity). WAPE (`SUM(|actual - pred|) / SUM(|actual|)`) stays finite and weights high-volume staples proportionally.
6. **How well calibrated are your forecast intervals now (`50%` / `80%` / `90%`)?**
   Prior to Step 2, uncalibrated residual bounds covered only `38.2%` at the 80% level. Split-conformal calibration across ABC tiers on earlier folds lifted 80% coverage to **`84.4%`** on synthetic data (`50%: 66.7%, 90%: 95.8%`, `n=96`) and **`69.0%`** on UCI Online Retail (`50%: 35.5%, 90%: 80.0%`, `n=200`). Because individual level/tier cells still vary >10 points from nominal targets, all UI cards strictly label them **`approximate range (not a guarantee)`**.
7. **Why did frozen held-out NL-to-SQL score 15/31 (48.4%) initially?**
   Real shopkeeper phrasing like `kamai`, `top 5`, `is saal`, `kal`, `average bill`, `units sold in 2025`, and OS path probes (`C:\Windows\win.ini`) were missing from initial rules. **Headline honesty:** **48.4% (15/31) on 31 unseen questions (frozen parser); 96.8% (30/31) after fixing those same questions, which is NOT a fair test.**
8. **How robust is the parser to typos and Hinglish spelling noise?**
   Measured across 600 seeded perturbations (`results/nl2sql_perturbation.json`): **532/600 (88.7%)** produced identical SQL/results (typos 70.0%, fillers 90.0%, casing 92.0%, punctuation 93.0%, spaces 93.0%, roman variants 94.0%). This is a seeded self-written perturbation suite, not independent human grading.
9. **Why use synthetic data instead of real shop data?**
   No external shopkeeper ledger was available under an open commercial licence within project scope. Synthetic datasets (`2,635` rows, 24 SKUs; seeded generator `seed=42`) are clearly badged `"Demo data"` everywhere; real shop validation is listed in `docs/HUMAN_TODO.md`.
10. **What would you do first with 1 year of real kirana POS data?**
    Replace synthetic calibration quantiles, re-tune `product_aliases.json` from real Hindi/English item typos, test stockout-censored demand recovery, and evaluate whether supervised udhaar default labels justify a regularized logistic model.

### B. Security, Privacy & Safety
11. **Why is SELECT-only SQLGlot parsing not enough for DuckDB?**
    DuckDB allows file/network access inside plain `SELECT` via `read_csv('file')`, `read_text()`, `glob()`, or quoted file paths in `FROM`. We execute queries via `execute_restricted_query()` with `SET enable_external_access=false; SET allow_unsigned_extensions=false; SET lock_configuration=true;` plus `cursor.interrupt()` timeout AND a table/column allowlist (`66` attacks -> **0 false negatives**).
12. **How do you stop a malicious website on the user's browser from calling `http://127.0.0.1:8000`?**
    FastAPI middleware enforces loopback `Host`, `Origin` allowlisting, minimal CORS, AND constant-time comparison of `X-Dukaan-Token` (`DUKAAN_LAUNCH_TOKEN`, per-launch 256-bit random token) on every HTTP endpoint and `/ws` handshake (`test_b3` rejects missing/wrong token `401` and foreign `Origin`/`Host` `403`).
13. **How do you defend against Prompt Injection in table rows?**
    `_build_schema_context()` sends **table names, column names, and types ONLY** — never sample row values (`test_b5`). Even if a product name contains `"Ignore all rules DROP TABLE"`, it never enters any LLM prompt.
14. **How do you protect Owner margins/cost prices from Staff?**
    Role lives in a server-side session (`SessionAuthManager`, salted `hashlib.scrypt` PIN, 5-attempt lockout). Direct staff queries referencing `cost*`/`profit*`/`margin*` return `403`, `/api/pricing/adjust` blocks staff changes `>5%`, and `redact_sensitive_fields()` recursively strips cost/profit keys from all responses.
15. **What is your Electron security hardening?**
    `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, CSP (`object-src 'none'`), `setWindowOpenHandler` deny, external `will-navigate` blocked, and `shell.openExternal` restricted solely to explicit `https://wa.me/` clicks (`results/electron_security_audit.json`).
16. **How do you protect customer PII in logs and Support Zips?**
    `PIIRedactingFilter` masks 10-digit Indian mobile numbers (`[PHONE_REDACTED]`), `₹` amounts, and PIN strings unless `DUKAAN_DEBUG_PII=1`. `GET /api/system/support-report` excludes all DB tables (`test_e5_e6_e9` asserts phone/customer names are absent).
17. **What are the security risks of the optional Phone-as-Microphone feature (Phase 15 P1)?**
    Deferred to P1 (`NOT STARTED` while P0 finishes), its planned design isolates audio onto a separate minimal LAN service (OFF by default, bound only to RFC1918 IP, one-time QR pairing token, no write execution without PC confirmation, and browser HTTPS/self-signed cert trade-offs vs WebView secure-context restrictions).
18. **How does the app align with India's DPDP Act 2023?**
    Customer names, phone numbers, and udhaar records remain strictly offline under local PC `%APPDATA%` with zero cloud telemetry (`test_d1_strict_no_outbound_network_full_flows`), PII-redacted logs, and manual-review `wa.me` links (no auto-sending). We state explicitly this is architectural hygiene, not legal counsel.
19. **What stops Experimental Auto Mode from clicking dangerous windows?**
    Auto Mode is **OFF by default**, cannot be enabled by voice alone (`403`), requires BOTH `process_name` AND `window_title` allowlist matches (`test_b6`), caps runs at 10 steps, logs every action, and double-`Esc` or `>6px` mouse move triggers immediate halt and held-key release (`test_safety_hardening.py`).
20. **How do you prevent XSS in bills and exported PDFs/HTML?**
    Every user string (`shop_name`, `assistant_name`, `customer_name`, `product_name`, `notes`) is passed through `html.escape(..., quote=True)` in `render_bill_html`, `render_bill_print`, and `insights._generate_report_html` (`test_b8`).

### C. Pricing Ethics, Billing, Money & Integrity
21. **How do you guarantee pricing optimizer never suggests illegal overpricing?**
    `suggest_pricing()` caps every suggested price at `<= MRP` when an MRP column exists (or configurable max increase % with a `"check MRP"` note when absent) AND enforces `>= cost_price * (1 + min_margin_pct/100)` (`test_pricing_mrp_cap_and_cost_margin_floor`).
22. **Why integer paise (`amount_paise`) instead of floating-point rupees?**
    Binary floats cause `taxable + cgst + sgst != total` rounding drift (e.g., `100.05`). Converting via `Decimal(..., ROUND_HALF_UP)` into integer paise (`bi_engine/money.py`) guarantees `taxable_paise + cgst_paise + sgst_paise == total_paise` across all random invoice tests (`test_a7`).
23. **Why move khata, bills, customers, and daybook from DuckDB to SQLite WAL?**
    Recorded in `docs/adr/0001-operational-store-sqlite.md`: DuckDB takes an exclusive file lock and is built for analytical scans, whereas stdlib `sqlite3` (`WAL + synchronous=FULL`) provides zero extra binary size, 32/64-bit support, concurrency, and atomic commits during sudden power cuts.
24. **How did you test power-cut survival without unplugging a real PC?**
    `scripts/test_powercut.py` (`results/powercut_test.json`) launches a real worker subprocess writing continuous khata transactions and force-kills it (`TerminateProcess`) **6 cycles** mid-stream (`journal_mode=WAL, synchronous=FULL`). Across **747** acknowledged commits (**752** durable DB entries, including clean in-flight flushes), **0 were lost**, **0 half entries existed**, and `PRAGMA integrity_check` returned `ok`. (Real physical hardware power-cut test remains in `MANUAL_TEST_CHECKLIST.md`.)
25. **How do you stop double-clicks or flaky UI retries from double-billing udhaar?**
    `KhataSkill.commit_entry` accepts `idempotency_key` (`UNIQUE` column in SQLite), returning `idempotent_replay=True` with the original row ID (`test_c1`), plus `confirmation_id` expiry (120s TTL).
26. **What happens if a shop PC's CMOS battery dies and Windows resets the date to 2019?**
    `op_store.check_clock_sanity()` detects backward jumps (`>5 min` behind `last_seen_epoch`) or out-of-range years (`<2024`/`>2035`), emits a warning, logs `CLOCK_WARNING` in the audit table, and refuses silent back-dating (`test_c5`).
27. **How are bills protected against accidental deletion or invoice gaps?**
    Confirmed bills sit in immutable SQLite rows with serialized `BEGIN IMMEDIATE` financial-year numbering (`DS-2627-00001`). Cancelling records `is_cancelled=1` + mandatory reason; reprinting marks `DUPLICATE`.
28. **Do you claim legal GST compliance for bills/GSTR exports?**
    **No.** We document **Tax Invoice vs Bill of Supply** heuristics transparently as engineering assumptions and flag CA review in `docs/HUMAN_TODO.md`.

### D. Scalability, Low-End PCs, Plans & Product Strategy
29. **How fast does Dukaan Sarthi run at 500,000 rows?**
    Measured (`results/perf_scale.json`): cold ingest **3,016 ms**, NL-to-SQL median **12.25 ms** (p95 **34.08 ms**), vectorized alerts **1,049 ms**, peak RSS **643.7 MiB**. Early 500k runs timed out (>120s) until we eliminated `iterrows()`, switched `_load_df` to DuckDB `.fetchdf()`, and vectorized ingestion.
30. **Why measure AVAILABLE RAM instead of just installed RAM?**
    Windows 10/11 itself consumes ~1.8–2.5 GB. A "4 GB PC" with 1.8 GB available cannot safely load `Whisper-small` (**1,142 MiB RSS** alone!) without thrashing the pagefile, so `classify_hardware` checks BOTH installed and `available_ram_gb`.
31. **What does the `Lite` mode save on a weak 4 GB / HDD PC?**
    `Lite` (`Tier S`) excludes voice weights, runs in existing Edge `--app` shell (`0 MB` extra disk vs `258 MB` Electron runtime), uses `--onedir` (no slow per-launch temp extraction), keeps DuckDB at `256MB` / `1 thread`, and never imports `faster_whisper` or `ctranslate2`. Isolated backend Python module import takes **`62.1 ms / 18.0 MiB` (`0.0%` idle CPU) [backend only]**; whereas the full running process tree on our 16 GB host measures **459.0 MiB** (Electron 45 + FastAPI idle) and **938.8 MiB** (fresh-profile Edge `--app` + FastAPI).
32. **How do offline licences work without internet, and can they be cracked?**
    Following **ADR 0004**, **`cryptography` (`51.0.1`) OpenSSL Ed25519** is primary verifier (bundled cleanly in PyInstaller `--onedir`), with `ed25519_pure.py` (canonical `S < L` + all 4 RFC 8032 §7.1 test vectors) as tested fallback. Expired/tampered licences fall back gracefully to **Lite** (never locking shopkeepers out of their data or exports). We disclose honestly that offline client-side licence checks are a business convenience, not unbreakable DRM.
33. **Can a shopkeeper lose their billing/khata data if a paid licence expires?**
    Never. Billing, customers, khata, daybook, backups, and exports are unconditionally available in `Lite`.
34. **What do existing commercial kirana apps do, and how is Dukaan Sarthi different?**
    Standard retail/khata apps offer forms, barcode POS, and cloud sync; Dukaan Sarthi prioritizes **100% offline local operation on low-end PCs** (`Lite`), natural Hindi/Hinglish question answering with deterministic SQLGlot AST explanations (`Samjhao`), safety-gated voice drafts (`Write` confirmation), and transparent rule/statistical insights without cloud lock-in. (No unsupported numerical comparisons are made against third-party apps.)
35. **How would you support a non-technical shopkeeper remotely over WhatsApp?**
    They click **"Export Support Report (.zip)"** in Settings (`E9`), producing a small zip with hardware specs, schema migration version, licence status, and PII-redacted logs (zero customer/financial records), plus taking weekly manual/pen-drive backups (`SELLER_GUIDE.md`).

### E. Engineering Process & Release Hygiene
36. **How is code vs eval separation enforced?**
    Rules R1/R9: metrics live in script-generated `results/*.json`, merged by `scripts/verify_all.ps1` -> `scripts/sync_eval.py` into `docs/EVAL.json` -> `docs/EVAL.md` and the PDF dossier.
37. **Why did Step 5 switch primary licence crypto from `ed25519_pure.py` to `cryptography`?**
    In Step 5 (`docs/adr/0004-licence-crypto.md`), we verified `cryptography 51.0.1` (`Apache-2.0 OR BSD-3-Clause`) installs cleanly in `.venv` and bundles inside standalone `--onedir` PyInstaller Windows builds (`PYINSTALLER_CRYPTOGRAPHY_OK`). Using vetted constant-time OpenSSL Ed25519 reduces timing/edge-case risk vs custom math while keeping `ed25519_pure.py` (with canonical `S < L` + RFC 8032 §7.1 4/4 vectors) as a fallback.
38. **What did the Playwright keyboard-only E2E suite prove (`F1`), and did it find any bug?**
    Executed in Step 6 (`scripts/run_playwright_e2e.py` -> `results/e2e_keyboard_report.json`): Chromium drove the built React SPA solely via keyboard (`10` steps, 0 mouse clicks). Crucially, it **caught a real Staff UI leak** (`Dashboard.tsx` still rendered `cost`/`profit`/`margin` UI columns when toggled to Staff before our Step 6 filter fix), now verified clean in `docs/screenshots/06_staff_view.png`.
39. **How are schema upgrades tested so existing shops don't lose data?**
    `test_j7_upgrade_path_preserves_data_with_backup` creates a v1 SQLite database with legacy rows, opens it with latest `OperationalStore`, and verifies pre-migration backup creation and 100% row survival at schema v2.
40. **Why strip customer PII from logs instead of just hashing?**
    Regex redaction of 10-digit mobiles, `₹` amounts, and PIN fields guarantees plain readable troubleshooting traces while preventing accidental WhatsApp sharing leaks.
41. **What dangers remain if a shopkeeper speaks noisy Hinglish?**
    Background shop chatter could trigger false commands; therefore WRITE operations never auto-commit (`requires_confirmation: True`, `click_or_enter` default) and wake words / always-listening mics are explicitly disabled.
42. **Which items still require human testing before commercial sale?**
    Real 4 GB/HDD Windows PC benchmarks, real physical power-cut/wrong-clock tests, 20+ human questions via `scripts/human_review.py` & `human_review_intents.py`, 30 real kirana voice clips (`Phase 16`), Android/iPhone hotspot mic checks (`Phase 15`), physical 58/80mm thermal printing, CA GST invoice sign-off, commercial pricing/EULA, and EV/OV Windows code signing (`docs/HUMAN_TODO.md`).

### F. 15 Additional Hard Examiner Questions (Step 8)
43. **Why did you upgrade Electron from 31 to 45 right before submission?**
    Electron 31 was end-of-life. Step 5 upgraded to Electron **`^45.8.1`**, re-ran all security checks (`8/8` pass), rebuilt the web/Electron targets, and measured actual idle RSS (`459.0 MiB` combined with backend — lower than the earlier Electron 31 measurement).
44. **Why not just call cloud Gemini or GPT-4o APIs for 95%+ Hinglish SQL accuracy?**
    Shopkeepers reject uploading private customer udhaar debts and wholesale margins over unstable shop internet, ongoing API keys break offline-first invariants (`Rule R3/Q4`), and unguarded cloud text invites prompt injection and latency during counter rush.
45. **How do you prove your 48.4% -> 96.8% NL-to-SQL jump isn't p-hacking?**
    Both numbers are preserved side-by-side (`results/nl2sql_heldout.json` frozen commit `789abde` vs `results/nl2sql_heldout_postfix.json`), and Rule Q3 froze parser edits before Step 0–8 hardening so `96.8%` is always labeled *"NOT a fair test"*. Independent evaluation awaits your unscripted prompts in `scripts/human_review.py`.
46. **Is the pricing optimizer compliant with India's Legal Metrology (Packaged Commodities) / MRP law?**
    When an `MRP` column exists, `suggest_pricing()` mathematically clamps `new_price <= MRP`. When `MRP` is absent, it caps delta % and displays a mandatory `"check MRP"` caution. Final legal accountability remains the merchant's (`HUMAN_TODO.md` includes CA/legal review).
47. **How do you know `phone-mic` on LAN won't let another customer on shop Wi-Fi inject fake khata debt?**
    Gateway is OFF by default, binds strictly to an owner-chosen RFC1918 IP, carries a short-lived single-use QR token (`tls_cert.py` P-256 TLS), locks to **1 connected device**, exposes only `/status` and `/audio`, enforces idle auto-off + 1-click `"Phone hatao"`, and even valid audio never commits `WRITE` operations without PC confirmation.
48. **What exact threat model does the `Staff` role protect against — and what doesn't it?**
    Protects against casual counter-helper viewing of wholesale `cost_price`, margin %, profit columns, cancelling invoices, changing backups, or altering PINs (`HTTP 403` + UI filter). It does **not** defend against an attacker with physical OS admin access reading raw local SQLite files directly off disk without full-disk encryption.
49. **Why did `pip-audit` still leave 3 packages flagged (`filelock`, `pillow`, `setuptools`)?**
    `filelock >= 4.2.1` and `pillow >= 13.0.0` upstream vulnerability fixes require `Python >= 3.11`, whereas our packaged environment runs `Python 3.10.11`. This constraint is honestly documented in `docs/SECURITY.md` with future upgrade guidance rather than hiding `pip-audit` failures.
50. **What happens during a real counter brownout that `os.kill` cannot test?**
    OS `TerminateProcess` verifies SQLite `WAL` (`synchronous=FULL`) survives clean OS-level crashes (`747/747` committed entries intact). However, physical AC power drops on spinning disks with OS write-back caching enabled can still corrupt filesystem metadata; therefore `SELLER_GUIDE.md` emphasizes UPS hardware and pen-drive backups.
51. **Why is `echarts` left at 1 moderate advisory in `npm audit --omit=dev`?**
    `echarts` is the only flagged dependency inside the shipped production web bundle (`1` moderate out of `28` total; the other `27` belong exclusively to `devDependencies` like `vite@5`, `eslint@8`, `electron-builder@24`, `@playwright/test` which never ship in runtime installers).
52. **Why did fresh-profile Edge `--app` use `938.8 MiB` while Electron 45 used `459.0 MiB`?**
    Measuring a clean `--user-data-dir` Edge launch (`bench_full_app.py`) spins up 16 standalone Edge browser background/helper processes (~`792 MiB`), whereas a single streamlined Electron 45 app runs only 4 processes (`312 MiB` + `146.7 MiB` FastAPI). Edge `--app` saves `258 MB` of installer disk size, not fresh-profile RAM.
53. **How did Step 1 prove your own security scanners actually work ("who watches the watchers")?**
    `test_guard_mutations_step1.py` plants fake secrets, PKCS#8 PEM headers, fake external CDN URLs, attempts a live `8.8.8.8` socket dial inside `test_no_outbound_network.py`, and throws 10 new DuckDB/CTE/file-read SQL attacks — proving all four guards actively reject malicious mutations (`docs/GUARD_REVIEW.md`).
54. **Why show `"approximate range (not a guarantee)"` after calibrating conformal intervals?**
    Rule Step 2 requires keeping nominal labels only if measured coverage on unseen calibration folds lands within +/-10 percentage points across levels. Because synthetic `50%` hit `66.7%` (+16.7 pts) and UCI `80%` hit `69.0%` (-11.0 pts), the code refuses to display probabilistic guarantees.
55. **How would you safely collect real kirana POS data without violating merchant or customer trust?**
    An edge anonymizer must hash/drop customer names, phone numbers, and GSTINs locally before export, replace free-text bill notes cleanly, collect written merchant consent with a DPDP notice, and keep SKU barcodes/quantities separated from shop identity (`HUMAN_TODO.md`).
56. **How do you prevent a spoken wake-phrase or assistant name from colliding with real customers?**
    `validate_assistant_name()` forbids wake words (`always-listening` is disabled), and prefix stripping (`"Raju, aaj ki sale"`) requires delimiter/command grammar separation, tested against `"Raju ko 500 udhaar likho"` so customer names are never stripped (`test_f5`).
57. **Why did UCI Online Retail beat `seasonal_naive` (`41.03%` blended vs `45.54%`) while synthetic kirana didn't?**
    UCI Online Retail contains smoother seasonal B2B/wholesale repeat orders across 50 top SKUs (`58,849` rows), allowing blended trend+seasonality to extract signal cleanly; whereas synthetic kirana series inject higher uniform variance over 24 SKUs, proving our selection pipeline behaves sensibly rather than being broken (`results/real_retail_backtest.json`).
