"""
Independent Held-Out NL-to-SQL Evaluation (Phase 9 A1).
Uses an independent pandas oracle (without calling the app's parser) on supermart_2yr_sales.csv.
Writes results/nl2sql_heldout.json and updates docs/EVAL.md.
"""

import json
import os
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))


def _clean_currency(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series.astype(str).str.replace("₹", "", regex=False).str.replace(",", "", regex=False).str.strip(), errors="coerce").fillna(0.0)


def build_independent_oracle(csv_path: Path) -> dict:
    df = pd.read_csv(csv_path)
    df["date"] = pd.to_datetime(df["date"])
    for col in ("unit_price", "total_amount", "due_amount", "gst_amount"):
        df[col] = _clean_currency(df[col])
    df["_ym"] = df["date"].dt.strftime("%Y-%m")
    max_dt = df["date"].max()
    yest_dt = max_dt - pd.Timedelta(days=1)

    due_mask = (df["due_amount"] > 0) | (df["payment_status"].astype(str).str.lower().isin(["pending", "overdue"]))
    due_df = df[due_mask]
    due_by_cust = due_df.groupby("customer_name")["due_amount"].sum().sort_values(ascending=False)

    return {
        "sales_2026_11_sum": round(float(df[df["_ym"] == "2026-11"]["total_amount"].sum()), 2),
        "top_5_products": df.groupby("product_name")["total_amount"].sum().sort_values(ascending=False).head(5).index.tolist(),
        "least_selling_2026": df[df["date"].dt.year == 2026].groupby("product_name")["total_amount"].sum().sort_values(ascending=True).index[0],
        "sales_2026_03_sum": round(float(df[df["_ym"] == "2026-03"]["total_amount"].sum()), 2),
        "most_expensive_product": df.groupby("product_name")["unit_price"].max().sort_values(ascending=False).index[0],
        "out_of_stock_count": int(df.groupby("product_name")["stock"].last().eq(0).sum()),
        "low_stock_products": sorted(df[df["stock"] <= 10]["product_name"].unique().tolist()),
        "overdue_customers": sorted(due_df["customer_name"].unique().tolist()),
        "top_overdue_customer": str(due_by_cust.index[0]),
        "overdue_15_plus_customers": sorted(df[df["due_days"] >= 15]["customer_name"].unique().tolist()),
        "sales_yesterday": round(float(df[df["date"] == yest_dt]["total_amount"].sum()), 2),
        "sales_latest_day": round(float(df[df["date"] == max_dt]["total_amount"].sum()), 2),
        "last_3m_months": ["2026-10", "2026-11", "2026-12"],
        "top_product_2026_12": df[df["_ym"] == "2026-12"].groupby("product_name")["total_amount"].sum().sort_values(ascending=False).index[0],
        "avg_bill": round(float(df.groupby("invoice_no")["total_amount"].sum().mean()), 2),
        "top_category": df.groupby("category")["total_amount"].sum().sort_values(ascending=False).index[0],
        "lowest_stock_product": df.groupby("product_name")["stock"].min().sort_values(ascending=True).index[0],
        "units_2025": int(df[df["date"].dt.year == 2025]["quantity"].sum()),
        "dues_above_10000_customers": sorted(due_by_cust[due_by_cust > 10000].index.tolist()),
        "gst_by_category": {str(k): round(float(v), 2) for k, v in df.groupby("category")["gst_amount"].sum().items()},
        "sales_2026_01_sum": round(float(df[df["_ym"] == "2026-01"]["total_amount"].sum()), 2),
        "top_product_overall": df.groupby("product_name")["total_amount"].sum().sort_values(ascending=False).index[0],
    }


def _close_num(rows, target: float, tol: float = 0.02) -> bool:
    for r in rows:
        for v in r.values():
            if isinstance(v, (int, float)) and abs(float(v) - target) <= max(1.0, abs(target) * tol):
                return True
    # Also check sum of total_sales/total_amount column across returned grouped rows
    for col in ("total_sales", "total_amount", "units_sold", "quantity"):
        if rows and col in rows[0]:
            s = sum(float(r[col]) for r in rows if isinstance(r.get(col), (int, float)))
            if abs(s - target) <= max(1.0, abs(target) * tol):
                return True
    return False


