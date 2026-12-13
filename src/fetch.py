"""Fetch the latest public posts of Telegram channels and append them, raw, to data/raw/.

Reads only the first page of https://t.me/s/<channel> (the ~20 most recent posts).
Every post is stored, with or without a price in it. The only change made to the text
is masking phone numbers and @usernames (also in the name a post was forwarded from). Existing lines are never modified or deleted.

Usage:
    python src/fetch.py [--config config.yaml] [--raw-dir data/raw]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, NamedTuple
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests
import yaml
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = (
    "lyd-parallel-index/0.1 (open-source archiver of public Telegram channel previews; "
    "1 request per channel per run)"
)
# (connect, read) seconds.
TIMEOUT = (10, 30)
MASK = "[masked]"

# --------------------------------------------------------------------------- masking

# Bump this whenever MASK, _PHONE_ALTERNATIVES, PHONE_RE, USERNAME_RE or TELEGRAM_LINK_RE change in a way
# that can change masked output. It is stored on every line so a re-masked post is not
# mistaken for an edit (see RawStore.classify).
MASK_VERSION = 3

# \d is any digit, Arabic-Indic (٠-٩) and Persian (۰-۹) too; a digit that must be a certain one is listed in the three.
_0, _1, _2, _8, _9 = "[0٠۰]", "[1١۱]", "[2٢۲]", "[8٨۸]", "[9٩۹]"
_SEP = r"[ \-./]?"
_INTERNATIONAL = rf"(?:\+|{_0}{_0})"

_PHONE_ALTERNATIVES = [
    # Libyan number, international form: +218 / 00218 / 218 + 9 digits
    # e.g. +218 91 000 0000, 00218910000000, wa.me/218910000000, +218 (91) 000.0000
    rf"{_INTERNATIONAL}?{_2}{_1}{_8}{_SEP}(?:\(\d{{2}}\)|\d{{2}}){_SEP}\d{{3}}{_SEP}\d{{4}}",
    # Libyan number, local form: 0 + 9 digits (mobile 09x, landline 021, 061, ...)
    # e.g. 0910000000, 091-0000000, 021 3334444, 091.000.0000, (091)0000000, ٠٩١٠٠٠٠٠٠٠
    rf"(?:\({_0}\d{{2}}\)|{_0}\d{{2}}){_SEP}\d{{3}}{_SEP}\d{{4}}",
    # Libyan mobile with its digits in other groups, e.g. 091 00 00 000
    rf"(?:\({_0}{_9}\d\)|{_0}{_9}\d)(?:{_SEP}\d){{7}}",
    # Any other international number written with + or 00, e.g. +44 20 7946 0958
    rf"{_INTERNATIONAL}[1-9١-٩۱-۹]\d{{0,2}}{_SEP}\d{{2,4}}{_SEP}\d{{3,4}}{_SEP}\d{{3,4}}",
]
# Not preceded by a digit or decimal mark (so prices like 10.13 or 3,794.51 never match),
# not followed by a digit (so we never cut a longer number in half).
PHONE_RE = re.compile(r"(?<![\d.,])(?:" + "|".join(_PHONE_ALTERNATIVES) + r")(?!\d)")

# Telegram usernames: 4-32 chars, start with a letter, then letters/digits/underscore.
# The ASCII-only look-behind skips e-mail addresses (name@example.com) but still masks
# "و@user", where the Arabic "و" (and) is glued to the handle.
USERNAME_RE = re.compile(r"(?<![A-Za-z0-9_@.])@[A-Za-z][A-Za-z0-9_]{3,31}(?![A-Za-z0-9_])")

# The name in a Telegram link (t.me/name, t.me/s/name, telegram.me/name) or the code of an invitation (t.me/+code,
# t.me/joinchat/code). Only in the text of posts: the addresses this script fetches never pass through here.
TELEGRAM_LINK_RE = re.compile(r"(?<![A-Za-z0-9_-])((?:t|telegram)\.me/)(?:s/|joinchat/)?\+?[A-Za-z0-9_-]+", re.IGNORECASE)


def mask_text(text: str) -> str:
    """Replace phone numbers, @usernames and the names in Telegram links with [masked]. Nothing else is touched."""
    text = PHONE_RE.sub(MASK, text)
    text = USERNAME_RE.sub(MASK, text)
    return TELEGRAM_LINK_RE.sub(rf"\g<1>{MASK}", text)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- parsing


def _extract_text(text_div) -> str:
    """Visible text of a message, <br> -> \\n, emoji kept as characters."""
    if text_div is None:
        return ""
    for br in text_div.find_all("br"):
        br.replace_with("\n")
    # No separator: emoji are wrapped in <i class="emoji"><b>X</b></i> and a separator
    # would break the line around every emoji.
    return text_div.get_text()


def _extract_forwarded_from(bubble) -> str | None:
    fwd = bubble.find(class_="tgme_widget_message_forwarded_from")
    if fwd is None:
        return None
    name = fwd.find(class_="tgme_widget_message_forwarded_from_name")
    value = (name or fwd).get_text(" ", strip=True)
    if name is None:
        value = re.sub(r"^Forwarded from\s*", "", value)
    return mask_text(value) or None


def _is_tg_edited(node) -> bool:
    """True if Telegram shows its own "edited" label next to the post time."""
    meta = node.select_one(".tgme_widget_message_meta")
    if meta is None:
        return False
    # The label is a bare text node inside the meta span: <span class="..._meta">edited <a>..time..</a></span>
    return any("edited" in s.casefold() for s in meta.find_all(string=True, recursive=False))


def parse_channel_page(html: str, channel: str) -> list[dict]:
    """Parse a t.me/s/<channel> page into message dicts.

    Returned keys: channel, message_id, message_date_utc, text_raw (masked), has_photo,
    forwarded_from, content_hash (of the masked text), mask_version, tg_edited.
    """
    soup = BeautifulSoup(html, "html.parser")
    messages: dict[int, dict] = {}
    for node in soup.select("div.tgme_widget_message[data-post]"):
        post = node.get("data-post", "")
        post_channel, _, post_id = post.rpartition("/")
        if post_channel.casefold() != channel.casefold() or not post_id.isdigit():
            warn(f"{channel}: skipping post with unexpected data-post={post!r}")
            continue

        time_tag = node.select_one(".tgme_widget_message_date time[datetime]")
        try:
            posted = datetime.fromisoformat(time_tag["datetime"]) if time_tag else None
        except ValueError:
            posted = None
        if posted is None or posted.tzinfo is None:
            warn(f"{channel}/{post_id}: no usable date, skipped")
            continue

        bubble = node.select_one(".tgme_widget_message_bubble") or node
        # Direct child only: a reply quote contains its own nested .tgme_widget_message_text.
        text_div = bubble.find("div", class_="tgme_widget_message_text", recursive=False)

        text_raw = mask_text(_extract_text(text_div))
        message_id = int(post_id)
        messages[message_id] = {
            "channel": channel,
            "message_id": message_id,
            "message_date_utc": posted.astimezone(timezone.utc).isoformat(),
            "text_raw": text_raw,
            "has_photo": node.select_one(".tgme_widget_message_photo_wrap") is not None,
            "forwarded_from": _extract_forwarded_from(bubble),
            # Hash of the MASKED text: a hash of the original would let anyone recover a
            # masked phone number by brute force. mask_version explains rule changes.
            "content_hash": sha256_text(text_raw),
            "mask_version": MASK_VERSION,
            "tg_edited": _is_tg_edited(node),
        }
    return [messages[k] for k in sorted(messages)]


def build_record(message: dict, fetched_at: str, is_edited: bool) -> dict:
    """Final JSONL record, keys in the documented order."""
    return {
        "channel": message["channel"],
        "message_id": message["message_id"],
        "message_date_utc": message["message_date_utc"],
        "text_raw": message["text_raw"],
        "has_photo": message["has_photo"],
        "forwarded_from": message["forwarded_from"],
        "content_hash": message["content_hash"],
        "mask_version": message["mask_version"],
        "is_edited": is_edited,
        "tg_edited": message["tg_edited"],
        "fetched_at": fetched_at,
    }


# --------------------------------------------------------------------------- storage


class CorruptRawFileError(RuntimeError):
    pass


class _Stored(NamedTuple):
    stamp: tuple[str, int]  # (fetched_at, load order): the larger stamp is the later version
    content_hash: str
    mask_version: int


class RawStore:
    """Append-only JSONL store, one file per day (message date in the local timezone)."""

    def __init__(self, raw_dir: Path, tz_name: str):
        self.raw_dir = Path(raw_dir)
        self.tz = ZoneInfo(tz_name)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        # (channel, message_id) -> the LATEST stored version of that post
        self._latest: dict[tuple[str, int], _Stored] = {}
        self._order = 0
        self._load_index()

    def _remember(self, key: tuple[str, int], fetched_at: str, content_hash: str, mask_version: int) -> None:
        self._order += 1
        stored = _Stored((fetched_at, self._order), content_hash, mask_version)
        current = self._latest.get(key)
        if current is None or stored.stamp >= current.stamp:
            self._latest[key] = stored

    def _load_index(self) -> None:
        for path in sorted(self.raw_dir.glob("*.jsonl")):
            with path.open(encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, 1):
                    if not line.strip():
                        continue
                    try:
                        rec = json.loads(line)
                        key = (rec["channel"], int(rec["message_id"]))
                        content_hash = rec["content_hash"]
                        fetched_at = rec["fetched_at"]
                        mask_version = rec["mask_version"]
                        if not isinstance(content_hash, str) or not isinstance(fetched_at, str):
                            raise TypeError("content_hash and fetched_at must be strings")
                        if type(mask_version) is not int:
                            raise TypeError("mask_version must be an integer")
                    except (ValueError, KeyError, TypeError) as exc:
                        # Never "repair" a raw file automatically: stop and let a human look.
                        raise CorruptRawFileError(
                            f"{path}:{lineno} is not a valid raw record ({exc}). "
                            "Raw files are never edited by this script; fix it by hand."
                        ) from exc
                    # Latest = newest fetched_at; for equal fetched_at, the later line wins.
                    self._remember(key, fetched_at, content_hash, mask_version)

    def local_date(self, message_date_utc: str) -> date:
        return datetime.fromisoformat(message_date_utc).astimezone(self.tz).date()

    def file_for(self, message_date_utc: str) -> Path:
        return self.raw_dir / f"{self.local_date(message_date_utc).isoformat()}.jsonl"

    def _ids(self, channel: str) -> list[int]:
        return [message_id for (ch, message_id) in self._latest if ch == channel]

    def oldest_message_id(self, channel: str) -> int | None:
        """Smallest message_id stored for `channel` (where a backfill resumes), or None."""
        ids = self._ids(channel)
        return min(ids) if ids else None

    def newest_message_id(self, channel: str) -> int | None:
        """Largest message_id stored for `channel` (where a catch-up must reach), or None."""
        ids = self._ids(channel)
        return max(ids) if ids else None

    def classify(self, message: dict) -> str:
        """Compare a fetched post with the LATEST stored version of the same post.

        'new'      never stored.
        'skipped'  same content_hash as the latest version.
        'edited'   different hash, same mask_version: the author changed the text
                   (A -> B -> A stores A again, so the latest line is the current text).
        'remasked' different hash AND different mask_version: the masking rules changed,
                   so the line is re-stored with is_edited=false.
        """
        latest = self._latest.get((message["channel"], message["message_id"]))
        if latest is None:
            return "new"
        if message["content_hash"] == latest.content_hash:
            return "skipped"
        return "edited" if message["mask_version"] == latest.mask_version else "remasked"

    def add(self, messages: list[dict], fetched_at: str) -> "ChannelSummary":
        summary = ChannelSummary(fetched=len(messages))
        to_write: dict[Path, list[dict]] = {}
        for msg in messages:
            status = self.classify(msg)
            if status == "skipped":
                summary.skipped += 1
                continue
            record = build_record(msg, fetched_at, is_edited=(status == "edited"))
            if status == "new":
                summary.new += 1
            elif status == "edited":
                summary.edited += 1
            else:
                summary.remasked += 1
            to_write.setdefault(self.file_for(record["message_date_utc"]), []).append(record)
            self._remember(
                (record["channel"], record["message_id"]), fetched_at, record["content_hash"], record["mask_version"]
            )

        for path, records in sorted(to_write.items()):
            self._append(path, records)
            summary.files.append(path.name)
        return summary

    @staticmethod
    def _append(path: Path, records: list[dict]) -> None:
        # If a file somehow lacks a final newline, add one so we never glue two records
        # together. Existing content is not changed.
        needs_newline = False
        if path.exists() and path.stat().st_size > 0:
            with path.open("rb") as fh:
                fh.seek(-1, os.SEEK_END)
                needs_newline = fh.read(1) != b"\n"
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            if needs_newline:
                fh.write("\n")
            for rec in records:
                fh.write(json.dumps(rec, ensure_ascii=False, allow_nan=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())


@dataclass
class ChannelSummary:
    fetched: int = 0
    new: int = 0
    edited: int = 0
    remasked: int = 0
    skipped: int = 0
    files: list[str] = field(default_factory=list)
    error: str | None = None
    catchup_pages: int = 0
    # True: the pages fetched reach the newest stored post; False: they do not (gap left);
    # None: nothing was stored for the channel before this run, so there is no gap to close.
    gap_closed: bool | None = None
    gap_note: str = ""

    def absorb(self, other: "ChannelSummary") -> None:
        """Add the counts of another store.add() result (one more page) to this one."""
        self.fetched += other.fetched
        self.new += other.new
        self.edited += other.edited
        self.remasked += other.remasked
        self.skipped += other.skipped
        self.files = sorted(set(self.files) | set(other.files))


# --------------------------------------------------------------------------- network


class PoliteFetcher:
    """requests.Session wrapper that waits `delay` seconds between any two requests."""

    def __init__(self, delay: float, session: requests.Session | None = None):
        self.delay = delay
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        # Telegram localises page labels; pin English so the "edited" marker is stable.
        self.session.headers["Accept-Language"] = "en"
        self._last: float | None = None

    def get(self, url: str) -> requests.Response:
        if self._last is not None:
            wait = self.delay - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
        try:
            return self.session.get(url, timeout=TIMEOUT, allow_redirects=True)
        finally:
            self._last = time.monotonic()


def fetch_channel(fetcher: PoliteFetcher, channel: str, base_urls: list[str]) -> tuple[list[dict], str | None]:
    """Try each base URL once, in order. Returns (messages, error); error is None on success."""
    errors = []
    for base in base_urls:
        url = base + channel
        try:
            resp = fetcher.get(url)
        except requests.RequestException as exc:
            errors.append(f"{url}: {type(exc).__name__}: {exc}")
            continue
        if resp.status_code != 200:
            errors.append(f"{url}: HTTP {resp.status_code}")
            continue
        final_path = urlparse(resp.url).path.rstrip("/")
        if final_path.casefold() != f"/s/{channel}".casefold():
            # Telegram redirects /s/<name> to /<name> when the channel has no public preview.
            errors.append(f"{url}: redirected to {resp.url} (channel missing or preview disabled)")
            continue
        messages = parse_channel_page(resp.text, channel)
        if not messages:
            errors.append(f"{url}: page has no messages")
            continue
        return messages, None
    return [], " | ".join(errors)


# Waits before the 1st and 2nd retry of a failed or empty older page. Long on purpose:
# Telegram answers fast clients with empty pages, and caches that answer for a few minutes.
RETRY_WAITS = (30, 90)
MAX_RETRY_AFTER = 600  # never honour a Retry-After longer than 10 minutes


class PageFetchError(Exception):
    """A page could not be fetched (after retries, or a non-retryable answer)."""


def _retry_after_seconds(resp) -> float:
    value = (getattr(resp, "headers", None) or {}).get("Retry-After", "")
    return min(float(value), MAX_RETRY_AFTER) if value.isdigit() else 0.0


def fetch_page(
    fetcher: PoliteFetcher,
    channel: str,
    before: int | None,
    base_urls: list[str],
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> list[dict]:
    """Messages on the page of posts older than `before` (newest page if None).

    Used by the catch-up in fetch.py and by backfill.py. Retries twice, with RETRY_WAITS,
    on network errors, HTTP 429/5xx and empty pages, switching between the configured base
    URLs. Returns [] if the page is still empty after the retries. Raises PageFetchError
    for anything else that does not recover.
    """
    query = "" if before is None else f"?before={before}"
    last_problem = ""
    retry_after = 0.0
    for attempt in range(len(RETRY_WAITS) + 1):
        if attempt:
            wait = max(RETRY_WAITS[attempt - 1], retry_after)
            log(f"  {channel}: {last_problem}; waiting {wait:.0f}s, retry {attempt}/{len(RETRY_WAITS)}")
            sleep(wait)
        base = base_urls[attempt % len(base_urls)]
        url = f"{base}{channel}{query}"
        retry_after = 0.0
        try:
            resp = fetcher.get(url)
        except requests.RequestException as exc:
            last_problem = f"{type(exc).__name__} on {url}"
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            retry_after = _retry_after_seconds(resp)
            last_problem = f"HTTP {resp.status_code} on {url}"
            continue
        if resp.status_code != 200:
            raise PageFetchError(f"HTTP {resp.status_code} on {url}")
        if urlparse(resp.url).path.rstrip("/").casefold() != f"/s/{channel}".casefold():
            raise PageFetchError(f"{url} redirected to {resp.url} (channel missing or preview disabled)")
        messages = parse_channel_page(resp.text, channel)
        if messages:
            return messages
        last_problem = f"empty page on {url}"
    if last_problem.startswith("empty page"):
        return []
    raise PageFetchError(f"{last_problem} (after {len(RETRY_WAITS)} retries)")


# --------------------------------------------------------------------------- CLI


def warn(msg: str) -> None:
    print(f"WARNING: {msg}", file=sys.stderr, flush=True)


def load_config(path: Path) -> dict:
    with Path(path).open(encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}
    channels = cfg.get("channels")
    base_urls = cfg.get("base_urls")
    if not channels or not all(isinstance(c, str) and re.fullmatch(r"[A-Za-z0-9_]{4,32}", c) for c in channels):
        raise ValueError("config: 'channels' must be a list of Telegram channel usernames")
    if not base_urls or not all(isinstance(u, str) and u.startswith("https://") for u in base_urls):
        raise ValueError("config: 'base_urls' must be a list of https:// URLs")
    delay = float(cfg.get("request_delay_seconds", 1.5))
    if delay < 0:
        raise ValueError("config: 'request_delay_seconds' must be >= 0")
    ZoneInfo(cfg.get("timezone", "Africa/Tripoli"))  # fail early on a bad timezone

    # Backfill settings (used by src/backfill.py only).
    since = cfg.get("backfill_since")
    if isinstance(since, datetime):
        since = since.date()
    elif isinstance(since, str):
        try:
            since = date.fromisoformat(since)
        except ValueError:
            raise ValueError("config: 'backfill_since' must be a date like 2023-01-01") from None
    elif since is not None and not isinstance(since, date):
        raise ValueError("config: 'backfill_since' must be a date like 2023-01-01")
    max_pages = cfg.get("max_pages", 2000)
    if type(max_pages) is not int or max_pages < 1:
        raise ValueError("config: 'max_pages' must be a positive integer")
    catchup_max_pages = cfg.get("catchup_max_pages", 100)
    if type(catchup_max_pages) is not int or catchup_max_pages < 1:
        raise ValueError("config: 'catchup_max_pages' must be a positive integer")

    return {
        # Telegram usernames are case-insensitive; one spelling keeps dedup keys stable.
        "channels": [c.lower() for c in channels],
        "base_urls": base_urls,
        "request_delay_seconds": delay,
        "timezone": cfg.get("timezone", "Africa/Tripoli"),
        "backfill_since": since,  # datetime.date or None (no date limit)
        "max_pages": max_pages,
        "catchup_max_pages": catchup_max_pages,
    }


def _now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def catch_up(
    store: RawStore,
    fetcher: PoliteFetcher,
    channel: str,
    base_urls: list[str],
    first_page: list[dict],
    newest_stored: int,
    max_pages: int,
    summary: ChannelSummary,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> None:
    """Walk back from the first page until it overlaps what was already stored.

    Overlap = a page whose oldest id is <= the newest id stored before this run. "<=" and not
    "==": ids have holes (deleted posts), so the exact stored id may never appear again.
    Updates `summary` (counts, catchup_pages, gap_closed, gap_note) in place.
    """
    oldest = min(m["message_id"] for m in first_page)
    while oldest > newest_stored:
        if summary.catchup_pages >= max_pages:
            summary.gap_closed = False
            summary.gap_note = (
                f"catchup_max_pages ({max_pages}) reached at message {oldest}; "
                f"newest stored is {newest_stored}"
            )
            return
        try:
            messages = fetch_page(fetcher, channel, oldest, base_urls, sleep=sleep, log=log)
        except PageFetchError as exc:
            summary.gap_closed = False
            summary.gap_note = f"error at before={oldest}: {exc}"
            return
        summary.catchup_pages += 1
        if not messages:
            summary.gap_closed = False
            summary.gap_note = f"empty page at before={oldest} after {len(RETRY_WAITS)} retries"
            return
        summary.absorb(store.add(messages, _now_utc()))
        page_oldest = min(m["message_id"] for m in messages)
        log(f"  {channel}: catch-up page {summary.catchup_pages}, back to message {page_oldest}")
        if page_oldest >= oldest:
            summary.gap_closed = False
            summary.gap_note = f"page before={oldest} did not go back (oldest id {page_oldest})"
            return
        oldest = page_oldest
    summary.gap_closed = True


def run(
    cfg: dict,
    raw_dir: Path,
    fetcher: PoliteFetcher | None = None,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> dict[str, ChannelSummary]:
    store = RawStore(raw_dir, cfg["timezone"])
    fetcher = fetcher or PoliteFetcher(cfg["request_delay_seconds"])
    results: dict[str, ChannelSummary] = {}
    for channel in cfg["channels"]:
        # Read before saving the first page: this is the post the catch-up must reach.
        newest_stored = store.newest_message_id(channel)
        messages, error = fetch_channel(fetcher, channel, cfg["base_urls"])
        if error:
            warn(f"{channel}: NO MESSAGES RETURNED, nothing written. {error}")
            results[channel] = ChannelSummary(error=error)
            continue
        summary = store.add(messages, _now_utc())
        results[channel] = summary
        if newest_stored is None:
            continue  # first fetch for this channel: nothing to catch up with
        catch_up(
            store, fetcher, channel, cfg["base_urls"], messages, newest_stored,
            cfg["catchup_max_pages"], summary, sleep=sleep, log=log,
        )
        if summary.gap_closed is False:
            warn(f"{channel}: gap not closed: {summary.gap_note}. Pages fetched so far are saved.")
    return results


def print_summary(results: dict[str, ChannelSummary]) -> None:
    print("\n=== summary ===")
    for channel, s in results.items():
        if s.error:
            print(f"{channel}: FAILED (no messages) -> see warning above")
            continue
        gap = {True: "yes", False: "NO (gap not closed)", None: "n/a (nothing stored before)"}[s.gap_closed]
        print(
            f"{channel}: fetched: {s.fetched}, new: {s.new}, edited: {s.edited}, "
            f"remasked: {s.remasked}, skipped: {s.skipped}"
        )
        print(f"  catch-up pages: {s.catchup_pages}, gap closed: {gap}")
        print(f"  files: {', '.join(s.files) if s.files else '(none written)'}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data" / "raw")
    args = parser.parse_args(argv)

    try:
        cfg = load_config(args.config)
        results = run(cfg, args.raw_dir)
    except (ValueError, CorruptRawFileError, OSError, ZoneInfoNotFoundError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print_summary(results)
    failed = any(s.error or s.gap_closed is False for s in results.values())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
