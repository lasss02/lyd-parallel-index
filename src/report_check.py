"""Check a generated paragraph against the week's facts: no number that is not a fact, no causal claim,
no wrong direction.

Numbers. Every number written in digits (0-9, ٠-٩, ۰-۹; read with normalize.py) must equal a fact:
  - written with decimals, it may be the fact rounded to that many decimals: it passes when it is at
    most half a unit of its last digit away (for 1.86: 1.86 and 1.9 pass, 1.8 does not);
  - a whole number passes only for a fact that is itself whole (12 is not 11.53);
  - with %, "percent" or "بالمئة" it must be a percentage in the facts; with "dinar", "LYD" or "دينار"
    a rate; with thousand, million or billion, that same amount in an event's name;
  - a sign, if written, must be the fact's. Without one, -1.86 may be written 1.86 ("fell by 1.86%").
Anything else that reads as a number (½, ², 12:30, 2026-12-07) is refused.

Cause. A word of CAUSAL_EN or CAUSAL_AR refuses the paragraph. Accents, tatweel and hamza forms do
not hide a word; clean() takes out the invisible characters that could.

Direction. A word of RISE, FALL or SAME ("rose", "انخفض", "unchanged") must be the week's direction (up,
down or flat, from sql/11_weekly_facts.sql), whatever the sentence is about: the prompt keeps these
words for the week's change. "higher", "lower", "أعلى من" and the like are left alone in a sentence about
the cheque, cash, the premium or the official rate, where they compare two prices.
The word is the sign: in a sentence with one, a number with + or - is refused ("fell by -1.86%"), right or wrong.

What it cannot see: numbers written as words ("seven", "خمسة"), a true number used for the wrong
thing (the week's high called its close), a direction said with a word that is not in the lists.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from normalize import normalize, normalize_digits

PERCENT, DINAR, COUNT = "percent", "dinar", "count"
MAX_CHARS = 1500


@dataclass(frozen=True)
class Fact:
    value: Decimal
    unit: str | None  # PERCENT, DINAR, COUNT, "thousand", "million", "billion", or None (no unit written)


@dataclass(frozen=True)
class Number:
    text: str              # as written, after normalize()
    value: Decimal | None  # None: not a plain number (12:30, 1.2.3)
    decimals: int
    sign: str              # "+", "-" or ""
    unit: str | None       # the unit written next to it, None if there is none


# --------------------------------------------------------------------------- numbers

_PERCENT_SIGN = "[%٪﹪％]"
_AFTER = [(unit, re.compile(r"\s*(?:" + pattern + ")", re.IGNORECASE)) for unit, pattern in [
    (PERCENT, _PERCENT_SIGN + r"|per\s?cent(?:age)?\b|(?:بال|في\s+ال)م(?:ئ|ائ)[ةه]"),
    ("thousand", r"(?:thousand|k)\b|[آأا]لاف|[أا]لف"),
    ("million", r"(?:million|mn|m)\b|مليون|ملايين"),
    ("billion", r"(?:billion|bn|b)\b|مليار"),
    (DINAR, r"(?:libyan\s+)?dinars?\b|lyd\b|د\.\s?ل|دينار|دنانير"),
]]
_BEFORE = [(PERCENT, re.compile(_PERCENT_SIGN + r"\s*$")),
           (DINAR, re.compile(r"\b(?:lyd|dinars?)\s*$", re.IGNORECASE))]

# Digits with what may join them: "11.53", but also "12:30" and "1/2", which are no plain number.
_RUN = re.compile(r"\d+(?:[.,:/]\d+)*")
# A sign touches its number and nothing touches the sign: the dash of "11.32-11.60" is not one.
_SIGN = re.compile(r"(?:^|[\s(])([+\-−–\u2010\u2011])$")


def find_numbers(text: str) -> list[Number]:
    """Every number written in digits, with its sign and unit."""
    text = normalize(text)
    found = []
    for m in _RUN.finditer(text):
        before, after, raw = text[:m.start()], text[m.end():], m.group()
        unit = (next((u for u, p in _AFTER if p.match(after)), None)
                or next((u for u, p in _BEFORE if p.search(before)), None))
        sign = _SIGN.search(before)
        plain = re.fullmatch(r"\d+(?:\.\d+)?", raw)
        found.append(Number(text=raw, value=Decimal(raw) if plain else None,
                            decimals=len(raw.partition(".")[2]),
                            sign="" if sign is None else "+" if sign.group(1) == "+" else "-", unit=unit))
    return found


def matches(number: Number, fact: Fact) -> bool:
    if number.value is None or (number.unit is not None and number.unit != fact.unit):
        return False
    if (number.sign == "-" and fact.value > 0) or (number.sign == "+" and fact.value < 0):
        return False
    distance = abs(number.value - abs(fact.value))
    return distance == 0 if number.decimals == 0 else distance <= Decimal(5).scaleb(-number.decimals - 1)


def _written(number: Number) -> str:
    unit = "%" if number.unit == PERCENT else f" {number.unit}" if number.unit else ""
    return f"{number.sign}{number.text}{unit}"


# --------------------------------------------------------------------------- cause

CAUSAL_EN = [
    r"because", r"due\s+to", r"owing\s+to", r"thanks\s+to", r"on\s+account\s+of", r"caus\w*",
    r"driv(?:en|ing|es?)", r"drove", r"le(?:d|ads?|ading)\s+to", r"result(?:s|ed|ing)?\s+(?:in|of|from)",
    r"as\s+a\s+(?:result|consequence)", r"consequen\w*", r"therefore", r"hence", r"thus",
    r"trigger\w*", r"spark(?:ed|s|ing)", r"attribut\w*", r"prompt(?:ed|s|ing)", r"fuel\w*", r"contribut\w*",
    r"in\s+response\s+to", r"on\s+the\s+back\s+of", r"explained\s+by", r"reasons?\s+for",
]
# As _plain() writes them: no accents, أ إ آ -> ا, ى ئ -> ي, ة -> ه, ؤ -> و. A leading و or ف is allowed.
CAUSAL_AR = [
    r"\w*سبب\w*", r"\w*اسباب\w*", r"(?:ك|ب|ل)?(?:ال)?نتيجه", r"نتيجت\w*", r"نتج\w*", r"ينتج\w*", r"ناتج\w*", r"ناجم\w*",
    r"نجم(?:ت)?", r"ادي", r"ادت", r"ادوا", r"يودي", r"تودي", r"مودي\w*", r"بفعل", r"بفضل", r"جراء", r"لان(?:ه|ها|هم)?",
    r"لذلك", r"لذا", r"بالتالي", r"نظرا", r"(?:ي|ت)عود\s+(?:ذلك\s+)?الي", r"(?:ي|ت)رجع\s+(?:ذلك\s+)?الي", r"(?:ي|ت)عزي",
    r"بدافع", r"علي\s+خلفيه", r"مدفوع\w*", r"ردا\s+علي", r"استجابه",
]
_CAUSAL_EN = re.compile(r"\b(?:" + "|".join(CAUSAL_EN) + r")\b", re.IGNORECASE)
_CAUSAL_AR = re.compile(r"(?<!\w)[وف]?(?:" + "|".join(CAUSAL_AR) + r")(?!\w)")
_ONE_LETTER = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ة": "ه", "ؤ": "و"})


def _plain(text: str) -> str:
    """Arabic with one spelling per word, so that an accent or a hamza does not hide it."""
    text = unicodedata.normalize("NFKC", text).translate(_ONE_LETTER)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn" and ch != "ـ")


# --------------------------------------------------------------------------- direction

_AR_BEFORE = r"(?<!\w)[وف]?[بلك]?(?:ال)?"
# Arabic as _plain() writes it. No word for "devaluation" or "reduction" (تخفيض, تقليص): event names have them.
RISE = re.compile(
    r"\b(?:rose|ris(?:e|es|en|ing)|up|increas(?:e|es|ed|ing)|climb(?:s|ed|ing)?|gain(?:s|ed|ing)?|jump(?:s|ed|ing)?"
    r"|surg(?:e|es|ed|ing)|advanc(?:e|es|ed|ing)|soar(?:s|ed|ing)?|rall(?:y|ied|ying))\b"
    r"|" + _AR_BEFORE + r"(?:[اينت]?رتفع\w*|ارتفاع\w*|مرتفع\w*|[يت]?صعد\w*|صعود\w*|صاعد\w*|زاد(?:ت)?|زياده|قفز\w*|طلع(?:ت)?)(?!\w)",
    re.IGNORECASE)
FALL = re.compile(
    r"\b(?:fell|fall(?:s|en|ing)?|down|decreas(?:e|es|ed|ing)|declin(?:e|es|ed|ing)|drop(?:s|ped|ping)?|slid(?:es?|ing)?"
    r"|slip(?:s|ped|ping)?|dip(?:s|ped|ping)?|los(?:t|es|ing)|retreat(?:s|ed|ing)?|weaken(?:s|ed|ing)?)\b"
    r"|" + _AR_BEFORE + r"(?:[اينت]?نخفض\w*|انخفاض\w*|منخفض\w*|[يت]?هبط\w*|هبوط\w*|هابط\w*|[يت]?تراجع\w*|متراجع\w*"
    r"|نزل(?:ت)?|نزول\w*|خسر(?:ت)?|تدني|تدنت)(?!\w)",
    re.IGNORECASE)
SAME = re.compile(r"\b(?:unchanged|flat|no\s+change)\b|(?<!\w)(?:دون|بلا|بدون)\s+(?:اي\s+)?تغ(?:يير|ير)(?!\w)|لم\s+[يت]تغير(?!\w)",
                  re.IGNORECASE)
# These compare two prices as often as two weeks.
_HIGHER = re.compile(r"\b(?:higher|more\s+expensive)\b|(?<!\w)(?:اعلي\s+من|اغلي)(?!\w)", re.IGNORECASE)
_LOWER = re.compile(r"\b(?:lower|cheaper|less\s+expensive)\b|(?<!\w)(?:ادني\s+من|اقل\s+من|ارخص)(?!\w)", re.IGNORECASE)
_TWO_PRICES = re.compile(r"\b(?:cheques?|checks?|cash|premium|official)\b|صك|صكوك|شيك|نقد|كاش|علاوه|رسمي", re.IGNORECASE)


def check_direction(text: str, direction: str | None) -> list[str]:
    """One reason per word that says another direction than the week's: "up", "down", "flat" or None (not known);
    and one per number with a sign in a sentence with such a word."""
    reasons = []
    for sentence in re.split(r"(?<=[.!?؟])\s+", _plain(text)):
        comparing = _TWO_PRICES.search(sentence)
        words = []
        for said, patterns in (("up", [RISE, _HIGHER]), ("down", [FALL, _LOWER]), ("flat", [SAME])):
            found = [m.group() for pattern in (patterns[:1] if comparing else patterns) for m in pattern.finditer(sentence)]
            words += found
            if said != direction:
                reasons += [f'"{word}" is the wrong direction (this week: {direction or "not known"})' for word in found]
        if words:
            reasons += [f'the number {_written(n)} has a sign in a sentence with "{words[0]}": write {_written(n)[1:]}'
                        for n in find_numbers(sentence) if n.sign]
    return list(dict.fromkeys(reasons))


# --------------------------------------------------------------------------- the check

_NOT_PLAIN = re.compile(r"https?:|www\.|[<>\[\]|`*#@\\{}]", re.IGNORECASE)


def clean(text: str) -> str:
    """The text on one line, without invisible characters (they could split a number or a word)."""
    return re.sub(r"\s+", " ", "".join(ch for ch in text if unicodedata.category(ch) != "Cf")).strip()


def check(text: str, facts: list[Fact]) -> list[str]:
    """Why this paragraph (after clean()) may not be published: one reason per problem, [] if none."""
    if not text:
        return ["the paragraph is empty"]
    reasons = []
    if len(text) > MAX_CHARS:
        reasons.append(f"the paragraph is longer than {MAX_CHARS} characters")
    if _NOT_PLAIN.search(text):
        reasons.append("the paragraph is not plain text (it has a link, HTML or Markdown)")
    for number in find_numbers(text):
        if not any(matches(number, fact) for fact in facts):
            reasons.append(f"the number {_written(number)} is not in the facts")
    for ch in normalize_digits(text):
        if ch not in "0123456789" and unicodedata.numeric(ch, None) is not None:
            reasons.append(f"the number {ch} is not written in plain digits")
    for m in _CAUSAL_EN.finditer(unicodedata.normalize("NFKC", text)):
        reasons.append(f"causal wording: {m.group()}")
    for m in _CAUSAL_AR.finditer(_plain(text)):
        reasons.append(f"causal wording: {m.group()}")
    return list(dict.fromkeys(reasons))
