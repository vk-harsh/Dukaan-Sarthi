"""Night 9B: a forecast made at a cutoff stays the same when later things happen, and the assistant says only what it knows."""
import shutil
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from asistent.tool_registry import _handle_product_demand, _handle_sales_forecast
from bi_engine.demand_inventory import compute_product_demand
from bi_engine.forecast_data import prepare_daily_sales, prepare_product_daily_demand
from bi_engine.forecast_eval import MODEL_DISPLAY_NAMES, forecast_with_selection
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.op_store import OperationalStore
from bi_engine.returns import ReturnService
from bi_engine.shop_ops import ShopOperationsService
from scripts.seed_demo_shop import _backdate_bill, generate_demo_shop

END = date.today() - timedelta(days=1)  # later events are saved today, after every seeded day
LANGS = ("en", "hi", "hinglish")


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    root = tmp_path_factory.mktemp("n9b_seed")
    generate_demo_shop(root, seed=42, days=60, end_date=END)
    return root


@pytest.fixture
def shop(seeded, tmp_path, monkeypatch):
    shutil.copytree(seeded / "data", tmp_path / "data")
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    store = OperationalStore(str(tmp_path / "data" / "dukaan_op.sqlite"))
    ops = ShopOperationsService(store, create_ingestion_skill(str(tmp_path / "data" / "dukaan.duckdb")))
    yield ops
    store.close()


def _at(day: date, hour: int = 20) -> datetime:
    return datetime.combine(day, datetime.min.time()) + timedelta(hours=hour)


def _snapshot(store, cutoff: datetime):
    series = prepare_daily_sales(store, now=cutoff)
    demand = {pid: info["quantities"] for pid, info in prepare_product_daily_demand(store, now=cutoff)[1].items()}
    forecast = forecast_with_selection(store, horizon=7, now=cutoff, start_from_tomorrow=True)
    return series.net_sales, demand, [(d["business_date"], d["expected"], d["low"], d["high"]) for d in forecast["days"]]


def _bill_on(store, day: date) -> str:
    return store.conn.execute(
        "SELECT invoice_no FROM bills WHERE business_date = ? AND is_cancelled = 0 AND returned_paise = 0 ORDER BY total_paise DESC LIMIT 1",
        (day.isoformat(),)).fetchone()[0]


def _return_one(ops, invoice: str) -> dict:
    line = ops.op_store.conn.execute("SELECT line_no FROM bill_items WHERE invoice_no = ? ORDER BY line_no LIMIT 1", (invoice,)).fetchone()[0]
    return ReturnService(ops).commit(invoice_no=invoice, items=[{"line_no": int(line), "quantity": 1, "restock": True}],
                                     refund_mode="cash", reason="test", confirmed=True)


@pytest.mark.parametrize("back", [10, None], ids=["ten_days_back", "first_of_the_month"])
def test_later_cancellation_and_partial_return_leave_an_earlier_cutoff_alone(shop, back):
    first = END.replace(day=1)
    cutoff_day = END - timedelta(days=back) if back else (first if (END - first).days >= 3 else (first - timedelta(days=1)).replace(day=1))
    cutoff = _at(cutoff_day)
    before = _snapshot(shop.op_store, cutoff)
    shop.cancel_bill(_bill_on(shop.op_store, cutoff_day - timedelta(days=1)), "later cancellation")  # the day before the cutoff
    _return_one(shop, _bill_on(shop.op_store, cutoff_day - timedelta(days=2)))
    assert _snapshot(shop.op_store, cutoff) == before
    today = prepare_daily_sales(shop.op_store, include_partial_today=True)
    assert today.dates[-1] == date.today() and today.net_sales[-1] < 0  # the money went back today, and shows today


