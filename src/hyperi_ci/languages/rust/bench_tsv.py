# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/bench_tsv.py
# Purpose:   Write a compared bundle's AFTER side as docs/performance.tsv rows
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""The committed baseline TSV, one row an arm, metric and row kind a revision.

``table --reuse`` writes the AFTER side in this shape as ``DIR/performance.tsv``
for the owner to review and commit as the next baseline.
"""

import csv
import io
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

COLUMNS = (
    "run_id",
    "job_id",
    "started_at",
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
    "row_kind",
    "net_sink",
    "median",
    "min",
    "max",
    "noise_floor",
    "build_floor",
    "fingerprint",
    "expect",
    "equivalent_test",
    "revision",
    "host_class",
    "runner_version",
    "gungraun_version",
    "lock_overlay",
    "rustc",
    "target",
    "rustflags",
    "profile",
    "feature_digest",
    "allocator",
    "load_1m",
    "resettable",
    "cold",
    "warm_count",
    "view_id",
    "state_digest",
    "end_state_digest",
    "schedule",
    "standing",
    "until",
    "dropped_reason",
)
WHOLE = "whole"
NET = "net"
SINK = "sink"
ROW_KINDS = (WHOLE, NET, SINK)
SETTLED = "settled"
PROVISIONAL = "provisional"
# Closing conditions a provisional row lists in ``until`` (benchmarks.md, Measurement).
LOAD_SAMPLES = "#1751"
BENCH_LEASE = "bench-lease"
OWNER = "owner"
# The inventory's view id, kept apart from the one teardown observed.
STATIC_VIEW = "static_view_id"
# The inventory's cold flag, the only one that makes an arm cold.
STATIC_COLD = "static_cold"
NO_VIEW = "none"


@dataclass(frozen=True, slots=True)
class Run:
    """One ``--reuse`` invocation, which every row it writes shares.

    Attributes:
        run_id: Unique to the invocation.
        job_id: The remote job that ran it, empty when unknown.
        started_at: When it started, UTC.
        host_class: The CPU class and arch, never a host name.
        load_1m: The 1-minute load when the run started.
        fallback_host: It ran on a build mule, not a bench mule.
        held_lease: The job held its host's bench lease, so no other bench ran there.
        filter: The ``GUNGRAUN_FILTER`` the run ran under, empty when unfiltered.

    """

    run_id: str = ""
    job_id: str = ""
    started_at: str = ""
    host_class: str = ""
    load_1m: float = 0.0
    fallback_host: bool = False
    held_lease: bool = False
    filter: str = ""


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
        row_kind: ``whole``, ``net`` (less its sink arm) or ``sink`` (a sink arm).
        net_sink: The sink arm a net row's reads are less, empty on any other row.
        warm_counts: Each read's warm count, None where its row has none.
        until: Closing conditions the comparison added, such as ``owner``.
        gungraun: Read by a Gungraun bench target, which reports a view id.
        equivalent_test: The approved decode test's path on a whole row whose
            output changed equivalently, empty otherwise.

    """

    id: str
    values: Sequence[float]
    meta: Mapping[str, object] = field(default_factory=dict)
    required: bool = False
    noise_floor: str = ""
    build_floor: str = ""
    row_kind: str = WHOLE
    net_sink: str = ""
    warm_counts: Sequence[object] = ()
    until: Sequence[str] = ()
    gungraun: bool = False
    equivalent_test: str = ""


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


def view_id(meta: Mapping[str, object], *, gungraun: bool) -> str:
    """Return the arm's view id, observed before static.

    A Gungraun arm that reports none is unknown (empty). Any other row has no
    byte view, so it reads ``none``.
    """
    for key in ("view_id", STATIC_VIEW):
        value = _text(meta.get(key))
        if value:
            return value
    return "" if gungraun else NO_VIEW


def is_cold(meta: Mapping[str, object]) -> bool:
    """Return whether the arm's inventory line marks it cold."""
    return meta.get(STATIC_COLD) is True


def warm_count(arm: Arm) -> str:
    """Return the median of the reads' warm counts, empty on a cold row or a gap."""
    counts = [
        float(c)
        for c in arm.warm_counts
        if isinstance(c, int | float) and not isinstance(c, bool)
    ]
    if is_cold(arm.meta) or not counts:
        return ""
    if len(counts) != len(arm.warm_counts):
        return ""
    middle = statistics.median(counts)
    return str(int(middle)) if middle.is_integer() else f"{middle:.1f}"


def until(arm: Arm, metric: str, run: Run) -> list[str]:
    """Return the conditions that keep the row provisional, empty when settled.

    CPU-time rows and interference-sensitive arms wait on the job record's load
    samples, and a missing ``interference_sensitive`` is unknown, so it waits too.
    A build mule's rows wait for a run that held the bench lease.
    """
    conditions = []
    sensitive = arm.meta.get("interference_sensitive")
    if "instructions" not in metric or sensitive is not False:
        conditions.append(LOAD_SAMPLES)
    if run.fallback_host and not run.held_lease:
        conditions.append(BENCH_LEASE)
    conditions += [c for c in arm.until if c not in conditions]
    return conditions


def _stat(stat: Callable[[Sequence[float]], float], values: Sequence[float]) -> str:
    """Return the statistic to one decimal, empty for an arm with no reading."""
    return f"{stat(values):.1f}" if values else ""


