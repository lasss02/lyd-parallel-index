"""src/big_move_alert.py: which days get an alert, what it says, and that each day gets one."""

import ast
import io
import json
import re
import sys
import urllib.error
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import yaml

import big_move_alert as bma
import run_sql as rs

ROOT = Path(__file__).resolve().parents[1]
HEADER = "date,rate,rate_open,sources_independent,status,flags,raw_ids"
BOT = {"login": "github-actions[bot]", "type": "Bot"}
TOKEN = "fake-issue-token"


def write_index(folder: Path, days: list[tuple], built: str = "2026-12-22T08:51:15Z") -> Path:
    """The files of the build job: (date, rate, status, sources) and the time of the build."""
    clean = folder / "data" / "clean"
    clean.mkdir(parents=True, exist_ok=True)
    rows = [f"{d},{rate},,{sources},{status},,SECRET POST TEXT" for d, rate, status, sources in days]
    (clean / "daily.csv").write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    (clean / "status.json").write_text(json.dumps({"last_run_utc": built}), encoding="utf-8")
    return folder / "data"


QUIET = [("2026-12-18", "10.0000", "ok", 1), ("2026-12-19", "10.0100", "ok", 1), ("2026-12-20", "10.0200", "ok", 1)]
FELL = [*QUIET, ("2026-12-21", "9.5000", "confirmed", 2), ("2026-12-22", "20.0000", "ok", 1)]


class GitHub:
    """GitHub's issues, kept in a list: what urllib's opener would talk to."""

    def __init__(self, issues=(), refuse: int = 0):
        self.issues, self.refuse = list(issues), refuse

    def __call__(self, request, timeout=None):
        assert timeout, "every request needs a timeout"
        url = urlparse(request.full_url)
        assert (url.scheme, url.netloc, url.path) == ("https", "api.github.com", "/repos/o/r/issues")
        assert request.get_header("Authorization") == f"Bearer {TOKEN}" and TOKEN not in request.full_url
        if request.get_method() == "POST":
            if self.refuse:
                self.refuse -= 1
                raise urllib.error.HTTPError(request.full_url, 503, "busy", {}, io.BytesIO(b"{}"))
            new = json.loads(request.data)
            assert set(new) == {"title", "body"}
            self.issues.append({**new, "user": BOT, "state": "open", "html_url": "https://github.com/o/r/issues/1"})
            return io.BytesIO(json.dumps(self.issues[-1]).encode())
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        assert query["state"] == "all"
        page, size = int(query["page"]), int(query["per_page"])
        return io.BytesIO(json.dumps(self.issues[(page - 1) * size:page * size]).encode())


def no_network(request, timeout=None):
    raise AssertionError("nothing may be asked of GitHub here")


@pytest.fixture
def go(tmp_path, monkeypatch):
    def _go(days, github=None, *args, fetch="0", built="2026-12-22T08:51:15Z"):
        data = write_index(tmp_path, days, built)
        monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
        monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
        monkeypatch.setenv("FETCH", fetch)
        return bma.main(["--data", str(data), *args], send=github or no_network)
    return _go


# --------------------------------------------------------------------------- which days


def test_it_finds_the_days_of_the_query():
    today, daily = date(2026, 12, 22), ROOT / "data" / "clean" / "daily.csv"
    _, rows = rs.run(ROOT / "sql" / "12_big_moves.sql", daily, today)
    limit = Decimal(bma.setting((ROOT / "config.yaml").read_text(encoding="utf-8"), "big_move_alert_pct"))
    found = [m for m in bma.moves(bma.read_days(daily), today) if m.is_big(limit)]
    assert len(found) == len(rows) > 80
    for m, (day, prev, missing, prev_rate, rate, pct, direction, status, prev_status, sources) in zip(found, rows, strict=True):
        assert (m.new.day, m.old.day, len(m.missing)) == (day, prev, missing)
        assert (float(m.old.rate), float(m.new.rate), m.direction) == (prev_rate, rate, direction)
        assert (m.new.status, m.old.status, m.new.sources) == (status, prev_status, sources)
        assert float(m.pct) == pytest.approx(abs(pct), abs=0.0101)


def test_the_limit_and_the_time_zone_are_read_as_yaml_reads_them():
    text = (ROOT / "config.yaml").read_text(encoding="utf-8")
    config = yaml.safe_load(text)
    assert float(bma.setting(text, "big_move_alert_pct")) == config["big_move_alert_pct"] == 2.0
    assert bma.setting(text, "timezone") == config["timezone"]


@pytest.mark.parametrize("text", ["", "daily:\n  big_move_alert_pct: 2\n", "big_move_alert_pct: 2\nbig_move_alert_pct: 3\n"])
def test_a_setting_that_is_not_there_once_is_an_error(text):
    with pytest.raises(ValueError, match="big_move_alert_pct"):
        bma.setting(text, "big_move_alert_pct")


