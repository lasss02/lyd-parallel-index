"""Check the filled labeling/labels.xlsx and turn it into tests/fixtures/labels.csv.

All-or-nothing: every row is checked first; if any row is wrong, each problem is
printed with its row number and nothing is written (an older labels.csv stays
as it was). The CSV is UTF-8, one line per message, same columns as the sheet.

Usage:
    python src/import_labels.py [--xlsx labeling/labels.xlsx] [--out tests/fixtures/labels.csv]
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import re
import sys
import tempfile
import zipfile
from datetime import date, datetime, time
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from fetch import ROOT
from labeling import (
    COLUMNS,
    FIRST_DATA_ROW,
    HEADER_ROW,
    KINDS,
    PRICE_MAX,
    PRICE_MIN,
    SHEET_MESSAGES,
    SPLITS,
)

DEFAULT_XLSX = ROOT / "labeling" / "labels.xlsx"
DEFAULT_OUT = ROOT / "tests" / "fixtures" / "labels.csv"

# A price typed as text: digits with an optional decimal point, nothing else.
_PRICE_TEXT = re.compile(r"\d+(\.\d+)?")


class LabelsFileError(Exception):
    """The workbook itself can't be read (missing, wrong sheet, wrong header)."""


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _parse_price(value, column: str) -> tuple[float | None, str | None]:
    """(price, None) or (None, reason). A blank cell is a valid "no price"."""
    if _blank(value):
        return None, None
    if isinstance(value, bool) or isinstance(value, (datetime, date, time)):
        return None, f"{column} must be a number, found {value!r}"
    if isinstance(value, str):
        text = value.strip()
        if not _PRICE_TEXT.fullmatch(text):
            return None, f"{column} {text!r} is not a number (write it like 7.34, with a dot)"
        value = float(text)
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return None, f"{column} must be a number, found {value!r}"
    if not PRICE_MIN <= value <= PRICE_MAX:
        return None, f"{column} {value:g} is outside {PRICE_MIN}-{PRICE_MAX}"
    return float(value), None


def _format_price(value: float | None) -> str:
    # repr keeps every digit typed (7.345 stays 7.345) without float noise.
    return "" if value is None else repr(value)


def read_labels(xlsx: Path) -> tuple[list[dict], list[str]]:
    """(rows, errors). Rows are ready for the CSV; errors name the sheet row."""
    try:
        # data_only: a cell holding a formula gives its last computed value.
        wb = load_workbook(xlsx, data_only=True)
    except (OSError, zipfile.BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
        raise LabelsFileError(f"cannot open {xlsx}: {exc}") from exc
    try:
        if SHEET_MESSAGES not in wb.sheetnames:
            raise LabelsFileError(f"{xlsx} has no sheet named {SHEET_MESSAGES!r}")
        ws = wb[SHEET_MESSAGES]
        sheet_rows = list(ws.iter_rows(min_row=HEADER_ROW, max_col=len(COLUMNS), values_only=True))
    finally:
        wb.close()

    header = tuple(sheet_rows[0]) if sheet_rows else ()
    header = tuple(h.strip() if isinstance(h, str) else h for h in header)
    if header != COLUMNS:
        raise LabelsFileError(f"row {HEADER_ROW} of {SHEET_MESSAGES!r} must be the header {list(COLUMNS)}, "
                              f"found {list(header)}")

    rows: list[dict] = []
    errors: list[str] = []
    seen_rows: set[int] = set()
    seen_posts: set[tuple[str, int]] = set()
    for offset, values in enumerate(sheet_rows[1:]):
        excel_row = FIRST_DATA_ROW + offset
        cell = dict(zip(COLUMNS, values, strict=True))
        if all(_blank(v) for v in values):
            continue  # trailing empty rows
        where = f"row {cell['row']} (sheet line {excel_row})"
        problems: list[str] = []

        if not isinstance(cell["row"], int) or isinstance(cell["row"], bool):
            problems.append(f"row number {cell['row']!r} is missing or not a whole number")
        elif cell["row"] in seen_rows:
            problems.append(f"row number {cell['row']} appears twice")
        if cell["split"] not in SPLITS:
            problems.append(f"split {cell['split']!r} is not one of {', '.join(SPLITS)}")
        if _blank(cell["channel"]) or not isinstance(cell["message_id"], int):
            problems.append("channel or message_id is missing")
        elif (cell["channel"], cell["message_id"]) in seen_posts:
            problems.append(f"message {cell['channel']}/{cell['message_id']} appears twice")

        kind = cell["kind"].strip().lower() if isinstance(cell["kind"], str) else cell["kind"]
        if _blank(kind):
            problems.append("kind is empty (every row needs one)")
        elif kind not in KINDS:
            problems.append(f"kind {cell['kind']!r} is not one of {', '.join(KINDS)}")

        prices = {}
        for column in ("usd_cash", "usd_cheque"):
            prices[column], reason = _parse_price(cell[column], column)
            if reason:
                problems.append(reason)

        if problems:
            errors.extend(f"{where}: {p}" for p in problems)
            continue
        seen_rows.add(cell["row"])
        seen_posts.add((cell["channel"], cell["message_id"]))
        rows.append({
            "row": cell["row"],
            "split": cell["split"],
            "channel": cell["channel"],
            "message_id": cell["message_id"],
            "date_tripoli": "" if cell["date_tripoli"] is None else str(cell["date_tripoli"]),
            "text": "" if cell["text"] is None else str(cell["text"]),
            "usd_cash": _format_price(prices["usd_cash"]),
            "usd_cheque": _format_price(prices["usd_cheque"]),
            "kind": kind,
            "notes": "" if cell["notes"] is None else str(cell["notes"]).strip(),
        })

    if not rows and not errors:
        errors.append(f"{SHEET_MESSAGES!r} has no messages below the header")
    return rows, errors


def write_csv(rows: list[dict], out: Path) -> None:
    """UTF-8, "\\n" line ends; written to a temp file then renamed into place."""
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".labels-", suffix=".csv", dir=out.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(COLUMNS), lineterminator="\n")
            writer.writeheader()
            writer.writerows(sorted(rows, key=lambda r: r["row"]))
        os.replace(tmp, out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--xlsx", type=Path, default=DEFAULT_XLSX)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)

    try:
        rows, errors = read_labels(args.xlsx)
    except LabelsFileError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        print(f"{len(errors)} problem(s) found; nothing was written. Fix them in {args.xlsx} and run again.",
              file=sys.stderr)
        return 1
    try:
        write_csv(rows, args.out)
    except OSError as exc:
        print(f"ERROR: cannot write {args.out}: {exc}", file=sys.stderr)
        return 2
    kinds = {k: sum(1 for r in rows if r["kind"] == k) for k in KINDS}
    print(f"wrote {args.out}: {len(rows)} rows (" + ", ".join(f"{k}: {n}" for k, n in kinds.items()) + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())
