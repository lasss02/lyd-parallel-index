"""Layout of the manual labeling workbook, shared by its writer and its reader.

sample_for_labeling.py writes labeling/labels.xlsx with this layout and
import_labels.py reads it back, so the two can never disagree on a sheet name,
a column or the allowed values.
"""

from __future__ import annotations

SHEET_MESSAGES = "الرسائل"
SHEET_INSTRUCTIONS = "التعليمات"

# Row 1 holds a one-line legend, row 2 is blank, the header is row 3 and the
# messages start on row 4.
HEADER_ROW = 3
FIRST_DATA_ROW = 4

# Read-only columns, filled by the sampler and locked in the sheet.
INFO_COLUMNS = ("row", "split", "channel", "message_id", "date_tripoli", "text")
# Columns the person labeling fills in by hand.
FILL_COLUMNS = ("usd_cash", "usd_cheque", "kind", "notes")
COLUMNS = INFO_COLUMNS + FILL_COLUMNS

SPLITS = ("dev", "test")
KINDS = ("price", "official", "news", "other")

# A dinar price per dollar outside this range is a typo, not a price.
PRICE_MIN = 1
PRICE_MAX = 50


def column_letter(name: str) -> str:
    """Spreadsheet letter of a column in the messages sheet (A, B, ...)."""
    return chr(ord("A") + COLUMNS.index(name))
