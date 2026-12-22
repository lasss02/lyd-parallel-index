"""src/run_sql.py and the queries in sql/: they run, read only, leave out today, and agree with pandas."""

from __future__ import annotations

import csv
from datetime import date
from fractions import Fraction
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


def test_the_queries_are_these():
    assert [p.name for p in SQL_FILES] == ["01_yearly.sql", "02_volatility.sql", "03_premium.sql", "04_weekday.sql",
                                           "05_premium_by_tax_period.sql", "06_event_jan2026.sql",
                                           "06_event_jan2026_days.sql", "07_event_tax_sensitivity.sql",
                                           "08_injection_event.sql", "08_injection_peak_trough.sql",
                                           "08_injection_rebound.sql", "08_injection_weekly.sql",
                                           "09_cheque_monthly.sql", "09_cheque_periods.sql", "09_weekday_moves.sql",
                                           "10_cheque_all_days.sql", "10_latest_day.sql", "11_weekly_facts.sql",
                                           "12_big_moves.sql", "13_event_moves.sql"]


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
            row.update(rate=f"{rate:.4f}", cheque_rate=f"{rate + 0.5:.4f}")     # today's cheque: 99.5
        if prem is not None:
            # a 15% tax, as in December 2025 and January 2026: official 6.0, with tax 6.9
            row.update(premium_pct=f"{prem:.2f}", official_base="6.0000", official_with_tax="6.9000",
                       premium_with_tax_pct=f"{(rate / 6.9 - 1) * 100:.2f}")
        rows.append(row)
    path = tmp_path / "daily.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=bd.DAILY_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


# The 08 queries look at March-May 2026, outside small_daily: test_08_leaves_out_today covers them.
# 11 looks at the last complete week, the same one on both days: test_weekly_facts_leave_out_this_week.
@pytest.mark.parametrize("sql_file", [f for f in SQL_FILES if f.name[:2] not in ("08", "11")], ids=lambda p: p.name)
def test_today_is_left_out_of_every_query(small_daily, sql_file):
    columns, rows = rs.run(sql_file, small_daily, date(2026, 1, 16))
    cells = [v for row in rows for v in row]
    assert rows and date(2026, 1, 16) not in cells and "2026-01-16" not in cells
    # Today's rate (99), premium (999) and the jump to it (+942%) are all >= 99; no other value
    # is (the year column aside, and a share of 100%: every made-up day goes up).
    numbers = [v for row in rows for c, v in zip(columns, row, strict=True)
               if c not in ("year", "up_share_pct") and isinstance(v, (int, float))]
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
        for column, max_date, min_date in (("premium_pct", "max_date", "min_date"),
                                           ("premium_with_tax_pct", "with_tax_max_date", "with_tax_min_date")):
            name = column.removesuffix("_pct")
            assert p[column].notna().all()                      # a day with a premium has both
            assert row[f"{name}_avg"] == rounded(p[column].mean(), 2)
            assert row[f"{name}_max"] == p[column].max() and row[f"{name}_min"] == p[column].min()
            assert row[max_date] == p.loc[p[column].idxmax(), "date"].date()
            assert row[min_date] == p.loc[p[column].idxmin(), "date"].date()


def test_premium_averages_with_and_without_tax_are_the_ones_reported():
    # The two averages per year, as written in analysis/findings.md (days before 2026-12-09).
    got = run("03_premium.sql", today=date(2026, 12, 9)).set_index("year")
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[(df["date"] < "2026-12-09") & df["premium_pct"].notna()]
    by_year = df.groupby(df["date"].dt.year)[["premium_pct", "premium_with_tax_pct"]].mean()
    for year, without, with_tax in [(2024, 40.32, 19.6), (2025, 39.06, 20.92), (2026, 45.69, 42.31)]:
        assert (got.loc[str(year), "premium_avg"], got.loc[str(year), "premium_with_tax_avg"]) == (without, with_tax)
        assert by_year.loc[year].tolist() == [rounded(without, 2), rounded(with_tax, 2)]


def test_premium_by_tax_period_matches_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[(df["date"] < pd.Timestamp(TODAY)) & df["rate"].notna() & df["premium_pct"].notna()].copy()
    df["tax"] = ((df["official_with_tax"] / df["official_base"] - 1) * 100).round(1)
    tax_end = pd.Timestamp("2026-02-27")             # the regime event with tax_pct 0
    df["period"] = [f"tax {t:g}%" if t > 0 else "before the tax" if d < tax_end else "after the tax ended"
                    for t, d in zip(df["tax"], df["date"], strict=True)]
    got = run("05_premium_by_tax_period.sql").set_index("period")
    assert got.index.tolist() == ["before the tax", "tax 27%", "tax 20%", "tax 15%", "after the tax ended"]
    # (the DataFrame turns the SQL NULL of "before the tax" into NaN)
    assert [None if pd.isna(d) else d for d in got["event_date"]] == [
        None, "2024-03-24", "2024-10-07", "2024-11-21", "2026-02-27"]
    for period, g in df.groupby("period"):
        row = got.loc[period]
        assert row["days"] == len(g) and g["tax"].nunique() == 1 and row["tax_pct"] == g["tax"].iloc[0]
        assert (row["first_day"], row["last_day"]) == (g["date"].min().date(), g["date"].max().date())
        assert row["premium_avg"] == rounded(g["premium_pct"].mean(), 2)
        assert row["premium_with_tax_avg"] == rounded(g["premium_with_tax_pct"].mean(), 2)
    # Every day with a premium is in one period.
    assert got["days"].sum() == len(df)


def test_a_tax_no_event_lists_shows_with_no_event_date(small_daily, tmp_path):
    events = tmp_path / "regime_events.csv"
    events.write_text("date,event,tax_pct,devaluation_pct,keyword,source\n"
                      "2026-01-18,tax ended,0,,x,news\n", encoding="utf-8")
    columns, rows = rs.run(ROOT / "sql" / "05_premium_by_tax_period.sql", small_daily, date(2026, 1, 16), events)
    assert [dict(zip(columns, r, strict=True))["period"] for r in rows] == ["tax 15%"]
    assert dict(zip(columns, rows[0], strict=True))["event_date"] is None


def test_weekday_matches_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[df["date"] < pd.Timestamp(TODAY)]
    got = run("04_weekday.sql").set_index("weekday")
    for name, g in df.groupby(df["date"].dt.day_name()):
        assert got.loc[name, "days"] == len(g)
        assert got.loc[name, "days_with_price"] == g["rate"].notna().sum()
        assert got.loc[name, "no_data_days"] == (g["status"] == "no_data").sum()
        assert got.loc[name, "avg_quotes"] == rounded(g.loc[g["rate"].notna(), "quotes_count"].mean(), 2)


