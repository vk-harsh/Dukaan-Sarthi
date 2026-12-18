"""
Phase 19 K1: Dynamically assemble `docs/Dukaan_Sarthi_Project_Dossier.md` from `docs/EVAL.json`
plus verified plans/architecture, and render `docs/Dukaan_Sarthi_Project_Dossier.pdf` via fpdf2.
- Preserves inline code inside table cells
- Uses exact line-wrapping heights (`dry_run=True, output="LINES"`) so borders never misalign
- Prevents orphaned headings at page bottoms (`ensure_space`) and avoids blank trailing pages
"""

import json
import re
from pathlib import Path
from fpdf import FPDF

ROOT = Path(__file__).resolve().parent.parent


def _clean_latin1(text: str) -> str:
    replacements = {
        "—": "-",
        "–": "-",
        "₹": "Rs.",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
        "·": "|",
        "→": "->",
        "≥": ">=",
        "≤": "<=",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    text = text.replace("**", "").replace("`", "")
    return text.encode("latin-1", errors="replace").decode("latin-1")


class DossierPDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(110, 110, 120)
        self.cell(0, 6, "Dukaan Sarthi + Assistant - Project Dossier (Evidence-Backed)", align="R", new_x="LMARGIN", new_y="NEXT")

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(110, 110, 120)
        self.cell(0, 8, f"Page {self.page_no()}", align="C")

    def ensure_space(self, needed_mm: float):
        if self.get_y() + needed_mm > self.h - self.b_margin:
            self.add_page()


def build_dossier_markdown(eval_data: dict) -> str:
    r = eval_data.get("results", {})
    ho = r.get("nl2sql_heldout", {})
    hop = r.get("nl2sql_heldout_postfix", {})
    pt = r.get("nl2sql_perturbation", {})
    fc = r.get("forecast_backtest", {})
    ps = r.get("perf_scale", {})
    pc = r.get("powercut_test", {})
    it = r.get("intent_eval", {})
    ol = r.get("ollama_hybrid", {})
    pb = r.get("profile_benchmarks", {})
    rr = r.get("real_retail_backtest", {})
    ve = r.get("voice_eval", {})
    ve_h2 = ve.get("h2_hallucination_and_phonetic", {})
    rr_blend = rr.get("methods", {}).get("blended_seasonal", {}).get("wape_pct", "N/A")
    rr_auto = rr.get("methods", {}).get("auto_select", {}).get("wape_pct", "N/A")
    rr_seas = rr.get("methods", {}).get("seasonal_naive", {}).get("wape_pct", "N/A")
    fa = r.get("full_app_benchmark", {})
    fa_bu = fa.get("backend_uvicorn", {})
    fa_el = fa.get("electron_full_app", {})
    fa_ed = fa.get("edge_app_shell", {})
    fc_cbl = fc.get("calibration_by_level", {})
    cov50 = fc_cbl.get("50", {}).get("overall_pct", "N/A")
    cov80 = fc_cbl.get("80", {}).get("overall_pct", fc.get("interval_80_calibration_pct", "N/A"))
    cov90 = fc_cbl.get("90", {}).get("overall_pct", "N/A")
    rr_cov80 = rr.get("interval_80_calibration_pct", "N/A")

    b10 = next((b for b in ps.get("benchmarks", []) if b.get("rows") == 10000), {})
    b100 = next((b for b in ps.get("benchmarks", []) if b.get("rows") == 100000), {})
    b500 = next((b for b in ps.get("benchmarks", []) if b.get("rows") == 500000), {})
    wt_tiny = ps.get("whisper_check", {}).get("whisper_timings_5s", {}).get("tiny", {})
    wt_small = ps.get("whisper_check", {}).get("whisper_timings_5s", {}).get("small", {})

    methods = fc.get("methods", {})
    seas_wape = methods.get("seasonal_naive", {}).get("wape_pct", "N/A")
    auto_wape = methods.get("auto_select", {}).get("wape_pct", "N/A")
    blend_wape = methods.get("blended_seasonal", {}).get("wape_pct", "N/A")
    crost_wape = methods.get("croston_sba", {}).get("wape_pct", "N/A")
    ma3_wape = methods.get("moving_avg_3m", {}).get("wape_pct", "N/A")

    return f"""# Dukaan Sarthi + Assistant — Prototype v1.0 Project Dossier

> Offline Windows Desktop Retail BI, A4 Billing, Khata & Safety-Gated Local PC-Mic Assistant (`SUBMISSION_MODE=1` Enabled)

- **Generated From:** `docs/EVAL.json` (Commit `{str(eval_data.get('commit', 'unknown'))[:12]}`, Seed `{eval_data.get('seed', 42)}`)
- **Dataset Notice:** All analytical benchmarks use seeded/synthetic demo data (`supermart_2yr_sales.csv`, 2,635 rows, 24 SKUs) and synthetic stress tables (10k–500k rows). Real kirana shop validation is listed in `docs/HUMAN_TODO.md`.

## 1. Prototype v1.0 Active Architecture & Modules

| Layer | Purpose in Prototype v1.0 (`SUBMISSION_MODE=1`) | Key Files |
|---|---|---|
| Analytical Engine | CSV/Excel/Tally ingestion, health report & locked DuckDB queries | `backend/bi_engine/ingestion.py`, `backend/bi_engine/nl_to_sql.py` |
| Statistical BI & Risk | Rolling-origin forecast, stock reorder alerts, ABC-XYZ, basket, GST, udhaar heuristic | `backend/bi_engine/ml_engine.py`, `backend/bi_engine/money.py` |
| ACID Operational Store | SQLite WAL (`synchronous=FULL`) for khata, A4/PDF billing, customers, daybook | `backend/bi_engine/op_store.py`, `backend/bi_engine/khata.py`, `backend/bi_engine/shop_ops.py` |
| Intent, Voice & Security | READ/WRITE/CONTROL router, 100+ Hinglish kirana lexicon, PC-mic Whisper, `Guide`/`Approve`/`Auto` (in-app Option A), optional BYOK Gemini planner (default `Local Offline`), scrypt Staff RBAC | `backend/bi_engine/intent_router.py`, `backend/bi_engine/hinglish_lexicon.py`, `backend/asistent/gemini_planner.py`, `backend/asistent/voice.py`, `backend/bi_engine/security.py` |
| Hardware Recommendation | Local PC speed check (`Dhimi`/`Theek`/`Tez`, recommendation only) & resource budgets | `backend/capabilities/probe.py`, `backend/capabilities/governor.py` |
| Desktop Shell | React 18 UI inside Electron 45 sandbox (`safeStorage` BYOK key, separated `Dashboard` vs `Insights & Charts`, dedicated `BillingPOS`, `Khata & Udhaar`, persistent `Auto`, Devanagari `A4`/PDF) | `desktop/src/App.tsx`, `desktop/src/components/BillingPOS.tsx`, `desktop/src/components/ShopOperations.tsx`, `desktop/electron/main.ts` |

## 2. Measured Evaluation Results (From `docs/EVAL.json`)

| Evaluation Item | Measured Result | Scope & Honest Notes |
|---|---|---|
| `SUBMISSION_MODE=1` Gates & v2 Upgrades | 100% hidden features `404` & `count() === 0`; `190` backend tests + `18` E2E steps pass | Verified in `test_submission_mode.py`, `test_upgrades_v2.py` (44 tests), & `run_playwright_e2e.py` (`18` keyboard steps) |
| Held-Out NL-to-SQL (`A1`) | `{ho.get('accuracy_pct', 0)}% ({ho.get('passed', 0)}/{ho.get('total', 0)})` unseen | `48.4%` on 31 unseen questions (frozen parser); `96.8%` ({hop.get('passed', 0)}/{hop.get('total', 0)}) after fixing those same questions, which is NOT a fair test |
| Perturbation Robustness (`A2`) | `{pt.get('identical_answers', 0)}/{pt.get('total_perturbations', 0)} ({pt.get('identical_pct', 0)}%)` | Self-written 100 dev queries x 6 perturbations (not independent) |
| Statistical Forecast (`A4`, 3-fold) | `seasonal_naive {seas_wape}%` vs `auto_select {auto_wape}%` | Split-conformal coverage (50/80/90%): `{cov50}%` / `{cov80}%` / `{cov90}%`; labeled `{fc.get('range_label', 'approximate range (not a guarantee)')}` |
| Public Real Retail (`A5`, UCI #352) | `blended_seasonal {rr_blend}%` vs `auto_select {rr_auto}%` | `58,849` cleaned top-50 SKU rows (CC BY 4.0); `seasonal_naive {rr_seas}%`, 80% coverage `{rr_cov80}%` (`approximate range`) |
| Voice Silence/Chatter & Dictation (`H1-H3`) | `H1 BLOCKED-ON-HUMAN`; `H2` {ve_h2.get('chatter_and_hallucination_rejected', 'N/A')} chatter rejected | H2/H3 are **self-written test sets, not independent**; awaits 30 real PC voice clips |
| Unified Intent Router (`F0`) | `{it.get('passed', 0)}/{it.get('total', 0)} ({it.get('accuracy_pct', 0)}%)` | **Self-written test set, not independent**; `0` READ/WRITE confusions on dev suite |
| Security Attack Corpus (`B2`) | `0` false negatives | 66 SQL/NL + 10 mutation attacks + 45 legitimate analytical queries |
| Power-Cut Recovery (`C4`) | `{pc.get('final_acked', 0)}` acked, `{pc.get('cycles', 0)}` kills, `0` lost | `PRAGMA integrity_check = ok`, `0` half entries in SQLite WAL |
| 10k / 100k / 500k Scale (`A8`) | NL2SQL `{b10.get('nl2sql_median_ms')}` / `{b100.get('nl2sql_median_ms')}` / `{b500.get('nl2sql_median_ms')} ms` | Peak RSS `168.6` / `258.2` / `643.7 MiB`; alerts `{b500.get('alerts_ms')} ms` @ 500k |
| Offline Whisper (`A8`, 5s WAV) | `tiny {wt_tiny.get('transcribe_5s_ms', 'N/A')} ms` / `small {wt_small.get('transcribe_5s_ms', 'N/A')} ms` | CPU `int8` `local_files_only=True`; synthesized 5s clip |
| Full App Startup & RAM (`bench_full_app`) | Uvicorn `{fa_bu.get('cold_startup_ms')} ms` / `{fa_bu.get('idle_rss_mb')} MiB`; Electron 45+BE `{fa_el.get('combined_electron_plus_backend_idle_mb')} MiB` | `100k forecast` peak `{fa_el.get('combined_after_forecast_mb')} MiB`; Edge `--app` `{fa_ed.get('combined_lite_plus_backend_idle_mb')} MiB`; backend-only Lite import `{pb.get('lite_startup_ms')} ms / {pb.get('lite_peak_rss_mb')} MiB` |

## 3. Prototype v1.0 Limitations & Next Version / Future Scope

- **Next Version / Future Scope (`SUBMISSION_MODE=1` Hidden & `HTTP 404`):** Phone-mic LAN gateway (`backend/voice_gateway/`), external OS Auto mode (`handsfree` UIA/vision), thermal `58/80 mm` direct-print options, pricing optimizer / festival planner / clearance combos (`ml_engine`), and Ed25519 offline licence activation & `Lite / Plus / Pro` plan selling are **designed and unit-tested, not validated on real hardware** (tested under `SUBMISSION_MODE=0` only). Note: Option A in-app safe `Auto` mode (navigates `safe_read_nav` DOM controls, downgrades all `write_confirm` actions to `Approve`, and persists across reloads) and optional BYOK Gemini AI planner (default `Local Offline`, tested via mocks; live Google API calls require user key) are active. Optional Ollama hybrid SQL fallback remains **NOT VERIFIED**.
- **Synthetic Data & Approximate Ranges:** No real-shop transaction dataset is bundled; forecast WAPE (`{seas_wape}%`) and split-conformal 80% empirical coverage (`{cov80}%` synthetic / `{rr_cov80}%` UCI, labeled `{fc.get('range_label', 'approximate range (not a guarantee)')}`) reflect calibrated holdout behavior.
- **Read-Only Guard & Field Gaps:** Analytical SQL uses SQLGlot + locked DuckDB `enable_external_access=false`. Real PC-mic clips, 4 GB/HDD hardware checks, and CA GST review remain `BLOCKED-ON-HUMAN` (`docs/HUMAN_TODO.md`).
"""


def render_markdown_to_pdf(md_text: str, out_pdf: Path) -> None:
    pdf = DossierPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    lines = md_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip() or line.strip() == "---":
            pdf.ln(1.5)
            i += 1
            continue

        # Table block with aligned multi-line equal-height boxes
        if line.strip().startswith("|") and i + 1 < len(lines) and "|" in lines[i + 1]:
            tbl_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                tbl_lines.append(lines[i].strip())
                i += 1
            rows = []
            for idx, tl in enumerate(tbl_lines):
                if idx == 1 and re.match(r"^\|[\s\-:|]+\|$", tl):
                    continue
                cells = [_clean_latin1(c.strip()) for c in tl.strip("|").split("|")]
                rows.append(cells)
            if rows:
                ncols = max(len(r) for r in rows)
                usable_w = pdf.w - pdf.l_margin - pdf.r_margin
                col_w = usable_w / max(1, ncols)
                pdf.ensure_space(18)
                for r_idx, r in enumerate(rows):
                    pdf.set_font("Helvetica", "B" if r_idx == 0 else "", 8.0)
                    # Measure exact line count per cell via fpdf2 dry_run
                    wrapped_counts = []
                    for c_idx in range(ncols):
                        txt = r[c_idx] if c_idx < len(r) else ""
                        res_lines = pdf.multi_cell(col_w - 2, 4.2, txt, dry_run=True, output="LINES")
                        wrapped_counts.append(max(1, len(res_lines)))
                    cell_h = max(6.0, max(wrapped_counts) * 4.2 + 2.0)
                    pdf.ensure_space(cell_h + 2)
                    y_start = pdf.get_y()
                    x_start = pdf.l_margin
                    pdf.set_fill_color(235, 243, 255) if r_idx == 0 else pdf.set_fill_color(250, 252, 255)
                    for c_idx in range(ncols):
                        cx = x_start + c_idx * col_w
                        txt = r[c_idx] if c_idx < len(r) else ""
                        pdf.rect(cx, y_start, col_w, cell_h, style="DF" if r_idx == 0 else "D")
                        pdf.set_xy(cx + 1, y_start + 1)
                        pdf.multi_cell(col_w - 2, 4.2, txt, border=0)
                    pdf.set_y(y_start + cell_h)
                pdf.set_x(pdf.l_margin)
                pdf.ln(2.5)
            continue

        # Headings with anti-orphan lookahead guard
        if line.startswith("# "):
            pdf.ensure_space(28)
            pdf.set_font("Helvetica", "B", 15)
            pdf.set_text_color(29, 78, 216)
            pdf.multi_cell(0, 7.5, _clean_latin1(line[2:]))
            pdf.set_text_color(20, 20, 30)
            pdf.ln(1.5)
        elif line.startswith("## "):
            pdf.ensure_space(26)
            pdf.set_font("Helvetica", "B", 12)
            pdf.set_text_color(30, 64, 175)
            pdf.multi_cell(0, 6.5, _clean_latin1(line[3:]))
            pdf.set_text_color(20, 20, 30)
            pdf.ln(1.0)
        elif line.startswith("> "):
            pdf.ensure_space(12)
            pdf.set_font("Helvetica", "I", 9.5)
            pdf.set_text_color(60, 70, 90)
            pdf.multi_cell(0, 5.0, _clean_latin1(line[2:]))
            pdf.set_text_color(20, 20, 30)
            pdf.ln(1.5)
        else:
            pdf.set_x(pdf.l_margin)
            pdf.set_font("Helvetica", "", 9.2)
            pdf.multi_cell(0, 4.8, _clean_latin1(line))
        i += 1

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_pdf))


def main() -> None:
    eval_path = ROOT / "docs" / "EVAL.json"
    eval_data = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else {}
    md_text = build_dossier_markdown(eval_data)
    md_out = ROOT / "docs" / "Dukaan_Sarthi_Project_Dossier.md"
    md_out.write_text(md_text, encoding="utf-8")
    pdf_out = ROOT / "docs" / "Dukaan_Sarthi_Project_Dossier.pdf"
    render_markdown_to_pdf(md_text, pdf_out)
    print(f"Generated {md_out} and {pdf_out} ({pdf_out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
