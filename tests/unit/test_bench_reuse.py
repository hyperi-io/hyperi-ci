# Project:   HyperI CI
# File:      tests/unit/test_bench_reuse.py
# Purpose:   table --reuse over a bundle built from a real git repo
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""A built bundle compares by arm, and the standard's failures exit 1."""

import csv
import io
import json
import re
import socket
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from hyperi_ci import common
from hyperi_ci.cli import app
from hyperi_ci.languages.rust import bench_bundle as bb
from hyperi_ci.languages.rust import bench_load as bl
from hyperi_ci.languages.rust import bench_reuse as br
from hyperi_ci.languages.rust import bench_tsv as bt
from hyperi_ci.languages.rust.bench_config import BenchConfigError
from tests.git_helpers import git, init_repo

_ROW = {
    "kind": "instructions",
    "tool": "perf",
    "build_class": "release",
    "n": 10,
    "b": 1,
    "unit": "record",
    "path_label": "p",
    "metric": "instructions",
}

# The build copies rows.py into BENCH_OUT. It prints one BENCH_ROW per arm in
# arms.json, and adds one byte to runs.log a run.
_RUNNER = "import json, pathlib; [print('BENCH_ROW ' + json.dumps(r)) for r in json.loads(pathlib.Path('arms.json').read_text())]; pathlib.Path('runs.log').open('a').write('x')"
_BUILD = (
    "import os, pathlib, shutil; out = pathlib.Path(os.environ['BENCH_OUT']); "
    "shutil.copy('arms.json', out); (out / 'rows.py').write_text("
    + json.dumps(_RUNNER)
    + ")"
)
_CONFIG = (
    "bench:\n  version: 1\n  sources:\n    - kind: command\n      name: rows\n"
    f"      build: [{json.dumps(sys.executable)}, -c, {json.dumps(_BUILD)}]\n"
    f"      run: [{json.dumps(sys.executable)}, rows.py]\n"
)


# A command source reports no observed record, so no read carries ticks.
_NO_TICKS = " (tick rules not applied on before and after: no observed row)"
_NO_AFTER_TICKS = " (tick rules not applied on after: no observed row)"


def _commit(
    repo: Path,
    values: dict[str, float],
    required: list[str] | None,
    prints: dict[str, str | None] | None = None,
    extra: dict[str, dict] | None = None,
    dropped: dict[str, str] | None = None,
    inventory: list[str] | None = None,
    floors: dict[str, str] | None = None,
    observed: dict[str, list | None] | None = None,
) -> str:
    prints = prints or {}
    floors = floors or {}
    arms: list[dict] = [{**_INVENTORY, "id": arm} for arm in inventory or []]
    for arm, value in values.items():
        row = {**_ROW, "id": arm, "value": value, "record": "result"}
        row.update((extra or {}).get(arm, {}))
        fingerprint = prints.get(arm, f"fp-{arm}")
        if fingerprint is not None:
            row["fingerprint"] = fingerprint
        arms.append(row)
    # An observed row per arm, with no cpus or host where its value is None.
    for arm, cpus in (observed or {}).items():
        record = {"record": "observed", "id": arm, "fingerprint": f"fp-{arm}"}
        arms.append(record if cpus is None else {**record, "cpus": cpus, "host": _HOST})
    (repo / "arms.json").write_text(json.dumps(arms), encoding="utf-8")
    (repo / ".hyperi-ci.yaml").write_text(_CONFIG, encoding="utf-8")
    if required is not None:
        (repo / "docs").mkdir(exist_ok=True)
        base = {"unit": "record", "required": "true", "row_kind": "whole"}
        rows = [
            {**base, "id": arm, "noise_floor": floors.get(arm, "")} for arm in required
        ]
        rows += [
            {**base, "id": arm, "dropped_reason": why}
            for arm, why in (dropped or {}).items()
        ]
        (repo / "docs" / "performance.tsv").write_text(
            bt.render(rows), encoding="utf-8"
        )
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: arms")
    return git(repo, "rev-parse", "HEAD")


def _table(text: str, kind: str = "") -> dict[str, dict[str, str]]:
    """Key the table's rows by id: whole and sink rows, or those of ``kind``."""
    rows = csv.DictReader(io.StringIO(text), delimiter="\t")
    return {
        r["id"]: r
        for r in rows
        if (r["row_kind"] == kind if kind else r["row_kind"] != "net")
    }


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return init_repo(tmp_path / "repo")


def _build(repo: Path, before: str, after: str, out: Path, **kwargs: bool) -> int:
    """Build the bundle, then save a quiet load reading as --wait-load does."""
    rc = bb.build_only(repo, before, after, out, **kwargs)
    if rc == 0:
        (out / bl.LOAD_FILE).write_text('{"load_1m": 0.05}', encoding="utf-8")
    return rc


def test_reuse_records_the_saved_reading_and_fails_without_one(
    repo: Path, tmp_path: Path
) -> None:
    rev = _commit(repo, {"W1/a": 100.0}, ["W1/a"], observed={"W1/a": [_cpu(412)]})
    out = tmp_path / "bundle"
    assert _build(repo, rev, rev, out) == 0
    assert br.reuse(out, repeats=1)[0] == 0
    (reads,) = (out / br.READS_DIR).glob("*.json")
    text = reads.read_text(encoding="utf-8")
    log = json.loads(text)
    assert log["load_1m"] == 0.05
    # Public repos commit this file, so it has the host's id and never its name.
    assert [r["host"] for r in log["reads"]] == [
        {**_HOST, "hostname": br.host_id(_HOST["hostname"])}
    ] * 4
    assert _HOST["hostname"] not in text
    (out / bl.LOAD_FILE).unlink()
    assert br.reuse(out, repeats=1) == (1, "")


def test_every_required_arm_compares(repo: Path, tmp_path: Path) -> None:
    before = _commit(repo, {"W1/a": 100.0, "W2/b": 200.0}, ["W1/a", "W2/b"])
    after = _commit(
        repo,
        {"W1/a": 110.0, "W2/b": 200.0, "W3/new": 5.0, "W3/sink": 2.0},
        ["W1/a", "W2/b"],
        extra={"W3/new": {"sink_arm": "W3/sink"}},
    )
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=2)
    assert rc == 0
    rows = _table(text)
    assert rows["W1/a"]["status"] == f"ok{_NO_TICKS}"
    assert (
        rows["W1/a"]["before"],
        rows["W1/a"]["after"],
        rows["W1/a"]["delta_pct"],
    ) == ("100.0", "110.0", "10.000")
    assert (rows["W1/a"]["noise_floor"], rows["W1/a"]["gate"]) == (
        "0.000",
        "gated (no build floor)",
    )
    assert rows["W1/a"]["pairs"] == "10.000,10.000,10.000,10.000"
    assert rows["W1/a"]["fingerprint"] == "fp-W1/a"
    assert rows["W3/new"]["status"] == "new arm (not in the baseline)"
    assert (rows["W3/sink"]["status"], rows["W3/sink"]["row_kind"]) == (
        "new arm (not in the baseline)",
        "sink",
    )
    assert rows["W1/a"]["before_revision"] == before[:12]


@pytest.mark.parametrize(
    ("drops", "rc", "status"),
    [
        pytest.param(None, 1, "missing on after", id="unapproved"),
        pytest.param(
            {"W2/b": "merged into W1/a"},
            0,
            "dropped (approved: merged into W1/a)",
            id="approved",
        ),
    ],
)
def test_a_dropped_arm_fails_unless_the_owner_approved_it(
    repo: Path, tmp_path: Path, drops: dict[str, str] | None, rc: int, status: str
) -> None:
    before = _commit(repo, {"W1/a": 100.0, "W2/b": 200.0}, ["W1/a", "W2/b"])
    after = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    got_rc, text = br.reuse(out, repeats=1, drops=drops)
    assert got_rc == rc
    assert _table(text)["W2/b"]["status"] == status
    if drops:
        written = _table((out / "performance.tsv").read_text(encoding="utf-8"))
        assert written["W2/b"]["dropped_reason"] == "merged into W1/a"


@pytest.mark.parametrize("flag", ["--drop", "--equivalent"])
@pytest.mark.parametrize(
    "item",
    ["W2/b", "W2/b=", "=merged", "W2/b=  "],
    ids=["no-sep", "no-value", "no-id", "blank"],
)
def test_an_approval_flag_needs_an_id_and_a_value(
    tmp_path: Path, flag: str, item: str
) -> None:
    result = CliRunner().invoke(
        app, ["bench", "table", "--reuse", str(tmp_path), flag, item]
    )
    assert result.exit_code == 2
    assert f"{flag} needs ID=VALUE" in result.output


@pytest.mark.parametrize(
    "approval",
    [
        pytest.param({"drops": {"W9/typo": "gone"}}, id="drop-not-required"),
        pytest.param({"drops": {"W1/a": " "}}, id="drop-no-reason"),
        pytest.param({"equivalents": {"W9/typo": "t.rs"}}, id="test-not-required"),
        pytest.param({"equivalents": {"W1/a": " "}}, id="test-no-path"),
        pytest.param({"equivalents": {"W1/sink": "t.rs"}}, id="test-on-a-sink"),
    ],
)
def test_an_approval_must_name_a_required_arm_and_its_value(
    repo: Path, tmp_path: Path, approval: dict
) -> None:
    arms = ["W1/a", "W1/sink"]
    extra = {"W1/a": {"sink_arm": "W1/sink"}}
    rev = _commit(repo, {"W1/a": 300.0, "W1/sink": 200.0}, arms, extra=extra)
    out = tmp_path / "bundle"
    assert _build(repo, rev, rev, out) == 0
    assert br.reuse(out, repeats=1, **approval) == (1, "")


def test_a_first_baseline_takes_no_decode_test(repo: Path, tmp_path: Path) -> None:
    rev = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, rev, rev, out) == 0
    (out / "before" / bb.BASELINE_TSV).unlink()
    got = br.reuse(out, first_baseline=True, equivalents={"W1/a": "t.rs"})
    assert got == (1, "")


@pytest.mark.parametrize(
    ("inventory", "values", "rc", "statuses"),
    [
        pytest.param(
            ["W1/a", "W2/b"],
            {"W1/a": 90.0, "W2/b": 20.0},
            0,
            {
                "W1/a": f"ok (first baseline){_NO_AFTER_TICKS}",
                "W2/b": f"ok (first baseline){_NO_AFTER_TICKS}",
            },
            id="agrees",
        ),
        pytest.param(
            ["W1/a", "W2/gone"],
            {"W1/a": 90.0, "W3/stray": 1.0},
            1,
            {
                "W1/a": f"ok (first baseline){_NO_AFTER_TICKS}",
                "W2/gone": "in the static inventory, never observed",
                "W3/stray": "observed, not in the static inventory",
            },
            id="disagrees",
        ),
        pytest.param([], {"W1/a": 90.0}, 1, {}, id="empty-inventory"),
    ],
)
def test_a_first_baseline_requires_the_static_inventory(
    repo: Path,
    tmp_path: Path,
    inventory: list[str],
    values: dict[str, float],
    rc: int,
    statuses: dict[str, str],
) -> None:
    before = _commit(repo, {"W1/a": 100.0}, None)
    after = _commit(repo, values, None, inventory=inventory)
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    got_rc, text = br.reuse(out, repeats=1, first_baseline=True)
    assert got_rc == rc
    rows = _table(text)
    assert {i: r["status"] for i, r in rows.items()} == statuses
    if rc == 0:
        assert rows["W1/a"]["delta_pct"] == ""
        written = _table((out / "performance.tsv").read_text(encoding="utf-8"))
        assert {i: r["required"] for i, r in written.items()} == {
            "W1/a": "true",
            "W2/b": "true",
        }


