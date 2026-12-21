"""Pick 50 accepted prices at random and write them to labeling/audit.xlsx for a hand check.

Read-only on data/raw. "Accepted" means exactly what build_daily.py uses: a usd_cash
quote kept in its day (checks 1-3 passed and not outside the band) or a usd_cheque
that passed checks 1-3. The pick is random but repeatable: a fixed SEED, the same
fixed snapshot of the archive as the labeling sample (SNAPSHOT_FETCHED_UNTIL), and
prices sorted before any random draw.

How the 50 are chosen:
  1. no post that is in tests/fixtures/labels.csv (the parser was built on them),
     nor the 4 solved examples of the labeling instructions;
  2. drawn one by one from the least-filled (channel, year) group, so both channels
     and every year 2023-2026 get about the same number (equal, not by volume);
  3. at most one price per post (a post with a cash and a cheque price gives one);
  4. the rows are shuffled, so neighbouring rows do not hint at each other.

The file holds the program's value for each price and nothing else: the reviewer's
columns (correct, correct_value, notes) are empty.

There are two rounds (ROUNDS). The text above is round 1, filled in December 2026. Round 2 draws from the three channels
(5 per channel and year; dollar_ly began in 2025), on a later snapshot and with another seed, and leaves out every post of the
first audit and of both label files. Its workbook is made outside the project.

Usage:
    python src/sample_for_audit.py [--round 2] [--force] [--out labeling/audit.xlsx]
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, NamedTuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, Protection
from openpyxl.worksheet.datavalidation import DataValidation

import build_daily
from audit_sheet import (
    ANSWERS,
    COLUMNS,
    FILL_COLUMNS,
    FIRST_DATA_ROW,
    HEADER_ROW,
    PRICE_MAX,
    PRICE_MIN,
    SHEET_INSTRUCTIONS,
    SHEET_PRICES,
    column_letter,
)
from build_daily import AcceptedPrice
from fetch import ROOT
from sample_for_labeling import (
    _BORDER,
    _CENTER,
    _FILL_CELL_FILL,
    _FILL_HEADER_FILL,
    _INFO_HEADER_FILL,
    _RTL_WRAP,
    FONT,
    INSTRUCTION_EXAMPLES,
    CHANNELS,
    SNAPSHOT_FETCHED_UNTIL,
    YEARS,
    Post,
    SamplingError,
    _row_height,
    _set_text,
    load_posts,
    save_workbook,
)

SEED = 20261208
SAMPLE_SIZE = 50
DEFAULT_OUT = ROOT / "labeling" / "audit.xlsx"
DEFAULT_LABELS = ROOT / "tests" / "fixtures" / "labels.csv"


@dataclass(frozen=True)
class Round:
    seed: int
    until: datetime                  # the archive as it was fetched up to then
    channels: tuple[str, ...]
    out: Path
    labels: tuple[Path, ...]         # posts the parser was built on, or audited before: never picked
    first_year: dict[str, int] = field(default_factory=dict)  # a channel that began after 2023


ROUNDS = {
    1: Round(SEED, SNAPSHOT_FETCHED_UNTIL, tuple(CHANNELS), DEFAULT_OUT, (DEFAULT_LABELS,)),
    2: Round(20261221, datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc), (*CHANNELS, "dollar_ly"), ROOT.parent / "audit_2.xlsx",
             (DEFAULT_LABELS, ROOT / "tests" / "fixtures" / "labels_dollar_ly.csv", ROOT / "data" / "ref" / "audit.csv"),
             {"dollar_ly": 2025}),
}


class AuditRow(NamedTuple):
    row: int
    price: AcceptedPrice
    post: Post


def labeled_posts(labels_csv: Path) -> set[tuple[str, int]]:
    """(channel, message_id) of every post in labels.csv."""
    with Path(labels_csv).open(encoding="utf-8", newline="") as fh:
        try:
            return {(r["channel"], int(r["message_id"])) for r in csv.DictReader(fh)}
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f"{labels_csv}: needs channel and message_id columns ({exc})") from exc


def left_out(audit: Round) -> set[tuple[str, int]]:
    """The posts a round never picks."""
    return {(ex.channel, ex.message_id) for ex in INSTRUCTION_EXAMPLES}.union(*map(labeled_posts, audit.labels))


def stratum(price: AcceptedPrice, tz: ZoneInfo) -> tuple[str, int]:
    return (price.channel, price.time.astimezone(tz).year)


def select_audit(
    prices: Iterable[AcceptedPrice],
    channels: list[str],
    tz: ZoneInfo,
    exclude: Iterable[tuple[str, int]] = (),
    seed: int = SEED,
    size: int = SAMPLE_SIZE,
    first_year: dict[str, int] | None = None,
) -> list[AcceptedPrice]:
    # Year first, so the 2 rows left over after 6 per group go to one group of each channel.
    strata = [(ch, year) for year in YEARS for ch in channels if year >= (first_year or {}).get(ch, YEARS[0])]
    excluded = set(exclude)
    # Sorting first makes every random draw below independent of the input order.
    pool = sorted((p for p in prices if (p.channel, p.message_id) not in excluded and stratum(p, tz) in strata),
                  key=lambda p: (p.channel, p.message_id, p.instrument))
    by_stratum = {s: [p for p in pool if stratum(p, tz) == s] for s in strata}
    rng = random.Random(seed)
    chosen: list[AcceptedPrice] = []
    used_posts: set[tuple[str, int]] = set()
    filled: Counter = Counter()
    while len(chosen) < size:
        open_strata = [s for s in strata if any((p.channel, p.message_id) not in used_posts for p in by_stratum[s])]
        if not open_strata:
            raise SamplingError(f"the archive has only {len(chosen)} accepted prices to sample, {size} needed")
        target = min(open_strata, key=lambda s: (filled[s], strata.index(s)))
        pick = rng.choice([p for p in by_stratum[target] if (p.channel, p.message_id) not in used_posts])
        chosen.append(pick)
        used_posts.add((pick.channel, pick.message_id))
        filled[target] += 1
    empty = [f"{ch} {year}" for ch, year in strata if not filled[(ch, year)]]
    if empty:
        raise SamplingError("no accepted price at all for " + ", ".join(empty))
    chosen.sort(key=lambda p: (p.channel, p.message_id, p.instrument))
    rng.shuffle(chosen)
    return chosen


# --------------------------------------------------------------------------- #
# Workbook

_WIDTHS = {"row": 6, "date_tripoli": 17, "channel": 13, "message_id": 11, "text": 70, "field": 9,
           "value": 10, "correct": 10, "correct_value": 14, "notes": 30}

LEGEND = ("عبّي الخانات الصفراء فقط: correct و correct_value و notes. "
          "باقي الأعمدة للقراءة فقط. الشرح في ورقة «التعليمات».")


def _write_prices_sheet(ws, rows: list[AuditRow], tz: ZoneInfo) -> None:
    ws.sheet_view.rightToLeft = True
    last_col = column_letter(COLUMNS[-1])
    ws.merge_cells(f"A1:{last_col}1")
    legend = ws["A1"]
    _set_text(legend, LEGEND)
    legend.font = Font(name=FONT, size=11, bold=True)
    legend.alignment = Alignment(wrap_text=True, horizontal="right", vertical="center", readingOrder=2)
    ws.row_dimensions[1].height = 30

    for name in COLUMNS:
        cell = ws[f"{column_letter(name)}{HEADER_ROW}"]
        cell.value = name
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = _FILL_HEADER_FILL if name in FILL_COLUMNS else _INFO_HEADER_FILL
        cell.alignment = _CENTER
        cell.border = _BORDER
        ws.column_dimensions[column_letter(name)].width = _WIDTHS[name]

    for i, audit in enumerate(rows):
        r = FIRST_DATA_ROW + i
        values = {
            "row": audit.row,
            "date_tripoli": audit.price.time.astimezone(tz).strftime("%Y-%m-%d %H:%M"),
            "channel": audit.price.channel,
            "message_id": audit.price.message_id,
            "field": audit.price.instrument,
            "value": audit.price.value,
        }
        for name in COLUMNS:
            cell = ws[f"{column_letter(name)}{r}"]
            cell.font = Font(name=FONT, size=10)
            cell.border = _BORDER
            if name == "text":
                _set_text(cell, audit.post.text)
                cell.alignment = _RTL_WRAP
            elif name in values:
                cell.value = values[name]
                cell.alignment = _CENTER
            else:  # a fill-in column: left empty, unlocked
                cell.fill = _FILL_CELL_FILL
                cell.protection = Protection(locked=False)
                cell.alignment = _RTL_WRAP if name == "notes" else _CENTER
        ws.row_dimensions[r].height = _row_height(audit.post.text)

    last_row = FIRST_DATA_ROW + len(rows) - 1
    answer_col, value_col = column_letter("correct"), column_letter("correct_value")
    answer_dv = DataValidation(
        type="list", formula1='"' + ",".join(ANSWERS) + '"', allow_blank=True,
        showErrorMessage=True, errorStyle="stop",
        errorTitle="إجابة غير مقبولة", error="اختار yes أو no من القائمة.",
        showInputMessage=True, promptTitle="القيمة صحيحة؟", prompt="yes / no",
    )
    answer_dv.add(f"{answer_col}{FIRST_DATA_ROW}:{answer_col}{last_row}")
    value_dv = DataValidation(
        type="decimal", operator="between", formula1=str(PRICE_MIN), formula2=str(PRICE_MAX),
        allow_blank=True, showErrorMessage=True, errorStyle="stop",
        errorTitle="سعر غير مقبول",
        error=f"اكتب رقم بين {PRICE_MIN} و {PRICE_MAX} بنقطة عشرية (مثل 7.34)، أو خلّي الخانة فاضية.",
        showInputMessage=True, promptTitle="القيمة الصحيحة",
        prompt="بس لو correct = no: السعر الصحيح، أو فاضي لو مش سعر أصلاً.",
    )
    value_dv.add(f"{value_col}{FIRST_DATA_ROW}:{value_col}{last_row}")
    ws.add_data_validation(answer_dv)
    ws.add_data_validation(value_dv)

    ws.freeze_panes = f"A{FIRST_DATA_ROW}"
    ws.protection.sheet = True
    ws.protection.formatColumns = False
    ws.protection.formatRows = False


def _second_instructions(out: Path) -> list[tuple[str, str, int]]:
    return [
        ("الفحص الثاني: 50 سعر", "", 14),
        ("شن تدير", "كل سطر سعر واحد طلّعه البرنامج. اقرا النص في text، وشوف هل الرقم في value هو السعر الصح.", 0),
        ("", "عبّي الخانات الصفراء بس. احفظ وكمّل وقت ما تبي.", 0),
        ("", "", 0),
        ("الخانات", "", 12),
        ("field", "cash = سعر الكاش العام في طرابلس. cheque = سعر الصك العام (مش صك مصرف محدد، ومش شيك تركيا).", 0),
        ("correct", "صح = yes، غلط = no. كل سطر لازمه جواب.", 0),
        ("correct_value", "بس لو غلط: اكتب السعر الصح. خلّيها فاضية لو الرسالة ما فيهاش السعر هذا أصلاً.", 0),
        ("notes", "ملاحظات: علاش غلط، أو أي شك. لو ساعدك AI في السطر، اكتب AI هني.", 0),
        ("", "", 0),
        ("قواعد", "", 12),
        ("غلطة كتابة", "10:13 معناها 10.13.", 0),
        ("مدينة ثانية", "سعر مدينة غير طرابلس مش cash.", 0),
        ("dollar_ly", "«غرف طرابلس» تنحسب كاش. عروض وطلبات غرف الواتساب ما تنحسبش، و«الدولار 50» ما ينحسبش.", 0),
        ("", "", 0),
        ("بعد ما تكمل", "", 12),
        ("", "احفظ الملف وسكّره، ومن مجلد المشروع شغّل الأمر هذا كامل (يكتب ملف جديد، وما يمسش الفحص الأول):", 0),
        ("", rf".\.venv\Scripts\python.exe src\import_audit.py --xlsx {out} --out data\ref\audit_2.csv", 0),
    ]


def _write_instructions_sheet(ws, second: Path | None) -> None:
    ws.sheet_view.rightToLeft = True
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 95
    lines = _second_instructions(second) if second else [
        ("مراجعة 50 سعر", "", 14),
        ("", "كل سطر سعر واحد طلّعه البرنامج من رسالة وقبله في المؤشر. "
             "شوف النص، وقول هل الرقم في عمود value هو فعلاً السعر المطلوب في عمود field.", 0),
        ("", "", 0),
        ("معنى الأعمدة", "", 12),
        ("row", "رقم السطر (1 إلى 50).", 0),
        ("date_tripoli", "تاريخ ووقت الرسالة بتوقيت طرابلس.", 0),
        ("channel / message_id", "القناة ورقم الرسالة فيها.", 0),
        ("text", "نص الرسالة كامل (أرقام الهواتف والمعرّفات مخفية بـ [masked]).", 0),
        ("field", "cash = سعر الدولار الكاش العام في طرابلس. "
                  "cheque = سعر الدولار بالصك/الشيك العام (مش صك مصرف محدد، ومش شيك تركيا).", 0),
        ("value", "الرقم اللي طلّعه البرنامج.", 0),
        ("correct", "yes لو value هو السعر الصح لهذا الحقل في هذي الرسالة، وإلا no.", 0),
        ("correct_value", "بس لو correct = no: اكتب السعر الصح. "
                          "خلّيها فاضية لو الرسالة ما فيهاش سعر لهذا الحقل أصلاً. لو correct = yes خلّيها فاضية.", 0),
        ("notes", "ملاحظات حرة: ليش غلط، أو أي شك عندك.", 0),
        ("", "", 0),
        ("قواعد", "", 12),
        ("نفس قواعد التصنيف", "نفس قواعد ملف labels.xlsx: سعر مكتوب غلط (مثل 10:13) المقصود منه 10.13؛ "
                              "سعر مدينة غير طرابلس مش سعر cash عام.", 0),
        ("كل السطور", "لازم كل سطر ياخذ yes أو no. ما فيش خانة correct فاضية.", 0),
        ("", "", 0),
        ("بعد ما تكمل", "", 12),
        ("", "احفظ الملف وسكّره، ومن مجلد المشروع شغّل:", 0),
        ("", r".\.venv\Scripts\python.exe src\import_audit.py", 0),
    ]
    for row, (a, b, size) in enumerate(lines, 1):
        for col, text in (("A", a), ("B", b)):
            cell = ws[f"{col}{row}"]
            if text:
                _set_text(cell, text)
            cell.font = Font(name=FONT, size=size or 10, bold=bool(size) or (col == "A" and bool(b)))
            cell.alignment = _RTL_WRAP
        if len(b) > 95:
            ws.row_dimensions[row].height = 30
    ws.protection.sheet = True
    ws.protection.formatColumns = False
    ws.protection.formatRows = False


def build_workbook(rows: list[AuditRow], tz: ZoneInfo, second: Path | None = None) -> Workbook:
    """`second`: where the workbook of the second audit will be; its instructions name that file."""
    wb = Workbook()
    prices = wb.active
    prices.title = SHEET_PRICES
    _write_prices_sheet(prices, rows, tz)
    _write_instructions_sheet(wb.create_sheet(SHEET_INSTRUCTIONS), second)
    wb.active = 0
    return wb


# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--round", type=int, choices=sorted(ROUNDS), default=1, help="which audit (default: the first)")
    parser.add_argument("--out", type=Path, default=None, help="default: the workbook of the round")
    parser.add_argument("--force", action="store_true",
                        help="overwrite an existing audit file (its answers are lost)")
    args = parser.parse_args(argv)
    audit = ROUNDS[args.round]
    args.out = args.out or audit.out

    if args.out.exists() and not args.force:
        print(f"ERROR: {args.out} already exists and may hold your answers; "
              "pass --force to overwrite it.", file=sys.stderr)
        return 1
    try:
        settings = build_daily.load_settings(args.config)
        tz = ZoneInfo(settings.timezone)
        posts = load_posts(args.raw_dir, audit.until)
        # Regime events only change the official rate, never which prices are accepted.
        result = build_daily.build(posts.values(), settings, [])
        exclude = left_out(audit)
        picked = select_audit(result.accepted, list(audit.channels), tz, exclude=exclude, seed=audit.seed, first_year=audit.first_year)
        rows = [AuditRow(i + 1, p, posts[(p.channel, p.message_id)]) for i, p in enumerate(picked)]
        save_workbook(build_workbook(rows, tz, args.out.resolve() if args.round == 2 else None), args.out)
    except SamplingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (ValueError, OSError, ZoneInfoNotFoundError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    groups = Counter(stratum(r.price, tz) for r in rows)
    fields = Counter(r.price.instrument for r in rows)
    print(f"wrote {args.out}: {len(rows)} prices from {len(result.accepted)} accepted "
          f"({len(exclude)} posts left out: labeled or audited before), seed {audit.seed}")
    print("per field: " + ", ".join(f"{f}: {n}" for f, n in sorted(fields.items())))
    print("per channel and year: " + ", ".join(f"{ch} {y}: {n}" for (ch, y), n in sorted(groups.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
