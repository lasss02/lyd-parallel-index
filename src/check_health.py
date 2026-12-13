"""Health of the scheduled run, from data/clean/status.json. Run after build_daily.py.

Fails (exit 1) when any of these holds:
  - no channel has a post newer than `health_max_silence_hours` (config.yaml), or
  - the last day with a price in daily.csv is more than `health_max_price_gap_days` days back
    (Tripoli time): posts may keep coming while none of them is read as a price, or
  - the newest official rate was refused because it jumped (build_daily.py): a person must look.
Warns, without failing, when one channel has no post newer than `health_channel_warn_hours`.
Exit 2 if status.json or config.yaml cannot be read. In GitHub Actions the problems are also
written as annotations, so they show on the run's page.

Usage:
    python src/check_health.py [--status data/clean/status.json] [--now 2026-12-09T08:17:00+00:00]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from fetch import ROOT, load_config


@dataclass(frozen=True)
class Limits:
    max_silence_hours: float = 26.0   # fail: no channel posted for this long
    max_price_gap_days: int = 4       # fail: no price for more days than this
    channel_warn_hours: float = 72.0  # warn: one channel did not post for this long
    timezone: str = "Africa/Tripoli"


@dataclass
class Health:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _positive(value, key: str, whole: bool = False) -> float:
    kind = int if whole else (int, float)
    if isinstance(value, bool) or not isinstance(value, kind) or value <= 0:
        raise ValueError(f"config: '{key}' must be a positive {'whole ' if whole else ''}number")
    return value


def load_limits(path: Path) -> Limits:
    with Path(path).open(encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}
    d = Limits()
    return Limits(
        max_silence_hours=float(_positive(cfg.get("health_max_silence_hours", d.max_silence_hours),
                                          "health_max_silence_hours")),
        max_price_gap_days=int(_positive(cfg.get("health_max_price_gap_days", d.max_price_gap_days),
                                         "health_max_price_gap_days", whole=True)),
        channel_warn_hours=float(_positive(cfg.get("health_channel_warn_hours", d.channel_warn_hours),
                                           "health_channel_warn_hours")),
        timezone=cfg.get("timezone", d.timezone),
    )


def check(status: dict, channels: list[str], now: datetime, limits: Limits) -> Health:
    health = Health()
    seen = status.get("channels") or {}
    ages: dict[str, float | None] = {}
    for ch in channels:
        when = (seen.get(ch) or {}).get("last_message_utc")
        ages[ch] = None if when is None else (now - datetime.fromisoformat(when)).total_seconds() / 3600
    health.info += [f"{ch}: " + ("no post at all" if age is None else
                                 f"newest post {seen[ch]['last_message_id']} at {seen[ch]['last_message_utc']}, "
                                 f"{age:.1f} hours ago")
                    for ch, age in ages.items()]

    # 1. Something must still come in.
    if not any(age is not None and age <= limits.max_silence_hours for age in ages.values()):
        health.errors.append(
            f"no new post from any channel ({', '.join(channels)}) in the last {limits.max_silence_hours:g} hours. "
            "Telegram may be refusing the fetch from this machine, the fetch step may have failed "
            "(see its log above), or the channels stopped posting.")

    # 2. What comes in must still give prices.
    if "last_price_day" not in status:
        raise ValueError("status.json has no last_price_day: run build_daily.py first")
    last = status["last_price_day"]
    if last is None:
        health.errors.append("no day with a price in data/clean/daily.csv at all")
    else:
        today = now.astimezone(ZoneInfo(limits.timezone)).date()
        gap = (today - date.fromisoformat(last["date"])).days
        health.info.append(f"last day with a price {last['date']} (rate {last['rate']}, {last['status']}), "
                           f"{gap} days ago")
        if gap > limits.max_price_gap_days:
            health.errors.append(
                f"no price for {gap} days: the last day with a price is {last['date']} "
                f"(rate {last['rate']}, {last['status']}), limit {limits.max_price_gap_days} days (Tripoli time). "
                "If posts still arrive, none of them is read as a price: has a channel changed how it "
                "writes its prices? Compare the newest posts in data/raw with parse.py.")

    # 3. An official rate that jumped is not used: a typing mistake, or a devaluation nobody wrote down yet.
    refused = status.get("official_refused")
    if refused:
        health.errors.append(
            f"official rate {refused['value']} of {refused['date']} ({refused['channel']}:{refused['message_id']}) was "
            "refused and the one before it is still used. If the central bank really changed the rate, add the "
            "devaluation (date and percent) to data/ref/regime_events.csv; if it is a mistake, the next good post clears this.")

    # 4. One channel quiet for long: worth a look, not a failure.
    for ch, age in ages.items():
        if age is None or age > limits.channel_warn_hours:
            quiet = "no post at all" if age is None else \
                f"no new post for {age:.1f} hours (warning above {limits.channel_warn_hours:g} hours)"
            health.warnings.append(f"{ch}: {quiet}; the index runs on the other channel(s) meanwhile")
    return health


def report(health: Health, github: bool) -> None:
    """Plain lines, or GitHub workflow commands (read from stdout) so they show on the run's page."""
    for w in health.warnings:
        print(f"::warning::{w}" if github else f"WARNING: {w}")
    for e in health.errors:
        print(f"::error::{e}" if github else f"ERROR: {e}", file=sys.stdout if github else sys.stderr)
    print(("OK: " if health.ok else "state: ") + "; ".join(health.info))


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
        limits = load_limits(args.config)
        status = json.loads(Path(args.status).read_text(encoding="utf-8"))
        health = check(status, channels, now, limits)
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError) as exc:
        print(f"ERROR: cannot check health: {exc}", file=sys.stderr)
        return 2
    report(health, github=os.environ.get("GITHUB_ACTIONS") == "true")
    return 0 if health.ok else 1


if __name__ == "__main__":
    sys.exit(main())
