"""
The sales forecast must earn its place: a rolling backtest on made-up shops compares it with simpler methods, and
checks that about 80% of real days land inside the low-high range. Run with -s to see the table.
"""

from datetime import date, datetime, timedelta

import numpy as np
import pytest

from bi_engine.sales_forecast import WEEK, drop_shutdowns, forecast_sales, predict, predict_range
from test_connected_core import Shop, _matches, _ok, api, shop  # noqa: F401


# ---------------------------------------------------------------- made-up shops: day 0 is a Monday
def _noise(rng, n, cv):
    s = np.sqrt(np.log(1 + cv * cv))
    return rng.lognormal(-s * s / 2, s, n)


def made_up_shop(kind, seed, n=150):
    rng = np.random.default_rng(seed)
    d = np.arange(n)
    wd = d % 7
    if kind == "kirana":  # steady, a little more on Sundays and in salary week
        y = 8000 * np.where(wd == 6, 1.15, 1) * np.where(d % 30 < 7, 1.15, 1) * _noise(rng, n, 0.18)
    elif kind == "clothing":  # weekend-heavy
        y = 5000 * np.choose(wd, [0.8, 0.8, 0.9, 1, 1.2, 2, 2.5]) * _noise(rng, n, 0.45)
    elif kind == "growing":  # doubles in about 100 days
        y = 3000 * 1.007**d * np.where(wd == 6, 1.2, 1) * _noise(rng, n, 0.25)
    elif kind == "closed_monday":  # weekly off, and shut on 5% of other days
        y = 6000 * np.choose(wd, [0, 1, 1, 1, 1.1, 1.3, 1.4]) * _noise(rng, n, 0.3) * (rng.random(n) > 0.05)
    elif kind == "festival":  # climbs to 3x, then a quiet week
        rush = np.interp(d, [0, 88, 100, 102, 112, n], [1, 1, 3, 0.5, 1, 1])
        y = 7000 * rush * np.where(wd == 6, 1.2, 1) * _noise(rng, n, 0.2)
    elif kind == "new":  # three weeks old
        y = (4000 * np.where(wd == 6, 1.3, 1) * _noise(rng, n, 0.3))[:21]
    else:  # boutique: no sale at all on 45% of days
        y = 2500 * _noise(rng, n, 0.6) * (rng.random(n) > 0.45)
    y = np.round(y, 2)
    return y[np.argmax(y > 0) :]


SHOPS = ("kirana", "clothing", "growing", "closed_monday", "festival", "new", "boutique")


# ---------------------------------------------------------------- simpler methods
def same_day_last_week(y, h):
    return np.resize(y[-WEEK:], h)


def flat_average(y, h):
    return np.full(h, y[-28:].mean())


def blend(y, h):  # ml_engine's monthly "seasonal + moving average" blend, on days
    return 0.6 * same_day_last_week(y, h) + 0.4 * flat_average(y, h)


def weekday_average(y, h):
    return np.array([y[(len(y) + i) % WEEK :: WEEK][-4:].mean() for i in range(h)])


def damped_trend(y, h):
    base = predict(y, h)
    if len(y) < 28:
        return base
    slope = (y[-14:].mean() - y[-28:-14].mean()) / 14 / max(y[-28:].mean(), 1)
    return np.maximum(0, base * (1 + slope * (7 + np.cumsum(0.9 ** np.arange(1, h + 1)))))


METHODS = {
    "same_day_last_week": same_day_last_week,
    "flat_average": flat_average,
    "blend": blend,
    "weekday_average": weekday_average,
    "damped_trend": damped_trend,
    "shipped": predict,
}


def _folds(kind, seeds, step):
    for seed in range(seeds):
        y = made_up_shop(kind, seed)
        new = kind == "new"
        for made_on in range(8 if new else 21, len(y) - WEEK + 1, 1 if new else step):
            yield y[:made_on], y[made_on : made_on + WEEK]


def test_shipped_method_wins_the_backtest_and_never_loses_to_the_naive_one():
    error = {}
    for kind in SHOPS:
        folds = list(_folds(kind, seeds=8, step=4))
        sold = sum(actual.sum() for _, actual in folds)
        for name, method in METHODS.items():
            error[name, kind] = 100 * sum(np.abs(method(past, WEEK) - actual).sum() for past, actual in folds) / sold
    naive = "same_day_last_week"
    relative = {m: np.mean([error[m, k] / error[naive, k] for k in SHOPS]) for m in METHODS}
    print("\nerror, % of sales    " + " ".join(f"{k:>13}" for k in SHOPS) + "   vs naive")
    for m in METHODS:
        print(f"{m:<20} " + " ".join(f"{error[m, k]:13.1f}" for k in SHOPS) + f"   {relative[m]:.2f}")
    assert min(relative, key=relative.get) == "shipped"
    for kind in SHOPS:
        assert error["shipped", kind] <= error[naive, kind], kind


def test_about_eighty_percent_of_days_fall_inside_the_range():
    share = {}
    for kind in SHOPS:
        inside = []
        for past, actual in _folds(kind, seeds=5, step=9):
            low, _, high = predict_range(past, WEEK)
            inside.append((actual >= low - 0.01) & (actual <= high + 0.01))
        share[kind] = 100 * np.mean(inside)
    print("\ninside the range, %  " + " ".join(f"{k} {v:.0f}" for k, v in share.items()))
    assert 76 <= np.mean(list(share.values())) <= 86
    assert all(68 <= v <= 92 for v in share.values()), share


