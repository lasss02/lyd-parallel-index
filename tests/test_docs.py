"""README.md, docs/OPERATIONS.md and the other published texts: links, channel links, and where numbers come from."""

from __future__ import annotations

import csv
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote

import openpyxl
import pytest

import build_daily as bd
import run_sql as rs
from import_audit import wilson

ROOT = rs.ROOT
README = ROOT / "README.md"
OPERATIONS = ROOT / "docs" / "OPERATIONS.md"
PAGE = ROOT / "docs" / "index.html"
API_PAGE = ROOT / "docs" / "api" / "index.html"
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


@pytest.mark.parametrize("path", [*MARKDOWN, PAGE, API_PAGE], ids=lambda p: p.relative_to(ROOT).as_posix())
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
    for path in (README, OPERATIONS, PAGE, API_PAGE):
        assert re.findall(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}|mailto:|wa\.me/\d{9}", read(path)) == []


# --------------------------------------------------------------------------- README: short, and no number of its own

NUMBER = re.compile(r"\d{4}-\d{2}-\d{2}|\d+(?:\.\d+)?")


def numbers(markdown: str) -> set[str]:
    """Numbers a reader sees: no link targets, no code, no list markers."""
    text = re.sub(r"\]\([^)]*\)|`[^`]*`|<[^>]+>|https?://\S+|^\d+\. ", " ", without_code(markdown), flags=re.MULTILINE)
    return set(NUMBER.findall(text.replace("−", "-")))


def audit_numbers(paths: list[str]) -> set[str]:
    """What the audits of these files say, counted together: 100 of 100 needs both files."""
    if not paths:
        return set()
    audit = bd.load_audits([ROOT / path for path in paths])
    counts = [audit["correct"], audit["total"], *(n for r in audit["rounds"] for n in r.values()),
              *(sum(r[name] for r in audit["rounds"]) for name in ("by_hand", "with_ai", "cheque", "dollar_ly"))]
    return {"95", f"{audit['wilson_low'] * 100:.2f}", *map(str, counts)}


# The rule (progress.md, Decisions): a number of a result is in findings.md, from a file in sql/; a number about the
# quality of the data is computed from a file in data/ and stands next to the link to that file.
AUDITS = [path.relative_to(ROOT).as_posix() for path in bd.AUDITS]


def same(found: set[str]) -> set:
    """19.60 and 19.6 are one number; a date stays a date."""
    return {n if "-" in n else Decimal(n) for n in found}


def unsourced(readme: str, findings: str) -> list[str]:
    results, bad = same(numbers(findings)), []
    for block in re.split(r"\n\s*\n|\n(?=(?:\d+\.|-) )", readme):
        linked = audit_numbers([path for path in AUDITS if f"]({path})" in block])
        bad += [n for n in numbers(block) if not same({n}) <= results | same(linked)]
    return bad


def test_every_number_in_the_readme_has_its_source():
    assert unsourced(read(README), read(ROOT / "analysis" / "findings.md")) == []


@pytest.mark.parametrize("readme, bad", [
    ("The premium was 19.60% in 2024.", []),                                       # a result, with the zero of the table
    ("The premium was 19.61% in 2024.", ["19.61"]),
    ("1. Build.\n2. Check: [50 of 50](data/ref/audit.csv) were right.", []),       # quality, next to its file
    ("1. Build.\n2. Check: 50 of 50 were right.", ["50"]),                         # no link
    ("1. Build: 50 days.\n2. Check: [50 of 50](data/ref/audit.csv).", ["50"]),     # the link is in another step
    ("Check: [49 of 50](data/ref/audit.csv) were right.", ["49"]),                 # not what the file says
    ("Check: [50 of 50](data/ref/other.csv) were right.", ["50"]),
    ("Check: 100 of 100 ([one](data/ref/audit.csv), [two](data/ref/audit_2.csv)), at worst 96.30%.", []),   # both files
    ("Check: 100 of 100, at worst 96.30%.", ["100", "96.30"]),                                     # no file
    ("Check: [100 of 100](data/ref/audit.csv), at worst 96.30%.", ["100", "96.30"]),               # one file is not enough
    ("Check: [100 of 100](data/ref/audit_2.csv).", ["100"]),
    ("Check: [50 of 50](data/ref/audit.csv), at worst 92.87%.", []),                               # the first alone
    ("Check: 99 of 100 ([one](data/ref/audit.csv), [two](data/ref/audit_2.csv)), at worst 92.87%.", ["92.87", "99"]),
])
def test_the_number_rule_itself(readme, bad):
    assert sorted(set(unsourced(readme, "In 2024 it was 19.6%."))) == bad


