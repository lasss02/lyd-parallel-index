import hashlib
import json
import re

import pytest
from bs4 import BeautifulSoup

from conftest import FIXTURES
from fetch import MASK_VERSION, PHONE_RE, ROOT, _extract_text, mask_text

LIBYAN_PHONES = [
    "0912345678",
    "091-2345678",
    "091 000 0000",
    "+218912345678",
    "+218 91 234 5678",
    "00218912345678",
    "218910000000",
    "021-3334444",  # Tripoli landline
    # Since version 2:
    "٠٩١٢٣٤٥٦٧٨",
    "٠٩١-٢٣٤٥٦٧٨",
    "۰۹۱۲۳۴۵۶۷۸",  # Persian digits
    "+٢١٨٩١٢٣٤٥٦٧٨",
    "091.234.5678",
    "091/2345678",
    "091 23 45 678",
    "(091)2345678",
    "(091) 234-5678",
    "+218 (91) 234.5678",
]

UNTOUCHED = [
    "دولار =10.13",
    "دولار بشيك حوالة تركيا =9.845",
    "نسبة سحب بطاقات الامان =1920$",
    "(اليوم السبت)2026/12/05{اخر تحديث}",
    "أونصة الذهب عالمياً=3,794.51$",
    "يرتفع 3.57% واليورو 3.28%",
    "https://almashhadlibya.com/economic-news/currency-prices/141449",
    "name@example.com",
    "@ab",  # too short to be a Telegram username
    "2185-2190-2200",  # three numbers, not 218 and a phone
    "05/12/2026 10:13",
    "091.5",
    "الدولار=٧٫١٠ واليورو=٨٫٢٥",
    "5.1325/5.1275",
    "0.912345678",
    "https://t.me/",  # no name in it
    "not.me/some_user",  # another site
    "https://example.com/t.me",
]

# Since version 3: the name in a Telegram link, and the code of an invitation.
TELEGRAM_LINKS = {
    "https://t.me/some_user": "https://t.me/[masked]",
    "t.me/some_user": "t.me/[masked]",
    "https://telegram.me/some_user": "https://telegram.me/[masked]",
    "T.ME/Some_User": "T.ME/[masked]",
    "www.t.me/some_user": "www.t.me/[masked]",
    "https://t.me/s/some_user": "https://t.me/[masked]",
    "https://t.me/some_user/123": "https://t.me/[masked]/123",
    "https://t.me/+AbCd-Ef_123": "https://t.me/[masked]",
    "https://t.me/joinchat/AbCd-Ef_123": "https://t.me/[masked]",
    "وt.me/some_user": "وt.me/[masked]",
}


@pytest.mark.parametrize("phone", LIBYAN_PHONES)
def test_libyan_phone_is_masked(phone):
    assert mask_text(f"للتواصل {phone} شكرا") == "للتواصل [masked] شكرا"


def test_whatsapp_link_number_is_masked():
    assert mask_text("wa.me/218910000000") == "wa.me/[masked]"


def test_brackets_around_a_whole_number_stay():
    assert mask_text("(0912345678)") == "([masked])"


@pytest.mark.parametrize("link, masked", TELEGRAM_LINKS.items())
def test_the_name_in_a_telegram_link_is_masked(link, masked):
    assert mask_text(f"تابعونا {link} شكرا") == f"تابعونا {masked} شكرا"
    assert mask_text(masked) == masked    # masking twice changes nothing


def test_username_is_masked():
    assert mask_text("تابعونا @lydollar و@Some_User1") == "تابعونا [masked] و[masked]"


@pytest.mark.parametrize("text", UNTOUCHED)
def test_prices_dates_urls_emails_are_untouched(text):
    assert mask_text(text) == text


MADE_UP = re.compile(r"0{7}$|912345678$|927654321$|213334444$|2079460958$|^0123456789$")   # 2079460958: reserved for films in the UK


def test_every_phone_number_in_the_project_is_made_up():
    # Until 2026-12-13 two examples here and in fetch.py were real numbers from a post.
    files = [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md"), *ROOT.glob("docs/*.html"), *ROOT.glob("src/*.py"), *ROOT.glob("tests/*.py"),
             *ROOT.glob("tests/fixtures/*.*")]
    assert len(files) > 40
    real = [(path.name, text) for path in files for text in PHONE_RE.findall(path.read_text(encoding="utf-8"))
            if not MADE_UP.search("".join(str(int(ch)) for ch in text if ch.isdigit()))]
    assert real == []


# --------------------------------------------------------------------------- MASK_VERSION guard

# Fingerprint of mask_text() output over MASK_CORPUS, one entry per MASK_VERSION.
# If this test fails you changed what masking produces. Then:
#   1. bump MASK_VERSION in src/fetch.py,
#   2. add the new fingerprint printed by the failure below as a new entry (keep the old ones).
# Without the bump, re-masked posts would be stored as fake edits (is_edited=true).
MASK_FINGERPRINTS = {
    1: "887c3cb78d66e08779d54fd891bcc63978fb000d10f342c97f0a93013170c15d",
    2: "62e2e821e7a2d149c6c9fc06a9ce67fd94eb2cefe0ccb03a91145edac3ac87b8",
    3: "24f8aecde4f6e94f49e92e5160fafde6bef7b31a66a866de4937ddaee2afd39e",
}

EXTRA_SAMPLES = [
    "wa.me/218910000000",
    "تابعونا @lydollar و@Some_User1",
    "+44 20 7946 0958",
    "0044 20 7946 0958",
    "@abcd @abc user@mail.com",
    *TELEGRAM_LINKS,
]


# A fixed list, not a glob: adding fixtures must not change the fingerprint.
CORPUS_FIXTURES = [
    "lydollar.html",
    "lydollar_with_reply.html",
    "suqalmushir.html",
    "suqalmushir_with_photo.html",
]


def _mask_corpus() -> list[str]:
    """Edge-case samples plus the unmasked text of every post in four real fixture pages."""
    corpus = [f"للتواصل {p} شكرا" for p in LIBYAN_PHONES] + UNTOUCHED + EXTRA_SAMPLES
    for path in (FIXTURES / name for name in CORPUS_FIXTURES):
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        corpus += [_extract_text(div) for div in soup.select("div.js-message_text")]
    return corpus


def test_mask_output_matches_mask_version():
    corpus = _mask_corpus()
    assert len(corpus) > 80  # the fixtures really were read
    fingerprint = hashlib.sha256(
        json.dumps([mask_text(t) for t in corpus], ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    assert MASK_VERSION in MASK_FINGERPRINTS, (
        f"MASK_VERSION={MASK_VERSION} has no fingerprint yet: add {MASK_VERSION}: {fingerprint!r}"
    )
    assert fingerprint == MASK_FINGERPRINTS[MASK_VERSION], (
        f"Masking output changed but MASK_VERSION is still {MASK_VERSION}. "
        f"Bump MASK_VERSION and add {MASK_VERSION + 1}: {fingerprint!r} to MASK_FINGERPRINTS."
    )
