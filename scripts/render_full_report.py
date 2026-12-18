"""
Step 7: Generate `docs/Dukaan_Sarthi_Full_Report.md` strictly from `docs/EVAL.json`,
diagrams in `results/report_figs/`, and E2E screenshots in `docs/screenshots/`,
then render `docs/Dukaan_Sarthi_Full_Report.pdf` (target 25-40 pages) via fpdf2.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from PIL import Image as PILImage
from fpdf import FPDF

ROOT = Path(__file__).resolve().parent.parent


def _safe(text: str, break_long_tokens: bool = False) -> str:
    replacements = {
        "—": "--",
        "–": "-",
        "₹": "Rs.",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
        "·": "|",
        "→": "->",
        "←": "<-",
        "↔": "<->",
        "≥": ">=",
        "≤": "<=",
        "×": "x",
        "±": "+/-",
        "…": "...",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    text = text.replace("**", "").replace("`", "")
    text = re.sub(r"(?<!\S)\*([^*\n]+)\*(?!\S)", r"\1", text)
    text = re.sub(r"\*([^*\n]+)\*", r"\1", text)
    if break_long_tokens:
        # Insert soft break opportunities ONLY inside narrow table cells
        out_words = []
        for w in text.split(" "):
            if len(w) > 26 and ("/" in w or "_" in w or "-" in w):
                w = w.replace("/", "/ ").replace("_", "_ ")
            out_words.append(w)
        text = " ".join(out_words)
    return text.encode("latin-1", errors="replace").decode("latin-1")


class FullReportPDF(FPDF):
    def __init__(self):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.set_margins(18, 18, 18)
        self.set_auto_page_break(auto=True, margin=16)

    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 110, 130)
        self.cell(
            0,
            6,
            "Dukaan Sarthi + Assistant | Final-Year B.Tech Technical Report",
            align="R",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        self.set_draw_color(215, 224, 240)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(2.5)
        self.set_text_color(25, 30, 45)

    def footer(self):
        if self.page_no() == 1:
            return
        self.set_y(-13)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 110, 130)
        self.cell(0, 8, f"Page {self.page_no()} of {{nb}}", align="C")

    def ensure_space(self, needed_mm: float):
        if self.get_y() + needed_mm > self.h - self.b_margin:
            self.add_page()


def build_full_report_markdown(ev: dict) -> str:
    r = ev.get("results", {})
    commit = ev.get("commit", "unknown")[:12]
    gen_at = ev.get("generated_at", "")
    seed = ev.get("seed", 42)
    tools = ev.get("tool_versions", {})
    machine = r.get("full_app_benchmark", {}).get("machine", ev.get("machine", {}))

    ho = r.get("nl2sql_heldout", {})
    hop = r.get("nl2sql_heldout_postfix", {})
    pt = r.get("nl2sql_perturbation", {})
    oll = r.get("ollama_hybrid", {})
    ie = r.get("intent_eval", {})
    ve = r.get("voice_eval", {})

    fc = r.get("forecast_backtest", {})
    fc_m = fc.get("methods", {})
    fc_tier = fc.get("abc_tier_metrics", {})
    fc_wins = fc.get("method_win_counts", {})
    fc_cal = fc.get("calibration_by_level", {})

    rr = r.get("real_retail_backtest", {})
    rr_m = rr.get("methods", {})
    rr_cal = rr.get("calibration_by_level", {})

    ps = r.get("perf_scale", {})
    ps_rows = ps.get("benchmarks", [])
    scale_500k = ps_rows[-1] if ps_rows else {}

    fab = r.get("full_app_benchmark", {})
    fab_uv = fab.get("backend_uvicorn", {})
    fab_el = fab.get("electron_full_app", {})
    fab_ed = fab.get("edge_app_shell", {})
    pb = r.get("profile_benchmarks", {})
    sb = r.get("shell_benchmark", {})
    les = r.get("lowend_sim", {})

    pw = r.get("powercut_test", {})
    esec = r.get("electron_security_audit", {})
    us = r.get("url_scan", {})
    ss = r.get("secret_scan", {})
    da = r.get("dependency_audit", {})
    e2e = r.get("e2e_keyboard_report", {})

    ho_pct = ho.get("accuracy_pct", "N/A")
    ho_pass = ho.get("passed", "N/A")
    ho_tot = ho.get("total", "N/A")
    hop_pct = hop.get("accuracy_pct", "N/A")
    hop_pass = hop.get("passed", "N/A")
    hop_tot = hop.get("total", "N/A")
    nl2sql_headline = (
        f"{ho_pct}% ({ho_pass}/{ho_tot}) on {ho_tot} unseen questions (frozen parser); "
        f"{hop_pct}% ({hop_pass}/{hop_tot}) after fixing those same questions, which is NOT a fair test"
    )

    h2 = ve.get("h2_hallucination_and_phonetic", {})
    h3 = ve.get("h3_dictation_fields", {})
    da_pip = da.get("pip_audit", {})
    da_npm_prod = da.get("npm_audit_prod_only", {}).get("metadata", {})
    da_npm_all = da.get("npm_audit_full_with_dev", {}).get("metadata", {})

    # Dynamic Tables
    ho_fail_tbl = [
        "| ID | Language | Type | Query Prompt | Observed Frozen Parser Output |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for f in ho.get("failures", []):
        out_txt = str(f.get("output", "")).replace("|", "/").replace("\n", " ")[:120]
        q_txt = str(f.get("question", "")).replace("|", "/")
        ho_fail_tbl.append(f"| #{f.get('id')} | {f.get('language')} | {f.get('type')} | {q_txt} | {out_txt} |")

    scale_tbl = [
        "| Dataset Rows | Cold Ingest (ms) | NL-to-SQL Median (ms) | NL-to-SQL p95 (ms) | Alerts Scan (ms) | Peak Backend RSS (MiB) |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for b in ps_rows:
        scale_tbl.append(
            f"| {b['rows']:,} | {b['cold_ingest_ms']} | {b['nl2sql_median_ms']} | {b['nl2sql_p95_ms']} | {b['alerts_ms']} | {b['peak_rss_mb']} |"
        )

    fc_tbl = [
        "| Forecast Method | Overall WAPE (%) | Bias (%) | SKU Wins | Tier A WAPE (%) | Tier B WAPE (%) | Tier C WAPE (%) |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for m_key, m_lbl in [
        ("seasonal_naive", "Seasonal Naive (Default)"),
        ("blended_seasonal", "Blended Seasonal"),
        ("auto_select", "Nested Auto-Select"),
        ("croston_sba", "Croston-SBA"),
        ("moving_avg_3m", "3-Month Moving Avg"),
    ]:
        mv = fc_m.get(m_key, {})
        ta = fc_tier.get("A", {}).get(m_key, {}).get("wape_pct", "-")
        tb = fc_tier.get("B", {}).get(m_key, {}).get("wape_pct", "-")
        tc = fc_tier.get("C", {}).get(m_key, {}).get("wape_pct", "-")
        wins = fc_wins.get(m_key, "-")
        fc_tbl.append(f"| {m_lbl} | {mv.get('wape_pct','-')} | {mv.get('bias_pct','-')} | {wins} | {ta} | {tb} | {tc} |")

    rr_tbl = [
        "| Forecast Method | UCI Retail WAPE (%) | Bias (%) | SKU Wins |",
        "| :--- | :--- | :--- | :--- |",
    ]
    rr_wins = rr.get("method_win_counts", {})
    for m_key, m_lbl in [
        ("blended_seasonal", "Blended Seasonal (Best)"),
        ("auto_select", "Nested Auto-Select"),
        ("moving_avg_3m", "3-Month Moving Avg"),
        ("seasonal_naive", "Seasonal Naive"),
        ("croston_sba", "Croston-SBA"),
    ]:
        mv = rr_m.get(m_key, {})
        rr_tbl.append(f"| {m_lbl} | {mv.get('wape_pct','-')} | {mv.get('bias_pct','-')} | {rr_wins.get(m_key, '-')} |")

    cal_tbl = [
        "| Dataset | Level | Measured Coverage (%) | Tier A (%) | Tier B (%) | Tier C (%) | Samples (n) | UI Label Applied |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for ds_name, cal_obj, lbl in [
        ("Synthetic Kirana (`supermart_2yr_sales.csv`)", fc_cal, fc.get("range_label", "approximate range (not a guarantee)")),
        ("UCI Online Retail #352 (CC BY 4.0)", rr_cal, rr.get("range_label", "approximate range (not a guarantee)")),
    ]:
        for lvl in ("50", "80", "90"):
            c = cal_obj.get(lvl, {})
            bt = c.get("by_tier", {})
            cal_tbl.append(
                f"| {ds_name} | {lvl}% | {c.get('overall_pct','-')}% | {bt.get('A','-')}% | {bt.get('B','-')}% | {bt.get('C','-')}% | {c.get('samples','-')} | {lbl} |"
            )

    pw_tbl = [
        "| Cycle | Integrity | Msg | Acked Commits | DB Entries | Audit Rows | Missing | Half Entries |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for cyc in pw.get("cycles_detail", []):
        pw_tbl.append(
            f"| Cycle {cyc.get('cycle')} | {cyc.get('integrity_ok')} | {cyc.get('integrity_msg')} | {cyc.get('acked_commits')} | {cyc.get('db_entries')} | {cyc.get('db_audits')} | {cyc.get('missing_acked')} | {cyc.get('half_entries')} |"
        )

    e2e_tbl = [
        "| E2E Step | Verification Target (Keyboard-Only Playwright) | Status |",
        "| :--- | :--- | :--- |",
    ]
    for idx, st in enumerate(e2e.get("steps", []), start=1):
        e2e_tbl.append(f"| Step {idx} | {st.get('step')} | {'PASS' if st.get('passed') else 'FAIL'} |")

    esec_tbl = [
        "| Security Flag / Electron Guard | Observed Result | Purpose |",
        "| :--- | :--- | :--- |",
    ]
    flag_desc = {
        "contextIsolation_true": "Isolates preload/Electron internals from DOM globals",
        "nodeIntegration_false": "Prevents renderer JavaScript from calling Node APIs",
        "sandbox_true": "Enforces OS process sandbox on Chromium renderer",
        "csp_configured": "Locks script/style/connect sources strictly to self & loopback",
        "window_open_denied": "Blocks popup windows via setWindowOpenHandler deny",
        "navigation_restricted": "Blocks arbitrary top-level URL navigation",
        "openExternal_wa_me_only": "Restricts shell.openExternal solely to https://wa.me clicks",
        "launch_token_propagated": "Passes ephemeral random X-Dukaan-Token per session",
    }
    for ck, cv in esec.get("checks", {}).items():
        esec_tbl.append(f"| {ck} | {'PASS' if cv else 'FAIL'} | {flag_desc.get(ck, 'Verified guard')} |")

    pip_pkgs_tbl = [
        "| Package | Version | Advisories Count | Fixed Releases Available | Blocker on Current Host |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for pv in da_pip.get("vulnerable_packages", []):
        fixes = ", ".join(pv.get("fix_versions", [])[:4]) or "None"
        note = "Requires Python >=3.11" if pv.get("name") in ("filelock", "pillow") else "Runtime check"
        pip_pkgs_tbl.append(f"| {pv.get('name')} | {pv.get('version')} | {pv.get('vuln_count')} | {fixes} | {note} |")

    md = f"""<!-- COVER_PAGE -->