@pytest.mark.parametrize("rate, big", [("9.8000", True), ("9.8001", False), ("10.2000", True), ("10.1999", False)])
def test_exactly_the_limit_counts_both_ways(rate, big):
    assert move(new=("2026-12-21", rate, "ok", 1)).is_big(Decimal("2.0")) is big


def test_one_alert_for_yesterday_and_today_does_not_count(go):
    github = GitHub()
    assert go(FELL, github) == 0
    assert [i["title"] for i in github.issues] == ["Big move 2026-12-21: USD/LYD fell 5.19%"]


def test_nothing_under_the_limit(go):
    assert go(QUIET) == 0    # GitHub is not even asked


def test_three_days_back_and_not_four(go):
    days = [("2026-12-17", "10.0000", "ok", 1), ("2026-12-18", "11.0000", "ok", 1), ("2026-12-19", "12.0000", "ok", 1),
            ("2026-12-20", "13.0000", "ok", 1), ("2026-12-21", "14.0000", "ok", 1)]
    github = GitHub()
    assert go(days, github) == 0
    assert [i["title"][9:19] for i in github.issues] == ["2026-12-19", "2026-12-20", "2026-12-21"]


@pytest.mark.parametrize("built, alerts", [("2026-12-21T21:59:00Z", 0), ("2026-12-21T22:01:00Z", 1)])
def test_a_day_is_over_when_the_index_was_built_after_it_in_libya(go, built, alerts):
    """Not when this job runs: an index built at 23:59 does not hold the whole day."""
    github = GitHub()
    assert go(FELL[:-1], github, built=built) == 0
    assert len(github.issues) == alerts


@pytest.mark.parametrize("fetch", ["1", ""])    # "": the fetch never said how it ended
def test_after_a_failed_fetch_the_alert_waits_for_the_next_run(go, capsys, fetch):
    assert go(FELL, fetch=fetch) == 0
    assert "::notice::" in capsys.readouterr().out


# --------------------------------------------------------------------------- one alert for each day


def test_ten_runs_open_one_alert(go):
    github = GitHub()
    for _ in range(10):
        assert go(FELL, github) == 0
    assert len(github.issues) == 1


def test_a_rate_that_changes_later_opens_no_other_alert(go):
    github = GitHub()
    go(FELL, github)
    assert go([*QUIET, ("2026-12-21", "11.0000", "flagged", 1)], github) == 0
    assert len(github.issues) == 1


def test_a_closed_and_renamed_alert_still_counts(go):
    github = GitHub()
    go(FELL, github)
    github.issues[0].update(state="closed", title="seen")
    go(FELL, github)
    assert len(github.issues) == 1


@pytest.mark.parametrize("user", [{"login": "somebody", "type": "User"}, {"login": "github-actions[bot]", "type": "User"},
                                  {"login": "dependabot[bot]", "type": "Bot"}, None])
def test_an_issue_of_anybody_else_does_not_stop_the_alert(go, user):
    first = GitHub()
    go(FELL, first)
    github = GitHub([{**first.issues[0], "user": user}])
    assert go(FELL, github) == 0
    assert len(github.issues) == 2


def test_other_issues_of_the_bot_do_not_stop_it_and_every_page_is_read(go):
    first = GitHub()
    go(FELL, first)
    others = [{"title": "x", "body": None, "user": BOT}] * 150
    github = GitHub(others)
    go(FELL, github)
    assert len(github.issues) == 151
    github = GitHub([*others, first.issues[0]])
    go(FELL, github)
    assert len(github.issues) == 151


def test_only_the_issues_of_the_bot_are_asked_for(go):
    """Or a stranger could open thousands and make the list too long to read."""
    seen, github = [], GitHub()

    def send(request, timeout=None):
        seen.append(request.full_url)
        return github(request, timeout)
    go(FELL, send)
    query = parse_qs(urlparse(seen[0]).query)
    assert query["creator"] == ["github-actions[bot]"] and query["since"] == ["2026-12-19T00:00:00Z"]


# --------------------------------------------------------------------------- GitHub says no


def test_if_the_alert_cannot_be_opened_the_run_is_red_and_the_next_one_tries_again(go, capsys):
    github = GitHub(refuse=1)
    assert go(FELL, github) == 1
    out = capsys.readouterr().out
    assert "::error::" in out and "2026-12-21" in out and "503" in out and TOKEN not in out
    assert go(FELL, github) == 0 and len(github.issues) == 1


