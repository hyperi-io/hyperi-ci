# Project:   HyperI CI
# File:      tests/unit/test_beta_clippy.py
# Purpose:   Tests for the opt-in clippy pass on beta Rust
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for ``quality.rust.clippy_beta``: which runs take it, and at what mode."""

import os
from pathlib import Path

import pytest

from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import beta_clippy
from hyperi_ci.languages.rust import quality as rust_quality

_NIGHTLY_ON_FREE = {
    "GITHUB_EVENT_NAME": "schedule",
    "HYPERCI_RUNNER_MODE": "free",
    "RUNNER_ENVIRONMENT": "github-hosted",
    "HYPERCI_RUNNER_LABEL": "ubuntu-24.04",
}


def _config(**rust: str) -> CIConfig:
    return CIConfig(_raw={"quality": {"rust": rust}})


@pytest.fixture
def rustup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put a rustup on PATH that logs its arguments, and set a nightly free run."""
    log = tmp_path / "rustup.log"
    binary = tmp_path / "bin" / "rustup"
    binary.parent.mkdir()
    binary.write_text(
        f'#!/bin/sh\necho "$@" >> {log}\nexit "${{RUSTUP_EXIT:-0}}"\n',
        encoding="utf-8",
    )
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", f"{binary.parent}{os.pathsep}{os.environ['PATH']}")
    for name, value in _NIGHTLY_ON_FREE.items():
        monkeypatch.setenv(name, value)
    return log


@pytest.mark.parametrize(
    ("mode", "env", "expected"),
    [
        pytest.param("warn", {}, True, id="nightly-on-free"),
        pytest.param("blocking", {}, True, id="blocking-runs-too"),
        pytest.param(
            "warn", {"HYPERCI_RUNNER_LABEL": "ubuntu-26.04-arm"}, True, id="arm64"
        ),
        pytest.param(None, {}, False, id="off-by-default"),
        pytest.param("disabled", {}, False, id="disabled"),
        pytest.param("wran", {}, False, id="typo-stays-off"),
        pytest.param(
            "warn", {"HYPERCI_QUALITY_SKIP": "clippy_beta"}, False, id="skipped"
        ),
        pytest.param(
            "warn", {"GITHUB_EVENT_NAME": "pull_request"}, False, id="pull-request"
        ),
        pytest.param("warn", {"GITHUB_EVENT_NAME": "push"}, False, id="push"),
        pytest.param("warn", {"GITHUB_EVENT_NAME": ""}, False, id="local"),
        pytest.param(
            "warn", {"HYPERCI_RUNNER_MODE": "self-hosted"}, False, id="private-repo"
        ),
        pytest.param(
            "warn", {"RUNNER_ENVIRONMENT": "self-hosted"}, False, id="self-hosted"
        ),
        pytest.param(
            "warn", {"HYPERCI_RUNNER_LABEL": "namespace-profile-x"}, False, id="paid"
        ),
        pytest.param(
            "warn",
            {"HYPERCI_RUNNER_LABEL": "ubuntu-24.04-8core"},
            False,
            id="larger-runner",
        ),
        pytest.param(
            "warn", {"HYPERCI_RUNNER_LABEL": ""}, False, id="label-not-passed"
        ),
    ],
)
def test_only_an_opted_in_nightly_on_a_free_runner_is_ready(
    rustup: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str | None,
    env: dict[str, str],
    expected: bool,
) -> None:
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    config = _config() if mode is None else _config(clippy_beta=mode)
    assert beta_clippy.ready(config) is expected
    assert rustup.exists() is expected


def test_it_installs_beta_clippy(rustup: Path) -> None:
    assert beta_clippy.ready(_config(clippy_beta="warn"))
    assert rustup.read_text(encoding="utf-8") == (
        "toolchain install beta --profile minimal --component clippy --no-self-update\n"
    )


def test_a_failed_install_is_not_ready(
    rustup: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RUSTUP_EXIT", "1")
    assert not beta_clippy.ready(_config(clippy_beta="warn"))


@pytest.mark.parametrize("strict", ["", "true"])
def test_the_beta_pass_warns_and_never_fails_the_stage(
    rustup: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, strict: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HYPERCI_QUALITY_STRICT", strict)
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "x"\nversion = "0.1.0"\nedition = "2024"\n', encoding="utf-8"
    )
    seen: dict[str, tuple[list[str], str]] = {}

    def gate(name: str, cmd: list[str], mode: str, **_kw: object) -> bool:
        seen[name] = (cmd, mode)
        return not name.startswith("beta")

    monkeypatch.setattr(rust_quality, "run_gate_tool", gate)
    for check in ("_run_feature_matrix", "_run_feature_matrix_tests", "_run_rustdoc"):
        monkeypatch.setattr(rust_quality, check, lambda *_a, **_k: True)
    monkeypatch.setattr(rust_quality.osv_scanner, "run", lambda *_a, **_k: True)
    monkeypatch.setattr(rust_quality.licenses, "run_gate", lambda *_a: True)
    api_checks = iter([1, 0])
    monkeypatch.setattr(
        rust_quality.semver_checks, "run_strict", lambda _c: next(api_checks)
    )

    config = _config(clippy_beta="warn", package="disabled", cargo_lock="disabled")
    assert rust_quality.run(config) == 1, "an API break fails the stage"
    assert rust_quality.run(config) == 0
    stable, mode = seen["clippy src (all)"]
    assert (stable[:2], mode) == (["cargo", "clippy"], "blocking")
    beta, mode = seen["beta clippy src (all)"]
    assert (beta, mode) == (["cargo", "+beta", *stable[1:]], "warn")
    assert seen["beta clippy tests (all)"][1] == "warn"
