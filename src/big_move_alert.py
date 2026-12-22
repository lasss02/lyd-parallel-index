"""Open one GitHub issue for a day whose rate is big_move_alert_pct (config.yaml) or more from the day before it.

    python src/big_move_alert.py --preview 2026-12-17   # print the alert of that day; asks nothing of GitHub
    python src/big_move_alert.py                        # what the "alert" job of daily.yml runs

1. Which days: the last 3 complete days (CATCH_UP_DAYS), so a run that GitHub skipped is made up for and the old history
   opens nothing. Each is compared with the last day before it that has a price, as in sql/12_big_moves.sql. A day is
   complete if the index was built after it ended in Libya (status.json), not if this program runs after it.
2. One alert for each day: every alert holds its day in a hidden mark, and a day whose mark is in an issue, open or
   closed, is done, also if its rate changed since. Only issues opened by the bot count: anybody can open one here.
3. After a failed fetch nothing is opened: yesterday may not be whole, and an alert is not corrected later. The next
   run looks again.
4. The text is made of dates, numbers and the status of the day. It names no cause and holds nothing of any post.

This runs next to a token that can write issues, so it imports nothing but Python itself, and the files of the build job
(--data), where packages from outside ran, are not trusted: a row that is not plain dates and numbers stops everything.

Needs GITHUB_TOKEN, GITHUB_REPOSITORY and FETCH (the exit code of fetch.py), but not with --preview.
Exit codes: 0 done (or nothing to do), 1 an alert could not be opened, or the files or the preview's day are wrong.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CATCH_UP_DAYS = 3
BOT = ("github-actions[bot]", "Bot")   # login and type of the account behind the token of a workflow
API = "https://api.github.com"
TIMEOUT = 20      # seconds, for each request
PAGE = 100        # the most issues GitHub gives at once
DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"

STATUS_EN = {"confirmed": "confirmed", "ok": "ok (one source, not confirmed)", "flagged": "flagged"}
STATUS_AR = {"confirmed": "مؤكد (confirmed)", "ok": "مصدر واحد، غير مؤكد (ok)", "flagged": "عليه علامة مراجعة (flagged)"}


# --------------------------------------------------------------------------- the index


@dataclass(frozen=True)
class Day:
    day: date
    rate: Decimal | None
    status: str
    sources: int


@dataclass(frozen=True)
class Move:
    """From the last day with a price (old) to a day (new), and the days between them, which have none."""
    old: Day
    new: Day
    missing: tuple[date, ...] = ()

    def is_big(self, limit: Decimal) -> bool:
        return abs(self.new.rate - self.old.rate) * 100 >= limit * self.old.rate    # exact: nothing is rounded

    @property
    def pct(self) -> Decimal:
        """Without a sign: the direction is a word."""
        change = abs(self.new.rate - self.old.rate) * 100 / self.old.rate
        return change.quantize(Decimal("0.01"), ROUND_HALF_UP)

    @property
    def direction(self) -> str:
        return "up" if self.new.rate > self.old.rate else "down"


def setting(text: str, name: str) -> str:
    """One plain value at the top level of config.yaml. There is no YAML parser in Python itself."""
    found = re.findall(rf"^{re.escape(name)}:[ \t]*([^\s#]+)[ \t]*(?:#.*)?$", text, re.MULTILINE)
    if len(found) != 1:
        raise ValueError(f"config.yaml: '{name}' must be there once, with a plain value")
    return found[0]


def read_limit(text: str) -> Decimal:
    value = setting(text, "big_move_alert_pct")
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", value) or Decimal(value) == 0:
        raise ValueError("config.yaml: 'big_move_alert_pct' must be a number above 0")
    return Decimal(value)


def read_days(daily_csv: Path) -> list[Day]:
    """Only four columns are read. An error names the line and never repeats what is in it."""
    days: list[Day] = []
    with Path(daily_csv).open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            wrong = f"daily.csv, line {reader.line_num}: not a plain date, rate, status and number of sources"
            cells = [row.get(name) or "" for name in ("date", "rate", "status", "sources_independent")]
            day, rate, status, sources = cells
            if not (re.fullmatch(DAY, day) and re.fullmatch(r"([0-9]{1,3}\.[0-9]{1,4})?", rate)
                    and status in (*STATUS_EN, "no_data") and re.fullmatch(r"[0-9]{1,2}", sources)):
                raise ValueError(wrong)
            try:
                new = Day(date.fromisoformat(day), Decimal(rate) if rate else None, status, int(sources))
            except ValueError:
                raise ValueError(wrong) from None
            if new.rate == 0 or (new.rate is None) != (status == "no_data") and status != "flagged":
                raise ValueError(wrong)    # a flagged day may have no rate: every price of it was refused
            if days and new.day <= days[-1].day:
                raise ValueError(f"daily.csv, line {reader.line_num}: the days are not in order")
            days.append(new)
    if not days:
        raise ValueError("daily.csv has no days")
    return days


def day_of_the_build(status_json: Path, tz: ZoneInfo) -> date:
    """The day in Libya when the index was built: not over then, so it is "today"."""
    try:
        built = datetime.fromisoformat(json.loads(Path(status_json).read_text(encoding="utf-8"))["last_run_utc"])
    except (ValueError, KeyError, TypeError):
        raise ValueError("status.json does not say when the index was built") from None
    if built.tzinfo is None:
        raise ValueError("status.json: the time of the build has no offset")
    return built.astimezone(tz).date()


def moves(days: list[Day], today: date) -> list[Move]:
    priced = [d for d in days if d.rate is not None and d.day < today]
    return [Move(old, new, tuple(old.day + timedelta(n) for n in range(1, (new.day - old.day).days)))
            for old, new in zip(priced, priced[1:], strict=False)]


# --------------------------------------------------------------------------- the text


def mark(day: date) -> str:
    return f"<!-- big-move-alert:{day} -->"


def _rate(value: Decimal) -> str:
    whole, _, decimals = f"{value:.4f}".partition(".")
    return f"{whole}.{decimals.rstrip('0'):0<2} LYD"


def title(m: Move) -> str:
    return f"Big move {m.new.day}: USD/LYD {'rose' if m.direction == 'up' else 'fell'} {m.pct}%"


def body(m: Move) -> str:
    old, new = m.old, m.new
    english, arabic = ("rose", "ارتفع") if m.direction == "up" else ("fell", "انخفض")
    en = [f"On {new.day} the US dollar **{english} {m.pct}%** on the Libyan parallel market.", "",
          "| | |", "|---|---:|",
          f"| Old rate ({old.day}) | {_rate(old.rate)} |",
          f"| New rate ({new.day}) | {_rate(new.rate)} |",
          f"| Change | {english} {m.pct}% |",
          f"| Status of the day | {STATUS_EN[new.status]} |",
          f"| Independent sources | {new.sources} |", ""]
    ar = [f"يوم {new.day} **{arabic} الدولار {m.pct}%** في السوق الموازية الليبية.", "",
          "| | |", "|---|---:|",
          f"| السعر القديم ({old.day}) | {_rate(old.rate)} |",
          f"| السعر الجديد ({new.day}) | {_rate(new.rate)} |",
          f"| التغيّر | {arabic} {m.pct}% |",
          f"| حالة اليوم | {STATUS_AR[new.status]} |",
          f"| المصادر المستقلة | {new.sources} |", ""]
    if new.status == "flagged":
        en += ["**This day is flagged: not confirmed, may be an error.**", ""]
        ar += ["**هذا اليوم عليه علامة مراجعة: غير مؤكد، وقد يكون خطأ.**", ""]
    if old.status == "flagged":
        en += [f"The old rate ({old.day}) is flagged: it may be an error, and then the change is not real.", ""]
        ar += [f"السعر القديم ({old.day}) عليه علامة مراجعة: قد يكون خطأ، وعندها لا يكون التغيّر حقيقيًا.", ""]
    if m.missing:
        days = [str(d) for d in m.missing]
        en += [f"Days with no price between the two: {len(days)} ({', '.join(days)}).", ""]
        ar += [f"أيام بلا سعر بين اليومين: {len(days)} ({'، '.join(days)}).", ""]
    en += ["Automatic message. The rate of a day may still change a little; this alert is not updated.", ""]
    ar += ["رسالة آلية. قد يتغيّر سعر اليوم قليلًا لاحقًا، ولا يُحدَّث هذا التنبيه.", ""]
    return "\n".join([mark(new.day), *en, "---", "", '<div dir="rtl">', "", *ar, "</div>"]) + "\n"


# --------------------------------------------------------------------------- GitHub


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would send the token on to the new address. Not followed, a redirect is an error."""

    def redirect_request(self, *_args, **_kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


class GitHubError(Exception):
    """GitHub did not answer, or not with what was asked for."""


class Issues:
    def __init__(self, repository: str, token: str, send: Callable):
        self.url, self.token, self.send = f"{API}/repos/{repository}/issues", token, send

    def _ask(self, url: str, new: dict | None = None):
        request = urllib.request.Request(
            url, data=None if new is None else json.dumps(new, allow_nan=False).encode(), method="GET" if new is None else "POST",
            headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                     "Content-Type": "application/json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "big-move-alert"})
        try:
            with self.send(request, timeout=TIMEOUT) as answer:
                return json.loads(answer.read())
        except urllib.error.HTTPError as exc:
            raise GitHubError(f"HTTP {exc.code}") from None
        except (OSError, ValueError) as exc:    # no connection, a timeout, not JSON
            raise GitHubError(type(exc).__name__) from None

    def of_the_bot(self, since: date) -> list[dict]:
        """Its issues, open and closed, touched since that day. An alert is never older than the day it is about."""
        found, page = [], 1
        while True:
            query = urlencode({"creator": BOT[0], "state": "all", "since": f"{since}T00:00:00Z", "per_page": PAGE, "page": page})
            issues = self._ask(f"{self.url}?{query}")
            if not isinstance(issues, list):
                raise GitHubError("the answer is not a list of issues")
            for issue in issues:    # looked at here too: a stranger's issue must never count as an alert
                user = issue.get("user") or {}
                if (user.get("login"), user.get("type")) == BOT:
                    found.append(issue)
            if len(issues) < PAGE:
                return found
            page += 1

    def open(self, m: Move) -> None:
        self._ask(self.url, {"title": title(m), "body": body(m)})


# --------------------------------------------------------------------------- what the job runs


def check_preview(value: str, days: list[Day]) -> date:
    if not re.fullmatch(DAY, value):    # the value is not repeated: it could be anything
        raise ValueError("alert_preview must be a date written YYYY-MM-DD, like 2026-12-17")
    known = {str(d.day): d.day for d in days}
    if value not in known:
        raise ValueError(f"alert_preview: {value} is not a day of daily.csv ({days[0].day} to {days[-1].day})")
    return known[value]


def preview(day: date, days: list[Day], today: date, limit: Decimal) -> None:
    found = [m for m in moves(days, today) if m.new.day == day]
    if day >= today:
        print(f"PREVIEW: {day} is not over, so it gets no alert.")
    elif next(d for d in days if d.day == day).rate is None:
        print(f"PREVIEW: {day} has no price, so it gets no alert.")
    elif not found:
        print(f"PREVIEW: there is no earlier day with a price before {day}, so it gets no alert.")
    elif not found[0].is_big(limit):
        print(f"PREVIEW: {day} is under the limit of {limit}%, so it gets no alert.")
    else:
        print(f"PREVIEW: no issue is opened. The alert of {day}:\n\n{title(found[0])}\n\n{body(found[0])}")


def alert(days: list[Day], today: date, limit: Decimal, issues: Issues) -> int:
    first = today - timedelta(days=CATCH_UP_DAYS)
    big = [m for m in moves(days, today) if m.new.day >= first and m.is_big(limit)]
    if not big:
        print(f"No move of {limit}% or more from {first} to {today - timedelta(days=1)}: no alert.")
        return 0
    try:
        texts = [issue.get("body") or "" for issue in issues.of_the_bot(first)]
    except GitHubError as exc:
        print(f"::error::The list of issues could not be read ({exc}), so no alert was opened. The next run tries again.")
        return 1
    failed = 0
    for m in big:
        if any(mark(m.new.day) in text for text in texts):
            print(f"{m.new.day}: the alert is already there.")
            continue
        try:
            issues.open(m)
        except GitHubError as exc:
            print(f"::error::The alert of {m.new.day} could not be opened ({exc}). The next run tries again.")
            failed = 1
        else:
            print(f"{m.new.day}: alert opened. {title(m)}")
    return failed


def main(argv: list[str] | None = None, send: Callable = OPENER.open) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data", help="the data folder (of the build job)")
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--preview", default=None, metavar="YYYY-MM-DD", help="print the alert of that day, open nothing")
    args = parser.parse_args(argv)
    try:
        if args.preview is None and os.environ.get("FETCH") != "0":
            print("::notice::The fetch failed, so the last day may not be whole: no alert now. The next run looks again.")
            return 0
        config = args.config.read_text(encoding="utf-8")
        limit, tz = read_limit(config), ZoneInfo(setting(config, "timezone"))
        days = read_days(args.data / "clean" / "daily.csv")
        day = None if args.preview is None else check_preview(args.preview, days)
        today = day_of_the_build(args.data / "clean" / "status.json", tz)
        if day is not None:
            preview(day, days, today, limit)
            return 0
        return alert(days, today, limit, Issues(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"], send))
    except KeyError as exc:
        print(f"::error::The environment variable {exc} is not set.")
    except OSError as exc:
        print(f"::error::A file could not be read ({type(exc).__name__}).")
    except (ValueError, csv.Error) as exc:
        print(f"::error::{exc}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
