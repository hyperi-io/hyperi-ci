# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/_jobs.py
# Purpose:   Cap cargo's parallel jobs by the memory the runner may use
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Cargo job count capped by memory as well as CPUs.

cargo runs one rustc per CPU regardless of memory, so a 16-CPU runner with a
16Gi limit gets OOM-killed. Setting ``CARGO_BUILD_JOBS`` reaches cargo and
every cargo subcommand tool alike.

Precedence: ``CARGO_BUILD_JOBS`` in the environment, then a numeric
``build.rust.jobs``, then a ``[build] jobs`` in any cargo config file. The
last is detected and nothing is set, since cargo ranks our env var above it.
"""

import os
import shutil
import tomllib
from collections.abc import Generator, Iterator, Mapping, MutableMapping
from contextlib import contextmanager
from pathlib import Path

from hyperi_ci.admission import admitted_budget
from hyperi_ci.common import info, warn
from hyperi_ci.config import CIConfig, shipped_default
from hyperi_ci.cpu import cpu_budget, cpu_model
from hyperi_ci.languages.rust.runner_fit import (
    JOBS_ENV,
    planned_gib_per_job,
    record_phase,
)
from hyperi_ci.memory import (
    CGROUP_ROOT,
    GIB,
    PROC_SELF_CGROUP,
    MemoryLimit,
    cgroup_v2_memory_stall,
    cgroup_v2_peak,
    cgroup_v2_peak_file,
    cgroup_v2_swap_peak,
    memory_limit,
)
from hyperi_ci.swap import ensure_free_runner_swap

_CONFIG_NAMES = ("config.toml", "config")
# The CARGO_BUILD_JOBS value the running stage chose under `jobs: auto`.
_AUTO: dict[str, str] = {}


def jobs_for(cpus: int, limit: MemoryLimit | None, gib_per_job: float) -> int:
    """Return the job count the CPUs and the memory limit both allow.

    Args:
        cpus: The CPU budget.
        limit: The memory limit, or None when nothing reported one.
        gib_per_job: Memory to plan for each concurrent rustc.

    Returns:
        At least 1, at most ``cpus``.

    """
    jobs = max(1, cpus)
    if limit is not None:
        jobs = min(jobs, int(limit.limit_bytes // (gib_per_job * GIB)))
    return max(1, jobs)


def cargo_config_files(start: Path, cargo_home: Path) -> Iterator[Path]:
    """Yield every existing cargo config file, in cargo's discovery order."""
    for directory in (start, *start.parents):
        for name in _CONFIG_NAMES:
            candidate = directory / ".cargo" / name
            if candidate.is_file():
                yield candidate
    for name in _CONFIG_NAMES:
        candidate = cargo_home / name
        if candidate.is_file():
            yield candidate


def config_file_setting_jobs(start: Path, cargo_home: Path) -> Path | None:
    """Return the first cargo config file that sets ``[build] jobs``.

    Args:
        start: The directory cargo runs in.
        cargo_home: ``$CARGO_HOME``.

    Returns:
        The file, or None when none sets it. An unreadable file is skipped,
        and cargo reports it when it runs.

    """
    for path in cargo_config_files(start, cargo_home):
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        build = data.get("build")
        if isinstance(build, dict) and "jobs" in build:
            return path
    return None


def _override(config: CIConfig) -> int | None:
    """Return ``build.rust.jobs`` as a count, or None for ``auto`` or a bad value."""
    value = config.setting("build.rust.jobs")
    if value == "auto":
        return None
    # bool is an int subclass, and HYPERCI_* parses "1" as True.
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return value
    warn(f"  build.rust.jobs: {value!r} is not auto or a count of 1 or more, ignored")
    return None


def _gib_per_job(
    config: CIConfig, environ: Mapping[str, str], *, coverage: bool = False
) -> float:
    """Return the per-job memory plan, the shipped value when the setting is unusable."""
    value = config.setting("build.rust.memory_per_job_gib")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        configured = float(value)
    else:
        configured = float(shipped_default("build.rust.memory_per_job_gib"))
        warn(
            f"  build.rust.memory_per_job_gib: {value!r} is not a positive number, "
            f"using {configured}"
        )
    planned = planned_gib_per_job(configured, config, environ, coverage=coverage)
    return planned or configured


def _budget(
    environ: Mapping[str, str], limit: MemoryLimit | None, cpus: int | None
) -> tuple[int, MemoryLimit | None]:
    """Return the CPU budget and memory limit cargo jobs are sized from."""
    grant = admitted_budget(environ)
    if cpus is None:
        cpus = grant.cpus if grant is not None else cpu_budget()
    limit = limit if limit is not None else memory_limit()
    if grant is not None:
        limit = grant.cap(limit)
    return cpus, limit


