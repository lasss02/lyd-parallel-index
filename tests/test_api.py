"""The JSON API of docs/api/: its shape (a change that breaks readers is a v2), its values (those of daily.csv), its page."""

from __future__ import annotations

import base64
import csv
import hashlib
import html
import json
import re
import subprocess
import sys
from datetime import date, datetime
from decimal import Decimal

import pytest

import api
import build_daily as bd

ROOT = bd.ROOT
V1 = ROOT / "docs" / "api" / "v1"
SOURCE = "https://lasss02.github.io/lyd-parallel-index/"
PAGE = ROOT / "docs" / "api" / "index.html"
NOW = "2026-12-22T20:13:37Z"

# The contract of v1, written here by hand and not read from src/api.py: (name, column of daily.csv, type, may be null).
CONTRACT = [
    ("date", "date", str, False),
    ("rate", "rate", Decimal, True),
    ("cheque_rate", "cheque_rate", Decimal, True),
    ("official_rate", "official_base", Decimal, True),
    ("official_with_tax", "official_with_tax", Decimal, True),
    ("premium_pct", "premium_pct", Decimal, True),
    ("premium_with_tax_pct", "premium_with_tax_pct", Decimal, True),
    ("status", "status", str, False),
    ("sources_independent", "sources_independent", int, False),
]
DAY = [name for name, *_ in CONTRACT]
ABOUT = ["generated_at", "unit", "license", "source"]


def strict(text: str):
    """JSON as the standard has it: NaN and Infinity are refused. Decimals are kept as they are written."""
    def refuse(word):
        raise AssertionError(f"{word} is not JSON")
    return json.loads(text, parse_float=Decimal, parse_constant=refuse)


def row(day: str, status: str = "confirmed", **values) -> dict:
    empty = dict.fromkeys(bd.DAILY_COLUMNS, "")
    if status != "no_data":
        empty.update(rate="11.5900", cheque_rate="11.8200", official_base="6.5653", official_with_tax="7.5501",
                     premium_pct="76.53", premium_with_tax_pct="53.51")
    return {**empty, "date": day, "status": status, "sources_independent": 0 if status == "no_data" else 2, **values}


def check_day(day: dict) -> None:
    for name, _, kind, nullable in CONTRACT:
        assert type(day[name]) is kind or (nullable and day[name] is None), (day["date"], name, day[name])
    date.fromisoformat(day["date"])
    assert day["status"] in {"confirmed", "ok", "flagged", "no_data"}


def check_about(document: dict) -> None:
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", document["generated_at"])
    assert (document["unit"], document["license"], document["source"]) == ("LYD per 1 USD", "CC BY 4.0", SOURCE)


# --------------------------------------------------------------------------- made-up days


def test_latest_is_the_last_day_with_a_price():
    rows = [row("2026-12-19"), row("2026-12-20", "flagged", rate="12.0000"), row("2026-12-21", "no_data")]
    assert strict(api.latest_json(rows, NOW)) == {
        "date": "2026-12-20", "rate": Decimal("12.0"), "cheque_rate": Decimal("11.82"), "official_rate": Decimal("6.5653"),
        "official_with_tax": Decimal("7.5501"), "premium_pct": Decimal("76.53"), "premium_with_tax_pct": Decimal("53.51"),
        "status": "flagged", "sources_independent": 2, "generated_at": NOW, "unit": "LYD per 1 USD",
        "license": "CC BY 4.0", "source": SOURCE}


def test_a_day_with_no_price_stays_in_history_as_null():
    rows = [row("2026-12-19"), row("2026-12-20", "no_data", official_base="6.5679", official_with_tax="6.5679"), row("2026-12-21")]
    days = strict(api.history_json(rows, NOW))["days"]
    assert [d["date"] for d in days] == ["2026-12-19", "2026-12-20", "2026-12-21"]
    assert days[1] == {"date": "2026-12-20", "rate": None, "cheque_rate": None, "official_rate": Decimal("6.5679"),
                       "official_with_tax": Decimal("6.5679"), "premium_pct": None, "premium_with_tax_pct": None,
                       "status": "no_data", "sources_independent": 0}


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf"])
def test_a_number_that_json_does_not_have_is_an_error_and_not_a_file(bad):
    for make in (api.latest_json, api.history_json):
        with pytest.raises(ValueError):
            make([row("2026-12-21", rate=bad)], NOW)


def test_no_day_with_a_price_is_no_latest():
    assert api.latest_json([row("2026-12-21", "no_data")], NOW) is None


def test_a_new_day_is_one_more_line():
    one, two = (api.history_json([row(f"2026-12-{d}") for d in range(19, end)], NOW) for end in (21, 22))
    assert len(two.splitlines()) == len(one.splitlines()) + 1


