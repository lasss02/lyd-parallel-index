"""Run parse.py over the whole archive and print what came out. Writes nothing.

    python src/check_archive.py

Prints:
  1. per channel and year: posts, and how many got a usd_cash (and a usd_cheque);
  2. usd_cash / usd_cheque values outside 3-30 dinars, with 5 examples;
  3. the 10 most common shapes of dollar lines that no rule read and no rule
     skipped on purpose (a sample of what to add next).
Examples never come from the labeled test rows.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from fetch import ROOT, load_config
from parse import is_grounded, parse_post, skip_reason
from sample_for_labeling import load_posts

DEFAULT_LABELS = [ROOT / "tests" / "fixtures" / name for name in ("labels.csv", "labels_dollar_ly.csv")]
PLAUSIBLE = (3.0, 30.0)
EXAMPLES = 5
TOP_SHAPES = 10
_USD = re.compile(r"دولار")
_DIGIT = re.compile(r"\d")


def test_keys(*files: Path) -> set[tuple[str, int]]:
    """(channel, message_id) of labeled test rows: kept out of every example."""
    keys = set()
    for labels in files:
        if labels.exists():
            with labels.open(encoding="utf-8", newline="") as fh:
                keys |= {(r["channel"], int(r["message_id"])) for r in csv.DictReader(fh) if r["split"] == "test"}
    return keys


def line_shape(line: str) -> str:
    """Numbers -> N, emoji and decoration dropped, spaces squeezed."""
    shape = re.sub(r"\d+(?:\.\d+)?", "N", line)
    shape = re.sub(r"[^\w\s=~:/.\-()\[\]{}&%$،]", "", shape)
    return re.sub(r"\s+", " ", shape).strip()


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--labels", type=Path, nargs="+", default=DEFAULT_LABELS)
    args = parser.parse_args(argv)
    try:
        tz = ZoneInfo(load_config(args.config)["timezone"])
        posts = load_posts(args.raw_dir, datetime.max.replace(tzinfo=timezone.utc))
        hidden = test_keys(*args.labels)
    except (ValueError, OSError, KeyError, ZoneInfoNotFoundError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    counts: dict[tuple[str, int], Counter] = defaultdict(Counter)
    outside: list[str] = []
    n_outside = 0
    n_prices = n_ungrounded = 0
    shapes: Counter = Counter()
    shape_example: dict[str, str] = {}

    for key in sorted(posts):
        post = posts[key]
        result = parse_post(post.text)
        group = counts[(post.channel, post.date_utc.astimezone(tz).year)]
        group["posts"] += 1
        group[result.kind] += 1
        n_prices += len(result.prices)
        n_ungrounded += sum(not is_grounded(p, result.normalized) for p in result.prices)
        for name in ("usd_cash", "usd_cheque"):
            value = getattr(result, name)
            if value is None:
                continue
            group[name] += 1
            if not PLAUSIBLE[0] <= value <= PLAUSIBLE[1]:
                n_outside += 1
                if len(outside) < EXAMPLES and key not in hidden:
                    src = getattr(result, f"{name}_price").source.strip().replace("\n", " | ")
                    outside.append(f"{post.channel}/{post.message_id} {name}={value:g} from {src!r}")

        if key in hidden or result.kind not in ("price", "other"):
            continue
        covered = [p.span for p in result.prices]
        pos = 0
        for line in result.normalized.split("\n"):
            start, end = pos, pos + len(line)
            pos = end + 1
            if not (_USD.search(line) and _DIGIT.search(line)) or skip_reason(line):
                continue
            if any(s < end and start < e for s, e in covered):
                continue
            shape = line_shape(line)
            shapes[shape] += 1
            shape_example.setdefault(shape, f"{post.channel}/{post.message_id}: {line.strip()[:100]}")

    print("1. usd_cash per channel and year")
    print("| channel | year | posts | usd_cash | usd_cheque | price | official | news | other |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for (channel, year), c in sorted(counts.items()):
        print(f"| {channel} | {year} | {c['posts']} | {c['usd_cash']} | {c['usd_cheque']} | "
              f"{c['price']} | {c['official']} | {c['news']} | {c['other']} |")
    print(f"\nprices read: {n_prices}; not grounded in the normalized text: {n_ungrounded}")

    print(f"\n2. usd_cash / usd_cheque outside {PLAUSIBLE[0]:g}-{PLAUSIBLE[1]:g}: {n_outside}")
    for line in outside:
        print("   " + line)

    print(f"\n3. top {TOP_SHAPES} dollar line shapes no rule read or skipped ({sum(shapes.values())} lines, "
          f"{len(shapes)} shapes)")
    for shape, n in shapes.most_common(TOP_SHAPES):
        print(f"   {n:5d}  {shape[:80]}\n          e.g. {shape_example[shape]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
