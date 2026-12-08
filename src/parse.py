"""Rule-based price extraction from one post's text (no LLM).

    result = parse_post(text)
    result.prices      every price found: currency, instrument, bank, city, ...
    result.usd_cash    general cash dollar price, or None
    result.usd_cheque  general cheque dollar price, or None
    result.kind        price / official / news / other

Everything works on `normalize(text)` (see normalize.py); the raw text is never
changed. Every price carries the exact piece of the normalized text it came
from (`span`, `source`) and where its number sits (`value_span`); a price whose
number cannot be read back from that place is dropped (grounding).

All channel words live in the VOCABULARY section below: to support a new way
of writing, add a word there.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from normalize import normalize

# =========================================================================== #
# VOCABULARY. Every word list the rules use. Regex fragments, Arabic only.

# Arabic letters only, for word edges. Not the whole Arabic block: that also holds
# punctuation such as the Arabic comma "،", and "طرابلس،" must still end a word.
_AR = "ء-يٮ-ۓ"

CURRENCY_WORDS = {
    "USD": r"دولار",
    "EUR": r"يورو",
    "GBP": r"باوند|ياوند|استرليني",
}
# "بشيك", "بالشيك", "الصك", "💳الصك", "صكوك", "تركية-صك" ...
CHEQUE_WORDS = rf"(?<![{_AR}])و?(?:ب|بال|ال)?(?:صك|شيك)"
# "حواله تركيا", "حوالةتركيا", "تحويل دولار لتركيا"
TRANSFER_WORDS = r"حوال|تحويل"
# Where a transfer or cheque is paid out: never a general price.
DESTINATIONS = {
    "تركيا": r"تركيا|تركي[ةه]",
    "دبي": r"دبي|[اإ]لامارات|الإمارات",
    "الصين": r"الصين",
}
# Named banks. "صك الجمهورية", "دولار بشيك التجارة والتنميه", "مصرف #الامان".
BANKS = {
    "الوحدة": r"وحد[ةه]",
    # also glued ("التجارةوالتنميه") and the "تتمية" typo
    "التجارة والتنمية": r"تجار[ةه]\s*و?\s*(?:ال)?تنمي[ةه]|تجار[ةه]|تنمي[ةه]|تتمي[ةه]",
    "الجمهورية": r"جمهوري[ةه]",
    "الصحاري": r"صحار[يى]",
    "التجاري الوطني": r"تجاري",
    "شمال أفريقيا": r"شمال",
    "الأمان": r"[أاإ]مان",
    "النوران": r"نوران",
    "اليقين": r"يقين",
    "المتحد": r"متحد",
    "الإسلامي": r"[إا]سلامي",
    "الواحة": r"واح[ةه]",
    "السراي": r"سراي",
    "الأهلي": r"[أا]هلي",
    "الإجماع": r"[إا]جماع",
}
# Cities. Tripoli is the reference market; "طرابلس & زليتن" counts as Tripoli.
TRIPOLI = "طرابلس"
CITIES = {
    "طرابلس": r"طرابلس",
    "زليتن": r"زليتن",
    "بنغازي": r"بنغازي",
    "مصراتة": r"مصرات[ةه]",
    "سبها": r"سبها",
    "الزاوية": r"الزاوي[ةه]",
    "البيضاء": r"البيضاء",
    "طبرق": r"طبرق",
    "درنة": r"درن[ةه]",
    "غريان": r"غريان",
    "اجدابيا": r"[اأ]جدابيا",
}
# "الدولار (نقد&تركيا) =5.925": one price for cash and for Turkey, so it is a cash price.
CASH_WORDS = r"نقد|كاش"
# Banknote kind the dinars are paid in ("(فئة50)", "خمسينات", "(ابيض)").
# Any of these makes the price not the general one, except "فئة 100".
DENOMINATIONS = {
    "50": r"خمسين(?:ات)?",
    "20": r"عشرين(?:ات)?",
    "ابيض": r"[أا]بيض",
}
DENOMINATION_NUMBER = r"فئ[ةه]\s*(\d+)"
GENERAL_DENOMINATIONS = {"100"}
# A line about any of these is not a currency price at all.
SKIP_WORDS = (
    r"بطاق|سحب|[إا]يداع|نسب[ةه]|ضريب|كروت|ماستر|فيزا"  # cards, withdrawal rates, tax
    r"|ذهب|فض[ةه]|[أاآ]ونص[ةه]|عيار|مسبوك"               # gold and silver
    r"|تونسي|مصري|ليرة|درهم|جنيه"                         # priced in another currency
)
# The central bank's own rate.
OFFICIAL_LINE = r"المركزي|مصرف\s*#?ليبيا"
OFFICIAL_POST = (
    r"سعر\s+(?:ال)?دولار\s*(?:في|ب|من)\s*(?:ال)?(?:مصرف|بنك)\s*#?(?:ليبيا[\s_])?المركزي"
    r"|المركزي\s+لهذا\s+اليوم"
)
# Inside an official post: "سعر البيع: 6.3786", "4.7741 د . ل للبيع", "ضريبة 15%".
OFFICIAL_SELL = r"بيع"
OFFICIAL_BUY = r"شراء"
TAX_WORDS = r"ضريب[ةه]"
# "في حال اضيف ضريبة 15%": a tax that may apply is not a stated tax.
CONDITIONAL = r"في\s*حال|[إا]ذا\s"
# Lines after the official rate that hold other numbers (tax, card deposits).
OFFICIAL_END = r"ضريب|يساوي|بطاق|[إا]يداع"
NEWS_MARKERS = r"https?://|تفاصي"
# The channel's name ("#سوق_المشير_للعملات_والذهب_طرابلس_ليبيا") is not a city hint.
CHANNEL_HEADER = r"سوق[_\s]المشير"

# =========================================================================== #

_CURRENCY_RE = re.compile("|".join(f"(?P<{code}>{rx})" for code, rx in CURRENCY_WORDS.items()))
_CHEQUE_RE = re.compile(CHEQUE_WORDS)
_TRANSFER_RE = re.compile(TRANSFER_WORDS)
_KEYWORD_RE = re.compile(f"{_CURRENCY_RE.pattern}|{CHEQUE_WORDS}|{TRANSFER_WORDS}")


def _named(table: dict[str, str]) -> list[tuple[str, re.Pattern]]:
    return [(name, re.compile(rf"(?<![{_AR}])(?:و|ب)?(?:ال)?(?:{rx})(?![{_AR}])")) for name, rx in table.items()]


_DESTINATION_RES = [(name, re.compile(rx)) for name, rx in DESTINATIONS.items()]
_BANK_RES = _named(BANKS)
_CITY_RES = _named(CITIES)
_DENOMINATION_RES = _named(DENOMINATIONS)
_DENOMINATION_NUMBER_RE = re.compile(DENOMINATION_NUMBER)
_BANK_WORD_RE = re.compile(rf"مصرف\s*#?([{_AR}_]+)")
_SKIP_RE = re.compile(SKIP_WORDS)
_CASH_RE = re.compile(CASH_WORDS)
_OFFICIAL_LINE_RE = re.compile(OFFICIAL_LINE)
_OFFICIAL_POST_RE = re.compile(OFFICIAL_POST)
_NEWS_RE = re.compile(NEWS_MARKERS)
_CHANNEL_HEADER_RE = re.compile(CHANNEL_HEADER)
_EQUALS_NUMBER_RE = re.compile(r"=\s*\d")
_QUANTITY_RE = re.compile(rf"\d\s*(?:ال)?(?:{CURRENCY_WORDS['USD']}|{CURRENCY_WORDS['EUR']})")

_NUMBER_RE = re.compile(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.])")
_ARABIC_LETTER_RE = re.compile(f"[{_AR}]")
_ARABIC_WORD_RE = re.compile(f"[{_AR}]+")
# A line that is only a value: "ب5.1325~5.1275 دينار", "5.1275 ~5.1325 LYD", "4.8284 د . ل للبيع".
_VALUE_LINE_RE = re.compile(r"^[^\w\d]*(?:بـ?\s*)?\d")
# What may follow a value written without a sign ("دولار 6.88", "صك النوران ⬅️ 8.43").
_UNIT_TAIL_RE = re.compile(rf"^[^{_AR}\w]*(?:دينار|LYD|د\s*\.\s*ل)?[^{_AR}\w]*$")
# Separators that tie a number to the word before it.
_SEPARATORS = {"=": "=", "/": "/", "⬅": "arrow", "←": "arrow", ":": ":", "~": "~"}
MAX_WORDS_FOR_BARE_VALUE = 5


@dataclass(frozen=True)
class Price:
    currency: str               # USD / EUR / GBP
    instrument: str             # cash / cheque / transfer
    bank: str | None            # named bank of a cheque or transfer
    city: str | None            # market city, if named
    destination: str | None     # where a transfer / cheque is paid (تركيا, دبي)
    denomination: str | None    # "50", "20", "5", "ابيض" ... banknote kind
    value: float
    span: tuple[int, int]       # [start, end) of `source` in the normalized text
    value_span: tuple[int, int]  # [start, end) of the number in the normalized text
    source: str                 # the normalized line(s) the price came from
    cash_stated: bool = False   # the line itself says cash ("نقد", "كاش")


@dataclass(frozen=True)
class ParseResult:
    normalized: str
    prices: tuple[Price, ...]
    usd_cash: float | None
    usd_cheque: float | None
    kind: str
    usd_cash_price: Price | None = None
    usd_cheque_price: Price | None = None


def is_grounded(price: Price, normalized: str) -> bool:
    """The price's text and number are really there, at the place it says."""
    start, end = price.span
    vstart, vend = price.value_span
    if normalized[start:end] != price.source or not (start <= vstart < vend <= end):
        return False
    try:
        return float(normalized[vstart:vend]) == price.value
    except ValueError:
        return False


