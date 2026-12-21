"""src/weekly_report.py and src/report_check.py: the check of the text, and every way a report can end.

No test calls the API: the model's answers are fixed texts here.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import requests
import yaml

import build_daily as bd
import report_check
import weekly_report as wr
from report_check import COUNT, DINAR, PERCENT, Fact, check, clean, find_numbers

ROOT = wr.ROOT
DAILY = ROOT / "data" / "clean" / "daily.csv"
KEY = "test-key-not-real"

# 2026-W49, as sql/11_weekly_facts.sql gives it (test_run_sql.py checks it against pandas).
GOOD = {
    "english": "The dollar closed the week at 11.53 LYD, up 2.17% from 11.285 LYD. It moved between 11.29 and 11.555 LYD. "
               "The premium averaged 74.63% and ended at 77.0%. There were 0 days with no data.",
    "arabic": "أغلق الدولار الأسبوع عند 11.53 دينار، مرتفعًا بنسبة 2.17% عن 11.285 دينار. وبلغ متوسط العلاوة 74.63%، "
              "وكان سعر الصك أعلى من النقد بنسبة 2.6%.",
}
INVENTED = GOOD | {"english": "The dollar closed the week at 12.47 LYD, up 2.17%."}
CAUSAL = GOOD | {"arabic": "ارتفع الدولار بنسبة 2.17% بسبب زيادة الطلب."}
FELL_EN = GOOD | {"english": "The dollar fell 2.17% to 11.53 LYD."}           # true numbers, but W49 rose
FELL_AR = GOOD | {"arabic": "انخفض الدولار بنسبة 2.17% إلى 11.53 دينار."}
ARABIC_DIGITS = GOOD | {"arabic": "أغلق الدولار عند ١١٫٥٣ دينار، مرتفعًا بنسبة ٢٫١٧٪، والعلاوة ٧٤٫٦٣ بالمئة خلال ٧ أيام."}

FACTS = [Fact(Decimal(v), u) for v, u in [("11.53", DINAR), ("11.315", DINAR), ("-1.86", PERCENT), ("74.75", PERCENT),
                                          ("7", COUNT), ("0", COUNT), ("2.5", "billion"), ("27", PERCENT)]]


# --------------------------------------------------------------------------- the check of one paragraph


@pytest.mark.parametrize("text", [
    "The dollar fell 1.86% to 11.53 LYD.",
    "It fell by 1.9 percent, to about 11.5 dinars.",
    "A change of -1.86% over 7 days, 0 of them with no data.",
    "From 11.32 LYD; also 11.31 LYD.",                                   # 11.315 is as far from both
    "انخفض الدولار بنسبة ١٫٨٦٪ إلى ١١٫٥٣ دينار خلال ٧ أيام.",
    "انخفض بنسبة ۱٫۸۶ في المئة إلى ١١,٥٣ ديناراً.",                          # Persian digits, a decimal comma
    "تزامن الأسبوع مع إعلان ضخ 2.5 مليار دولار، ومن الممكن وجود صلة بينهما.",
    "The week coincided with a $2.5 billion injection and a 27% tax; a link is possible.",
    "الآن أغلق السعر عند 11.53 دينار بنسبة 1.86%.",                         # الآن is not لأن, بنسبة is not بسبب
])
def test_a_true_paragraph_passes(text):
    assert check(clean(text), FACTS) == []


@pytest.mark.parametrize("text, number", [
    ("It closed at 12.47 LYD.", "12.47 dinar"),
    ("أغلق عند ١٢٫٤٧ دينار.", "12.47 dinar"),
    ("It fell 1.8%.", "1.8%"),                        # cut, not rounded
    ("It closed at 11.532 LYD.", "11.532 dinar"),     # more digits than the fact has
    ("It closed near 12 LYD.", "12 dinar"),           # a whole number only for a whole fact
    ("It closed at 11.53%.", "11.53%"),               # a rate is not a percentage
    ("The premium was 74.75 dinars.", "74.75 dinar"),
    ("العلاوة 11.53 بالمئة.", "11.53%"),
    ("It changed by +1.86%.", "+1.86%"),              # it fell
    ("It sold 7 million.", "7 million"),
    ("ضخ 2.5 مليون دولار.", "2.5 million"),
    ("On 2026-12-07 it closed.", "2026"),
    ("At 12:30 it closed.", "12:30"),
    ("It closed at 11.​54 LYD.", "11.54 dinar"),  # an invisible character between the digits
])
def test_a_number_that_is_not_a_fact_is_named(text, number):
    assert f"the number {number} is not in the facts" in check(clean(text), FACTS)


@pytest.mark.parametrize("text", ["It rose by ½.", "It rose 10²%.", "Ⅶ days."])
def test_a_number_not_in_plain_digits_is_refused(text):
    assert any("not written in plain digits" in r for r in check(clean(text), FACTS))


@pytest.mark.parametrize("text", [
    "because of demand", "Due to demand", "demand caused it", "driven by demand", "demand led to it", "as a result of demand",
    "thanks to demand", "be​cause of it", "triggered by it",
    "بسبب الطلب", "وبسبب الطلب", "بسـبب الطلب", "بِسَبَبِ الطلب", "تسبب الطلب", "نتيجة الطلب", "نتيجةً للطلب", "أدى إلى ذلك", "وأدّت إلى ذلك",
    "ادى الى ذلك", "يؤدي إلى ذلك", "بفعل الطلب", "لأن الطلب زاد", "لأنه زاد", "نظرًا للطلب", "ناتج عن الطلب", "ويعود ذلك إلى الطلب", "على خلفية الطلب",
])
def test_a_causal_claim_is_refused(text):
    assert any(r.startswith("causal wording: ") for r in check(clean(text), FACTS))


@pytest.mark.parametrize("text", ["", "See https://example.com", "**bold**", "<b>x</b>", "a | b", "x" * 2000])
def test_an_empty_or_unplain_paragraph_is_refused(text):
    assert check(text, FACTS)


def test_numbers_written_as_words_are_not_seen():
    # A stated limit (docs/OPERATIONS.md, "Weekly report"): the prompt asks for digits, the check cannot tell.
    assert check("It rose for seven days to twelve dinars.", FACTS) == []
    assert find_numbers("خمسة أيام") == []


# --------------------------------------------------------------------------- the direction of the week

ROSE = ["The dollar rose 1.86% to 11.53 LYD.", "It closed at 11.53 LYD, up 1.86%.", "An increase of 1.86%.", "It climbed to 11.53 LYD.",
        "It closed the week higher.", "The dollar became more expensive.",
        "ارتفع الدولار بنسبة 1.86%.", "أغلق الأسبوع مرتفعًا بنسبة 1.86%.", "وارتفعت الأسعار.", "سجل ارتفاعاً بنسبة 1.86%.", "اِرتَفَعَ السعر.",
        "ارتـفع السعر.", "صعد الدولار إلى 11.53 دينار.", "بزيادة 1.86%.", "أغلق أعلى من الأسبوع السابق."]
FELL = ["The dollar fell 1.86% to 11.53 LYD.", "It closed at 11.53 LYD, down 1.86%.", "A decline of 1.86%.", "It dropped to 11.53 LYD.",
        "It closed the week lower.", "The dollar became cheaper.",
        "انخفض الدولار بنسبة 1.86%.", "أغلق الأسبوع منخفضًا بنسبة 1.86%.", "وتراجعت الأسعار.", "سجل انخفاضاً بنسبة 1.86%.", "هبط الدولار.",
        "نزل الدولار إلى 11.53 دينار.", "أغلق أقل من الأسبوع السابق."]
SAME = ["The rate was unchanged.", "It closed with no change.", "The rate was flat.", "أغلق السعر دون تغيير.", "لم يتغير السعر."]


@pytest.mark.parametrize("direction, true, false", [
    ("up", ROSE, FELL + SAME), ("down", FELL, ROSE + SAME), ("flat", SAME, ROSE + FELL),
    (None, [], ROSE + FELL + SAME),                                         # no week before: no direction is known
], ids=["up", "down", "flat", "no week before"])
def test_the_text_may_only_say_the_direction_of_the_week(direction, true, false):
    assert [t for t in true if report_check.check_direction(clean(t), direction)] == []
    assert [t for t in false if not report_check.check_direction(clean(t), direction)] == []


@pytest.mark.parametrize("text", [
    "The highest daily rate was 11.60 LYD and the lowest daily rate was 11.29 LYD.",
    "بلغ أعلى سعر يومي 11.60 دينار، وأدنى سعر يومي 11.29 دينار.",
    "A dollar cost 2.54% more by cheque than in cash, that is higher than the cash price.",
    "كان سعر الصك أعلى من النقد بنسبة 2.54%.",
    "The premium over the official rate averaged 74.75%, higher than the official rate.",
    "The week coincided with a 12.9% devaluation of the dinar; a link is possible.",
    "تزامن الأسبوع مع تخفيض الدينار 12.9%.", "تزامن الأسبوع مع قرار تقليص الفجوة.", "الفجوة بين الصك والكاش 2.54%.",
])
def test_words_that_are_no_direction_pass_in_every_week(text):
    assert [d for d in ("up", "down", "flat", None) if report_check.check_direction(clean(text), d)] == []


# 2026-W51 said "fell by -1.79%" and "انخفض بنسبة -1.79%": the word is the sign already.
@pytest.mark.parametrize("direction, text, number", [
    ("down", "The dollar fell by -1.86% to 11.53 LYD.", "-1.86%"),
    ("down", "It closed at 11.53 LYD, down −1.86%.", "-1.86%"),                # the minus sign of mathematics
    ("down", "The dollar fell by \u20111.86%.", "-1.86%"),                       # a hyphen that does not break
    ("down", "It closed the week lower (-1.86%).", "-1.86%"),
    ("down", "انخفض الدولار بنسبة -1.86% إلى 11.53 دينار.", "-1.86%"),
    ("down", "أغلق منخفضًا بنسبة -١٫٨٦٪.", "-1.86%"),
    ("up", "The dollar rose by +1.86%.", "+1.86%"),
    ("up", "The dollar rose by -1.86%.", "-1.86%"),
    ("up", "ارتفع الدولار بنسبة +1.86%.", "+1.86%"),
    ("flat", "The rate was unchanged, at +0.00%.", "+0.00%"),
])
def test_a_number_has_no_sign_next_to_a_word_of_direction(direction, text, number):
    reasons = report_check.check_direction(clean(text), direction)
    assert len(reasons) == 1 and reasons[0].startswith(f"the number {number} has a sign ")
    assert report_check.check_direction(clean(text).translate(dict.fromkeys(map(ord, "+-−\u2011"))), direction) == []


@pytest.mark.parametrize("text", [
    "A change of -1.86% over 7 days.", "بلغ التغيير -1.86% خلال 7 أيام.",                 # no word: the sign says it
    "The dollar fell by 1.86%. A dollar cost -0.50% more by cheque.",                   # a sign in another sentence
    "The dollar was in a range of 11.29-11.60 LYD and fell by 1.86%.",                  # a dash between two numbers
])
def test_a_sign_without_a_word_of_direction_stays(text):
    assert report_check.check_direction(clean(text), "down") == []


def test_no_event_name_reads_as_a_direction():
    with wr.DEFAULT_EVENTS.open(encoding="utf-8") as fh:
        names = [r["event"] for r in csv.DictReader(fh)]
    assert names and [n for n in names if report_check.check_direction(clean(n), None)] == []


# --------------------------------------------------------------------------- a whole run, with fixed answers


@pytest.fixture
def project(tmp_path, monkeypatch):
    """The real index up to 2026-12-10, with a run time after the week: what the workflow would see."""
    monkeypatch.setenv(wr.KEY_NAME, KEY)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with DAILY.open(encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["date"] <= "2026-12-10"]
    with (tmp_path / "daily.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=bd.DAILY_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (tmp_path / "status.json").write_text('{"last_run_utc": "2026-12-07T08:20:00Z"}', encoding="utf-8")
    return tmp_path


class Model:
    """Gives the fixed answers one by one and keeps the prompts it got."""

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def __call__(self, prompt, key, model):
        assert key == KEY and model.startswith("gemini-")
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)


def run(project: Path, model, *args: str, now: str = "2026-12-07T09:37Z") -> int:
    return wr.main(["--daily", str(project / "daily.csv"), "--status", str(project / "status.json"),
                    "--out", str(project / "weekly"), "--now", now, *args], ask=model)


def report(project: Path, week: str = "2026-W49") -> str:
    return (project / "weekly" / f"{week}.md").read_text(encoding="utf-8")


TABLE = """\
| Close (2026-12-06) | 11.53 LYD |
| Close of the week before (2026-11-29) | 11.285 LYD |
| Change | +2.17% |
| Highest daily rate (2026-12-05) | 11.555 LYD |
| Lowest daily rate (2026-11-30) | 11.29 LYD |
| Premium over the official rate with the tax, average (7 of 7 days) | 74.63% |
| The same premium, last day (2026-12-06) | 76.98% |
| Cheque price above cash, average (7 of 7 days) | 2.61% |
| Days with no data | 0 |
| Flagged days | 0 |
| Events of the week | none |
"""


@pytest.mark.parametrize("answer", [GOOD, ARABIC_DIGITS], ids=["correct", "arabic digits"])
def test_a_correct_text_is_published_at_once(project, answer):
    model = Model(answer)
    assert run(project, model) == 0
    text = report(project)
    assert text.startswith("# Weekly report 2026-W49\n") and "2026-11-30 to 2026-12-06 (Monday to Sunday)" in text
    assert TABLE in text and answer["english"] in text and answer["arabic"] in text
    assert len(model.prompts) == 1


@pytest.mark.parametrize("bad, reason", [(INVENTED, "English: the number 12.47 dinar is not in the facts"),
                                         (CAUSAL, "Arabic: causal wording: بسبب"),
                                         (FELL_EN, 'English: "fell" is the wrong direction (this week: up)'),
                                         (FELL_AR, 'Arabic: "انخفض" is the wrong direction (this week: up)')],
                         ids=["invented number", "causal", "fell in a rising week", "انخفض in a rising week"])
def test_a_bad_text_is_asked_again_with_the_reason(project, bad, reason):
    model = Model(bad, GOOD)
    assert run(project, model) == 0
    assert reason not in model.prompts[0] and f"- {reason}" in model.prompts[1]
    assert GOOD["english"] in report(project) and "rejected" not in report(project)


@pytest.mark.parametrize("bad, reason", [(INVENTED, "English: the number 12.47 dinar is not in the facts"),
                                         (CAUSAL, "Arabic: causal wording: بسبب"),
                                         (FELL_EN, 'English: "fell" is the wrong direction (this week: up)'),
                                         (GOOD | {"arabic": GOOD["english"]}, "Arabic: the paragraph is not in Arabic")])
def test_twice_rejected_leaves_the_table_and_the_reasons(project, bad, reason, capsys):
    model = Model(bad, bad)
    assert run(project, model) == 0
    text = report(project)
    assert TABLE in text and "## No summary this week" in text
    assert f"- attempt 1: {reason}" in text and f"- attempt 2: {reason}" in text
    assert "## Summary" not in text and "الملخّص" not in text
    # nothing of the rejected text, also not its correct paragraph
    assert GOOD["english"] not in text and GOOD["arabic"] not in text and "زيادة الطلب" not in text
    assert len(model.prompts) == 2 and "WARNING" in capsys.readouterr().out


def test_in_a_falling_week_rose_is_refused(project):
    # 2026-W15, 2026-04-06 to 04-12: 8.77 to 7.745.
    rose = {"english": "The dollar rose 11.69% to 7.745 LYD.", "arabic": "ارتفع الدولار بنسبة 11.69% إلى 7.745 دينار."}
    fell = {"english": "The dollar fell 11.69% to 7.745 LYD.", "arabic": "انخفض الدولار بنسبة 11.69% إلى 7.745 دينار."}
    model = Model(rose, fell)
    assert run(project, model, "--week", "2026-W15") == 0
    assert 'English: "rose" is the wrong direction (this week: down)' in model.prompts[1]
    assert 'Arabic: "ارتفع" is the wrong direction (this week: down)' in model.prompts[1]
    assert fell["english"] in report(project, "2026-W15") and "rose" not in report(project, "2026-W15")


def test_a_sign_after_fell_is_asked_again_and_the_number_alone_is_published(project):
    signed = {"english": "The dollar fell by -11.69% to 7.745 LYD.", "arabic": "انخفض الدولار بنسبة -11.69% إلى 7.745 دينار."}
    plain = {name: text.replace("-", "") for name, text in signed.items()}
    model = Model(signed, plain)
    assert run(project, model, "--week", "2026-W15") == 0
    assert 'English: the number -11.69% has a sign in a sentence with "fell": write 11.69%' in model.prompts[1]
    assert 'Arabic: the number -11.69% has a sign in a sentence with "انخفض": write 11.69%' in model.prompts[1]
    text = report(project, "2026-W15")
    assert plain["english"] in text and plain["arabic"] in text and "| Change | -11.69% |" in text      # the table keeps it


def test_only_numbers_and_event_names_are_sent(project):
    model = Model(GOOD, "x", "x")
    run(project, model)
    facts = json.loads(model.prompts[0].partition("\n")[2])
    assert set(facts) == set(wr.UNITS) | {"direction", "events"} and facts["events"] == [] and facts["direction"] == "up"
    assert all(v is None or isinstance(v, (int, float)) for k, v in facts.items() if k not in ("direction", "events"))
    # a week with an event: its name, as regime_events.csv has it, and not its source or the post it is in
    run(project, model, "--week", "2025-W14")
    assert json.loads(model.prompts[1].partition("\n")[2])["events"] == ["تخفيض الدينار 12.9% (الأخبار قالت 13.3%)"]
    assert "lydollar" not in model.prompts[1] and "suqalmushir" not in model.prompts[1]


def test_a_week_with_an_event_may_quote_its_name(project):
    answer = {"english": "The rate rose 5.61% to 7.34 LYD. The week coincided with a 12.9% devaluation of the dinar; a link is possible.",
              "arabic": "ارتفع السعر بنسبة 5.61% إلى 7.34 دينار. وتزامن الأسبوع مع تخفيض الدينار 12.9%، ومن الممكن وجود صلة."}
    assert run(project, Model(answer), "--week", "2025-W14") == 0
    text = report(project, "2025-W14")
    assert answer["arabic"] in text and "| Events of the week | 2025-04-06: تخفيض الدينار 12.9% (الأخبار قالت 13.3%) |" in text
    assert "| Cheque price above cash, average (0 of 7 days) | no data |" in text and "| Days with no data | 4 |" in text


# --------------------------------------------------------------------------- it stops with a clear message


def never(*_):
    raise AssertionError("the API must not be called")


@pytest.mark.parametrize("value, message", [(None, "no API key"), ("", "no API key"), ("  \n", "no API key"),
                                            ("two words", "paste it again")])
def test_without_a_good_key_it_stops_and_writes_nothing(project, monkeypatch, capsys, value, message):
    monkeypatch.delenv(wr.KEY_NAME)
    if value is not None:
        monkeypatch.setenv(wr.KEY_NAME, value)
    assert run(project, never) == 2
    err = capsys.readouterr().err
    assert message in err and wr.KEY_NAME in err and "two words" not in err
    assert not (project / "weekly").exists()


@pytest.mark.parametrize("args, message", [(["--week", "2026-W50"], "not over yet"), (["--week", "2026-50"], "not an ISO week"),
                                           (["--week", "2025-W53"], "Invalid week"), (["--week", "../../x"], "not an ISO week"),
                                           (["--week", "2022-W10"], "no price in the week")])
def test_a_week_it_cannot_report_on(project, capsys, args, message):
    assert run(project, never, *args) == 2
    assert message in capsys.readouterr().err and not (project / "weekly").exists()


SUNDAY_NIGHT = '{"last_run_utc": "2026-12-06T21:30:00Z"}'                    # 23:30 in Tripoli: the last posts may be missing


@pytest.mark.parametrize("now", ["2026-12-07T00:37Z", "2026-12-09T14:59Z"])
def test_an_index_not_rebuilt_yet_is_waited_for(project, monkeypatch, capsys, now):
    """Green until Wednesday 17:00 in Libya: GitHub is late with the daily update, and nobody has to do anything."""
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    (project / "status.json").write_text(SUNDAY_NIGHT, encoding="utf-8")
    assert run(project, never, "--week", "", now=now) == 0
    out, err = capsys.readouterr()
    assert out.startswith("::notice::") and "before the week ending 2026-12-06 was over" in out and "next run" in out
    assert "::error::" not in out and err == "" and not (project / "weekly").exists()
    # Monday 00:30 in Tripoli, still Sunday in UTC: rebuilt, so the next run writes the report.
    (project / "status.json").write_text('{"last_run_utc": "2026-12-06T22:30:00Z"}', encoding="utf-8")
    assert run(project, Model(GOOD), now=now) == 0 and GOOD["english"] in report(project)


@pytest.mark.parametrize("now", ["2026-12-09T15:00Z", "2026-12-13T21:37Z"])
def test_an_index_not_rebuilt_by_wednesday_evening_is_an_error(project, monkeypatch, capsys, now):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    (project / "status.json").write_text(SUNDAY_NIGHT, encoding="utf-8")
    assert run(project, never, "--week", "", now=now) == 2
    out = capsys.readouterr().out
    assert out.startswith("::error::") and "Daily update" in out and "::notice::" not in out
    assert not (project / "weekly").exists()


@pytest.mark.parametrize("args", [["--week", "2026-W49"], ["--force"]])
def test_a_run_by_hand_on_an_old_index_is_an_error(project, capsys, args):
    (project / "status.json").write_text(SUNDAY_NIGHT, encoding="utf-8")
    assert run(project, never, *args) == 2
    assert "Daily update" in capsys.readouterr().err and not (project / "weekly").exists()


@pytest.mark.parametrize("status", ["{}", "not json", None])
def test_a_broken_status_file_is_never_waited_for(project, status):
    if status is None:
        (project / "status.json").unlink()
    else:
        (project / "status.json").write_text(status, encoding="utf-8")
    assert run(project, never) == 2 and not (project / "weekly").exists()


def test_a_week_is_over_at_midnight_in_tripoli(project):
    """The clock of the machine is UTC; the week ends at 22:00 there."""
    assert run(project, Model(GOOD, GOOD), now="2026-12-06T21:59Z") == 0         # rejected: the numbers of W49
    assert [p.name for p in (project / "weekly").iterdir()] == ["2026-W48.md"]   # W49 still has a minute to go
    (project / "status.json").write_text('{"last_run_utc": "2026-12-06T22:00:30Z"}', encoding="utf-8")
    assert run(project, Model(GOOD), now="2026-12-06T22:01Z") == 0 and GOOD["english"] in report(project)


def test_a_report_is_not_written_twice_unless_forced(project):
    assert run(project, Model(GOOD)) == 0
    before = report(project)
    assert run(project, never) == 0 and report(project) == before
    assert run(project, Model(ARABIC_DIGITS), "--force") == 0
    assert ARABIC_DIGITS["arabic"] in report(project)


@pytest.mark.parametrize("broken", ["nothing", "no key", "index not rebuilt", "no index"])
def test_a_backup_run_stops_quietly_when_the_report_is_there(project, monkeypatch, capsys, broken):
    """The later runs of the week are green and never call the model, whatever else is wrong that day."""
    assert run(project, Model(GOOD)) == 0
    before = report(project)
    capsys.readouterr()
    if broken == "no key":
        monkeypatch.delenv(wr.KEY_NAME)
    if broken == "index not rebuilt":
        (project / "status.json").write_text('{"last_run_utc": "2026-12-06T21:30:00Z"}', encoding="utf-8")
    if broken == "no index":
        (project / "daily.csv").unlink()
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert run(project, never) == 0                                          # `never` fails the test if it is called
    out, err = capsys.readouterr()
    assert "2026-W49.md is already there" in out and "::" not in out and err == ""
    assert report(project) == before


def test_force_still_needs_the_key_and_keeps_the_old_report(project, monkeypatch):
    assert run(project, Model(GOOD)) == 0
    before = report(project)
    monkeypatch.delenv(wr.KEY_NAME)
    assert run(project, never, "--force") == 2 and report(project) == before


@pytest.mark.parametrize("monday", [date(2023, 1, 2), date(2024, 12, 30), date(2025, 12, 29), date(2026, 11, 30)])
def test_the_file_name_is_the_week_the_sql_gives(monday):
    label = wr.week_label(monday)                                            # 2024-12-30 is in 2025-W01
    assert wr.week_monday(label) == monday
    assert wr.week_facts(monday, DAILY, wr.DEFAULT_EVENTS)["week"] == label


def test_the_default_week_is_the_last_one_that_is_over():
    assert wr.last_complete_week(date(2026, 12, 6)) == date(2026, 11, 23)    # Sunday: this week is not over
    assert wr.last_complete_week(date(2026, 12, 7)) == date(2026, 11, 30)
    assert wr.last_complete_week(date(2026, 12, 13)) == date(2026, 11, 30)
    assert wr.week_monday("2026-W53") == date(2026, 12, 28) and wr.week_monday("2025-W01") == date(2024, 12, 30)


# --------------------------------------------------------------------------- the request


class Answer:
    def __init__(self, status_code=200, body=None):
        self.status_code, self.body = status_code, body

    def json(self):
        if self.body is None:
            raise requests.JSONDecodeError("no json", "", 0)
        return self.body


def completed(text: str, status: str = "completed") -> Answer:
    return Answer(200, {"status": status, "steps": [{"type": "thought", "signature": "x"},
                                                    {"type": "model_output", "content": [{"type": "text", "text": text}]}]})


def post_with(*answers):
    calls, answers = [], list(answers)

    def post(url, **kwargs):
        calls.append((url, kwargs))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    return post, calls


def test_the_request(capsys):
    post, calls = post_with(completed("hello"))
    assert wr.ask_gemini("facts", KEY, "gemini-x", post, never) == "hello"
    (url, sent), = calls
    assert url.startswith("https://generativelanguage.googleapis.com/") and KEY not in url and KEY not in json.dumps(sent["json"])
    assert sent["headers"]["x-goog-api-key"] == KEY
    assert sent["timeout"] and sent["allow_redirects"] is False
    assert sent["json"]["store"] is False and sent["json"]["model"] == "gemini-x" and sent["json"]["input"] == "facts"


def test_a_passing_failure_is_tried_again(capsys):
    waits = []
    post, calls = post_with(Answer(503, {"error": {"message": "overloaded"}}), requests.Timeout(), completed("ok"))
    assert wr.ask_gemini("facts", KEY, "gemini-x", post, waits.append) == "ok"
    assert len(calls) == 3 and waits == list(wr.WAITS)


@pytest.mark.parametrize("answers, calls_made, message", [
    ([Answer(400, [{"error": {"message": "API key not valid."}}])], 1, "HTTP 400: API key not valid."),   # the real shape
    ([Answer(404, {"error": {"message": "model not found"}})], 1, "HTTP 404: model not found"),
    ([Answer(302)], 1, "HTTP 302"),
    ([Answer(429)] * 3, 3, "HTTP 429"),
    ([requests.ConnectionError("x")] * 3, 3, "ConnectionError"),
])
def test_a_lasting_failure_stops(answers, calls_made, message, capsys):
    post, calls = post_with(*answers)
    with pytest.raises(wr.ApiError, match="did not answer") as exc:
        wr.ask_gemini("facts", KEY, "gemini-x", post, lambda s: None)
    assert message in str(exc.value) and len(calls) == calls_made
    assert KEY not in str(exc.value) and KEY not in capsys.readouterr().out


def test_no_part_of_the_key_is_left_where_a_long_message_is_cut():
    post, _ = post_with(Answer(403, {"error": {"message": "x" * 290 + KEY}}))
    with pytest.raises(wr.ApiError) as exc:
        wr.ask_gemini("facts", KEY, "gemini-x", post, never)
    assert KEY[:5] not in str(exc.value) and "x***" in str(exc.value)


@pytest.mark.parametrize("answer", [completed("half", "incomplete"), Answer(200, None), Answer(200, {}), Answer(200, [1])])
def test_an_unusable_answer_is_a_rejected_text(answer):
    post, _ = post_with(answer)
    with pytest.raises(wr.BadReply):
        wr.ask_gemini("facts", KEY, "gemini-x", post, never)


# --------------------------------------------------------------------------- Gemini fails: the week stays open


def gemini(*answers):
    """The real request code, with these answers of the server and no waiting."""
    post, _ = post_with(*answers)
    return lambda prompt, key, model: wr.ask_gemini(prompt, key, model, post, lambda s: None)


def rejected_then(*answers):
    return gemini(completed(json.dumps(INVENTED)), *answers)


ERRORS = {
    "no connection": (lambda: gemini(*[requests.ConnectionError("x")] * 6), "ConnectionError"),
    "timeout": (lambda: gemini(*[requests.ReadTimeout("x")] * 6), "ReadTimeout"),
    "429": (lambda: gemini(*[Answer(429, {"error": {"message": "quota of project 12345"}})] * 6), "HTTP 429: quota of project 12345"),
    "500": (lambda: gemini(*[Answer(500)] * 6), "HTTP 500"),
    "bad key": (lambda: gemini(Answer(400, {"error": {"message": "API key not valid."}})), "HTTP 400: API key not valid."),
    "unfinished reply": (lambda: gemini(*[completed("half", "incomplete")] * 2), "the model did not finish its reply"),
    "unreadable reply": (lambda: gemini(*[Answer(200, None)] * 2), "the reply could not be read"),
    "not two paragraphs": (lambda: gemini(*[completed("not json")] * 2), "the reply was not the two paragraphs asked for"),
    # Google quotes the key in some errors. 429: the message is printed at every wait, and once more at the end.
    "key in the error": (lambda: gemini(*[Answer(429, {"error": {"message": f"Consumer 'api_key:{KEY}' has been suspended."}})] * 6),
                         "HTTP 429: Consumer 'api_key:***' has been suspended."),
    "key in the status": (lambda: gemini(*[completed("half", KEY)] * 2), "the model did not finish its reply (status ***)"),
    "rejected, then 500": (lambda: rejected_then(*[Answer(500)] * 6), "HTTP 500"),
    "rejected, then unfinished": (lambda: rejected_then(completed("half", "incomplete")), "the model did not finish its reply"),
}


# The times of the runs. The report of W49 may be written from Monday 2026-12-07; its last try is Wednesday 17:00 in Libya.
MONDAY_EVENING, BEFORE, DEADLINE = "2026-12-07T15:37Z", "2026-12-09T14:59Z", "2026-12-09T15:00Z"


def down():
    return gemini(*[Answer(500)] * 6)


@pytest.mark.parametrize("now", [MONDAY_EVENING, BEFORE])
@pytest.mark.parametrize("name", ERRORS)
def test_after_an_error_of_gemini_the_next_run_tries_again(project, name, now, capsys):
    ask, reason = ERRORS[name]
    assert run(project, ask(), now=now) == 1
    out, err = capsys.readouterr()
    assert reason in out + err and KEY not in out + err
    assert ("attempt 1 rejected: English: the number 12.47" in out) is name.startswith("rejected")
    assert not (project / "weekly").exists()
    assert run(project, Model(GOOD), now=now) == 0 and GOOD["english"] in report(project)


@pytest.mark.parametrize("name", ERRORS)
def test_from_wednesday_evening_an_error_of_gemini_leaves_the_table(project, name, monkeypatch, capsys):
    ask, reason = ERRORS[name]
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert run(project, ask(), now=DEADLINE) == 0                           # 0: the next step commits the file
    out, _ = capsys.readouterr()
    assert "::warning::" in out and "::error::" not in out and reason in out and KEY not in out
    text = report(project)
    assert TABLE in text and "## No summary this week" in text and "gave no usable answer" in text
    assert "rejected" not in text and "12345" not in text and "12.47" not in text   # the words of the API stay in the log
    assert run(project, never, now=DEADLINE) == 0                            # final


@pytest.mark.parametrize("now", ["2026-12-09T18:37Z", "2026-12-10T00:37Z", "2026-12-13T21:37Z"])
def test_a_skipped_last_try_is_made_by_the_next_run(project, now):
    """GitHub skips runs: the rule is the hour it is, not one line of the schedule."""
    assert run(project, down(), now=now) == 0
    assert TABLE in report(project) and "gave no usable answer" in report(project)


@pytest.mark.parametrize("now", [DEADLINE, "2026-12-13T21:37Z"])
def test_a_report_still_missing_late_in_the_week_is_written_in_full(project, now):
    assert run(project, Model(GOOD), now=now) == 0
    assert GOOD["english"] in report(project) and GOOD["arabic"] in report(project)


def week_of_runs():
    """Every third hour at :37 UTC, from Monday 02:37 to Sunday 23:37 in Libya."""
    return [f"{datetime(2026, 12, 7, 0, 37) + timedelta(hours=3 * n)}Z" for n in range(56)]


def test_a_week_of_runs_when_gemini_comes_back(project):
    runs = week_of_runs()
    assert [run(project, down(), "--week", "", now=now) for now in runs[:9]] == [1] * 9 and not (project / "weekly").exists()
    assert run(project, Model(GOOD), now=runs[9]) == 0 and GOOD["english"] in report(project)
    before = report(project)
    assert [run(project, never, now=now) for now in runs[10:]] == [0] * 46 and report(project) == before


def test_a_week_of_runs_when_gemini_never_answers(project):
    codes, last = [], None
    for now in week_of_runs():
        codes.append(run(project, down() if last is None else never, "--week", "", now=now))
        if last is None and (project / "weekly").exists():
            last = now
    assert last == "2026-12-09 15:37:00Z" and codes == [1] * 21 + [0] * 35    # Wednesday 17:37 in Libya
    assert TABLE in report(project)


@pytest.mark.parametrize("args", [["--force"], ["--week", "2026-W49", "--force"], ["--week", "2026-W48"]])
def test_a_run_by_hand_never_settles_for_the_table(project, args):
    """Somebody is there to start it again, and an old report may be better than a table."""
    assert run(project, Model(GOOD)) == 0
    before = report(project)
    assert run(project, down(), *args, now="2026-12-10T09:37Z") == 1
    assert report(project) == before and [p.name for p in (project / "weekly").iterdir()] == ["2026-W49.md"]


def test_twice_rejected_is_final_on_the_first_run(project):
    assert run(project, Model(INVENTED, INVENTED)) == 0
    assert "rejected 2 times" in report(project)
    assert run(project, never) == 0 and run(project, never, now=DEADLINE) == 0


def test_the_last_try_does_not_hide_a_fault_of_ours(project, monkeypatch):
    monkeypatch.delenv(wr.KEY_NAME)
    assert run(project, never, now=DEADLINE) == 2 and not (project / "weekly").exists()


# --------------------------------------------------------------------------- the second model


FIRST, SECOND = "gemini-3.8-flash", "gemini-3.6-flash"
BUSY = {
    "503": Answer(503, {"error": {"message": f"{FIRST} is currently experiencing high demand."}}),   # 2026-12-15, the real one
    "429": Answer(429), "500": Answer(500), "timeout": requests.ReadTimeout("x"),
}


def good(text=GOOD):
    return completed(json.dumps(text, ensure_ascii=False))


def asked(*answers):
    """The real request code, and the requests it made, as (model, prompt)."""
    post, calls = post_with(*answers)
    return (lambda prompt, key, model: wr.ask_gemini(prompt, key, model, post, lambda s: None),
            lambda: [(sent["json"]["model"], sent["json"]["input"]) for _, sent in calls])


@pytest.mark.parametrize("name", BUSY)
def test_when_the_first_model_is_busy_the_second_writes_the_report(project, name, capsys):
    ask, calls = asked(*[BUSY[name]] * 3, good())
    assert run(project, ask) == 0
    assert [model for model, _ in calls()] == [FIRST] * 3 + [SECOND]         # in the same run, after the waits
    assert len({prompt for _, prompt in calls()}) == 1                        # and it is asked the same thing
    text = report(project)
    assert GOOD["english"] in text and f"written by an AI model ({SECOND})" in text and FIRST not in text
    assert f"{FIRST} did not answer" in capsys.readouterr().out


def test_the_second_model_is_not_asked_when_the_first_answers(project):
    ask, calls = asked(good())
    assert run(project, ask) == 0
    assert [model for model, _ in calls()] == [FIRST]
    assert f"written by an AI model ({FIRST})" in report(project) and SECOND not in report(project)


@pytest.mark.parametrize("code", [400, 401, 403, 404])
def test_a_fault_that_stays_does_not_go_to_the_second_model(project, code, capsys):
    """A bad key is bad for both, and a wrong name in config.yaml must be seen."""
    ask, calls = asked(Answer(code, {"error": {"message": "no"}}))
    assert run(project, ask) == 1
    assert [model for model, _ in calls()] == [FIRST] and f"HTTP {code}: no" in capsys.readouterr().err
    assert not (project / "weekly").exists()


def test_both_models_busy(project, capsys):
    ask, calls = asked(*[BUSY["503"]] * 3, *[BUSY["429"]] * 3)
    assert run(project, ask) == 1
    assert [model for model, _ in calls()] == [FIRST] * 3 + [SECOND] * 3 and not (project / "weekly").exists()
    err = capsys.readouterr().err
    assert f"{FIRST} did not answer (HTTP 503" in err and f"{SECOND} did not answer (HTTP 429" in err
    # the last try of the week: the table, and both names
    ask, _ = asked(*[BUSY["503"]] * 3, *[BUSY["429"]] * 3)
    assert run(project, ask, now=DEADLINE) == 0
    assert TABLE in report(project) and f"The AI model ({FIRST}, {SECOND}) gave no usable answer" in report(project)


def test_rejected_then_busy_the_second_model_gets_the_reasons(project):
    ask, calls = asked(good(INVENTED), *[BUSY["503"]] * 3, good())
    assert run(project, ask) == 0
    assert [model for model, _ in calls()] == [FIRST] * 4 + [SECOND]
    assert "the number 12.47 dinar is not in the facts" in calls()[-1][1]
    assert f"({SECOND})" in report(project) and FIRST not in report(project)


def test_a_busy_model_is_left_alone_for_the_rest_of_the_run(project):
    ask, calls = asked(*[BUSY["503"]] * 3, good(INVENTED), good(INVENTED))
    assert run(project, ask) == 0
    assert [model for model, _ in calls()] == [FIRST] * 3 + [SECOND] * 2      # two texts in all, as with one model
    text = report(project)
    assert f"The text written by the AI model ({SECOND}) was rejected 2 times" in text and FIRST not in text


def test_a_text_of_each_model_rejected_names_both(project):
    ask, _ = asked(good(INVENTED), *[BUSY["503"]] * 3, good(CAUSAL))
    assert run(project, ask) == 0
    assert f"The text written by the AI model ({FIRST}, {SECOND}) was rejected 2 times" in report(project)


def test_the_log_says_what_the_check_found(project, capsys):
    assert run(project, Model(INVENTED, GOOD)) == 0
    out = capsys.readouterr().out
    assert "attempt 1 rejected: English: the number 12.47" in out
    assert f"written: 2026-W49.md, the text of {FIRST} passed the check on attempt 2" in out


# --------------------------------------------------------------------------- config and workflow


def test_the_models_are_in_the_config_in_order(tmp_path):
    assert wr.load_models(ROOT / "config.yaml") == [FIRST, SECOND]
    path = tmp_path / "c.yaml"
    for bad in ("channels: [lydollar]\n", "weekly:\n  models:\n", "weekly:\n  models: []\n", "weekly:\n  models: gemini-3.8-flash\n",
                "weekly:\n  models: [gemini-3.8-flash, ../x]\n", "weekly:\n  models: [gemini-3.8-flash, 3]\n",
                "weekly:\n  models: [gemini-3.8-flash, gemini-3.8-flash]\n"):
        path.write_text(bad, encoding="utf-8")
        with pytest.raises(ValueError, match="weekly.models"):
            wr.load_models(path)


def test_the_prompt_asks_for_what_the_check_wants():
    for words in ("in digits, never in words", "Never state or suggest a cause", "coincided with", "تزامن مع", "possible", "ممكن"):
        assert words in wr.SYSTEM


# The wording agreed with the user after the first real report (2026-W49). The check does not enforce it.
@pytest.mark.parametrize("asked, gone", [
    (["highest daily rate", "lowest daily rate", "أعلى سعر يومي", "أدنى سعر يومي", 'Never write "fluctuated between" or "تراوح"'], []),
    (["If no_data_days is 0, do not mention it", "If flagged_days is 0, do not mention it",
      '"flagged days"', '"أيام عليها علامة مراجعة"', 'never "مشكوك فيها"'], ["doubtful"]),
    (["every rate with exactly 2 decimals", "11.60, not 11.6"], ["Write it as it is given, or rounded"]),
    (["Short sentences", 'No filler words such as "Additionally" or "كما"'], []),
    (["Say which way the dollar went", 'direction is "up"', '"rose" / "ارتفع"', '"fell" / "انخفض"', '"unchanged" / "دون تغيير"',
      "Use these words for nothing else"], []),
    # 2026-W50 said "استقرت أخيراً عند 80.04%" of a premium whose average was 77.43%.
    (['Write "استقر" or "استقرت" (in English "settled" or "stabilised") only about a number that did not change',
      '"ended at" / "بلغت في آخر يوم"'], []),
    (["change_pct is written without its sign", '"fell by 1.86%" / "انخفض بنسبة 1.86%"', 'never "fell by -1.86%"'],
     ["and a percentage as it is given. Never"]),
], ids=["daily high and low", "zero days left out", "two decimals", "short sentences", "direction", "settled", "no sign"])
def test_the_prompt_asks_for_the_agreed_wording(asked, gone):
    prompt = " ".join(wr.SYSTEM.split())  # a line break is not a difference
    assert [words for words in asked if words not in prompt] == []
    assert [words for words in gone if words in prompt] == []


def test_the_workflow_gives_the_key_to_one_step_only():
    text = (ROOT / ".github" / "workflows" / "weekly.yml").read_text(encoding="utf-8")
    flow = yaml.safe_load(text)
    steps = flow["jobs"]["report"]["steps"]
    assert [s["name"] for s in steps if "secrets." in json.dumps(s)] == ["Write the report"]
    assert "env" not in flow["jobs"]["report"]                              # the push job: tests/test_push_job.py
    key_files = [p for p in (ROOT / "src").glob("*.py") if wr.KEY_NAME in p.read_text(encoding="utf-8")]
    assert [p.name for p in key_files] == ["weekly_report.py"]


def test_the_workflow_tries_every_three_hours_every_day():
    """On Monday 2026-12-14 none of the three runs of that day, the only ones of the week, had started by the evening."""
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / "weekly.yml").read_text(encoding="utf-8"))
    assert flow[True]["schedule"] == [{"cron": "37 */3 * * *"}] and "workflow_dispatch" in flow[True]
    # Which try is the last one is for the script to say, from the clock: a run may start hours late, or not at all.
    write, = [s for s in flow["jobs"]["report"]["steps"] if s["name"] == "Write the report"]
    assert set(write["env"]) == {wr.KEY_NAME, "WEEK", "FORCE"} and "last-try" not in write["run"]


def workflow(name: str) -> dict:
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8"))
    return flow | {"on": flow[True]}                                         # YAML reads the key "on" as true


def test_the_weekly_report_follows_the_daily_update():
    weekly, daily = workflow("weekly"), workflow("daily")
    assert set(weekly["on"]) == {"schedule", "workflow_dispatch", "workflow_run"}
    assert weekly["on"]["workflow_run"] == {"workflows": [daily["name"]], "types": ["completed"], "branches": ["main"]}
    assert set(daily["on"]) == {"schedule", "workflow_dispatch"}             # nothing a fork can start here


def starts(condition: str, event: dict) -> bool:
    """The value of an "if" made of ==, !=, && and ||, on this github context."""
    def value(m):
        node = event
        for key in m.group(0).split(".")[1:]:
            node = node.get(key, "") if isinstance(node, dict) else ""
        return repr(node)
    text = re.sub(r"github(\.\w+)+", value, condition).replace("&&", " and ").replace("||", " or ")
    return eval(" ".join(text.split()), {"__builtins__": {}})


OURS, FORK = "lasss02/lyd-parallel-index", "someone/lyd-parallel-index"


@pytest.mark.parametrize("run_of, expected", [
    ((OURS, "main", "success"), True),
    ((OURS, "main", "failure"), False), ((OURS, "main", "cancelled"), False), ((OURS, "main", "skipped"), False),
    ((OURS, "other", "success"), False),
    ((FORK, "main", "success"), False),    # a pull request may bring a workflow with any name, from a branch with any name
    ((None, "main", "success"), False),    # a fork that was deleted
])
def test_only_a_green_daily_update_of_our_main_starts_it(run_of, expected):
    repository, branch, conclusion = run_of
    event = {"event_name": "workflow_run", "repository": OURS, "event": {"workflow_run": {
        "conclusion": conclusion, "head_branch": branch, "head_repository": repository and {"full_name": repository}}}}
    jobs = workflow("weekly")["jobs"]
    assert starts(jobs["report"]["if"], event) is expected
    assert jobs["push"]["needs"] == "report" and "if" not in jobs["push"]    # a job is skipped with the one it needs


@pytest.mark.parametrize("name", ["schedule", "workflow_dispatch"])
def test_the_other_ways_to_start_it_stay(name):
    assert starts(workflow("weekly")["jobs"]["report"]["if"], {"event_name": name, "repository": OURS, "event": {}}) is True


def test_nothing_of_the_run_that_started_it_is_used():
    """workflow_run has the secrets whoever started the other run: its code and its files stay out."""
    for job in workflow("weekly")["jobs"].values():
        assert "workflow_run" not in json.dumps(job["steps"]) and "run-id" not in json.dumps(job["steps"])
        checkout, = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
        assert checkout["with"]["ref"] == "main" and "repository" not in checkout["with"]


# --------------------------------------------------------------------------- the reports from before the third channel


@pytest.mark.parametrize("week, day", [("2026-W49", "2026-12-12"), ("2026-W50", "2026-12-15")])
def test_an_old_report_says_that_the_index_was_revised_and_is_left_alone(project, week, day):
    published = (ROOT / "reports" / "weekly" / f"{week}.md").read_bytes()
    *_, english, _, div, _, arabic, _, end = published.decode("utf-8").splitlines()
    assert (div, end) == ('<div dir="rtl">', "</div>")
    assert english == (f"Numbers as published on {day}. The index was revised on 2026-12-16 when a third source (dollar_ly) was added; "
                       "see [progress.md](../../progress.md).")
    assert arabic == (f"الأرقام كما نُشرت في {day}. رُوجع المؤشر في 2026-12-16 عند إضافة مصدر ثالث (dollar_ly)؛ "
                      "انظر [progress.md](../../progress.md).")
    # The checker reads only what the model has just written: a report that is there is not read, checked or written again.
    (project / "weekly").mkdir(exist_ok=True)
    (project / "weekly" / f"{week}.md").write_bytes(published)
    model = Model()
    assert run(project, model, "--week", week, now="2026-12-16T21:37Z") == 0
    assert model.prompts == [] and (project / "weekly" / f"{week}.md").read_bytes() == published
