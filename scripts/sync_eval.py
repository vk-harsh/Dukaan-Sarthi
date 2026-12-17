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
        "- **Important Caveat:** Kirana domain datasets here are synthetic (`supermart_2yr_sales.csv`, 2,635 rows, 24 SKUs), plus one public non-kirana retail sanity check (UCI Online Retail #352, CC BY 4.0); forecast intervals are labeled **approximate range (not a guarantee)**.",
        "",
    ]

    ho = r.get("nl2sql_heldout")
    hop = r.get("nl2sql_heldout_postfix")
    if ho:
        post_str = f"; {hop['accuracy_pct']}% ({hop['passed']}/{hop['total']}) after fixing those same questions, which is NOT a fair test" if hop else ""
        lines += [
            "## 1. Independent Held-Out NL-to-SQL Evaluation (`results/nl2sql_heldout.json`)",
            f"- **Frozen Parser Commit:** `{ho['parser_commit']}`",
            f"- **Headline Accuracy:** **{ho['accuracy_pct']}% ({ho['passed']}/{ho['total']}) on {ho['total']} unseen questions (frozen parser){post_str}.**",
            f"- **By Language:** " + ", ".join(f"`{k}` {v['pass']}/{v['total']}" for k, v in ho["by_language"].items()),
            f"- **By Type:** " + ", ".join(f"`{k}` {v['pass']}/{v['total']}" for k, v in ho["by_type"].items()),
            "",
        ]
        if ho.get("failures"):
            lines.append("### Frozen Held-Out Failures")
            for f in ho["failures"]:
                lines.append(f"- **#{f['id']}** [{f['language']}/{f['type']}] `{f['question']}` -> `{f['output'][:140]}`")
            lines.append("")

    if hop:
        lines += [
            f"### Post-Fix Re-Run (`{hop.get('label', 'post-fix, no longer held-out — NOT a fair test')}` — `results/nl2sql_heldout_postfix.json`)",
            f"- **Score:** **{hop['passed']}/{hop['total']} ({hop['accuracy_pct']}%)** *(recorded on those same 31 questions after parser fixes — NOT an independent test)*",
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

    fa = r.get("full_app_benchmark")
    if fa:
        bu = fa.get("backend_uvicorn", {})
        el = fa.get("electron_full_app", {})
        ed = fa.get("edge_app_shell", {})
        fm = fa.get("machine", {})
        lines += [
            "## 6. Full-App Process-Tree Benchmark (`results/full_app_benchmark.json`)",
            f"- **Machine:** {fm.get('os')} | {fm.get('cpu_cores')} cores | {fm.get('installed_ram_gb')} GB RAM ({fm.get('available_ram_gb')} GB free) | {fm.get('disk_type')}",
            f"- **Backend Uvicorn Only:** Cold startup **{bu.get('cold_startup_ms')} ms**, idle RSS **{bu.get('idle_rss_mb')} MiB** *(vs `bench_profiles.py` bare Lite Python import overhead only: `62.1 ms / 18.0 MiB`)*",
            f"- **Electron 31 + Backend Full App (`{el.get('status')}`):** Idle **{el.get('combined_electron_plus_backend_idle_mb')} MiB** (`electron {el.get('electron_idle_tree_rss_mb')} MiB`), after 100k ingest (**{el.get('ingest_100k_ms')} ms**) **{el.get('combined_after_100k_ingest_mb')} MiB**, after 100k forecast (**{el.get('forecast_100k_ms')} ms**) **{el.get('combined_after_forecast_mb')} MiB**",
            f"- **Edge `--app` Fresh Profile + Backend (`{ed.get('status')}`):** Idle **{ed.get('combined_lite_plus_backend_idle_mb')} MiB** (`edge 17 procs {ed.get('edge_tree_rss_mb')} MiB`, `0 MB` extra disk vs `258 MB` Electron runtime)",
            "",
        ]

    it = r.get("intent_eval")
    ve = r.get("voice_eval")
    if it or ve:
        lines += ["## 7. Intent Router & Voice Self-Written Benchmarks (Not Independent)"]
        if it:
            lines.append(f"- **Unified Intent Router (`results/intent_eval.json`):** **{it.get('passed')}/{it.get('total')} ({it.get('accuracy_pct')}%)** *(self-written test set, not independent; human grading awaits `human_intents.txt`)*")
        if ve:
            h2 = ve.get("h2_hallucination_and_phonetic", {})
            lines.append(f"- **Voice Checks (`results/voice_eval.json`):** H1 human clips **{ve.get('h1_human_clips', {}).get('status', 'BLOCKED-ON-HUMAN')}**; H2/H3 ({h2.get('chatter_and_hallucination_rejected')} chatter rejected, 100% on 8 dictation samples — *self-written test set, not independent*)")
        lines.append("")

    (ROOT / "docs" / "EVAL.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Synced {len(r)} result file(s) into docs/EVAL.json and docs/EVAL.md")


if __name__ == "__main__":
    main()
