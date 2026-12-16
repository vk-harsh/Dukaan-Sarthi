"""
Comprehensive tests for Dukaan Sarthi BI Engine and Asistent skills.
Run with: pytest tests/ -v
"""

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from asistent.privacy_router import PrivacyRouterSkill, RequestType, create_privacy_router
from asistent.router import RouteTier, SpeedRouter, create_speed_router
from asistent.safety import ApprovalDecision, ApprovalGate, HumanTakeover, create_approval_gate, create_human_takeover
from asistent.uia_driver import UIADriver, create_uia_driver
from asistent.vision_driver import VisionDriver, create_vision_driver
from asistent.voice import VoiceCommandSkill, create_voice_skill
from bi_engine.ingestion import DataIngestionSkill, create_ingestion_skill
from bi_engine.insights import InsightAndExportSkill, create_insight_skill
from bi_engine.nl_to_sql import NLToSQLSkill, SQLValidationError, create_nl_to_sql_skill


@pytest.fixture
def temp_db():
    with tempfile.NamedTemporaryFile(suffix=".duckdb", delete=False) as f:
        db_path = f.name
    # Remove empty placeholder so DuckDB initializes cleanly
    os.unlink(db_path)
    yield db_path
    for ext in ("", ".wal"):
        if os.path.exists(db_path + ext):
            os.unlink(db_path + ext)


@pytest.fixture
def ingestion_skill(temp_db):
    skill = create_ingestion_skill(temp_db)
    yield skill
    skill.close()


@pytest.fixture
def sample_csv():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
        f.write(
            "date,product,category,quantity,price,total\n"
            "2024-01-15,Parle-G,Snacks,50,10,500\n"
            "2024-01-15,Amul Butter,Dairy,30,50,1500\n"
            "2024-01-16,Parle-G,Snacks,45,10,450\n"
            "2024-01-16,Haldiram Bhujia,Snacks,35,45,1575\n"
            "2024-01-17,Amul Milk,Dairy,40,28,1120\n"
        )
        path = f.name
    yield path
    os.unlink(path)


@pytest.fixture
def sample_excel():
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    df = pd.DataFrame({
        "product": ["Parle-G", "Amul Butter", "Maggi"],
        "stock": [100, 5, 75],
        "reorder_level": [20, 10, 15],
        "price": [10, 50, 14],
    })
    df.to_excel(path, index=False)
    yield path
    os.unlink(path)


@pytest.fixture
def nl_to_sql_skill(ingestion_skill):
    return create_nl_to_sql_skill(ingestion_skill)


@pytest.fixture
def insight_skill():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield create_insight_skill(tmpdir)


@pytest.fixture
def privacy_router():
    return create_privacy_router(local_mode_enabled=True)


