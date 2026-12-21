"""docs/index.html, its link preview image (src/og_image.py) and the daily.csv it offers."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import struct
from html.parser import HTMLParser

import pytest
from bs4 import BeautifulSoup

import build_daily as bd
import check_health
import og_image

ROOT = bd.ROOT
HTML = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
IMAGE = ROOT / "docs" / "og-image.png"


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        self.found.append((tag, dict(attrs)))


def tags(name: str) -> list[dict]:
    parser = Tags()
    parser.feed(HTML)
    return [attrs for tag, attrs in parser.found if tag == name]


def meta(key: str) -> str | None:
    return next((m["content"] for m in tags("meta") if key in (m.get("property"), m.get("name"))), None)


def rule(selector: str) -> str:
    return HTML.split(selector + " {", 1)[1].split("}", 1)[0]


# --------------------------------------------------------------------------- the link preview


def png_chunks(data: bytes) -> list[tuple[bytes, bytes]]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    chunks, at = [], 8
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        chunks.append((kind, data[at + 8:at + 8 + size]))
        at += size + 12
    return chunks


def test_the_image_is_1200_by_627_and_carries_no_text_of_its_own():
    chunks = png_chunks(IMAGE.read_bytes())
    assert struct.unpack(">II", chunks[0][1][:8]) == (1200, 627)
    assert {kind for kind, _ in chunks} & {b"tEXt", b"iTXt", b"zTXt", b"eXIf", b"tIME"} == set()   # no author, path or time
    assert IMAGE.stat().st_size < 1_000_000


def test_the_page_names_the_image():
    assert meta("og:image") == "https://lasss02.github.io/lyd-parallel-index/og-image.png"
    assert (meta("og:image:width"), meta("og:image:height"), meta("og:image:type")) == ("1200", "627", "image/png")
    assert len(meta("og:image:alt")) > 40 and meta("twitter:card") == "summary_large_image"
    assert "No og:image yet" not in HTML


DAYS = [{"date": "2026-01-01", "rate": 8.0, "official_base": 5.0}, {"date": "2026-01-02", "rate": None, "official_base": 5.0},
        {"date": "2026-01-03", "rate": 9.0, "official_base": 6.0}, {"date": "2026-01-20", "rate": 10.0, "official_base": None}]


def test_the_lines_are_the_days_of_the_index():
    points = og_image.line(DAYS, "rate")
    assert points.count("M") == 2 and points.count("L") == 1              # 1 and 3 January joined, the long gap is not
    days = json.loads((ROOT / "docs" / "data" / "daily.json").read_text(encoding="utf-8"))
    drawn = og_image.line(days, "rate")
    assert drawn.count("M") + drawn.count("L") == sum(1 for d in days if d["rate"] is not None)
    ys = [float(y) for _, y in re.findall(r"[ML]([\d.]+),([\d.]+)", og_image.line(DAYS, "rate"))]
    assert ys == sorted(ys, reverse=True)                                  # a higher rate is higher on the image


def test_the_image_says_the_author_and_nothing_else_about_anyone():
    svg = og_image.svg(DAYS)
    words = " ".join(re.findall(r">([^<>]+)<", svg))
    assert "lasss02" in words and "@" not in words and "http" not in re.sub(r'xmlns="[^"]+"', "", svg)
    assert 'width="1200" height="627"' in svg and "Parallel market" in words and "Official rate" in words


# --------------------------------------------------------------------------- the page


def test_daily_csv_is_served_by_the_page_itself(tmp_path):
    link, = [a for a in tags("a") if "daily.csv" in a["href"]]
    assert (link["href"], link.get("download")) == ("data/daily.csv", "daily.csv")
    assert (ROOT / "docs/data/daily.csv").read_bytes() == (ROOT / "data/clean/daily.csv").read_bytes()
    # build_daily.py writes both on every run
    (tmp_path / "raw").mkdir()
    (tmp_path / "data" / "ref").mkdir(parents=True)
    for name in ("regime_events.csv", "published_rates.csv"):
        (tmp_path / "data" / "ref" / name).write_bytes((ROOT / "data" / "ref" / name).read_bytes())
    (tmp_path / "raw" / "2026-12-08.jsonl").write_bytes((ROOT / "data" / "raw" / "2026-12-08.jsonl").read_bytes())
    assert bd.main(["--raw-dir", str(tmp_path / "raw"), "--data-dir", str(tmp_path / "data")]) == 0
    served = (tmp_path / "docs" / "data" / "daily.csv").read_bytes()
    assert served == (tmp_path / "data" / "clean" / "daily.csv").read_bytes() and served.count(b"\n") > 1


@pytest.mark.parametrize("selector", [".range button:hover", '.range button[aria-pressed="true"]:hover', ".alert button:hover"])
def test_the_buttons_have_a_hover_state_in_both_modes(selector):
    used = re.findall(r"background: var\((--[\w-]+)\)", rule(selector))
    light, dark = HTML.split("@media (prefers-color-scheme: dark)")[0], HTML.split("@media (prefers-color-scheme: dark)")[1].split("*, *::before")[0]
    assert used and all(f"{name}:" in light and f"{name}:" in dark for name in used)


def test_theme_color_is_the_page_background():
    colors = {m["media"]: m["content"] for m in tags("meta") if m.get("name") == "theme-color"}
    light, dark = re.findall(r"--page: (#[0-9a-f]{6});", HTML)
    assert colors == {"(prefers-color-scheme: light)": light, "(prefers-color-scheme: dark)": dark}


def test_the_chart_library_connection_opens_early():
    hint, = [link for link in tags("link") if link.get("rel") == "preconnect"]
    assert hint["href"] == "https://cdn.jsdelivr.net" and "crossorigin" in hint   # the script is fetched with crossorigin


def test_the_badge_waits_longer_than_the_health_check():
    """Two limits on two things. The badge counts from the last run that brought new data, and GitHub has left up to
    25 h 46 min between two scheduled runs; the health check counts from the newest post, so late runs do not touch it."""
    assert re.findall(r"STALE_HOURS\b(.*)", HTML) == [" = 36;", ";"]            # set once, used once
    assert "const stale = hours > STALE_HOURS;" in HTML
    assert check_health.load_limits(ROOT / "config.yaml").max_silence_hours == 26
    guide = " ".join((ROOT / "docs" / "OPERATIONS.md").read_text(encoding="utf-8").split())
    assert "red after 36 hours" in guide and "newer than 26 hours" in guide


def test_the_check_of_the_prices_says_who_checked_and_how_few_cheques():
    card = HTML[HTML.index("const audit = meta.audit;"):HTML.index("const news = ")]
    for name in ("by_hand", "with_ai", "cheque", "dollar_ly"):
        assert f"r.{name}" in card or f'sum("{name}")' in card
    assert "At worst" in card and "with AI help" in card
    assert "<h3>Check of random prices</h3>" in HTML and "Hand check" not in HTML    # most were checked with AI help
    assert not re.search(r"\b(?:11|39|40|50|100)\b", card)                          # every count comes from the files


def test_numbers_are_formatted_with_intl():
    assert "toFixed" not in HTML and "shareFmt.format(audit.wilson_low)" in HTML


def test_a_close_from_one_source_says_so_in_both_languages():
    note = re.search(r'<p class="single" id="c-single" hidden>(.+?)</p>', HTML, re.DOTALL).group(1)   # hidden until the data says 1
    assert "Single source, not confirmed" in note
    assert '<span lang="ar" dir="rtl">مصدر واحد، غير مؤكد</span>' in note
    assert '$("c-single").hidden = last.sources_independent !== 1;' in HTML
    assert HTML.index('id="c-rate"') < HTML.index('id="c-single"') < HTML.index('id="c-premium"')       # in the card of the rate
    assert 'ok:        { label: "OK", meaning: "One source, not confirmed; every check passed." }' in HTML
    assert "--warning-ink" in rule(".card .single")


def test_only_our_script_and_chart_js_may_run():
    """The page's policy: a script or a style that is not exactly the one in the file is refused by the browser."""
    page = BeautifulSoup(HTML, "html.parser")
    meta, = page.select('meta[http-equiv="Content-Security-Policy"]')
    rules = {name: values for name, *values in (rule.split() for rule in meta["content"].split(";"))}
    # If this fails after a change of the script or the style: put the new hash, from this message, in the policy.
    chart_js, script = page("script")
    style, = page("style")
    own = {tag.name: "'sha256-" + base64.b64encode(hashlib.sha256(tag.string.encode("utf-8")).digest()).decode() + "'"
           for tag in (script, style)}
    assert chart_js["src"].startswith("https://cdn.jsdelivr.net/npm/chart.js@") and not script.attrs
    assert rules == {"default-src": ["'none'"], "script-src": [own["script"], chart_js["src"]], "style-src": [own["style"]],
                     "connect-src": ["'self'"], "img-src": ["'self'"], "base-uri": ["'none'"], "form-action": ["'none'"]}
    # It holds only for what comes after it, and it blocks handlers and styles written in the tags.
    assert [tag.name for tag in meta.find_all_previous(["link", "style", "script"])] == []
    assert [tag.name for tag in page(True) if any(name == "style" or name.startswith("on") for name in tag.attrs)] == []
    assert re.findall(r'\bel\([^)]*\bstyle:|setAttribute\("style"', script.string) == []    # the browser drops these without a word
