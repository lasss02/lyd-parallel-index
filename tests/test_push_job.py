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
BASE_STEP = "Go back to the commit of the build job"    # in daily.yml only
HOOKS = ("pre-commit", "prepare-commit-msg", "commit-msg", "post-commit", "pre-rebase", "post-rewrite", "post-checkout",
         "post-index-change", "reference-transaction", "pre-push")

API = ["docs/api/v1/latest.json", "docs/api/v1/history.json"]    # by name: nothing else of docs/api/

# workflow: (job that makes the files, its files, files that job may change, files it may not)
FLOWS = {
    "daily": ("build", ["data", "docs/data", "docs/OPERATIONS.md", *API],
              ["data/raw/2026-12-13.jsonl", "data/clean/daily.csv", "docs/data/daily.json", "docs/OPERATIONS.md", *API],
              ["docs/index.html", "src/fetch.py", "README.md", "docs/api/index.html", "docs/api/v1/extra.json"]),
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
                *API, "docs/api/index.html", "src/fetch.py", "README.md", "reports/weekly/2026-W49.md"], "old\n")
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
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(first / part, target)
    put(new, ["docs/index.html", "docs/api/index.html", "docs/api/v1/extra.json"], "new\n")    # and one more that a changed upload could bring

    def run(where: str = "second"):
        """The steps of the push job, as the runner does them: bash -e, a step only if its condition holds."""
        output = tmp_path / "output"
        output.write_text("", encoding="utf-8")
        for step in jobs(name)["push"]["steps"]:
            if step["name"] not in (BASE_STEP, "Commit if anything changed", "Push"):
                continue
            if "if" in step:
                assert step["if"] == "steps.commit.outputs.new == 'true'"
                if "new=true" not in output.read_text(encoding="utf-8"):
                    continue
            env = {**os.environ, "GITHUB_OUTPUT": output.as_posix(), "NEW": new.as_posix(),
                   "BASE": git(tmp_path / where, "rev-parse", "HEAD").strip()}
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


def test_the_job_hands_over_and_takes_these_places_only():
    build, push = (jobs("daily")[job]["steps"] for job in ("build", "push"))
    upload, = [s for s in build if s.get("uses", "").startswith("actions/upload-artifact@")]
    assert upload["with"]["path"].split() == FLOWS["daily"][1]
    script, = [s["run"] for s in push if s["name"] == "Commit if anything changed"]
    add, = [line.split() for line in script.splitlines() if line.strip().startswith("git add")]
    assert add == ["git", "add", "-A", *FLOWS["daily"][1]]


@pytest.mark.parametrize("name", API)
def test_a_folder_in_place_of_a_file_of_the_api_is_refused(attack, name):
    if attack.name != "daily":
        pytest.skip("the API is made by the daily run")
    (attack.new / name).unlink()
    put(attack.new, [f"{name}/more.json"], "new\n")
    assert attack().returncode != 0
    assert git(attack.origin, "log", "--format=%s", "main").split() == ["start"]


def test_nothing_new_is_no_commit(attack):
    attack()
    done = attack()
    assert done.returncode == 0 and "Nothing new to commit." in done.stdout
    assert len(git(attack.origin, "log", "--format=%h", "main").split()) == 2


# ------------------------------------------------------------- daily runs one after the other, and a push during a run

RAW = "data/raw/2026-12-22.jsonl"


