# Project:   HyperI CI
# File:      tests/unit/test_dco.py
# Purpose:   DCO sign-off check over real git commits
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""The DCO check reads each commit's author and Signed-off-by trailers from git."""

import json
from pathlib import Path

import pytest

from hyperi_ci.config import load_config
from hyperi_ci.quality import dco
from tests.git_helpers import commit, git, init_repo

AUTHOR = "t <t@t.io>"


@pytest.mark.parametrize(
    ("message", "missing"),
    [
        pytest.param(f"fix: x\n\nSigned-off-by: {AUTHOR}", False, id="signed"),
        pytest.param("fix: x", True, id="unsigned"),
        pytest.param("fix: x\n\nSigned-off-by: o <o@o.io>", True, id="someone-else"),
        pytest.param(
            f"fix: x\n\nSigned-off-by: o <o@o.io>\nSigned-off-by: {AUTHOR}",
            False,
            id="author-among-several",
        ),
        pytest.param("fix: x\n\nSigned-off-by: t <T@t.io>", True, id="email-differs"),
        pytest.param(
            f"fix: x\n\nsays Signed-off-by: {AUTHOR} inline", True, id="not-a-trailer"
        ),
    ],
)
def test_unsigned(tmp_path: Path, message: str, missing: bool) -> None:
    repo = init_repo(tmp_path / "repo")
    base = commit(repo, "chore: base")
    sha = commit(repo, message)
    expected = [(sha, AUTHOR)] if missing else []
    assert dco.unsigned(f"{base}..HEAD", repo) == expected


@pytest.mark.parametrize(
    ("name", "email", "skipped"),
    [
        pytest.param(
            "renovate[bot]",
            "29139614+renovate[bot]@users.noreply.github.com",
            True,
            id="renovate",
        ),
        pytest.param(
            "dependabot[bot]",
            "49699333+dependabot[bot]@users.noreply.github.com",
            True,
            id="dependabot",
        ),
        pytest.param("evil[bot]", "evil[bot]@example.com", False, id="lookalike"),
        pytest.param(
            "someone", "123+someone@users.noreply.github.com", False, id="person"
        ),
    ],
)
def test_github_app_commits_are_skipped(
    tmp_path: Path, name: str, email: str, skipped: bool
) -> None:
    repo = init_repo(tmp_path / "repo")
    base = commit(repo, "chore: base")
    author = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email}
    sha = commit(repo, "fix(deps): bump x", env=author)
    expected = [] if skipped else [(sha, f"{name} <{email}>")]
    assert dco.unsigned(f"{base}..HEAD", repo) == expected


def test_merge_commits_are_skipped(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo", branch="main")
    base = commit(repo, "chore: base")
    git(repo, "checkout", "-q", "-b", "topic")
    commit(repo, f"fix: x\n\nSigned-off-by: {AUTHOR}")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge topic", "topic")
    assert dco.unsigned(f"{base}..HEAD", repo) == []


def _pr_event(tmp_path: Path, base: str) -> Path:
    payload = tmp_path / "event.json"
    payload.write_text(
        json.dumps({"pull_request": {"base": {"sha": base}}}), encoding="utf-8"
    )
    return payload


@pytest.mark.parametrize(
    ("classification", "event", "mode", "signed", "rc", "shown"),
    [
        pytest.param("oss", "pull_request", None, True, 0, "signed off", id="signed"),
        pytest.param(
            "oss",
            "pull_request",
            None,
            False,
            1,
            "rebase --signoff",
            id="unsigned-fails",
        ),
        pytest.param(
            "oss", "pull_request", "warn", False, 0, "rebase --signoff", id="warn"
        ),
        pytest.param(
            "oss", "pull_request", "disabled", False, 0, "disabled", id="disabled"
        ),
        pytest.param("oss", "push", None, False, 0, "pull requests only", id="push"),
        pytest.param(
            "product", "pull_request", None, False, 0, "not required", id="product"
        ),
        pytest.param("fork", "pull_request", None, False, 0, "not required", id="fork"),
        pytest.param(
            None, "pull_request", None, False, 0, "not required", id="undeclared"
        ),
    ],
)
def test_run(  # noqa: PLR0913
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    classification: str | None,
    event: str,
    mode: str | None,
    signed: bool,
    rc: int,
    shown: str,
) -> None:
    repo = init_repo(tmp_path / "repo")
    if classification:
        (repo / ".hyperi-classification").write_text(
            f"{classification}\n", encoding="utf-8"
        )
    if mode:
        (repo / ".hyperi-ci.yaml").write_text(
            f"quality:\n  dco: {mode}\n", encoding="utf-8"
        )
    git(repo, "add", ".")
    git(repo, "commit", "-q", "--allow-empty", "-m", "chore: base")
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, f"fix: x\n\nSigned-off-by: {AUTHOR}" if signed else "fix: x")
    monkeypatch.chdir(repo)
    monkeypatch.delenv("HYPERCI_CLASSIFICATION", raising=False)
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(_pr_event(tmp_path, base)))
    lines: list[str] = []
    for name in ("info", "success", "warn", "error"):
        monkeypatch.setattr(dco, name, lines.append)

    assert dco.run(load_config(reload=True, project_dir=repo), root=repo) == rc
    assert shown in "\n".join(lines)
