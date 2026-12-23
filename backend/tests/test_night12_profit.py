"""Night 12: "profit by product" adds rupees and divides by sales. It used to average rupees and print them as a percentage (107% on rice)."""

import pytest

from bi_engine.bi_insights import generate_bi_insights
from bi_engine.insights import create_insight_skill
from bi_engine.live_analytics import SALES_VIEW, LiveAnalytics
from bi_engine.ml_engine import create_ml_engine
from bi_engine.nl_to_sql import SQLValidationError, create_nl_to_sql_skill
from bi_engine.security import contains_cost_or_profit_column, redact_sensitive_fields
from tests.test_night12_stock import Shop


@pytest.fixture
def asked(tmp_path):
    shop = Shop(tmp_path)
    rice, salt, nocost = shop.add("Rice Bag", 50, cost_price=90), shop.add("Salt", 50, cost_price=50), shop.add("Loose Sweets", 50)
    shop.sell(rice, 10), shop.sell(rice, 2), shop.sell(salt, 1), shop.sell(nocost, 3)
    LiveAnalytics(shop.duck, shop.store).rebuild()
    skill = create_nl_to_sql_skill(shop.duck)

    def ask(question):
        out = skill.generate_sql(question, [SALES_VIEW])
        return out.sql, out.rows

    return ask


def test_profit_is_rupees_and_margin_is_a_share_of_sales(asked):
    sql, rows = asked("profit by product")
    got = {r["product_name"]: r for r in rows}
    assert (got["Rice Bag"]["total_profit"], got["Rice Bag"]["margin_pct"]) == (120, 10.0)
    assert (got["Salt"]["total_profit"], got["Salt"]["margin_pct"]) == (50, 50.0)
    assert got["Loose Sweets"]["total_profit"] is None and got["Loose Sweets"]["margin_pct"] is None  # unknown, not zero
    assert rows[0]["product_name"] == "Rice Bag"  # most rupees first
    assert asked("which product has the best margin")[1][0]["product_name"] == "Salt"
    assert contains_cost_or_profit_column(sql)
    assert redact_sensitive_fields(rows, "staff")[0]["total_profit"] is None and redact_sensitive_fields(rows, "staff")[0]["margin_pct"] is None


@pytest.mark.parametrize("question", ["sabse zyada munafa kis maal par", "kis item se munafa kamaya", "किस माल से मुनाफा कमाया"])
def test_kamaya_does_not_mean_least(asked, question):
    assert "ORDER BY total_profit DESC" in asked(question)[0]


def test_the_shop_margin_is_not_an_average_of_items(asked, tmp_path):
    _, rows = asked("profit by product")
    engine = create_insight_skill(str(tmp_path))
    text = " ".join(engine._generate_insights(rows, "profit by product"))
    assert "margin: 13.1%" in text, text  # 170 of 1,300 rupees; the plain average of the two would say 30%
    card = next(c for c in engine._generate_kpi_cards(rows) if c["id"] == "margin_pct")
    assert card["value"] == "13.1%"
    # A column of rupees with no sales beside it never becomes a percentage
    assert "%" not in " ".join(engine._generate_insights([{"product_name": "A", "profit_amount": 107.39}], "profit"))


def test_a_file_that_has_its_own_margin_column_still_uses_it(tmp_path):
    shop = Shop(tmp_path)
    skill = create_nl_to_sql_skill(shop.duck)
    shop.duck.conn.execute("CREATE TABLE t AS SELECT 'A' AS product_name, 20.0 AS margin_pct, 500 AS total_amount")
    sql = skill.generate_sql("best margin product", ["t"]).sql
    assert "AVG(margin_pct) AS avg_margin" in sql


@pytest.fixture
def gst_shop(tmp_path):
    shop = Shop(tmp_path)
    cola, salt = shop.add("Cola", 50, gst_rate=28), shop.add("Salt", 50, gst_rate=0)
    shop.ops.commit_bill("Ramesh", [{"product_id": p, "product_name": "x", "quantity": q, "unit_price": 100} for p, q in ((cola, 2), (salt, 1))], "upi", confirmed=True)
    shop.sell(cola, 1)
    LiveAnalytics(shop.duck, shop.store).rebuild()
    return shop


