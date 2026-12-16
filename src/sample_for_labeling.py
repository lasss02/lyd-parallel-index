"""Pick 40 raw posts for manual labeling and write them to labeling/labels.xlsx.

Read-only on data/raw. The pick is random but repeatable: a fixed SEED, a fixed
snapshot of the archive (SNAPSHOT_FETCHED_UNTIL) and posts sorted before any
random draw, so the same archive always gives the same 40 rows, rows order and
dev/test split, even after later fetches add posts.

How the 40 are chosen:
  1. one post for each hard case in HARD_CASES (a time in the text, a colon used
     as the decimal point, Turkey cheque, ...), drawn from the least-filled
     (channel, year) group so far;
  2. the rest drawn one by one from the least-filled (channel, year) group, so
     both channels and every year 2023-2026 are spread out;
  3. the rows are shuffled (so similar posts don't sit together) and 10 of them
     are marked "test", the other 30 "dev".

The file holds no price and no hint of one: the fill-in columns are empty and
the hard case behind each pick is not written anywhere in it.

Usage:
    python src/sample_for_labeling.py [--force] [--out labeling/labels.xlsx]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, NamedTuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.worksheet.datavalidation import DataValidation

from fetch import ROOT, load_config
from labeling import (
    COLUMNS,
    FILL_COLUMNS,
    FIRST_DATA_ROW,
    HEADER_ROW,
    KINDS,
    PRICE_MAX,
    PRICE_MIN,
    SHEET_INSTRUCTIONS,
    SHEET_MESSAGES,
    column_letter,
)

SEED = 20261207
# The channels of the archive when the sample was made. Not config.yaml: a channel added later must not change it.
CHANNELS = ["suqalmushir", "lydollar"]
SAMPLE_SIZE = 40
TEST_SIZE = 10
YEARS = (2023, 2024, 2025, 2026)
# Only versions fetched up to this moment count, so later fetches (new posts,
# edits) never change the sample. It is just after the last fetch in the
# archive the labeling file was first made from.
SNAPSHOT_FETCHED_UNTIL = datetime(2026, 12, 7, 17, 0, tzinfo=timezone.utc)
DEFAULT_OUT = ROOT / "labeling" / "labels.xlsx"


class Post(NamedTuple):
    channel: str
    message_id: int
    date_utc: datetime
    text: str
    has_photo: bool

    @property
    def key(self) -> tuple[str, int]:
        return (self.channel, self.message_id)


class SampleRow(NamedTuple):
    row: int
    split: str
    post: Post


@dataclass(frozen=True)
class WorkedExample:
    """A solved message for the instructions sheet. Never one of the 40."""

    channel: str
    message_id: int
    usd_cash: float | None
    usd_cheque: float | None
    kind: str
    notes: str
    why: str


INSTRUCTION_EXAMPLES = (
    WorkedExample(
        "lydollar", 20761, 9.31, 9.55, "price", "",
        "«الدولار=9.31» هو سعر الكاش، و«الصك=9.55» هو سعر الصك العام. "
        "اليورو والذهب والفضة ما يدخلوش.",
    ),
    WorkedExample(
        "suqalmushir", 1252, 7.34, None, "price", "مكتوب 7:34",
        "«الساعة3:45» وقت التحديث مش سعر. «دولار =7:34» مكتوب بنقطتين بدل النقطة العشرية، "
        "المقصود 7.34: نكتب 7.34 ونذكر الأصل في notes.",
    ),
    WorkedExample(
        "lydollar", 12901, None, None, "price", "بنغازي",
        "سعر الدولار الوحيد في الرسالة سعر بنغازي، فـ usd_cash يقعد فاضي ونكتب المدينة في notes.",
    ),
    WorkedExample(
        "lydollar", 16432, None, None, "official", "",
        "سعر مصرف ليبيا المركزي الرسمي، مش سعر السوق الموازي، فخانات الأسعار فاضية.",
    ),
)


# --------------------------------------------------------------------------- #
# Hard cases. Each is a cheap text test, used only to make sure the sample
# contains at least one post of each kind. A post may match several.

_NUMBER = re.compile(r"\d{1,2}[.,]\d{1,4}")
_TIME = re.compile(r"الساعة\s*\d{1,2}:\d{2}")
# "دولار =7:34", but not a card-withdrawal rate written "=2:85%".
_COLON_PRICE = re.compile(r"(دولار|يورو|صك|شيك)[^=\n]*=\s*\d{1,2}:\d{2}(?![\d%])")
_DOUBLE_DOT = re.compile(r"=\s*\d{1,2}\.\d{2}\.\d{2}(?![\d.])")
_TURKEY = re.compile(r"(شيك|بالشيك|حوال[ةه])[^\n]*تركيا|تركيا[^\n]*(شيك|بالشيك)")
_BANK_CHEQUE = re.compile(
    r"(بشيك|بصك|صك|شيك)\s+(مصرف\s+)?(ال)?"
    r"(وحدة|وحده|تجارة|تجاره|جمهورية|جمهوريه|صحارى|تجاري|شمال|أمان|امان|نوران|يقين|متحد|اسلامي|إسلامي)"
)
_PERCENT = re.compile(r"\d+(\.\d+)?\s*%")
_URL = re.compile(r"https?://")


def _any_line(text: str, test: Callable[[str], object]) -> bool:
    return any(test(line) for line in text.split("\n"))


def _official(text: str) -> bool:
    return "المركزي" in text and "لهذا اليوم" in text


def _news(text: str) -> bool:
    # A headline with a percentage and a link, and no "X = price" line.
    return bool(_PERCENT.search(text) and _URL.search(text)) and "=" not in text and not _official(text)


def _no_price(text: str) -> bool:
    # A prayer or a silver post: no dollar and no "7.34"-like number at all for
    # prayers; silver posts carry numbers but never a dollar price. Ads for the
    # WhatsApp room mention silver too, they are not what this case is about.
    if "دولار" in text or "wa.me" in text or "واتساب" in text:
        return False
    if "اللهم" in text:
        return not _NUMBER.search(text)
    return "فضة" in text


HARD_CASES: dict[str, Callable[[Post], bool]] = {
    "time_in_text": lambda p: bool(_TIME.search(p.text)),
    "colon_decimal": lambda p: bool(_COLON_PRICE.search(p.text)),
    "double_dot": lambda p: bool(_DOUBLE_DOT.search(p.text)),
    "turkey_cheque": lambda p: bool(_TURKEY.search(p.text)),
    "bank_cheque": lambda p: bool(_BANK_CHEQUE.search(p.text)),
    "fia_50": lambda p: _any_line(p.text, lambda l: re.search(r"فئة\s*50", l) and _NUMBER.search(l)),
    "benghazi": lambda p: _any_line(p.text, lambda l: "بنغازي" in l and _NUMBER.search(l)),
    "official_cbl": lambda p: _official(p.text),
    "news_with_numbers": lambda p: _news(p.text),
    "no_price": lambda p: _no_price(p.text),
    "empty_sticker": lambda p: not p.text.strip() and not p.has_photo,
}


# --------------------------------------------------------------------------- #
# Loading


def load_posts(raw_dir: Path, fetched_until: datetime) -> dict[tuple[str, int], Post]:
    """Latest version of each post among versions fetched up to `fetched_until`.

    "Latest" is the newest fetched_at, ties going to the line read last (files in
    name order, lines in file order), the same rule the fetcher uses.
    """
    best: dict[tuple[str, int], tuple[datetime, Post]] = {}
    for path in sorted(Path(raw_dir).glob("*.jsonl")):
        with path.open(encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                    fetched = datetime.fromisoformat(rec["fetched_at"])
                    post = Post(
                        channel=rec["channel"],
                        message_id=int(rec["message_id"]),
                        date_utc=datetime.fromisoformat(rec["message_date_utc"]),
                        text=rec["text_raw"],
                        has_photo=bool(rec["has_photo"]),
                    )
                    if not isinstance(post.text, str) or fetched.tzinfo is None:
                        raise ValueError("text_raw must be text and fetched_at must carry a timezone")
                except (ValueError, KeyError, TypeError) as exc:
                    raise ValueError(f"{path}:{lineno} is not a valid raw record ({exc})") from exc
                if fetched > fetched_until:
                    continue
                kept = best.get(post.key)
                if kept is None or fetched >= kept[0]:
                    best[post.key] = (fetched, post)
    return {key: post for key, (_, post) in best.items()}


# --------------------------------------------------------------------------- #
# Sampling


class SamplingError(RuntimeError):
    """The archive cannot give the sample asked for."""


def stratum(post: Post, tz: ZoneInfo) -> tuple[str, int]:
    return (post.channel, post.date_utc.astimezone(tz).year)


def select_sample(
    posts: Iterable[Post],
    channels: list[str],
    tz: ZoneInfo,
    seed: int = SEED,
    size: int = SAMPLE_SIZE,
    test_size: int = TEST_SIZE,
    exclude: Iterable[tuple[str, int]] = (),
    hard_cases: dict[str, Callable[[Post], bool]] = HARD_CASES,
) -> list[SampleRow]:
    strata = [(ch, year) for ch in channels for year in YEARS]
    excluded = set(exclude)
    # Sorting first makes every random draw below independent of file order.
    pool = sorted(
        (p for p in posts if p.key not in excluded and stratum(p, tz) in strata),
        key=lambda p: p.key,
    )
    rng = random.Random(seed)
    chosen: dict[tuple[str, int], Post] = {}
    filled: Counter = Counter()

    def take(post: Post) -> None:
        chosen[post.key] = post
        filled[stratum(post, tz)] += 1

    for name, matches in hard_cases.items():
        if len(chosen) >= size:
            raise SamplingError(f"sample size {size} is too small for {len(hard_cases)} hard cases")
        candidates = [p for p in pool if p.key not in chosen and matches(p)]
        if not candidates:
            raise SamplingError(f"no post in the archive for hard case {name!r}")
        least = min(filled[stratum(p, tz)] for p in candidates)
        take(rng.choice([p for p in candidates if filled[stratum(p, tz)] == least]))

    by_stratum = {s: [p for p in pool if stratum(p, tz) == s] for s in strata}
    while len(chosen) < size:
        open_strata = [s for s in strata if any(p.key not in chosen for p in by_stratum[s])]
        if not open_strata:
            raise SamplingError(f"the archive has only {len(chosen)} posts to sample, {size} needed")
        target = min(open_strata, key=lambda s: (filled[s], strata.index(s)))
        take(rng.choice([p for p in by_stratum[target] if p.key not in chosen]))

    empty = [f"{ch} {year}" for ch, year in strata if not filled[(ch, year)]]
    if empty:
        raise SamplingError("no post at all for " + ", ".join(empty))

    picked = sorted(chosen.values(), key=lambda p: p.key)
    rng.shuffle(picked)
    test_rows = set(rng.sample(range(size), test_size))
    return [
        SampleRow(row=i + 1, split="test" if i in test_rows else "dev", post=post)
        for i, post in enumerate(picked)
    ]


def coverage(rows: list[SampleRow], hard_cases: dict[str, Callable[[Post], bool]] = HARD_CASES) -> dict[str, int]:
    """How many sampled posts match each hard case."""
    return {name: sum(1 for r in rows if matches(r.post)) for name, matches in hard_cases.items()}


# --------------------------------------------------------------------------- #
# Workbook

FONT = "Arial"
_THIN = Side(style="thin", color="BFBFBF")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_INFO_HEADER_FILL = PatternFill("solid", start_color="D9D9D9")
_FILL_HEADER_FILL = PatternFill("solid", start_color="FFD966")
_FILL_CELL_FILL = PatternFill("solid", start_color="FFF2CC")
_RTL_WRAP = Alignment(wrap_text=True, vertical="top", horizontal="right", readingOrder=2)
_CENTER = Alignment(vertical="top", horizontal="center")

_WIDTHS = {
    "row": 6, "split": 7, "channel": 13, "message_id": 11, "date_tripoli": 17,
    "text": 70, "usd_cash": 11, "usd_cheque": 11, "kind": 11, "notes": 30,
}
_TEXT_CHARS_PER_LINE = 70
_LINE_HEIGHT = 13.5
_MAX_ROW_HEIGHT = 409  # Excel's limit

LEGEND = (
    "عبّي الخانات الصفراء فقط: usd_cash و usd_cheque و kind و notes. "
    "باقي الأعمدة للقراءة فقط. الشرح والأمثلة في ورقة «التعليمات»."
)


def _cell_text(text: str) -> str:
    # Control characters other than tab/newline cannot be stored in xlsx.
    return ILLEGAL_CHARACTERS_RE.sub("", text)


def _set_text(cell, text: str) -> None:
    cell.value = _cell_text(text)
    cell.data_type = "s"  # never let a text starting with "=" become a formula


def _row_height(text: str) -> float:
    lines = sum(max(1, math.ceil(len(line) / _TEXT_CHARS_PER_LINE)) for line in text.split("\n"))
    return min(_MAX_ROW_HEIGHT, max(18, lines * _LINE_HEIGHT + 4))


def _write_messages_sheet(ws, rows: list[SampleRow], tz: ZoneInfo) -> None:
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

    for i, sample in enumerate(rows):
        r = FIRST_DATA_ROW + i
        post = sample.post
        values = {
            "row": sample.row,
            "split": sample.split,
            "channel": post.channel,
            "message_id": post.message_id,
            "date_tripoli": post.date_utc.astimezone(tz).strftime("%Y-%m-%d %H:%M"),
        }
        for name in COLUMNS:
            cell = ws[f"{column_letter(name)}{r}"]
            cell.font = Font(name=FONT, size=10)
            cell.border = _BORDER
            if name == "text":
                _set_text(cell, post.text)
                cell.alignment = _RTL_WRAP
            elif name in values:
                cell.value = values[name]
                cell.alignment = _CENTER
            else:  # a fill-in column: left empty, unlocked
                cell.fill = _FILL_CELL_FILL
                cell.protection = Protection(locked=False)
                cell.alignment = _RTL_WRAP if name == "notes" else _CENTER
        ws.row_dimensions[r].height = _row_height(post.text)

    last_row = FIRST_DATA_ROW + len(rows) - 1
    price_dv = DataValidation(
        type="decimal", operator="between", formula1=str(PRICE_MIN), formula2=str(PRICE_MAX),
        allow_blank=True, showErrorMessage=True, errorStyle="stop",
        errorTitle="سعر غير مقبول",
        error=f"اكتب رقم بين {PRICE_MIN} و {PRICE_MAX} بنقطة عشرية (مثل 7.34)، أو خلّي الخانة فاضية.",
        showInputMessage=True, promptTitle="سعر بالدينار",
        prompt=f"رقم من {PRICE_MIN} إلى {PRICE_MAX}، أو فاضي.",
    )
    for name in ("usd_cash", "usd_cheque"):
        col = column_letter(name)
        price_dv.add(f"{col}{FIRST_DATA_ROW}:{col}{last_row}")
    kind_col = column_letter("kind")
    kind_dv = DataValidation(
        type="list", formula1='"' + ",".join(KINDS) + '"', allow_blank=True,
        showErrorMessage=True, errorStyle="stop",
        errorTitle="نوع غير مقبول", error="اختار من القائمة: " + "، ".join(KINDS),
        showInputMessage=True, promptTitle="نوع الرسالة", prompt=" / ".join(KINDS),
    )
    kind_dv.add(f"{kind_col}{FIRST_DATA_ROW}:{kind_col}{last_row}")
    ws.add_data_validation(price_dv)
    ws.add_data_validation(kind_dv)

    ws.freeze_panes = f"A{FIRST_DATA_ROW}"
    # Locked info cells can't be changed; columns and rows can still be resized.
    ws.protection.sheet = True
    ws.protection.formatColumns = False
    ws.protection.formatRows = False


def _price_text(value: float | None) -> str:
    return "" if value is None else f"{value:g}"


def _write_instructions_sheet(ws, examples: list[tuple[WorkedExample, Post]]) -> None:
    ws.sheet_view.rightToLeft = True
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 95
    row = 1

    def line(a: str = "", b: str = "", bold: bool = False, size: int = 10, fill=None, height=None):
        nonlocal row
        for col, text in (("A", a), ("B", b)):
            cell = ws[f"{col}{row}"]
            if text:
                _set_text(cell, text)
            cell.font = Font(name=FONT, size=size, bold=bold or col == "A" and bool(b))
            cell.alignment = _RTL_WRAP
            if fill is not None:
                cell.fill = fill
        if height:
            ws.row_dimensions[row].height = height
        row += 1

    line("تعليمات تعبئة ملف التصنيف", bold=True, size=14)
    line("", "في ورقة «الرسائل» عبّي الخانات الصفراء فقط. باقي الأعمدة مقفولة للقراءة. "
             "صنّف كل رسالة حسب النص المكتوب فيها فقط.", height=32)
    line()

    line("معنى الأعمدة", bold=True, size=12)
    meanings = [
        ("row", "رقم الرسالة في الملف (1 إلى 40)."),
        ("split", "dev = للتطوير، test = للاختبار النهائي. صنّف الاثنين بنفس الطريقة."),
        ("channel", "القناة اللي نزلت فيها الرسالة."),
        ("message_id", "رقم الرسالة في القناة."),
        ("date_tripoli", "تاريخ ووقت نشر الرسالة بتوقيت طرابلس."),
        ("text", "نص الرسالة كامل (أرقام الهواتف والمعرّفات مخفية بـ [masked])."),
        ("usd_cash", f"سعر الدولار الكاش العام بالدينار، رقم عشري بنقطة (مثل 7.34) بين {PRICE_MIN} و {PRICE_MAX}. "
                     "خلّيها فاضية لو الرسالة ما فيهاش سعر كاش عام."),
        ("usd_cheque", "سعر الدولار بالصك/الشيك العام. مش صك مصرف محدد (مثل «بشيك الوحدة»)، "
                       "ومش شيك أو حوالة تركيا. خلّيها فاضية لو ما فيش."),
        ("kind", "لازم تتعبّى لكل رسالة. price = رسالة فيها سعر سوق موازي. "
                 "official = سعر مصرف ليبيا المركزي الرسمي. news = خبر أو تقرير. "
                 "other = أي شي آخر (دعاء، إعلان، رسالة فاضية...)."),
        ("notes", "ملاحظات حرة: كيف كان السعر مكتوب، مدينة ثانية، أي شك عندك."),
    ]
    for name, meaning in meanings:
        line(name, meaning)
    line()

    line("قواعد", bold=True, size=12)
    line("سعر مكتوب غلط", "إذا السعر مكتوب غلط (مثلاً 10:13)، اكتب الرقم المقصود (10.13) "
                          "واكتب في notes: «مكتوب 10:13».", height=30)
    line("مدينة غير طرابلس", "إذا الرسالة فيها سعر لمدينة غير طرابلس فقط، خلّي usd_cash فاضي "
                             "واكتب اسم المدينة في notes.", height=30)
    line()

    line("أمثلة محلولة (رسائل مش من الأربعين)", bold=True, size=12)
    for n, (ex, post) in enumerate(examples, 1):
        line(f"مثال {n}", f"{post.channel} / {post.message_id}", bold=True, fill=_INFO_HEADER_FILL)
        line("النص", post.text, height=_row_height(post.text) + 6)
        line("usd_cash", _price_text(ex.usd_cash) or "(فاضي)")
        line("usd_cheque", _price_text(ex.usd_cheque) or "(فاضي)")
        line("kind", ex.kind)
        line("notes", ex.notes or "(فاضي)")
        line("ليش", ex.why, height=30)
        line()

    line("بعد ما تكمل", bold=True, size=12)
    line("", "احفظ الملف وسكّره، ومن مجلد المشروع شغّل:")
    line("", r".\.venv\Scripts\python.exe src\import_labels.py")
    ws.protection.sheet = True
    ws.protection.formatColumns = False
    ws.protection.formatRows = False


def build_workbook(rows: list[SampleRow], examples: list[tuple[WorkedExample, Post]], tz: ZoneInfo) -> Workbook:
    wb = Workbook()
    messages = wb.active
    messages.title = SHEET_MESSAGES
    _write_messages_sheet(messages, rows, tz)
    _write_instructions_sheet(wb.create_sheet(SHEET_INSTRUCTIONS), examples)
    wb.active = 0
    return wb


def save_workbook(wb: Workbook, out: Path) -> None:
    """Write to a temp file next to `out`, then rename, so a crash never leaves half a file."""
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".labels-", suffix=".xlsx", dir=out.parent)
    os.close(fd)
    try:
        wb.save(tmp)
        os.replace(tmp, out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--force", action="store_true",
                        help="overwrite an existing labels file (its labels are lost)")
    args = parser.parse_args(argv)

    if args.out.exists() and not args.force:
        print(f"ERROR: {args.out} already exists and may hold your labels; "
              "pass --force to overwrite it.", file=sys.stderr)
        return 1
    try:
        cfg = load_config(args.config)
        tz = ZoneInfo(cfg["timezone"])
        posts = load_posts(args.raw_dir, SNAPSHOT_FETCHED_UNTIL)
        examples = []
        for ex in INSTRUCTION_EXAMPLES:
            if (ex.channel, ex.message_id) not in posts:
                raise SamplingError(f"instruction example {ex.channel}/{ex.message_id} is not in the archive")
            examples.append((ex, posts[(ex.channel, ex.message_id)]))
        rows = select_sample(
            posts.values(), CHANNELS, tz,
            exclude=[(ex.channel, ex.message_id) for ex in INSTRUCTION_EXAMPLES],
        )
        save_workbook(build_workbook(rows, examples, tz), args.out)
    except SamplingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (ValueError, OSError, ZoneInfoNotFoundError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    splits = Counter(r.split for r in rows)
    groups = Counter(stratum(r.post, tz) for r in rows)
    print(f"wrote {args.out}: {len(rows)} rows ({splits['dev']} dev / {splits['test']} test), seed {SEED}")
    print("per channel and year: " + ", ".join(f"{ch} {y}: {n}" for (ch, y), n in sorted(groups.items())))
    cov = coverage(rows)
    missing = [name for name, n in cov.items() if not n]
    print(f"hard cases covered: {len(cov) - len(missing)}/{len(cov)}"
          + (f" (missing: {', '.join(missing)})" if missing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
