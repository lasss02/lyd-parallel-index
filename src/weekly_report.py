"""Write reports/weekly/YYYY-Www.md: last week's numbers, and two short paragraphs about them.

    python src/weekly_report.py                  # the last complete week (Monday to Sunday, Tripoli time)
    python src/weekly_report.py --week 2026-W49  # that week
    python src/weekly_report.py --force          # write it again if it is already there

1. The numbers come from sql/11_weekly_facts.sql. The table of the report is made from them here; the
   model never touches it.
2. Google Gemini (config.yaml, weekly.models) gets those numbers, the direction of the week (up, down or
   flat) and the names of the week's events (data/ref/regime_events.csv), nothing else: no text of any
   channel. It writes a paragraph in English and one in Arabic.
3. report_check.py reads both. A number that is not a fact, a causal claim, or a wrong direction ("fell"
   in a week that rose) rejects the pair: the model is asked once more, with the reasons. Rejected
   again, the report is written with the table only, and says that the text was rejected and why.
4. If a model is busy (no connection, a timeout, HTTP 429 or 5xx) after three tries, the next one of the config is
   asked, and the report names the one that wrote. If none answers, or Gemini fails in another way (a refused key,
   a reply that cannot be used), nothing is written, so the next run tries again. From Wednesday 17:00 in Tripoli (LAST_TRY) the table is written
   instead, and the week is closed. Not with --week or --force: somebody is there to start it again.
5. If the index was not rebuilt since the week ended, nothing is written and the exit code is 0: the next run looks
   again. From that same Wednesday 17:00, or with --week or --force, it is an error.

Needs the environment variable GEMINI_API_KEY (a GitHub secret in .github/workflows/weekly.yml).
Exit codes: 0 written (or already there, or the index is not ready yet), 1 Gemini failed and nothing was written,
2 no key or nothing to report on.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

import duckdb
import requests
import yaml

from fetch import ROOT
from report_check import COUNT, DINAR, PERCENT, Fact, check, check_direction, clean, find_numbers
from run_sql import DEFAULT_EVENTS, run

KEY_NAME = "GEMINI_API_KEY"
FACTS_SQL = ROOT / "sql" / "11_weekly_facts.sql"

# The Interactions API, the one Google recommends for new projects (aistudio.google.com/api-reference).
API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
API_REVISION = "2026-05-20"
TIMEOUT = (10, 120)        # (connect, read) seconds
WAITS = (10, 30)           # seconds before the 2nd and 3rd try of a request that failed in passing
MAX_OUTPUT_TOKENS = 8192   # the model's thinking counts in it
ATTEMPTS = 2               # the first text, and one more with the reasons of the rejection
LAST_TRY = timedelta(days=9, hours=17)  # after the Monday the week began: Wednesday 17:00, Tripoli time

# The numbers of the query that the model gets, with the unit report_check.py holds each one to.
UNITS = {
    "close": DINAR, "prev_close": DINAR, "change_pct": PERCENT, "high": DINAR, "low": DINAR,
    "premium_avg": PERCENT, "premium_days": COUNT, "premium_last": PERCENT,
    "cheque_gap_pct": PERCENT, "cheque_days": COUNT, "no_data_days": COUNT, "flagged_days": COUNT,
}

SYSTEM = """\
You write two short paragraphs for a public weekly report on the Libyan parallel-market price of the US
dollar: one in English, one in Modern Standard Arabic, saying the same thing. 3 to 5 sentences each.

The facts you are given, for one week (Monday to Sunday):
- close, prev_close: the last daily rate of this week and of the week before, in Libyan dinars per dollar.
- change_pct: the change between the two, in percent. Above 0 the dollar became more expensive.
- direction: up, down or flat, which way the dollar went from prev_close to close.
- high, low: the highest daily rate (أعلى سعر يومي) and the lowest daily rate (أدنى سعر يومي) of the week,
  in dinars. A price inside a day may have gone further, so call them exactly that.
- premium_avg, premium_last: how far the parallel rate is above the official rate with the tax, in
  percent: the average of the week (over premium_days days) and the last day.
- cheque_gap_pct: how much more a dollar costs when paid by cheque than in cash, in percent, over
  cheque_days days.
- no_data_days: days of the week with no price. flagged_days: days that a check marked for review.
- events: names of official events dated in this week, in Arabic. Translate them in the English paragraph.

