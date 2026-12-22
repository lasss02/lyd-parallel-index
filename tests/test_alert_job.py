"""The "alert" job of daily.yml: the only one that may write issues, with nothing installed, after the data is pushed."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from test_big_move_alert import FELL, write_index
from test_push_job import bash

ROOT = Path(__file__).resolve().parents[1]
FLOWS = {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in (ROOT / ".github" / "workflows").glob("*.yml")}
FLOW = FLOWS["daily.yml"]
JOB = FLOW["jobs"]["alert"]
STEPS = {s["name"]: s for s in JOB["steps"]}
CHECK, PREVIEW, OPEN = "Refuse links and hidden files", "Print the alert of one day (preview)", "Open the alerts"


def test_only_this_job_may_write_issues_and_the_others_keep_their_rights():
    rights = {(file, name): job.get("permissions") for file, flow in FLOWS.items() for name, job in flow["jobs"].items()}
    assert rights == {("daily.yml", "build"): None, ("daily.yml", "push"): {"contents": "write"},
                      ("daily.yml", "alert"): {"contents": "read", "issues": "write"},
                      ("weekly.yml", "report"): None, ("weekly.yml", "push"): {"contents": "write"}, ("ci.yml", "check"): None}
    assert all(flow["permissions"] == {"contents": "read"} for flow in FLOWS.values())


def test_nothing_from_outside_is_installed_and_no_other_key_is_used():
    assert [s["uses"].split("@")[0] for s in JOB["steps"] if "uses" in s] == ["actions/checkout", "actions/download-artifact"]
    checkout, = [s for s in JOB["steps"] if s.get("uses", "").startswith("actions/checkout@")]
    # The commit the push job found in the branch, never the word of the build job, which ran code from outside.
    assert checkout["with"] == {"ref": "${{ needs.push.outputs.commit || github.ref }}", "persist-credentials": False}
    scripts = "\n".join(s["run"] for s in JOB["steps"] if "run" in s)
    assert not any(word in scripts for word in ("pip", "npm", "curl", "git ", "${{"))
    assert "secrets." not in json.dumps(JOB)
    assert [s["name"] for s in JOB["steps"] if "github.token" in json.dumps(s)] == [OPEN]    # not the preview


def test_it_runs_after_the_push_also_when_the_push_job_is_red():
    """The data is out before an alert can fail; and a red health check must not stop the alert."""
    assert JOB["needs"] == ["build", "push"]
    assert JOB["if"] == "${{ !cancelled() && needs.build.result == 'success' }}"
    assert "alert" not in json.dumps([FLOW["jobs"]["build"].get("needs"), FLOW["jobs"]["push"]["needs"]])
    assert not any("continue-on-error" in s for s in JOB["steps"]) and "continue-on-error" not in JOB    # a failure is red
    assert JOB["timeout-minutes"] <= 10


def test_the_preview_goes_through_the_environment_and_only_one_of_the_two_steps_runs():
    asked = FLOW[True]["workflow_dispatch"]["inputs"]["alert_preview"]
    assert asked["type"] == "string" and asked["default"] == ""
    assert STEPS[PREVIEW]["env"]["DAY"] == "${{ inputs.alert_preview }}"
    assert STEPS[PREVIEW]["if"] == "${{ inputs.alert_preview != '' }}"
    assert STEPS[OPEN]["if"] == "${{ inputs.alert_preview == '' }}"
    assert STEPS[OPEN]["env"]["FETCH"] == "${{ needs.build.outputs.fetch }}"
    assert list(STEPS).index(CHECK) < list(STEPS).index(PREVIEW) < list(STEPS).index(OPEN)


@pytest.fixture
def step(tmp_path):
    """Run a step's own script, with this Python as the machine's python3."""
    write_index(tmp_path / "new", FELL)
    fake = tmp_path / "bin" / "python3"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n', encoding="utf-8", newline="\n")
    fake.chmod(0o755)

    def run(name, **env):
        script = f'PATH="$(cd "{fake.parent.as_posix()}" && pwd):$PATH"\n' + STEPS[name]["run"]
        keep = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "GITHUB_REPOSITORY")}
        return subprocess.run([bash(), "-e", "-c", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              env={**keep, "NEW": (tmp_path / "new").as_posix(), **env})
    run.new = tmp_path / "new"
    return run


def test_a_good_preview_prints_the_alert(step):
    done = step(PREVIEW, DAY="2026-12-21")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Big move 2026-12-21: USD/LYD fell 5.19%" in done.stdout and "انخفض" in done.stdout


@pytest.mark.parametrize("day, message", [
    ("21-12-2026", "must be a date written YYYY-MM-DD"), ("$(echo stolen)", "must be a date written YYYY-MM-DD"),
    ('2026-12-21"; echo stolen; "', "must be a date written YYYY-MM-DD"), ("--help", "must be a date written YYYY-MM-DD"),
    ("2020-01-01", "2020-01-01 is not a day of daily.csv")])
def test_a_bad_preview_fails_with_a_clear_message_and_is_never_a_command(step, day, message):
    done = step(PREVIEW, DAY=day)
    assert done.returncode == 1 and done.stdout.startswith("::error::alert_preview") and message in done.stdout
    assert "stolen" not in done.stdout + done.stderr


def test_the_open_step_runs_the_program_without_a_preview(step):
    done = step(OPEN, FETCH="1")    # a failed fetch: it says so and asks nothing of GitHub
    assert done.returncode == 0 and "::notice::" in done.stdout


def test_plain_files_pass_and_a_hidden_one_does_not(step):
    assert step(CHECK).returncode == 0
    (step.new / "data" / ".hidden").write_text("x", encoding="utf-8")
    done = step(CHECK)
    assert done.returncode == 1 and "::error::" in done.stdout


def test_a_link_is_refused(step):
    try:
        (step.new / "data" / "link.csv").symlink_to(step.new / "data" / "clean" / "daily.csv")
    except OSError:
        pytest.skip("this Windows account may not make links; the run on GitHub checks it")
    assert step(CHECK).returncode == 1


def test_the_program_runs_with_no_package_at_all(tmp_path):
    """-S: no site-packages. A copy, so that nothing next to it can be imported either."""
    shutil.copy(ROOT / "src" / "big_move_alert.py", tmp_path / "big_move_alert.py")
    done = subprocess.run([sys.executable, "-I", "-S", str(tmp_path / "big_move_alert.py"), "--config", str(ROOT / "config.yaml")],
                          capture_output=True, text=True, encoding="utf-8", env={**os.environ, "FETCH": "1"})
    assert done.returncode == 0 and "::notice::" in done.stdout, done.stderr