@pytest.mark.parametrize(
    ("required", "first_baseline", "rc"),
    [
        pytest.param(["W1/a"], True, 1, id="has-a-baseline"),
        pytest.param([], True, 0, id="header-only"),
        pytest.param([], False, 1, id="header-only-without-the-flag"),
    ],
)
def test_a_first_baseline_needs_a_tsv_with_no_rows(
    repo: Path, tmp_path: Path, required: list[str], first_baseline: bool, rc: int
) -> None:
    rev = _commit(repo, {"W1/a": 100.0}, required, inventory=["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, rev, rev, out) == 0
    got_rc, text = br.reuse(out, repeats=1, first_baseline=first_baseline)
    assert (got_rc, bool(text)) == (rc, rc == 0)


@pytest.mark.parametrize(
    ("before", "after", "noise", "median", "split", "verdict"),
    [
        pytest.param(
            [100.0] * 6,
            [101.0, 102.0, 103.0, 104.0, 105.0, 106.0],
            1.5,
            3.5,
            False,
            "inconclusive",
            id="median-of-six-is-the-middle-two-mean",
        ),
        pytest.param(
            [100.0] * 6,
            [101.0, 102.0, 103.0, 104.0, 105.0, 106.0],
            1.0,
            3.5,
            False,
            "inconclusive",
            id="halves-apart-by-exactly-the-floor",
        ),
        pytest.param(
            [100.0, 104.0, 100.0, 104.0, 100.0, 104.0],
            [102.0] * 6,
            0.5,
            0.038,
            True,
            br.SPLIT,
            id="steady-drift-is-split",
        ),
        pytest.param(
            [103.0, 100.0, 103.0, 100.0, 103.0, 100.0],
            [100.0] * 6,
            0.5,
            -1.456,
            True,
            br.SPLIT,
            id="interference-on-a1-is-split-never-a-win",
        ),
    ],
)
def test_abba_deltas(
    before: list[float],
    after: list[float],
    noise: float,
    median: float,
    split: bool,
    verdict: str,
) -> None:
    deltas = br.abba_deltas(before, after, noise=noise)
    assert (round(deltas.median, 3), deltas.split) == (median, split)
    assert len(deltas.pairs) == 6
    columns = br._delta_columns({"before": before, "after": after}, noise, 0.1)
    assert columns["verdict"] == verdict


@pytest.mark.parametrize(
    ("noise", "floor", "verdict"),
    [
        pytest.param(None, "noise floor", "inconclusive (noise floor missing)"),
        pytest.param(None, "net floor", "inconclusive (net floor missing)"),
        pytest.param(0.0, "noise floor", "win", id="a-measured-zero-is-judged"),
    ],
)
def test_a_missing_floor_is_inconclusive_never_zero(
    noise: float | None, floor: str, verdict: str
) -> None:
    got = {"before": [100.0] * 4, "after": [98.0] * 4}
    columns = br._delta_columns(got, noise, 0.1, floor)
    assert columns["verdict"] == verdict
    assert columns["delta_pct"] == "-2.000"


@pytest.mark.parametrize(
    ("before", "after", "match"),
    [
        pytest.param([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], "3 before", id="odd"),
        pytest.param([1.0, 2.0], [1.0, 2.0, 3.0, 4.0], "2 before", id="uneven"),
        pytest.param([0.0, 2.0], [1.0, 2.0], "zero", id="zero-before"),
    ],
)
def test_abba_deltas_rejects_unpaired_reads(
    before: list[float], after: list[float], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        br.abba_deltas(before, after, noise=0.0)


_DIFFER = "fingerprint differs (before 7, after 8)"
_RESCHEDULED = "schedule changed: new baseline"


@pytest.mark.parametrize(
    ("before_print", "after_print", "allow", "trees", "rc", "status", "verdict"),
    [
        pytest.param("7", "7", False, None, 0, f"ok{_NO_TICKS}", "pass", id="same"),
        pytest.param(
            "7", "8", False, ("t1", "t1"), 1, _DIFFER, "pass", id="differ-same-schedule"
        ),
        pytest.param(
            "7", "8", True, ("t1", "t1"), 1, _DIFFER, "pass", id="differ-allowed"
        ),
        pytest.param(
            "7", "8", False, ("t1", "t2"), 0, _DIFFER, _RESCHEDULED, id="tree-moved"
        ),
        pytest.param(
            "7", "8", False, (None, None), 0, _DIFFER, _RESCHEDULED, id="null-tree"
        ),
        pytest.param(
            "7", "8", False, None, 0, _DIFFER, _RESCHEDULED, id="command-source"
        ),
        pytest.param(
            "7", None, False, None, 1, "no fingerprint on after", "pass", id="missing"
        ),
        pytest.param(
            None,
            None,
            True,
            None,
            0,
            f"ok (no fingerprint on before and after){_NO_TICKS}",
            "pass",
            id="missing-allowed",
        ),
    ],
)
def test_both_sides_must_read_the_same_input(
    repo: Path,
    tmp_path: Path,
    before_print: str | None,
    after_print: str | None,
    allow: bool,
    trees: tuple[str | None, str | None] | None,
    rc: int,
    status: str,
    verdict: str,
) -> None:
    before = _commit(repo, {"W1/a": 100.0}, ["W1/a"], {"W1/a": before_print})
    after = _commit(repo, {"W1/a": 101.0}, ["W1/a"], {"W1/a": after_print})
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    for side, tree in zip(br.SIDES, trees or (), strict=False):
        manifest = out / side / bb.MANIFEST
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["selection_trees"] = {"rows": tree}
        manifest.write_text(json.dumps(data), encoding="utf-8")
        bb.write_sums(out / side)
    got_rc, text = br.reuse(out, repeats=1, allow_no_fingerprint=allow)
    assert got_rc == rc
    row = _table(text)["W1/a"]
    assert (row["status"], row["verdict"]) == (status, verdict)


@pytest.mark.parametrize(
    ("before", "after", "steady"),
    [
        pytest.param(
            {"fixtures": "f", "selection_trees": {"a": "t", "b": "t"}},
            {"fixtures": "f", "selection_trees": {"a": "t", "b": "u"}},
            {"a"},
            id="per-source",
        ),
        pytest.param(
            {"fixtures": "f", "selection_trees": {"a": "t"}},
            {"fixtures": "g", "selection_trees": {"a": "t"}},
            set(),
            id="fixtures-moved",
        ),
        pytest.param(
            {"fixtures": "f"},
            {"fixtures": "f", "selection_trees": {"a": "t"}},
            set(),
            id="before-predates-trees",
        ),
    ],
)
def test_a_steady_source_needs_equal_fixtures_and_trees(
    before: dict, after: dict, steady: set[str]
) -> None:
    assert br.steady_sources({"before": before, "after": after}) == steady


_NEW = "new baseline, owner's disposition"
_VIEWS = "view ids differ, owner's disposition"
_HOST = {"hostname": "bench.example.net", "cpu_model": "i7-1255U", "kernel": "7.0.0"}


@pytest.mark.parametrize(
    ("before_extra", "after_extra", "verdict", "views"),
    [
        pytest.param(
            {"digest": "d1"}, {"digest": "d1"}, "pass", ("none", "none"), id="equal"
        ),
        pytest.param(
            {"expect": 1},
            {"expect": 2},
            f"incomparable (expected digest differs): {_NEW}",
            ("none", "none"),
            id="expect-differs",
        ),
        pytest.param(
            {"digest": "d1", "expect": 1},
            {"digest": "d2", "expect": 1},
            "pass",
            ("none", "none"),
            id="run-sum-differs-is-no-difference",
        ),
        pytest.param(
            {},
            {"state_digest": "s1", bt.STATIC_COLD: True},
            "pass",
            ("none", "none"),
            id="baseline-predates-the-fields",
        ),
        pytest.param(
            {"end_state_digest": "e1", bt.STATIC_COLD: False},
            {"end_state_digest": "e2", bt.STATIC_COLD: True},
            f"incomparable (end state digest differs, cold flag differs): {_NEW}",
            ("none", "none"),
            id="end-state-and-cold",
        ),
        pytest.param(
            {"expect": 1, "view_id": "v1"},
            {"expect": 2, "view_id": "v2"},
            f"incomparable (expected digest differs): {_NEW}",
            ("v1", "v2"),
            id="expect-outranks-view",
        ),
        pytest.param(
            {"view_id": "v1"},
            {"view_id": "v2"},
            f"not judged ({_VIEWS})",
            ("v1", "v2"),
            id="whole-arm-views-differ",
        ),
        pytest.param(
            {"sink_arm": "W1/sink", "view_id": "v1"},
            {"sink_arm": "W1/sink", "view_id": "v2"},
            f"pass ({_VIEWS})",
            ("v1", "v2"),
            id="net-row-views-differ",
        ),
        pytest.param(
            {"view_id": "none"}, {}, "pass", ("none", "none"), id="none-is-no-view"
        ),
        pytest.param(
            {"host": _HOST},
            {"host": {**_HOST, "hostname": "mule"}},
            f"incomparable (host differs): {_NEW}",
            ("none", "none"),
            id="host-differs",
        ),
        pytest.param(
            {"schedule": "s1"},
            {"schedule": "s2"},
            f"incomparable (call schedule differs): {_NEW}",
            ("none", "none"),
            id="schedule-differs",
        ),
        pytest.param(
            {}, {"schedule": "s2"}, "pass", ("none", "none"), id="schedule-one-side"
        ),
    ],
)
def test_an_arm_compares_only_when_its_sides_match(
    repo: Path,
    tmp_path: Path,
    before_extra: dict,
    after_extra: dict,
    verdict: str,
    views: tuple[str, str],
) -> None:
    values = {"W1/a": 300.0, "W1/sink": 200.0}
    arms = list(values)
    before = _commit(repo, values, arms, extra={"W1/a": before_extra})
    # A sink path label change keeps the second commit distinct when the extras match.
    after_sink = {"path_label": "after"}
    after = _commit(
        repo, values, arms, extra={"W1/a": after_extra, "W1/sink": after_sink}
    )
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    whole = _table(text)["W1/a"]
    row = _table(text, "net").get("W1/a", whole)
    assert row["verdict"] == verdict
    if row is not whole:
        assert whole["verdict"] == f"not judged ({_VIEWS})"
    assert (row["view_id_before"], row["view_id_after"]) == views
    expected = (bt.expected_digest(before_extra), bt.expected_digest(after_extra))
    assert (row["expect_before"], row["expect_after"]) == expected
    written = _table((out / "performance.tsv").read_text(encoding="utf-8"))
    assert written["W1/a"]["expect"] == expected[1]


@pytest.mark.parametrize(
    ("before_extra", "after_extra", "verdicts", "note", "test"),
    [
        pytest.param(
            {"expect": 1},
            {"expect": 2},
            (f"{br.EQUIVALENT} (pass)", None),
            "",
            "tests/decode.rs",
            id="expect-only",
        ),
        pytest.param(
            {"expect": 1, bt.STATIC_COLD: False},
            {"expect": 2, bt.STATIC_COLD: True},
            (
                f"incomparable (expected digest differs, cold flag differs): {_NEW}",
                None,
            ),
            "equivalent not applied: cold flag differs",
            "",
            id="another-difference",
        ),
        pytest.param(
            {"expect": 1},
            {"expect": 1},
            ("pass", None),
            "equivalent not applied: expected digest matches",
            "",
            id="no-output-change",
        ),
        pytest.param(
            {"expect": 1, "sink_arm": "W1/sink"},
            {"expect": 2, "sink_arm": "W1/sink"},
            (
                f"{br.EQUIVALENT} (pass)",
                f"incomparable (expected digest differs): {_NEW}",
            ),
            "",
            "tests/decode.rs",
            id="net-row-stays-incomparable",
        ),
    ],
)
def test_an_approved_decode_test_compares_only_the_whole_row(
    repo: Path,
    tmp_path: Path,
    before_extra: dict,
    after_extra: dict,
    verdicts: tuple[str, str | None],
    note: str,
    test: str,
) -> None:
    values = {"W1/a": 300.0, "W1/sink": 200.0}
    arms = list(values)
    before = _commit(repo, values, arms, extra={"W1/a": before_extra})
    after_sink = {"path_label": "after"}
    after = _commit(
        repo, values, arms, extra={"W1/a": after_extra, "W1/sink": after_sink}
    )
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=1, equivalents={"W1/a": "tests/decode.rs"})
    assert rc == 0
    whole, net = _table(text)["W1/a"], _table(text, "net").get("W1/a")
    assert (whole["verdict"], net and net["verdict"]) == verdicts
    assert whole["equivalent_test"] == test
    if note:
        assert f"({note})" in whole["status"]
    else:
        assert "equivalent not applied" not in whole["status"]
    if net is not None:
        assert "(equivalent not applied: a net row stays incomparable)" in net["status"]
    written = _table((out / "performance.tsv").read_text(encoding="utf-8"))
    assert written["W1/a"]["equivalent_test"] == test
    written_net = _table((out / "performance.tsv").read_text(encoding="utf-8"), "net")
    assert written_net.get("W1/a", {}).get("equivalent_test", "") == ""


@pytest.mark.parametrize(
    ("meta", "digest"),
    [
        pytest.param({"digest": 30, "expect": 3}, "3", id="expect-over-run-sum"),
        pytest.param({"digest": 30, "expect": None}, "", id="extra-row-has-none"),
        pytest.param({"digest": "d1"}, "", id="harness-predates-expect"),
        pytest.param({}, "", id="neither"),
    ],
)
def test_the_reported_digest_is_the_expected_one(meta: dict, digest: str) -> None:
    assert bt.expected_digest(meta) == digest


@pytest.mark.parametrize(
    ("text", "changed", "expect", "kind"),
    [
        pytest.param(
            "id\tdigest\tdropped_reason\nW0/old\t7\tmerged\n",
            True,
            "",
            "whole",
            id="run-sum-digest-dropped",
        ),
        pytest.param(
            "id\tmetric\trow_kind\tnet_sink\nW1/a\tinstructions\tnet\tW1/s\n",
            True,
            "",
            "net",
            id="kind-kept",
        ),
        pytest.param(None, False, None, None, id="absent"),
    ],
)
def test_rewrite_brings_an_older_baseline_to_the_columns(
    tmp_path: Path, text: str | None, changed: bool, expect: str | None, kind: str
) -> None:
    baseline = tmp_path / "performance.tsv"
    if text is not None:
        baseline.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="rewrite-baseline"):
            bt.read_rows(baseline)
    assert bt.rewrite(baseline) is changed
    if text is None:
        assert not baseline.exists()
        return
    (only,) = bt.read_rows(baseline)
    assert (only["expect"], "digest" in only, only["row_kind"]) == (expect, False, kind)
    assert bt.rewrite(baseline) is False


def test_rewrite_refuses_a_row_that_does_not_hold_together(tmp_path: Path) -> None:
    baseline = tmp_path / "performance.tsv"
    baseline.write_text(
        "id\tmetric\trow_kind\nW1/a\tinstructions\tgross\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="row kind 'gross'"):
        bt.rewrite(baseline)
    assert "gross" in baseline.read_text(encoding="utf-8")


def test_the_overlay_and_schedule_reach_a_gungraun_row() -> None:
    arm = bt.Arm("W1/a", [1.0], {"source": "instr", "schedule": "s1"})
    manifest = {
        "feature_digests": {"instr": "f"},
        "overlay": "gungraun 0.20.0 -> 0.20.1",
    }
    written = bt.row(arm, manifest, bt.Run())
    assert (written["lock_overlay"], written["schedule"]) == (
        "gungraun 0.20.0 -> 0.20.1",
        "s1",
    )
    other = bt.row(bt.Arm("W1/c", [1.0], {"source": "cmd"}), manifest, bt.Run())
    assert (other["lock_overlay"], other["schedule"]) == ("", "")


@pytest.mark.parametrize(
    ("kind", "metric", "sink", "error"),
    [
        pytest.param("whole", "instructions", "", None, id="whole"),
        pytest.param("sink", "task-clock", "", None, id="sink"),
        pytest.param("net", "instructions", "W1/s", None, id="net"),
        pytest.param("gross", "instructions", "", "row kind 'gross'", id="unknown"),
        pytest.param(
            "net", "task-clock", "W1/s", "not an instruction metric", id="net-cpu-time"
        ),
        pytest.param("net", "instructions", "", "names no sink", id="net-no-sink"),
        pytest.param(
            "whole", "instructions", "W1/s", "names sink 'W1/s'", id="whole-with-sink"
        ),
    ],
)
def test_a_rows_kind_fits_its_metric_and_sink(
    tmp_path: Path, kind: str, metric: str, sink: str, error: str | None
) -> None:
    baseline = tmp_path / bb.BASELINE_TSV
    baseline.parent.mkdir()
    fields = {"metric": metric, "row_kind": kind, "net_sink": sink}
    baseline.write_text(
        bt.render([{"id": "W1/a", **fields, "noise_floor": "0.4"}]), encoding="utf-8"
    )
    arm = bt.Arm("W1/a", [1.0], {"metric": metric}, row_kind=kind, net_sink=sink)
    if error is None:
        assert bt.read_rows(baseline)[0]["row_kind"] == kind
        assert bt.row(arm, {}, bt.Run())["net_sink"] == sink
        floors = br.committed_floors(tmp_path)
        assert floors == ({} if kind == "net" else {"W1/a": 0.4})
        return
    with pytest.raises(ValueError, match=error):
        bt.read_rows(baseline)
    with pytest.raises(ValueError, match=error):
        bt.row(arm, {}, bt.Run())


@pytest.mark.parametrize(
    ("meta", "run", "added", "until"),
    [
        pytest.param(
            {"interference_sensitive": False}, {}, (), "", id="settled-instructions"
        ),
        pytest.param({"interference_sensitive": True}, {}, (), "#1751", id="sensitive"),
        pytest.param({}, {}, (), "#1751", id="sensitivity-unknown"),
        pytest.param(
            {"interference_sensitive": False, "metric": "task-clock"},
            {},
            (),
            "#1751",
            id="cpu-time",
        ),
        pytest.param(
            {"interference_sensitive": False},
            {"fallback_host": True},
            (),
            "bench-lease",
            id="build-mule-without-the-lease",
        ),
        pytest.param(
            {"interference_sensitive": False},
            {"fallback_host": True, "held_lease": True},
            (),
            "",
            id="build-mule-with-the-lease",
        ),
        pytest.param(
            {"interference_sensitive": False},
            {},
            ("owner",),
            "owner",
            id="short-replay-read",
        ),
        pytest.param(
            {},
            {"fallback_host": True},
            ("owner",),
            "#1751,bench-lease,owner",
            id="all-three",
        ),
    ],
)
def test_a_row_stays_provisional_until_each_condition_closes(
    meta: dict, run: dict, added: tuple[str, ...], until: str
) -> None:
    arm = bt.Arm("W1/a", [1.0], {"metric": "instructions", **meta}, until=added)
    got = bt.row(arm, {}, bt.Run(**run))
    assert (got["standing"], got["until"]) == (
        "provisional" if until else "settled",
        until,
    )


@pytest.mark.parametrize(
    ("before", "after", "verdict", "harness", "want_verdict", "want_status"),
    [
        # n 10, before 100, delta -10%: 100 instructions saved, so 5 is the limit.
        pytest.param(
            [1000] * 2,
            [1006] * 2,
            "win",
            True,
            "win (warm-count rise over 5% of the 100 saved, owner's disposition)",
            "ok (warm-count rise +6)",
            id="rise-over-5pct-holds-the-win",
        ),
        pytest.param(
            [1000] * 2,
            [1005] * 2,
            "win",
            True,
            "win",
            "ok (warm-count rise +5)",
            id="rise-at-5pct-keeps-the-win",
        ),
        pytest.param(
            [1000] * 2,
            [990] * 2,
            "win",
            True,
            "win",
            "ok",
            id="a-fall-prints-nothing",
        ),
        pytest.param(
            [1000] * 2,
            [1500] * 2,
            "pass",
            True,
            "pass",
            "ok (warm-count rise +500)",
            id="a-non-win-only-prints-its-rise",
        ),
        pytest.param(
            [1000, None],
            [1000] * 2,
            "win",
            True,
            "win (warm count unknown, owner's disposition)",
            "ok",
            id="a-gungraun-gap-holds-the-win",
        ),
        pytest.param(
            [],
            [],
            "win",
            False,
            "win",
            "ok",
            id="a-command-row-with-none-keeps-its-win",
        ),
    ],
)
def test_a_warm_count_rise_over_5pct_of_saving_holds_a_win(
    before: list[object],
    after: list[object],
    verdict: str,
    harness: bool,
    want_verdict: str,
    want_status: str,
) -> None:
    line = {
        "verdict": verdict,
        "status": "ok",
        "n": "10",
        "before": "100.0",
        "delta_pct": "-10.000",
    }
    br.warm_check(line, br.warm_rise(before, after), harness=harness)
    assert (line["verdict"], line["status"]) == (want_verdict, want_status)


@pytest.mark.parametrize(
    ("counts", "meta", "expected"),
    [
        pytest.param((10, 12, 11), {}, "11", id="median"),
        pytest.param((10, 11), {}, "10.5", id="even-count"),
        pytest.param((10, None, 12), {}, "", id="a-read-without-one"),
        pytest.param((), {}, "", id="none-reported"),
        pytest.param((10, 12, 11), {bt.STATIC_COLD: True}, "", id="cold-row"),
        pytest.param((10, 12, 11), {"cold": True}, "11", id="observed-cold-alone"),
        pytest.param((True, 12, 11), {}, "", id="a-bool-is-not-a-count"),
    ],
)
def test_the_warm_count_is_the_reads_median(
    counts: tuple, meta: dict, expected: str
) -> None:
    assert bt.warm_count(bt.Arm("W1/a", [1.0], meta, warm_counts=counts)) == expected


@pytest.mark.parametrize(
    ("meta", "gungraun", "expected"),
    [
        pytest.param({"view_id": "v1"}, True, "v1", id="observed"),
        pytest.param({bt.STATIC_VIEW: "v2"}, True, "v2", id="static"),
        pytest.param({"view_id": "none"}, True, "none", id="no-byte-view"),
        pytest.param({}, True, "", id="harness-reported-none-unknown"),
        pytest.param({}, False, "none", id="extra-row-has-no-view"),
    ],
)
def test_a_view_id_is_none_or_unknown(
    meta: dict, gungraun: bool, expected: str
) -> None:
    assert bt.view_id(meta, gungraun=gungraun) == expected


_KNOWN = {
    "expect": 1,
    "state_digest": "s",
    "end_state_digest": "e",
    bt.STATIC_COLD: False,
    "resettable": True,
    "view_id": "none",
}


@pytest.mark.parametrize(
    ("before", "after", "reasons"),
    [
        pytest.param(_KNOWN, _KNOWN, [], id="all-known"),
        pytest.param(
            {k: v for k, v in _KNOWN.items() if k != "state_digest"},
            {k: v for k, v in _KNOWN.items() if k != "state_digest"},
            ["start state digest unknown on before and after"],
            id="both-missing-is-never-equal",
        ),
        pytest.param(
            _KNOWN,
            {**_KNOWN, "view_id": None},
            ["view id unknown on after"],
            id="view-id",
        ),
        pytest.param(
            {**_KNOWN, bt.STATIC_COLD: None, "expect": None},
            _KNOWN,
            ["expected digest unknown on before", "cold flag unknown on before"],
            id="older-harness",
        ),
    ],
)
def test_an_unreported_field_is_unknown_on_its_side(
    before: dict, after: dict, reasons: list[str]
) -> None:
    assert br.unknown(before, after) == reasons


@pytest.mark.parametrize(
    ("after_value", "resettable", "verdict"),
    [
        pytest.param(
            303.3,
            False,
            "pass (non-resettable, median +1.100% at or over +1%, owner's disposition)",
            id="non-resettable-over-1",
        ),
        pytest.param(302.7, False, "pass", id="non-resettable-under-1"),
        pytest.param(303.3, True, "pass", id="resettable-over-1"),
        pytest.param(303.3, None, "pass", id="flag-not-reported"),
    ],
)
def test_a_non_resettable_arm_over_one_percent_goes_to_the_owner(
    repo: Path,
    tmp_path: Path,
    after_value: float,
    resettable: bool | None,
    verdict: str,
) -> None:
    extra = {} if resettable is None else {"resettable": resettable}
    before = _commit(repo, {"W1/a": 300.0}, ["W1/a"], extra={"W1/a": extra})
    after = _commit(repo, {"W1/a": after_value}, ["W1/a"], extra={"W1/a": extra})
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    assert _table(text)["W1/a"]["verdict"] == verdict


def _cpu(ticks: int, busy: int | None = 0, sibling: int | None = 1) -> dict:
    return {
        "cpu": 0,
        "sibling_cpu": sibling,
        "interval_ticks": ticks,
        "sibling_busy_ticks": busy,
    }


_QUIET = [_cpu(412)]
_SKIPPED = "sibling check skipped: no SMT sibling"
_PROVISIONAL = (
    " (provisional: a sink arm read under 200 ticks with its sibling busy,"
    " rerun the arm once, then owner's disposition)"
)


@pytest.mark.parametrize(
    ("before", "after", "replay", "sink_only", "expected"),
    [
        pytest.param(
            [None],
            [None],
            None,
            False,
            (None, "", ["tick rules not applied on before and after: no observed row"]),
            id="no-observed-row",
        ),
        pytest.param(
            [_QUIET, None],
            [_QUIET, _QUIET],
            None,
            False,
            (None, "", ["tick rules not applied on before: no observed row"]),
            id="one-read-without-an-observed-row",
        ),
        pytest.param(
            [_QUIET],
            [_QUIET, []],
            None,
            False,
            ("inconclusive (an observed row without cpus on after, rerun)", "", []),
            id="observed-row-without-cpus",
        ),
        pytest.param(
            [_QUIET],
            [_QUIET],
            {"before": [[]], "after": [_QUIET]},
            False,
            (
                "inconclusive (a sink arm observed row without cpus on before, rerun)",
                "",
                [],
            ),
            id="replay-observed-row-without-cpus",
        ),
        pytest.param([_QUIET], [_QUIET], None, False, (None, "", []), id="quiet"),
        pytest.param(
            [_QUIET],
            [[_cpu(199)]],
            None,
            False,
            (
                "inconclusive (a read under 200 ticks on after,"
                " raise N to span 400, rerun)",
                "",
                [],
            ),
            id="short-read",
        ),
        pytest.param(
            [[_cpu(200)]], [_QUIET], None, False, (None, "", []), id="200-is-enough"
        ),
        pytest.param(
            [[_cpu(150)]],
            [[_cpu(150)]],
            None,
            True,
            (None, "", []),
            id="sink-only-short",
        ),
        pytest.param(
            [[_cpu(412, busy=5)]],
            [_QUIET],
            None,
            False,
            ("inconclusive (sibling busy on before, rerun)", "", []),
            id="busy-past-1pct",
        ),
        pytest.param(
            [[_cpu(412, busy=4)]],
            [_QUIET],
            None,
            False,
            (None, "", []),
            id="busy-in-1pct",
        ),
        pytest.param(
            [[_cpu(200, busy=2)]],
            [[_cpu(200, busy=3)]],
            None,
            False,
            ("inconclusive (sibling busy on after, rerun)", "", []),
            id="2-tick-floor",
        ),
        pytest.param(
            [[_cpu(150, busy=3)]],
            [_QUIET],
            None,
            True,
            ("inconclusive (sibling busy on before, rerun)", "", []),
            id="sink-only-busy",
        ),
        pytest.param(
            [[_cpu(412, busy=None, sibling=None)]],
            [_QUIET],
            None,
            False,
            (None, "", [_SKIPPED]),
            id="no-smt-sibling",
        ),
        pytest.param(
            [_QUIET],
            [_QUIET],
            {"before": [[_cpu(150, busy=1)]], "after": [[_cpu(150)]]},
            False,
            (None, _PROVISIONAL, []),
            id="replay-short-and-lightly-busy",
        ),
        pytest.param(
            [_QUIET],
            [_QUIET],
            {"before": [[_cpu(150)]], "after": [[_cpu(150)]]},
            False,
            (None, "", []),
            id="replay-short-and-quiet",
        ),
        pytest.param(
            [_QUIET],
            [_QUIET],
            {"before": [[_cpu(412, busy=1)]], "after": [_QUIET]},
            False,
            (None, "", []),
            id="replay-long-and-lightly-busy",
        ),
        pytest.param(
            [_QUIET],
            [_QUIET],
            {"before": [_QUIET], "after": [[_cpu(150, busy=3)]]},
            False,
            ("inconclusive (sink arm sibling busy on after, rerun)", "", []),
            id="replay-busy",
        ),
        pytest.param(
            [_QUIET],
            [_QUIET],
            {"before": [[_cpu(150, busy=None, sibling=None)]], "after": [_QUIET]},
            False,
            (None, "", [_SKIPPED]),
            id="replay-no-smt-sibling",
        ),
    ],
)
def test_each_reads_ticks_set_the_verdict(
    before: list,
    after: list,
    replay: dict | None,
    sink_only: bool,
    expected: tuple,
) -> None:
    own = br.check_ticks({"before": before, "after": after})
    sink = None if replay is None else br.check_ticks(replay)
    assert br.tick_rules(own, sink, sink_only=sink_only) == expected


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        pytest.param({}, False, id="no-rows"),
        pytest.param({"a": [None, None]}, False, id="no-observed-row"),
        pytest.param({"a": [[], []], "b": [None]}, True, id="none-with-cpus"),
        pytest.param({"a": [[], _QUIET]}, False, id="one-read-with-cpus"),
        pytest.param({"a": [[]], "b": [_QUIET]}, False, id="another-row-with-cpus"),
    ],
)
def test_a_side_predates_cpus_only_when_no_observed_row_has_them(
    rows: dict, expected: bool
) -> None:
    assert br.predates_cpus(rows) is expected


