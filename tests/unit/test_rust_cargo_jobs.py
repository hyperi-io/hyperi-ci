# Project:   HyperI CI
# File:      tests/unit/test_rust_cargo_jobs.py
# Purpose:   Tests for the memory-capped CARGO_BUILD_JOBS every Rust stage runs with
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for :mod:`hyperi_ci.languages.rust._jobs` and its wiring in dispatch."""

import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from hyperi_ci import dispatch
from hyperi_ci.admission import CPUS_ENV, MEM_ENV
from hyperi_ci.config import CIConfig
from hyperi_ci.languages import quality_common
from hyperi_ci.languages.rust import _jobs
from hyperi_ci.languages.rust._jobs import (
    JOBS_ENV,
    capped_cargo_jobs,
    cargo_jobs_env,
    config_file_setting_jobs,
    coverage_jobs_env,
    jobs_for,
    log_free_disk,
    log_peak_memory,
)
from hyperi_ci.memory import GIB, MemoryLimit

QUALITY = "hyperi_ci.languages.rust.quality"

SIXTEEN_GIB = MemoryLimit(16 * GIB, "cgroup v2 /sys/fs/cgroup/memory.max")


def _config(**rust: Any) -> CIConfig:
    return CIConfig(_raw={"build": {"rust": rust}})


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def clean_dir(tmp_path: Path) -> Path:
    """A project dir with no cargo config, and an empty CARGO_HOME beside it."""
    (tmp_path / "home").mkdir()
    (tmp_path / "repo").mkdir()
    return tmp_path


def _environ(root: Path, **extra: str) -> dict[str, str]:
    return {"CARGO_HOME": str(root / "home"), **extra}


class TestJobsFor:
    def test_arc_16cpu_16gi_runner(self) -> None:
        assert jobs_for(16, SIXTEEN_GIB, 2.0) == 8

    def test_cpu_bound_when_memory_is_plentiful(self) -> None:
        assert jobs_for(4, MemoryLimit(64 * GIB, "x"), 2.0) == 4

    def test_floor_of_one_when_memory_is_below_one_job(self) -> None:
        assert jobs_for(16, MemoryLimit(GIB, "x"), 2.0) == 1

    def test_floor_of_one_with_no_cpus(self) -> None:
        assert jobs_for(0, None, 2.0) == 1

    def test_no_limit_leaves_the_cpu_count(self) -> None:
        assert jobs_for(32, None, 2.0) == 32

    def test_fractional_gib_per_job_rounds_down(self) -> None:
        assert jobs_for(16, SIXTEEN_GIB, 1.5) == 10


class TestPrecedence:
    def test_env_is_left_alone(self, clean_dir: Path) -> None:
        env = _environ(clean_dir, **{JOBS_ENV: "3"})
        got = cargo_jobs_env(
            _config(jobs=6),
            env,
            cwd=clean_dir / "repo",
            limit=SIXTEEN_GIB,
            cpus=16,
        )
        assert got == {}

    def test_env_survives_the_stage(self, clean_dir: Path) -> None:
        env = _environ(clean_dir, **{JOBS_ENV: "3"})
        with capped_cargo_jobs(
            _config(), env, cwd=clean_dir / "repo", limit=SIXTEEN_GIB, cpus=16
        ):
            assert env[JOBS_ENV] == "3"
        assert env[JOBS_ENV] == "3"

    def test_build_rust_jobs_wins_over_the_memory_cap(self, clean_dir: Path) -> None:
        got = cargo_jobs_env(
            _config(jobs=12),
            _environ(clean_dir),
            cwd=clean_dir / "repo",
            limit=SIXTEEN_GIB,
            cpus=16,
        )
        assert got == {JOBS_ENV: "12"}

    def test_build_rust_jobs_wins_over_a_cargo_config(self, clean_dir: Path) -> None:
        _write(clean_dir / "repo" / ".cargo" / "config.toml", "[build]\njobs = 4\n")
        got = cargo_jobs_env(
            _config(jobs=2),
            _environ(clean_dir),
            cwd=clean_dir / "repo",
            limit=SIXTEEN_GIB,
            cpus=16,
        )
        assert got == {JOBS_ENV: "2"}

    @pytest.mark.parametrize("value", [True, 0, -2, "lots", 2.5])
    def test_unusable_override_falls_back_to_auto(
        self, clean_dir: Path, value: object
    ) -> None:
        got = cargo_jobs_env(
            _config(jobs=value),
            _environ(clean_dir),
            cwd=clean_dir / "repo",
            limit=SIXTEEN_GIB,
            cpus=16,
        )
        assert got == {JOBS_ENV: "8"}

    def test_auto_caps_by_memory(self, clean_dir: Path) -> None:
        got = cargo_jobs_env(
            _config(jobs="auto", memory_per_job_gib=2),
            _environ(clean_dir),
            cwd=clean_dir / "repo",
            limit=SIXTEEN_GIB,
            cpus=16,
        )
        assert got == {JOBS_ENV: "8"}

    @pytest.mark.parametrize(
        ("memory_mb", "cpus", "jobs"),
        [
            # The 8 GiB grant caps the 16 GiB host limit: 8 / 2 = 4.
            ("8192", "12", "4"),
            # The host limit is under the grant, and the grant's 3 CPUs cap it.
            ("65536", "3", "3"),
        ],
        ids=["grant-caps-memory", "grant-caps-cpus"],
    )
    def test_an_admission_grant_sizes_the_jobs(
        self, clean_dir: Path, memory_mb: str, cpus: str, jobs: str
    ) -> None:
        got = cargo_jobs_env(
            _config(jobs="auto", memory_per_job_gib=2),
            _environ(clean_dir, **{MEM_ENV: memory_mb, CPUS_ENV: cpus}),
            cwd=clean_dir / "repo",
            limit=SIXTEEN_GIB,
        )
        assert got == {JOBS_ENV: jobs}

    @pytest.mark.parametrize(
        ("rust", "mode", "jobs"),
        [
            pytest.param({"memory_per_job_gib": 4}, "", "4", id="configured"),
            pytest.param(
                {"memory_per_job_gib": 2, "free_memory_per_job_gib": 4},
                "free",
                "4",
                id="free-floor-raises-the-plan",
            ),
            pytest.param(
                {"memory_per_job_gib": 14, "free_memory_per_job_gib": 4},
                "free",
                "1",
                id="higher-configured-plan-wins-in-free-mode",
            ),
            pytest.param(
                {"memory_per_job_gib": 2, "free_memory_per_job_gib": 4},
                "",
                "8",
                id="floor-ignored-off-free-mode",
            ),
            pytest.param(
                {"memory_per_job_gib": 2, "free_memory_per_job_gib": 4},
                "paid",
                "8",
                id="floor-ignored-in-another-mode",
            ),
            pytest.param(
                {"memory_per_job_gib": 2, "free_memory_per_job_gib": 0},
                "free",
                "8",
                id="zero-floor-ignored",
            ),
            pytest.param(
                {"memory_per_job_gib": 2, "free_memory_per_job_gib": "big"},
                "free",
                "8",
                id="non-numeric-floor-ignored",
            ),
        ],
    )
    def test_memory_per_job_plan(
        self, clean_dir: Path, rust: dict[str, Any], mode: str, jobs: str
    ) -> None:
        extra = {"HYPERCI_RUNNER_MODE": mode} if mode else {}
        got = cargo_jobs_env(
            _config(**rust),
            _environ(clean_dir, **extra),
            cwd=clean_dir / "repo",
            limit=SIXTEEN_GIB,
            cpus=16,
        )
        assert got == {JOBS_ENV: jobs}

    @pytest.mark.parametrize("value", [0, -1, "big", False])
    def test_unusable_memory_per_job_uses_the_fallback(
        self, clean_dir: Path, value: object
    ) -> None:
        got = cargo_jobs_env(
            _config(memory_per_job_gib=value),
            _environ(clean_dir),
            cwd=clean_dir / "repo",
            limit=SIXTEEN_GIB,
            cpus=16,
        )
        assert got == {JOBS_ENV: "8"}


class TestCargoConfigJobs:
    """cargo ranks CARGO_BUILD_JOBS above a config file, so ours must not be set."""

    def test_project_config_is_respected(self, clean_dir: Path) -> None:
        _write(clean_dir / "repo" / ".cargo" / "config.toml", "[build]\njobs = 4\n")
        got = cargo_jobs_env(
            _config(),
            _environ(clean_dir),
            cwd=clean_dir / "repo",
            limit=SIXTEEN_GIB,
            cpus=16,
        )
        assert got == {}

    def test_parent_and_legacy_config_name(self, clean_dir: Path) -> None:
        _write(clean_dir / ".cargo" / "config", "[build]\njobs = 4\n")
        nested = clean_dir / "repo" / "crates" / "a"
        nested.mkdir(parents=True)
        found = config_file_setting_jobs(nested, clean_dir / "home")
        assert found == clean_dir / ".cargo" / "config"

    def test_cargo_home_config(self, clean_dir: Path) -> None:
        _write(clean_dir / "home" / "config.toml", "[build]\njobs = 6\n")
        found = config_file_setting_jobs(clean_dir / "repo", clean_dir / "home")
        assert found == clean_dir / "home" / "config.toml"

    def test_config_without_jobs_is_ignored(self, clean_dir: Path) -> None:
        _write(
            clean_dir / "repo" / ".cargo" / "config.toml",
            '[build]\nrustflags = ["-Dwarnings"]\n',
        )
        _write(clean_dir / "home" / "config.toml", "not = [valid toml\n")
        assert config_file_setting_jobs(clean_dir / "repo", clean_dir / "home") is None


class TestCappedCargoJobs:
    def test_sets_then_removes(self, clean_dir: Path) -> None:
        env = _environ(clean_dir)
        with capped_cargo_jobs(
            _config(), env, cwd=clean_dir / "repo", limit=SIXTEEN_GIB, cpus=16
        ):
            assert env[JOBS_ENV] == "8"
        assert JOBS_ENV not in env


FREE_RUNNER = MemoryLimit(int(15.6 * GIB), "MemTotal in /proc/meminfo")


class TestCoverageJobs:
    """Instrumented rustc needs more memory, so free-mode coverage plans 6 GiB a job."""

    @pytest.mark.parametrize(
        ("rust", "extra", "stage", "coverage"),
        [
            pytest.param(
                {},
                {"HYPERCI_RUNNER_MODE": "free"},
                "3",
                {JOBS_ENV: "2"},
                id="free-runner-drops-to-2",
            ),
            pytest.param({}, {}, "4", {}, id="not-free-mode"),
            pytest.param(
                {"memory_per_job_gib": 8},
                {"HYPERCI_RUNNER_MODE": "free"},
                "1",
                {},
                id="stage-already-lower",
            ),
            pytest.param(
                {"free_coverage_memory_per_job_gib": "big"},
                {"HYPERCI_RUNNER_MODE": "free"},
                "3",
                {},
                id="unusable-floor",
            ),
            pytest.param(
                {"jobs": 3},
                {"HYPERCI_RUNNER_MODE": "free"},
                "3",
                {},
                id="numeric-jobs-kept",
            ),
            pytest.param(
                {},
                {"HYPERCI_RUNNER_MODE": "free", JOBS_ENV: "3"},
                "3",
                {},
                id="env-jobs-kept",
            ),
        ],
    )
    def test_coverage_jobs(
        self,
        clean_dir: Path,
        rust: dict[str, Any],
        extra: dict[str, str],
        stage: str,
        coverage: dict[str, str],
    ) -> None:
        defaults = {"memory_per_job_gib": 2, "free_memory_per_job_gib": 4}
        defaults["free_coverage_memory_per_job_gib"] = 6
        config = _config(**(defaults | rust))
        env = _environ(clean_dir, **extra)
        with capped_cargo_jobs(
            config, env, cwd=clean_dir / "repo", limit=FREE_RUNNER, cpus=4
        ):
            assert env[JOBS_ENV] == stage
            got = coverage_jobs_env(config, env, limit=FREE_RUNNER, cpus=4)
        assert got == coverage

    def test_nothing_outside_a_stage(self, clean_dir: Path) -> None:
        env = _environ(clean_dir, HYPERCI_RUNNER_MODE="free")
        assert coverage_jobs_env(_config(), env, limit=FREE_RUNNER, cpus=4) == {}


class _Recorder:
    """Stands in for the child process, reading the environment it inherits."""

    def __init__(self) -> None:
        self.seen: list[tuple[list[str], str | None]] = []

    def run(self, cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        self.seen.append((cmd, os.environ.get(JOBS_ENV)))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def matrix_pass(self, _name: str, cmd: list[str], *_a: Any) -> bool:
        self.seen.append((cmd, os.environ.get(JOBS_ENV)))
        return True


def test_the_cap_reaches_a_quality_cargo_call(
    monkeypatch: pytest.MonkeyPatch, clean_dir: Path
) -> None:
    repo = clean_dir / "repo"
    monkeypatch.chdir(repo)
    _write(repo / "deny.toml", "")
    monkeypatch.delenv(JOBS_ENV, raising=False)
    monkeypatch.setenv("CARGO_HOME", str(clean_dir / "home"))
    monkeypatch.setattr(_jobs, "cpu_budget", lambda: 16)
    monkeypatch.setattr(_jobs, "memory_limit", lambda: SIXTEEN_GIB)
    rec = _Recorder()
    monkeypatch.setattr(f"{QUALITY}.run_cmd", rec.run)
    monkeypatch.setattr(quality_common, "run_cmd", rec.run)
    monkeypatch.setattr(f"{QUALITY}._run_matrix_pass", rec.matrix_pass)
    monkeypatch.setattr(f"{QUALITY}.shutil.which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(f"{QUALITY}._ensure_cargo_hack", lambda: True)
    monkeypatch.setattr(f"{QUALITY}._has_lib_target", lambda *_a: True)
    monkeypatch.setattr(f"{QUALITY}._package_lib_map", lambda *_a: {})
    monkeypatch.setattr(f"{QUALITY}.osv_scanner.run", lambda *_a, **_k: True)
    monkeypatch.setattr(f"{QUALITY}.cargo_flags.run", lambda *_a: 0)

    # cargo package compiles nothing, and needs a real manifest for cargo metadata.
    config = CIConfig(_raw={"quality": {"rust": {"package": "disabled"}}})
    rc = dispatch._dispatch_to_handler(
        "rust", "quality", config, extra_env={"RUST_FEATURES": "all"}
    )

    assert rc == 0
    clippy = [jobs for cmd, jobs in rec.seen if cmd[:2] == ["cargo", "clippy"]]
    assert clippy
    assert set(clippy) == {"8"}
    assert all(jobs == "8" for _cmd, jobs in rec.seen)


class TestLogPeakMemory:
    def _proc(self, tmp_path: Path) -> Path:
        proc = tmp_path / "proc-self-cgroup"
        proc.write_text("0::/job\n", encoding="utf-8", newline="\n")
        return proc

    @pytest.mark.parametrize(
        ("swap", "pressure", "shown"),
        [
            (None, None, ""),
            (0, None, ", swap peak 0.0 GiB"),
            (int(2.5 * GIB), None, ", swap peak 2.5 GiB"),
            (
                0,
                "some avg10=0.00 total=12500000\nfull avg10=0.00 total=400000\n",
                ", swap peak 0.0 GiB, memory stall 12.5s some / 0.4s full, 0 OOM kills",
            ),
            (None, "garbage\n", ""),
        ],
        ids=["no-swap-file", "no-swap-used", "swap-used", "stall", "bad-pressure"],
    )
    def test_logs_the_peak_with_its_source(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        swap: int | None,
        pressure: str | None,
        shown: str,
    ) -> None:
        peak = tmp_path / "cg" / "job" / "memory.peak"
        peak.parent.mkdir(parents=True)
        peak.write_text(f"{int(13.4 * GIB)}\n", encoding="utf-8", newline="\n")
        if swap is not None:
            peak.with_name("memory.swap.peak").write_text(
                f"{swap}\n", encoding="utf-8", newline="\n"
            )
        if pressure is not None:
            peak.with_name("memory.pressure").write_text(
                pressure, encoding="utf-8", newline="\n"
            )
        lines: list[str] = []
        monkeypatch.setattr(_jobs, "info", lines.append)
        log_peak_memory(
            "pgo-optimize", root=tmp_path / "cg", proc_self_cgroup=self._proc(tmp_path)
        )
        memory = [line for line in lines if line.startswith("memory")]
        assert memory == [
            "memory peak after pgo-optimize: 13.4 GiB with page cache"
            f"{shown} (cgroup v2 {peak})"
        ]
        assert any(line.startswith("disk after pgo-optimize: ") for line in lines)

    def test_logs_nothing_where_the_host_reports_no_peak(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lines: list[str] = []
        monkeypatch.setattr(_jobs, "info", lines.append)
        log_peak_memory(
            "bolt", root=tmp_path / "none", proc_self_cgroup=self._proc(tmp_path)
        )
        assert not [line for line in lines if line.startswith("memory")]

    def test_free_disk_is_logged_once_per_filesystem(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lines: list[str] = []
        monkeypatch.setattr(_jobs, "info", lines.append)
        inner = tmp_path / "inner"
        inner.mkdir()
        log_free_disk("test", (tmp_path, inner))
        (line,) = lines
        assert re.fullmatch(
            rf"disk after test: {re.escape(str(tmp_path))} [\d.]+ GiB free of [\d.]+ GiB",
            line,
        )
