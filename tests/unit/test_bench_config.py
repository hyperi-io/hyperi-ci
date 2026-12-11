# Project:   HyperI CI
# File:      tests/unit/test_bench_config.py
# Purpose:   The bench: block schema and BENCH_ROW parsing
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""A valid block loads, and every invalid shape names its problem."""

import json
from typing import Any

import pytest

from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import bench_config as bc

_GUNGRAUN = {"kind": "gungraun", "package": "grippo-bench", "target": "app"}
_COMMAND = {
    "kind": "command",
    "name": "vs_crates",
    "build": ["cargo", "bench", "--no-run"],
    "run": ["scripts/vs_crates_rows.py"],
}


def _block(raw: object) -> bc.BenchBlock | None:
    return bc.load_block(CIConfig(_raw={} if raw is None else {"bench": raw}))


def test_a_full_block_loads() -> None:
    raw = {
        "version": 1,
        "profile": "bench",
        "fixtures": "bench/fixtures",
        "control_arm": "W0/noop",
        "sources": [
            {**_GUNGRAUN, "features": ["fast"], "default_features": False},
            _COMMAND,
        ],
    }
    block = _block(raw)
    assert block is not None
    assert block.profile == "bench"
    assert block.control_arm == "W0/noop"
    gungraun, command = block.sources
    assert (gungraun.name, gungraun.features, gungraun.default_features) == (
        "app",
        ("fast",),
        False,
    )
    assert (command.name, command.run) == ("vs_crates", ("scripts/vs_crates_rows.py",))


def test_no_block_is_none() -> None:
    assert _block(None) is None


def test_defaults() -> None:
    block = _block({"version": 1, "sources": [_GUNGRAUN]})
    assert block is not None
    assert (block.profile, block.fixtures, block.control_arm) == ("release", "", "")
    assert block.sources[0].default_features is True


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        pytest.param(
            {"version": 2, "sources": [_GUNGRAUN]}, "bench.version", id="wrong-version"
        ),
        pytest.param(
            {"version": 1}, "'sources' is a required property", id="no-sources"
        ),
        pytest.param(
            {"version": 1, "sources": []}, "bench.sources", id="empty-sources"
        ),
        pytest.param(
            {"version": 1, "sources": [{"kind": "gungraun", "package": "p"}]},
            "bench.sources[0]",
            id="gungraun-no-target",
        ),
        pytest.param(
            {"version": 1, "sources": [{**_COMMAND, "run": []}]},
            "bench.sources[0]",
            id="command-empty-run",
        ),
        pytest.param(
            {"version": 1, "sources": [{"kind": "criterion", "name": "x"}]},
            "bench.sources[0]",
            id="unknown-kind",
        ),
        pytest.param(
            {"version": 1, "sources": [_GUNGRAUN], "profle": "x"},
            "profle",
            id="typo-key",
        ),
        pytest.param(
            {"version": 1, "sources": [_GUNGRAUN, _GUNGRAUN]},
            "'app' appears twice",
            id="duplicate-name",
        ),
        pytest.param(["not", "a", "mapping"], "bench", id="not-a-mapping"),
    ],
)
def test_an_invalid_block_names_its_problem(raw: object, problem: str) -> None:
    with pytest.raises(bc.BenchConfigError) as caught:
        _block(raw)
    assert any(problem in p for p in caught.value.problems), caught.value.problems


_ROW: dict[str, Any] = {
    "id": "W1/loader/parse",
    "kind": "instructions",
    "tool": "gungraun",
    "build_class": "release",
    "n": 1000,
    "b": 64,
    "unit": "record",
    "path_label": "loader",
    "metric": "instructions",
    "value": 123456,
}


def _line(row: dict[str, Any]) -> str:
    return bc.ROW_PREFIX + json.dumps(row)


def test_rows_parse_and_other_lines_are_ignored() -> None:
    output = "\n".join(
        ["warming up", _line(_ROW), _line({**_ROW, "id": "W2/x", "note": "hi"})]
    )
    rows = bc.parse_rows(output)
    assert [r.id for r in rows] == ["W1/loader/parse", "W2/x"]
    assert rows[0].value == 123456.0
    assert rows[1].extra == {"note": "hi"}


@pytest.mark.parametrize(
    ("line", "problem"),
    [
        pytest.param(bc.ROW_PREFIX + "{not json", "not JSON", id="bad-json"),
        pytest.param(
            _line({k: v for k, v in _ROW.items() if k != "metric"}),
            "'metric'",
            id="missing-field",
        ),
        pytest.param(_line({**_ROW, "n": 0}), "BENCH_ROW.n", id="zero-n"),
        pytest.param(_line({**_ROW, "b": 1.5}), "BENCH_ROW.b", id="fractional-b"),
        pytest.param(
            _line({**_ROW, "value": True}), "BENCH_ROW.value", id="bool-value"
        ),
        pytest.param(_line({**_ROW, "id": ""}), "BENCH_ROW.id", id="empty-id"),
    ],
)
def test_an_invalid_row_names_its_problem(line: str, problem: str) -> None:
    with pytest.raises(bc.BenchConfigError) as caught:
        bc.parse_rows(line)
    assert any(problem in p for p in caught.value.problems), caught.value.problems


def test_a_repeated_row_id_fails() -> None:
    with pytest.raises(bc.BenchConfigError, match="appears twice"):
        bc.parse_rows(_line(_ROW) + "\n" + _line(_ROW))
