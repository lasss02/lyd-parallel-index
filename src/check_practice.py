"""Check a practice query (sql/practice/) against the original query it copies.

    python src/check_practice.py                                  # sql/practice/06_event_blank.sql
    python src/check_practice.py 08                               # sql/practice/08_weekly_blank.sql
    python src/check_practice.py sql/practice/06_event_blank.sql

Runs both on daily.csv the same way run_sql.py does (read-only, today left out), then prints
"مطابق ✅" or what differs. The original's rows are first narrowed to the ones the practice is about
(06: window_days = 14) and to the columns the practice query returns; the order of the rows must
be the original's too. A blank left unfilled or an SQL error is explained in plain words, with
DuckDB's own message under it.

Exit code: 0 the same, 1 not the same (or blanks, or an SQL error), 2 a file cannot be read.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import duckdb
import yaml

import run_sql
from fetch import ROOT

BLANK = "____"


@dataclass(frozen=True)
class Original:
    sql_file: Path
    practice: Path                             # the practice file with blanks
    keep: dict = field(default_factory=dict)   # column -> value: the original's rows that count
    key: str = "period"                        # the column that names a row


# Practice files, by the number they start with, and the query each one copies.
PRACTICE = ROOT / "sql" / "practice"
ORIGINALS = {
    "06": Original(ROOT / "sql" / "06_event_jan2026.sql", PRACTICE / "06_event_blank.sql",
                   {"window_days": 14}, "period"),
    "08": Original(ROOT / "sql" / "08_injection_weekly.sql", PRACTICE / "08_weekly_blank.sql", {}, "week"),
    "09": Original(ROOT / "sql" / "09_cheque_monthly.sql", PRACTICE / "09_cheque_blank.sql", {}, "month"),
}
DEFAULT_PRACTICE = ORIGINALS["06"].practice


def practice_path(arg: str | Path) -> Path:
    """A practice file, or its number ("06", "08", "09") for the practice file in sql/practice/."""
    text = str(arg)
    if re.fullmatch(r"\d\d", text):
        if text not in ORIGINALS:
            raise ValueError(f"no practice {text}: the practices are " + ", ".join(sorted(ORIGINALS)))
        return ORIGINALS[text].practice
    return Path(arg)


def blanks(sql: str) -> list[int]:
    """Line numbers (from 1) that still have a blank, comments left aside."""
    return [n for n, line in enumerate(sql.splitlines(), 1) if BLANK in line.split("--", 1)[0]]


def _quoted(text: str) -> str:
    m = re.search(r'"([^"]*)"', text)
    return m.group(1) if m else ""


def explain(exc: duckdb.Error, sql: str) -> str:
    """A DuckDB error in plain words (Libyan Arabic), then where it is and DuckDB's own message."""
    msg = str(exc)
    first = msg.splitlines()[0]
    suggestion = re.search(r'Did you mean "([^"]+)"', msg)
    hint = f" (يمكن تقصد «{suggestion.group(1)}»؟)" if suggestion else ""

    if "must appear in the GROUP BY clause" in msg:
        plain = (f"العمود «{_quoted(first)}» مستعمل وحده، وهو مش في GROUP BY ولا داخل دالة تجميع "
                 "(زي المتوسط ولا العدد). لما تجمّع الصفوف، كل عمود تختاره يا يكون في GROUP BY "
                 "يا داخل دالة تجميع.")
    elif "WHERE clause cannot contain aggregates" in msg:
        plain = ("فيه دالة تجميع (زي المتوسط ولا العدد) داخل WHERE. الـ WHERE يختار الصفوف وحدة وحدة "
                 "قبل التجميع، فما يقدرش يستعمل متوسط.")
    elif "Referenced column" in msg:
        plain = f"العمود «{_quoted(first)}» مش موجود هني{hint}. شوف أسماء الأعمدة في days."
    elif "Scalar Function with name" in msg or "Aggregate Function with name" in msg:
        name = re.search(r"Function with name (\S+) does not exist", first)
        plain = f"ما فيش دالة اسمها «{name.group(1) if name else ''}» في DuckDB{hint}."
    elif "Table with name" in msg:
        name = re.search(r"Table with name (\S+) does not exist", first)
        plain = (f"ما فيش جدول اسمه «{name.group(1) if name else ''}»{hint}. "
                 "الجداول الموجودة: daily و regime_events.")
    elif "No function matches the given name and argument types" in msg:
        plain = ("الدالة موجودة، لكن القيمة اللي عطيتها ليها من نوع ما تقبلهش "
                 "(مثلًا متوسط لعمود فيه نص، مش أرقام).")
    elif isinstance(exc, duckdb.ParserException):
        near = _quoted(first)
        plain = (f"فيه غلطة في كتابة الجملة قريب من «{near}»." if near else "فيه غلطة في كتابة الجملة.")
        plain += " شوف الكلمات والفواصل والأقواس، وإن كل AND بين شرطين."
    elif isinstance(exc, duckdb.ConversionException):
        plain = "فيه قيمة ما تتحوّلش للنوع المطلوب (مثلًا تاريخ مكتوب غلط)."
    else:
        plain = "فيه خطأ في الاستعلام."

    lines = [f"❌ خطأ في SQL: {plain}"]
    where = re.search(r"LINE (\d+):", msg)
    if where:
        n = int(where.group(1))
        src = sql.splitlines()
        if 1 <= n <= len(src):
            lines.append(f"   السطر {n}: {src[n - 1].strip()}")
    lines.append(f"   (رسالة DuckDB: {first})")
    return "\n".join(lines)


