"""Fail if no channel has a new post for too long, from data/clean/status.json.

Run after build_daily.py (the scheduled workflow does). Exit 0 if at least one channel has a
post newer than `health_max_silence_hours` (config.yaml, default 26), else 1 with a message that
says which channel is how old. Exit 2 if status.json or config.yaml cannot be read.

Usage:
    python src/check_health.py [--status data/clean/status.json] [--now 2026-12-09T08:17:00+00:00]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from fetch import ROOT, load_config

DEFAULT_MAX_SILENCE_HOURS = 26


def max_silence_hours(path: Path) -> float:
    with Path(path).open(encoding="utf-8") as fh:
        value = (yaml.safe_load(fh) or {}).get("health_max_silence_hours", DEFAULT_MAX_SILENCE_HOURS)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError("config: 'health_max_silence_hours' must be a positive number")
    return float(value)


def check(status: dict, channels: list[str], now: datetime, limit_hours: float) -> tuple[bool, list[str]]:
    """(healthy, lines). Healthy when any channel's newest post is at most limit_hours old."""
    seen = status.get("channels") or {}
    ages: dict[str, float | None] = {}
    for ch in channels:
        when = (seen.get(ch) or {}).get("last_message_utc")
        ages[ch] = None if when is None else (now - datetime.fromisoformat(when)).total_seconds() / 3600
    lines = [f"{ch}: " + ("no post at all" if age is None else
                          f"newest post {seen[ch]['last_message_id']} at {seen[ch]['last_message_utc']}, "
                          f"{age:.1f} hours ago")
             for ch, age in ages.items()]
    healthy = any(age is not None and age <= limit_hours for age in ages.values())
    if not healthy:
        lines.insert(0, f"no new post from any channel ({', '.join(channels)}) in the last {limit_hours:g} hours. "
                        "Telegram may be refusing the fetch from this machine, the fetch step may have failed "
                        "(see its log above), or the channels stopped posting.")
    return healthy, lines


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--status", type=Path, default=ROOT / "data" / "clean" / "status.json")
    parser.add_argument("--now", type=datetime.fromisoformat, default=None,
                        help="check as of this time, ISO with a timezone (default: the clock)")
    args = parser.parse_args(argv)
    now = args.now or datetime.now(timezone.utc)
    try:
        if now.tzinfo is None:
            raise ValueError("--now needs a timezone, like 2026-12-09T08:17:00+00:00")
        channels = load_config(args.config)["channels"]
        limit = max_silence_hours(args.config)
        status = json.loads(Path(args.status).read_text(encoding="utf-8"))
        healthy, lines = check(status, channels, now, limit)
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError) as exc:
        print(f"ERROR: cannot check health: {exc}", file=sys.stderr)
        return 2
    if healthy:
        print("OK: " + "; ".join(lines))
        return 0
    print("ERROR: " + "\n  ".join(lines), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