def row(arm: Arm, manifest: Mapping[str, object], run: Run) -> dict[str, str]:
    """Return one TSV row for an AFTER arm.

    Raises:
        ValueError: The row's kind and sink don't hold together (see ``check_kind``).

    """
    meta = arm.meta
    provenance = _mapping(manifest.get("provenance"))
    verbose = _text(provenance.get("rustc"))
    digests = _mapping(manifest.get("feature_digests"))
    source = _text(meta.get("source"))
    gungraun_row = source in digests
    metric = _text(meta.get("metric")) or ("instructions" if gungraun_row else "")
    check_kind(arm.id, arm.row_kind, metric, arm.net_sink)
    conditions = until(arm, metric, run)
    return {
        "run_id": run.run_id,
        "job_id": run.job_id,
        "started_at": run.started_at,
        "workload": _text(meta.get("workload")),
        "id": arm.id,
        "arm": _text(meta.get("arm")) or arm.id.rsplit("::", 1)[-1],
        "unit": _text(meta.get("unit")),
        "b": _text(meta.get("b")),
        "n": _text(meta.get("n")),
        "path_label": _text(meta.get("path_label")),
        "required": _text(arm.required),
        "control": _text(bool(meta.get("control", False))),
        "metric": metric,
        "row_kind": arm.row_kind,
        "net_sink": arm.net_sink,
        "median": _stat(statistics.median, arm.values),
        "min": _stat(min, arm.values),
        "max": _stat(max, arm.values),
        "noise_floor": arm.noise_floor,
        "build_floor": arm.build_floor,
        "fingerprint": _text(meta.get("fingerprint")),
        "expect": expected_digest(meta),
        "equivalent_test": arm.equivalent_test,
        "revision": _text(manifest.get("commit"))[:12],
        "host_class": run.host_class,
        "runner_version": _text(manifest.get("runner")) if gungraun_row else "",
        "gungraun_version": _text(manifest.get("gungraun")) if gungraun_row else "",
        "lock_overlay": _text(manifest.get("overlay")) if gungraun_row else "",
        "rustc": _rustc_field(verbose, "release"),
        "target": _rustc_field(verbose, "host"),
        "rustflags": _text(provenance.get("rustflags")),
        "profile": _text(provenance.get("profile")),
        "feature_digest": _text(digests.get(source)),
        "allocator": _text(meta.get("allocator")),
        "load_1m": f"{run.load_1m:.2f}",
        "resettable": _text(meta.get("resettable")),
        "cold": _text(meta.get(STATIC_COLD)),
        "warm_count": warm_count(arm),
        "view_id": view_id(meta, gungraun=arm.gungraun),
        "state_digest": _text(meta.get("state_digest")),
        "end_state_digest": _text(meta.get("end_state_digest")),
        "schedule": _text(meta.get("schedule")),
        "standing": PROVISIONAL if conditions else SETTLED,
        "until": ",".join(conditions),
        "dropped_reason": "",
    }


REWRITE_CMD = "hyperi-ci bench rewrite-baseline"


def _load(baseline: Path) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    """Return the baseline's header and rows, both empty when the file is absent."""
    if not baseline.is_file():
        return (), []
    with baseline.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        rows = list(reader)
        return tuple(reader.fieldnames or ()), rows


def _check_rows(baseline: Path, rows: Sequence[Mapping[str, str]]) -> None:
    """Fail the first row whose kind and sink don't hold together."""
    for r in rows:
        try:
            check_kind(
                r.get("id", ""),
                r.get("row_kind", ""),
                r.get("metric") or "",
                r.get("net_sink", ""),
            )
        except ValueError as exc:
            raise ValueError(f"{baseline.name}: {exc}") from None


def read_rows(baseline: Path) -> list[dict[str, str]]:
    """Return the baseline TSV's rows, none when the file is absent.

    Raises:
        ValueError: The header isn't :data:`COLUMNS` (run :data:`REWRITE_CMD`),
            or a row's kind and sink don't hold together (see ``check_kind``).

    """
    header, rows = _load(baseline)
    if rows and header != COLUMNS:
        missing = [c for c in COLUMNS if c not in header]
        extra = [c for c in header if c not in COLUMNS]
        raise ValueError(
            f"{baseline.name} has an older column set (missing {missing or 'none'}, "
            f"extra {extra or 'none'}). Run `{REWRITE_CMD} {baseline}` and commit it"
        )
    _check_rows(baseline, rows)
    return rows


def rewrite(baseline: Path) -> bool:
    """Rewrite an older baseline in :data:`COLUMNS`, and return whether it changed.

    A missing column reads empty. An older ``digest`` held the run's sum, not
    an expected digest, so it's dropped and ``expect`` stays empty. A row with
    no ``row_kind`` is a whole row.

    Raises:
        ValueError: A row's kind and sink don't hold together (see ``check_kind``).

    """
    if not baseline.is_file():
        return False
    _header, rows = _load(baseline)
    for r in rows:
        r.pop("digest", None)
        r["row_kind"] = r.get("row_kind") or WHOLE
        r["net_sink"] = r.get("net_sink") or ""
    _check_rows(baseline, rows)
    text = render(rows)
    if baseline.read_text(encoding="utf-8") == text:
        return False
    baseline.write_text(text, encoding="utf-8", newline="\n")
    return True


def check_kind(row_id: str, kind: str, metric: str, sink: str) -> None:
    """Fail a row whose kind is unknown or doesn't fit its metric and sink.

    Only an instruction metric has a net row, and only a net row names a sink.

    Raises:
        ValueError: The kind is unknown, a net row isn't on an instruction
            metric or names no sink, or another row names one.

    """
    if kind not in ROW_KINDS:
        raise ValueError(f"{row_id} has row kind {kind!r}")
    if kind == NET and "instructions" not in metric:
        raise ValueError(
            f"{row_id} is a net row on {metric!r}, not an instruction metric"
        )
    if (kind == NET) != bool(sink):
        named = f"names sink {sink!r}" if sink else "names no sink"
        raise ValueError(f"{row_id} is a {kind} row and {named}")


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
