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


def test_the_local_cache_and_settings_are_not_committed():
    for path in ("powerbi/powerBi.SemanticModel/.pbi/cache.abf",
                 "powerbi/powerBi.SemanticModel/.pbi/localSettings.json",
                 "powerbi/powerBi.Report/.pbi/localSettings.json"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0, path
