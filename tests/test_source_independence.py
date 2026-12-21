"""analysis/source_independence.py: the pairs by hand, against pandas, and the tables of findings.md, section 9."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "analysis"))
import source_independence as si

# What findings.md was written from: the versions of the posts fetched up to then, whole days up to 2026-12-15.
AS_OF = datetime(2026, 12, 16, 19, 0, tzinfo=timezone.utc)
MARKET = "#سوق_المشير_للعملات\n"


def record(channel: str, mid: int, when: str, text: str, fetched: str = "2026-12-02T06:00:00+00:00") -> dict:
    return {"channel": channel, "message_id": mid, "message_date_utc": f"{when}:00+00:00", "text_raw": text,
            "has_photo": False, "fetched_at": fetched}


@pytest.fixture
def by_hand(tmp_path):
    records = [
        record("suqalmushir", 1, "2026-12-01T10:00", "الدولار=11.30"),
        record("lydollar", 1, "2026-12-01T10:05", MARKET + "الدولار=11.30"),     # names the market: already one source
        record("lydollar", 2, "2026-12-01T10:50", "الدولار=11.30"),
        record("lydollar", 3, "2026-12-01T11:40", "الدولار=11.40"),
        record("suqalmushir", 2, "2026-12-01T12:00", "الدولار=11.40"),
        record("suqalmushir", 3, "2026-12-01T15:00", "الدولار=11.50"),
        record("lydollar", 4, "2026-12-01T15:20", "الدولار=11.60"),
        record("lydollar", 4, "2026-12-01T15:20", "الدولار=11.50", fetched="2026-12-03T06:00:00+00:00"),  # edited later
        record("suqalmushir", 4, "2026-12-01T18:00", "الدولار=11.70"),           # nothing near it
        record("suqalmushir", 5, "2026-12-02T05:00", "الدولار=11.80"),           # that day is not over
        record("lydollar", 5, "2026-12-02T05:10", "الدولار=11.80"),
    ]
    (tmp_path / "posts.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    return si.load_quotes(datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc), tmp_path)


def test_the_same_price_by_hand(by_hand):
    # minutes; with a lydollar price near, the same, suqalmushir first, lydollar first; then near and the same
    # without the lydollar posts that name the market
    assert si.same_price(by_hand, (30, 60)) == [(30, 3, 2, 1, 1, 2, 1), (60, 3, 2, 1, 1, 3, 2)]


def test_the_pairs_by_lag_by_hand(by_hand):
    # from minute; lydollar later: pairs, same; lydollar earlier: pairs, same
    rest = [(15, 1, 0, 1, 1), (30, 0, 0, 0, 0), (45, 1, 1, 0, 0), (60, 0, 0, 1, 0), (75, 0, 0, 0, 0)]
    assert si.lag_pairs(by_hand) == [(0, 1, 1, 0, 0), *rest]
    assert si.lag_pairs(by_hand, unnamed=True) == [(0, 0, 0, 0, 0), *rest]        # 10:05 names the market


@pytest.fixture(scope="module")
def quotes():
    return si.load_quotes(AS_OF)


@pytest.fixture(scope="module")
def pairs(quotes):
    """Every suqalmushir price with every lydollar price up to two hours from it, made by pandas and not by the SQL."""
    q = pd.DataFrame(quotes, columns=["channel", "source", "day", "second", "value"])
    suq, lyd = (q[q["channel"] == c].reset_index(drop=True) for c in ("suqalmushir", "lydollar"))
    p = suq.reset_index(names="post").merge(lyd, how="cross", suffixes=("", "_l"))
    p = p.assign(lag=p["second_l"] - p["second"], same=p["value"] == p["value_l"])
    return p[p["lag"].abs() <= 7200]


def test_the_same_price_matches_pandas(quotes, pairs):
    for minutes, near, same, suq_first, lyd_first, near_unnamed, same_unnamed in si.same_price(quotes):
        p = pairs[pairs["lag"].abs() <= minutes * 60]
        hit = p[p["same"]]
        nearest = hit.loc[hit["lag"].abs().groupby(hit["post"]).idxmin(), "lag"]
        assert (near, same, suq_first, lyd_first) == (p["post"].nunique(), len(nearest), (nearest > 0).sum(), (nearest < 0).sum())
        u = p[p["source_l"] == "lydollar"]
        assert (near_unnamed, same_unnamed) == (u["post"].nunique(), u.loc[u["same"], "post"].nunique())


@pytest.mark.parametrize("unnamed", [False, True])
def test_the_lag_table_matches_pandas_and_another_bootstrap(quotes, pairs, unnamed):
    u = pairs[pairs["source_l"] == "lydollar"] if unnamed else pairs
    u = u.assign(bin=u["lag"].abs() // 900 * 15, later=u["lag"] > 0)
    u = u[u["bin"] < 90]
    rng = np.random.default_rng(7)
    days = sorted(u["day"].unique())
    weights = rng.multinomial(len(days), [1 / len(days)] * len(days), size=4000)
    for (start, *counts), (_, later, earlier, difference, low, high) in zip(
            si.lag_pairs(quotes, unnamed), si.by_lag(quotes, unnamed), strict=True):
        shares, drawn = [], []
        for side, (n, same) in ((True, counts[:2]), (False, counts[2:])):
            b = u[(u["bin"] == start) & (u["later"] == side)]
            assert (len(b), b["same"].sum()) == (n, same)
            shares.append(100 * same / n)
            g = b.groupby("day")["same"].agg(["size", "sum"]).reindex(days, fill_value=0)
            drawn.append(100 * (weights @ g["sum"].to_numpy()) / (weights @ g["size"].to_numpy()))
        assert (later, earlier, difference) == pytest.approx((*shares, shares[0] - shares[1]))
        assert (low, high) == pytest.approx(np.percentile(drawn[0] - drawn[1], [2.5, 97.5]), abs=2)


def test_findings_holds_the_tables_the_script_prints(quotes):
    findings = (ROOT / "analysis" / "findings.md").read_text(encoding="utf-8")
    section = findings.partition("\n## 9. ")[2].partition("\n## ")[0]
    for table in si.tables(quotes):
        assert table in section


def test_what_findings_says_of_dollar_ly_and_lydollar():
    # dollar_ly was fetched after AS_OF, so its line has a moment of its own. The script compares suqalmushir with
    # lydollar: dollar_ly takes the place of the first here.
    quotes = si.load_quotes(datetime(2026, 12, 16, 21, 0, tzinfo=timezone.utc))
    june = datetime(2026, 6, 1).date()

    def first(since_june: bool) -> str:
        pair = [("suqalmushir" if channel == "dollar_ly" else channel, source, day, second, value)
                for channel, source, day, second, value in quotes
                if channel in ("dollar_ly", "lydollar") and (day >= june) == since_june]
        (_, _, same, dollar_ly_first, *_), = si.same_price(pair, (60,))
        return f"{dollar_ly_first} of {same}" if since_june else f"{dollar_ly_first} of the {same}"

    section = (ROOT / "analysis" / "findings.md").read_text(encoding="utf-8").partition("\n## 9. ")[2].partition("\n## ")[0]
    line, = [" ".join(p.split()) for p in section.split("\n\n") if p.startswith("**`dollar_ly` and `lydollar`**")]
    assert first(True) in line and first(False) in line
    assert "probably" in line and "not proof" in line


def test_the_window_of_the_index_is_where_the_sign_of_copying_ends(quotes):
    # findings.md, section 9: the last step whose interval is above 0 ends at 45 minutes, for all the posts and for those
    # the window decides on. For those, the step from 15 to 30 is not clear by itself.
    every, unnamed = ([start for start, _, _, _, low, _ in si.by_lag(quotes, only) if low > 0] for only in (False, True))
    assert (every, unnamed) == ([0, 15, 30], [0, 30])
    assert si.bd.load_settings(ROOT / "config.yaml").copy_minutes == 30 + si.STEP


def test_main_prints_the_tables(capsys):
    assert si.main(["--as-of", AS_OF.isoformat()]) == 0
    out = capsys.readouterr().out
    assert "995 suqalmushir" in out and out.count("\n| ") >= 12
    with pytest.raises(SystemExit):
        si.main(["--as-of", "2026-12-16T19:00:00"])                  # no time zone: not a moment
