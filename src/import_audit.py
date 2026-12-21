"""Check the filled labeling/audit.xlsx, print the accuracy, and write data/ref/audit.csv.

All-or-nothing: every row is checked first; if any row is wrong, each problem is printed
with its row number and nothing is written (an older audit.csv stays as it was). A file that
holds another audit (other prices) is never written over: a second audit needs its own --out.

Accuracy = rows marked "yes" / all rows, with a 95% Wilson score interval, overall and
per field and channel. The 50 rows are spread equally over channel and year, so this is
the accuracy of that spread, not weighted by how many prices each group has.

Usage:
    python src/import_audit.py [--xlsx labeling/audit.xlsx] [--out data/ref/audit.csv]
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
from collections import defaultdict
from datetime import date, datetime, time
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from audit_sheet import ANSWERS, COLUMNS, FIELDS, FIRST_DATA_ROW, HEADER_ROW, PRICE_MAX, PRICE_MIN, SHEET_PRICES
from fetch import ROOT

DEFAULT_XLSX = ROOT / "labeling" / "audit.xlsx"
DEFAULT_OUT = ROOT / "data" / "ref" / "audit.csv"
Z_95 = 1.959963984540054  # two-sided 95% normal quantile

_NUMBER_TEXT = re.compile(r"\d+(\.\d+)?")


class AuditFileError(Exception):
    """The workbook itself can't be read (missing, wrong sheet, wrong header)."""


def wilson(successes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """Wilson score interval for a proportion (successes out of n)."""
    if n <= 0 or not 0 <= successes <= n:
        raise ValueError(f"need 0 <= successes <= n and n > 0, got {successes}/{n}")
    p = successes / n
    z2 = z * z
    center = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    # At 0 or n the bound is exactly 0 or 1; computed, it can miss by a rounding error.
    low = 0.0 if successes == 0 else max(0.0, center - half)
    high = 1.0 if successes == n else min(1.0, center + half)
    return low, high


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value, column: str, low: float, high: float) -> tuple[float | None, str | None]:
    """(number, None) or (None, reason). A blank cell gives (None, None)."""
    if _blank(value):
        return None, None
    if isinstance(value, bool) or isinstance(value, (datetime, date, time)):
        return None, f"{column} must be a number, found {value!r}"
    if isinstance(value, str):
        text = value.strip()
        if not _NUMBER_TEXT.fullmatch(text):
            return None, f"{column} {text!r} is not a number (write it like 7.34, with a dot)"
        value = float(text)
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return None, f"{column} must be a number, found {value!r}"
    if not low <= value <= high:
        return None, f"{column} {value:g} is outside {low:g}-{high:g}"
    return float(value), None


def _format_number(value: float | None) -> str:
    return "" if value is None else repr(value)


