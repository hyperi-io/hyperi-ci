# Project:   HyperI CI
# File:      tests/unit/test_rust_test.py
# Purpose:   Tests for Rust test-runner resolution (nextest vs cargo test)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import os
import subprocess
from contextlib import nullcontext
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from hyperi_ci import static_libs
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust.test import (
    CLIPPY_IN_TEST_ENV,
    _build_test_cmd,
    _env_set,
    _has_doctests,
    _has_nextest,
    _note_coverage_runner,
    _resolve_runner,
    _run_coverage,
    _static_link_env,
    run,
)

MODULE = "hyperi_ci.languages.rust.test"


def _make_config(nextest: Any = None, **rest: Any) -> CIConfig:
    rust: dict[str, Any] = dict(rest)
    if nextest is not None:
        rust["nextest"] = nextest
    return CIConfig(_raw={"test": {"rust": rust}})


@pytest.fixture
def _no_nextest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(f"{MODULE}._has_nextest", lambda: False)


@pytest.fixture
def _have_nextest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(f"{MODULE}._has_nextest", lambda: True)


@pytest.mark.parametrize(
    ("on_path", "in_cargo_home", "expected"),
    [
        pytest.param(True, False, True, id="on_path"),
        pytest.param(False, True, True, id="cargo_home_off_path"),
        pytest.param(False, False, False, id="absent"),
    ],
)
def test_nextest_is_found_where_cargo_looks(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    on_path: bool,
    in_cargo_home: bool,
    expected: bool,
) -> None:
    monkeypatch.setattr(
        f"{MODULE}.shutil.which", lambda name: "/usr/bin/x" if on_path else None
    )
    monkeypatch.setenv("CARGO_HOME", str(tmp_path))
    if in_cargo_home:
        (tmp_path / "bin").mkdir()
        (tmp_path / "bin" / "cargo-nextest").write_text("")
    assert _has_nextest() is expected


class TestRunnerResolution:
    """Which runner is chosen, and whether the choice is announced."""

    @pytest.mark.usefixtures("_have_nextest")
    def test_auto_takes_nextest_when_present(self) -> None:
        assert _resolve_runner(_make_config()) == "nextest"

    @pytest.mark.usefixtures("_no_nextest")
    def test_auto_degrades_to_cargo_when_absent(self) -> None:
        assert _resolve_runner(_make_config()) == "cargo"

    @pytest.mark.usefixtures("_have_nextest")
    def test_false_pins_cargo_even_with_nextest_installed(self) -> None:
        assert _resolve_runner(_make_config(nextest=False)) == "cargo"

    @pytest.mark.usefixtures("_have_nextest")
    def test_true_uses_nextest(self) -> None:
        assert _resolve_runner(_make_config(nextest=True)) == "nextest"

    @pytest.mark.usefixtures("_no_nextest")
    def test_true_refuses_to_degrade(self) -> None:
        """A repo that requires nextest fails rather than testing something else."""
        assert _resolve_runner(_make_config(nextest=True)) is None

    @pytest.mark.usefixtures("_no_nextest")
    def test_unknown_value_falls_back_to_auto(self) -> None:
        """A typo must not silently become `true` and turn the stage red."""
        assert _resolve_runner(_make_config(nextest="yes-please")) == "cargo"


