import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

FIXTURES = ROOT / "tests" / "fixtures"


class FakeResponse:
    def __init__(self, url, text="", status_code=200, headers=None):
        self.url, self.text, self.status_code, self.headers = url, text, status_code, headers or {}


class PageServer:
    """Fake requests.Session serving saved pages by their ?before= value (None = newest page).

    `pages` maps before -> fixture file name; any other `before` gets a real empty page.
    `script` maps before -> list of answers used first: an exception to raise, a callable
    url -> FakeResponse, or "page" for the normal page.
    """

    def __init__(self, load_fixture, pages, script=None):
        self.pages = {k: load_fixture(v) for k, v in pages.items()}
        self.empty = load_fixture("lydollar_empty_page.html")
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.calls = []
        self.headers = {}

    def get(self, url, timeout=None, allow_redirects=True):
        assert timeout is not None, "every request needs a timeout"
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


@pytest.fixture
def load_fixture():
    def _load(name: str) -> str:
        return (FIXTURES / name).read_text(encoding="utf-8")

    return _load
