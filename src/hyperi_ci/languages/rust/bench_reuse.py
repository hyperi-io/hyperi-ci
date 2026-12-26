# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/bench_reuse.py
# Purpose:   Run a bench bundle's sides and write one row an arm
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Run a bundle ``table --build-only`` wrote, interleaved, and compare by arm.

The sides run in ABBA blocks (before, after, after, before, then any floor
rebuilds), three blocks by default, so each side gets six reads. A first
baseline runs six blocks, so its noise floor comes from 12 reads. Rows join by
id. The arms that must be present come from the BEFORE revision's committed
``docs/performance.tsv``, never the candidate's, so a candidate can add arms
but drops one only on the owner's approval. Each arm is gated on the larger of
its own noise floor and the one that TSV committed. Both sides of an arm must
report the same input fingerprint, so a speed change is never two different
corpora. Pinning, the lease and the load check stay with the caller.
"""

import csv
import fnmatch
import hashlib
import io
import json
import math
import os
import re
import secrets
import socket
import statistics
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from hyperi_ci.common import announce, error, info, run_cmd, success, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import bench_load, bench_tsv, gungraun
from hyperi_ci.languages.rust.bench_bundle import (
    BASELINE_TSV,
    FLOOR_SIDES,
    HARNESSES,
    LOCK,
    MANIFEST,
    PROOF,
    READS_DIR,
    RECHECK_SIDES,
    SIDES,
    SUMS,
    BundleError,
    baseline_reads,
    check_sums,
    harness,
    missing_lock,
    restore_run_dir,
    run_dir,
)
from hyperi_ci.languages.rust.bench_config import (
    ROW_PREFIX,
    BenchBlock,
    BenchConfigError,
    load_block,
    parse_record,
)

REPEATS = 3
# A baseline's noise floor reads 12 runs of the AFTER side.
FIRST_BASELINE_REPEATS = 6
ABBA = ("before", "after", "after", "before")
RECHECK = "recheck-"
GUNGRAUN_ARGS = ("--bench", "--default-tool=perf", "--output-format=json")
# Each bench target writes its static inventory as `<target>-inventory.jsonl`.
INVENTORY_SUFFIX = "-inventory.jsonl"
# gungraun's perf tool keeps a benchmark's stdout, so the harness appends its
# BENCH_ROW lines to this file in the home instead.
ROWS = "bench-rows.jsonl"
ROWS_ENV = "BENCH_ROWS_FILE"
FIXTURES_ENV = "BENCH_FIXTURES"
# gungraun exits 0 with no summaries when this matches no benchmark.
FILTER_ENV = "GUNGRAUN_FILTER"
# Regression thresholds on the per-repeat delta range, in percent.
REGRESSION_PASS = 2.0
REGRESSION_REWORK = 5.0
# A required non-resettable arm has no net row, so a sink can dilute a regression
# under the bands. Its whole-arm median at or over this goes to the owner.
NON_RESETTABLE_DISPOSITION = 1.0
# An arm with a noise or build floor over this, in percent, is ungated.
GATE_FLOOR = 1.0
# A read spanning fewer ticks than this is inconclusive, and N is raised to span
# twice it. A pinned CPU's SMT sibling may be busy for the larger of a share of
# the read's ticks and a tick count (benchmarks.md, Measurement).
MIN_TICKS = 200
SIBLING_SHARE = 0.01
SIBLING_TICKS = 2
# A cold arm reads once a process, so one read sums P processes of it. P grows until
# the candidate's summed ticks span COLD_TICKS, and an arm still short at
# MAX_PROCESSES is below the floor.
COLD_TICKS = 2 * MIN_TICKS
MAX_PROCESSES = 200
COLD_SHORT = f"{MAX_PROCESSES} cold processes span under {COLD_TICKS} ticks"
BELOW_FLOOR = "below_floor"
CANDIDATE = "after"
# The harness proof's arms whose counts read the instruction counter's floor.
PROOF_FILTER = "*::setup_only::*"
PROOF_ARMS = ("bare", "burnt")
# Instructions burnt may differ from bare on a host before the proof has no reading.
PROOF_TOLERANCE = 256
# The harness sets this when BENCH_N overrides the counts. Only absent or JSON false
# is a gate reading.
DIAGNOSIS_KEY = "diagnosis_n"
SPLIT = "inconclusive (halves split, rerun)"
# A median delta past the larger floor but under twice the build floor is settled
# by one more comparison, both revisions rebuilt in one fresh path.
NEAR_FLOOR = "near build floor: recheck"
RECHECK_NEUTRAL = "neutral (recheck inside the larger floor)"
RECHECK_REVERSED = "inconclusive (recheck reversed, remeasure the build floor)"
FLOOR_RAISED = "remeasured after opposite-direction recheck"
# An owner-approved decode test lets a whole row compare across a new expected digest.
EQUIVALENT = "output changed: equivalent"
EXPECT_DIFFERS = "expected digest differs"
STATIC_VIEW = bench_tsv.STATIC_VIEW
STATIC_COLD = bench_tsv.STATIC_COLD
# A win whose warm-count rise passes this share of the counted saving waits on the
# owner, so work moved into the warm iteration can't buy it (benchmarks.md, Measurement).
WARM_RISE_SHARE = 0.05
# Observed fields that must match across the sides for the arm to compare.
COMPARABLE = (
    # ``digest`` is the run's sum, which moves with N, so only ``expect`` compares.
    ("expect", "expected digest"),
    ("state_digest", "start state digest"),
    ("end_state_digest", "end state digest"),
    (STATIC_COLD, "cold flag"),
    ("resettable", "resettable flag"),
    ("host", "host"),
    ("schedule", "call schedule"),
)
# Observed fields a Gungraun arm must report on both sides, else the row is unknown.
KNOWN = (
    ("expect", "expected digest"),
    ("state_digest", "start state digest"),
    ("end_state_digest", "end state digest"),
    (STATIC_COLD, "cold flag"),
    ("resettable", "resettable flag"),
)
JOB_ENV = "HYPERI_JOB_ID"
# Set by `hyperi-ai remote run` when the job won its host's bench lease.
LEASE_ENV = "HYPERI_BENCH_LEASE"
DIFFERS = "fingerprint differs"
INCOMPARABLE = "incomparable"
NEW_BASELINE = "new baseline, owner's disposition"
RESCHEDULED = "schedule changed: new baseline"
COLUMNS = (
    "id",
    "row_kind",
    "status",
    "verdict",
    "gate",
    "unit",
    "n",
    "b",
    "before",
    "after",
    "delta_pct",
    "delta_min",
    "delta_max",
    "pairs",
    "recheck_delta_pct",
    "sink_arm",
    "noise_floor",
    "before_noise_floor",
    "build_floor",
    "net_floor",
    "fingerprint",
    "expect_before",
    "expect_after",
    "equivalent_test",
    "view_id_before",
    "view_id_after",
    "before_revision",
    "after_revision",
    "runner_before",
    "runner_after",
    "overlay",
)


class ReuseError(RuntimeError):
    """The bundle can't be compared."""


@dataclass(slots=True)
class SideRun:
    """One run of one side.

    Attributes:
        values: Value an operation per row id.
        fingerprints: Input fingerprint per row id.
        meta: Every record's fields per row id, and the source that made it.
        inventory: The ids the static inventory lists.
        observed: The ids teardown or a metric reported.
        ticks: The pinned CPUs' ticks teardown observed per row id.
        hosts: The host teardown observed per row id, None when it wrote none.
        side: The side's name, which its directory doesn't have while it runs.

    """

    values: dict[str, float] = field(default_factory=dict)
    fingerprints: dict[str, str] = field(default_factory=dict)
    meta: dict[str, dict[str, Any]] = field(default_factory=dict)
    inventory: set[str] = field(default_factory=set)
    observed: set[str] = field(default_factory=set)
    ticks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    hosts: dict[str, Mapping[str, str] | None] = field(default_factory=dict)
    side: str = ""


@dataclass(slots=True)
class ColdPlan:
    """How many processes each cold arm's read sums.

    Attributes:
        processes: P per arm, from the before side's committed reads file or
            set by this run.
        fixed: The arms the before side's baseline requires, which never
            calibrate from nothing.
        floored: The fingerprint per arm the before side's reads file records
            below the floor.
        below_floor: The arms below the floor in this run, which read nothing.
        restart: P changed or an arm left the floor, so every side reads again.

    """

    processes: dict[str, int] = field(default_factory=dict)
    fixed: frozenset[str] = frozenset()
    floored: dict[str, str] = field(default_factory=dict)
    below_floor: set[str] = field(default_factory=set)
    restart: bool = False

    def skips(self, row_id: str, side: str, fingerprint: str | None) -> bool:
        """Return whether a side skips the arm's cold reads as below the floor.

        A committed below-floor arm at ``MAX_PROCESSES`` is skipped while its
        fingerprint matches, and the candidate side marks it below the floor.
        """
        if row_id in self.below_floor:
            return True
        recorded = self.floored.get(row_id)
        if recorded is None or self.processes.get(row_id) != MAX_PROCESSES:
            return False
        if fingerprint != recorded:
            return False
        if side == CANDIDATE:
            self.below_floor.add(row_id)
        return True


@dataclass(frozen=True, slots=True)
class Arm:
    """One arm to compare.

    Attributes:
        id: The arm id.
        unit: What one operation is.
        required: False for a sink arm the baseline doesn't require.

    """

    id: str
    unit: str
    required: bool = True


@dataclass(frozen=True, slots=True)
class Deltas:
    """One arm's deltas from its ABBA reads, in percent.

    Attributes:
        pairs: The pair deltas in run order, two a block.
        split: The first and second pairs' medians differ by more than the
            noise floor.

    """

    pairs: tuple[float, ...]
    split: bool

    @property
    def median(self) -> float:
        """Return the pair deltas' median, the middle two's mean when even."""
        return statistics.median(self.pairs)


def required_arms(side_dir: Path) -> list[Arm]:
    """Return the required arms the side's committed baseline TSV lists."""
    rows = bench_tsv.read_rows(side_dir / BASELINE_TSV)
    if not rows:
        raise ReuseError(
            f"{side_dir.name} has no row in a committed {BASELINE_TSV} "
            "(--first-baseline builds the first one)"
        )
    arms = {
        r["id"]: Arm(r["id"], r.get("unit", ""))
        for r in rows
        if r.get("required", "").lower() == "true"
        and not (r.get("dropped_reason") or "").strip()
    }
    if not arms:
        raise ReuseError(f"{side_dir.name}'s {BASELINE_TSV} marks no arm required")
    return sorted(arms.values(), key=lambda a: a.id)


def committed_floors(side_dir: Path) -> dict[str, float]:
    """Return the noise floor, in percent, the side's baseline TSV commits per arm.

    An arm with an empty ``noise_floor`` has none.

    Raises:
        ReuseError: A ``noise_floor`` is not a number.

    """
    floors: dict[str, float] = {}
    for r in bench_tsv.read_rows(side_dir / BASELINE_TSV):
        if r["row_kind"] == bench_tsv.NET:
            continue
        text = (r.get("noise_floor") or "").strip()
        if not text:
            continue
        try:
            floors[r["id"]] = float(text)
        except ValueError:
            raise ReuseError(
                f"{side_dir.name}'s {BASELINE_TSV}: {r['id']} has noise_floor {text!r}"
            ) from None
    return floors


def committed_processes(side_dir: Path) -> dict[str, int]:
    """Return the processes each cold arm's read sums, per the side's committed reads.

    The reads files are the ones the baseline TSV's ``run_id`` values name,
    committed beside it. A missing file records none.

    Raises:
        ReuseError: A reads file is not JSON or a count is not an integer.

    """
    processes: dict[str, int] = {}
    for path, log in _committed_reads(side_dir):
        try:
            counts = {str(k): int(v) for k, v in (log.get("processes") or {}).items()}
        except (AttributeError, TypeError, ValueError):
            raise ReuseError(
                f"{side_dir.name}'s {path.name}: unreadable process counts"
            ) from None
        if any(count < 1 for count in counts.values()):
            raise ReuseError(f"{side_dir.name}'s {path.name}: a process count under 1")
        processes.update(counts)
    return processes