def test_gst_is_the_tax_on_the_bills_not_a_sum_of_rates(gst_shop, tmp_path):
    paise = gst_shop.store.conn.execute("SELECT SUM(total_paise - taxable_paise) FROM bill_items").fetchone()[0]
    assert paise == 8400  # 28% on 300 rupees of cola; adding up the two rates would say 56
    rows = create_nl_to_sql_skill(gst_shop.duck).generate_sql("How much GST was collected?", [SALES_VIEW]).rows
    assert round(sum(r["total_gst"] for r in rows) * 100) == paise
    report = create_ml_engine(gst_shop.duck).gst_summary(SALES_VIEW)
    assert round(report["totals"]["total_gst"] * 100) == paise
    assert [(s["gst_rate_pct"], s["invoices"]) for s in report["slabs"]] == [(0.0, 1), (28.0, 2)]
    text = " ".join(create_insight_skill(str(tmp_path))._generate_insights(report["slabs"], "GST summary"))
    assert f"₹{paise / 100:.2f}" in text, text  # not the taxable value


def test_a_file_with_only_a_rate_gets_the_tax_inside_the_price(tmp_path):
    shop = Shop(tmp_path)
    shop.duck.conn.execute("CREATE TABLE t AS SELECT 'A' AS product_name, 118.0 AS total_amount, '18%' AS gst_rate, 100.0 AS taxable_value")
    assert create_nl_to_sql_skill(shop.duck).generate_sql("gst collected", ["t"]).rows[0]["total_gst"] == 18


def test_bills_are_counted_not_their_lines(gst_shop):
    ask = lambda q: create_nl_to_sql_skill(gst_shop.duck).generate_sql(q, [SALES_VIEW]).rows  # noqa: E731
    assert ask("What are today's sales?")[0] == {"total_sales": 484.0, "avg_bill_value": 242.0, "bills": 2}
    assert ask("how many bills")[0] == {"bills": 2}
    assert {r["payment_mode"]: r["bills"] for r in ask("sales by payment mode")} == {"upi": 1, "cash": 1}
    assert [(r["customer_name"], r["total_sales"]) for r in ask("best customer")] == [("Ramesh", 356.0)]
    with pytest.raises(SQLValidationError):  # not kept on the lines: say so, do not count records
        ask("total discount")


def test_low_stock_and_trend_lines_say_only_what_the_rows_show(tmp_path):
    said = lambda rows, q: " ".join(create_insight_skill(str(tmp_path))._generate_insights(rows, q))  # noqa: E731
    assert "need reorder" not in said([{"product_name": "Atta", "predicted_units": 30, "safety_stock": 2.0}], "next month forecast")
    assert "need reorder" not in said([{"product_name": "Atta", "stock": 8.0, "reorder_level": 5.0}], "atta stock")
    assert "1 items" not in said([{"product_name": "Atta", "stock": 2.0, "reorder_level": 5.0}], "atta stock")
    assert "need" in said([{"product_name": "Atta", "stock": 2.0, "reorder_level": 5.0}], "atta stock")
    part_months = [{"month": f"2026-{m:02d}", "total_sales": v} for m, v in ((9, 22000), (10, 149000), (11, 111000), (12, 86000))]
    assert "Growing" not in said(part_months, "monthly sales") and "Declining" not in said(part_months, "monthly sales")


def test_the_low_margin_tip_reaches_the_owner_only(tmp_path):
    shop = Shop(tmp_path)
    shop.sell(shop.add("Ghee", 50, cost_price=98), 8)
    LiveAnalytics(shop.duck, shop.store).rebuild()
    tips = lambda owner: [i["title"] for i in generate_bi_insights(shop.ops, shop.duck, include_profit=owner)["insights"]]  # noqa: E731
    assert any("Ghee (2.0%)" in t for t in tips(True)), tips(True)
    assert not any("margin" in t for t in tips(False))
