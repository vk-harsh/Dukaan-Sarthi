"""
Phase 9 A5 (P1): Real public retail dataset sanity check (UCI Online Retail).
Downloads https://archive.ics.uci.edu/static/public/352/online+retail.zip (CC BY 4.0)
into system temp (never tracked in git), runs the exact same 3-fold zero-leakage
backtest protocol (ml.backtest_forecast), and writes results/real_retail_backtest.json.
"""

import json
import sys
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.ml_engine import create_ml_engine

UCI_URL = "https://archive.ics.uci.edu/static/public/352/online+retail.zip"
SOURCE_META = {
    "dataset_name": "UCI Online Retail (ID 352)",
    "authors": "Daqing Chen, Sai Liang Sain, Kun Guo (2012)",
    "source_url": UCI_URL,
    "license": "CC BY 4.0",
    "retrieved_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
}


def main() -> None:
    cache_dir = Path(tempfile.gettempdir()) / "dukaan_a5_uci"
    cache_dir.mkdir(parents=True, exist_ok=True)
    zip_path = cache_dir / "online_retail.zip"
    xlsx_path = cache_dir / "Online Retail.xlsx"
    csv_path = cache_dir / "uci_retail_clean.csv"

    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)

    if not xlsx_path.exists():
        print(f"Downloading UCI Online Retail from {UCI_URL} ...")
        req = urllib.request.Request(UCI_URL, headers={"User-Agent": "DukaanSarthi-Eval/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            zip_path.write_bytes(resp.read())
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(cache_dir)

    raw_df = pd.read_excel(xlsx_path, engine="openpyxl")
    rows_raw = int(len(raw_df))

    # Clean returns/cancellations and zero/negative prices; keep positive retail sales
    df = raw_df.dropna(subset=["InvoiceDate", "Description", "Quantity", "UnitPrice"]).copy()
    df = df[~df["InvoiceNo"].astype(str).str.startswith("C")]
    df = df[(df["Quantity"] > 0) & (df["UnitPrice"] > 0)]

    # Normalize schema columns compatible with bi_engine auto-detection
    df["product_name"] = df["Description"].astype(str).str.strip()
    df["date"] = pd.to_datetime(df["InvoiceDate"]).dt.strftime("%Y-%m-%d")
    df["quantity"] = df["Quantity"].astype(float)
    df["unit_price"] = df["UnitPrice"].astype(float)
    df["total_amount"] = (df["quantity"] * df["unit_price"]).round(2)

    # Evaluate top 50 SKUs by transaction frequency to cover fast/medium/slow items cleanly
    top_skus = df["product_name"].value_counts().head(50).index.tolist()
    sub = df[df["product_name"].isin(top_skus)][["date", "product_name", "quantity", "unit_price", "total_amount"]].copy()
    sub.to_csv(csv_path, index=False, encoding="utf-8")

    db_dir = tempfile.mkdtemp(prefix="dukaan_a5_db_")
    ing = create_ingestion_skill(str(Path(db_dir) / "uci_eval.duckdb"))
    ing.ingest_file(str(csv_path), table_name="uci_online_retail")
    ml = create_ml_engine(ing)

    bt = ml.backtest_forecast("uci_online_retail", holdout_months=2, folds=3)
    out = {
        **SOURCE_META,
        "status": "VERIFIED",
        "rows_raw": rows_raw,
        "rows_cleaned_top50_skus": int(len(sub)),
        "skus_evaluated": int(sub["product_name"].nunique()),
        "date_min": str(sub["date"].min()),
        "date_max": str(sub["date"].max()),
        "folds_count": bt["folds_count"],
        "fold_summaries": bt["fold_summaries"],
        "methods": bt["methods"],
        "abc_tier_metrics": bt["abc_tier_metrics"],
        "method_win_counts": bt["method_win_counts"],
        "best_overall_method": bt["best_overall_method"],
        "auto_beats_seasonal_naive": bt["auto_beats_seasonal_naive"],
        "interval_80_calibration_pct": bt["interval_80_calibration_pct"],
        "calibration_samples": bt["calibration_samples"],
        "calibration_by_level": bt["calibration_by_level"],
        "calibrated_quantiles_by_tier": bt["calibrated_quantiles_by_tier"],
        "range_label": bt["range_label"],
        "summary": bt["summary"],
    }
    (res_dir / "real_retail_backtest.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("status", "rows_raw", "rows_cleaned_top50_skus", "best_overall_method", "methods", "summary")}, indent=2))


if __name__ == "__main__":
    main()