class TestDataIngestion:
    def test_ingest_csv(self, ingestion_skill, sample_csv):
        result = ingestion_skill.ingest_file(sample_csv)
        assert result.table_name
        assert result.row_count == 5
        assert len(result.columns) == 6
        col_names = [c["name"] for c in result.columns]
        assert {"date", "quantity", "price", "total"}.issubset(set(col_names))

    def test_ingest_excel(self, ingestion_skill, sample_excel):
        result = ingestion_skill.ingest_file(sample_excel)
        assert result.row_count == 3
        col_names = [c["name"] for c in result.columns]
        assert {"product", "stock", "reorder_level", "price"}.issubset(set(col_names))

    def test_currency_cleaning(self, ingestion_skill):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write('product,price\nItem A,"₹1,200.50"\nItem B,$99.99\nItem C,"€ 50,00"\n')
            path = f.name
        try:
            result = ingestion_skill.ingest_file(path)
            prices = [r["price"] for r in result.sample_rows]
            assert prices == [1200.5, 99.99, 50.0]
        finally:
            os.unlink(path)

    def test_date_normalization(self, ingestion_skill):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write("date,value\n15/01/2024,100\n16-01-2024,200\n2024/01/17,300\n")
            path = f.name
        try:
            result = ingestion_skill.ingest_file(path)
            assert [r["date"] for r in result.sample_rows] == ["2024-01-15", "2024-01-16", "2024-01-17"]
        finally:
            os.unlink(path)

    def test_jagged_tally_header_detection(self, ingestion_skill):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write("Dukaan Register Report\nPeriod: Jan 2024\nProduct,Qty,Price\nItem A,10,100\nItem B,20,200\n")
            path = f.name
        try:
            result = ingestion_skill.ingest_file(path)
            assert result.row_count == 2
            assert [c["name"] for c in result.columns] == ["product", "qty", "price"]
        finally:
            os.unlink(path)

    def test_import_health_check_warnings(self, ingestion_skill):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(
                "date,product_name,stock,unit_price\n"
                "2026-01-01,Atta 5kg,10,250\n"
                "2026-01-01,Atta 5kg,10,250\n"
                "not-a-date,Salt 1kg,-3,0\n"
            )
            path = f.name
        try:
            result = ingestion_skill.ingest_file(path, table_name="dirty_shop")
            assert result.row_count == 3
            hr = result.health_report
            assert hr is not None
            assert hr["duplicate_rows"] == 1
            assert hr["negative_stock_rows"] == 1
            assert hr["missing_price_rows"] == 1
            assert hr["bad_date_rows"] == 1
            assert hr["status"] == "warnings"
            assert len(hr["warnings"]) == 4
        finally:
            os.unlink(path)


class TestNLToSQL:
    def test_simple_query(self, ingestion_skill, nl_to_sql_skill, sample_csv):
        ingestion_skill.ingest_file(sample_csv, table_name="sales")
        result = nl_to_sql_skill.generate_sql("show all sales", ["sales"])
        assert "SELECT" in result.sql.upper()
        assert "LIMIT" in result.sql.upper()
        assert len(result.rows) == 5
        assert result.execution_ms >= 1

    def test_aggregation_query(self, ingestion_skill, nl_to_sql_skill, sample_csv):
        ingestion_skill.ingest_file(sample_csv, table_name="sales")
        result = nl_to_sql_skill.generate_sql("total sales by product", ["sales"])
        assert "SUM" in result.sql.upper() and "GROUP BY" in result.sql.upper()

    def test_destructive_prompt_blocked(self, ingestion_skill, nl_to_sql_skill, sample_csv):
        ingestion_skill.ingest_file(sample_csv, table_name="sales")
        with pytest.raises(SQLValidationError):
            nl_to_sql_skill.generate_sql("delete all sales rows", ["sales"])

    @pytest.mark.parametrize("bad_sql", [
        "DROP TABLE sales",
        "DELETE FROM sales WHERE id=1",
        "UPDATE sales SET price=0",
        "INSERT INTO sales VALUES (1, 'test', 100)",
        "ALTER TABLE sales ADD COLUMN test INT",
        "ATTACH 'other.db'",
        "PRAGMA table_info(sales)",
        "SELECT 1; DROP TABLE sales",
        "SELECT * FROM read_csv('secret.csv')",
    ])
    def test_forbidden_sql_blocked(self, nl_to_sql_skill, bad_sql):
        with pytest.raises(SQLValidationError):
            nl_to_sql_skill._validate_sql(bad_sql)

    def test_limit_enforced_with_ast(self, nl_to_sql_skill):
        bounded = nl_to_sql_skill._enforce_limit("SELECT credit_limit FROM sales")
        assert "LIMIT 500" in bounded.upper()

    def test_pick_best_table_for_stock(self, ingestion_skill, nl_to_sql_skill, sample_csv, sample_excel):
        ingestion_skill.ingest_file(sample_csv, table_name="sales_data")
        ingestion_skill.ingest_file(sample_excel, table_name="inventory")
        sql = nl_to_sql_skill._local_fallback_parser("show low stock alerts", ["sales_data", "inventory"])
        assert "inventory" in sql.lower()
        assert "stock" in sql.lower()


