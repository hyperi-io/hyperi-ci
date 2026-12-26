# Project:   HyperI CI
# File:      tests/unit/test_classification_gate_action.py
# Purpose:   Tests for the predict-version classification gate script
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for `.github/actions/predict-version/classification_gate.py`.

Run as a real subprocess in a real git repo, because the script loads
hyperi_ci by path and reads the release tags itself.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from hyperi_ci.common import run_cmd

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (
    REPO_ROOT / ".github" / "actions" / "predict-version" / "classification_gate.py"
)


def _gate(
    workspace: Path, private: bool = False, fork: bool = False, **extra: str
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "REPO_FORK": str(fork).lower(), **extra}
    env["GITHUB_WORKSPACE"] = str(workspace)
    env["REPO_PRIVATE"] = "true" if private else "false"
    env.pop("PYTHONPATH", None)
    env.pop("HYPERCI_CLASSIFICATION", None)
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
        cwd=workspace,
    )


@pytest.fixture
def product_repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    (path / ".hyperi-ci.yaml").write_text("classification: product\n", encoding="utf-8")
    for args in (
        ("init", "-q", "-b", "main"),
        ("config", "user.email", "ci@example.invalid"),
        ("config", "user.name", "CI"),
        ("config", "commit.gpgsign", "false"),
        ("config", "tag.gpgsign", "false"),
        ("commit", "--allow-empty", "-q", "-m", "fix: first"),
    ):
        run_cmd(["git", *args], capture=True, check=True, cwd=path)
    return path


class TestAFork:
    """A synced release commit must release nothing from someone's fork."""

    def test_it_validates_only(self, product_repo: Path) -> None:
        result = _gate(product_repo, fork=True)
        assert result.returncode == 3
        assert "releases nothing" in result.stdout

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
    def test_a_check_that_breaks_still_releases_nothing(
        self, product_repo: Path
    ) -> None:
        (product_repo / ".hyperi-ci.yaml").unlink()
        broken = product_repo / ".hyperi-classification"
        broken.write_text("product", encoding="utf-8")
        broken.chmod(0)
        assert _gate(product_repo, fork=True).returncode == 3
        assert _gate(product_repo).returncode == 0


class TestPrivateProduct:
    def test_first_release_is_refused(self, product_repo: Path) -> None:
        result = _gate(product_repo, private=True)
        assert result.returncode == 1
        assert "first release" in result.stdout

    def test_released_product_publishes(self, product_repo: Path) -> None:
        run_cmd(["git", "tag", "v1.2.0"], capture=True, check=True, cwd=product_repo)
        assert _gate(product_repo, private=True).returncode == 0

    def test_public_product_publishes(self, product_repo: Path) -> None:
        assert _gate(product_repo, private=False).returncode == 0


@pytest.mark.parametrize(
    ("config", "rc"),
    [
        ("release:\n  enabled: false\n", 1),
        ("publish:\n  enabled: false\n", 1),
        ('release:\n  enabled: "off"\n', 1),
        ("release:\n  enabled:\n", 1),
        ("release:\n  enabled: true\n", 0),
        ("release:\n  channel: beta\n", 0),
    ],
    ids=["off", "off-older-spelling", "off-as-text", "empty", "on", "unset"],
)
def test_release_enabled_false_refuses_a_release_run(
    product_repo: Path, config: str, rc: int
) -> None:
    (product_repo / ".hyperi-ci.yaml").write_text(
        f"classification: product\n{config}", encoding="utf-8"
    )
    result = _gate(product_repo)
    assert result.returncode == rc
    assert ("sets release.enabled" in result.stdout) is bool(rc)


def test_a_fork_with_releases_off_still_validates(product_repo: Path) -> None:
    (product_repo / ".hyperi-ci.yaml").write_text(
        "classification: product\nrelease:\n  enabled: false\n", encoding="utf-8"
    )
    assert _gate(product_repo, fork=True).returncode == 3


def test_the_classification_refusal_comes_first(product_repo: Path) -> None:
    (product_repo / ".hyperi-ci.yaml").write_text(
        "classification: product\nrelease:\n  enabled: false\n", encoding="utf-8"
    )
    result = _gate(product_repo, private=True)
    assert result.returncode == 1
    assert "first release" in result.stdout
    assert "release.enabled" not in result.stdout