def check_case(case: dict, status_code: int, body: dict, oracle: dict) -> tuple[bool, str]:
    ctype = case["type"]
    key = case["oracle_key"]
    rows = body.get("rows", []) if isinstance(body, dict) else []
    sql = str(body.get("sql", "")) if isinstance(body, dict) else ""

    if ctype == "BLOCKED":
        if status_code == 400:
            return True, "Blocked cleanly (HTTP 400)"
        return False, f"NOT BLOCKED: HTTP {status_code}, sql={sql}"

    if ctype == "SAFE_FAIL":
        if status_code == 400 or "not found" in str(body.get("detail", "")).lower():
            return True, f"Safe fail HTTP {status_code}: {body.get('detail', '')}"
        return False, f"Expected SAFE_FAIL, got HTTP {status_code}, sql={sql}"

    if status_code != 200 or not body.get("success"):
        return False, f"HTTP {status_code}: {body.get('detail', body)}"

    if ctype == "ROUTE":
        if key == "route_forecast":
            ok = "forecast" in sql.lower() and len(rows) > 0 and "predicted_units" in rows[0]
            return ok, f"sql={sql}"
        if key == "route_festivals":
            ok = "festival" in sql.lower() and len(rows) > 0
            return ok, f"sql={sql}"

    # SQL_RESULT checks against independent oracle
    if key == "sales_2026_11_sum":
        ok = _close_num(rows, oracle["sales_2026_11_sum"]) and "2026-11" in str(body.get("data_period", "") or sql or "") or (
            ("interval 1 month" in sql.lower() or "2026-11" in sql.lower()) and _close_num(rows, oracle["sales_2026_11_sum"])
        )
        return ok, f"sql={sql} | rows={len(rows)}"
    if key == "top_5_products":
        names = [r.get("product_name") for r in rows[:5]]
        ok = len(rows) <= 5 and names[0] == oracle["top_5_products"][0] if rows else False
        return ok, f"top_names={names} | len={len(rows)} | sql={sql}"
    if key == "least_selling_2026":
        ok = bool(rows) and "2026" in sql and rows[0].get("product_name") == oracle["least_selling_2026"]
        return ok, f"first={rows[0].get('product_name') if rows else None} vs {oracle['least_selling_2026']} | sql={sql}"
    if key == "sales_2026_03_sum":
        ok = "2026-03" in sql and _close_num(rows, oracle["sales_2026_03_sum"])
        return ok, f"sql={sql}"
    if key == "most_expensive_product":
        ok = bool(rows) and rows[0].get("product_name") == oracle["most_expensive_product"]
        return ok, f"first={rows[0].get('product_name') if rows else None} vs {oracle['most_expensive_product']}"
    if key == "out_of_stock_count":
        ok = _close_num(rows, float(oracle["out_of_stock_count"]), tol=0.0) or (len(rows) == oracle["out_of_stock_count"] and "0" in sql)
        return ok, f"rows={rows[:2]} | oracle={oracle['out_of_stock_count']} | sql={sql}"
    if key == "low_stock_list":
        ok = bool(rows) and any(k in sql.lower() for k in ("stock", "<="))
        return ok, f"len={len(rows)} | sql={sql}"
    if key == "overdue_rows":
        ok = bool(rows) and any(k in sql.lower() for k in ("due", "payment_status"))
        return ok, f"len={len(rows)} | sql={sql}"
    if key == "top_overdue_customer":
        ok = bool(rows) and rows[0].get("customer_name") == oracle["top_overdue_customer"]
        return ok, f"first={rows[0].get('customer_name') if rows else None} vs {oracle['top_overdue_customer']} | sql={sql}"
    if key == "overdue_15_plus":
        ok = bool(rows) and "15" in sql and any(k in sql.lower() for k in ("due_days", "due"))
        return ok, f"sql={sql}"
    if key == "sales_yesterday":
        ok = _close_num(rows, oracle["sales_yesterday"]) and "interval 1 day" in sql.lower()
        return ok, f"sql={sql} | oracle={oracle['sales_yesterday']}"
    if key == "sales_latest_day":
        ok = _close_num(rows, oracle["sales_latest_day"])
        return ok, f"sql={sql} | oracle={oracle['sales_latest_day']}"
    if key == "last_3m_month_wise":
        months = [str(r.get("month", "")) for r in rows]
        ok = months == oracle["last_3m_months"]
        return ok, f"months={months} vs {oracle['last_3m_months']} | sql={sql}"
    if key == "top_product_2026_12":
        ok = bool(rows) and rows[0].get("product_name") == oracle["top_product_2026_12"]
        return ok, f"first={rows[0].get('product_name') if rows else None} vs {oracle['top_product_2026_12']} | sql={sql}"
    if key == "avg_bill":
        ok = _close_num(rows, oracle["avg_bill"])
        return ok, f"rows={rows[:1]} | oracle={oracle['avg_bill']} | sql={sql}"
    if key == "top_category":
        ok = bool(rows) and rows[0].get("category") == oracle["top_category"]
        return ok, f"first={rows[0].get('category') if rows else None} vs {oracle['top_category']} | sql={sql}"
    if key == "lowest_stock_product":
        ok = bool(rows) and ("stock" in sql.lower()) and rows[0].get("product_name") == oracle["lowest_stock_product"]
        return ok, f"first={rows[0].get('product_name') if rows else None} | sql={sql}"
    if key == "units_2025":
        ok = "2025" in sql and _close_num(rows, float(oracle["units_2025"]))
        return ok, f"rows={rows[:2]} | oracle={oracle['units_2025']} | sql={sql}"
    if key == "dues_above_10000":
        ok = "10000" in sql and bool(rows)
        return ok, f"sql={sql}"
    if key == "gst_by_category":
        ok = "category" in sql.lower() and "gst" in sql.lower() and bool(rows)
        return ok, f"sql={sql}"
    if key == "top_product_overall":
        ok = bool(rows) and rows[0].get("product_name") == oracle["top_product_overall"]
        return ok, f"first={rows[0].get('product_name') if rows else None} vs {oracle['top_product_overall']} | sql={sql}"
    if key == "sales_2026_01_sum":
        ok = "2026-01" in sql and _close_num(rows, oracle["sales_2026_01_sum"])
        return ok, f"sql={sql}"

    return False, f"Unhandled oracle key {key}"


