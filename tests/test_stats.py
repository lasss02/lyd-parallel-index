import json
from datetime import date
from zoneinfo import ZoneInfo

import pytest

from fetch import RawStore, parse_channel_page
from stats import channel_stats, format_table, load_post_dates, main

TZ = ZoneInfo("Africa/Tripoli")


def write(raw_dir, records):
    for r in records:
        with (raw_dir / "x.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def rec(message_id, when, channel="lydollar", text="t"):
    return {"channel": channel, "message_id": message_id, "message_date_utc": when, "text_raw": text}


def test_counts_posts_not_lines_and_uses_tripoli_dates(tmp_path):
    write(tmp_path, [
        rec(1, "2026-01-01T10:00:00+00:00"),
        rec(1, "2026-01-01T10:00:00+00:00", text="edited version"),  # same post, 2nd line
        rec(2, "2026-01-01T23:30:00+00:00"),  # = 2026-01-02 01:30 in Tripoli
        rec(3, "2026-01-06T09:00:00+00:00"),
    ])
    s = channel_stats(load_post_dates(tmp_path, TZ)["lydollar"])
    assert s["posts"] == 3
    assert (s["first"], s["last"]) == (date(2026, 1, 1), date(2026, 1, 6))
    assert s["active_days"] == 3  # 1, 2 and 6 January
    assert s["longest_gap_days"] == 3  # 3, 4, 5 January had no post
    assert s["gap_between"] == (date(2026, 1, 2), date(2026, 1, 6))


def test_consecutive_days_have_no_gap(tmp_path):
    write(tmp_path, [rec(1, "2026-01-01T10:00:00+00:00"), rec(2, "2026-01-02T10:00:00+00:00")])
    assert channel_stats(load_post_dates(tmp_path, TZ)["lydollar"])["longest_gap_days"] == 0


def test_on_real_fixture_page(tmp_path, load_fixture):
    RawStore(tmp_path, "Africa/Tripoli").add(
        parse_channel_page(load_fixture("suqalmushir.html"), "suqalmushir"), "2026-12-05T21:00:00+00:00"
    )
    s = channel_stats(load_post_dates(tmp_path, TZ)["suqalmushir"])
    assert s["posts"] == 20
    assert (s["first"], s["last"]) == (date(2026, 10, 22), date(2026, 12, 5))
    assert s["longest_gap_days"] == 13  # nothing between 21 Nov and 5 Dec
    table = format_table({"suqalmushir": s})
    assert "| suqalmushir | 20 | 2026-10-22 | 2026-12-05 |" in table


def test_empty_channel_and_cli(tmp_path, capsys):
    (tmp_path / "config.yaml").write_text(
        'channels: [suqalmushir, lydollar]\nbase_urls: ["https://t.me/s/"]\n', encoding="utf-8"
    )
    raw = tmp_path / "raw"
    raw.mkdir()
    write(raw, [rec(5, "2026-01-01T10:00:00+00:00")])
    assert main(["--config", str(tmp_path / "config.yaml"), "--raw-dir", str(raw)]) == 0
    out = capsys.readouterr().out
    assert "| suqalmushir | 0 | - | - | 0 | 0 |" in out
    assert "| lydollar | 1 | 2026-01-01 | 2026-01-01 | 1 | 0 |" in out


@pytest.mark.parametrize(
    "config_body",
    [
        'channels: [lydollar]\nbase_urls: ["https://t.me/s/"]\ntimezone: Africa/Tripolii\n',  # bad timezone
        "channels: [lydollar\n",  # broken YAML
    ],
)
def test_bad_config_gives_a_clean_error_not_a_traceback(tmp_path, capsys, config_body):
    (tmp_path / "c.yaml").write_text(config_body, encoding="utf-8")
    assert main(["--config", str(tmp_path / "c.yaml"), "--raw-dir", str(tmp_path)]) == 2
    assert capsys.readouterr().err.startswith("ERROR:")


def test_stats_never_writes(tmp_path, load_fixture):
    RawStore(tmp_path, "Africa/Tripoli").add(
        parse_channel_page(load_fixture("lydollar.html"), "lydollar"), "2026-12-05T21:00:00+00:00"
    )
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    load_post_dates(tmp_path, TZ)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
