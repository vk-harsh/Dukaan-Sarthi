"""
Merge all saved artifacts under results/*.json into docs/EVAL.json
and regenerate docs/EVAL.md deterministically from EVAL.json (Rule R9).
"""

import json
import os
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _cmd_ver(args):
    try:
        return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def main() -> None:
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        commit = "unknown"

    try:
        import duckdb
        duckdb_ver = duckdb.__version__
    except Exception:
        duckdb_ver = "unknown"

    results_dir = ROOT / "results"
    merged = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "commit": commit,
        "seed": 42,
        "machine": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "cpu_count": os.cpu_count(),
        },
        "tool_versions": {
            "python": platform.python_version(),
            "duckdb": duckdb_ver,
            "node": _cmd_ver(["cmd", "/c", "node", "-v"]),
            "npm": _cmd_ver(["cmd", "/c", "npm", "-v"]),
        },
        "results": {},
    }
    if results_dir.exists():
        for jf in sorted(results_dir.glob("*.json")):
            merged["results"][jf.stem] = json.loads(jf.read_text(encoding="utf-8"))

    eval_json_path = ROOT / "docs" / "EVAL.json"
    eval_json_path.write_text(json.dumps(merged, indent=2), encoding="utf-8")

    # Regenerate docs/EVAL.md purely from docs/EVAL.json
    r = merged["results"]
    lines = [
        "# Evaluation Results (`docs/EVAL.md`)",
        "",
        f"- **Generated From:** `docs/EVAL.json` (commit `{commit[:12]}`, `{merged['generated_at']}`)",
        "- **Important Caveat:** All BI/ML/NL-to-SQL datasets evaluated here are synthetic demo datasets (`supermart_2yr_sales.csv`, 2,635 rows, 24 SKUs).",
        "",
    ]

    ho = r.get("nl2sql_heldout")
    if ho:
        lines += [
            "## 1. Independent Held-Out NL-to-SQL Evaluation (`results/nl2sql_heldout.json`)",
            f"- **Frozen Parser Commit:** `{ho['parser_commit']}`",
            f"- **Held-Out Accuracy:** **{ho['passed']}/{ho['total']} ({ho['accuracy_pct']}%)**",
            f"- **By Language:** " + ", ".join(f"`{k}` {v['pass']}/{v['total']}" for k, v in ho["by_language"].items()),
            f"- **By Type:** " + ", ".join(f"`{k}` {v['pass']}/{v['total']}" for k, v in ho["by_type"].items()),
            "",
        ]
        if ho.get("failures"):
            lines.append("### Frozen Held-Out Failures")
            for f in ho["failures"]:
                lines.append(f"- **#{f['id']}** [{f['language']}/{f['type']}] `{f['question']}` -> `{f['output'][:140]}`")
            lines.append("")

    hop = r.get("nl2sql_heldout_postfix")
    if hop:
        lines += [
            f"### Post-Fix Re-Run (`{hop.get('label', 'post-fix, no longer held-out')}` — `results/nl2sql_heldout_postfix.json`)",
            f"- **Score:** **{hop['passed']}/{hop['total']} ({hop['accuracy_pct']}%)**",
            "",
        ]

    pt = r.get("nl2sql_perturbation")
    if pt:
        lines += [
            "## 2. Perturbation Robustness (`results/nl2sql_perturbation.json`)",
            f"- **Seed:** {pt['seed']} | **Base Questions:** {pt['base_questions']} | **Total Perturbations:** {pt['total_perturbations']}",
            f"- **Identical Answers:** **{pt['identical_answers']}/{pt['total_perturbations']} ({pt['identical_pct']}%)**",
            "",
            "| Perturbation | Identical | Total | Rate (%) |",
            "|---|---:|---:|---:|",
        ]
        for k, v in pt["by_perturbation_kind"].items():
            lines.append(f"| `{k}` | {v['identical']} | {v['total']} | {v['identical_pct']}% |")
        lines.append("")

    ol = r.get("ollama_hybrid")
    if ol:
        lines += [
            "## 3. Optional Local Ollama Hybrid Check (`results/ollama_hybrid.json`)",
            f"- **Status:** **{ol['status']}** (`ollama_reachable={ol['ollama_reachable']}`)",
            f"- **Note:** Hybrid SQL generation is NOT verified on this build without Ollama running locally. Repro: `{' ; '.join(ol['repro_commands'])}`",
            "",
        ]

    fc = r.get("forecast_backtest")
    if fc:
        lines += [
            "## 4. Rolling-Origin Nested Forecast Backtest (`results/forecast_backtest.json`)",
            f"- **Folds:** {fc['folds_count']} ({', '.join(fc['holdout_months'])}) | **Zero Future Leakage**",
            f"- **Best Single Method:** `{fc['best_overall_method']}` | **Auto-Select Beats Seasonal Naive?** `{fc['auto_beats_seasonal_naive']}` -> **Default Method:** `{fc['default_forecast_method']}`",
            f"- **Empirical 80% Interval Coverage (later unseen folds):** **{fc['interval_80_calibration_pct']}%** across {fc['calibration_samples']} fold observations (`{fc.get('range_label', 'approximate range (not a guarantee)')}`)",
            "",
            "| Method | WAPE (%) | Bias (%) | Total Abs Error (units) | Product Wins |",
            "|---|---:|---:|---:|---:|",
        ]
        wins = fc.get("method_win_counts", {})
        for meth, mstats in fc["methods"].items():
            lines.append(
                f"| `{meth}` | {mstats['wape_pct']}% | {mstats['bias_pct']}% | {mstats['total_abs_error']} | {wins.get(meth, '-')} |"
            )
        lines.append("")
        lines += [
            "| ABC Tier | `seasonal_naive` WAPE | `blended_seasonal` WAPE | `croston_sba` WAPE | `auto_select` WAPE |",
            "|---|---:|---:|---:|---:|",
        ]
        for tier in ("A", "B", "C"):
            tm = fc["abc_tier_metrics"][tier]
            lines.append(
                f"| Tier {tier} | {tm['seasonal_naive']['wape_pct']}% | {tm['blended_seasonal']['wape_pct']}% | {tm['croston_sba']['wape_pct']}% | {tm['auto_select']['wape_pct']}% |"
            )
        lines.append("")
        cbl = fc.get("calibration_by_level", {})
        if cbl:
            lines += [
                "### Multi-Level Conformal Interval Calibration (Unseen Later Folds, Per ABC Tier)",
                "",
                "| Level | Overall Coverage | Tier A | Tier B | Tier C | Within ±10 pts? |",
                "|---:|---:|---:|---:|---:|:---:|",
            ]
            for lvl in ("50", "80", "90"):
                lv = cbl.get(lvl, {})
                bt_t = lv.get("by_tier", {})
                lines.append(
                    f"| {lvl}% | {lv.get('overall_pct')}% | {bt_t.get('A')}% | {bt_t.get('B')}% | {bt_t.get('C')}% | {'Yes' if lv.get('within_10pt') else 'No'} |"
                )
            lines.append("")

    rr = r.get("real_retail_backtest")
    if rr:
        lines += [
            "## 4b. Public Real-Data Sanity Check — UCI Online Retail (`results/real_retail_backtest.json`)",
            f"- **Source:** {rr['dataset_name']} ({rr['license']}, retrieved `{rr['retrieved_date']}`) | URL: `{rr['source_url']}`",
            f"- **Scope:** {rr['rows_raw']:,} raw rows -> {rr['rows_cleaned_top50_skus']:,} cleaned positive retail rows ({rr['skus_evaluated']} top SKUs, `{rr['date_min']}`..`{rr['date_max']}`)",
            f"- **Summary:** {rr['summary']} | **80% Interval Coverage:** {rr['interval_80_calibration_pct']}% ({rr['calibration_samples']} obs)",
            "",
            "| Method | WAPE (%) | Bias (%) | Total Abs Error (units) |",
            "|---|---:|---:|---:|",
        ]
        for meth, mstats in rr["methods"].items():
            lines.append(
                f"| `{meth}` | {mstats['wape_pct']}% | {mstats['bias_pct']}% | {mstats['total_abs_error']} |"
            )
        lines.append("")
        rr_cbl = rr.get("calibration_by_level", {})
        if rr_cbl:
            lines += [
                "| Level | Overall Coverage | Tier A | Tier B | Tier C | Within ±10 pts? |",
                "|---:|---:|---:|---:|---:|:---:|",
            ]
            for lvl in ("50", "80", "90"):
                lv = rr_cbl.get(lvl, {})
                bt_t = lv.get("by_tier", {})
                lines.append(
                    f"| {lvl}% | {lv.get('overall_pct')}% | {bt_t.get('A')}% | {bt_t.get('B')}% | {bt_t.get('C')}% | {'Yes' if lv.get('within_10pt') else 'No'} |"
                )
            lines.append("")

    ps = r.get("perf_scale")
    if ps:
        m = ps["machine"]
        lines += [
            "## 5. Scale & Memory Benchmark (`results/perf_scale.json`)",
            f"- **Machine:** {m['os']} | CPU cores={m['cpu_count']} | RAM total={m['total_ram_gb']} GB (avail={m['available_ram_gb']} GB)",
            f"- **Backend Cold Import:** {ps['backend_cold_import_ms']} ms | **Whisper Cache:** {ps['whisper_check']['whisper_latency_status']}",
            "",
            "| Rows | Cold Ingest (ms) | NL2SQL Median (ms) | NL2SQL p95 (ms) | Alerts (ms) | Peak RSS (MiB) |",
            "|---:|---:|---:|---:|---:|---:|",
        ]
        for b in ps["benchmarks"]:
            lines.append(
                f"| {b['rows']:,} | {b['cold_ingest_ms']} | {b['nl2sql_median_ms']} | {b['nl2sql_p95_ms']} | {b['alerts_ms']} | {b['peak_rss_mb']} |"
            )
        wt = ps.get("whisper_check", {}).get("whisper_timings_5s", {})
        if wt:
            lines += [
                "",
                "### Offline Whisper 5-Second Clip Benchmark (`local_files_only=True`, CPU int8)",
                "",
                "| Model | Status | Load (ms) | Transcribe 5s (ms) | RSS After (MiB) |",
                "|---|---|---:|---:|---:|",
            ]
            for mname, info in wt.items():
                lines.append(
                    f"| `{mname}` | {info.get('status')} | {info.get('load_ms', '-')} | {info.get('transcribe_5s_ms', '-')} | {info.get('rss_after_mb', '-')} |"
                )
        lines.append("")

    (ROOT / "docs" / "EVAL.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Synced {len(r)} result file(s) into docs/EVAL.json and docs/EVAL.md")


if __name__ == "__main__":
    main()