# --------------------------------------------------------------------------- 06: around 2026-01-18


def test_the_event_day_is_the_devaluation_in_regime_events():
    with (ROOT / "data" / "ref" / "regime_events.csv").open(encoding="utf-8") as fh:
        days = [r["date"] for r in csv.DictReader(fh) if r["devaluation_pct"] == "14.7"]
    assert days == ["2026-01-18"]
    for name in ("06_event_jan2026.sql", "06_event_jan2026_days.sql"):
        assert "DATE '2026-01-18' AS event_day" in (ROOT / "sql" / name).read_text(encoding="utf-8")


def test_event_windows_match_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[df["date"] < pd.Timestamp(TODAY)]
    rel = (df["date"] - pd.Timestamp("2026-01-18")).dt.days
    got = run("06_event_jan2026.sql")
    assert list(zip(got["window_days"], got["period"], strict=True)) == [(14, "before"), (14, "after"), (30, "before"), (30, "after")]
    for n in (14, 30):
        periods = {"before": df[rel.between(-n, -1)], "after": df[rel.between(1, n)]}  # day 0 in neither
        for period, g in periods.items():
            row = got[(got["window_days"] == n) & (got["period"] == period)].iloc[0]
            assert len(g) == n                                     # every calendar day is in daily.csv
            assert (row["first_day"], row["last_day"]) == (g["date"].min().date(), g["date"].max().date())
            assert row["days_with_price"] == g["rate"].count()
            assert row["days_with_premium"] == g["premium_with_tax_pct"].count()
            assert row["parallel_avg"] == rounded(g["rate"].mean(), 4)
            assert row["official_with_tax_avg"] == rounded(g["official_with_tax"].mean(), 4)
            assert row["premium_with_tax_avg"] == rounded(g["premium_with_tax_pct"].mean(), 2)
        before, after = periods["before"], periods["after"]
        row = got[(got["window_days"] == n) & (got["period"] == "after")].iloc[0]
        assert row["parallel_change_pct"] == rounded((after["rate"].mean() / before["rate"].mean() - 1) * 100, 2)
        assert row["official_change_pct"] == rounded(
            (after["official_with_tax"].mean() / before["official_with_tax"].mean() - 1) * 100, 2)
        p_before, p_after = before["premium_with_tax_pct"].mean(), after["premium_with_tax_pct"].mean()
        assert row["premium_change_pct"] == rounded((p_after / p_before - 1) * 100, 2)
        assert row["premium_change_pts"] == rounded(p_after - p_before, 2)
        assert got[(got["window_days"] == n) & (got["period"] == "before")]["parallel_change_pct"].isna().all()


def test_event_numbers_are_the_ones_reported():
    # analysis/findings.md, section 6 and "Definitions change the answer"
    got = run("06_event_jan2026.sql").set_index(["window_days", "period"])
    assert tuple(got.loc[(14, "after"), ["parallel_change_pct", "premium_change_pts"]]) == (2.41, -17.11)
    assert tuple(got.loc[(30, "after"), ["parallel_change_pct", "premium_change_pts"]]) == (5.78, -12.94)
    assert tuple(got.loc[(14, "after"), ["official_with_tax_avg", "premium_with_tax_avg"]]) == (7.295, 23.49)
    assert tuple(got.loc[(14, "before"), ["parallel_avg", "premium_with_tax_avg"]]) == (8.7968, 40.61)


def test_event_day_by_day():
    got = run("06_event_jan2026_days.sql")
    assert got["rel_day"].tolist() == list(range(-14, 15))       # day 0 shown here
    day = got.set_index("rel_day")
    # The citizen's 15% stays on every day; the new official rate comes on day 1.
    assert (day["tax_pct"] == 15.0).all()
    assert (day.loc[0, "official_base"], day.loc[1, "official_base"]) == (5.4473, 6.3896)
    assert (day.loc[0, "premium_with_tax_pct"], day.loc[1, "premium_with_tax_pct"]) == (41.27, 23.43)
    assert day.loc[1, "official_with_tax"] == 7.348                        # 6.3896 x 1.15


def test_the_devaluation_in_percent_of_the_dollar():
    # 14.7% off the dinar is 17.3% on the dollar (findings.md, section 6), with the archive's rates.
    old, new = 5.4473, 6.3896
    assert round((old / new - 1) * 100, 1) == -14.7
    assert round((new / old - 1) * 100, 1) == 17.3
    assert round(0.147 / (1 - 0.147) * 100, 1) == 17.2


# --------------------------------------------------------------------------- 07: when did the tax end?


def run_07() -> pd.DataFrame:
    return run("07_event_tax_sensitivity.sql")


def test_the_index_side_of_07_is_query_06():
    got, base = run_07(), run("06_event_jan2026.sql")
    pairs = {"first_day": "first_day", "last_day": "last_day", "days_with_premium": "days_with_premium",
             "parallel_avg": "parallel_avg", "parallel_change_pct": "parallel_change_pct",
             "official_index_avg": "official_with_tax_avg", "official_change_pct_index": "official_change_pct",
             "premium_index_avg": "premium_with_tax_avg", "premium_change_pts_index": "premium_change_pts"}
    for mine, theirs in pairs.items():
        pd.testing.assert_series_equal(got[mine], base[theirs], check_names=False)


def test_the_index_keeps_the_15_until_2026_02_26():
    df = pd.read_csv(DAILY, parse_dates=["date"]).set_index("date")
    tax = (df["official_with_tax"] / df["official_base"] - 1) * 100
    assert (tax["2026-01-01":"2026-02-26"].dropna().round(1) == 15.0).all()
    assert (tax["2026-02-27":"2026-11-30"].dropna() == 0).all()
    sql = (ROOT / "sql" / "07_event_tax_sensitivity.sql").read_text(encoding="utf-8")
    assert "DATE '2026-01-18' AS event_day" in sql and "DATE '2026-01-19' AS alt_from" in sql


def test_tax_sensitivity_matches_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[df["date"] < pd.Timestamp(TODAY)].copy()
    untaxed = df["date"] >= "2026-01-19"
    df["official_alt"] = df["official_with_tax"].where(~untaxed, df["official_base"])
    df["premium_alt"] = df["premium_with_tax_pct"].where(~untaxed, df["premium_pct"])
    rel = (df["date"] - pd.Timestamp("2026-01-18")).dt.days
    got = run_07()
    for n in (14, 30):
        before, after = df[rel.between(-n, -1)], df[rel.between(1, n)]
        b = got[(got["window_days"] == n) & (got["period"] == "before")].iloc[0]
        a = got[(got["window_days"] == n) & (got["period"] == "after")].iloc[0]
        # every "after" day is taxed in the index (the 30-day window ends on 02-17, before 02-26),
        # so any end of the 15% from 2026-02-17 on gives these numbers
        assert (b["alt_changed_days"], a["alt_changed_days"]) == (0, n) and after["date"].max() <= pd.Timestamp("2026-02-17")
        for row, g in ((b, before), (a, after)):
            assert row["official_alt_avg"] == rounded(g["official_alt"].mean(), 4)
            assert row["premium_alt_avg"] == rounded(g["premium_alt"].mean(), 2)
        assert a["official_change_pct_alt"] == rounded(
            (after["official_alt"].mean() / before["official_alt"].mean() - 1) * 100, 2)
        assert a["premium_change_pts_alt"] == rounded(after["premium_alt"].mean() - before["premium_alt"].mean(), 2)