def test_the_price_check_in_the_readme_is_the_one_in_the_file():
    step, = re.findall(r"^3\. \*\*Check:.*(?:\n   .*)*", read(README), re.MULTILINE)
    step, audit = " ".join(step.split()), bd.load_audits(bd.AUDITS)
    assert f"{audit['correct']} of {audit['total']}" in step and all(f"]({path})" in step for path in AUDITS)
    assert f"at worst {audit['wilson_low'] * 100:.2f}%" in step
    one, two = audit["rounds"]
    assert f"{one['by_hand']} and {two['by_hand']} by hand, {one['with_ai']} and {two['with_ai']} with AI help" in step
    assert f"{one['cheque'] + two['cheque']} were cheque prices, {two['dollar_ly']} from `dollar_ly`" in step


def test_the_audit_table_in_operations_is_what_the_files_say():
    section = re.search(r"^## Price audit \(100 random prices\)\n(.+?)(?=^## )", read(OPERATIONS), re.MULTILINE | re.DOTALL).group(1)
    table = {cells[0].strip("` "): [c.strip() for c in cells[1:]] for cells in
             (line.strip("|").split("|") for line in section.splitlines() if line.startswith("| "))}
    groups = [bd.load_audits(paths) for paths in (bd.AUDITS[:1], bd.AUDITS[1:], bd.AUDITS)]
    assert table["correct"] == [f"{a['correct']} of {a['total']}" for a in groups]
    assert table["at worst (95% Wilson)"] == [f"{a['wilson_low'] * 100:.2f}%" for a in groups]
    for row, name in (("checked by hand", "by_hand"), ("checked with AI help", "with_ai"), ("cheque prices", "cheque"), ("dollar_ly", "dollar_ly")):
        assert table[row] == [str(sum(r[name] for r in a["rounds"])) for a in groups]
    rows = [[r for r in csv.DictReader(path.open(encoding="utf-8", newline=""))] for path in bd.AUDITS]
    for channel in ("suqalmushir", "lydollar"):
        one, two = (sum(r["channel"] == channel for r in part) for part in rows)
        assert table[channel] == [str(one), str(two), str(one + two)]
    limits = " ".join(section.split())
    for name in ("cheque", "dollar_ly"):                                  # a small group proves little, and it says how little
        n = sum(r[name] for r in groups[2]["rounds"])
        assert f"{n} of {n}, at worst {wilson(n, n)[0] * 100:.2f}%" in limits


def test_percentages_have_two_decimals():
    # 19-23% is a range and the wording the user chose (findings.md, section 7, says why it is not one number).
    shown = set(re.findall(r"(\d+(?:\.\d+)?)%", read(README)))
    assert {p for p in shown if not re.fullmatch(r"\d+\.\d\d", p)} == {"23", "95"}      # 95%: how sure the interval is


def query(name: str) -> list[dict]:
    columns, rows = rs.run(ROOT / "sql" / name, ROOT / "data" / "clean" / "daily.csv", date(2026, 12, 9))
    return [dict(zip(columns, row, strict=True)) for row in rows]


def test_the_three_results_are_what_their_queries_give():
    results = read(README).partition("## Three results")[2].partition("\n## ")[0]
    one, two, three = re.split(r"^### ", results, flags=re.MULTILINE)[1:]
    assert "sql/03_premium.sql" in one and "sql/08_injection_peak_trough.sql" in two and "sql/09_cheque_monthly.sql" in three

    by_year = {r["year"]: r for r in query("03_premium.sql")}
    for year in ("2024", "2025", "2026"):
        assert f"| {year} | {by_year[year]['premium_avg']:.2f}% | {by_year[year]['premium_with_tax_avg']:.2f}% |" in one

    fall = query("08_injection_peak_trough.sql")
    shown = {str(v) for r in fall for v in r.values()}
    assert {"10.7925", "7.725", "2026-03-14", "2026-04-30"} <= shown & numbers(two)
    assert "between a fifth and a quarter of the fall (19–23%) came before the first news of the injection" in " ".join(two.split())
    share, = [r["share_of_fall_pct"] for r in fall if (r["split"], r["part"]) == ("announced", "before")]
    assert round(share) == 19

    months = {str(r["month"])[:7]: r for r in query("09_cheque_monthly.sql")}
    for month in ("2025-10", "2026-04", "2026-11"):
        assert f"| {month} | {months[month]['days']} | {months[month]['gap_pct']:.2f}% |" in three


