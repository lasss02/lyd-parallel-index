"""Offline tests for src/sample_for_labeling.py (synthetic archive in tmp_path)."""

from __future__ import annotations

import random
from collections import Counter
from datetime import datetime, timezone

import pytest
from openpyxl import load_workbook

import labeling as L
import sample_for_labeling as s
from labeling_helpers import (
    CHANNELS,
    EXAMPLE_POST,
    HARD_TEXTS,
    STRATA,
    TZ,
    posts_of,
    record,
    sample_rows,
    save_labels,
    synthetic_records,
    write_raw,
)


def _sample(recs, **kw):
    return s.select_sample(posts_of(recs), CHANNELS, TZ, **kw)


# ----------------------------------------------------------------- hard cases


def _post(text: str, has_photo: bool = False) -> s.Post:
    return s.Post("lydollar", 1, datetime(2025, 1, 1, tzinfo=timezone.utc), text, has_photo)


@pytest.mark.parametrize("name", list(s.HARD_CASES))
def test_each_hard_case_matches_its_example(name):
    assert s.HARD_CASES[name](_post(HARD_TEXTS[name]))


def test_hard_case_examples_cover_every_case():
    assert set(HARD_TEXTS) == set(s.HARD_CASES)


@pytest.mark.parametrize(
    "name, text, has_photo",
    [
        # a time is not a colon-written price
        ("colon_decimal", "تحديث الساعة3:45\nدولار =7.34", False),
        # a withdrawal rate typed with a colon is not a price (suqalmushir 361)
        ("colon_decimal", "نسبة سحب البطاقات دولار =2:85% الامان", False),
        # a normal two-decimal price is not a double-dot price
        ("double_dot", "دولار =7.34", False),
        # a photo with no caption is not an empty sticker
        ("empty_sticker", "", True),
        # the central bank post mentions 15% tax but is not news
        ("news_with_numbers", "سعر الدولار بمصرف ليبيا المركزي لهذا اليوم 5.43\nضريبة 15%\nhttps://x.y", False),
        # a percentage inside a price post is not news
        ("news_with_numbers", "الدولار=7.10\nنسبة السحب 5.20%\nhttps://x.y", False),
        # a prayer next to a dollar price is a price post
        ("no_price", "الدولار=7.10\nاللهم بارك", False),
        # the WhatsApp room ad mentions silver but is an ad
        ("no_price", "أسعار الذهب والفضة أول بأول مع غرفة الواتساب", False),
        # "فئة 50" in a sentence with no price
        ("fia_50", "وصول شحنة دولار فئة 50 قريباً", False),
    ],
)
def test_hard_case_negatives(name, text, has_photo):
    assert not s.HARD_CASES[name](_post(text, has_photo))


# ------------------------------------------------------------------- sampling


def test_sample_has_40_rows_30_dev_10_test_and_unique_posts():
    rows = _sample(synthetic_records())
    assert [r.row for r in rows] == list(range(1, 41))
    assert Counter(r.split for r in rows) == {"dev": 30, "test": 10}
    assert len({r.post.key for r in rows}) == 40


def test_sample_covers_every_hard_case():
    rows = _sample(synthetic_records())
    assert all(n >= 1 for n in s.coverage(rows).values()), s.coverage(rows)


def test_sample_is_spread_evenly_over_channels_and_years():
    rows = _sample(synthetic_records())
    assert Counter(s.stratum(r.post, TZ) for r in rows) == {st: 5 for st in STRATA}


def test_same_seed_gives_same_rows_order_and_split():
    recs = synthetic_records()
    assert _sample(recs) == _sample(recs)


def test_input_order_does_not_change_the_sample():
    recs = synthetic_records()
    shuffled = recs[:]
    random.Random(1).shuffle(shuffled)
    assert _sample(shuffled) == _sample(recs)


def test_another_seed_gives_another_sample():
    recs = synthetic_records(filler_per_stratum=12)
    assert _sample(recs, seed=1) != _sample(recs, seed=2)


def test_seed_is_fixed_in_the_script():
    assert isinstance(s.SEED, int)
    assert _sample(synthetic_records()) == _sample(synthetic_records(), seed=s.SEED)


def test_excluded_posts_are_never_picked():
    recs = synthetic_records()
    only_sticker = [r["message_id"] for r in recs if r["text_raw"] == ""]
    assert len(only_sticker) == 1
    with pytest.raises(s.SamplingError, match="empty_sticker"):
        _sample(recs, exclude=[(r["channel"], r["message_id"]) for r in recs if r["text_raw"] == ""])


