# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/bench_reuse.py
# Purpose:   Run a bench bundle's sides and write one row an arm
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Run a bundle ``table --build-only`` wrote, interleaved, and compare by arm.

Every side runs in turns, before then after (then any floor rebuilds), three
times. Rows join by id. The arms that must be present come from the BEFORE
revision's committed ``docs/performance.tsv``, never the candidate's, so a
candidate can add arms but never drop one. Both sides of an arm must report the
same input fingerprint, so a speed change is never two different corpora.
Pinning, the lease and the load check stay with the caller.
"""

import csv
import io
import json
import os
import statistics
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from hyperi_ci.common import error, info, run_cmd, success
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import bench_tsv, gungraun
from hyperi_ci.languages.rust.bench_bundle import (
    BASELINE_TSV,
    FLOOR_SIDES,
    MANIFEST,
    SIDES,
    check_sums,
)
from hyperi_ci.languages.rust.bench_config import (
    ROW_PREFIX,
    BenchBlock,
    BenchConfigError,
    load_block,
    parse_record,
)

REPEATS = 3
GUNGRAUN_ARGS = ("--bench", "--default-tool=perf", "--output-format=json")
INVENTORY = "instr-inventory.jsonl"
# Regression thresholds on the per-repeat delta range, in percent (standard section 5).
REGRESSION_PASS = 2.0
REGRESSION_REWORK = 5.0
COLUMNS = (
    "id",
    "status",
    "verdict",
    "unit",
    "n",
    "b",
    "before",
    "after",
    "delta_pct",
    "delta_min",
    "delta_max",
    "noise_floor",
    "build_floor",
    "fingerprint",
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

    """

    values: dict[str, float] = field(default_factory=dict)
    fingerprints: dict[str, str] = field(default_factory=dict)
    meta: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Arm:
    """One required arm from the baseline TSV.

    Attributes:
        id: The arm id.
        unit: What one operation is.

    """

    id: str
    unit: str


def required_arms(side_dir: Path) -> list[Arm]:
    """Return the required arms the side's committed baseline TSV lists."""
    path = side_dir / BASELINE_TSV
    if not path.is_file():
        raise ReuseError(f"{side_dir.name} has no committed {BASELINE_TSV}")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    arms = {
        r["id"]: Arm(r["id"], r.get("unit", ""))
        for r in rows
        if r.get("required", "").lower() == "true"
        and not (r.get("dropped_reason") or "").strip()
    }
    if not arms:
        raise ReuseError(f"{side_dir.name}'s {BASELINE_TSV} marks no arm required")
    return sorted(arms.values(), key=lambda a: a.id)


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


def records(
    lines: Iterator[str] | Sequence[str],
) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield (record kind, fields) for every BENCH_ROW line, each one validated."""
    for line in lines:
        if line.startswith(ROW_PREFIX):
            yield parse_record(line)


def fingerprints(output: str) -> dict[str, str]:
    """Return the input fingerprint per id from observed and result BENCH_ROW lines."""
    return {
        str(data["id"]): str(data["fingerprint"])
        for kind, data in records(output.splitlines())
        if kind in ("observed", "result") and data.get("fingerprint") is not None
    }


def gungraun_counts(output: str, n_of: Mapping[str, int]) -> dict[str, float]:
    """Return instructions an operation per bench id from gungraun's perf JSON lines."""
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
        bench_id = bench_key(summary)
        counts[bench_id] = total / n_of.get(bench_id, 1)
    return counts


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


def _collect(run: SideRun, source: str, lines: Sequence[str]) -> None:
    for kind, data in records(lines):
        row_id = str(data["id"])
        meta = run.meta.setdefault(row_id, {"source": source})
        meta.update({k: v for k, v in data.items() if k not in ("record", "value")})
        if kind == "result":
            run.values[row_id] = float(data["value"])
        if kind in ("observed", "result") and data.get("fingerprint") is not None:
            run.fingerprints[row_id] = str(data["fingerprint"])


