# Project:   HyperI CI
# File:      tests/unit/test_perf_bench.py
# Purpose:   perf stat instruction counts over criterion --test runs
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Bench discovery, perf stat parsing and the JSON the command writes."""

import json
import subprocess
from pathlib import Path

import pytest

from hyperi_ci.languages.rust import perf_bench


@pytest.mark.parametrize(
    ("stderr", "expected"),
    [
        pytest.param(
            "123456789,,instructions:u,1002345,100.00,,\n", 123456789, id="counted"
        ),
        pytest.param(
            "<not supported>,,instructions:u,0,100.00,,\n", None, id="unsupported"
        ),
        pytest.param(
            "<not counted>,,instructions:u,0,0.00,,\n", None, id="not-counted"
        ),
        pytest.param("", None, id="empty"),
        pytest.param("42,,cycles:u,10,100.00,,\n", None, id="other-event"),
        pytest.param(
            "900,,cpu_core/instructions:u/,1,100.00,,\n"
            "<not counted>,,cpu_atom/instructions:u/,0,0.00,,\n",
            900,
            id="hybrid-pinned-to-a-p-core",
        ),
        pytest.param(
            "900,,cpu_core/instructions:u/,1,60.00,,\n"
            "100,,cpu_atom/instructions:u/,1,40.00,,\n",
            1000,
            id="hybrid-spread-across-core-types",
        ),
    ],
)
def test_parse_perf(stderr: str, expected: int | None) -> None:
    assert perf_bench.parse_perf(stderr) == expected


def _artifact(name: str, kind: str, exe: str | None) -> str:
    target = {"name": name, "kind": [kind]}
    return json.dumps(
        {"reason": "compiler-artifact", "target": target, "executable": exe}
    )


_BUILD = "\n".join(
    [
        _artifact("parse", "bench", "/t/release/deps/parse-1"),
        _artifact("mylib", "lib", None),
        _artifact("rules", "bench", "/t/release/deps/rules-2"),
        "not json",
        json.dumps({"reason": "build-finished", "success": True}),
    ]
)
_LISTS = {
    "/t/release/deps/parse-1": "parse/json: benchmark\nparse/csv: benchmark\n",
    "/t/release/deps/rules-2": "rules/match: benchmark\nsome other line\n",
}


class _Tools:
    """Answers cargo bench --no-run, a bench's --list, and perf stat."""

    def __init__(
        self, *, build_rc: int = 0, counts: dict[str, str] | None = None
    ) -> None:
        self.build_rc = build_rc
        self.counts = counts or {}
        self.calls: list[list[str]] = []

    def __call__(
        self, cmd: list[str], **_kw: object
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        if cmd[:2] == ["cargo", "bench"]:
            return subprocess.CompletedProcess(cmd, self.build_rc, _BUILD, "err")
        if cmd[-1] == "--list":
            return subprocess.CompletedProcess(cmd, 0, _LISTS[cmd[0]], "")
        bench = cmd[-1]
        line = self.counts.get(bench, "<not counted>,,instructions:u,0,0.00,,")
        return subprocess.CompletedProcess(cmd, 0, "", line + "\n")


@pytest.fixture
def perf_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(perf_bench.shutil, "which", lambda name: f"/usr/bin/{name}")


@pytest.mark.usefixtures("perf_on_path")
def test_counts_every_benchmark_once_under_test_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counts = {
        "parse/json": "100,,instructions:u,1,100.00,,",
        "parse/csv": "200,,instructions:u,1,100.00,,",
        "rules/match": "300,,instructions:u,1,100.00,,",
    }
    tools = _Tools(counts=counts)
    monkeypatch.setattr(perf_bench, "run_cmd", tools)
    rc, text = perf_bench.run(tmp_path, [])
    assert rc == 0
    assert json.loads(text) == [
        {"binary": "parse", "benchmark": "parse/json", "instructions": 100},
        {"binary": "parse", "benchmark": "parse/csv", "instructions": 200},
        {"binary": "rules", "benchmark": "rules/match", "instructions": 300},
    ]
    perf_calls = [c for c in tools.calls if c[0] == "perf"]
    assert perf_calls[0] == [
        "perf",
        "stat",
        "-x,",
        "-e",
        "instructions:u",
        "--",
        "/t/release/deps/parse-1",
        "--test",
        "--exact",
        "parse/json",
    ]


@pytest.mark.usefixtures("perf_on_path")
def test_a_missing_count_fails_but_still_writes_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = _Tools(counts={"parse/json": "100,,instructions:u,1,100.00,,"})
    monkeypatch.setattr(perf_bench, "run_cmd", tools)
    rc, text = perf_bench.run(tmp_path, [])
    assert rc == 1
    assert [c["instructions"] for c in json.loads(text)] == [100, None, None]


@pytest.mark.usefixtures("perf_on_path")
def test_bench_filter_reaches_cargo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = _Tools(build_rc=1)
    monkeypatch.setattr(perf_bench, "run_cmd", tools)
    assert perf_bench.run(tmp_path, ["parse", "rules"]) == (1, "")
    assert tools.calls[0] == [
        "cargo",
        "bench",
        "--no-run",
        "--message-format=json",
        "--bench",
        "parse",
        "--bench",
        "rules",
    ]


def test_no_perf_fails_before_building(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(perf_bench.shutil, "which", lambda _name: None)
    tools = _Tools()
    monkeypatch.setattr(perf_bench, "run_cmd", tools)
    assert perf_bench.run(tmp_path, []) == (1, "")
    assert tools.calls == []
