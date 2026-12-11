# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/bench_reuse.py
# Purpose:   Run a bench bundle's two sides and write one row an arm a side
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Run a bundle ``table --build-only`` wrote, interleaved, and compare by arm.

Both sides run in turns, before then after, three times. Rows join by id. The
arms that must be present come from the BEFORE revision's committed
``docs/performance.tsv``, never the candidate's, so a candidate can add arms but
never drop one. Pinning, the lease and the load check stay with the caller.
"""

import csv
import io
import json
import os
import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

from hyperi_ci.common import error, info, run_cmd, success
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import gungraun
from hyperi_ci.languages.rust.bench_bundle import (
    BASELINE_TSV,
    MANIFEST,
    SIDES,
    check_sums,
)
from hyperi_ci.languages.rust.bench_config import (
    ROW_PREFIX,
    BenchBlock,
    BenchConfigError,
    load_block,
    parse_row,
)

REPEATS = 3
GUNGRAUN_ARGS = ("--bench", "--default-tool=perf", "--output-format=json")
COLUMNS = (
    "id",
    "status",
    "unit",
    "n",
    "b",
    "before",
    "after",
    "delta_pct",
    "noise_floor",
    "before_revision",
    "after_revision",
    "runner_before",
    "runner_after",
)


class ReuseError(RuntimeError):
    """The bundle can't be compared."""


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


def gungraun_counts(output: str, n_of: dict[str, int]) -> dict[str, float]:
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
        bench_id = str(summary["id"])
        counts[bench_id] = total / n_of.get(bench_id, 1)
    return counts


def run_side(
    side_dir: Path, block: BenchBlock
) -> tuple[dict[str, float], dict[str, int]]:
    """Run every source of one side once and return value and N per row id."""
    values: dict[str, float] = {}
    n_of: dict[str, int] = {}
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
            for line in (result.stdout or "").splitlines():
                if (
                    line.startswith(ROW_PREFIX)
                    and json.loads(line[len(ROW_PREFIX) :]).get("record", "result")
                    == "result"
                ):
                    row = parse_row(line)
                    values[row.id] = row.value
                    n_of[row.id] = row.n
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
        inventory = home / "instr-inventory.jsonl"
        if inventory.is_file():
            for line in inventory.read_text(encoding="utf-8").splitlines():
                entry = json.loads(line.removeprefix(ROW_PREFIX))
                n_of[entry["id"]] = int(entry["n"])
        values.update(gungraun_counts(result.stdout or "", n_of))
    return values, n_of


def _manifest(side_dir: Path) -> dict[str, str]:
    return json.loads((side_dir / MANIFEST).read_text(encoding="utf-8"))


def reuse(out: Path, repeats: int = REPEATS) -> tuple[int, str]:
    """Run the bundle in ``out`` and return the exit code and the TSV.

    Any missing required arm, failed checksum, failed run or missing metric
    fails the comparison, and every required arm prints with a status.
    """
    bad = [name for side in SIDES for name in check_sums(out / side)]
    if bad:
        error(f"  bench table: the bundle fails its MD5SUMS: {', '.join(bad)}")
        return 1, ""
    try:
        arms = required_arms(out / "before")
        blocks = {side: _block(out / side) for side in SIDES}
        runs: dict[str, dict[str, list[float]]] = {
            side: defaultdict(list) for side in SIDES
        }
        n_of: dict[str, int] = {}
        for _ in range(repeats):
            for side in SIDES:
                values, sizes = run_side(out / side, blocks[side])
                n_of.update(sizes)
                for row_id, value in values.items():
                    runs[side][row_id].append(value)
    except (ReuseError, BenchConfigError, OSError, ValueError, KeyError) as exc:
        error(f"  bench table: {exc}")
        return 1, ""
    manifests = {side: _manifest(out / side) for side in SIDES}
    lines = []
    failed = 0
    for arm in arms:
        got = {side: runs[side].get(arm.id, []) for side in SIDES}
        if not all(got.values()):
            missing = [side for side in SIDES if not got[side]]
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
        spread = max(got["after"]) - min(got["after"])
        lines.append(
            {
                "id": arm.id,
                "status": "ok",
                "unit": arm.unit,
                "n": str(n_of.get(arm.id, "")),
                "before": f"{before:.1f}",
                "after": f"{after:.1f}",
                "delta_pct": f"{100 * (after - before) / before:.3f}" if before else "",
                "noise_floor": f"{100 * spread / after:.3f}" if after else "",
            }
        )
    extra = sorted(set(runs["after"]) - {a.id for a in arms})
    lines += [
        {"id": row_id, "status": "new arm (not in the baseline)"} for row_id in extra
    ]
    for line in lines:
        line["before_revision"] = manifests["before"]["commit"][:12]
        line["after_revision"] = manifests["after"]["commit"][:12]
        line["runner_before"] = manifests["before"]["runner"]
        line["runner_after"] = manifests["after"]["runner"]
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=COLUMNS, delimiter="\t", lineterminator="\n", restval=""
    )
    writer.writeheader()
    writer.writerows(lines)
    if failed:
        error(f"  bench table: {failed} required arm(s) missing")
        return 1, buffer.getvalue()
    info(f"  bench table: {len(arms)} required arm(s), {repeats} interleaved repeats")
    success("  bench table: every required arm compared")
    return 0, buffer.getvalue()
