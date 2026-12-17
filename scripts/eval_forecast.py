"""
Walk-forward forecast backtest evaluation script (zero future leakage).
Compares seasonal_naive, moving_avg_3m, and blended_seasonal using WAPE
and appends the results table to docs/EVAL.md.
"""

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.ml_engine import create_ml_engine


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="dukaan_fc_eval_")
    ing = create_ingestion_skill(str(Path(tmp) / "fc_eval.duckdb"))
    ing.ingest_file(str(BACKEND_DIR / "sample_data" / "supermart_2yr_sales.csv"), table_name="supermart_2yr_sales")
    ml = create_ml_engine(ing)

    bt = ml.backtest_forecast("supermart_2yr_sales", holdout_months=3)
    section = [
        "",
        "## 2. Statistical Forecast Backtest (`scripts/eval_forecast.py`)",
        "",
        f"- **Dataset:** `supermart_2yr_sales.csv` (synthetic demo data, 2,635 rows, 24 SKUs)",
        f"- **Holdout Months (Zero Future Leakage):** {', '.join(bt['holdout_months'])}",
        f"- **Best Overall Method:** `{bt['best_overall_method']}`",
        "",
        "| Method | Overall WAPE (%) | Total Abs Error (units) |",
        "|---|---:|---:|",
    ]
    for meth, stats in bt["methods"].items():
        section.append(f"| `{meth}` | {stats['wape_pct']:.2f}% | {stats['total_abs_error']:.1f} |")

    eval_md = ROOT / "docs" / "EVAL.md"
    existing = eval_md.read_text(encoding="utf-8") if eval_md.exists() else "# Evaluation Results (`docs/EVAL.md`)\n"
    marker = "\n## 2. Statistical Forecast Backtest"
    if marker in existing:
        existing = existing[:existing.index(marker)]
    eval_md.write_text(existing.rstrip() + "\n" + "\n".join(section) + "\n", encoding="utf-8")
    print("\n".join(section))


if __name__ == "__main__":
    main()