_OLD_BEFORE = "ok (no tick data: harness predates cpus on before)"
_OLD_AFTER = "the after harness predates cpus, update the harness"


@pytest.mark.parametrize(
    ("before", "after", "rc", "rows"),
    [
        pytest.param(
            {"W1/a": None, "W2/b": None},
            {"W1/a": _QUIET, "W2/b": _QUIET},
            0,
            {
                "W1/a": (_OLD_BEFORE, "pass"),
                "W2/b": (
                    _OLD_BEFORE,
                    "not judged (no tick data: harness predates cpus)",
                ),
            },
            id="before-predates",
        ),
        pytest.param(
            {"W1/a": None, "W2/b": None},
            {"W1/a": [_cpu(150)], "W2/b": _QUIET},
            0,
            {
                "W1/a": (
                    _OLD_BEFORE,
                    "inconclusive (a read under 200 ticks on after,"
                    " raise N to span 400, rerun)",
                ),
                "W2/b": (
                    _OLD_BEFORE,
                    "not judged (no tick data: harness predates cpus)",
                ),
            },
            id="before-predates-after-still-checked",
        ),
        pytest.param(
            {"W1/a": _QUIET, "W2/b": _QUIET},
            {"W1/a": None, "W2/b": None},
            1,
            {arm: (_OLD_AFTER, "") for arm in ("W1/a", "W2/b")},
            id="after-predates",
        ),
        pytest.param(
            {"W1/a": None, "W2/b": None},
            {"W1/a": None, "W2/b": None},
            1,
            {arm: (_OLD_AFTER, "") for arm in ("W1/a", "W2/b")},
            id="both-predate",
        ),
        pytest.param(
            {"W1/a": _QUIET, "W2/b": _QUIET},
            {"W1/a": _QUIET, "W2/b": None},
            0,
            {
                "W1/a": ("ok", "pass"),
                "W2/b": (
                    "ok",
                    "inconclusive (an observed row without cpus on after, rerun)",
                ),
            },
            id="one-row-missed",
        ),
    ],
)
def test_a_harness_older_than_cpus_never_asks_for_a_rerun(
    repo: Path, tmp_path: Path, before: dict, after: dict, rc: int, rows: dict
) -> None:
    arms = {"W1/a": 100.0, "W2/b": 200.0}
    # W2/b reads CPU time, which gets no verdict without tick data.
    extra = {"W2/b": {"metric": "task-clock"}}
    old = _commit(repo, arms, list(arms), extra=extra, observed=before)
    (repo / "after.txt").write_text("after", encoding="utf-8")
    new = _commit(repo, arms, list(arms), extra=extra, observed=after)
    out = tmp_path / "bundle"
    assert _build(repo, old, new, out) == 0
    got_rc, text = br.reuse(out, repeats=1)
    assert got_rc == rc
    table = _table(text)
    assert {
        arm: (table[arm]["status"], table[arm]["verdict"] or "") for arm in arms
    } == rows


@pytest.mark.parametrize(
    ("before", "after", "row", "status", "verdict"),
    [
        pytest.param(
            False, False, {}, " (short read: CPU-time void)", "pass", id="both"
        ),
        pytest.param(
            None,
            False,
            {},
            "",
            "inconclusive (a read under 200 ticks on after, raise N to span 400;"
            " sibling busy on after, rerun)",
            id="one-side-says-nothing",
        ),
        pytest.param(
            False,
            False,
            {"metric": "task-clock"},
            "",
            "inconclusive (a read under 200 ticks on after, raise N to span 400;"
            " sibling busy on after, rerun)",
            id="cpu-time",
        ),
    ],
)
def test_a_short_busy_read_voids_only_an_insensitive_arms_cpu_time(
    repo: Path,
    tmp_path: Path,
    before: bool | None,
    after: bool,
    row: dict[str, str],
    status: str,
    verdict: str,
) -> None:
    def side(sensitive: bool | None, cpus: list) -> str:
        said = {} if sensitive is None else {"interference_sensitive": sensitive}
        extra = {"W1/a": {**row, **said}}
        observed = {"W1/a": cpus}
        return _commit(repo, {"W1/a": 100.0}, ["W1/a"], extra=extra, observed=observed)

    old, new = side(before, _QUIET), side(after, [_cpu(150, busy=9)])
    out = tmp_path / "bundle"
    assert _build(repo, old, new, out) == 0
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    got = _table(text)["W1/a"]
    assert (got["status"], got["verdict"]) == (f"ok{status}", verdict)


_UNCONFIRMED = " (not confirmed by the whole arm, owner's disposition)"


@pytest.mark.parametrize(
    ("net", "whole", "verdict"),
    [
        pytest.param(("-9", "win"), ("-3", "win"), "win", id="win-confirmed"),
        pytest.param(
            ("-9", "win"),
            ("-1", "pass"),
            "pass (net win not confirmed by the whole arm)",
            id="win-inside-the-whole-arms-floor",
        ),
        pytest.param(
            ("-9", "win"),
            ("6", "rework"),
            "rework (net win not confirmed by the whole arm)",
            id="win-the-other-way",
        ),
        pytest.param(
            ("-9", "win"),
            ("-3", br.RECHECK_NEUTRAL),
            f"{br.RECHECK_NEUTRAL} (net win not confirmed by the whole arm)",
            id="win-the-recheck-took-back",
        ),
        pytest.param(("9", "rework"), ("3", "pass"), "rework", id="rework-confirmed"),
        pytest.param(
            ("9", "rework"), ("1", "pass"), f"rework{_UNCONFIRMED}", id="rework-alone"
        ),
        pytest.param(
            ("3", "owner's call"),
            ("-3", "win"),
            f"owner's call{_UNCONFIRMED}",
            id="regression-the-other-way",
        ),
        pytest.param(("1", "pass"), ("-3", "win"), "pass", id="pass-needs-no-support"),
        pytest.param(("-9", br.SPLIT), ("1", "pass"), br.SPLIT, id="inconclusive"),
    ],
)
def test_a_net_change_needs_the_whole_arm_to_move_with_it(
    net: tuple[str, str], whole: tuple[str, str], verdict: str
) -> None:
    line = {"delta_pct": net[0], "verdict": net[1]}
    floors = {"noise_floor": "0.5", "build_floor": "2.0"}
    br.confirm_net(line, {"delta_pct": whole[0], "verdict": whole[1], **floors})
    assert line["verdict"] == verdict