# --------------------------------------------------------------------------- #
# Segment = one line, or a header line plus the value line under it.


@dataclass(frozen=True)
class _Segment:
    start: int
    text: str
    continuation: bool  # header + value line


def _lines(text: str) -> list[tuple[int, str]]:
    out, pos = [], 0
    for line in text.split("\n"):
        out.append((pos, line))
        pos += len(line) + 1
    return out


def _segments(normalized: str) -> list[_Segment]:
    lines = _lines(normalized)
    segments: list[_Segment] = []
    i = 0
    while i < len(lines):
        start, line = lines[i]
        keyword = _KEYWORD_RE.search(line)
        if keyword and not _NUMBER_RE.search(line, keyword.end()) and i + 1 < len(lines):
            nstart, nline = lines[i + 1]
            if _VALUE_LINE_RE.match(nline) and not _KEYWORD_RE.search(nline):
                segments.append(_Segment(start, normalized[start:nstart + len(nline)], True))
                i += 2
                continue
        segments.append(_Segment(start, line, False))
        i += 1
    return segments


def _first(named: list[tuple[str, re.Pattern]], text: str) -> str | None:
    hits = [(m.start(), name) for name, rx in named for m in [rx.search(text)] if m]
    return min(hits)[1] if hits else None


def _value(seg: _Segment, after: int) -> re.Match | None:
    """First number after the keyword that is a price, not a quantity or a label."""
    for m in _NUMBER_RE.finditer(seg.text, after):
        before = seg.text[after:m.start()]
        if re.search(r"(?:فئ[ةه]|عيار)\s*$", before):
            continue  # "فئة 50", "عيار18"
        prev = seg.text[m.start() - 1] if m.start() else ""
        if _ARABIC_LETTER_RE.match(prev) and not re.search(r"بـ?$", seg.text[:m.start()]):
            continue  # glued to a word
        return m
    return None


