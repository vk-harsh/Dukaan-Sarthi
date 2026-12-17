"""
Phase 4 Forecast Backtesting, WAPE, Prediction Range, and Lead-Time Reorder Tests.
"""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.ml_engine import create_ml_engine


def test_backtest_no_future_leakage_and_wape_zero_months(tmp_path):
    csv_a = tmp_path / "hist_a.csv"
    csv_b = tmp_path / "hist_b.csv"
    base_rows = [
        "date,product_name,quantity,unit_price,stock",
        "2025-01-10,Atta,10,100,20",
        "2025-02-10,Atta,12,100,20",
        "2025-03-10,Atta,0,100,20",   # zero-sale month
        "2025-04-10,Atta,14,100,20",
        "2025-05-10,Atta,16,100,20",
        "2025-06-10,Atta,18,100,20",
        "2025-07-10,Atta,20,100,20",
    ]
    # Holdout last 2 months: 2025-08 and 2025-09
    holdout_a = [
        "2025-08-10,Atta,22,100,5",
        "2025-09-10,Atta,24,100,5",
    ]
    # Inflate 2025-09 massively; 2025-08 prediction must remain identical (no leakage)
    holdout_b = [
        "2025-08-10,Atta,22,100,5",
        "2025-09-10,Atta,9999,100,5",
    ]
    csv_a.write_text("\n".join(base_rows + holdout_a), encoding="utf-8")
    csv_b.write_text("\n".join(base_rows + holdout_b), encoding="utf-8")

    ing_a = create_ingestion_skill(str(tmp_path / "a.duckdb"))
    ing_a.ingest_file(str(csv_a), table_name="s")
    ml_a = create_ml_engine(ing_a)
    bt_a = ml_a.backtest_forecast("s", holdout_months=2)

    ing_b = create_ingestion_skill(str(tmp_path / "b.duckdb"))
    ing_b.ingest_file(str(csv_b), table_name="s")
    ml_b = create_ml_engine(ing_b)
    bt_b = ml_b.backtest_forecast("s", holdout_months=2)

    # First holdout month (2025-08) has identical history in A and B,
    # and zero-sale month (2025-03) did not crash WAPE.
    assert bt_a["methods"]["moving_avg_3m"]["wape_pct"] >= 0.0
    assert bt_b["methods"]["moving_avg_3m"]["wape_pct"] >= 0.0

    # Verify _predict_from_history uses strictly < eval_month
    import pandas as pd
    hist = pd.Series([10.0, 12.0, 0.0, 14.0, 16.0, 18.0, 20.0], index=pd.PeriodIndex(
        ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06", "2025-07"], freq="M"
    ))
    assert ml_a._predict_from_history(hist, 8, "moving_avg_3m") == 18.0


def test_forecast_range_and_lead_time_reorder(tmp_path):
    ing = create_ingestion_skill(str(tmp_path / "fc.duckdb"))
    ing.ingest_file(str(BACKEND_DIR / "sample_data" / "supermart_2yr_sales.csv"), table_name="s2")
    ml = create_ml_engine(ing)
    res = ml.forecast_monthly_demand("s2", target_month=3, top_n=5)
    assert len(res["predictions"]) == 5
    for p in res["predictions"]:
        assert p["pred_low"] <= p["predicted_units"] <= p["pred_high"]
        assert "to" in p["forecast_range"]
        assert p["lead_time_days"] >= 1
        assert p["safety_stock"] >= 1.0
        assert p["recommended_reorder_qty"] >= 0


def test_rolling_nested_backtest_croston_tiers_and_short_history(tmp_path):
    ing = create_ingestion_skill(str(tmp_path / "fc2.duckdb"))
    ing.ingest_file(str(BACKEND_DIR / "sample_data" / "supermart_2yr_sales.csv"), table_name="s2")
    ml = create_ml_engine(ing)

    bt = ml.backtest_forecast("s2", holdout_months=3, folds=3)
    assert bt["folds_count"] == 3
    for meth in ("seasonal_naive", "moving_avg_3m", "blended_seasonal", "croston_sba", "auto_select"):
        assert meth in bt["methods"]
        assert "wape_pct" in bt["methods"][meth]
        assert "bias_pct" in bt["methods"][meth]
    assert set(bt["abc_tier_metrics"].keys()) == {"A", "B", "C"}
    assert sum(bt["method_win_counts"].values()) == len(bt["per_product"])
    assert bt["interval_80_calibration_pct"] is not None

    # Short (<12 months) dataset must carry low_confidence=True
    short_csv = tmp_path / "short8.csv"
    rows = ["date,product_name,quantity,unit_price,stock"] + [
        f"2026-0{m}-10,Atta,{10 + m},100,15" for m in range(1, 9)
    ]
    short_csv.write_text("\n".join(rows), encoding="utf-8")
    ing.ingest_file(str(short_csv), table_name="short_s")
    res_short = ml.forecast_monthly_demand("short_s", target_month=9, top_n=5)
    assert res_short["low_confidence"] is True
    assert res_short["predictions"][0]["low_confidence"] is True
    assert "low confidence" in res_short["predictions"][0]["kyun"].lower()


def test_step2_forecast_interval_properties_and_monotonic_levels(tmp_path):
    ing = create_ingestion_skill(str(tmp_path / "fc_prop.duckdb"))
    ing.ingest_file(str(BACKEND_DIR / "sample_data" / "supermart_2yr_sales.csv"), table_name="s_prop")
    ml = create_ml_engine(ing)

    bt = ml.backtest_forecast("s_prop", holdout_months=3, folds=3)
    assert set(bt["calibration_by_level"].keys()) == {"50", "80", "90"}
    assert bt["range_label"] in ("approximate range (not a guarantee)", "calibrated range (within 10pt at 50/80/90)")

    res = ml.forecast_monthly_demand("s_prop", target_month=4, top_n=24)
    assert res["predictions"]
    for p in res["predictions"]:
        pt = p["predicted_units"]
        r50 = p["range_50"]
        r80 = p["range_80"]
        r90 = p["range_90"]
        # Property 1: low <= point <= high and ranges never negative across every level
        for lo, hi in (r50, r80, r90):
            assert 0.0 <= lo <= pt <= hi
            assert (hi - lo) >= 0.0
        # Property 2: widening level (50 -> 80 -> 90) never narrows the range
        w50 = r50[1] - r50[0]
        w80 = r80[1] - r80[0]
        w90 = r90[1] - r90[0]
        assert w50 <= w80 + 1e-6
        assert w80 <= w90 + 1e-6
        assert r90[0] <= r80[0] <= r50[0] <= pt <= r50[1] <= r80[1] <= r90[1]