def test_the_table_applies_the_net_and_build_rules(repo: Path, tmp_path: Path) -> None:
    arms = ["W1/a", "W1/sink"]
    extra = {"W1/a": {"sink_arm": "W1/sink"}}
    before = _commit(repo, {"W1/a": 300.0, "W1/sink": 200.0}, arms, extra=extra)
    (repo / ".cargo").mkdir()
    (repo / ".cargo" / "config.toml").write_text(
        "[profile.release]\nlto = 'fat'\n", encoding="utf-8"
    )
    # The cheaper sink alone moves the net from 100 to 110.
    after = _commit(repo, {"W1/a": 300.0, "W1/sink": 190.0}, arms, extra=extra)
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    built = " (profile differs, owner's disposition)"
    assert _table(text)["W1/a"]["verdict"] == f"pass{built}"
    assert _table(text, "net")["W1/a"]["verdict"] == f"rework{_UNCONFIRMED}{built}"


def test_a_net_win_with_other_view_ids_stays_the_owners() -> None:
    line = {"delta_pct": "-9", "verdict": "win (x)", "view_id_before": "v1"}
    br.confirm_net(line, {"delta_pct": "1", "verdict": "pass"})
    assert line["verdict"] == "win (x)"


@pytest.mark.parametrize(
    ("change", "note"),
    [
        pytest.param({}, "", id="same-build"),
        pytest.param({"rustc": "rustc 1.101.0"}, "rustc differs", id="rustc"),
        pytest.param(
            {"config_rustflags": {"build": ["-O"]}}, "RUSTFLAGS differ", id="rustflags"
        ),
        pytest.param({"profile_settings": {"lto": "fat"}}, "profile differs", id="lto"),
        pytest.param({"cargo_lock": "beef"}, "", id="a-lockfile-is-recorded-apart"),
        pytest.param({"features": "f2"}, "features differ", id="features"),
        pytest.param(
            {"rustc": "rustc 1.101.0", "features": "f2"},
            "rustc and features differ",
            id="two-facts",
        ),
    ],
)
def test_a_different_build_goes_to_the_owner_by_name(change: dict, note: str) -> None:
    same = {"rustc": "rustc 1.100.1", "rustflags": "", "profile": "release"}
    after = {**same, **{k: v for k, v in change.items() if k != "features"}}
    manifests = {
        "before": {"provenance": same, "feature_digests": {"instr": "f1"}},
        "after": {
            "provenance": after,
            "feature_digests": {"instr": change.get("features", "f1")},
        },
    }
    line = {"delta_pct": "-9", "verdict": "win"}
    br.note_facts(line, br.differing_facts(manifests, "instr"))
    assert line["verdict"] == (f"win ({note}, owner's disposition)" if note else "win")


@pytest.mark.parametrize(
    "line",
    [
        pytest.param({"delta_pct": "1", "verdict": br.SPLIT}, id="inconclusive"),
        pytest.param({"delta_pct": "1", "verdict": br.RESCHEDULED}, id="new-baseline"),
        pytest.param({"verdict": ""}, id="not-compared"),
    ],
)
def test_a_row_with_no_verdict_names_no_build_fact(line: dict[str, str]) -> None:
    before = line["verdict"]
    br.note_facts(line, ["rustc"])
    assert line["verdict"] == before


@pytest.mark.parametrize(
    ("before", "after", "reasons"),
    [
        pytest.param({}, {"state_digest": "s1"}, [], id="absent-present"),
        pytest.param({"state_digest": "s1"}, {}, [], id="present-absent"),
        pytest.param({bt.STATIC_COLD: True}, {bt.STATIC_COLD: True}, [], id="equal"),
        pytest.param(
            {bt.STATIC_COLD: False, "resettable": True},
            {bt.STATIC_COLD: True, "resettable": True},
            ["cold flag differs"],
            id="differing",
        ),
        pytest.param({}, {}, [], id="absent-absent"),
        pytest.param(
            {"host": _HOST},
            {"host": {**_HOST, "kernel": "6.9.0"}},
            ["host differs"],
            id="host-differs",
        ),
        pytest.param(
            {"host": _HOST},
            {"host": dict(reversed(_HOST.items()))},
            [],
            id="host-same-in-another-key-order",
        ),
        pytest.param({}, {"host": _HOST}, [], id="host-absent-takes-the-jobs"),
        pytest.param(
            {"host": {**_HOST, "cpu_model": ""}},
            {"host": _HOST},
            [],
            id="unreadable-host-is-unreported",
        ),
    ],
)
def test_only_a_field_both_sides_report_can_differ(
    before: dict, after: dict, reasons: list[str]
) -> None:
    assert br.incomparable(before, after) == reasons


@pytest.mark.parametrize(
    ("before", "after", "reasons"),
    [
        pytest.param([(None, None)], [(None, None)], [], id="no-observed-row"),
        pytest.param([([], None)], [([], None)], [], id="neither-takes-the-jobs"),
        pytest.param([(_QUIET, _HOST)], [(_QUIET, _HOST)], [], id="both-written"),
        pytest.param(
            [(_QUIET, _HOST)],
            [(_QUIET, _HOST), (_QUIET, None)],
            ["an observed row with cpus but no host on after"],
            id="cpus-without-host",
        ),
        pytest.param(
            [(_QUIET, {**_HOST, "kernel": ""})],
            [(_QUIET, _HOST)],
            ["host unreadable (kernel) on before"],
            id="empty-part",
        ),
        pytest.param(
            [(_QUIET, {**_HOST, "kernel": ""}), (_QUIET, {**_HOST, "cpu_model": ""})],
            [(_QUIET, {**_HOST, "hostname": ""})],
            [
                "host unreadable (hostname) on after",
                "host unreadable (cpu_model, kernel) on before",
            ],
            id="each-side-names-its-parts",
        ),
        pytest.param(
            [(_QUIET, {**_HOST, "hostname": ""})],
            [(_QUIET, None)],
            [
                "host unreadable (hostname) on before",
                "an observed row with cpus but no host on after",
            ],
            id="both-faults",
        ),
    ],
)
def test_an_unreadable_or_missing_host_makes_the_row_inconclusive(
    before: list, after: list, reasons: list[str]
) -> None:
    assert br.host_rules({"before": before, "after": after}) == reasons


def test_a_host_with_an_empty_part_is_a_valid_record() -> None:
    line = {"id": "a", "record": "observed", "fingerprint": 1}
    line["host"] = {**_HOST, "cpu_model": ""}
    assert br.fingerprints("BENCH_ROW " + json.dumps(line)) == {"a": "1"}


def test_an_observed_view_id_must_match_the_static_one(tmp_path: Path) -> None:
    side = tmp_path / "after"
    work = side / "cmd" / "rows"
    work.mkdir(parents=True)
    (side / ".hyperi-ci.yaml").write_text(_CONFIG, encoding="utf-8")
    (work / "rows.py").write_text(_RUNNER, encoding="utf-8")
    arms = [
        {**_INVENTORY, "id": "W1/a", "view_id": "v1"},
        {**_ROW, "id": "W1/a", "value": 1, "record": "result", "view_id": "v2"},
    ]
    (work / "arms.json").write_text(json.dumps(arms), encoding="utf-8")
    with pytest.raises(br.ReuseError) as caught:
        br.run_side(side, br._block(side))
    assert str(caught.value) == (
        "after: W1/a observed view id v2, its static inventory says v1"
    )


def test_fingerprint_changing_between_repeats_fails() -> None:
    status, failed, _ = br.fingerprint_check(
        {"before": {"1", "2"}, "after": {"1"}}, allow_missing=True
    )
    assert (status, failed) == ("fingerprint changes between repeats on before", True)


_INVENTORY = {
    "record": "inventory",
    "id": "b",
    "kind": "instructions",
    "tool": "perf",
    "build_class": "bench",
    "n": 4,
    "b": 1,
    "unit": "record",
    "workload": "W",
    "fingerprint": 1,
}


def test_fingerprints_read_observed_and_result_rows_only() -> None:
    output = "\n".join(
        [
            'BENCH_ROW {"id": "a", "record": "observed", "fingerprint": 18446744073709551615}',
            "BENCH_ROW " + json.dumps(_INVENTORY),
            "BENCH_ROW " + json.dumps({**_ROW, "id": "c", "value": 1}),
            'noise {"id": "d", "fingerprint": 2}',
        ]
    )
    assert br.fingerprints(output) == {"a": "18446744073709551615"}


@pytest.mark.parametrize(
    "line",
    [
        pytest.param('{"id": "a", "record": "observed"}', id="observed-no-fingerprint"),
        pytest.param(
            '{"id": "b", "record": "inventory", "n": 1}', id="inventory-short"
        ),
        pytest.param('{"id": "c", "record": "result"}', id="result-no-metric"),
        pytest.param('{"id": "d", "record": "teardown"}', id="unknown-record"),
        pytest.param("[1, 2]", id="not-an-object"),
        pytest.param(
            json.dumps({**_INVENTORY, "sink_arm": ""}), id="inventory-empty-sink-arm"
        ),
        pytest.param(
            json.dumps({**_ROW, "id": "e", "value": 1, "sink_arm": 7}),
            id="result-sink-arm-not-text",
        ),
        pytest.param(
            '{"id": "f", "record": "observed", "fingerprint": 1, "cpus": []}',
            id="observed-no-cpu",
        ),
        pytest.param(
            json.dumps(
                {
                    "id": "g",
                    "record": "observed",
                    "fingerprint": 1,
                    "cpus": [{"cpu": 0}],
                }
            ),
            id="observed-cpu-without-ticks",
        ),
        pytest.param(
            json.dumps(
                {
                    "id": "h",
                    "record": "observed",
                    "fingerprint": 1,
                    "cpus": [{**_cpu(412), "interval_ticks": -1}],
                }
            ),
            id="observed-negative-ticks",
        ),
        pytest.param(
            json.dumps(
                {
                    "id": "i",
                    "record": "observed",
                    "fingerprint": 1,
                    "cpus": [_cpu(412, busy=0, sibling=None)],
                }
            ),
            id="observed-busy-without-a-sibling",
        ),
        pytest.param(
            json.dumps(
                {
                    "id": "j",
                    "record": "observed",
                    "fingerprint": 1,
                    "cpus": [_cpu(412, busy=None)],
                }
            ),
            id="observed-sibling-without-busy",
        ),
        pytest.param(
            json.dumps(
                {
                    "id": "k",
                    "record": "observed",
                    "fingerprint": 1,
                    "host": {"hostname": "bench", "cpu_model": "i7"},
                }
            ),
            id="observed-host-without-kernel",
        ),
        pytest.param(
            json.dumps(
                {"id": "l", "record": "observed", "fingerprint": 1, "host": "bench"}
            ),
            id="observed-host-not-an-object",
        ),
    ],
)
def test_a_malformed_record_fails(line: str) -> None:
    with pytest.raises(BenchConfigError):
        br.fingerprints("BENCH_ROW " + line)


_SINK = {"W1/a": {"sink_arm": "W1/sink"}}


@pytest.mark.parametrize(
    ("metric", "net"),
    [
        pytest.param(
            "instructions",
            ("100.0", "40.0", "-60.000", "0.000", "W1/sink"),
            id="instructions-get-a-net-row",
        ),
        pytest.param("task-clock", None, id="cpu-time-has-no-net-row"),
    ],
)
@pytest.mark.parametrize("sink_required", [True, False], ids=["required", "unrequired"])
def test_a_sink_arm_gives_whole_net_and_sink_rows(
    repo: Path,
    tmp_path: Path,
    metric: str,
    net: tuple[str, ...] | None,
    sink_required: bool,
) -> None:
    arms = ["W1/a", "W1/sink"] if sink_required else ["W1/a"]
    extra = {"W1/a": {"sink_arm": "W1/sink", "metric": metric}}
    before = _commit(repo, {"W1/a": 300.0, "W1/sink": 200.0}, arms, extra=extra)
    after = _commit(repo, {"W1/a": 250.0, "W1/sink": 210.0}, arms, extra=extra)
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    whole, sink = _table(text)["W1/a"], _table(text)["W1/sink"]
    assert (whole["row_kind"], whole["before"], whole["after"], whole["delta_pct"]) == (
        "whole",
        "300.0",
        "250.0",
        "-16.667",
    )
    assert (whole["sink_arm"], whole["net_floor"]) == ("", "")
    assert (sink["row_kind"], sink["before"], sink["after"]) == (
        "sink",
        "200.0",
        "210.0",
    )
    nets = _table(text, "net")
    if net is None:
        assert nets == {}
    else:
        row = nets["W1/a"]
        columns = ("before", "after", "delta_pct", "net_floor", "sink_arm")
        assert tuple(row[c] for c in columns) == net
    written = _table((out / "performance.tsv").read_text(encoding="utf-8"))
    assert (written["W1/a"]["median"], written["W1/a"]["net_sink"]) == ("250.0", "")
    assert (written["W1/sink"]["row_kind"], written["W1/sink"]["required"]) == (
        "sink",
        str(sink_required).lower(),
    )
    written_net = _table((out / "performance.tsv").read_text(encoding="utf-8"), "net")
    if net is None:
        assert written_net == {}
    else:
        assert (written_net["W1/a"]["median"], written_net["W1/a"]["net_sink"]) == (
            "40.0",
            "W1/sink",
        )


@pytest.mark.parametrize(
    ("before_values", "after_extra", "status"),
    [
        pytest.param(
            {"W1/a": 300.0},
            {},
            "sink arm W1/sink has 0 of 2 reads on before",
            id="absent",
        ),
        pytest.param(
            {"W1/a": 300.0, "W1/sink": 300.0},
            {},
            "before reads at or below sink arm W1/sink",
            id="at-the-sink",
        ),
        pytest.param(
            {"W1/a": 300.0, "W1/sink": 200.0},
            {"W1/sink": {"control": True}},
            "sink arm W1/sink is the workload's control",
            id="sink-is-the-control",
        ),
    ],
)
def test_a_sink_arm_that_cannot_be_taken_off_fails(
    repo: Path,
    tmp_path: Path,
    before_values: dict[str, float],
    after_extra: dict[str, dict],
    status: str,
) -> None:
    before = _commit(repo, before_values, ["W1/a"], extra=_SINK)
    after = _commit(
        repo,
        {"W1/a": 250.0, "W1/sink": 200.0},
        ["W1/a"],
        extra={**_SINK, **after_extra},
    )
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=1)
    assert rc == 1
    assert _table(text)["W1/a"]["status"] == status


@pytest.mark.parametrize(
    ("noise", "build", "expected"),
    [
        pytest.param(0.5, 0.5, "gated", id="both-under"),
        pytest.param(1.0, 1.0, "gated", id="at-the-limit"),
        pytest.param(1.5, 0.2, "ungated (noise floor 1.500% over 1%)", id="noise-over"),
        pytest.param(0.2, 1.2, "ungated (build floor 1.200% over 1%)", id="build-over"),
        pytest.param(
            1.5,
            1.2,
            "ungated (noise floor 1.500% and build floor 1.200% over 1%)",
            id="both-over",
        ),
        pytest.param(0.5, None, "gated (no build floor)", id="no-build-floor"),
        pytest.param(
            1.5, None, "ungated (noise floor 1.500% over 1%)", id="no-build-noisy"
        ),
        pytest.param(None, 0.5, "ungated (no noise floor)", id="no-noise-floor"),
    ],
)
def test_an_arm_is_ungated_by_either_floor(
    noise: float | None, build: float | None, expected: str
) -> None:
    assert br.gate(noise, build) == expected


