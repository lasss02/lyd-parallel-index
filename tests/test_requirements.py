"""Every package that runs on GitHub is locked: the exact version, and the hash of its file."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PIN = re.compile(r"^([A-Za-z0-9][\w.-]*)==([^\s;\\]+)", re.MULTILINE)


def pins(name: str) -> dict[str, str]:
    return {package.lower(): version for package, version in PIN.findall((ROOT / name).read_text(encoding="utf-8"))}


@pytest.mark.parametrize("name", ["requirements", "requirements-ci"])
def test_every_package_is_locked_with_a_hash(name):
    direct, locked = pins(f"{name}.in"), pins(f"{name}.txt")
    assert direct and direct.items() <= locked.items()    # the lock was made again after the last change of the .in file
    text = (ROOT / f"{name}.txt").read_text(encoding="utf-8")
    entries = re.split(r"\n(?=[A-Za-z0-9])", "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#")).strip())
    assert len(entries) == len(locked)
    assert [e.split()[0] for e in entries if not re.search(r"--hash=sha256:[0-9a-f]{64}", e)] == []


def test_the_lock_is_the_same_wherever_it_is_made():
    # pytest needs colorama on Windows only. Named in the .in file, it is in a lock made on Linux (Dependabot) too.
    assert "colorama" in pins("requirements.in")


@pytest.mark.parametrize("name", ["daily", "weekly", "ci"])
def test_the_workflows_install_only_what_is_locked(name):
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8"))
    installs = [line.strip() for job in flow["jobs"].values() for step in job["steps"]
                for line in step.get("run", "").splitlines() if re.search(r"\bpip\d? install\b", line)]
    assert installs == ["pip install --require-hashes -r requirements.txt" + (" -r requirements-ci.txt" if name == "ci" else "")]