def _separator(seg: _Segment, after: int, number: re.Match) -> str:
    between = seg.text[after:number.start()].rstrip()
    if re.search(r"(?<![{0}])بـ?$".format(_AR), between):
        return "ب"
    for ch in reversed(between):
        if ch in _SEPARATORS:
            return _SEPARATORS[ch]
        if ch.isalnum():
            break
    return "bare"


def skip_reason(text: str) -> str | None:
    """Why a line is deliberately not read as a price, or None."""
    if _OFFICIAL_LINE_RE.search(text):
        return "central bank rate"
    if "%" in text:
        return "percentage"
    m = _SKIP_RE.search(text)
    if m:
        return f"not a currency price ({m.group()})"
    if _QUANTITY_RE.search(text):
        return "an amount of dollars, not a rate"
    return None


def _price_from_segment(seg: _Segment, post_city: str | None) -> Price | None:
    text = seg.text
    if skip_reason(text):
        return None
    keyword = _KEYWORD_RE.search(text)
    if not keyword:
        return None
    number = _value(seg, keyword.end())
    if number is None:
        return None
    sep = _separator(seg, keyword.end(), number)
    if sep in ("bare", "ب") and not seg.continuation:
        # "دولار 6.88" and "الدولار ب5.20" are prices; a headline such as
        # "الدولار يواصل الصعود ... بـ0.3 دينار خلال أسبوع" is not.
        if len(_ARABIC_WORD_RE.findall(text)) > MAX_WORDS_FOR_BARE_VALUE:
            return None
    if sep == "bare" and not seg.continuation:
        # Only a decimal number at the end of the line ("الدولار 2026" is a year).
        if "." not in number.group() or not _UNIT_TAIL_RE.match(text[number.end():]):
            return None

    head = text[:number.start()]
    currencies = [m for m in _CURRENCY_RE.finditer(head)]
    is_cheque = bool(_CHEQUE_RE.search(text))
    is_transfer = bool(_TRANSFER_RE.search(text))
    if currencies:
        currency = currencies[-1].lastgroup
    elif is_cheque or is_transfer:
        currency = "USD"  # "💳الصك=9.55", "حوالة تركيا=6.865"
    else:
        return None

    denomination = None
    dm = _DENOMINATION_NUMBER_RE.search(text)
    if dm:
        denomination = dm.group(1)
    else:
        denomination = _first(_DENOMINATION_RES, text)
    bank = _first(_BANK_RES, text)
    if bank is None:
        bm = _BANK_WORD_RE.search(text)
        bank = bm.group(1).replace("_", " ") if bm else None
    cities = [name for name, rx in _CITY_RES if rx.search(text)]
    city = TRIPOLI if TRIPOLI in cities else (cities[0] if cities else post_city)

    value = float(number.group())
    return Price(
        currency=currency,
        instrument="transfer" if is_transfer else "cheque" if is_cheque else "cash",
        bank=bank,
        city=city,
        destination=_first([(n, r) for n, r in _DESTINATION_RES], text),
        denomination=denomination,
        value=value,
        span=(seg.start, seg.start + len(text)),
        value_span=(seg.start + number.start(), seg.start + number.end()),
        source=text,
        cash_stated=bool(_CASH_RE.search(text)),
    )