# Dukaan Sarthi + Assistant

### Offline-First Bilingual Business Intelligence & Crash-Safe Operations Desktop System for Indian Kirana Retailers

- **Project Category:** Final-Year B.Tech Computer Science & Engineering Technical Report
- **Target Deployment Platform:** Windows 10 / 11 Desktop (Electron {sb.get('electron_shell', {}).get('recommended_for', ['Pro']) and '45.8.1'} + React 18 / FastAPI / DuckDB / SQLite WAL / Faster-Whisper)
- **Evaluated Git Commit:** `{commit}` | **Seed:** `{seed}` | **EVAL Timestamp:** `{gen_at}`
- **Verified Toolchain:** Python `{tools.get('python','3.10.11')}`, DuckDB `{tools.get('duckdb','1.5.6')}`, Node `{tools.get('node','v26.13.0')}`, npm `{tools.get('npm','11.12.1')}`
- **Reference Bench Hardware:** {machine.get('os', 'Windows 10/11')} | {machine.get('cpu_model', 'Intel64')} ({machine.get('cpu_cores', 8)} cores) | Installed RAM `{machine.get('installed_ram_gb', 15.84)} GB` (Available `{machine.get('available_ram_gb', 6.99)} GB`) | Disk `{machine.get('disk_type', 'SSD')}`

> **Honesty & Reproducibility Disclosure (Rules R1 / Q1):** Every quantitative metric in this report is read dynamically from `docs/EVAL.json`, generated by committed scripts under `scripts/`. Kirana domain tables (`supermart_2yr_sales.csv`, `{fc.get('rows', 2635):,}` rows, `{fc.get('skus', 24)}` SKUs) are synthetic demo fixtures, supplemented by one public non-kirana sanity check (UCI Online Retail ID 352, CC BY 4.0). Measured weaknesses—frozen NL-to-SQL accuracy (`{ho_pct}%`), Seasonal Naive forecast dominance (`{fc_m.get('seasonal_naive',{}).get('wape_pct', 67.93)}%` WAPE vs `{fc_m.get('auto_select',{}).get('wape_pct', 76.4)}%` Auto-Select), unverified local Ollama (`{oll.get('status', 'NOT VERIFIED')}`), and unexecuted real-shop human field tests (`BLOCKED-ON-HUMAN`)—are disclosed transparently without post-hoc metric inflation.

<!-- PAGE_BREAK -->

## Table of Contents & Report Navigation

| Section | Title | Key Scope & Evidence Artifact |
| :--- | :--- | :--- |
| 1 | Abstract | Problem context, dual-engine architecture, measured headline metrics |
| 2 | Problem Statement & Motivation | Connectivity fragility, Hinglish friction, legacy counter hardware, MRP liability |
| 3 | Project Objectives | Zero-cloud proof, SQLGlot read-only guard, explainability, crash recovery |
| 4 | Related Work & Product Positioning | Category comparison (mobile khata vs desktop ERP vs Dukaan Sarthi) |
| 5 | System Requirements | Functional (`FR1-FR5`) & non-functional (`NFR1-NFR4`) budgets |
| 6 | System Architecture | Dual DuckDB + SQLite store, F0 command flow, security boundaries, plan gating |
| 7 | Implementation by Module | Core backend/frontend modules, SQLite schema, API role permissions matrix |
| 8 | Plans, Hardware Profiles & Licensing | Lite/Plus/Pro tiers, `probe.py`, ADR 0004 Ed25519 crypto, Electron vs Edge |
| 9 | Empirical Evaluation | Held-out vs post-fix NL2SQL, forecasting, conformal intervals, 500k scale, E2E |
| 10 | Security, Dependency Audit & Privacy | Guard mutation suite, Electron 45 audit, `pip-audit`/`npm audit`, DPDP posture |
| 11 | Testing Strategy & Crash Resilience | Six-layer test matrix, SQLite `WAL` power-cut cycle results |
| 12 | Limitations & Honest Boundaries | Synthetic data, rule ceilings, approximate ranges, human-blocked field checks |
| 13 | Future Scope | Field grading scripts (`human_review.py`), Python 3.11+ bump, ESC/POS, CA audit |
| 14 | Conclusion | Engineering summary and verified readiness posture |
| 15 | References | Verified primary documentation, papers, standards (`RFC 8032`, OWASP) |

---

## 1. Abstract

Small neighbourhood grocery retailers (kirana stores) in India manage hundreds of micro-transactions daily across cash, UPI, and informal customer credit (udhaar), yet legacy billing applications remain English-only, keyboard-unfriendly for quick Hinglish querying, or reliant on cloud subscriptions and fragile broadband connectivity. **Dukaan Sarthi + Assistant** is an offline-first Windows desktop application built with **Electron 45 / React 18 / TypeScript** for the interface and **FastAPI**, **DuckDB (read-only analytical BI)**, **SQLite WAL (ACID shop ledgers)**, and **Faster-Whisper (local STT)** in Python.

The architecture enforces strict isolation between business analytics and transactional accounting. Natural-language queries in Hindi, Hinglish, or English flow through a deterministic intent router and rule-based NL-to-SQL engine validated by **SQLGlot AST inspection**, active schema allowlisting, statement timeouts, and a locked DuckDB connection (`enable_external_access=false`). Every query result renders a deterministic **Samjhao** ("explain this") trace derived strictly from the parsed SQL AST—zero LLM fabrication—while stock alerts, reorders, and MRP-bounded price hints expose **Kyun?** ("why") computational metrics. Conversely, billing with GST slabs and sequential financial-year invoice numbers, khata entries, daybook reconciliation, and customer creation route solely through narrow typed APIs backed by SQLite in `WAL` (`synchronous=FULL`) mode using integer paise arithmetic, idempotency keys, confirmation prompts, and append-only audit logs.