def committed_floored(side_dir: Path) -> dict[str, str]:
    """Return the fingerprint of each arm the side's committed reads put below the floor.

    The fingerprint is the arm's whole row in the baseline TSV, empty when it
    has none.

    Raises:
        ReuseError: A reads file's ``below_floor`` is not a list of ids.

    """
    floored: set[str] = set()
    for path, log in _committed_reads(side_dir):
        ids = log.get(BELOW_FLOOR) or []
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise ReuseError(f"{side_dir.name}'s {path.name}: unreadable {BELOW_FLOOR}")
        floored |= set(ids)
    prints = {
        r["id"]: r.get("fingerprint") or ""
        for r in bench_tsv.read_rows(side_dir / BASELINE_TSV)
        if r["row_kind"] == bench_tsv.WHOLE
    }
    return {i: prints.get(i, "") for i in sorted(floored)}


def _committed_reads(side_dir: Path) -> Iterator[tuple[Path, dict[str, Any]]]:
    """Yield each committed reads file the side's baseline TSV names, parsed.

    Raises:
        ReuseError: A reads file is not a JSON object.

    """
    for name in baseline_reads(side_dir):
        path = side_dir / name
        if not path.is_file():
            continue
        try:
            log = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            log = None
        if not isinstance(log, dict):
            raise ReuseError(f"{side_dir.name}'s {path.name}: not a JSON object")
        yield path, log


def larger(*values: float | None) -> float | None:
    """Return the largest value given, None when every one is None."""
    known = [v for v in values if v is not None]
    return max(known) if known else None


def floor_rise(own: float | None, before: float | None) -> str | None:
    """Return the verdict when the candidate's floor rose past the gate, else None.

    A candidate floor over the gate where the baseline's is at or under it
    makes the row inconclusive until the owner's disposition at the PR.
    """
    if own is None or before is None or own <= GATE_FLOOR or before > GATE_FLOOR:
        return None
    return (
        f"inconclusive (noise floor {own:.3f}% over {GATE_FLOOR:g}% "
        f"against {before:.3f}% at baseline, owner's call)"
    )


def _block(side_dir: Path) -> BenchBlock:
    raw = (
        yaml.safe_load((side_dir / ".hyperi-ci.yaml").read_text(encoding="utf-8")) or {}
    )
    block = load_block(CIConfig(_raw=raw))
    if block is None:
        raise ReuseError(f"{side_dir.name} has no bench: block")
    return block


def bench_key(summary: Mapping[str, object]) -> str:
    """Return the row id gungraun's summary names: ``module_path::id``.

    gungraun-runner writes the benchmark's own id beside its module path, and a
    benchmark with no id has the module path alone.
    """
    path = str(summary.get("module_path") or "")
    bench_id = summary.get("id")
    if bench_id is None:
        return path
    return f"{path}::{bench_id}" if path else str(bench_id)


def filter_matches(pattern: str, key: str) -> bool:
    """Return whether a ``GUNGRAUN_FILTER`` pattern matches a gungraun key.

    gungraun matches the whole key case-sensitively with ``*``, ``?``, ``[...]``
    and a backslash escape, which becomes a one-character class here. An
    escaped ``!`` stays bare, because fnmatch reads ``[!]`` as three literals.
    """
    escaped = re.sub(r"\\(.)", lambda m: "!" if m[1] == "!" else f"[{m[1]}]", pattern)
    return fnmatch.fnmatchcase(key, escaped)


def escape_key(key: str) -> str:
    """Return a ``GUNGRAUN_FILTER`` pattern that matches only ``key``."""
    return re.sub(r"([\\*?\[\]!])", r"\\\1", key)


def sum_cpus(
    row_id: str, reads: Sequence[Sequence[Mapping[str, Any]]]
) -> list[dict[str, Any]]:
    """Return a cold read's pinned CPUs with each process's ticks summed.

    Empty when any process recorded no CPU, so the read stays unsampled. A CPU
    with no SMT sibling keeps a null busy count.

    Raises:
        ReuseError: The processes ran on different CPUs, or disagree on whether
            one has an SMT sibling.

    """
    if not all(reads):
        return []
    first = sorted(c["cpu"] for c in reads[0])
    summed = {c["cpu"]: dict(c) for c in reads[0]}
    for cpus in reads[1:]:
        if sorted(c["cpu"] for c in cpus) != first:
            raise ReuseError(f"{row_id}'s processes ran on different CPUs")
        for cpu in cpus:
            total = summed[cpu["cpu"]]
            total["interval_ticks"] += cpu["interval_ticks"]
            busy = (total["sibling_busy_ticks"], cpu["sibling_busy_ticks"])
            if None in busy and busy != (None, None):
                raise ReuseError(f"{row_id}'s processes disagree on an SMT sibling")
            total["sibling_busy_ticks"] = None if None in busy else sum(busy)
    return list(summed.values())


def unrequested(
    arms: Sequence[Arm],
    meta: Mapping[str, Mapping[str, Mapping[str, Any]]],
    pattern: str,
    gungraun: frozenset[str],
) -> set[str]:
    """Return the ids of the arms a ``GUNGRAUN_FILTER`` pattern leaves out.

    An arm matches on its inventory's ``bench_key``, else its id. An arm from a
    command source, or one no side reported, is always requested.
    """
    skipped: set[str] = set()
    for arm in arms:
        fields = meta["after"].get(arm.id) or meta["before"].get(arm.id) or {}
        if str(fields.get("source")) not in gungraun:
            continue
        if not filter_matches(pattern, str(fields.get("bench_key") or arm.id)):
            skipped.add(arm.id)
    return skipped


def host_id(hostname: str) -> str:
    """Return the id that stands in for ``hostname``, empty when it is empty.

    A public repo commits the reads file, so the name itself is never written.
    """
    if not hostname:
        return ""
    return f"host-{hashlib.sha384(hostname.encode('utf-8')).hexdigest()[:8]}"


def records(
    lines: Iterator[str] | Sequence[str],
) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield (record kind, fields) for every BENCH_ROW line, each one validated.

    A ``host`` has its ``hostname`` replaced by its ``host_id``.
    """
    for line in lines:
        if line.startswith(ROW_PREFIX):
            kind, data = parse_record(line)
            host = data.get("host")
            if isinstance(host, dict) and "hostname" in host:
                name = host_id(str(host["hostname"]))
                data = {**data, "host": {**host, "hostname": name}}
            yield kind, data


def fingerprints(output: str) -> dict[str, str]:
    """Return the input fingerprint per id from observed and result BENCH_ROW lines."""
    return {
        str(data["id"]): str(data["fingerprint"])
        for kind, data in records(output.splitlines())
        if kind in ("observed", "result") and data.get("fingerprint") is not None
    }


def gungraun_counts(
    output: str, n_of: Mapping[str, int], ids: Mapping[str, str] | None = None
) -> dict[str, float]:
    """Return instructions an operation per row id from gungraun's perf JSON lines.

    Args:
        output: gungraun's stdout.
        n_of: Operations an iteration per row id.
        ids: The row id per gungraun key, from the inventory's ``bench_key``. A
            key it doesn't name is its own row id.

    """
    if ids is None:
        ids = {}
    counts: dict[str, float] = {}
    for line in output.splitlines():
        if not line.startswith("{"):
            continue
        summary = json.loads(line)
        total = 0.0
        for profile in summary.get("profiles", []):
            if profile.get("tool") != "Perf":
                continue
            for part in profile["data"]["parts"]:
                for event, got in part["metrics"].items():
                    if "instructions" in event:
                        total += got["values"]["new"]["value"]
        key = bench_key(summary)
        row_id = ids.get(key, key)
        counts[row_id] = total / n_of.get(row_id, 1)
    return counts


def key_ids(meta: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """Return the row id per gungraun key the inventory names in ``bench_key``.

    Raises:
        ReuseError: Two rows name the same key.

    """
    ids: dict[str, str] = {}
    for row_id, fields in meta.items():
        key = fields.get("bench_key")
        if key is None:
            continue
        key = str(key)
        if ids.get(key, row_id) != row_id:
            raise ReuseError(f"rows {ids[key]} and {row_id} both name bench_key {key}")
        ids[key] = row_id
    return ids


def inventory_lines(path: Path) -> list[str]:
    """Return the inventory file's lines as BENCH_ROW lines of record ``inventory``.

    The file holds inventory records only, so a line may leave out the prefix
    and the record field.

    Raises:
        BenchConfigError: A line is not a JSON object.

    """
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        try:
            data = json.loads(raw.removeprefix(ROW_PREFIX))
        except json.JSONDecodeError as exc:
            raise BenchConfigError([f"{path.name}: not JSON: {exc.msg}"]) from exc
        if not isinstance(data, dict):
            raise BenchConfigError([f"{path.name}: a line is not a JSON object"])
        data.setdefault("record", "inventory")
        lines.append(ROW_PREFIX + json.dumps(data))
    return lines


def check_insensitive(row_id: str, data: Mapping[str, Any]) -> None:
    """Raise ReuseError for an arm marked insensitive that declares a worker thread.

    The inventory's ``threads`` names the workers beside the bench's own thread,
    so any name makes 2+ threads. Spin, park and poll loops let sibling-core load
    move such an arm's count, so it can't skip the sibling check.
    """
    threads = data.get("threads")
    if (
        data.get("interference_sensitive") is False
        and isinstance(threads, list)
        and threads
    ):
        raise ReuseError(
            f"{row_id} declares worker threads {threads} and"
            " interference_sensitive false"
        )


def check_gate_reading(row_id: str, data: Mapping[str, Any]) -> None:
    """Raise ReuseError for a record from a diagnosis run, not a gate reading."""
    if DIAGNOSIS_KEY in data and data[DIAGNOSIS_KEY] is not False:
        raise ReuseError(
            f"{row_id} has {DIAGNOSIS_KEY} {json.dumps(data[DIAGNOSIS_KEY])}:"
            " a diagnosis run (BENCH_N), not a gate reading"
        )


def _collect(run: SideRun, source: str, lines: Sequence[str]) -> None:
    for kind, data in records(lines):
        row_id = str(data["id"])
        check_gate_reading(row_id, data)
        if kind == "inventory":
            check_insensitive(row_id, data)
        meta = run.meta.setdefault(row_id, {"source": source})
        skip = (
            ("record", "value", "view_id", "cold")
            if kind == "inventory"
            else ("record", "value", "cpus")
        )
        meta.update({k: v for k, v in data.items() if k not in skip})
        if kind == "inventory":
            if "view_id" in data:
                meta[STATIC_VIEW] = data["view_id"]
            if "cold" in data:
                meta[STATIC_COLD] = inventory_cold(row_id, data)
            run.inventory.add(row_id)
            continue
        run.observed.add(row_id)
        if kind == "observed":
            # An empty list marks an observed row that recorded no pinned CPU.
            run.ticks[row_id] = data.get("cpus", [])
            run.hosts[row_id] = data.get("host")
        if kind == "result":
            run.values[row_id] = float(data["value"])
        if data.get("fingerprint") is not None:
            run.fingerprints[row_id] = str(data["fingerprint"])


def _gungraun_into(
    run: SideRun,
    side_dir: Path,
    source: str,
    env: Mapping[str, str],
    pattern: str = "",
    binary: Path | None = None,
) -> list[str]:
    """Run one gungraun source once into ``run``, filtered by ``pattern`` if given.

    ``binary`` runs another bench than the side's ``bin/<source>``, homed
    beside it. Returns the ids it counted.

    Raises:
        ReuseError: The run failed, or reported no benchmark with no filter set.

    """
    if binary is None:
        binary = side_dir / "bin" / source
        home = side_dir / "gungraun-home" / source
    else:
        home = binary.parent / "gungraun-home"
    home.mkdir(parents=True, exist_ok=True)
    rows = home / ROWS
    rows.unlink(missing_ok=True)
    for stale in home.glob(f"*{INVENTORY_SUFFIX}"):
        stale.unlink()
    cmd = [
        str(binary),
        *GUNGRAUN_ARGS,
        "--home",
        str(home),
        "--workspace-root",
        str(side_dir),
    ]
    run_env = {**env, ROWS_ENV: str(rows)}
    if pattern:
        run_env[FILTER_ENV] = pattern
    result = run_cmd(cmd, check=False, capture=True, env=run_env)
    if result.returncode != 0:
        raise ReuseError(f"{run.side}/{source}: gungraun exited {result.returncode}")
    for inventory in sorted(home.glob(f"*{INVENTORY_SUFFIX}")):
        _collect(run, source, inventory_lines(inventory))
    if rows.is_file():
        _collect(run, source, rows.read_text(encoding="utf-8").splitlines())
    _collect(run, source, (result.stdout or "").splitlines())
    n_of = {i: int(m["n"]) for i, m in run.meta.items() if "n" in m}
    counts = gungraun_counts(result.stdout or "", n_of, key_ids(run.meta))
    # A filter aimed at one bench target matches nothing in the others.
    if not counts and not (pattern or os.environ.get(FILTER_ENV)):
        raise ReuseError(f"{run.side}/{source}: gungraun reported no benchmark")
    for row_id, value in counts.items():
        run.values[row_id] = value
        run.observed.add(row_id)
        run.meta.setdefault(row_id, {"source": source})
    return list(counts)


def check_cold_n(row_id: str, meta: Mapping[str, Any]) -> None:
    """Raise ReuseError for a cold arm whose inventory ``n`` isn't the integer 1."""
    n = meta.get("n")
    if type(n) is not int or n != 1:
        raise ReuseError(
            f"{row_id} is cold with n {json.dumps(n)}: a cold arm runs n 1"
        )