def run_side(side_dir: Path, block: BenchBlock) -> SideRun:
    """Run every source of one side once."""
    run = SideRun()
    runner_dir = side_dir / "runner"
    env = {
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
            )
            if result.returncode != 0:
                raise ReuseError(
                    f"{side_dir.name}/{source.name}: run exited {result.returncode}"
                )
            _collect(run, source.name, (result.stdout or "").splitlines())
            continue
        home = side_dir / "gungraun-home" / source.name
        home.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(side_dir / "bin" / source.name),
            *GUNGRAUN_ARGS,
            "--home",
            str(home),
            "--workspace-root",
            str(side_dir),
        ]
        result = run_cmd(cmd, check=False, capture=True, env=env)
        if result.returncode != 0:
            raise ReuseError(
                f"{side_dir.name}/{source.name}: gungraun exited {result.returncode}"
            )
        inventory = home / INVENTORY
        if inventory.is_file():
            _collect(run, source.name, inventory_lines(inventory))
        _collect(run, source.name, (result.stdout or "").splitlines())
        n_of = {i: int(m["n"]) for i, m in run.meta.items() if "n" in m}
        for row_id, value in gungraun_counts(result.stdout or "", n_of).items():
            run.values[row_id] = value
            run.meta.setdefault(row_id, {"source": source.name})
    return run


def fingerprint_check(
    seen: Mapping[str, set[str]], allow_missing: bool
) -> tuple[str, bool, str]:
    """Return the status, whether it fails, and the fingerprint for one arm.

    Args:
        seen: The fingerprints each side reported over its repeats.
        allow_missing: Pass an arm a side reported no fingerprint for.

    """
    for side in SIDES:
        if len(seen[side]) > 1:
            return f"fingerprint changes between repeats on {side}", True, ""
    missing = [side for side in SIDES if not seen[side]]
    if missing:
        where = " and ".join(missing)
        if allow_missing:
            return f"ok (no fingerprint on {where})", False, ""
        return f"no fingerprint on {where}", True, ""
    before, after = (next(iter(seen[side])) for side in SIDES)
    if before != after:
        return f"fingerprint differs (before {before}, after {after})", True, ""
    return "ok", False, before


def spread_pct(values: Sequence[float]) -> float | None:
    """Return ``100 x (max - min) / median``, None when the median is zero."""
    middle = statistics.median(values)
    return 100 * (max(values) - min(values)) / middle if middle else None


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
    if low > REGRESSION_REWORK:
        return "rework"
    if low >= REGRESSION_PASS and high <= REGRESSION_REWORK:
        return "owner's call"
    return "inconclusive"


def _manifest(side_dir: Path) -> dict[str, Any]:
    return json.loads((side_dir / MANIFEST).read_text(encoding="utf-8"))


def _pct(value: float | None) -> str:
    return "" if value is None else f"{value:.3f}"


@dataclass(slots=True)
class _Runs:
    values: dict[str, dict[str, list[float]]]
    prints: dict[str, dict[str, set[str]]]
    meta: dict[str, dict[str, dict[str, Any]]]


def _run_all(out: Path, sides: Sequence[str], repeats: int) -> _Runs:
    blocks = {side: _block(out / side) for side in sides}
    runs = _Runs(
        values={side: defaultdict(list) for side in sides},
        prints={side: defaultdict(set) for side in sides},
        meta={side: {} for side in sides},
    )
    for _ in range(repeats):
        for side in sides:
            run = run_side(out / side, blocks[side])
            for row_id, value in run.values.items():
                runs.values[side][row_id].append(value)
            for row_id, fingerprint in run.fingerprints.items():
                runs.prints[side][row_id].add(fingerprint)
            for row_id, meta in run.meta.items():
                runs.meta[side].setdefault(row_id, {}).update(meta)
    return runs


def _control_ids(out: Path, runs: _Runs) -> set[str]:
    ids = {i for i, m in runs.meta["after"].items() if m.get("control") is True}
    control = _block(out / "before").control_arm
    return ids | ({control} if control else set())


