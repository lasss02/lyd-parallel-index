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


def test_the_queries_are_these():
    assert [p.name for p in SQL_FILES] == ["01_yearly.sql", "02_volatility.sql", "03_premium.sql", "04_weekday.sql",
                                           "05_premium_by_tax_period.sql", "06_event_jan2026.sql",
                                           "06_event_jan2026_days.sql", "07_event_tax_sensitivity.sql"]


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
    for year, without, with_tax in [(2024, 40.32, 19.6), (2025, 39.08, 20.94), (2026, 45.75, 44.62)]:
        assert (got.loc[str(year), "premium_avg"], got.loc[str(year), "premium_with_tax_avg"]) == (without, with_tax)
        assert by_year.loc[year].tolist() == [rounded(without, 2), rounded(with_tax, 2)]


def test_premium_by_tax_period_matches_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[(df["date"] < pd.Timestamp(TODAY)) & df["rate"].notna() & df["premium_pct"].notna()].copy()
    df["tax"] = ((df["official_with_tax"] / df["official_base"] - 1) * 100).round(1)
    tax_end = pd.Timestamp("2026-01-18")             # the regime event with tax_pct 0
    df["period"] = [f"tax {t:g}%" if t > 0 else "before the tax" if d < tax_end else "after the tax ended"
                    for t, d in zip(df["tax"], df["date"])]
    got = run("05_premium_by_tax_period.sql").set_index("period")
    assert got.index.tolist() == ["before the tax", "tax 27%", "tax 20%", "tax 15%", "after the tax ended"]
    # (the DataFrame turns the SQL NULL of "before the tax" into NaN)
    assert [None if pd.isna(d) else d for d in got["event_date"]] == [
        None, "2024-03-24", "2024-10-07", "2024-11-21", "2026-01-18"]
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
    assert [dict(zip(columns, r))["period"] for r in rows] == ["tax 15%"]
    assert dict(zip(columns, rows[0]))["event_date"] is None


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
    assert list(zip(got["window_days"], got["period"])) == [(14, "before"), (14, "after"), (30, "before"), (30, "after")]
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
    assert tuple(got.loc[(14, "after"), ["parallel_change_pct", "premium_change_pts"]]) == (2.37, 1.36)
    assert tuple(got.loc[(30, "after"), ["parallel_change_pct", "premium_change_pts"]]) == (5.82, 6.07)
    assert tuple(got.loc[(14, "before"), ["parallel_avg", "premium_with_tax_avg"]]) == (8.7991, 40.64)


def test_event_day_by_day():
    got = run("06_event_jan2026_days.sql")
    assert got["rel_day"].tolist() == list(range(-14, 15))       # day 0 shown here
    day = got.set_index("rel_day")
    # The tax and the official rate change together, on day 1 (the first post of the new rate).
    assert (day.loc[-14:0, "tax_pct"] == 15.0).all() and (day.loc[1:, "tax_pct"] == 0.0).all()
    assert (day.loc[0, "official_base"], day.loc[1, "official_base"]) == (5.4473, 6.3896)
    assert day.loc[0, "premium_with_tax_pct"] == 41.27


def test_the_devaluation_in_percent_of_the_dollar():
    # 14.7% off the dinar is 17.3% on the dollar (findings.md, section 6), with the archive's rates.
    old, new = 5.4473, 6.3896
    assert round((old / new - 1) * 100, 1) == -14.7
    assert round((new / old - 1) * 100, 1) == 17.3
    assert round(0.147 / (1 - 0.147) * 100, 1) == 17.2


# --------------------------------------------------------------------------- 07: when did the tax end?