Rules. A program checks the text and rejects it if one is broken:
1. Use only these facts. No outside knowledge, no forecast, no advice. Leave out a fact that is null.
2. Write every number in digits, never in words (7, not "seven"; also in Arabic: 7 أيام). Write every
   rate with exactly 2 decimals (11.60, not 11.6), and a percentage as it is given (change_pct: see rule 12).
   Never compute a new number: no difference, sum or ratio.
3. Put % after a percentage, and LYD (English) or دينار (Arabic) after a rate.
4. Write no dates, years, week numbers or day names.
5. Never state or suggest a cause. Never use words like because, due to, caused, driven by, led to, result
   of, بسبب, نتيجة, أدى إلى, بفعل, لأن. If there is an event, write only that the week "coincided with" it
   (تزامن مع), and call any link between them "possible" (ممكن). If there is none, mention no event.
6. Plain sentences: no headings, lists, links or Markdown.
7. Never write "fluctuated between" or "تراوح" about the highest and lowest daily rate.
8. If no_data_days is 0, do not mention it. If flagged_days is 0, do not mention it. Above 0, write "flagged
   days" in English and "أيام عليها علامة مراجعة" in Arabic, never "مشكوك فيها".
9. Short sentences, one or two facts in each. No filler words such as "Additionally" or "كما".
10. Say which way the dollar went with change_pct, in both paragraphs: if direction is "up", "rose" / "ارتفع"; if
   "down", "fell" / "انخفض"; if "flat", "unchanged" / "دون تغيير". Use these words for nothing else: the premium
   "was" or "averaged" (بلغت، بلغ متوسطها) a number, and a dollar "cost more" by cheque (كان أغلى بالصك).
11. Write "استقر" or "استقرت" (in English "settled" or "stabilised") only about a number that did not change. For
   premium_last write "ended at" / "بلغت في آخر يوم".
12. The word of rule 10 already says the direction, so change_pct is written without its sign next to it: "fell by 1.86%" /
   "انخفض بنسبة 1.86%", never "fell by -1.86%", and the same for "rose" / "ارتفع" and +."""

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "english": {"type": "string", "description": "The English paragraph."},
        "arabic": {"type": "string", "description": "The Arabic paragraph."},
    },
    "required": ["english", "arabic"],
}


class ApiError(Exception):
    """The API gave no answer, also after the waits of ask_gemini."""


class Busy(ApiError):
    """A fault that passes, of one model: another one may answer now."""


class IndexNotReady(ValueError):
    """No daily update ran since the week ended. Early in the week GitHub may only be late."""


class BadReply(Exception):
    """The API answered, but not with two paragraphs. Asked again at once; a fault of the API, not a rejected text."""


# --------------------------------------------------------------------------- the week and its facts


def week_monday(label: str) -> date:
    m = re.fullmatch(r"(\d{4})-W(\d{2})", label)
    if not m:
        raise ValueError(f"not an ISO week like 2026-W49: {label}")
    return date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)


def week_label(monday: date) -> str:
    year, week, _ = monday.isocalendar()
    return f"{year}-W{week:02d}"


def last_complete_week(today: date) -> date:
    """The Monday of the last week that is over on `today`."""
    return today - timedelta(days=today.weekday() + 7)


def week_facts(monday: date, daily_csv: Path, events_csv: Path) -> dict:
    columns, rows = run(FACTS_SQL, daily_csv, monday + timedelta(days=7), events_csv)
    return dict(zip(columns, rows[0], strict=True))


def check_index_is_ready(status: dict, week_end: date, tz: ZoneInfo) -> None:
    """The index must have been built after the week ended, or Sunday's last prices are missing."""
    built = datetime.fromisoformat(status["last_run_utc"]).astimezone(tz)
    if built.date() <= week_end:
        raise IndexNotReady(f"the index was last built on {built:%Y-%m-%d %H:%M} (Tripoli), before the week ending "
                            f"{week_end} was over")


def model_facts(week: dict) -> dict:
    """All that is sent about the week: numbers, up/down/flat and event names. No dates, no ids, no post."""
    return {name: week[name] for name in UNITS} | {"direction": week["direction"], "events": list(week["events"])}


def allowed_numbers(week: dict) -> list[Fact]:
    """The facts a paragraph may quote: the numbers of the week and those in its events' names."""
    facts = [Fact(Decimal(str(week[name])), unit) for name, unit in UNITS.items() if week[name] is not None]
    in_names = [n for event in week["events"] for n in find_numbers(event)]
    return facts + [Fact(n.value, n.unit) for n in in_names if n.value is not None]


# --------------------------------------------------------------------------- Gemini


