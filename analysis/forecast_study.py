"""Can the rate be forecast from its own past? The table of analysis/findings.md, section 11.

    python analysis/forecast_study.py                     # up to yesterday, Tripoli time
    python analysis/forecast_study.py --last 2026-12-22   # exactly the table of findings.md

A study only: nothing here goes to the page, the API or the weekly report, and it writes no file.

"Tomorrow = today" against three simple methods and one autoregressive model, 1 and 7 days ahead. Every setting below was
fixed before the first run (feat-017 in feature_list.json) and none was changed after it.

Nothing from the future: every method and the range get only the rates up to the day of the forecast (`run` cuts the
series there), and tests/test_forecast_study.py changes the later rates and sees that no earlier forecast moves.
It is in Python and not in sql/ because the model is fitted again for every day.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DAILY = ROOT / "data" / "clean" / "daily.csv"

START = date(2024, 1, 1)           # the first day a forecast is made on; the days of 2023 are only learned from
HORIZONS = (1, 7)
ORDER = 7                          # the model: the change of a day from the changes of the 7 days before it
RANGE_DAYS = 365                   # the range: the one-day changes of the last 365 days, from the 5th to the 95th percentile
RANGE_PERCENTILES = (5, 95)
BLOCK, DRAWS, SEED = 30, 10_000, 1
LEVEL = 100 - 5 / 8                # 95% corrected for 8 comparisons: 99.375%


class Series(NamedTuple):
    days: list[date]               # every calendar day, none missing
    rates: np.ndarray              # nan: no price that day


class Study(NamedTuple):
    forecasts: dict                # horizon -> method -> the logarithm forecast on each day (nan before START)
    ranges: np.ndarray             # per day: the two ends of the range for the next day (logarithms)
    errors: dict                   # horizon -> method -> percent error of each comparison
    inside: np.ndarray             # per comparison of 1 day: did the real rate fall in the range?


def load(last: date, path: Path = DAILY) -> Series:
    with duckdb.connect(":memory:") as con:
        rows = con.execute("SELECT date::DATE, rate::DOUBLE FROM read_csv(?, header = true, all_varchar = true) "
                           "WHERE date::DATE <= ? ORDER BY 1", [str(path), last]).fetchall()
    days = [day for day, _ in rows]
    if not days or days != [days[0] + timedelta(days=i) for i in range(len(days))] or days[-1] != last:
        raise ValueError(f"{path}: a day is missing, or it does not reach {last}")
    return Series(days, np.array([np.nan if rate is None else rate for _, rate in rows]))


def filled_logs(rates: np.ndarray) -> np.ndarray:
    """The logarithm of the rate; a day with no price takes the last one before it."""
    at = np.maximum.accumulate(np.where(np.isfinite(rates), np.arange(len(rates)), 0))
    return np.log(rates[at])


# The methods: from the logarithms up to today (the last one), the logarithm h days ahead.

def base(past: np.ndarray, h: int) -> float:
    return past[-1]


def average(past: np.ndarray, h: int) -> float:
    return past[-7:].mean()


def trend(past: np.ndarray, h: int, k: int) -> float:
    return past[-1] + h * (past[-1] - past[-1 - k]) / k


def autoregression(past: np.ndarray, h: int, order: int = ORDER) -> float:
    """Least squares with a constant on every daily change so far; then h steps, each using the ones before it."""
    change = np.diff(past)
    before = np.lib.stride_tricks.sliding_window_view(change[:-1], order)      # oldest first
    x = np.column_stack([np.ones(len(before)), before])
    weights = np.linalg.lstsq(x, change[order:], rcond=None)[0]
    recent = list(change[-order:])
    for _ in range(h):
        recent.append(weights[0] + weights[1:] @ recent[-order:])
    return past[-1] + sum(recent[order:])


METHODS = {
    "base": base,
    "average": average,
    "trend_7": lambda past, h: trend(past, h, 7),
    "trend_30": lambda past, h: trend(past, h, 30),
    "ar": autoregression,
}
NAMES = {
    "base": "tomorrow = today (the base)",
    "average": "average of 7 days",
    "trend_7": "trend of 7 days",
    "trend_30": "trend of 30 days",
    "ar": "autoregressive model",
}


def next_day_range(past_rates: np.ndarray) -> tuple[float, float]:
    """Today's rate with the 5th and 95th percentiles of the real one-day changes of the last 365 days (logarithms)."""
    logs = np.log(past_rates[-RANGE_DAYS - 1:])
    change = np.diff(logs)                                                     # nan next to a day with no price
    low, high = np.percentile(change[np.isfinite(change)], RANGE_PERCENTILES)
    return logs[-1] + low, logs[-1] + high