@pytest.mark.parametrize(
    ("committed", "rc", "noise", "gate"),
    [
        pytest.param("", 0, "0.000", "gated (no build floor)", id="none-committed"),
        pytest.param("0.5", 0, "0.500", "gated (no build floor)", id="under"),
        pytest.param(
            "1.5", 0, "1.500", "ungated (noise floor 1.500% over 1%)", id="over"
        ),
        pytest.param("noisy", 1, "", "", id="not-a-number"),
    ],
)
def test_an_arm_is_gated_on_the_larger_of_its_floor_and_the_baselines(
    repo: Path, tmp_path: Path, committed: str, rc: int, noise: str, gate: str
) -> None:
    before = _commit(repo, {"W1/a": 100.0}, ["W1/a"], floors={"W1/a": committed})
    after = _commit(repo, {"W1/a": 101.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    got_rc, text = br.reuse(out, repeats=1)
    assert got_rc == rc
    if rc:
        assert text == ""
        return
    row = _table(text)["W1/a"]
    assert (row["noise_floor"], row["before_noise_floor"], row["gate"]) == (
        noise,
        committed and f"{float(committed):.3f}",
        gate,
    )
    written = _table((out / "performance.tsv").read_text(encoding="utf-8"))
    assert written["W1/a"]["noise_floor"] == "0.000"


@pytest.mark.parametrize(
    ("own", "before", "expected"),
    [
        pytest.param(
            1.5,
            0.5,
            "inconclusive (noise floor 1.500% over 1% against 0.500% at baseline, "
            "owner's call)",
            id="rose-past",
        ),
        pytest.param(
            1.2,
            1.0,
            "inconclusive (noise floor 1.200% over 1% against 1.000% at baseline, "
            "owner's call)",
            id="baseline-at-the-gate",
        ),
        pytest.param(1.5, 1.2, None, id="baseline-over-too"),
        pytest.param(1.0, 0.5, None, id="candidate-at-the-gate"),
        pytest.param(0.8, 0.5, None, id="both-under"),
        pytest.param(None, 0.5, None, id="no-candidate-floor"),
        pytest.param(1.5, None, None, id="no-baseline-floor"),
    ],
)
def test_a_candidate_floor_rising_past_the_gate_is_inconclusive(
    own: float | None, before: float | None, expected: str | None
) -> None:
    assert br.floor_rise(own, before) == expected


@pytest.mark.parametrize(
    ("first", "runs"),
    [
        pytest.param(False, 6, id="compare-3-blocks"),
        pytest.param(True, 12, id="first-baseline-6-blocks"),
    ],
)
def test_the_block_count_defaults_to_the_standards_reads(
    repo: Path, tmp_path: Path, first: bool, runs: int
) -> None:
    required = None if first else ["W1/a"]
    before = _commit(repo, {"W1/a": 100.0}, required)
    after = _commit(repo, {"W1/a": 100.0}, required, inventory=["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    assert br.reuse(out, first_baseline=first)[0] == 0
    log = out / "after" / "cmd" / "rows" / "runs.log"
    assert len(log.read_text(encoding="utf-8")) == runs


_COUNTS = (200.0, 100.0, 100.0)


@pytest.mark.parametrize(
    ("arm_floors", "sink_floors", "counts", "expected"),
    [
        pytest.param((0.5, None), (0.5, None), _COUNTS, 1.5, id="worked-example"),
        pytest.param((0.2, 0.5), (0.5, 0.1), _COUNTS, 1.5, id="each-larger-floor"),
        pytest.param((0.0, 0.0), (0.0, 0.0), _COUNTS, 0.0, id="still"),
        pytest.param(
            (0.5, 0.1), (0.0, 0.0), (1000.0, 990.0, 10.0), 50.0, id="small-net"
        ),
        pytest.param((None, None), (0.5, 0.5), _COUNTS, None, id="no-arm-floor"),
        pytest.param((0.5, 0.5), (None, None), _COUNTS, None, id="no-sink-floor"),
    ],
)
def test_a_net_row_takes_each_arms_larger_floor(
    arm_floors: tuple[float | None, float | None],
    sink_floors: tuple[float | None, float | None],
    counts: tuple[float, float, float],
    expected: float | None,
) -> None:
    assert br.net_floor(arm_floors, sink_floors, *counts) == expected


@pytest.mark.parametrize(
    ("noise", "build", "net", "expected"),
    [
        pytest.param(2.0, 2.0, 0.8, "gated", id="net-under-arm-over"),
        pytest.param(
            0.1, 0.1, 1.5, "ungated (net floor 1.500% over 1%)", id="net-over"
        ),
        pytest.param(0.1, None, 0.8, "gated (no build floor)", id="net-no-build"),
    ],
)
def test_a_net_row_is_gated_on_its_net_floor(
    noise: float, build: float | None, net: float, expected: str
) -> None:
    assert br.gate(noise, build, net) == expected


def test_build_floor_overlay_free_bundle_writes_the_baseline(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(br.JOB_ENV, "73e764ab")
    monkeypatch.setenv(br.LEASE_ENV, "bench-somehost")
    before = _commit(
        repo,
        {"W1/a": 100.0, "W1/ctl": 50.0},
        ["W1/a", "W1/ctl"],
        extra={"W1/a": {"digest": "d1", "warm_count": 1000}},
        dropped={"W0/old": "merged into W1/a"},
    )
    after = _commit(
        repo,
        {"W1/a": 90.0, "W1/ctl": 50.0, "W2/new": 7.0},
        ["W1/a"],
        extra={
            "W1/a": {
                "workload": "W1",
                "digest": "d1",
                "allocator": "mimalloc",
                "warm_count": 1006,
            }
        },
    )
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out, build_floor=True) == 0
    assert all((out / side / bb.MANIFEST).is_file() for side in bb.FLOOR_SIDES)
    rc, text = br.reuse(out, repeats=2, host_class="x86_64 hybrid")
    assert rc == 0
    row = _table(text)["W1/a"]
    assert (row["build_floor"], row["delta_min"], row["delta_max"]) == (
        "0.000",
        "-10.000",
        "-10.000",
    )
    # 10 operations at 100 less 10% save 100, and the warm count rose 6 of them.
    assert (row["verdict"], row["gate"]) == (
        "win (warm-count rise over 5% of the 100 saved, owner's disposition)",
        "gated",
    )
    assert row["status"].endswith("(warm-count rise +6)")
    assert "warm-count" not in _table(text)["W1/ctl"]["status"]
    written = _table((out / "performance.tsv").read_text(encoding="utf-8"))
    assert list(next(iter(written.values()))) == list(bt.COLUMNS)
    assert set(written) == {"W1/a", "W1/ctl", "W2/new", "W0/old"}
    baseline = written["W1/a"]
    assert baseline["job_id"] == "73e764ab"
    assert re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{6}", baseline["run_id"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", baseline["started_at"])
    assert {written[i]["run_id"] for i in ("W1/a", "W1/ctl", "W2/new")} == {
        baseline["run_id"]
    }
    # A command row has no byte view and declares no interference sensitivity.
    assert (baseline["view_id"], baseline["standing"], baseline["until"]) == (
        "none",
        "provisional",
        "#1751",
    )
    log = json.loads(
        (out / br.READS_DIR / f"{baseline['run_id']}.json").read_text(encoding="utf-8")
    )
    assert (log["job_id"], log["fallback_host"]) == ("73e764ab", False)
    # Committed to public repos, so it says the lease was held, never on which host.
    assert log["held_lease"] is True
    assert "somehost" not in json.dumps(log)
    reads = [r for r in log["reads"] if r["id"] == "W1/a"]
    # Two ABBA blocks, then each floor rebuild once a block, in run order.
    assert [r["side"] for r in reads] == [
        *("before", "after", "after", "before", *bb.FLOOR_SIDES) * 2
    ]
    assert [r["seq"] for r in reads] == sorted(r["seq"] for r in reads)
    assert {r["revision"] for r in reads if r["side"] == "after"} == {after[:12]}
    assert {r["value"] for r in reads if r["side"] == "after"} == {90.0}
    assert (baseline["median"], baseline["workload"], baseline["allocator"]) == (
        "90.0",
        "W1",
        "mimalloc",
    )
    assert (baseline["required"], baseline["revision"]) == ("true", after[:12])
    assert baseline["host_class"] == "x86_64 hybrid"
    assert written["W2/new"]["required"] == "false"
    assert written["W0/old"]["dropped_reason"] == "merged into W1/a"


def _set_value(out: Path, side: str, arm: str, value: float) -> None:
    """Change one arm's value in a built side, and its sums to match."""
    path = out / side / "cmd" / "rows" / "arms.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    for row in rows:
        if row["id"] == arm and "value" in row:
            row["value"] = value
    path.write_text(json.dumps(rows), encoding="utf-8")
    bb.write_sums(out / side)


@pytest.mark.parametrize(
    ("recheck_after", "verdict", "recheck_delta"),
    [
        pytest.param(None, "near build floor: recheck (owner's call)", "", id="label"),
        pytest.param(103.0, "owner's call", "3.000", id="agrees"),
        pytest.param(101.0, br.RECHECK_NEUTRAL, "1.000", id="inside-the-floor"),
        pytest.param(97.0, br.RECHECK_REVERSED, "-3.000", id="reversed"),
    ],
)
def test_a_delta_near_the_build_floor_is_rechecked(
    repo: Path,
    tmp_path: Path,
    recheck_after: float | None,
    verdict: str,
    recheck_delta: str,
) -> None:
    before = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    after = _commit(repo, {"W1/a": 103.0}, ["W1/a"])
    out = tmp_path / "bundle"
    recheck = recheck_after is not None
    assert _build(repo, before, after, out, build_floor=True, recheck=recheck) == 0
    assert all((out / side).is_dir() == recheck for side in bb.RECHECK_SIDES)
    # A 2% build floor puts +3% past the larger floor and under twice the build floor.
    _set_value(out, "floor-2", "W1/a", 102.0)
    if recheck_after is not None:
        _set_value(out, "recheck-after", "W1/a", recheck_after)
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    row = _table(text)["W1/a"]
    assert (row["build_floor"], row["delta_pct"]) == ("2.000", "3.000")
    assert (row["verdict"], row["recheck_delta_pct"]) == (verdict, recheck_delta)


@pytest.mark.parametrize(
    ("recheck_before", "floor", "note", "raises"),
    [
        pytest.param(
            104.0,
            "3.960",
            "build floor of W1/a remeasured 3.960%, raised to 3.960%",
            [
                {
                    "arm": "W1/a",
                    "row_kind": "whole",
                    "from": "2.000",
                    "to": "3.960",
                    "reason": br.FLOOR_RAISED,
                }
            ],
            id="raised",
        ),
        pytest.param(
            100.0,
            "2.000",
            "build floor of W1/a remeasured 2.000%, kept at 2.000%",
            [],
            id="kept",
        ),
    ],
)
def test_a_reversed_recheck_raises_the_build_floor_never_lowers_it(
    repo: Path,
    tmp_path: Path,
    recheck_before: float,
    floor: str,
    note: str,
    raises: list[dict[str, str]],
) -> None:
    before = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    after = _commit(repo, {"W1/a": 103.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out, build_floor=True, recheck=True) == 0
    _set_value(out, "floor-2", "W1/a", 102.0)
    _set_value(out, "recheck-before", "W1/a", recheck_before)
    _set_value(out, "recheck-after", "W1/a", 97.0)
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    row = _table(text)["W1/a"]
    assert (row["verdict"], row["build_floor"]) == (br.RECHECK_REVERSED, "2.000")
    assert row["status"].endswith(f"({note})")
    written = _table((out / "performance.tsv").read_text(encoding="utf-8"))["W1/a"]
    assert written["build_floor"] == floor
    log = json.loads(
        (out / br.READS_DIR / f"{written['run_id']}.json").read_text(encoding="utf-8")
    )
    assert log["floor_raises"] == raises


@pytest.mark.parametrize(
    ("line", "larger"),
    [
        pytest.param(
            {"delta_pct": "3.0", "noise_floor": "0.5", "build_floor": "2.0"},
            2.0,
            id="near",
        ),
        pytest.param(
            {"delta_pct": "-1.5", "noise_floor": "1.0", "build_floor": "0.8"},
            1.0,
            id="noise-is-the-larger-floor",
        ),
        pytest.param(
            {"delta_pct": "1.5", "noise_floor": "0.5", "build_floor": "2.0"},
            None,
            id="inside-the-floor-stays-neutral",
        ),
        pytest.param(
            {"delta_pct": "4.0", "noise_floor": "0.5", "build_floor": "2.0"},
            None,
            id="twice-the-build-floor-is-a-change",
        ),
        pytest.param(
            {"delta_pct": "3.0", "noise_floor": "0.5", "build_floor": ""},
            None,
            id="no-build-floor",
        ),
        pytest.param(
            {"delta_pct": "3.0", "noise_floor": "", "build_floor": "2.0"},
            None,
            id="no-noise-floor",
        ),
        pytest.param(
            {
                "delta_pct": "3.0",
                "noise_floor": "0.5",
                "build_floor": "2.0",
                "verdict": br.SPLIT,
            },
            None,
            id="inconclusive",
        ),
        pytest.param(
            {
                "row_kind": "net",
                "delta_pct": "3.0",
                "noise_floor": "0.1",
                "build_floor": "0.1",
                "net_floor": "2.0",
            },
            2.0,
            id="net-row-reads-its-net-floor",
        ),
        pytest.param(
            {
                "row_kind": "net",
                "delta_pct": "3.0",
                "noise_floor": "0.1",
                "build_floor": "0.1",
                "net_floor": "",
            },
            None,
            id="net-row-without-a-net-floor",
        ),
    ],
)
def test_a_row_is_near_the_build_floor_between_its_floors(
    line: dict[str, str], larger: float | None
) -> None:
    assert br.near_floor({"verdict": "owner's call", **line}) == larger


def test_a_net_row_is_rechecked_less_its_sink(repo: Path, tmp_path: Path) -> None:
    arms = ["W1/a", "W1/sink"]
    extra = {"W1/a": {"sink_arm": "W1/sink"}}
    before = _commit(repo, {"W1/a": 300.0, "W1/sink": 200.0}, arms, extra=extra)
    after = _commit(repo, {"W1/a": 303.0, "W1/sink": 200.0}, arms, extra=extra)
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out, build_floor=True, recheck=True) == 0
    # A 0.667% build floor on W1/a (303 after) gives the net of 103 a 1.961% floor.
    _set_value(out, "floor-2", "W1/a", 302.0)
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    whole, net = _table(text)["W1/a"], _table(text, "net")["W1/a"]
    assert (net["net_floor"], net["delta_pct"], net["recheck_delta_pct"]) == (
        "1.961",
        "3.000",
        "3.000",
    )
    assert (net["verdict"], whole["verdict"], whole["recheck_delta_pct"]) == (
        "owner's call",
        "pass",
        "1.000",
    )


def test_a_recheck_needs_the_build_floor(repo: Path, tmp_path: Path) -> None:
    before = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    after = _commit(repo, {"W1/a": 103.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out, recheck=True) == 1
    assert not out.exists()


def test_without_floor_rebuilds_a_win_stays_unproven(
    repo: Path, tmp_path: Path
) -> None:
    before = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    after = _commit(repo, {"W1/a": 90.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out, build_floor=True) == 0
    assert _build(repo, before, after, out) == 0
    assert not any((out / side).exists() for side in bb.FLOOR_SIDES)
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    row = _table(text)["W1/a"]
    assert (row["build_floor"], row["verdict"]) == (
        "",
        "pass, win unproven (no build floor)",
    )


def test_a_drifting_control_arm_makes_every_verdict_inconclusive(
    repo: Path, tmp_path: Path
) -> None:
    control = {"W1/ctl": {"control": True}}
    before = _commit(
        repo, {"W1/a": 100.0, "W1/ctl": 50.0}, ["W1/a", "W1/ctl"], extra=control
    )
    after = _commit(
        repo, {"W1/a": 100.0, "W1/ctl": 60.0}, ["W1/a", "W1/ctl"], extra=control
    )
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    assert _table(text)["W1/a"]["verdict"] == "inconclusive (control W1/ctl drifted)"


@pytest.mark.parametrize(
    ("pairs", "noise", "build", "expected"),
    [
        pytest.param([1.0, 1.9], 0.1, 0.1, "pass", id="under-2"),
        pytest.param([2.0, 4.0], 0.1, 0.1, "owner's call", id="2-to-5"),
        pytest.param([5.1, 9.0], 0.1, 0.1, "rework", id="over-5"),
        pytest.param([5.0, 9.0], 0.1, 0.1, "rework", id="min-at-5"),
        pytest.param([2.0, 6.0], 0.1, 0.1, "owner's call", id="min-2-max-over-5"),
        pytest.param([4.99, 5.0], 0.1, 0.1, "owner's call", id="max-at-5"),
        pytest.param([1.0, 6.0], 0.1, 0.1, "inconclusive", id="crosses-thresholds"),
        pytest.param([1.99, 2.0], 0.1, 0.1, "inconclusive", id="max-at-2"),
        pytest.param([-3.0, -2.0], 0.5, 1.0, "win", id="clears-both-floors"),
        pytest.param([-3.0, -0.8], 0.5, 1.0, "pass", id="inside-build-floor"),
        pytest.param([-3.0, 0.5], 0.1, 0.1, "pass", id="crosses-zero"),
    ],
)
def test_verdict(pairs: list[float], noise: float, build: float, expected: str) -> None:
    assert br.verdict(pairs, noise, build) == expected


@pytest.mark.parametrize(
    ("required", "tamper"),
    [
        pytest.param(None, "", id="no-baseline-tsv"),
        pytest.param([], "", id="nothing-required"),
        pytest.param(["W1/a"], "sums", id="tampered-bundle"),
        pytest.param(["W1/a"], "lock", id="no-effective-lockfile"),
    ],
)
def test_a_bundle_that_cannot_compare_fails(
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    required: list[str] | None,
    tamper: str,
) -> None:
    errors: list[str] = []
    monkeypatch.setattr(br, "error", errors.append)
    rev = _commit(repo, {"W1/a": 100.0}, required)
    out = tmp_path / "bundle"
    assert _build(repo, rev, rev, out) == 0
    if tamper == "sums":
        (out / "after" / "cmd" / "rows" / "rows.py").write_text(
            "print()", encoding="utf-8"
        )
    if tamper == "lock":
        manifest = out / "after" / bb.MANIFEST
        data = json.loads(manifest.read_text(encoding="utf-8"))
        manifest.write_text(json.dumps({**data, "lockfile": "generated"}), "utf-8")
        bb.write_sums(out / "after")
    assert br.reuse(out, repeats=1) == (1, "")
    if tamper == "lock":
        assert any("no effective Cargo.lock in after" in e for e in errors)


def test_gungraun_counts_sum_instruction_events_over_n() -> None:
    summary = {
        "module_path": "instr::loader",
        "id": "parse",
        "profiles": [
            {
                "tool": "Perf",
                "data": {
                    "parts": [
                        {
                            "metrics": {
                                "cpu_core/instructions/u": {
                                    "values": {"new": {"value": 9000, "unit": ""}}
                                },
                                "task-clock:u": {
                                    "values": {"new": {"value": 5, "unit": "ms"}}
                                },
                            }
                        }
                    ]
                },
            },
            {
                "tool": "Callgrind",
                "data": {
                    "parts": [{"metrics": {"Ir": {"values": {"new": {"value": 1}}}}}]
                },
            },
        ],
    }
    output = "Running bench\n" + json.dumps(summary) + "\n"
    assert br.gungraun_counts(output, {"instr::loader::parse": 9}) == {
        "instr::loader::parse": 1000.0
    }
    assert br.gungraun_counts(
        output, {"W1/parse": 3}, {"instr::loader::parse": "W1/parse"}
    ) == {"W1/parse": 3000.0}


@pytest.mark.parametrize(
    ("meta", "ids"),
    [
        pytest.param(
            {"W1/a": {"bench_key": "g::f::a"}, "W1/b": {"n": 1}},
            {"g::f::a": "W1/a"},
            id="one-key",
        ),
        pytest.param({"W1/a": {"n": 1}}, {}, id="no-key"),
        pytest.param(
            {"W1/a": {"bench_key": "g::f::a"}, "W1/b": {"bench_key": "g::f::a"}},
            None,
            id="duplicate-key",
        ),
    ],
)
def test_key_ids_map_gungraun_keys_to_row_ids(
    meta: dict, ids: dict[str, str] | None
) -> None:
    if ids is None:
        with pytest.raises(br.ReuseError, match="both name bench_key g::f::a"):
            br.key_ids(meta)
        return
    assert br.key_ids(meta) == ids


_GUNGRAUN_CONFIG = (
    "bench:\n  version: 1\n  sources:\n    - kind: gungraun\n      name: app\n"
    "      package: p\n      target: app\n"
)

# Stands in for a gungraun bench binary: writes the inventory to its home, appends
# an observed row to BENCH_ROWS_FILE and prints one perf summary.
_BENCH_BIN = """
import json, os, pathlib, sys
home = pathlib.Path(sys.argv[sys.argv.index("--home") + 1])
inventory = {"id": "W1/a", "kind": "w", "tool": "gungraun", "build_class": "bench",
             "n": 4, "b": 1, "unit": "record", "workload": "W1",
             "bench_key": "instr::app::f::a"}
(home / "app-inventory.jsonl").write_text(json.dumps(inventory) + "\\n")
observed = {"record": "observed", "id": "W1/a",
            "fingerprint": os.environ.get("BENCH_FIXTURES", "none"),
            "cpus": [{"cpu": 0, "sibling_cpu": 1, "interval_ticks": 412,
                      "sibling_busy_ticks": 0}]}
with open(os.environ["BENCH_ROWS_FILE"], "a", encoding="utf-8") as rows:
    rows.write("BENCH_ROW " + json.dumps(observed) + "\\n")
metrics = {"instructions:u": {"values": {"new": {"value": 400}}}}
print(json.dumps({"module_path": "instr::app::f", "id": "a", "profiles": [
    {"tool": "Perf", "data": {"parts": [{"metrics": metrics}]}}]}))
"""


@pytest.mark.parametrize("fixtures", [True, False], ids=["fixtures", "no-fixtures"])
def test_a_gungraun_side_joins_by_bench_key_and_reads_the_rows_file(
    tmp_path: Path, fixtures: bool
) -> None:
    side = tmp_path / "after"
    (side / "bin").mkdir(parents=True)
    (side / ".hyperi-ci.yaml").write_text(_GUNGRAUN_CONFIG, encoding="utf-8")
    binary = side / "bin" / "app"
    binary.write_text(f"#!{sys.executable}\n{_BENCH_BIN}", encoding="utf-8")
    binary.chmod(0o755)
    if fixtures:
        (side / "fixtures").mkdir()
    home = side / "gungraun-home" / "app"
    home.mkdir(parents=True)
    stale = {"record": "observed", "id": "stale", "fingerprint": 1}
    (home / br.ROWS).write_text("BENCH_ROW " + json.dumps(stale) + "\n")
    old_target = {**_INVENTORY, "id": "gone"}
    (home / "instr-inventory.jsonl").write_text(json.dumps(old_target) + "\n")
    run = br.run_side(side, br._block(side))
    assert run.values == {"W1/a": 100.0}
    assert (run.inventory, run.observed) == ({"W1/a"}, {"W1/a"})
    corpus = side / ("fixtures" if fixtures else "corpus")
    assert run.fingerprints == {"W1/a": str(corpus)}
    assert corpus.is_dir()
    assert run.ticks == {"W1/a": [_cpu(412)]}
    assert "cpus" not in run.meta["W1/a"]


@pytest.mark.parametrize("pattern", [None, "compile"], ids=["no-filter", "filtered"])
def test_a_gungraun_source_with_no_summary_fails_only_unfiltered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pattern: str | None
) -> None:
    side = tmp_path / "after"
    (side / "bin").mkdir(parents=True)
    (side / ".hyperi-ci.yaml").write_text(_GUNGRAUN_CONFIG, encoding="utf-8")
    binary = side / "bin" / "app"
    binary.write_text(f"#!{sys.executable}\nprint('no summaries')\n", encoding="utf-8")
    binary.chmod(0o755)
    if pattern is None:
        monkeypatch.delenv(br.FILTER_ENV, raising=False)
        with pytest.raises(br.ReuseError) as caught:
            br.run_side(side, br._block(side))
        assert str(caught.value) == "after/app: gungraun reported no benchmark"
    else:
        monkeypatch.setenv(br.FILTER_ENV, pattern)
        assert br.run_side(side, br._block(side)).values == {}


@pytest.mark.parametrize(
    ("pattern", "key", "matches"),
    [
        pytest.param("*::a", "instr::app::f::a", True, id="star"),
        pytest.param("*::a", "instr::app::f::ab", False, id="whole-key"),
        pytest.param("instr::app::f::?", "instr::app::f::b", True, id="one-char"),
        pytest.param("instr::*::[ab]", "instr::app::f::b", True, id="class"),
        pytest.param("instr::*::[!ab]", "instr::app::f::b", False, id="negated-class"),
        pytest.param("Instr::*", "instr::app::f::a", False, id="case-sensitive"),
        pytest.param(r"instr::f::a\*", "instr::f::a*", True, id="escaped-star"),
        pytest.param(r"instr::f::a\*", "instr::f::ab", False, id="escape-is-literal"),
        pytest.param(r"instr::f::a\!", "instr::f::a!", True, id="escaped-bang"),
        pytest.param(r"instr::f::a\]", "instr::f::a]", True, id="escaped-bracket"),
        pytest.param("", "instr::f::a", False, id="empty"),
    ],
)
def test_filter_matches_like_gungraun(pattern: str, key: str, matches: bool) -> None:
    assert br.filter_matches(pattern, key) is matches


@pytest.mark.parametrize(
    ("fields", "rejected"),
    [
        pytest.param(
            {"interference_sensitive": False, "threads": ["worker"]},
            True,
            id="one-worker",
        ),
        pytest.param(
            {"interference_sensitive": False, "threads": ["a", "b"]},
            True,
            id="two-workers",
        ),
        pytest.param(
            {"interference_sensitive": False, "threads": []}, False, id="no-worker"
        ),
        pytest.param(
            {"interference_sensitive": True, "threads": ["worker"]},
            False,
            id="sensitive",
        ),
        pytest.param({"threads": ["worker"]}, False, id="undeclared-reads-true"),
        pytest.param({"interference_sensitive": False}, False, id="no-thread-key"),
        pytest.param(
            {"interference_sensitive": False, "threads": 2},
            False,
            id="count-not-a-list",
        ),
    ],
)
def test_an_insensitive_arm_declares_no_worker_thread(
    fields: dict, rejected: bool
) -> None:
    if rejected:
        with pytest.raises(br.ReuseError, match="W1/a declares worker threads"):
            br.check_insensitive("W1/a", fields)
    else:
        br.check_insensitive("W1/a", fields)


def test_an_inventory_line_rejects_an_insensitive_two_thread_arm() -> None:
    line = {**_INVENTORY, "interference_sensitive": False, "threads": ["worker"]}
    with pytest.raises(br.ReuseError):
        br._collect(br.SideRun(), "app", ["BENCH_ROW " + json.dumps(line)])


_OBSERVED = {"record": "observed", "id": "b", "fingerprint": 1}


@pytest.mark.parametrize("record", [_INVENTORY, _OBSERVED], ids=["inventory", "row"])
@pytest.mark.parametrize(
    ("diagnosis", "shown"),
    [
        pytest.param({}, None, id="absent"),
        pytest.param({"diagnosis_n": False}, None, id="false"),
        pytest.param({"diagnosis_n": True}, "true", id="true"),
        pytest.param({"diagnosis_n": "true"}, '"true"', id="string-true"),
        pytest.param({"diagnosis_n": 1}, "1", id="one"),
        pytest.param({"diagnosis_n": None}, "null", id="null"),
    ],
)
def test_only_an_absent_or_false_diagnosis_n_is_a_gate_reading(
    record: dict, diagnosis: dict, shown: str | None
) -> None:
    line = "BENCH_ROW " + json.dumps({**record, **diagnosis})
    if shown is None:
        br._collect(br.SideRun(), "app", [line])
        return
    with pytest.raises(br.ReuseError) as caught:
        br._collect(br.SideRun(), "app", [line])
    assert str(caught.value) == (
        f"b has diagnosis_n {shown}: a diagnosis run (BENCH_N), not a gate reading"
    )


@pytest.mark.parametrize(
    ("diagnosis", "reads"),
    [
        pytest.param(True, 0, id="diagnosis-run-fails-and-writes-no-reads"),
        pytest.param(False, 1, id="false-is-a-gate-reading"),
    ],
)
def test_a_diagnosis_run_fails_before_verdicts(
    repo: Path, tmp_path: Path, diagnosis: bool, reads: int
) -> None:
    before = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    after = _commit(
        repo, {"W1/a": 100.0}, ["W1/a"], extra={"W1/a": {"diagnosis_n": diagnosis}}
    )
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=1)
    assert (rc, bool(text)) == (1 - reads, bool(reads))
    assert len(list((out / br.READS_DIR).glob("*.json"))) == reads


def test_a_filter_leaves_out_only_unmatched_gungraun_arms() -> None:
    meta = {
        "after": {
            "W1/a": {"source": "app", "bench_key": "instr::app::f::a"},
            "W1/b": {"source": "app", "bench_key": "instr::app::f::b"},
            "instr::app::f::a2": {"source": "app"},
            "W2/cmd": {"source": "rows"},
        },
        "before": {"W1/old": {"source": "app", "bench_key": "instr::app::f::old"}},
    }
    arms = [br.Arm(i, "record") for i in [*meta["after"], "W1/old", "W9/unseen"]]
    got = br.unrequested(arms, meta, "*::f::a*", frozenset({"app"}))
    assert got == {"W1/b", "W1/old"}


def test_a_filtered_run_records_the_filter_and_writes_no_baseline(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rev = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, rev, rev, out) == 0
    monkeypatch.setenv(br.FILTER_ENV, "*::a")
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    assert _table(text)["W1/a"]["status"] == f"ok{_NO_TICKS}"
    assert not (out / "performance.tsv").exists()
    (reads,) = (out / br.READS_DIR).glob("*.json")
    assert json.loads(reads.read_text(encoding="utf-8"))["filter"] == "*::a"
    (out / "before" / bb.BASELINE_TSV).unlink()
    assert br.reuse(out, repeats=1, first_baseline=True) == (1, "")


@pytest.mark.parametrize(
    ("summary", "key"),
    [
        pytest.param({"module_path": "instr::g", "id": "w"}, "instr::g::w", id="both"),
        pytest.param(
            {"module_path": "instr::g::f", "id": None}, "instr::g::f", id="no-id"
        ),
        pytest.param({"module_path": "instr::g::f"}, "instr::g::f", id="id-absent"),
        pytest.param({"id": "w"}, "w", id="no-module-path"),
    ],
)
def test_bench_key_joins_module_path_and_id(summary: dict, key: str) -> None:
    assert br.bench_key(summary) == key


def test_inventory_lines_default_to_the_inventory_record(tmp_path: Path) -> None:
    path = tmp_path / f"instr{br.INVENTORY_SUFFIX}"
    bare = {k: v for k, v in _INVENTORY.items() if k != "record"}
    path.write_text(
        json.dumps(bare) + "\n\nBENCH_ROW " + json.dumps({**bare, "id": "c"}) + "\n",
        encoding="utf-8",
    )
    got = [data for _, data in br.records(br.inventory_lines(path))]
    assert [(d["id"], d["record"]) for d in got] == [
        ("b", "inventory"),
        ("c", "inventory"),
    ]


def test_an_inventory_line_that_is_not_json_fails(tmp_path: Path) -> None:
    path = tmp_path / f"instr{br.INVENTORY_SUFFIX}"
    path.write_text("not json\n", encoding="utf-8")
    with pytest.raises(BenchConfigError, match="not JSON"):
        br.inventory_lines(path)


# A gungraun binary with warm arm `a` and cold arm `c`, driven by fake.json, that
# logs each GUNGRAUN_FILTER and reports 100 + k on its k-th call.
_COLD_BIN = """
import json, os, pathlib, sys
side = pathlib.Path(sys.argv[sys.argv.index("--workspace-root") + 1])
home = pathlib.Path(sys.argv[sys.argv.index("--home") + 1])
fake = json.loads((side / "fake.json").read_text())
pattern = os.environ.get("GUNGRAUN_FILTER", "")
with open(side / "calls.log", "a") as log:
    log.write(pattern + "\\n")
with open(side / "seen.log", "a") as log:
    log.write(json.dumps([sys.argv, sorted(os.environ.items())]) + "\\n")
if fake.get("exit"):
    sys.exit(fake["exit"])
call = len((side / "calls.log").read_text().splitlines())
keys = {"W1/a": "instr::app::f::a", "W1/c": "instr::app::f::c"}
wanted = pattern.replace("\\\\", "")
run = [i for i, k in keys.items() if not pattern or k == wanted]
ns = {"W1/a": 4, "W1/c": fake.get("cold_n", 1)}
static = fake.get("inventory_cold", {"W1/a": False, "W1/c": True})
inventory = [{"id": i, "kind": "w", "tool": "gungraun", "build_class": "bench",
              "n": ns[i], "b": 1, "unit": "record", "workload": "W1", "bench_key": k}
             for i, k in keys.items()]
for row in inventory:
    if row["id"] in static:
        row["cold"] = static[row["id"]]
(home / "app-inventory.jsonl").write_text(
    "".join(json.dumps(r) + "\\n" for r in inventory))
for row_id in run:
    cold = row_id == "W1/c" and call != fake.get("flip_at")
    ticks = fake["ticks"] if row_id == "W1/c" else 412
    observed = {"record": "observed", "id": row_id,
                "fingerprint": "f2" if call == fake.get("print_at") else "f1",
                "cpus": [{"cpu": fake.get("cpus", {}).get(str(call), 0),
                          "sibling_cpu": 1, "interval_ticks": ticks,
                          "sibling_busy_ticks": 1}]}
    if fake.get("observed_cold", True):
        observed["cold"] = cold
    with open(os.environ["BENCH_ROWS_FILE"], "a") as rows:
        rows.write("BENCH_ROW " + json.dumps(observed) + "\\n")
    module, _, bench_id = keys[row_id].rpartition("::")
    metrics = {"instructions:u": {"values": {"new": {"value": ns[row_id] * (100 + call)}}}}
    print(json.dumps({"module_path": module, "id": bench_id, "profiles": [
        {"tool": "Perf", "data": {"parts": [{"metrics": metrics}]}}]}))
"""


def _cold_side(tmp_path: Path, name: str = "after", **fake: object) -> Path:
    side = tmp_path / name
    (side / "bin").mkdir(parents=True, exist_ok=True)
    (side / ".hyperi-ci.yaml").write_text(_GUNGRAUN_CONFIG, encoding="utf-8")
    binary = side / "bin" / "app"
    binary.write_text(f"#!{sys.executable}\n{_COLD_BIN}", encoding="utf-8")
    binary.chmod(0o755)
    (side / "fake.json").write_text(json.dumps(fake), encoding="utf-8")
    return side


def _calls(side: Path) -> list[str]:
    return (side / "calls.log").read_text(encoding="utf-8").splitlines()


_COLD_KEY = "instr::app::f::c"


@pytest.mark.parametrize(
    ("name", "ticks", "processes", "below"),
    [
        pytest.param("after", 150, 3, False, id="grows-to-400-ticks"),
        pytest.param("after", 400, 1, False, id="one-process-spans"),
        pytest.param("after", 1, 3, True, id="candidate-below-the-floor-at-the-cap"),
        pytest.param("before", 1, 3, False, id="before-stops-at-the-cap"),
    ],
)
def test_a_cold_arm_calibrates_p_on_its_own_processes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    ticks: int,
    processes: int,
    below: bool,
) -> None:
    monkeypatch.setattr(br, "MAX_PROCESSES", 3)
    side = _cold_side(tmp_path, name, ticks=ticks)
    plan = br.ColdPlan()
    run = br.run_side(side, br._block(side), plan)
    assert _calls(side) == ["", *[_COLD_KEY] * processes]
    assert plan.processes == {"W1/c": processes}
    assert plan.below_floor == ({"W1/c"} if below else set())
    assert not plan.restart
    assert run.values["W1/a"] == 101
    assert run.fingerprints["W1/c"] == "f1"
    if below:
        assert "W1/c" not in run.values
        assert "W1/c" not in run.ticks
        return
    calls = range(2, processes + 2)
    assert run.values["W1/c"] == sum(100 + k for k in calls) / processes
    assert run.ticks["W1/c"] == [_cpu(ticks * processes, busy=processes)]


@pytest.mark.parametrize(
    ("meta", "shown"),
    [
        pytest.param({"n": 1}, None, id="one"),
        pytest.param({"n": 2}, "2", id="two"),
        pytest.param({"n": 4}, "4", id="four"),
        pytest.param({"n": 0}, "0", id="zero"),
        pytest.param({"n": True}, "true", id="bool-true"),
        pytest.param({"n": 1.0}, "1.0", id="float-one"),
        pytest.param({"n": "1"}, '"1"', id="string-one"),
        pytest.param({"n": None}, "null", id="null"),
        pytest.param({}, "null", id="missing"),
    ],
)
def test_only_the_integer_1_is_a_cold_n(meta: dict, shown: str | None) -> None:
    if shown is None:
        br.check_cold_n("W1/c", meta)
        return
    with pytest.raises(br.ReuseError) as caught:
        br.check_cold_n("W1/c", meta)
    assert str(caught.value) == f"W1/c is cold with n {shown}: a cold arm runs n 1"


_WARM_SAYS_COLD = "W1/c observed cold true, its static inventory says false"
_COLD_SAYS_WARM = "W1/c observed cold false, its static inventory says true"


@pytest.mark.parametrize(
    ("fake", "message", "calls"),
    [
        pytest.param(
            {"ticks": 400, "cold_n": 4},
            "W1/c is cold with n 4: a cold arm runs n 1",
            1,
            id="n-4",
        ),
        pytest.param(
            {"ticks": 400, "flip_at": 1}, _COLD_SAYS_WARM, 1, id="observed-warm"
        ),
        pytest.param(
            {"ticks": 400, "inventory_cold": {"W1/a": False, "W1/c": False}},
            _WARM_SAYS_COLD,
            1,
            id="inventory-warm",
        ),
        pytest.param(
            {"ticks": 400, "inventory_cold": {}},
            _WARM_SAYS_COLD,
            1,
            id="no-flag-reads-warm",
        ),
        pytest.param(
            {"ticks": 150, "flip_at": 3}, _COLD_SAYS_WARM, 3, id="a-process-flips"
        ),
        pytest.param(
            {"ticks": 400, "inventory_cold": {"W1/a": False, "W1/c": "yes"}},
            'W1/c\'s inventory cold is "yes", not a boolean',
            1,
            id="string",
        ),
        pytest.param(
            {"ticks": 400, "inventory_cold": {"W1/a": 0, "W1/c": True}},
            "W1/a's inventory cold is 0, not a boolean",
            1,
            id="zero",
        ),
        pytest.param(
            {"ticks": 400, "inventory_cold": {"W1/a": None, "W1/c": True}},
            "W1/a's inventory cold is null, not a boolean",
            1,
            id="null",
        ),
    ],
)
def test_the_inventory_alone_marks_an_arm_cold(
    tmp_path: Path, fake: dict, message: str, calls: int
) -> None:
    side = _cold_side(tmp_path, **fake)
    with pytest.raises(br.ReuseError) as caught:
        br.run_side(side, br._block(side), br.ColdPlan())
    assert str(caught.value) == message
    assert len(_calls(side)) == calls


def test_an_arm_with_no_observed_flag_is_cold_by_its_inventory(
    tmp_path: Path,
) -> None:
    side = _cold_side(tmp_path, ticks=400, observed_cold=False)
    plan = br.ColdPlan()
    run = br.run_side(side, br._block(side), plan)
    assert _calls(side) == ["", _COLD_KEY]
    assert plan.processes == {"W1/c": 1}
    assert "cold" not in run.meta["W1/c"]
    assert bt.is_cold(run.meta["W1/c"])
    assert not bt.is_cold(run.meta["W1/a"])


@pytest.mark.parametrize(
    ("arms", "proof_why", "expected"),
    [
        pytest.param(["a", "b"], "", {}, id="proof-holds"),
        pytest.param(
            ["b", "a", "b"],
            "no proof",
            {"a": "no proof", "b": "no proof"},
            id="no-proof-takes-every-arm",
        ),
        pytest.param([], "no proof", {}, id="no-arms"),
    ],
)
def test_every_arm_is_unconfirmed_without_a_proof(
    arms: list[str], proof_why: str, expected: dict[str, str]
) -> None:
    assert br.unconfirmed_arms(arms, proof_why) == expected


# A committed P per row: side, ticks a process, the committed P and the
# fingerprint recorded below the floor (None when not floored).
@pytest.mark.parametrize(
    ("name", "ticks", "committed", "floored", "reads", "after"),
    [
        pytest.param("before", 1, 2, None, 2, (2, set(), False), id="before-keeps-p"),
        pytest.param("after", 400, 2, None, 2, (2, set(), False), id="after-spans"),
        pytest.param("after", 150, 2, None, 3, (3, set(), True), id="after-regrows"),
        pytest.param(
            "after", 1, 2, None, 3, (3, {"W1/c"}, False), id="after-hits-the-floor"
        ),
        pytest.param(
            "after", 1, 3, "f1", 0, (3, {"W1/c"}, False), id="floored-after-skips"
        ),
        pytest.param(
            "before", 1, 3, "f1", 0, (3, set(), False), id="floored-before-skips"
        ),
        pytest.param(
            "after",
            150,
            3,
            "f0",
            3,
            (3, set(), True),
            id="new-fingerprint-leaves-the-floor",
        ),
        pytest.param(
            "after",
            1,
            3,
            "f0",
            3,
            (3, {"W1/c"}, False),
            id="new-fingerprint-still-short",
        ),
        pytest.param(
            "after",
            1,
            2,
            "f1",
            3,
            (3, {"W1/c"}, False),
            id="floored-under-the-cap-reads",
        ),
    ],
)
def test_a_cold_arm_reads_from_the_committed_p(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    ticks: int,
    committed: int,
    floored: str | None,
    reads: int,
    after: tuple[int, set[str], bool],
) -> None:
    monkeypatch.setattr(br, "MAX_PROCESSES", 3)
    side = _cold_side(tmp_path, name, ticks=ticks)
    plan = br.ColdPlan(
        {"W1/c": committed},
        frozenset({"W1/c"}),
        {} if floored is None else {"W1/c": floored},
    )
    run = br.run_side(side, br._block(side), plan)
    assert _calls(side) == ["", *[_COLD_KEY] * reads]
    assert (plan.processes["W1/c"], plan.below_floor, plan.restart) == after
    if reads and not after[1]:
        assert run.ticks["W1/c"] == [_cpu(ticks * reads, busy=reads)]
    else:
        assert "W1/c" not in run.values
    left = floored is not None and after[2]
    assert ("W1/c" in plan.floored) is (floored is not None and not left)


def test_a_raised_p_reads_both_sides_again_at_it(tmp_path: Path) -> None:
    out = tmp_path / "bundle"
    for name in br.SIDES:
        _cold_side(out, name, ticks=150)
    plan = br.ColdPlan({"W1/c": 2}, frozenset({"W1/c"}))
    runs = br._run_all(out, br.SIDES, 1, plan=plan)
    assert plan.processes == {"W1/c": 3}
    assert not plan.restart
    # The first BEFORE read at P 2, then every side again at P 3.
    once = ["", *[_COLD_KEY] * 3]
    assert _calls(out / "before") == ["", _COLD_KEY, _COLD_KEY, *once, *once]
    assert _calls(out / "after") == ["", *[_COLD_KEY] * 3, *once, *once]
    assert runs.seq["before"]["W1/c"] == [1, 4]
    assert runs.ticks["after"]["W1/c"] == [[_cpu(450, busy=3)]] * 2


def test_every_side_sees_the_same_command_and_environment(tmp_path: Path) -> None:
    sides = (*br.SIDES, *br.FLOOR_SIDES, *br.RECHECK_SIDES)
    for name in sides:
        _cold_side(tmp_path, name, ticks=400)
    br._run_all(tmp_path, sides, 1, sides)
    seen = {
        name: (tmp_path / name / "seen.log").read_text(encoding="utf-8")
        for name in sides
    }
    assert len(set(seen.values())) == 1
    assert str(tmp_path / bb.RUN_DIR / "bin" / "app") in seen["before"]


def test_a_failed_side_goes_back_and_is_named(tmp_path: Path) -> None:
    for name in br.SIDES:
        _cold_side(tmp_path, name, ticks=400, exit=3 if name == "after" else 0)
    with pytest.raises(br.ReuseError, match=r"^after/app: gungraun exited 3$"):
        br._run_all(tmp_path, br.SIDES, 1)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["after", "before"]


def test_reuse_moves_back_the_side_a_killed_run_left(
    repo: Path, tmp_path: Path
) -> None:
    rev = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, rev, rev, out) == 0
    (out / "after").rename(out / bb.RUN_DIR)
    assert br.reuse(out, repeats=1)[0] == 0
    assert (out / "after" / bb.MANIFEST).is_file()
    assert not (out / bb.RUN_DIR).exists()


_FLOOR_WARNING = (
    "::warning title=hyperi-ci bench below floor::W1/c is below the floor:"
    f" {br.COLD_SHORT}, so it has no reading (drop it or move it to a warm arm)"
)


# The committed P and below-floor record, ticks a process, then what the run reads.
@pytest.mark.parametrize(
    ("committed", "recorded", "ticks", "after_reads", "below"),
    [
        pytest.param(2, None, 150, 9, False, id="short-candidate-regrows"),
        pytest.param(2, None, 1, 3, True, id="regrows-to-the-floor"),
        pytest.param(3, "f1", 1, 0, True, id="floored-and-unchanged-skips"),
        pytest.param(3, "f0", 150, 9, False, id="changed-fingerprint-leaves-the-floor"),
    ],
)
def test_reuse_regrows_a_short_cold_arm_and_records_one_below_the_floor(
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    committed: int,
    recorded: str | None,
    ticks: int,
    after_reads: int,
    below: bool,
) -> None:
    monkeypatch.setattr(br, "MAX_PROCESSES", 3)
    rev = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, rev, rev, out) == 0
    for name in br.SIDES:
        _cold_side(out, name, ticks=ticks)
    rows = [
        {
            "id": i,
            "row_kind": "whole",
            "run_id": "r0",
            "required": "true",
            "unit": "record",
            "fingerprint": recorded or "f1",
        }
        for i in ("W1/a", "W1/c")
    ]
    log = {"processes": {"W1/c": committed}}
    if recorded is not None:
        log[br.BELOW_FLOOR] = ["W1/c"]
    _committed(out / "before", rows, {"r0": json.dumps(log)})
    for name in br.SIDES:
        bb.write_sums(out / name)
    monkeypatch.setattr(common, "is_github_actions", lambda: True)
    capsys.readouterr()
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    assert _calls(out / "after").count(_COLD_KEY) == after_reads
    line = _table(text)["W1/c"]
    (reads,) = (out / br.READS_DIR).glob("*.json")
    saved = json.loads(reads.read_text(encoding="utf-8"))
    assert saved["processes"] == {"W1/c": 3}
    assert saved.get(br.BELOW_FLOOR) == (["W1/c"] if below else None)
    baseline = {r["id"]: r for r in bt.read_rows(out / "performance.tsv")}
    warnings = capsys.readouterr().out.splitlines()
    assert (_FLOOR_WARNING in warnings) is below
    if below:
        assert (line["status"], line["verdict"], line["gate"]) == (
            br.BELOW_FLOOR,
            "",
            "",
        )
        row = baseline["W1/c"]
        assert (row["median"], row["min"], row["max"]) == ("", "", "")
        assert (row["required"], row["standing"]) == ("true", bt.PROVISIONAL)
        assert bt.OWNER in row["until"].split(",")
        return
    assert line["verdict"]
    assert baseline["W1/c"]["median"]


