"""Rebuild the daily dollar index from data/raw. Same input, same output, every run.

    python src/build_daily.py                  # write the files below and print the report
    python src/build_daily.py --update-report  # also put the report in docs/OPERATIONS.md ("Daily index")

Reads   data/raw/*.jsonl                 latest version of each post (newest fetched_at)
        data/ref/regime_events.csv       exchange regime events, kept by hand
        data/ref/published_rates.csv     rates quoted in the news, for comparison (optional)
Writes  data/ref/official_rates.csv      central bank rate per day: posted, carried or stale
        data/clean/daily.csv             one row per day, with status and flags
        data/logs/failure_log.csv        every rejected or flagged value: the check and why
        docs/data/, docs/api/v1/         the files of the public page and of its JSON API
        data/clean/status.json           time of this run, newest post per channel, last complete day,
                                         last day with a price (read by check_health.py)
                                         (it, meta.json and the API also carry the clock of the run)
Every limit is in config.yaml under `daily:`. data/raw is only read.

The checks, in order. 1-3 reject a value, 4-8 flag it and the day. A flagged value still counts,
except one outside the band (6): it is left out of every number of the day and only logged.
  1 grounding    the value is not in the text where the parser says it is
  2 hard_range   outside daily.hard_range
  3 kind         the post is not a market price post (news, official rate)
  4 official_near        within official_near_pct of the same day's official rate
  5 stale_date           the post carries a date more than stale_date_days from its own date
  6 band                 outside ±band_pct of the median of the last band_days daily rates
    level_shift          the second day in a row (with prices) with most values outside the band on
                         the same side: those values are kept as the new level, the band restarts
  7 big_move             more than big_move_pct from the last daily rate, and no other
                         independent source the same day agrees within agree_pct
  8 sources_disagree     the closes of two independent sources differ by more than agree_pct
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

import api
from fetch import ROOT
from normalize import normalize
from parse import OfficialRate, dates_in_text, parse_official, parse_post
from sample_for_labeling import load_posts

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
CHECKS = ("grounding", "hard_range", "kind", "official_near", "stale_date", "band", "level_shift", "big_move",
          "sources_disagree", "official")
DAILY_COLUMNS = ["date", "rate", "rate_open", "rate_min", "rate_max", "sources_independent", "quotes_count",
                 "cheque_rate", "official_base", "official_with_tax", "premium_pct", "premium_with_tax_pct",
                 "status", "flags", "raw_ids"]
OFFICIAL_COLUMNS = ["date", "official_buy", "official_sell", "official_base", "tax_pct", "official_with_tax",
                    "source", "tax_used_pct", "tax_from", "status"]
FAILURE_COLUMNS = ["date", "channel", "message_id", "value", "check", "reason"]
EVENT_COLUMNS = ["date", "event", "tax_pct", "devaluation_pct", "keyword", "source"]
STATUSES = ("confirmed", "ok", "flagged", "no_data")
REPORT_START, REPORT_END = "<!-- daily-report:start -->", "<!-- daily-report:end -->"


# --------------------------------------------------------------------------- #
# Settings


@dataclass(frozen=True)
class Settings:
    timezone: str = "Africa/Tripoli"
    hard_min: float = 3.0
    hard_max: float = 30.0
    official_carry_workdays: int = 3
    weekend: tuple[str, ...] = ("Friday", "Saturday")
    official_jump_pct: float = 5.0
    official_near_pct: float = 2.0
    stale_date_days: int = 1
    band_days: int = 7
    band_pct: float = 15.0
    big_move_pct: float = 5.0
    agree_pct: float = 2.0
    copy_minutes: int = 45
    # Pairs of channels with a window of their own: ((channel, channel) in alphabetical order, minutes).
    copy_minutes_by_pair: tuple[tuple[tuple[str, str], int], ...] = ((("dollar_ly", "lydollar"), 60),)
    # Level shift: a day with more than this share of its values outside the band on one side.
    level_shift_share: float = 0.5
    # A post whose text matches the pattern comes from that market, whatever channel posted it.
    source_markers: tuple[tuple[str, str], ...] = (("suqalmushir", r"سوق[_\s]المشير"),)


_PCT_KEYS = ("official_jump_pct", "official_near_pct", "band_pct", "big_move_pct", "agree_pct")
_INT_KEYS = {"official_carry_workdays": 0, "stale_date_days": 0, "band_days": 1, "copy_minutes": 0}


def _copy_pairs(value) -> tuple[tuple[tuple[str, str], int], ...]:
    """{"dollar_ly/lydollar": 60} -> ((("dollar_ly", "lydollar"), 60),). The order of the two names does not matter."""
    pairs: dict[tuple[str, str], int] = {}
    for name, minutes in value.items() if isinstance(value, dict) else [(None, None)]:
        pair = tuple(sorted(str(name).lower().split("/")))
        if len(set(pair)) != 2 or len(pair) != 2 or not all(pair) or pair in pairs or type(minutes) is not int or minutes < 0:
            raise ValueError("config: 'daily.copy_minutes_by_pair' must map two different channels, each pair once, "
                             "to whole minutes >= 0, like {dollar_ly/lydollar: 60}")
        pairs[pair] = minutes
    return tuple(sorted(pairs.items()))


def load_settings(path: Path) -> Settings:
    """`daily:` from config.yaml, every value checked. Missing keys keep the defaults."""
    with Path(path).open(encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}
    daily = cfg.get("daily") or {}
    if not isinstance(daily, dict):
        raise ValueError("config: 'daily' must be a mapping")
    known = {"hard_range", "weekend", "source_markers", "level_shift_share", "copy_minutes_by_pair", *_PCT_KEYS, *_INT_KEYS}
    unknown = set(daily) - known
    if unknown:
        raise ValueError(f"config: unknown daily setting(s): {', '.join(sorted(unknown))}")
    out: dict = {}
    tz = cfg.get("timezone", Settings.timezone)
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise ValueError(f"config: unknown timezone {tz!r}") from None
    out["timezone"] = tz
    if "hard_range" in daily:
        hr = daily["hard_range"]
        if (not isinstance(hr, list) or len(hr) != 2 or not all(isinstance(x, (int, float)) for x in hr)
                or not 0 < hr[0] < hr[1]):
            raise ValueError("config: 'daily.hard_range' must be [low, high] with 0 < low < high")
        out["hard_min"], out["hard_max"] = float(hr[0]), float(hr[1])
    for key in _PCT_KEYS:
        if key in daily:
            v = daily[key]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 100:
                raise ValueError(f"config: 'daily.{key}' must be a number between 0 and 100")
            out[key] = float(v)
    for key, low in _INT_KEYS.items():
        if key in daily:
            v = daily[key]
            if type(v) is not int or v < low:
                raise ValueError(f"config: 'daily.{key}' must be an integer >= {low}")
            out[key] = v
    if "copy_minutes_by_pair" in daily:
        out["copy_minutes_by_pair"] = _copy_pairs(daily["copy_minutes_by_pair"])
    if "level_shift_share" in daily:
        v = daily["level_shift_share"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < 1:
            raise ValueError("config: 'daily.level_shift_share' must be a number from 0 up to (not including) 1")
        out["level_shift_share"] = float(v)
    if "weekend" in daily:
        wk = daily["weekend"]
        if not isinstance(wk, list) or not all(d in WEEKDAYS for d in wk):
            raise ValueError(f"config: 'daily.weekend' must be a list of {', '.join(WEEKDAYS)}")
        out["weekend"] = tuple(wk)
    if "source_markers" in daily:
        sm = daily["source_markers"]
        if not isinstance(sm, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in sm.items()):
            raise ValueError("config: 'daily.source_markers' must map a source name to a pattern")
        for k, v in sm.items():
            try:
                re.compile(v)
            except re.error as exc:
                raise ValueError(f"config: 'daily.source_markers.{k}' is not a valid pattern ({exc})") from None
        out["source_markers"] = tuple(sm.items())
    return Settings(**out)


# --------------------------------------------------------------------------- #
# Regime events and published rates (data/ref, kept by hand)


@dataclass(frozen=True)
class RegimeEvent:
    date: str                       # YYYY-MM-DD, or YYYY-MM when only the month is known
    event: str
    tax_pct: float | None           # tax on selling foreign currency from this date on (0 = none)
    devaluation_pct: float | None   # how much the dinar lost, as reported
    keyword: str                    # pattern for the first news post about it in the archive
    source: str

    @property
    def full_date(self) -> date | None:
        return date.fromisoformat(self.date) if len(self.date) == 10 else None

    @property
    def period(self) -> tuple[date, date]:
        if self.full_date:
            return self.full_date, self.full_date
        first = date.fromisoformat(self.date + "-01")
        nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)
        return first, nxt - timedelta(days=1)


def _optional_float(text: str, what: str) -> float | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"{what} must be a number, got {text!r}") from None


def load_events(path: Path) -> list[RegimeEvent]:
    events = []
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != EVENT_COLUMNS:
            raise ValueError(f"{path}: columns must be {','.join(EVENT_COLUMNS)}")
        for n, row in enumerate(reader, 2):
            where = f"{path}:{n}"
            if not re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", row["date"] or ""):
                raise ValueError(f"{where}: date must be YYYY-MM-DD or YYYY-MM")
            try:
                date.fromisoformat(row["date"] if len(row["date"]) == 10 else row["date"] + "-01")
                if row["keyword"]:
                    re.compile(row["keyword"])
            except (ValueError, re.error) as exc:
                raise ValueError(f"{where}: {exc}") from None
            events.append(RegimeEvent(
                date=row["date"], event=row["event"],
                tax_pct=_optional_float(row["tax_pct"], f"{where}: tax_pct"),
                devaluation_pct=_optional_float(row["devaluation_pct"], f"{where}: devaluation_pct"),
                keyword=row["keyword"] or "", source=row["source"] or ""))
    return events


def load_published(path: Path) -> list[tuple[date, float, str]]:
    """(date, rate, source) quoted in the news. Missing file: nothing to compare."""
    if not Path(path).exists():
        return []
    out = []
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        for n, row in enumerate(csv.DictReader(fh), 2):
            try:
                out.append((date.fromisoformat(row["date"]), float(row["rate"]), row.get("source") or ""))
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"{path}:{n}: {exc}") from None
    return sorted(out)


# --------------------------------------------------------------------------- #
# Small pieces


def median(values: list[float]) -> float:
    return statistics.median(values)


def premium(rate: float, official: float) -> float:
    """How far the market rate is above the official one, in percent."""
    return round((rate / official - 1) * 100, 2)


def source_of(channel: str, text: str, markers: tuple[tuple[str, str], ...]) -> str:
    """The market a post reports on: a marker in the text wins over the channel that posted it."""
    normalized = normalize(text)
    for source, pattern in markers:
        if re.search(pattern, normalized):
            return source
    return channel


def _pct(a: float, b: float) -> float:
    return abs(a / b - 1) * 100


# --------------------------------------------------------------------------- #
# The checks. Each returns None (pass) or the reason.


def check_grounding(value: float, normalized: str, value_span: tuple[int, int]) -> str | None:
    start, end = value_span
    try:
        ok = 0 <= start < end <= len(normalized) and float(normalized[start:end]) == value
    except ValueError:
        ok = False
    return None if ok else f"value {value:g} not in the text at {start}-{end}"


def check_hard_range(value: float, settings: Settings) -> str | None:
    if settings.hard_min <= value <= settings.hard_max:
        return None
    return f"{value:g} outside {settings.hard_min:g}-{settings.hard_max:g}"


def check_tax(tax_pct: float | None) -> str | None:
    if tax_pct is None or 0 <= tax_pct <= 100:
        return None
    return f"tax {tax_pct:g}% outside 0-100: tax left out"


def check_official_jump(value: float, day: date, accepted: list[OfficialPost], events: list[RegimeEvent],
                        settings: Settings) -> str | None:
    """A rate far from the last accepted one is refused, unless it is the devaluation that a person wrote in
    regime_events.csv: the newest dated one up to this day, and the size it says."""
    if not accepted or _pct(value, accepted[-1].rate.base) <= settings.official_jump_pct:
        return None
    last = accepted[-1].rate.base
    listed = max((e for e in events if e.full_date and e.full_date <= day and e.devaluation_pct is not None),
                 key=lambda e: e.full_date, default=None)
    before = [p for p in accepted if listed and p.day < listed.full_date]
    if before and _pct(value, before[-1].rate.base / (1 - listed.devaluation_pct / 100)) <= settings.official_jump_pct:
        return None
    return (f"official rate {value:g} is {(value / last - 1) * 100:+.1f}% from the last one, {last:g} (limit "
            f"{settings.official_jump_pct:g}%), and no devaluation in regime_events.csv explains it")


def check_kind(kind: str) -> str | None:
    return None if kind == "price" else f"post kind is {kind}, not a market price"


def check_official_near(value: float, official: float | None, settings: Settings) -> str | None:
    if official is None or _pct(value, official) >= settings.official_near_pct:
        return None
    return (f"{value:g} is {_pct(value, official):.1f}% from the official rate {official:g} "
            f"(limit {settings.official_near_pct:g}%)")


def check_stale_date(text: str, day: date, settings: Settings) -> str | None:
    found = dates_in_text(text)
    if not found or any(abs((d - day).days) <= settings.stale_date_days for d in found):
        return None
    return f"date in the text {found[0].isoformat()} is {(found[0] - day).days:+d} days from the post date"


def check_band(value: float, history: list[float], settings: Settings) -> str | None:
    if not history:
        return None
    mid = median(history)
    if _pct(value, mid) <= settings.band_pct:
        return None
    return (f"{value:g} is {(value / mid - 1) * 100:+.1f}% from the rolling median {mid:g} "
            f"of the last {len(history)} days (limit ±{settings.band_pct:g}%)")


def level_shift_side(values: list[float], history: list[float], settings: Settings) -> int:
    """+1 or -1 if more than level_shift_share of the values are outside the band above (+1) or
    below (-1) the rolling median, else 0."""
    if not values or not history:
        return 0
    mid = median(history)
    for side in (1, -1):
        out = sum(1 for v in values if check_band(v, history, settings) and (v > mid) == (side > 0))
        if out > settings.level_shift_share * len(values):
            return side
    return 0


def check_big_move(value: float, previous: float | None, confirmed: bool, settings: Settings) -> str | None:
    if previous is None or confirmed or _pct(value, previous) <= settings.big_move_pct:
        return None
    return (f"{value:g} moved {(value / previous - 1) * 100:+.1f}% from the last daily rate {previous:g} "
            f"(limit {settings.big_move_pct:g}%), no other source confirms")


def check_sources(closes: dict[str, float], settings: Settings) -> str | None:
    if len(closes) < 2:
        return None
    low, high = min(closes.values()), max(closes.values())
    spread = (high / low - 1) * 100
    if spread <= settings.agree_pct:
        return None
    listed = ", ".join(f"{s} {v:g}" for s, v in sorted(closes.items()))
    return f"sources disagree by {spread:.1f}% (limit {settings.agree_pct:g}%): {listed}"


# --------------------------------------------------------------------------- #
# Build


@dataclass
class Quote:
    channel: str
    message_id: int
    time: datetime
    day: date
    value: float
    source: str
    text: str
    flags: list[tuple[str, str]] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.channel}:{self.message_id}"


@dataclass(frozen=True)
class OfficialPost:
    day: date
    time: datetime
    channel: str
    message_id: int
    rate: OfficialRate

    @property
    def key(self) -> str:
        return f"{self.channel}:{self.message_id}"


@dataclass(frozen=True)
class AcceptedPrice:
    """A price the index uses: a cash quote kept in its day, or a cheque that passed checks 1-3."""
    channel: str
    message_id: int
    time: datetime
    instrument: str  # "cash" or "cheque"
    value: float


@dataclass
class BuildResult:
    daily: list[dict]
    official: list[dict]
    failures: list[dict]
    official_posts: list[OfficialPost]
    accepted: list[AcceptedPrice] = field(default_factory=list)
    official_refused: dict | None = None  # the newest official rate refused for its jump, if no good one came after it


def _fmt(x: float | None, places: int = 4) -> str:
    return "" if x is None else f"{x:.{places}f}"


def _fmt_pct(x: float | None) -> str:
    return "" if x is None else f"{x:g}"


def _workday(d: date, settings: Settings) -> bool:
    return WEEKDAYS[d.weekday()] not in settings.weekend


def _days(first: date, last: date):
    d = first
    while d <= last:
        yield d
        d += timedelta(days=1)


def _tax_change_day(event: RegimeEvent, posts: list[OfficialPost]) -> date | None:
    """The day an event's tax_pct starts to apply.

    A tax-only event: its own date. An event that also changes the official rate (2026-01-18:
    devaluation and end of the tax): the first day on or after its date with an official post
    whose rate differs from the last one before the event, so the new tax never meets the old
    rate. None while that new rate is not posted yet (the old tax stays).
    """
    if event.devaluation_pct is None:
        return event.full_date
    before = [p for p in posts if p.day < event.full_date]
    old = before[-1].rate.base if before else None
    return next((p.day for p in posts if p.day >= event.full_date and p.rate.base != old), None)


def build_official(posts: list[OfficialPost], last_day: date, settings: Settings,
                   events: list[RegimeEvent]) -> list[dict]:
    """One row per day from the first official post to last_day.

    posted   an official post that day (the last one of the day)
    carried  no post: the last posted rate, for up to official_carry_workdays work days
    stale    older than that: the last rate is shown but should not be used

    Tax used for official_with_tax: the tax the post states; on days it states none, the
    last stated tax. A dated regime event with a tax_pct sets the tax from its date on;
    after it, a post that still states the tax from before the event is not followed.
    An event that also changes the official rate (a devaluation_pct) changes the tax on the
    day the new rate is first posted, so the rate and the tax always change together.
    """
    if not posts:
        return []
    by_day = {}
    for p in posts:  # sorted by time: the last post of the day wins
        by_day[p.day] = p
    first_day = posts[0].day
    tax_events = sorted((day, e.tax_pct) for e in events if e.full_date and e.tax_pct is not None
                        for day in [_tax_change_day(e, posts)] if day is not None)

    rows = []
    last: OfficialPost | None = None
    workdays_since = 0
    tax, mode, superseded = 0.0, "none", None  # mode: none / post / regime_events
    for e_day, e_tax in tax_events:
        if e_day < first_day:
            tax, mode, superseded = e_tax, "regime_events", tax
    for d in _days(first_day, last_day):
        for e_day, e_tax in tax_events:
            if e_day == d:
                tax, mode, superseded = e_tax, "regime_events", tax
        posted = by_day.get(d)
        stated = posted.rate.tax_pct if posted else None
        tax_from = "carried" if mode == "post" else mode
        if stated is not None and not (mode == "regime_events" and stated == superseded):
            tax, mode, superseded, tax_from = stated, "post", None, "post"
        if posted:
            last, workdays_since = posted, 0
        elif _workday(d, settings):
            workdays_since += 1
        status = "posted" if posted else "carried" if workdays_since <= settings.official_carry_workdays else "stale"
        rate = last.rate
        rows.append({
            "date": d.isoformat(),
            "official_buy": _fmt(rate.buy),
            "official_sell": _fmt(rate.sell),
            "official_base": _fmt(rate.base),
            "tax_pct": _fmt_pct(stated),
            "official_with_tax": _fmt(round(rate.base * (1 + tax / 100), 4)),
            "source": last.key,
            "tax_used_pct": _fmt_pct(tax),
            "tax_from": tax_from,
            "status": status,
        })
    return rows


def build(posts, settings: Settings, events: list[RegimeEvent]) -> BuildResult:
    tz = ZoneInfo(settings.timezone)
    posts = sorted(posts, key=lambda p: (p.date_utc, p.channel, p.message_id))
    if not posts:
        return BuildResult([], [], [], [])
    failures: list[tuple[tuple, dict]] = []

    def fail(day: date, when: datetime | None, channel: str, mid, value, check: str, reason: str) -> None:
        sort_key = (day, when or datetime.max.replace(tzinfo=timezone.utc), channel, str(mid), CHECKS.index(check))
        failures.append((sort_key, {"date": day.isoformat(), "channel": channel, "message_id": str(mid),
                                    "value": "" if value is None else str(value), "check": check,
                                    "reason": reason}))

    quotes: list[Quote] = []
    cheques: list[tuple[date, str, float]] = []
    accepted: list[AcceptedPrice] = []
    official_posts: list[OfficialPost] = []
    official_refused: dict | None = None
    for p in posts:
        day = p.date_utc.astimezone(tz).date()
        result = parse_post(p.text)
        if result.kind == "official":
            rate = parse_official(p.text)
            if rate is None:
                fail(day, p.date_utc, p.channel, p.message_id, None, "official", "no rate found in an official post")
            elif check_hard_range(rate.base, settings):
                fail(day, p.date_utc, p.channel, p.message_id, rate.base, "official",
                     f"official rate {check_hard_range(rate.base, settings)}")
            elif jump := check_official_jump(rate.base, day, official_posts, events, settings):
                fail(day, p.date_utc, p.channel, p.message_id, rate.base, "official", jump)
                official_refused = failures[-1][1]
            else:
                official_refused = None
                if reason := check_tax(rate.tax_pct):
                    fail(day, p.date_utc, p.channel, p.message_id, rate.tax_pct, "official", reason)
                    rate = replace(rate, tax_pct=None)
                if rate.buy is not None and (rate.buy > rate.base or check_hard_range(rate.buy, settings)):
                    fail(day, p.date_utc, p.channel, p.message_id, rate.buy, "official",
                         f"buy rate {rate.buy:g} not at or below the sell rate {rate.base:g}: buy left out")
                    rate = replace(rate, buy=None)
                official_posts.append(OfficialPost(day, p.date_utc, p.channel, p.message_id, rate))

        source = source_of(p.channel, result.normalized, settings.source_markers)
        if result.usd_cash is not None:
            price = result.usd_cash_price
            for check, reason in (
                ("grounding", check_grounding(price.value, result.normalized, price.value_span)),
                ("hard_range", check_hard_range(price.value, settings)),
                ("kind", check_kind(result.kind)),
            ):
                if reason:
                    fail(day, p.date_utc, p.channel, p.message_id, price.value, check, reason)
                    break
            else:
                quotes.append(Quote(p.channel, p.message_id, p.date_utc, day, price.value, source,
                                    result.normalized))
        if result.usd_cheque is not None:
            price = result.usd_cheque_price
            if (check_grounding(price.value, result.normalized, price.value_span) is None
                    and check_hard_range(price.value, settings) is None and result.kind == "price"):
                cheques.append((day, source, price.value))
                accepted.append(AcceptedPrice(p.channel, p.message_id, p.date_utc, "cheque", price.value))

    # The same value from another channel within the window of the two channels is a copy: same source.
    by_pair = {frozenset(pair): timedelta(minutes=minutes) for pair, minutes in settings.copy_minutes_by_pair}
    usual = timedelta(minutes=settings.copy_minutes)
    longest = max([usual, *by_pair.values()])
    for i, q in enumerate(quotes):
        for j in range(i - 1, -1, -1):
            earlier = quotes[j]
            gap = q.time - earlier.time
            if gap > longest:
                break
            if (earlier.channel != q.channel and earlier.value == q.value
                    and gap <= by_pair.get(frozenset((earlier.channel, q.channel)), usual)):
                q.source = earlier.source
                break

    first_day = posts[0].date_utc.astimezone(tz).date()
    last_day = posts[-1].date_utc.astimezone(tz).date()
    official_rows = build_official(official_posts, last_day, settings, events)
    official_by_day = {r["date"]: r for r in official_rows}
    quotes_by_day: dict[date, list[Quote]] = defaultdict(list)
    for q in quotes:
        quotes_by_day[q.day].append(q)
    cheques_by_day: dict[date, dict[str, float]] = defaultdict(dict)
    for day, source, value in cheques:  # in time order: the last cheque of a source wins
        cheques_by_day[day][source] = value

    daily = []
    history: list[float] = []
    pending_side = 0  # side of the last day with prices, if it was mostly outside the band
    for d in _days(first_day, last_day):
        off = official_by_day.get(d.isoformat())
        fresh = off is not None and off["status"] != "stale"
        base = float(off["official_base"]) if fresh else None
        with_tax = float(off["official_with_tax"]) if fresh else None
        day_quotes = quotes_by_day.get(d, [])
        previous = history[-1] if history else None
        recent = history[-settings.band_days:]
        # A value outside the band is left out of every number of the day (it cannot confirm
        # another value either). It stays in the failure log and still flags the day.
        band_reasons = [check_band(q.value, recent, settings) for q in day_quotes]
        # Level shift: the second day in a row (days with no price do not break the row) with most
        # values outside the band on the same side. Those values are kept, flagged level_shift, and
        # the band starts again from this day, so the index follows the new level.
        side = level_shift_side([q.value for q in day_quotes], recent, settings)
        shifted = side != 0 and side == pending_side
        if day_quotes:
            pending_side = 0 if shifted else side
        mid = median(recent) if recent else None
        band_checks = [
            ("level_shift", f"{band}; the second day in a row mostly outside the band on this side: "
                            f"taken as the new level")
            if band and shifted and (q.value > mid) == (side > 0) else ("band", band)
            for q, band in zip(day_quotes, band_reasons, strict=True)
        ]
        kept = [q for q, (check, reason) in zip(day_quotes, band_checks, strict=True) if check == "level_shift" or reason is None]
        for q, band_check in zip(day_quotes, band_checks, strict=True):
            confirmed = any(o.source != q.source and _pct(o.value, q.value) <= settings.agree_pct
                            for o in kept)
            for check, reason in (
                ("official_near", check_official_near(q.value, base, settings)),
                ("stale_date", check_stale_date(q.text, d, settings)),
                band_check,
                ("big_move", check_big_move(q.value, previous, confirmed, settings)),
            ):
                if reason:
                    q.flags.append((check, reason))
                    fail(d, q.time, q.channel, q.message_id, q.value, check, reason)

        cheque_closes = cheques_by_day.get(d, {})
        row = {c: "" for c in DAILY_COLUMNS}
        row.update({
            "date": d.isoformat(),
            "sources_independent": "0", "quotes_count": "0",
            "cheque_rate": _fmt(round(median(list(cheque_closes.values())), 4) if cheque_closes else None),
            "official_base": _fmt(base), "official_with_tax": _fmt(with_tax),
            "status": "no_data",
        })
        # Any flagged value flags the day, not only the closes; one left out of the day does too.
        flags = {check for q in day_quotes for check, _ in q.flags}
        accepted += [AcceptedPrice(q.channel, q.message_id, q.time, "cash", q.value) for q in kept]
        closes: dict[str, Quote] = {}
        if kept:
            for q in kept:  # time order: the last quote of a source is its close
                closes[q.source] = q
            rate = round(median([q.value for q in closes.values()]), 4)
            disagree = check_sources({s: q.value for s, q in closes.items()}, settings)
            if disagree:
                flags.add("sources_disagree")
                fail(d, None, "", "", rate, "sources_disagree", disagree)
            values = [q.value for q in kept]
            row.update({
                "rate": _fmt(rate), "rate_open": _fmt(values[0]),
                "rate_min": _fmt(min(values)), "rate_max": _fmt(max(values)),
                "sources_independent": str(len(closes)), "quotes_count": str(len(kept)),
                "premium_pct": _fmt(premium(rate, base), 2) if base else "",
                "premium_with_tax_pct": _fmt(premium(rate, with_tax), 2) if with_tax else "",
                "raw_ids": ";".join(q.key for q in kept),
            })
            # After a level shift the band starts again from the new level.
            history = [rate] if shifted else history + [rate]
        if day_quotes:  # a day whose every value fell outside the band is flagged, with no number
            row.update({
                "status": "flagged" if flags else "confirmed" if len(closes) >= 2 else "ok",
                "flags": ";".join(c for c in CHECKS if c in flags),
            })
        daily.append(row)

    failures.sort(key=lambda item: item[0])
    accepted.sort(key=lambda a: (a.time, a.channel, a.message_id, a.instrument))
    return BuildResult(daily, official_rows, [row for _, row in failures], official_posts, accepted,
                       official_refused)


# --------------------------------------------------------------------------- #
# Regime events against the archive


def verify_events(events: list[RegimeEvent], official_posts: list[OfficialPost], posts, settings: Settings) -> list[str]:
    """One line per event: what the archive's official posts and news say about it."""
    tz = ZoneInfo(settings.timezone)
    posts = sorted(posts, key=lambda p: (p.date_utc, p.channel, p.message_id))
    lines = []
    for e in events:
        start, end = e.period
        parts = []
        if e.tax_pct:
            stated = [op for op in official_posts if op.rate.tax_pct == e.tax_pct]
            if stated:
                first, last = stated[0], stated[-1]
                note = ""
                if not start <= first.day <= end:
                    note = f" (list says {e.date}: {(first.day - start).days:+d} days)"
                parts.append(f"first official post with {e.tax_pct:g}% tax {first.day} ({first.key}){note}, "
                             f"last {last.day} ({last.key})")
            else:
                parts.append(f"no official post states {e.tax_pct:g}% tax")
        elif e.tax_pct == 0:
            taxed = [op for op in official_posts if op.rate.tax_pct]
            after = [op for op in taxed if op.day >= start]
            if after:
                parts.append(f"official posts still state a tax after it: until {after[-1].day} "
                             f"({after[-1].rate.tax_pct:g}%, {after[-1].key}), {len(after)} posts")
            elif taxed:
                parts.append(f"last official post with a tax {taxed[-1].day} ({taxed[-1].key})")
        if e.devaluation_pct is not None:
            before = [op for op in official_posts if op.day < start]
            on = [op for op in official_posts if op.day >= start]
            if before and on:
                old, new = before[-1], on[0]
                change = (old.rate.base / new.rate.base - 1) * 100
                parts.append(f"official rate {old.rate.base:g} ({old.day}) -> {new.rate.base:g} ({new.day}): "
                             f"dinar {change:+.1f}% (list says {e.devaluation_pct:g}%)")
            else:
                parts.append("no official posts on both sides of the date")
        if e.keyword:
            rx = re.compile(e.keyword)
            lo, hi = start - timedelta(days=30), end + timedelta(days=30)
            hit = next((p for p in posts if lo <= p.date_utc.astimezone(tz).date() <= hi
                        and rx.search(normalize(p.text))), None)
            if hit:
                hit_day = hit.date_utc.astimezone(tz).date()
                parts.append(f"first news post {hit_day} ({hit.channel}:{hit.message_id})")
            else:
                parts.append("no news post found within 30 days")
        lines.append(f"{e.date} {e.event}: " + ("; ".join(parts) if parts else "nothing to check"))
    return lines


