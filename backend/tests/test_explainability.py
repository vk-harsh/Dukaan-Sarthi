"""
Phase 2 Explainability Tests:
- Deterministic SQLGlot AST explanation (`Samjhao`) across 20+ queries.
- `"kyun"` reasons on alerts, forecasts, and pricing suggestions match exact computed values.
- `POST /api/explain` endpoint and `samjhao` voice fast-path.
"""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.nl_to_sql import create_nl_to_sql_skill
from asistent.voice import create_voice_skill


SAMPLE_SQL_CASES = [
    "SELECT * FROM sales LIMIT 500",
    "SELECT product_name, SUM(total_amount) AS total_sales FROM sales GROUP BY product_name ORDER BY total_sales DESC LIMIT 10",
    "SELECT product_name, SUM(total_amount) AS total_sales FROM sales GROUP BY product_name ORDER BY total_sales ASC LIMIT 10",
    "SELECT category, SUM(total_amount) AS total_sales FROM sales GROUP BY category ORDER BY total_sales DESC LIMIT 50",
    "SELECT payment_mode, SUM(total_amount) AS total_sales FROM sales GROUP BY payment_mode ORDER BY total_sales DESC LIMIT 50",
    "SELECT product_name, AVG(margin_pct) AS avg_margin FROM sales GROUP BY product_name ORDER BY avg_margin DESC LIMIT 20",
    "SELECT product_name, SUM(gst_amount) AS total_gst FROM sales GROUP BY product_name ORDER BY total_gst DESC LIMIT 20",
    "SELECT gst_rate, SUM(total_amount) AS taxable_sales FROM sales GROUP BY gst_rate ORDER BY gst_rate ASC LIMIT 10",
    "SELECT product_name, MAX(unit_price) AS unit_price FROM sales GROUP BY product_name ORDER BY unit_price DESC LIMIT 5",
    "SELECT product_name, MIN(unit_price) AS unit_price FROM sales GROUP BY product_name ORDER BY unit_price ASC LIMIT 5",
    "SELECT product_name, stock FROM sales WHERE stock <= 10 ORDER BY stock ASC LIMIT 50",
    "SELECT customer_name, due_days, due_amount FROM sales WHERE due_days > 0 ORDER BY due_days DESC LIMIT 50",
    "SELECT SUM(total_amount) AS total_sales, COUNT(*) AS orders FROM sales LIMIT 500",
    "SELECT COUNT(*) AS total_count FROM sales LIMIT 500",
    "SELECT date, SUM(total_amount) AS total_sales FROM sales GROUP BY date ORDER BY date ASC LIMIT 100",
    "SELECT strftime(CAST(date AS DATE), '%Y-%m') AS month, SUM(total_amount) AS total_sales FROM sales GROUP BY month ORDER BY month ASC LIMIT 24",
    "SELECT product_name, SUM(total_amount) AS total_sales FROM sales WHERE strftime(CAST(date AS DATE), '%Y-%m') = '2026-11' GROUP BY product_name ORDER BY total_sales DESC LIMIT 50",
    "SELECT store_location, SUM(total_amount) AS total_sales FROM sales GROUP BY store_location ORDER BY total_sales DESC LIMIT 10",
    "SELECT product_name, SUM(quantity) AS units_sold FROM sales WHERE EXTRACT(MONTH FROM CAST(date AS DATE)) = 3 GROUP BY product_name ORDER BY units_sold DESC LIMIT 20",
    "SELECT product_name, SUM(total_amount) AS total_sales FROM sales WHERE strftime(CAST(date AS DATE), '%Y') = '2026' GROUP BY product_name ORDER BY total_sales DESC LIMIT 100",
]


@pytest.mark.parametrize("sql", SAMPLE_SQL_CASES)
def test_explain_sql_20_queries_deterministic(sql):
    ing = create_ingestion_skill(":memory:")
    nl = create_nl_to_sql_skill(ing)
    exp_res = nl.explain_sql(sql)
    assert exp_res["tables"] == ["sales"]
    assert len(exp_res["steps"]) >= 2
    assert len(exp_res["line_explanations"]) >= 2
    assert exp_res["summary_hinglish"]
    assert exp_res["summary_english"]


def test_kyun_reasons_contain_exact_computed_numbers(tmp_path, monkeypatch):
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "exp.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        t = c.post("/api/sample-datasets/load", json={"filename": "supermart_2yr_sales.csv"}).json()["table_name"]

        alerts = c.get(f"/api/ml/alerts/{t}").json()
        for a in alerts["alerts"]:
            assert a.get("kyun")
        for r in alerts["reorder_suggestions"]:
            assert str(r["recommended_reorder_qty"]) in r["kyun"]

        fc = c.post("/api/ml/forecast", json={"table_name": t, "target_month": 3, "top_n": 5}).json()
        for p in fc["predictions"]:
            assert str(p["predicted_units"]) in p["kyun"]
            assert str(p["recent_3m_avg_units"]) in p["kyun"]

        pr = c.get(f"/api/ml/pricing/{t}").json()
        for s in pr["suggestions"]:
            assert s["action"] in s["kyun"]
            assert f"{s['daily_velocity']:.2f}" in s["kyun"]

        exp_api = c.post("/api/explain", json={"sql": f"SELECT product_name, SUM(total_amount) AS total_sales FROM {t} GROUP BY product_name ORDER BY total_sales DESC LIMIT 10"})
        assert exp_api.status_code == 200
        assert exp_api.json()["tables"] == [t]


def test_voice_samjhao_fast_path():
    v = create_voice_skill()
    assert v._match_fast_path("Samjhao ye!") == "samjhao"
    assert v._match_fast_path("explain this") == "samjhao"