def test_tax_sensitivity_numbers_are_the_ones_reported():
    # analysis/findings.md, section 6: the sign of the premium change depends on the tax rule.
    got = run_07().set_index(["window_days", "period"])
    cols = ["premium_index_avg", "premium_alt_avg", "premium_change_pts_index", "premium_change_pts_alt"]
    assert tuple(got.loc[(14, "after"), cols]) == (23.49, 42.02, -17.11, 1.41)
    assert tuple(got.loc[(30, "after"), cols]) == (26.41, 45.38, -12.94, 6.02)
    assert tuple(got.loc[(14, "after"), ["official_change_pct_index", "official_change_pct_alt"]]) == (16.6, 1.39)


def test_the_bank_price_of_2026_02_11_is_the_official_rate_with_the_15():
    # findings.md, section 6: 7.415 (lydollar:17381) = official x 1.1748 = 15% and about 2% more.
    official = pd.read_csv(DAILY, parse_dates=["date"]).set_index("date").loc["2026-02-11", "official_base"]
    assert official == 6.3115
    assert round(7.415 / official, 4) == 1.1748 and round(7.415 / official / 1.15 - 1, 4) == 0.0216
    assert round(2000 * 6.3334 * 1.15 * 1.025 + 100) == 15031          # lydollar:17622, 2026-02-26


# --------------------------------------------------------------------------- 08: the injection of 2026


SQL_08 = [f for f in SQL_FILES if f.name.startswith("08")]


def test_08_leaves_out_today(tmp_path):
    # The real days up to 2026-04-04, then "today" (04-05, inside every 08 window) with an absurdly
    # low rate: it would be the April trough, the weekly low and part of the "after" average.
    with DAILY.open(encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["date"] < "2026-04-05"]
    today = {c: "" for c in bd.DAILY_COLUMNS}
    today.update(date="2026-04-05", rate="0.5000", status="ok", quotes_count="50", sources_independent="1")
    path = tmp_path / "daily.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=bd.DAILY_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows + [today])
    assert len(SQL_08) == 4
    for sql_file in SQL_08:
        columns, got = rs.run(sql_file, path, date(2026, 4, 5))
        cells = [v for row in got for v in row]
        assert got and date(2026, 4, 5) not in cells and 0.5 not in cells, sql_file.name
        assert all(v > 7 for c, v in zip(columns * len(got), cells, strict=True)
                   if c in ("from_rate", "to_rate", "trough", "min_rate", "trend_to", "rate_on") and v is not None), sql_file.name
        assert rs.run(sql_file, path, date(2026, 4, 6))[1] != got, sql_file.name    # a day later it counts


def test_the_injection_dates_are_in_regime_events():
    with (ROOT / "data" / "ref" / "regime_events.csv").open(encoding="utf-8") as fh:
        events = {r["date"]: r for r in csv.DictReader(fh)}
    assert "18013" in events["2026-03-25"]["source"] and "18115" in events["2026-04-01"]["source"]
    assert "2026-04" not in events                                       # the month-only row is gone
    sql = (ROOT / "sql" / "08_injection_peak_trough.sql").read_text(encoding="utf-8")
    assert "('announced', DATE '2026-03-25')" in sql and "('started', DATE '2026-04-01')" in sql
    assert "DATE '2026-03-25' AS event_day" in (ROOT / "sql" / "08_injection_event.sql").read_text(encoding="utf-8")


def _with_rate() -> pd.DataFrame:
    df = real_days()
    return df.set_index("date")["rate"]


def test_peak_trough_matches_pandas():
    rate = _with_rate()
    march, april = rate["2026-03-01":"2026-03-31"], rate["2026-04-01":"2026-04-30"]
    peak_day, trough_day = march.idxmax(), april.idxmin()
    peak, trough = march.max(), april.min()
    got = run("08_injection_peak_trough.sql")
    for split, split_day in (("announced", "2026-03-25"), ("started", "2026-04-01")):
        before = rate[:pd.Timestamp(split_day) - pd.Timedelta(days=1)]
        mid_day, mid = before.index[-1], before.iloc[-1]
        legs = got[got["split"] == split].set_index("part")
        assert (legs.loc["before", "from_date"], legs.loc["before", "to_date"]) == (peak_day.date(), mid_day.date())
        assert (legs.loc["after", "from_date"], legs.loc["after", "to_date"]) == (mid_day.date(), trough_day.date())
        assert legs.loc["before", "change_lyd"] == rounded(mid - peak, 4)
        assert legs.loc["after", "change_pct"] == rounded((trough / mid - 1) * 100, 2)
        assert legs["share_of_fall_pct"].sum() == pytest.approx(100, abs=0.1)
    total = got[got["part"] == "peak to trough"].iloc[0]
    assert total["change_pct"] == rounded((trough / peak - 1) * 100, 2)


def test_injection_numbers_are_the_ones_reported():
    # analysis/findings.md, section 7
    got = run("08_injection_peak_trough.sql").set_index(["split", "part"])
    assert tuple(got.loc[("none", "peak to trough"), ["from_date", "from_rate", "to_date", "to_rate", "change_pct"]]) == (
        date(2026, 3, 14), 10.7925, date(2026, 4, 30), 7.725, -28.42)
    assert got.loc[("announced", "before"), "share_of_fall_pct"] == 19.0
    # with lydollar's price after the news (10.07, lydollar:17995) as the rate of 2026-03-24
    assert round((10.7925 - 10.07) / (10.7925 - 7.725) * 100, 1) == 23.6
    assert got.loc[("started", "before"), "share_of_fall_pct"] == 52.6
    event = run("08_injection_event.sql").set_index("period")
    assert tuple(event.loc["before", ["parallel_avg", "trend_pct"]]) == (10.4644, -5.29)
    assert tuple(event.loc["after", ["parallel_change_pct", "premium_change_pts"]]) == (-13.84, -22.53)
    rebound = run("08_injection_rebound.sql").set_index("days_after")
    assert tuple(rebound["change_pct"]) == (8.09, 10.16)