def _post_city(normalized: str, price_lines: set[int]) -> str | None:
    """A city named outside price lines ("اسعار #بنغازي"), unless Tripoli is named too."""
    found: list[str] = []
    for start, line in _lines(normalized):
        if start in price_lines or _CHANNEL_HEADER_RE.search(line):
            continue
        found += [name for name, rx in _CITY_RES if rx.search(line)]
    if not found or TRIPOLI in found:
        return None
    return found[0]


# --------------------------------------------------------------------------- #


def is_general_cash(p: Price) -> bool:
    return (p.currency == "USD" and p.instrument == "cash" and p.bank is None
            and (p.destination is None or p.cash_stated)
            and p.city in (None, TRIPOLI)
            and (p.denomination is None or p.denomination in GENERAL_DENOMINATIONS))


def is_general_cheque(p: Price) -> bool:
    return (p.currency == "USD" and p.instrument == "cheque" and p.bank is None and p.destination is None
            and p.city in (None, TRIPOLI)
            and (p.denomination is None or p.denomination in GENERAL_DENOMINATIONS))


# --------------------------------------------------------------------------- #
# Official central bank rate


@dataclass(frozen=True)
class OfficialRate:
    buy: float | None
    sell: float | None
    base: float               # the sell rate, or the only number given
    tax_pct: float | None     # tax stated in the post ("يضاف إلى هذا السعر ضريبة 15%")


_DEC = r"(?<![\d.])(\d+\.\d+)(?![\d.])"
_SELL_RES = (re.compile(rf"(?<!لل)(?:ال)?(?:{OFFICIAL_SELL})[ \t]*[:=]?[ \t]*{_DEC}"),
             re.compile(rf"{_DEC}[^\d\n]{{0,12}}لل(?:{OFFICIAL_SELL})"))
_BUY_RES = (re.compile(rf"(?<!لل)(?:ال)?(?:{OFFICIAL_BUY})[ \t]*[:=]?[ \t]*{_DEC}"),
            re.compile(rf"{_DEC}[^\d\n]{{0,12}}لل(?:{OFFICIAL_BUY})"))
