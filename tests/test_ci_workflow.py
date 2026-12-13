"""The check of every push and pull request: what it runs, and that it can only read."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_ci_runs_ruff_and_the_tests_and_can_only_read():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    flow = yaml.safe_load(text)
    assert flow[True] == {"push": {"branches": ["main"]}, "pull_request": None}    # YAML reads the key "on" as true
    assert flow["permissions"] == {"contents": "read"} and "secrets." not in text
    job, = flow["jobs"].values()
    assert "permissions" not in job and job["timeout-minutes"] <= 30
    checkout, = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
    assert checkout["with"]["persist-credentials"] is False
    assert all(s["uses"].startswith("actions/") for s in job["steps"] if "uses" in s)    # the only ones this repo allows
    commands = "\n".join(s["run"] for s in job["steps"] if "run" in s)
    assert "ruff check" in commands and "python -m pytest -q" in commands    # its version: tests/test_requirements.py
    assert "continue-on-error" not in text and "fetch.py" not in commands


def test_ruff_checks_syntax_mistakes_and_likely_bugs():
    import tomllib
    lint = tomllib.loads((ROOT / "ruff.toml").read_text(encoding="utf-8"))["lint"]
    assert lint == {"select": ["E9", "F", "B"]}    # no rule is switched off
