"""analysis/forecast_study.py: every method by hand, nothing from the future, and the table of findings.md, section 11."""

from __future__ import annotations

import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "analysis"))
import forecast_study as fs

LAST = date(2026, 12, 22)          # what findings.md was written from
NAN = float("nan")


def series(rates: list[float], first: date = date(2024, 1, 1)) -> fs.Series:
    return fs.Series([first + timedelta(days=i) for i in range(len(rates))], np.array(rates, dtype=float))


# By hand

def test_an_empty_day_takes_the_last_rate_before_it():
    assert np.exp(fs.filled_logs(np.array([5, NAN, NAN, 6, NAN]))) == pytest.approx([5, 5, 5, 6, 6])


def test_the_simple_methods_by_hand():
    past = np.log([1, 2, 4, 8, 16, 32, 64, 128])                  # doubles every day
    assert np.exp(fs.base(past, 1)) == pytest.approx(128)
    assert np.exp(fs.average(past, 1)) == pytest.approx(16)       # the middle one of the last seven: 2 to 128
    assert np.exp(fs.average(past, 7)) == pytest.approx(16)
    assert np.exp(fs.trend(past, 1, 7)) == pytest.approx(256)
    assert np.exp(fs.trend(past, 7, 7)) == pytest.approx(128 * 128)
    # only the two ends count: 1 thirty days ago, 8 today, so ten days ahead is one more doubling
    assert np.exp(fs.trend(np.log([1, *[3] * 29, 8]), 10, 30)) == pytest.approx(16)


def test_the_model_by_hand():
    # the changes are 1, 3, 7, 15: each is twice the one before, plus 1. So 31 comes next, and then 63.
    past = np.array([0, 1, 4, 11, 26], dtype=float)
    assert fs.autoregression(past, 1, order=1) == pytest.approx(26 + 31)
    assert fs.autoregression(past, 2, order=1) == pytest.approx(26 + 31 + 63)


def test_the_error_by_hand():
    forecast = np.log([11.0, 9.0, 10.0])
    assert fs.percent_error(forecast, np.array([10.0, 10.0, 10.0])) == pytest.approx([10, 10, 0])


def test_only_days_with_a_real_rate_at_both_ends_are_compared():
    s = series([5, 5, NAN, 6, 6, 6, NAN, 6, 6])
    one, seven = (fs.origins(s, h, date(2024, 1, 2)) for h in (1, 7))
    assert [s.days[i].day for i in one] == [4, 5, 8]
    assert [s.days[i].day for i in seven] == [2]


def test_the_range_by_hand():
    # one-day changes of 0, 1, ... 20 percent (in logarithms): the 5th percentile is 1, the 95th is 19
    logs = np.cumsum([0, *[x / 100 for x in range(21)]])
    assert fs.next_day_range(np.exp(logs)) == pytest.approx((logs[-1] + 0.01, logs[-1] + 0.19))


def test_the_range_leaves_out_a_change_over_an_empty_day():
    assert fs.next_day_range(np.array([1.0, NAN, 5.0, 5.0, 5.0])) == pytest.approx((np.log(5), np.log(5)))


def test_the_range_uses_the_last_365_days():
    # 30 changes of 1, then none. Inside the 365 days they are more than 5% of the changes; one step older and they are gone.
    inside = np.concatenate([np.arange(31.0), np.full(335, 30.0)])
    outside = np.concatenate([np.arange(31.0), np.full(365, 30.0)])
    assert fs.next_day_range(np.exp(inside)) == pytest.approx((30, 31))
    assert fs.next_day_range(np.exp(outside)) == pytest.approx((30, 30))


def test_the_blocks_by_hand():
    assert fs.block_interval(np.full(100, 2.0), 95) == pytest.approx((2, 2))
    assert fs.block_interval(np.arange(30.0), 95) == pytest.approx((14.5, 14.5))    # one block holds everything


def test_the_blocks_against_a_plain_loop():
    values = np.random.default_rng(5).normal(size=100).cumsum()   # neighbours are alike, and 100 is not a multiple of 30
    rng = np.random.default_rng(9)
    means = []
    for _ in range(10_000):
        starts = rng.integers(0, 71, 4)                           # 30 + 30 + 30, and the first 10 of the last block
        means.append(np.concatenate([values[s:s + n] for s, n in zip(starts, (30, 30, 30, 10), strict=True)]).mean())
    expected = np.percentile(means, [2.5, 97.5])
    assert fs.block_interval(values, 95) == pytest.approx(expected, abs=0.04 * (expected[1] - expected[0]))


@pytest.mark.parametrize("interval, word", [((0.01, 0.2), "worse"), ((-0.2, -0.01), "better"), ((-0.1, 0.1), "no clear difference")])
def test_a_method_wins_only_if_the_whole_interval_is_on_its_side(interval, word):
    assert fs.verdict(*interval) == word                          # difference = its error minus the error of the base


