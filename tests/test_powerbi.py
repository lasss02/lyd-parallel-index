"""The Power BI report in powerbi/ (PBIP text format): it opens from any clone, reads the data
through the DataFolder parameter, and its measures keep the filters of the visual they are in."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PBI = ROOT / "powerbi"
MODEL = PBI / "powerBi.SemanticModel" / "definition"
DAILY_TMDL = MODEL / "tables" / "daily.tmdl"


def measures(tmdl: str) -> dict[str, str]:
    """measure name -> its DAX (the lines up to the measure's properties)."""
    found = {}
    for m in re.finditer(r"^\tmeasure ('[^']+'|\w+) =(.*?)(?=^\t\t(?:formatString|lineageTag):)", tmdl, re.M | re.S):
        found[m.group(1).strip("'")] = " ".join(m.group(2).split())
    return found


def test_the_pbip_points_at_its_report_and_the_report_at_its_model():
    pbip = json.loads((PBI / "powerBi.pbip").read_text(encoding="utf-8"))
    report = PBI / pbip["artifacts"][0]["report"]["path"]
    assert report.is_dir() and (report / "definition" / "pages" / "pages.json").is_file()
    pbir = json.loads((report / "definition.pbir").read_text(encoding="utf-8"))
    model = (report / pbir["datasetReference"]["byPath"]["path"]).resolve()
    assert model == (PBI / "powerBi.SemanticModel").resolve() and (model / "definition" / "model.tmdl").is_file()


def test_daily_csv_is_read_through_the_data_folder_parameter():
    tmdl = DAILY_TMDL.read_text(encoding="utf-8")
    assert 'File.Contents(Text.TrimEnd(DataFolder, {"\\", "/"}) & "\\clean\\daily.csv")' in tmdl
    assert not re.search(r'"[A-Za-z]:\\', tmdl), "a fixed path on one machine"
    # today is not over: the rows are cut in Power Query, so every visual leaves it out
    assert "TodayTripoli = Date.From(DateTimeZone.SwitchZone(DateTimeZone.UtcNow(), 2))" in tmdl
    assert re.search(r'#"Complete days" = Table\.SelectRows\(#"Removed columns", each \[date\] < TodayTripoli\)\s+in\s+#"Complete days"', tmdl)
    expr = (MODEL / "expressions.tmdl").read_text(encoding="utf-8")
    assert re.search(r'^expression DataFolder = "[^"]*" meta \[IsParameterQuery = true, Type = "Text"', expr, re.M)


@pytest.mark.parametrize("name", ["Changes", "Up days", "Down days", "Avg daily change %",
                                  "Cash price", "Cheque price"])
def test_filters_in_calculate_keep_the_visual_filters(name):
    dax = measures(DAILY_TMDL.read_text(encoding="utf-8"))[name]
    assert dax.startswith("CALCULATE (") and "KEEPFILTERS ( daily[date] < TODAY () )" in dax
    # every filter argument after the first one (the expression) is inside a KEEPFILTERS: a bare
    # one, such as ", daily[date] < TODAY ()", replaces the date filter of a chart on the date
    assert not re.search(r"\), (?!KEEPFILTERS)", dax), dax


@pytest.mark.parametrize("name", ["Latest rate", "Latest premium"])
def test_the_latest_day_ignores_the_date_filter_on_purpose(name):
    dax = measures(DAILY_TMDL.read_text(encoding="utf-8"))[name]
    code = re.sub(r"//.*?(?= VAR | RETURN |$)", "", dax)  # the DAX without its // comments
    assert "No KEEPFILTERS here, on purpose" in dax and "KEEPFILTERS" not in code
    assert "daily[date] < TODAY ()" in code


def test_regime_events_comes_from_the_same_folder_with_no_relationship():
    tmdl = (MODEL / "tables" / "regime_events.tmdl").read_text(encoding="utf-8")
    assert 'File.Contents(Text.TrimEnd(DataFolder, {"\\", "/"}) & "\\ref\\regime_events.csv")' in tmdl
    assert "QuoteStyle.Csv" in tmdl and "Encoding = 65001" in tmdl  # quoted commas, Arabic text
    assert re.search(r"^\tcolumn date\n\t\tdataType: string$", tmdl, re.M)
    assert "ref table regime_events" in (MODEL / "model.tmdl").read_text(encoding="utf-8")
    assert "regime_events" not in (MODEL / "relationships.tmdl").read_text(encoding="utf-8")


def test_overview_has_the_regime_events_table_oldest_first():
    pages = PBI / "powerBi.Report" / "definition" / "pages"
    overview = next(p.parent for p in pages.glob("*/page.json")
                    if json.loads(p.read_text(encoding="utf-8"))["displayName"] == "Overview")
    tables = [json.loads(v.read_text(encoding="utf-8")) for v in overview.glob("visuals/*/visual.json")]
    tables = [v for v in tables if any(p["field"].get("Column", {}).get("Expression", {}).get("SourceRef", {})
                                       .get("Entity") == "regime_events"
                                       for p in v["visual"]["query"]["queryState"].get("Values", {}).get("projections", []))]
    assert len(tables) == 1
    v = tables[0]["visual"]
    cols = [p["field"]["Column"]["Property"] for p in v["query"]["queryState"]["Values"]["projections"]]
    assert v["visualType"] == "tableEx" and cols == ["date", "event"]
    sort = v["query"]["sortDefinition"]["sort"]
    assert [(s["field"]["Column"]["Property"], s["direction"]) for s in sort] == [("date", "Ascending")]
    assert v["visualContainerObjects"]["title"][0]["properties"]["text"]["expr"]["Literal"]["Value"] == "'Regime events'"


def _line_charts() -> dict[str, dict]:
    """page name -> its line chart's visual."""
    pages = PBI / "powerBi.Report" / "definition" / "pages"
    found = {}
    for page in pages.glob("*/page.json"):
        for v in page.parent.glob("visuals/*/visual.json"):
            visual = json.loads(v.read_text(encoding="utf-8"))["visual"]
            if visual["visualType"] == "lineChart":
                found[json.loads(page.read_text(encoding="utf-8"))["displayName"]] = visual
    return found


def test_markers_only_on_the_cheque_chart():
    # the cheque line joins days far apart (5-6 days a month before 2026-04): the markers show
    # the real days. Overview has about 1,400 points, so no markers there (nor on Premium).
    def markers(visual):
        return any(s["properties"].get("showMarker", {}).get("expr", {}).get("Literal", {}).get("Value") == "true"
                   for s in visual.get("objects", {}).get("lineStyles", []))
    charts = _line_charts()
    assert sorted(charts) == ["Cheque vs cash", "Overview", "Premium"]
    assert {name: markers(v) for name, v in charts.items()} == {
        "Cheque vs cash": True, "Overview": False, "Premium": False}


def test_the_local_cache_and_settings_are_not_committed():
    for path in ("powerbi/powerBi.SemanticModel/.pbi/cache.abf",
                 "powerbi/powerBi.SemanticModel/.pbi/localSettings.json",
                 "powerbi/powerBi.Report/.pbi/localSettings.json",
                 "docs/powerbi/lyd_index.pdf"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0, path
