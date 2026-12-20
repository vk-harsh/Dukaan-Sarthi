"""Everyday words must not open a screen by accident, and a list of products must not be read as a trend."""

import pytest

from bi_engine.insights import create_insight_skill
from bi_engine.intent_router import route_utterance


@pytest.mark.parametrize(
    "said", ["kaunsa maal khatam hone wala hai dikhao", "Ramesh ka hisaab kholo", "jinka stock kam hai unki list dikhao"]
)
def test_a_question_about_maal_or_hisaab_stays_a_question(said):
    assert route_utterance(said).get("target_id") not in ("nav.maal", "nav.insights")


def test_products_with_dates_have_no_trend_but_days_do(tmp_path):
    skill = create_insight_skill(str(tmp_path))
    products = [{"product_name": f"P{n}", "total": 1000 / (n + 1), "last_date": f"2026-01-0{n + 1}"} for n in range(8)]
    days = [{"date": f"2026-01-0{n + 1}", "total": 100 + n} for n in range(8)]
    assert "earlier period" not in " ".join(skill._generate_insights(products, "top products"))
    assert "Growing" in " ".join(skill._generate_insights(days, "daily sales"))
