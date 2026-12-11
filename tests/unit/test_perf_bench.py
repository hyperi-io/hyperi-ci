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

_CORE = {"cpu_core"}


@pytest.mark.parametrize(
    ("stderr", "pmus", "expected"),
    [
        pytest.param("123,,instructions:u,1,100.00,,\n", None, 123, id="plain-cpu"),
        pytest.param(
            "<not counted>,,instructions:u,0,0.00,,\n",
            None,
            None,
            id="plain-not-counted",
        ),
        pytest.param(
            "<not supported>,,instructions:u,0,0,,\n", None, None, id="unsupported"
        ),
        pytest.param("", None, None, id="empty"),
        pytest.param("42,,cycles:u,1,100.00,,\n", None, None, id="other-event"),
        pytest.param(
            "900,,cpu_core/instructions:u/,1,100.00,,\n<not counted>,,cpu_atom/instructions:u/,0,0.00,,\n",
            _CORE,
            900,
            id="pinned-core-other-pmu-skipped",
        ),
        pytest.param(
            "<not counted>,,cpu_core/instructions:u/,0,0.00,,\n900,,cpu_atom/instructions:u/,1,100.00,,\n",
            _CORE,
            None,
            id="pinned-pmu-not-counted-fails",
        ),
        pytest.param(
            "900,,cpu_core/instructions:u/,1,60.00,,\n100,,cpu_atom/instructions:u/,1,40.00,,\n",
            {"cpu_core", "cpu_atom"},
            1000,
            id="unpinned-sums-both",
        ),
    ],
)
def test_parse_perf(stderr: str, pmus: set[str] | None, expected: int | None) -> None:
    assert perf_bench.parse_perf(stderr, pmus) == expected


@pytest.mark.parametrize(
    ("package_id", "name"),
    [
        pytest.param(
            "path+file:///w/probe#perfstat-probe@0.1.0",
            "perfstat-probe",
            id="name-at-version",
        ),
        pytest.param(
            "path+file:///w/perfstat-probe#0.1.0", "perfstat-probe", id="version-only"
        ),
        pytest.param(
            "registry+https://github.com/rust-lang/crates.io-index#serde@1.0.0",
            "serde",
            id="registry",
        ),
        pytest.param("probe 0.1.0 (path+file:///w/probe)", "probe", id="older-cargo"),
    ],
)
def test_package_name(package_id: str, name: str) -> None:
    assert perf_bench.package_name(package_id) == name


@pytest.mark.parametrize(
    ("affinity", "expected"),
    [
        pytest.param({0}, {"cpu_core"}, id="pinned-p-core"),
        pytest.param({5}, {"cpu_atom"}, id="pinned-e-core"),
        pytest.param({0, 5}, {"cpu_core", "cpu_atom"}, id="unpinned"),
    ],
)
def test_pinned_pmus(tmp_path: Path, affinity: set[int], expected: set[str]) -> None:
    for name, cpus in (("cpu_core", "0-3\n"), ("cpu_atom", "4-11\n")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "cpus").write_text(cpus, encoding="utf-8")
    assert perf_bench.pinned_pmus(affinity, tmp_path) == expected


def test_pinned_pmus_is_none_on_a_non_hybrid_cpu(tmp_path: Path) -> None:
    assert perf_bench.pinned_pmus({0}, tmp_path) is None


def _artifact(package: str, name: str, kind: str, exe: str | None) -> str:
    return json.dumps(
        {
            "reason": "compiler-artifact",
            "package_id": f"path+file:///w/{package}#{package}@0.1.0",
            "target": {"name": name, "kind": [kind]},
            "executable": exe,
        }
    )


_BUILD = "\n".join(
    [
        _artifact("app", "parse", "bench", "/t/parse-1"),
        _artifact("app", "app", "lib", None),
        _artifact("app", "rules", "bench", "/t/rules-2"),
        "not json",
    ]
)