def test_injection_event_matches_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[df["date"] < pd.Timestamp(TODAY)]
    rel = (df["date"] - pd.Timestamp("2026-03-25")).dt.days
    got = run("08_injection_event.sql").set_index("period")
    for period, g in (("before", df[rel.between(-14, -1)]), ("after", df[rel.between(1, 14)])):
        row = got.loc[period]
        priced = g.dropna(subset=["rate"])
        assert row["days_with_price"] == len(priced)
        assert row["parallel_avg"] == rounded(priced["rate"].mean(), 4)
        assert row["premium_with_tax_avg"] == rounded(g["premium_with_tax_pct"].mean(), 2)
        assert (row["trend_from"], row["trend_to"]) == (priced["rate"].iloc[0], priced["rate"].iloc[-1])
        assert row["trend_pct"] == rounded((priced["rate"].iloc[-1] / priced["rate"].iloc[0] - 1) * 100, 2)


def test_rebound_matches_pandas():
    rate = _with_rate()
    april = rate["2026-04-01":"2026-04-30"]
    trough_day, trough = april.idxmin(), april.min()
    got = run("08_injection_rebound.sql").set_index("days_after")
    for n in (30, 60):
        day_n = trough_day + pd.Timedelta(days=n)
        upto = rate[:day_n]
        after = rate[trough_day + pd.Timedelta(days=1):day_n]
        row = got.loc[n]
        assert (row["trough_date"], row["day_n"]) == (trough_day.date(), day_n.date())
        assert (row["rate_on_date"], row["rate_on"]) == (upto.index[-1].date(), upto.iloc[-1])
        assert row["change_pct"] == rounded((upto.iloc[-1] / trough - 1) * 100, 2)
        assert (row["max_rate"], row["min_rate"]) == (after.max(), after.min())
        assert row["min_date"] == after.idxmin().date()


def test_weekly_matches_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[df["date"].between("2026-03-01", "2026-05-15")]
    week = df["date"] - pd.to_timedelta(df["date"].dt.day_of_week, unit="D")      # the Monday
    expected = df.groupby(week)["rate"].agg(["mean", "min", "max", "count"])
    got = run("08_injection_weekly.sql")
    assert [pd.Timestamp(w) for w in got["week"]] == list(expected.index)
    for (_, row), (_, e) in zip(got.iterrows(), expected.iterrows(), strict=True):
        assert row["avg_rate"] == rounded(e["mean"], 4)
        assert (row["min_rate"], row["max_rate"], row["days_with_price"]) == (e["min"], e["max"], e["count"])

def test_points_and_percent_of_the_premium():
    # findings.md, section 7: 68.66% (2026-03-14) to 21.18% (2026-04-30) is -47.48 points, -69%.
    prem = pd.read_csv(DAILY, parse_dates=["date"]).set_index("date")["premium_with_tax_pct"]
    peak, trough = prem["2026-03-14"], prem["2026-04-30"]
    assert (peak, trough) == (68.66, 21.18)
    assert round(trough - peak, 2) == -47.48 and round((trough / peak - 1) * 100) == -69


# --------------------------------------------------------------------------- 09: cheque and weekdays
# findings.md section 8 is run with --today 2026-12-09: these numbers grow with every day, so the
# tests use the same day.

TODAY_09 = date(2026, 12, 9)


def run_09(name: str) -> pd.DataFrame:
    return run(name, DAILY, TODAY_09)


def days_09() -> pd.DataFrame:
    df = pd.read_csv(DAILY, parse_dates=["date"])
    return df[df["date"] < pd.Timestamp(TODAY_09)]


def _both() -> pd.DataFrame:
    return days_09().dropna(subset=["rate", "cheque_rate"])


def test_cheque_monthly_matches_pandas():
    df = _both()
    g = df.groupby(df["date"].dt.to_period("M"))
    got = run_09("09_cheque_monthly.sql")
    assert [pd.Timestamp(m).to_period("M") for m in got["month"]] == list(g.size().index)
    for (_, row), (_, e) in zip(got.iterrows(), g, strict=True):
        cash, cheque = e["rate"].mean(), e["cheque_rate"].mean()
        assert row["days"] == len(e)
        assert (row["cash_avg"], row["cheque_avg"]) == (rounded(cash, 4), rounded(cheque, 4))
        assert row["gap_pct"] == rounded((cheque - cash) / cash * 100, 2)


def test_cheque_periods_match_pandas():
    df = _both()
    got = run_09("09_cheque_periods.sql").set_index(["split", "period"])
    for split, day in (("announced", "2026-04-13"), ("delivered", "2026-05-03")):
        for period, e in (("before", df[df["date"] < day]), ("after", df[df["date"] >= day])):
            row = got.loc[(split, period)]
            cash, cheque = e["rate"].mean(), e["cheque_rate"].mean()
            span = (e["date"].max() - e["date"].min()).days + 1
            gaps = (e["cheque_rate"] - e["rate"]) / e["rate"] * 100
            assert (row["days"], row["first_day"], row["last_day"]) == (
                len(e), e["date"].min().date(), e["date"].max().date())
            assert row["months_with_days"] == e["date"].dt.to_period("M").nunique()
            assert row["gap_pct"] == rounded((cheque - cash) / cash * 100, 2)
            assert (row["gap_min_pct"], row["gap_max_pct"]) == (rounded(gaps.min(), 2), rounded(gaps.max(), 2))
            assert row["coverage_pct"] == rounded(100 * len(e) / span, 1)
            assert pd.notna(row["warning"]) == (2 * len(e) < span)


def test_cheque_numbers_are_the_ones_reported():
    # analysis/findings.md, section 8
    monthly = run_09("09_cheque_monthly.sql")
    gap = {pd.Timestamp(m).strftime("%Y-%m"): (d, g) for m, d, g in zip(monthly["month"], monthly["days"], monthly["gap_pct"], strict=True)}
    assert gap["2025-10"] == (6, 18.01) and gap["2026-01"] == (6, 15.79) and gap["2026-03"] == (5, 7.84)
    assert gap["2026-04"] == (22, 3.99) and gap["2026-06"] == (27, 2.03)
    assert "2025-11" not in gap and "2025-12" not in gap and min(gap) == "2025-10"
    periods = run_09("09_cheque_periods.sql").set_index(["split", "period"])
    assert tuple(periods.loc[("announced", "before"), ["days", "gap_pct", "coverage_pct"]]) == (32, 10.38, 17.1)
    assert tuple(periods.loc[("announced", "after"), ["days", "gap_pct"]]) == (210, 2.09)
    assert tuple(periods.loc[("delivered", "before"), ["days", "gap_pct"]]) == (45, 8.8)
    assert tuple(periods.loc[("delivered", "after"), ["days", "gap_pct"]]) == (197, 1.96)
    assert periods.loc[("announced", "before"), "warning"].startswith("few days")
    assert pd.isna(periods.loc[("announced", "after"), "warning"])


