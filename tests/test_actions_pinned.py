"""A tag like v7 can be moved to other code; the full hash of a commit cannot. Dependabot proposes the new ones."""

import re
from pathlib import Path

import yaml

GITHUB = Path(__file__).resolve().parents[1] / ".github"
USES = re.compile(r"^\s*(?:- )?uses: (.+)$", re.MULTILINE)


def test_every_action_is_one_commit_with_its_version_next_to_it():
    used = [(path.name, line) for path in sorted(GITHUB.glob("workflows/*.yml")) for line in USES.findall(path.read_text(encoding="utf-8"))]
    assert {name for name, _ in used} == {"ci.yml", "daily.yml", "weekly.yml"} and len(used) == 12
    assert [u for u in used if not re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", u[1])] == []
    commits = {}
    for _, line in used:
        commits.setdefault(line.split("@")[0], set()).add(line)
    assert [action for action, lines in commits.items() if len(lines) > 1] == []    # one version of each everywhere


def test_dependabot_looks_once_a_week_at_the_actions_and_the_packages():
    config = yaml.safe_load((GITHUB / "dependabot.yml").read_text(encoding="utf-8"))
    assert config["version"] == 2
    assert {u["package-ecosystem"]: (u["directory"], u["schedule"]["interval"]) for u in config["updates"]} == {
        "github-actions": ("/", "weekly"), "pip": ("/", "weekly")}
