# Project:   HyperI CI
# File:      tests/unit/test_rust_kani.py
# Purpose:   The Kani stage: when it proves, what it runs, what fails it
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import subprocess
from pathlib import Path
from typing import Any

import pytest

from hyperi_ci.config import CIConfig
from hyperi_ci.dispatch import stage_kani
from hyperi_ci.languages.rust import kani

MODULE = "hyperi_ci.languages.rust.kani"


def _config(mode: str | None = None) -> CIConfig:
    rust = {} if mode is None else {"kani": mode}
    return CIConfig(_raw={"quality": {"rust": rust}})


class _Cargo:
    """Stands in for run_cmd, answering `cargo kani` with ``rc``."""

    def __init__(self, rc: int = 0) -> None:
        self.rc = rc
        self.ran: list[list[str]] = []

    def __call__(self, cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        self.ran.append(cmd)
        return subprocess.CompletedProcess(cmd, self.rc, "", "")


@pytest.fixture
def cargo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> _Cargo:
    monkeypatch.chdir(tmp_path)
    fake = _Cargo()
    monkeypatch.setattr(f"{MODULE}.run_cmd", fake)
    monkeypatch.setattr(f"{MODULE}.uses_kani", lambda _root: True)
    monkeypatch.setattr(f"{MODULE}._install_driver", lambda _pin: True)
    monkeypatch.setattr(f"{MODULE}._setup_bundle", lambda _pin: True)
    monkeypatch.delenv("HYPERCI_KANI_COMPILE_ONLY", raising=False)
    (tmp_path / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
    return fake


@pytest.mark.parametrize(
    ("mode", "harness", "cargo_rc", "rc", "ran"),
    [
        pytest.param(None, True, 0, 0, [["cargo", "kani"]], id="proved"),
        pytest.param(None, True, 10, 10, [["cargo", "kani"]], id="blocking-fail"),
        pytest.param("warn", True, 10, 0, [["cargo", "kani"]], id="warn-fail"),
        pytest.param("disabled", True, 0, 0, [], id="disabled"),
        pytest.param(None, False, 0, 0, [], id="no-harness"),
    ],
)
def test_what_the_stage_runs_and_returns(
    monkeypatch: pytest.MonkeyPatch,
    cargo: _Cargo,
    mode: str | None,
    harness: bool,
    cargo_rc: int,
    rc: int,
    ran: list[list[str]],
) -> None:
    cargo.rc = cargo_rc
    monkeypatch.setattr(f"{MODULE}.uses_kani", lambda _root: harness)
    assert kani.run(_config(mode)) == rc
    assert cargo.ran == ran


_MEMBER = {"a/Cargo.toml": "[package]\n"}


def _flags(table: str, flag: str) -> dict[str, str]:
    """Return a workspace with a proof under ``tests/`` and one Kani flag."""
    manifest = f"[workspace]\n[package]\n[{table}]\nflags = {{ {flag} }}\n"
    return {"Cargo.toml": manifest, "tests/k.rs": "#[kani::proof]"}


@pytest.mark.parametrize(
    ("files", "args"),
    [
        ({"src/lib.rs": "#[kani::proof]"}, []),
        ({"tests/k.rs": "#[kani::proof]"}, ["--tests"]),
        ({"tests/i.rs": "#[test]"}, []),
        ({"Cargo.toml": "[package]\n[workspace]\n"}, ["--workspace"]),
        # The manifest's own flags go on the same command.
        (_flags("workspace.metadata.kani", 'package = "a"'), ["--tests"]),
        (_flags("package.metadata.kani", "workspace = true"), ["--tests"]),
        (_flags("kani", "tests = true"), ["--workspace"]),
        # Kani takes an `exclude` only beside `--workspace`.
        (
            _flags("workspace.metadata.kani", 'exclude = ["a"]'),
            ["--workspace", "--tests"],
        ),
        ({"Cargo.toml": '[workspace]\nmetadata.kani = "x"\n'}, ["--workspace"]),
        (
            {
                "Cargo.toml": '[workspace]\nmembers = ["a", "b"]\ndefault-members = ["b"]\n',
                "b/Cargo.toml": "[package]\n",
                "a/tests/k.rs": "#[kani::proof]",
                **_MEMBER,
            },
            ["--workspace", "--tests"],
        ),
    ],
)
def test_the_command_reaches_every_harness(
    cargo: _Cargo, tmp_path: Path, files: dict[str, str], args: list[str]
) -> None:
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert kani.run(_config()) == 0
    assert cargo.ran == [["cargo", "kani", *args]]


@pytest.mark.parametrize(
    ("value", "compiles"), [("true", True), ("false", False), ("", False)]
)
def test_a_pull_request_compiles_the_harnesses_and_proves_none(
    monkeypatch: pytest.MonkeyPatch, cargo: _Cargo, value: str, compiles: bool
) -> None:
    monkeypatch.setenv("HYPERCI_KANI_COMPILE_ONLY", value)
    cargo.rc = 101
    assert kani.run(_config()) == 101
    assert cargo.ran == [["cargo", "kani", *(["--only-codegen"] if compiles else [])]]


@pytest.mark.parametrize("step", ["_install_driver", "_setup_bundle"])
def test_a_failed_install_fails_before_proving(
    monkeypatch: pytest.MonkeyPatch, cargo: _Cargo, step: str
) -> None:
    monkeypatch.setattr(f"{MODULE}.{step}", lambda _pin: False)
    assert kani.run(_config()) == 1
    assert cargo.ran == []


@pytest.mark.parametrize(
    ("platform", "arch", "fetched", "expected"),
    [
        pytest.param("darwin", "arm64", True, False, id="not-linux"),
        pytest.param("linux", None, True, False, id="unknown-cpu"),
        pytest.param("linux", "amd64", False, False, id="digest-mismatch"),
        pytest.param("linux", "amd64", True, True, id="checked"),
    ],
)
def test_the_bundle_is_checked_before_setup(
    monkeypatch: pytest.MonkeyPatch,
    cargo: _Cargo,
    platform: str,
    arch: str | None,
    fetched: bool,
    expected: bool,
) -> None:
    monkeypatch.undo()
    monkeypatch.setattr(f"{MODULE}.run_cmd", cargo)
    monkeypatch.setattr(f"{MODULE}.sys.platform", platform)
    monkeypatch.setattr(f"{MODULE}.machine_arch", lambda: arch)
    urls: list[str] = []

    def fetch(_name: str, url: str, expected_sha: str, _dest: Path) -> bool:
        urls.append(url)
        assert len(expected_sha) == 64
        return fetched

    monkeypatch.setattr(f"{MODULE}.fetch_verified", fetch)
    assert kani._setup_bundle("0.68.0") is expected
    setup_ran = [c for c in cargo.ran if c[:3] == ["cargo", "kani", "setup"]]
    assert bool(setup_ran) is expected
    if expected:
        assert urls == [
            "https://github.com/model-checking/kani/releases/download/kani-0.68.0/"
            "kani-0.68.0-x86_64-unknown-linux-gnu.tar.gz"
        ]
        assert setup_ran[0][3] == "--use-local-bundle"


def test_the_stage_refuses_other_languages() -> None:
    assert stage_kani("python", _config()) == 1