@pytest.mark.parametrize(
    ("fake", "plan", "message"),
    [
        pytest.param(
            {"ticks": 150},
            br.ColdPlan({}, frozenset({"W1/c"})),
            "W1/c is cold and before's baseline records no process count",
            id="required-arm-without-p",
        ),
        pytest.param(
            {"ticks": 150, "print_at": 3},
            br.ColdPlan(),
            "after: W1/c's fingerprint changed by process",
            id="fingerprint-changes",
        ),
        pytest.param(
            {"ticks": 150, "cpus": {"3": 2}},
            br.ColdPlan(),
            "W1/c's processes ran on different CPUs",
            id="cpus-change",
        ),
    ],
)
def test_a_cold_read_fails_on_a_disagreeing_process(
    tmp_path: Path, fake: dict, plan: br.ColdPlan, message: str
) -> None:
    side = _cold_side(tmp_path, **fake)
    with pytest.raises(br.ReuseError) as caught:
        br.run_side(side, br._block(side), plan)
    assert str(caught.value).startswith(message)


_NO_SMT = {"busy": None, "sibling": None}


@pytest.mark.parametrize(
    ("reads", "expected"),
    [
        pytest.param([[_cpu(150)], []], [], id="unsampled-process"),
        pytest.param(
            [[_cpu(150, busy=1)], [_cpu(100, busy=2)]], [_cpu(250, busy=3)], id="smt"
        ),
        pytest.param(
            [[_cpu(150, **_NO_SMT)], [_cpu(100, **_NO_SMT)]],
            [_cpu(250, **_NO_SMT)],
            id="no-smt",
        ),
        pytest.param(
            [[_cpu(150)], [_cpu(100, **_NO_SMT)]],
            "W1/c's processes disagree on an SMT sibling",
            id="mixed",
        ),
    ],
)
def test_a_cold_read_sums_its_processes_ticks(
    reads: list[list[dict]], expected: list[dict] | str
) -> None:
    if isinstance(expected, str):
        with pytest.raises(br.ReuseError, match=expected):
            br.sum_cpus("W1/c", reads)
        return
    assert br.sum_cpus("W1/c", reads) == expected