def _day_changes() -> pd.DataFrame:
    df = days_09().dropna(subset=["rate"]).sort_values("date")
    df["change"] = (df["rate"] / df["rate"].shift() - 1) * 100
    df = df[(df["date"] - df["date"].shift()).dt.days == 1]
    return df.assign(weekday=df["date"].dt.day_name())


def test_weekday_moves_match_pandas():
    df = _day_changes()
    got = run_09("09_weekday_moves.sql").set_index("weekday")
    assert list(got.index) == ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "all days"]
    for name, e in list(df.groupby("weekday")) + [("all days", df)]:
        row, c = got.loc[name], e["change"]
        se = c.std() / len(c) ** 0.5
        assert row["changes"] == len(c)
        assert (row["avg_change_pct"], row["median_change_pct"]) == (rounded(c.mean(), 3), rounded(c.median(), 3))
        assert (row["up_days"], row["down_days"], row["flat_days"]) == ((c > 0).sum(), (c < 0).sum(), (c == 0).sum())
        assert row["ci_low"] == pytest.approx(c.mean() - 1.96 * se, abs=0.0006)
        assert row["ci_high"] == pytest.approx(c.mean() + 1.96 * se, abs=0.0006)


def test_weekday_numbers_are_the_ones_reported():
    # analysis/findings.md, section 8
    got = run_09("09_weekday_moves.sql").set_index("weekday")
    assert tuple(got.loc["Sunday", ["avg_change_pct", "up_days", "down_days", "up_share_pct"]]) == (0.262, 123, 62, 66.5)
    assert tuple(got.loc["all days", ["changes", "avg_change_pct", "up_share_pct"]]) == (1346, 0.063, 55.5)
    assert got.loc["Thursday", "avg_change_pct"] < 0 and got.loc["Friday", "flat_days"] == 29


def test_the_sunday_pattern_is_more_than_chance():
    # findings.md: shuffling the weekdays, the highest up share of the seven reaches Sunday's
    # 66.5% in under 1% of the shuffles; the gap between the highest and lowest average
    # change reaches the real one in about 2%.
    import numpy as np
    df = _day_changes()
    moved = df[df["change"] != 0]
    up = (moved["change"] > 0).to_numpy()
    codes = moved["weekday"].astype("category").cat.codes.to_numpy()
    real = max(up[codes == k].mean() for k in range(7))
    assert real == pytest.approx(123 / 185)
    rng = np.random.default_rng(1)
    count = np.bincount(codes, minlength=7)
    hits = sum((np.bincount(codes, weights=rng.permutation(up), minlength=7) / count).max() >= real
               for _ in range(4000))
    assert hits / 4000 < 0.01
    change = df["change"].to_numpy()
    wcodes = df["weekday"].astype("category").cat.codes.to_numpy()
    wcount = np.bincount(wcodes, minlength=7)
    means = np.bincount(wcodes, weights=change, minlength=7) / wcount
    spread = means.max() - means.min()
    shuffled = [np.ptp(np.bincount(wcodes, weights=rng.permutation(change), minlength=7) / wcount) for _ in range(4000)]
    assert 0.005 < np.mean(np.array(shuffled) >= spread) < 0.05


# --------------------------------------------------------------------------- 10: the Power BI report
# progress.md (session 10) matches the numbers on the Power BI pages with --today 2026-12-11.

TODAY_10 = date(2026, 12, 11)


def test_latest_day_matches_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    for today in (TODAY, TODAY_10):
        e = df[(df["date"] < pd.Timestamp(today)) & df["rate"].notna()].sort_values("date").iloc[-1]
        got = run("10_latest_day.sql", DAILY, today)
        assert len(got) == 1
        row = got.iloc[0]
        assert (pd.Timestamp(row["date"]), row["rate"], row["status"]) == (e["date"], e["rate"], e["status"])
        for col in ("premium_pct", "premium_with_tax_pct"):
            assert (pd.isna(row[col]) and pd.isna(e[col])) or row[col] == pytest.approx(e[col])


def test_cheque_all_days_matches_pandas_and_the_months():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    for today in (TODAY, TODAY_10):
        e = df[(df["date"] < pd.Timestamp(today))].dropna(subset=["rate", "cheque_rate"])
        row = run("10_cheque_all_days.sql", DAILY, today).iloc[0]
        cash, cheque = e["rate"].mean(), e["cheque_rate"].mean()
        assert (row["days"], pd.Timestamp(row["first_day"]), pd.Timestamp(row["last_day"])) == (
            len(e), e["date"].min(), e["date"].max())
        assert (row["cash_avg"], row["cheque_avg"]) == (rounded(cash, 4), rounded(cheque, 4))
        assert row["gap_pct"] == rounded((cheque - cash) / cash * 100, 2)
        assert row["days"] == run("09_cheque_monthly.sql", DAILY, today)["days"].sum()


def test_the_power_bi_numbers_are_the_ones_reported():
    # progress.md, "Power BI Match": the column run_sql.py. The pages were exported before 2026-12-16 (the 45 minutes, then
    # dollar_ly), so most of these are not what the pages show until the next export.
    latest = run("10_latest_day.sql", DAILY, TODAY_10).iloc[0]
    assert (str(latest["date"]), latest["rate"], latest["premium_with_tax_pct"]) == ("2026-12-10", 11.565, 77.58)
    premium = run("03_premium.sql", DAILY, TODAY_10).set_index("year")
    assert tuple(premium.loc["2024", ["premium_avg", "premium_with_tax_avg"]]) == (40.32, 19.6)
    assert tuple(premium.loc["2025", ["premium_avg", "premium_with_tax_avg"]]) == (39.06, 20.92)
    assert tuple(premium.loc["2026", ["premium_avg", "premium_with_tax_avg"]]) == (45.88, 42.51)
    assert tuple(premium.loc["all", ["premium_avg", "premium_with_tax_avg"]]) == (34.62, 23.66)
    monthly = run("09_cheque_monthly.sql", DAILY, TODAY_10)
    gap = {pd.Timestamp(m).strftime("%Y-%m"): g for m, g in zip(monthly["month"], monthly["gap_pct"], strict=True)}
    assert (gap["2025-10"], gap["2026-04"]) == (18.01, 3.99)
    total = run("10_cheque_all_days.sql", DAILY, TODAY_10).iloc[0]
    assert (total["days"], total["gap_pct"]) == (244, 3.14)
    sunday = run("09_weekday_moves.sql", DAILY, TODAY_10).set_index("weekday").loc["Sunday"]
    assert tuple(sunday[["changes", "up_days", "down_days", "avg_change_pct"]]) == (195, 123, 62, 0.262)


# --------------------------------------------------------------------------- 11: the weekly report


