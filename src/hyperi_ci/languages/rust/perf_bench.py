# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/perf_bench.py
# Purpose:   Instruction counts of criterion benchmarks under perf stat
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Count the user-space instructions each criterion benchmark runs.

Criterion picks its iteration count from timing, so a count over a normal
run moves with load. ``--test`` runs each benchmark once, so the count of
``<bench> --test --exact <id>`` repeats: one iteration plus harness start-up,
the same on both sides of a diff. Pinning the CPU and holding the bench host
are the caller's.
"""

import json
import os
import shutil
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from hyperi_ci.common import error, info, run_cmd, success

EVENT = "instructions:u"

# The kernel's CPU list for each core type on a hybrid CPU.
_PMU_CPUS = Path("/sys/bus/event_source/devices")
_HYBRID_PMUS = ("cpu_core", "cpu_atom")


@dataclass(frozen=True, slots=True)
class Count:
    """One benchmark's instruction count.

    Attributes:
        package: The bench target's package.
        target: The bench target's name.
        benchmark: The criterion benchmark id.
        instructions: User-space instructions retired.

    """

    package: str
    target: str
    benchmark: str
    instructions: int


def package_name(package_id: str) -> str:
    """Return the package name in a cargo ``package_id``.

    The forms are ``name 0.1.0 (source)`` (older cargo), ``url#name@0.1.0``,
    and ``url#0.1.0`` when the name is the url's last segment.
    """
    if " " in package_id:
        return package_id.split(" ", 1)[0]
    url, _, fragment = package_id.rpartition("#")
    if "@" in fragment:
        return fragment.split("@", 1)[0]
    return url.rstrip("/").rsplit("/", 1)[-1]


def bench_binaries(
    project_dir: Path,
    packages: list[str],
    benches: list[str],
    feature_args: list[str],
) -> dict[tuple[str, str], Path] | None:
    """Build the bench targets and map (package, target) to its executable.

    Returns:
        The executables, or None when the build failed or a requested target
        produced none.

    """
    cmd = ["cargo", "bench", "--no-run", "--message-format=json", *feature_args]
    for package in packages:
        cmd += ["--package", package]
    for bench in benches:
        cmd += ["--bench", bench]
    result = run_cmd(cmd, check=False, capture=True, cwd=project_dir)
    if result.returncode != 0:
        error("  perf-stat: cargo bench --no-run failed")
        if result.stderr:
            info(result.stderr[-2000:])
        return None
    found: dict[tuple[str, str], Path] = {}
    for line in (result.stdout or "").splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        target = message.get("target") or {}
        if message.get("executable") and "bench" in target.get("kind", []):
            key = (
                package_name(str(message.get("package_id", ""))),
                str(target["name"]),
            )
            found[key] = Path(message["executable"])
    missing = sorted(set(benches) - {target for _, target in found})
    if missing:
        error(f"  perf-stat: no executable for bench target(s) {', '.join(missing)}")
        return None
    return found


def benchmarks(binary: Path) -> list[str] | None:
    """Return the benchmark ids ``binary --list`` names, None when the listing fails."""
    result = run_cmd([str(binary), "--list"], check=False, capture=True)
    if result.returncode != 0:
        return None
    suffix = ": benchmark"
    lines = (result.stdout or "").splitlines()
    return [line.removesuffix(suffix) for line in lines if line.endswith(suffix)]


def _cpulist(text: str) -> set[int]:
    """Expand a kernel CPU list such as ``0-3,8``."""
    cpus: set[int] = set()
    for part in text.strip().split(","):
        if "-" in part:
            low, high = part.split("-", 1)
            cpus.update(range(int(low), int(high) + 1))
        elif part:
            cpus.add(int(part))
    return cpus


def pinned_pmus(
    affinity: set[int] | None = None, root: Path = _PMU_CPUS
) -> set[str] | None:
    """Return the hybrid PMUs the process may run on, None on a non-hybrid CPU."""
    allowed = affinity if affinity is not None else os.sched_getaffinity(0)
    pmus = {}
    for name in _HYBRID_PMUS:
        cpus_file = root / name / "cpus"
        if cpus_file.is_file():
            pmus[name] = _cpulist(cpus_file.read_text(encoding="utf-8"))
    if not pmus:
        return None
    return {name for name, cpus in pmus.items() if cpus & allowed}


def parse_perf(stderr: str, pmus: set[str] | None) -> int | None:
    """Return the count in perf stat's ``-x,`` output, None when a needed line is missing.

    On a hybrid CPU only the pinned PMUs' lines count, and each must have
    counted. Another PMU's ``<not counted>`` line is expected and skipped.
    """
    total = 0
    seen = False
    for fields in (line.split(",") for line in stderr.splitlines()):
        if len(fields) < 3 or "instructions" not in fields[2]:
            continue
        pmu = fields[2].split("/", 1)[0] if "/" in fields[2] else None
        if pmus is not None and pmu not in pmus:
            continue
        if not fields[0].isdigit():
            return None
        total += int(fields[0])
        seen = True
    return total if seen else None


def count(binary: Path, benchmark: str, pmus: set[str] | None) -> int | None:
    """Count one benchmark's instructions in a single criterion ``--test`` pass."""
    cmd = ["perf", "stat", "-x,", "-e", EVENT, "--", str(binary)]
    result = run_cmd(cmd + ["--test", "--exact", benchmark], check=False, capture=True)
    return parse_perf(result.stderr or "", pmus) if result.returncode == 0 else None


def run(
    project_dir: Path,
    packages: list[str],
    benches: list[str],
    feature_args: list[str],
) -> tuple[int, str]:
    """Count every selected benchmark.

    Returns:
        The exit code and the counts as JSON. Any failure exits 1: an empty
        result, a failed listing, a missing requested target, a duplicate id
        or a benchmark with no count.

    """
    if shutil.which("perf") is None:
        error("  perf-stat: perf is not installed")
        return 1, ""
    binaries = bench_binaries(project_dir, packages, benches, feature_args)
    if binaries is None:
        return 1, ""
    pmus = pinned_pmus()
    counts: list[Count] = []
    failed: list[str] = []
    for (package, target), path in sorted(binaries.items()):
        ids = benchmarks(path)
        if ids is None:
            failed.append(f"{package}/{target} (--list failed)")
            continue
        duplicates = sorted(i for i, n in Counter(ids).items() if n > 1)
        failed += [f"{package}/{target}/{i} (duplicate id)" for i in duplicates]
        for benchmark in dict.fromkeys(ids):
            instructions = count(path, benchmark, pmus)
            if instructions is None:
                failed.append(f"{package}/{target}/{benchmark} (no count)")
            else:
                counts.append(Count(package, target, benchmark, instructions))
    text = json.dumps([asdict(c) for c in counts], indent=2) + "\n"
    if not counts and not failed:
        failed.append("no criterion benchmarks found")
    if failed:
        error(f"  perf-stat: {'; '.join(failed)}")
        return 1, text
    success(f"  perf-stat: {len(counts)} benchmark(s) counted ({EVENT})")
    return 0, text
