"""check_practice.py. The tests never spell out the answer to the practice: a correct copy is made
by selecting from the original query itself."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

import check_practice as cp

ROOT = cp.ROOT
DAILY = ROOT / "data" / "clean" / "daily.csv"
EVENTS = ROOT / "data" / "ref" / "regime_events.csv"
TODAY = date(2026, 12, 1)
BLANK_FILE = ROOT / "sql" / "practice" / "06_event_blank.sql"
COLUMNS = "period, days_with_price, parallel_avg, official_with_tax_avg, premium_with_tax_avg"


def write(tmp_path: Path, sql: str, name: str = "06_mine.sql") -> Path:
    path = tmp_path / name
    path.write_text(sql, encoding="utf-8")
    return path


def from_original(where: str = "window_days = 14", columns: str = COLUMNS) -> str:
    original = (ROOT / "sql" / "06_event_jan2026.sql").read_text(encoding="utf-8").rstrip().rstrip(";")
    return f"SELECT {columns} FROM (\n{original}\n) WHERE {where} ORDER BY first_day;\n"


def check(path: Path) -> tuple[bool, str]:
    return cp.check(path, DAILY, TODAY, EVENTS)


def test_the_practice_file_has_three_blanks_each_with_a_hint():
    sql = BLANK_FILE.read_text(encoding="utf-8")
    lines = sql.splitlines()
    assert cp.blanks(sql) == [n for n, line in enumerate(lines, 1) if line.strip().startswith(("AND ____", "round(____", "____"))]
    assert len(cp.blanks(sql)) == 3
    for k, n in enumerate(cp.blanks(sql), 1):
        above = "\n".join(lines[max(0, n - 4):n - 1])
        assert f"فراغ {k}" in above                       # the hint is right above its blank


def test_blanks_left_are_named_by_line():
    same, text = check(BLANK_FILE)
    assert not same and "3 فراغات" in text and "23, 29, 34" in text
    assert cp.blanks("SELECT 1 -- ____ in a comment is not a blank") == []


def test_the_same_result_is_a_match(tmp_path):
    same, text = check(write(tmp_path, from_original()))
    assert same and "مطابق ✅" in text and "parallel_avg" in text


def test_fewer_columns_are_fine(tmp_path):
    same, _ = check(write(tmp_path, from_original(columns="period, parallel_avg")))
    assert same


def test_a_different_window_shows_what_differs(tmp_path):
    same, text = check(write(tmp_path, from_original("window_days = 30")))
    assert not same and "مش مطابق ❌" in text
    assert "before / parallel_avg: عندك 8.7086، والأصلية 8.7968" in text


def test_a_missing_period_and_repeated_rows_are_reported(tmp_path):
    same, text = check(write(tmp_path, from_original("window_days = 14 AND period = 'before'")))
    assert not same and "ناقص سطر «after»" in text
    same, text = check(write(tmp_path, from_original("true")))       # both windows: each period twice
    assert not same and "أكثر من سطر" in text


def test_a_column_name_the_original_does_not_have(tmp_path):
    same, text = check(write(tmp_path, "SELECT 'before' AS period, 1 AS avg_rate;"))
    assert not same and "العمود «avg_rate» مش في النسخة الأصلية" in text


@pytest.mark.parametrize("sql, expected", [
    ("SELECT status AS period, avg(rate) AS parallel_avg\nFROM daily;", ["GROUP BY", "السطر 1"]),
    ("SELECT status AS period, avrg(rate) AS parallel_avg FROM daily GROUP BY status;", ["«avrg»", "«avg»"]),
    ("SELECT date AS period FROM daily\nWHERE AND rate > 1;", ["غلطة في كتابة الجملة", "«AND»", "السطر 2"]),
    ("SELECT date AS period FROM daily WHERE avg(rate) > 1;", ["WHERE"]),
    ("SELECT price AS period FROM daily;", ["العمود «price» مش موجود"]),
    ("SELECT date AS period FROM dayly;", ["«dayly»", "«daily»"]),
    ("SELECT avg(status) AS period FROM daily;", ["نوع"]),
])
def test_sql_errors_are_explained_in_plain_words(tmp_path, sql, expected):
    same, text = check(write(tmp_path, sql))
    assert not same and text.startswith("❌ خطأ في SQL:") and "رسالة DuckDB" in text
    for piece in expected:
        assert piece in text


def test_a_statement_that_is_not_a_select(tmp_path):
    # DuckDB answers every statement with a small table ("Count", "Success"): shown as a wrong column.
    same, text = check(write(tmp_path, "CREATE TABLE t AS SELECT 1 AS a;"))
    assert not same and "العمود «Count» مش في النسخة الأصلية" in text


def test_rows_in_another_order_are_not_a_match(tmp_path):
    same, text = check(write(tmp_path, from_original().replace("ORDER BY first_day", "ORDER BY first_day DESC")))
    assert not same and "ترتيب السطور" in text and "ORDER BY" in text


# --------------------------------------------------------------------------- 08: weekly


BLANK_08 = ROOT / "sql" / "practice" / "08_weekly_blank.sql"


def from_original_08(order: str = "week") -> str:
    original = (ROOT / "sql" / "08_injection_weekly.sql").read_text(encoding="utf-8").rstrip().rstrip(";")
    return f"SELECT * FROM (\n{original}\n) ORDER BY {order};\n"


def test_the_08_practice_has_five_blanks_each_with_its_hint():
    sql = BLANK_08.read_text(encoding="utf-8")
    lines = sql.splitlines()
    assert "date_trunc('week', date) AS week," in sql                 # written for the user
    left = cp.blanks(sql)
    assert len(left) == 5
    # In the file the blanks come as 2 (avg), 3 (min/max), 1 (date), 4 (group), 5 (order).
    for k, n in zip([2, 3, 1, 4, 5], left, strict=True):
        above = "\n".join(lines[max(0, n - 4):n - 1])
        assert f"فراغ {k}" in above
    assert "BETWEEN" in "\n".join(lines[left[2] - 4:left[2]])
    assert cp.ORIGINALS["08"].practice == BLANK_08


def test_08_by_number_and_its_blanks(capsys):
    assert cp.practice_path("08") == BLANK_08 and cp.practice_path("06") == BLANK_FILE
    assert cp.main(["08", "--today", "2026-12-01"]) == 1
    assert "5 فراغات" in capsys.readouterr().out
    assert cp.main(["10", "--today", "2026-12-01"]) == 2
    assert "no practice 10" in capsys.readouterr().err


def test_08_the_same_result_is_a_match(tmp_path):
    same, text = check(write(tmp_path, from_original_08(), "08_mine.sql"))
    assert same and "مطابق ✅ (نفس نتيجة 08_injection_weekly.sql)" in text


def test_08_another_order_or_range_is_not_a_match(tmp_path):
    same, text = check(write(tmp_path, from_original_08("avg_rate"), "08_mine.sql"))
    assert not same and "ترتيب السطور" in text
    shorter = from_original_08().replace("DATE '2026-05-15'", "DATE '2026-05-10'")
    same, text = check(write(tmp_path, shorter, "08_mine.sql"))
    assert not same and "2026-05-11 00:00:00" in text                  # the last week is missing


def test_main_exit_codes(tmp_path, capsys):
    args = ["--today", "2026-12-01"]
    assert cp.main([str(write(tmp_path, from_original()))] + args) == 0
    assert cp.main([str(BLANK_FILE)] + args) == 1
    assert cp.main([str(write(tmp_path, "SELECT 1 AS period;", "07_other.sql"))] + args) == 2
    assert cp.main([str(tmp_path / "06_missing.sql")] + args) == 2
    assert "no original query for 07_other.sql" in capsys.readouterr().err


# --------------------------------------------------------------------------- 09: cheque by month


BLANK_09 = ROOT / "sql" / "practice" / "09_cheque_blank.sql"


def from_original_09(order: str = "month") -> str:
    original = (ROOT / "sql" / "09_cheque_monthly.sql").read_text(encoding="utf-8").rstrip().rstrip(";")
    return f"SELECT * FROM (\n{original}\n) ORDER BY {order};\n"


def test_the_09_practice_has_six_blanks_each_with_its_hint():
    sql = BLANK_09.read_text(encoding="utf-8")
    lines = sql.splitlines()
    left = cp.blanks(sql)
    assert len(left) == 6
    # In the file the blanks come as 1 (month), 3 (averages), 4 (gap), 2 (where), 5 (group), 6 (order).
    for k, n in zip([1, 3, 4, 2, 5, 6], left, strict=True):
        above = "\n".join(lines[max(0, n - 4):n - 1])
        assert f"فراغ {k}" in above
    for name in ("month", "days", "cash_avg", "cheque_avg", "gap_pct"):
        assert name in sql
    assert "IS NOT NULL" not in sql and "date_trunc" not in sql       # the answers are not given
    assert cp.ORIGINALS["09"].practice == BLANK_09 and cp.practice_path("09") == BLANK_09


def test_09_blanks_left_and_a_match(tmp_path, capsys):
    assert cp.main(["09", "--today", "2026-12-01"]) == 1
    assert "6 فراغات" in capsys.readouterr().out
    same, text = check(write(tmp_path, from_original_09(), "09_mine.sql"))
    assert same and "مطابق ✅ (نفس نتيجة 09_cheque_monthly.sql)" in text


def test_09_another_order_or_a_rounded_gap_is_not_a_match(tmp_path):
    same, text = check(write(tmp_path, from_original_09("gap_pct"), "09_mine.sql"))
    assert not same and "ترتيب السطور" in text
    # The gap from the rounded averages, which the hint warns about, differs.
    rounded_gap = from_original_09().replace(
        "round((avg(cheque_rate) - avg(rate)) / avg(rate) * 100, 2)", "round((cheque_avg - cash_avg) / cash_avg * 100, 2)")
    assert rounded_gap != from_original_09()
    same, _ = check(write(tmp_path, rounded_gap, "09_mine.sql"))
    assert not same
