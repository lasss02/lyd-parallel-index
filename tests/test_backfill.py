"""Backfill tests, offline. Pages are real t.me/s/suqalmushir pages saved on 2026-12-05/07:

    newest page            suqalmushir.html               ids 1549-1568
    ?before=1549           suqalmushir_before_1549.html   ids 1529-1548  (2026-09-08 .. 2026-10-21)
    ?before=1529           suqalmushir_before_1529.html   ids 1509-1528
    ?before=21             suqalmushir_before_21.html     ids 1-20       (start of the channel)
    an empty answer        lydollar_empty_page.html       real page Telegram returned with no posts
"""

import json
from datetime import date
from urllib.parse import parse_qs, urlparse

import requests

from backfill import RETRY_WAITS, backfill_channel, fetch_page
from fetch import MASK_VERSION, PoliteFetcher, RawStore, parse_channel_page, sha256_text

TZ = "Africa/Tripoli"
BASES = ["https://t.me/s/", "https://telegram.me/s/"]
CH = "suqalmushir"


class FakeResponse:
    def __init__(self, url, text="", status_code=200, headers=None):
        self.url, self.text, self.status_code, self.headers = url, text, status_code, headers or {}


class PageServer:
    """Fake requests.Session: answers by the ?before= value; `script` overrides per before."""

    def __init__(self, load_fixture, pages, script=None):
        self.pages = {k: load_fixture(v) for k, v in pages.items()}
        self.empty = load_fixture("lydollar_empty_page.html")
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.calls = []
        self.headers = {}

    def get(self, url, timeout=None, allow_redirects=True):
        assert timeout is not None
        self.calls.append(url)
        values = parse_qs(urlparse(url).query).get("before")
        before = int(values[0]) if values else None
        if self.script.get(before):
            item = self.script[before].pop(0)
            if isinstance(item, Exception):
                raise item
            if item != "page":
                return item(url) if callable(item) else item
        return FakeResponse(url, self.pages.get(before, self.empty))


CHAIN = {
    None: "suqalmushir.html",
    1549: "suqalmushir_before_1549.html",
    1529: "suqalmushir_before_1529.html",
}


def run(tmp_path, server, since=None, max_pages=100):
    sleeps, logs = [], []
    store = RawStore(tmp_path, TZ)
    summary = backfill_channel(
        store, PoliteFetcher(0, server), CH, BASES, since, max_pages, sleep=sleeps.append, log=logs.append
    )
    return summary, sleeps, logs


def stored(tmp_path):
    return [json.loads(line) for p in sorted(tmp_path.glob("*.jsonl")) for line in p.read_text(encoding="utf-8").splitlines()]


def snapshot(tmp_path):
    return {p.name: p.read_bytes() for p in tmp_path.glob("*.jsonl")}


# ---------------------------------------------------------------- navigation and resume


def test_walks_back_page_by_page_through_real_pages(tmp_path, load_fixture):
    server = PageServer(load_fixture, CHAIN)
    s, sleeps, _ = run(tmp_path, server)

    ids = sorted(r["message_id"] for r in stored(tmp_path))
    assert ids == list(range(1509, 1569))  # 3 real pages, 60 posts, no gaps, no duplicates
    assert (s.new, s.skipped, s.edited) == (60, 0, 0)
    assert s.pages == 4  # 3 pages with posts + the empty one that stopped it
    assert server.calls[:4] == [
        "https://t.me/s/suqalmushir",
        "https://t.me/s/suqalmushir?before=1549",
        "https://t.me/s/suqalmushir?before=1529",
        "https://t.me/s/suqalmushir?before=1509",
    ]
    assert s.oldest_date == date(2026, 8, 15)


def test_same_storage_rules_as_fetch(tmp_path, load_fixture):
    run(tmp_path, PageServer(load_fixture, CHAIN))
    for r in stored(tmp_path):
        assert r["content_hash"] == sha256_text(r["text_raw"])
        assert r["mask_version"] == MASK_VERSION
        assert r["is_edited"] is False
    # One file per Tripoli date of the post.
    store = RawStore(tmp_path, TZ)
    for p in tmp_path.glob("*.jsonl"):
        for line in p.read_text(encoding="utf-8").splitlines():
            assert store.file_for(json.loads(line)["message_date_utc"]).name == p.name


