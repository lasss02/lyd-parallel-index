"""Offline tests for src/import_audit.py: the checks, the Wilson interval and the CSV."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from openpyxl import load_workbook

import audit_sheet as A
import import_audit as imp
import sample_for_audit as sfa
from build_daily import AcceptedPrice
from sample_for_labeling import Post, save_workbook

TZ = ZoneInfo("Africa/Tripoli")


@pytest.fixture
def audit_xlsx(tmp_path):
    when = datetime(2026, 2, 11, 10, tzinfo=timezone.utc)
    picked = [AcceptedPrice("lydollar", 17381, when, "cash", 7.415),
              AcceptedPrice("suqalmushir", 1342, when, "cash", 9.7),
              AcceptedPrice("lydollar", 20761, when, "cheque", 9.55),
              AcceptedPrice("lydollar", 17383, when, "cash", 9.47)]
    rows = [sfa.AuditRow(i + 1, p, Post(p.channel, p.message_id, p.time, f"الدولار={p.value}", False))
            for i, p in enumerate(picked)]
    path = tmp_path / "audit.xlsx"
    save_workbook(sfa.build_workbook(rows, TZ), path)
    return path


def _fill(path, values: dict[int, dict]):
    wb = load_workbook(path)
    ws = wb[A.SHEET_PRICES]
    for row, cols in values.items():
        for name, value in cols.items():
            ws[f"{A.column_letter(name)}{A.FIRST_DATA_ROW + row - 1}"] = value
    wb.save(path)


def _run(xlsx, out):
    return imp.main(["--xlsx", str(xlsx), "--out", str(out)])


GOOD = {
    1: {"correct": "no", "notes": "سعر شركات الصرافة"},        # not a price at all
    2: {"correct": " Yes "},
    3: {"correct": "yes", "correct_value": 9.55},                # same value repeated: fine
    4: {"correct": "no", "correct_value": "9.74"},               # wrong number
}


def test_wilson_interval_matches_known_values():
    low, high = imp.wilson(10, 10)
    assert low == pytest.approx(0.7225, abs=1e-4) and high == 1.0
    low, high = imp.wilson(0, 10)
    assert low == 0.0 and high == pytest.approx(0.2775, abs=1e-4)
    low, high = imp.wilson(45, 50)
    assert (low, high) == (pytest.approx(0.7864, abs=1e-4), pytest.approx(0.9565, abs=1e-4))
    with pytest.raises(ValueError):
        imp.wilson(3, 0)


def test_import_writes_the_csv_and_prints_the_accuracy(audit_xlsx, tmp_path, capsys):
    _fill(audit_xlsx, GOOD)
    out = tmp_path / "fixtures" / "audit.csv"
    assert _run(audit_xlsx, out) == 0
    with out.open(encoding="utf-8", newline="") as fh:
        got = list(csv.DictReader(fh))
    assert list(got[0]) == list(A.COLUMNS)
    assert [(r["correct"], r["correct_value"]) for r in got] == [("no", ""), ("yes", ""), ("yes", ""), ("no", "9.74")]
    assert got[0]["value"] == "7.415" and got[0]["notes"] == "سعر شركات الصرافة"
    printed = capsys.readouterr().out
    assert "all: 2/4 correct = 50.0%" in printed
    assert "95% Wilson 15.0% - 85.0%" in printed
    assert "field cheque: 1/1" in printed and "channel lydollar: 1/3" in printed
    assert "wrong: 2 (1 wrong number, 1 not a price at all)" in printed


@pytest.mark.parametrize("cols, message", [
    ({"correct": None}, "correct is empty"),
    ({"correct": "maybe"}, "not one of yes, no"),
    ({"correct": "yes", "correct_value": 9.8}, "differs from value"),
    ({"correct": "no", "correct_value": 9.7}, "same as value"),
    ({"correct": "no", "correct_value": "9,74"}, "not a number"),
    ({"correct": "no", "correct_value": 97.4}, "outside"),
    ({"value": None}, "value (the program's price) is missing"),
    ({"field": "euro"}, "field 'euro'"),
])
def test_a_wrong_row_writes_nothing(audit_xlsx, tmp_path, capsys, cols, message):
    _fill(audit_xlsx, {**GOOD, 2: {**GOOD[2], **cols}})
    out = tmp_path / "audit.csv"
    out.write_text("older file\n", encoding="utf-8")
    assert _run(audit_xlsx, out) == 1
    err = capsys.readouterr().err
    assert "row 2 (sheet line 5)" in err and message in err
    assert out.read_text(encoding="utf-8") == "older file\n"


def test_another_audit_is_never_overwritten(audit_xlsx, tmp_path, capsys):
    _fill(audit_xlsx, GOOD)
    out = tmp_path / "audit.csv"
    first = (imp.ROOT / "data" / "ref" / "audit.csv").read_bytes()
    out.write_bytes(first)
    assert _run(audit_xlsx, out) == 2
    assert out.read_bytes() == first and "holds another audit" in capsys.readouterr().err


def test_the_same_audit_can_be_imported_again(audit_xlsx, tmp_path):
    _fill(audit_xlsx, GOOD)
    out = tmp_path / "audit.csv"
    assert _run(audit_xlsx, out) == 0
    _fill(audit_xlsx, {4: {"correct": "yes", "correct_value": None}})
    assert _run(audit_xlsx, out) == 0
    assert [r["correct"] for r in csv.DictReader(out.open(encoding="utf-8"))] == ["no", "yes", "yes", "yes"]


def test_a_missing_file_or_sheet_is_reported(tmp_path, capsys):
    assert _run(tmp_path / "nope.xlsx", tmp_path / "audit.csv") == 2
    assert "cannot open" in capsys.readouterr().err
