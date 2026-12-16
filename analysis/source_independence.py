"""Are suqalmushir and lydollar two independent sources? The two tables of analysis/findings.md, section 9.

    python analysis/source_independence.py                                     # every whole day until now
    python analysis/source_independence.py --as-of 2026-12-16T19:00:00+00:00   # exactly the tables of findings.md

1. The same price: of the suqalmushir cash prices with a lydollar price near them in time, how many have the same value
   there, and which of the two was posted first.
2. Copy or coincidence: the share of pairs with the same value, by the minutes between them, when lydollar is later and
   when it is earlier. A price that does not move gives the same share both ways; a copy of suqalmushir by lydollar only
   raises the first. The 95% interval of the difference: 1,000 draws of whole days, with a fixed seed. Once for all the
   lydollar posts, and once for those that do not name suqalmushir: the only ones the copy window decides on.

It is in Python and not in sql/ because it needs the single prices of data/raw (daily.csv has one row per day): parse.py
reads them, as for the index, and the counting is SQL (DuckDB, in memory). Read-only: it writes no file.
--as-of leaves out what was fetched later and the day of that moment (Tripoli time), which is not over.
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import build_daily as bd

WINDOWS = (30, 45, 60, 90, 120)
STEP, STEPS = 15, 6        # table 2: six steps of 15 minutes
DRAWN_WITHIN = 240         # the days drawn: those with a pair up to this many minutes apart
DRAWS, SEED = 1000, 1

# One row per pair of a suqalmushir and a lydollar price. lag > 0: lydollar is later. `unnamed`: the lydollar post does
# not name suqalmushir. One that does already counts as suqalmushir (daily.source_markers), so no window decides on it.
PAIRS = """
    SELECT x.id, x.day, y.second - x.second AS lag, x.value = y.value AS same, y.source = 'lydollar' AS unnamed
    FROM quotes AS x JOIN quotes AS y
      ON x.channel = 'suqalmushir' AND y.channel = 'lydollar' AND abs(y.second - x.second) <= ?
"""

SAME_PRICE = f"""
WITH pairs AS ({PAIRS}),
nearest AS (SELECT id, arg_min(lag, abs(lag)) AS lag FROM pairs WHERE same GROUP BY id)
SELECT count(DISTINCT id),
       count(DISTINCT id) FILTER (WHERE same),
       (SELECT count(*) FROM nearest WHERE lag > 0),
       (SELECT count(*) FROM nearest WHERE lag < 0),
       count(DISTINCT id) FILTER (WHERE unnamed),
       count(DISTINCT id) FILTER (WHERE unnamed AND same)