def test_posts_outside_2023_2026_are_not_sampled():
    recs = synthetic_records()
    recs.append(record("lydollar", 9000, "2022-12-31T10:00:00+00:00", "دولار حواله تركيا =4.90"))
    for _ in range(5):
        rows = _sample(recs, seed=_)
        assert ("lydollar", 9000) not in {r.post.key for r in rows}


def test_missing_hard_case_is_an_error():
    recs = [r for r in synthetic_records() if r["text_raw"] != HARD_TEXTS["benghazi"]]
    with pytest.raises(s.SamplingError, match="benghazi"):
        _sample(recs)


def test_too_few_posts_is_an_error():
    with pytest.raises(s.SamplingError, match="40 needed"):
        _sample(synthetic_records(filler_per_stratum=3))


def test_a_channel_year_with_no_post_is_an_error():
    recs = synthetic_records(filler_per_stratum=8, skip_strata=[("lydollar", 2023)])
    with pytest.raises(s.SamplingError, match="lydollar 2023"):
        _sample(recs)


# -------------------------------------------------------------------- loading


def test_load_posts_takes_latest_version_up_to_the_snapshot(tmp_path):
    cutoff = datetime(2026, 12, 7, 17, 0, tzinfo=timezone.utc)
    date = "2025-01-01T10:00:00+00:00"
    write_raw(tmp_path, [
        record("lydollar", 1, date, "A", fetched_at="2026-01-01T00:00:00+00:00"),
        record("lydollar", 1, date, "B", fetched_at="2026-06-01T00:00:00+00:00"),
        record("lydollar", 1, date, "C after snapshot", fetched_at="2026-12-08T00:00:00+00:00"),
        record("lydollar", 2, date, "only after snapshot", fetched_at="2026-12-08T00:00:00+00:00"),
    ])
    posts = s.load_posts(tmp_path, cutoff)
    assert posts[("lydollar", 1)].text == "B"
    assert ("lydollar", 2) not in posts


def test_load_posts_reports_a_bad_line(tmp_path):
    path = write_raw(tmp_path, [record("lydollar", 1, "2025-01-01T10:00:00+00:00", "x")])
    with path.open("a", encoding="utf-8") as fh:
        fh.write("{not json\n")
    with pytest.raises(ValueError, match=r"2024-06-01\.jsonl:2"):
        s.load_posts(tmp_path, datetime(2026, 12, 7, tzinfo=timezone.utc))


# ------------------------------------------------------------------- workbook


@pytest.fixture
def workbook(tmp_path):
    rows = sample_rows(texts=["=7.10 starts like a formula", "الدولار=7.20\nسطر", ""])
    return load_workbook(save_labels(tmp_path / "labels.xlsx", rows)), rows


def test_workbook_sheets_and_header(workbook):
    wb, _ = workbook
    assert wb.sheetnames == [L.SHEET_MESSAGES, L.SHEET_INSTRUCTIONS]
    ws = wb[L.SHEET_MESSAGES]
    assert tuple(c.value for c in ws[L.HEADER_ROW]) == L.COLUMNS
    assert ws.sheet_view.rightToLeft and wb[L.SHEET_INSTRUCTIONS].sheet_view.rightToLeft


def test_workbook_info_columns_filled_fill_columns_empty(workbook):
    wb, rows = workbook
    ws = wb[L.SHEET_MESSAGES]
    for i, sample in enumerate(rows):
        r = L.FIRST_DATA_ROW + i
        cell = {name: ws[f"{L.column_letter(name)}{r}"] for name in L.COLUMNS}
        assert cell["row"].value == sample.row
        assert cell["split"].value == sample.split
        assert cell["channel"].value == sample.post.channel
        assert cell["message_id"].value == sample.post.message_id
        assert cell["date_tripoli"].value == sample.post.date_utc.astimezone(TZ).strftime("%Y-%m-%d %H:%M")
        assert (cell["text"].value or "") == sample.post.text
        assert all(cell[name].value is None for name in L.FILL_COLUMNS)
    assert ws[f"{L.column_letter('text')}{L.FIRST_DATA_ROW}"].data_type == "s"


def test_workbook_protection_locks_only_info_columns(workbook):
    wb, rows = workbook
    ws = wb[L.SHEET_MESSAGES]
    assert ws.protection.sheet
    for r in range(L.FIRST_DATA_ROW, L.FIRST_DATA_ROW + len(rows)):
        for name in L.INFO_COLUMNS:
            assert ws[f"{L.column_letter(name)}{r}"].protection.locked, (name, r)
        for name in L.FILL_COLUMNS:
            assert not ws[f"{L.column_letter(name)}{r}"].protection.locked, (name, r)


