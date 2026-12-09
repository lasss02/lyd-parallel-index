"""src/check_health.py: fail when no channel has a new post for too long."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import check_health as ch

NOW = datetime(2026, 12, 9, 8, 17, tzinfo=timezone.utc)
CHANNELS = ["suqalmushir", "lydollar"]


def status(**newest: str) -> dict:
    return {"last_run_utc": "2026-12-09T08:17:00Z",
            "channels": {c: {"last_message_id": 7, "last_message_utc": t} for c, t in newest.items()},
            "last_complete_day": None}


def test_one_channel_with_a_recent_post_is_enough():
    healthy, lines = ch.check(status(suqalmushir="2026-11-20T10:00:00Z", lydollar="2026-12-08T09:00:00Z"),
                              CHANNELS, NOW, 26)
    assert healthy
    assert "lydollar: newest post 7 at 2026-12-08T09:00:00Z, 23.3 hours ago" in lines


def test_no_post_from_any_channel_in_26_hours_fails_with_a_clear_message():
    healthy, lines = ch.check(status(suqalmushir="2026-12-07T10:00:00Z", lydollar="2026-12-08T06:00:00Z"),
                              CHANNELS, NOW, 26)
    assert not healthy
    assert lines[0].startswith("no new post from any channel (suqalmushir, lydollar) in the last 26 hours")
    assert "lydollar: newest post 7 at 2026-12-08T06:00:00Z, 26.3 hours ago" in lines


def test_a_channel_missing_from_status_counts_as_no_post():
    healthy, lines = ch.check(status(), CHANNELS, NOW, 26)
    assert not healthy and "suqalmushir: no post at all" in lines


def test_main_reads_status_and_config(tmp_path, capsys):
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status(lydollar="2026-12-09T07:00:00Z")), encoding="utf-8")
    assert ch.main(["--status", str(path), "--now", "2026-12-09T08:17:00+00:00"]) == 0
    assert capsys.readouterr().out.startswith("OK: ")
    assert ch.main(["--status", str(path), "--now", "2026-12-11T08:17:00+00:00"]) == 1
    assert "no new post from any channel" in capsys.readouterr().err
    assert ch.main(["--status", str(tmp_path / "missing.json")]) == 2


def test_the_project_config_sets_26_hours():
    assert ch.max_silence_hours(ch.ROOT / "config.yaml") == 26
