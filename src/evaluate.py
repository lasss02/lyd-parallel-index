"""Compare parse.py with the hand labels in tests/fixtures/labels.csv.

    python src/evaluate.py               # dev rows: scores + every mistake
    python src/evaluate.py --split test  # test rows: scores only, no row details

usd_cash and usd_cheque get precision and recall:
  - a value matches when it equals the label (to 4 decimals);
  - a wrong value counts as one false positive and one false negative;
  - a blank label with a blank result is not counted (nothing to find, nothing found).
kind gets accuracy. On dev the bar is usd_cash precision >= 98% and recall >= 90%
(exit code 1 if missed).
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass, field
from pathlib import Path

from fetch import ROOT
from parse import ParseResult, Price, parse_post

DEFAULT_LABELS = ROOT / "tests" / "fixtures" / "labels.csv"
PRICE_FIELDS = ("usd_cash", "usd_cheque")
BAR_PRECISION = 0.98
BAR_RECALL = 0.90


def load_labels(path: Path, split: str) -> list[dict]:
    with Path(path).open(encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["split"] == split]
    if not rows:
        raise ValueError(f"{path} has no {split!r} rows")
    return rows


def _number(text: str) -> float | None:
    return float(text) if text.strip() else None


def _same(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and round(a, 4) == round(b, 4)


@dataclass
class Score:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None


@dataclass
class Report:
    rows: int = 0
    scores: dict[str, Score] = field(default_factory=lambda: {f: Score() for f in PRICE_FIELDS})
    kind_correct: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def kind_accuracy(self) -> float:
        return self.kind_correct / self.rows if self.rows else 0.0

    def meets_bar(self) -> bool:
        s = self.scores["usd_cash"]
        return (s.precision is None or s.precision >= BAR_PRECISION) and (s.recall or 0) >= BAR_RECALL


def _describe(p: Price) -> str:
    tags = [p.instrument]
    for name in ("bank", "city", "destination", "denomination"):
        if getattr(p, name):
            tags.append(f"{name}={getattr(p, name)}")
    return f"{p.currency} {p.value:g} ({', '.join(tags)}) from {p.source.strip()!r}"


def _why_missing(result: ParseResult, field_name: str) -> str:
    usd = [p for p in result.prices if p.currency == "USD"]
    if not usd:
        return "no dollar price line matched any rule"
    return "dollar prices found but none counts as general: " + "; ".join(_describe(p) for p in usd)


def evaluate(rows: list[dict]) -> Report:
    report = Report()
    for row in rows:
        report.rows += 1
        result = parse_post(row["text"])
        for name in PRICE_FIELDS:
            want = _number(row[name])
            got = getattr(result, name)
            chosen: Price | None = getattr(result, f"{name}_price")
            score = report.scores[name]
            if _same(want, got):
                score.tp += 1
                continue
            if got is not None:
                score.fp += 1
            if want is not None:
                score.fn += 1
            if want is None and got is None:
                continue
            if got is None:
                why = _why_missing(result, name)
            else:
                why = "picked " + _describe(chosen)
            report.errors.append(f"row {row['row']}: {name} expected {row[name] or 'blank'}, "
                                 f"got {'blank' if got is None else f'{got:g}'}: {why}")
        if result.kind == row["kind"]:
            report.kind_correct += 1
        else:
            report.errors.append(f"row {row['row']}: kind expected {row['kind']}, got {result.kind}")
    return report


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def format_scores(report: Report, split: str) -> str:
    lines = [f"split {split}: {report.rows} rows"]
    for name, s in report.scores.items():
        lines.append(f"  {name:<10} precision {_pct(s.precision):>6}  recall {_pct(s.recall):>6}"
                     f"   (right {s.tp}, wrong or extra {s.fp}, missed or wrong {s.fn})")
    lines.append(f"  kind       accuracy  {_pct(report.kind_accuracy):>6}   ({report.kind_correct}/{report.rows})")
    lines.append(f"  bar (usd_cash precision >= {BAR_PRECISION:.0%}, recall >= {BAR_RECALL:.0%}): "
                 + ("met" if report.meets_bar() else "NOT met"))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    args = parser.parse_args(argv)
    try:
        rows = load_labels(args.labels, args.split)
    except (OSError, ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    report = evaluate(rows)
    print(format_scores(report, args.split))
    if args.split == "test":
        return 0  # totals only: test mistakes are never shown
    if report.errors:
        print(f"\n{len(report.errors)} mistake(s):")
        for err in report.errors:
            print("  " + err)
    else:
        print("\nno mistakes")
    return 0 if report.meets_bar() else 1


if __name__ == "__main__":
    sys.exit(main())
