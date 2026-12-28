# Project:   HyperI CI
# File:      tests/unit/test_release_rules.py
# Purpose:   Tests for the commit-type -> bump SSoT (semantic-release defaults)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
import json
from pathlib import Path
from typing import Any

import pytest

from hyperi_ci.common import run_cmd
from hyperi_ci.release_rules import (
    breaking_line,
    classify_commit,
    default_type_bump,
    releases,
)

# --- defaults (mirror semantic-release commit-analyzer default-release-rules) -


def test_default_map_is_semantic_release_defaults() -> None:
    # feat/minor, fix/perf/revert/patch - and NOTHING else. hotfix/sec/security
    # are deliberately absent (the collapse to pure defaults).
    assert default_type_bump() == {
        "feat": "minor",
        "fix": "patch",
        "perf": "patch",
        "FEAT": "minor",
        "FIX": "patch",
    }


def test_default_map_is_a_copy() -> None:
    # Mutating the returned dict must not poison the module-level default.
    m = default_type_bump()
    m["feat"] = "major"
    assert default_type_bump()["feat"] == "minor"


MESSAGES = [
    ("feat: add source", "minor"),
    ("fix: off-by-one", "patch"),
    ("perf: fewer allocs", "patch"),
    ("revert: undo change", "none"),  # bare revert: prefix (no body) -> none
    ("hotfix: prod incident", "none"),  # not a default rule
    ("security: patch CVE", "none"),  # not a default rule
    ("sec: patch CVE", "none"),  # not a default rule
    ("docs: readme", "none"),
    ("chore: deps", "none"),
    ("feat!: drop flag", "major"),
    ("fix(core)!: change return", "major"),
    ("fix: x\n\nBREAKING CHANGE: removed API", "major"),
    ("fix: x\n\nBREAKING-CHANGE: hyphenated", "major"),
    ("feat(Some Scope): add source", "minor"),
    ("chore(a)(b)!: drop flag", "major"),
    ("Fix!: drop flag", "major"),
    ("!: drop flag", "major"),
    ("feat:no space", "none"),
    ("fix!:no space", "none"),
    ("fix(a) !: space before the bang", "none"),
    (" feat: leading space", "none"),
    ("\n\nfeat: leading blank lines", "minor"),
    ("foo-bar!: hyphen in the type", "major"),
    ("fix(api)!: drop v1 (deprecated): use v2", "major"),
    ("fix(api): drop v1 (deprecated)!: use v2", "major"),
    ("FEAT: x", "minor"),
    ("FIX: x", "patch"),
    ("Fix: x", "none"),
    ("breaking change: as the subject", "none"),
    ('Revert "feat: x"\n\nThis reverts commit abc1234.', "patch"),
    ('Revert "feat!: x"\n\nThis reverts commit abc1234.', "patch"),
    ('Revert "x"\n\nNo hash here.', "none"),
    ("chore: undo\n\nThis reverts commit abc1234.", "none"),
    ("", "none"),
    ("not conventional at all", "none"),
    ("foo-bar(api)!: hyphen and a scope", "major"),
    ("ci/cd!: slash in the type", "major"),
    ("foo-bar: hyphen, no bang", "none"),
    ("foo bar!: space in the type", "none"),
]


@pytest.mark.parametrize(("message", "expected"), MESSAGES)
def test_classify_commit_defaults(message: str, expected: str) -> None:
    assert classify_commit(message) == expected


