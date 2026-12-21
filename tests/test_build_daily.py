"""src/build_daily.py: checks, sources, official rate and the daily index (offline, synthetic posts)."""

from __future__ import annotations

import csv
import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest

import build_daily as bd
from parse import dates_in_text, parse_official
from sample_for_labeling import Post

UTC = timezone.utc
TRIPOLI_OFFSET = timedelta(hours=2)  # Africa/Tripoli has no DST
SETTINGS = bd.Settings()
OFFICIAL_TEXT = "سعر الدولار بمصرف ليبيا المركزي لهذا اليوم {} دينار."


def post(channel: str, mid: int, day: str, hhmm: str, text: str) -> Post:
    local = datetime.fromisoformat(f"{day}T{hhmm}")
    return Post(channel, mid, (local - TRIPOLI_OFFSET).replace(tzinfo=UTC), text, False)


def build(posts, events=()):
    return bd.build(posts, SETTINGS, list(events))


def day_row(result, day: str) -> dict:
    return next(r for r in result.daily if r["date"] == day)


def failures(result, check: str) -> list[dict]:
    return [f for f in result.failures if f["check"] == check]


# --------------------------------------------------------------------------- #
# Small pieces


def test_median_of_three_takes_the_middle():
    assert bd.median([11.30, 11.32, 113.0]) == 11.32
    assert bd.median([11.30, 11.32]) == pytest.approx(11.31)


def test_premium_over_the_official_rate():
    assert bd.premium(11.32, 6.4985) == 74.19


def test_a_lydollar_post_marked_suq_almushir_comes_from_suqalmushir():
    text = "#سوق_المشير_للعملات_والذهب_طرابلس_ليبيا\nالدولار=7.10"
    assert bd.source_of("lydollar", text, SETTINGS.source_markers) == "suqalmushir"
    assert bd.source_of("lydollar", "الدولار=7.10", SETTINGS.source_markers) == "lydollar"