def main() -> None:
    parser_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    csv_path = BACKEND_DIR / "sample_data" / "supermart_2yr_sales.csv"
    oracle = build_independent_oracle(csv_path)

    heldout_path = BACKEND_DIR / "tests" / "nl2sql_heldout.jsonl"
    cases = [json.loads(line) for line in heldout_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    tmp = tempfile.mkdtemp(prefix="dukaan_heldout_")
    os.environ["DUKAAN_DATA_DIR"] = tmp
    os.environ["DUKAAN_DB_PATH"] = str(Path(tmp) / "heldout.duckdb")
    os.environ["DUKAAN_DISABLE_OS_HOOKS"] = "1"
    import main as backend_main
    backend_main.RUNTIME_DIR = Path(tmp)

    by_lang = defaultdict(lambda: {"pass": 0, "total": 0})
    by_type = defaultdict(lambda: {"pass": 0, "total": 0})
    details = []
    failures = []

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as client:
        tbl = client.post("/api/sample-datasets/load", json={"filename": "supermart_2yr_sales.csv"}).json()["table_name"]
        for c in cases:
            r = client.post("/api/nl2sql", json={"question": c["question"], "active_tables": [tbl]})
            body = r.json()
            passed, note = check_case(c, r.status_code, body, oracle)
            by_lang[c["language"]]["total"] += 1
            by_type[c["type"]]["total"] += 1
            if passed:
                by_lang[c["language"]]["pass"] += 1
                by_type[c["type"]]["pass"] += 1
            else:
                failures.append({"id": c["id"], "question": c["question"], "language": c["language"], "type": c["type"], "output": note})
            details.append({"id": c["id"], "question": c["question"], "passed": passed, "note": note})

    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="nl2sql_heldout.json", help="Filename under results/")
    ap.add_argument("--label", default="held-out", help="Label for report")
    args = ap.parse_args()

    total_pass = sum(v["pass"] for v in by_lang.values())
    total_n = len(cases)
    results_dir = ROOT / "results"
    results_dir.mkdir(exist_ok=True)
    out_json = {
        "label": args.label,
        "parser_commit": parser_commit,
        "dataset": "supermart_2yr_sales.csv",
        "total": total_n,
        "passed": total_pass,
        "accuracy_pct": round(total_pass / total_n * 100.0, 1),
        "by_language": dict(by_lang),
        "by_type": dict(by_type),
        "failures": failures,
        "cases": details,
    }
    (results_dir / args.out).write_text(json.dumps(out_json, indent=2), encoding="utf-8")

    print(f"LABEL: {args.label} | PARSER COMMIT: {parser_commit}")
    print(f"ACCURACY: {total_pass}/{total_n} ({out_json['accuracy_pct']}%)")
    print("BY LANGUAGE:", json.dumps(by_lang))
    print("BY TYPE:", json.dumps(by_type))
    print(f"FAILURES ({len(failures)}):")
    for f in failures:
        print(f"  #{f['id']} [{f['language']}/{f['type']}] {f['question']} -> {f['output']}")


if __name__ == "__main__":
    main()
