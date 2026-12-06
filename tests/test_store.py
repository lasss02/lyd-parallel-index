import json

import pytest

import fetch
from fetch import MASK_VERSION, CorruptRawFileError, RawStore, parse_channel_page, sha256_text

TZ = "Africa/Tripoli"
FETCHED_AT = "2026-12-05T21:00:00+00:00"
FIELDS = [
    "channel", "message_id", "message_date_utc", "text_raw", "has_photo",
    "forwarded_from", "content_hash", "mask_version", "is_edited", "tg_edited", "fetched_at",
]


def msg(message_id=1, text="دولار =10.13", date="2026-12-05T10:00:00+00:00", channel="lydollar",
        mask_version=MASK_VERSION):
    # `text` is the already-masked text, as parse_channel_page would return it.
    return {
        "channel": channel,
        "message_id": message_id,
        "message_date_utc": date,
        "text_raw": text,
        "has_photo": False,
        "forwarded_from": None,
        "content_hash": sha256_text(text),
        "mask_version": mask_version,
        "tg_edited": False,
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
        for flag in ("has_photo", "is_edited", "tg_edited"):
            assert isinstance(r[flag], bool)
        assert r["content_hash"] == sha256_text(r["text_raw"])
        assert r["mask_version"] == MASK_VERSION
        assert r["is_edited"] is False
        assert r["message_date_utc"].endswith("+00:00")
    assert [r["message_id"] for r in records if r["tg_edited"]] == [21820]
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


def test_edit_back_to_an_older_text_is_stored_again(tmp_path):
    # A -> B -> A: the third version must be written, so the latest line is A again.
    for text in ["دولار =10.13", "دولار =10.20", "دولار =10.13"]:
        RawStore(tmp_path, TZ).add([msg(text=text)], FETCHED_AT)
    records = [json.loads(line) for line in all_lines(tmp_path)]
    assert [r["text_raw"] for r in records] == ["دولار =10.13", "دولار =10.20", "دولار =10.13"]
    assert [r["is_edited"] for r in records] == [False, True, True]

    # And A seen once more is now a duplicate of the latest version.
    again = RawStore(tmp_path, TZ).add([msg(text="دولار =10.13")], FETCHED_AT)
    assert (again.new, again.edited, again.skipped) == (0, 0, 1)


def test_new_mask_version_with_different_hash_is_a_remask_not_an_edit(tmp_path):
    RawStore(tmp_path, TZ).add([msg(text="للتواصل 0910000000", mask_version=1)], FETCHED_AT)
    summary = RawStore(tmp_path, TZ).add([msg(text="للتواصل [masked]", mask_version=2)], FETCHED_AT)
    assert (summary.new, summary.edited, summary.remasked, summary.skipped) == (0, 0, 1, 0)
    lines = [json.loads(line) for line in all_lines(tmp_path)]
    assert len(lines) == 2
    assert lines[1]["mask_version"] == 2
    assert lines[1]["is_edited"] is False

    # The re-masked line is now the latest version: the same post again is skipped,
    # and a real change under the new rules is an edit.
    store = RawStore(tmp_path, TZ)
    assert store.classify(msg(text="للتواصل [masked]", mask_version=2)) == "skipped"
    assert store.classify(msg(text="للتواصل [masked] الآن", mask_version=2)) == "edited"


def test_new_mask_version_with_same_hash_is_skipped(tmp_path):
    RawStore(tmp_path, TZ).add([msg(text="دولار =10.13", mask_version=1)], FETCHED_AT)
    summary = RawStore(tmp_path, TZ).add([msg(text="دولار =10.13", mask_version=2)], FETCHED_AT)
    assert (summary.remasked, summary.skipped) == (0, 1)
    assert len(all_lines(tmp_path)) == 1


def test_bumping_mask_version_end_to_end(tmp_path, load_fixture, monkeypatch):
    # Store a real page under the current rules, then change the rules (also mask the
    # "#hashtag" on the first line) and bump MASK_VERSION, as a future commit would.
    html = load_fixture("suqalmushir.html")
    RawStore(tmp_path, TZ).add(parse_channel_page(html, "suqalmushir"), FETCHED_AT)

    old_mask = fetch.mask_text
    monkeypatch.setattr(fetch, "mask_text", lambda t: old_mask(t).replace("#سوق_المشير", "[masked]"))
    monkeypatch.setattr(fetch, "MASK_VERSION", MASK_VERSION + 1)
    summary = RawStore(tmp_path, TZ).add(parse_channel_page(html, "suqalmushir"), FETCHED_AT)

    changed = sum("#سوق_المشير" in json.loads(line)["text_raw"] for line in all_lines(tmp_path))
    assert changed > 0
    assert summary.edited == 0
    assert summary.remasked == changed
    assert summary.skipped == 20 - changed
    records = [json.loads(line) for line in all_lines(tmp_path)]
    remasked = [r for r in records if r["mask_version"] == MASK_VERSION + 1]
    assert len(records) == 20 + changed and len(remasked) == changed
    assert all(r["is_edited"] is False and "#سوق_المشير" not in r["text_raw"] for r in remasked)


def test_latest_version_is_the_newest_fetched_at_not_file_order(tmp_path):
    # Hand-built history: B was fetched after A, even though A's line comes later in the
    # (alphabetically later) file. The latest version is B.
    a, b = msg(text="A"), msg(text="B")
    (tmp_path / "2026-12-05.jsonl").write_text(
        json.dumps({**a, "is_edited": False, "fetched_at": "2026-12-05T10:00:00+00:00"}) + "\n", encoding="utf-8"
    )
    (tmp_path / "2026-12-04.jsonl").write_text(
        json.dumps({**b, "is_edited": True, "fetched_at": "2026-12-05T11:00:00+00:00"}) + "\n", encoding="utf-8"
    )
    store = RawStore(tmp_path, TZ)
    assert store.classify(msg(text="B")) == "skipped"
    assert store.classify(msg(text="A")) == "edited"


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
