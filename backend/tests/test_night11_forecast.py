"""Night 11: a short shortage is not a trend, the future is never read, and the range means what the scorer measures."""
from __future__ import annotations

import numpy as np
import pytest

from bi_engine import forecast_eval as fe

WEEKDAY = np.array([0, 40, -30, 10, 60, 250, 180], dtype=float)


def days(weeks, level=3500.0, growth=0.0):
    return np.concatenate([level + growth * w + WEEKDAY for w in range(weeks)])


@pytest.mark.parametrize("weeks", [4, 5, 6, 8])
@pytest.mark.parametrize("low_week_from_end", [2, 3])
def test_one_week_of_empty_shelves_does_not_pull_the_forecast_down(weeks, low_week_from_end):
    normal = days(weeks)
    y = normal.copy()
    start = len(y) - low_week_from_end * 7
    y[start:start + 7] *= 0.25
    got = fe.model_robust_weekly(y, 7)
    assert abs(got.mean() - normal[-7:].mean()) < 0.1 * normal[-7:].mean()


def test_a_shortage_over_two_of_four_weeks_is_split_in_the_middle_and_not_continued_downwards():
    # Half the known weeks are poor, so nothing can tell a shortage from a fall yet. It may not go below what was seen.
    y = days(4)
    y[11:18] *= 0.25
    levels = [np.sort(w)[1:-1].mean() for w in y.reshape(4, 7)]
    assert min(levels) < fe.model_robust_weekly(y, 7).mean() < max(levels)


def test_real_growth_is_still_followed():
    y = days(8, growth=200.0)
    assert fe.model_robust_weekly(y, 7).mean() > y[-7:].mean() + 100


@pytest.mark.parametrize("name", fe.ALL_MODEL_NAMES)
@pytest.mark.parametrize("y", [
    np.zeros(60), -np.ones(60) * 50, np.r_[np.zeros(59), 9e5], np.r_[days(6), np.zeros(12)], np.r_[days(3), 100.0, -4000.0],
    np.array([500.0]), days(2)[:9],
], ids=["zeros", "refunds only", "one sale", "closed", "refund last", "one day", "nine days"])
def test_every_method_stays_finite_and_never_below_zero(name, y):
    got = fe.MODELS[name](y.astype(float), 7)
    assert len(got) == 7 and np.isfinite(got).all() and (got >= 0).all()


@pytest.mark.parametrize("horizon", [1, 7])
def test_the_choice_and_the_errors_come_from_the_past_only(horizon):
    rng = np.random.default_rng(11)
    y = days(12) + rng.normal(0, 200, 84)
    memory = np.r_[y[:60], rng.uniform(0, 9e5, 24)]
    a, b = fe.evaluate_and_select(y[:60].copy(), horizon=horizon), fe.evaluate_and_select(memory[:60], horizon=horizon)
    assert a["selected_model"] == b["selected_model"] and a["_residuals"] == b["_residuals"]


def test_the_range_needs_ten_errors_and_aims_at_ninety_percent():
    assert fe.residual_band([5.0] * 9) is None
    errors = [float(v) for v in range(1, 36)]
    lo, hi = fe.residual_band(errors)
    assert lo == -hi and sum(e <= hi for e in errors) / 35 >= 0.9