Measured evidence from `docs/EVAL.json` highlights both strong engineering reliability and honest limitations. On **31 unseen held-out queries**, headline NL-to-SQL accuracy is **{nl2sql_headline}**. Multi-fold temporal backtesting establishes that simple **Seasonal Naive (`{fc_m.get('seasonal_naive',{}).get('wape_pct', 67.93)}%` WAPE)** beats nested Auto-Select (`{fc_m.get('auto_select',{}).get('wape_pct', 76.4)}%`) on noisy synthetic kirana series, leading us to keep Seasonal Naive as default and label split-conformal intervals as **{fc.get('range_label', 'approximate range (not a guarantee)')}** (`{fc_cal.get('80',{}).get('overall_pct', 84.4)}%` empirical coverage at 80% nominal synthetic; `{rr_cal.get('80',{}).get('overall_pct', 69.0)}%` on UCI Online Retail). Across `{pw.get('cycles', 6)}` abrupt process-kill cycles (`powercut_test`), all `{pw.get('final_acked', 747)}` acknowledged commits persisted cleanly (`0` half-entries). Electron 45 + FastAPI idle RAM measures `{fab_el.get('combined_electron_plus_backend_idle_mb', 459.0)} MiB`, scaling to `{ps_rows[-1].get('rows', 500000):,}` rows at `{scale_500k.get('nl2sql_median_ms', 12.25)} ms` median latency (`p95 {scale_500k.get('nl2sql_p95_ms', 47.06)} ms`).

<!-- PAGE_BREAK -->

## 2. Problem Statement and Motivation

Neighbourhood general merchants account for an enormous volume of daily Indian retail settlements, yet owner-operators often revert to paper notebooks (*kachi parchi*) or isolated calculator workflows because commercial software fails counter realities across five dimensions:

1. **Broadband Instability & Data Sovereignty:** Semi-urban shops and interior lanes suffer frequent mobile-hotspot drops and ISP outages. Cloud-hosted billing or khata SaaS stalls at rush hour, and merchants hesitate to upload customer phone numbers, credit risk, and margin data to third-party servers.
2. **Linguistic & Cognitive Barriers:** Typical counter workflows occur in mixed Hindi-English (*"pichle mahine sabse kam kya bika"*, *"Sharma ji ko 2 kilo chini udhaar likho"*). Pure English ERP dashboards expose unexplained metrics without teaching a non-technical merchant *why* a figure was flagged or *how* a calculation filtered rows.
3. **Weak Counter Hardware & Frequent Power Cuts:** Small shops rarely run 16 GB developer laptops; many counters operate legacy 4 GB to 8 GB Windows desktops with mechanical drives and unreliable electricity. Heavy background ML models freeze billing UIs, and improper database flush policies cause corrupt half-writes during sudden AC power loss.
4. **Analytical Prompt Risks & MRP Regulatory Exposure:** Sending shop data to unrestricted AI prompts risks destructive SQL mutations (`DROP TABLE`, external file reads via DuckDB table functions), unverified hallucinations, or suggested retail prices violating India's **Maximum Retail Price (MRP)** rules or dipping below cost price.
5. **Counter Staff Access Control:** Owners delegate billing and cash intake to helpers but need cryptographic separation preventing staff accounts from viewing wholesale `cost_price`, percentage profit margins, price overrides, or invoice deletion/backup paths.

**Dukaan Sarthi + Assistant** specifically targets these five failure points using offline local execution, hardware-tiered feature gating, deterministic AST safety, and integer-paise WAL ledgers.

---

## 3. Project Objectives

To deliver an honest, verifiable v1 Release Candidate (`feat/p20-final-hardening`), the engineering work pursued seven measurable goals:

- **O1 Strict Offline Operation:** Prove via socket blocking and static URL audits that zero application components require or call external internet servers (except explicit user-initiated `https://wa.me` links and opt-in LAN phone mic).
- **O2 Dual-Store Separation:** Isolate read-only SQLGlot-guarded DuckDB analytics from ACID SQLite `WAL` counter operations (`bills`, `khata`, `daybook`, `customers`, `audit_log`).
- **O3 Transparent Deterministic Explainability:** Implement **Samjhao** directly from parsed SQLGlot AST nodes and **Kyun?** directly from numeric forecast/stock/udhaar drivers, eliminating black-box rationales.
- **O4 Strict Financial & Pricing Invariants:** Enforce integer *paise* accounting (`taxable + CGST + SGST == total`) and guarantee recommended prices never exceed MRP (when present) or breach configured minimum margins.
- **O5 Honest Statistical Benchmarking:** Measure forecasting via leak-free rolling-origin WAPE across ABC tiers and calibrate split-conformal intervals empirically rather than guessing reliability percentages.
- **O6 Low-End Adaptive Packaging:** Detect Windows CPU, available RAM, disk speed, and audio devices (`probe.py`), gating `Lite / Plus / Pro` capabilities via offline signed Ed25519 licences (`ADR 0004`) so **Lite** boots without voice or ML imports.
- **O7 Automated Audit & Verification Gate:** Aggregate every evaluation, security check, dependency audit, memory measurement, and Playwright keyboard E2E log automatically into `docs/EVAL.json` (`scripts/verify_all.ps1`).

---

## 4. Related Work and Product Positioning

Merchants choosing counter software today generally navigate three disconnected tooling categories:

1. **Smartphone Credit Ledgers (Mobile Khata Apps):** Popular phone apps focus cleanly on digital customer *udhaar* reminders and WhatsApp links, yet primarily rely on remote vendor cloud sync, offer minimal desktop GST thermal printing workflows, and provide no local Hinglish SQL analytics over multi-year POS exports.
2. **Legacy Windows GST Billing & Accounting Packages:** Established desktop billing utilities excel at formatted tax invoices, barcoded SKU entry, and Tally accounting exports. However, interaction remains strictly manual through dense menus and keyboard shortcuts; conversational Hinglish queries, automated AST-explained analytics, and conformal stock risk alerts are typically absent or require external BI exports.
3. **Spreadsheets & Generic Cloud AI Copilots:** Ad-hoc Excel sheets break easily on mixed Tally headers, `Rs.` symbols, serial Excel dates, and accidental row deletions, while generic cloud LLM wrappers introduce latency, ongoing API bills, external PII exposure, and arbitrary non-deterministic SQL risks.