def run_07(alt_until: str | None = None, tmp_path: Path | None = None) -> pd.DataFrame:
    """07 as it is, or with another last day for the 15% (alt_until)."""
    if alt_until is None:
        return run("07_event_tax_sensitivity.sql")
    sql = (ROOT / "sql" / "07_event_tax_sensitivity.sql").read_text(encoding="utf-8")
    assert sql.count("DATE '2026-02-26' AS alt_until") == 1
    path = tmp_path / "07.sql"
    path.write_text(sql.replace("DATE '2026-02-26' AS alt_until", f"DATE '{alt_until}' AS alt_until"), encoding="utf-8")
    columns, rows = rs.run(path, DAILY, TODAY)
    return pd.DataFrame(rows, columns=columns)


def test_the_index_side_of_07_is_query_06():
    got, base = run_07(), run("06_event_jan2026.sql")
    pairs = {"first_day": "first_day", "last_day": "last_day", "days_with_premium": "days_with_premium",
             "parallel_avg": "parallel_avg", "parallel_change_pct": "parallel_change_pct",
             "official_index_avg": "official_with_tax_avg", "official_change_pct_index": "official_change_pct",
             "premium_index_avg": "premium_with_tax_avg", "premium_change_pts_index": "premium_change_pts"}
    for mine, theirs in pairs.items():
        pd.testing.assert_series_equal(got[mine], base[theirs], check_names=False)


def test_the_alt_tax_starts_on_the_first_day_without_tax():
    df = pd.read_csv(DAILY, parse_dates=["date"]).set_index("date")
    no_tax = df[(df.index > "2026-01-18") & (df["official_with_tax"] == df["official_base"])].index
    assert no_tax.min() == pd.Timestamp("2026-01-19")
    assert df.loc["2026-01-18", "official_with_tax"] != df.loc["2026-01-18", "official_base"]
    sql = (ROOT / "sql" / "07_event_tax_sensitivity.sql").read_text(encoding="utf-8")
    assert "DATE '2026-01-18' AS event_day" in sql and "DATE '2026-01-19' AS alt_from" in sql


def test_tax_sensitivity_matches_pandas():
    df = pd.read_csv(DAILY, parse_dates=["date"])
    df = df[df["date"] < pd.Timestamp(TODAY)]
    taxed = df["date"].between("2026-01-19", "2026-02-26")
    df["official_alt"] = df["official_with_tax"].where(~taxed, (df["official_base"] * 1.15).round(4))
    df["premium_alt"] = df["premium_with_tax_pct"].where(~taxed, ((df["rate"] / df["official_alt"] - 1) * 100).round(2))
    rel = (df["date"] - pd.Timestamp("2026-01-18")).dt.days
    got = run_07()
    for n in (14, 30):
        before, after = df[rel.between(-n, -1)], df[rel.between(1, n)]
        b = got[(got["window_days"] == n) & (got["period"] == "before")].iloc[0]
        a = got[(got["window_days"] == n) & (got["period"] == "after")].iloc[0]
        assert (b["alt_taxed_days"], a["alt_taxed_days"]) == (0, n)   # every "after" day is taxed in alt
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
    assert tuple(got.loc[(14, "after"), cols]) == (42.0, 23.48, 1.36, -17.17)
    assert tuple(got.loc[(30, "after"), cols]) == (45.47, 26.49, 6.07, -12.9)
    assert tuple(got.loc[(14, "after"), ["official_change_pct_index", "official_change_pct_alt"]]) == (1.39, 16.6)


def test_any_alt_end_from_the_last_window_day_on_gives_the_same_numbers(tmp_path):
    base = run_07()
    for later in ("2026-02-17", "2026-03-14", "2026-12-31"):
        pd.testing.assert_frame_equal(run_07(later, tmp_path), base)
    # Ending earlier does change it: 2026-01-29 is the last official post with the tax line.
    early = run_07("2026-01-29", tmp_path).set_index(["window_days", "period"])
    assert early.loc[(14, "after"), "alt_taxed_days"] == 11
    assert early.loc[(14, "after"), "premium_alt_avg"] != base.set_index(["window_days", "period"]).loc[
        (14, "after"), "premium_alt_avg"]
