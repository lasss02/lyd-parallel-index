"""Layout of the price audit workbook, shared by its writer and its reader.

sample_for_audit.py writes labeling/audit.xlsx with this layout and import_audit.py
reads it back, so the two never disagree on a sheet name, a column or an allowed value.
"""

from __future__ import annotations

from labeling import PRICE_MAX, PRICE_MIN

SHEET_PRICES = "الأسعار"
SHEET_INSTRUCTIONS = "التعليمات"

# Row 1 holds a one-line legend, row 2 is blank, the header is row 3, prices start on row 4.
HEADER_ROW = 3
FIRST_DATA_ROW = 4

# Read-only columns, filled by the sampler and locked in the sheet.
INFO_COLUMNS = ("row", "date_tripoli", "channel", "message_id", "text", "field", "value")
# Columns the reviewer fills in by hand.
FILL_COLUMNS = ("correct", "correct_value", "notes")
COLUMNS = INFO_COLUMNS + FILL_COLUMNS

FIELDS = ("cash", "cheque")
ANSWERS = ("yes", "no")

__all__ = ["SHEET_PRICES", "SHEET_INSTRUCTIONS", "HEADER_ROW", "FIRST_DATA_ROW", "INFO_COLUMNS",
           "FILL_COLUMNS", "COLUMNS", "FIELDS", "ANSWERS", "PRICE_MIN", "PRICE_MAX", "column_letter"]


def column_letter(name: str) -> str:
    """Spreadsheet letter of a column in the prices sheet (A, B, ...)."""
    return chr(ord("A") + COLUMNS.index(name))