def facts_11(today: date, daily: Path = DAILY, events: Path = rs.DEFAULT_EVENTS) -> dict:
    columns, rows = rs.run(ROOT / "sql" / "11_weekly_facts.sql", daily, today, events)
    assert len(rows) == 1
    return dict(zip(columns, rows[0], strict=True))


def test_weekly_facts_match_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"]).set_index("date")
    events = pd.read_csv(rs.DEFAULT_EVENTS, dtype=str)
    mondays = pd.date_range("2022-12-26", "2026-11-30", freq="7D")            # every week, the partial first one too
    assert len(mondays) == 206
    sql = (ROOT / "sql" / "11_weekly_facts.sql").read_text(encoding="utf-8")
    con = rs.connect(DAILY, TODAY)                                              # loaded once for all the weeks
    with_events = flagged = 0
    directions = set()
    for monday in mondays:
        days = pd.date_range(monday, periods=7)
        week, before = df.reindex(days), df.reindex(days - pd.Timedelta(days=7))["rate"].dropna()
        rate, premium, both = week["rate"].dropna(), week["premium_with_tax_pct"].dropna(), week.dropna(subset=["rate", "cheque_rate"])
        con.execute(f"SET VARIABLE today = DATE '{(monday + pd.Timedelta(days=7)).date()}'")
        cur = con.execute(sql)
        got = dict(zip([d[0] for d in cur.description], cur.fetchone(), strict=True))
        iso = monday.isocalendar()
        assert got["week"] == f"{iso.year}-W{iso.week:02d}"
        assert (got["week_start"], got["week_end"]) == (days[0].date(), days[-1].date())
        assert (got["close"], got["close_day"]) == (rate.iloc[-1], rate.index[-1].date())
        assert (got["high"], got["high_day"]) == (rate.max(), rate.idxmax().date())
        assert (got["low"], got["low_day"]) == (rate.min(), rate.idxmin().date())
        if len(before):
            assert (got["prev_close"], got["prev_close_day"]) == (before.iloc[-1], before.index[-1].date())
            raw = (rate.iloc[-1] / before.iloc[-1] - 1) * 100
            change = rounded(raw, 2)
            assert (got["change_pct"], got["direction"]) == (change, "flat" if abs(raw) < 0.005 else "up" if raw > 0 else "down")
        else:
            assert got["prev_close"] is got["prev_close_day"] is got["change_pct"] is got["direction"] is None
        directions.add(got["direction"])
        assert got["premium_days"] == len(premium)
        if len(premium):
            assert got["premium_avg"] == rounded(premium.mean(), 2)
            assert (got["premium_last"], got["premium_last_day"]) == (premium.iloc[-1], premium.index[-1].date())
        else:
            assert got["premium_avg"] is got["premium_last"] is got["premium_last_day"] is None
        assert got["cheque_days"] == len(both)
        assert (got["cheque_gap_pct"] is None) if both.empty else (
            got["cheque_gap_pct"] == rounded((both["cheque_rate"].mean() / both["rate"].mean() - 1) * 100, 2))
        assert (got["no_data_days"], got["flagged_days"]) == (7 - len(rate), (week["status"] == "flagged").sum())
        inside = events[events["date"].isin(days.strftime("%Y-%m-%d"))].sort_values("date")
        assert (got["event_days"], got["events"]) == (inside["date"].tolist(), inside["event"].tolist())
        with_events += len(inside)
        flagged += got["flagged_days"]
    con.close()
    assert {"up", "down"} <= directions
    # every dated event and every flagged day of those weeks was in exactly one of them
    assert with_events == len(events[events["date"] < "2026-12-07"])
    assert flagged == (df[:"2026-12-06"]["status"] == "flagged").sum() > 0


def test_weekly_facts_of_2026_w49():
    got = facts_11(date(2026, 12, 7))
    assert {k: got[k] for k in ("week", "close", "prev_close", "change_pct", "direction", "high", "low", "premium_avg", "premium_last",
                                "cheque_gap_pct", "no_data_days", "flagged_days", "events")} == {
        "week": "2026-W49", "close": 11.53, "prev_close": 11.285, "change_pct": 2.17, "direction": "up", "high": 11.555, "low": 11.29,
        "premium_avg": 74.63, "premium_last": 76.98, "cheque_gap_pct": 2.61, "no_data_days": 0, "flagged_days": 0, "events": []}
    assert all(facts_11(date(2026, 12, d)) == got for d in range(8, 14))       # the same until the next Monday


def test_weekly_facts_leave_out_this_week(small_daily):
    # small_daily's "today", Friday 2026-01-16 (rate 99), is in the week of 2026-01-12.
    for today in (date(2026, 1, 16), date(2026, 1, 18)):
        got = facts_11(today, small_daily)
        assert (got["week"], got["close"], got["high"], got["no_data_days"]) == ("2026-W02", 9.1, 9.1, 0)
    got = facts_11(date(2026, 1, 19), small_daily)                              # now that week is over
    assert (got["week"], got["close"], got["no_data_days"]) == ("2026-W03", 99.0, 2)


@pytest.mark.parametrize("close, change, direction", [
    ("10.2", 2.0, "up"), ("9.8", -2.0, "down"), ("10.0", 0.0, "flat"),
    ("10.0004", 0.0, "flat"), ("9.9996", 0.0, "flat"),   # the word follows the change as the report shows it
    ("10.001", 0.01, "up"),
])
def test_the_direction_is_the_sign_of_the_change_shown(tmp_path, close, change, direction):
    path = tmp_path / "daily.csv"
    with DAILY.open(encoding="utf-8") as fh:
        columns = fh.readline().strip().split(",")
    rows = [{"date": "2026-01-04", "rate": "10.0", "status": "ok"}, {"date": "2026-01-11", "rate": close, "status": "ok"}]
    path.write_text("\n".join([",".join(columns)] + [",".join(r.get(c, "") for c in columns) for r in rows]) + "\n", encoding="utf-8")
    got = facts_11(date(2026, 1, 12), path)
    assert (got["change_pct"], got["direction"]) == (change, direction)


def test_weekly_facts_by_hand(small_daily, tmp_path):
    # 2025-12-29 to 2026-01-04: rates 8.0, 8.2 (flagged), none, 8.2, 8.3, 8.4; the 29th is not in the file.
    events = tmp_path / "events.csv"
    events.write_text("date,event,tax_pct,devaluation_pct,keyword,source\n2026-01-04,second,,,x,y\n2025-12-29,first,,,x,y\n"
                      "2026-01-05,next week,,,x,y\n2026-01,only a month,,,x,y\n", encoding="utf-8")
    got = facts_11(date(2026, 1, 5), small_daily, events)
    assert (got["close"], got["prev_close"], got["change_pct"]) == (8.4, None, None)
    assert (got["high"], got["low"], got["no_data_days"], got["flagged_days"]) == (8.4, 8.0, 2, 1)
    assert (got["cheque_days"], got["cheque_gap_pct"]) == (5, 6.08)             # 0.5 above an average of 8.22
    assert (got["event_days"], got["events"]) == (["2025-12-29", "2026-01-04"], ["first", "second"])


