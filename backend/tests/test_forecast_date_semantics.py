"""Night 5A M2 tests: exact tomorrow date semantics, calendar boundaries, and horizon-honest evaluation."""

from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta

import numpy as np
import pytest

from bi_engine.forecast_eval import ForecastCache, evaluate_and_select, forecast_with_selection
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.op_store import OperationalStore
from bi_engine.shop_ops import ShopOperationsService


def _seed_days(tmp_path, end_date: date, num_days: int, close_today: bool = False):
    store = OperationalStore(str(tmp_path / "shop.db"))
    ing = create_ingestion_skill(str(tmp_path / "shop.duckdb"))
    ops = ShopOperationsService(store, ing)
    p = ops.inventory.create_product({"product_name": "Atta", "unit_price": 100, "opening_stock": 10000})

    for offset in range(num_days, 0, -1):
        d = end_date - timedelta(days=offset)
        qty = 10 + (offset % 7) * 2
        b = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Atta", "quantity": qty, "unit_price": 100}], "cash", confirmed=True)
        ts = datetime.combine(d, dtime(12, 0)).timestamp()
        with store.transaction() as conn:
            conn.execute("UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (d.isoformat(), ts, b["invoice_no"]))

    if close_today:
        ops.close_day(counted_cash=0.0, opening_balance=0.0, business_date=end_date.isoformat())
    return store, ing, ops


@pytest.mark.parametrize("horizon", [1, 7, 14, 30])
def test_tomorrow_never_substituted_with_today_when_open(tmp_path, horizon):
    today = date(2026, 12, 21)
    now = datetime.combine(today, dtime(14, 0))
    store, ing, _ = _seed_days(tmp_path, today, num_days=45, close_today=False)
    try:
        res = forecast_with_selection(store, horizon=horizon, now=now, lang="en", start_from_tomorrow=False)
        assert res["enough_data"] is True
        assert res["today_date"] == "2026-12-21"
        assert res["tomorrow_date"] == "2026-12-22"
        assert res["includes_today"] is True
        assert res["days"][0]["business_date"] == "2026-12-21"
        assert len(res["days"]) == horizon
        assert res["tomorrow"] is not None
        assert res["tomorrow"]["business_date"] == "2026-12-22"
        assert res["tomorrow"]["business_date"] != res["today_date"]

        res_tmr = forecast_with_selection(store, horizon=horizon, now=now, lang="en", start_from_tomorrow=True)
        assert res_tmr["includes_today"] is False
        assert res_tmr["days"][0]["business_date"] == "2026-12-22"
        assert res_tmr["tomorrow"]["business_date"] == "2026-12-22"
        assert res_tmr["tomorrow"]["expected"] == res["tomorrow"]["expected"]
        assert res_tmr["days"][0]["expected"] == res["tomorrow"]["expected"]
    finally:
        store.close()
        ing.conn.close()


def test_closed_day_starts_on_tomorrow(tmp_path):
    today = date(2026, 12, 21)
    now = datetime.combine(today, dtime(21, 0))
    store, ing, _ = _seed_days(tmp_path, today, num_days=45, close_today=True)
    try:
        res = forecast_with_selection(store, horizon=7, now=now, lang="en")
        assert res["includes_today"] is False
        assert res["today_date"] == "2026-12-21"
        assert res["tomorrow_date"] == "2026-12-22"
        assert res["days"][0]["business_date"] == "2026-12-22"
        assert res["tomorrow"]["business_date"] == "2026-12-22"
    finally:
        store.close()
        ing.conn.close()


@pytest.mark.parametrize(
    "today,expected_tomorrow",
    [
        (date(2026, 4, 30), "2026-05-01"),  # Month-end
        (date(2026, 12, 31), "2027-01-01"),  # Year-end
        (date(2024, 2, 28), "2024-02-29"),  # Leap day
        (date(2024, 2, 29), "2024-03-01"),  # Day after leap day
    ],
)
def test_calendar_boundaries(tmp_path, today, expected_tomorrow):
    now = datetime.combine(today, dtime(10, 0))
    store, ing, _ = _seed_days(tmp_path, today, num_days=20, close_today=False)
    try:
        res = forecast_with_selection(store, horizon=1, now=now, lang="en", start_from_tomorrow=True)
        assert res["today_date"] == today.isoformat()
        assert res["tomorrow_date"] == expected_tomorrow
        assert res["tomorrow"]["business_date"] == expected_tomorrow
        assert res["days"][0]["business_date"] == expected_tomorrow
    finally:
        store.close()
        ing.conn.close()


@pytest.mark.parametrize("lang,needle", [("en", "more day"), ("hi", "दिन के बिल"), ("hinglish", "din ke bill")])
def test_insufficient_data_sets_exact_dates_and_localization(tmp_path, lang, needle):
    today = date(2026, 12, 21)
    now = datetime.combine(today, dtime(10, 0))
    store, ing, _ = _seed_days(tmp_path, today, num_days=2, close_today=False)
    try:
        res = forecast_with_selection(store, horizon=1, now=now, lang=lang, start_from_tomorrow=True)
        assert res["enough_data"] is False
        assert res["today_date"] == "2026-12-21"
        assert res["tomorrow_date"] == "2026-12-22"
        assert res["includes_today"] is False
        assert res["tomorrow"] is None
        assert needle in res["selection_reason"]
    finally:
        store.close()
        ing.conn.close()


def test_horizon_evaluation_records_requested_and_evaluated_honestly():
    sales_long = np.array([1000.0 + (i % 7) * 150.0 for i in range(90)])
    ev14 = evaluate_and_select(sales_long, horizon=14)
    assert ev14["requested_horizon"] == 14
    assert ev14["evaluated_horizon"] == 14
    assert ev14["evaluation"]["requested_horizon"] == 14
    assert ev14["evaluation"]["evaluated_horizon"] == 14

    ev30 = evaluate_and_select(sales_long, horizon=30)
    assert ev30["requested_horizon"] == 30
    assert ev30["evaluated_horizon"] == 30

    sales_short = np.array([1000.0 + (i % 7) * 100.0 for i in range(30)])
    ev30_short = evaluate_and_select(sales_short, horizon=30)
    assert ev30_short["requested_horizon"] == 30
    assert ev30_short["evaluated_horizon"] < 30
    assert ev30_short["evaluation"]["requested_horizon"] == 30
    assert ev30_short["evaluation"]["evaluated_horizon"] == ev30_short["evaluated_horizon"]


def test_forecast_cache_separates_start_from_tomorrow(tmp_path):
    today = date(2026, 12, 21)
    now = datetime.combine(today, dtime(10, 0))
    store, ing, _ = _seed_days(tmp_path, today, num_days=30, close_today=False)
    try:
        cache = ForecastCache()
        r_today = cache.get_or_compute(store, horizon=1, now=now, lang="en", start_from_tomorrow=False)
        r_tmr = cache.get_or_compute(store, horizon=1, now=now, lang="en", start_from_tomorrow=True)
        assert r_today["days"][0]["business_date"] == "2026-12-21"
        assert r_tmr["days"][0]["business_date"] == "2026-12-22"
        assert r_today["tomorrow"]["expected"] == r_tmr["tomorrow"]["expected"]
        assert cache.get_or_compute(store, horizon=1, now=now, lang="en", start_from_tomorrow=True)["cache_hit"] is True
    finally:
        store.close()
        ing.conn.close()
