"""The daily workflow: its schedule, and that a run with no new data makes no commit."""

import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest
import yaml

from test_push_job import API, bash

ROOT = Path(__file__).resolve().parents[1]
FLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8"))
BUILD, PUSH = (FLOW["jobs"][job]["steps"] for job in ("build", "push"))
COMMIT, = [s["run"] for s in PUSH if s["name"] == "Commit if anything changed"]


def test_it_is_asked_for_every_two_hours_one_run_at_a_time():
    assert [s["cron"] for s in FLOW[True]["schedule"]] == ["17 */2 * * *"]    # YAML reads the key "on" as true
    assert FLOW["concurrency"] == {"group": "daily-update", "cancel-in-progress": False}


def test_the_jobs_start_from_the_newest_commit_of_the_branch_and_use_the_same_one():
    """A run that waited was asked for on an older commit. github.ref, not main: a run on another branch stays there."""
    jobs = FLOW["jobs"]
    first = {name: job["steps"][0] for name, job in jobs.items()}
    assert all(s["uses"].startswith("actions/checkout@") for s in first.values())
    assert first["build"]["with"].get("ref") == first["push"]["with"].get("ref") == "${{ github.ref }}"
    # The commit is noted by the checkout itself, before anything is installed; the push job checks it and hands it on.
    assert first["build"]["id"] == "checkout" and jobs["build"]["outputs"]["commit"] == "${{ steps.checkout.outputs.commit }}"
    base, = [s for s in PUSH if s.get("id") == "base"]
    assert base["env"] == {"BASE": "${{ needs.build.outputs.commit }}"}
    names = [s["name"] for s in PUSH]
    assert names.index(base["name"]) < names.index("Commit if anything changed")
    assert jobs["push"]["outputs"] == {"commit": "${{ steps.base.outputs.commit }}"}
    assert first["alert"]["with"]["ref"] == "${{ needs.push.outputs.commit || github.ref }}"


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=tmp_path,
                              check=True, capture_output=True)
    for name in ("data/clean/status.json", "data/clean/daily.csv", "data/raw/2026-12-13.jsonl", "data/logs/failure_log.csv",
                 "docs/data/meta.json", "docs/data/daily.json", "docs/OPERATIONS.md", *API):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("old\n", encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "start")
    return tmp_path


@pytest.mark.parametrize("changed, commits", [
    ([], False),
    (["data/clean/status.json", "docs/data/meta.json", *API], False),        # the clock of the run, nothing else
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


def test_a_backfill_runs_only_when_asked_for_by_hand():
    asked = FLOW[True]["workflow_dispatch"]["inputs"]
    assert set(asked) == {"backfill", "alert_preview"} and asked["backfill"]["type"] == "string" and asked["backfill"]["default"] == ""
    names = [s.get("name") for s in BUILD]
    step, = [s for s in BUILD if s.get("id") == "backfill"]
    assert step["if"] == "${{ inputs.backfill != '' }}"
    # After the fetch (a new channel starts from its newest page), before the index is built.
    assert names.index("Fetch new posts") < names.index(step["name"]) < names.index("Build the daily index")


@pytest.mark.parametrize("channel", ["dollar_ly", "x; echo stolen", "$(echo stolen)"])
def test_the_name_of_the_channel_is_one_argument_and_never_a_command(tmp_path, channel):
    step, = [s for s in BUILD if s.get("id") == "backfill"]
    assert step["env"] == {"CHANNEL": "${{ inputs.backfill }}"} and "${{" not in step["run"]
    fake = tmp_path / "python"
    fake.write_text('#!/bin/sh\nfor a in "$@"; do echo "[$a]"; done\nexit 3\n', encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    output = tmp_path / "output"
    script = f'PATH="$(cd "{tmp_path.as_posix()}" && pwd):$PATH"\n' + step["run"]
    done = subprocess.run([bash(), "-e", "-c", script], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "CHANNEL": channel, "GITHUB_OUTPUT": output.as_posix()})
    assert done.returncode == 0, done.stderr    # what it fetched is kept; the push job fails at its end
    assert done.stdout.splitlines()[:3] == ["[src/backfill.py]", "[--channel]", f"[{channel}]"]
    assert output.read_text(encoding="utf-8").strip() == "exit_code=3" and "::error::" in done.stdout


@pytest.mark.parametrize("fetch, health, backfill, code", [
    ("0", "0", "", 0), ("1", "0", "", 1), ("0", "1", "", 1), ("", "0", "", 1), ("0", "", "", 1),
    ("0", "0", "0", 0), ("0", "0", "1", 1),
])
def test_the_run_fails_after_the_push_if_the_fetch_or_the_health_check_failed(fetch, health, backfill, code):
    assert [s["name"] for s in PUSH[-2:]] == ["Push", "Fail if the fetch, the backfill or the health check failed"]
    last = PUSH[-1]
    assert last["if"] == "${{ !cancelled() }}"
    assert last["env"] == {"FETCH": "${{ needs.build.outputs.fetch }}", "HEALTH": "${{ needs.build.outputs.health }}",
                           "BACKFILL": "${{ needs.build.outputs.backfill }}"}
    codes = {name: code for name, code in FLOW["jobs"]["build"]["outputs"].items() if name != "commit"}
    assert codes == {name: f"${{{{ steps.{name}.outputs.exit_code }}}}" for name in ("fetch", "backfill", "health")}
    assert all('exit_code=$' in s["run"] for s in BUILD if s.get("id") in ("fetch", "backfill", "health"))
    done = subprocess.run([bash(), "-e", "-c", last["run"]], env={**os.environ, "FETCH": fetch, "HEALTH": health, "BACKFILL": backfill}, capture_output=True, text=True)
    assert done.returncode == code and ("::error::" in done.stdout) is bool(code)