def inventory_cold(row_id: str, data: Mapping[str, Any]) -> bool:
    """Return the inventory line's ``cold`` flag, after checking a cold arm's ``n``.

    Raises:
        ReuseError: The flag isn't a boolean, or a cold arm's ``n`` isn't 1.

    """
    cold = data["cold"]
    if type(cold) is not bool:
        raise ReuseError(
            f"{row_id}'s inventory cold is {json.dumps(cold)}, not a boolean"
        )
    if cold:
        check_cold_n(row_id, data)
    return cold


def check_cold_flag(row_id: str, meta: Mapping[str, Any]) -> None:
    """Raise ReuseError for an observed ``cold`` flag that isn't the inventory's.

    An inventory line without the flag marks a warm arm.
    """
    seen = meta.get("cold")
    if seen is None:
        return
    static = bench_tsv.is_cold(meta)
    if seen is not static:
        raise ReuseError(
            f"{row_id} observed cold {json.dumps(seen)},"
            f" its static inventory says {json.dumps(static)}"
        )


def unconfirmed_arms(arm_ids: Iterable[str], proof_why: str) -> dict[str, str]:
    """Return why each arm is unconfirmed, by id: every arm when there's no proof."""
    return {arm_id: proof_why for arm_id in sorted(set(arm_ids))} if proof_why else {}


def _cold_read(
    run: SideRun,
    side_dir: Path,
    source: str,
    env: Mapping[str, str],
    row_id: str,
    plan: ColdPlan,
) -> None:
    """Replace a cold arm's read with the sum of P processes that run it alone.

    An arm with no P calibrates it, and the candidate side raises a P whose
    summed ticks are short (``_grows``). A process whose observed ``cold``
    flag isn't the inventory's fails the read. The row's value is the sum
    divided by P. An arm below the floor reads nothing.

    Raises:
        ReuseError: A required arm has no committed P, a process ran nothing,
            observed a cold flag its inventory doesn't, or the processes
            disagree on the fingerprint or CPUs.

    """
    count = plan.processes.get(row_id)
    if count is None and row_id in plan.fixed:
        raise ReuseError(
            f"{row_id} is cold and before's baseline records no process count:"
            " recalibrate the baseline"
        )
    pattern = escape_key(str(run.meta[row_id].get("bench_key") or row_id))
    parts: list[SideRun] = []
    target = count or 1
    while len(parts) < target:
        part = SideRun(side=run.side)
        _gungraun_into(part, side_dir, source, env, pattern)
        if row_id not in part.values:
            raise ReuseError(f"{run.side}/{source}: {row_id} ran alone reads none")
        check_cold_flag(row_id, part.meta[row_id])
        parts.append(part)
        if len(parts) == target and _grows(row_id, parts, count, run.side):
            target += 1
    prints = {p.fingerprints[row_id] for p in parts if row_id in p.fingerprints}
    if len(prints) > 1:
        raise ReuseError(f"{run.side}: {row_id}'s fingerprint changed by process")
    short = _short(row_id, parts)
    _set_processes(row_id, len(parts), count, plan, run.side, short=short)
    run.meta[row_id].update(parts[0].meta[row_id])
    run.fingerprints.pop(row_id, None)
    if prints:
        run.fingerprints[row_id] = prints.pop()
    run.ticks.pop(row_id, None)
    run.hosts[row_id] = parts[0].hosts.get(row_id)
    if row_id in plan.below_floor:
        run.values.pop(row_id, None)
        return
    run.values[row_id] = sum(p.values[row_id] for p in parts) / len(parts)
    ticks = [p.ticks.get(row_id) for p in parts]
    if all(t is not None for t in ticks):
        run.ticks[row_id] = sum_cpus(row_id, [t for t in ticks if t is not None])


def _short(row_id: str, parts: Sequence[SideRun]) -> bool | None:
    """Return whether the processes' summed ticks span under ``COLD_TICKS``.

    None when a process recorded no pinned CPU, so nothing spans.
    """
    ticks = [p.ticks.get(row_id) for p in parts]
    if not all(ticks):
        return None
    summed = sum_cpus(row_id, [t for t in ticks if t])
    return min(c["interval_ticks"] for c in summed) < COLD_TICKS


def _grows(row_id: str, parts: Sequence[SideRun], count: int | None, side: str) -> bool:
    """Return whether the read takes one more process.

    It does while it's short of ``COLD_TICKS`` under ``MAX_PROCESSES``, on an
    arm with no P or on the candidate side. A candidate read with no pinned CPU
    keeps its P.

    Raises:
        ReuseError: An arm with no P recorded no pinned CPU to calibrate on.

    """
    if count is not None and side != CANDIDATE:
        return False
    short = _short(row_id, parts)
    if short is None and count is None:
        raise ReuseError(f"{row_id} is cold and records no pinned CPU to calibrate on")
    return bool(short) and len(parts) < MAX_PROCESSES


def _set_processes(
    row_id: str,
    taken: int,
    count: int | None,
    plan: ColdPlan,
    side: str,
    *,
    short: bool | None,
) -> None:
    """Record the read's P, and whether the run reads every side again.

    A candidate read still short at ``MAX_PROCESSES`` puts the arm below the
    floor. A raised P, or a committed below-floor arm the candidate now spans,
    restarts the run so every side reads at the same P.
    """
    plan.processes[row_id] = taken
    if side != CANDIDATE:
        return
    if short and taken >= MAX_PROCESSES:
        plan.below_floor.add(row_id)
        return
    if count is not None and taken != count:
        info(
            f"  bench table: {row_id} raises P {count} to {taken}, every side reads again"
        )
        plan.restart = True
    if plan.floored.pop(row_id, None) is not None:
        plan.restart = True


def proof_mismatch(proof: Mapping[str, Mapping[str, int]]) -> str:
    """Return why burnt and bare disagree on a host, empty when within tolerance."""
    for host, bare in proof.get("counter_floor", {}).items():
        burnt = proof.get("burnt_floor", {}).get(host)
        if burnt is None:
            return f"no setup proof reading: no burnt count on {host}"
        if abs(burnt - bare) > PROOF_TOLERANCE:
            return (
                f"no setup proof reading: burnt {burnt}, bare {bare} on {host},"
                f" {abs(burnt - bare)} apart, over {PROOF_TOLERANCE}"
            )
    return ""


def proof_reading(
    side_dir: Path, manifest: Mapping[str, Any], bad: Sequence[str]
) -> tuple[dict[str, dict[str, int]], str]:
    """Return the after side's proof fields and why there's no reading.

    On the harness a proof that didn't build, is missing, fails its sums or
    reads burnt and bare more than ``PROOF_TOLERANCE`` apart leaves the run
    unconfirmed, records no counts and never rejects the bundle. Off the
    harness there's no proof and the rows stand.

    Args:
        side_dir: The bundle's after side.
        manifest: That side's manifest.
        bad: Its files under ``proof/`` that fail MD5SUMS.

    Returns:
        The ``counter_floor`` and ``burnt_floor`` fields, and why there's no
        reading, empty when there is one or the side is off the harness.

    """
    if manifest.get("proof_error"):
        return {}, f"no setup proof reading: {manifest['proof_error']}"
    if bad:
        return {}, f"no setup proof reading: the proof fails {SUMS}: {', '.join(bad)}"
    lock = side_dir / LOCK
    try:
        on_harness = bool(manifest.get("proof")) or (
            lock.is_file() and bool(harness(lock.read_text(encoding="utf-8"))[1])
        )
    except (BundleError, OSError, ValueError, KeyError) as exc:
        return {}, f"no setup proof reading: {exc}"
    if not on_harness:
        repo = manifest.get("repo") or "this repo"
        warn(
            f"  bench table: {repo} is not on {' or '.join(HARNESSES)}: no setup proof"
        )
        return {}, ""
    if not (side_dir / PROOF / PROOF).is_file():
        return {}, "no setup proof reading: the bundle has no proof executable"
    proof, why = read_proof(side_dir)
    if why:
        return {}, why
    mismatch = proof_mismatch(proof)
    if mismatch:
        warn(f"  bench table: {mismatch}")
        return {}, mismatch
    return proof, ""