def test_settings_come_from_config_and_are_checked(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("daily:\n  hard_range: [3, 30]\n  band_pct: 15\n", encoding="utf-8")
    assert bd.load_settings(cfg).band_pct == 15
    cfg.write_text("daily:\n  hard_range: [30, 3]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="hard_range"):
        bd.load_settings(cfg)
    cfg.write_text("daily:\n  band_pct: -1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="band_pct"):
        bd.load_settings(cfg)


def test_the_project_config_matches_the_defaults():
    assert bd.load_settings(bd.ROOT / "config.yaml") == bd.Settings()


# --------------------------------------------------------------------------- #
# The eight checks, one by one


def test_check_1_grounding_rejects_a_value_not_in_the_text():
    assert bd.check_grounding(7.10, "الدولار=7.10", (8, 12)) is None
    assert "not in the text" in bd.check_grounding(7.15, "الدولار=7.10", (8, 12))
    assert bd.check_grounding(7.10, "الدولار=7.10", (0, 4)) is not None


def test_check_2_hard_range_rejects():
    assert bd.check_hard_range(7.1, SETTINGS) is None
    assert "outside 3-30" in bd.check_hard_range(113.0, SETTINGS)
    assert bd.check_hard_range(2.5, SETTINGS) is not None


def test_check_3_only_price_posts():
    assert bd.check_kind("price") is None
    assert "news" in bd.check_kind("news")
    assert "official" in bd.check_kind("official")


def test_check_4_close_to_the_official_rate_is_flagged():
    assert "official" in bd.check_official_near(6.55, 6.4985, SETTINGS)
    assert bd.check_official_near(11.32, 6.4985, SETTINGS) is None
    assert bd.check_official_near(6.55, None, SETTINGS) is None


def test_check_5_old_date_in_the_text_is_flagged_and_broken_dates_are_ignored():
    day = date(2026, 11, 25)
    assert "2026-11-21" in bd.check_stale_date("#اليوم 2026/11/21{اخر تحديث}\nالدولار=11.3", day, SETTINGS)
    assert bd.check_stale_date("#اليوم 2026/11/24\nالدولار=11.3", day, SETTINGS) is None   # one day: fine
    assert bd.check_stale_date("#اليوم 25025/11/21\nالدولار=11.3", day, SETTINGS) is None  # broken date
    assert bd.check_stale_date("اليوم 21 - 11 - 2026\nالدولار=11.3", day, SETTINGS) is not None
    assert bd.check_stale_date("الدولار=11.3", day, SETTINGS) is None


def test_check_6_outside_the_rolling_band_is_flagged():
    history = [7.0, 7.1, 7.0, 6.9, 7.0, 7.2, 7.0]
    assert "rolling" in bd.check_band(8.2, history, SETTINGS)
    assert bd.check_band(7.9, history, SETTINGS) is None
    assert bd.check_band(8.2, [], SETTINGS) is None


def test_check_7_big_move_is_flagged_unless_another_source_confirms():
    assert "5%" in bd.check_big_move(7.5, 7.0, confirmed=False, settings=SETTINGS)
    assert bd.check_big_move(7.5, 7.0, confirmed=True, settings=SETTINGS) is None
    assert bd.check_big_move(7.2, 7.0, confirmed=False, settings=SETTINGS) is None
    assert bd.check_big_move(7.5, None, confirmed=False, settings=SETTINGS) is None


def test_check_8_sources_that_disagree_flag_the_day():
    assert "lydollar" in bd.check_sources({"lydollar": 7.0, "suqalmushir": 7.2}, SETTINGS)
    assert bd.check_sources({"lydollar": 7.0, "suqalmushir": 7.1}, SETTINGS) is None
    assert bd.check_sources({"lydollar": 7.0}, SETTINGS) is None


# --------------------------------------------------------------------------- #
# The whole build


def test_system_rejects_113_and_takes_the_median_of_the_closes():
    result = build([
        post("suqalmushir", 1, "2026-12-03", "10:00", "الدولار=11.30"),
        post("lydollar", 2, "2026-12-03", "10:05", "الدولار=11.32"),
        post("lydollar", 3, "2026-12-03", "11:00", "الدولار=113.0"),
    ])
    row = day_row(result, "2026-12-03")
    assert row["rate"] == "11.3100"
    assert row["status"] == "confirmed"
    assert row["sources_independent"] == "2" and row["quotes_count"] == "2"
    assert row["raw_ids"] == "suqalmushir:1;lydollar:2"
    [rejected] = failures(result, "hard_range")
    assert (rejected["channel"], rejected["message_id"], rejected["value"]) == ("lydollar", "3", "113.0")


def test_a_day_without_posts_is_no_data_with_no_number():
    result = build([
        post("lydollar", 1, "2026-12-01", "10:00", "الدولار=11.30"),
        post("lydollar", 2, "2026-12-03", "10:00", "الدولار=11.32"),
    ])
    row = day_row(result, "2026-12-02")
    assert row["status"] == "no_data"
    assert row["rate"] == "" and row["rate_min"] == "" and row["premium_pct"] == ""
    assert [r["date"] for r in result.daily] == ["2026-12-01", "2026-12-02", "2026-12-03"]


def test_one_source_with_clean_checks_is_ok_and_the_close_is_the_last_quote():
    result = build([
        post("lydollar", 1, "2026-12-01", "10:00", "الدولار=11.20"),
        post("lydollar", 2, "2026-12-01", "18:00", "الدولار=11.30"),
    ])
    row = day_row(result, "2026-12-01")
    assert (row["rate"], row["rate_open"], row["rate_min"], row["rate_max"]) == ("11.3000", "11.2000", "11.2000", "11.3000")
    assert row["status"] == "ok" and row["flags"] == ""


def test_lydollar_repost_of_suq_almushir_is_not_a_second_source():
    result = build([
        post("suqalmushir", 1, "2026-12-01", "10:00", "الدولار=11.30"),
        post("lydollar", 2, "2026-12-01", "12:00", "#سوق_المشير_للعملات\nالدولار=11.30"),
    ])
    row = day_row(result, "2026-12-01")
    assert row["sources_independent"] == "1" and row["status"] == "ok"


@pytest.mark.parametrize("hhmm, sources, status", [
    ("10:31", "1", "ok"),          # two sources with the 30 minutes used until 2026-12-16
    ("10:45", "1", "ok"),
    ("10:46", "2", "confirmed"),
])
def test_the_same_value_within_45_minutes_is_one_source(hhmm, sources, status):
    posts = [post("suqalmushir", 1, "2026-12-01", "10:00", "الدولار=11.30"),
             post("lydollar", 2, "2026-12-01", hhmm, "الدولار=11.30")]
    row = day_row(bd.build(posts, bd.load_settings(bd.ROOT / "config.yaml"), []), "2026-12-01")
    assert (row["sources_independent"], row["status"]) == (sources, status)


@pytest.mark.parametrize("first, second, minutes", [
    ("dollar_ly", "lydollar", 60),
    ("lydollar", "dollar_ly", 60),
    ("dollar_ly", "suqalmushir", 45),
    ("suqalmushir", "dollar_ly", 45),
    ("lydollar", "suqalmushir", 45),
    ("suqalmushir", "lydollar", 45),
])
def test_each_pair_of_channels_has_its_own_copy_window(first, second, minutes):
    """Up to the limit the second post is a copy; one minute later it is a second source."""
    settings = bd.load_settings(bd.ROOT / "config.yaml")
    for late, sources, status in ((minutes, "1", "ok"), (minutes + 1, "2", "confirmed")):
        posts = [post(first, 1, "2026-12-01", "10:00", "الدولار=11.30"),
                 post(second, 2, "2026-12-01", f"{10 + late // 60}:{late % 60:02d}", "الدولار=11.30")]
        row = day_row(bd.build(posts, settings, []), "2026-12-01")
        assert (row["sources_independent"], row["status"]) == (sources, status), late


def test_a_post_outside_one_window_does_not_hide_a_copy_inside_the_wider_one():
    # Going back from 11:00: the suqalmushir posts are 49 and 50 minutes away (limit 45), lydollar 60 (limit 60).
    posts = [post("lydollar", 1, "2026-12-01", "10:00", "الدولار=11.30"),
             post("suqalmushir", 2, "2026-12-01", "10:10", "الدولار=11.32"),
             post("suqalmushir", 3, "2026-12-01", "10:11", "الدولار=11.30"),
             post("dollar_ly", 4, "2026-12-01", "11:00", "الدولار=11.30")]
    quotes = bd.build(posts, bd.load_settings(bd.ROOT / "config.yaml"), [])
    # suqalmushir:3 copies lydollar:1 (11 minutes), and so does dollar_ly:4: one source with 11.30, one with 11.32.
    row = day_row(quotes, "2026-12-01")
    assert (row["sources_independent"], row["status"]) == ("2", "confirmed")


def test_three_channels_with_their_own_prices_are_three_sources_and_the_rate_is_the_middle_one():
    posts = [post("suqalmushir", 1, "2026-12-01", "10:00", "الدولار=11.30"),
             post("lydollar", 2, "2026-12-01", "10:05", "الدولار=11.34"),
             post("dollar_ly", 3, "2026-12-01", "10:10", "دولار 💵= 11.31 دينار 🔺")]
    row = day_row(bd.build(posts, bd.load_settings(bd.ROOT / "config.yaml"), []), "2026-12-01")
    assert (row["sources_independent"], row["status"], row["rate"]) == ("3", "confirmed", "11.3100")


@pytest.mark.parametrize("value", [
    "60", "[dollar_ly, lydollar]", "{dollar_ly: 60}", "{dollar_ly/dollar_ly: 60}", "{dollar_ly/lydollar: -1}",
    "{dollar_ly/lydollar: 1.5}", "{dollar_ly/lydollar: true}", "{dollar_ly/lydollar: 60, lydollar/dollar_ly: 45}",
])
def test_a_bad_copy_window_of_a_pair_is_refused(tmp_path, value):
    path = tmp_path / "config.yaml"
    path.write_text(f"daily:\n  copy_minutes_by_pair: {value}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="'daily.copy_minutes_by_pair' must"):
        bd.load_settings(path)


def test_with_no_pair_listed_every_pair_has_the_usual_window(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("daily:\n  copy_minutes: 45\n  copy_minutes_by_pair: {}\n", encoding="utf-8")
    posts = [post("lydollar", 1, "2026-12-01", "10:00", "الدولار=11.30"),
             post("dollar_ly", 2, "2026-12-01", "10:46", "الدولار=11.30")]
    assert day_row(bd.build(posts, bd.load_settings(path), []), "2026-12-01")["sources_independent"] == "2"


def test_system_flags_a_price_next_to_the_official_rate():
    result = build([
        post("lydollar", 1, "2026-12-01", "09:00", OFFICIAL_TEXT.format("6.4985")),
        post("lydollar", 2, "2026-12-01", "10:00", "الدولار=6.55"),
    ])
    row = day_row(result, "2026-12-01")
    assert row["status"] == "flagged" and row["flags"] == "official_near"
    assert row["official_base"] == "6.4985"
    assert failures(result, "official_near")[0]["message_id"] == "2"


def test_system_flags_an_old_date_in_the_post():
    result = build([post("suqalmushir", 1, "2026-06-05", "10:00", "#اليوم 2026/6/3{اخر تحديث}\nالدولار=9.30")])
    assert day_row(result, "2026-06-05")["flags"] == "stale_date"


def test_system_rolling_band_and_big_move():
    posts = [post("lydollar", i, f"2026-11-{i:02d}", "10:00", "الدولار=10.00") for i in range(1, 8)]
    posts.append(post("lydollar", 8, "2026-11-08", "10:00", "الدولار=12.00"))
    row = day_row(build(posts), "2026-11-08")
    assert row["status"] == "flagged" and row["flags"] == "band;big_move"


def test_a_big_move_that_is_not_the_close_still_counts_and_flags_the_day():
    posts = [post("lydollar", i, f"2026-02-{i:02d}", "10:00", "الدولار=9.40") for i in range(1, 8)]
    posts += [post("lydollar", 8, "2026-02-08", "10:00", "الدولار=8.80"),   # -6.4%: big move, in the band
              post("lydollar", 9, "2026-02-08", "12:00", "الدولار=9.45")]
    row = day_row(build(posts), "2026-02-08")
    assert row["rate"] == "9.4500" and row["rate_open"] == "8.8000" and row["rate_min"] == "8.8000"
    assert row["quotes_count"] == "2"
    assert row["status"] == "flagged" and row["flags"] == "big_move"


# The real 2026-02-11 (data/raw): 7 days before it, then the day's posts as they were.
REAL_DAILY_RATES_2026_02 = {4: 9.14, 5: 9.11, 6: 9.11, 7: 9.115, 8: 9.115, 9: 9.24, 10: 9.385}
EXCHANGE_COMPANY_17381 = ("🟢 اليوم الأربعاء 11 - 02 - 2026. \n\n💵 سعر الدولار في أغلب شركات الصرافة اليوم:\n"
                          "7.415 دينار\n\n🏦 سعر الإيداع\n14,830 دينار\n\n"
                          "🔸 ملاحظة: سعر الإيداع يختلف من شركة صرافة لأخرى.")
SUQ_1342 = ("#سوق_المشير_للعملات_والذهب_طرابلس_ليبيا\n\n(اليوم الاربعاء)2026/2/11{اخر تحديث}الساعة6:15\n\n"
            "دولار =9.70\n\n#دمتم_بخير_في_حفظ_الله_ورعايته")


def real_2026_02_11():
    posts = [post("lydollar", day, f"2026-02-{day:02d}", "12:00", f"الدولار={rate}")
             for day, rate in REAL_DAILY_RATES_2026_02.items()]
    posts.append(post("lydollar", 17381, "2026-02-11", "12:01", EXCHANGE_COMPANY_17381))
    for mid, hhmm, value in ((17383, "12:43", "9.47"), (17385, "14:41", "9.58"), (17387, "15:06", "9.61"),
                             (17390, "16:22", "9.58"), (17392, "17:29", "9.67")):
        posts.append(post("lydollar", mid, "2026-02-11", hhmm, f"الدولار={value}"))
    posts.append(post("suqalmushir", 1342, "2026-02-11", "18:17", SUQ_1342))
    posts.append(post("lydollar", 17395, "2026-02-11", "18:47", "الدولار=9.66"))
    return build(posts)


def test_real_2026_02_11_value_outside_the_band_is_left_out_of_the_day():
    result = real_2026_02_11()
    row = day_row(result, "2026-02-11")
    assert row["rate_open"] != "7.4150" and row["rate_min"] != "7.4150"
    assert (row["rate"], row["rate_open"], row["rate_min"], row["rate_max"]) == ("9.6800", "9.4700", "9.4700", "9.7000")
    assert row["quotes_count"] == "7" and row["sources_independent"] == "2"
    assert "lydollar:17381" not in row["raw_ids"]
    assert row["status"] == "flagged" and row["flags"] == "band;big_move"
    logged = {(f["message_id"], f["check"]) for f in result.failures if f["date"] == "2026-02-11"}
    assert logged == {("17381", "band"), ("17381", "big_move")}


def test_a_day_with_only_values_outside_the_band_is_flagged_with_no_number():
    posts = [post("lydollar", i, f"2026-11-{i:02d}", "10:00", "الدولار=10.00") for i in range(1, 8)]
    posts.append(post("lydollar", 8, "2026-11-08", "10:00", "الدولار=12.00"))
    posts.append(post("lydollar", 9, "2026-11-09", "10:00", "الدولار=10.10"))
    result = build(posts)
    row = day_row(result, "2026-11-08")
    assert row["status"] == "flagged" and row["flags"] == "band;big_move"
    assert row["rate"] == row["rate_open"] == row["rate_min"] == row["raw_ids"] == ""
    assert row["quotes_count"] == "0" and row["sources_independent"] == "0"
    # the left-out value is not history either: the next day compares with 10.00, not 12.00
    assert day_row(result, "2026-11-09")["status"] == "ok"


def test_a_value_outside_the_band_cannot_confirm_a_big_move():
    posts = [post("lydollar", i, f"2026-11-{i:02d}", "10:00", "الدولار=10.00") for i in range(1, 8)]
    posts += [post("lydollar", 8, "2026-11-08", "10:00", "الدولار=11.40"),     # +14%: big move, in the band
              post("suqalmushir", 9, "2026-11-08", "11:00", "الدولار=11.60")]  # +16%: outside the band
    row = day_row(build(posts), "2026-11-08")
    assert row["rate"] == "11.4000" and row["sources_independent"] == "1"
    assert row["flags"] == "band;big_move"


def test_level_shift_side_needs_most_values_out_on_one_side():
    history = [10.0] * 7
    assert bd.level_shift_side([8.0, 8.1, 7.9], history, SETTINGS) == -1
    assert bd.level_shift_side([12.0, 12.1, 10.0], history, SETTINGS) == 1     # 2 of 3 out, above
    assert bd.level_shift_side([8.0, 10.0], history, SETTINGS) == 0            # half is not most
    assert bd.level_shift_side([8.0, 12.0, 8.1, 12.1], history, SETTINGS) == 0  # split sides
    assert bd.level_shift_side([8.0], [], SETTINGS) == 0                       # no band yet
    assert bd.level_shift_side([], history, SETTINGS) == 0


def series(rates: dict[str, list[float]], channel: str = "lydollar"):
    """Posts from {day: [values]}: one post per value, an hour apart from 10:00."""
    posts, mid = [], 0
    for day, values in rates.items():
        for i, v in enumerate(values):
            mid += 1
            posts.append(post(channel, mid, day, f"{10 + i:02d}:00", f"الدولار={v}"))
    return posts


def test_a_20pct_drop_over_3_days_is_followed_not_stuck():
    rates = {f"2026-11-{d:02d}": [10.0, 10.0] for d in range(1, 8)}
    rates |= {"2026-11-08": [9.3, 9.3], "2026-11-09": [8.6, 8.6], "2026-11-10": [8.0, 8.0],
              "2026-11-11": [8.0, 7.98], "2026-11-12": [8.0, 8.02], "2026-11-13": [7.95, 8.0]}
    result = build(series(rates))
    rows = {r["date"]: r for r in result.daily}
    # Day 1 outside the band: flagged, left out (no number), as before.
    assert rows["2026-11-10"]["status"] == "flagged" and rows["2026-11-10"]["rate"] == ""
    assert "band" in rows["2026-11-10"]["flags"]
    # Day 2 outside the band on the same side: the new level is taken.
    assert rows["2026-11-11"]["rate"] == "7.9800" and rows["2026-11-11"]["quotes_count"] == "2"
    assert rows["2026-11-11"]["status"] == "flagged" and "level_shift" in rows["2026-11-11"]["flags"]
    assert "band" not in rows["2026-11-11"]["flags"]
    # After it the band sits at the new level: the index goes on.
    assert (rows["2026-11-12"]["rate"], rows["2026-11-12"]["status"]) == ("8.0200", "ok")
    assert (rows["2026-11-13"]["rate"], rows["2026-11-13"]["status"]) == ("8.0000", "ok")
    assert {f["check"] for f in result.failures if f["date"] == "2026-11-11"} >= {"level_shift"}


def test_a_sudden_20pct_drop_is_taken_on_day_two_and_then_ok():
    # Without the rule every day at the new level would be outside the band and left out, and the
    # band (made of kept days only) would never move: the index would be stuck.
    rates = {f"2026-11-{d:02d}": [10.0] for d in range(1, 8)}
    rates |= {f"2026-11-{d:02d}": [8.0] for d in range(8, 16)}
    rows = {r["date"]: r for r in build(series(rates)).daily}
    assert rows["2026-11-08"]["rate"] == ""
    assert rows["2026-11-09"]["rate"] == "8.0000" and "level_shift" in rows["2026-11-09"]["flags"]
    assert all(rows[f"2026-11-{d}"]["status"] == "ok" for d in range(10, 16))


def test_one_day_outside_the_band_then_back_is_no_level_shift():
    rates = {f"2026-11-{d:02d}": [10.0] for d in range(1, 8)}
    rates |= {"2026-11-08": [8.0], "2026-11-09": [10.05]}
    rows = {r["date"]: r for r in build(series(rates)).daily}
    assert rows["2026-11-08"]["rate"] == "" and rows["2026-11-09"]["rate"] == "10.0500"
    assert rows["2026-11-09"]["status"] == "ok"


def test_two_days_outside_the_band_on_opposite_sides_is_no_level_shift():
    rates = {f"2026-11-{d:02d}": [10.0] for d in range(1, 8)}
    rates |= {"2026-11-08": [8.0], "2026-11-09": [12.0]}
    rows = {r["date"]: r for r in build(series(rates)).daily}
    assert rows["2026-11-09"]["rate"] == "" and rows["2026-11-09"]["flags"] == "band;big_move"


def test_a_day_without_posts_between_the_two_days_still_counts_as_in_a_row():
    rates = {f"2026-11-{d:02d}": [10.0] for d in range(1, 8)}
    rates |= {"2026-11-08": [8.0], "2026-11-10": [8.0]}   # 2026-11-09: no post (no_data)
    rows = {r["date"]: r for r in build(series(rates)).daily}
    assert rows["2026-11-09"]["status"] == "no_data"
    assert rows["2026-11-10"]["rate"] == "8.0000" and "level_shift" in rows["2026-11-10"]["flags"]


def test_on_a_level_shift_day_a_value_outside_on_the_other_side_is_still_left_out():
    rates = {f"2026-11-{d:02d}": [10.0] for d in range(1, 8)}
    rates |= {"2026-11-08": [8.0, 8.0], "2026-11-09": [8.0, 8.05, 12.5]}
    result = build(series(rates))
    row = day_row(result, "2026-11-09")
    assert row["quotes_count"] == "2" and row["rate_max"] == "8.0500"
    assert row["flags"].split(";")[:2] == ["band", "level_shift"]


def test_big_move_confirmed_by_a_second_source_is_not_flagged():
    posts = [post("lydollar", i, f"2026-11-{i:02d}", "10:00", "الدولار=10.00") for i in range(1, 8)]
    posts += [post("lydollar", 8, "2026-11-08", "10:00", "الدولار=10.60"),
              post("suqalmushir", 9, "2026-11-08", "11:00", "الدولار=10.62")]
    row = day_row(build(posts), "2026-11-08")
    assert row["status"] == "confirmed" and row["flags"] == ""


def test_two_sources_that_disagree_flag_the_day():
    result = build([
        post("suqalmushir", 1, "2026-12-01", "10:00", "الدولار=11.00"),
        post("lydollar", 2, "2026-12-01", "10:05", "الدولار=11.40"),
    ])
    row = day_row(result, "2026-12-01")
    assert row["status"] == "flagged" and row["flags"] == "sources_disagree"
    [f] = failures(result, "sources_disagree")
    assert f["date"] == "2026-12-01" and "3.6%" in f["reason"]


def test_news_and_official_posts_never_become_a_market_rate():
    result = build([
        post("lydollar", 1, "2026-12-01", "09:00", OFFICIAL_TEXT.format("6.4985")),
        post("lydollar", 2, "2026-12-01", "10:00", "الدولار يرتفع\nhttps://example.com/x"),
    ])
    assert day_row(result, "2026-12-01")["status"] == "no_data"


def test_cheque_rate_and_premiums():
    result = build([
        post("lydollar", 1, "2026-12-03", "09:00", OFFICIAL_TEXT.format("6.4985")),
        post("lydollar", 2, "2026-12-03", "10:00", "الدولار=11.32\nدولار بشيك=12.10"),
    ])
    row = day_row(result, "2026-12-03")
    assert row["cheque_rate"] == "12.1000"
    assert row["premium_pct"] == "74.19" and row["premium_with_tax_pct"] == "74.19"


def test_the_build_is_the_same_every_time():
    posts = [
        post("lydollar", 2, "2026-12-01", "10:05", "الدولار=11.32"),
        post("suqalmushir", 1, "2026-12-01", "10:00", "الدولار=11.30"),
        post("lydollar", 3, "2026-12-02", "10:00", "الدولار=113.0"),
    ]
    assert build(posts) == build(list(reversed(posts)))


# --------------------------------------------------------------------------- #
# Official rate


@pytest.mark.parametrize("text, expected", [
    ("سعر الدولار من مصرف ليبيا المركزي - اليوم الاربعاء\n\n4.7741 د . ل للبيع - 4.7503 د . ل للشراء",
     (4.7503, 4.7741, 4.7741, None)),
    ("💵 سعر الدولار من مصرف ليبيا المركزي - اليوم الخميس\n\nبيع: 4.9134 د.ل\nشراء: 4.8889 د.ل",
     (4.8889, 4.9134, 4.9134, None)),
    ("💸 سعر الدولار في مصرف ليبيا المركزي - اليوم الاحد\n\n4.8157 د . ل للبيع \n\n4.7917 د . ل للشراء",
     (4.7917, 4.8157, 4.8157, None)),
    ("💲سعر الدولار بمصرف ليبيا المركزي لهذا اليوم:\n\nسعر البيع: 6.3786 دينار.\nسعر الشراء: 6.3467 دينار.",
     (6.3467, 6.3786, 6.3786, None)),
    ("💵 سعر الدولار من مصرف ليبيا المركزي - اليوم الاثنين \n\n4.8621 د . ل4.8378 د . ل",
     (4.8378, 4.8621, 4.8621, None)),
    ("💲سعر الدولار بمصرف ليبيا المركزي لهذا اليوم \n6.3334 دينار.", (None, None, 6.3334, None)),
    ("💲سعر الدولار بمصرف ليبيا المركزي لهذا اليوم 4.8288 دينار.\n\n🟢  يضاف إلى هذا السعر ضريبة 15%.\n\n"
     "أي أنه يساوي 5.55312 بعد إضافة الضريبة.", (None, None, 4.8288, 15.0)),
    ("💲سعر الدولار بمصرف ليبيا المركزي لهذا اليوم 4.8735 دينار🔺\n\n📣(تنويه: يضاف إلى هذا السعر ضريبة 27%)",
     (None, None, 4.8735, 27.0)),
    ("سعر الدولار بمصرف #ليبيا_المركزي لهذا اليوم 4.8240\nيعني تودع في بطاقة 10 دولار = 48.240 دينار\n"
     "إيداع البطاقات مصرف #الامان =48.290 دينار", (None, None, 4.824, None)),
])
def test_official_rate_from_real_post_layouts(text, expected):
    rate = parse_official(text)
    assert (rate.buy, rate.sell, rate.base, rate.tax_pct) == expected


def test_a_conditional_tax_line_is_not_a_stated_tax():
    text = ("💲سعر الدولار بمصرف ليبيا المركزي لهذا اليوم 6.3311 دينار.\n\n🟢  في حال اضيف ضريبة 15% "
            "(للأغراض الشخصية).\n\nفإنه يساوي 7,280765 دينار بعد إضافة الضريبة.")
    assert parse_official(text).tax_pct is None


def test_an_unreadable_official_post_gives_nothing():
    assert parse_official("سعر الدولار من مصرف ليبيا المركزي اليوم") is None


def test_official_outside_the_hard_range_is_rejected_and_logged():
    text = "سعر الدولار من مصرف ليبيا المركزي بدون عمولة المصارف\n\n48,184د.ل🏛 للبيع. 4.7944 د. ل للشراء"
    result = build([post("lydollar", 1, "2023-03-15", "10:00", text)])
    assert result.official == []
    [f] = failures(result, "official")
    assert f["value"] == "48.184" and "outside" in f["reason"]


TAX_LINE = "\nيضاف إلى هذا السعر ضريبة {}%."


@pytest.mark.parametrize("tax", ["9" * 400, "900", "100.5"])
def test_a_tax_outside_0_to_100_is_left_out_and_logged(tax):
    # 400 nines are float("inf"): meta.json got "Infinity", which no browser reads, and the page went down.
    result = build([
        post("lydollar", 1, "2026-12-03", "09:00", OFFICIAL_TEXT.format("6.5000") + TAX_LINE.format("15")),
        post("lydollar", 2, "2026-12-06", "09:00", OFFICIAL_TEXT.format("6.5100") + TAX_LINE.format(tax)),
    ])
    row = result.official[-1]
    assert (row["official_base"], row["tax_pct"], row["tax_used_pct"]) == ("6.5100", "", "15")  # the rate stays, the tax is the one before
    [f] = failures(result, "official")
    assert f["message_id"] == "2" and "tax" in f["reason"] and "outside 0-100" in f["reason"] and len(f["reason"]) < 120


@pytest.mark.parametrize("tax", ["0", "100"])
def test_a_tax_of_0_or_100_is_kept(tax):
    result = build([post("lydollar", 1, "2026-12-03", "09:00", OFFICIAL_TEXT.format("6.5000") + TAX_LINE.format(tax))])
    assert result.official[0]["tax_used_pct"] == tax and not result.failures


@pytest.mark.parametrize("rate", ["29.9", "6.9", "5.51"])
def test_a_big_jump_of_the_official_rate_is_rejected_and_logged(rate):
    # 29.9 gave a premium of -61% with status ok. Between two official posts since 2023 the rate never moved
    # more than 1.88%, the two devaluations aside.
    result = build([
        post("lydollar", 1, "2026-12-03", "09:00", OFFICIAL_TEXT.format("6.5000")),
        post("lydollar", 2, "2026-12-06", "09:00", OFFICIAL_TEXT.format(rate)),
        post("lydollar", 3, "2026-12-06", "10:00", "الدولار=11.32"),
        post("lydollar", 4, "2026-12-07", "09:00", OFFICIAL_TEXT.format("6.5100")),
    ])
    assert day_row(result, "2026-12-06")["official_base"] == "6.5000"
    assert day_row(result, "2026-12-06")["premium_pct"] == "74.15"
    [f] = failures(result, "official")
    assert (f["message_id"], f["value"]) == ("2", str(float(rate))) and "regime_events.csv" in f["reason"]
    assert day_row(result, "2026-12-07")["official_base"] == "6.5100"  # the next post is compared with 6.5, not with the refused one


def test_a_jump_is_accepted_only_as_the_devaluation_listed_by_hand():
    before = post("lydollar", 1, "2026-01-15", "09:00", OFFICIAL_TEXT.format("5.4473"))
    after = [post("lydollar", 2, "2026-01-19", "09:00", OFFICIAL_TEXT.format("6.3896")),
             post("lydollar", 3, "2026-01-20", "09:00", OFFICIAL_TEXT.format("6.3900"))]
    listed = [bd.RegimeEvent("2025-04-06", "devaluation", None, 12.9, "", "news"),
              bd.RegimeEvent("2026-01-18", "devaluation", None, 14.7, "", "news")]
    assert [p.rate.base for p in build([before, *after], listed).official_posts] == [5.4473, 6.3896, 6.39]
    # Not listed yet: refused, every day, until a person lists it.
    result = build([before, *after])
    assert [p.rate.base for p in result.official_posts] == [5.4473] and len(failures(result, "official")) == 2
    # Listed, but the post gives another size than the 14.7%.
    wrong = post("lydollar", 2, "2026-01-19", "09:00", OFFICIAL_TEXT.format("8.3896"))
    assert [p.rate.base for p in build([before, wrong], listed).official_posts] == [5.4473]


def test_a_refused_official_rate_stays_in_the_status_until_a_good_one_comes():
    posts = [post("lydollar", 1, "2026-12-03", "09:00", OFFICIAL_TEXT.format("6.5000")),
             post("lydollar", 2, "2026-12-06", "09:00", OFFICIAL_TEXT.format("29.9"))]
    now = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)
    result = build(posts)
    refused = bd.build_status(posts, result.daily, now, SETTINGS, result.official_refused)["official_refused"]
    assert (refused["date"], refused["message_id"], refused["value"]) == ("2026-12-06", "2", "29.9")
    posts.append(post("lydollar", 3, "2026-12-06", "12:00", OFFICIAL_TEXT.format("6.5100")))
    assert build(posts).official_refused is None


def test_no_file_for_the_page_can_hold_infinity_or_nan():
    with pytest.raises(ValueError):
        bd.page_json([{"date": "2026-12-01", "rate": float("inf")}])
    calls = [(p.name, line) for p in sorted((bd.ROOT / "src").glob("*.py"))
             for line in p.read_text(encoding="utf-8").splitlines() if re.search(r"json\.dumps?\(", line)]
    assert len(calls) >= 5
    assert [c for c in calls if "allow_nan=False" not in c[1]] == []


def test_official_is_carried_three_work_days_then_marked_stale():
    # 2026-12-03 is a Thursday; Friday and Saturday are not work days.
    result = build([
        post("lydollar", 1, "2026-12-03", "09:00", OFFICIAL_TEXT.format("6.5253")),
        post("lydollar", 2, "2026-12-10", "10:00", "الدولار=11.30"),
    ])
    status = {r["date"]: r["status"] for r in result.official}
    assert status == {"2026-12-03": "posted", "2026-12-04": "carried", "2026-12-05": "carried",
                      "2026-12-06": "carried", "2026-12-07": "carried", "2026-12-08": "carried",
                      "2026-12-09": "stale", "2026-12-10": "stale"}
    stale = next(r for r in result.official if r["date"] == "2026-12-09")
    assert stale["official_base"] == "6.5253" and stale["source"] == "lydollar:1"
    assert day_row(result, "2026-12-10")["official_base"] == ""  # a stale official rate is not used


def test_tax_from_the_post_then_carried_then_ended_by_a_regime_event():
    events = [bd.RegimeEvent("2026-01-18", "end of tax", 0.0, None, "", "news"),
              bd.RegimeEvent("2026-01-18", "devaluation", None, 14.7, "", "news")]
    result = build([
        post("lydollar", 1, "2026-01-13", "09:00", OFFICIAL_TEXT.format("5.4447") + "\nيضاف إلى هذا السعر ضريبة 15%."),
        post("lydollar", 2, "2026-01-14", "09:00", OFFICIAL_TEXT.format("5.4478")),
        post("lydollar", 3, "2026-01-19", "09:00", OFFICIAL_TEXT.format("6.3896") + "\nيضاف إلى هذا السعر ضريبة 15%."),
    ], events)
    rows = {r["date"]: r for r in result.official}
    assert (rows["2026-01-13"]["tax_pct"], rows["2026-01-13"]["tax_from"]) == ("15", "post")
    assert rows["2026-01-13"]["official_with_tax"] == "6.2614"
    assert (rows["2026-01-14"]["tax_pct"], rows["2026-01-14"]["tax_from"]) == ("", "carried")
    assert rows["2026-01-14"]["official_with_tax"] == "6.2650"
    # The post still says 15%, the regime event says the tax ended on 2026-01-18.
    assert rows["2026-01-19"]["tax_pct"] == "15" and rows["2026-01-19"]["tax_from"] == "regime_events"
    assert rows["2026-01-19"]["tax_used_pct"] == "0" and rows["2026-01-19"]["official_with_tax"] == "6.3896"


def test_a_devaluation_event_changes_the_tax_on_the_day_the_new_official_rate_comes():
    # The real case of 2026-01-18 (a Sunday): the central bank devalued and ended the tax that day,
    # but the channels posted the new rate only on the 19th. Ending the tax on the 18th, with the
    # old rate still in use, gave a day that never was: no tax and the old rate (premium 62.47%).
    events = [bd.RegimeEvent("2026-01-18", "devaluation 14.7% and end of tax", 0.0, 14.7, "", "news")]
    posts = [
        post("lydollar", 1, "2026-01-15", "09:00", OFFICIAL_TEXT.format("5.4473") + "\nيضاف إلى هذا السعر ضريبة 15%."),
        post("lydollar", 2, "2026-01-17", "12:00", "الدولار=8.67"),
        post("lydollar", 3, "2026-01-18", "12:00", "الدولار=8.85"),
        post("lydollar", 4, "2026-01-19", "09:00", OFFICIAL_TEXT.format("6.3896") + "\nيضاف إلى هذا السعر ضريبة 15%."),
        post("lydollar", 5, "2026-01-19", "12:00", "الدولار=9.075"),
    ]
    result = build(posts, events)
    official = {r["date"]: r for r in result.official}
    # The 18th: the old rate with the old tax, as on the 17th.
    assert (official["2026-01-18"]["official_base"], official["2026-01-18"]["tax_used_pct"]) == ("5.4473", "15")
    assert official["2026-01-18"]["official_with_tax"] == "6.2644"
    assert day_row(result, "2026-01-18")["premium_with_tax_pct"] == "41.27"   # 8.85 / 6.2644, not 62.47
    # The 19th: the new rate and no tax, together (the post's "15%" is the old wording).
    assert (official["2026-01-19"]["official_base"], official["2026-01-19"]["tax_used_pct"]) == ("6.3896", "0")
    assert official["2026-01-19"]["tax_from"] == "regime_events"
    assert day_row(result, "2026-01-19")["premium_with_tax_pct"] == "42.03"

    # An official post after the event that still has the old rate does not start the change.
    old_rate_again = posts[:3] + [post("lydollar", 6, "2026-01-18", "15:00", OFFICIAL_TEXT.format("5.4473"))] + posts[3:]
    official = {r["date"]: r for r in build(old_rate_again, events).official}
    assert official["2026-01-18"]["tax_used_pct"] == "15" and official["2026-01-19"]["tax_used_pct"] == "0"

    # No new rate posted yet: the tax stays as it was.
    official = {r["date"]: r for r in build(posts[:3], events).official}
    assert official["2026-01-18"]["tax_used_pct"] == "15"


def test_the_personal_purposes_tax_runs_from_the_devaluation_to_its_own_end():
    # data/ref/regime_events.csv as it is now: official_with_tax is the cost for personal purposes.
    # The devaluation of 2026-01-18 has no tax_pct (the 15% stayed for personal purposes), and a
    # second event ends the tax on 2026-02-27 (the last day the archive proves it is 02-26).
    events = [bd.RegimeEvent("2026-01-18", "devaluation 14.7%, tax kept for personal purposes", None, 14.7, "", "news"),
              bd.RegimeEvent("2026-02-27", "end of the personal-purposes tax", 0.0, None, "", "news")]
    posts = [
        post("lydollar", 1, "2026-01-15", "09:00", OFFICIAL_TEXT.format("5.4473") + "\nيضاف إلى هذا السعر ضريبة 15%."),
        post("lydollar", 2, "2026-01-18", "12:00", "الدولار=8.85"),
        post("lydollar", 3, "2026-01-19", "09:00", OFFICIAL_TEXT.format("6.3896") + "\nيضاف إلى هذا السعر ضريبة 15%."),
        post("lydollar", 4, "2026-01-19", "12:00", "الدولار=9.075"),
        post("lydollar", 5, "2026-02-02", "09:00", OFFICIAL_TEXT.format("6.3334")),        # no tax line any more
        post("lydollar", 6, "2026-02-26", "09:00", OFFICIAL_TEXT.format("6.3334")),
        post("lydollar", 7, "2026-02-26", "12:00", "الدولار=10.03"),
        post("lydollar", 8, "2026-03-01", "09:00", OFFICIAL_TEXT.format("6.3388") + "\nيضاف إلى هذا السعر ضريبة 15%."),
        post("lydollar", 9, "2026-03-01", "12:00", "الدولار=10.0"),
    ]
    result = build(posts, events)
    official = {r["date"]: r for r in result.official}
    assert official["2026-01-18"]["tax_used_pct"] == "15"
    # The new rate with the 15%: 6.3896 x 1.15 = 7.3480; 9.075 / 7.348 - 1 = 23.50%.
    assert (official["2026-01-19"]["tax_used_pct"], official["2026-01-19"]["official_with_tax"]) == ("15", "7.3480")
    assert day_row(result, "2026-01-19")["premium_with_tax_pct"] == "23.50"
    # Posts with no tax line carry the 15% until the event; 02-26 is the last day with it.
    assert official["2026-02-02"]["tax_used_pct"] == "15" and official["2026-02-26"]["tax_used_pct"] == "15"
    assert day_row(result, "2026-02-26")["premium_with_tax_pct"] == "37.71"           # 10.03 / 7.2834
    # 02-27: no tax, from regime_events; a later post that still says 15% is not followed.
    assert (official["2026-02-27"]["tax_used_pct"], official["2026-02-27"]["tax_from"]) == ("0", "regime_events")
    assert official["2026-03-01"]["tax_used_pct"] == "0"
    assert day_row(result, "2026-03-01")["premium_with_tax_pct"] == day_row(result, "2026-03-01")["premium_pct"]


def test_regime_events_csv_ends_the_personal_purposes_tax_on_2026_02_27():
    events = {e.date: e for e in bd.load_events(bd.ROOT / "data" / "ref" / "regime_events.csv")}
    assert (events["2026-01-18"].tax_pct, events["2026-01-18"].devaluation_pct) == (None, 14.7)
    assert events["2026-02-27"].tax_pct == 0.0 and "17622" in events["2026-02-27"].source
    assert [d for d, e in events.items() if e.tax_pct == 0.0] == ["2026-02-27"]


def test_dates_in_text():
    assert dates_in_text("اليوم 2026/11/21{اخر تحديث}") == [date(2026, 11, 21)]
    assert dates_in_text("اليوم الأحد 16 - 03 - 2025.") == [date(2025, 3, 16)]
    assert dates_in_text("2026/13/40 و 25025/1/19 و 5.2325") == []


# --------------------------------------------------------------------------- #
# Regime events and files


def test_regime_events_are_checked_against_official_posts():
    events = [bd.RegimeEvent("2024-03", "tax 27%", 27.0, None, "", "news"),
              bd.RegimeEvent("2025-04-06", "devaluation", None, 13.3, "", "news")]
    posts = [
        post("lydollar", 1, "2024-03-21", "09:00", OFFICIAL_TEXT.format("4.8271")),
        post("lydollar", 2, "2024-03-24", "09:00", OFFICIAL_TEXT.format("4.8542") + "\nيضاف إلى هذا السعر ضريبة 27%"),
        post("lydollar", 3, "2025-03-27", "09:00", OFFICIAL_TEXT.format("4.8492")),
        post("lydollar", 4, "2025-04-06", "09:00", OFFICIAL_TEXT.format("5.5677")),
    ]
    lines = bd.verify_events(events, build(posts, events).official_posts, posts, SETTINGS)
    assert "2024-03-24" in lines[0] and "lydollar:2" in lines[0]
    assert "12.9%" in lines[1] and "13.3%" in lines[1]


def test_main_writes_the_three_files_and_reads_events(tmp_path, capsys):
    import json
    raw = tmp_path / "raw"
    raw.mkdir()
    recs = [
        {"channel": "lydollar", "message_id": 1, "message_date_utc": "2026-12-03T07:00:00+00:00",
         "text_raw": OFFICIAL_TEXT.format("6.4985"), "has_photo": False, "forwarded_from": None,
         "content_hash": "0" * 64, "mask_version": 1, "is_edited": False, "tg_edited": False,
         "fetched_at": "2026-12-03T08:00:00+00:00"},
        {"channel": "lydollar", "message_id": 2, "message_date_utc": "2026-12-03T08:00:00+00:00",
         "text_raw": "الدولار=11.32", "has_photo": False, "forwarded_from": None,
         "content_hash": "0" * 64, "mask_version": 1, "is_edited": False, "tg_edited": False,
         "fetched_at": "2026-12-03T08:00:00+00:00"},
    ]
    (raw / "2026-12-03.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs),
                                          encoding="utf-8")
    out = tmp_path / "data"
    (out / "ref").mkdir(parents=True)
    (out / "ref" / "regime_events.csv").write_text(
        "date,event,tax_pct,devaluation_pct,keyword,source\n2026-11-29,gap,,,تقليص,news\n", encoding="utf-8")
    before = (raw / "2026-12-03.jsonl").read_bytes()

    assert bd.main(["--raw-dir", str(raw), "--data-dir", str(out)]) == 0
    assert (raw / "2026-12-03.jsonl").read_bytes() == before
    with (out / "clean" / "daily.csv").open(encoding="utf-8", newline="") as fh:
        [row] = list(csv.DictReader(fh))
    assert list(row) == bd.DAILY_COLUMNS
    assert row["rate"] == "11.3200" and row["premium_pct"] == "74.19"
    with (out / "ref" / "official_rates.csv").open(encoding="utf-8", newline="") as fh:
        assert next(csv.reader(fh)) == bd.OFFICIAL_COLUMNS
    with (out / "logs" / "failure_log.csv").open(encoding="utf-8", newline="") as fh:
        assert next(csv.reader(fh)) == ["date", "channel", "message_id", "value", "check", "reason"]
    first = (out / "clean" / "daily.csv").read_bytes()
    assert bd.main(["--raw-dir", str(raw), "--data-dir", str(out), "--now", "2026-12-04T08:17:00+00:00"]) == 0
    assert (out / "clean" / "daily.csv").read_bytes() == first
    report = capsys.readouterr().out
    assert "Days by status" in report and "Regime events" in report
    status = json.loads((out / "clean" / "status.json").read_text(encoding="utf-8"))
    assert status == {
        "last_run_utc": "2026-12-04T08:17:00Z",
        "channels": {"lydollar": {"last_message_id": 2, "last_message_utc": "2026-12-03T08:00:00Z"}},
        "last_complete_day": {"date": "2026-12-03", "status": "ok", "rate": "11.3200", "flags": ""},
        "last_price_day": {"date": "2026-12-03", "status": "ok", "rate": "11.3200"},
        "official_refused": None,
    }
    page = json.loads((tmp_path / "docs" / "data" / "daily.json").read_text(encoding="utf-8"))
    assert [d["date"] for d in page] == ["2026-12-03"]
    assert json.loads((tmp_path / "docs" / "data" / "meta.json").read_text(encoding="utf-8"))["last_complete_day"]
    assert bd.main(["--raw-dir", str(raw), "--data-dir", str(out), "--now", "2026-12-04T08:17"]) == 2


def test_page_data_has_every_complete_day_and_not_today():
    posts = [post("lydollar", 1, "2026-12-01", "09:00", OFFICIAL_TEXT.format("6.4985")),
             post("lydollar", 2, "2026-12-01", "10:00", "الدولار=11.32"),
             post("lydollar", 3, "2026-12-03", "10:00", "الدولار=11.30"),
             post("lydollar", 4, "2026-12-04", "10:00", "الدولار=11.40")]
    result = build(posts)
    events = [bd.RegimeEvent("2026-11-29", "gap", None, None, "x", "news"),
              bd.RegimeEvent("2026-04", "injection", None, None, "y", "news")]
    published = [(date(2026, 12, 3), 11.32, "news"), (date(2026, 12, 4), 11.5, "news")]
    audit = {"correct": 50, "total": 50, "wilson_low": 0.9287, "wilson_high": 1.0}
    now = datetime(2026, 12, 4, 8, 0, tzinfo=UTC)  # 10:00 on 2026-12-04 in Tripoli
    days, meta = bd.page_data(result.daily, now, SETTINGS, events, published, audit)
    assert [d["date"] for d in days] == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert days[0] == {"date": "2026-12-01", "rate": 11.32, "cheque_rate": None, "official_base": 6.4985,
                       "premium_pct": 74.19, "status": "ok"}
    assert days[1]["status"] == "no_data" and days[1]["rate"] is None
    assert meta["last_complete_day"]["date"] == "2026-12-03" and meta["last_complete_day"]["rate"] == 11.3
    assert meta["status_counts"] == {"confirmed": 0, "ok": 2, "flagged": 0, "no_data": 1}
    assert meta["audit"] == audit and meta["last_run_utc"] == "2026-12-04T08:00:00Z"
    assert meta["published"][0] == {"date": "2026-12-03", "news": 11.32, "ours": 11.3, "diff_pct": -0.18,
                                    "status": "ok"}
    assert meta["published"][1]["ours"] is None  # 2026-12-04 is today: not shown yet
    assert [e["date"] for e in meta["regime_events"]] == ["2026-11-29", "2026-04"]
    text = bd.page_json(days)
    assert text.splitlines()[1].startswith('{"date": "2026-12-01"') and len(text.splitlines()) == 5
    assert json.loads(text) == days


def test_the_published_daily_json_has_every_complete_day_and_not_the_run_day():
    docs = bd.ROOT / "docs" / "data"
    days = json.loads((docs / "daily.json").read_text(encoding="utf-8"))
    meta = json.loads((docs / "meta.json").read_text(encoding="utf-8"))
    run = datetime.fromisoformat(meta["last_run_utc"])
    with (bd.ROOT / "data" / "clean" / "daily.csv").open(encoding="utf-8", newline="") as fh:
        all_days = [r["date"] for r in csv.DictReader(fh)]
    run_day = run.astimezone(bd.ZoneInfo("Africa/Tripoli")).date().isoformat()
    assert run_day not in [d["date"] for d in days]                         # the day of the run is not over
    assert [d["date"] for d in days] == [d for d in all_days if d < run_day]  # every day before it is there
    assert days[0]["date"] == "2023-01-01"


def test_the_audits_are_counted_together(tmp_path):
    head = "row,channel,message_id,field,correct,notes\n"
    one, two = tmp_path / "one.csv", tmp_path / "two.csv"
    one.write_text(head + "1,lydollar,1,cash,yes,AI\n2,dollar_ly,2,cheque,no,AI | 7:86\n", encoding="utf-8")
    two.write_text(head + "1,lydollar,3,cash,yes,\n", encoding="utf-8")
    result = bd.load_audits([one, two])
    assert (result["correct"], result["total"]) == (2, 3)
    assert result["rounds"] == [{"correct": 1, "total": 2, "by_hand": 0, "with_ai": 2, "cheque": 1, "dollar_ly": 1},
                                {"correct": 1, "total": 1, "by_hand": 1, "with_ai": 0, "cheque": 0, "dollar_ly": 0}]
    assert bd.load_audits([one, tmp_path / "missing.csv"])["total"] == 2
    assert bd.load_audits([tmp_path / "missing.csv"]) is None
    with pytest.raises(ValueError, match="lydollar/1 cash"):              # one price is one check, not two
        bd.load_audits([one, one])


def test_the_two_audits_of_the_project():
    result = bd.load_audits(bd.AUDITS)
    assert (result["correct"], result["total"], result["wilson_low"], result["wilson_high"]) == (100, 100, 0.963, 1.0)
    assert [(r["by_hand"], r["with_ai"], r["cheque"], r["dollar_ly"]) for r in result["rounds"]] == [(11, 39, 2, 0), (10, 40, 2, 10)]
    assert bd.load_audits(bd.AUDITS[:1])["wilson_low"] == 0.9287
    meta = json.loads((bd.ROOT / "docs" / "data" / "meta.json").read_text(encoding="utf-8"))
    assert meta["audit"] == result                                       # what the page shows


def test_status_leaves_out_today_and_takes_the_newest_post_per_channel():
    posts = [post("lydollar", 5, "2026-12-08", "10:00", "الدولار=11.30"),
             post("lydollar", 4, "2026-12-09", "09:00", "الدولار=11.31"),
             post("suqalmushir", 9, "2026-12-07", "18:00", "دولار =11.29")]
    result = build(posts)
    # 2026-12-09 01:30 in Tripoli: the 9th is today, so the last complete day is the 8th.
    now = datetime(2026, 12, 8, 23, 30, tzinfo=UTC)
    status = bd.build_status(posts, result.daily, now, SETTINGS)
    assert status["last_run_utc"] == "2026-12-08T23:30:00Z"
    assert status["channels"]["lydollar"] == {"last_message_id": 4, "last_message_utc": "2026-12-09T07:00:00Z"}
    assert status["channels"]["suqalmushir"]["last_message_id"] == 9
    assert status["last_complete_day"]["date"] == "2026-12-08"
    # The last day with a price counts today: the health check wants the newest price there is.
    assert status["last_price_day"] == {"date": "2026-12-09", "status": "ok", "rate": "11.3100"}
    assert bd.build_status([], [], now, SETTINGS) == {"last_run_utc": "2026-12-08T23:30:00Z", "channels": {},
                                                       "last_complete_day": None, "last_price_day": None,
                                                       "official_refused": None}


def test_main_refuses_a_broken_events_file(tmp_path, capsys):
    raw = tmp_path / "raw"
    raw.mkdir()
    out = tmp_path / "data"
    (out / "ref").mkdir(parents=True)
    (out / "ref" / "regime_events.csv").write_text("date,event\nnot-a-date,x\n", encoding="utf-8")
    assert bd.main(["--raw-dir", str(raw), "--data-dir", str(out)]) == 2
    assert "regime_events" in capsys.readouterr().err
    assert not (out / "clean").exists()


def test_update_report_replaces_only_the_marked_section(tmp_path):
    page = tmp_path / "OPERATIONS.md"
    page.write_text("top\n<!-- daily-report:start -->\nold\n<!-- daily-report:end -->\nbottom\n",
                      encoding="utf-8")
    bd.update_report(page, "new report")
    assert page.read_text(encoding="utf-8") == (
        "top\n<!-- daily-report:start -->\nnew report\n<!-- daily-report:end -->\nbottom\n")
    page.write_text("no markers\n", encoding="utf-8")
    with pytest.raises(ValueError, match="markers"):
        bd.update_report(page, "x")
