"""The daily workflow: its schedule, and that a run with no new data makes no commit."""

import re
import shlex
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8"))
COMMIT, = [s["run"] for s in FLOW["jobs"]["update"]["steps"] if s["name"] == "Commit and push if anything changed"]


def test_it_is_asked_for_every_two_hours_one_run_at_a_time():
    assert [s["cron"] for s in FLOW[True]["schedule"]] == ["17 */2 * * *"]    # YAML reads the key "on" as true
    assert FLOW["concurrency"] == {"group": "daily-update", "cancel-in-progress": False}


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=tmp_path,
                              check=True, capture_output=True)
    for name in ("data/clean/status.json", "data/clean/daily.csv", "data/raw/2026-12-13.jsonl", "data/logs/failure_log.csv",
                 "docs/data/meta.json", "docs/data/daily.json", "docs/OPERATIONS.md"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("old\n", encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "start")
    return tmp_path


@pytest.mark.parametrize("changed, commits", [
    ([], False),
    (["data/clean/status.json", "docs/data/meta.json"], False),              # the clock of the run, nothing else
    (["data/clean/status.json", "docs/data/meta.json", "data/raw/2026-12-13.jsonl"], True),
    (["data/raw/2026-12-14.jsonl"], True),                                   # a new file
    (["data/clean/daily.csv"], True),
    (["docs/data/daily.json"], True),
])
def test_a_commit_only_when_data_changed(repo, changed, commits):
    """Runs the two git commands of the step itself."""
    for name in changed:
        (repo / name).write_text("new\n", encoding="utf-8")
    add, = re.findall(r"^git add .+$", COMMIT, re.MULTILINE)
    nothing_new, = re.findall(r"^if (git diff .+); then$", COMMIT, re.MULTILINE)
    subprocess.run(shlex.split(add), cwd=repo, check=True)
    assert (subprocess.run(shlex.split(nothing_new), cwd=repo).returncode == 1) is commits
    assert COMMIT.index(nothing_new) < COMMIT.index("exit 0") < COMMIT.index("git commit")
