# Project:   HyperI CI
# File:      tests/unit/test_runner_mode.py
# Purpose:   Tests for the Plan's runner-mode resolution
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""The runner mode every later job routes by: repo visibility, and forks run free."""

import importlib.util
from pathlib import Path

import pytest

HELPER = (
    Path(__file__).resolve().parents[2]
    / ".github"
    / "actions"
    / "predict-version"
    / "runner_mode.py"
)
_spec = importlib.util.spec_from_file_location("runner_mode_helper", HELPER)
assert _spec and _spec.loader
runner_mode = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner_mode)


def _never() -> str:
    raise AssertionError("the API must not be asked")


@pytest.mark.parametrize(
    ("payload", "api", "mode"),
    [
        pytest.param("public", _never, "free", id="public-payload"),
        pytest.param("private", _never, "self-hosted", id="private-payload"),
        pytest.param("internal", _never, "self-hosted", id="internal-payload"),
        pytest.param("", lambda: "public", "free", id="no-payload-public-api"),
        pytest.param("", lambda: "private", "self-hosted", id="no-payload-private-api"),
        pytest.param("", lambda: "", "self-hosted", id="nothing-readable"),
    ],
)
def test_resolve(payload: str, api, mode: str) -> None:
    got, reason = runner_mode.resolve(payload, api)
    assert got == mode
    assert reason


@pytest.mark.parametrize("payload", ["public", "private", ""])
def test_a_fork_pr_never_runs_self_hosted(payload: str) -> None:
    got, reason = runner_mode.resolve(payload, _never, fork_pr=True)
    assert (got, "fork" in reason) == ("free", True)


@pytest.mark.parametrize(
    ("visibility", "fork", "owner", "runners", "line"),
    [
        ("private", "", "hyperi-io", "", "runner-mode=self-hosted\n"),
        ("private", "true", "hyperi-io", "", "runner-mode=free\n"),
        ("private", "", "", "", "runner-mode=self-hosted\n"),
        ("private", "", "acme", "", "runner-mode=free\n"),
        ("private", "", "acme", "{}", "runner-mode=self-hosted\n"),
    ],
    ids=[
        "private",
        "fork-pr",
        "owner-unknown",
        "another-org-no-map",
        "another-org-own-map",
    ],
)
def test_an_explicit_mode_no_longer_moves_the_pool(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    visibility: str,
    fork: str,
    owner: str,
    runners: str,
    line: str,
) -> None:
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("RUNNER_MODE", "free")
    monkeypatch.setenv("REPO_VISIBILITY", visibility)
    monkeypatch.setenv("FORK_PR", fork)
    monkeypatch.setenv("GITHUB_REPOSITORY_OWNER", owner)
    monkeypatch.setenv("RUNNERS", runners)
    runner_mode.run()
    assert out.read_text(encoding="utf-8") == line
