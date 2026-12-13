"""src/check_health.py: fail when no new post or no price for too long; warn on one silent channel."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

import build_daily as bd
import check_health as ch
from test_build_daily import SETTINGS, post

NOW = datetime(2026, 12, 9, 8, 17, tzinfo=timezone.utc)  # 10:17 on 2026-12-09 in Tripoli
CHANNELS = ["suqalmushir", "lydollar"]
LIMITS = ch.Limits(max_silence_hours=26, max_price_gap_days=4, channel_warn_hours=72, timezone="Africa/Tripoli")


@pytest.fixture(autouse=True)
def _plain_output(monkeypatch):
    """The workflow sets GITHUB_ACTIONS; the tests check the plain output unless they set it."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


def status(price_day: str | None = "2026-12-08", **newest: str) -> dict:
    return {"last_run_utc": "2026-12-09T08:17:00Z",
            "channels": {c: {"last_message_id": 7, "last_message_utc": t} for c, t in newest.items()},
            "last_complete_day": None,
            "last_price_day": None if price_day is None else
            {"date": price_day, "status": "ok", "rate": "11.5000"}}


# --------------------------------------------------------------------------- new posts


def test_one_channel_with_a_recent_post_is_enough():
    health = ch.check(status(suqalmushir="2026-12-08T10:00:00Z", lydollar="2026-12-08T09:00:00Z"),
                      CHANNELS, NOW, LIMITS)
    assert health.ok and not health.warnings
    assert "lydollar: newest post 7 at 2026-12-08T09:00:00Z, 23.3 hours ago" in health.info


def test_no_post_from_any_channel_in_26_hours_fails_with_a_clear_message():
    health = ch.check(status(suqalmushir="2026-12-07T10:00:00Z", lydollar="2026-12-08T06:00:00Z"),
                      CHANNELS, NOW, LIMITS)
    assert not health.ok
    assert health.errors[0].startswith("no new post from any channel (suqalmushir, lydollar) in the last 26 hours")
    assert "lydollar: newest post 7 at 2026-12-08T06:00:00Z, 26.3 hours ago" in health.info


def test_a_channel_missing_from_status_counts_as_no_post():
    health = ch.check(status(), CHANNELS, NOW, LIMITS)
    assert not health.ok and "suqalmushir: no post at all" in health.info


# --------------------------------------------------------------------------- one silent channel: a warning


def test_one_channel_silent_for_more_than_72_hours_is_a_warning_not_a_failure():
    # Like suqalmushir in December 2026: its last post 2026-12-06 17:26 UTC, lydollar still posting.
    health = ch.check(status(suqalmushir="2026-12-06T07:26:32Z", lydollar="2026-12-09T07:00:00Z"),
                      CHANNELS, NOW, LIMITS)
    assert health.ok and not health.errors
    assert health.warnings == ["suqalmushir: no new post for 72.8 hours (warning above 72 hours); "
                               "the index runs on the other channel(s) meanwhile"]


def test_a_channel_silent_for_72_hours_or_less_is_not_a_warning():
    health = ch.check(status(suqalmushir="2026-12-06T08:17:00Z", lydollar="2026-12-09T07:00:00Z"),
                      CHANNELS, NOW, LIMITS)
    assert health.ok and not health.warnings


# --------------------------------------------------------------------------- an official rate that was refused


def test_a_refused_official_rate_fails_until_a_person_looks():
    s = status(suqalmushir="2026-12-09T07:00:00Z", lydollar="2026-12-09T07:00:00Z")
    s["official_refused"] = {"date": "2026-12-08", "channel": "lydollar", "message_id": "9", "value": "7.5", "reason": "R"}
    [error] = ch.check(s, CHANNELS, NOW, LIMITS).errors
    assert "7.5" in error and "lydollar:9" in error and "regime_events.csv" in error
    s["official_refused"] = None
    assert ch.check(s, CHANNELS, NOW, LIMITS).ok


# --------------------------------------------------------------------------- no price


def test_no_price_for_more_than_n_days_fails_even_when_posts_keep_coming():
    # 10:17 on the 9th; the last day with a price is the 4th: 5 days > 4.
    health = ch.check(status("2026-12-04", suqalmushir="2026-12-09T07:00:00Z", lydollar="2026-12-09T07:30:00Z"),
                      CHANNELS, NOW, LIMITS)
    assert not health.ok
    assert health.errors == [
        "no price for 5 days: the last day with a price is 2026-12-04 (rate 11.5000, ok), limit 4 days "
        "(Tripoli time). If posts still arrive, none of them is read as a price: has a channel changed "
        "how it writes its prices? Compare the newest posts in data/raw with parse.py."]


