"""Text normalization for price extraction.

`normalize(text)` returns a new string; the stored raw text is never changed.
Vowel marks, stretched letters, digits and the punctuation inside numbers are touched, in this order:

0. Vowel marks and the stretching sign "ـ" are dropped: "صُكـوك" -> "صكوك".
1. Arabic-Indic (٠-٩) and Persian (۰-۹) digits -> 0-9; "٫" -> "." and "٬" -> ",".
2. Two dots in one number, "X.YY.ZZ" -> "X.YYZZ" (5.23.25 -> 5.2325, 8.55.50 -> 8.5550);
   the last group may be one digit: "5.94.5" -> "5.945".
3. A colon used as the decimal point, only right after "=": "=10:13" -> "=10.13".
   A time such as "الساعة1:55" has no "=" and stays as it is.
4. Commas: "3,174.8" (comma groups of 3 digits, then a decimal point) is a thousands
   separator -> "3174.8"; any other comma between digits is a decimal comma:
   "4,7741" -> "4.7741", "47,741" -> "47.741". A dollar price in dinars is never in
   the thousands, so a lone comma is read as a decimal point.

Normalizing twice gives the same text as normalizing once.
"""

from __future__ import annotations

import re

_CHAR_MAP = str.maketrans(
    {
        **{chr(0x0660 + i): str(i) for i in range(10)},  # ٠١٢٣٤٥٦٧٨٩
        **{chr(0x06F0 + i): str(i) for i in range(10)},  # ۰۱۲۳۴۵۶۷۸۹
        "٫": ".",  # Arabic decimal separator
        "٬": ",",  # Arabic thousands separator
    }
)

_MARKS = re.compile("[\u0640\u064b-\u0652\u0670]")  # "ـ", the vowel marks (fathatan to sukun), the small alef
_DOUBLE_DOT = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{2})\.(\d{1,2})(?![\d.])")
_COLON_AFTER_EQUALS = re.compile(r"(=\s*)(\d{1,2}):(\d{2})(?![\d:])")
_THOUSANDS = re.compile(r"(?<![\d,.])(\d{1,3})((?:,\d{3})+)(?=\.\d)")
_DECIMAL_COMMA = re.compile(r"(?<![\d,.])(\d+),(\d+)(?![\d,])")


def normalize_digits(text: str) -> str:
    return text.translate(_CHAR_MAP)


def normalize(text: str) -> str:
    text = normalize_digits(_MARKS.sub("", text))
    text = _DOUBLE_DOT.sub(r"\1.\2\3", text)
    text = _COLON_AFTER_EQUALS.sub(r"\1\2.\3", text)
    text = _THOUSANDS.sub(lambda m: m.group(1) + m.group(2).replace(",", ""), text)
    text = _DECIMAL_COMMA.sub(r"\1.\2", text)
    return text
