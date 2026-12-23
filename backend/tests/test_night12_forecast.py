"""Night 12, E: one forecast path. Tomorrow and the week are the same numbers on every surface, and only real events move them."""
import re
import shutil
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

import test_night9b_forecast as n9
from asistent.tool_registry import _handle_sales_forecast
from bi_engine import forecast_eval as fe
from bi_engine.op_store import OperationalStore
from bi_engine.sales_forecast import _message

seeded, shop, LANGS = n9.seeded, n9.shop, n9.LANGS
DAY = np.array([0, 40, -30, 10, 60, 250, 180], dtype=float)


def ask(shop, horizon=7, tomorrow=True, now=None):
    return fe.forecast_with_selection(shop.op_store, horizon=horizon, now=now, start_from_tomorrow=tomorrow)


def test_tomorrow_and_the_week_do_not_depend_on_who_asks_or_for_how_long(shop):
    base = ask(shop)
    for horizon in (1, 2, 7, 14, 30):
        for tomorrow in (True, False):
            got = ask(shop, horizon, tomorrow)
            assert got["tomorrow"] == base["tomorrow"] and got["week"] == base["week"], (horizon, tomorrow)
            by_day = {d["business_date"]: d for d in got["days"]}
            assert all(by_day[d["business_date"]] == d for d in base["days"] if d["business_date"] in by_day)
    assert base["days"][0] == base["tomorrow"] and base["week"]["from"] == base["tomorrow_date"]


@pytest.mark.parametrize("lang", LANGS)
def test_sarthi_says_the_numbers_reports_shows(shop, lang):
    base, ctx = ask(shop), SimpleNamespace(shop_ops=shop)

    def numbers(horizon):
        return [int(n.replace(",", "")) for n in re.findall(r"₹([\d,]+)", _handle_sales_forecast(ctx, {"horizon": horizon}, "owner", lang)["summary"])]

    assert numbers(1)[0] == base["tomorrow"]["expected"]
    assert numbers(7)[:2] == [base["week"]["expected"], base["week"]["daily_mean"]]


def test_the_app_routes_agree(shop):
    from bi_engine.forecast_eval import ForecastCache

    cache = ForecastCache()
    seen = {(r["tomorrow"]["expected"], r["week"]["expected"]) for r in (
        cache.get_or_compute(shop.op_store, horizon=h, lang=lang, start_from_tomorrow=t) for h, t in ((1, True), (7, False), (7, True)) for lang in ("en", "hi"))}
    assert len(seen) == 1


def test_the_total_is_added_before_rounding(monkeypatch, shop):
    monkeypatch.setattr(fe, "predict_with", lambda methods, sales, horizon: np.full(horizon, 100.4))
    got = ask(shop)
    assert [d["expected"] for d in got["days"]] == [100] * 7
    assert got["week"]["expected"] == 703 and got["week"]["daily_mean"] == 100  # 7 x 100.4, not 7 x 100


def test_a_new_sale_a_return_and_a_close_reach_the_cached_answer(shop):
    cache = fe.ForecastCache()
    get = lambda: cache.get_or_compute(shop.op_store, horizon=7, start_from_tomorrow=False)  # noqa: E731
    first = get()
    assert get()["cache_hit"] is True and first["days"][0]["business_date"] == date.today().isoformat()

    big = first["days"][0]["high"] * 3
    bill = shop.commit_bill("Walk-in", [{"product_name": "Tea", "quantity": 1, "unit_price": big, "gst_rate": 0, "discount_pct": 0}], "cash", confirmed=True)
    sold = get()
    assert sold["cache_hit"] is False
    assert sold["days"][0]["expected"] >= big and sold["days"][0]["low"] >= big, "today is never put below what is already sold"
    assert sold["tomorrow"] == first["tomorrow"] and sold["week"] == first["week"], "an unfinished day teaches nothing"

    n9._return_one(shop, bill["invoice_no"])
    back = get()
    assert back["cache_hit"] is False and back["days"][0]["expected"] == first["days"][0]["expected"]

    shop.commit_bill("Walk-in", [{"product_name": "Tea", "quantity": 1, "unit_price": big, "gst_rate": 0, "discount_pct": 0}], "cash", confirmed=True)
    shop.close_day(counted_cash=0.0, opening_balance=0.0)
    closed = get()
    assert closed["days"][0] == closed["tomorrow"] and closed["history_end"] == date.today().isoformat()
    assert closed["tomorrow"] != first["tomorrow"], "a finished day is learned from"