def test_build_daily_writes_both_and_leaves_out_the_day_of_the_run(tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "data" / "ref").mkdir(parents=True)
    for name in ("regime_events.csv", "published_rates.csv"):
        (tmp_path / "data" / "ref" / name).write_bytes((ROOT / "data" / "ref" / name).read_bytes())
    for day in ("2026-12-08", "2026-12-09"):
        (tmp_path / "raw" / f"{day}.jsonl").write_bytes((ROOT / "data" / "raw" / f"{day}.jsonl").read_bytes())
    assert bd.main(["--raw-dir", str(tmp_path / "raw"), "--data-dir", str(tmp_path / "data"), "--now", "2026-12-09T20:00:00+00:00"]) == 0
    made = tmp_path / "docs" / "api" / "v1"
    latest, history = (strict((made / name).read_text(encoding="utf-8")) for name in ("latest.json", "history.json"))
    assert latest["date"] == "2026-12-08" and [d["date"] for d in history["days"]] == ["2026-12-08"]
    assert latest["generated_at"] == history["generated_at"] == "2026-12-09T20:00:00Z"


# --------------------------------------------------------------------------- the published files


@pytest.fixture(scope="module")
def published():
    assert sorted(p.name for p in V1.iterdir()) == ["history.json", "latest.json"]
    return [strict((V1 / name).read_text(encoding="utf-8")) for name in ("latest.json", "history.json")]


def test_the_shape_of_v1(published):
    """If this fails because the shape was changed on purpose: do not edit it, make docs/api/v2/ (docs/OPERATIONS.md)."""
    latest, history = published
    assert list(latest) == DAY + ABOUT and list(history) == ABOUT + ["days"]
    check_about(latest)
    check_about(history)
    for day in [latest, *history["days"]]:
        check_day(day)
    assert all(list(day) == DAY for day in history["days"])
    assert latest["rate"] is not None


def test_every_value_is_the_one_of_daily_csv(published):
    latest, history = published
    with (ROOT / "data" / "clean" / "daily.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    run_day = datetime.fromisoformat(history["generated_at"]).astimezone(bd.ZoneInfo("Africa/Tripoli")).date().isoformat()
    complete = [r for r in rows if r["date"] < run_day]
    assert complete[0]["date"] == "2023-01-01"
    for day, r in zip(history["days"], complete, strict=True):
        for name, column, kind, _ in CONTRACT:
            assert day[name] == (kind(r[column]) if r[column] else None), (r["date"], name)
    assert latest["generated_at"] == history["generated_at"]
    assert {name: latest[name] for name in DAY} == [d for d in history["days"] if d["rate"] is not None][-1]


# --------------------------------------------------------------------------- the page that explains it


def page() -> str:
    return PAGE.read_text(encoding="utf-8")


def words() -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page().split("<main", 1)[1])).split())


def example(name: str) -> str:
    return html.unescape(re.search(rf'<pre id="{name}"[^>]*><code>(.+?)</code>', page(), re.DOTALL).group(1))


def test_the_page_names_every_field_and_every_status():
    assert re.findall(r'<tr id="field-(\w+)">', page()) == [*DAY, *ABOUT, "days"]
    assert re.findall(r'<tr id="status-(\w+)">', page()) == list(bd.STATUSES)


def test_the_page_gives_the_attribution_ready_to_copy():
    line = example("attribution")
    assert all(part in line for part in ("lasss02", SOURCE, "CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"))


def test_the_page_says_why_the_two_official_rates_are_equal(published):
    text = words()
    assert "2026-02-27" in text and "not certain" in text and "not an error" in text
    days = {d["date"]: d for d in published[1]["days"]}
    assert days["2026-02-26"]["official_with_tax"] > days["2026-02-26"]["official_rate"]
    assert days["2026-02-27"]["official_with_tax"] == days["2026-02-27"]["official_rate"]


def test_the_page_says_the_limits():
    text = words()
    for limit in ("no promised time", "can be corrected later", "not financial advice", "10 minutes"):
        assert limit in text, limit


def test_the_python_example_runs():
    code = example("python")
    assert SOURCE + "api/v1/" in code
    done = subprocess.run([sys.executable, "-c", code.replace(SOURCE, (ROOT / "docs").as_uri() + "/")], capture_output=True, text=True)
    latest = json.loads((V1 / "latest.json").read_text(encoding="utf-8"))
    assert done.returncode == 0, done.stderr
    assert latest["date"] in done.stdout and str(latest["rate"]) in done.stdout


def test_the_page_runs_no_script_and_its_style_is_the_one_allowed():
    style = re.search(r"<style>(.*?)</style>", page(), re.DOTALL).group(1)
    digest = base64.b64encode(hashlib.sha256(style.encode("utf-8")).digest()).decode()
    policy = re.search(r'Content-Security-Policy" content="([^"]+)"', page()).group(1)
    assert "<script" not in page() and " style=" not in page()
    assert policy == f"default-src 'none'; style-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'"


def test_the_public_page_links_to_it():
    assert '<a href="api/">' in (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