# ---------------------------------------------------------------- the maths, directly
def test_weekly_off_is_predicted_as_zero_and_weekdays_keep_their_place():
    week = np.array([0, 100, 100, 100, 100, 100, 300.0])
    past = np.tile(week, 8)[1:]
    assert predict(past, 7)[0] == 0 and np.argmax(predict(past, 7)) == 6
    assert predict(past[:-2], 7)[2] == 0  # made on a Saturday, so Monday is two days later
    low, expected, high = predict_range(past, 14)
    assert (low <= expected).all() and (expected <= high).all()
    assert list(expected[:7]) == list(expected[7:])


def test_a_long_shutdown_is_ignored_without_shifting_weekdays():
    week = np.array([100, 100, 100, 100, 100, 100, 300.0])
    shut = np.concatenate([np.tile(week, 4), np.zeros(17), np.tile(week, 4)[3:]])
    assert len(drop_shutdowns(shut)) == len(shut) - 14
    assert np.argmax(predict(drop_shutdowns(shut), 7)) == 6
    still_shut = np.concatenate([np.tile(week, 4), np.zeros(60)])
    assert (predict_range(drop_shutdowns(still_shut), 7)[1] > 50).all()


def test_one_festival_day_does_not_lift_the_next_week():
    past = np.full(42, 1000.0)
    past[-1] = 50000
    assert predict(past, 7).sum() < 1.5 * 7000


# ---------------------------------------------------------------- from real bills
def add_day(shop, day, rupees, cancelled=0):
    n = shop.count("bills")
    shop.store.conn.execute(
        "INSERT INTO bills (invoice_no, fy_label, customer_name, payment_mode, doc_type, taxable_paise, gst_paise, total_paise,"
        " items_json, shop_snapshot_json, is_cancelled, created_at, business_date) VALUES (?, '', 'X', 'cash', '', ?, 0, ?, '[]', '{}', ?, ?, ?)",
        (f"T-{n}", rupees * 100, rupees * 100, cancelled, datetime.combine(day, datetime.min.time()).timestamp() + 36000, day.isoformat()),
    )


def test_open_day_is_never_learned_from_and_is_at_least_what_is_already_sold(shop):
    now = datetime(2026, 3, 1, 0, 0, 1)  # just after midnight, first day of a month
    today = now.date()
    for i in range(1, 29):
        add_day(shop, today - timedelta(days=i), 1000)
    add_day(shop, today - timedelta(days=3), 90000, cancelled=1)
    quiet = forecast_sales(shop.store, now=now)
    assert [d["business_date"] for d in quiet["days"]][:1] == ["2026-03-01"] and len(quiet["days"]) == 7
    assert quiet["history"][-1] == {"business_date": "2026-02-28", "total": 1000.0}
    assert all(d["expected"] == 1000 for d in quiet["days"]) and quiet["low_confidence"] is False

    add_day(shop, today, 10)
    assert forecast_sales(shop.store, now=now)["days"] == quiet["days"]  # ten rupees at opening time is not a bad day
    add_day(shop, today, 4990)
    busy = forecast_sales(shop.store, now=now)["days"]
    assert busy[0] == {"business_date": "2026-03-01", "expected": 5000, "low": 5000, "high": 5000}
    assert busy[1:] == quiet["days"][1:]


def test_after_closing_the_day_it_counts_and_the_forecast_starts_tomorrow(shop):
    today = date(2026, 1, 31)
    for i in range(20):
        add_day(shop, today - timedelta(days=i), 1000)
    shop.ops.close_day(0, business_date=today.isoformat())
    out = forecast_sales(shop.store, days=1, now=datetime(2026, 1, 31, 23, 59))
    assert out["basis_days"] == 20 and out["history"][-1]["business_date"] == "2026-01-31"
    assert [d["business_date"] for d in out["days"]] == ["2026-02-01"] and out["message"].startswith("Kal karib ₹1,000")


@pytest.mark.parametrize("bills, more", [(0, 7), (1, 7), (2, 6), (7, 1)])
def test_too_few_days_says_how_many_more(shop, bills, more):
    now = datetime(2026, 3, 1, 12)
    for i in range(bills):
        add_day(shop, now.date() - timedelta(days=i), 500)  # the first one is today, which is not over yet
    out = forecast_sales(shop.store, now=now)
    assert out["enough_data"] is False and out["low_confidence"] is True and out["days"] == []
    assert f" {more} din" in out["message"]
    assert f" {more} दिन" in forecast_sales(shop.store, lang="hi", now=now)["message"]


def test_message_names_the_best_day_in_one_language_and_admits_thin_data(shop):
    now = datetime(2026, 3, 2, 9)  # a Monday
    for i in range(1, 11):
        day = now.date() - timedelta(days=i)
        add_day(shop, day, 9000 if day.weekday() == 6 else 2000)
    hinglish, hi = (forecast_sales(shop.store, lang=lang, now=now)["message"] for lang in ("hinglish", "hi"))
    assert hinglish.startswith("Ravivaar ko sabse zyada") and "sirf 10 din" in hinglish and hinglish.isprintable()
    assert hi.startswith("रविवार को सबसे ज़्यादा") and not any("a" <= c.lower() <= "z" for c in hi)


def test_http_shape_matches_the_contract(api):  # noqa: F811
    out = _ok(api.get("/api/forecast/sales?days=3&lang=hi"))
    _matches("SalesForecast", {k: v for k, v in out.items() if k != "success"})
    assert out["days"] == [] and api.get("/api/forecast/sales?days=0").status_code == 422


def test_days_match_the_contract(shop):
    for i in range(1, 30):
        add_day(shop, date(2026, 3, 1) - timedelta(days=i), 1000)
    out = forecast_sales(shop.store, now=datetime(2026, 3, 1, 12))
    _matches("SalesForecast", out)
    _matches("ForecastDay", out["days"][0])
    _matches("DayTotal", out["history"][0])
