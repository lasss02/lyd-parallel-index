"""src/evaluate.py and src/check_archive.py (offline, synthetic files)."""

from __future__ import annotations

import csv

import pytest

import check_archive
import evaluate as ev
from labeling import COLUMNS
from labeling_helpers import record, write_raw


def _labels(path, rows):
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(COLUMNS), lineterminator="\n")
        w.writeheader()
        for i, r in enumerate(rows, 1):
            w.writerow({"row": i, "channel": "lydollar", "message_id": i, "date_tripoli": "2025-01-01 10:00",
                        "notes": "", "usd_cash": "", "usd_cheque": "", **r})
    return path


ROWS = [
    {"split": "dev", "text": "دولار =7.10", "usd_cash": "7.1", "kind": "price"},             # right
    {"split": "dev", "text": "دولار =7.20", "usd_cash": "7.25", "kind": "price"},            # wrong value
    {"split": "dev", "text": "دولار بشيك الوحدة =7.40", "usd_cheque": "7.4", "kind": "price"},  # missed
    {"split": "dev", "text": "اللهم", "kind": "news"},                                        # kind wrong
    {"split": "test", "text": "SECRET دولار =9.10", "usd_cash": "9.5", "kind": "price"},
]


def test_scores_count_a_wrong_value_as_both_extra_and_missed(tmp_path):
    report = ev.evaluate(ev.load_labels(_labels(tmp_path / "l.csv", ROWS), "dev"))
    cash, cheque = report.scores["usd_cash"], report.scores["usd_cheque"]
    assert (cash.tp, cash.fp, cash.fn) == (1, 1, 1)
    assert cash.precision == 0.5 and cash.recall == 0.5
    assert (cheque.tp, cheque.fp, cheque.fn) == (0, 0, 1) and cheque.precision is None
    assert report.kind_correct == 3 and not report.meets_bar()


def test_dev_prints_every_mistake_with_row_and_reason(tmp_path, capsys):
    assert ev.main(["--labels", str(_labels(tmp_path / "l.csv", ROWS))]) == 1
    out = capsys.readouterr().out
    assert "row 2: usd_cash expected 7.25, got 7.2: picked USD 7.2 (cash)" in out
    assert "row 3: usd_cheque expected 7.4, got blank: dollar prices found but none counts as general" in out
    assert "bank=الوحدة" in out
    assert "row 4: kind expected news, got other" in out
    assert "SECRET" not in out


def test_test_split_prints_totals_only(tmp_path, capsys):
    assert ev.main(["--split", "test", "--labels", str(_labels(tmp_path / "l.csv", ROWS))]) == 0
    out = capsys.readouterr().out
    assert "split test: 1 rows" in out and "precision" in out
    assert "row 1" not in out and "SECRET" not in out and "expected" not in out


def test_missing_split_is_an_error(tmp_path, capsys):
    rows = [r for r in ROWS if r["split"] == "dev"]
    assert ev.main(["--split", "test", "--labels", str(_labels(tmp_path / "l.csv", rows))]) == 2


@pytest.mark.parametrize("name", ["labels.csv", "labels_dollar_ly.csv"])
def test_dev_labels_are_read_without_a_mistake(name):
    """The committed dev labels; never the test rows."""
    report = ev.evaluate(ev.load_labels(ev.DEFAULT_LABELS.with_name(name), "dev"))
    assert report.meets_bar() and not report.errors, report.errors


# ------------------------------------------------------------- check_archive


def test_check_archive_prints_counts_and_hides_test_posts(tmp_path, capsys):
    raw = tmp_path / "raw"
    write_raw(raw, [
        record("lydollar", 1, "2025-03-01T10:00:00+00:00", "💵الدولار=7.27دينار"),
        record("lydollar", 2, "2025-03-02T10:00:00+00:00", "💵الدولار=0.50دينار"),       # implausible, shown
        record("lydollar", 3, "2025-03-03T10:00:00+00:00", "💵الدولار=95.5دينار"),       # implausible, a test row
        record("suqalmushir", 4, "2024-03-03T10:00:00+00:00", "دولار =5.5.50"),          # unread shape
        record("suqalmushir", 5, "2024-03-04T10:00:00+00:00", "اللهم"),
    ])
    labels = _labels(tmp_path / "l.csv", [{"split": "test", "text": "x", "kind": "price", "message_id": 3}])
    before = sorted(p.name for p in tmp_path.rglob("*"))
    assert check_archive.main(["--raw-dir", str(raw), "--labels", str(labels)]) == 0
    out = capsys.readouterr().out
    assert sorted(p.name for p in tmp_path.rglob("*")) == before  # wrote nothing
    assert "| lydollar | 2025 | 3 | 3 |" in out
    assert "| suqalmushir | 2024 | 2 | 0 |" in out
    assert "outside 3-30: 2" in out
    assert "lydollar/2 usd_cash=0.5" in out and "lydollar/3" not in out
    assert "دولار =N.N" in out
    assert "not grounded in the normalized text: 0" in out


def test_check_archive_hides_the_test_rows_of_both_label_files():
    hidden = check_archive.test_keys(*check_archive.DEFAULT_LABELS)
    assert len(hidden) == 15 and {channel for channel, _ in hidden} == {"suqalmushir", "lydollar", "dollar_ly"}


def test_line_shape():
    assert check_archive.line_shape("💵الدولار= 7.27 دينار🔺") == "الدولار= N دينار"
