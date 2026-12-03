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


def _gate(workspace: Path, private: bool) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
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