def test_one_that_fails_does_not_stop_the_others(go):
    github = GitHub(refuse=1)
    assert go([("2026-12-19", "10.0000", "ok", 1), ("2026-12-20", "11.0000", "ok", 1), ("2026-12-21", "12.0000", "ok", 1)], github) == 1
    assert [i["title"][9:19] for i in github.issues] == ["2026-12-21"]


@pytest.mark.parametrize("answer", [urllib.error.URLError("no route"), TimeoutError(), b"<html>", b'{"message": "x"}'])
def test_if_the_list_cannot_be_read_nothing_is_opened(go, answer, capsys):
    asked = []

    def send(request, timeout=None):
        asked.append(request.get_method())
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)
    assert go(FELL, send) == 1
    assert asked == ["GET"] and "::error::" in capsys.readouterr().out


def test_a_redirect_is_not_followed():
    """urllib would send the token on to the new address."""
    assert bma.NoRedirect().redirect_request(None, None, 301, "", {}, "https://example.invalid/") is None
    assert any(isinstance(h, bma.NoRedirect) for h in bma.OPENER.handlers)


# --------------------------------------------------------------------------- the text


def move(old=("2026-12-20", "10.0000", "confirmed", 2), new=("2026-12-21", "9.5000", "confirmed", 2), missing=()):
    def day(d, rate, status, sources):
        return bma.Day(date.fromisoformat(d), Decimal(rate), status, sources)
    return bma.Move(day(*old), day(*new), tuple(date.fromisoformat(d) for d in missing))


def halves(m) -> tuple[str, str]:
    english, arabic = bma.body(m).split('<div dir="rtl">')
    return english, arabic


@pytest.mark.parametrize("rate, english_word, arabic_word", [("9.5000", "fell", "انخفض"), ("10.5000", "rose", "ارتفع")])
def test_both_languages_have_every_number_and_the_direction_without_a_sign(rate, english_word, arabic_word):
    m = move(new=("2026-12-21", rate, "confirmed", 2))
    for text, word in zip(halves(m), (english_word, arabic_word), strict=True):
        for part in ("2026-12-20", "2026-12-21", "10.00", f"{Decimal(rate):.2f}", "5.00%", "confirmed", "| 2 |", word):
            assert part in text, part
        assert not re.search(r"[-+−]\s?\d+\.\d+%", text)
    assert bma.title(m) == f"Big move 2026-12-21: USD/LYD {english_word} 5.00%"


def test_a_rate_keeps_all_its_decimals():
    assert "11.495 LYD" in bma.body(move(new=("2026-12-21", "11.4950", "ok", 1)))
    assert "10.7925 LYD" in bma.body(move(new=("2026-12-21", "10.7925", "ok", 1)))


def test_english_comes_first():
    english, arabic = halves(move())
    assert not re.search(r"[ء-ي]", english) and re.search(r"[ء-ي]", arabic)


def test_a_flagged_day_says_it_may_be_an_error():
    english, arabic = halves(move(new=("2026-12-21", "9.5000", "flagged", 1)))
    assert "not confirmed, may be an error" in english and "غير مؤكد، وقد يكون خطأ" in arabic
    english, arabic = halves(move())
    assert "may be an error" not in english and "خطأ" not in arabic


def test_a_flagged_old_day_is_said_too():
    english, arabic = halves(move(old=("2026-12-20", "10.0000", "flagged", 1)))
    assert "The old rate (2026-12-20) is flagged" in english and "السعر القديم (2026-12-20) عليه علامة مراجعة" in arabic
    english, arabic = halves(move())
    assert "flagged" not in english and "علامة مراجعة" not in arabic


def test_days_with_no_price_between_are_said():
    english, arabic = halves(move(old=("2026-12-18", "10.0000", "ok", 1), missing=("2026-12-19", "2026-12-20")))
    assert "Days with no price between the two: 2 (2026-12-19, 2026-12-20)" in english
    assert "أيام بلا سعر بين اليومين: 2 (2026-12-19، 2026-12-20)" in arabic
    english, arabic = halves(move())
    assert "no price" not in english and "بلا سعر" not in arabic


def test_a_gap_in_the_file_counts_as_days_with_no_price(tmp_path):
    data = write_index(tmp_path, [("2026-12-17", "10.0000", "ok", 1), ("2026-12-18", "", "no_data", 0), ("2026-12-20", "11.0000", "ok", 1)])
    m, = bma.moves(bma.read_days(data / "clean" / "daily.csv"), date(2026, 12, 22))
    assert [str(d) for d in m.missing] == ["2026-12-18", "2026-12-19"]


def test_no_cause_is_given():
    for rate in ("9.5000", "11.0000"):
        for status in ("ok", "flagged"):
            text = bma.body(move(old=("2026-12-19", "10.0000", status, 1), new=("2026-12-21", rate, status, 1), missing=("2026-12-20",)))
            assert not re.search(r"because|due to|cause|driven|led to|result|coincide|بسبب|سبب|نتيجة|أدى|بفعل|لأن|تزامن", text)


