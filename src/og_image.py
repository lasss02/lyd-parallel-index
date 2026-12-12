"""Draw docs/og-image.png, the picture a shared link to the page shows (LinkedIn, X, chat apps).

    python src/og_image.py                      # every complete day of docs/data/daily.json
    python src/og_image.py --until 2026-12-08   # the days up to that one

The lines are the parallel and the official rate of docs/data/daily.json, in the colors of the page; a gap
of more than 4 days is left open, as on the page. Run by hand: the picture does not need today's rate,
and the sites that show it keep their copy. The PNG is made by a Chromium browser without a window
(Microsoft Edge comes with Windows); nothing is installed and nothing is sent.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from html import escape
from pathlib import Path

from fetch import ROOT

WIDTH, HEIGHT = 1200, 627
LEFT, RIGHT, TOP, BOTTOM = 116, 930, 246, 540   # the plot; the names of the lines stand to its right
MAX_GAP_DAYS = 4
PAGE, INK, INK_2, GRID, PARALLEL, OFFICIAL = "#ffffff", "#191919", "#666666", "#e7e7e7", "#257de0", "#f47230"  # docs/index.html, light
FONT = "'Segoe UI', system-ui, sans-serif"
BROWSERS = ["msedge", "chrome", "chromium", "google-chrome",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]

TITLE = "What a dollar really costs in Libya"
SUBTITLE = "Parallel-market and official USD/LYD rate, daily since 2023"


def _scales(days: list[dict]):
    first, last = date.fromisoformat(days[0]["date"]).toordinal(), date.fromisoformat(days[-1]["date"]).toordinal()
    top = max(d[k] for d in days for k in ("rate", "official_base") if d[k] is not None)
    low = min(d[k] for d in days for k in ("rate", "official_base") if d[k] is not None)
    low, top = int(low // 2 * 2), int(-(-top // 2) * 2)   # whole, even dinars around the data

    def x(day: str) -> float:
        return LEFT + (date.fromisoformat(day).toordinal() - first) / max(last - first, 1) * (RIGHT - LEFT)

    def y(value: float) -> float:
        return BOTTOM - (value - low) / (top - low) * (BOTTOM - TOP)
    return x, y, range(low, top + 1, 2)


def line(days: list[dict], field: str) -> str:
    """The path of one rate: a point per day that has it, broken where more than MAX_GAP_DAYS are missing."""
    x, y, _ = _scales(days)
    path, before = [], None
    for d in days:
        if d[field] is None:
            continue
        day = date.fromisoformat(d["date"])
        joined = before is not None and (day - before).days <= MAX_GAP_DAYS
        path.append(f"{'L' if joined else 'M'}{x(d['date']):.1f},{y(d[field]):.1f}")
        before = day
    return "".join(path)


def svg(days: list[dict]) -> str:
    x, y, ticks = _scales(days)
    parts = [f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{PAGE}"/>']

    def text(px: float, py: float, words: str, size: int, fill: str = INK_2, more: str = "") -> None:
        parts.append(f'<text x="{px:.1f}" y="{py:.1f}" font-size="{size}" fill="{fill}" {more}>{escape(words)}</text>')

    text(56, 98, TITLE, 58, INK, 'font-weight="700" letter-spacing="-1"')
    text(58, 152, SUBTITLE, 30)
    text(58, 214, "Dinars per US dollar", 22)
    for tick in ticks:
        parts.append(f'<line x1="{LEFT}" x2="{RIGHT}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="{GRID}" stroke-width="2"/>')
        text(LEFT - 16, y(tick) + 8, str(tick), 24, more='text-anchor="end"')
    for year in range(int(days[0]["date"][:4]), int(days[-1]["date"][:4]) + 1):
        start = f"{year}-01-01"
        if days[0]["date"] <= start <= days[-1]["date"]:
            text(x(start), BOTTOM + 36, str(year), 24)
    for field, color, name in (("official_base", OFFICIAL, "Official rate"), ("rate", PARALLEL, "Parallel market")):
        parts.append(f'<path d="{line(days, field)}" fill="none" stroke="{color}" stroke-width="5" stroke-linejoin="round" '
                     'stroke-linecap="round"/>')
        end = next(d for d in reversed(days) if d[field] is not None)
        parts.append(f'<circle cx="{x(end["date"]):.1f}" cy="{y(end[field]):.1f}" r="8" fill="{color}" stroke="{PAGE}" stroke-width="3"/>')
        text(RIGHT + 24, y(end[field]) + 9, name, 28, INK, 'font-weight="600"')
    text(WIDTH - 56, HEIGHT - 28, "lasss02", 24, more='text-anchor="end"')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" '
            f'font-family="{FONT}">' + "".join(parts) + "</svg>")


def find_browser() -> str | None:
    return next((path for name in BROWSERS if (path := shutil.which(name))), None)


def render(drawing: str, out: Path, browser: str) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        page, shot = Path(tmp) / "og.html", Path(tmp) / "og.png"
        page.write_text(f'<!doctype html><meta charset="utf-8"><style>body{{margin:0}}svg{{display:block}}</style>{drawing}', encoding="utf-8")
        subprocess.run([browser, "--headless", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--force-device-scale-factor=1",
                        f"--user-data-dir={Path(tmp) / 'profile'}", f"--window-size={WIDTH},{HEIGHT}", f"--screenshot={shot}", page.as_uri()],
                       check=True, capture_output=True, timeout=120)
        out.write_bytes(shot.read_bytes())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--daily", type=Path, default=ROOT / "docs" / "data" / "daily.json")
    parser.add_argument("--until", default="9999-12-31", help="the last day to draw, YYYY-MM-DD")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "og-image.png")
    args = parser.parse_args(argv)
    browser = find_browser()
    if browser is None:
        print("ERROR: no Chromium browser found (Edge or Chrome): the picture was not made.", file=sys.stderr)
        return 2
    days = [d for d in json.loads(args.daily.read_text(encoding="utf-8")) if d["date"] <= args.until]
    render(svg(days), args.out, browser)
    print(f"written: {args.out.name}, {days[0]['date']} to {days[-1]['date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