def test_a_price_n_days_old_is_still_fine():
    health = ch.check(status("2026-12-05", lydollar="2026-12-09T07:00:00Z"), CHANNELS, NOW, LIMITS)
    assert not health.errors
    assert "last day with a price 2026-12-05 (rate 11.5000, ok), 4 days ago" in health.info


def test_the_day_is_counted_in_tripoli_time():
    # 23:30 UTC on the 8th is already 01:30 on the 9th in Tripoli: the 4th is 5 days back.
    late = datetime(2026, 12, 8, 23, 30, tzinfo=timezone.utc)
    health = ch.check(status("2026-12-04", lydollar="2026-12-08T23:00:00Z"), CHANNELS, late, LIMITS)
    assert health.errors and health.errors[0].startswith("no price for 5 days")


def test_no_price_at_all_fails():
    health = ch.check(status(None, lydollar="2026-12-09T07:00:00Z"), CHANNELS, NOW, LIMITS)
    assert health.errors == ["no day with a price in data/clean/daily.csv at all"]


def test_posts_without_prices_fail_the_check_end_to_end():
    # The silent failure this check is for: the channel posts every day, but from the 2nd on in a
    # shape the parser cannot read. The new-post check alone stays green.
    posts = [post("lydollar", 1, "2026-12-01", "10:00", "الدولار=11.32")]
    posts += [post("lydollar", 1 + i, f"2026-12-0{1 + i}", "10:00", "USD today: 11 dinars 32") for i in range(1, 9)]
    result = bd.build(posts, SETTINGS, [])
    now = datetime(2026, 12, 9, 12, 17, tzinfo=timezone.utc)
    built = bd.build_status(posts, result.daily, now, SETTINGS)
    assert built["last_price_day"] == {"date": "2026-12-01", "status": "ok", "rate": "11.3200"}
    health = ch.check(built, ["lydollar"], now, LIMITS)
    assert "lydollar: newest post 9 at 2026-12-09T08:00:00Z, 4.3 hours ago" in health.info
    assert [e[:17] for e in health.errors] == ["no price for 8 da"]


# --------------------------------------------------------------------------- config and command line


def test_the_project_config_sets_the_limits():
    assert ch.load_limits(ch.ROOT / "config.yaml") == ch.Limits(
        max_silence_hours=26, max_price_gap_days=4, channel_warn_hours=72, timezone="Africa/Tripoli")


@pytest.mark.parametrize("line", ["health_max_price_gap_days: 0", "health_max_price_gap_days: 2.5",
                                  "health_channel_warn_hours: -1", "health_max_silence_hours: true"])
def test_a_bad_limit_is_refused(tmp_path, line):
    path = tmp_path / "config.yaml"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        ch.load_limits(path)


def test_main_reads_status_and_config(tmp_path, capsys):
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status(lydollar="2026-12-09T07:00:00Z")), encoding="utf-8")
    assert ch.main(["--status", str(path), "--now", "2026-12-09T08:17:00+00:00"]) == 0
    out = capsys.readouterr()
    assert out.out.startswith("WARNING: suqalmushir: no post at all")
    assert "OK: " in out.out
    assert ch.main(["--status", str(path), "--now", "2026-12-11T08:17:00+00:00"]) == 1
    assert "no new post from any channel" in capsys.readouterr().err
    assert ch.main(["--status", str(path), "--now", "2026-12-14T08:17:00+00:00"]) == 1
    assert "no price for 6 days" in capsys.readouterr().err
    assert ch.main(["--status", str(tmp_path / "missing.json")]) == 2


def test_main_writes_github_annotations_in_the_workflow(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status("2026-12-04", suqalmushir="2026-12-05T07:00:00Z",
                                      lydollar="2026-12-09T07:00:00Z")), encoding="utf-8")
    assert ch.main(["--status", str(path), "--now", "2026-12-09T08:17:00+00:00"]) == 1
    out = capsys.readouterr().out
    assert "::warning::suqalmushir: no new post for 97.3 hours" in out
    assert "::error::no price for 5 days" in out


def test_a_status_without_last_price_day_cannot_be_checked(tmp_path, capsys):
    path = tmp_path / "status.json"
    old = status(lydollar="2026-12-09T07:00:00Z")
    del old["last_price_day"]
    path.write_text(json.dumps(old), encoding="utf-8")
    assert ch.main(["--status", str(path), "--now", "2026-12-09T08:17:00+00:00"]) == 2
    assert "last_price_day" in capsys.readouterr().err