def read_key() -> str:
    key = os.environ.get(KEY_NAME, "").strip()
    if not key:
        raise ValueError(f"no API key: the environment variable {KEY_NAME} is empty or not set. On GitHub: Settings > "
                         f"Secrets and variables > Actions > New repository secret, named {KEY_NAME}. Nothing was written.")
    if not re.fullmatch(r"[\x21-\x7e]+", key):  # requests would quote a bad header value in its error
        raise ValueError(f"{KEY_NAME} has a space or a character no key has: paste it again. Nothing was written.")
    return key


def load_models(config: Path) -> list[str]:
    with Path(config).open(encoding="utf-8") as fh:
        models = ((yaml.safe_load(fh) or {}).get("weekly") or {}).get("models")
    if (not isinstance(models, list) or not models or len(set(map(str, models))) < len(models)
            or not all(isinstance(m, str) and re.fullmatch(r"gemini-[a-z0-9.\-]+", m) for m in models)):
        raise ValueError(f"config: 'weekly.models' must be a list of different Gemini model ids, not {models!r}")
    return models


def _without_key(text: str, key: str) -> str:
    """For every text of the API that may be printed. Before any cut, or a part of the key could stay."""
    return text.replace(key, "***")


def _api_message(response: requests.Response, key: str) -> str:
    """The API's own words for the error, without assuming its shape. Google quotes the key in some of them."""
    try:
        body = response.json()
        body = body[0] if isinstance(body, list) else body
        return _without_key(str(body["error"]["message"]), key)[:300]
    except (ValueError, KeyError, IndexError, TypeError):
        return "no message"


def ask_gemini(prompt: str, key: str, model: str, post: Callable = requests.post,
               sleep: Callable[[float], None] = time.sleep) -> str:
    """The text of the model's reply. The key goes in a header only, never in the URL or a message."""
    body = {
        "model": model, "system_instruction": SYSTEM, "input": prompt,
        "response_format": {"type": "text", "mime_type": "application/json", "schema": REPLY_SCHEMA},
        "generation_config": {"thinking_level": "low", "max_output_tokens": MAX_OUTPUT_TOKENS},
        "store": False,
    }
    headers = {"x-goog-api-key": key, "Api-Revision": API_REVISION}
    for wait in (*WAITS, None):
        try:
            # No redirects: requests would send the key header on to the new address.
            response = post(API_URL, json=body, headers=headers, timeout=TIMEOUT, allow_redirects=False)
        except requests.RequestException as exc:  # no connection, a timeout, a cut answer
            problem = type(exc).__name__
        else:
            if response.status_code == 200:
                return _reply_text(response, key)
            problem = f"HTTP {response.status_code}: {_api_message(response, key)}"
            if response.status_code != 429 and response.status_code < 500:
                raise ApiError(f"{model} did not answer ({problem})")  # a bad key or request stays bad
        if wait is not None:
            print(f"{model}: {problem}; trying again in {wait} s")
            sleep(wait)
    raise Busy(f"{model} did not answer ({problem})")


class Writer:
    """Asks the models in order: when one is busy the next takes over, for the rest of the run."""

    def __init__(self, models: list[str], ask: Callable[[str, str], str]):
        self.ask = ask
        self.asked, self.waiting = models[:1], models[1:]  # the last one asked is the one at work
        self.answered: list[str] = []
        self.faults: list[str] = []

    def __call__(self, prompt: str) -> str:
        while True:
            model = self.asked[-1]
            try:
                reply = self.ask(prompt, model)
            except ApiError as exc:
                self.faults.append(str(exc))
                if not isinstance(exc, Busy) or not self.waiting:
                    raise ApiError("; ".join(self.faults)) from exc
                self.asked.append(self.waiting.pop(0))
                print(f"{exc}; asking {self.asked[-1]}")
                continue
            if model not in self.answered:
                self.answered.append(model)
            return reply

    def names(self, text: Paragraphs) -> str:
        """Who to name in the report: the one that wrote it, all whose text was rejected, or all that failed."""
        if text.accepted:
            return self.asked[-1]
        return ", ".join(self.asked if text.error else self.answered)


def _reply_text(response: requests.Response, key: str) -> str:
    try:
        reply = response.json()
        status = reply["status"]
        text = "".join(part["text"] for step in reply["steps"] if step.get("type") == "model_output"
                       for part in step.get("content") or [] if part.get("type") == "text")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise BadReply(f"the reply could not be read ({type(exc).__name__})") from exc
    if status != "completed":
        raise BadReply(f"the model did not finish its reply (status {_without_key(str(status), key)[:40]})")
    return text