def read_proof(side_dir: Path) -> tuple[dict[str, dict[str, int]], str]:
    """Run the harness proof's setup_only arms once and return its reads-file fields.

    Returns ``counter_floor`` and ``burnt_floor``, each ``{host: count}``, and
    why there's no reading, empty when there is one. The host is the ``host_id``
    the bare arm observed, else this machine's.
    """
    proof_dir = side_dir / PROOF
    runner = side_dir / "runner" / gungraun.RUNNER
    if not runner.is_file():
        runner = proof_dir / gungraun.RUNNER
    env = {
        **fixtures_env(side_dir),
        "PATH": f"{runner.parent}{os.pathsep}{os.environ.get('PATH', '')}",
        gungraun.RUNNER_ENV: str(runner),
    }
    run = SideRun(side=side_dir.name)
    try:
        _gungraun_into(run, side_dir, PROOF, env, PROOF_FILTER, proof_dir / PROOF)
    except (
        ReuseError,
        BenchConfigError,
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:
        return {}, f"no setup proof reading: {exc}"
    counts: dict[str, int] = {}
    host = ""
    for arm in PROOF_ARMS:
        suffix = f"::setup_only::{arm}"
        found = [
            i
            for i in run.values
            if str(run.meta[i].get("bench_key") or i).endswith(suffix)
        ]
        if len(found) != 1:
            return {}, f"no setup proof reading: {len(found)} setup_only {arm} rows"
        n = run.meta[found[0]].get("n")
        if n != 1:
            return {}, f"no setup proof reading: setup_only {arm} has n {n}, needs 1"
        # gungraun_counts reads a missing instructions metric as 0.
        value = run.values[found[0]]
        if not math.isfinite(value) or value <= 0:
            return {}, f"no setup proof reading: setup_only {arm} counted {value}"
        counts[arm] = round(value)
        if arm == "bare":
            host = str((run.hosts.get(found[0]) or {}).get("hostname") or "")
    host = host or host_id(socket.gethostname())
    fields = {
        "counter_floor": {host: counts["bare"]},
        "burnt_floor": {host: counts["burnt"]},
    }
    return fields, ""


def fixtures_env(side_dir: Path) -> dict[str, str]:
    """Return ``BENCH_FIXTURES`` for a bench process run from ``side_dir``.

    The side's ``fixtures/``, else an empty ``corpus/`` made beside it, because
    bench-harness's ``config()`` panics when it finds no corpus and the bundle
    has none beside its executables.
    """
    fixtures = side_dir / "fixtures"
    if not fixtures.is_dir():
        fixtures = side_dir / "corpus"
        fixtures.mkdir(exist_ok=True)
    return {FIXTURES_ENV: str(fixtures)}


def run_side(
    side_dir: Path, block: BenchBlock, plan: ColdPlan | None = None, name: str = ""
) -> SideRun:
    """Run every source of one side once.

    ``name`` is the side's name, the directory's own by default.

    Every source gets ``BENCH_FIXTURES`` from ``fixtures_env``. A gungraun
    source also gets ``BENCH_ROWS_FILE``, emptied before the run and read after it.
    A gungraun arm its inventory marks ``cold`` is read again from processes that
    run it alone (``_cold_read``), P of them per ``plan``, and has no value when
    it's below the floor (``ColdPlan.skips``). An observed ``cold`` flag that
    isn't the inventory's fails the side (``check_cold_flag``).
    """
    if plan is None:
        plan = ColdPlan()
    run = SideRun(side=name or side_dir.name)
    runner_dir = side_dir / "runner"
    shared = fixtures_env(side_dir)
    env = {
        **shared,
        "PATH": f"{runner_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        gungraun.RUNNER_ENV: str(runner_dir / gungraun.RUNNER),
    }
    for source in block.sources:
        if source.kind == "command":
            result = run_cmd(
                list(source.run),
                check=False,
                capture=True,
                cwd=side_dir / "cmd" / source.name,
                env=shared,
            )
            if result.returncode != 0:
                raise ReuseError(
                    f"{run.side}/{source.name}: run exited {result.returncode}"
                )
            _collect(run, source.name, (result.stdout or "").splitlines())
            continue
        counted = _gungraun_into(run, side_dir, source.name, env)
        for row_id in counted:
            check_cold_flag(row_id, run.meta[row_id])
            if not bench_tsv.is_cold(run.meta[row_id]):
                continue
            if plan.skips(row_id, run.side, run.fingerprints.get(row_id)):
                run.values.pop(row_id, None)
                run.ticks.pop(row_id, None)
                continue
            _cold_read(run, side_dir, source.name, env, row_id, plan)
    for row_id, meta in sorted(run.meta.items()):
        static, seen = meta.get(STATIC_VIEW), meta.get("view_id")
        if static is not None and seen is not None and str(static) != str(seen):
            raise ReuseError(
                f"{run.side}: {row_id} observed view id {seen}, "
                f"its static inventory says {static}"
            )
    return run


def fingerprint_check(
    seen: Mapping[str, set[str]], allow_missing: bool
) -> tuple[str, bool, str]:
    """Return the status, whether it fails, and the fingerprint for one arm.

    Args:
        seen: The fingerprints each side reported over its repeats.
        allow_missing: Pass an arm a side reported no fingerprint for.

    """
    for side, prints in seen.items():
        if len(prints) > 1:
            return f"fingerprint changes between repeats on {side}", True, ""
    missing = [side for side, prints in seen.items() if not prints]
    if missing:
        where = " and ".join(missing)
        if allow_missing:
            return f"ok (no fingerprint on {where})", False, ""
        return f"no fingerprint on {where}", True, ""
    found = {side: next(iter(prints)) for side, prints in seen.items()}
    if len(set(found.values())) > 1:
        status = f"{DIFFERS} (before {found['before']}, after {found['after']})"
        return status, True, ""
    return "ok", False, next(iter(found.values()))


def steady_sources(manifests: Mapping[str, Mapping[str, Any]]) -> set[str]:
    """Return the sources whose fixture records both sides select the same way.

    That needs equal fixture hashes and equal, non-null selection trees. A
    fingerprint that differs on any other source is a new baseline, not a failure.
    """
    before, after = manifests["before"], manifests["after"]
    if before.get("fixtures") != after.get("fixtures"):
        return set()
    old = before.get("selection_trees") or {}
    new = after.get("selection_trees") or {}
    return {name for name, tree in new.items() if tree and old.get(name) == tree}


def _field(meta: Mapping[str, Any], key: str) -> str:
    value = meta.get(key)
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, Mapping):
        # A host with an unreadable part compares as unreported, so host_rules
        # reports it instead of a host difference.
        if not all(value.values()):
            return ""
        return json.dumps(value, sort_keys=True)
    return "" if value is None else str(value)