def original_for(practice: Path) -> Original:
    prefix = practice.name[:2]
    if prefix not in ORIGINALS:
        raise ValueError(f"no original query for {practice.name}: practice files start with "
                         + ", ".join(sorted(ORIGINALS)))
    return ORIGINALS[prefix]


def _same(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=0, abs_tol=1e-9)
    return a == b


def compare(mine: tuple[list[str], list[tuple]], theirs: tuple[list[str], list[tuple]],
            original: Original) -> list[str]:
    """What differs, in plain words; empty if the same."""
    my_cols, my_rows = mine
    cols, rows = theirs
    rows = [dict(zip(cols, r, strict=True)) for r in rows]
    rows = [r for r in rows if all(r.get(c) == v for c, v in original.keep.items())]

    unknown = [c for c in my_cols if c not in cols]
    if unknown:
        return [f"العمود «{c}» مش في النسخة الأصلية. أسماء الأعمدة لازم تكون نفسها (شوف AS): "
                + ", ".join(c for c in cols if c not in original.keep) for c in unknown]
    if original.key not in my_cols:
        return [f"لازم يكون فيه عمود «{original.key}» باش نقارنوا كل سطر بسطره في الأصلية."]

    diffs = []
    mine_by_key = {dict(zip(my_cols, r, strict=True))[original.key]: dict(zip(my_cols, r, strict=True)) for r in my_rows}
    theirs_by_key = {r[original.key]: r for r in rows}
    if len(mine_by_key) != len(my_rows):
        diffs.append(f"نفس قيمة «{original.key}» طالعة في أكثر من سطر: عندك {len(my_rows)} سطور، "
                     f"والأصلية فيها {len(rows)}. هل الصفوف متجمّعة حسب {original.key}؟")
    for key in theirs_by_key:
        if key not in mine_by_key:
            diffs.append(f"ناقص سطر «{key}».")
    for key in mine_by_key:
        if key not in theirs_by_key:
            diffs.append(f"عندك سطر «{key}» زايد، مش في الأصلية.")
    for key, r in theirs_by_key.items():
        if key in mine_by_key:
            for c in my_cols:
                if not _same(mine_by_key[key][c], r[c]):
                    diffs.append(f"{run_sql._cell(key)} / {c}: عندك {run_sql._cell(mine_by_key[key][c]) or 'NULL'}، "
                                 f"والأصلية {run_sql._cell(r[c]) or 'NULL'}")
    if not diffs:
        my_order = [dict(zip(my_cols, r, strict=True))[original.key] for r in my_rows]
        their_order = [r[original.key] for r in rows]
        if my_order != their_order:
            diffs.append("الأرقام صح، لكن ترتيب السطور مش زي الأصلية: عندك "
                         + "، ".join(run_sql._cell(k) for k in my_order[:3]) + (" …" if len(my_order) > 3 else "")
                         + " والأصلية " + "، ".join(run_sql._cell(k) for k in their_order[:3])
                         + (" …" if len(their_order) > 3 else "") + " — شوف ORDER BY.")
    return diffs


def check(practice: Path, daily_csv: Path, today: date, events_csv: Path) -> tuple[bool, str]:
    """(the same?, what to print)."""
    sql = practice.read_text(encoding="utf-8")
    left = blanks(sql)
    if left:
        count = "فراغ واحد ما تعبّاش" if len(left) == 1 else f"{len(left)} فراغات ما تعبّوش"
        return False, (f"لسه فيه {count} ({BLANK})، في السطر: "
                       + ", ".join(map(str, left)) + ". عبّيهم وعاود.")
    original = original_for(practice)
    try:
        mine = run_sql.run(practice, daily_csv, today, events_csv)
    except duckdb.Error as exc:
        return False, explain(exc, sql)
    except ValueError:
        return False, "❌ الملف ما يرجّعش جدول: لازم آخر جملة فيه تكون SELECT."
    theirs = run_sql.run(original.sql_file, daily_csv, today, events_csv)
    diffs = compare(mine, theirs, original)
    table = run_sql.format_table(*mine)
    if not diffs:
        kept = "".join(f"، {c} = {v}" for c, v in original.keep.items())
        return True, f"{table}\n\nمطابق ✅ (نفس نتيجة {original.sql_file.name}{kept})"
    return False, f"{table}\n\nمش مطابق ❌. الفرق مع {original.sql_file.name}:\n" + "\n".join(f"  - {d}" for d in diffs)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("practice", nargs="?", default=str(DEFAULT_PRACTICE),
                        help="a practice file, or its number: 06, 08, 09")
    parser.add_argument("--daily", type=Path, default=ROOT / "data" / "clean" / "daily.csv")
    parser.add_argument("--events", type=Path, default=run_sql.DEFAULT_EVENTS)
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    try:
        today = args.today or run_sql.tripoli_today(args.config)
        same, text = check(practice_path(args.practice), args.daily, today, args.events)
    except (OSError, ValueError, yaml.YAMLError, duckdb.Error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(text)
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