def origins(series: Series, h: int, start: date) -> np.ndarray:
    """The days compared: from start on, with a real rate on the day itself and h days later."""
    real = np.isfinite(series.rates)
    return np.array([i for i in range(len(real) - h) if series.days[i] >= start and real[i] and real[i + h]], dtype=int)


def percent_error(forecast: np.ndarray, rates: np.ndarray) -> np.ndarray:
    return 100 * np.abs(np.exp(forecast) / rates - 1)


def run(series: Series) -> Study:
    n = len(series.days)
    forecasts = {h: {name: np.full(n, np.nan) for name in METHODS} for h in HORIZONS}
    ranges = np.full((n, 2), np.nan)
    for i in range(series.days.index(START), n):
        known = series.rates[:i + 1]                                           # nothing after today
        past = filled_logs(known)
        for h in HORIZONS:
            for name, method in METHODS.items():
                forecasts[h][name][i] = method(past, h)
        if np.isfinite(known[-1]):
            ranges[i] = next_day_range(known)

    at = {h: origins(series, h, START) for h in HORIZONS}
    errors = {h: {name: percent_error(forecasts[h][name][at[h]], series.rates[at[h] + h]) for name in METHODS} for h in HORIZONS}
    real = np.log(series.rates[at[1] + 1])
    return Study(forecasts, ranges, errors, (ranges[at[1], 0] <= real) & (real <= ranges[at[1], 1]))


def block_interval(values: np.ndarray, level: float) -> tuple[float, float]:
    """The interval of the mean: moving blocks of 30 values in a row, because neighbouring days are alike."""
    n = len(values)
    sizes = [BLOCK] * (n // BLOCK) + ([n % BLOCK] if n % BLOCK else [])
    starts = np.random.default_rng(SEED).integers(0, n - BLOCK + 1, (DRAWS, len(sizes)))
    until = np.concatenate([[0.0], np.cumsum(values, dtype=float)])
    means = (until[starts + sizes] - until[starts]).sum(axis=1) / n
    low, high = np.percentile(means, [(100 - level) / 2, (100 + level) / 2])
    return float(low), float(high)


def verdict(low: float, high: float) -> str:
    """Of a difference: the error of the method minus the error of the base."""
    return "better" if high < 0 else "worse" if low > 0 else "no clear difference"


def _signed(x: float) -> str:
    return f"{x:+.3f}".replace("-", "−")


def table(study: Study) -> str:
    """In Markdown, as it is in findings.md."""
    lines = ["| days ahead | method | comparisons | average error | minus the base (points) | 99.375% interval | against the base |",
             "|---:|---|---:|---:|---:|---|---|"]
    for h in HORIZONS:
        for name in METHODS:
            error = study.errors[h][name]
            row = f"| {h} | {NAMES[name]} | {len(error):,} | {error.mean():.3f}% |"
            if name == "base":
                lines.append(row + " | | |")
                continue
            difference = error - study.errors[h]["base"]
            low, high = block_interval(difference, LEVEL)
            lines.append(f"{row} {_signed(difference.mean())} | {_signed(low)} to {_signed(high)} | {verdict(low, high)} |")
    return "\n".join(lines)


def range_line(study: Study) -> str:
    low, high = block_interval(100.0 * study.inside, 95)
    return (f"{study.inside.sum():,} of {len(study.inside):,} ({study.inside.mean():.1%}) of the real rates fell inside the 90% range "
            f"(95% interval: {low:.1f}% to {high:.1f}%)")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--last", type=date.fromisoformat, default=None, help="the last complete day; default: yesterday")
    args = parser.parse_args(argv)
    last = args.last or datetime.now(ZoneInfo("Africa/Tripoli")).date() - timedelta(days=1)
    study = run(load(last))
    print(f"Forecasts made from {START} on, rates up to {last}\n\n{table(study)}\n\n{range_line(study)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