def test_workbook_data_validation(workbook):
    wb, rows = workbook
    ws = wb[L.SHEET_MESSAGES]
    last = L.FIRST_DATA_ROW + len(rows) - 1
    by_type = {dv.type: dv for dv in ws.data_validations.dataValidation}
    price, kind = by_type["decimal"], by_type["list"]
    assert (price.operator, price.formula1, price.formula2) == ("between", "1", "50")
    assert price.showErrorMessage and price.errorStyle == "stop"
    want = {f"{L.column_letter(c)}{L.FIRST_DATA_ROW}:{L.column_letter(c)}{last}" for c in ("usd_cash", "usd_cheque")}
    assert {str(r) for r in price.sqref.ranges} == want
    assert kind.formula1 == '"price,official,news,other"'
    assert kind.showErrorMessage
    k = L.column_letter("kind")
    assert {str(r) for r in kind.sqref.ranges} == {f"{k}{L.FIRST_DATA_ROW}:{k}{last}"}


def test_workbook_uses_arial(workbook):
    wb, _ = workbook
    ws = wb[L.SHEET_MESSAGES]
    assert {c.font.name for row in ws.iter_rows(min_row=L.HEADER_ROW) for c in row} == {"Arial"}


def test_instructions_sheet_has_rules_and_examples(workbook):
    wb, _ = workbook
    text = "\n".join(str(c.value) for row in wb[L.SHEET_INSTRUCTIONS].iter_rows() for c in row if c.value)
    assert EXAMPLE_POST.text in text
    assert "مكتوب 10:13" in text and "10.13" in text
    assert "notes" in text and "import_labels.py" in text
    for name in L.COLUMNS:
        assert name in text


def test_instruction_examples_are_four_and_valid():
    assert len(s.INSTRUCTION_EXAMPLES) == 4
    assert len({(e.channel, e.message_id) for e in s.INSTRUCTION_EXAMPLES}) == 4
    for e in s.INSTRUCTION_EXAMPLES:
        assert e.kind in L.KINDS
        for price in (e.usd_cash, e.usd_cheque):
            assert price is None or L.PRICE_MIN <= price <= L.PRICE_MAX


# ------------------------------------------------------------------------ CLI


@pytest.fixture
def cli_archive(tmp_path, monkeypatch):
    recs = synthetic_records()
    example = record("lydollar", 4242, "2025-02-01T10:00:00+00:00", "الدولار=6.50 مثال")
    write_raw(tmp_path / "raw", recs + [example])
    monkeypatch.setattr(s, "INSTRUCTION_EXAMPLES",
                        (s.WorkedExample("lydollar", 4242, 6.5, None, "price", "", "سبب"),))
    return tmp_path


def _run(tmp_path, *extra):
    return s.main(["--raw-dir", str(tmp_path / "raw"), "--out", str(tmp_path / "out" / "labels.xlsx"), *extra])


def test_main_writes_workbook_without_the_example_post(cli_archive, capsys):
    assert _run(cli_archive) == 0
    ws = load_workbook(cli_archive / "out" / "labels.xlsx")[L.SHEET_MESSAGES]
    ids = [ws[f"{L.column_letter('message_id')}{r}"].value for r in range(L.FIRST_DATA_ROW, L.FIRST_DATA_ROW + 40)]
    assert len(ids) == 40 and all(isinstance(i, int) for i in ids)
    assert 4242 not in ids
    assert "hard cases covered: 11/11" in capsys.readouterr().out


def test_main_refuses_to_overwrite_without_force(cli_archive, capsys):
    out = cli_archive / "out" / "labels.xlsx"
    out.parent.mkdir()
    out.write_bytes(b"my labels")
    assert _run(cli_archive) == 1
    assert out.read_bytes() == b"my labels"
    assert "--force" in capsys.readouterr().err
    assert _run(cli_archive, "--force") == 0
    assert out.read_bytes() != b"my labels"


def test_main_fails_when_an_example_is_missing(cli_archive, monkeypatch, capsys):
    monkeypatch.setattr(s, "INSTRUCTION_EXAMPLES",
                        (s.WorkedExample("lydollar", 31337, None, None, "other", "", ""),))
    assert _run(cli_archive) == 1
    assert "31337" in capsys.readouterr().err
    assert not (cli_archive / "out" / "labels.xlsx").exists()