@pytest.mark.parametrize(
    "key",
    ["instr::app::f::c", "instr::g::w[1]", "instr::g::a*b?", "instr::g::x!y", "a\\b"],
)
def test_an_escaped_key_matches_only_itself(key: str) -> None:
    pattern = br.escape_key(key)
    assert br.filter_matches(pattern, key)
    assert not br.filter_matches(pattern, key + "x")


# The harness proof bench's setup_only arms, driven by proof.json beside it.
_PROOF_BIN = """
import json, os, pathlib, sys
here = pathlib.Path(sys.argv[0]).parent
home = pathlib.Path(sys.argv[sys.argv.index("--home") + 1])
fake = json.loads((here / "proof.json").read_text())
(here / "filter.log").write_text(os.environ.get("GUNGRAUN_FILTER", ""))
# bench-harness's config() panics (exit 101) when it finds no corpus.
if not pathlib.Path(os.environ.get("BENCH_FIXTURES") or "/nonexistent").is_dir():
    sys.exit(101)
if fake.get("exit"):
    sys.exit(fake["exit"])
arms = {a: c for a, c in fake["counts"].items()}
inventory = [{"id": f"P3/{a}", "kind": "w", "tool": "gungraun", "build_class": "bench",
              "n": fake.get("n", 1),
              "b": 1, "unit": "op", "workload": "P3",
              "bench_key": f"proof::proof::setup_only::{a}"} for a in arms]
(home / "proof-inventory.jsonl").write_text(
    "".join(json.dumps(r) + "\\n" for r in inventory))
for arm, count in arms.items():
    observed = {"record": "observed", "id": f"P3/{arm}", "fingerprint": "f1",
                "cpus": [{"cpu": 0, "sibling_cpu": 1, "interval_ticks": 412,
                          "sibling_busy_ticks": 1}],
                "host": {"hostname": fake.get("hostname", ""), "cpu_model": "x",
                         "kernel": "7.0.0"}}
    with open(os.environ["BENCH_ROWS_FILE"], "a") as rows:
        rows.write("BENCH_ROW " + json.dumps(observed) + "\\n")
    metric = fake.get("metric", {"values": {"new": {"value": count}}})
    metrics = {"instructions:u": metric} if metric is not None else {}
    print(json.dumps({"module_path": "proof::proof::setup_only", "id": arm,
                      "profiles": [{"tool": "Perf", "data": {"parts": [
                          {"metrics": metrics}]}}]}))
"""


