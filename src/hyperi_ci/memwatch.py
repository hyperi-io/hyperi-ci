# Project:   HyperI CI
# File:      src/hyperi_ci/memwatch.py
# Purpose:   Log memory, disk and running tests during a test command, and stop it on a sustained stall
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Memory watch for a long test command on a Linux runner.

A free runner's tests share a cgroup with the runner agent, and swap lets them
outgrow RAM. When they thrash it the agent starves, GitHub loses the runner,
and it keeps no log of the step. Each heartbeat logs memory, swap, the share of
the interval every task spent stalled on memory, the pages faulted back in, free
disk, the largest processes and the tests running. A stall held for
``abort_after_samples`` heartbeats while swapped pages fault back in stops the
command, so the step ends with that log.

On a GitHub-hosted runner the same lines go to :data:`RECORD_FILE` under
``RUNNER_TEMP``, where a workflow step can upload them during the run and a lost
runner leaves them behind.
"""

import mmap
import os
import shutil
import signal
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from hyperi_ci.common import error, info, is_linux, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.cpu import cpu_model
from hyperi_ci.memory import (
    GIB,
    Refaults,
    available_memory,
    cgroup_v2_memory_stall,
    cgroup_v2_refaults,
    memory_limit,
    psi_total_seconds,
    swap_used,
)
from hyperi_ci.swap import HOST_ENV, MODE_ENV

PROC = Path("/proc")
RECORD_FILE = "hyperci-test-record.txt"
_TOP = 5
_RUNNING = 8
_KEY = "test.memory_watch"
_MIB = 1024**2
# What each line says of the whole machine: a runner agent starved of CPU or disk
# goes quiet with memory to spare.
_HOST_PRESSURE = {"cpu": ("some", "cpu wait"), "io": ("full", "io stall")}


@dataclass(frozen=True, slots=True)
class WatchSettings:
    """When the watch stops a command.

    Attributes:
        abort_stall_percent: Full-stall share of a heartbeat interval that
            counts toward stopping, 0 to never stop.
        abort_after_samples: Heartbeats in a row at or past it that stop the command.
        abort_below_available_percent: A heartbeat counts only while available
            memory is under this share of the memory limit, 100 to count on
            the stall alone.
        abort_min_anon_refault_mib: A heartbeat counts only while at least this
            much swapped memory came back over it.

    """

    abort_stall_percent: int
    abort_after_samples: int
    abort_below_available_percent: int = 20
    abort_min_anon_refault_mib: int = 1

    @classmethod
    def from_config(cls, config: CIConfig) -> "WatchSettings | None":
        """Return the settings, or None when the watch is off or not on Linux.

        ``enabled: auto`` turns it on for a free GitHub-hosted runner only.

        Raises:
            ValueError: The block is not a mapping, ``enabled`` is not true,
                false or auto, or a threshold is not a whole number in range.

        """
        block = config.get(_KEY)
        if block is not None and not isinstance(block, dict):
            raise ValueError(
                f"{_KEY} must be a mapping with `enabled: true`, got {block!r}"
            )
        enabled = config.setting(f"{_KEY}.enabled")
        if enabled == "auto":
            enabled = os.environ.get(MODE_ENV) == "free"
        elif not isinstance(enabled, bool):
            raise ValueError(
                f"{_KEY}.enabled must be true, false or auto, got {enabled!r}"
            )
        if not enabled:
            return None
        if not is_linux():
            info("  memory watch: Linux only, so it is off on this runner")
            return None
        percent = _whole(config, "abort_stall_percent", 0, 100)
        samples = _whole(config, "abort_after_samples", 1, None)
        scarce = _whole(config, "abort_below_available_percent", 1, 100)
        refault = _whole(config, "abort_min_anon_refault_mib", 1, None)
        return cls(percent, samples, scarce, refault)


def _whole(config: CIConfig, name: str, low: int, high: int | None) -> int:
    value = config.setting(f"{_KEY}.{name}")
    is_int = isinstance(value, int) and not isinstance(value, bool)
    if is_int and value >= low and (high is None or value <= high):
        return value
    bound = f"{low}-{high}" if high is not None else f"{low} or more"
    raise ValueError(f"{_KEY}.{name} must be a whole number {bound}, got {value!r}")


@dataclass(frozen=True, slots=True)
class Process:
    """One process as the watch saw it.

    Attributes:
        pid: Its pid.
        ppid: Its parent's pid.
        name: The kernel's name for it, at most 15 characters.
        rss: Resident memory in bytes, 0 where unreadable.
        start: Start time in clock ticks after boot, 0 where unreadable.

    """

    pid: int
    ppid: int
    name: str
    rss: int
    start: int = 0


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _process(proc: Path, pid: str) -> Process | None:
    stat = _read(proc / pid / "stat")
    if stat is None:
        return None
    # The name sits in parentheses and may itself hold spaces or ")".
    head, _, tail = stat.rpartition(")")
    fields = tail.split()
    if len(fields) < 2 or not fields[1].isdigit():
        return None
    rss = 0
    for line in (_read(proc / pid / "status") or "").splitlines():
        parts = line.split()
        if parts[:1] == ["VmRSS:"] and len(parts) > 1 and parts[1].isdigit():
            rss = int(parts[1]) * 1024
    # starttime is stat field 22, and fields opens at field 3.
    start = int(fields[19]) if len(fields) > 19 and fields[19].isdigit() else 0
    name = " ".join(head.partition("(")[2].split())
    return Process(int(pid), int(fields[1]), name, rss, start)


def processes(proc: Path = PROC) -> list[Process]:
    """Return every process readable under ``proc``, empty where it is absent."""
    if not proc.is_dir():
        return []
    found: list[Process] = []
    for entry in proc.iterdir():
        if entry.name.isdigit() and (seen := _process(proc, entry.name)) is not None:
            found.append(seen)
    return found


def tree(root: int, procs: Sequence[Process]) -> list[int]:
    """Return ``root`` and every descendant of it in ``procs``, parents first."""
    children: dict[int, list[int]] = {}
    for p in procs:
        children.setdefault(p.ppid, []).append(p.pid)
    order = [root]
    for pid in order:
        order.extend(children.get(pid, ()))
    return order


def running_tests(root: int, procs: Sequence[Process], proc: Path = PROC) -> list[str]:
    """Return the tests nextest is running under ``root``, longest-running first.

    nextest starts each test as ``<binary> --exact <test> --nocapture``. Only its
    own children count, because another tool's argument could be a secret and
    the record is not masked. ``cargo test`` runs its tests as threads, so none
    are named.
    """
    ours = set(tree(root, procs))
    nextest = {p.pid for p in procs if p.pid in ours and p.name == "cargo-nextest"}
    names: list[str] = []
    for p in sorted(procs, key=lambda p: p.start):
        if p.ppid not in nextest:
            continue
        argv = (_read(proc / str(p.pid) / "cmdline") or "").split("\0")
        if len(argv) > 3 and (argv[1], argv[3]) == ("--exact", "--nocapture"):
            names.append(" ".join(argv[2].split()))
    return names


def record_file() -> Path | None:
    """Return the file the lines are kept in, None off a GitHub-hosted runner."""
    temp = os.environ.get("RUNNER_TEMP")
    if not temp or os.environ.get(HOST_ENV) != "github-hosted":
        return None
    return Path(temp) / RECORD_FILE


def _disk_free() -> int | None:
    try:
        return shutil.disk_usage(Path.cwd()).free
    except OSError:
        return None


def _host_pressure(proc: Path) -> dict[str, float]:
    """Return the machine's CPU wait and disk stall so far, in seconds."""
    found = {}
    for name, (kind, _said) in _HOST_PRESSURE.items():
        text = _read(proc / "pressure" / name) or ""
        seconds = psi_total_seconds(text, kind)
        if seconds is not None:
            found[name] = seconds
    return found


