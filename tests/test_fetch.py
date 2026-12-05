"""Network layer tests with a fake session (no internet)."""

import requests

from fetch import PoliteFetcher, fetch_channel, run

BASES = ["https://t.me/s/", "https://telegram.me/s/"]


class FakeResponse:
    def __init__(self, status_code=200, url="", text=""):
        self.status_code = status_code
        self.url = url
        self.text = text


class FakeSession:
    """Returns queued responses (or raises queued exceptions) and records requested URLs."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.headers = {}

    def get(self, url, timeout=None, allow_redirects=True):
        assert timeout is not None, "every request needs a timeout"
        self.calls.append(url)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def fetcher(session):
    return PoliteFetcher(delay=0, session=session)


def test_uses_clear_user_agent():
    s = FakeSession([])
    fetcher(s)
    assert "lyd-parallel-index" in s.headers["User-Agent"]


def test_success_on_first_url(load_fixture):
    s = FakeSession([FakeResponse(url="https://t.me/s/lydollar", text=load_fixture("lydollar.html"))])
    messages, error = fetch_channel(fetcher(s), "lydollar", BASES)
    assert error is None and len(messages) == 20
    assert s.calls == ["https://t.me/s/lydollar"]


def test_falls_back_to_telegram_me_once(load_fixture):
    s = FakeSession([
        requests.ConnectionError("boom"),
        FakeResponse(url="https://telegram.me/s/lydollar", text=load_fixture("lydollar.html")),
    ])
    messages, error = fetch_channel(fetcher(s), "lydollar", BASES)
    assert error is None and len(messages) == 20
    assert s.calls == ["https://t.me/s/lydollar", "https://telegram.me/s/lydollar"]


def test_redirect_away_from_preview_is_a_failure():
    # Real behaviour: t.me/s/<unknown> redirects to t.me/<unknown> with no posts.
    s = FakeSession([
        FakeResponse(url="https://t.me/nope_channel", text="<html></html>"),
        FakeResponse(url="https://telegram.me/nope_channel", text="<html></html>"),
    ])
    messages, error = fetch_channel(fetcher(s), "nope_channel", BASES)
    assert messages == []
    assert "redirected" in error
    assert len(s.calls) == 2  # exactly one try per base URL


def test_failed_channel_writes_no_file(tmp_path, load_fixture, capsys):
    s = FakeSession([
        FakeResponse(url="https://t.me/s/suqalmushir", text=load_fixture("suqalmushir.html")),
        FakeResponse(status_code=200, url="https://t.me/s/lydollar", text="<html>empty</html>"),
        FakeResponse(status_code=503, url="https://telegram.me/s/lydollar"),
    ])
    cfg = {
        "channels": ["suqalmushir", "lydollar"],
        "base_urls": BASES,
        "request_delay_seconds": 0,
        "timezone": "Africa/Tripoli",
    }
    results = run(cfg, tmp_path, fetcher(s))
    assert results["suqalmushir"].new == 20
    assert results["lydollar"].error
    written = "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.jsonl"))
    assert '"channel": "lydollar"' not in written
    assert all(p.stat().st_size > 0 for p in tmp_path.glob("*.jsonl"))
    assert "lydollar: NO MESSAGES RETURNED" in capsys.readouterr().err


def test_waits_between_requests(monkeypatch):
    slept = []
    monkeypatch.setattr("fetch.time.sleep", slept.append)
    s = FakeSession([FakeResponse(), FakeResponse()])
    f = PoliteFetcher(delay=1.5, session=s)
    f.get("https://t.me/s/a")
    f.get("https://t.me/s/b")
    assert len(slept) == 1 and 0 < slept[0] <= 1.5