class TestInsights:
    def test_bar_and_line_charts(self, insight_skill):
        bar_rows = [{"product": "A", "sales": 1000}, {"product": "B", "sales": 2000}]
        bar_res = insight_skill.generate_insights(bar_rows, "top products", "INR")
        assert bar_res.chart_spec["series"][0]["type"] == "bar"

        line_rows = [
            {"date": "2024-01-15", "total_sales": 1000},
            {"date": "2024-01-16", "total_sales": 1500},
            {"date": "2024-01-17", "total_sales": 1800},
        ]
        line_res = insight_skill.generate_insights(line_rows, "daily sales trend", "INR")
        assert line_res.chart_spec["series"][0]["type"] == "line"

    def test_currency_vs_non_monetary_kpis(self, insight_skill):
        rows = [
            {"revenue": 50000, "stock": 25, "margin_pct": 20.0},
            {"revenue": 30000, "stock": 15, "margin_pct": 30.0},
        ]
        res = insight_skill.generate_insights(rows, "revenue analysis", "INR")
        by_id = {k["id"]: k for k in res.kpi_cards}
        assert "₹" in by_id["revenue"]["value"]
        assert "₹" not in by_id["stock"]["value"]
        assert by_id["margin_pct"]["value"] == "25.0%"

    def test_exports_csv_xlsx_pdf(self, insight_skill):
        rows = [{"product": "Parle-G", "sales": 500}, {"product": "Amul Butter", "sales": 1500}]
        csv_res = insight_skill.generate_insights(rows, "sales report", "INR", "csv")
        xlsx_res = insight_skill.generate_insights(rows, "sales report", "INR", "xlsx")
        pdf_res = insight_skill.generate_insights(rows, "sales report", "INR", "pdf")

        assert csv_res.export_path.endswith(".csv") and os.path.exists(csv_res.export_path)
        assert xlsx_res.export_path.endswith(".xlsx") and os.path.exists(xlsx_res.export_path)
        assert pdf_res.export_path.endswith(".pdf") and os.path.exists(pdf_res.export_path)
        with open(pdf_res.export_path, "rb") as f:
            assert f.read(4) == b"%PDF"


class TestPrivacyRouter:
    def test_local_mode_blocks_cloud(self, privacy_router):
        assert privacy_router.route_request(RequestType.LLM).network_allowed is False
        assert privacy_router.route_request(RequestType.VISION).network_allowed is False
        assert privacy_router.route_request(RequestType.STT).network_allowed is False
        assert privacy_router.validate_provider_access("gemini", RequestType.LLM) is False

    def test_cloud_mode_allows(self, privacy_router):
        privacy_router.set_local_mode(False)
        dec = privacy_router.route_request(RequestType.LLM, "gemini")
        assert dec.provider.value == "cloud_api"
        assert dec.network_allowed is True


class TestUIADriverAndVision:
    def test_uia_mock_mode(self):
        uia = create_uia_driver(mock_mode=True)
        windows = uia.list_windows()
        assert len(windows) >= 1
        res = uia.execute_action("Mock Excel", "inspect")
        assert res.executed is True
        missing = uia.execute_action("missing_window_xyz", "click", "Save")
        assert missing.executed is False

    def test_vision_change_gate(self, monkeypatch):
        vision = create_vision_driver()
        vision._ollama_client = None  # Force deterministic fallback without network
        static_frame = np.zeros((100, 100, 3), dtype=np.uint8)
        changed_frame = np.full((100, 100, 3), 255, dtype=np.uint8)

        frames = iter([static_frame, static_frame, changed_frame])
        monkeypatch.setattr(vision, "capture_screen", lambda region=None: next(frames))

        r1 = vision.inspect_screen("find button")
        assert r1.model_used == "mock_fallback"

        r2 = vision.inspect_screen("find button")
        assert r2.model_used == "change_gate"

        r3 = vision.inspect_screen("find button")
        assert r3.model_used == "mock_fallback"


