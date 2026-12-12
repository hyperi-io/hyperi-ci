# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/bench_config.py
# Purpose:   The .hyperi-ci.yaml bench: block and the BENCH_ROW line format
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Read the ``bench:`` block and the ``BENCH_ROW`` lines a bench source prints.

The block names where bench rows come from: gungraun benches, which hyperi-ci
builds and reads itself, and ``command`` sources, which build their own
binaries and print one ``BENCH_ROW <json>`` line per row. Both shapes are JSON
Schemas, so every problem is reported at once, before anything builds.
"""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import jsonschema

from hyperi_ci.config import CIConfig

VERSION = 1
ROW_PREFIX = "BENCH_ROW "

_ARGV = {"type": "array", "items": {"type": "string"}, "minItems": 1}
_TEXT = {"type": "string", "minLength": 1}

BLOCK_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["version", "sources"],
    "additionalProperties": False,
    "properties": {
        "version": {"const": VERSION},
        "profile": _TEXT,
        "fixtures": _TEXT,
        "control_arm": _TEXT,
        "sources": {
            "type": "array",
            "minItems": 1,
            "items": {
                "oneOf": [
                    {
                        "type": "object",
                        "required": ["kind", "package", "target"],
                        "additionalProperties": False,
                        "properties": {
                            "kind": {"const": "gungraun"},
                            "name": _TEXT,
                            "package": _TEXT,
                            "target": _TEXT,
                            "features": {"type": "array", "items": _TEXT},
                            "default_features": {"type": "boolean"},
                        },
                    },
                    {
                        "type": "object",
                        "required": ["kind", "name", "build", "run"],
                        "additionalProperties": False,
                        "properties": {
                            "kind": {"const": "command"},
                            "name": _TEXT,
                            "build": _ARGV,
                            "run": _ARGV,
                        },
                    },
                ]
            },
        },
    },
}

_ROW_TEXT = ("id", "kind", "tool", "build_class", "unit", "path_label", "metric")

ROW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [*_ROW_TEXT, "n", "b", "value"],
    "properties": {
        **{key: _TEXT for key in _ROW_TEXT},
        "n": {"type": "integer", "minimum": 1},
        "b": {"type": "integer", "minimum": 1},
        "value": {"type": "number"},
        "sink_arm": _TEXT,
    },
}

# The harness's static arm list, one line an arm in <target>-inventory.jsonl.
INVENTORY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["id", "kind", "tool", "build_class", "n", "b", "unit", "workload"],
    "properties": {
        **{key: _TEXT for key in ("id", "kind", "tool", "build_class", "unit")},
        "workload": _TEXT,
        "path_label": {"type": "string"},
        "n": {"type": "integer", "minimum": 1},
        "b": {"type": "integer", "minimum": 1},
        "required": {"type": "boolean"},
        "control": {"type": "boolean"},
        # The workload's sink-only arm, for an arm whose output the sink drops.
        "sink_arm": _TEXT,
        # gungraun's ``module_path::id`` for this arm, so its count takes this id.
        "bench_key": _TEXT,
    },
}

_TICKS = {"type": "integer", "minimum": 0}

# One entry a pinned CPU: its ticks across the counted interval and its SMT
# sibling's busy ticks, both sibling fields null with no SMT.
CPUS_SCHEMA: dict[str, Any] = {
    "type": "array",
    "minItems": 1,
    "items": {
        "type": "object",
        "required": ["cpu", "sibling_cpu", "interval_ticks", "sibling_busy_ticks"],
        "properties": {
            "cpu": _TICKS,
            "sibling_cpu": {"type": ["integer", "null"], "minimum": 0},
            "interval_ticks": _TICKS,
            "sibling_busy_ticks": {"type": ["integer", "null"], "minimum": 0},
        },
        "if": {"properties": {"sibling_cpu": {"type": "null"}}},
        "then": {"properties": {"sibling_busy_ticks": {"type": "null"}}},
        "else": {"properties": {"sibling_busy_ticks": {"type": "integer"}}},
    },
}

_HOST_FIELDS = ("hostname", "cpu_model", "kernel")

# The host the read ran on. Sides from different hosts are incomparable, and
# an empty part, one the harness couldn't read, makes the row inconclusive.
HOST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": list(_HOST_FIELDS),
    "properties": {key: {"type": "string"} for key in _HOST_FIELDS},
}

# What teardown saw, one line an arm a read. No metric.
OBSERVED_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["id", "fingerprint"],
    "properties": {
        "id": _TEXT,
        "fingerprint": {"type": ["string", "integer"]},
        "count": {"type": "integer", "minimum": 0},
        "n": {"type": "integer", "minimum": 1},
        # The run's sum, and the fixture's expected digest, null when it has none.
        "digest": {"type": ["string", "integer"]},
        "expect": {"type": ["integer", "null"], "minimum": 0},
        "allocator": {"type": "string"},
        "cpus": CPUS_SCHEMA,
        "host": HOST_SCHEMA,
    },
}

RECORD_SCHEMAS: dict[str, dict[str, Any]] = {
    "inventory": INVENTORY_SCHEMA,
    "observed": OBSERVED_SCHEMA,
    "result": ROW_SCHEMA,
}


class BenchConfigError(ValueError):
    """The bench: block or a BENCH_ROW line is not valid.

    Attributes:
        problems: Each problem found, one line each.

    """

    def __init__(self, problems: list[str]) -> None:
        """Keep every problem, so one run reports them all."""
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True, slots=True)
class Source:
    """One place bench rows come from.

    Attributes:
        kind: ``gungraun`` or ``command``.
        name: The row group, unique in the block.
        package: The gungraun bench's package.
        target: The gungraun bench target.
        features: Features to enable.
        default_features: Whether the default features stay on.
        build: The command source's build argv.
        run: The command source's argv that prints BENCH_ROW lines.

    """

    kind: str
    name: str
    package: str = ""
    target: str = ""
    features: tuple[str, ...] = ()
    default_features: bool = True
    build: tuple[str, ...] = ()
    run: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BenchBlock:
    """The bench: block.

    Attributes:
        sources: Where the rows come from, in order.
        profile: The cargo profile every bench builds with.
        fixtures: The fixture directory, relative to the repo root.
        control_arm: The row id whose delta checks for drift.

    """

    sources: tuple[Source, ...]
    profile: str = "release"
    fixtures: str = ""
    control_arm: str = ""


@dataclass(frozen=True, slots=True)
class BenchRow:
    """One BENCH_ROW line.

    Attributes:
        id: The row id, unique in a run.
        kind: The bench kind.
        tool: What measured it.
        build_class: The build the binary came from.
        n: Operations the arm ran.
        b: Batch size each operation covered.
        unit: What one operation is.
        path_label: The code path measured.
        metric: The measurement's name.
        value: The measurement.
        extra: Any other fields the line carried.

    """

    id: str
    kind: str
    tool: str
    build_class: str
    n: int
    b: int
    unit: str
    path_label: str
    metric: str
    value: float
    extra: Mapping[str, Any] = field(default_factory=dict)


def _problems(schema: dict[str, Any], data: object, where: str) -> list[str]:
    validator = jsonschema.Draft202012Validator(schema)
    found = sorted(validator.iter_errors(data), key=lambda e: e.json_path)
    return [f"{where}{e.json_path.removeprefix('$')}: {e.message}" for e in found]


def _repeats(values: Iterable[str]) -> list[str]:
    listed = list(values)
    return sorted({v for v in listed if listed.count(v) > 1})


def load_block(config: CIConfig) -> BenchBlock | None:
    """Return the bench: block, None when the repo has none.

    Raises:
        BenchConfigError: The block is not valid, every problem listed.

    """
    raw = config.get("bench")
    if raw is None:
        return None
    problems = _problems(BLOCK_SCHEMA, raw, "bench")
    if problems:
        raise BenchConfigError(problems)
    sources = tuple(
        Source(
            kind=item["kind"],
            name=item.get("name") or item.get("target", ""),
            package=item.get("package", ""),
            target=item.get("target", ""),
            features=tuple(item.get("features", ())),
            default_features=item.get("default_features", True),
            build=tuple(item.get("build", ())),
            run=tuple(item.get("run", ())),
        )
        for item in raw["sources"]
    )
    repeated = _repeats(s.name for s in sources)
    if repeated:
        raise BenchConfigError(
            [f"bench.sources: name {n!r} appears twice" for n in repeated]
        )
    return BenchBlock(
        sources=sources,
        profile=raw.get("profile", "release"),
        fixtures=raw.get("fixtures", ""),
        control_arm=raw.get("control_arm", ""),
    )


def parse_row(line: str) -> BenchRow:
    """Parse one ``BENCH_ROW <json>`` line.

    Raises:
        BenchConfigError: The line is not a valid row.

    """
    try:
        data = json.loads(line.removeprefix(ROW_PREFIX))
    except json.JSONDecodeError as exc:
        raise BenchConfigError([f"BENCH_ROW is not JSON: {exc.msg}"]) from exc
    problems = _problems(ROW_SCHEMA, data, "BENCH_ROW")
    if problems:
        raise BenchConfigError(problems)
    known = {*_ROW_TEXT, "n", "b", "value"}
    return BenchRow(
        **{key: data[key] for key in _ROW_TEXT},
        n=data["n"],
        b=data["b"],
        value=float(data["value"]),
        extra={k: v for k, v in data.items() if k not in known},
    )


def parse_record(line: str) -> tuple[str, dict[str, Any]]:
    """Parse one ``BENCH_ROW <json>`` line of any record kind.

    Returns:
        The record kind (``result`` when the line names none) and its fields.

    Raises:
        BenchConfigError: The line is not JSON, names an unknown record, or
            fails its record's schema.

    """
    try:
        data = json.loads(line.removeprefix(ROW_PREFIX))
    except json.JSONDecodeError as exc:
        raise BenchConfigError([f"BENCH_ROW is not JSON: {exc.msg}"]) from exc
    if not isinstance(data, dict):
        raise BenchConfigError(["BENCH_ROW is not a JSON object"])
    record = data.get("record", "result")
    schema = RECORD_SCHEMAS.get(record)
    if schema is None:
        raise BenchConfigError(
            [f"BENCH_ROW record {record!r} is not one of {sorted(RECORD_SCHEMAS)}"]
        )
    problems = _problems(schema, data, f"BENCH_ROW {record}")
    if problems:
        raise BenchConfigError(problems)
    return record, data


def parse_rows(output: str) -> list[BenchRow]:
    """Parse every BENCH_ROW line in ``output``, ignoring other lines.

    Raises:
        BenchConfigError: A BENCH_ROW line is not valid, or an id repeats.

    """
    lines = [line for line in output.splitlines() if line.startswith(ROW_PREFIX)]
    rows = [parse_row(line) for line in lines]
    repeated = _repeats(row.id for row in rows)
    if repeated:
        raise BenchConfigError([f"BENCH_ROW id {i!r} appears twice" for i in repeated])
    return rows