FROM pairs
"""

BY_DAY = f"""
WITH pairs AS ({PAIRS})
SELECT day, (abs(lag) // {STEP * 60})::INTEGER AS step, lag > 0 AS later, count(*), count(*) FILTER (WHERE same)
FROM pairs
WHERE (unnamed OR NOT ?) AND lag <> 0 AND abs(lag) < {DRAWN_WITHIN * 60}
GROUP BY ALL ORDER BY ALL
"""


def load_quotes(as_of: datetime, raw_dir: Path = ROOT / "data" / "raw", config: Path = ROOT / "config.yaml") -> list[tuple]:
    """(channel, source, day, second, value) of every cash price, in time order. The source is the one before the copy rule."""
    settings = bd.load_settings(config)
    tz = ZoneInfo(settings.timezone)
    quotes = []
    for post in bd.load_posts(raw_dir, as_of).values():
        day = post.date_utc.astimezone(tz).date()
        if day >= as_of.astimezone(tz).date():
            continue
        read = bd.parse_post(post.text)
        if read.usd_cash is None or bd.check_kind(read.kind) or bd.check_hard_range(read.usd_cash, settings):
            continue
        quotes.append((post.channel, bd.source_of(post.channel, read.normalized, settings.source_markers), day,
                       int(post.date_utc.timestamp()), read.usd_cash))
    return sorted(quotes, key=lambda q: (q[3], q[0], q[4]))


def _connect(quotes: list[tuple]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE quotes (id INTEGER, channel VARCHAR, source VARCHAR, day DATE, second BIGINT, value DOUBLE)")
    columns = [list(range(len(quotes))), *map(list, zip(*quotes, strict=True))]
    con.execute(f"INSERT INTO quotes SELECT {', '.join(['unnest(?)'] * len(columns))}", columns)     # executemany takes seconds
    return con


def same_price(quotes: list[tuple], windows: tuple[int, ...] = WINDOWS) -> list[tuple]:
    """Per window: minutes; near, same, suqalmushir first, lydollar first; near and same without the posts naming the market."""
    with _connect(quotes) as con:
        return [(m, *con.execute(SAME_PRICE, [m * 60]).fetchone()) for m in windows]


def _by_day(quotes: list[tuple], unnamed: bool) -> dict:
    """day -> {(step, lydollar later): (pairs, same)}"""
    with _connect(quotes) as con:
        rows = con.execute(BY_DAY, [DRAWN_WITHIN * 60, unnamed]).fetchall()
    days: dict = {}
    for day, step, later, pairs, same in rows:
        days.setdefault(day, {})[step, later] = (pairs, same)
    return days


def lag_pairs(quotes: list[tuple], unnamed: bool = False) -> list[tuple]:
    """Per step: its first minute; lydollar later: pairs, same; lydollar earlier: pairs, same."""
    days = _by_day(quotes, unnamed).values()

    def total(step: int, later: bool) -> tuple[int, int]:
        found = [d[step, later] for d in days if (step, later) in d]
        return sum(pairs for pairs, _ in found), sum(same for _, same in found)
    return [(step * STEP, *total(step, True), *total(step, False)) for step in range(STEPS)]


def by_lag(quotes: list[tuple], unnamed: bool = False) -> list[tuple]:
    """Per step: its first minute, share of the same value (%) with lydollar later and earlier, the difference, its 95% interval."""
    by_day = _by_day(quotes, unnamed)
    days = [by_day[d] for d in sorted(by_day)]
    rng = random.Random(SEED)
    draws = []                                     # per draw: how many times each day came out
    for _ in range(DRAWS):
        times = [0] * len(days)
        for _ in days:
            times[rng.randrange(len(days))] += 1
        draws.append(times)

    rows = []
    for step in range(STEPS):
        cells = [(i, *d.get((step, True), (0, 0)), *d.get((step, False), (0, 0))) for i, d in enumerate(days)
                 if (step, True) in d or (step, False) in d]

        def shares(times: list[int], cells: list[tuple] = cells) -> tuple[float, float]:
            n, same, m, same_before = (sum(times[c[0]] * c[k] for c in cells) for k in (1, 2, 3, 4))
            return 100 * same / n, 100 * same_before / m

        later, earlier = shares([1] * len(days))
        drawn = sorted(a - b for a, b in map(shares, draws))
        rows.append((step * STEP, later, earlier, later - earlier, drawn[DRAWS // 40], drawn[-DRAWS // 40 - 1]))
    return rows


def tables(quotes: list[tuple]) -> list[str]:
    """The two tables in Markdown, as they are in findings.md."""
    def signed(x: float) -> str:
        return f"{x:+.1f}".replace("-", "−")

    one = ["| minutes apart, at most | with a lydollar price | the same value | suqalmushir first | lydollar first "
           "| lydollar posts that do not name suqalmushir: the same value |", "|---:|---:|---:|---:|---:|---:|"]
    one += [f"| {m} | {near} | {same} ({100 * same / near:.1f}%) | {suq} | {lyd} | {same_u} of {near_u} ({100 * same_u / near_u:.1f}%) |"
            for m, near, same, suq, lyd, near_u, same_u in same_price(quotes)]
    two = ["| minutes apart | lydollar later | lydollar earlier | difference (points) | 95% interval "
           "| not naming suqalmushir: later | earlier | difference (points) | 95% interval |",
           "|---|---:|---:|---:|---|---:|---:|---:|---|"]
    two += [f"| {every[0]} to {every[0] + STEP} |" + "".join(
        f" {later:.1f}% | {earlier:.1f}% | {signed(diff)} | {signed(low)} to {signed(high)} |"
        for _, later, earlier, diff, low, high in (every, unnamed))
            for every, unnamed in zip(by_lag(quotes), by_lag(quotes, unnamed=True), strict=True)]
    return ["\n".join(one), "\n".join(two)]


def _moment(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError("no time zone")
    return moment


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--as-of", type=_moment, default=None, help="a moment with its time zone; default: now")
    args = parser.parse_args(argv)
    quotes = load_quotes(args.as_of or datetime.now(timezone.utc))
    suq = [q for q in quotes if q[0] == "suqalmushir"]
    lyd = [q for q in quotes if q[0] == "lydollar"]
    named = sum(q[1] != "lydollar" for q in lyd)
    print(f"Cash prices, {quotes[0][2]} to {quotes[-1][2]}: {len(suq)} suqalmushir, {len(lyd)} lydollar ({named} name suqalmushir)")
    for table in tables(quotes):
        print("\n" + table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
