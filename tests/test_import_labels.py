"""Offline tests for src/import_labels.py and for the committed empty labels.xlsx."""

from __future__ import annotations

import csv
from collections import Counter

import pytest
from openpyxl import load_workbook

import import_labels as imp
import labeling as L
from fetch import ROOT
from labeling_helpers import sample_rows, save_labels


def _fill(path, values: dict[int, dict]):
    """values: {row number: {column: value}}; row 1 is the first message."""
    wb = load_workbook(path)
    ws = wb[L.SHEET_MESSAGES]
    for row, cols in values.items():
        for name, value in cols.items():
            ws[f"{L.column_letter(name)}{L.FIRST_DATA_ROW + row - 1}"] = value
    wb.save(path)


@pytest.fixture
def labels(tmp_path):
    rows = sample_rows(n=4, texts=["الدولار=7.34\nسطر ثاني", "اللهم", "", "خبر 3.5%"])
    return save_labels(tmp_path / "labels.xlsx", rows), rows


def _run(xlsx, out):
    return imp.main(["--xlsx", str(xlsx), "--out", str(out)])


def _read_csv(path):
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


GOOD = {
    1: {"usd_cash": 7.34, "usd_cheque": "7.9", "kind": "price", "notes": "مكتوب 7:34"},
    2: {"kind": "other"},
    3: {"kind": " Other "},
    4: {"usd_cash": 9, "kind": "news"},
}


def test_import_writes_utf8_csv(labels, tmp_path, capsys):
    xlsx, rows = labels
    _fill(xlsx, GOOD)
    out = tmp_path / "fixtures" / "labels.csv"
    assert _run(xlsx, out) == 0
    got = _read_csv(out)
    assert list(got[0]) == list(L.COLUMNS)
    assert [r["row"] for r in got] == ["1", "2", "3", "4"]
    first = got[0]
    assert first["usd_cash"] == "7.34" and first["usd_cheque"] == "7.9"
    assert first["kind"] == "price" and first["notes"] == "مكتوب 7:34"
    assert first["text"] == "الدولار=7.34\nسطر ثاني"
    assert first["channel"] == rows[0].post.channel and first["message_id"] == str(rows[0].post.message_id)
    assert first["split"] == rows[0].split
    assert got[1]["usd_cash"] == "" and got[1]["usd_cheque"] == ""
    assert got[2]["kind"] == "other"  # trimmed and lowercased
    assert got[3]["usd_cash"] == "9.0"
    assert "4 rows" in capsys.readouterr().out
    assert b"\r\n" not in out.read_bytes()


@pytest.mark.parametrize(
    "cols, reason",
    [
        ({}, "kind is empty"),
        ({"kind": "prices"}, "is not one of"),
        ({"kind": "price", "usd_cash": 0.5}, "outside 1-50"),
        ({"kind": "price", "usd_cash": 60}, "outside 1-50"),
        ({"kind": "price", "usd_cheque": "10:13"}, "is not a number"),
        ({"kind": "price", "usd_cash": "7,34"}, "is not a number"),
        ({"kind": "price", "usd_cash": "سبعة"}, "is not a number"),
        ({"kind": "price", "usd_cash": True}, "must be a number"),
    ],
)
def test_bad_row_is_reported_and_nothing_written(labels, tmp_path, capsys, cols, reason):
    xlsx, _ = labels
    _fill(xlsx, {**GOOD, 2: cols})
    out = tmp_path / "labels.csv"
    assert _run(xlsx, out) == 1
    err = capsys.readouterr().err
    assert "row 2 (sheet line 5)" in err and reason in err
    assert "nothing was written" in err
    assert not out.exists()


def test_every_bad_row_is_listed(labels, tmp_path, capsys):
    xlsx, _ = labels
    _fill(xlsx, {**GOOD, 1: {"kind": "price", "usd_cash": 99}, 3: {"kind": ""}})
    assert _run(xlsx, tmp_path / "labels.csv") == 1
    err = capsys.readouterr().err
    assert "row 1 " in err and "row 3 " in err and "2 problem(s)" in err


def test_old_csv_is_kept_when_the_sheet_has_errors(labels, tmp_path):
    xlsx, _ = labels
    out = tmp_path / "labels.csv"
    out.write_text("old labels\n", encoding="utf-8")
    _fill(xlsx, {1: {"kind": "price"}})  # rows 2-4 have no kind
    assert _run(xlsx, out) == 1
    assert out.read_text(encoding="utf-8") == "old labels\n"


def test_duplicate_row_number_is_an_error(labels, tmp_path, capsys):
    xlsx, _ = labels
    _fill(xlsx, GOOD)
    wb = load_workbook(xlsx)
    ws = wb[L.SHEET_MESSAGES]
    ws[f"{L.column_letter('row')}{L.FIRST_DATA_ROW + 1}"] = 1
    wb.save(xlsx)
    assert _run(xlsx, tmp_path / "labels.csv") == 1
    assert "appears twice" in capsys.readouterr().err


def test_wrong_header_is_a_file_error(labels, tmp_path, capsys):
    xlsx, _ = labels
    wb = load_workbook(xlsx)
    wb[L.SHEET_MESSAGES][f"{L.column_letter('kind')}{L.HEADER_ROW}"] = "type"
    wb.save(xlsx)
    assert _run(xlsx, tmp_path / "labels.csv") == 2
    assert "header" in capsys.readouterr().err


def test_missing_sheet_or_file_is_a_file_error(labels, tmp_path, capsys):
    xlsx, _ = labels
    wb = load_workbook(xlsx)
    wb[L.SHEET_MESSAGES].title = "Sheet1"
    wb.save(xlsx)
    assert _run(xlsx, tmp_path / "labels.csv") == 2
    assert _run(tmp_path / "missing.xlsx", tmp_path / "labels.csv") == 2
    (tmp_path / "labels_export.csv").write_text("a,b\n", encoding="utf-8")
    assert _run(tmp_path / "labels_export.csv", tmp_path / "labels.csv") == 2  # not an xlsx
    (tmp_path / "broken.xlsx").write_text("not a zip", encoding="utf-8")
    assert _run(tmp_path / "broken.xlsx", tmp_path / "labels.csv") == 2
    assert not (tmp_path / "labels.csv").exists()


# --------------------------------------------- the committed, still-empty file


def test_committed_labels_file_layout():
    path = ROOT / "labeling" / "labels.xlsx"
    wb = load_workbook(path)
    assert wb.sheetnames == [L.SHEET_MESSAGES, L.SHEET_INSTRUCTIONS]
    ws = wb[L.SHEET_MESSAGES]
    assert tuple(c.value for c in ws[L.HEADER_ROW]) == L.COLUMNS
    data = list(ws.iter_rows(min_row=L.FIRST_DATA_ROW, max_col=len(L.COLUMNS), values_only=True))
    data = [r for r in data if any(v is not None for v in r)]
    assert [r[0] for r in data] == list(range(1, 41))
    assert Counter(r[1] for r in data) == {"dev": 30, "test": 10}
    assert {r[2] for r in data} == {"suqalmushir", "lydollar"}
    assert {r[4][:4] for r in data} == {"2023", "2024", "2025", "2026"}
    assert len({(r[2], r[3]) for r in data}) == 40
    assert ws.protection.sheet
    assert {dv.type for dv in ws.data_validations.dataValidation} == {"decimal", "list"}