def _machine(proc: Path, total: int | None) -> str:
    """Name the CPU, memory and image, to compare one lost runner with another."""
    cpu = cpu_model(proc / "cpuinfo") or "unknown"
    image = os.environ.get("ImageVersion") or "unknown"
    return f"{os.cpu_count()} CPUs, {cpu}, {_gib(total)} memory, image {image}"


def _gib(value: int | None) -> str:
    return "unknown" if value is None else f"{value / GIB:.1f} GiB"


def _cgroup_full_stall() -> float | None:
    stall = cgroup_v2_memory_stall()
    return None if stall is None else stall.full_seconds


def _available() -> int | None:
    # MemAvailable counts page cache as free and memory.high counts it as used.
    found = available_memory()
    return None if found is None else found.limit_bytes


def _total() -> int | None:
    found = memory_limit()
    return None if found is None else found.limit_bytes


class MemoryWatch:
    """A ``stream_cmd`` heartbeat that logs memory and stops a stalled command.

    Attributes:
        aborted: The watch stopped the command.

    """

    def __init__(
        self,
        settings: WatchSettings,
        *,
        proc: Path = PROC,
        read_stall: Callable[[], float | None] = _cgroup_full_stall,
        read_available: Callable[[], int | None] = _available,
        read_swap: Callable[[], int | None] = swap_used,
        read_total: Callable[[], int | None] = _total,
        read_refaults: Callable[[], Refaults | None] = cgroup_v2_refaults,
        read_disk: Callable[[], int | None] = _disk_free,
        record: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        kill: Callable[[int, int], None] = os.kill,
    ) -> None:
        """Take the stall and refault baselines the first heartbeat measures from.

        Args:
            settings: When to stop the command.
            proc: The procfs mount.
            read_stall: Seconds every task in the cgroup has been stalled on
                memory, cumulative, or None without PSI.
            read_available: Memory available, in bytes.
            read_swap: Swap in use, in bytes.
            read_total: The memory limit available is measured against, in bytes.
            read_refaults: Pages the cgroup has faulted back in, cumulative,
                or None where the kernel does not split anon from file.
            read_disk: Free space on the checkout's disk, in bytes.
            record: File each line is appended to, or None to log only.
            clock: The time in seconds, for the machine's CPU and disk waits.
            kill: Sends a signal to a pid.

        """
        self._settings = settings
        self._proc = proc
        self._read_stall = read_stall
        self._read_available = read_available
        self._read_swap = read_swap
        self._read_total = read_total
        self._read_refaults = read_refaults
        self._read_disk = read_disk
        self._record = record
        self._write_failed = False
        self._kill = kill
        self._last_elapsed = 0.0
        self._last_stall = read_stall()
        self._last_refaults = read_refaults()
        self._clock = clock
        self._last_pressure = (clock(), _host_pressure(proc))
        self._run = 0
        self.aborted = False
        self._keep(f"memory watch 0s: {_machine(proc, read_total())}")

    def __call__(self, elapsed: float, pid: int) -> None:
        """Log one sample, and stop the command once the stall has held.

        Args:
            elapsed: Seconds since the command started.
            pid: The command's pid.

        """
        procs = processes(self._proc)
        # SIGTERM went out a heartbeat ago, so whatever is left gets SIGKILL.
        if self.aborted:
            self._signal(pid, procs, signal.SIGKILL)
            return
        share = self._stall_share(elapsed)
        largest = sorted(procs, key=lambda p: p.rss, reverse=True)[:_TOP]
        top = ", ".join(f"{p.name} {_gib(p.rss)}" for p in largest)
        stall = "no PSI" if share is None else f"full stall {share:.0f}%"
        refaults = self._refaults()
        faulted = (
            "refaults unknown"
            if refaults is None
            else f"refaults {refaults.anon} anon, {refaults.file} file"
        )
        available = self._read_available()
        self._say(
            f"memory watch {elapsed:.0f}s: {_gib(available)} available,"
            f" swap {_gib(self._read_swap())} used, {stall}, {faulted},"
            f"{self._host_shares()}"
            f" disk {_gib(self._read_disk())} free; largest: {top}"
        )
        limit = self._settings.abort_stall_percent
        stalled = limit > 0 and share is not None and share >= limit
        # Reading a command line can fault its pages back in, so a stalled
        # beat skips it and stays able to stop the command.
        if not stalled:
            self._say_running(elapsed, running_tests(pid, procs, self._proc))
        # A stall with memory to spare, or with only page cache coming back,
        # is reclaim or compaction, not the thrash that loses a runner.
        minimum = self._settings.abort_min_anon_refault_mib * _MIB
        thrashing = refaults is None or refaults.anon * mmap.PAGESIZE >= minimum
        held = stalled and thrashing and self._short_of_memory(available)
        self._run = self._run + 1 if held else 0
        if self._run < self._settings.abort_after_samples:
            return
        scarce = self._settings.abort_below_available_percent
        error(
            f"memory watch: every task was stalled on memory for {limit}% or more"
            f" of {self._run} heartbeats running, with"
            f" {self._settings.abort_min_anon_refault_mib} MiB or more of swapped"
            f" pages faulting back in each and under {scarce}% of memory"
            " available, so the test"
            " command was stopped before the runner is lost. Cut the tests'"
            f" memory or concurrency, or raise {_KEY}.abort_stall_percent"
            " (0 never stops)."
        )
        self._keep(f"memory watch {elapsed:.0f}s: stopping the test command")
        self.aborted = True
        self._signal(pid, procs, signal.SIGTERM)

    def _say_running(self, elapsed: float, tests: Sequence[str]) -> None:
        if tests:
            more = len(tests) - _RUNNING
            rest = f" and {more} more" if more > 0 else ""
            named = ", ".join(tests[:_RUNNING])
            self._say(f"memory watch {elapsed:.0f}s: running {named}{rest}")

    def _say(self, line: str) -> None:
        info(f"  {line}")
        self._keep(line)

    def _keep(self, line: str) -> None:
        """Add a line to the record, warning at the first failed write only."""
        if self._record is None:
            return
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            with self._record.open("a", encoding="utf-8", newline="\n") as record:
                record.write(f"{now} {line}\n")
        except OSError as exc:
            if not self._write_failed:
                warn(f"  memory watch: {self._record} not written: {exc}")
            self._write_failed = True

    def _short_of_memory(self, available: int | None) -> bool:
        """Say whether available memory is under the scarcity share, or unknown."""
        total = self._read_total()
        if available is None or not total:
            return True
        scarce = self._settings.abort_below_available_percent
        return available * 100 < scarce * total

    def _refaults(self) -> Refaults | None:
        """Return the pages faulted back in since the last heartbeat."""
        now = self._read_refaults()
        before = self._last_refaults
        self._last_refaults = now
        if now is None or before is None:
            return None
        return Refaults(max(0, now.anon - before.anon), max(0, now.file - before.file))

    def _host_shares(self) -> str:
        """Say how much of the time since the last line the machine waited.

        Timed here, not by the heartbeat: a starved machine is slow to list its
        processes, and that wait would count against too short an interval.
        """
        was, before = self._last_pressure
        now, waited = self._last_pressure = (self._clock(), _host_pressure(self._proc))
        if now <= was:
            return ""
        shares = {
            name: (waited[name] - before[name]) / (now - was) * 100
            for name in waited
            if name in before
        }
        return "".join(
            f" {_HOST_PRESSURE[name][1]} {min(100.0, max(0.0, share)):.0f}%,"
            for name, share in shares.items()
        )

    def _stall_share(self, elapsed: float) -> float | None:
        now = self._read_stall()
        interval = elapsed - self._last_elapsed
        before = self._last_stall
        self._last_stall = now
        self._last_elapsed = elapsed
        if now is None or before is None or interval <= 0:
            return None
        return min(100.0, max(0.0, (now - before) / interval * 100))

    def _signal(self, pid: int, procs: Sequence[Process], signum: int) -> None:
        """Signal ``pid`` and the descendants in ``procs`` that still hold their pid.

        A descendant that exited since ``procs`` was read can have its pid
        reused, so one whose start time changed, or that is gone, is skipped.
        ``pid`` itself is the unreaped child, so its pid cannot be reused.
        """
        started = {p.pid: p.start for p in procs}
        for target in tree(pid, procs):
            if target != pid:
                now = _process(self._proc, str(target))
                if now is None or now.start != started.get(target):
                    continue
            try:
                self._kill(target, signum)
            except (ProcessLookupError, PermissionError):
                continue
