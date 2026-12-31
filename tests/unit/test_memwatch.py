# Project:   HyperI CI
# File:      tests/unit/test_memwatch.py
# Purpose:   Tests for the test-command memory watch
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for :mod:`hyperi_ci.memwatch`."""

import os
import signal
from pathlib import Path
from typing import Any

import pytest

from hyperi_ci import memwatch
from hyperi_ci.config import CIConfig
from hyperi_ci.memory import Refaults
from hyperi_ci.memwatch import (
    MemoryWatch,
    WatchSettings,
    processes,
    record_file,
    running_tests,
    tree,
)
from hyperi_ci.swap import HOST_ENV, MODE_ENV

_HEARTBEAT = 30.0


def _config(watch: dict[str, Any]) -> CIConfig:
    return CIConfig(_raw={"test": {"memory_watch": watch}})


def _proc(root: Path, rows: list[tuple[int, int, str, int | None]]) -> Path:
    """Write a fake procfs: (pid, ppid, name, VmRSS in KiB or None for no line)."""
    for pid, ppid, name, rss_kib in rows:
        entry = root / str(pid)
        entry.mkdir()
        (entry / "stat").write_text(f"{pid} ({name}) S {ppid} 1 1 0", encoding="utf-8")
        rss = "" if rss_kib is None else f"VmRSS:\t{rss_kib} kB\n"
        (entry / "status").write_text(f"Name:\t{name}\n{rss}", encoding="utf-8")
    return root


class TestSettings:
    @pytest.fixture(autouse=True)
    def _paid_runner(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv(MODE_ENV, raising=False)

    @pytest.mark.parametrize(
        ("watch", "expected"),
        [
            ({}, None),
            ({"enabled": "auto"}, None),
            ({"enabled": False, "abort_stall_percent": 7}, None),
            ({"enabled": True}, WatchSettings(50, 4)),
            (
                {"enabled": True, "abort_stall_percent": 0, "abort_after_samples": 1},
                WatchSettings(0, 1),
            ),
            ({"enabled": True, "abort_stall_percent": 100}, WatchSettings(100, 4)),
            (
                {"enabled": True, "abort_min_anon_refault_mib": 64},
                WatchSettings(50, 4, 20, 64),
            ),
        ],
    )
    def test_reads_the_config(
        self,
        monkeypatch: pytest.MonkeyPatch,
        watch: dict[str, Any],
        expected: WatchSettings | None,
    ) -> None:
        monkeypatch.setattr(memwatch, "is_linux", lambda: True)
        assert WatchSettings.from_config(_config(watch)) == expected

    @pytest.mark.parametrize(
        ("mode", "expected"), [("free", WatchSettings(50, 4)), ("arc", None)]
    )
    def test_auto_is_on_for_a_free_runner_only(
        self,
        monkeypatch: pytest.MonkeyPatch,
        mode: str,
        expected: WatchSettings | None,
    ) -> None:
        monkeypatch.setattr(memwatch, "is_linux", lambda: True)
        monkeypatch.setenv(MODE_ENV, mode)
        assert WatchSettings.from_config(_config({})) == expected

    @pytest.mark.parametrize("enabled", ["on", "yes", 1, None])
    def test_rejects_an_enabled_that_is_not_true_false_or_auto(
        self, enabled: object
    ) -> None:
        with pytest.raises(ValueError, match="enabled must be true, false or auto"):
            WatchSettings.from_config(_config({"enabled": enabled}))

    def test_off_away_from_linux(self, monkeypatch: pytest.MonkeyPatch) -> None:
        said: list[str] = []
        monkeypatch.setattr(memwatch, "is_linux", lambda: False)
        monkeypatch.setattr(memwatch, "info", said.append)
        assert WatchSettings.from_config(_config({"enabled": True})) is None
        assert said == ["  memory watch: Linux only, so it is off on this runner"]

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("abort_stall_percent", 101),
            ("abort_stall_percent", -1),
            ("abort_stall_percent", "50"),
            ("abort_stall_percent", 50.5),
            ("abort_stall_percent", True),
            ("abort_after_samples", 0),
            ("abort_after_samples", None),
            ("abort_below_available_percent", 0),
            ("abort_below_available_percent", 101),
            ("abort_min_anon_refault_mib", 0),
            ("abort_min_anon_refault_mib", "64"),
            ("abort_min_anon_refault_mib", True),
        ],
    )
    def test_rejects_a_bad_threshold(
        self, monkeypatch: pytest.MonkeyPatch, key: str, value: object
    ) -> None:
        monkeypatch.setattr(memwatch, "is_linux", lambda: True)
        with pytest.raises(ValueError, match=f"test.memory_watch.{key} must be"):
            WatchSettings.from_config(_config({"enabled": True, key: value}))

    @pytest.mark.parametrize("block", [True, "on", 1])
    def test_rejects_a_block_that_is_not_a_mapping(self, block: object) -> None:
        config = CIConfig(_raw={"test": {"memory_watch": block}})
        with pytest.raises(ValueError, match="must be a mapping with `enabled: true`"):
            WatchSettings.from_config(config)


class TestProcesses:
    def test_reads_names_parents_and_rss(self, tmp_path: Path) -> None:
        proc = _proc(
            tmp_path,
            [(10, 1, "cargo", 2048), (11, 10, "odd )\n name", None), (12, 11, "t", 0)],
        )
        (proc / "self").mkdir()
        (proc / "13").mkdir()  # exited between the listing and the read
        (proc / "14").mkdir()
        (proc / "14" / "stat").write_text("14 (x) S", encoding="utf-8")
        found = sorted(processes(proc), key=lambda p: p.pid)
        assert [(p.pid, p.ppid, p.name, p.rss) for p in found] == [
            (10, 1, "cargo", 2048 * 1024),
            (11, 10, "odd ) name", 0),
            (12, 11, "t", 0),
        ]

    def test_no_procfs_is_empty(self, tmp_path: Path) -> None:
        assert processes(tmp_path / "absent") == []

    def test_tree_takes_descendants_only(self, tmp_path: Path) -> None:
        rows: list[tuple[int, int, str, int | None]] = [
            (10, 1, "a", 1),
            (11, 10, "b", 1),
            (12, 11, "c", 1),
            (20, 1, "d", 1),
        ]
        procs = processes(_proc(tmp_path, rows))
        assert sorted(tree(10, procs)) == [10, 11, 12]
        assert tree(99, procs) == [99]


def _start(proc: Path, pid: int, ppid: int, start: int, *argv: str) -> None:
    """Give a fake process a start time and a command line."""
    # Fields 5-21 sit between ppid and starttime (field 22).
    stat = f"{pid} (t) S {ppid}" + " 0" * 17 + f" {start} 0"
    (proc / str(pid) / "stat").write_text(stat, encoding="utf-8")
    cmdline = "".join(f"{arg}\0" for arg in argv)
    (proc / str(pid) / "cmdline").write_text(cmdline, encoding="utf-8")


def test_only_the_tests_nextest_started_are_named(tmp_path: Path) -> None:
    rows: list[tuple[int, int, str, int | None]] = [
        (10, 1, "cargo", 1),
        (11, 10, "cargo-nextest", 1),
        *((pid, 11, "t", 1) for pid in range(12, 17)),
        (20, 12, "helper", 1),
        (30, 1, "cargo-nextest", 1),
        (31, 30, "t", 1),
    ]
    proc = _proc(tmp_path, rows)
    _start(proc, 12, 11, 900, "deps/a", "--exact", "newer", "--nocapture")
    _start(proc, 13, 11, 100, "deps/a", "--exact", "older", "--nocapture", "--ignored")
    _start(proc, 14, 11, 300, "deps/a", "--list", "--format", "terse")
    _start(proc, 15, 11, 300, "deps/a", "--exact", "no-more")
    _start(proc, 16, 11, 950, "deps/a", "--exact", "odd\n::error::name", "--nocapture")
    # A test's own helper, and a nextest outside the watched command.
    _start(proc, 20, 12, 400, "helper", "--exact", "hunter2", "--nocapture")
    _start(proc, 31, 30, 50, "deps/b", "--exact", "elsewhere", "--nocapture")
    found = running_tests(10, processes(proc), proc)
    assert found == ["older", "newer", "odd ::error::name"]


class TestRecord:
    @pytest.mark.parametrize(
        ("temp", "host", "kept"),
        [
            ("/srv/runner", "github-hosted", True),
            ("/srv/runner", "self-hosted", False),
            ("/srv/runner", None, False),
            (None, "github-hosted", False),
        ],
    )
    def test_is_kept_on_a_hosted_runner_only(
        self,
        monkeypatch: pytest.MonkeyPatch,
        temp: str | None,
        host: str | None,
        kept: bool,
    ) -> None:
        for name, value in (("RUNNER_TEMP", temp), (HOST_ENV, host)):
            monkeypatch.delenv(name, raising=False)
            if value is not None:
                monkeypatch.setenv(name, value)
        expected = Path("/srv/runner") / memwatch.RECORD_FILE if kept else None
        assert record_file() == expected

    @pytest.mark.parametrize("writable", [True, False])
    def test_holds_each_line_and_never_fails_the_run(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, writable: bool
    ) -> None:
        said, warned, record = self._beats(tmp_path, monkeypatch, writable, [0, 0])
        running = "memory watch 30s: running t11, t12, t13, t14, t15, t16, t17, t18"
        assert said[1] == f"  {running} and 2 more"
        assert len(said) == 4
        if not writable:
            assert len(warned) == 1
            return
        kept = record.read_text(encoding="utf-8").splitlines()
        machine = (
            f"memory watch 0s: {os.cpu_count()} CPUs, AMD EPYC 9V45, 16.0 GiB memory,"
            " image 20261111.635"
        )
        lines = [line.partition(" ")[2] for line in kept]
        assert lines == [machine, *(s.strip() for s in said)]
        assert all(line[10] == "T" and line[19:21] == "Z " for line in kept)
        assert warned == []

    def test_a_stalled_beat_reads_no_command_lines(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said, _warned, _record = self._beats(tmp_path, monkeypatch, True, [49, 50])
        assert [": running " in line for line in said] == [False, True, False]

    def test_says_when_the_watch_stopped_the_tests(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(memwatch, "error", lambda _line: None)
        _said, _warned, record = self._beats(tmp_path, monkeypatch, True, [100] * 4)
        last = record.read_text(encoding="utf-8").splitlines()[-1]
        assert last.endswith("Z memory watch 120s: stopping the test command")

    def test_a_write_that_works_again_carries_on(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        warned: list[str] = []
        monkeypatch.setattr(memwatch, "warn", warned.append)
        record = tmp_path / "late" / "record.txt"
        watch = MemoryWatch(WatchSettings(0, 1), proc=tmp_path / "none", record=record)
        watch(30.0, 10)
        watch(60.0, 10)
        record.parent.mkdir()
        watch(90.0, 10)
        assert len(warned) == 1
        assert " memory watch 90s: " in record.read_text(encoding="utf-8")

    @staticmethod
    def _beats(
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        writable: bool,
        shares: list[float | None],
    ) -> tuple[list[str], list[str], Path]:
        """Run a beat per stall share with ten tests under nextest."""
        tests = range(11, 21)
        rows: list[tuple[int, int, str, int | None]] = [(10, 1, "cargo-nextest", 1)]
        rows += [(pid, 10, "t", 1) for pid in tests]
        (tmp_path / "proc").mkdir()
        proc = _proc(tmp_path / "proc", rows)
        (proc / "cpuinfo").write_text("model name\t: AMD EPYC 9V45\n", encoding="utf-8")
        monkeypatch.setenv("ImageVersion", "20261111.635")
        for pid in tests:
            _start(proc, pid, 10, pid, "deps/a", "--exact", f"t{pid}", "--nocapture")
        said: list[str] = []
        warned: list[str] = []
        monkeypatch.setattr(memwatch, "info", said.append)
        monkeypatch.setattr(memwatch, "warn", warned.append)
        record = tmp_path / ("" if writable else "absent") / "record.txt"
        watch = MemoryWatch(
            WatchSettings(50, 4, 100),
            proc=proc,
            read_stall=_Feed(shares),
            read_refaults=lambda: None,
            read_available=lambda: 8 << 30,
            read_total=lambda: 16 << 30,
            record=record,
            kill=lambda _pid, _signum: None,
        )
        for n in range(len(shares)):
            watch((n + 1) * _HEARTBEAT, 10)
        return said, warned, record


class _Feed:
    """Cumulative stall seconds that give each heartbeat the share listed."""

    def __init__(self, shares: list[float | None]) -> None:
        self._values: list[float | None] = [0.0]
        total = 0.0
        for share in shares:
            if share is not None:
                total += share / 100 * _HEARTBEAT
            self._values.append(None if share is None else total)

    def __call__(self) -> float | None:
        return self._values.pop(0)


class _Refaults:
    """Cumulative refault counts that give each heartbeat the (anon, file) listed."""

    def __init__(self, deltas: list[tuple[int, int] | None]) -> None:
        self._values: list[Refaults | None] = [Refaults(1000, 1000)]
        anon, file = 1000, 1000
        for delta in deltas:
            if delta is not None:
                anon, file = anon + delta[0], file + delta[1]
            self._values.append(None if delta is None else Refaults(anon, file))

    def __call__(self) -> Refaults | None:
        return self._values.pop(0)


def _run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: WatchSettings,
    shares: list[float | None],
    *,
    available: int | None = 2 * 1024**3,
    total: int | None = 16 * 1024**3,
    refaults: list[tuple[int, int] | None] | None = None,
) -> tuple[MemoryWatch, list[tuple[int, int]], list[str], list[str]]:
    proc = _proc(tmp_path, [(10, 1, "cargo", 1024), (11, 10, "nextest", 4 * 1024**2)])
    kills: list[tuple[int, int]] = []
    said: list[str] = []
    errors: list[str] = []
    monkeypatch.setattr(memwatch, "info", said.append)
    monkeypatch.setattr(memwatch, "error", errors.append)
    watch = MemoryWatch(
        settings,
        proc=proc,
        read_stall=_Feed(shares),
        read_available=lambda: available,
        read_swap=lambda: None,
        read_total=lambda: total,
        read_refaults=(lambda: None) if refaults is None else _Refaults(refaults),
        read_disk=lambda: 9 * 1024**3,
        kill=lambda pid, signum: kills.append((pid, signum)),
    )
    for n in range(len(shares)):
        watch((n + 1) * _HEARTBEAT, 10)
    return watch, kills, said, errors


class TestWatch:
    @pytest.mark.parametrize(
        ("settings", "shares", "aborts"),
        [
            (WatchSettings(50, 3), [60, 50, 90], True),
            (WatchSettings(50, 3), [60, 60, 10, 60, 60, 60], True),
            (WatchSettings(50, 3), [60, 60, 49.9, 60, 60], False),
            (WatchSettings(50, 1), [10, 100], True),
            (WatchSettings(0, 1), [100, 100, 100], False),
            (WatchSettings(50, 1), [None, None], False),
        ],
    )
    def test_stops_only_on_a_held_stall(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        settings: WatchSettings,
        shares: list[float | None],
        aborts: bool,
    ) -> None:
        """Each aborting case reaches its count on its last heartbeat."""
        watch, kills, _said, errors = _run(tmp_path, monkeypatch, settings, shares)
        if not aborts:
            assert (watch.aborted, kills, errors) == (False, [], [])
            return
        assert watch.aborted
        assert len(errors) == 1
        assert f"{settings.abort_stall_percent}% or more" in errors[0]
        assert sorted(kills) == [(10, signal.SIGTERM), (11, signal.SIGTERM)]

    @pytest.mark.parametrize(
        ("settings", "available_gib", "total_gib", "aborts"),
        [
            pytest.param(WatchSettings(50, 2), 13.5, 16, False, id="plenty-free"),
            pytest.param(WatchSettings(50, 2), 3, 16, True, id="under-20pct"),
            pytest.param(WatchSettings(50, 2), 13.5, None, True, id="limit-unknown"),
            pytest.param(WatchSettings(50, 2, 100), 13.5, 16, True, id="stall-alone"),
        ],
    )
    def test_a_stall_counts_only_when_memory_is_short(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        settings: WatchSettings,
        available_gib: float,
        total_gib: int | None,
        aborts: bool,
    ) -> None:
        """Reclaim or compaction stalls with RAM free; only thrash loses the runner."""
        watch, kills, _said, errors = _run(
            tmp_path,
            monkeypatch,
            settings,
            [99, 99],
            available=int(available_gib * 1024**3),
            total=None if total_gib is None else total_gib * 1024**3,
        )
        assert watch.aborted is aborts
        assert bool(kills) is aborts
        assert len(errors) == int(aborts)

    @pytest.mark.parametrize(
        ("refaults", "mib", "aborts"),
        [
            pytest.param([(50_000, 9_000), (80_000, 9_000)], 1, True, id="swap-thrash"),
            pytest.param([(0, 90_000), (3, 120_000)], 1, False, id="page-cache-only"),
            pytest.param([(0, 0), (0, 0)], 1, False, id="neither"),
            pytest.param([(255, 0), (255, 0)], 1, False, id="under-the-floor"),
            pytest.param([(256, 0), (256, 0)], 1, True, id="at-the-floor"),
            pytest.param(
                [(50_000, 0), (0, 50_000)], 1, False, id="thrash-then-reclaim"
            ),
            pytest.param([None, None], 1, True, id="unreadable"),
            pytest.param([(2435, 331), (1328, 56)], 64, False, id="link-under-64mib"),
            pytest.param([(16_383, 0), (16_383, 0)], 64, False, id="under-64mib"),
            pytest.param([(16_384, 0), (16_384, 0)], 64, True, id="at-64mib"),
            pytest.param([None, None], 64, True, id="unreadable-at-64mib"),
        ],
    )
    def test_a_stall_counts_only_while_swapped_pages_come_back(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        refaults: list[tuple[int, int] | None],
        mib: int,
        aborts: bool,
    ) -> None:
        """Page-cache refaults alone are reclaim, and anon refaults are thrash."""
        monkeypatch.setattr(memwatch.mmap, "PAGESIZE", 4096)
        watch, kills, _said, errors = _run(
            tmp_path,
            monkeypatch,
            WatchSettings(30, 2, 100, mib),
            [100, 100],
            available=int(13.2 * 1024**3),
            total=int(15.3 * 1024**3),
            refaults=refaults,
        )
        assert watch.aborted is aborts
        assert bool(kills) is aborts
        assert len(errors) == int(aborts)

    def test_kills_what_is_left_a_heartbeat_later(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        watch, kills, said, _errors = _run(
            tmp_path, monkeypatch, WatchSettings(50, 1), [80, 80]
        )
        assert watch.aborted
        assert kills[:2] == [(10, signal.SIGTERM), (11, signal.SIGTERM)]
        assert kills[2:] == [(10, signal.SIGKILL), (11, signal.SIGKILL)]
        assert len(said) == 1

    def test_logs_memory_swap_stall_and_largest(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _watch, _kills, said, _errors = _run(
            tmp_path,
            monkeypatch,
            WatchSettings(50, 4),
            [25, None],
            refaults=[(12, 3400), None],
        )
        assert said == [
            "  memory watch 30s: 2.0 GiB available, swap unknown used, full stall"
            " 25%, refaults 12 anon, 3400 file, disk 9.0 GiB free; largest:"
            " nextest 4.0 GiB,"
            " cargo 0.0 GiB",
            "  memory watch 60s: 2.0 GiB available, swap unknown used, no PSI,"
            " refaults unknown, disk 9.0 GiB free; largest: nextest 4.0 GiB,"
            " cargo 0.0 GiB",
        ]

    @pytest.mark.parametrize(
        ("files", "said"),
        [
            (
                ("cpu", "io"),
                [
                    ", cpu wait 90%, io stall 5%, disk",
                    ", cpu wait 20%, io stall 100%, disk",
                ],
            ),
            (("cpu",), [", cpu wait 90%, disk", ", cpu wait 20%, disk"]),
            ((), ["refaults unknown, disk", "refaults unknown, disk"]),
        ],
    )
    def test_says_what_the_whole_machine_waited_on(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        files: tuple[str, ...],
        said: list[str],
    ) -> None:
        """Each line is over the time since the last reading, however long that was."""
        proc = _proc(tmp_path, [(10, 1, "cargo", 1)])
        (proc / "pressure").mkdir()

        def _waited(cpu: float, io: float) -> None:
            some_full = {"cpu": (cpu, 0), "io": (999, io)}
            for name in files:
                text = "".join(
                    f"{kind} avg10=0.00 avg60=0.00 avg300=0.00 total={int(s * 1e6)}\n"
                    for kind, s in zip(("some", "full"), some_full[name], strict=True)
                )
                (proc / "pressure" / name).write_text(text, encoding="utf-8")

        lines: list[str] = []
        monkeypatch.setattr(memwatch, "info", lines.append)
        _waited(5, 5)
        watch = MemoryWatch(
            WatchSettings(0, 1),
            proc=proc,
            read_stall=lambda: None,
            read_available=lambda: None,
            read_swap=lambda: None,
            read_total=lambda: None,
            read_refaults=lambda: None,
            clock=iter([100.0, 130.0, 170.0]).__next__,
        )
        # 30 s, then 40 s because listing the processes was slow.
        for beat, (cpu, io) in enumerate([(32, 6.5), (40, 60)], 1):
            _waited(cpu, io)
            watch(beat * _HEARTBEAT, 10)
        assert [text in line for text, line in zip(said, lines, strict=True)] == [
            True,
            True,
        ]

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            pytest.param("root-gone", [11], id="root-gone"),
            pytest.param("child-gone", [10], id="child-gone"),
            pytest.param("child-pid-reused", [10], id="child-pid-reused"),
            pytest.param(None, [10, 11], id="unchanged"),
        ],
    )
    def test_a_process_gone_before_the_signal_is_skipped(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        change: str | None,
        expected: list[int],
    ) -> None:
        """A child pid reused after the listing never gets the signal."""
        proc = _proc(tmp_path, [(10, 1, "cargo", 1), (11, 10, "t", 1)])
        child = proc / "11" / "stat"
        # Fields 5-21 sit between ppid and starttime (field 22).
        child.write_text("11 (t) S 10" + " 0" * 17 + " 5000 0", encoding="utf-8")
        sent: list[int] = []

        def kill(pid: int, _signum: int) -> None:
            if pid == 10 and change == "root-gone":
                raise ProcessLookupError
            if pid == 10 and change == "child-gone":
                child.unlink()
            if pid == 10 and change == "child-pid-reused":
                child.write_text("11 (u) S 1" + " 0" * 17 + " 9000 0", encoding="utf-8")
            sent.append(pid)

        monkeypatch.setattr(memwatch, "info", lambda _m: None)
        monkeypatch.setattr(memwatch, "error", lambda _m: None)
        watch = MemoryWatch(
            WatchSettings(50, 1),
            proc=proc,
            read_stall=_Feed([100]),
            read_available=lambda: None,
            read_swap=lambda: None,
            read_total=lambda: None,
            read_refaults=lambda: None,
            kill=kill,
        )
        watch(_HEARTBEAT, 10)
        assert (watch.aborted, sent) == (True, expected)