# --------------------------------------------------------------------------- 12: big moves


def big_moves(today: date, daily: Path = DAILY) -> pd.DataFrame:
    return run("12_big_moves.sql", daily, today)


@pytest.mark.parametrize("today", [date(2024, 6, 1), TODAY, date(2026, 12, 22)])
def test_big_moves_match_pandas(today):
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[(df["date"] < pd.Timestamp(today)) & df["rate"].notna()].sort_values("date")
    df["prev_date"], df["prev_rate"], df["prev_status"] = df["date"].shift(), df["rate"].shift(), df["status"].shift()
    df["change"] = (df["rate"] / df["prev_rate"] - 1) * 100
    want = df[df["change"].abs() >= 2 - 1e-9]    # 1e-9: exactly 2% counts, whatever the last bit of the division says
    got = big_moves(today)
    assert len(got) == len(want) > 0
    for column in ("date", "prev_date"):
        assert list(pd.to_datetime(got[column])) == list(want[column]), column
    for column in ("rate", "prev_rate", "status", "prev_status", "sources_independent"):
        assert list(got[column]) == list(want[column]), column
    assert list(got["days_without_price"]) == list((want["date"] - want["prev_date"]).dt.days - 1)
    assert list(got["direction"]) == ["up" if c > 0 else "down" for c in want["change"]]
    for mine, theirs in zip(got["change_pct"], want["change"], strict=True):
        assert mine == rounded(theirs, 2)


def test_big_moves_of_2026_are_the_30_the_user_counted():
    got = big_moves(date(2026, 12, 22))
    days = got[pd.to_datetime(got["date"]).dt.year == 2026]
    assert len(days) == 30 and (days["status"] == "flagged").sum() == 5
    # Not rounded before the comparison: 2026-03-29 fell by 1.996%, which is written 2.00% and is not 2%.
    assert "2026-03-29" not in {str(d)[:10] for d in days["date"]}


def made_up_daily(tmp_path, days: list[tuple]) -> Path:
    path = tmp_path / "daily.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, bd.DAILY_COLUMNS, restval="")
        writer.writeheader()
        for day, rate, status in days:
            writer.writerow({"date": day, "rate": rate, "status": status, "sources_independent": "1" if rate else "0"})
    return path


def test_exactly_the_limit_is_a_big_move_both_ways(tmp_path):
    daily = made_up_daily(tmp_path, [("2026-01-01", "10.0000", "ok"), ("2026-01-02", "9.8000", "ok"),
                                     ("2026-01-03", "10.0000", "ok"), ("2026-01-04", "10.2000", "ok"),
                                     ("2026-01-05", "10.0000", "ok"), ("2026-01-06", "10.1999", "ok")])
    got = big_moves(date(2026, 1, 7), daily)
    assert [str(d)[:10] for d in got["date"]] == ["2026-01-02", "2026-01-03", "2026-01-04"]


def test_big_moves_skip_days_with_no_price_and_leave_out_today(tmp_path):
    daily = made_up_daily(tmp_path, [("2026-01-01", "10.0000", "ok"), ("2026-01-02", "", "no_data"), ("2026-01-03", "", "no_data"),
                                     ("2026-01-04", "11.0000", "flagged"), ("2026-01-05", "20.0000", "ok")])
    got, = big_moves(date(2026, 1, 5), daily).to_dict("records")
    assert (str(got["prev_date"])[:10], got["days_without_price"], got["status"]) == ("2026-01-01", 2, "flagged")


def test_the_limit_of_12_comes_from_the_config(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("big_move_alert_pct: 6.5\n", encoding="utf-8")
    _, rows = rs.run(ROOT / "sql" / "12_big_moves.sql", DAILY, date(2026, 12, 22), config=config)
    assert [str(r[0])[:10] for r in rows if r[0].year == 2026] == ["2026-04-06"]


@pytest.mark.parametrize("line", ["", "big_move_alert_pct: 0", "big_move_alert_pct: -2", "big_move_alert_pct: two",
                                  "big_move_alert_pct: true", "big_move_alert_pct: .nan"])
def test_a_limit_that_is_not_a_number_above_zero_is_refused(tmp_path, line):
    config = tmp_path / "config.yaml"
    config.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="big_move_alert_pct"):
        rs.run(ROOT / "sql" / "12_big_moves.sql", DAILY, TODAY, config=config)


# --------------------------------------------------------------------------- 13: is the move around an event unusual?


def event_moves(today: date, daily: Path = DAILY, events: Path = rs.DEFAULT_EVENTS) -> pd.DataFrame:
    columns, rows = rs.run(ROOT / "sql" / "13_event_moves.sql", daily, today, events)
    return pd.DataFrame(rows, columns=columns)


def moves_with_pandas(today: date, window: int, least: int) -> pd.Series:
    """Every day whose two windows lie inside the data and hold enough prices: the exact change in percent."""
    df = pd.read_csv(DAILY, parse_dates=["date"], dtype={"rate": str})
    df = df[df["date"] < pd.Timestamp(today)].set_index("date")
    rates, one, out = df["rate"].dropna().map(Fraction), pd.Timedelta(days=1), {}
    for day in pd.date_range(df.index.min() + window * one, df.index.max() - window * one):
        before, after = rates[day - window * one:day - one], rates[day + one:day + window * one]
        if min(len(before), len(after)) >= least:
            out[day] = (sum(after) / len(after) / (sum(before) / len(before)) - 1) * 100
    return pd.Series(out)


@pytest.mark.parametrize("today", [date(2025, 6, 1), date(2026, 12, 22)])
@pytest.mark.parametrize(("window", "least"), [(14, 10), (30, 22)])
def test_event_moves_match_pandas(today, window, least):
    moves = moves_with_pandas(today, window, least)
    events = pd.to_datetime(pd.read_csv(rs.DEFAULT_EVENTS)["date"])
    away = moves[[min(abs((day - e).days) for e in events) > window for day in moves.index]]
    got = event_moves(today)
    got = got[got["window_days"] == window]
    assert [str(d) for d in got["event_date"]] == [str(e.date()) for e in events]           # none is dropped
    assert set(got["compared_days"]) == {len(moves)} and set(got["away_days"]) == {len(away)}
    for event, row in zip(events, got.to_dict("records"), strict=True):
        if event not in moves.index:
            assert row["result"] == "not enough days"
            assert all(pd.isna(row[c]) for c in ("change_pct", "as_big_days", "as_big_pct", "as_big_mar_apr_2026",
                                                 "away_as_big_days", "away_as_big_pct"))
            continue
        as_big = moves[moves.abs() >= abs(moves[event])]
        away_as_big = away[away.abs() >= abs(moves[event])]
        assert row["result"] == "ok" and row["change_pct"] == rounded(float(moves[event]), 2)
        assert (row["as_big_days"], row["away_as_big_days"]) == (len(as_big), len(away_as_big))
        assert row["as_big_mar_apr_2026"] == sum(d.strftime("%Y-%m") in ("2026-03", "2026-04") for d in as_big.index)
        assert row["as_big_pct"] == rounded(len(as_big) / len(moves) * 100, 1)
        assert row["away_as_big_pct"] == rounded(len(away_as_big) / len(away) * 100, 1)


