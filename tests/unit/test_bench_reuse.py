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
import sys
from pathlib import Path

import pytest

from hyperi_ci.languages.rust import bench_bundle as bb
from hyperi_ci.languages.rust import bench_reuse as br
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

# The build copies rows.py into BENCH_OUT. It prints one BENCH_ROW per arm in arms.json.
_RUNNER = "import json, pathlib; [print('BENCH_ROW ' + json.dumps(r)) for r in json.loads(pathlib.Path('arms.json').read_text())]"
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


def _commit(repo: Path, values: dict[str, float], required: list[str] | None) -> str:
    arms = [
        {**_ROW, "id": arm, "value": value, "record": "result"}
        for arm, value in values.items()
    ]
    (repo / "arms.json").write_text(json.dumps(arms), encoding="utf-8")
    (repo / ".hyperi-ci.yaml").write_text(_CONFIG, encoding="utf-8")
    if required is not None:
        (repo / "docs").mkdir(exist_ok=True)
        lines = ["id\tunit\trequired"] + [f"{arm}\trecord\ttrue" for arm in required]
        (repo / "docs" / "performance.tsv").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: arms")
    return git(repo, "rev-parse", "HEAD")


def _table(text: str) -> dict[str, dict[str, str]]:
    return {row["id"]: row for row in csv.DictReader(io.StringIO(text), delimiter="\t")}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return init_repo(tmp_path / "repo")


def test_every_required_arm_compares(repo: Path, tmp_path: Path) -> None:
    before = _commit(repo, {"W1/a": 100.0, "W2/b": 200.0}, ["W1/a", "W2/b"])
    after = _commit(
        repo, {"W1/a": 110.0, "W2/b": 200.0, "W3/new": 5.0}, ["W1/a", "W2/b"]
    )
    out = tmp_path / "bundle"
    assert bb.build_only(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=2)
    assert rc == 0
    rows = _table(text)
    assert rows["W1/a"]["status"] == "ok"
    assert (
        rows["W1/a"]["before"],
        rows["W1/a"]["after"],
        rows["W1/a"]["delta_pct"],
    ) == ("100.0", "110.0", "10.000")
    assert rows["W1/a"]["noise_floor"] == "0.000"
    assert rows["W3/new"]["status"] == "new arm (not in the baseline)"
    assert rows["W1/a"]["before_revision"] == before[:12]


def test_a_dropped_arm_fails_even_when_the_candidate_drops_it_from_its_tsv(
    repo: Path, tmp_path: Path
) -> None:
    before = _commit(repo, {"W1/a": 100.0, "W2/b": 200.0}, ["W1/a", "W2/b"])
    after = _commit(repo, {"W1/a": 100.0}, ["W1/a"])
    out = tmp_path / "bundle"
    assert bb.build_only(repo, before, after, out) == 0
    rc, text = br.reuse(out, repeats=1)
    assert rc == 1
    assert _table(text)["W2/b"]["status"] == "missing on after"


@pytest.mark.parametrize(
    ("required", "tamper"),
    [
        pytest.param(None, False, id="no-baseline-tsv"),
        pytest.param([], False, id="nothing-required"),
        pytest.param(["W1/a"], True, id="tampered-bundle"),
    ],
)
def test_a_bundle_that_cannot_compare_fails(
    repo: Path, tmp_path: Path, required: list[str] | None, tamper: bool
) -> None:
    rev = _commit(repo, {"W1/a": 100.0}, required)
    out = tmp_path / "bundle"
    assert bb.build_only(repo, rev, rev, out) == 0
    if tamper:
        (out / "after" / "cmd" / "rows" / "rows.py").write_text(
            "print()", encoding="utf-8"
        )
    assert br.reuse(out, repeats=1) == (1, "")


def test_gungraun_counts_sum_instruction_events_over_n() -> None:
    summary = {
        "id": "loader_parse",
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
    assert br.gungraun_counts(output, {"loader_parse": 9}) == {"loader_parse": 1000.0}
