"""Run one SQL file against data/clean/daily.csv and print the result as a table.

    python src/run_sql.py sql/01_yearly.sql
    python src/run_sql.py sql/01_yearly.sql --today 2026-12-01   # as if run on that day

What the SQL sees (DuckDB, in memory; no database file is made):
  daily                 every row of daily.csv, read with read_csv and fixed column types
  regime_events         every row of data/ref/regime_events.csv (date stays text: an event may give only YYYY-MM)
  getvariable('today')  today's date in Tripoli (config.yaml timezone), or --today. Today is not
                        over yet, so every query keeps `date < getvariable('today')`.
  getvariable('big_move_alert_pct')  the limit of the same name in config.yaml (12_big_moves.sql)

Read-only: after both files are loaded, file access is switched off and locked, so a query cannot
read or write any file (data/ included). The file must hold one statement that returns rows.
"""

from __future__ import annotations

import argparse
import math
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import yaml

from fetch import ROOT

# daily.csv's columns, as build_daily.py writes them; empty cells are NULL.
DAILY_TYPES = {
    "date": "DATE", "rate": "DOUBLE", "rate_open": "DOUBLE", "rate_min": "DOUBLE", "rate_max": "DOUBLE",
    "sources_independent": "INTEGER", "quotes_count": "INTEGER", "cheque_rate": "DOUBLE",
    "official_base": "DOUBLE", "official_with_tax": "DOUBLE", "premium_pct": "DOUBLE",
    "premium_with_tax_pct": "DOUBLE", "status": "VARCHAR", "flags": "VARCHAR", "raw_ids": "VARCHAR",
}
EVENT_TYPES = {"date": "VARCHAR", "event": "VARCHAR", "tax_pct": "DOUBLE", "devaluation_pct": "DOUBLE",
               "keyword": "VARCHAR", "source": "VARCHAR"}
DEFAULT_EVENTS = ROOT / "data" / "ref" / "regime_events.csv"
DEFAULT_CONFIG = ROOT / "config.yaml"


def tripoli_today(config: Path) -> date:
    with Path(config).open(encoding="utf-8") as fh:
        tz = (yaml.safe_load(fh) or {}).get("timezone", "Africa/Tripoli")
    return datetime.now(ZoneInfo(tz)).date()


def big_move_alert_pct(config: Path) -> float:
    with Path(config).open(encoding="utf-8") as fh:
        limit = (yaml.safe_load(fh) or {}).get("big_move_alert_pct")
    if isinstance(limit, bool) or not isinstance(limit, (int, float)) or not math.isfinite(limit) or limit <= 0:
        raise ValueError(f"config: 'big_move_alert_pct' must be a number above 0, not {limit!r}")
    return float(limit)


def _load(con: duckdb.DuckDBPyConnection, table: str, path: Path, types: dict[str, str]) -> None:
    if not Path(path).is_file():
        raise FileNotFoundError(f"no such file: {path}")
    columns = ", ".join(f"'{name}': '{kind}'" for name, kind in types.items())
    quoted = str(path).replace("'", "''")
    con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_csv('{quoted}', header = true, columns = {{{columns}}})")


def connect(daily_csv: Path, today: date, events_csv: Path = DEFAULT_EVENTS,
            config: Path = DEFAULT_CONFIG) -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with `daily` and `regime_events` loaded and every file closed to the queries."""
    con = duckdb.connect(":memory:")
    _load(con, "daily", daily_csv, DAILY_TYPES)
    _load(con, "regime_events", events_csv, EVENT_TYPES)
    con.execute(f"SET VARIABLE today = DATE '{today.isoformat()}'")
    con.execute(f"SET VARIABLE big_move_alert_pct = {big_move_alert_pct(config)}")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def run(sql_file: Path, daily_csv: Path, today: date,
        events_csv: Path = DEFAULT_EVENTS, config: Path = DEFAULT_CONFIG) -> tuple[list[str], list[tuple]]:
    """(column names, rows) of the SQL file's result."""
    sql = Path(sql_file).read_text(encoding="utf-8")
    con = connect(daily_csv, today, events_csv, config)
    try:
        cur = con.execute(sql)
        if cur.description is None:
            raise ValueError(f"{sql_file}: the last statement returns no rows (is it a SELECT?)")
        return [d[0] for d in cur.description], cur.fetchall()
    finally:
        con.close()


def _cell(value) -> str:
    """The value as it is (str of a float is its shortest exact form: no digit is dropped)."""
    return "" if value is None else str(value)


def format_table(columns: list[str], rows: list[tuple]) -> str:
    """Plain text table: text left, numbers right."""
    cells = [[_cell(v) for v in row] for row in rows]
    widths = [max([len(c)] + [len(r[i]) for r in cells]) for i, c in enumerate(columns)]
    numeric = [all(isinstance(row[i], (int, float)) or row[i] is None for row in rows) for i in range(len(columns))]

    def line(values):
        return " | ".join(v.rjust(w) if num else v.ljust(w) for v, w, num in zip(values, widths, numeric, strict=True)).rstrip()

    return "\n".join([line(columns), "-+-".join("-" * w for w in widths)] + [line(r) for r in cells])


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sql_file", type=Path)
    parser.add_argument("--daily", type=Path, default=ROOT / "data" / "clean" / "daily.csv")
    parser.add_argument("--events", type=Path, default=DEFAULT_EVENTS)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--today", type=date.fromisoformat, default=None,
                        help="treat this day as today (it and later days are left out); default: today in Tripoli")
    args = parser.parse_args(argv)
    try:
        today = args.today or tripoli_today(args.config)
        columns, rows = run(args.sql_file, args.daily, today, args.events, args.config)
    except (OSError, ValueError, yaml.YAMLError, duckdb.Error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"-- {args.sql_file.as_posix()} on {args.daily.name}, days before {today} (today, not over, left out)")
    print(format_table(columns, rows))
    print(f"({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
