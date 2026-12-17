"""
Rolling-origin nested forecast backtest evaluation script (Phase 9 A4).
Zero future leakage; evaluates seasonal_naive, moving_avg_3m, blended_seasonal,
croston_sba, and nested auto_select across 3 rolling folds with ABC tiers & 80% calibration.
Writes results/forecast_backtest.json cleanly.
"""

import json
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

    bt = ml.backtest_forecast("supermart_2yr_sales", holdout_months=3, folds=3)
    out = {
        "dataset": "supermart_2yr_sales.csv",
        "rows": 2635,
        "skus": 24,
        "folds_count": bt["folds_count"],
        "holdout_months": bt["holdout_months"],
        "fold_summaries": bt["fold_summaries"],
        "methods": bt["methods"],
        "abc_tier_metrics": bt["abc_tier_metrics"],
        "method_win_counts": bt["method_win_counts"],
        "best_overall_method": bt["best_overall_method"],
        "auto_beats_seasonal_naive": bt["auto_beats_seasonal_naive"],
        "default_forecast_method": bt["default_forecast_method"],
        "interval_80_calibration_pct": bt["interval_80_calibration_pct"],
        "calibration_samples": bt["calibration_samples"],
        "calibration_by_level": bt["calibration_by_level"],
        "calibrated_quantiles_by_tier": bt["calibrated_quantiles_by_tier"],
        "range_label": bt["range_label"],
        "summary": bt["summary"],
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "forecast_backtest.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    print(bt["summary"])
    print("Methods:", json.dumps(bt["methods"], indent=2))
    print("Method wins:", json.dumps(bt["method_win_counts"]))
    print(f"80% interval coverage: {bt['interval_80_calibration_pct']}% across {bt['calibration_samples']} obs")


if __name__ == "__main__":
    main()
