# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/bench_tsv.py
# Purpose:   Write a compared bundle's AFTER side as docs/performance.tsv rows
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""The committed baseline TSV, one row an arm a revision (bench standard section 6).

``table --reuse`` writes the AFTER side in this shape as ``DIR/performance.tsv``
for the owner to review and commit as the next baseline.
"""

import csv
import io
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

COLUMNS = (
    "workload",
    "id",
    "arm",
    "unit",
    "b",
    "n",
    "path_label",
    "required",
    "control",
    "metric",
    "median",
    "min",
    "max",
    "noise_floor",
    "build_floor",
    "fingerprint",
    "expect",
    "revision",
    "host_class",
    "runner_version",
    "gungraun_version",
    "rustc",
    "target",
    "rustflags",
    "profile",
    "feature_digest",
    "allocator",
    "load_1m",
    "dropped_reason",
)


@dataclass(frozen=True, slots=True)
class Host:
    """Where the rows were read.

    Attributes:
        host_class: The CPU class and arch, never a host name.
        load_1m: The 1-minute load when the run started.

    """

    host_class: str = ""
    load_1m: float = 0.0


@dataclass(frozen=True, slots=True)
class Arm:
    """One measured arm of the AFTER side.

    Attributes:
        id: The row id.
        values: Its value from each repeat.
        meta: Fields from its inventory, observed and result records.
        required: Whether the baseline requires it.
        noise_floor: Its noise floor in percent, empty when unknown.
        build_floor: Its build floor in percent, empty when unknown.

    """

    id: str
    values: Sequence[float]
    meta: Mapping[str, object] = field(default_factory=dict)
    required: bool = False
    noise_floor: str = ""
    build_floor: str = ""


def _rustc_field(verbose: str, key: str) -> str:
    for line in verbose.splitlines():
        name, _, value = line.partition(": ")
        if name == key:
            return value.strip()
    return ""


def _text(value: object) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    return "" if value is None else str(value)


def expected_digest(meta: Mapping[str, object]) -> str:
    """Return the arm's expected digest, empty from a harness older than ``expect``.

    An older harness's ``digest`` is the run's sum, which moves with N.
    """
    return _text(meta.get("expect"))


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def row(arm: Arm, manifest: Mapping[str, object], host: Host) -> dict[str, str]:
    """Return one TSV row for an AFTER arm."""
    meta = arm.meta
    provenance = _mapping(manifest.get("provenance"))
    verbose = _text(provenance.get("rustc"))
    digests = _mapping(manifest.get("feature_digests"))
    source = _text(meta.get("source"))
    gungraun_row = source in digests
    return {
        "workload": _text(meta.get("workload")),
        "id": arm.id,
        "arm": _text(meta.get("arm")) or arm.id.rsplit("::", 1)[-1],
        "unit": _text(meta.get("unit")),
        "b": _text(meta.get("b")),
        "n": _text(meta.get("n")),
        "path_label": _text(meta.get("path_label")),
        "required": _text(arm.required),
        "control": _text(bool(meta.get("control", False))),
        "metric": _text(meta.get("metric")) or ("instructions" if gungraun_row else ""),
        "median": f"{statistics.median(arm.values):.1f}",
        "min": f"{min(arm.values):.1f}",
        "max": f"{max(arm.values):.1f}",
        "noise_floor": arm.noise_floor,
        "build_floor": arm.build_floor,
        "fingerprint": _text(meta.get("fingerprint")),
        "expect": expected_digest(meta),
        "revision": _text(manifest.get("commit"))[:12],
        "host_class": host.host_class,
        "runner_version": _text(manifest.get("runner")) if gungraun_row else "",
        "gungraun_version": _text(manifest.get("gungraun")) if gungraun_row else "",
        "rustc": _rustc_field(verbose, "release"),
        "target": _rustc_field(verbose, "host"),
        "rustflags": _text(provenance.get("rustflags")),
        "profile": _text(provenance.get("profile")),
        "feature_digest": _text(digests.get(source)),
        "allocator": _text(meta.get("allocator")),
        "load_1m": f"{host.load_1m:.2f}",
        "dropped_reason": "",
    }


def read_rows(baseline: Path) -> list[dict[str, str]]:
    """Return the baseline TSV's rows, none when the file is absent.

    An older baseline's ``digest`` column held the run's sum, not an expected
    digest, so it's dropped and ``expect`` reads empty.
    """
    if not baseline.is_file():
        return []
    with baseline.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    for r in rows:
        if "expect" not in r:
            r.pop("digest", None)
            r["expect"] = ""
    return rows


def dropped_rows(baseline: Path) -> list[dict[str, str]]:
    """Return the baseline's rows that record a dropped arm, carried forward as-is."""
    return [r for r in read_rows(baseline) if (r.get("dropped_reason") or "").strip()]


def drop_rows(baseline: Path, drops: Mapping[str, str]) -> list[dict[str, str]]:
    """Return the baseline's row for each arm the owner approved dropping, with its reason."""
    return [
        {**r, "dropped_reason": drops[r["id"]]}
        for r in read_rows(baseline)
        if r.get("id") in drops
    ]


def render(rows: Sequence[Mapping[str, str]]) -> str:
    """Return the rows as TSV text with the header, sorted by id."""
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=COLUMNS,
        delimiter="\t",
        lineterminator="\n",
        restval="",
        extrasaction="ignore",
    )
    writer.writeheader()
    writer.writerows(sorted(rows, key=lambda r: r.get("id", "")))
    return buffer.getvalue()