def test_a_future_observation_does_not_reach_back_to_the_cutoff(shop):
    cutoff = _at(END - timedelta(days=7))
    before = _snapshot(shop.op_store, cutoff)
    bill = shop.commit_bill(customer_name="Walk-in", items=[{"product_name": "Late Item", "quantity": 3, "unit_price": 999, "gst_rate": 0, "discount_pct": 0}],
                            payment_mode="cash", confirmed=True)
    with shop.op_store.transaction() as conn:
        _backdate_bill(conn, bill["invoice_no"], (END - timedelta(days=3)).isoformat(), _at(END - timedelta(days=3), 11).timestamp())
    assert _snapshot(shop.op_store, cutoff) == before


def test_a_same_day_partial_refund_counts_on_that_day(shop):
    day, as_of = END - timedelta(days=5), _at(END + timedelta(days=1), 9)
    value = lambda: dict(zip(*(lambda s: (s.dates, s.net_sales))(prepare_daily_sales(shop.op_store, now=as_of))))[day]  # noqa: E731
    was = value()
    ret = _return_one(shop, _bill_on(shop.op_store, day))
    with shop.op_store.transaction() as conn:
        conn.execute("UPDATE bill_returns SET business_date = ?, created_at = ? WHERE return_no = ?", (day.isoformat(), _at(day, 18).timestamp(), ret["return_no"]))
    assert value() < was  # refunded on the day of the sale, so that day is lower and no other day moves


def test_the_same_question_twice_gives_one_answer(shop):
    ctx = SimpleNamespace(shop_ops=shop)
    first = _handle_sales_forecast(ctx, {"horizon": 1}, "owner", "en")
    second = _handle_sales_forecast(ctx, {"horizon": 1}, "owner", "en")
    assert first["summary"] == second["summary"] and second["data"].get("cache_hit") is True


@pytest.mark.parametrize("lang", LANGS)
def test_forecast_answers_give_dates_and_no_model_name(shop, lang):
    ctx = SimpleNamespace(shop_ops=shop)
    for horizon in (1, 7):
        out = _handle_sales_forecast(ctx, {"horizon": horizon}, "owner", lang)
        assert out["data"]["history_end"] in out["summary"], out["summary"]
        assert not any(name in out["summary"] for name in MODEL_DISPLAY_NAMES.values()), out["summary"]
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert tomorrow in _handle_sales_forecast(ctx, {"horizon": 1}, "owner", lang)["summary"]


def _small_shop(tmp_path, monkeypatch, days_with_sales: int):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    (tmp_path / "data").mkdir()
    store = OperationalStore(str(tmp_path / "data" / "dukaan_op.sqlite"))
    ops = ShopOperationsService(store, create_ingestion_skill(str(tmp_path / "data" / "dukaan.duckdb")))
    for k in range(days_with_sales, 0, -1):
        bill = ops.commit_bill(customer_name="Walk-in", items=[{"product_name": "Tea", "quantity": 2, "unit_price": 100 + k, "gst_rate": 0, "discount_pct": 0}],
                               payment_mode="cash", confirmed=True)
        with store.transaction() as conn:
            _backdate_bill(conn, bill["invoice_no"], (date.today() - timedelta(days=k)).isoformat(), _at(date.today() - timedelta(days=k), 11).timestamp())
    return ops


@pytest.mark.parametrize("lang", LANGS)
def test_a_new_shop_is_told_plainly(tmp_path, monkeypatch, lang):
    ops = _small_shop(tmp_path, monkeypatch, 3)
    out = _handle_sales_forecast(SimpleNamespace(shop_ops=ops), {"horizon": 1}, "owner", lang)
    assert out["data"]["enough_data"] is False and "₹" not in out["summary"]
    assert "4" in out["summary"]  # four more days of sales are needed
    ops.op_store.close()


@pytest.mark.parametrize("lang, words", [("en", "rough guess"), ("hi", "मोटा अंदाज़ा"), ("hinglish", "mota andaza")])
def test_little_history_is_called_a_rough_guess(tmp_path, monkeypatch, lang, words):
    ops = _small_shop(tmp_path, monkeypatch, 10)
    out = _handle_sales_forecast(SimpleNamespace(shop_ops=ops), {"horizon": 1}, "owner", lang)
    assert out["data"]["low_confidence"] is True and words in out["summary"], out["summary"]
    ops.op_store.close()