def test_resumes_from_the_oldest_stored_message(tmp_path, load_fixture):
    RawStore(tmp_path, TZ).add(parse_channel_page(load_fixture("suqalmushir.html"), CH), "2026-12-05T21:00:00+00:00")
    server = PageServer(load_fixture, CHAIN)
    s, _, logs = run(tmp_path, server, max_pages=1)
    assert server.calls == ["https://t.me/s/suqalmushir?before=1549"]
    assert s.new == 20
    assert "before message 1549" in logs[0]


def test_resume_after_an_interrupted_run_continues_where_it_stopped(tmp_path, load_fixture):
    run(tmp_path, PageServer(load_fixture, CHAIN), max_pages=2)  # "interrupted" after 2 pages
    server = PageServer(load_fixture, CHAIN)
    s, _, _ = run(tmp_path, server, max_pages=1)
    assert server.calls == ["https://t.me/s/suqalmushir?before=1529"]
    assert s.new == 20
    assert sorted(r["message_id"] for r in stored(tmp_path)) == list(range(1509, 1569))


def test_running_backfill_twice_adds_no_line(tmp_path, load_fixture):
    run(tmp_path, PageServer(load_fixture, CHAIN))
    before = snapshot(tmp_path)
    s, _, _ = run(tmp_path, PageServer(load_fixture, CHAIN))
    assert s.new == 0 and s.edited == 0 and s.remasked == 0
    assert snapshot(tmp_path) == before


# ---------------------------------------------------------------- the stop conditions


def test_stops_at_backfill_since_and_stores_only_newer_posts(tmp_path, load_fixture):
    RawStore(tmp_path, TZ).add(parse_channel_page(load_fixture("suqalmushir.html"), CH), "2026-12-05T21:00:00+00:00")
    server = PageServer(load_fixture, CHAIN)
    s, _, _ = run(tmp_path, server, since=date(2026, 10, 1))
    assert "older than backfill_since (2026-10-01)" in s.stop_reason
    assert not s.failed
    assert server.calls == ["https://t.me/s/suqalmushir?before=1549"]  # did not ask for more
    store = RawStore(tmp_path, TZ)
    dates = [store.local_date(r["message_date_utc"]) for r in stored(tmp_path)]
    assert min(dates) >= date(2026, 10, 1)
    assert s.new > 0 and s.too_old > 0 and s.new + s.too_old == 20
    assert s.oldest_date >= date(2026, 10, 1)


def test_stops_on_empty_page_after_two_retries_with_longer_waits(tmp_path, load_fixture):
    RawStore(tmp_path, TZ).add(parse_channel_page(load_fixture("suqalmushir.html"), CH), "2026-12-05T21:00:00+00:00")
    before = snapshot(tmp_path)
    server = PageServer(load_fixture, {})  # every page empty
    s, sleeps, _ = run(tmp_path, server)
    assert s.stop_reason.startswith("empty page at before=1549 after 2 retries")
    assert not s.failed
    assert sleeps == list(RETRY_WAITS) and RETRY_WAITS[1] > RETRY_WAITS[0]
    # Retries also try the fallback base URL.
    assert server.calls == [
        "https://t.me/s/suqalmushir?before=1549",
        "https://telegram.me/s/suqalmushir?before=1549",
        "https://t.me/s/suqalmushir?before=1549",
    ]
    assert snapshot(tmp_path) == before  # nothing written, no empty file


def test_temporary_empty_page_is_retried_and_the_walk_continues(tmp_path, load_fixture):
    # Seen live: Telegram sometimes answers an old page with no posts, then serves it later.
    server = PageServer(load_fixture, CHAIN, script={1549: [lambda url: FakeResponse(url, server.empty), "page"]})
    s, sleeps, _ = run(tmp_path, server, max_pages=3)
    assert s.new == 60 and not s.failed
    assert sleeps == [RETRY_WAITS[0]]


