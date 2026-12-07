"""Synthetic raw archive and workbook builders shared by the labeling tests."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import sample_for_labeling as s

TZ = ZoneInfo("Africa/Tripoli")
CHANNELS = ["suqalmushir", "lydollar"]
STRATA = [(ch, year) for ch in CHANNELS for year in s.YEARS]
FETCHED = "2026-12-01T00:00:00+00:00"

# One text per hard case, each matching its own case.
HARD_TEXTS = {
    "time_in_text": "تحديث الساعة1:55\nالدولار=7.10",
    "colon_decimal": "دولار =10:13",
    "double_dot": "دولار =5.23.25",
    "turkey_cheque": "دولار حواله تركيا =7.40",
    "bank_cheque": "دولار بشيك الوحدة =7.50",
    "fia_50": "الدولار=7.27دينار\nالدولار=7.70دينار(فئة50)",
    "benghazi": "الدولار= 7.32دينار(بنغازي)",
    "official_cbl": "سعر الدولار بمصرف ليبيا المركزي لهذا اليوم 5.4315 دينار.",
    "news_with_numbers": "تراجع الدولار بنسبة 3.57%\nhttps://example.com/news/1",
    "no_price": "اللهم اجعلنا من أهل الفجر",
    "empty_sticker": "",
}


def record(channel: str, mid: int, date_utc: str, text: str, has_photo: bool = False,
           fetched_at: str = FETCHED) -> dict:
    return {
        "channel": channel, "message_id": mid, "message_date_utc": date_utc, "text_raw": text,
        "has_photo": has_photo, "forwarded_from": None, "content_hash": "0" * 64,
        "mask_version": 1, "is_edited": False, "tg_edited": False, "fetched_at": fetched_at,
    }


def mid_year_utc(year: int, n: int) -> str:
    return datetime(year, 6, 1 + n, 10, 0, tzinfo=timezone.utc).isoformat()


def synthetic_records(filler_per_stratum: int = 6, skip_strata=()) -> list[dict]:
    """Filler price posts in every (channel, year), plus one post per hard case."""
    recs = []
    mid = 1
    for ch, year in STRATA:
        if (ch, year) in skip_strata:
            continue
        for n in range(filler_per_stratum):
            recs.append(record(ch, mid, mid_year_utc(year, n), f"الدولار=7.{n:02d}"))
            mid += 1
    usable = [st for st in STRATA if st not in skip_strata]
    for i, (name, text) in enumerate(HARD_TEXTS.items()):
        ch, year = usable[i % len(usable)]
        recs.append(record(ch, 1000 + i, mid_year_utc(year, 20), text))
    return recs


def write_raw(raw_dir: Path, recs: list[dict], name: str = "2024-06-01.jsonl") -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / name
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        for rec in recs:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def posts_of(recs: list[dict]) -> list[s.Post]:
    return [
        s.Post(r["channel"], r["message_id"], datetime.fromisoformat(r["message_date_utc"]),
               r["text_raw"], r["has_photo"])
        for r in recs
    ]


def sample_rows(n: int = 3, texts=None) -> list[s.SampleRow]:
    texts = texts or [f"الدولار=7.{i:02d}\nسطر ثاني" for i in range(n)]
    return [
        s.SampleRow(i + 1, "test" if i == 0 else "dev",
                    s.Post("lydollar", 500 + i, datetime(2025, 3, 1, 10, i, tzinfo=timezone.utc), t, False))
        for i, t in enumerate(texts)
    ]


EXAMPLE = s.WorkedExample("suqalmushir", 77, 7.34, None, "price", "مكتوب 7:34", "سبب المثال")
EXAMPLE_POST = s.Post("suqalmushir", 77, datetime(2025, 10, 15, 13, 45, tzinfo=timezone.utc),
                      "دولار =7:34", False)


def save_labels(path: Path, rows: list[s.SampleRow]) -> Path:
    s.save_workbook(s.build_workbook(rows, [(EXAMPLE, EXAMPLE_POST)], TZ), path)
    return path
