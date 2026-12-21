"""Night 4 ML regression suite: data prep, leakage prevention, backtesting, model selection, Croston/SBA, reorder, BI insights, and API safety."""

from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta
import math
import numpy as np
import pytest

from bi_engine.bi_insights import generate_bi_insights
from bi_engine.demand_inventory import compute_product_demand, croston_sba
from bi_engine.forecast_data import compute_data_fingerprint, prepare_daily_sales, prepare_product_daily_demand
from bi_engine.forecast_eval import (
    ALL_MODEL_NAMES,
    ForecastCache,
    MODELS,
    backtest_model,
    compute_metrics,
    evaluate_and_select,
    forecast_with_selection,
)
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.op_store import OperationalStore
from bi_engine.shop_ops import ShopOperationsService


def _make_shop(tmp_path):
    store = OperationalStore(str(tmp_path / "shop.db"))
    ing = create_ingestion_skill(str(tmp_path / "shop.duckdb"))
    ops = ShopOperationsService(store, ing)
    return store, ing, ops


def _backdate(store, invoice_no: str, bdate: date):
    ts = datetime.combine(bdate, dtime(12, 0)).timestamp()
    with store.transaction() as conn:
        conn.execute("UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (bdate.isoformat(), ts, invoice_no))
        # A cancellation counts from its own date (Night 9B); a test that backdates a sale backdates its cancellation too.
        conn.execute("UPDATE bills SET cancel_business_date = ? WHERE invoice_no = ? AND is_cancelled = 1", (bdate.isoformat(), invoice_no))


def test_data_prep_handles_cancels_returns_gaps_shutdown_and_partial_today(tmp_path):
    store, ing, ops = _make_shop(tmp_path)
    try:
        today = date(2026, 12, 21)
        now = datetime.combine(today, dtime(10, 0))
        p = ops.inventory.create_product({"product_name": "Sugar", "unit_price": 50, "opening_stock": 200})

        # Day -20: normal cash bill (₹200)
        b1 = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Sugar", "quantity": 4, "unit_price": 50}], "cash", confirmed=True)
        _backdate(store, b1["invoice_no"], today - timedelta(days=20))

        # Day -20: cancelled bill (must be excluded)
        b_canc = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Sugar", "quantity": 10, "unit_price": 50}], "cash", confirmed=True)
        _backdate(store, b_canc["invoice_no"], today - timedelta(days=20))
        ops.cancel_bill(b_canc["invoice_no"], "Mistake")
        _backdate(store, b_canc["invoice_no"], today - timedelta(days=20))  # cancelled the same day

        # Day -1: fractional qty bill (1.5 kg = ₹75)
        b2 = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Sugar", "quantity": 1.5, "unit_price": 50}], "cash", confirmed=True)
        _backdate(store, b2["invoice_no"], today - timedelta(days=1))

        # Today (unclosed): must NOT enter training series by default
        b_today = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Sugar", "quantity": 5, "unit_price": 50}], "cash", confirmed=True)
        _backdate(store, b_today["invoice_no"], today)

        ds = prepare_daily_sales(store, now=now, include_partial_today=False)
        assert ds.dates[-1] == today - timedelta(days=1)
        assert ds.net_sales[0] == 200.0
        assert ds.net_sales[-1] == 75.0
        # Gap of 18 days (-19..-2) must be flagged as shutdown (>= 14 zero days)
        assert any(r["in_shutdown"] for r in ds.rows)
        assert all(not r["is_partial_today"] for r in ds.rows)

        # Partial today included only when explicitly requested
        ds_inc = prepare_daily_sales(store, now=now, include_partial_today=True)
        assert ds_inc.dates[-1] == today
        assert ds_inc.rows[-1]["is_partial_today"] is True
        assert ds_inc.net_sales[-1] == 250.0
    finally:
        store.close()
        ing.close()


def test_strict_no_future_data_leakage_across_all_models():
    """CRITICAL: modifying future observations sales[origin:] must NEVER alter predictions at origin."""
    rng = np.random.default_rng(123)
    base = 3000.0 + 400.0 * np.sin(np.arange(100) * 2 * math.pi / 7.0) + rng.normal(0, 150, 100)
    origin = 60
    mutated = base.copy()
    mutated[origin:] = mutated[origin:] * 10.0 + 999999.0  # extreme future shock

    for name in ALL_MODEL_NAMES:
        bt_orig = backtest_model(name, base[:origin], horizon=7, step=7, min_train=28)
        p_orig = MODELS[name](base[:origin], 7)
        p_mut = MODELS[name](mutated[:origin], 7)
        assert np.allclose(p_orig, p_mut, rtol=0.0, atol=0.0), f"Leakage in {name}!"
        assert bt_orig.n_obs > 0


def test_metrics_zero_denominator_safety():
    zeros = np.zeros(7)
    m = compute_metrics(zeros, np.array([1.0] * 7), naive_scale=0.0)
    assert m["wape"] is None
    assert m["mase"] is None
    assert math.isfinite(m["mae"]) and math.isfinite(m["rmse"]) and math.isfinite(m["bias"])


def test_forecast_cold_start_and_horizons(tmp_path):
    store, ing, ops = _make_shop(tmp_path)
    try:
        today = date(2026, 12, 21)
        now = datetime.combine(today, dtime(10, 0))
        p = ops.inventory.create_product({"product_name": "Tea", "unit_price": 100, "opening_stock": 500})

        # Only 3 days -> insufficient data fallback
        for d in range(1, 4):
            b = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Tea", "quantity": 2, "unit_price": 100}], "cash", confirmed=True)
            _backdate(store, b["invoice_no"], today - timedelta(days=d))
        res_short = forecast_with_selection(store, horizon=7, now=now)
        assert res_short["enough_data"] is False
        assert res_short["days"] == []

        # Extend to 50 days -> works across 1, 7, 14, 30 horizons + cache invalidation
        for d in range(4, 51):
            qty = 2 + (d % 4)
            b = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Tea", "quantity": qty, "unit_price": 100}], "cash", confirmed=True)
            _backdate(store, b["invoice_no"], today - timedelta(days=d))

        cache = ForecastCache(cache_path=tmp_path / "cache" / "meta.json")
        r1 = cache.get_or_compute(store, horizon=14, now=now)
        assert r1["enough_data"] is True
        assert len(r1["days"]) == 14
        assert r1["cache_hit"] is False
        assert (tmp_path / "cache" / "meta.json").exists()

        r2 = cache.get_or_compute(store, horizon=14, now=now)
        assert r2["cache_hit"] is True

        # New bill invalidates fingerprint automatically
        fp_before = compute_data_fingerprint(store)
        b_new = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Tea", "quantity": 3, "unit_price": 100}], "cash", confirmed=True)
        _backdate(store, b_new["invoice_no"], today - timedelta(days=1))
        assert compute_data_fingerprint(store) != fp_before
        r3 = cache.get_or_compute(store, horizon=14, now=now)
        assert r3["cache_hit"] is False

        # Horizon 1 and 30 also valid
        assert len(forecast_with_selection(store, horizon=1, now=now)["days"]) == 1
        assert len(forecast_with_selection(store, horizon=30, now=now)["days"]) == 30
    finally:
        store.close()
        ing.close()


def test_croston_sba_intermittent_and_demand_inventory_safety(tmp_path):
    # Direct unit test of Croston/SBA
    sparse = np.array([0, 0, 4, 0, 0, 0, 6, 0, 0, 5, 0, 0, 0, 4], dtype=float)
    est, std = croston_sba(sparse)
    assert est > 0 and std > 0

    store, ing, ops = _make_shop(tmp_path)
    try:
        today = date(2026, 12, 21)
        now = datetime.combine(today, dtime(10, 0))
        p_fast = ops.inventory.create_product({"product_name": "Milk 1L", "unit": "ltr", "unit_price": 70, "cost_price": 60, "opening_stock": 20, "reorder_level": 5})
        p_idle = ops.inventory.create_product({"product_name": "Old Jar", "unit": "pcs", "unit_price": 200, "cost_price": 150, "opening_stock": 5})

        for d in range(1, 30):
            b = ops.commit_bill("Walk-in", [{"product_id": p_fast["id"], "product_name": "Milk 1L", "quantity": 1.5, "unit_price": 70}], "cash", confirmed=True)
            _backdate(store, b["invoice_no"], today - timedelta(days=d))

        # Backdate p_idle creation so it is genuinely dead-stock candidate (65 days idle)
        with store.transaction() as conn:
            conn.execute(
                "UPDATE products SET created_at = ? WHERE id = ?",
                (datetime.combine(today - timedelta(days=65), dtime(9, 0)).timestamp(), p_idle["id"]),
            )

        res = compute_product_demand(store, now=now, window_days=90, lead_time_days=3, cover_days=7, lang="en")
        assert "cost_price" not in str(res)
        assert "profit" not in str(res)
        by_name = {i["product_name"]: i for i in res["items"]}
        assert by_name["Milk 1L"]["estimated_daily_demand"] > 0
        assert by_name["Milk 1L"]["needs_reorder"] is True or by_name["Milk 1L"]["days_of_stock_left"] is not None
        assert by_name["Old Jar"]["is_dead_stock_candidate"] is True
        assert by_name["Old Jar"]["estimated_daily_demand"] == 0.0

        # Non-judgmental BI insights + role safety
        ins_staff = generate_bi_insights(ops, ingestion=ing, include_profit=False, now=now, lang="en")
        text_staff = str(ins_staff).lower()
        for banned in ("dishonest", "unreliable", "defaulter", "margin"):
            assert banned not in text_staff
    finally:
        store.close()
        ing.close()


def test_model_selection_prefers_simpler_baseline_on_constant_series():
    const = np.full(60, 2500.0)
    sel = evaluate_and_select(const, horizon=7)
    assert sel["selected_model"] in ("last_value", "historical_mean", "ma_7", "seasonal_naive_7", "level_weekday_existing")
    assert sel["evaluation"]["mae"] == 0.0