def test_another_shop_and_a_restore_never_get_the_old_answer(shop, tmp_path):
    cache = fe.ForecastCache()
    mine = cache.get_or_compute(shop.op_store)
    other = tmp_path / "other.sqlite"
    shop.op_store.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    shutil.copy(shop.op_store.db_path, other)
    store = OperationalStore(str(other))
    try:
        with store.transaction() as conn:  # same number of bills and the same grand total, on other days
            a, b = conn.execute("SELECT MIN(business_date), MAX(business_date) FROM bills").fetchone()
            conn.execute("UPDATE bills SET business_date = ? WHERE business_date > date(?, '-9 day')", (a, b))
        theirs = cache.get_or_compute(store)
        assert theirs["cache_hit"] is False and theirs["week"] != mine["week"]
    finally:
        store.close()
    with shop.op_store.transaction() as conn:
        conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('data_epoch', 'restored')")
    assert cache.get_or_compute(shop.op_store)["cache_hit"] is False


@pytest.mark.parametrize("now, expected", [
    (datetime(2026, 12, 31, 23, 59, 59), "2027-01-01"), (datetime(2027, 1, 1, 0, 0, 0), "2027-01-02"),
    (datetime(2028, 2, 28, 12), "2028-02-29"), (datetime(2027, 2, 28, 23, 59), "2027-03-01"), (datetime(2027, 4, 30, 0, 1), "2027-05-01"),
])
def test_tomorrow_is_the_next_calendar_day(shop, now, expected):
    # The clock is moved far past the data on purpose: only the dates matter here.
    with shop.op_store.transaction() as conn:
        move = (now.date() - n9.END).days - 1
        conn.execute("UPDATE bills SET business_date = date(business_date, ? || ' day')", (move,))
    cache = fe.ForecastCache()
    got = cache.get_or_compute(shop.op_store, now=now)
    week = [(date.fromisoformat(expected) + timedelta(days=i)).isoformat() for i in (0, 6)]
    assert got["tomorrow"]["business_date"] == expected and [got["week"]["from"], got["week"]["to"]] == week
    assert cache.get_or_compute(shop.op_store, now=now + timedelta(days=1))["cache_hit"] is False


# ── The average itself ──
def test_the_average_uses_the_three_closest_methods_and_only_the_past():
    rng = np.random.default_rng(12)
    y = np.tile(3000 + 4 * DAY, 14) + rng.normal(0, 300, 98)
    past = fe.evaluate_and_select(y[:70].copy(), horizon=7)
    poisoned = np.r_[y[:70], rng.uniform(0, 9e5, 28)]
    again = fe.evaluate_and_select(poisoned[:70], horizon=7)
    assert past["methods"] == again["methods"] and past["_residuals"] == again["_residuals"]
    errors = {c["model"]: c["mae"] for c in past["candidates"]}
    assert past["methods"] == sorted(errors, key=errors.get)[:3]
    want = np.mean([fe.MODELS[m](y[:70], 7) for m in past["methods"]], axis=0)
    assert np.allclose(fe.predict_with(past["methods"], y[:70], 7), want)
    longer = fe.predict_with(past["methods"], y[:70], 30)
    assert np.allclose(longer[:7], want), "a longer question starts with the same week"


def test_a_weekly_closed_day_stays_at_zero():
    y = np.tile(3000 + DAY, 10)
    y[3::7] = 0.0
    got = fe.predict_with(fe.evaluate_and_select(y, horizon=7)["methods"], y, 14)
    assert got[3] == got[10] == 0 and (np.delete(got, [3, 10]) > 1500).all()


@pytest.mark.parametrize("weeks_ago", [1, 2, 3])
def test_one_week_of_empty_shelves_is_not_a_confident_fall(weeks_ago):
    rng = np.random.default_rng(weeks_ago)
    normal = np.tile(3500 + DAY, 10) + rng.normal(0, 150, 70)
    y = normal.copy()
    start = 70 - 7 * weeks_ago
    y[start:start + 7] *= 0.25
    sel = fe.evaluate_and_select(y, horizon=7)
    path = fe.predict_with(sel["methods"], y, 7)
    low, high = fe.residual_band(sel["_residuals"])
    usual = normal[-7:].mean()
    assert path.mean() > 0.6 * usual and path.mean() + high > usual * 0.95, (path.mean(), high, usual)


@pytest.mark.parametrize("lang", LANGS)
def test_no_range_is_shown_until_there_is_one(lang):
    day = {"business_date": "2026-12-24", "expected": 2800.0, "low": 2800.0, "high": 2800.0}
    without = _message([{**day, "interval_available": False}], date(2026, 12, 23), 8, True, lang)
    assert without.count("₹") == 1 and "(" not in without, without
    assert _message([{**day, "low": 2100.0, "high": 3500.0, "interval_available": True}], date(2026, 12, 23), 8, True, lang).count("₹") == 3


def test_the_simple_method_is_scored_on_the_same_days_as_ours():
    sales = np.concatenate([np.full(60, 100.0), np.full(7, 300.0)])  # calm days first, then a jump nobody could see coming
    got = fe.evaluate_and_select(sales, horizon=7)
    assert got["evaluation"]["evaluation_set"] == "held_out"
    assert got["evaluation"]["mae"] == 200 and got["baseline_comparison"]["best_baseline_mae"] == 200  # not the 0 of the calm days