def unknown(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """Return each field a Gungraun arm leaves unreported, with the sides missing it.

    An unreported value is never equal to anything, so the row can't be judged.
    """
    sides = {"before": before, "after": after}
    reasons = []
    for key, name in (*KNOWN, ("view_id", "view id")):
        missing = [
            side
            for side, meta in sides.items()
            if not (
                bench_tsv.view_id(meta, gungraun=True)
                if key == "view_id"
                else _field(meta, key)
            )
        ]
        if missing:
            reasons.append(f"{name} unknown on {_sides(missing)}")
    return reasons


def incomparable(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """Return each field that differs across the sides and makes a new baseline.

    Only a field both sides report can differ: a side without it predates it.
    """
    reasons = []
    for key, name in COMPARABLE:
        old, new = _field(before, key), _field(after, key)
        if old and new and old != new:
            reasons.append(f"{name} differs")
    return reasons


def equivalent_refusal(
    differences: Sequence[str], *, rescheduled: bool, net: bool
) -> str:
    """Return why an approved decode test can't make a row compare, empty when it can.

    It applies only to a whole row whose sole Comparable difference is the
    expected digest. A net row stays incomparable, because a changed output
    changes what the sink does.
    """
    if net:
        return "a net row stays incomparable"
    others = [d for d in differences if d != EXPECT_DIFFERS]
    if rescheduled:
        others.insert(0, "schedule changed")
    if others:
        return ", ".join(others)
    return "" if EXPECT_DIFFERS in differences else "expected digest matches"


def spread_pct(values: Sequence[float]) -> float | None:
    """Return ``100 x (max - min) / median``, None when the median is zero."""
    middle = statistics.median(values)
    return 100 * (max(values) - min(values)) / middle if middle else None


def _change(before: float, after: float) -> float:
    if not before:
        raise ValueError("a before read is zero")
    return 100 * (after - before) / before


def abba_deltas(
    before: Sequence[float], after: Sequence[float], noise: float
) -> Deltas:
    """Return one arm's deltas from reads taken in ABBA blocks.

    Reads ``2k`` and ``2k + 1`` of each side come from block ``k``, so its pairs
    are the first A with the first B and the second B with the second A. Drift
    and interference on one read a block both move those halves apart, and the
    reads can't tell which, so halves more than the noise floor apart are split.

    Raises:
        ValueError: The sides differ in read count, the count is odd, or a
            before read is zero.

    """
    if len(before) != len(after) or len(before) % 2:
        raise ValueError(f"{len(before)} before and {len(after)} after reads")
    first: list[float] = []
    second: list[float] = []
    pairs: list[float] = []
    for k in range(0, len(before), 2):
        first.append(_change(before[k], after[k]))
        second.append(_change(before[k + 1], after[k + 1]))
        pairs += [first[-1], second[-1]]
    split = abs(statistics.median(first) - statistics.median(second)) > noise
    return Deltas(tuple(pairs), split)


def verdict(pairs: Sequence[float], noise: float, build: float | None) -> str:
    """Return the standard's verdict on one arm's per-repeat deltas, in percent.

    A win needs the whole range below zero by more than the larger of the noise
    and build floors, so with no build floor measured it stays unproven.
    """
    low, high = min(pairs), max(pairs)
    if high < -max(noise, build or 0.0):
        return "win" if build is not None else "pass, win unproven (no build floor)"
    if high < REGRESSION_PASS:
        return "pass"
    if low >= REGRESSION_REWORK:
        return "rework"
    if low >= REGRESSION_PASS:
        return "owner's call"
    return "inconclusive"


def gate(noise: float | None, build: float | None, net: float | None = None) -> str:
    """Return whether one arm is gated, and the floors that ungate it.

    A net row (an arm less its sink arm) is gated on its net floor alone.
    """
    if net is not None:
        if net > GATE_FLOOR:
            return f"ungated (net floor {net:.3f}% over {GATE_FLOOR:g}%)"
        return "gated" if build is not None else "gated (no build floor)"
    floors = (("noise", noise), ("build", build))
    over = [
        f"{name} floor {value:.3f}%"
        for name, value in floors
        if value is not None and value > GATE_FLOOR
    ]
    if over:
        return f"ungated ({' and '.join(over)} over {GATE_FLOOR:g}%)"
    if noise is None:
        return "ungated (no noise floor)"
    return "gated" if build is not None else "gated (no build floor)"


def less_sink(
    reads: Mapping[str, Sequence[float]],
    sink: Mapping[str, Sequence[float]],
    sink_arm: str,
) -> dict[str, list[float]]:
    """Return each side's reads less the sink-only arm's read from the same run.

    A fixed sink cost shrinks a percentage, so an arm whose output the sink
    drops is judged on what it adds over the sink alone.

    Raises:
        ValueError: The sink-only arm has a different read count on a side, or
            a read is at or below the sink's.

    """
    net: dict[str, list[float]] = {}
    for side, got in reads.items():
        if not got:
            net[side] = []
            continue
        floor = sink.get(side, ())
        if len(floor) != len(got):
            raise ValueError(
                f"sink arm {sink_arm} has {len(floor)} of {len(got)} reads on {side}"
            )
        net[side] = [value - s for value, s in zip(got, floor, strict=True)]
        if any(value <= 0 for value in net[side]):
            raise ValueError(f"{side} reads at or below sink arm {sink_arm}")
    return net


def _manifest(side_dir: Path) -> dict[str, Any]:
    return json.loads((side_dir / MANIFEST).read_text(encoding="utf-8"))


def _pct(value: float | None) -> str:
    return "" if value is None else f"{value:.3f}"


type Cpus = Sequence[Mapping[str, Any]]


@dataclass(slots=True)
class _Runs:
    values: dict[str, dict[str, list[float]]]
    prints: dict[str, dict[str, set[str]]]
    meta: dict[str, dict[str, dict[str, Any]]]
    inventory: dict[str, set[str]]
    observed: dict[str, set[str]]
    # Each read's pinned CPUs, None with no observed row, empty with no cpus on it.
    ticks: dict[str, dict[str, list[Cpus | None]]]
    # Each read's host, beside its ticks, None when it has none.
    hosts: dict[str, dict[str, list[Mapping[str, str] | None]]]
    # Each read's warm count, beside its ticks, None when it has none.
    warm: dict[str, dict[str, list[object]]]
    # Each read's place in the run order, counted across every side.
    seq: dict[str, dict[str, list[int]]]


def host_rules(
    reads: Mapping[str, Sequence[tuple[Cpus | None, Mapping[str, str] | None]]],
) -> list[str]:
    """Return why an arm's hosts make it inconclusive, empty when they don't.

    Args:
        reads: Each read's pinned CPUs and host per side. A read with neither
            ran on the job's host.

    """
    unreadable: dict[str, set[str]] = defaultdict(set)
    missing: set[str] = set()
    for side, side_reads in reads.items():
        for cpus, host in side_reads:
            if host is not None:
                unreadable[side] |= {part for part, got in host.items() if not got}
            elif cpus:
                missing.add(side)
    reasons = [
        f"host unreadable ({', '.join(sorted(parts))}) on {side}"
        for side, parts in sorted(unreadable.items())
        if parts
    ]
    if missing:
        where = _sides(sorted(missing))
        reasons.append(f"an observed row with cpus but no host on {where}")
    return reasons


@dataclass(frozen=True, slots=True)
class TickCheck:
    """What one arm's reads show on their pinned CPUs, as the sides they show it on.

    Attributes:
        unread: A read has no observed row, so the rules don't apply to it.
        unsampled: A read's observed row recorded no pinned CPU.
        short: A read spans under ``MIN_TICKS``.
        busy: A sibling was busy past ``sibling_limit``.
        light: A short read's sibling was busy, within its limit.
        void: A short read voids the CPU time alone (see ``_arm_ticks``).
        no_sibling: A pinned CPU has no SMT sibling, so its check was skipped.

    """

    unread: tuple[str, ...] = ()
    unsampled: tuple[str, ...] = ()
    short: tuple[str, ...] = ()
    busy: tuple[str, ...] = ()
    light: tuple[str, ...] = ()
    void: bool = False
    no_sibling: bool = False


def sibling_limit(interval_ticks: int) -> float:
    """Return the busy ticks a sibling may have: 1% of the read's, at least 2."""
    return max(SIBLING_SHARE * interval_ticks, SIBLING_TICKS)


def check_ticks(reads: Mapping[str, Sequence[Cpus | None]]) -> TickCheck:
    """Return what each side's reads show on their pinned CPUs.

    Args:
        reads: Each read's pinned CPUs per side, None for a read with no
            observed row and empty for an observed row that recorded none.

    """
    found: dict[str, list[str]] = {
        "unread": [],
        "unsampled": [],
        "short": [],
        "busy": [],
        "light": [],
    }
    no_sibling = False
    for side, side_reads in reads.items():
        flags: set[str] = set()
        for cpus in side_reads:
            if cpus is None:
                flags.add("unread")
                continue
            if not cpus:
                flags.add("unsampled")
                continue
            short = any(c["interval_ticks"] < MIN_TICKS for c in cpus)
            if short:
                flags.add("short")
            for cpu in cpus:
                if cpu["sibling_cpu"] is None:
                    no_sibling = True
                    continue
                busy = cpu["sibling_busy_ticks"]
                if busy > sibling_limit(cpu["interval_ticks"]):
                    flags.add("busy")
                elif busy and short:
                    flags.add("light")
        for flag in flags:
            found[flag].append(side)
    return TickCheck(
        unread=tuple(found["unread"]),
        unsampled=tuple(found["unsampled"]),
        short=tuple(found["short"]),
        busy=tuple(found["busy"]),
        light=tuple(found["light"]),
        no_sibling=no_sibling,
    )


def predates_cpus(rows: Mapping[str, Sequence[Cpus | None]]) -> bool:
    """Return whether a side observed rows and none of them recorded a pinned CPU.

    A harness that writes ``cpus`` writes them on every observed row, so a side
    without any was built with an older harness and never gains them on a rerun.
    """
    observed = [cpus for reads in rows.values() for cpus in reads if cpus is not None]
    return bool(observed) and not any(observed)


def _sides(sides: Sequence[str]) -> str:
    return " and ".join(sides)


def tick_rules(
    own: TickCheck, replay: TickCheck | None, *, sink_only: bool
) -> tuple[str | None, str, list[str]]:
    """Return an arm's inconclusive reason, its provisional note and status notes.

    Args:
        own: The arm's own reads.
        replay: Its sink-only arm's reads, where a net row is judged.
        sink_only: The arm is another arm's sink-only arm, so a short read
            doesn't make it inconclusive.

    """
    reasons = []
    if own.unsampled:
        reasons.append(f"an observed row without cpus on {_sides(own.unsampled)}")
    if own.short and not sink_only:
        reasons.append(
            f"a read under {MIN_TICKS} ticks on {_sides(own.short)},"
            f" raise N to span {2 * MIN_TICKS}"
        )
    if own.busy:
        reasons.append(f"sibling busy on {_sides(own.busy)}")
    provisional = ""
    no_sibling = own.no_sibling
    if replay is not None:
        no_sibling = no_sibling or replay.no_sibling
        if replay.unsampled:
            reasons.append(
                f"a sink arm observed row without cpus on {_sides(replay.unsampled)}"
            )
        if replay.busy:
            reasons.append(f"sink arm sibling busy on {_sides(replay.busy)}")
        if replay.light and not replay.busy:
            provisional = (
                f" (provisional: a sink arm read under {MIN_TICKS} ticks with its"
                " sibling busy, rerun the arm once, then owner's disposition)"
            )
    notes = []
    if own.unread:
        notes.append(f"tick rules not applied on {_sides(own.unread)}: no observed row")
    if own.void:
        notes.append("short read: CPU-time void")
    if no_sibling:
        notes.append("sibling check skipped: no SMT sibling")
    reason = f"inconclusive ({'; '.join(reasons)}, rerun)" if reasons else None
    return reason, provisional, notes


def _arm_ticks(
    runs: _Runs,
    row_id: str,
    sides: Sequence[str],
    *,
    skip: Sequence[str] = (),
    prefix: str = "",
) -> TickCheck:
    """Return what an arm's reads show on its sides, less the ``skip`` ones.

    Neither a short read nor a busy sibling voids the count of an instruction
    arm that every side declares ``interference_sensitive: false``. They'd still
    void its CPU time. ``prefix`` picks the recheck's reads.
    """
    found = check_ticks(
        {s: runs.ticks[prefix + s].get(row_id, []) for s in sides if s not in skip}
    )
    metas = [runs.meta[prefix + side].get(row_id, {}) for side in sides]
    if not all(
        meta.get("interference_sensitive") is False and _counts_instructions(meta)
        for meta in metas
    ):
        return found
    return replace(found, short=(), busy=(), light=(), void=bool(found.short))


def _run_all(
    out: Path,
    sides: Sequence[str],
    repeats: int,
    order: Sequence[str] | None = None,
    start: int = 0,
    plan: ColdPlan | None = None,
) -> _Runs:
    """Run each side ``repeats`` times in ``order``, ABBA then the floors by default.

    Each read's place in the run order counts on from ``start``. Every side's
    cold reads share ``plan``, so a P calibrated on one side holds for the rest.
    A candidate read that raises P drops every read so far and starts again, so
    both sides read at one P. Each restart raises a P or takes an arm off the
    floor, so the restarts end.
    """
    if plan is None:
        plan = ColdPlan()
    blocks = {side: _block(out / side) for side in sides}
    if order is None:
        order = (*ABBA, *(side for side in sides if side not in SIDES))
    while True:
        plan.restart = False
        runs = _read_sides(out, blocks, order, repeats, start, plan)
        if not plan.restart:
            return runs


def _read_sides(
    out: Path,
    blocks: Mapping[str, BenchBlock],
    order: Sequence[str],
    repeats: int,
    start: int,
    plan: ColdPlan,
) -> _Runs:
    """Run each side ``repeats`` times in ``order``, stopping when ``plan`` restarts."""
    sides = tuple(blocks)
    runs = _Runs(
        values={side: defaultdict(list) for side in sides},
        prints={side: defaultdict(set) for side in sides},
        meta={side: {} for side in sides},
        inventory={side: set() for side in sides},
        observed={side: set() for side in sides},
        ticks={side: defaultdict(list) for side in sides},
        hosts={side: defaultdict(list) for side in sides},
        warm={side: defaultdict(list) for side in sides},
        seq={side: defaultdict(list) for side in sides},
    )
    count = start
    for _ in range(repeats):
        for side in order:
            with run_dir(out, side) as running:
                run = run_side(running, blocks[side], plan, side)
            if plan.restart:
                return runs
            count += 1
            for row_id, value in run.values.items():
                runs.values[side][row_id].append(value)
                runs.ticks[side][row_id].append(run.ticks.get(row_id))
                runs.hosts[side][row_id].append(run.hosts.get(row_id))
                runs.warm[side][row_id].append(
                    run.meta.get(row_id, {}).get("warm_count")
                )
                runs.seq[side][row_id].append(count)
            for row_id, fingerprint in run.fingerprints.items():
                runs.prints[side][row_id].add(fingerprint)
            for row_id, meta in run.meta.items():
                runs.meta[side].setdefault(row_id, {}).update(meta)
            runs.inventory[side] |= run.inventory
            runs.observed[side] |= run.observed
    return runs


def _reads(side: str, repeats: int) -> int:
    side = side.removeprefix(RECHECK)
    return repeats * ABBA.count(side) if side in SIDES else repeats


def _control_ids(out: Path, runs: _Runs) -> set[str]:
    ids = {i for i, m in runs.meta["after"].items() if m.get("control") is True}
    control = _block(out / "before").control_arm
    return ids | ({control} if control else set())


def _first_baseline(runs: _Runs) -> tuple[list[Arm], list[dict[str, str]]]:
    """Return the inventory's observed arms, and a failed row for each mismatch."""
    inventory, observed = runs.inventory["after"], runs.observed["after"]
    if not inventory:
        raise ReuseError("the after side reports an empty static inventory")
    problems = [
        {"id": i, "status": "in the static inventory, never observed"}
        for i in sorted(inventory - observed)
    ]
    problems += [
        {"id": i, "status": "observed, not in the static inventory"}
        for i in sorted(observed - inventory)
    ]
    arms = [
        Arm(i, str(runs.meta["after"].get(i, {}).get("unit", "")))
        for i in sorted(inventory & observed)
    ]
    return arms, problems


@dataclass(frozen=True, slots=True)
class _Compared:
    lines: list[dict[str, str]]
    failed: bool
    baseline: list[bench_tsv.Arm] = field(default_factory=list)


def _failed(arm: Arm, status: str) -> _Compared:
    return _Compared([{"id": arm.id, "status": status, "unit": arm.unit}], True)


def _below_floor(
    arm: Arm, runs: _Runs, gungraun: frozenset[str]
) -> tuple[dict[str, str], bench_tsv.Arm]:
    """Return a below-floor arm's line, with no verdict, and its baseline row.

    The baseline row has no reading and waits on the owner to drop the arm or
    move it to a warm arm.
    """
    meta = runs.meta["after"].get(arm.id, {})
    harness = str(meta.get("source")) in gungraun
    line = {
        "id": arm.id,
        "status": BELOW_FLOOR,
        "unit": arm.unit,
        "n": str(meta.get("n", "")),
        "b": str(meta.get("b", "")),
        "fingerprint": str(meta.get("fingerprint") or ""),
        "expect_after": bench_tsv.expected_digest(meta),
        "view_id_after": bench_tsv.view_id(meta, gungraun=harness),
    }
    row = bench_tsv.Arm(
        id=arm.id,
        values=(),
        meta=meta,
        required=arm.required,
        until=(bench_tsv.OWNER,),
        gungraun=harness,
    )
    return line, row


def _compare(
    arm: Arm,
    runs: _Runs,
    floors: Sequence[str],
    repeats: int,
    *,
    controls: set[str],
    committed: Mapping[str, float],
    allow_no_fingerprint: bool,
    first: bool,
    steady: set[str] | None = None,
    gungraun: frozenset[str] = frozenset(),
    equivalent: str = "",
) -> _Compared:
    """Compare one arm, or on a first baseline read the AFTER side alone.

    The arm gets a whole row on its own reads. An instruction arm naming a sink
    arm gets a net row too, judged on its reads less the sink arm's. Each is
    gated on the larger of its own noise floor and the one in ``committed``, the
    BEFORE side's baseline TSV. A fingerprint that differs fails the arm only
    when its source is in ``steady``, and otherwise makes it a new baseline. An
    arm from a source in ``gungraun`` must report every ``KNOWN`` field and its
    view id on both sides, or its rows are inconclusive. ``equivalent`` is the
    owner-approved decode test's path, which lets the whole row compare across
    a new expected digest (``equivalent_refusal``).
    """
    sides = (*SIDES, *floors)
    gross = {side: runs.values[side].get(arm.id, []) for side in sides}
    needed = ("after",) if first else sides
    missing = [side for side in needed if not gross[side]]
    short = [
        f"{side} ({len(gross[side])} of {_reads(side, repeats)})"
        for side in needed
        if gross[side] and len(gross[side]) != _reads(side, repeats)
    ]
    if missing:
        return _failed(arm, f"missing on {' and '.join(missing)}")
    if short:
        return _failed(arm, f"short reads on {', '.join(short)}")
    if predates_cpus(runs.ticks["after"]):
        return _failed(arm, "the after harness predates cpus, update the harness")
    meta = runs.meta["after"].get(arm.id, {})
    try:
        got, sink_columns, sink_reads = _take_sink(meta, gross, runs, controls)
    except ValueError as exc:
        return _failed(arm, str(exc))
    own = spread_pct(gross["after"])
    before_floor = committed.get(arm.id)
    noise, build = _floors(gross, floors, repeats, before_floor)
    compared_sides = ("after",) if first else SIDES
    status, failed, fingerprint = fingerprint_check(
        {side: runs.prints[side].get(arm.id, set()) for side in compared_sides},
        allow_no_fingerprint,
    )
    rescheduled = (
        not first
        and status.startswith(DIFFERS)
        and str(meta.get("source")) not in (steady or set())
    )
    failed = failed and not rescheduled
    harness = str(meta.get("source")) in gungraun
    warm = tuple(runs.warm["after"].get(arm.id, []))
    shared = {
        "id": arm.id,
        "status": f"{status} (first baseline)" if first and not failed else status,
        "unit": arm.unit,
        "n": str(meta.get("n", "")),
        "b": str(meta.get("b", "")),
        "noise_floor": _pct(noise),
        "before_noise_floor": _pct(before_floor),
        "build_floor": _pct(build),
        "fingerprint": fingerprint,
        "expect_after": bench_tsv.expected_digest(meta),
        "view_id_after": bench_tsv.view_id(meta, gungraun=harness),
    }
    if not first:
        before_meta = runs.meta["before"].get(arm.id, {})
        shared |= {
            "expect_before": bench_tsv.expected_digest(before_meta),
            "view_id_before": bench_tsv.view_id(before_meta, gungraun=harness),
        }
    whole = shared | {"row_kind": bench_tsv.WHOLE, "gate": gate(noise, build)}
    judged = [(whole, gross, noise, build, False)]
    baseline = [
        replace(
            _baseline_arm(arm, gross, meta, own, build, first=first),
            warm_counts=warm,
            gungraun=harness,
        )
    ]
    if sink_reads is not None:
        sink_floor = committed.get(str(meta.get("sink_arm")))
        net = _net_floor(
            gross, sink_reads, got, floors, repeats, (before_floor, sink_floor)
        )
        net_line = (
            shared
            | sink_columns
            | {
                "gate": gate(noise, build, net),
                "net_floor": _pct(net),
            }
        )
        judged.append((net_line, got, net, net if build is not None else None, True))
        baseline.append(
            bench_tsv.Arm(
                id=arm.id,
                values=got["after"],
                meta=meta,
                required=baseline[0].required,
                noise_floor=_pct(spread_pct(got["after"])),
                row_kind=bench_tsv.NET,
                net_sink=sink_columns["sink_arm"],
                warm_counts=warm,
                gungraun=harness,
            )
        )
    lines = []
    for line, reads, judge_noise, judge_build, is_net in judged:
        line["after"] = _median(reads["after"])
        lines.append(line)
        if not first:
            paired = _judge(
                line,
                (reads, judge_noise, judge_build),
                meta,
                runs,
                (own, before_floor),
                rescheduled=rescheduled,
                net=is_net,
                harness=harness,
                equivalent=equivalent,
            )
            if not paired:
                failed, baseline = True, []
                continue
            if line.get("equivalent_test"):
                line["verdict"] = f"{EQUIVALENT} ({line['verdict']})"
                baseline[0] = replace(baseline[0], equivalent_test=equivalent)
            if _new_baseline(line):
                continue
        if failed:
            continue
        provisional = _apply_ticks(line, arm.id, meta, runs, compared_sides, net=is_net)
        if provisional and is_net and len(baseline) > 1:
            baseline[1] = replace(baseline[1], until=(bench_tsv.OWNER,))
    return _Compared(lines, failed, baseline)


def _new_baseline(line: Mapping[str, str]) -> bool:
    return line.get("verdict", "").startswith((INCOMPARABLE, RESCHEDULED))


def _judge(
    line: dict[str, str],
    judged: tuple[Mapping[str, Sequence[float]], float | None, float | None],
    meta: Mapping[str, Any],
    runs: _Runs,
    own_floors: tuple[float | None, float | None],
    *,
    rescheduled: bool,
    net: bool,
    harness: bool = False,
    equivalent: str = "",
) -> bool:
    """Write one row's verdict, False when its reads don't pair.

    ``judged`` is the reads with the noise and build floors they're gated on,
    and ``own_floors`` the arm's after-read spread and committed noise floor.
    A ``harness`` arm missing a ``KNOWN`` field or its view id is inconclusive.
    An ``equivalent`` decode test the row can take sets its ``equivalent_test``
    and drops the expected digest from the differences, and one it can't take
    is named in its status.
    """
    reads, noise, build = judged
    own, before_floor = own_floors
    before_meta = runs.meta["before"].get(line["id"], {})
    others = incomparable(before_meta, meta)
    if equivalent:
        refusal = equivalent_refusal(others, rescheduled=rescheduled, net=net)
        if refusal:
            line["status"] = f"{line['status']} (equivalent not applied: {refusal})"
        else:
            line["equivalent_test"] = equivalent
            others = []
    reasons = ["schedule changed", *others] if rescheduled else others
    if reasons:
        line["before"] = _median(reads["before"])
        line["verdict"] = (
            RESCHEDULED
            if not others
            else f"{INCOMPARABLE} ({', '.join(reasons)}): {NEW_BASELINE}"
        )
        return True
    try:
        line |= _delta_columns(
            reads, noise, build, "net floor" if net else "noise floor"
        )
    except ValueError as exc:
        line["status"] = str(exc)
        return False
    gaps = unknown(before_meta, meta) if harness else []
    if gaps:
        line["verdict"] = f"inconclusive ({'; '.join(gaps)})"
        return True
    rise = floor_rise(own, before_floor)
    if rise is not None:
        line["verdict"] = rise
    if line["view_id_before"] != line["view_id_after"]:
        shown = line["verdict"] if net else "not judged"
        line["verdict"] = f"{shown} (view ids differ, owner's disposition)"
    elif meta.get("resettable") is False:
        median = float(line["delta_pct"])
        if median >= NON_RESETTABLE_DISPOSITION:
            line["verdict"] += (
                f" (non-resettable, median {median:+.3f}% at or over"
                f" +{NON_RESETTABLE_DISPOSITION:g}%, owner's disposition)"
            )
    return True


def _apply_ticks(
    line: dict[str, str],
    arm_id: str,
    meta: Mapping[str, Any],
    runs: _Runs,
    sides: Sequence[str],
    *,
    net: bool,
) -> bool:
    """Make the row inconclusive or provisional on its reads' ticks, and note why.

    A side whose harness predates ``cpus`` is left out of the tick checks, and a
    CPU-time row read on one gets no verdict. An unreadable or missing host
    makes the row inconclusive whatever the ticks show. Returns whether the
    row's verdict was left provisional.
    """
    hosts = host_rules(
        {
            side: list(
                zip(
                    runs.ticks[side].get(arm_id, []),
                    runs.hosts[side].get(arm_id, []),
                    strict=True,
                )
            )
            for side in sides
        }
    )
    old = [side for side in sides if predates_cpus(runs.ticks[side])]
    sink_ids = {
        str(m["sink_arm"]) for m in runs.meta["after"].values() if m.get("sink_arm")
    }

    sink = str(meta["sink_arm"]) if net else ""
    reason, provisional, notes = tick_rules(
        _arm_ticks(runs, arm_id, sides, skip=old),
        _arm_ticks(runs, sink, sides, skip=old) if sink else None,
        sink_only=arm_id in sink_ids,
    )
    if old:
        notes.insert(0, f"no tick data: harness predates cpus on {_sides(old)}")
    if notes:
        line["status"] += f" ({'; '.join(notes)})"
    left = False
    if reason is not None:
        line["verdict"] = reason
    elif provisional and line.get("verdict"):
        line["verdict"] += provisional
        left = True
    if old and not _counts_instructions(meta):
        line["verdict"] = "not judged (no tick data: harness predates cpus)"
        left = False
    if hosts:
        line["verdict"] = f"inconclusive ({'; '.join(hosts)})"
        left = False
    return left


def _baseline_arm(
    arm: Arm,
    gross: Mapping[str, Sequence[float]],
    meta: Mapping[str, Any],
    own: float | None,
    build: float | None,
    *,
    first: bool = False,
) -> bench_tsv.Arm:
    return bench_tsv.Arm(
        id=arm.id,
        values=gross["after"],
        meta=meta,
        required=bool(meta.get("required", True)) if first else arm.required,
        noise_floor=_pct(own),
        build_floor=_pct(build),
    )


def _counts_instructions(meta: Mapping[str, Any]) -> bool:
    return "instructions" in str(meta.get("metric") or "instructions")


def _median(values: Sequence[float]) -> str:
    return f"{statistics.median(values):.1f}" if values else ""


def _take_sink(
    meta: Mapping[str, Any],
    got: dict[str, list[float]],
    runs: _Runs,
    controls: set[str],
) -> tuple[dict[str, list[float]], dict[str, str], dict[str, list[float]] | None]:
    """Return the net reads, the net row's columns, and the reads taken off.

    An instruction row gets a net row, its reads less its sink-only arm's. Any
    other row, such as CPU time, is judged whole and gets none. Its sink-only
    arm has a sink row of its own either way.

    Raises:
        ValueError: The sink-only arm is a control, or can't be taken off.

    """
    sink = str(meta.get("sink_arm") or "")
    if not sink:
        return got, {}, None
    if sink in controls:
        raise ValueError(f"sink arm {sink} is the workload's control")
    if not _counts_instructions(meta):
        return got, {}, None
    sink_reads = {side: runs.values[side].get(sink, []) for side in got}
    columns = {"row_kind": bench_tsv.NET, "sink_arm": sink}
    return less_sink(got, sink_reads, sink), columns, sink_reads


def net_floor(
    arm_floors: Sequence[float | None],
    sink_floors: Sequence[float | None],
    arm_count: float,
    sink_count: float,
    net_count: float,
) -> float | None:
    """Return a net row's floor, in percent of the net count.

    Each arm's larger floor is converted to instructions and the two summed: a
    200-instruction arm and a 100-instruction sink, each at 0.5%, give 1.5
    instructions on a net of 100, a 1.5% floor. None when either arm has no floor.
    """
    arm = [f for f in arm_floors if f is not None]
    sink = [f for f in sink_floors if f is not None]
    if not arm or not sink:
        return None
    return (max(arm) * arm_count + max(sink) * sink_count) / net_count


def _net_floor(
    gross: Mapping[str, Sequence[float]],
    sink: Mapping[str, Sequence[float]],
    net: Mapping[str, Sequence[float]],
    floors: Sequence[str],
    repeats: int,
    committed: tuple[float | None, float | None],
) -> float | None:
    """Return a net row's floor from both arms' floors and their after medians.

    ``committed`` holds the arm's and the sink arm's baseline noise floors.
    """
    return net_floor(
        _floors(gross, floors, repeats, committed[0]),
        _floors(sink, floors, repeats, committed[1]),
        statistics.median(gross["after"]),
        statistics.median(sink["after"]),
        statistics.median(net["after"]),
    )


def _floors(
    got: Mapping[str, Sequence[float]],
    floors: Sequence[str],
    repeats: int,
    committed: float | None,
) -> tuple[float | None, float | None]:
    """Return the noise floor to gate on and the build floor, if rebuilt.

    The noise floor is the larger of the after reads' and ``committed``.
    """
    rebuilt = ("before", *floors)
    build = (
        spread_pct([statistics.median(got[side]) for side in rebuilt])
        if floors and all(len(got[s]) == _reads(s, repeats) for s in rebuilt)
        else None
    )
    return larger(spread_pct(got["after"]), committed), build


def _delta_columns(
    got: Mapping[str, Sequence[float]],
    noise: float | None,
    build: float | None,
    floor: str = "noise floor",
) -> dict[str, str]:
    """Return the judged columns.

    A missing ``noise`` floor, named ``floor``, leaves the row inconclusive,
    because a split and a win are both judged against it.

    Raises:
        ValueError: The reads don't pair (see ``abba_deltas``).

    """
    deltas = abba_deltas(got["before"], got["after"], noise or 0.0)
    if noise is None:
        judged = f"inconclusive ({floor} missing)"
    else:
        judged = SPLIT if deltas.split else verdict(deltas.pairs, noise, build)
    columns = {
        "verdict": judged,
        "before": f"{statistics.median(got['before']):.1f}",
        "delta_pct": _pct(deltas.median),
        "delta_min": _pct(min(deltas.pairs)),
        "delta_max": _pct(max(deltas.pairs)),
        "pairs": ",".join(f"{p:.3f}" for p in deltas.pairs),
    }
    return columns


def near_floor(line: Mapping[str, str]) -> float | None:
    """Return the larger floor a judged row's median delta is near, else None.

    A row is near when its median delta clears its larger floor (noise or
    build) but is under twice its build floor. A net row is gated on its net
    floor alone, so that's both its floors. A row with no build floor, or no
    floor it's gated on, is never near.
    """
    verdict = line.get("verdict", "")
    if not line.get("delta_pct") or not line.get("build_floor"):
        return None
    if verdict.startswith(("inconclusive", "not judged")) or _new_baseline(line):
        return None
    floor = "net_floor" if line.get("row_kind") == bench_tsv.NET else "noise_floor"
    if not line.get(floor):
        return None
    build = float(line[floor if floor == "net_floor" else "build_floor"])
    larger = max(float(line[floor]), build)
    median = abs(float(line["delta_pct"]))
    return larger if larger < median < 2 * build else None


def recheck_verdict(first: float, second: float, larger: float, verdict: str) -> str:
    """Return a near-floor row's verdict from its recheck's median delta.

    A recheck clearing the larger floor in the first comparison's direction
    gives the row ``verdict``, one inside it leaves the row neutral, and one
    clearing it the other way makes it inconclusive. There's no second recheck.
    """
    if abs(second) <= larger:
        return RECHECK_NEUTRAL
    if (second > 0) == (first > 0):
        return verdict
    return RECHECK_REVERSED


def _recheck(line: dict[str, str], runs: _Runs, larger: float, verdict: str) -> None:
    """Settle one near-floor row from the recheck sides' reads."""
    net = line.get("row_kind") == bench_tsv.NET
    sink = line.get("sink_arm", "") if net else ""

    def reads(row_id: str) -> dict[str, list[float]]:
        return {side: runs.values[RECHECK + side].get(row_id, []) for side in SIDES}

    try:
        got = reads(line["id"])
        if sink:
            got = less_sink(got, reads(sink), sink)
        deltas = abba_deltas(got["before"], got["after"], larger)
    except ValueError as exc:
        line["verdict"] = f"inconclusive (recheck: {exc})"
        return
    line["recheck_delta_pct"] = _pct(deltas.median)
    reason, _, _ = tick_rules(
        _arm_ticks(runs, line["id"], SIDES, prefix=RECHECK),
        _arm_ticks(runs, sink, SIDES, prefix=RECHECK) if sink else None,
        sink_only=line.get("row_kind") == bench_tsv.SINK,
    )
    if reason is not None:
        line["verdict"] = reason.replace("inconclusive (", "inconclusive (recheck: ", 1)
    elif deltas.split:
        line["verdict"] = "inconclusive (recheck halves split, rerun)"
    else:
        first = float(line["delta_pct"])
        line["verdict"] = recheck_verdict(first, deltas.median, larger, verdict)


def floor_raises(
    lines: Sequence[dict[str, str]],
    runs: _Runs,
    rechecked: _Runs,
    floors: Sequence[str],
    sink_ids: set[str],
) -> list[dict[str, str]]:
    """Remeasure the build floor of every arm a reversed recheck read.

    A whole or sink row read its own arm, a net row its arm and its sink arm.
    The remeasure is the spread across every BEFORE build path the run read:
    ``before``, the floor rebuilds and the recheck's. Each arm's build floor
    becomes the larger of its own and that, and each reversed row's status says
    which. Returns one entry an arm whose floor rose.
    """
    used: dict[str, list[dict[str, str]]] = defaultdict(list)
    for line in lines:
        if line.get("verdict") != RECHECK_REVERSED:
            continue
        used[line["id"]].append(line)
        if line.get("row_kind") == bench_tsv.NET and line.get("sink_arm"):
            used[line["sink_arm"]].append(line)
    current = {
        line["id"]: line["build_floor"]
        for line in lines
        if line.get("row_kind") != bench_tsv.NET and line.get("build_floor")
    }
    raises = []
    for arm_id, reversed_rows in sorted(used.items()):
        paths = [runs.values[side].get(arm_id, []) for side in ("before", *floors)]
        paths.append(rechecked.values[RECHECK + "before"].get(arm_id, []))
        remeasured = (
            spread_pct([statistics.median(p) for p in paths]) if all(paths) else None
        )
        if remeasured is None:
            note = f"build floor of {arm_id} not remeasured (a build path has no reads)"
        else:
            old = float(current[arm_id]) if arm_id in current else None
            new = larger(old, remeasured)
            note = f"build floor of {arm_id} remeasured {_pct(remeasured)}%"
            if old is None or (new is not None and new > old):
                raises.append(
                    {
                        "arm": arm_id,
                        "row_kind": bench_tsv.SINK
                        if arm_id in sink_ids
                        else bench_tsv.WHOLE,
                        "from": _pct(old),
                        "to": _pct(new),
                        "reason": FLOOR_RAISED,
                    }
                )
                note += f", raised to {_pct(new)}%"
            else:
                note += f", kept at {_pct(old)}%"
        for line in reversed_rows:
            line["status"] = f"{line['status']} ({note})"
    return raises


def _larger_floor(line: Mapping[str, str]) -> float:
    return max(float(line.get(k) or 0) for k in ("noise_floor", "build_floor"))


def confirm_net(net: dict[str, str], whole: Mapping[str, str]) -> None:
    """Hold a net row's win or regression to its whole-arm row.

    The sink-only replay can cost more or less than the sink does inside the
    arm, so a net change counts only where the whole arm's median moves the same
    way past its own floor. An unconfirmed win takes the whole arm's verdict,
    and an unconfirmed regression goes to the owner.
    """
    judged = net.get("verdict", "")
    if not net.get("delta_pct") or net.get("view_id_before") != net.get(
        "view_id_after"
    ):
        return
    moved = float(whole.get("delta_pct") or 0)
    confirmed = (
        abs(moved) > _larger_floor(whole)
        and (moved > 0) == (float(net["delta_pct"]) > 0)
        and whole.get("verdict") != RECHECK_NEUTRAL
    )
    if confirmed:
        return
    if judged.startswith("win"):
        net["verdict"] = (
            f"{whole.get('verdict', '')} (net win not confirmed by the whole arm)"
        )
    elif judged.startswith(("rework", "owner's call")):
        net["verdict"] += " (not confirmed by the whole arm, owner's disposition)"


def differing_facts(
    manifests: Mapping[str, Mapping[str, Any]], source: str
) -> list[str]:
    """Return the build facts of a source that differ between the two sides."""
    before, after = (manifests[side] for side in SIDES)
    old, new = before.get("provenance") or {}, after.get("provenance") or {}
    facts = {
        "rustc": ("rustc",),
        "RUSTFLAGS": ("rustflags", "config_rustflags"),
        "profile": ("profile", "profile_settings"),
    }
    found = [
        name
        for name, keys in facts.items()
        if any(old.get(key) != new.get(key) for key in keys)
    ]
    digests = [(m.get("feature_digests") or {}).get(source) for m in (before, after)]
    if digests[0] != digests[1]:
        found.append("features")
    return found


def note_facts(line: dict[str, str], facts: Sequence[str]) -> None:
    """Send a judged row whose sides were built differently to the owner."""
    verdict = line.get("verdict", "")
    if not facts or not line.get("delta_pct") or _new_baseline(line):
        return
    if verdict.startswith(("inconclusive", "not judged")):
        return
    verb = (
        "differs" if len(facts) == 1 and facts[0] in ("rustc", "profile") else "differ"
    )
    line["verdict"] += f" ({' and '.join(facts)} {verb}, owner's disposition)"


def _is_win(verdict: str) -> bool:
    return verdict.startswith("win") or "(win" in verdict


def warm_rise(before: Sequence[object], after: Sequence[object]) -> float | None:
    """Return the after-minus-before warm-count median, None when a read lacks one."""
    medians = []
    for counts in (before, after):
        known = [
            float(c)
            for c in counts
            if isinstance(c, int | float) and not isinstance(c, bool)
        ]
        if not known or len(known) != len(counts):
            return None
        medians.append(statistics.median(known))
    return medians[1] - medians[0]


def warm_check(line: dict[str, str], rise: float | None, *, harness: bool) -> None:
    """Print a row's warm-count rise, and hold a win the rise could have bought.

    The counted saving is the divisor times the per-operation delta. A win waits
    on the owner when the rise passes ``WARM_RISE_SHARE`` of it, or when a
    Gungraun arm's warm count is unknown on either side.
    """
    win = _is_win(line.get("verdict", ""))
    if rise is None:
        if win and harness:
            line["verdict"] += " (warm count unknown, owner's disposition)"
        return
    if rise <= 0:
        return
    line["status"] += f" (warm-count rise {rise:+.0f})"
    if not win:
        return
    saving = float(line["n"]) * float(line["before"]) * -float(line["delta_pct"]) / 100
    if rise > WARM_RISE_SHARE * saving:
        line["verdict"] += (
            f" (warm-count rise over {WARM_RISE_SHARE:.0%} of the"
            f" {saving:.0f} saved, owner's disposition)"
        )


def read_log(
    out: Path,
    run: bench_tsv.Run,
    runs: _Runs,
    sink_ids: set[str],
    gungraun: frozenset[str],
) -> dict[str, Any]:
    """Return the run's provenance and every read it took, in run order.

    Each read is keyed by revision, arm, metric and row kind. A net read is its
    arm's read less its sink arm's from the same run.
    """
    reads: list[dict[str, Any]] = []
    for side, values in runs.values.items():
        revision = str(_manifest(out / side).get("commit", ""))[:12]
        for row_id, got in values.items():
            meta = runs.meta[side].get(row_id, {})
            harness = str(meta.get("source")) in gungraun
            metric = str(meta.get("metric") or ("instructions" if harness else ""))
            kind = bench_tsv.SINK if row_id in sink_ids else bench_tsv.WHOLE
            sink = str(meta.get("sink_arm") or "")
            taken = values.get(sink, []) if "instructions" in metric else []
            for index, value in enumerate(got):
                read = {
                    "seq": runs.seq[side][row_id][index],
                    "side": side,
                    "revision": revision,
                    "id": row_id,
                    "metric": metric,
                    "row_kind": kind,
                    "value": value,
                    "warm_count": runs.warm[side][row_id][index],
                    "cpus": runs.ticks[side][row_id][index],
                    "host": runs.hosts[side][row_id][index],
                }
                reads.append(read)
                if sink and len(taken) == len(got):
                    reads.append(
                        read
                        | {
                            "row_kind": bench_tsv.NET,
                            "net_sink": sink,
                            "value": value - taken[index],
                        }
                    )
    reads.sort(key=lambda r: (r["seq"], r["id"], r["row_kind"]))
    return {**asdict(run), "reads": reads}


def _save_reads(out: Path, run: bench_tsv.Run, log: Mapping[str, Any]) -> None:
    reads_dir = out / READS_DIR
    reads_dir.mkdir(exist_ok=True)
    (reads_dir / f"{run.run_id}.json").write_text(
        json.dumps(log, indent=1) + "\n", encoding="utf-8", newline="\n"
    )


def _check_equivalents(
    arms: Sequence[Arm], equivalents: Mapping[str, str], sink_ids: set[str]
) -> None:
    """Raise ReuseError unless each approved decode test names a required whole arm."""
    unknown = sorted(set(equivalents) - {a.id for a in arms})
    if unknown:
        raise ReuseError(
            f"an approved decode test names no required arm: {', '.join(unknown)}"
        )
    empty = sorted(i for i, path in equivalents.items() if not path.strip())
    if empty:
        raise ReuseError(f"an approved decode test needs its path: {', '.join(empty)}")
    sinks = sorted(set(equivalents) & sink_ids)
    if sinks:
        raise ReuseError(
            f"a sink arm's rows stay incomparable on a changed output: {', '.join(sinks)}"
        )


def _drop(arms: list[Arm], drops: Mapping[str, str]) -> list[Arm]:
    unknown = sorted(set(drops) - {a.id for a in arms})
    if unknown:
        raise ReuseError(
            f"an approved drop names no required arm: {', '.join(unknown)}"
        )
    empty = sorted(i for i, why in drops.items() if not why.strip())
    if empty:
        raise ReuseError(f"an approved drop needs its reason: {', '.join(empty)}")
    return [a for a in arms if a.id not in drops]


def reuse(
    out: Path,
    repeats: int | None = None,
    *,
    allow_no_fingerprint: bool = False,
    host_class: str = "",
    drops: Mapping[str, str] | None = None,
    first_baseline: bool = False,
    fallback_host: bool = False,
    equivalents: Mapping[str, str] | None = None,
) -> tuple[int, str]:
    """Run the bundle in ``out`` and return the exit code and the comparison TSV.

    ``repeats`` is the ABBA block count, ``REPEATS`` by default and
    ``FIRST_BASELINE_REPEATS`` for a first baseline. Any missing required arm,
    failed checksum, failed run or invalid record fails the comparison, and so
    does a fingerprint mismatch on a source whose fixtures and selection tree
    match across the sides. A mismatch on any other source, a ``command``
    source included, makes the arm a new baseline. Every required arm prints
    with a status. ``allow_no_fingerprint`` passes an arm a side reports no
    fingerprint for, never one whose fingerprints differ. ``drops`` maps each
    required arm the owner approved dropping to the reason, which reports it as
    dropped and writes the reason to its baseline row. ``first_baseline`` takes
    the required set from the AFTER side's static inventory when the BEFORE
    revision has no baseline, and fails each arm the two disagree on. When the
    bundle holds the floor rebuilds, each arm's build floor is their spread. An
    arm naming a ``sink_arm`` is judged on its reads less that arm's. An arm
    whose ``COMPARABLE`` fields differ across the sides is a new baseline with
    no verdict, and one whose view ids differ needs the owner's disposition. A
    row near its build floor (``near_floor``) is labelled, or settled by one
    more ABBA pass when the bundle holds the recheck rebuilds. A recheck that
    reverses raises the build floor of each arm the row read (``floor_raises``).
    ``equivalents`` maps a required arm to the owner-approved test that its old
    and new outputs decode to the same records. A comparison with
    no failure writes ``out/performance.tsv``: the AFTER side as baseline rows
    for the owner to commit. Every run that reads writes its ordered reads to
    ``out/performance-reads/<run_id>.json``, failed or not, for the owner to
    commit beside the TSV when a row or a disposition cites it.
    ``fallback_host`` marks a run on a build mule, which keeps every row
    provisional unless the job held the bench lease.
    """
    started = datetime.now(UTC)
    restore_run_dir(out)
    try:
        load_1m = bench_load.saved_load(out)
    except bench_load.LoadError as exc:
        error(f"  bench table: {exc}")
        return 1, ""
    pattern = os.environ.get(FILTER_ENV, "")
    run = bench_tsv.Run(
        run_id=f"{started:%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}",
        job_id=os.environ.get(JOB_ENV, ""),
        started_at=started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        host_class=host_class,
        load_1m=load_1m,
        fallback_host=fallback_host,
        held_lease=bool(os.environ.get(LEASE_ENV)),
        filter=pattern,
    )
    drops = dict(drops or {})
    equivalents = dict(equivalents or {})
    if repeats is None:
        repeats = FIRST_BASELINE_REPEATS if first_baseline else REPEATS
    floors = tuple(name for name in FLOOR_SIDES if (out / name).is_dir())
    rechecks = tuple(name for name in RECHECK_SIDES if (out / name).is_dir())
    sides = (*SIDES, *floors)
    built = (*sides, *rechecks)
    bad = [name for side in built for name in check_sums(out / side)]
    proof_bad = [name for name in bad if name.startswith(f"after/{PROOF}/")]
    bad = [name for name in bad if name not in proof_bad]
    if bad:
        error(f"  bench table: the bundle fails its MD5SUMS: {', '.join(bad)}")
        return 1, ""
    unlocked = [side for side in built if missing_lock(out / side)]
    if unlocked:
        error(
            f"  bench table: the bundle is incomplete, no effective {LOCK} in"
            f" {', '.join(unlocked)}, so the build can't be reproduced"
        )
        return 1, ""
    lines: list[dict[str, str]] = []
    arms: list[Arm] = []
    committed: dict[str, float] = {}
    plan = ColdPlan()
    try:
        if first_baseline and pattern:
            raise ReuseError(f"a first baseline runs unfiltered: unset {FILTER_ENV}")
        if first_baseline and drops:
            raise ReuseError("a first baseline has no required arm to drop")
        if first_baseline and equivalents:
            raise ReuseError("a first baseline has no old output to decode")
        if first_baseline and bench_tsv.read_rows(out / "before" / BASELINE_TSV):
            raise ReuseError(
                f"before's {BASELINE_TSV} already has rows: not a first baseline"
            )
        if not first_baseline:
            arms = _drop(required_arms(out / "before"), drops)
            # Sink arms are known only once the runs report them, so they're checked then.
            _check_equivalents(arms, equivalents, set())
            committed = committed_floors(out / "before")
            plan = ColdPlan(
                committed_processes(out / "before"),
                frozenset(a.id for a in arms),
                committed_floored(out / "before"),
            )
        runs = _run_all(out, sides, repeats, plan=plan)
        controls = _control_ids(out, runs)
        if first_baseline:
            arms, lines = _first_baseline(runs)
    except (ReuseError, BenchConfigError, OSError, ValueError, KeyError) as exc:
        error(f"  bench table: {exc}")
        return 1, ""
    manifests = {side: _manifest(out / side) for side in SIDES}
    steady = steady_sources(manifests)
    gungraun = frozenset(manifests["after"].get("feature_digests") or {})
    failed = len(lines)
    baseline: list[bench_tsv.Arm] = []
    sink_ids = {
        str(m["sink_arm"]) for m in runs.meta["after"].values() if m.get("sink_arm")
    }
    arm_ids = {a.id for a in arms}
    named = {
        str(m["sink_arm"])
        for i, m in runs.meta["after"].items()
        if i in arm_ids and m.get("sink_arm")
    }
    sinks = [
        Arm(i, str(runs.meta["after"].get(i, {}).get("unit", "")), required=False)
        for i in sorted(named - arm_ids - set(drops))
    ]
    try:
        _check_equivalents(arms, equivalents, sink_ids)
    except ReuseError as exc:
        error(f"  bench table: {exc}")
        return 1, ""
    skipped = (
        unrequested([*arms, *sinks], runs.meta, pattern, gungraun) if pattern else set()
    )
    if arms and all(a.id in skipped for a in arms):
        error(f"  bench table: {FILTER_ENV} {pattern!r} matches no required arm")
        return 1, ""
    for arm in [*arms, *sinks]:
        if arm.id in skipped:
            lines.append(
                {"id": arm.id, "status": f"not requested ({FILTER_ENV} {pattern!r})"}
            )
            continue
        if arm.id in plan.below_floor:
            line, below = _below_floor(arm, runs, gungraun)
            lines.append(line)
            baseline.append(below)
            continue
        compared = _compare(
            arm,
            runs,
            floors,
            repeats,
            controls=controls,
            committed=committed,
            allow_no_fingerprint=allow_no_fingerprint,
            first=first_baseline,
            steady=steady,
            gungraun=gungraun,
            equivalent=equivalents.get(arm.id, ""),
        )
        lines += compared.lines
        failed += compared.failed
        baseline += compared.baseline
    lines += [
        {"id": i, "status": f"dropped (approved: {why})"}
        for i, why in sorted(drops.items())
    ]
    drifted = [
        line["id"]
        for line in lines
        if line["id"] in controls
        and line.get("delta_pct")
        and abs(float(line["delta_pct"])) > float(line.get("noise_floor") or 0)
    ]
    for line in lines:
        if drifted and line.get("verdict") and not _new_baseline(line):
            line["verdict"] = f"inconclusive (control {drifted[0]} drifted)"
    if not first_baseline:
        known = {a.id for a in [*arms, *sinks]} | set(drops)
        extra = sorted(set(runs.values["after"]) - known)
        lines += [{"id": i, "status": "new arm (not in the baseline)"} for i in extra]
        baseline += [
            bench_tsv.Arm(
                id=i,
                values=runs.values["after"][i],
                meta=runs.meta["after"].get(i, {}),
                noise_floor=_pct(spread_pct(runs.values["after"][i])),
                warm_counts=tuple(runs.warm["after"].get(i, [])),
                gungraun=str(runs.meta["after"].get(i, {}).get("source")) in gungraun,
            )
            for i in extra
        ]
        for i in sorted(plan.below_floor - known):
            unit = str(runs.meta["after"].get(i, {}).get("unit", ""))
            line, below = _below_floor(Arm(i, unit, required=False), runs, gungraun)
            lines.append(line)
            baseline.append(below)
    overlay = " / ".join(
        f"{side}: {m['overlay']}" for side, m in manifests.items() if m.get("overlay")
    )
    for line in lines:
        line.setdefault("row_kind", bench_tsv.WHOLE)
        if line["id"] in sink_ids and line["row_kind"] == bench_tsv.WHOLE:
            line["row_kind"] = bench_tsv.SINK
        line["before_revision"] = manifests["before"]["commit"][:12]
        line["after_revision"] = manifests["after"]["commit"][:12]
        line["runner_before"] = manifests["before"]["runner"]
        line["runner_after"] = manifests["after"]["runner"]
        line["overlay"] = overlay
    proof, proof_why = proof_reading(out / "after", manifests["after"], proof_bad)
    # Before the near-floor pass, which skips an inconclusive row.
    for line in lines:
        if proof_why and line.get("verdict"):
            line["verdict"] = f"inconclusive (unconfirmed: {proof_why})"
    near = {}
    for index, line in enumerate(lines):
        larger = near_floor(line)
        if larger is not None:
            near[index] = larger
    log = read_log(out, run, runs, sink_ids, gungraun)
    log.update(proof)
    if plan.processes:
        log["processes"] = dict(sorted(plan.processes.items()))
    if plan.below_floor:
        log[BELOW_FLOOR] = sorted(plan.below_floor)
    _save_reads(out, run, log)
    recheck_runs = None
    if near and rechecks == RECHECK_SIDES:
        order = tuple(RECHECK + side for side in ABBA)
        last = max((r["seq"] for r in log["reads"]), default=0)
        try:
            recheck_runs = _run_all(
                out, rechecks, repeats, order, start=last, plan=plan
            )
        except (ReuseError, BenchConfigError, OSError, ValueError, KeyError) as exc:
            error(f"  bench table: recheck: {exc}")
            return 1, ""
    for index, larger in near.items():
        line = lines[index]
        if recheck_runs is None:
            line["verdict"] = f"{NEAR_FLOOR} ({line['verdict']})"
        else:
            _recheck(line, recheck_runs, larger, line["verdict"])
    whole = {line["id"]: line for line in lines if line["row_kind"] != bench_tsv.NET}
    for line in lines:
        if line["row_kind"] == bench_tsv.NET:
            confirm_net(line, whole[line["id"]])
    raised: dict[str, str] = {}
    if recheck_runs is not None:
        log["floor_raises"] = floor_raises(lines, runs, recheck_runs, floors, sink_ids)
        raised = {r["arm"]: r["to"] for r in log["floor_raises"]}
    for line in lines:
        meta = runs.meta["after"].get(line["id"], {})
        note_facts(line, differing_facts(manifests, str(meta.get("source"))))
        if bench_tsv.is_cold(meta):
            continue
        rise = warm_rise(
            runs.warm.get("before", {}).get(line["id"], []),
            runs.warm["after"].get(line["id"], []),
        )
        warm_check(line, rise, harness=str(meta.get("source")) in gungraun)
    if recheck_runs is not None:
        log["reads"] += read_log(out, run, recheck_runs, sink_ids, gungraun)["reads"]
        _save_reads(out, run, log)
    baseline = [
        replace(a, build_floor=raised[a.id])
        if a.id in raised and a.row_kind != bench_tsv.NET
        else a
        for a in baseline
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=COLUMNS, delimiter="\t", lineterminator="\n", restval=""
    )
    writer.writeheader()
    writer.writerows(lines)
    if failed:
        error(f"  bench table: {failed} required arm(s) missing or failed")
        return 1, buffer.getvalue()
    for arm_id in sorted(plan.below_floor):
        announce(
            f"{arm_id} is below the floor: {COLD_SHORT}, so it has no reading"
            " (drop it or move it to a warm arm)",
            "hyperi-ci bench below floor",
        )
    unconfirmed = unconfirmed_arms((a.id for a in baseline), proof_why)
    for arm_id, why in unconfirmed.items():
        announce(f"{arm_id} is unconfirmed: {why}", "hyperi-ci bench unconfirmed")
    if pattern:
        # performance.tsv is a whole baseline, and this run read only some arms.
        requested = sum(a.id not in skipped for a in arms)
        info(
            f"  bench table: {FILTER_ENV} {pattern!r} requested {requested} of"
            f" {len(arms)} required arm(s), so no baseline is written"
        )
        success("  bench table: every requested arm compared")
        return 0, buffer.getvalue()
    if unconfirmed:
        info(
            f"  bench table: {len(unconfirmed)} arm(s) unconfirmed, so no baseline"
            " is written"
        )
        return 0, buffer.getvalue()
    rows = [
        bench_tsv.row(
            replace(a, row_kind=bench_tsv.SINK)
            if a.id in sink_ids and a.row_kind == bench_tsv.WHOLE
            else a,
            manifests["after"],
            run,
        )
        for a in baseline
    ]
    before_tsv = out / "before" / BASELINE_TSV
    rows += bench_tsv.dropped_rows(before_tsv) + bench_tsv.drop_rows(before_tsv, drops)
    (out / "performance.tsv").write_text(
        bench_tsv.render(rows), encoding="utf-8", newline="\n"
    )
    info(f"  bench table: {len(arms)} required arm(s), {repeats} ABBA blocks")
    success("  bench table: every required arm compared")
    return 0, buffer.getvalue()