_TAX_RE = re.compile(rf"(?:{TAX_WORDS})[^\d\n%]{{0,10}}(\d+(?:\.\d+)?)\s*%")
_CONDITIONAL_RE = re.compile(CONDITIONAL)
_OFFICIAL_END_RE = re.compile(OFFICIAL_END)
_DEC_RE = re.compile(_DEC)


def _labeled(patterns: tuple[re.Pattern, ...], text: str) -> float | None:
    for rx in patterns:
        m = rx.search(text)
        if m:
            return float(m.group(1))
    return None


def parse_official(text: str) -> OfficialRate | None:
    """Buy / sell / tax from a central bank rate post, or None if no rate is readable.

    Labeled numbers first ("بيع: 4.9134", "4.7741 د . ل للبيع"). Otherwise the decimal
    numbers after the "سعر الدولار ... المركزي" header, up to the tax or card lines:
    two numbers are sell (the larger) and buy, one number is the rate. No range check
    here: the caller decides what is plausible.
    """
    normalized = normalize(text)
    sell, buy = _labeled(_SELL_RES, normalized), _labeled(_BUY_RES, normalized)
    base = sell
    if base is None:
        header = _OFFICIAL_POST_RE.search(normalized)
        numbers: list[float] = []
        if header:
            line_end = normalized.find("\n", header.end())
            rest = [normalized[header.end():]] if line_end < 0 else \
                [normalized[header.end():line_end]] + normalized[line_end + 1:].split("\n")
            for line in rest:
                if _OFFICIAL_END_RE.search(line):
                    break
                numbers += [float(m.group(1)) for m in _DEC_RE.finditer(line)]
        if len(numbers) >= 2 and buy is None:
            sell, buy = max(numbers[:2]), min(numbers[:2])
            base = sell
        elif numbers:
            base = numbers[0]
    if base is None:
        return None
    tax = None
    for line in normalized.split("\n"):
        m = _TAX_RE.search(line)
        if m and not _CONDITIONAL_RE.search(line):
            tax = float(m.group(1))
            break
    return OfficialRate(buy=buy, sell=sell, base=base, tax_pct=tax)


# Dates written in a post: "2026/11/21", "2024/05/08{اخر تحديث}", "16 - 03 - 2025", "13/3/2023".
_DATE_RE = re.compile(
    r"(?<![\d.])(\d{4})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{1,2})(?!\d|\.\d)"
    r"|(?<![\d.])(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})(?!\d|\.\d)"
)


def dates_in_text(text: str) -> list[date]:
    """Every valid day-month-year date in the text, in order. Broken ones ("25025/1/19") are skipped."""
    out = []
    for m in _DATE_RE.finditer(normalize(text)):
        y, mo, d = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(6), m.group(5), m.group(4))
        try:
            out.append(date(int(y), int(mo), int(d)))
        except ValueError:
            continue
    return out


# --------------------------------------------------------------------------- #


def parse_post(text: str) -> ParseResult:
    normalized = normalize(text)
    segments = _segments(normalized)
    # First pass without a post city, to know which lines hold prices.
    first = [(seg, _price_from_segment(seg, None)) for seg in segments]
    price_lines = {seg.start for seg, p in first if p}
    city = _post_city(normalized, price_lines)
    prices = tuple(
        p for seg in segments
        for p in [_price_from_segment(seg, city)]
        if p is not None and is_grounded(p, normalized)
    )

    if prices:
        kind = "price"
    elif _OFFICIAL_POST_RE.search(normalized):
        kind = "official"
    elif _EQUALS_NUMBER_RE.search(normalized):
        kind = "price"  # market numbers in other units (Tunisian dinar, gold)
    elif _NEWS_RE.search(normalized):
        kind = "news"
    else:
        kind = "other"

    cash = next((p for p in prices if is_general_cash(p)), None)
    cheque = next((p for p in prices if is_general_cheque(p)), None)
    return ParseResult(
        normalized=normalized,
        prices=prices,
        usd_cash=cash.value if cash else None,
        usd_cheque=cheque.value if cheque else None,
        kind=kind,
        usd_cash_price=cash,
        usd_cheque_price=cheque,
    )