def test_the_readme_is_short_and_the_details_are_in_operations():
    prose = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", lambda m: "" if m.group().startswith("!") else m.group(1), read(README))
    assert len(re.findall(r"[^\W_][\w'.,%/-]*", prose)) < 700                    # what a reader reads: no link targets, no image texts
    moved = ["Run it (Windows / PowerShell)", "Backfill (older posts)", "Coverage stats", "Automation", "Public page", "Raw data",
             "Rule: raw is never edited", "The one change made to the text: masking", "Known limitations", "Data coverage", "Manual labels",
             "Price extraction (rules, no LLM)", "Daily index", "Price audit (100 random prices)", "Analysis (SQL)", "Weekly report",
             "Power BI", "Layout"]
    headings = re.findall(r"^#+ (.+)$", without_code(read(OPERATIONS)), re.MULTILINE)
    assert [h for h in moved if h not in headings] == []
    assert "docs/OPERATIONS.md" in read(README)
    assert "A public page comes later" not in read(README) + read(OPERATIONS)


def test_the_sources_tried_are_listed_with_a_reason_and_a_date():
    section = re.search(r"^## Sources considered and rejected\n(.+?)(?=^## )", read(OPERATIONS), re.MULTILINE | re.DOTALL).group(1)
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in section.splitlines() if line.startswith("| ")][1:]
    decisions = {source.partition(" (")[0].strip("`"): decision for source, _, decision, _ in rows}
    assert decisions.pop("dollar_ly") == "accepted" and set(decisions.values()) == {"rejected"}
    assert set(decisions) == {"prices.ly", "eanlibya.com", "asar.ly", "almashhadlibya.com", "libyaakhbar.com", "halga.ly", "dollarr_ly",
                              "saafer.ly", "dollar2day.com", "blackmarketlive.org", "مكتب الأفق للوساطة"}
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", checked) and why for _, checked, _, why in rows)
    assert not re.search(r"https?://|www\.", section)                             # named, never linked, as the channels are
    data = read(README).partition("## The data")[2].partition("\n## ")[0]
    assert "](docs/OPERATIONS.md#sources-considered-and-rejected)" in data


def test_the_cv_line():
    section = read(ROOT / "progress.md").partition("## CV line")[2].partition("\n## ")[0]
    line, = [" ".join(q.replace("\n> ", " ")[2:].split()) for q in re.findall(r"^> .+(?:\n> .+)*", section, re.MULTILINE)]
    assert line.startswith("Built an automated daily USD/LYD parallel-market index") and line.isascii()
    assert numbers(line) == {"20.92", "2025", "42.31", "2026"}
    with_tax = {r["year"]: r["premium_with_tax_avg"] for r in query("03_premium.sql")}
    assert (with_tax["2025"], with_tax["2026"]) == (20.92, 42.31)
    assert same(numbers(line)) <= same(numbers(read(ROOT / "analysis" / "findings.md")))


def test_the_excel_files_name_nobody():
    # Excel writes the name of the Windows user into the file at every save: take it out again before a commit.
    books = sorted(ROOT.glob("labeling/*.xlsx"))
    assert len(books) == 2
    for book in books:
        properties = openpyxl.load_workbook(book, read_only=True).properties
        assert (properties.creator, properties.lastModifiedBy) == ("openpyxl", None), book.name


def test_the_readme_says_what_each_licence_covers_and_what_none_does():
    assert read(ROOT / "LICENSE").startswith("MIT License\n\nCopyright (c) 2026 lasss02\n")
    short = re.search(r"^## Licence\n(.+?)^Author:", read(README), re.MULTILINE | re.DOTALL).group(1)
    assert "Code: [MIT](LICENSE)" in short and "Computed data: [CC BY 4.0](" in short and "Post texts are not covered" in " ".join(short.split())
    section = re.search(r"^## Licence\n(.+?)(?=^## |\Z)", read(OPERATIONS), re.MULTILINE | re.DOTALL).group(1)
    code, data, posts = re.findall(r"^- .+(?:\n  .+)*", section, re.MULTILINE)
    assert "](../LICENSE)" in code and "MIT" in code
    assert "https://creativecommons.org/licenses/by/4.0/" in data and "data/clean/" in data and "docs/data/" in data and "docs/api/" in data
    # Every place that holds the text of a post is named as not covered.
    for place in ("data/raw/", "tests/fixtures/", "labeling/", "data/ref/audit.csv", "data/ref/audit_2.csv"):
        assert place in posts and (ROOT / place).exists()
    assert "not covered" in posts and not any(place in data for place in ("data/raw/", "labeling/"))
