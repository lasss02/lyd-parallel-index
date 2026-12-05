"""Fetch the latest public posts of Telegram channels and append them, raw, to data/raw/.

Reads only the first page of https://t.me/s/<channel> (the ~20 most recent posts).
Every post is stored, with or without a price in it. The only change made to the text
is masking phone numbers and @usernames. Existing lines are never modified or deleted.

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
from datetime import datetime, timezone
from pathlib import Path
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

_PHONE_ALTERNATIVES = [
    # Libyan number, international form: +218 / 00218 / 218 + 9 digits
    # e.g. +218 91 299 9229, 00218912999229, wa.me/218943651157
    r"(?:\+|00)?218[ \-]?\d{2}[ \-]?\d{3}[ \-]?\d{4}",
    # Libyan number, local form: 0 + 9 digits (mobile 09x, landline 021, 061, ...)
    # e.g. 0943651157, 091-2999229, 021 3334444
    r"0\d{2}[ \-]?\d{3}[ \-]?\d{4}",
    # Any other international number written with + or 00, e.g. +44 20 7946 0958
    r"(?:\+|00)[1-9]\d{0,2}[ \-]?\d{2,4}[ \-]?\d{3,4}[ \-]?\d{3,4}",
]
# Not preceded by a digit or decimal mark (so prices like 10.13 or 3,794.51 never match),
# not followed by a digit (so we never cut a longer number in half).
PHONE_RE = re.compile(r"(?<![\d.,])(?:" + "|".join(_PHONE_ALTERNATIVES) + r")(?!\d)")

# Telegram usernames: 4-32 chars, start with a letter, then letters/digits/underscore.
# The ASCII-only look-behind skips e-mail addresses (name@example.com) but still masks
# "و@user", where the Arabic "و" (and) is glued to the handle.
USERNAME_RE = re.compile(r"(?<![A-Za-z0-9_@.])@[A-Za-z][A-Za-z0-9_]{3,31}(?![A-Za-z0-9_])")


def mask_text(text: str) -> str:
    """Replace phone numbers and @usernames with [masked]. Nothing else is touched."""
    text = PHONE_RE.sub(MASK, text)
    return USERNAME_RE.sub(MASK, text)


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
    return value or None


def parse_channel_page(html: str, channel: str) -> list[dict]:
    """Parse a t.me/s/<channel> page into message dicts (text already masked).

    Returned keys: channel, message_id, message_date_utc, text_raw, has_photo, forwarded_from.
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

        message_id = int(post_id)
        messages[message_id] = {
            "channel": channel,
            "message_id": message_id,
            "message_date_utc": posted.astimezone(timezone.utc).isoformat(),
            "text_raw": mask_text(_extract_text(text_div)),
            "has_photo": node.select_one(".tgme_widget_message_photo_wrap") is not None,
            "forwarded_from": _extract_forwarded_from(bubble),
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
        "content_hash": sha256_text(message["text_raw"]),
        "is_edited": is_edited,
        "fetched_at": fetched_at,
    }


# --------------------------------------------------------------------------- storage


class CorruptRawFileError(RuntimeError):
    pass


class RawStore:
    """Append-only JSONL store, one file per day (message date in the local timezone)."""

    def __init__(self, raw_dir: Path, tz_name: str):
        self.raw_dir = Path(raw_dir)
        self.tz = ZoneInfo(tz_name)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        # (channel, message_id) -> set of content hashes already stored
        self._seen: dict[tuple[str, int], set[str]] = {}
        self._load_index()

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
                    except (ValueError, KeyError, TypeError) as exc:
                        # Never "repair" a raw file automatically: stop and let a human look.
                        raise CorruptRawFileError(
                            f"{path}:{lineno} is not a valid raw record ({exc}). "
                            "Raw files are never edited by this script; fix it by hand."
                        ) from exc
                    self._seen.setdefault(key, set()).add(content_hash)

    def file_for(self, message_date_utc: str) -> Path:
        local_day = datetime.fromisoformat(message_date_utc).astimezone(self.tz).date()
        return self.raw_dir / f"{local_day.isoformat()}.jsonl"

    def classify(self, message: dict) -> str:
        """'skipped' (exact copy stored), 'edited' (same id, new text) or 'new'."""
        hashes = self._seen.get((message["channel"], message["message_id"]))
        if hashes is None:
            return "new"
        return "skipped" if sha256_text(message["text_raw"]) in hashes else "edited"

    def add(self, messages: list[dict], fetched_at: str) -> "ChannelSummary":
        summary = ChannelSummary(fetched=len(messages))
        to_write: dict[Path, list[dict]] = {}
        for msg in messages:
            status = self.classify(msg)
            if status == "skipped":
                summary.skipped += 1
                continue
            record = build_record(msg, fetched_at, is_edited=(status == "edited"))
            if status == "edited":
                summary.edited += 1
            else:
                summary.new += 1
            to_write.setdefault(self.file_for(record["message_date_utc"]), []).append(record)
            self._seen.setdefault((record["channel"], record["message_id"]), set()).add(
                record["content_hash"]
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
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())


@dataclass
class ChannelSummary:
    fetched: int = 0
    new: int = 0
    edited: int = 0
    skipped: int = 0
    files: list[str] = field(default_factory=list)
    error: str | None = None


# --------------------------------------------------------------------------- network


class PoliteFetcher:
    """requests.Session wrapper that waits `delay` seconds between any two requests."""

    def __init__(self, delay: float, session: requests.Session | None = None):
        self.delay = delay
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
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
    return {
        # Telegram usernames are case-insensitive; one spelling keeps dedup keys stable.
        "channels": [c.lower() for c in channels],
        "base_urls": base_urls,
        "request_delay_seconds": delay,
        "timezone": cfg.get("timezone", "Africa/Tripoli"),
    }


def run(cfg: dict, raw_dir: Path, fetcher: PoliteFetcher | None = None) -> dict[str, ChannelSummary]:
    store = RawStore(raw_dir, cfg["timezone"])
    fetcher = fetcher or PoliteFetcher(cfg["request_delay_seconds"])
    results: dict[str, ChannelSummary] = {}
    for channel in cfg["channels"]:
        messages, error = fetch_channel(fetcher, channel, cfg["base_urls"])
        fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        if error:
            warn(f"{channel}: NO MESSAGES RETURNED, nothing written. {error}")
            results[channel] = ChannelSummary(error=error)
            continue
        results[channel] = store.add(messages, fetched_at)
    return results


def print_summary(results: dict[str, ChannelSummary]) -> None:
    print("\n=== summary ===")
    for channel, s in results.items():
        if s.error:
            print(f"{channel}: FAILED (no messages) -> see warning above")
            continue
        print(f"{channel}: fetched: {s.fetched}, new: {s.new}, edited: {s.edited}, skipped: {s.skipped}")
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
    return 1 if any(s.error for s in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