def read_reply(text: str) -> tuple[str, str]:
    try:
        reply = json.loads(text)
        english, arabic = reply["english"], reply["arabic"]
    except (ValueError, KeyError, TypeError) as exc:
        raise BadReply("the reply was not the two paragraphs asked for") from exc
    if not isinstance(english, str) or not isinstance(arabic, str):
        raise BadReply("the reply was not the two paragraphs asked for")
    return clean(english), clean(arabic)


# --------------------------------------------------------------------------- write, check, once more


@dataclass(frozen=True)
class Paragraphs:
    english: str = ""
    arabic: str = ""
    rejections: tuple[tuple[str, ...], ...] = ()  # the reasons, for each rejected attempt
    error: str = ""                               # Gemini failed, so the check did not get to reject it twice

    @property
    def accepted(self) -> bool:
        return bool(self.english and self.arabic)


def _problems(english: str, arabic: str, facts: list[Fact], direction: str | None) -> list[str]:
    problems = [f"{name}: {reason}" for name, text in (("English", english), ("Arabic", arabic))
                for reason in check(text, facts) + check_direction(text, direction)]
    if english and not re.search(r"[A-Za-z]", english):
        problems.append("English: the paragraph is not in English")
    if arabic and not re.search(r"[ء-ي]", arabic):
        problems.append("Arabic: the paragraph is not in Arabic")
    return problems


def write_paragraphs(week: dict, ask: Callable[[str], str]) -> Paragraphs:
    """Ask, check, and ask once more with the reasons. Only a text with no problem comes back."""
    facts, rejections, error = allowed_numbers(week), [], ""
    first = "The facts of the week:\n" + json.dumps(model_facts(week), ensure_ascii=False, allow_nan=False, indent=1)
    prompt = first
    for _ in range(ATTEMPTS):
        try:
            english, arabic = read_reply(ask(prompt))
            problems = _problems(english, arabic, facts, week["direction"])
        except ApiError as exc:
            return Paragraphs(rejections=tuple(rejections), error=str(exc))
        except BadReply as exc:
            problems = [str(exc)]
            error = f"Gemini gave no usable answer ({exc})"
        if not problems:
            return Paragraphs(english, arabic, tuple(rejections))
        rejections.append(tuple(problems))
        prompt = (first + "\n\nYour previous text was rejected for these reasons. Write both paragraphs again "
                  "without these problems:\n" + "\n".join(f"- {p}" for p in problems))
    return Paragraphs(rejections=tuple(rejections), error=error)


# --------------------------------------------------------------------------- the report


def _rate(value: float | None) -> str:
    if value is None:
        return "no data"
    whole, _, decimals = f"{value:.4f}".rstrip("0").partition(".")
    return f"{whole}.{decimals:0<2} LYD"


def _pct(value: float | None, sign: str = "") -> str:
    return "no data" if value is None else f"{value:{sign}.2f}%"


def _on(day: date | None) -> str:
    return "" if day is None else f" ({day})"


