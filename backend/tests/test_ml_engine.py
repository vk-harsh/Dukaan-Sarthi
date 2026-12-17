"""
Tests for LocalMLEngine (seasonal demand forecasting, proactive alerts/reorder/dues,
supply-demand pricing, ABC-XYZ segmentation, market basket) and ML FastAPI routes.
"""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "test_ml.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")

    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        yield c


def _load_2yr_sample(client: TestClient) -> str:
    r = client.post("/api/sample-datasets/load", json={"filename": "supermart_2yr_sales.csv"})
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    return body["table_name"]


def test_ml_alerts_reorder_and_overdue(client):
    table = _load_2yr_sample(client)
    r = client.get(f"/api/ml/alerts/{table}")
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert len(body["alerts"]) > 0
    assert len(body["reorder_suggestions"]) > 0
    assert len(body["overdue_payments"]) > 0
    assert body["counts"]["critical"] + body["counts"]["high"] + body["counts"]["medium"] == len(body["alerts"])


def test_ml_seasonal_forecast_2yr(client):
    table = _load_2yr_sample(client)
    r = client.post(
        "/api/ml/forecast",
        json={"table_name": table, "question": "Predict top selling product in March", "top_n": 5},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["target_month"] == 3
    assert body["target_month_name"] == "Mar"
    assert body["months_analyzed"] >= 12
    assert len(body["predictions"]) == 5
    assert any(p["used_prior_year_seasonality"] for p in body["predictions"])


def test_ml_supply_demand_pricing(client):
    table = _load_2yr_sample(client)
    r = client.get(f"/api/ml/pricing/{table}")
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert len(body["suggestions"]) > 0
    actions = {s["action"] for s in body["suggestions"]}
    assert actions.issubset({"increase", "decrease", "hold"})
    assert body["counts"]["increase"] + body["counts"]["decrease"] + body["counts"]["hold"] >= len(body["suggestions"])
    assert body["counts"]["increase"] > 0 and body["counts"]["decrease"] > 0


def test_ml_segments_and_basket(client):
    table = _load_2yr_sample(client)
    seg = client.get(f"/api/ml/segments/{table}")
    assert seg.status_code == 200
    assert seg.json()["success"] is True
    assert len(seg.json()["segments"]) > 0

    bas = client.get(f"/api/ml/basket/{table}")
    assert bas.status_code == 200
    assert bas.json()["success"] is True
    assert len(bas.json()["pairs"]) > 0


def test_nl2sql_routes_forecast_and_pricing(client):
    table = _load_2yr_sample(client)

    f_res = client.post(
        "/api/nl2sql",
        json={"question": "Predict most selling product in March", "active_tables": [table]},
    )
    assert f_res.status_code == 200
    assert f_res.json()["success"] is True
    assert len(f_res.json()["rows"]) > 0

    p_res = client.post(
        "/api/nl2sql",
        json={"question": "Suggest price increase or decrease based on supply and demand", "active_tables": [table]},
    )
    assert p_res.status_code == 200
    assert p_res.json()["success"] is True
    assert len(p_res.json()["rows"]) > 0


def test_nl2sql_future_actual_sales_returns_empty(client):
    table = _load_2yr_sample(client)
    res = client.post(
        "/api/nl2sql",
        json={"question": "show actual sales for January 2027", "active_tables": [table]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert "2027-01" in body["sql"]
    assert body["rows"] == []


def test_nl2sql_overdue_payments_and_missing_column_guard(client):
    table = _load_2yr_sample(client)

    overdue = client.post(
        "/api/nl2sql",
        json={"question": "Show overdue payments", "active_tables": [table]},
    )
    assert overdue.status_code == 200
    assert len(overdue.json()["rows"]) > 0

    dated_top = client.post(
        "/api/nl2sql",
        json={"question": "Top selling products in March 2026", "active_tables": [table]},
    )
    assert dated_top.status_code == 200
    assert "2026-03" in dated_top.json()["sql"]
    assert len(dated_top.json()["rows"]) > 0

    missing = client.post(
        "/api/nl2sql",
        json={"question": "Total employee salary by month", "active_tables": [table]},
    )
    assert missing.status_code == 400


def test_market_owner_features_and_hinglish_voice_normalization(client):
    table = _load_2yr_sample(client)

    alerts = client.get(f"/api/ml/alerts/{table}").json()
    assert "morning_briefing" in alerts
    assert alerts["morning_briefing"]["whatsapp_url"].startswith("https://wa.me/?text=")
    assert alerts["overdue_payments"][0]["whatsapp_url"].startswith("https://wa.me/?text=")

    fest = client.get(f"/api/ml/festivals/{table}?target_month=11")
    assert fest.status_code == 200
    assert "Diwali" in fest.json()["festival"]
    assert len(fest.json()["plans"]) > 0

    clr = client.get(f"/api/ml/clearance/{table}")
    assert clr.status_code == 200
    assert len(clr.json()["combos"]) > 0

    gst = client.get(f"/api/ml/gst/{table}")
    assert gst.status_code == 200
    assert len(gst.json()["slabs"]) > 0
    assert gst.json()["totals"]["total_gst"] > 0

    # Hinglish phonetic typos + relative "pichle mahine"
    typo_q = client.post(
        "/api/nl2sql",
        json={"question": "Subssay kama itam kiya bittai myro", "active_tables": [table]},
    )
    assert typo_q.status_code == 200
    assert "ORDER BY" in typo_q.json()["sql"]
    assert "ASC" in typo_q.json()["sql"]

    last_m = client.post(
        "/api/nl2sql",
        json={"question": "pichle mahine ki total sales", "active_tables": [table]},
    )
    assert last_m.status_code == 200
    assert "INTERVAL 1 MONTH" in last_m.json()["sql"]
    assert len(last_m.json()["rows"]) > 0


def test_pricing_mrp_cap_and_cost_margin_floor(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "mrp.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    from bi_engine.ingestion import create_ingestion_skill
    from bi_engine.ml_engine import create_ml_engine

    csv_path = tmp_path / "mrp_cost.csv"
    csv_path.write_text(
        "date,product_name,quantity,unit_price,mrp,cost_price,stock\n"
        "2026-10-01,HotTea,50,99,100,80,2\n"
        "2026-10-15,HotTea,60,99,100,80,1\n"
        "2026-10-01,SlowSoap,1,50,60,46,500\n"
        "2026-10-15,SlowSoap,1,50,60,46,500\n",
        encoding="utf-8",
    )
    ing = create_ingestion_skill(str(tmp_path / "mrp.duckdb"))
    ing.ingest_file(str(csv_path), table_name="mrp_cost")
    eng = create_ml_engine(ing)
    res = eng.suggest_pricing("mrp_cost", max_increase_pct=8.0, min_margin_pct=5.0)
    by_name = {s["product_name"]: s for s in res["suggestions"]}
    assert by_name["HotTea"]["suggested_price"] <= 100.0
    assert "MRP" in by_name["HotTea"]["mrp_note"]
    assert by_name["SlowSoap"]["suggested_price"] >= round(46.0 * 1.05, 2)
    assert by_name["SlowSoap"]["projected_profit_per_unit"] is not None