def _shelf(tmp_path, monkeypatch, sold_days: int, empty_days: int):
    """Sold 5 a day, then nothing left on the shelf for the last `empty_days` days."""
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    (tmp_path / "data").mkdir()
    store = OperationalStore(str(tmp_path / "data" / "dukaan_op.sqlite"))
    ops = ShopOperationsService(store, create_ingestion_skill(str(tmp_path / "data" / "dukaan.duckdb")))
    start = date.today() - timedelta(days=sold_days + empty_days)
    pid = int(ops.inventory.create_product({"product_name": "Atta 5kg", "unit": "packet", "unit_price": 250, "opening_stock": 5 * sold_days, "track_stock": True})["id"])
    with store.transaction() as conn:
        conn.execute("UPDATE stock_movements SET created_at = ? WHERE product_id = ?", (_at(start, 7).timestamp(), pid))
        conn.execute("UPDATE products SET created_at = ? WHERE id = ?", (_at(start, 7).timestamp(), pid))
    for k in range(sold_days):
        bill = ops.commit_bill(customer_name="Walk-in", items=[{"product_id": pid, "product_name": "Atta 5kg", "quantity": 5, "unit_price": 250, "gst_rate": 0, "discount_pct": 0}],
                               payment_mode="cash", confirmed=True)
        with store.transaction() as conn:
            _backdate_bill(conn, bill["invoice_no"], (start + timedelta(days=k)).isoformat(), _at(start + timedelta(days=k), 11).timestamp())
    return ops, pid


@pytest.mark.parametrize("lang, words", [("en", "out-of-stock days"), ("hi", "स्टॉक खत्म था"), ("hinglish", "stock khatam tha")])
def test_an_empty_shelf_is_left_out_said_and_reordered(tmp_path, monkeypatch, lang, words):
    ops, pid = _shelf(tmp_path, monkeypatch, sold_days=20, empty_days=6)
    item = next(x for x in compute_product_demand(ops.op_store, lang=lang)["items"] if x["product_id"] == pid)
    assert item["estimated_daily_demand"] == pytest.approx(5.0) and item["stockout_days"] >= 6
    assert item["needs_reorder"] and item["suggested_order_qty"] > 0 and words in item["explanation"]
    answer = _handle_product_demand(SimpleNamespace(shop_ops=ops), {"focus": "reorder"}, "owner", lang)["summary"]
    assert "Atta 5kg" in answer and any(w in answer for w in ("out of stock", "स्टॉक खत्म", "stock khatam"))
    ops.op_store.close()


def test_a_product_empty_the_whole_window_has_unknown_demand_not_no_sales(tmp_path, monkeypatch):
    ops, pid = _shelf(tmp_path, monkeypatch, sold_days=0, empty_days=5)
    item = next(x for x in compute_product_demand(ops.op_store)["items"] if x["product_id"] == pid)
    assert "not known" in item["explanation"] and "No recent sales" not in item["explanation"]
    ops.op_store.close()


def test_a_tie_between_models_is_settled_the_same_way_every_time(monkeypatch):
    """Equal errors were broken on measured runtime, so the same data could pick a different model each run."""
    import numpy as np

    from bi_engine import forecast_eval as fe

    real, clock = fe.backtest_model, iter(range(1000, 0, -1))

    def later_looks_faster(*args, **kwargs):
        result = real(*args, **kwargs)
        result.runtime_ms = float(next(clock))
        return result

    monkeypatch.setattr(fe, "backtest_model", later_looks_faster)
    picked = fe.evaluate_and_select(np.full(60, 1000.0), horizon=7)
    assert picked["best_single"] == "last_value" and picked["methods"] == ["last_value", "historical_mean", "ma_7"], picked["methods"]  # first in the fixed list among the ties
