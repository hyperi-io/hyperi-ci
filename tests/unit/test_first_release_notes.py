# Project:   HyperI CI
# File:      tests/unit/test_first_release_notes.py
# Purpose:   A tag-less repo's first release renders its notes into CHANGELOG.md
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""first-release-notes.mjs against the locked semantic-release tree."""

import os
import shutil
from pathlib import Path

import pytest

from hyperi_ci.common import run_cmd
from tests.git_helpers import commit, init_repo

ACTION = Path(__file__).resolve().parents[2] / ".github/actions/setup-semantic-release"
SCRIPT = ACTION / "first-release-notes.mjs"
TREE_ENV = "HYPERCI_TEST_SEMANTIC_RELEASE_DIR"


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The locked node_modules, from TREE_ENV or a fresh `npm ci`."""
    given = os.environ.get(TREE_ENV)
    if given:
        return Path(given)
    if not shutil.which("npm"):
        pytest.skip("npm is not installed -- the script needs the locked plugins")
    root = tmp_path_factory.mktemp("semantic-release")
    for name in ("package.json", "package-lock.json"):
        shutil.copy(ACTION / name, root / name)
    run_cmd(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"], cwd=root)
    return root


def _render(tree: Path, repo: Path, version: str) -> str:
    script = tree / SCRIPT.name
    shutil.copy(SCRIPT, script)
    shutil.copy(ACTION / "default.releaserc.json", repo / ".releaserc.json")
    url = "https://github.com/hyperi-io/example"
    result = run_cmd(
        ["node", str(script), version, url], cwd=repo, capture=True, check=False
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize(
    ("messages", "expected", "absent"),
    [
        (
            ["feat: first cut", "fix(core): handle empty input", "chore: tidy"],
            [
                "## 0.4.0",
                "### Features",
                "first cut",
                "### Bug Fixes",
                "handle empty input",
            ],
            ["tidy"],
        ),
        (["feat: only commit"], ["## 0.4.0", "only commit"], []),
        (["chore: seed", "docs: readme"], ["## 0.4.0"], ["###", "seed"]),
    ],
    ids=["mixed", "parentless-root", "nothing-releasable"],
)
def test_the_first_release_gets_a_changelog_entry(
    tree: Path,
    tmp_path: Path,
    messages: list[str],
    expected: list[str],
    absent: list[str],
) -> None:
    repo = init_repo(tmp_path / "repo")
    for message in messages:
        commit(repo, message)
    out = _render(tree, repo, "0.4.0")
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert text.startswith("# Changelog\n")
    for fragment in expected:
        assert fragment in text
    for fragment in absent:
        assert fragment not in text
    assert f"from {len(messages)} commit(s)" in out


def test_the_supplement_lands_under_the_heading(tree: Path, tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    notes = repo / ".github/release-notes"
    notes.mkdir(parents=True)
    (notes / "NEXT.md").write_text("Upgrade note for operators.\n", encoding="utf-8")
    commit(repo, "fix: one")
    _render(tree, repo, "1.2.3")
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert text.index("## 1.2.3") < text.index("Upgrade note for operators.")


def test_a_missing_argument_is_refused(tree: Path, tmp_path: Path) -> None:
    script = tree / SCRIPT.name
    shutil.copy(SCRIPT, script)
    result = run_cmd(["node", str(script)], cwd=tmp_path, capture=True, check=False)
    assert result.returncode == 2
