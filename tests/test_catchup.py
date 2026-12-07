"""fetch.py catch-up: close the gap between the newest page and the newest stored post.

Real saved pages (see fixtures/README.md):
    newest page    suqalmushir.html               ids 1549-1568
    ?before=1549   suqalmushir_before_1549.html   ids 1529-1548
    ?before=1529   suqalmushir_before_1529.html   ids 1509-1528
"""

import json

from conftest import PageServer
from fetch import RETRY_WAITS, PoliteFetcher, RawStore, main, parse_channel_page, run

CH = "suqalmushir"
TZ = "Africa/Tripoli"
EARLIER = "2026-12-01T09:00:00+00:00"
CHAIN = {
    None: "suqalmushir.html",
    1549: "suqalmushir_before_1549.html",
    1529: "suqalmushir_before_1529.html",
}


def cfg(catchup_max_pages=100):
    return {
        "channels": [CH],
        "base_urls": ["https://t.me/s/", "https://telegram.me/s/"],
        "request_delay_seconds": 0,
        "timezone": TZ,
        "catchup_max_pages": catchup_max_pages,
    }


def store_page(tmp_path, load_fixture, name):
    """Pretend an earlier run already stored this real page."""
    RawStore(tmp_path, TZ).add(parse_channel_page(load_fixture(name), CH), EARLIER)


def fetch(tmp_path, server, **kw):
    sleeps, logs = [], []
    results = run(cfg(**kw), tmp_path, PoliteFetcher(0, server), sleep=sleeps.append, log=logs.append)
    return results[CH], sleeps, logs


def stored_ids(tmp_path):
    return sorted(
        json.loads(line)["message_id"]
        for p in tmp_path.glob("*.jsonl")
        for line in p.read_text(encoding="utf-8").splitlines()
    )


def drop_post(html, message_id):
    """The same real page with one post removed, as if it had been deleted on Telegram."""
    parts = html.split('<div class="tgme_widget_message_wrap')
    kept = [p for p in parts if f'data-post="{CH}/{message_id}"' not in p]
    assert len(kept) == len(parts) - 1
    return '<div class="tgme_widget_message_wrap'.join(kept)


def test_gap_is_closed_after_two_pages(tmp_path, load_fixture):
    store_page(tmp_path, load_fixture, "suqalmushir_before_1529.html")  # newest stored: 1528
    server = PageServer(load_fixture, CHAIN)
    s, _, _ = fetch(tmp_path, server)

    assert server.calls == [
        "https://t.me/s/suqalmushir",
        "https://t.me/s/suqalmushir?before=1549",
        "https://t.me/s/suqalmushir?before=1529",
    ]
    assert s.catchup_pages == 2 and s.gap_closed is True
    assert stored_ids(tmp_path) == list(range(1509, 1569))  # continuous, no duplicates
    assert (s.new, s.skipped) == (40, 20)  # the last page overlapped the stored one


def test_overlap_on_the_first_page_asks_for_nothing_more(tmp_path, load_fixture):
    store_page(tmp_path, load_fixture, "suqalmushir.html")
    server = PageServer(load_fixture, CHAIN)
    s, _, _ = fetch(tmp_path, server)
    assert server.calls == ["https://t.me/s/suqalmushir"]
    assert s.catchup_pages == 0 and s.gap_closed is True


def test_gap_in_ids_overlap_is_detected_with_less_or_equal(tmp_path, load_fixture):
    # Newest stored post 1530 was later deleted on Telegram, so no page will ever show it.
    # Waiting for id == 1530 would walk on forever; the page reaching id 1529 (< 1530) closes the gap.
    store = RawStore(tmp_path, TZ)
    [post_1530] = [m for m in parse_channel_page(load_fixture("suqalmushir_before_1549.html"), CH) if m["message_id"] == 1530]
    store.add([post_1530], EARLIER)
    server = PageServer(load_fixture, {None: "suqalmushir.html"})
    server.pages[1549] = drop_post(load_fixture("suqalmushir_before_1549.html"), 1530)

    s, _, _ = fetch(tmp_path, server)
    assert s.gap_closed is True and s.catchup_pages == 1
    assert len(server.calls) == 2
    assert stored_ids(tmp_path) == list(range(1529, 1569))


def test_max_pages_without_overlap_reports_gap_not_closed(tmp_path, load_fixture, capsys):
    store_page(tmp_path, load_fixture, "suqalmushir_before_21.html")  # newest stored: 20
    server = PageServer(load_fixture, CHAIN)
    s, _, _ = fetch(tmp_path, server, catchup_max_pages=2)

    assert s.catchup_pages == 2 and s.gap_closed is False
    assert len(server.calls) == 3  # first page + exactly 2 catch-up pages
    assert "catchup_max_pages (2)" in s.gap_note
    assert "gap not closed" in capsys.readouterr().err
    # What was fetched is kept.
    assert stored_ids(tmp_path) == list(range(1, 21)) + list(range(1509, 1569))


def test_nothing_stored_reads_only_the_first_page(tmp_path, load_fixture):
    server = PageServer(load_fixture, CHAIN)
    s, _, _ = fetch(tmp_path, server)
    assert server.calls == ["https://t.me/s/suqalmushir"]
    assert s.gap_closed is None and s.catchup_pages == 0
    assert stored_ids(tmp_path) == list(range(1549, 1569))


def test_empty_catchup_page_is_retried_like_backfill(tmp_path, load_fixture):
    store_page(tmp_path, load_fixture, "suqalmushir_before_1529.html")
    server = PageServer(load_fixture, {None: "suqalmushir.html"})  # every older page empty
    s, sleeps, _ = fetch(tmp_path, server)
    assert s.gap_closed is False and "empty page at before=1549" in s.gap_note
    assert sleeps == list(RETRY_WAITS)
    assert server.calls[1:] == [
        "https://t.me/s/suqalmushir?before=1549",
        "https://telegram.me/s/suqalmushir?before=1549",
        "https://t.me/s/suqalmushir?before=1549",
    ]


def test_exit_code_and_summary(tmp_path, load_fixture, monkeypatch, capsys):
    store_page(tmp_path, load_fixture, "suqalmushir_before_21.html")
    (tmp_path / "c.yaml").write_text(
        'channels: [suqalmushir]\nbase_urls: ["https://t.me/s/"]\nrequest_delay_seconds: 0\ncatchup_max_pages: 1\n',
        encoding="utf-8",
    )
    server = PageServer(load_fixture, CHAIN)
    monkeypatch.setattr("fetch.requests.Session", lambda: server)
    assert main(["--config", str(tmp_path / "c.yaml"), "--raw-dir", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "catch-up pages: 1, gap closed: NO (gap not closed)" in out

    # Positive case, same config: newest stored is 1548, one catch-up page reaches it.
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    RawStore(fresh, TZ).add(parse_channel_page(load_fixture("suqalmushir_before_1549.html"), CH), EARLIER)
    server2 = PageServer(load_fixture, CHAIN)
    monkeypatch.setattr("fetch.requests.Session", lambda: server2)
    assert main(["--config", str(tmp_path / "c.yaml"), "--raw-dir", str(fresh)]) == 0
    assert "catch-up pages: 1, gap closed: yes" in capsys.readouterr().out
