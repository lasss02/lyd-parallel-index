"""Offline tests for src/sample_for_audit.py: which prices are picked and what the workbook holds."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from openpyxl import load_workbook

import audit_sheet as A
import sample_for_audit as sfa
from build_daily import AcceptedPrice
from sample_for_labeling import Post, SamplingError, save_workbook

TZ = ZoneInfo("Africa/Tripoli")
CHANNELS = ["suqalmushir", "lydollar"]


def prices(per_stratum: int = 20) -> list[AcceptedPrice]:
    out = []
    for ch in CHANNELS:
        for year in (2023, 2024, 2025, 2026):
            for i in range(per_stratum):
                mid = year * 1000 + i
                when = datetime(year, 3, 1, 10, tzinfo=timezone.utc) + timedelta(days=i)
                out.append(AcceptedPrice(ch, mid, when, "cash", 7 + i / 100))
                if i % 4 == 0:  # some posts also carry a cheque price
                    out.append(AcceptedPrice(ch, mid, when, "cheque", 8 + i / 100))
    return out


def test_fifty_prices_spread_over_channels_and_years():
    picked = sfa.select_audit(prices(), CHANNELS, TZ)
    assert len(picked) == 50
    groups = Counter(sfa.stratum(p, TZ) for p in picked)
    assert len(groups) == 8 and set(groups.values()) <= {6, 7}
    assert Counter(p.channel for p in picked) == {"suqalmushir": 25, "lydollar": 25}


def test_the_pick_is_repeatable_and_ignores_input_order():
    a = sfa.select_audit(prices(), CHANNELS, TZ)
    b = sfa.select_audit(list(reversed(prices())), CHANNELS, TZ)
    assert a == b
    assert sfa.select_audit(prices(), CHANNELS, TZ, seed=1) != a


def test_labeled_posts_are_never_picked_and_one_price_per_post():
    every = prices(per_stratum=9)  # 72 posts; 56 left after the exclusion, so it has to bite
    labeled = {(p.channel, p.message_id) for p in every if p.message_id % 1000 in (0, 1)}
    picked = sfa.select_audit(every, CHANNELS, TZ, exclude=labeled)
    keys = [(p.channel, p.message_id) for p in picked]
    assert not set(keys) & labeled
    assert len(keys) == len(set(keys))


def test_too_few_prices_is_an_error():
    with pytest.raises(SamplingError, match="only"):
        sfa.select_audit(prices(per_stratum=3), CHANNELS, TZ)


def test_a_channel_year_with_no_price_is_an_error():
    some = [p for p in prices() if not (p.channel == "lydollar" and p.time.year == 2023)]
    with pytest.raises(SamplingError, match="lydollar 2023"):
        sfa.select_audit(some, CHANNELS, TZ)


def test_labeled_posts_come_from_labels_csv(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text("row,split,channel,message_id\n1,dev,lydollar,17381\n2,test,suqalmushir,5\n", encoding="utf-8")
    assert sfa.labeled_posts(path) == {("lydollar", 17381), ("suqalmushir", 5)}


def test_the_project_labels_csv_is_read():
    assert len(sfa.labeled_posts(sfa.DEFAULT_LABELS)) == 40


def test_workbook_holds_the_program_value_and_leaves_the_answers_empty(tmp_path):
    picked = sfa.select_audit(prices(), CHANNELS, TZ)
    rows = [sfa.AuditRow(i + 1, p, Post(p.channel, p.message_id, p.time, f"=الدولار {p.value}", False))
            for i, p in enumerate(picked)]
    out = tmp_path / "audit.xlsx"
    save_workbook(sfa.build_workbook(rows, TZ), out)

    wb = load_workbook(out)
    assert wb.sheetnames == [A.SHEET_PRICES, A.SHEET_INSTRUCTIONS]
    ws = wb[A.SHEET_PRICES]
    header = [ws[f"{A.column_letter(c)}{A.HEADER_ROW}"].value for c in A.COLUMNS]
    assert tuple(header) == A.COLUMNS
    for i, audit in enumerate(rows):
        r = A.FIRST_DATA_ROW + i
        get = lambda name, r=r: ws[f"{A.column_letter(name)}{r}"]
        assert get("row").value == i + 1
        assert (get("channel").value, get("message_id").value) == (audit.price.channel, audit.price.message_id)
        assert get("field").value == audit.price.instrument and get("value").value == audit.price.value
        assert get("text").value == audit.post.text and get("text").data_type == "s"  # never a formula
        for name in A.FILL_COLUMNS:
            assert get(name).value is None and get(name).protection.locked is False
        assert get("value").protection.locked is True
    assert ws[f"A{A.FIRST_DATA_ROW + len(rows)}"].value is None
    lists = [dv for dv in ws.data_validations.dataValidation if dv.type == "list"]
    assert [dv.formula1 for dv in lists] == ['"yes,no"']
    assert ws.protection.sheet is True
