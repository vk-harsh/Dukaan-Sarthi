"""
Phase 17 (I1-I5) Product Polish, Indian Number Format, Hinglish/Devanagari & Bundled Font Tests.
Note: I6 (optional Pro spoken TTS briefing) omitted unless a licensed local TTS engine is bundled.
"""

from __future__ import annotations

import sys
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from bi_engine.insights import InsightAndExportSkill
from bi_engine.intent_router import format_inr
import main as backend_main


def test_i1_indian_numbering_across_formatter_and_excel_export(tmp_path: Path):
    assert format_inr(123456.75) == "Rs 1,23,456.75"
    assert format_inr(12345678) == "Rs 1,23,45,678.00"

    skill = InsightAndExportSkill(export_dir=str(tmp_path))
    assert "L" in skill._format_currency(250000.0, "INR")
    assert "Cr" in skill._format_currency(15000000.0, "INR")

    rows = [
        {"product_name": "Aashirvaad Atta 5kg", "total_amount": 123456.0, "quantity": 1000},
        {"product_name": "Tata Salt 1kg", "total_amount": 4500.5, "quantity": 180},
    ]
    res = skill.generate_insights(rows=rows, question="top sales", currency="INR", export_format="xlsx")
    wb = openpyxl.load_workbook(res.export_path)
    ws = wb["Data"]
    # Monetary column header 'total_amount' gets Indian number format applied
    amt_col = [cell.value for cell in ws[1]].index("total_amount") + 1
    assert ws.cell(row=2, column=amt_col).number_format == '"₹"##,##0.00'


def test_i3_reset_demo_endpoint_reloads_synthetic_dataset(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)
    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as client:
        r = client.post("/api/sample-datasets/reset-demo")
        assert r.status_code == 200
        body = r.json()
        assert body["success"] is True
        assert body["demo_badge"] == "Demo Data (Synthetic Sample)"
        assert body["row_count"] >= 2000


def test_i2_i4_i5_bundled_devanagari_font_and_i18n_string_table():
    font_path = ROOT / "desktop" / "public" / "fonts" / "NotoSansDevanagari-Regular.ttf"
    assert font_path.exists() and font_path.stat().st_size > 100_000

    css = (ROOT / "desktop" / "src" / "index.css").read_text(encoding="utf-8")
    assert "/fonts/NotoSansDevanagari-Regular.ttf" in css
    assert ":focus-visible" in css

    i18n = (ROOT / "desktop" / "src" / "i18n" / "strings.ts").read_text(encoding="utf-8")
    assert "hinglish:" in i18n
    assert "hi:" in i18n
    assert "sanitizeUiError" in i18n
