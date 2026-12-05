import json

import pytest

from fetch import CorruptRawFileError, RawStore, parse_channel_page, sha256_text

TZ = "Africa/Tripoli"
FETCHED_AT = "2026-12-05T21:00:00+00:00"
FIELDS = [
    "channel", "message_id", "message_date_utc", "text_raw", "has_photo",
    "forwarded_from", "content_hash", "is_edited", "fetched_at",
]


def msg(message_id=1, text="دولار =10.13", date="2026-12-05T10:00:00+00:00", channel="lydollar"):
    return {
        "channel": channel,
        "message_id": message_id,
        "message_date_utc": date,
        "text_raw": text,
        "has_photo": False,
        "forwarded_from": None,
    }


def all_lines(raw_dir):
    return [
        line
        for path in sorted(raw_dir.glob("*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def snapshot(raw_dir):
    return {p.name: p.read_bytes() for p in raw_dir.glob("*.jsonl")}


def test_running_twice_adds_nothing(tmp_path, load_fixture):
    messages = parse_channel_page(load_fixture("suqalmushir.html"), "suqalmushir")

    first = RawStore(tmp_path, TZ).add(messages, FETCHED_AT)
    assert (first.fetched, first.new, first.edited, first.skipped) == (20, 20, 0, 0)
    before = snapshot(tmp_path)

    # Fresh store = fresh process: the index must be rebuilt from the files on disk.
    second = RawStore(tmp_path, TZ).add(messages, "2026-12-05T22:00:00+00:00")
    assert (second.new, second.edited, second.skipped) == (0, 0, 20)
    assert second.files == []
    assert snapshot(tmp_path) == before


def test_records_have_exact_fields_and_types(tmp_path, load_fixture):
    RawStore(tmp_path, TZ).add(parse_channel_page(load_fixture("lydollar.html"), "lydollar"), FETCHED_AT)
    records = [json.loads(line) for line in all_lines(tmp_path)]
    assert len(records) == 20
    for r in records:
        assert list(r) == FIELDS
        assert isinstance(r["message_id"], int)
        assert isinstance(r["has_photo"], bool) and isinstance(r["is_edited"], bool)
        assert r["content_hash"] == sha256_text(r["text_raw"])
        assert r["is_edited"] is False
        assert r["message_date_utc"].endswith("+00:00")
    # Arabic is stored as UTF-8, not \\u escapes.
    assert "الدولار" in "".join(all_lines(tmp_path))


def test_same_message_with_new_text_is_appended_as_edited(tmp_path):
    store = RawStore(tmp_path, TZ)
    store.add([msg(text="دولار =10.13")], FETCHED_AT)
    original_line = all_lines(tmp_path)[0]

    summary = RawStore(tmp_path, TZ).add([msg(text="دولار =10.20")], FETCHED_AT)
    assert (summary.new, summary.edited, summary.skipped) == (0, 1, 0)

    lines = all_lines(tmp_path)
    assert len(lines) == 2
    assert lines[0] == original_line  # old line untouched
    edited = json.loads(lines[1])
    assert edited["message_id"] == 1
    assert edited["is_edited"] is True
    assert edited["text_raw"] == "دولار =10.20"

    # Seeing the edited version again is a no-op.
    again = RawStore(tmp_path, TZ).add([msg(text="دولار =10.20")], FETCHED_AT)
    assert (again.new, again.edited, again.skipped) == (0, 0, 1)
    assert len(all_lines(tmp_path)) == 2


def test_late_utc_message_goes_to_next_libyan_day(tmp_path):
    # 23:30 UTC on 5 Dec = 01:30 on 6 Dec in Tripoli (UTC+2).
    summary = RawStore(tmp_path, TZ).add([msg(date="2026-12-05T23:30:00+00:00")], FETCHED_AT)
    assert summary.files == ["2026-12-06.jsonl"]
    assert not (tmp_path / "2026-12-05.jsonl").exists()
    assert json.loads(all_lines(tmp_path)[0])["message_date_utc"] == "2026-12-05T23:30:00+00:00"


def test_dedup_looks_across_all_daily_files(tmp_path):
    RawStore(tmp_path, TZ).add([msg(message_id=1, date="2026-12-01T10:00:00+00:00")], FETCHED_AT)
    RawStore(tmp_path, TZ).add([msg(message_id=2, date="2026-12-02T10:00:00+00:00")], FETCHED_AT)
    summary = RawStore(tmp_path, TZ).add(
        [msg(message_id=1, date="2026-12-01T10:00:00+00:00"), msg(message_id=2, date="2026-12-02T10:00:00+00:00")],
        FETCHED_AT,
    )
    assert summary.skipped == 2 and summary.new == 0


def test_same_id_in_another_channel_is_a_different_message(tmp_path):
    store = RawStore(tmp_path, TZ)
    store.add([msg(channel="lydollar")], FETCHED_AT)
    summary = store.add([msg(channel="suqalmushir")], FETCHED_AT)
    assert summary.new == 1


def test_corrupt_raw_file_stops_the_run_and_is_not_touched(tmp_path):
    bad = tmp_path / "2026-12-05.jsonl"
    bad.write_bytes(b'{"channel": "lydollar", "message_id": 1, "content_h')
    with pytest.raises(CorruptRawFileError):
        RawStore(tmp_path, TZ)
    assert bad.read_bytes() == b'{"channel": "lydollar", "message_id": 1, "content_h'


def test_append_never_glues_onto_a_line_without_newline(tmp_path):
    store = RawStore(tmp_path, TZ)
    store.add([msg(message_id=1)], FETCHED_AT)
    path = tmp_path / "2026-12-05.jsonl"
    path.write_bytes(path.read_bytes().rstrip(b"\n"))  # simulate a file saved without final newline
    RawStore(tmp_path, TZ).add([msg(message_id=2)], FETCHED_AT)
    assert [json.loads(line)["message_id"] for line in all_lines(tmp_path)] == [1, 2]