def _proof_side(side: Path, **fake: object) -> None:
    proof = side / bb.PROOF
    proof.mkdir(parents=True, exist_ok=True)
    binary = proof / bb.PROOF
    binary.write_text(f"#!{sys.executable}\n{_PROOF_BIN}", encoding="utf-8")
    binary.chmod(0o755)
    (proof / "proof.json").write_text(json.dumps(fake), encoding="utf-8")


_NO_READING = "no setup proof reading: "


_BENCH_ID = br.host_id("bench")


@pytest.mark.parametrize(
    ("hostname", "expected"),
    [
        pytest.param("bench", "host-3742c0cf", id="stable-across-releases"),
        pytest.param("", "", id="unreadable-stays-empty"),
    ],
)
def test_a_host_id(hostname: str, expected: str) -> None:
    assert br.host_id(hostname) == expected


def _floors(host: str, bare: int, burnt: int) -> dict:
    return {"counter_floor": {host: bare}, "burnt_floor": {host: burnt}}


@pytest.mark.parametrize(
    ("fake", "floor", "why"),
    [
        pytest.param(
            {"counts": {"bare": 500, "burnt": 500}, "hostname": "bench"},
            _floors(_BENCH_ID, 500, 500),
            "",
            id="burnt-equals-bare",
        ),
        pytest.param(
            {"counts": {"bare": 500, "burnt": 900}, "hostname": "bench"},
            _floors(_BENCH_ID, 500, 900),
            "",
            id="burnt-differs-still-reads",
        ),
        pytest.param(
            {"counts": {"bare": 500, "burnt": 500}},
            _floors(br.host_id("this-machine"), 500, 500),
            "",
            id="no-hostname-takes-this-machine",
        ),
        pytest.param(
            {"counts": {"bare": 500, "burnt": 500}, "n": 2},
            {},
            _NO_READING + "setup_only bare has n 2, needs 1",
            id="n-not-one",
        ),
        pytest.param(
            {"counts": {"bare": 500}},
            {},
            _NO_READING + "0 setup_only burnt rows",
            id="burnt-missing",
        ),
        pytest.param(
            {"counts": {"bare": 500, "burnt": 500}, "metric": None},
            {},
            _NO_READING + "setup_only bare counted 0.0",
            id="no-instruction-metric",
        ),
        pytest.param(
            {
                "counts": {"bare": 500, "burnt": 500},
                "metric": {"values": {"new": {"value": "x"}}},
            },
            {},
            _NO_READING + "unsupported operand type(s) for +=: 'float' and 'str'",
            id="invalid-instruction-metric",
        ),
        pytest.param(
            {"counts": {}, "exit": 1},
            {},
            _NO_READING + "after/proof: gungraun exited 1",
            id="proof-fails",
        ),
    ],
)
def test_the_setup_proof_reads_the_counter_floor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake: dict, floor: dict, why: str
) -> None:
    monkeypatch.delenv("BENCH_FIXTURES", raising=False)
    # A cloud host can be renamed on first boot, between collection and this test.
    monkeypatch.setattr(socket, "gethostname", lambda: "this-machine")
    side = tmp_path / "after"
    _proof_side(side, **fake)
    assert br.read_proof(side) == (floor, why)
    filtered = (side / bb.PROOF / "filter.log").read_text(encoding="utf-8")
    assert filtered == br.PROOF_FILTER


def _harness_lock(*versions: str, name: str = bb.HARNESS) -> str:
    blocks = [f'[[package]]\nname = "{name}"\nversion = "{v}"\n' for v in versions]
    return "version = 4\n\n" + "\n".join(blocks)


@pytest.mark.parametrize(
    ("fake", "verdict", "floor"),
    [
        pytest.param(
            {"counts": {"bare": 500, "burnt": 500}},
            None,
            _floors(_BENCH_ID, 500, 500),
            id="proof-holds",
        ),
        pytest.param(
            {"counts": {"bare": 500, "burnt": 756}},
            None,
            _floors(_BENCH_ID, 500, 756),
            id="gap-at-the-tolerance-holds",
        ),
        pytest.param(
            {"counts": {"bare": 500, "burnt": 757}},
            "inconclusive (unconfirmed: no setup proof reading:"
            f" burnt 757, bare 500 on {_BENCH_ID}, 257 apart, over 256)",
            {},
            id="gap-past-the-tolerance-voids-every-verdict-and-records-no-floor",
        ),
        pytest.param(
            {"counts": {"bare": 500, "burnt": 500}, "n": 2},
            "inconclusive (unconfirmed: no setup proof reading:"
            " setup_only bare has n 2, needs 1)",
            {},
            id="no-reading-voids-every-verdict",
        ),
        pytest.param(
            {"proof_error": "the proof didn't build: cargo failed"},
            "inconclusive (unconfirmed: no setup proof reading:"
            " the proof didn't build: cargo failed)",
            {},
            id="build-failure-voids-every-verdict",
        ),
        pytest.param(
            {"counts": {"bare": 500, "burnt": 500}, "drop": True},
            "inconclusive (unconfirmed: no setup proof reading:"
            " the proof fails MD5SUMS: after/proof/proof)",
            {},
            id="missing-proof-executable-voids-every-verdict",
        ),
        pytest.param(
            {"lock": _harness_lock("0.5.0")},
            "inconclusive (unconfirmed: no setup proof reading:"
            " the bundle has no proof executable)",
            {},
            id="harness-bundle-without-a-proof",
        ),
        pytest.param(
            {"lock": _harness_lock("0.5.0", name="grippo-bench-harness")},
            "inconclusive (unconfirmed: no setup proof reading:"
            " the bundle has no proof executable)",
            {},
            id="grippo-rs-name-bundle-without-a-proof",
        ),
        pytest.param(
            {"lock": _harness_lock("0.4.0", "0.5.0")},
            "inconclusive (unconfirmed: no setup proof reading: the lockfile"
            " resolves several harnesses:"
            " ['bench-harness 0.4.0', 'bench-harness 0.5.0'])",
            {},
            id="two-harness-versions",
        ),
        pytest.param(None, None, {}, id="off-the-harness"),
    ],
)
def test_reuse_reads_the_setup_proof_once_on_after(
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake: dict | None,
    verdict: str | None,
    floor: dict,
) -> None:
    before = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    after = _commit(repo, {"W1/a": 110.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert _build(repo, before, after, out) == 0
    if fake is not None:
        fake = dict(fake)
        lock = fake.pop("lock", None)
        drop = fake.pop("drop", False)
        if lock is not None:
            (out / "after" / bb.LOCK).write_text(lock, encoding="utf-8")
        else:
            built = {"proof": "0.5.0", "proof_error": fake.get("proof_error", "")}
            if not built["proof_error"]:
                _proof_side(out / "after", **fake, hostname="bench")
            manifest_path = out / "after" / bb.MANIFEST
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_path.write_text(
                json.dumps({**manifest, **built}), encoding="utf-8"
            )
        bb.write_sums(out / "after")
        if drop:
            (out / "after" / bb.PROOF / bb.PROOF).unlink()
    monkeypatch.setattr(common, "is_github_actions", lambda: True)
    capsys.readouterr()
    rc, text = br.reuse(out, repeats=1)
    assert rc == 0
    got = _table(text)["W1/a"]["verdict"]
    assert got
    assert (got == verdict) if verdict else not got.startswith("inconclusive")
    (reads,) = (out / br.READS_DIR).glob("*.json")
    log = json.loads(reads.read_text(encoding="utf-8"))
    assert {k: log[k] for k in ("counter_floor", "burnt_floor") if k in log} == floor
    assert (out / "performance.tsv").exists() == (verdict is None)
    notes = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("::warning title=hyperi-ci bench unconfirmed::")
    ]
    why = verdict.removeprefix("inconclusive (unconfirmed: ")[:-1] if verdict else ""
    want = f"::warning title=hyperi-ci bench unconfirmed::W1/a is unconfirmed: {why}"
    assert notes == ([want] if verdict else [])


@pytest.mark.parametrize(
    ("proof", "mismatch"),
    [
        pytest.param(_floors("bench", 500, 500), "", id="gap-0"),
        pytest.param(_floors("bench", 500, 755), "", id="gap-255"),
        pytest.param(_floors("bench", 500, 756), "", id="gap-256"),
        pytest.param(
            _floors("bench", 500, 757),
            "no setup proof reading: burnt 757, bare 500 on bench, 257 apart, over 256",
            id="gap-257",
        ),
        pytest.param(
            _floors("bench", 757, 500),
            "no setup proof reading: burnt 500, bare 757 on bench, 257 apart, over 256",
            id="burnt-under-bare-by-257",
        ),
        pytest.param(
            {"counter_floor": {"bench": 500}, "burnt_floor": {}},
            "no setup proof reading: no burnt count on bench",
            id="no-burnt-for-the-host",
        ),
        pytest.param({}, "", id="no-reading"),
    ],
)
def test_the_proof_comparison(proof: dict, mismatch: str) -> None:
    assert br.proof_mismatch(proof) == mismatch


def _committed(side: Path, rows: list[dict], reads: dict[str, str]) -> None:
    tsv = side / bb.BASELINE_TSV
    tsv.parent.mkdir(parents=True, exist_ok=True)
    tsv.write_text(bt.render(rows), encoding="utf-8")
    reads_dir = tsv.parent / br.READS_DIR
    reads_dir.mkdir()
    for run_id, text in reads.items():
        (reads_dir / f"{run_id}.json").write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("reads", "expected"),
    [
        pytest.param(
            {"r1": json.dumps({"processes": {"W1/c": 3}})}, {"W1/c": 3}, id="recorded"
        ),
        pytest.param({"r1": json.dumps({"reads": []})}, {}, id="none-recorded"),
        pytest.param({}, {}, id="no-reads-file"),
        pytest.param({"r1": "not json"}, "not a JSON object", id="unreadable"),
        pytest.param({"r1": "[3]"}, "not a JSON object", id="a-list"),
        pytest.param(
            {"r1": json.dumps({"processes": {"W1/c": "x"}})},
            "unreadable process counts",
            id="not-a-count",
        ),
        pytest.param(
            {"r1": json.dumps({"processes": {"W1/c": 0}})},
            "a process count under 1",
            id="zero-processes",
        ),
    ],
)
def test_committed_processes_reads_the_baselines_reads_file(
    tmp_path: Path, reads: dict[str, str], expected: dict | str
) -> None:
    side = tmp_path / "before"
    _committed(side, [{"id": "W1/c", "row_kind": "whole", "run_id": "r1"}], reads)
    if isinstance(expected, str):
        with pytest.raises(br.ReuseError) as caught:
            br.committed_processes(side)
        assert str(caught.value) == f"before's r1.json: {expected}"
        return
    assert br.committed_processes(side) == expected


@pytest.mark.parametrize(
    ("floored", "expected"),
    [
        pytest.param(["W1/c"], {"W1/c": "f1"}, id="recorded-with-its-fingerprint"),
        pytest.param(["W1/d"], {"W1/d": ""}, id="no-row-no-fingerprint"),
        pytest.param(None, {}, id="none-recorded"),
        pytest.param([], {}, id="empty"),
        pytest.param("W1/c", "unreadable below_floor", id="not-a-list"),
        pytest.param([3], "unreadable below_floor", id="not-an-id"),
    ],
)
def test_committed_floored_reads_the_ids_and_their_fingerprints(
    tmp_path: Path, floored: object, expected: dict | str
) -> None:
    side = tmp_path / "before"
    log = {"processes": {"W1/c": 200}}
    if floored is not None:
        log[br.BELOW_FLOOR] = floored
    rows = [
        {"id": "W1/c", "row_kind": "whole", "run_id": "r1", "fingerprint": "f1"},
        {
            "id": "W1/c",
            "row_kind": "net",
            "run_id": "r1",
            "fingerprint": "net",
            "metric": "instructions",
            "net_sink": "W1/s",
        },
    ]
    _committed(side, rows, {"r1": json.dumps(log)})
    if isinstance(expected, str):
        with pytest.raises(br.ReuseError) as caught:
            br.committed_floored(side)
        assert str(caught.value) == f"before's r1.json: {expected}"
        return
    assert br.committed_floored(side) == expected