# --------------------------------------------------------------------------- #
# Report


def report(result: BuildResult, event_lines: list[str], published: list[tuple[date, float, str]]) -> str:
    out = []
    by_year: dict[str, Counter] = defaultdict(Counter)
    for r in result.daily:
        by_year[r["date"][:4]][r["status"]] += 1
    out += ["### Days by status", "", "| year | days | " + " | ".join(STATUSES) + " |",
            "|---|---:|" + "---:|" * len(STATUSES)]
    total: Counter = Counter()
    for year in sorted(by_year):
        c = by_year[year]
        total.update(c)
        out.append(f"| {year} | {sum(c.values())} | " + " | ".join(str(c[s]) for s in STATUSES) + " |")
    out.append(f"| all | {sum(total.values())} | " + " | ".join(str(total[s]) for s in STATUSES) + " |")

    checks = Counter(f["check"] for f in result.failures)
    rejecting = {"grounding", "hard_range", "kind", "official"}
    out += ["", "### Rejected and flagged values (data/logs/failure_log.csv)", "",
            "| check | effect | count |", "|---|---|---:|"]
    for check, n in sorted(checks.items(), key=lambda kv: (-kv[1], kv[0])):
        effect = ("rejected" if check in rejecting else "flags the day" if check == "sources_disagree"
                  else "flagged, left out of the day" if check == "band"
                  else "flagged, taken as the new level" if check == "level_shift" else "flagged")
        out.append(f"| {check} | {effect} | {n} |")

    status = Counter(r["status"] for r in result.official)
    out += ["", "### Official rate days (data/ref/official_rates.csv)", "",
            f"posted {status['posted']}, carried {status['carried']}, stale {status['stale']}."]

    if published:
        rows = {r["date"]: r for r in result.daily}
        out += ["", "### Compared with rates quoted in the news (external, may differ a little)", "",
                "| date | news | ours | difference | status | sources |", "|---|---:|---:|---:|---|---:|"]
        for d, rate, _ in published:
            r = rows.get(d.isoformat())
            if r is None or not r["rate"]:
                out.append(f"| {d} | {rate:g} | — | — | {r['status'] if r else 'outside the archive'} | — |")
                continue
            ours = float(r["rate"])
            out.append(f"| {d} | {rate:g} | {ours:.4f} | {(ours / rate - 1) * 100:+.1f}% | {r['status']} | "
                       f"{r['sources_independent']} |")

    flagged = [r for r in result.daily if r["status"] == "flagged"]
    if flagged:
        picks = sorted({(i * (len(flagged) - 1)) // 4 for i in range(5)}) if len(flagged) > 1 else [0]
        reasons: dict[str, list[str]] = defaultdict(list)
        for f in result.failures:
            reasons[f["date"]].append(f"{f['check']}: {f['reason']}")
        out += ["", "### Five flagged days", "", "| date | rate | flags | why |", "|---|---:|---|---|"]
        for i in picks:
            r = flagged[i]
            why = "; ".join(x for x in reasons[r["date"]] if x.split(":")[0] in r["flags"].split(";"))
            out.append(f"| {r['date']} | {r['rate']} | {r['flags']} | {why.replace('|', '/')[:220]} |")

    out += ["", "### Regime events (data/ref/regime_events.csv) against the archive", ""]
    out += [f"- {line}" for line in event_lines] or ["- no events listed"]
    return "\n".join(out)


def build_status(posts, daily: list[dict], now: datetime, settings: Settings,
                 official_refused: dict | None = None) -> dict:
    """data/clean/status.json: when this ran, the newest post per channel, the last complete day."""
    newest: dict[str, object] = {}
    for p in posts:
        best = newest.get(p.channel)
        if best is None or (p.date_utc, p.message_id) > (best.date_utc, best.message_id):
            newest[p.channel] = p
    complete = complete_days(daily, now, settings)
    last = complete[-1] if complete else None
    # Today counts here: check_health.py fails when this is too old (posts arrive, no price is read).
    priced = next((r for r in reversed(daily) if r["rate"]), None)
    return {
        "last_run_utc": _utc_text(now),
        "channels": {ch: {"last_message_id": p.message_id, "last_message_utc": _utc_text(p.date_utc)}
                     for ch, p in sorted(newest.items())},
        "last_complete_day": None if last is None else
        {"date": last["date"], "status": last["status"], "rate": last["rate"], "flags": last["flags"]},
        "last_price_day": None if priced is None else
        {"date": priced["date"], "status": priced["status"], "rate": priced["rate"]},
        # check_health.py fails on it: a typing mistake, or a devaluation that a person must write down.
        "official_refused": official_refused,
    }


# --------------------------------------------------------------------------- #
# Data for the public page (docs/data)

PAGE_DAY_FIELDS = ("date", "rate", "cheque_rate", "official_base", "premium_pct", "status")


def _num(text: str) -> float | None:
    return float(text) if text else None


def complete_days(daily: list[dict], now: datetime, settings: Settings) -> list[dict]:
    """Rows of days that are over (before today in Tripoli). Today's rate still moves."""
    today = now.astimezone(ZoneInfo(settings.timezone)).date().isoformat()
    return [r for r in daily if r["date"] < today]


AUDITS = (ROOT / "data" / "ref" / "audit.csv", ROOT / "data" / "ref" / "audit_2.csv")
# How many the author checked without help. The second audit says it in its notes ("AI ..."); the first does not, so
# this is the author's own count.
BY_HAND = {AUDITS[0]: 11}


def load_audits(paths: Iterable[Path]) -> dict | None:
    """The audits of random prices, counted together and one by one ("rounds"), or None if there is none yet."""
    from import_audit import wilson
    rounds, seen = [], set()
    for path in map(Path, paths):
        try:
            with path.open(encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
        except FileNotFoundError:
            continue
        if not rows:
            continue
        for r in rows:
            price = f"{r['channel']}/{r['message_id']} {r['field']}"
            if price in seen:
                raise ValueError(f"{path}: the price {price} was audited twice")
            seen.add(price)
        by_hand = BY_HAND.get(path, sum(not r["notes"].startswith("AI") for r in rows))
        rounds.append({"correct": sum(r["correct"] == "yes" for r in rows), "total": len(rows),
                       "by_hand": by_hand, "with_ai": len(rows) - by_hand,
                       "cheque": sum(r["field"] == "cheque" for r in rows),
                       "dollar_ly": sum(r["channel"] == "dollar_ly" for r in rows)})
    if not rounds:
        return None
    correct, total = (sum(r[name] for r in rounds) for name in ("correct", "total"))
    low, high = wilson(correct, total)
    return {"correct": correct, "total": total, "wilson_low": round(low, 4), "wilson_high": round(high, 4), "rounds": rounds}


def page_data(daily: list[dict], now: datetime, settings: Settings, events: list[RegimeEvent],
              published: list[tuple[date, float, str]], audit: dict | None) -> tuple[list[dict], dict]:
    """(daily.json, meta.json) for docs/data: complete days only."""
    days = complete_days(daily, now, settings)
    page_days = [{f: (r[f] if f in ("date", "status") else _num(r[f])) for f in PAGE_DAY_FIELDS} for r in days]
    last = next((r for r in reversed(days) if r["status"] != "no_data"), None)
    counts = Counter(r["status"] for r in days)
    by_date = {r["date"]: r for r in days}
    compared = []
    for d, rate, _ in published:
        r = by_date.get(d.isoformat())
        ours = _num(r["rate"]) if r else None
        compared.append({"date": d.isoformat(), "news": rate, "ours": ours,
                         "diff_pct": round((ours / rate - 1) * 100, 2) if ours else None,
                         "status": r["status"] if r else None})
    meta = {
        "last_run_utc": _utc_text(now),
        "first_day": days[0]["date"] if days else None,
        "last_complete_day": None if last is None else {
            "date": last["date"], "rate": _num(last["rate"]), "status": last["status"],
            "flags": last["flags"], "sources_independent": int(last["sources_independent"]),
            "official_base": _num(last["official_base"]), "official_with_tax": _num(last["official_with_tax"]),
            "premium_pct": _num(last["premium_pct"]), "premium_with_tax_pct": _num(last["premium_with_tax_pct"]),
        },
        "status_counts": {s: counts[s] for s in STATUSES},
        "audit": audit,
        "published": compared,
        "regime_events": [{"date": e.date, "event": e.event, "tax_pct": e.tax_pct,
                           "devaluation_pct": e.devaluation_pct} for e in events],
    }
    return page_days, meta


def page_json(days: list[dict]) -> str:
    """One day per line, so a new day is a one-line diff."""
    return "[\n" + ",\n".join(json.dumps(d, ensure_ascii=False, allow_nan=False) for d in days) + "\n]\n"


def _utc_text(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def update_report(path: Path, text: str) -> None:
    content = Path(path).read_text(encoding="utf-8")
    start, end = content.find(REPORT_START), content.find(REPORT_END)
    if start < 0 or end < start:
        raise ValueError(f"{path}: no {REPORT_START} ... {REPORT_END} markers")
    new = content[:start + len(REPORT_START)] + "\n" + text + "\n" + content[end:]
    _atomic_write(Path(path), new)


# --------------------------------------------------------------------------- #
# Files


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    import io
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    _atomic_write(Path(path), buf.getvalue())


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data",
                        help="where ref/, clean/ and logs/ live")
    parser.add_argument("--report-file", type=Path, default=ROOT / "docs" / "OPERATIONS.md")
    parser.add_argument("--update-report", action="store_true",
                        help="put the report between the daily-report markers of --report-file")
    parser.add_argument("--docs-dir", type=Path, default=None,
                        help="where the page's daily.json, meta.json and daily.csv go (default: docs/data next to --data-dir); "
                             "the JSON API goes to api/v1 next to it")
    parser.add_argument("--audit", type=Path, nargs="+", default=AUDITS, help="the audits, counted together on the page")
    parser.add_argument("--now", type=datetime.fromisoformat, default=None,
                        help="time of this run for status.json, ISO with a timezone (default: the clock)")
    args = parser.parse_args(argv)
    docs = args.docs_dir or args.data_dir.parent / "docs" / "data"
    now = args.now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        print("ERROR: --now needs a timezone, like 2026-12-09T08:17:00+00:00", file=sys.stderr)
        return 2
    ref = args.data_dir / "ref"
    try:
        settings = load_settings(args.config)
        events = load_events(ref / "regime_events.csv")
        published = load_published(ref / "published_rates.csv")
        posts = load_posts(args.raw_dir, datetime.max.replace(tzinfo=timezone.utc))
        audit = load_audits(args.audit)
    except (ValueError, OSError, KeyError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    result = build(posts.values(), settings, events)
    event_lines = verify_events(events, result.official_posts, posts.values(), settings)
    write_csv(ref / "official_rates.csv", OFFICIAL_COLUMNS, result.official)
    write_csv(args.data_dir / "clean" / "daily.csv", DAILY_COLUMNS, result.daily)
    write_csv(args.data_dir / "logs" / "failure_log.csv", FAILURE_COLUMNS, result.failures)
    status = build_status(posts.values(), result.daily, now, settings, result.official_refused)
    _atomic_write(args.data_dir / "clean" / "status.json", json.dumps(status, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    write_csv(docs / "daily.csv", DAILY_COLUMNS, result.daily)  # the page's download: same file, from its own site
    complete = complete_days(result.daily, now, settings)
    latest = api.latest_json(complete, _utc_text(now))
    if latest is not None:
        _atomic_write(docs.parent / "api" / "v1" / "latest.json", latest)
    _atomic_write(docs.parent / "api" / "v1" / "history.json", api.history_json(complete, _utc_text(now)))
    page_days, meta = page_data(result.daily, now, settings, events, published, audit)
    _atomic_write(docs / "daily.json", page_json(page_days))
    _atomic_write(docs / "meta.json", json.dumps(meta, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    text = report(result, event_lines, published)
    print(text)
    if args.update_report:
        try:
            update_report(args.report_file, text)
        except (ValueError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
