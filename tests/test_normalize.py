"""One test per normalization rule (src/normalize.py)."""

from __future__ import annotations

import pytest

from normalize import normalize


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("دولار =٧٫٣٤", "دولار =7.34"),          # Arabic-Indic digits and ٫
        ("دولار =۷٫۳۴", "دولار =7.34"),          # Persian digits
        ("٧ط#سوق", "7ط#سوق"),                    # a stray digit (suqalmushir 1307)
    ],
)
def test_eastern_digits_and_decimal_sign(raw, expected):
    assert normalize(raw) == expected


def test_arabic_thousands_sign_becomes_a_comma_first():
    # "٬" -> "," and a single comma is then read as a decimal comma (no "." follows)
    assert normalize("٤٬٧٧٤١") == "4.7741"


@pytest.mark.parametrize(
    "raw, expected, value",
    [
        ("دولار =5.23.25", "دولار =5.2325", 5.2325),
        ("دولار =6.97.25", "دولار =6.9725", 6.9725),
        ("دولار =8.55.50", "دولار =8.5550", 8.555),
        ("دولار حواله تركيا =5.09.75", "دولار حواله تركيا =5.0975", 5.0975),
        ("دولار بنغازي =5.94.5", "دولار بنغازي =5.945", 5.945),  # suqalmushir 579
    ],
)
def test_two_dots_in_one_number(raw, expected, value):
    out = normalize(raw)
    assert out == expected
    assert float(out.split("=")[1]) == value


def test_two_dots_leaves_years_and_long_numbers_alone():
    assert normalize("2023.11.20") == "2023.11.20"
    assert normalize("1.234.567") == "1.234.567"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("دولار =10:13", "دولار =10.13"),
        ("دولار =7:44", "دولار =7.44"),
        ("دولار = 7:02", "دولار = 7.02"),
    ],
)
def test_colon_after_equals_is_a_decimal_point(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize("raw", ["{اخر تحديث}الساعة1:55", "⏰15:10", "الساعة 12:30"])
def test_time_is_not_touched(raw):
    assert normalize(raw) == raw


def test_decimal_comma_and_thousands_comma_differ():
    assert normalize("لهذا اليوم 4,7741") == "لهذا اليوم 4.7741"
    assert normalize("أونصة الذهب=3,174.8$") == "أونصة الذهب=3174.8$"
    assert normalize("=4,188.2$") == "=4188.2$"
    assert normalize("=1,234,567.5") == "=1234567.5"
    assert normalize("10 دولار =47,741 دينار") == "10 دولار =47.741 دينار"


def test_plain_text_and_normal_prices_are_unchanged():
    for text in ["اللهم اجعلنا من أهل الفجر", "الدولار=7.27دينار🔺", "", "نسبة السحب 5.20%"]:
        assert normalize(text) == text


def test_raw_text_is_not_modified_and_normalizing_twice_is_stable():
    raw = "٧ط دولار =8.55.50\nاليورو =10:13\nالمركزي 4,7741 / 3,174.8"
    copy = str(raw)
    once = normalize(raw)
    assert raw == copy
    assert normalize(once) == once


@pytest.mark.parametrize("raw, expected", [
    ("صُكـوك 💵= 8.60 دينار", "صكوك 💵= 8.60 دينار"),  # dollar_ly 983: a damma and a stretched letter
    ("عـرض", "عرض"),
    ("بـ0.3 دينار", "ب0.3 دينار"),
    ("رِزقاً واسعاً", "رزقا واسعا"),
])
def test_vowel_marks_and_stretching_are_dropped(raw, expected):
    assert normalize(raw) == expected
    assert normalize(expected) == expected