def render(week: dict, text: Paragraphs, model: str) -> str:
    events = "<br>".join(f"{day}: {name}" for day, name in zip(week["event_days"], week["events"], strict=True))
    table = [
        (f"Close{_on(week['close_day'])}", _rate(week["close"])),
        (f"Close of the week before{_on(week['prev_close_day'])}", _rate(week["prev_close"])),
        ("Change", _pct(week["change_pct"], "+")),
        (f"Highest daily rate{_on(week['high_day'])}", _rate(week["high"])),
        (f"Lowest daily rate{_on(week['low_day'])}", _rate(week["low"])),
        (f"Premium over the official rate with the tax, average ({week['premium_days']} of 7 days)", _pct(week["premium_avg"])),
        (f"The same premium, last day{_on(week['premium_last_day'])}", _pct(week["premium_last"])),
        (f"Cheque price above cash, average ({week['cheque_days']} of 7 days)", _pct(week["cheque_gap_pct"])),
        ("Days with no data", str(week["no_data_days"])),
        ("Flagged days", str(week["flagged_days"])),
        ("Events of the week", events or "none"),
    ]
    lines = [f"# Weekly report {week['week']}", "",
             f"USD/LYD on the Libyan parallel market, {week['week_start']} to {week['week_end']} (Monday to Sunday).", "",
             "| | |", "|---|---:|", *(f"| {name} | {value} |" for name, value in table), "",
             "Every number in the table comes from `sql/11_weekly_facts.sql`.", ""]
    if text.accepted:
        lines += ["## Summary", "", text.english, "", "## الملخّص", "", '<div dir="rtl">', "", text.arabic, "", "</div>", "",
                  f"Both paragraphs were written by an AI model ({model}) from the numbers of the table and checked by a",
                  "program: every number in digits is one of them (or rounded from it), and no cause is claimed. The",
                  "program does not read numbers written as words, nor check that each number is used for the right",
                  "thing. Where the text and the table differ, the table is right."]
    elif text.error:  # the API's own words stay in the log: they may name the account
        lines += ["## No summary this week", "",
                  f"The AI model ({model}) gave no usable answer, so only the table is published. The log of the run says why."]
    else:
        lines += ["## No summary this week", "",
                  f"The text written by the AI model ({model}) was rejected {len(text.rejections)} times by the check",
                  "(`src/report_check.py`), so only the table is published. Why:", ""]
        lines += [f"- attempt {n}: {reason}" for n, reasons in enumerate(text.rejections, 1) for reason in reasons]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None, ask: Callable[[str, str, str], str] = ask_gemini) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--week", default="", help="ISO week like 2026-W49; default: the last complete one")
    parser.add_argument("--force", action="store_true", help="write the report again if it is already there")
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--daily", type=Path, default=ROOT / "data" / "clean" / "daily.csv")
    parser.add_argument("--status", type=Path, default=ROOT / "data" / "clean" / "status.json")
    parser.add_argument("--events", type=Path, default=DEFAULT_EVENTS)
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "weekly")
    parser.add_argument("--now", type=datetime.fromisoformat, default=None,
                        help="as if run at that time, with its offset, like 2026-12-07T09:37Z")
    args = parser.parse_args(argv)
    github = os.environ.get("GITHUB_ACTIONS") == "true"
    try:
        tz = ZoneInfo((yaml.safe_load(args.config.read_text(encoding="utf-8")) or {}).get("timezone", "Africa/Tripoli"))
        now = (args.now or datetime.now(tz)).astimezone(tz)
        latest = last_complete_week(now.date())
        monday = week_monday(args.week) if args.week else latest
        if monday > latest:
            raise ValueError(f"the week {args.week} is not over yet")
        # Before anything that can fail: the other runs of the week end here, green, once the report is written.
        path = args.out / f"{week_label(monday)}.md"
        if path.exists() and not args.force:
            print(f"{path.name} is already there: nothing to do (--force writes it again)")
            return 0
        by_hand = bool(args.week or args.force)
        # By the clock, not by the run: GitHub starts a scheduled run hours late, or never.
        last_try = now.replace(tzinfo=None) >= datetime.combine(latest, datetime.min.time()) + LAST_TRY
        key, models = read_key(), load_models(args.config)
        try:
            check_index_is_ready(json.loads(args.status.read_text(encoding="utf-8")), monday + timedelta(days=6), tz)
        except IndexNotReady as exc:
            if by_hand or last_try:
                raise ValueError(f"{exc}: run the 'Daily update' workflow, then this again") from exc
            print(f"{'::notice::' if github else ''}{path.name} is not written yet: {exc}. The next run looks again.")
            return 0
        week = week_facts(monday, args.daily, args.events)
        if week["close"] is None:
            raise ValueError(f"no price in the week {week['week']}: nothing to report")
        writer = Writer(models, lambda prompt, model: ask(prompt, key, model))
        text = write_paragraphs(week, writer)
        for n, reasons in enumerate(text.rejections, 1):
            print(f"attempt {n} rejected: {'; '.join(reasons)}")
        if text.error and (by_hand or not last_try):
            problem = f"{text.error}. Nothing was written: the next run tries again."
            print(f"::error::{problem}" if github else f"ERROR: {problem}", file=sys.stdout if github else sys.stderr)
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(week, text, writer.names(text)), encoding="utf-8", newline="\n")
    except (OSError, ValueError, KeyError, yaml.YAMLError, duckdb.Error) as exc:
        print(f"::error::{exc}" if github else f"ERROR: {exc}", file=sys.stdout if github else sys.stderr)
        return 2
    if not text.accepted:
        why = f"{text.error}, and this was the last try" if text.error else f"the text was rejected {ATTEMPTS} times"
        print(f"{'::warning::' if github else 'WARNING: '}{path.name}: {why}; the report has the table only")
        print(f"written: {path.name}")
    else:
        print(f"written: {path.name}, the text of {writer.names(text)} passed the check on attempt {len(text.rejections) + 1}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
