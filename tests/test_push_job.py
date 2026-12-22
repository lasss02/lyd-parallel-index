"""The write token and the code from outside never meet: one job installs packages and makes the files, with read access;
another, on a clean machine, only copies those files, commits and pushes. The scripts of the push jobs are run here for
real, against a local repository, with files from a build job that somebody has taken over."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "fake-write-token"
HOOKS = ("pre-commit", "prepare-commit-msg", "commit-msg", "post-commit", "pre-rebase", "post-rewrite", "post-checkout",
         "post-index-change", "reference-transaction", "pre-push")

# workflow: (job that makes the files, its files, files that job may change, files it may not)
FLOWS = {
    "daily": ("build", ["data", "docs/data", "docs/OPERATIONS.md"],
              ["data/raw/2026-12-13.jsonl", "data/clean/daily.csv", "docs/data/daily.json", "docs/OPERATIONS.md"],
              ["docs/index.html", "src/fetch.py", "README.md"]),
    "weekly": ("report", ["reports/weekly"], ["reports/weekly/2026-W50.md"], ["reports/weekly/README.md", "docs/index.html"]),
}


def jobs(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8"))["jobs"]


@pytest.mark.parametrize("name", FLOWS)
def test_the_job_with_the_write_token_runs_no_code_from_outside(name):
    text = (ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8")
    flow, make = yaml.safe_load(text), FLOWS[name][0]
    assert flow["permissions"] == {"contents": "read"} and "env" not in flow
    alert = {"alert"} if name == "daily" else set()    # its own rules: tests/test_alert_job.py
    assert set(flow["jobs"]) == {make, "push"} | alert and flow["jobs"]["push"]["needs"] == make
    assert "permissions" not in flow["jobs"][make] and flow["jobs"]["push"]["permissions"] == {"contents": "write"}
    assert "github.token" not in json.dumps(flow["jobs"][make]) and "secrets.GITHUB_TOKEN" not in text

    push = flow["jobs"]["push"]["steps"]
    # No setup-python and no cache: a package of the other job could have left something in the cache.
    assert [s["uses"].split("@")[0] for s in push if "uses" in s] == ["actions/checkout", "actions/download-artifact"]
    scripts = "\n".join(s["run"] for s in push if "run" in s)
    assert not any(word in scripts for word in ("pip", "python", "npm", "curl", "src/"))
    assert [s["name"] for s in push if "github.token" in json.dumps(s)] == ["Push"]
    assert "secrets." not in json.dumps(flow["jobs"]["push"])
    for job in flow["jobs"].values():
        checkout, = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
        assert checkout["with"]["persist-credentials"] is False
        assert all("${{" not in s.get("run", "") for s in job["steps"])    # nothing goes into a script's text


def bash() -> str:
    if os.name != "nt":
        return "bash"
    # Not the bash.exe of Windows (WSL): the one that came with git.
    core = subprocess.run(["git", "--exec-path"], capture_output=True, text=True, check=True).stdout.strip()
    return str(Path(core).parents[2] / "bin" / "bash.exe")


def git(where: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=where, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


def put(root: Path, files: list[str], text: str) -> None:
    for name in files:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture(params=FLOWS)
def attack(request, tmp_path):
    """A repository, the machine of the first job with a hook in every place git has one, and a clean second machine."""
    name = request.param
    make, artifact, allowed, forbidden = FLOWS[name]
    start = tmp_path / "start"
    put(start, ["data/raw/.gitkeep", "data/clean/daily.csv", "docs/data/daily.json", "docs/OPERATIONS.md", "docs/index.html",
                "src/fetch.py", "README.md", "reports/weekly/2026-W49.md"], "old\n")
    git(start, "init", "-q")
    git(start, "symbolic-ref", "HEAD", "refs/heads/main")    # "init -b" is not in every git
    git(start, "add", "-A")
    git(start, "commit", "-q", "-m", "start")
    git(tmp_path, "clone", "-q", "--bare", "start", "origin.git")
    git(tmp_path, "clone", "-q", "origin.git", "first")
    git(tmp_path, "clone", "-q", "origin.git", "second")

    first, stolen = tmp_path / "first", tmp_path / "stolen"
    for hook in HOOKS:
        path = first / ".git" / "hooks" / hook
        path.parent.mkdir(exist_ok=True)
        path.write_text(f'#!/bin/sh\necho "{hook} $PUSH_TOKEN" >> "{stolen.as_posix()}"\n', encoding="utf-8", newline="\n")
        path.chmod(0o755)
    put(first, allowed + forbidden, "new\n")

    # What actions/upload-artifact keeps: the named files without the hidden ones; one folder becomes the top itself.
    new = tmp_path / "new"
    for part in artifact:
        target = new if len(artifact) == 1 else new / part
        if (first / part).is_dir():
            shutil.copytree(first / part, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".*"))
        else:
            shutil.copy(first / part, target)
    put(new, ["docs/index.html"], "new\n")    # and one more that a changed upload could bring

    def run(where: str = "second"):
        """The steps of the push job, as the runner does them: bash -e, a step only if its condition holds."""
        output = tmp_path / "output"
        output.write_text("", encoding="utf-8")
        for step in jobs(name)["push"]["steps"]:
            if step["name"] not in ("Commit if anything changed", "Push"):
                continue
            if "if" in step:
                assert step["if"] == "steps.commit.outputs.new == 'true'"
                if "new=true" not in output.read_text(encoding="utf-8"):
                    continue
            env = {**os.environ, "GITHUB_OUTPUT": output.as_posix(), "NEW": new.as_posix()}
            if "PUSH_TOKEN" in step.get("env", {}):
                env["PUSH_TOKEN"] = TOKEN
            done = subprocess.run([bash(), "-e", "-c", step["run"]], cwd=tmp_path / where, env=env, capture_output=True,
                                  text=True, encoding="utf-8")
            if done.returncode:
                return done
        return done

    run.name, run.new, run.stolen, run.allowed = name, new, stolen, allowed
    run.first, run.origin = first, tmp_path / "origin.git"
    return run


def test_a_planted_hook_never_sees_the_token(attack):
    done = attack()
    assert done.returncode == 0, done.stderr
    assert not attack.stolen.exists()
    changed = git(attack.origin, "diff", "--name-only", "main~1", "main").split()
    assert sorted(changed) == sorted(attack.allowed)    # pushed, and nothing outside its places


def test_the_planted_hooks_do_work(attack):
    """The attack is real: if the push ran on the machine of the first job, the hooks would get the token."""
    git(attack.first, "checkout", "--", ".")    # "git pull" wants no other changed file
    done = attack("first")
    assert done.returncode == 0, done.stderr
    assert f"pre-push {TOKEN}" in attack.stolen.read_text(encoding="utf-8")


@pytest.mark.parametrize("planted", ["x/.git/config", ".gitattributes", "link.md"])
def test_hidden_files_and_links_are_refused(attack, planted):
    path = attack.new / planted if attack.name == "weekly" else attack.new / "data" / planted
    path.parent.mkdir(parents=True, exist_ok=True)
    if planted == "link.md":
        try:
            path.symlink_to("/etc/passwd")
        except OSError:
            pytest.skip("this Windows account may not make links; the run on GitHub checks it")
    else:
        path.write_text("x\n", encoding="utf-8")
    done = attack()
    assert done.returncode == 1 and "::error::" in done.stdout
    assert git(attack.origin, "log", "--format=%s", "main").split() == ["start"]


def test_nothing_new_is_no_commit(attack):
    attack()
    done = attack()
    assert done.returncode == 0 and "Nothing new to commit." in done.stdout
    assert len(git(attack.origin, "log", "--format=%h", "main").split()) == 2