class TestDegradationIsLoud:
    """The whole point: a silent swap is indistinguishable from a real run."""

    @pytest.mark.usefixtures("_no_nextest")
    def test_annotation_emitted_in_ci(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr("hyperi_ci.common.is_github_actions", lambda: True)
        _resolve_runner(_make_config())
        out = capsys.readouterr().out
        assert "::warning title=hyperi-ci test runner degraded::" in out
        assert "cargo-nextest not found" in out
        # One line: a newline would end the workflow command early and the
        # remainder would be parsed as another one.
        assert "\n" not in out.split("::warning", 1)[1].rstrip("\n")

    @pytest.mark.usefixtures("_no_nextest")
    def test_no_annotation_outside_ci(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr("hyperi_ci.common.is_github_actions", lambda: False)
        _resolve_runner(_make_config())
        assert "::warning" not in capsys.readouterr().out

    @pytest.mark.usefixtures("_have_nextest")
    def test_no_annotation_when_nothing_degraded(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr("hyperi_ci.common.is_github_actions", lambda: True)
        _resolve_runner(_make_config())
        assert "::warning" not in capsys.readouterr().out

    @pytest.mark.usefixtures("_no_nextest")
    def test_deliberate_cargo_choice_is_not_a_warning(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr("hyperi_ci.common.is_github_actions", lambda: True)
        _resolve_runner(_make_config(nextest=False))
        assert "::warning" not in capsys.readouterr().out


class TestStageFailsClosed:
    """`nextest: true` with no nextest is a failed stage, not a green one."""

    @pytest.mark.usefixtures("_no_nextest")
    def test_run_returns_nonzero(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def _never(*args: object, **kwargs: object) -> None:
            raise AssertionError("no test command should run")

        monkeypatch.setattr(f"{MODULE}.run_cmd", _never)
        monkeypatch.setattr(f"{MODULE}.stream_cmd", _never)
        assert run(_make_config(nextest=True)) == 1


class TestRdkafkaLinksTheStaticPrefix:
    """Tests that build rdkafka-sys link the release build's prefix on Linux."""

    _TRIPLE = "x86_64-unknown-linux-gnu"
    _PREFIX = Path("/p")
    _RDKAFKA = '[[package]]\nname = "rdkafka-sys"\n'
    _LINKED = {
        "PKG_CONFIG_PATH": "/p/lib/pkgconfig",
        "RDKAFKA_STATIC": "1",
        "OPENSSL_STATIC": "1",
        "OPENSSL_DIR": "/p",
    }

    def _setup(
        self,
        monkeypatch: pytest.MonkeyPatch,
        root: Path,
        *,
        lock: str | None,
        triple: str | None,
        fetched: bool,
        generated: str | None = None,
    ) -> list[list[str]]:
        """Stage a checkout. ``generated`` is what ``cargo generate-lockfile`` writes."""
        (root / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
        if lock is not None:
            (root / "Cargo.lock").write_text(lock, encoding="utf-8")
        cargo_calls: list[list[str]] = []

        def _cargo(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
            cargo_calls.append(cmd)
            if generated is None:
                return subprocess.CompletedProcess(cmd, 101, "", "no registry")
            (root / "Cargo.lock").write_text(generated, encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(f"{MODULE}.run_cmd", _cargo)
        monkeypatch.setattr(static_libs, "target_triple", lambda: triple)
        prefix = self._PREFIX if fetched else None
        monkeypatch.setattr(static_libs, "fetch", lambda _t: prefix)
        monkeypatch.delenv("PKG_CONFIG_PATH", raising=False)
        return cargo_calls

    @pytest.mark.parametrize(
        ("lock", "generated", "triple", "fetched", "want"),
        [
            pytest.param(_RDKAFKA, None, _TRIPLE, True, _LINKED, id="linux-rdkafka"),
            pytest.param(_RDKAFKA, None, None, True, {}, id="not-linux"),
            pytest.param(
                'name = "rdkafka"\n', None, _TRIPLE, True, {}, id="no-rdkafka-sys"
            ),
            pytest.param(
                None, _RDKAFKA, _TRIPLE, True, _LINKED, id="ignored-lock-generated"
            ),
            pytest.param(
                None, 'name = "serde"\n', _TRIPLE, True, {}, id="generated-no-rdkafka"
            ),
            pytest.param(None, None, _TRIPLE, True, {}, id="generate-fails"),
            pytest.param(None, None, None, True, {}, id="not-linux-no-lock"),
            pytest.param(_RDKAFKA, None, _TRIPLE, False, None, id="no-prefix"),
        ],
    )
    def test_the_link_env(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        lock: str | None,
        generated: str | None,
        triple: str | None,
        fetched: bool,
        want: dict[str, str] | None,
    ) -> None:
        cargo_calls = self._setup(
            monkeypatch,
            tmp_path,
            lock=lock,
            triple=triple,
            fetched=fetched,
            generated=generated,
        )
        assert _static_link_env(tmp_path) == want
        lock_needed = lock is None and triple is not None
        assert cargo_calls == ([["cargo", "generate-lockfile"]] if lock_needed else [])

    @pytest.mark.usefixtures("_have_nextest")
    def test_a_missing_prefix_fails_before_any_test_runs(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        def _never(*args: object, **kwargs: object) -> None:
            raise AssertionError("no test command should run")

        self._setup(
            monkeypatch,
            tmp_path,
            lock='name = "rdkafka-sys"\n',
            triple=self._TRIPLE,
            fetched=False,
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(f"{MODULE}.run_cmd", _never)
        monkeypatch.setattr(f"{MODULE}.stream_cmd", _never)
        assert run(_make_config()) == 1

    @pytest.mark.parametrize("raises", [False, True], ids=["returns", "raises"])
    def test_env_set_restores_what_was_there(
        self, monkeypatch: pytest.MonkeyPatch, raises: bool
    ) -> None:
        monkeypatch.setenv("PKG_CONFIG_PATH", "/usr/lib/pkgconfig")
        monkeypatch.delenv("RDKAFKA_STATIC", raising=False)
        updates = {"PKG_CONFIG_PATH": "/p/lib/pkgconfig", "RDKAFKA_STATIC": "1"}
        with pytest.raises(RuntimeError) if raises else nullcontext():
            with _env_set(updates):
                assert os.environ["PKG_CONFIG_PATH"] == "/p/lib/pkgconfig"
                assert os.environ["RDKAFKA_STATIC"] == "1"
                if raises:
                    raise RuntimeError("test body failed")
        assert os.environ["PKG_CONFIG_PATH"] == "/usr/lib/pkgconfig"
        assert "RDKAFKA_STATIC" not in os.environ


class TestNonLinuxLegLintsFirst:
    """Quality lints on Linux, so a Windows or macOS Test leg runs clippy itself."""

    @pytest.mark.parametrize(
        ("flag", "mode", "clippy_passes", "linted", "rc"),
        [
            pytest.param("true", None, False, True, 1, id="os-leg-clippy-fails"),
            pytest.param("true", None, True, True, 1, id="os-leg-clippy-passes"),
            pytest.param("", None, False, False, 1, id="linux-leg-no-lint"),
            pytest.param(None, None, False, False, 1, id="unset-no-lint"),
            # rc 0 shows no test ran: nextest: true with no nextest would fail.
            pytest.param("true", "clippy", True, True, 0, id="clippy-mode-no-tests"),
            pytest.param("true", "clippy", False, True, 1, id="clippy-mode-fails"),
            pytest.param(None, "clippy", True, True, 0, id="clippy-mode-lints-alone"),
            pytest.param("true", "test", True, True, 1, id="test-mode-runs-tests"),
        ],
    )
    @pytest.mark.usefixtures("_no_nextest")
    def test_clippy_runs_only_when_the_workflow_asks(
        self,
        monkeypatch: pytest.MonkeyPatch,
        flag: str | None,
        mode: str | None,
        clippy_passes: bool,
        linted: bool,
        rc: int,
    ) -> None:
        calls: list[str] = []

        def _clippy(*_args: object) -> bool:
            calls.append("clippy")
            return clippy_passes

        if flag is None:
            monkeypatch.delenv(CLIPPY_IN_TEST_ENV, raising=False)
        else:
            monkeypatch.setenv(CLIPPY_IN_TEST_ENV, flag)
        monkeypatch.setattr(f"{MODULE}.run_clippy", _clippy)
        extra_env = {"RUST_TEST_MODE": mode} if mode else None
        # nextest: true with no nextest fails right after the lint, so no test runs.
        assert run(_make_config(nextest=True), extra_env=extra_env) == rc
        assert calls == (["clippy"] if linted else [])


class TestCoverageOverridesTheRunner:
    """Coverage tools drive cargo's harness, so they undo a nextest resolution."""

    def test_silent_when_cargo_was_already_the_runner(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said: list[str] = []
        monkeypatch.setattr(f"{MODULE}.warn", said.append)
        _note_coverage_runner("cargo", "cargo-tarpaulin")
        assert said == []

    def test_names_the_tool_and_the_divergence(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said: list[str] = []
        monkeypatch.setattr(f"{MODULE}.warn", said.append)
        _note_coverage_runner("nextest", "cargo-tarpaulin")
        assert len(said) == 1
        assert "cargo-tarpaulin" in said[0]
        assert "not nextest" in said[0]


class TestCommandConstruction:
    """The resolved runner, not the host, decides the command."""

    def test_nextest_command(self) -> None:
        assert _build_test_cmd("default", runner="nextest")[:3] == [
            "cargo",
            "nextest",
            "run",
        ]

    def test_cargo_command(self) -> None:
        assert _build_test_cmd("default", runner="cargo")[:2] == ["cargo", "test"]

    def test_all_features(self) -> None:
        assert "--all-features" in _build_test_cmd("all", runner="nextest")

    def test_named_features(self) -> None:
        cmd = _build_test_cmd("kafka|tls", runner="cargo")
        assert cmd[-2:] == ["--features", "kafka|tls"]

    @pytest.mark.parametrize("tier", ["integration", "e2e"])
    def test_serial_flag_matches_the_runner(self, tier: str) -> None:
        """The two spell single-threaded differently; the wrong spelling is a hang
        or a parse error, not a slow run."""
        assert _build_test_cmd("default", rust_tier=tier, runner="nextest")[-2:] == [
            "--jobs",
            "1",
        ]
        assert _build_test_cmd("default", rust_tier=tier, runner="cargo")[-2:] == [
            "--",
            "--test-threads=1",
        ]

    def test_unit_tier_is_lib_only(self) -> None:
        cmd = _build_test_cmd("default", rust_tier="unit", runner="nextest")
        assert cmd[-1] == "--lib"


class TestCoverageKeepsTheResolvedRunner:
    """llvm-cov was chosen over tarpaulin BECAUSE it composes with nextest.
    If the composition is not wired, the choice bought nothing (issue #140)."""

    @staticmethod
    def _capture(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> list[list[str]]:
        calls: list[list[str]] = []
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(
            f"{MODULE}.shutil.which",
            lambda tool: None if tool == "cargo-tarpaulin" else "/usr/bin/x",
        )
        monkeypatch.setattr(
            f"{MODULE}.stream_cmd",
            lambda cmd, *a, **k: calls.append(cmd) or (0, ""),
        )
        monkeypatch.setattr(
            f"{MODULE}.run_cmd", lambda *a, **k: MagicMock(returncode=0)
        )
        monkeypatch.setattr(f"{MODULE}.announce_tier", lambda *_a: None)
        return calls

    def test_nextest_is_composed_not_replaced(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
    ) -> None:
        calls = self._capture(monkeypatch, tmp_path)
        _run_coverage("default", runner="nextest")
        assert calls[0][:3] == ["cargo", "llvm-cov", "nextest"]

    def test_cargo_runner_does_not_get_a_nextest_arg(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
    ) -> None:
        calls = self._capture(monkeypatch, tmp_path)
        _run_coverage("default", runner="cargo")
        assert "nextest" not in calls[0]

    def test_llvm_cov_no_longer_warns_about_a_divergence_it_does_not_cause(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said: list[str] = []
        monkeypatch.setattr(f"{MODULE}.warn", said.append)
        _note_coverage_runner("nextest", "cargo-llvm-cov")
        assert said == []

    def test_tarpaulin_still_warns_because_it_still_swaps_the_harness(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said: list[str] = []
        monkeypatch.setattr(f"{MODULE}.warn", said.append)
        _note_coverage_runner("nextest", "cargo-tarpaulin")
        assert len(said) == 1


class TestCoverageSaysWhenItDidNotRun:
    """No runner image carries a coverage tool, so this is the live path."""

    def test_in_ci_it_annotates_rather_than_logs(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Any,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(f"{MODULE}.shutil.which", lambda _: None)
        monkeypatch.setattr("hyperi_ci.common.is_github_actions", lambda: True)
        assert _run_coverage("default") is None
        out = capsys.readouterr().out
        assert "::warning title=hyperi-ci coverage skipped::" in out
        assert "did NOT run" in out

    def test_locally_there_is_no_annotation(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Any,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(f"{MODULE}.shutil.which", lambda _: None)
        monkeypatch.setattr("hyperi_ci.common.is_github_actions", lambda: False)
        assert _run_coverage("default") is None
        assert "::warning" not in capsys.readouterr().out


type _Call = tuple[list[str], dict[str, str] | None]

_INCREMENTAL = {"CARGO_INCREMENTAL": "1", "RUSTC_WRAPPER": ""}


class _Recorder:
    """Stands in for stream_cmd and run_cmd, keeping each command and its env."""

    def __init__(self) -> None:
        self.streamed: list[_Call] = []
        self.ran: list[_Call] = []
        self.report_rc = 0
        self.stream_rc = 0

    def stream(
        self, cmd: list[str], *, env: dict[str, str] | None = None, **_kw: Any
    ) -> tuple[int, str]:
        self.streamed.append((cmd, env))
        return self.stream_rc, ""

    def run(
        self, cmd: list[str], *, env: dict[str, str] | None = None, **_kw: Any
    ) -> subprocess.CompletedProcess[str]:
        self.ran.append((cmd, env))
        return subprocess.CompletedProcess(cmd, self.report_rc)


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> _Recorder:
    monkeypatch.chdir(tmp_path)
    rec = _Recorder()
    monkeypatch.setattr(f"{MODULE}.stream_cmd", rec.stream)
    monkeypatch.setattr(f"{MODULE}.run_cmd", rec.run)
    monkeypatch.setattr(f"{MODULE}.announce_tier", lambda *_a: None)
    monkeypatch.setattr(f"{MODULE}._has_nextest", lambda: True)
    monkeypatch.setattr(f"{MODULE}._has_doctests", lambda: False)
    return rec


def _coverage_tool(monkeypatch: pytest.MonkeyPatch, tool: str | None) -> None:
    monkeypatch.setattr(
        f"{MODULE}.shutil.which", lambda name: "/usr/bin/x" if name == tool else None
    )


class TestLlvmCovRunsIncremental:
    """The ARC runner turns incremental off, which makes llvm-cov report
    "mismatched data" for every cross-crate-inlinable function."""

    def test_the_coverage_run_turns_incremental_back_on(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        assert _run_coverage("default", runner="nextest") == 0
        assert recorder.streamed[0][0][:2] == ["cargo", "llvm-cov"]
        assert recorder.streamed[0][1] == _INCREMENTAL

    def test_the_coverage_run_bypasses_sccache(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        """sccache refuses CARGO_INCREMENTAL=1, so the wrapper is emptied (#376)."""
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        _run_coverage("default", runner="cargo")
        env = recorder.streamed[0][1]
        assert env is not None
        assert env["RUSTC_WRAPPER"] == ""

    def test_the_html_report_goes_through_run_cmd_with_the_same_env(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        _run_coverage("default", runner="cargo")
        assert recorder.ran == [
            (
                [
                    "cargo",
                    "llvm-cov",
                    "report",
                    "--html",
                    "--output-dir",
                    "test-results/coverage-html",
                ],
                _INCREMENTAL,
            )
        ]

    def test_a_failed_report_is_not_announced_as_written(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        recorder.report_rc = 1
        said: list[str] = []
        told: list[str] = []
        monkeypatch.setattr(f"{MODULE}.warn", said.append)
        monkeypatch.setattr(f"{MODULE}.info", told.append)
        assert _run_coverage("default", runner="cargo") == 0
        assert any("no HTML report" in line for line in said)
        assert not any("Coverage report:" in line for line in told)

    @pytest.mark.parametrize("tool", ["cargo-llvm-cov", "cargo-tarpaulin"])
    def test_lowered_jobs_reach_the_coverage_command(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder, tool: str
    ) -> None:
        _coverage_tool(monkeypatch, tool)
        _run_coverage("default", runner="cargo", jobs={"CARGO_BUILD_JOBS": "2"})
        env = recorder.streamed[0][1]
        assert env is not None
        assert env["CARGO_BUILD_JOBS"] == "2"

    def test_tarpaulin_keeps_the_inherited_env(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, "cargo-tarpaulin")
        _run_coverage("default", runner="cargo")
        assert recorder.streamed[0][0][:2] == ["cargo", "tarpaulin"]
        assert recorder.streamed[0][1] is None

    def test_a_plain_run_keeps_the_inherited_env(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        config = CIConfig(_raw={"test": {"coverage": False}})
        assert run(config, extra_env={"RUST_FEATURES": "default"}) == 0
        assert recorder.streamed[0][0][:3] == ["cargo", "nextest", "run"]
        assert recorder.streamed[0][1] is None


class TestHtmlReportCoversEveryWorkspaceMember:
    """`cargo llvm-cov report` has no --workspace, so the HTML report names
    every member with -p, matching what the --workspace run already covers
    in lcov.info (issue #432)."""

    _PACKAGES = {"packages": [{"name": "root_pkg"}, {"name": "member_a"}]}

    def test_html_report_lists_every_member_with_dash_p(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        monkeypatch.setattr(f"{MODULE}.cargo_metadata", lambda: self._PACKAGES)
        assert _run_coverage("default", runner="cargo", workspace=True) == 0
        assert recorder.ran == [
            (
                [
                    "cargo",
                    "llvm-cov",
                    "report",
                    "--html",
                    "--output-dir",
                    "test-results/coverage-html",
                    "-p",
                    "root_pkg",
                    "-p",
                    "member_a",
                ],
                _INCREMENTAL,
            )
        ]

    def test_html_report_and_the_lcov_run_cover_the_same_packages(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        """The run that writes lcov.info takes --workspace; the HTML report,
        which cannot, names the same members explicitly with -p."""
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        monkeypatch.setattr(f"{MODULE}.cargo_metadata", lambda: self._PACKAGES)
        assert _run_coverage("default", runner="cargo", workspace=True) == 0
        lcov_cmd = recorder.streamed[0][0]
        html_cmd = recorder.ran[0][0]
        assert "--workspace" in lcov_cmd
        assert html_cmd[html_cmd.index("-p") :] == ["-p", "root_pkg", "-p", "member_a"]

    def test_outside_a_workspace_no_dash_p_is_added(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        asked: list[None] = []
        monkeypatch.setattr(
            f"{MODULE}.cargo_metadata", lambda: asked.append(None) or self._PACKAGES
        )
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        assert _run_coverage("default", runner="cargo", workspace=False) == 0
        assert recorder.ran == [
            (
                [
                    "cargo",
                    "llvm-cov",
                    "report",
                    "--html",
                    "--output-dir",
                    "test-results/coverage-html",
                ],
                _INCREMENTAL,
            )
        ]
        assert not asked

    def test_metadata_failure_falls_back_to_no_dash_p(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        monkeypatch.setattr(f"{MODULE}.cargo_metadata", lambda: None)
        said: list[str] = []
        monkeypatch.setattr(f"{MODULE}.warn", said.append)
        assert _run_coverage("default", runner="cargo", workspace=True) == 0
        assert recorder.ran[0][0] == [
            "cargo",
            "llvm-cov",
            "report",
            "--html",
            "--output-dir",
            "test-results/coverage-html",
        ]
        assert any("cargo metadata failed" in line for line in said)


class TestCoverageOnTheFirstFeatureSetOnly:
    """Every coverage run writes the same lcov.info, so only one can be kept."""

    def test_later_feature_sets_run_plain(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        assert run(_make_config(), extra_env={"RUST_FEATURES": "a|b|c"}) == 0
        commands = [cmd for cmd, _env in recorder.streamed]
        assert commands[0][:3] == ["cargo", "llvm-cov", "nextest"]
        assert commands[0][-2:] == ["--features", "a"]
        assert commands[1:] == [
            ["cargo", "nextest", "run", "--features", "b"],
            ["cargo", "nextest", "run", "--features", "c"],
        ]
        assert len(recorder.ran) == 1

    @pytest.mark.parametrize("rc", [-1, -9, 101])
    def test_a_failed_coverage_run_fails_without_a_plain_rerun(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder, rc: int
    ) -> None:
        _coverage_tool(monkeypatch, "cargo-llvm-cov")
        recorder.stream_rc = rc
        assert run(_make_config(), extra_env={"RUST_FEATURES": "a|b"}) == rc
        assert len(recorder.streamed) == 1

    def test_a_missing_tool_is_reported_once(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, None)
        monkeypatch.setattr("hyperi_ci.common.is_github_actions", lambda: False)
        said: list[str] = []
        monkeypatch.setattr("hyperi_ci.common.warn", said.append)
        assert run(_make_config(), extra_env={"RUST_FEATURES": "a|b"}) == 0
        assert sum("did NOT run" in line for line in said) == 1
        assert [cmd for cmd, _env in recorder.streamed] == [
            ["cargo", "nextest", "run", "--features", "a"],
            ["cargo", "nextest", "run", "--features", "b"],
        ]


_DOC = ["cargo", "test", "--doc", "--features"]
_NEXT = ["cargo", "nextest", "run", "--features"]
_CARGO = ["cargo", "test", "--features"]


class TestDoctests:
    """nextest and the coverage tools skip doctests, so `cargo test --doc` follows."""

    @pytest.mark.parametrize(
        ("nextest", "tool", "has_doctests", "tier", "expected"),
        [
            pytest.param(
                None,
                None,
                True,
                "all",
                [[*_NEXT, "a"], [*_DOC, "a"], [*_NEXT, "b"], [*_DOC, "b"]],
                id="nextest-each-set",
            ),
            pytest.param(
                False, None, True, "all", [[*_CARGO, "a"], [*_CARGO, "b"]], id="cargo"
            ),
            pytest.param(
                False,
                "cargo-llvm-cov",
                True,
                "all",
                ["llvm-cov", [*_DOC, "a"], [*_CARGO, "b"]],
                id="cargo-covered-set",
            ),
            pytest.param(
                None, None, False, "all", [[*_NEXT, "a"], [*_NEXT, "b"]], id="no-lib"
            ),
            pytest.param(
                None,
                None,
                True,
                "unit",
                [[*_NEXT, "a", "--lib"], [*_NEXT, "b", "--lib"]],
                id="unit-tier",
            ),
        ],
    )
    def test_which_runs_get_a_doctest_run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        recorder: _Recorder,
        nextest: bool | None,
        tool: str | None,
        has_doctests: bool,
        tier: str,
        expected: list[Any],
    ) -> None:
        _coverage_tool(monkeypatch, tool)
        monkeypatch.setattr(f"{MODULE}._has_doctests", lambda: has_doctests)
        config = _make_config(nextest, tier=tier)
        assert run(config, extra_env={"RUST_FEATURES": "a|b"}) == 0
        commands = [cmd for cmd, _env in recorder.streamed]
        if expected[0] == "llvm-cov":
            assert commands[0][:2] == ["cargo", "llvm-cov"]
            commands, expected = commands[1:], expected[1:]
        assert commands == expected

    def test_a_failed_doctest_run_stops_the_stage(
        self, monkeypatch: pytest.MonkeyPatch, recorder: _Recorder
    ) -> None:
        _coverage_tool(monkeypatch, None)
        monkeypatch.setattr(f"{MODULE}._has_doctests", lambda: True)
        failing = recorder.stream

        def stream(cmd: list[str], **kw: Any) -> tuple[int, str]:
            failing(cmd, **kw)
            return (101 if "--doc" in cmd else 0), ""

        monkeypatch.setattr(f"{MODULE}.stream_cmd", stream)
        assert run(_make_config(), extra_env={"RUST_FEATURES": "a|b"}) == 101
        assert [cmd for cmd, _env in recorder.streamed] == [
            [*_NEXT, "a"],
            [*_DOC, "a"],
        ]

    @pytest.mark.parametrize(
        ("targets", "expected"),
        [
            pytest.param([{"kind": ["lib"], "doctest": True}], True, id="lib"),
            pytest.param([{"kind": ["proc-macro"], "doctest": True}], True, id="macro"),
            pytest.param([{"kind": ["bin"], "doctest": False}], False, id="bin-only"),
            pytest.param([{"kind": ["cdylib"], "doctest": True}], False, id="cdylib"),
            pytest.param([{"kind": ["lib"], "doctest": False}], False, id="off"),
            pytest.param(None, True, id="metadata-failed"),
        ],
    )
    def test_has_doctests(
        self,
        monkeypatch: pytest.MonkeyPatch,
        targets: list[dict[str, Any]] | None,
        expected: bool,
    ) -> None:
        metadata = None if targets is None else {"packages": [{"targets": targets}]}
        monkeypatch.setattr(f"{MODULE}.cargo_metadata", lambda: metadata)
        assert _has_doctests() is expected


class TestCompileBoundary:
    """The test-compile peak is logged once, at the first line of the test run."""

    @pytest.mark.parametrize(
        ("lines", "marked_at"),
        [
            pytest.param(
                [
                    "   Compiling dfe-core v0.1.0",
                    "    Finished `test` profile [unoptimized] target(s) in 4m 2s",
                    "\x1b[1m    Starting\x1b[0m 2425 tests across 37 binaries",
                    "        PASS [   0.01s] dfe-core::a",
                    "    Starting 1 test across 1 binary",
                ],
                2,
                id="nextest",
            ),
            pytest.param(
                [
                    "   Compiling dfe-core v0.1.0",
                    "     Running unittests src/lib.rs (target/debug/deps/dfe_core-1)",
                    "     Running tests/it.rs (target/debug/deps/it-2)",
                ],
                1,
                id="cargo-test",
            ),
            pytest.param(
                [
                    "     Running `target/debug/build/x/build-script-build`",
                    "   Compiling dfe-core v0.1.0",
                    "error: could not compile `dfe-core`",
                ],
                None,
                id="build-script-and-failed-compile",
            ),
        ],
    )
    def test_marks_the_first_test_line_only(
        self,
        monkeypatch: pytest.MonkeyPatch,
        lines: list[str],
        marked_at: int | None,
    ) -> None:
        from hyperi_ci.languages import tiering
        from hyperi_ci.languages.rust import test as rust_test

        marks: list[tuple[str, int]] = []
        seen: list[str] = []
        monkeypatch.setattr(
            rust_test, "_mark_peak", lambda phase: marks.append((phase, len(seen)))
        )
        kept = tiering.KeptLines(rust_test._KEEP)
        boundary = rust_test._CompileBoundary(kept, "test-compile")
        for line in lines:
            seen.append(line)
            boundary(line)
        expected = [] if marked_at is None else [("test-compile", marked_at + 1)]
        assert marks == expected

    def test_a_run_marks_compile_then_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust import test as rust_test

        phases: list[str] = []
        monkeypatch.setattr(rust_test, "_mark_peak", phases.append)
        monkeypatch.setattr(rust_test, "announce_tier", lambda *_a: None)

        def stream(cmd: list[str], *, on_line: Any, **_kw: Any) -> tuple[int, str]:
            on_line("    Starting 3 tests across 1 binary")
            return 0, ""

        monkeypatch.setattr(rust_test, "stream_cmd", stream)
        assert rust_test._run_tests(["cargo"], rust_test.SuiteTier.CORE, "x") == 0
        assert phases == ["test-compile (x)", "test-run (x)"]

    @pytest.mark.parametrize(("aborted", "expected"), [(False, 0), (True, 1)])
    def test_a_stopped_watch_fails_the_run(
        self, monkeypatch: pytest.MonkeyPatch, aborted: bool, expected: int
    ) -> None:
        from hyperi_ci.languages.rust import test as rust_test
        from hyperi_ci.memwatch import WatchSettings

        class Watch:
            def __init__(
                self, _settings: WatchSettings, *, record: Path | None
            ) -> None:
                assert record == Path("record")
                self.aborted = aborted

            def __call__(self, _elapsed: float, _pid: int) -> None:
                return None

        beats: list[Any] = []

        def stream(cmd: list[str], *, on_heartbeat: Any, **_kw: Any) -> tuple[int, str]:
            beats.append(on_heartbeat)
            return -15 if aborted else 0, ""

        monkeypatch.setattr(rust_test, "_mark_peak", lambda _p: None)
        monkeypatch.setattr(rust_test, "announce_tier", lambda *_a: None)
        monkeypatch.setattr(rust_test, "MemoryWatch", Watch)
        monkeypatch.setattr(rust_test, "record_file", lambda: Path("record"))
        monkeypatch.setattr(rust_test, "stream_cmd", stream)
        rc = rust_test._run_tests(
            ["cargo"], rust_test.SuiteTier.CORE, watch=WatchSettings(50, 4)
        )
        assert rc == expected
        assert isinstance(beats[0], Watch)

    def test_an_unwatched_run_sends_no_heartbeat(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust import test as rust_test

        beats: list[Any] = []

        def stream(cmd: list[str], *, on_heartbeat: Any, **_kw: Any) -> tuple[int, str]:
            beats.append(on_heartbeat)
            return 0, ""

        monkeypatch.setattr(rust_test, "_mark_peak", lambda _p: None)
        monkeypatch.setattr(rust_test, "announce_tier", lambda *_a: None)
        monkeypatch.setattr(rust_test, "stream_cmd", stream)
        assert rust_test._run_tests(["cargo"], rust_test.SuiteTier.CORE) == 0
        assert beats == [None]

    def test_an_unreadable_peak_never_fails_the_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust import test as rust_test

        def broken(_phase: str) -> None:
            raise OSError("no cgroup")

        said: list[str] = []
        monkeypatch.setattr(rust_test, "log_peak_memory", broken)
        monkeypatch.setattr(rust_test, "warn", said.append)
        rust_test._mark_peak("test-run")
        assert said == ["  memory peak after test-run not read: no cgroup"]