@pytest.fixture
def daily(tmp_path):
    """Whole daily runs against a local GitHub: the checkouts as daily.yml asks for them, a made-up fetch that adds the
    posts it does not have yet, and the scripts of the push job."""
    start = tmp_path / "start"
    put(start, [RAW], "post 0\n")
    put(start, ["data/clean/status.json", "docs/data/meta.json", *API], "clock 0\n")
    put(start, ["data/ref/events.csv", "docs/OPERATIONS.md", "src/fetch.py"], "old\n")
    git(start, "init", "-q")
    git(start, "symbolic-ref", "HEAD", "refs/heads/main")
    git(start, "config", "core.autocrlf", "false")
    git(start, "add", "-A")
    git(start, "commit", "-q", "-m", "start")
    git(tmp_path, "clone", "-q", "--bare", "start", "origin.git")
    origin, count = tmp_path / "origin.git", iter(range(1, 100))

    def clone(branch: str) -> Path:
        where = f"machine{next(count)}"
        git(tmp_path, "clone", "-q", "-c", "core.autocrlf=false", "-b", branch, "origin.git", where)
        return tmp_path / where

    def checkout(job: str, branch: str, asked_on: str) -> Path:
        """actions/checkout: with no "ref" the commit the run was asked for on, with a branch its newest commit."""
        step, = [s for s in jobs("daily")[job]["steps"] if s.get("uses", "").startswith("actions/checkout@")]
        ref, where = step["with"].get("ref"), clone(branch)
        assert ref in (None, "${{ github.ref }}")
        if ref is None:
            git(where, "reset", "-q", "--hard", asked_on)
        return where

    def push(files: dict[str, str], branch: str = "main") -> None:
        where = clone(branch)
        for name, text in files.items():
            put(where, [name], text)
        git(where, "add", "-A")
        git(where, "commit", "-q", "-m", "by hand")
        git(where, "push", "-q")

    def run(posts: list[str], asked_on: str, branch: str = "main", meanwhile=None, base: str | None = None):
        build = checkout("build", branch, asked_on)
        commit = git(build, "rev-parse", "HEAD").strip()
        have = (build / RAW).read_text(encoding="utf-8").splitlines()
        put(build, [RAW], "".join(f"{post}\n" for post in have + [p for p in posts if p not in have]))
        put(build, ["data/clean/status.json", "docs/data/meta.json", *API], f"clock {next(count)}\n")
        new = tmp_path / f"new{next(count)}"
        for part in ("data", "docs/data"):
            shutil.copytree(build / part, new / part)
        shutil.copy(build / "docs/OPERATIONS.md", new / "docs/OPERATIONS.md")
        shutil.copytree(build / "docs/api/v1", new / "docs/api/v1")
        if meanwhile:
            push(meanwhile, branch)

        machine, output = checkout("push", branch, asked_on), tmp_path / f"output{next(count)}"
        output.write_text("", encoding="utf-8")
        for step in jobs("daily")["push"]["steps"]:
            if "run" not in step or step["name"].startswith("Fail if"):
                continue
            if "if" in step and "new=true" not in output.read_text(encoding="utf-8"):
                continue
            done = subprocess.run([bash(), "-e", "-c", step["run"]], cwd=machine, capture_output=True, text=True, encoding="utf-8",
                                  env={**os.environ, "GITHUB_OUTPUT": output.as_posix(), "NEW": new.as_posix(),
                                       "PUSH_TOKEN": TOKEN, "BASE": commit if base is None else base})
            if done.returncode:
                break
        done.commit, done.output = commit, output.read_text(encoding="utf-8").splitlines()
        return done

    run.push, run.origin = push, origin
    run.tip = lambda branch="main": git(origin, "rev-parse", branch).strip()
    run.read = lambda name, branch="main": git(origin, "show", f"{branch}:{name}")
    return run


@pytest.mark.parametrize("later, commits", [([], 2), (["post 3"], 3)])
def test_a_run_that_waited_goes_on_from_what_the_first_one_pushed(daily, later, commits):
    """Both were asked for on the same commit (runs 51109674772 and 51109745181, 2026-12-22: the second ended red)."""
    asked_on = daily.tip()
    first = daily(["post 1", "post 2"], asked_on)
    assert first.returncode == 0, first.stderr
    second = daily(["post 1", "post 2", *later], asked_on)
    assert second.returncode == 0, second.stdout + second.stderr
    assert daily.read(RAW).splitlines() == ["post 0", "post 1", "post 2", *later]    # every post, once, in its order
    assert len(git(daily.origin, "log", "--format=%h", "main").split()) == commits


def test_a_run_on_another_branch_stays_on_it(daily):
    asked_on = daily.tip()
    git(daily.origin, "branch", "try", "main")
    daily.push({"src/fetch.py": "main\n"})
    main = daily.tip()
    done = daily(["post 1"], asked_on, branch="try")
    assert done.returncode == 0, done.stderr
    assert daily.tip() == main and daily.read(RAW, "try") == "post 0\npost 1\n"
    assert daily.read("src/fetch.py", "try") == "old\n"


def test_what_is_pushed_during_a_run_is_kept(daily):
    """The files of the build job are older than this push: copied over it, they would undo it without a word."""
    done = daily(["post 1"], daily.tip(), meanwhile={"data/ref/events.csv": "by hand\n", "src/fetch.py": "by hand\n"})
    assert done.returncode == 0, done.stderr
    assert daily.read(RAW) == "post 0\npost 1\n"
    assert daily.read("data/ref/events.csv") == daily.read("src/fetch.py") == "by hand\n"
    assert f"commit={done.commit}" in done.output    # what the alert job checks out: the code that made the files


def test_two_changes_of_the_same_lines_are_red_and_nothing_is_overwritten(daily):
    done = daily(["post 1"], daily.tip(), meanwhile={RAW: "post 0\npost 9\n"})
    assert done.returncode != 0 and "CONFLICT" in done.stdout + done.stderr
    assert daily.read(RAW) == "post 0\npost 9\n"


@pytest.mark.parametrize("base", ["", "main", "--help", "0" * 40, "other branch"])
def test_a_commit_that_is_not_in_the_branch_is_refused(daily, base):
    """The commit comes from the job that ran code from outside: it must not bring other code to the push."""
    if base == "other branch":
        git(daily.origin, "branch", "other", "main")
        daily.push({"src/fetch.py": "bad\n"}, "other")
        base = daily.tip("other")
    before = daily.tip()
    done = daily(["post 1"], before, base=base)
    assert done.returncode == 1 and "::error::" in done.stdout
    assert daily.tip() == before and not any(line.startswith("commit=") for line in done.output)
