"""README.md, docs/OPERATIONS.md and the other published texts: links, channel links, and where numbers come from."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from urllib.parse import unquote

import pytest

import run_sql as rs

ROOT = rs.ROOT
README = ROOT / "README.md"
OPERATIONS = ROOT / "docs" / "OPERATIONS.md"
PAGE = ROOT / "docs" / "index.html"
MARKDOWN = sorted(p for p in ROOT.rglob("*.md") if not {".venv", ".git", ".pytest_cache"} & set(p.parts))
REPO_URL = "https://github.com/lasss02/lyd-parallel-index"
PAGE_URL = "https://lasss02.github.io/lyd-parallel-index/"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def without_code(text: str) -> str:
    return re.sub(r"^```.*?^```", "", text, flags=re.MULTILINE | re.DOTALL)


def anchors(path: Path) -> set[str]:
    """The anchors GitHub gives to the headings of a Markdown file."""
    found = set()
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*$", without_code(read(path)), re.MULTILINE):
        heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).replace("`", "").lower()
        found.add(re.sub(r"[^\w\- ]", "", heading).replace(" ", "-"))
    return found


def links(path: Path) -> list[str]:
    text = without_code(read(path))
    return (re.findall(r"\]\(([^)\s]+)\)", text) if path.suffix == ".md" else []) + re.findall(r'(?:href|src)="([^"]+)"', text)


def broken(path: Path, link: str) -> bool:
    if link.startswith(PAGE_URL):
        link, base = link[len(PAGE_URL):] or "index.html", ROOT / "docs"
    elif link.startswith(REPO_URL):
        rest = re.sub(r"^/(?:blob|tree)/main/", "", link[len(REPO_URL):])
        link, base = (rest if rest and not rest.startswith("#") else "README.md" + rest), ROOT
    elif re.match(r"[a-z]+:", link):
        return False  # another site: not checked offline
    else:
        base = path.parent
    name, _, anchor = unquote(link).partition("#")
    target = (base / name).resolve() if name else path
    if not target.exists():
        return True
    if not anchor:
        return False
    return anchor not in (anchors(target) if target.suffix == ".md" else set(re.findall(r'\bid="([^"]+)"', read(target))))


@pytest.mark.parametrize("path", [*MARKDOWN, PAGE], ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_link_inside_the_project_works(path):
    assert [link for link in links(path) if broken(path, link)] == []


def test_the_link_check_sees_a_broken_link():
    assert broken(README, "docs/nothing.md") and broken(README, "#nothing") and broken(README, REPO_URL + "#daily-index")
    assert not broken(README, "docs/OPERATIONS.md#daily-index") and not broken(README, PAGE_URL)


def test_no_published_text_links_to_the_channels():
    # The channels are named as the source, never linked. config.yaml and src/ keep the address: the bot needs it.
    served = [p for p in (ROOT / "docs").rglob("*") if p.suffix in {".html", ".json", ".csv", ".md", ".svg"}]
    assert [p.relative_to(ROOT).as_posix() for p in {*MARKDOWN, *served}
            if re.search(r"\b(?:t|telegram)\.me\b", read(p), re.IGNORECASE)] == []
    assert "suqalmushir" in read(README) and "lydollar" in read(README)


def test_no_contact_of_anyone():
    for path in (README, OPERATIONS, PAGE):
        assert re.findall(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}|mailto:|wa\.me/\d{9}", read(path)) == []


# --------------------------------------------------------------------------- README: short, and no number of its own

NUMBER = re.compile(r"\d{4}-\d{2}-\d{2}|\d+(?:\.\d+)?")


def numbers(markdown: str) -> set[str]:
    """Numbers a reader sees: no link targets, no code, no list markers."""
    text = re.sub(r"\]\([^)]*\)|`[^`]*`|<[^>]+>|https?://\S+|^\d+\. ", " ", without_code(markdown), flags=re.MULTILINE)
    return set(NUMBER.findall(text.replace("−", "-")))


def test_every_number_in_the_readme_is_in_the_findings():
    assert numbers(read(README)) - numbers(read(ROOT / "analysis" / "findings.md")) == set()


def query(name: str) -> list[dict]:
    columns, rows = rs.run(ROOT / "sql" / name, ROOT / "data" / "clean" / "daily.csv", date(2026, 12, 9))
    return [dict(zip(columns, row)) for row in rows]


def test_the_three_results_are_what_their_queries_give():
    results = read(README).partition("## Three results")[2].partition("\n## ")[0]
    one, two, three = re.split(r"^### ", results, flags=re.MULTILINE)[1:]
    assert "sql/03_premium.sql" in one and "sql/08_injection_peak_trough.sql" in two and "sql/09_cheque_monthly.sql" in three

    by_year = {r["year"]: r for r in query("03_premium.sql")}
    for year in ("2024", "2025", "2026"):
        assert f"| {year} | {by_year[year]['premium_avg']}% | {by_year[year]['premium_with_tax_avg']}% |" in one

    fall = query("08_injection_peak_trough.sql")
    shown = {str(v) for r in fall for v in r.values()}
    assert {"10.785", "7.73", "23.4", "2026-03-14", "2026-04-30"} <= shown & numbers(two)

    months = {str(r["month"])[:7]: r for r in query("09_cheque_monthly.sql")}
    for month in ("2025-10", "2026-04", "2026-11"):
        assert f"| {month} | {months[month]['days']} | {months[month]['gap_pct']}% |" in three


def test_the_readme_is_short_and_the_details_are_in_operations():
    prose = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", lambda m: "" if m.group().startswith("!") else m.group(1), read(README))
    assert len(re.findall(r"[^\W_][\w'.,%/-]*", prose)) < 700                    # what a reader reads: no link targets, no image texts
    moved = ["Run it (Windows / PowerShell)", "Backfill (older posts)", "Coverage stats", "Automation", "Public page", "Raw data",
             "Rule: raw is never edited", "The one change made to the text: masking", "Known limitations", "Data coverage", "Manual labels",
             "Price extraction (rules, no LLM)", "Daily index", "Price audit (50 random prices)", "Analysis (SQL)", "Weekly report",
             "Power BI", "Layout"]
    headings = re.findall(r"^#+ (.+)$", without_code(read(OPERATIONS)), re.MULTILINE)
    assert [h for h in moved if h not in headings] == []
    assert "docs/OPERATIONS.md" in read(README)
    assert "A public page comes later" not in read(README) + read(OPERATIONS)


def test_the_cv_lines():
    section = read(ROOT / "progress.md").partition("## CV line")[2].partition("\n## ")[0]
    lines = [" ".join(line.split()) for line in re.findall(r"^\d\. (.+(?:\n   .+)*)", section, re.MULTILINE)]
    assert len(lines) in (1, 3)                                     # three to choose from, then the one chosen
    for line in lines:
        assert len(line) <= 200 and line.isascii()                  # two lines of a CV, in English
        assert numbers(line) - {"2025", "2026"} and numbers(line) <= numbers(read(ROOT / "analysis" / "findings.md"))
