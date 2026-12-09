"""src/run_sql.py and the queries in sql/: they run, read only, leave out today, and agree with pandas."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import build_daily as bd
import run_sql as rs

ROOT = rs.ROOT
DAILY = ROOT / "data" / "clean" / "daily.csv"
SQL_FILES = sorted((ROOT / "sql").glob("*.sql"))
TODAY = date(2026, 12, 1)  # fixed, so the expected numbers do not move with the clock


def rounded(x: float, places: int):
    """The SQL rounds the exact value; pandas may round a last-bit-different one the other way
    (5.05499... -> 5.05 in SQL, 5.06 in numpy). Accept anything a correct rounding could give."""
    return pytest.approx(x, abs=0.5 * 10 ** -places + 1e-9)


def run(name: str, daily: Path = DAILY, today: date = TODAY) -> pd.DataFrame:
    columns, rows = rs.run(ROOT / "sql" / name, daily, today)
    return pd.DataFrame(rows, columns=columns)


def real_days() -> pd.DataFrame:
    """daily.csv read by pandas: complete days (before TODAY) with a rate."""
    df = pd.read_csv(DAILY, parse_dates=["date"])
    return df[(df["date"] < pd.Timestamp(TODAY)) & df["rate"].notna()].sort_values("date")


def test_there_are_four_queries():
    assert [p.name for p in SQL_FILES] == ["01_yearly.sql", "02_volatility.sql", "03_premium.sql", "04_weekday.sql"]


@pytest.mark.parametrize("sql_file", SQL_FILES, ids=lambda p: p.name)
def test_every_query_returns_rows(sql_file):
    columns, rows = rs.run(sql_file, DAILY, TODAY)
    assert columns and rows


def test_main_prints_a_table(capsys):
    assert rs.main([str(ROOT / "sql" / "01_yearly.sql"), "--today", "2026-12-01"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith("days before 2026-12-01 (today, not over, left out)")
    assert out[1].split(" | ")[0].strip() == "year" and set(out[2]) <= {"-", "+"}
    assert out[-1] == "(4 rows)"


def test_main_reports_a_missing_file_or_a_bad_query(tmp_path, capsys):
    assert rs.main([str(tmp_path / "missing.sql")]) == 2
    bad = tmp_path / "bad.sql"
    bad.write_text("SELEC 1", encoding="utf-8")
    assert rs.main([str(bad)]) == 2
    assert "ERROR" in capsys.readouterr().err


# --------------------------------------------------------------------------- read only


def _snapshot(folder: Path) -> dict[str, tuple[int, int]]:
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file()}


def test_queries_cannot_touch_files_and_leave_data_as_it_was(tmp_path):
    before = _snapshot(ROOT / "data")
    for sql_file in SQL_FILES:
        rs.run(sql_file, DAILY, TODAY)
    for statement in (f"COPY daily TO '{(tmp_path / 'out.csv').as_posix()}'",
                      f"SELECT * FROM read_csv('{DAILY.as_posix()}')",
                      "SET enable_external_access = true"):
        query = tmp_path / "write.sql"
        query.write_text(statement, encoding="utf-8")
        with pytest.raises(rs.duckdb.Error):
            rs.run(query, DAILY, TODAY)
    assert not (tmp_path / "out.csv").exists()
    assert _snapshot(ROOT / "data") == before
    assert not list(ROOT.glob("*.duckdb")) and not list(ROOT.glob("*.db"))


# --------------------------------------------------------------------------- today is left out


@pytest.fixture
def small_daily(tmp_path) -> Path:
    """Two years of made-up days; the last one is 'today' with an absurd rate that must not show."""
    rows = []
    for d, rate, prem, status, quotes in [
        ("2025-12-30", 8.0, 30.0, "ok", 4), ("2025-12-31", 8.2, 32.0, "flagged", 3),
        ("2026-01-01", None, None, "no_data", 0)] + [
            # the 15th has a rate but no official rate, so no premium
            (f"2026-01-{n:02d}", 8.0 + n / 10, None if n == 15 else 30.0 + n, "ok", 5) for n in range(2, 16)] + [
        ("2026-01-16", 99.0, 999.0, "ok", 50),                 # today
    ]:
        row = {c: "" for c in bd.DAILY_COLUMNS}
        row.update(date=d, status=status, quotes_count=str(quotes), sources_independent="1")
        if rate is not None:
            row.update(rate=f"{rate:.4f}")
        if prem is not None:
            row.update(premium_pct=f"{prem:.2f}", official_base="6.0000")
        rows.append(row)
    path = tmp_path / "daily.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=bd.DAILY_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.mark.parametrize("sql_file", SQL_FILES, ids=lambda p: p.name)
def test_today_is_left_out_of_every_query(small_daily, sql_file):
    columns, rows = rs.run(sql_file, small_daily, date(2026, 1, 16))
    cells = [v for row in rows for v in row]
    assert rows and date(2026, 1, 16) not in cells and "2026-01-16" not in cells
    # Today's rate (99), premium (999) and the jump to it (+942%) are all >= 99; no other value
    # is (the year column aside).
    numbers = [v for row in rows for c, v in zip(columns, row) if c != "year" and isinstance(v, (int, float))]
    assert numbers and all(v < 99 for v in numbers)
    # As if run a day later, the 16th is complete and shows up.
    _, later = rs.run(sql_file, small_daily, date(2026, 1, 17))
    assert later != rows


def test_small_daily_by_hand(small_daily):
    yearly = run("01_yearly.sql", small_daily, date(2026, 1, 16))
    assert yearly[["year", "first_rate", "last_rate", "last_status", "change_pct"]].values.tolist() == [
        [2025, 8.0, 8.2, "flagged", 2.5], [2026, 8.2, 9.5, "ok", 15.85]]
    weekday = run("04_weekday.sql", small_daily, date(2026, 1, 16))
    assert weekday["days"].sum() == 17 and weekday["no_data_days"].sum() == 1
    assert weekday.loc[weekday["weekday"] == "Thursday", "no_data_days"].item() == 1   # 2026-01-01


def test_a_day_without_premium_is_counted_and_never_the_max(small_daily):
    # The 15th has the highest rate of 2026 but no premium; the max must be the 14th (30 + 14).
    premium = run("03_premium.sql", small_daily, date(2026, 1, 16)).set_index("year")
    assert premium.loc["2026", ["days_used", "days_without_official", "premium_max"]].tolist() == [13, 1, 44.0]
    assert str(premium.loc["2026", "max_date"]) == "2026-01-14"
    assert str(premium.loc["2026", "min_date"]) == "2026-01-02"


# --------------------------------------------------------------------------- the same numbers with pandas


def test_yearly_matches_pandas():
    days = real_days()
    g = days.groupby(days["date"].dt.year)
    expected = pd.DataFrame({
        "year": g["date"].first().index.astype(int),
        "first_rate": g["rate"].first().values, "last_rate": g["rate"].last().values,
        "first_day": g["date"].first().dt.date.values, "last_day": g["date"].last().dt.date.values,
        "days_with_price": g.size().values,
    })
    got = run("01_yearly.sql")
    pd.testing.assert_frame_equal(got[expected.columns].reset_index(drop=True), expected, check_dtype=False)
    change = (expected["last_rate"] / expected["first_rate"] - 1) * 100
    assert got["change_pct"].tolist() == [rounded(x, 2) for x in change]


def test_volatility_matches_pandas():
    days = real_days()
    days["change_pct"] = days["rate"].pct_change() * 100     # from the previous day with a price
    month = days["date"].dt.strftime("%Y-%m")
    g = days.groupby(month)["change_pct"]
    vol = g.std()[g.count() >= 10].sort_values(ascending=False).head(5)
    got = run("02_volatility.sql")
    assert got["month"].tolist() == vol.index.tolist()
    assert got["volatility_pct"].tolist() == [rounded(x, 3) for x in vol]


def test_premium_matches_pandas():
    days = real_days()
    got = run("03_premium.sql").set_index("year")
    for year, g in list(days.groupby(days["date"].dt.year)) + [("all", days)]:
        p = g.dropna(subset=["premium_pct"])
        row = got.loc[str(year)]
        assert row["days_used"] == len(p) and row["days_without_official"] == len(g) - len(p)
        assert row["premium_max"] == p["premium_pct"].max() and row["premium_min"] == p["premium_pct"].min()
        assert row["max_date"] == p.loc[p["premium_pct"].idxmax(), "date"].date()
        assert row["min_date"] == p.loc[p["premium_pct"].idxmin(), "date"].date()
        assert row["premium_avg"] == rounded(p["premium_pct"].mean(), 2)


def test_weekday_matches_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[df["date"] < pd.Timestamp(TODAY)]
    got = run("04_weekday.sql").set_index("weekday")
    for name, g in df.groupby(df["date"].dt.day_name()):
        assert got.loc[name, "days"] == len(g)
        assert got.loc[name, "days_with_price"] == g["rate"].notna().sum()
        assert got.loc[name, "no_data_days"] == (g["status"] == "no_data").sum()
        assert got.loc[name, "avg_quotes"] == rounded(g.loc[g["rate"].notna(), "quotes_count"].mean(), 2)