def cargo_jobs_env(
    config: CIConfig,
    environ: MutableMapping[str, str],
    *,
    cwd: Path | None = None,
    limit: MemoryLimit | None = None,
    cpus: int | None = None,
    swap_bytes: int | None = None,
) -> dict[str, str]:
    """Return the ``CARGO_BUILD_JOBS`` setting a Rust stage should run with.

    Args:
        config: Merged CI configuration.
        environ: The environment the stage runs in.
        cwd: The directory cargo runs in; the process cwd if None.
        limit: The memory limit; read from the host if None.
        cpus: The CPU budget; read from the host if None.
        swap_bytes: Active swap, logged beside the memory limit when known.

    Returns:
        ``{"CARGO_BUILD_JOBS": "<n>"}``, or empty when the job count is
        already chosen elsewhere.

    """
    _AUTO.clear()
    if existing := environ.get(JOBS_ENV):
        info(f"cargo jobs: {existing}, from {JOBS_ENV} in the environment")
        return {}

    if (override := _override(config)) is not None:
        info(f"cargo jobs: {override}, from build.rust.jobs")
        return {JOBS_ENV: str(override)}

    cargo_home = Path(environ.get("CARGO_HOME") or Path.home() / ".cargo")
    if found := config_file_setting_jobs(cwd or Path.cwd(), cargo_home):
        info(f"cargo jobs: from [build] jobs in {found}")
        return {}

    gib_per_job = _gib_per_job(config, environ)
    cpus, limit = _budget(environ, limit, cpus)
    jobs = jobs_for(cpus, limit, gib_per_job)
    memory = (
        f"{limit.gib:.1f} GiB memory limit from {limit.source}"
        if limit is not None
        else "no memory limit found"
    )
    if swap_bytes is not None:
        memory += f", {swap_bytes / GIB:.1f} GiB swap"
    info(
        f"cargo jobs: {jobs} ({memory}, {gib_per_job:g} GiB per job, CPU budget {cpus},"
        f" CPU {cpu_model() or 'unknown'})"
    )
    _AUTO[JOBS_ENV] = str(jobs)
    return {JOBS_ENV: str(jobs)}


def coverage_jobs_env(
    config: CIConfig,
    environ: Mapping[str, str] | None = None,
    *,
    limit: MemoryLimit | None = None,
    cpus: int | None = None,
) -> dict[str, str]:
    """Return a lower ``CARGO_BUILD_JOBS`` for a coverage run, or empty.

    Instrumented rustc takes more memory than a plain one, so on a free runner
    the coverage run plans at least ``free_coverage_memory_per_job_gib`` a job.
    Only a count the stage chose under ``jobs: auto`` is lowered.

    Args:
        config: Merged CI configuration.
        environ: The stage's environment, ``os.environ`` if None.
        limit: The memory limit, read from the host if None.
        cpus: The CPU budget, read from the host if None.

    Returns:
        ``{"CARGO_BUILD_JOBS": "<n>"}`` when the coverage plan allows fewer
        jobs than the stage runs, else empty.

    """
    source = os.environ if environ is None else environ
    current = source.get(JOBS_ENV)
    if current is None or current != _AUTO.get(JOBS_ENV):
        return {}
    gib_per_job = _gib_per_job(config, source, coverage=True)
    cpus, limit = _budget(source, limit, cpus)
    jobs = jobs_for(cpus, limit, gib_per_job)
    if jobs >= int(current):
        return {}
    info(f"cargo jobs for coverage: {jobs}, at {gib_per_job:g} GiB per job")
    return {JOBS_ENV: str(jobs)}


@contextmanager
def capped_cargo_jobs(
    config: CIConfig,
    environ: MutableMapping[str, str] | None = None,
    *,
    cwd: Path | None = None,
    limit: MemoryLimit | None = None,
    cpus: int | None = None,
) -> Generator[None]:
    """Set ``CARGO_BUILD_JOBS`` for the duration of a Rust stage.

    On a free runner swap is added first, so memory short of the build costs
    time instead of the job.

    Args:
        config: Merged CI configuration.
        environ: The environment to set it in; ``os.environ`` if None.
        cwd: As for :func:`cargo_jobs_env`.
        limit: As for :func:`cargo_jobs_env`.
        cpus: As for :func:`cargo_jobs_env`.

    Yields:
        Nothing; the setting is removed again on exit.

    """
    target = os.environ if environ is None else environ
    limit = limit if limit is not None else memory_limit()
    swap = ensure_free_runner_swap(limit.limit_bytes, target) if limit else None
    updates = cargo_jobs_env(
        config, target, cwd=cwd, limit=limit, cpus=cpus, swap_bytes=swap
    )
    target.update(updates)
    try:
        yield
    finally:
        for key in updates:
            target.pop(key, None)
        _AUTO.clear()


def log_free_disk(phase: str, mounts: tuple[Path, ...] | None = None) -> None:
    """Log free space on the workspace's filesystem and on ``/``, once each."""
    seen: set[int] = set()
    for mount in mounts or (Path.cwd(), Path("/")):
        device = mount.stat().st_dev
        if device in seen:
            continue
        seen.add(device)
        usage = shutil.disk_usage(mount)
        info(
            f"disk after {phase}: {mount} {usage.free / GIB:.1f} GiB free"
            f" of {usage.total / GIB:.1f} GiB"
        )


def log_peak_memory(
    phase: str,
    *,
    root: Path = CGROUP_ROOT,
    proc_self_cgroup: Path = PROC_SELF_CGROUP,
) -> None:
    """Log the job's peak memory so far and mark the phase in the runner-fit record.

    Nothing is logged where the host reports no peak. The phase is still marked,
    with no peak, so its length reaches the record.

    Args:
        phase: The build phase that just finished.
        root: The unified cgroup hierarchy mount.
        proc_self_cgroup: The file naming this process's cgroup.

    """
    peak = cgroup_v2_peak(root, proc_self_cgroup)
    record_phase(phase, peak)
    log_free_disk(phase)
    if peak is None:
        return
    source = cgroup_v2_peak_file(root, proc_self_cgroup)
    swap = cgroup_v2_swap_peak(root, proc_self_cgroup)
    swap_text = f", swap peak {swap / GIB:.1f} GiB" if swap is not None else ""
    stall = cgroup_v2_memory_stall(root, proc_self_cgroup)
    stall_text = (
        f", memory stall {stall.some_seconds:.1f}s some / {stall.full_seconds:.1f}s"
        f" full, {stall.oom_kills} OOM kills"
        if stall is not None
        else ""
    )
    info(
        f"memory peak after {phase}: {peak / GIB:.1f} GiB with page cache"
        f"{swap_text}{stall_text}"
        f" (cgroup v2 {source})"
    )