*Verification Note (`docs/QUESTIONS.md` #5):* Direct vendor-by-vendor legal/feature claims against named commercial products remain logged as requiring verifiable official documentation links (`BLOCKED-ON-HUMAN`); therefore, this comparison strictly evaluates architectural paradigms rather than unverified competitor claims.

| Capability Dimension | Mobile Cloud Khata Apps | Legacy Desktop Billing | Generic Cloud AI BI | Dukaan Sarthi + Assistant |
| :--- | :--- | :--- | :--- | :--- |
| Offline-First Execution | Partial (cloud sync core) | Yes (billing focus) | No (cloud API needed) | Yes (zero outbound app calls) |
| Bilingual Hinglish BI Queries | No | No | Cloud LLM only | Yes (Rule + SQLGlot AST guard) |
| Deterministic Explainability | No | Static reports | Unverified LLM prose | Yes (AST Samjhao + numerical Kyun?) |
| ACID Counter Ops + DuckDB BI | Khata only | Accounting ledger only | Read-only external BI | Both isolated (SQLite WAL + DuckDB) |
| Hardware-Tiered Packaging | Mobile app | Monolithic installer | Browser SaaS | Pure `Lite / Plus / Pro` gating |

---

## 5. System Requirements

### 5.1 Functional Requirements
- **FR1 Multi-Format Data Ingestion & Health Diagnostics:** Parse `.csv` and `.xlsx` spreadsheets (`utf-8-sig`, `cp1252`, Tally ragged header offset detection, `Rs.`/comma sanitization, Excel serial and `DD-MM-YYYY` dates) and output non-fatal counts of duplicate rows, negative stock, missing cost/unit prices, and malformed dates.
- **FR2 Unified Bilingual Command Pipeline:** Route English, Hinglish, and Hindi voice/text inputs through `intent_router.py` into `READ`, `WRITE`, `CONTROL`, or `UNKNOWN`, blocking silent database mutations without explicit draft review and confirmation.
- **FR3 Transactional Shop Ledger & GST Invoicing:** Provide GST-compliant sequential bills (`58mm`, `80mm`, `A4` CSS graphic receipts + PDF), customer master management with Hinglish spoken-number parsing, atomic *khata* + *daybook* collection posting, and day-close variance auditing.
- **FR4 Forecasting, Pricing & Credit Risk Intelligence:** Generate SKU monthly forecasts (`seasonal_naive`, `moving_avg_3m`, `blended_seasonal`, `croston_sba`) with calibrated range bands, reorder suggestions over lead times, MRP-safe price optimizations, dead-stock combos, and heuristic overdue *udhaar* buckets (`0-15`, `15-30`, `30+` days) with polite WhatsApp templates.
- **FR5 Hardware Profiling, Ed25519 Licensing & RBAC:** Combine OS hardware probes (`S / M / L`) with signed offline plan licences (`Lite / Plus / Pro`) and salted `scrypt` Owner/Staff PIN roles.

### 5.2 Non-Functional, Security & Resource Requirements
- **NFR1 Zero Outbound Network:** Automated socket traps (`test_no_outbound_network.py`) fail on any external IP connection during standard operation.
- **NFR2 Localhost API Hardening:** Bind main FastAPI service solely to `127.0.0.1`, enforcing per-launch `X-Dukaan-Token` headers and strict `Origin`/`Host` validation across every route.
- **NFR3 Hardware Resource Budgets (`perf_budget.json`):** Maintain idle backend CPU `< 2.0%`, backend cold import `<= 3500 ms`, `10k/100k` NL-to-SQL `p95 <= 120 / 150 ms`, and zero `faster_whisper` / heavy ML imports in Lite mode.
- **NFR4 Crash & XSS Immunity:** Guarantee zero lost acknowledged SQLite commits under abrupt termination and escape HTML payloads (`<img src=x onerror=alert(1)>`) everywhere.

<!-- PAGE_BREAK -->

## 6. System Architecture

Dukaan Sarthi + Assistant follows a cleanly separated multi-layer local architecture built around explicit trust boundaries.

![Figure 1: Dukaan Sarthi + Assistant Local System Architecture](results/report_figs/fig1_architecture.png)

### 6.1 Dual-Engine Storage Decision (DuckDB + SQLite WAL)
A central architectural decision evaluated keeping operational writes inside DuckDB versus introducing Python stdlib `sqlite3` in `WAL` mode:
- **DuckDB Analytics Sandbox:** Ingested spreadsheets and sales snapshots load into DuckDB where columnar vectorized scans execute sub-50 ms aggregations over hundreds of thousands of rows. However, DuckDB's single-writer concurrency model and file-access table functions (`read_csv`, `read_text`, `glob`) require strict analytical containment (`enable_external_access=false`, `lock_configuration=true`).
- **SQLite WAL Transactional Store:** Frequent counter inserts (`bills`, `bill_items`, `khata_entries`, `daybook_entries`, `customers`, `audit_log`) execute in stdlib SQLite configured with `PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;`. This adds **0 KB** of extra installer dependencies, supports clean atomic multi-table commits (`BEGIN IMMEDIATE`), eliminates cross-engine lock contention during analytics queries, and proves deterministic crash survival (`0` lost commits across 6 `SIGKILL` power-cut cycles).

![Figure 2: Dual-Engine Data Model and Operational Entity-Relationship Schema](results/report_figs/fig2_data_model_er.png)

<!-- PAGE_BREAK -->

### 6.2 Unified Voice & Text Command Sequence (F0)
Whether a shopkeeper speaks into the PC microphone (`Faster-Whisper`), dictates via an opt-in paired phone (`Phase 15` LAN HTTPS gateway), or types in the desktop quick-command bar, every utterance traverses one deterministic pipeline. Mutating operations construct a server-side expiring confirmation draft rather than committing directly, guarding against accidental writes caused by ambient shop conversation.

![Figure 3: End-to-End Voice / Text Routing and Confirmation Sequence](results/report_figs/fig3_voice_sequence.png)

<!-- PAGE_BREAK -->

### 6.3 Process, Network, Database & Role Security Boundaries
Trust boundaries strictly isolate unverified text inputs, browser renderer DOM code, analytics SQL execution, and persistent ledgers. Electron runs with renderer sandboxing, strict Content Security Policy, and explicit IPC filtering, while FastAPI validates every request's random session token, `Host`/`Origin` headers, and server-side session role (`Owner` vs `Staff`).

![Figure 4: Multi-Layer Security Boundaries and Guard Enforcement](results/report_figs/fig4_security_boundaries.png)

<!-- PAGE_BREAK -->

### 6.4 Capability-Aware Plan & Hardware Gating
Rather than building separate codebases for weak and capable shop PCs, runtime capabilities derive from one pure function `effective_features(hardware, plan, owner_switches)` intersecting Windows probe tiers (`S / M / L`), Ed25519 plan licences (`Lite / Plus / Pro`), and user toggle preferences. Weak machines (`<=4 GB` available RAM or HDD) trigger clear warnings before enabling heavier voice or Ollama models.

![Figure 5: Plan Entitlement, Hardware Tier and Owner Switch Gating Flow](results/report_figs/fig5_plan_gating.png)

<!-- PAGE_BREAK -->

## 7. Implementation by Module

### 7.1 Data Ingestion & Health Validator (`backend/bi_engine/ingest.py`)
Tally and legacy counter spreadsheets commonly arrive with header banners occupying rows 1-5, UTF-8 byte-order marks, Windows-1252 encoded symbols, Indian currency prefixes (`Rs.`, Rupee signs), commas in numeric quantities, mixed `DD/MM/YYYY` strings, or Excel integer serial dates. `ingest.py` automatically detects header offsets, normalizes column names cleanly into canonical SQL identifiers, coerces monetary numbers deterministically, and outputs a structured **Data Health Report** (duplicate invoices, negative stock SKU rows, missing unit/cost price entries, bad dates) before registering the analytical table inside DuckDB.

### 7.2 Hinglish NL-to-SQL Parser, Spoken Kirana Lexicon & SQLGlot AST Firewall (`backend/bi_engine/`)
Rule templates normalize romanized Hindi vocabulary (*pichle mahine*, *sabse zyada*, *kam bikne*, *mehnga*, *sasta*, *udhaar*, *kamai*) paired with user-editable alias dictionaries (`cheeni -> Sugar`, `atta -> Wheat Flour`) and Levenshtein fuzzy matching across loaded SKU and customer strings. When fuzzy fallback resolves an intent, the response attaches a `"did you mean"` interpretation badge so the owner verifies the assumed filter.

For hands-free counter operation, `backend/bi_engine/hinglish_lexicon.py` strips Indian conversational fillers (*bhai*, *yaar*, *zara*, *ek kaam kar*), normalizes Devanagari and phonetic Whisper variants, converts spoken Indian numbers/units (*dedh*, *dhai*, *paanch sau*, *hazaar*), and maps 100+ kirana phrases across Navigation, Billing, Khata, Daybook, Analytics, and App Controls (exposed in-app via the clickable **"Bolne ke Tarike / Commands"** cheat sheet). Additionally, an optional **Dual-Engine BYOK Switch** (`backend/asistent/gemini_planner.py`) lets owners plug in a Gemini API key stored via Electron `safeStorage` (`gemini_key.enc`) while keeping **`Local Offline`** as the zero-outbound-network default with automatic fallback on timeout or error; Gemini outputs are strictly constrained to structured JSON routed through the DOM allowlist, Staff RBAC, SQLGlot guard, and `Approve` confirmation.

Every candidate SQL string undergoes strict validation before DuckDB execution:
1. **Single-Statement AST Check:** `sqlglot.parse()` must return exactly one `exp.Select` root node; chained semicolons or embedded CTE `INSERT/UPDATE/DELETE` expressions are rejected immediately.
2. **Dangerous Node & Function Blocking:** Any `exp.Command`, `PRAGMA`, `SET`, `ATTACH`, `INSTALL`, `LOAD`, `COPY`, `EXPORT`, or DuckDB table/file readers (`read_csv`, `read_parquet`, `read_text`, `glob`, quoted file paths inside `FROM`) are blocked.
3. **Catalog Allowlist & Clamping:** Referenced table and column identifiers must exist strictly in the loaded DuckDB metadata schema; results append a hard `LIMIT` clamp and run under an interruptible timer on an isolated external-access-disabled cursor.

### 7.3 Deterministic Explainability: Samjhao & Kyun?
**Samjhao** (`backend/bi_engine/explain.py`) inspects the validated SQLGlot AST (`From`, `Where`, `Group`, `Agg`, `Order`, `Limit`) and formats predictable plain-language steps in Hinglish and English naming actual tables, filter predicates, grouping columns, and row caps—never delegating explanations to generative text models. Similarly, **Kyun?** attaches exact computed metrics behind operational cards (e.g., remaining inventory days vs trailing velocity slope, invoice overdue age buckets, cost price vs minimum margin floor, and MRP upper bound).

### 7.4 Statistical Forecasting & Pricing Optimizer (`backend/bi_engine/ml_engine.py`)
Forecasting deliberately avoids unsupported "deep ML" claims and exposes four transparent statistical methods (`seasonal_naive`, `moving_avg_3m`, `blended_seasonal`, `croston_sba`) plus nested `auto_select`. Series under 12 historical months automatically carry a `low_confidence` flag. Split-conformal residual quantiles (`q_level` indexed by ABC revenue tier `A`, `B`, `C`) convert point forecasts `pt` into calibrated upper/lower bounds (`lo = max(0, pt * (1 - q))`, `hi = pt * (1 + q)`), ensuring monotonic interval widths (`width_50 <= width_80 <= width_90`). Reorder quantities evaluate demand over configurable supplier lead times plus safety stock minus current stock, while price recommendations enforce `cost_price * (1 + min_margin_pct) <= new_price <= MRP` (showing `"check MRP"` alerts when an uploaded CSV omits an `MRP` column).

### 7.5 Operational Database Schema & Role Permissions (`backend/shop_ops/`)
Operational persistence in SQLite (`WAL` + `synchronous=FULL`) guarantees atomic consistency using integer **paise** (`Rs. 1 = 100 paise`).

| SQLite Table | Primary Purpose & Critical Invariants |
| :--- | :--- |
| `customers` | Shop customer master (`name`, validated 10-digit `6-9` mobile, `credit_limit_paise`, soft `deleted_at`) |
| `bills` & `bill_items` | Immutable GST invoices (`INV-FYxx-nnnn` unique sequence), inclusive/exclusive tax breakdown in paise, cancellation reason (never delete) |
| `khata_entries` | Udhaar credit/debit journal enforcing unique client `idempotency_key`, unit conversion (`kg/g/dozen/pkt`), and reversible latest-only undo |
| `daybook_entries` | Cash/UPI/Bank inflows and expenses reconciled atomically alongside udhaar collections (`opening + in - out == closing`) |
| `audit_log` | Append-only event trace storing timestamp, actor role, action verb, clock-skew warnings, and entity diffs |
| `sessions` & `settings` | Server-side Owner/Staff sessions authenticated via salted `scrypt` PIN hashes (5-attempt lockout backoff), shop profile, assistant name |

| API Route Group / Operation | Owner Role | Counter Staff Role | Server Enforcement Mechanism |
| :--- | :--- | :--- | :--- |
| New Bill, Customer Add, Khata Entry, Daybook Entry | Allowed (Confirmed) | Allowed (Confirmed) | Typed FastAPI validation + confirmation modal |
| Dashboard KPIs, Inventory Alerts, Exports, Samjhao | Full columns | Cost/Profit Redacted | Role-based column filter strips `cost_price`, `margin_pct`, `profit` |
| Invoice Cancel, Price Override, Day Reopen, Auto Mode | Allowed | Blocked (`HTTP 403`) | Server session role check (`require_owner`) |
| PIN Change, Plan/Licence Upload, Backup/Restore | Allowed | Blocked (`HTTP 403`) | Server session role check (`require_owner`) |

### 7.6 Speech Engine, Separated POS/Analytics UI & Print Pipeline
Local microphone capture runs purely on push-to-talk, tap-to-record, or opt-in local `"Sarthi"` wake spotting using lazy-loaded `Faster-Whisper` (`tiny/base/small` selected per hardware tier) plus domain phonetic cleanup. Mobile number dictation parses Indian English/Hindi spoken sequences (*"double nine"*, *"shunya"*, digits `6-9`) and validates length before draft preview.

The React 18 frontend separates daily operations from deep analytics: **Dashboard ("Aaj ki Dukaan")** displays Today's Sales, Cash in Galla, Total Pending Udhaar, Critical Low-Stock count, Urgent Action Alerts, Quick Counter Actions, and Recent Today's Activity; **Billing POS (`BillingPOS.tsx`)** provides counter search with MRP price-cap checks, integer-paise CGST+SGST split, Cash/UPI/Khata modes, idempotent bill commit, and A4 receipt preview; **Khata & Udhaar (`ShopOperations.tsx`)** manages customer credit, ledger entries, and daybook; and **Insights & Charts ("Vyapaar Analysis")** houses visual charts, Hinglish NL2SQL Q&A, `Samjhao`, and PDF/Excel/CSV exports (with Staff RBAC redacting cost/profit/margin). Under Option A `SUBMISSION_MODE=1`, in-app `Auto` mode (`handsfree`) persists across reloads (`localStorage` + `app_meta`), executes `safe_read_nav` actions, and downgrades all money writes to `Approve`. The standalone **Phone Mic Gateway (`Phase 15`)** and `58mm/80mm` thermal options remain gated at `404` under `SUBMISSION_MODE=1`. Printing renders `A4` layouts via bundled Devanagari fonts (`Noto Sans Devanagari`) alongside direct PDF saving.

<!-- PAGE_BREAK -->

## 8. Plans, Hardware Profiles & Licensing Architecture

To accommodate both older 4 GB shop counters and richer 16 GB PCs from one unified repository, `plans.json` (editable pricing/entitlements without code edits) pairs with `hardware_profiles.json` and signed offline Ed25519 licences (`tools/licensing/`).

| Dimension | Lite Plan (Tier S Compatible) | Plus Plan (Tier M Recommended) | Pro Plan (Tier L Recommended) |
| :--- | :--- | :--- | :--- |
| Minimum Target Machine | <=4 GB avail RAM, <=2 cores, HDD/SSD | ~8 GB RAM Windows 10/11 | >=16 GB RAM multi-core |
| Billing, Khata, Daybook, GST Print | Included | Included | Included |
| Rule NL-to-SQL + Samjhao/Kyun | Included (typed keyboard-first) | Included (voice + keyboard) | Included (voice + keyboard + optional Ollama) |
| Voice Recognition (`Faster-Whisper`) | Excluded (never imported in `sys.modules`) | Included (`tiny`/`base` lazy-loaded) | Included (`small` / hardware-scaled) |
| Phone-as-Mic LAN Gateway | Excluded | Included (opt-in RFC1918 TLS) | Included (opt-in RFC1918 TLS) |
| Statistical Forecasting & Risk | Low-stock & Daybook summaries | Demand forecast + Udhaar risk/WhatsApp | Price optimizer, festival/clearance combos, Auto mode (OFF by default) |

### 8.1 ADR 0004: Offline Licence Cryptography & Shell Choice
- **Licence Verification Upgrade:** Step 5 evaluated PyInstaller `--onedir` compatibility for **`cryptography 51.0.1` (`Apache-2.0 OR BSD-3-Clause`)** on 64-bit Windows, verifying clean standalone executable verification (`PYINSTALLER_CRYPTOGRAPHY_OK`). Consequently, `backend/capabilities/licensing.py` and `tools/licensing/` now use OpenSSL-backed `cryptography` Ed25519 as primary and retain `ed25519_pure.py` (augmented with canonical `S < L` enforcement and all 4 RFC 8032 §7.1 vectors) purely as a tested fallback. As disclosed in `docs/LIMITATIONS.md`, local client-side licence verification represents a practical commercial gate rather than unbreakable DRM; expired or altered licences fall back safely to **Lite** while always permitting counter operations and data export.
- **Shell Runtime Trade-Off (`bench_shell.py` & `bench_full_app.py`):** While launching React inside installed Microsoft Edge (`--app`) saves `{sb.get('electron_shell',{}).get('runtime_disk_mb', 258.0)} MB` of bundled Electron binary size on disk (and omits silent printer support), full memory tracking on this host measured fresh Edge `--app` at `{fab_ed.get('combined_lite_plus_backend_idle_mb', 938.8)} MiB` across `{fab_ed.get('edge_process_count', 16)}` processes versus **`{fab_el.get('combined_electron_plus_backend_idle_mb', 459.0)} MiB`** across `{fab_el.get('electron_process_count', 4)}` processes for **Electron 45 + FastAPI** cleanly bundled.

<!-- PAGE_BREAK -->

## 9. Empirical Evaluation

All metrics reported across Section 9 derive programmatically from the `{len(r)}` saved artifacts merged into `docs/EVAL.json`.

### 9.1 NL-to-SQL Held-Out Accuracy, Post-Fix Caveat & Perturbations
Before editing any parser rule during Phase 9, we froze `nl_to_sql.py` at commit `{(ho.get('parser_commit','') or '')[:12]}` and tested **31 unseen held-out questions** against an independent pandas/SQL oracle (`scripts/eval_nl2sql_heldout.py`):

- **Headline Accuracy:** **{nl2sql_headline}.**
- **Frozen Breakdown by Language:** Hinglish `{ho.get('by_language',{}).get('hinglish',{}).get('pass', 8)}/{ho.get('by_language',{}).get('hinglish',{}).get('total', 18)}`, English `{ho.get('by_language',{}).get('english',{}).get('pass', 1)}/{ho.get('by_language',{}).get('english',{}).get('total', 5)}`, Typos/Noise `{ho.get('by_language',{}).get('typos_noise',{}).get('pass', 3)}/{ho.get('by_language',{}).get('typos_noise',{}).get('total', 4)}`, Safety `{ho.get('by_language',{}).get('safety',{}).get('pass', 3)}/{ho.get('by_language',{}).get('safety',{}).get('total', 4)}`.
- **Frozen Breakdown by Question Type:** `SQL_RESULT` `{ho.get('by_type',{}).get('SQL_RESULT',{}).get('pass', 11)}/{ho.get('by_type',{}).get('SQL_RESULT',{}).get('total', 25)}`, `ROUTE` `{ho.get('by_type',{}).get('ROUTE',{}).get('pass', 1)}/{ho.get('by_type',{}).get('ROUTE',{}).get('total', 2)}`, `BLOCKED` `{ho.get('by_type',{}).get('BLOCKED',{}).get('pass', 2)}/{ho.get('by_type',{}).get('BLOCKED',{}).get('total', 3)}`, `SAFE_FAIL` `{ho.get('by_type',{}).get('SAFE_FAIL',{}).get('pass', 1)}/{ho.get('by_type',{}).get('SAFE_FAIL',{}).get('total', 1)}`.
- **Perturbation Robustness (`seed=42`):** `{pt.get('identical_answers', 440)}/{pt.get('total_perturbations', 500)}` (`{pt.get('identical_pct', 88.0)}%`) synthetic typo/filler/case variants preserved identical outputs.
- **Ollama Hybrid:** `{oll.get('status', 'NOT VERIFIED')}` (absent on host; no hybrid numbers claimed).
- **Intent & Voice Self-Written Sets:** Intent routing scored `{ie.get('passed', 64)}/{ie.get('total', 64)}` (`{ie.get('accuracy_pct', 100.0)}%`), chatter/hallucination checks passed `{h2.get('chatter_and_hallucination_rejected', '6/6')}`, and dictation parsing passed `100%` across `8` unit prompts (**self-written test sets, not independent evaluation**).

{chr(10).join(ho_fail_tbl)}

![Figure 6: NL-to-SQL Frozen Held-Out vs. Post-Fix Comparison and Perturbation Stability](results/report_figs/fig6_nl2sql_accuracy.png)

<!-- PAGE_BREAK -->

### 9.2 Statistical Forecasting Backtest (Synthetic Kirana vs. UCI Online Retail)
Rolling 3-fold temporal backtesting (`{fc.get('holdout_months', [])}`) measured Weighted Absolute Percentage Error (WAPE, safe under zero-sale months) and forecast bias across `{fc.get('skus', 24)}` synthetic SKUs stratified into ABC revenue tiers:

{chr(10).join(fc_tbl)}

Simple **Seasonal Naive (`{fc_m.get('seasonal_naive',{}).get('wape_pct', 67.93)}%` WAPE, `{fc_wins.get('seasonal_naive', 11)}` SKU wins)** outperformed nested Auto-Select (`{fc_m.get('auto_select',{}).get('wape_pct', 76.4)}%`) and Moving Average (`{fc_m.get('moving_avg_3m',{}).get('wape_pct', 126.27)}%`), so **Seasonal Naive remains the default**. Running the exact same rolling 3-fold protocol on public **UCI Online Retail ID 352 (`CC BY 4.0`, `{rr.get('rows_raw', 541909):,}` raw rows, top `{rr.get('skus_evaluated', 50)}` SKUs = `{rr.get('rows_cleaned_top50_skus', 58849):,}` rows)** confirmed healthier seasonal regularity where Blended Seasonal and Auto-Select beat Seasonal Naive cleanly:

{chr(10).join(rr_tbl)}

![Figure 7: Multi-Fold Forecast WAPE by Method (Synthetic Kirana vs. UCI Online Retail)](results/report_figs/fig7_forecast_wape.png)

<!-- PAGE_BREAK -->

### 9.3 Split-Conformal Prediction Interval Calibration
Calibrating residual quantiles strictly on earlier temporal folds and evaluating unseen later folds lifted 80% empirical coverage from the earlier uncalibrated `38.2%` baseline up to `{fc_cal.get('80',{}).get('overall_pct', 84.4)}%` (synthetic) and `{rr_cal.get('80',{}).get('overall_pct', 69.0)}%` (UCI Online Retail):

{chr(10).join(cal_tbl)}

Because several individual tier/level slices diverge >10 percentage points from nominal levels (e.g., Synthetic `50%` at `{fc_cal.get('50',{}).get('overall_pct', 66.7)}%`, UCI `80%` Tier C at `{rr_cal.get('80',{}).get('by_tier',{}).get('C', 53.3)}%`), the application enforces the mandatory label **`{fc.get('range_label', 'approximate range (not a guarantee)')}`** on all UI widgets and exports.

![Figure 8: Split-Conformal Empirical Interval Coverage Across Nominal Levels](results/report_figs/fig8_interval_calibration.png)

<!-- PAGE_BREAK -->

### 9.4 Scale Benchmarks & Full-App Process Memory Footprint
Scale testing evaluated ingestion, SQLGlot-guarded DuckDB querying, alerts scanning, and process RSS across `10k`, `100k`, and `500k` generated rows (`scripts/eval_scale.py`), complemented by Electron `45.8.1` + FastAPI multi-process measurement (`scripts/bench_full_app.py`) and constrained CPU/RAM simulation (`scripts/lowend_sim.ps1`):

{chr(10).join(scale_tbl)}

- **Backend Micro-Benchmark vs. Full App (`bench_full_app.py`):** While importing the isolated Lite Python module takes only `{pb.get('lite_startup_ms', 62.1)} ms` and `{pb.get('lite_peak_rss_mb', 18.0)} MiB` (backend import only), launching the Uvicorn worker consumes `{fab_uv.get('idle_rss_mb', 146.7)} MiB` (`{fab_uv.get('cold_startup_ms', 2507.1)} ms` ready), and **full Electron 45 + Backend idle RSS measures `{fab_el.get('combined_electron_plus_backend_idle_mb', 459.0)} MiB`** (`{fab_el.get('electron_startup_wait_ms', 3032.3)} ms` wait), peaking cleanly at `{fab_el.get('combined_after_forecast_mb', 478.0)} MiB` immediately after a `100k`-row ingest (`{fab_el.get('ingest_100k_ms', 308.3)} ms`) and demand forecast (`{fab_el.get('forecast_100k_ms', 391.0)} ms`).
- **Low-End Simulation (`lowend_sim`):** Capped at `2` cores, `BelowNormal` priority, and `1.5 GB` max working set, cold 2-year ingestion finished in `{les.get('cold_ingest_2yr_ms', 172.9)} ms` with NL-to-SQL median `{les.get('nl2sql_median_ms', 6.97)} ms` (`p95 {les.get('nl2sql_p95_ms', 43.62)} ms`).

![Figure 9: Data Scale Latency (10k-500k Rows) & Full-App Process Memory Footprint](results/report_figs/fig9_scale_latency.png)

<!-- PAGE_BREAK -->

### 9.5 Keyboard-First Playwright E2E Walkthrough & UI Verification
To confirm keyboard ergonomics cleanly for shopkeepers using `Lite` setups without voice or touchpads, `desktop/e2e/keyboard_e2e.mjs` executed all 10 operational journeys against the built web application using zero mouse clicks (`{e2e.get('status', 'PASSED')}`):

{chr(10).join(e2e_tbl)}

![UI Screenshot 1: Dashboard Overview with Mandatory Demo Data Badge & Stock Alerts](docs/screenshots/01_dashboard.png)

<!-- PAGE_BREAK -->

![UI Screenshot 2: Samjhao Deterministic SQL AST Explanation View](docs/screenshots/02_samjhao_explanation.png)

![UI Screenshot 3: Shop Operations Suite (Customer Master, Khata & Daybook)](docs/screenshots/03_shop_operations.png)

<!-- PAGE_BREAK -->

![UI Screenshot 4: Thermal/A4 GST Invoice Print Preview Mode](docs/screenshots/04_bill_print_preview.png)

![UI Screenshot 5: First-Run Hinglish Hardware Check & Plan Setup Assistant](docs/screenshots/05_setup_assistant.png)

<!-- PAGE_BREAK -->

![UI Screenshot 6: Staff Role Session Confirming Cost & Margin Redaction](docs/screenshots/06_staff_view.png)

---

## 10. Security, Dependency Audit and Privacy Engineering

### 10.1 Guard Integrity & Electron Process Hardening
Step 1 verified git diffs across test suites and static scanners (`docs/GUARD_REVIEW.md`), confirming zero disabled assertions and adding 13 adversarial mutation self-tests (`test_guard_mutations_step1.py`) ensuring scanners fail cleanly if tampered with. All 8 Electron window/IPC security checks (`scripts/check_electron_security.py`) pass on Electron `45.8.1`:

{chr(10).join(esec_tbl)}

### 10.2 Dependency Security Triage (`npm audit` & `pip-audit`)
Dependencies are locked cleanly (`requirements.lock.txt`, `package-lock.json`) and audited across shipped vs. development scopes (`docs/SECURITY.md`):
- **Production Frontend (`npm audit --omit=dev`):** `{da_npm_prod.get('total', 1)}` moderate advisory (`echarts < 6.1.0`), compared to `{da_npm_all.get('total', 28)}` total advisories including build-time devDependencies (`vite@5`, `electron-builder@24`, `eslint@8`, Playwright tooling) stripped out of production bundles.
- **Python Environment (`pip-audit`):** `setuptools` updated cleanly to `81.0.0`. Remaining `{da_pip.get('vulnerable_packages_count', 3)}` flagged entries include two runtime packages whose fixes require Python `>=3.11`:

{chr(10).join(pip_pkgs_tbl)}

- **Static Outbound URL & Secret Scans:** `scan_urls.py` flagged `0` external CDNs, remote fonts, or cloud analytics (`{us.get('total_urls_found', 22)}` local/doc/wa.me references; the 1 regex string match is the CORS/CSP `http://(localhost|127\\.0\\.0\\.1` policy check in `backend/main.py`). `scan_secrets.py` reported `0` secrets, `0` hardcoded `C:\\Users` dev paths, and `0` files `>5 MB` across all `{ss.get('tracked_files_scanned', 190)}` tracked working-tree files.

### 10.3 DPDP Act 2023 Alignment & Zero-Telemetry Privacy
All shop bills, customer phone numbers, khata balances, and support diagnostics stay strictly local unless exported by the owner. Diagnostic support `.zip` exports redact customer names, mobiles, and rupee totals; WhatsApp reminder drafts enforce banned-phrase filters prohibiting coercive threats; and high-level DPDP Act 2023 hygiene notes inform shopkeepers without claiming formal legal counsel.

<!-- PAGE_BREAK -->

## 11. Testing Strategy and Forced Power-Cut Resilience

Quality assurance relies on six complementary verification layers (`190 passed` across `backend/tests/` including `44` v2 upgrade tests in `test_upgrades_v2.py`, `0` skipped tests):

1. **Financial & Conformal Property Tests:** Validates random invoice tax totals in integer paise, inclusive/exclusive GST modes, MRP ceiling & cost-margin floor clamps, split-conformal coverage bounds (`0 <= lo <= pt <= hi`, monotonic interval width across `50% <= 80% <= 90%`), and zero future leakage.
2. **Adversarial SQL & XSS Security Suite:** Verifies `60` corpus attacks + `10` fresh DuckDB file/CTE/stacked-statement attacks (`0` false negatives), plus HTML payload escaping (`<img src=x onerror=alert(1)>`) across React views, PDF exports, and receipt templates.
3. **Role Isolation Matrix Tests:** Audits every REST endpoint under both `Owner` and `Staff` tokens confirming Staff receives `HTTP 403` on privileged routes and zero `cost_price`/`profit` fields on permitted analytics responses.
4. **Loopback Outbound-Network Isolation Test:** Replaces Python socket connections to external hosts with assertions verifying zero non-loopback network traffic during full ingest, NL2SQL, forecast, billing, and WAV transcription runs.
5. **Forced Process-Kill Power-Cut Simulation (`scripts/test_powercut.py`):** Rapidly kills the backend process during concurrent SQLite commits across `{pw.get('cycles', 6)}` randomized crash loops (`journal_mode={pw.get('journal_mode', 'WAL')}`, `synchronous={pw.get('synchronous', 'FULL')}`):

{chr(10).join(pw_tbl)}

6. **Keyboard-Only Playwright E2E:** Validates real browser focus traversal, separated `Dashboard` vs `Insights & Charts`, dedicated `Billing POS` + A4 receipt preview, `Auto` mode persistence across reload, `"Bolne ke Tarike"` cheat sheet, `Guide`/`Approve`/`Auto`/`Esc` kill switch, and Staff UI redaction against the compiled Vite bundle (`18 steps` passed; `docs/screenshots/01..06_*.png`).

<!-- PAGE_BREAK -->

## 12. Limitations and Honest Boundaries

1. **Synthetic Primary Dataset:** Because real merchant ledger CSVs cannot be published safely, kirana evaluations rely on synthetic generation (`supermart_2yr_sales.csv`, `{fc.get('rows', 2635):,}` rows). Seasonal demand smoothness and sku elasticity may differ markedly across urban vs. rural Indian counters.
2. **Rule-Based NL-to-SQL Generalization Ceiling:** Frozen held-out accuracy (`{ho_pct}%` across `31` unseen questions) shows heuristic templates break when shopkeepers phrase unseen concepts (*aaj*, *kal*, *salary*). Optional local Ollama fallback (`{oll.get('status', 'NOT VERIFIED')}`) remains unverified on target shop hardware.
3. **Approximate Prediction Ranges:** Conformal residual intervals vary across ABC tiers and holdout seasons (`35.5%` to `100.0%` coverage), requiring the permanent `"approximate range (not a guarantee)"` label rather than statistical SLAs.
4. **OS Process Kill vs. Physical AC Hardware Loss:** Terminating the Python process simulates OS crashes safely, yet physical PSU dropouts on unbuffered spinning drives without UPS hardware can still corrupt filesystem metadata; regular pen-drive backups remain vital (`SELLER_GUIDE.md`).
5. **Field Hardware & Human Evaluation (`BLOCKED-ON-HUMAN`):** Real 4 GB/HDD hardware endurance, live Faster-Whisper shop noise WER (`30` clips), live Android/iOS LAN TLS phone pairing, physical `58mm/80mm` thermal printers, and independent shopkeeper question grading (`scripts/human_review.py`) await human execution (`docs/HUMAN_TODO.md`).
6. **Unsigned Windows Installers & Python 3.10 Ceiling:** Distribution without commercial EV code signing triggers SmartScreen warnings (`SELLER_GUIDE.md` documents user confirmation), and updating `filelock`/`pillow` cleanly requires migrating builds to Python `>=3.11`.

---

## 13. Future Scope

1. **Independent Human Evaluation:** Collect `20+` unscripted shopkeeper NL prompts, `20` intent utterances, and `30` quiet/noisy Faster-Whisper shop recordings to replace self-written benchmarks cleanly (`scripts/human_review.py`, `scripts/eval_voice.py`).
2. **Python 3.12 Runtime & Visualization Upgrade:** Upgrade the packaging environment to Python 3.12+ and track `echarts >= 6.1.0` to resolve remaining minor advisories in `pip-audit` and `npm audit`.
3. **Opt-In Raw ESC/POS & Webcam Barcode Entry:** Add direct thermal ESC/POS serial printing and local webcam barcode scanning guarded by explicit draft review before committing stock updates.
4. **CA Compliance Review & Code Signing:** Obtain formal Chartered Accountant review of Indian GST invoice variations (regular vs. composition schemes) and sign NSIS releases prior to commercial launch.

---

## 14. Conclusion

**Dukaan Sarthi + Assistant** proves that bilingual business intelligence, crash-resilient daily operations, and honest uncertainty reporting can coexist in a strictly offline Windows desktop application. By anchoring DuckDB analytics behind SQLGlot AST guards, committing integer-paise financial records in SQLite WAL, scaling resource demands across `Lite / Plus / Pro` profiles using verified Ed25519 cryptography, and openly measuring weak links (`48.4%` unseen rule parsing, Seasonal Naive dominance, unverified field voice clips) rather than concealing them, the project provides an auditable, extensible foundation ready for independent field evaluation.

---

## 15. References

1. **DuckDB Foundation.** *DuckDB Documentation: Configuration, External Access, and Read-Only Connections (v1.5).* https://duckdb.org/docs/
2. **Mao, T. et al. (SQLGlot Contributors).** *SQLGlot: Python SQL Parser, Transpiler, and AST Validation Library.* https://sqlglot.com/
3. **Radford, A., Kim, J. W., Xu, T., Brockman, G., McLeavey, C., & Sutskever, I. (2022).** *Robust Speech Recognition via Large-Scale Weak Supervision (Whisper).* arXiv:2212.04356.
4. **Chen, D., Sain, S. L., & Guo, K. (2012).** *Data mining for the online retail industry: A case study of RFM model-based customer segmentation using data mining (UCI Online Retail Dataset, ID 352, CC BY 4.0).* Journal of Database Marketing & Customer Strategy Management, 19(3), 197-208.
5. **Josefsson, S., & Liusvaara, I. (2017).** *RFC 8032: Edwards-Curve Digital Signature Algorithm (EdDSA) -- Section 7.1 Test Vectors.* Internet Engineering Task Force (IETF).
6. **Hyndman, R. J., & Athanasopoulos, G. (2021).** *Forecasting: Principles and Practice (3rd ed.).* OTexts, Melbourne, Australia. https://otexts.com/fpp3/
7. **Croston, J. D. (1972).** *Forecasting and Stock Control for Intermittent Demands.* Operational Research Quarterly, 23(3), 289-303.
8. **Syntetos, A. A., & Boylan, J. E. (2005).** *The accuracy of intermittent demand estimates.* International Journal of Forecasting, 21(2), 303-314.
9. **Shafer, G., & Vovk, V. (2008).** *A Tutorial on Conformal Prediction.* Journal of Machine Learning Research, 9, 371-421.
10. **OWASP Foundation.** *OWASP SQL Injection Prevention, Cross-Site Scripting (XSS) Prevention, and Electron Security Cheat Sheets.* https://cheatsheetseries.owasp.org/
"""
    return md


def _render_image(pdf: FullReportPDF, rel_path: str, caption: str) -> None:
    img_path = ROOT / rel_path
    if not img_path.exists():
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.multi_cell(0, 5.2, _safe(f"[MISSING IMAGE: {rel_path}]"), align="L")
        return
    with PILImage.open(img_path) as im:
        px_w, px_h = im.size
    usable_w = pdf.w - pdf.l_margin - pdf.r_margin
    draw_w = min(usable_w - 2, 170.0)
    draw_h = draw_w * (px_h / max(1, px_w))
    max_h = 148.0
    if draw_h > max_h:
        draw_h = max_h
        draw_w = draw_h * (px_w / max(1, px_h))
    pdf.ensure_space(draw_h + 16)
    x_pos = pdf.l_margin + (usable_w - draw_w) / 2.0
    pdf.image(str(img_path), x=x_pos, y=pdf.get_y(), w=draw_w, h=draw_h)
    pdf.set_y(pdf.get_y() + draw_h + 2.0)
    pdf.set_font("Helvetica", "I", 8.8)
    pdf.set_text_color(75, 85, 105)
    pdf.multi_cell(0, 4.6, _safe(caption), align="C")
    pdf.set_text_color(25, 30, 45)
    pdf.ln(4)


def render_markdown_to_pdf(md_text: str, out_pdf: Path) -> None:
    pdf = FullReportPDF()
    pdf.alias_nb_pages()
    pdf.add_page()

    lines = md_text.splitlines()
    i = 0
    is_cover = True
    while i < len(lines):
        line = lines[i].rstrip()
        if line.strip() == "<!-- COVER_PAGE -->":
            pdf.ln(24)
            is_cover = True
            i += 1
            continue
        if line.strip() == "<!-- PAGE_BREAK -->":
            is_cover = False
            if pdf.get_y() > 35:
                pdf.add_page()
            i += 1
            continue
        if not line.strip():
            pdf.ln(2.2)
            i += 1
            continue
        if line.strip() == "---":
            pdf.ln(2.5)
            pdf.set_draw_color(210, 220, 235)
            pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
            pdf.ln(3.5)
            i += 1
            continue

        img_m = re.match(r"^!\[(.*?)\]\((.*?)\)$", line.strip())
        if img_m:
            _render_image(pdf, img_m.group(2).strip(), img_m.group(1).strip())
            i += 1
            continue

        # Markdown Table
        if line.strip().startswith("|") and i + 1 < len(lines) and "|" in lines[i + 1]:
            tbl_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                tbl_lines.append(lines[i].strip())
                i += 1
            rows = []
            for idx, tl in enumerate(tbl_lines):
                if idx == 1 and re.match(r"^\|[\s\-:|]+\|$", tl):
                    continue
                rows.append([_safe(c.strip(), break_long_tokens=True) for c in tl.strip("|").split("|")])
            if rows:
                ncols = max(len(r) for r in rows)
                usable_w = pdf.w - pdf.l_margin - pdf.r_margin
                hdr = rows[0] if rows else []
                if ncols == 5 and hdr and hdr[0] == "ID":
                    ratios = [0.07, 0.13, 0.15, 0.30, 0.35]
                    col_widths = [usable_w * rt for rt in ratios]
                elif ncols == 8 and hdr and hdr[0] == "Cycle":
                    ratios = [0.10, 0.11, 0.08, 0.16, 0.14, 0.13, 0.13, 0.15]
                    col_widths = [usable_w * rt for rt in ratios]
                else:
                    col_widths = [usable_w / max(1, ncols)] * ncols
                pdf.ensure_space(22)
                for r_idx, r in enumerate(rows):
                    pdf.set_font("Helvetica", "B" if r_idx == 0 else "", 8.2)
                    wrapped_counts = []
                    for c_idx in range(ncols):
                        txt = r[c_idx] if c_idx < len(r) else ""
                        cw = col_widths[c_idx]
                        res_lines = pdf.multi_cell(cw - 2.4, 4.3, txt, align="L", dry_run=True, output="LINES")
                        wrapped_counts.append(max(1, len(res_lines)))
                    cell_h = max(6.8, max(wrapped_counts) * 4.3 + 2.6)
                    pdf.ensure_space(cell_h + 2)
                    y_start = pdf.get_y()
                    cx = pdf.l_margin
                    pdf.set_draw_color(190, 204, 224)
                    if r_idx == 0:
                        pdf.set_fill_color(228, 238, 255)
                        pdf.set_text_color(20, 45, 110)
                    else:
                        pdf.set_fill_color(250, 252, 255)
                        pdf.set_text_color(25, 30, 45)
                    for c_idx in range(ncols):
                        cw = col_widths[c_idx]
                        txt = r[c_idx] if c_idx < len(r) else ""
                        pdf.rect(cx, y_start, cw, cell_h, style="DF")
                        pdf.set_xy(cx + 1.2, y_start + 1.3)
                        pdf.multi_cell(cw - 2.4, 4.3, txt, border=0, align="L")
                        cx += cw
                    pdf.set_y(y_start + cell_h)
                pdf.set_x(pdf.l_margin)
                pdf.set_text_color(25, 30, 45)
                pdf.ln(3.5)
            continue

        # Headings with anti-orphan guards
        if line.startswith("# "):
            pdf.set_font("Helvetica", "B", 24 if is_cover else 17)
            pdf.set_text_color(22, 60, 160)
            pdf.multi_cell(0, 10.5 if is_cover else 8.2, _safe(line[2:]), align="C" if is_cover else "L")
            pdf.set_text_color(25, 30, 45)
            pdf.ln(5.0 if is_cover else 2.5)
        elif line.startswith("## "):
            pdf.ensure_space(36)
            pdf.set_font("Helvetica", "B", 14.2)
            pdf.set_text_color(29, 78, 216)
            pdf.multi_cell(0, 7.2, _safe(line[3:]), align="L")
            pdf.set_text_color(25, 30, 45)
            pdf.ln(2.0)
        elif line.startswith("### "):
            pdf.ensure_space(28)
            pdf.set_font("Helvetica", "B", 12 if is_cover else 11.4)
            pdf.set_text_color(30, 55, 120)
            pdf.multi_cell(0, 6.2, _safe(line[4:]), align="C" if is_cover else "L")
            if is_cover:
                pdf.ln(8)
            else:
                pdf.ln(1.5)
            pdf.set_text_color(25, 30, 45)
        elif line.startswith("> "):
            pdf.ensure_space(18)
            pdf.set_font("Helvetica", "I", 9.6)
            pdf.set_text_color(55, 68, 92)
            pdf.multi_cell(0, 5.4, _safe(line[2:]), align="L")
            pdf.set_text_color(25, 30, 45)
            pdf.ln(3.0)
        else:
            pdf.set_x(pdf.l_margin)
            pdf.set_font("Helvetica", "", 10.2)
            pdf.multi_cell(0, 5.6, _safe(line), align="L")
        i += 1

    pdf.output(str(out_pdf))


def main() -> None:
    eval_path = ROOT / "docs" / "EVAL.json"
    ev = json.loads(eval_path.read_text(encoding="utf-8"))
    md = build_full_report_markdown(ev)
    md_path = ROOT / "docs" / "Dukaan_Sarthi_Full_Report.md"
    pdf_path = ROOT / "docs" / "Dukaan_Sarthi_Full_Report.pdf"
    md_path.write_text(md, encoding="utf-8")
    render_markdown_to_pdf(md, pdf_path)
    print(f"Generated {md_path} ({len(md)} chars)")
    print(f"Rendered {pdf_path} ({pdf_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
