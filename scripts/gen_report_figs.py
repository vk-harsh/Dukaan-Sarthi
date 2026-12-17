"""
Step 7: Generate architecture diagrams & quantitative charts strictly from docs/EVAL.json
into results/report_figs/*.png (clean 160 DPI figures for Full Report PDF & Viva Slides).
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

ROOT = Path(__file__).resolve().parent.parent
FIGS_DIR = ROOT / "results" / "report_figs"
EVAL_PATH = ROOT / "docs" / "EVAL.json"


def _draw_box(ax, x, y, w, h, title, body="", fc="#EFF6FF", ec="#2563EB", title_c="#1E3A8A"):
    box = patches.FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.02,rounding_size=0.02",
        facecolor=fc, edgecolor=ec, linewidth=1.6,
    )
    ax.add_patch(box)
    if body:
        ax.text(x + w / 2, y + h * 0.68, title, ha="center", va="center", fontsize=10, fontweight="bold", color=title_c)
        ax.text(x + w / 2, y + h * 0.30, body, ha="center", va="center", fontsize=8.2, color="#334155")
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=10, fontweight="bold", color=title_c)


def _arrow(ax, x1, y1, x2, y2, label=""):
    ax.annotate(
        "", xy=(x2, y2), xytext=(x1, y1),
        arrowprops=dict(arrowstyle="-|>", color="#475569", lw=1.5),
    )
    if label:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.02, label, ha="center", va="bottom", fontsize=7.8, color="#1E293B",
                bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.85))


def fig1_architecture():
    fig, ax = plt.subplots(figsize=(10, 5.4), dpi=160)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.95, "Dukaan Sarthi + Assistant — Offline Desktop Architecture", ha="center", fontsize=13, fontweight="bold", color="#0F172A")

    _draw_box(ax, 0.05, 0.65, 0.28, 0.22, "Desktop / Browser UI Shell", "React 18 + TS + Tailwind\nLite/Plus: Edge --app | Pro: Electron 45\nNoto Sans Devanagari + Hinglish/hi", fc="#DBEAFE", ec="#1D4ED8")
    _draw_box(ax, 0.38, 0.65, 0.26, 0.22, "Loopback FastAPI Guard", "127.0.0.1 ONLY + X-Dukaan-Token\nHost/Origin Check + Scrypt RBAC\nPII Log Redaction + Error Sanitizer", fc="#DCFCE7", ec="#15803D", title_c="#14532D")
    _draw_box(ax, 0.70, 0.65, 0.25, 0.22, "Phone Mic LAN Gateway", "Default OFF | RFC1918 IPv4 Only\nTLS P-256 + 1-Time QR Pair Token\n1 MiB / 15s Audio Caps", fc="#FEF3C7", ec="#D97706", title_c="#78350F")

    _arrow(ax, 0.33, 0.76, 0.38, 0.76, "HTTP/WS")
    _arrow(ax, 0.70, 0.76, 0.64, 0.76, "Transcript")

    _draw_box(ax, 0.05, 0.35, 0.28, 0.20, "Intent Router & Voice", "READ | WRITE | CONTROL | UNKNOWN\nLazy Faster-Whisper (CPU int8)\nSilence RMS + Hallucination Gate", fc="#F1F5F9", ec="#475569", title_c="#0F172A")
    _draw_box(ax, 0.38, 0.35, 0.26, 0.20, "Read-Only BI & Forecast", "Hinglish NL2SQL -> SQLGlot AST\nDuckDB (external_access=false)\nStatistical Forecast + Conformal Range", fc="#EFF6FF", ec="#2563EB")
    _draw_box(ax, 0.70, 0.35, 0.25, 0.20, "Capability & Licence Gate", "probe.py (S/M/L Hardware Tier)\neffective_features() Pure Resolver\nEd25519 Verify (cryptography + pure)", fc="#F5F3FF", ec="#7C3AED", title_c="#4C1D95")

    _arrow(ax, 0.51, 0.65, 0.51, 0.55)
    _arrow(ax, 0.44, 0.65, 0.19, 0.55)
    _arrow(ax, 0.58, 0.65, 0.82, 0.55)

    _draw_box(ax, 0.05, 0.06, 0.42, 0.20, "Analytical Store (DuckDB)", "Read-Only Tables for NL2SQL, Alerts, MRP Pricing,\nUdhaar Heuristic Score, GST Summary, Forecast", fc="#ECFDF5", ec="#059669", title_c="#064E3B")
    _draw_box(ax, 0.53, 0.06, 0.42, 0.20, "Operational Store (SQLite WAL FULL)", "ACID Khata (integer paise + audit log), Customers,\nDaybook Closing, Immutable FY Bills (v1->v2 Migrated)", fc="#FFF1F2", ec="#E11D48", title_c="#881337")

    _arrow(ax, 0.45, 0.35, 0.28, 0.26, "SELECT ONLY")
    _arrow(ax, 0.22, 0.35, 0.68, 0.26, "Confirmed WRITE")
    fig.tight_layout()
    fig.savefig(FIGS_DIR / "fig1_architecture.png", bbox_inches="tight")
    plt.close(fig)


def fig2_data_model_er():
    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=160)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.95, "Hybrid Persistence Entity-Relationship Model (SQLite WAL + DuckDB)", ha="center", fontsize=13, fontweight="bold", color="#0F172A")

    _draw_box(ax, 0.04, 0.62, 0.26, 0.24, "customers", "PK id (INT)\nname, mobile_digits (UNIQUE idx)\ncredit_limit_paise, is_deleted", fc="#EFF6FF", ec="#2563EB")
    _draw_box(ax, 0.37, 0.62, 0.27, 0.24, "khata_entries", "PK id (INT) | idempotency_key\ncustomer, item, qty, base_unit\namount_paise (INT), is_undone", fc="#FFF1F2", ec="#E11D48", title_c="#881337")
    _draw_box(ax, 0.70, 0.62, 0.26, 0.24, "khata_audit_log", "PK id (INT) | ts_epoch\naction (COMMIT/UNDO/MIGRATE)\nentry_id (FK), detail_json", fc="#FEF3C7", ec="#D97706", title_c="#78350F")

    _draw_box(ax, 0.04, 0.28, 0.26, 0.24, "bills & bill_items", "PK id | invoice_no (DS-YY-NNNNN)\ncustomer_id, taxable_paise\ncgst_paise, sgst_paise, is_cancelled", fc="#ECFDF5", ec="#059669", title_c="#064E3B")
    _draw_box(ax, 0.37, 0.28, 0.27, 0.24, "daybook_entries & closures", "PK id | direction (in/out)\namount_paise, mode, category\nclosing_paise = open + in - out", fc="#F5F3FF", ec="#7C3AED", title_c="#4C1D95")
    _draw_box(ax, 0.70, 0.28, 0.26, 0.24, "DuckDB Analytics Tables", "supermart_2yr_sales / CSV imports\nNormalized columns: date, product_name\nquantity, unit_price, stock, mrp, gst", fc="#F1F5F9", ec="#475569", title_c="#0F172A")

    _draw_box(ax, 0.25, 0.04, 0.50, 0.16, "shop_profile & schema_migrations (v1 <-> v2)", "Shop GSTIN/header/assistant_name + Clock Sanity timestamps\nSHA-256 paired backup manifests + pre-migration SQLite snapshot", fc="#F8FAFC", ec="#64748B", title_c="#0F172A")

    _arrow(ax, 0.30, 0.74, 0.37, 0.74, "1:N")
    _arrow(ax, 0.64, 0.74, 0.70, 0.74, "logs")
    _arrow(ax, 0.17, 0.62, 0.17, 0.52, "1:N")
    _arrow(ax, 0.50, 0.62, 0.50, 0.52, "atomic pay")
    fig.tight_layout()
    fig.savefig(FIGS_DIR / "fig2_data_model_er.png", bbox_inches="tight")
    plt.close(fig)


def fig3_voice_sequence():
    fig, ax = plt.subplots(figsize=(10, 4.8), dpi=160)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.94, "Unified Voice & Phone-Mic Safety Pipeline", ha="center", fontsize=13, fontweight="bold", color="#0F172A")

    actors = [("Shopkeeper / Phone PTT", 0.10), ("Voice / RMS Gate", 0.32), ("Intent Router (F0)", 0.55), ("SQLGlot / PC Confirm", 0.80)]
    for name, x in actors:
        _draw_box(ax, x - 0.085, 0.77, 0.17, 0.10, name, fc="#DBEAFE", ec="#1D4ED8")
        ax.plot([x, x], [0.08, 0.77], linestyle="--", color="#94A3B8", linewidth=1.2)

    steps = [
        (0.68, 0.10, 0.32, "1. Hold-to-Talk WAV (<=1MiB, <=15s)"),
        (0.57, 0.32, 0.55, "2. RMS > thresh -> Whisper -> Text"),
        (0.45, 0.55, 0.80, "3a. READ -> SQLGlot + DuckDB LIMIT"),
        (0.33, 0.55, 0.80, "3b. WRITE -> Draft + Click/Enter Gate"),
        (0.21, 0.80, 0.10, "4. Result + Samjhao OR Draft Preview"),
    ]
    for y, x1, x2, lbl in steps:
        _arrow(ax, x1, y, x2, y, lbl)
    fig.tight_layout()
    fig.savefig(FIGS_DIR / "fig3_voice_sequence.png", bbox_inches="tight")
    plt.close(fig)


def fig4_security_boundaries():
    fig, ax = plt.subplots(figsize=(10, 4.8), dpi=160)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.94, "Trust Boundaries & Zero-Outbound Network Isolation", ha="center", fontsize=13, fontweight="bold", color="#0F172A")

    _draw_box(ax, 0.04, 0.15, 0.22, 0.70, "External / LAN Zone\n(Untrusted)", "Public Internet: BLOCKED\n(socket guard + scan_urls)\n\nLAN Phone (Opt-in):\nRFC1918 + 1-Time QR Token\nRate Limit 429 + Auto-Off", fc="#FEE2E2", ec="#DC2626", title_c="#7F1D1D")
    _draw_box(ax, 0.31, 0.15, 0.34, 0.70, "Host Loopback API Zone\n(127.0.0.1 Only)", "X-Dukaan-Token Required (401)\nHost & Origin Allowlist (403)\nSalted Scrypt PIN + 5-Try Lock\nStaff RBAC Strips cost/profit\nXSS Html.escape All Text", fc="#EFF6FF", ec="#2563EB", title_c="#1E3A8A")
    _draw_box(ax, 0.70, 0.15, 0.26, 0.70, "Engine & Data Zone\n(Isolated)", "SQLGlot AST Read-Only Guard\nDuckDB lock_configuration=true\nSQLite WAL synchronous=FULL\nEd25519 Licence Public Key\nPII-Redacted Rotating Logs", fc="#ECFDF5", ec="#059669", title_c="#064E3B")

    _arrow(ax, 0.26, 0.50, 0.31, 0.50, "TLS+Tok")
    _arrow(ax, 0.65, 0.50, 0.70, 0.50, "Validated")
    fig.tight_layout()
    fig.savefig(FIGS_DIR / "fig4_security_boundaries.png", bbox_inches="tight")
    plt.close(fig)


def fig5_plan_gating():
    fig, ax = plt.subplots(figsize=(10, 4.4), dpi=160)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.93, "Pure Feature Gate: effective_features(hardware, plan, owner_switches)", ha="center", fontsize=12.5, fontweight="bold", color="#0F172A")

    _draw_box(ax, 0.05, 0.58, 0.27, 0.26, "1. Hardware Probe (E1)", "Available RAM, CPU cores,\nSSD/HDD, Win build, Audio/Print\n-> Dhimi (S) / Theek (M) / Tez (L)", fc="#DBEAFE", ec="#2563EB")
    _draw_box(ax, 0.365, 0.58, 0.27, 0.26, "2. Offline Licence (E4)", "Ed25519 Verifier (plans.json)\nLite / Plus / Pro (14d Trial)\nTamper/Expiry -> Safe Lite Fallback", fc="#FEF3C7", ec="#D97706", title_c="#78350F")
    _draw_box(ax, 0.68, 0.58, 0.27, 0.26, "3. Owner Switches (E5)", "Voice ON/OFF, Mode Choice,\nPhone Mic Opt-in (Default OFF)\nResource Governor Unloads Idle", fc="#F5F3FF", ec="#7C3AED", title_c="#4C1D95")

    _draw_box(ax, 0.12, 0.12, 0.76, 0.28, "Resolved Runtime Profile (AND Intersection + Safe Override Warnings)", "Lite (S): Keyboard Billing/Khata/Daybook/GST, Rule NL2SQL + Samjhao, NO Speech Weights\nPlus (M): + PC/Phone Voice Khata & Billing, Statistical Forecast (seasonal_naive), Udhaar Risk\nPro  (L): + Larger Whisper, Dynamic Pricing Optimizer, Festival/Basket/Staff RBAC, Auto (OFF)", fc="#ECFDF5", ec="#059669", title_c="#064E3B")

    _arrow(ax, 0.185, 0.58, 0.32, 0.40)
    _arrow(ax, 0.50, 0.58, 0.50, 0.40)
    _arrow(ax, 0.815, 0.58, 0.68, 0.40)
    fig.tight_layout()
    fig.savefig(FIGS_DIR / "fig5_plan_gating.png", bbox_inches="tight")
    plt.close(fig)


def fig6_nl2sql_charts(ev: dict):
    r = ev["results"]
    ho = r["nl2sql_heldout"]
    hop = r["nl2sql_heldout_postfix"]
    pt = r["nl2sql_perturbation"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4.0), dpi=160)

    bars1 = [ho["accuracy_pct"], hop["accuracy_pct"], pt["identical_pct"]]
    labels1 = [
        f"Held-Out Frozen\n(15/31 Unseen)",
        f"Post-Fix Re-Run*\n(30/31 NOT Fair)",
        f"Perturbations\n({pt['identical_answers']}/600 Dev)",
    ]
    colors1 = ["#DC2626", "#94A3B8", "#2563EB"]
    b = ax1.bar(labels1, bars1, color=colors1, width=0.52)
    ax1.set_ylim(0, 112); ax1.set_ylabel("Accuracy / Identical Rate (%)")
    ax1.set_title("NL-to-SQL Held-Out vs Post-Fix & Perturbations", fontsize=10.5, fontweight="bold")
    for rect, val in zip(b, bars1):
        ax1.text(rect.get_x() + rect.get_width() / 2, val + 2.5, f"{val:.1f}%", ha="center", fontweight="bold", fontsize=9)
    fig.text(0.27, -0.02, "*Same 31 questions after parser fixes — not held-out.", ha="center", fontsize=7.8, color="#475569", style="italic")

    kinds = list(pt["by_perturbation_kind"].keys())
    vals = [pt["by_perturbation_kind"][k]["identical_pct"] for k in kinds]
    y_pos = range(len(kinds))
    bars2 = ax2.barh(y_pos, vals, color="#3B82F6", height=0.58)
    ax2.set_yticks(list(y_pos)); ax2.set_yticklabels(kinds)
    ax2.set_xlim(0, 112); ax2.set_xlabel("Identical SQL/Result Rate (%)")
    ax2.set_title("Robustness Across 600 Seeded Perturbations", fontsize=10.5, fontweight="bold")
    for rect, val in zip(bars2, vals):
        ax2.text(val + 1.5, rect.get_y() + rect.get_height() / 2, f"{val:.1f}%", va="center", fontsize=8.5, fontweight="bold")

    fig.tight_layout()
    fig.savefig(FIGS_DIR / "fig6_nl2sql_accuracy.png", bbox_inches="tight")
    plt.close(fig)


def fig7_forecast_wape(ev: dict):
    r = ev["results"]
    fc = r["forecast_backtest"]
    rr = r["real_retail_backtest"]

    meths = ["seasonal_naive", "blended_seasonal", "auto_select", "croston_sba", "moving_avg_3m"]
    syn_w = [fc["methods"][m]["wape_pct"] for m in meths]
    real_w = [rr["methods"][m]["wape_pct"] for m in meths]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4.1), dpi=160)
    x = list(range(len(meths)))
    w = 0.36
    b1 = ax1.bar([i - w / 2 for i in x], syn_w, width=w, label="Synthetic (24 SKUs, 3 folds)", color="#2563EB")
    b2 = ax1.bar([i + w / 2 for i in x], real_w, width=w, label="UCI Online Retail (50 SKUs)", color="#059669")
    ax1.set_xticks(x); ax1.set_xticklabels(["seasonal\nnaive", "blended\nseasonal", "auto\nselect", "croston\nsba", "moving\navg_3m"], fontsize=8)
    ax1.set_ylabel("WAPE (%) — Lower is Better"); ax1.set_ylim(0, 145)
    ax1.set_title("Rolling-Origin Backtest WAPE Comparison", fontsize=10.5, fontweight="bold")
    ax1.legend(fontsize=8)
    for rct in list(b1) + list(b2):
        h = rct.get_height()
        ax1.text(rct.get_x() + rct.get_width() / 2, h + 2, f"{h:.1f}", ha="center", fontsize=7.2)

    tiers = ["A", "B", "C"]
    t_sn = [fc["abc_tier_metrics"][t]["seasonal_naive"]["wape_pct"] for t in tiers]
    t_au = [fc["abc_tier_metrics"][t]["auto_select"]["wape_pct"] for t in tiers]
    r_bl = [rr["abc_tier_metrics"][t]["blended_seasonal"]["wape_pct"] for t in tiers]
    xt = list(range(len(tiers)))
    ax2.bar([i - 0.25 for i in xt], t_sn, width=0.25, label="Syn: seasonal_naive", color="#1D4ED8")
    ax2.bar(xt, t_au, width=0.25, label="Syn: auto_select", color="#93C5FD")
    ax2.bar([i + 0.25 for i in xt], r_bl, width=0.25, label="UCI: blended_seasonal", color="#10B981")
    ax2.set_xticks(xt); ax2.set_xticklabels(["Tier A (Top 80%)", "Tier B (Next 15%)", "Tier C (Tail 5%)"], fontsize=8.5)
    ax2.set_ylabel("WAPE (%)"); ax2.set_ylim(0, 140)
    ax2.set_title("Forecast Error by ABC Revenue Tier", fontsize=10.5, fontweight="bold")
    ax2.legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(FIGS_DIR / "fig7_forecast_wape.png", bbox_inches="tight")
    plt.close(fig)


def fig8_interval_calibration(ev: dict):
    r = ev["results"]
    fc_c = r["forecast_backtest"]["calibration_by_level"]
    rr_c = r["real_retail_backtest"]["calibration_by_level"]

    lvls = ["50", "80", "90"]
    nom = [50, 80, 90]
    syn = [fc_c[k]["overall_pct"] for k in lvls]
    uci = [rr_c[k]["overall_pct"] for k in lvls]

    fig, ax = plt.subplots(figsize=(8.6, 3.9), dpi=160)
    x = list(range(len(lvls)))
    w = 0.25
    ax.bar([i - w for i in x], nom, width=w, label="Nominal Target", color="#94A3B8")
    b_syn = ax.bar(x, syn, width=w, label="Synthetic (Unseen Later Folds, n=96)", color="#2563EB")
    b_uci = ax.bar([i + w for i in x], uci, width=w, label="UCI Real Retail (Unseen Later Folds, n=200)", color="#D97706")
    ax.set_xticks(x); ax.set_xticklabels(["50% Interval", "80% Interval", "90% Interval"], fontsize=10)
    ax.set_ylabel("Empirical Coverage (%)"); ax.set_ylim(0, 110)
    ax.set_title("Split-Conformal Tier Calibration vs Nominal Levels (Approx. Range)", fontsize=11, fontweight="bold")
    ax.legend(fontsize=8.5)
    for rct in list(b_syn) + list(b_uci):
        h = rct.get_height()
        ax.text(rct.get_x() + rct.get_width() / 2, h + 1.8, f"{h:.1f}%", ha="center", fontsize=8.5, fontweight="bold")
    fig.tight_layout()
    fig.savefig(FIGS_DIR / "fig8_interval_calibration.png", bbox_inches="tight")
    plt.close(fig)


def fig9_scale_and_full_app(ev: dict):
    r = ev["results"]
    ps = r["perf_scale"]["benchmarks"]
    fa = r["full_app_benchmark"]

    rows = [f"{b['rows']//1000}k" for b in ps]
    nl_med = [b["nl2sql_median_ms"] for b in ps]
    rss_b = [b["peak_rss_mb"] for b in ps]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 3.9), dpi=160)
    b1 = ax1.bar(rows, nl_med, color="#2563EB", width=0.45)
    ax1.set_title("DuckDB + SQLGlot NL2SQL Median Latency", fontsize=10.5, fontweight="bold")
    ax1.set_ylabel("Latency (ms)"); ax1.set_ylim(0, max(nl_med) * 1.35)
    for rct in b1:
        h = rct.get_height()
        ax1.text(rct.get_x() + rct.get_width() / 2, h + 0.4, f"{h:.2f} ms", ha="center", fontweight="bold", fontsize=8.5)

    # Full app vs backend-only RSS
    labels_m = [
        "Lite PY Import\n(Backend Only)",
        "Uvicorn Idle\n(Backend)",
        "Electron 45 + BE\n(Idle)",
        "Electron 45 + BE\n(100k Forecast)",
        "Edge --app + BE\n(Fresh Profile)",
    ]
    vals_m = [
        r["profile_benchmarks"]["lite_peak_rss_mb"],
        fa["backend_uvicorn"]["idle_rss_mb"],
        fa["electron_full_app"]["combined_electron_plus_backend_idle_mb"],
        fa["electron_full_app"]["combined_after_forecast_mb"],
        fa["edge_app_shell"]["combined_lite_plus_backend_idle_mb"],
    ]
    colors_m = ["#94A3B8", "#3B82F6", "#059669", "#047857", "#D97706"]
    b2 = ax2.barh(labels_m, vals_m, color=colors_m, height=0.58)
    ax2.set_xlabel("Process-Tree Working Set / RSS (MiB)"); ax2.set_xlim(0, max(vals_m) * 1.18)
    ax2.set_title("Measured Memory Footprint (Full App vs Backend)", fontsize=10.5, fontweight="bold")
    for rct in b2:
        w = rct.get_width()
        ax2.text(w + 15, rct.get_y() + rct.get_height() / 2, f"{w:.1f} MiB", va="center", fontsize=8, fontweight="bold")

    fig.tight_layout()
    fig.savefig(FIGS_DIR / "fig9_scale_latency.png", bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    FIGS_DIR.mkdir(parents=True, exist_ok=True)
    ev = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    fig1_architecture()
    fig2_data_model_er()
    fig3_voice_sequence()
    fig4_security_boundaries()
    fig5_plan_gating()
    fig6_nl2sql_charts(ev)
    fig7_forecast_wape(ev)
    fig8_interval_calibration(ev)
    fig9_scale_and_full_app(ev)
    print(f"Generated 9 figures cleanly in {FIGS_DIR}")


if __name__ == "__main__":
    main()