# The real data

@pytest.fixture(scope="module")
def real():
    return fs.load(LAST)


@pytest.fixture(scope="module")
def study(real):
    return fs.run(real)


def test_the_future_does_not_change_an_old_forecast_or_range(real, study):
    cut = real.days.index(date(2025, 6, 30))
    rng = np.random.default_rng(3)
    other = real.rates.copy()
    after_cut = rng.uniform(1, 100, len(other) - cut - 1)
    after_cut[rng.random(len(after_cut)) < 0.2] = np.nan
    other[cut + 1:] = after_cut
    changed = fs.run(fs.Series(real.days, other))
    for h in fs.HORIZONS:
        for name in fs.METHODS:
            before, after = study.forecasts[h][name], changed.forecasts[h][name]
            assert np.isfinite(before[:cut + 1]).sum() > 500
            assert np.array_equal(before[:cut + 1], after[:cut + 1], equal_nan=True)
            assert not np.array_equal(before[cut + 1:], after[cut + 1:], equal_nan=True)       # the change was a real one
    assert np.isfinite(study.ranges[:cut + 1]).sum() > 1000
    assert np.array_equal(study.ranges[:cut + 1], changed.ranges[:cut + 1], equal_nan=True)
    assert not np.array_equal(study.ranges[cut + 1:], changed.ranges[cut + 1:], equal_nan=True)


def test_the_model_against_pandas(real, study):
    logs = pd.Series(np.log(real.rates)).ffill()
    for day in (date(2024, 1, 1), date(2025, 6, 30), date(2026, 12, 15)):
        i = real.days.index(day)
        change = logs[:i + 1].diff()
        table = pd.concat({k: change.shift(k) for k in range(8)}, axis=1).dropna()
        x = np.column_stack([np.ones(len(table)), table[list(range(1, 8))]])
        weights = np.linalg.solve(x.T @ x, x.T @ table[0].to_numpy())
        recent, total = list(change.iloc[-7:]), logs[i]
        for step in range(1, 8):
            recent.append(weights[0] + sum(weights[k] * recent[-k] for k in range(1, 8)))
            total += recent[-1]
            if step in fs.HORIZONS:
                assert study.forecasts[step]["ar"][i] == pytest.approx(total, abs=1e-9)


def test_the_errors_and_the_range_against_pandas(real, study):
    rate = pd.Series(real.rates, index=pd.to_datetime(real.days))
    for h in fs.HORIZONS:
        both = pd.DataFrame({"now": rate, "then": rate.shift(-h)}).dropna()["2024-01-01":]
        assert len(both) == len(study.errors[h]["base"])
        assert study.errors[h]["base"].mean() == pytest.approx(100 * (both["now"] / both["then"] - 1).abs().mean())
        for name in fs.METHODS:
            guess = pd.Series(np.exp(study.forecasts[h][name]), index=rate.index)[both.index]
            assert study.errors[h][name].mean() == pytest.approx(100 * (guess / both["then"] - 1).abs().mean())
    change = np.log(rate).diff()
    both = pd.DataFrame({"now": rate, "then": rate.shift(-1)}).dropna()["2024-01-01":]
    low, high = (change.rolling(365, min_periods=1).quantile(q)[both.index] for q in (0.05, 0.95))
    move = np.log(both["then"] / both["now"])
    assert study.inside.mean() == pytest.approx(((move >= low) & (move <= high)).mean())


def test_the_numbers_the_user_computed_alone(real, study):
    """With the user's measure, |log(forecast) - log(real)| * 100, once: the official measure is the percent error."""
    logs = np.log(real.rates)
    filled = pd.Series(logs).ffill().to_numpy()
    known = {1: (1063, {"base": 0.709, "average": 1.359, "trend_30": 0.732, "trend_7": 0.757}, 0.745),
             7: (1049, {"base": 2.214, "average": 2.658, "trend_30": 2.453, "trend_7": 2.895}, 2.209)}
    for h, (count, errors, fifth) in known.items():
        at = fs.origins(real, h, fs.START)
        assert len(at) == count
        got = {name: round(100 * np.abs(study.forecasts[h][name][at] - logs[at + h]).mean(), 3) for name in errors}
        # tried by the user before the settings were fixed, not one of the 8: the day + 0.3 * the move of the day before
        tried = filled[at] + 0.3 * (filled[at] - filled[at - 1])
        assert (got, round(100 * np.abs(tried - logs[at + h]).mean(), 3)) == (errors, fifth)


def test_findings_holds_what_the_script_prints(study):
    section = (ROOT / "analysis" / "findings.md").read_text(encoding="utf-8").partition("\n## 11. ")[2].partition("\n## ")[0]
    assert fs.table(study) in section
    assert fs.range_line(study) in " ".join(section.split())