def reuse(
    out: Path,
    repeats: int = REPEATS,
    *,
    allow_no_fingerprint: bool = False,
    host_class: str = "",
) -> tuple[int, str]:
    """Run the bundle in ``out`` and return the exit code and the comparison TSV.

    Any missing required arm, failed checksum, failed run, invalid record or
    fingerprint mismatch fails the comparison, and every required arm prints
    with a status. ``allow_no_fingerprint`` passes an arm a side reports no
    fingerprint for, never one whose fingerprints differ. When the bundle holds
    the floor rebuilds, each arm's build floor is their spread. A comparison
    with no failure also writes ``out/performance.tsv``: the AFTER side as
    baseline rows for the owner to commit.
    """
    floors = tuple(name for name in FLOOR_SIDES if (out / name).is_dir())
    sides = (*SIDES, *floors)
    bad = [name for side in sides for name in check_sums(out / side)]
    if bad:
        error(f"  bench table: the bundle fails its MD5SUMS: {', '.join(bad)}")
        return 1, ""
    load_1m = os.getloadavg()[0]
    try:
        arms = required_arms(out / "before")
        runs = _run_all(out, sides, repeats)
        controls = _control_ids(out, runs)
    except (ReuseError, BenchConfigError, OSError, ValueError, KeyError) as exc:
        error(f"  bench table: {exc}")
        return 1, ""
    manifests = {side: _manifest(out / side) for side in SIDES}
    lines: list[dict[str, str]] = []
    baseline: list[bench_tsv.Arm] = []
    failed = 0
    for arm in arms:
        got = {side: runs.values[side].get(arm.id, []) for side in sides}
        missing = [side for side in sides if not got[side]]
        if missing:
            lines.append(
                {
                    "id": arm.id,
                    "status": f"missing on {' and '.join(missing)}",
                    "unit": arm.unit,
                }
            )
            failed += 1
            continue
        before, after = (statistics.median(got[side]) for side in SIDES)
        pairs = [
            100 * (a - b) / b
            for b, a in zip(got["before"], got["after"], strict=False)
            if b
        ]
        noise = spread_pct(got["after"])
        build = (
            spread_pct([statistics.median(got[side]) for side in ("before", *floors)])
            if floors
            else None
        )
        status, bad_input, fingerprint = fingerprint_check(
            {side: runs.prints[side].get(arm.id, set()) for side in SIDES},
            allow_no_fingerprint,
        )
        failed += bad_input
        meta = runs.meta["after"].get(arm.id, {})
        lines.append(
            {
                "id": arm.id,
                "status": status,
                "verdict": verdict(pairs, noise or 0.0, build) if pairs else "",
                "unit": arm.unit,
                "n": str(meta.get("n", "")),
                "b": str(meta.get("b", "")),
                "before": f"{before:.1f}",
                "after": f"{after:.1f}",
                "delta_pct": f"{100 * (after - before) / before:.3f}" if before else "",
                "delta_min": _pct(min(pairs)) if pairs else "",
                "delta_max": _pct(max(pairs)) if pairs else "",
                "noise_floor": _pct(noise),
                "build_floor": _pct(build),
                "fingerprint": fingerprint,
            }
        )
        baseline.append(
            bench_tsv.Arm(
                id=arm.id,
                values=got["after"],
                meta=meta,
                required=True,
                noise_floor=_pct(noise),
                build_floor=_pct(build),
            )
        )
    drifted = [
        line["id"]
        for line in lines
        if line["id"] in controls
        and line.get("delta_pct")
        and abs(float(line["delta_pct"])) > float(line.get("noise_floor") or 0)
    ]
    for line in lines:
        if drifted and line.get("verdict"):
            line["verdict"] = f"inconclusive (control {drifted[0]} drifted)"
    required = {a.id for a in arms}
    extra = sorted(set(runs.values["after"]) - required)
    lines += [{"id": i, "status": "new arm (not in the baseline)"} for i in extra]
    baseline += [
        bench_tsv.Arm(
            id=i,
            values=runs.values["after"][i],
            meta=runs.meta["after"].get(i, {}),
            noise_floor=_pct(spread_pct(runs.values["after"][i])),
        )
        for i in extra
    ]
    overlay = " / ".join(
        f"{side}: {m['overlay']}" for side, m in manifests.items() if m.get("overlay")
    )
    for line in lines:
        line["before_revision"] = manifests["before"]["commit"][:12]
        line["after_revision"] = manifests["after"]["commit"][:12]
        line["runner_before"] = manifests["before"]["runner"]
        line["runner_after"] = manifests["after"]["runner"]
        line["overlay"] = overlay
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=COLUMNS, delimiter="\t", lineterminator="\n", restval=""
    )
    writer.writeheader()
    writer.writerows(lines)
    if failed:
        error(f"  bench table: {failed} required arm(s) missing or failed")
        return 1, buffer.getvalue()
    host = bench_tsv.Host(host_class=host_class, load_1m=load_1m)
    rows = [bench_tsv.row(a, manifests["after"], host) for a in baseline]
    rows += bench_tsv.dropped_rows(out / "before" / BASELINE_TSV)
    (out / "performance.tsv").write_text(
        bench_tsv.render(rows), encoding="utf-8", newline="\n"
    )
    info(f"  bench table: {len(arms)} required arm(s), {repeats} interleaved repeats")
    success("  bench table: every required arm compared")
    return 0, buffer.getvalue()
