"""Backfill old posts: walk each channel's public preview backwards, page by page.

Starts from the oldest message_id already stored in data/raw and requests
https://t.me/s/<channel>?before=<id>, then the page before that, and so on.
There is no state file: resuming after an interruption just starts again from the
oldest stored post. Storage rules are exactly the same as fetch.py (append-only,
masking, content_hash, mask_version, one file per Tripoli date).

Stops, per channel, at the first of:
  - a page reaches posts older than backfill_since (config.yaml);
  - an empty page that stays empty after 2 retries (start of the visible history,
    or Telegram throttling: rerun later and it resumes);
  - message 1 (the very start of the channel);
  - max_pages pages in this run;
  - a network error / HTTP 429 / 5xx that persists after 2 retries (exit code 1;
    everything fetched so far is already saved).

Usage:
    python src/backfill.py [--max-pages N] [--channel NAME] [--config config.yaml] [--raw-dir data/raw]
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse
from zoneinfo import ZoneInfoNotFoundError

import requests
import yaml

from fetch import (
    ROOT,
    CorruptRawFileError,
    PoliteFetcher,
    RawStore,
    load_config,
    parse_channel_page,
)

# Waits before the 1st and 2nd retry of a failed or empty page. Long on purpose: Telegram
# answers fast clients with empty pages, and caches that empty answer for a few minutes.
RETRY_WAITS = (30, 90)
MAX_RETRY_AFTER = 600  # never honour a Retry-After longer than 10 minutes
PROGRESS_EVERY = 25


class PageFetchError(Exception):
    """A page could not be fetched (after retries, or a non-retryable answer)."""


@dataclass
class BackfillSummary:
    pages: int = 0
    new: int = 0
    edited: int = 0
    remasked: int = 0
    skipped: int = 0
    too_old: int = 0  # posts seen but older than backfill_since: not stored
    oldest_date: date | None = None  # oldest post date reached and kept (Tripoli time)
    stop_reason: str = ""
    failed: bool = False
    files: set[str] = field(default_factory=set)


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

    Retries twice, with RETRY_WAITS, on network errors, HTTP 429/5xx and empty pages,
    switching between the configured base URLs. Returns [] if the page is still empty
    after the retries. Raises PageFetchError for anything else that does not recover.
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


def backfill_channel(
    store: RawStore,
    fetcher: PoliteFetcher,
    channel: str,
    base_urls: list[str],
    since: date | None,
    max_pages: int,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> BackfillSummary:
    s = BackfillSummary()
    before = store.oldest_message_id(channel)
    log(f"{channel}: starting " + (f"before message {before}" if before else "from the newest page (nothing stored yet)"))

    while True:
        if before is not None and before <= 1:
            s.stop_reason = "reached message 1, the start of the channel"
            break
        if s.pages >= max_pages:
            s.stop_reason = f"reached max_pages ({max_pages}); run again to continue"
            break
        try:
            messages = fetch_page(fetcher, channel, before, base_urls, sleep=sleep, log=log)
        except PageFetchError as exc:
            s.failed = True
            s.stop_reason = f"error at before={before}: {exc}. Everything before it is saved; run again to resume"
            break
        s.pages += 1
        if not messages:
            s.stop_reason = (
                f"empty page at before={before} after {len(RETRY_WAITS)} retries "
                "(start of the visible history, or Telegram throttling: run again later to resume)"
            )
            break

        in_range = [m for m in messages if since is None or store.local_date(m["message_date_utc"]) >= since]
        s.too_old += len(messages) - len(in_range)
        fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        page = store.add(in_range, fetched_at)
        s.new += page.new
        s.edited += page.edited
        s.remasked += page.remasked
        s.skipped += page.skipped
        s.files.update(page.files)
        if in_range:
            page_oldest = min(store.local_date(m["message_date_utc"]) for m in in_range)
            s.oldest_date = page_oldest if s.oldest_date is None else min(s.oldest_date, page_oldest)

        if s.pages % PROGRESS_EVERY == 0:
            log(f"  {channel}: page {s.pages}, oldest date {s.oldest_date}, new {s.new}")

        if len(in_range) < len(messages):
            s.stop_reason = f"reached posts older than backfill_since ({since})"
            break
        oldest_on_page = min(m["message_id"] for m in messages)
        if before is not None and oldest_on_page >= before:
            s.failed = True
            s.stop_reason = f"page before={before} did not go back (oldest id {oldest_on_page}); stopped to avoid a loop"
            break
        before = oldest_on_page
    return s


def print_summary(results: dict[str, BackfillSummary]) -> None:
    print("\n=== backfill summary ===")
    for channel, s in results.items():
        print(
            f"{channel}: pages: {s.pages}, new: {s.new}, edited: {s.edited}, remasked: {s.remasked}, "
            f"skipped: {s.skipped}, older than since: {s.too_old}, oldest date: {s.oldest_date or '-'}"
        )
        print(f"  {'ERROR' if s.failed else 'stopped'}: {s.stop_reason}")
        print(f"  files written: {len(s.files)}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--max-pages", type=int, help="override max_pages from config (per channel)")
    parser.add_argument("--channel", help="backfill only this channel (must be in config)")
    args = parser.parse_args(argv)

    try:
        cfg = load_config(args.config)
        if args.max_pages is not None and args.max_pages < 1:
            raise ValueError("--max-pages must be >= 1")
        channels = cfg["channels"]
        if args.channel:
            if args.channel.lower() not in channels:
                raise ValueError(f"--channel {args.channel!r} is not in {args.config}")
            channels = [args.channel.lower()]
        store = RawStore(args.raw_dir, cfg["timezone"])
    except (ValueError, CorruptRawFileError, OSError, ZoneInfoNotFoundError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    fetcher = PoliteFetcher(cfg["request_delay_seconds"])
    max_pages = args.max_pages or cfg["max_pages"]
    results: dict[str, BackfillSummary] = {}
    try:
        for channel in channels:
            results[channel] = backfill_channel(
                store, fetcher, channel, cfg["base_urls"], cfg["backfill_since"], max_pages
            )
            print(f"{channel}: {'ERROR' if results[channel].failed else 'stopped'}: {results[channel].stop_reason}")
    except KeyboardInterrupt:
        print("\nInterrupted. Every page fetched so far is saved; run again to resume.", file=sys.stderr)
        print_summary(results)
        return 130
    print_summary(results)
    return 1 if any(s.failed for s in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