class _Tools:
    """Answers cargo bench --no-run, a bench's --list, and perf stat."""

    def __init__(
        self,
        *,
        lists: dict[str, tuple[int, str]],
        counts: dict[str, str],
        build_rc: int = 0,
    ) -> None:
        self.lists = lists
        self.counts = counts
        self.build_rc = build_rc
        self.calls: list[list[str]] = []

    def __call__(
        self, cmd: list[str], **_kw: object
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        if cmd[:2] == ["cargo", "bench"]:
            return subprocess.CompletedProcess(cmd, self.build_rc, _BUILD, "err")
        if cmd[-1] == "--list":
            rc, out = self.lists[cmd[0]]
            return subprocess.CompletedProcess(cmd, rc, out, "")
        line = self.counts.get(cmd[-1], "<not counted>,,instructions:u,0,0.00,,")
        return subprocess.CompletedProcess(cmd, 0, "", line + "\n")


def _count(n: int) -> str:
    return f"{n},,instructions:u,1,100.00,,"


_LISTS = {
    "/t/parse-1": (0, "parse/json: benchmark\nparse/csv: benchmark\n"),
    "/t/rules-2": (0, "rules/match: benchmark\nsome other line\n"),
}
_COUNTS = {
    "parse/json": _count(100),
    "parse/csv": _count(200),
    "rules/match": _count(300),
}


@pytest.fixture
def plain_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(perf_bench.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(perf_bench, "pinned_pmus", lambda: None)


def _run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tools: _Tools,
    benches: list[str] | None = None,
) -> tuple[int, str]:
    monkeypatch.setattr(perf_bench, "run_cmd", tools)
    return perf_bench.run(tmp_path, ["app"], benches or [], ["--features", "bench"])


@pytest.mark.usefixtures("plain_host")
def test_counts_every_benchmark_keyed_by_package_target_benchmark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = _Tools(lists=_LISTS, counts=_COUNTS)
    rc, text = _run(monkeypatch, tmp_path, tools)
    assert rc == 0
    assert json.loads(text) == [
        {
            "package": "app",
            "target": "parse",
            "benchmark": "parse/json",
            "instructions": 100,
        },
        {
            "package": "app",
            "target": "parse",
            "benchmark": "parse/csv",
            "instructions": 200,
        },
        {
            "package": "app",
            "target": "rules",
            "benchmark": "rules/match",
            "instructions": 300,
        },
    ]
    assert tools.calls[0] == [
        "cargo",
        "bench",
        "--no-run",
        "--message-format=json",
        "--features",
        "bench",
        "--package",
        "app",
    ]
    perf = next(c for c in tools.calls if c[0] == "perf")
    assert perf == [
        "perf",
        "stat",
        "-x,",
        "-e",
        "instructions:u",
        "--",
        "/t/parse-1",
        "--test",
        "--exact",
        "parse/json",
    ]


@pytest.mark.parametrize(
    ("lists", "counts", "benches"),
    [
        pytest.param(_LISTS, {"parse/json": _count(1)}, None, id="uncounted-benchmark"),
        pytest.param(
            {**_LISTS, "/t/rules-2": (101, "")}, _COUNTS, None, id="listing-fails"
        ),
        pytest.param(
            {
                **_LISTS,
                "/t/rules-2": (0, "rules/match: benchmark\nrules/match: benchmark\n"),
            },
            _COUNTS,
            None,
            id="duplicate-id",
        ),
        pytest.param(
            {"/t/parse-1": (0, "\n"), "/t/rules-2": (0, "")},
            _COUNTS,
            None,
            id="empty-result",
        ),
        pytest.param(
            _LISTS, _COUNTS, ["parse", "missing"], id="missing-requested-target"
        ),
    ],
)
@pytest.mark.usefixtures("plain_host")
def test_each_failure_exits_non_zero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    lists: dict[str, tuple[int, str]],
    counts: dict[str, str],
    benches: list[str] | None,
) -> None:
    rc, _text = _run(monkeypatch, tmp_path, _Tools(lists=lists, counts=counts), benches)
    assert rc == 1


@pytest.mark.usefixtures("plain_host")
def test_a_failed_build_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tools = _Tools(lists=_LISTS, counts=_COUNTS, build_rc=101)
    assert _run(monkeypatch, tmp_path, tools) == (1, "")


def test_no_perf_fails_before_building(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(perf_bench.shutil, "which", lambda _name: None)
    tools = _Tools(lists=_LISTS, counts=_COUNTS)
    monkeypatch.setattr(perf_bench, "run_cmd", tools)
    assert perf_bench.run(tmp_path, [], [], []) == (1, "")
    assert tools.calls == []