def test_nothing_of_the_posts_or_of_another_column_is_in_the_alert(go):
    github = GitHub()
    go(FELL, github)
    assert len(github.issues) == 1 and "SECRET" not in json.dumps(github.issues)


# --------------------------------------------------------------------------- the file of the other job is not trusted


@pytest.mark.parametrize("row", [
    ("2026-12-21", "9.5 @everyone", "confirmed", 2), ("2026-12-21", "9.5000", "confirmed](http://x)", 2),
    ("2026-12-21", "9.5000", "confirmed", "2 @x"), ("2026-12-21", "٩.٥", "confirmed", 2), ("2026-12-21", "0.0000", "ok", 1),
    ("2026-12-21", "NaN", "ok", 1), ("2026-12-21", "1e3", "ok", 1), ("2026-13-21", "9.5000", "ok", 1), ("20261221", "9.5000", "ok", 1),
    ("2026-12-20", "9.5000", "ok", 1), ("2026-12-21", "", "ok", 1), ("2026-12-21", "9.5000", "no_data", 1),
])
def test_a_row_that_is_not_plain_numbers_stops_everything(go, row, capsys):
    assert go([*QUIET, row]) == 1
    out = capsys.readouterr().out
    assert "::error::" in out and "@" not in out and "http" not in out


def test_a_flagged_day_may_have_no_rate(go):
    assert go([*QUIET, ("2026-12-21", "", "flagged", 0)]) == 0    # every price of the day was refused


def test_a_missing_file_or_a_bad_clock_is_an_error(go, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FETCH", "0")
    assert bma.main(["--data", str(tmp_path / "none")], send=no_network) == 1
    assert go(FELL, built="yesterday") == 1
    assert go(FELL, built="2026-12-22T08:51:15") == 1    # no offset: whose midnight?
    assert capsys.readouterr().out.count("::error::") == 3


# --------------------------------------------------------------------------- the preview


def test_the_preview_prints_the_alert_and_asks_nothing_of_github(go, capsys):
    assert go(FELL, None, "--preview", "2026-12-21", fetch="1") == 0
    out = capsys.readouterr().out
    assert "PREVIEW" in out and "Big move 2026-12-21: USD/LYD fell 5.19%" in out and "انخفض" in out


def test_the_preview_goes_back_to_any_day_of_the_index(go, capsys):
    days = [("2026-01-01", "10.0000", "ok", 1), ("2026-01-02", "11.0000", "ok", 1), *QUIET]
    assert go(days, None, "--preview", "2026-01-02") == 0
    assert "Big move 2026-01-02: USD/LYD rose 10.00%" in capsys.readouterr().out


@pytest.mark.parametrize("value", ["", " ", "17-12-2026", "2026-12-21 ", "2026-12-21\n", "2026-12-21\n::warning::x", "2026/12/21",
                                   "20261221", "٢٠٢٦-١٢-٢١", "$(id)", "--help", "2026-12-21; id"])
def test_a_preview_that_is_not_a_date_is_refused(go, capsys, value):
    assert go(FELL, None, f"--preview={value}") == 1
    out = capsys.readouterr().out
    assert out.startswith("::error::alert_preview must be a date written YYYY-MM-DD") and out.count("\n") == 1


@pytest.mark.parametrize("value", ["2022-12-31", "2027-01-01", "2026-02-30"])
def test_a_preview_of_a_day_that_is_not_in_the_index_is_refused(go, capsys, value):
    assert go(FELL, None, "--preview", value) == 1
    out = capsys.readouterr().out
    assert out == f"::error::alert_preview: {value} is not a day of daily.csv (2026-12-18 to 2026-12-22)\n"


@pytest.mark.parametrize("day, why", [("2026-12-20", "under the limit"), ("2026-12-22", "not over"), ("2026-12-18", "no earlier day")])
def test_a_preview_of_a_day_with_no_alert_says_why(go, capsys, day, why):
    assert go(FELL, None, "--preview", day) == 0
    out = capsys.readouterr().out
    assert why in out and "Big move" not in out


def test_a_preview_of_a_day_with_no_price_says_so(go, capsys):
    assert go([*QUIET, ("2026-12-21", "", "no_data", 0)], None, "--preview", "2026-12-21") == 0
    assert "no price" in capsys.readouterr().out


# --------------------------------------------------------------------------- nothing from outside


def test_it_needs_nothing_but_python():
    tree = ast.parse((ROOT / "src" / "big_move_alert.py").read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert {n.split(".")[0] for n in names} <= sys.stdlib_module_names
