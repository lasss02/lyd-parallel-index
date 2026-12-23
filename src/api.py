"""The JSON API of the public page: docs/api/v1/latest.json and history.json, from the rows of daily.csv.

build_daily.py writes both on every run. The shape of v1 is a promise to people we do not know: a name or a type is
never changed here, that is a v2 in a folder of its own (tests/test_api.py holds the contract, docs/api/index.html
explains it).
"""

from __future__ import annotations

import json

SOURCE = "https://lasss02.github.io/lyd-parallel-index/"
TEXTS = ("date", "status")
# name in the API: column of daily.csv
FIELDS = {
    "date": "date",
    "rate": "rate",
    "cheque_rate": "cheque_rate",
    "official_rate": "official_base",
    "official_with_tax": "official_with_tax",
    "premium_pct": "premium_pct",
    "premium_with_tax_pct": "premium_with_tax_pct",
    "status": "status",
    "sources_independent": "sources_independent",
}


def _day(row: dict) -> dict:
    day = {}
    for name, column in FIELDS.items():
        value = row[column]
        if name == "sources_independent":
            value = int(value)
        elif name not in TEXTS:
            value = float(value) if value else None    # an empty cell is null, never 0 and never filled in
        day[name] = value
    return day


def _about(generated_at: str) -> dict:
    return {"generated_at": generated_at, "unit": "LYD per 1 USD", "license": "CC BY 4.0", "source": SOURCE}


def _dump(value, **kwargs) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, **kwargs)    # NaN or Infinity: ValueError, no file


def latest_json(days: list[dict], generated_at: str) -> str | None:
    """The last of these days with a price, or None. `days` are complete days: the caller leaves today out."""
    last = next((r for r in reversed(days) if r["rate"]), None)
    return None if last is None else _dump({**_day(last), **_about(generated_at)}, indent=2) + "\n"


def history_json(days: list[dict], generated_at: str) -> str:
    """Every day, one per line, so a new day is a one-line diff."""
    head = _dump(_about(generated_at), indent=2).removesuffix("\n}")
    return head + ',\n  "days": [\n' + ",\n".join("    " + _dump(_day(r)) for r in days) + "\n  ]\n}\n"