class TestVoiceAndSafetyAndRouter:
    def test_voice_fast_paths_with_punctuation(self):
        voice = create_voice_skill()
        assert voice._match_fast_path("Stop.") == "stop"
        assert voice._match_fast_path("Export PDF!") == "export pdf"
        assert voice._match_fast_path("रुको") == "stop"
        assert voice._match_fast_path("हाँ") == "approve"
        assert voice.process_stream_chunk(b"") is None

    def test_approval_gate_and_human_takeover(self):
        gate = create_approval_gate()
        res_holder = []

        def ask():
            res_holder.append(gate.request_approval("Click Save", risk_level="high"))

        t = threading.Thread(target=ask)
        t.start()
        time.sleep(0.05)
        gate.respond(ApprovalDecision.APPROVED)
        t.join(timeout=1)
        assert res_holder == [ApprovalDecision.APPROVED]

        events = []
        takeover = create_human_takeover(double_esc_window=0.5, mouse_move_threshold=6, on_takeover=events.append)
        takeover.set_automating(True, initial_pos=(100, 100))

        # 4px move (< 6px threshold) must NOT trigger
        assert takeover.handle_mouse_move(103, 102) is False
        assert takeover.is_triggered() is False

        # >6px move MUST trigger
        assert takeover.handle_mouse_move(107, 107) is True
        assert takeover.is_triggered() is True
        assert events[-1].reason.value == "mouse_move"

        # Double-Esc within 500ms MUST trigger
        takeover.reset()
        takeover.set_automating(True, initial_pos=(100, 100))
        assert takeover.handle_esc_press(10.0) is False
        assert takeover.handle_esc_press(10.2) is True
        assert takeover.get_last_reason() == "double_esc"

    def test_router_modes_enforce_guide_and_approve(self):
        privacy = create_privacy_router(True)
        uia = create_uia_driver(mock_mode=True)
        vision = create_vision_driver()
        voice = create_voice_skill()
        gate = create_approval_gate()
        takeover = create_human_takeover()
        router = create_speed_router(privacy, uia, vision, voice, gate, takeover)

        # Guide mode never executes click; downgrades to highlight guidance
        res_guide = router.route_external_action("Mock Excel", "click", "Save")
        assert res_guide.success is True
        assert res_guide.result["guide_only"] is True

        # Approve mode pauses on gate and executes only when approved
        router.set_mode("approve")
        def approve_soon():
            time.sleep(0.05)
            gate.respond(ApprovalDecision.APPROVED)
        t = threading.Thread(target=approve_soon)
        t.start()
        res_approve = router.route_external_action("Mock Excel", "click", "Save")
        t.join(timeout=1)
        assert res_approve.success is True
        assert res_approve.result["guide_only"] is False

        # BI text question stays Tier 1 instead of triggering vision
        bi_res = router.route_text_command("show total sales by category")
        assert bi_res.tier_used == RouteTier.TIER_1_IN_APP


class TestCurrencyMath:
    def test_inr_formatting_exact(self, insight_skill):
        assert insight_skill._format_currency(50, "INR") == "₹50.00"
        assert insight_skill._format_currency(1500, "INR") == "₹1.50 K"
        assert insight_skill._format_currency(150000, "INR") == "₹1.50 L"
        assert insight_skill._format_currency(15000000, "INR") == "₹1.50 Cr"

    def test_gst_calculation_consistency(self, ingestion_skill):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write("product,amount,gst_rate\nItem A,1000,18\nItem B,2000,12\n")
            path = f.name
        try:
            ingestion_skill.ingest_file(path, table_name="test")
            rows = ingestion_skill.execute_query(
                "SELECT product, amount, gst_rate, amount * gst_rate / 100 AS gst_amount FROM test"
            )
            assert rows[0]["gst_amount"] == 180.0
            assert rows[1]["gst_amount"] == 240.0
        finally:
            os.unlink(path)