def read_audit(xlsx: Path) -> tuple[list[dict], list[str]]:
    """(rows, errors). Rows are ready for the CSV; errors name the sheet row."""
    try:
        wb = load_workbook(xlsx, data_only=True)
    except (OSError, zipfile.BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
        raise AuditFileError(f"cannot open {xlsx}: {exc}") from exc
    try:
        if SHEET_PRICES not in wb.sheetnames:
            raise AuditFileError(f"{xlsx} has no sheet named {SHEET_PRICES!r}")
        sheet_rows = list(wb[SHEET_PRICES].iter_rows(min_row=HEADER_ROW, max_col=len(COLUMNS), values_only=True))
    finally:
        wb.close()

    header = tuple(h.strip() if isinstance(h, str) else h for h in (sheet_rows[0] if sheet_rows else ()))
    if header != COLUMNS:
        raise AuditFileError(f"row {HEADER_ROW} of {SHEET_PRICES!r} must be the header {list(COLUMNS)}, "
                             f"found {list(header)}")

    rows: list[dict] = []
    errors: list[str] = []
    seen_rows: set[int] = set()
    seen_prices: set[tuple] = set()
    for offset, values in enumerate(sheet_rows[1:]):
        cell = dict(zip(COLUMNS, values, strict=True))
        if all(_blank(v) for v in values):
            continue  # trailing empty rows
        where = f"row {cell['row']} (sheet line {FIRST_DATA_ROW + offset})"
        problems: list[str] = []

        if not isinstance(cell["row"], int) or isinstance(cell["row"], bool):
            problems.append(f"row number {cell['row']!r} is missing or not a whole number")
        elif cell["row"] in seen_rows:
            problems.append(f"row number {cell['row']} appears twice")
        field = cell["field"]
        if field not in FIELDS:
            problems.append(f"field {field!r} is not one of {', '.join(FIELDS)}")
        if _blank(cell["channel"]) or not isinstance(cell["message_id"], int):
            problems.append("channel or message_id is missing")
        elif (cell["channel"], cell["message_id"], field) in seen_prices:
            problems.append(f"price {cell['channel']}/{cell['message_id']} {field} appears twice")
        value, reason = _number(cell["value"], "value", PRICE_MIN, PRICE_MAX)
        if reason or value is None:
            problems.append(reason or "value (the program's price) is missing")

        answer = cell["correct"].strip().lower() if isinstance(cell["correct"], str) else cell["correct"]
        correct_value, reason = _number(cell["correct_value"], "correct_value", PRICE_MIN, PRICE_MAX)
        if reason:
            problems.append(reason)
        if _blank(answer):
            problems.append("correct is empty (every row needs yes or no)")
        elif answer not in ANSWERS:
            problems.append(f"correct {cell['correct']!r} is not one of {', '.join(ANSWERS)}")
        elif answer == "yes" and correct_value is not None and correct_value != value:
            problems.append(f"correct is yes but correct_value {correct_value:g} differs from value {value:g}")
        elif answer == "no" and correct_value is not None and correct_value == value:
            problems.append(f"correct is no but correct_value {correct_value:g} is the same as value")

        if problems:
            errors.extend(f"{where}: {p}" for p in problems)
            continue
        seen_rows.add(cell["row"])
        seen_prices.add((cell["channel"], cell["message_id"], field))
        rows.append({
            "row": cell["row"],
            "date_tripoli": "" if cell["date_tripoli"] is None else str(cell["date_tripoli"]),
            "channel": cell["channel"],
            "message_id": cell["message_id"],
            "text": "" if cell["text"] is None else str(cell["text"]),
            "field": field,
            "value": _format_number(value),
            "correct": answer,
            # "yes" with a repeated value is stored blank: correct_value is only for "no".
            "correct_value": _format_number(correct_value) if answer == "no" else "",
            "notes": "" if cell["notes"] is None else str(cell["notes"]).strip(),
        })

    if not rows and not errors:
        errors.append(f"{SHEET_PRICES!r} has no prices below the header")
    return rows, errors


def summary(rows: list[dict]) -> list[str]:
    """Accuracy with its 95% Wilson interval: overall, then per field and per channel."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups["all"].append(r)
        groups[f"field {r['field']}"].append(r)
        groups[f"channel {r['channel']}"].append(r)
    lines = []
    for name in ["all"] + sorted(g for g in groups if g != "all"):
        group = groups[name]
        ok = sum(1 for r in group if r["correct"] == "yes")
        low, high = wilson(ok, len(group))
        lines.append(f"{name}: {ok}/{len(group)} correct = {ok / len(group):.1%} "
                     f"(95% Wilson {low:.1%} - {high:.1%})")
    wrong = [r for r in rows if r["correct"] == "no"]
    not_price = sum(1 for r in wrong if not r["correct_value"])
    lines.append(f"wrong: {len(wrong)} ({len(wrong) - not_price} wrong number, {not_price} not a price at all)")
    return lines


def holds_another_audit(rows: list[dict], out: Path) -> bool:
    if not out.exists():
        return False
    with out.open(encoding="utf-8", newline="") as fh:
        there = {(r.get("channel"), r.get("message_id"), r.get("field")) for r in csv.DictReader(fh)}
    return there != {(r["channel"], str(r["message_id"]), r["field"]) for r in rows}


def write_csv(rows: list[dict], out: Path) -> None:
    """UTF-8, "\\n" line ends; written to a temp file then renamed into place."""
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".audit-", suffix=".csv", dir=out.parent)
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
        rows, errors = read_audit(args.xlsx)
    except AuditFileError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        print(f"{len(errors)} problem(s) found; nothing was written. Fix them in {args.xlsx} and run again.",
              file=sys.stderr)
        return 1
    try:
        if holds_another_audit(rows, args.out):
            print(f"ERROR: {args.out} holds another audit; nothing was written. Give this one its own file with --out.",
                  file=sys.stderr)
            return 2
        write_csv(rows, args.out)
    except OSError as exc:
        print(f"ERROR: cannot write {args.out}: {exc}", file=sys.stderr)
        return 2
    print(f"wrote {args.out}: {len(rows)} rows")
    for line in summary(rows):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