BODY_LINES = [
    ("BREAKING CHANGE: x", True),
    ("breaking-change: any case", True),
    ("Breaking Change:no space", True),
    ("breaking change:", True),
    ("* breaking change: bullet", True),
    ("Text first\nbreaking change: later", True),
    ("Text first\r\nbreaking change: crlf", True),
    ("Closes: #1\nBREAKING CHANGE: after a footer", True),
    ("BREAKING CHANGE no colon", False),
    ("Breaking change detection is on", False),
    ("BREAKING CHANGE : space before the colon", False),
    (" BREAKING CHANGE: indented", False),
    ("**BREAKING CHANGE:** bold", False),
    ("| breaking change: table |", False),
    ("breaking changes: plural", False),
    ("breaking  change: two spaces", False),
    ("- breaking change: dash", False),
    ("> breaking change: quote", False),
    ("`BREAKING CHANGE:` in backticks", False),
    ("Note: BREAKING CHANGE: mid-line", False),
    ("-- Details --\nBREAKING CHANGE: below a field line", False),
    ("--\nBREAKING CHANGE: below a rule", True),
    ("BREAKING CHANGE: x\n-- Details --", True),
]


@pytest.mark.parametrize(("line", "major"), BODY_LINES)
def test_which_body_lines_make_a_major(line: str, major: bool) -> None:
    message = f"fix: x\n\n{line}"
    assert classify_commit(message) == ("major" if major else "patch")
    assert bool(breaking_line(message)) is major


_ANALYSE = """
import { readFileSync } from "node:fs";
import { analyzeCommits } from "@semantic-release/commit-analyzer";
const logger = { log() {} };
const bumps = [];
for (const message of JSON.parse(readFileSync(0, "utf8"))) {
  const commits = [{ hash: "abc1234", message }];
  const context = { cwd: process.cwd(), commits, logger };
  bumps.push(await analyzeCommits({ preset: "conventionalcommits" }, context));
}
console.log(JSON.stringify(bumps));
"""


def test_the_locked_analyzer_agrees(semantic_release_tree: Path) -> None:
    messages = [message for message, _ in MESSAGES]
    messages += [f"fix: x\n\n{line}" for line, _ in BODY_LINES]
    result = run_cmd(
        ["node", "--input-type=module", "-e", _ANALYSE],
        cwd=semantic_release_tree,
        stdin_text=json.dumps(messages),
        capture=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    analyzed = [bump or "none" for bump in json.loads(result.stdout)]
    assert dict(zip(messages, analyzed, strict=True)) == {
        message: classify_commit(message) for message in messages
    }


def test_releases_helper() -> None:
    assert releases("feat") is True
    assert releases("fix") is True
    assert releases("hotfix") is False
    assert releases("docs") is False


# --- drift guard on the central injected default ------------------------------


def _central_default() -> dict[str, Any]:
    """Load the config the setup-semantic-release composite injects."""
    repo_root = Path(__file__).resolve().parents[2]
    default_rc = (
        repo_root
        / ".github"
        / "actions"
        / "setup-semantic-release"
        / "default.releaserc.json"
    )
    return json.loads(default_rc.read_text(encoding="utf-8"))


def test_central_default_declares_only_main_and_beta_prerelease() -> None:
    """Pin the release branches -- main plus a beta prerelease, nothing else.

    Every repo releases with this file, so a branch
    added here starts cutting releases across the fleet with no opt-in.
    beta carries channel false: with no npm or github plugin loaded, a
    derived dist-tag does nothing. Issue #37 is why this config stays
    minimal -- the git/github plugins once destroyed every tag on
    dfe-receiver.
    """
    assert _central_default()["branches"] == [
        "main",
        {"name": "beta", "prerelease": True, "channel": False},
    ]


def test_central_default_carries_no_custom_release_rules() -> None:
    """The injected default MUST rely on semantic-release's own rules.

    If someone re-adds a hand-maintained releaseRules list to the central
    default.releaserc.json, the whole 'use semantic-release defaults' SSoT
    silently regresses. Pin it: the commit-analyzer plugin carries no
    releaseRules.
    """
    data = _central_default()
    analyzer = next(
        p
        for p in data["plugins"]
        if isinstance(p, list) and p[0] == "@semantic-release/commit-analyzer"
    )
    opts = analyzer[1] if len(analyzer) > 1 else {}
    assert "releaseRules" not in opts, (
        "central default must carry NO custom releaseRules - the bump is "
        "semantic-release's own defaults (see release_rules.py)"
    )
