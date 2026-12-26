# Project:   HyperI CI
# File:      tests/unit/test_install_test_tools.py
# Purpose:   Tests for scripts/install-test-tools.py's $GITHUB_PATH handling
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import importlib.util
from pathlib import Path

import pytest

from tests.conftest import unexpected_skip

_SPEC = importlib.util.spec_from_file_location(
    "install_test_tools",
    Path(__file__).resolve().parents[2] / "scripts" / "install-test-tools.py",
)
assert _SPEC is not None and _SPEC.loader is not None
itt = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(itt)


def test_only_cache_installs_reach_github_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(itt.sys, "platform", "linux")
    cache = tmp_path / "cache"
    installed = cache / "native-tools" / "alint" / "v1-amd64-0123456789ab"
    found = {"lychee": "/usr/bin/lychee", "alint": str(installed / "alint")}
    github_path = tmp_path / "github_path"
    monkeypatch.setenv("GITHUB_PATH", str(github_path))
    monkeypatch.setattr(itt, "install_root", lambda: cache / "native-tools")
    monkeypatch.setattr(itt, "ci_binary", found.get)

    assert itt.main() == 0
    assert github_path.read_text(encoding="utf-8") == f"{installed}\n"


def test_nothing_installed_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(itt.sys, "platform", "linux")
    github_path = tmp_path / "github_path"
    monkeypatch.setenv("GITHUB_PATH", str(github_path))
    monkeypatch.setattr(itt, "install_root", lambda: tmp_path / "native-tools")
    monkeypatch.setattr(itt, "ci_binary", lambda name: f"/usr/bin/{name}")

    assert itt.main() == 0
    assert not github_path.exists()


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        ({}, 1),
        ({"alint": "/usr/bin/alint"}, 1),
        # alint is an advisory, so losing it only skips its tests.
        ({"lychee": "/usr/bin/lychee"}, 0),
    ],
    ids=["neither", "no-lychee", "no-alint"],
)
def test_only_a_required_tool_fails_the_step(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    found: dict[str, str],
    expected: int,
) -> None:
    monkeypatch.setattr(itt.sys, "platform", "linux")
    monkeypatch.delenv("GITHUB_PATH", raising=False)
    monkeypatch.setattr(itt, "install_root", lambda: tmp_path / "native-tools")
    monkeypatch.setattr(itt, "ci_binary", found.get)
    assert itt.main() == expected


@pytest.mark.parametrize("installs", [True, False])
def test_macos_installs_helm_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, installs: bool
) -> None:
    asked: list[str] = []

    def _release(name: str, bin_dir: Path) -> Path | None:
        asked.append(name)
        return bin_dir / name if installs else None

    github_path = tmp_path / "github_path"
    monkeypatch.setenv("GITHUB_PATH", str(github_path))
    monkeypatch.setattr(itt.sys, "platform", "darwin")
    monkeypatch.setattr(itt, "install_root", lambda: tmp_path / "native-tools")
    monkeypatch.setattr(itt, "install_os_release", _release)
    monkeypatch.setattr(
        itt, "ci_binary", lambda name: pytest.fail(f"asked for a Linux {name}")
    )

    assert itt.main() == (0 if installs else 1)
    assert asked == ["helm"]
    assert github_path.exists() is installs


@pytest.mark.parametrize(
    ("platform", "reason", "unexpected"),
    [
        ("darwin", "Skipped: helm not on PATH", True),
        ("darwin", "Skipped: gofmt not installed", True),
        ("darwin", "Skipped: kubeconform not installed", False),
        ("darwin", "Skipped: dist/ binaries are Linux-only", False),
        ("darwin", "Skipped: needs ldd and dpkg", False),
        ("linux", "Skipped: kubeconform not installed", True),
        ("linux", "Skipped: dist/ binaries are Linux-only", True),
        ("linux", "Skipped: the build matrix is checked by its env below", False),
        ("win32", "Skipped: helm not on PATH", True),
    ],
)
def test_only_an_avoidable_skip_is_warned_about(
    platform: str, reason: str, unexpected: bool
) -> None:
    assert unexpected_skip(reason, platform) is unexpected