def test_the_two_events_the_user_counted():
    got = event_moves(date(2026, 12, 22)).set_index(["window_days", "event_date"])
    columns = ["change_pct", "as_big_pct", "compared_days"]
    assert got.loc[(14, "2026-03-25"), columns].tolist() == [-13.84, 1.3, 1373]
    assert got.loc[(14, "2026-01-18"), columns].tolist() == [2.41, 43.5, 1373]
    assert got.loc[(30, "2026-11-29"), "result"] == "not enough days"


def made_up_events(tmp_path, *days: str) -> Path:
    path = tmp_path / "events.csv"
    path.write_text("date,event,tax_pct,devaluation_pct,keyword,source\n" + "".join(f"{d},x,,,,\n" for d in days), encoding="utf-8")
    return path


def days_from(start: str, rates: list) -> list[tuple]:
    """One row for each day from start; None is a day with no price."""
    return [(str(d.date()), "" if r is None else f"{r:.4f}", "no_data" if r is None else "ok")
            for d, r in zip(pd.date_range(start, periods=len(rates)), rates, strict=True)]


def test_an_event_by_hand_without_the_day_itself_and_without_today(tmp_path):
    # 14 days at 10, the event at 50, 14 days at 11, then today at 99.
    daily = made_up_daily(tmp_path, days_from("2026-01-01", [10] * 14 + [50] + [11] * 14 + [99]))
    short, long = event_moves(date(2026, 1, 30), daily, made_up_events(tmp_path, "2026-01-15")).to_dict("records")
    assert (short["change_pct"], short["compared_days"], short["as_big_days"], short["as_big_pct"]) == (10.0, 1, 1, 100.0)
    assert short["away_days"] == short["away_as_big_days"] == 0 and pd.isna(short["away_as_big_pct"])   # nothing left: no share
    assert (long["window_days"], long["result"], long["compared_days"]) == (30, "not enough days", 0)


@pytest.mark.parametrize(("missing", "result"), [(4, "ok"), (5, "not enough days")])
def test_ten_days_with_a_price_are_enough_and_nine_are_not(tmp_path, missing, result):
    daily = made_up_daily(tmp_path, days_from("2026-01-01", [10] * 15 + [None] * missing + [11] * (14 - missing)))
    row = event_moves(date(2026, 1, 30), daily, made_up_events(tmp_path, "2026-01-15")).iloc[0]
    assert (row["result"], row["days_before"], row["days_after"]) == (result, 14, 14 - missing)


def test_a_window_that_leaves_the_data_is_not_compared(tmp_path):
    # 13 prices before the first event and 14 after it, but its window starts a day before the data.
    daily = made_up_daily(tmp_path, days_from("2026-01-01", [10] * 30))
    got = event_moves(date(2026, 1, 31), daily, made_up_events(tmp_path, "2026-01-14", "2026-01-15"))
    assert got["result"].tolist()[:2] == ["not enough days", "ok"]


def test_a_rise_and_a_fall_of_the_same_size_count_for_each_other(tmp_path):
    # 5 to 6 is +20% and 10 to 8 is -20%. Five days have a move that big: the first event and the day after it,
    # and the second event with the day before it and the day after it.
    rates = [5] * 14 + [None] + [6] * 14 + [None] * 40 + [10] * 14 + [None] + [8] * 14
    daily = made_up_daily(tmp_path, days_from("2026-01-01", rates))
    second = str((pd.Timestamp("2026-01-01") + pd.Timedelta(days=83)).date())
    got = event_moves(date(2026, 6, 1), daily, made_up_events(tmp_path, "2026-01-15", second)).iloc[:2]
    assert got["change_pct"].tolist() == [20.0, -20.0]
    assert got["as_big_days"].nunique() == 1 and got["as_big_days"].iloc[0] > got["as_big_mar_apr_2026"].iloc[0] > 0


def test_an_event_with_only_a_month_is_still_listed(tmp_path):
    daily = made_up_daily(tmp_path, days_from("2026-01-01", [10] * 30))
    got = event_moves(date(2026, 1, 31), daily, made_up_events(tmp_path, "2026-01"))
    assert got["event_date"].tolist() == ["2026-01"] * 2 and got["result"].tolist() == ["no exact day"] * 2


def test_findings_section_10_holds_what_the_query_gives():
    text = (ROOT / "analysis" / "findings.md").read_text(encoding="utf-8")
    section = text.split("\n## 10. ")[1].split("\n## ")[0]
    table = [[c.strip() for c in line.strip("|").split("|")] for line in section.splitlines() if line.startswith("|")][2:]

    def share(part, whole, pct):
        return f"{part:,.0f} of {whole:,}" + (f" ({pct}%)" if part else "")     # none: "0 of N", with no percent

    want = []
    for r in event_moves(date(2026, 12, 22)).to_dict("records"):
        if r["result"] != "ok":
            want.append([str(r["window_days"]), r["event_date"], r["result"], "", "", ""])
            continue
        want.append([str(r["window_days"]), r["event_date"], f"{r['change_pct']:+.2f}%".replace("-", "−"),
                     share(r["as_big_days"], r["compared_days"], r["as_big_pct"]), f"{r['as_big_mar_apr_2026']:.0f}",
                     share(r["away_as_big_days"], r["away_days"], r["away_as_big_pct"])])
    assert [row[:2] + row[3:] for row in table] == want                          # row[2]: the event in English


def test_the_days_like_2026_03_25_outside_that_fall_are_in_february_2024():
    # findings.md, section 10
    moves = moves_with_pandas(date(2026, 12, 22), 14, 10)
    days = [str(d.date()) for d in moves[moves.abs() >= abs(moves[pd.Timestamp("2026-03-25")])].index]
    assert days[:4] == ["2024-02-11", "2024-02-12", "2024-02-13", "2024-02-14"]
    assert (len(days), days[4], days[-1]) == (18, "2026-03-25", "2026-04-07")
