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
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path

from hyperi_ci.common import error, info, run_cmd, success

EVENT = "instructions:u"


@dataclass(frozen=True, slots=True)
class Count:
    """One benchmark's instruction count.

    Attributes:
        binary: The bench target's name.
        benchmark: The criterion benchmark id.
        instructions: User-space instructions retired, None when perf had none.

    """

    binary: str
    benchmark: str
    instructions: int | None


def bench_binaries(project_dir: Path, benches: list[str]) -> dict[str, Path] | None:
    """Build the bench targets and map each name to its executable, None on failure."""
    cmd = ["cargo", "bench", "--no-run", "--message-format=json"]
    for bench in benches:
        cmd += ["--bench", bench]
    result = run_cmd(cmd, check=False, capture=True, cwd=project_dir)
    if result.returncode != 0:
        error("  perf-stat: cargo bench --no-run failed")
        if result.stderr:
            info(result.stderr[-2000:])
        return None
    found: dict[str, Path] = {}
    for line in (result.stdout or "").splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        target = message.get("target") or {}
        if message.get("executable") and "bench" in target.get("kind", []):
            found[str(target["name"])] = Path(message["executable"])
    return found


def benchmarks(binary: Path) -> list[str]:
    """Return the benchmark ids ``binary --list`` names."""
    result = run_cmd([str(binary), "--list"], check=False, capture=True)
    suffix = ": benchmark"
    lines = (result.stdout or "").splitlines()
    return [line.removesuffix(suffix) for line in lines if line.endswith(suffix)]


def parse_perf(stderr: str) -> int | None:
    """Return the count in perf stat's ``-x,`` output, None when it counted nothing.

    A hybrid CPU reports one line per core type (``cpu_core/instructions:u/``,
    ``cpu_atom/instructions:u/``), so every counted line is summed.
    """
    counted = [
        int(fields[0])
        for fields in (line.split(",") for line in stderr.splitlines())
        if len(fields) > 2 and "instructions" in fields[2] and fields[0].isdigit()
    ]
    return sum(counted) if counted else None


def count(binary: Path, benchmark: str) -> int | None:
    """Count one benchmark's instructions in a single criterion ``--test`` pass."""
    cmd = ["perf", "stat", "-x,", "-e", EVENT, "--", str(binary)]
    result = run_cmd(cmd + ["--test", "--exact", benchmark], check=False, capture=True)
    return parse_perf(result.stderr or "") if result.returncode == 0 else None


def run(project_dir: Path, benches: list[str]) -> tuple[int, str]:
    """Count every benchmark.

    Returns:
        The exit code (0 when every benchmark was counted) and the counts as JSON.

    """
    if shutil.which("perf") is None:
        error("  perf-stat: perf is not installed")
        return 1, ""
    binaries = bench_binaries(project_dir, benches)
    if binaries is None:
        return 1, ""
    counts = [
        Count(name, bench, count(path, bench))
        for name, path in sorted(binaries.items())
        for bench in benchmarks(path)
    ]
    text = json.dumps([asdict(c) for c in counts], indent=2) + "\n"
    if not counts:
        info("  perf-stat: no criterion benchmarks found, nothing to count")
        return 0, text
    missing = [f"{c.binary}/{c.benchmark}" for c in counts if c.instructions is None]
    if missing:
        error(f"  perf-stat: no count for {', '.join(missing)}")
        return 1, text
    success(f"  perf-stat: {len(counts)} benchmark(s) counted ({EVENT})")
    return 0, text
