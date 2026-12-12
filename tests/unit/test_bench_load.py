# Project:   HyperI CI
# File:      tests/unit/test_bench_load.py
# Purpose:   table --wait-load waits for a quiet host, warms and saves the reading
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""The load wait, the warm-up command and the saved reading, with no real load."""

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner

from hyperi_ci.cli import app
from hyperi_ci.languages.rust import bench_load as bl
from hyperi_ci.languages.rust.bench_bundle import MANIFEST


class _Host:
    """A host whose load falls through ``loads`` while the clock advances by sleeps."""

    def __init__(self, loads: Sequence[float]) -> None:
        self.loads = list(loads)
        self.now = 0.0
        self.sleeps: list[float] = []

    def read_load(self) -> float:
        return self.loads.pop(0) if len(self.loads) > 1 else self.loads[0]

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _built(tmp_path: Path) -> Path:
    for side in ("before", "after"):
        (tmp_path / side).mkdir(parents=True)
        (tmp_path / side / MANIFEST).write_text("{}", encoding="utf-8")
    return tmp_path


def _warm_runs(calls: list[list[str]], rc: int = 0) -> Callable[..., object]:
    def run(cmd: list[str], **kwargs: object) -> object:
        assert kwargs == {"own_group": True, "timeout": bl.WARM_SECONDS + 30}
        calls.append(cmd)
        if rc:
            raise subprocess.CalledProcessError(rc, cmd)
        return subprocess.CompletedProcess(cmd, 0)

    return run


@pytest.mark.parametrize(
    ("loads", "expected", "sleeps"),
    [
        pytest.param([0.05], 0.05, 0, id="already-quiet"),
        pytest.param([0.5, 0.2, 0.09], 0.09, 2, id="falls-under"),
        pytest.param([0.1, 0.0], 0.0, 1, id="at-the-ceiling-waits"),
    ],
)
def test_the_wait_returns_the_reading_that_cleared_it(
    loads: list[float], expected: float, sleeps: int
) -> None:
    host = _Host(loads)
    assert bl.wait_for_quiet(host.read_load, host.clock, host.sleep) == expected
    assert host.sleeps == [bl.POLL_SECONDS] * sleeps


def test_the_wait_fails_past_15_minutes() -> None:
    host = _Host([0.3])
    with pytest.raises(bl.LoadError, match=r"0\.30 still at or over 0\.1 after 15"):
        bl.wait_for_quiet(host.read_load, host.clock, host.sleep)
    assert host.now == bl.WAIT_SECONDS


def test_wait_load_warms_each_cpu_and_saves_the_pre_warm_reading(
    tmp_path: Path,
) -> None:
    out = _built(tmp_path)
    host = _Host([0.4, 0.02])
    calls: list[list[str]] = []
    load = bl.wait_load(
        out,
        [0, 2],
        read_load=host.read_load,
        clock=host.clock,
        sleep=host.sleep,
        run=_warm_runs(calls),
    )
    assert load == 0.02
    ((sh, flag, script, name, *cpus),) = calls
    assert (sh, flag, name, cpus) == ("sh", "-c", "warm", ["0", "2"])
    assert f"timeout --foreground {bl.WARM_SECONDS} " in script
    saved = json.loads((out / bl.LOAD_FILE).read_text(encoding="utf-8"))
    assert saved == {"load_1m": 0.02, "cpus": [0, 2]}
    assert bl.saved_load(out) == 0.02


@pytest.mark.parametrize(
    ("cpus", "built", "loads", "warm_rc", "message"),
    [
        pytest.param([], True, [0.0], 0, "needs distinct CPU numbers", id="no-cpu"),
        pytest.param([0, 0], True, [0.0], 0, "distinct", id="duplicate-cpu"),
        pytest.param([-1], True, [0.0], 0, "distinct", id="negative-cpu"),
        pytest.param([0], False, [0.0], 0, "run --build-only first", id="unbuilt"),
        pytest.param([0], True, [0.5], 0, "after 15 minutes", id="never-quiet"),
        pytest.param(
            [0, 2],
            True,
            [0.0],
            1,
            r"warm-up of CPUs \[0, 2\] exited 1$",
            id="warm-fails",
        ),
    ],
)
def test_wait_load_saves_nothing_when_a_step_fails(
    tmp_path: Path,
    cpus: list[int],
    built: bool,
    loads: list[float],
    warm_rc: int,
    message: str,
) -> None:
    out = _built(tmp_path) if built else tmp_path
    (out / bl.LOAD_FILE).write_text('{"load_1m": 0.01}', encoding="utf-8")
    host = _Host(loads)
    with pytest.raises(bl.LoadError, match=message):
        bl.wait_load(
            out,
            cpus,
            read_load=host.read_load,
            clock=host.clock,
            sleep=host.sleep,
            run=_warm_runs([], warm_rc),
        )
    assert not (out / bl.LOAD_FILE).exists()


@pytest.mark.parametrize(
    ("cpus", "message"),
    [
        pytest.param("0,x", "invalid literal", id="not-a-number"),
        pytest.param("0,2", "run --build-only first", id="unbuilt"),
    ],
)
def test_the_cli_fails_before_any_load(tmp_path: Path, cpus: str, message: str) -> None:
    result = CliRunner().invoke(
        app, ["bench", "table", "--wait-load", str(tmp_path), "--cpus", cpus]
    )
    assert result.exit_code == 1
    assert message in result.output


def test_the_warm_up_script_parses() -> None:
    script = bl._WARM.format(s=bl.WARM_SECONDS)
    assert subprocess.run(["sh", "-n", "-c", script], check=False).returncode == 0


def test_reuse_needs_a_saved_reading(tmp_path: Path) -> None:
    with pytest.raises(bl.LoadError, match="run table --wait-load first"):
        bl.saved_load(tmp_path)