def test_stops_at_max_pages(tmp_path, load_fixture):
    server = PageServer(load_fixture, CHAIN)
    s, _, _ = run(tmp_path, server, max_pages=2)
    assert s.pages == 2 and len(server.calls) == 2
    assert s.new == 40
    assert s.stop_reason.startswith("reached max_pages (2)")


def test_stops_at_message_1_without_another_request(tmp_path, load_fixture):
    server = PageServer(load_fixture, {None: "suqalmushir_before_21.html"})  # ids 1-20
    s, _, _ = run(tmp_path, server)
    assert s.stop_reason == "reached message 1, the start of the channel"
    assert len(server.calls) == 1
    assert sorted(r["message_id"] for r in stored(tmp_path)) == list(range(1, 21))
    assert s.oldest_date == date(2022, 11, 9)


def test_network_error_retries_twice_then_stops_with_error_and_keeps_saved_pages(tmp_path, load_fixture):
    boom = requests.ConnectionError("network down")
    server = PageServer(load_fixture, CHAIN, script={1549: [boom, boom, boom]})
    s, sleeps, _ = run(tmp_path, server)
    assert s.failed
    assert "error at before=1549" in s.stop_reason and "run again to resume" in s.stop_reason
    assert sleeps == list(RETRY_WAITS)
    assert sorted(r["message_id"] for r in stored(tmp_path)) == list(range(1549, 1569))  # page 1 kept


def test_http_429_waits_retry_after_then_continues(tmp_path, load_fixture):
    too_many = lambda url: FakeResponse(url, status_code=429, headers={"Retry-After": "120"})  # noqa: E731
    server = PageServer(load_fixture, CHAIN, script={1549: [too_many, "page"]})
    s, sleeps, _ = run(tmp_path, server, max_pages=2)
    assert sleeps == [120]  # Retry-After longer than our own first wait
    assert s.new == 40 and not s.failed


def test_http_429_three_times_stops_with_error(tmp_path, load_fixture):
    too_many = lambda url: FakeResponse(url, status_code=429)  # noqa: E731
    server = PageServer(load_fixture, CHAIN, script={None: [too_many] * 3})
    s, sleeps, _ = run(tmp_path, server)
    assert s.failed and "HTTP 429" in s.stop_reason
    assert sleeps == list(RETRY_WAITS)
    assert not list(tmp_path.glob("*.jsonl"))


def test_redirect_away_from_preview_is_an_error_without_retries(tmp_path, load_fixture):
    moved = lambda url: FakeResponse("https://t.me/suqalmushir", "<html></html>")  # noqa: E731
    server = PageServer(load_fixture, CHAIN, script={None: [moved]})
    s, sleeps, _ = run(tmp_path, server)
    assert s.failed and "redirected" in s.stop_reason
    assert sleeps == [] and len(server.calls) == 1


def test_fetch_page_returns_messages_for_a_real_page(load_fixture):
    server = PageServer(load_fixture, CHAIN)
    msgs = fetch_page(PoliteFetcher(0, server), CH, 1549, BASES, sleep=lambda s: None, log=lambda m: None)
    assert [m["message_id"] for m in msgs] == list(range(1529, 1549))


def test_progress_is_logged_every_25_pages(tmp_path, monkeypatch, load_fixture):
    # Serve the same real page shape again and again with ids going down by 20 each time.
    page = load_fixture("suqalmushir_before_1549.html")

    class Endless:
        headers = {}

        def get(self, url, timeout=None, allow_redirects=True):
            before = int(parse_qs(urlparse(url).query).get("before", ["1549"])[0])
            html = page
            for old in range(1529, 1549):  # renumber ids 1529..1548 -> before-20..before-1
                html = html.replace(f"suqalmushir/{old}\"", f"suqalmushir/{old - 1549 + before}\"")
            return FakeResponse(url, html)

    s, _, logs = run(tmp_path, Endless(), max_pages=50)
    progress = [line for line in logs if "page " in line and "oldest date" in line]
    assert len(progress) == 2 and "page 25" in progress[0] and "page 50" in progress[1]
    assert s.pages == 50
