"""Coverage of the raw archive, per channel. Read-only: never writes to data/raw.

Counts distinct posts (channel, message_id), not lines, so edited / re-masked versions
of a post count once. Dates are Tripoli dates of the post (as in the file names).

Usage:
    python src/stats.py [--config config.yaml] [--raw-dir data/raw]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from fetch import ROOT, load_config


def load_post_dates(raw_dir: Path, tz: ZoneInfo) -> dict[str, dict[int, date]]:
    """channel -> {message_id: Tripoli date of the post}."""
    posts: dict[str, dict[int, date]] = defaultdict(dict)
    for path in sorted(Path(raw_dir).glob("*.jsonl")):
        with path.open(encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                    day = datetime.fromisoformat(rec["message_date_utc"]).astimezone(tz).date()
                    posts[rec["channel"]][int(rec["message_id"])] = day
                except (ValueError, KeyError, TypeError) as exc:
                    raise ValueError(f"{path}:{lineno} is not a valid raw record ({exc})") from exc
    return posts


def channel_stats(days_by_post: dict[int, date]) -> dict:
    days = sorted(set(days_by_post.values()))
    gap, gap_from, gap_to = 0, None, None
    for prev, cur in zip(days, days[1:], strict=False):
        empty_days = (cur - prev).days - 1  # whole days with no post in between
        if empty_days > gap:
            gap, gap_from, gap_to = empty_days, prev, cur
    return {
        "posts": len(days_by_post),
        "first": days[0] if days else None,
        "last": days[-1] if days else None,
        "active_days": len(days),
        "longest_gap_days": gap,
        "gap_between": (gap_from, gap_to),
    }


def format_table(stats: dict[str, dict]) -> str:
    rows = [
        "| channel | posts | first | last | days with a post | longest gap (days) |",
        "|---|---:|---|---|---:|---|",
    ]
    for channel, s in stats.items():
        gap = f"{s['longest_gap_days']}"
        if s["longest_gap_days"]:
            gap += f" ({s['gap_between'][0]} → {s['gap_between'][1]})"
        rows.append(
            f"| {channel} | {s['posts']} | {s['first'] or '-'} | {s['last'] or '-'} | {s['active_days']} | {gap} |"
        )
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data" / "raw")
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
        posts = load_post_dates(args.raw_dir, ZoneInfo(cfg["timezone"]))
    except (ValueError, OSError, ZoneInfoNotFoundError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    # Configured channels first (even if empty), then anything else found in the files.
    channels = cfg["channels"] + sorted(set(posts) - set(cfg["channels"]))
    print(format_table({ch: channel_stats(posts.get(ch, {})) for ch in channels}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
