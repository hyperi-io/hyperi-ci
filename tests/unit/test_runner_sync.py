# Project:   HyperI CI
# File:      tests/unit/test_runner_sync.py
# Purpose:   Policy on config/runners.json and the org variable sync
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""config/runners.json holds the runner policy, and sync keeps the org copy equal."""

import json
import re
from pathlib import Path

import pytest

from hyperi_ci.runner_map import (
    MAP_VARIABLE,
    POOLS,
    TARGET_PLATFORMS,
    paid_entries,
    resolve,
)
from hyperi_ci.runner_sync import differences, flatten, source_map, sync

MAP = source_map()
GITHUB_HOSTED = re.compile(r"^(ubuntu|windows|macos)-\d")


def _labels(pool: str, platform: str) -> list[str]:
    return list(MAP[pool][platform].values())


def test_private_linux_x64_runs_on_arc() -> None:
    assert all(label.startswith("arc-") for label in _labels("private", "linux-x64"))


@pytest.mark.parametrize("platform", ["linux-arm64", "windows-x64", "macos-arm64"])
def test_private_arm64_windows_and_macos_run_on_namespace(platform: str) -> None:
    assert all(label.startswith("nscloud-") for label in _labels("private", platform))


@pytest.mark.parametrize("platform", sorted(MAP["public"]))
def test_public_runs_on_free_github_runners(platform: str) -> None:
    assert all(GITHUB_HOSTED.match(label) for label in _labels("public", platform))


def test_no_billed_label_outside_the_public_pool() -> None:
    assert paid_entries(MAP) == []


def test_only_the_two_pools_and_jobs() -> None:
    assert set(MAP) == {*POOLS, "jobs"}


@pytest.mark.parametrize("pool", POOLS)
@pytest.mark.parametrize("language", ["rust", "python", "golang", "typescript"])
def test_every_job_resolves(pool: str, language: str) -> None:
    resolved = resolve(MAP, pool, language, tuple(TARGET_PLATFORMS))
    assert all(resolved.values())


def test_the_doc_label_table_matches_the_map() -> None:
    doc = Path(__file__).resolve().parents[2] / "docs" / "runtime" / "runners.md"
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in doc.read_text(encoding="utf-8").splitlines()
        if line.startswith("| Pool | Platform |")
        or line.startswith(tuple(f"| {pool} |" for pool in POOLS))
    ]
    header, *labels = rows
    sizes = list(MAP["private"]["linux-x64"])
    expected = [
        [pool, platform, *(MAP[pool][platform][size] for size in sizes)]
        for pool in POOLS
        for platform in MAP[pool]
    ]
    assert header == ["Pool", "Platform", *sizes]
    assert sorted(labels) == sorted(expected)


def test_flatten_keys_leaves_by_dotted_path() -> None:
    assert flatten({"a": {"b": "x", "c": {"d": "y"}}}) == {"a.b": "x", "a.c.d": "y"}


@pytest.mark.parametrize(
    ("published", "expected"),
    [
        pytest.param({"a": {"b": "x"}}, [], id="equal"),
        pytest.param({}, ["missing  a.b = x"], id="missing"),
        pytest.param(
            {"a": {"b": "x"}, "floor": {"c": "y"}},
            ["extra    floor.c = y"],
            id="extra",
        ),
        pytest.param({"a": {"b": "z"}}, ["differs  a.b: z -> x"], id="differs"),
    ],
)
def test_differences(published: dict, expected: list[str]) -> None:
    assert differences({"a": {"b": "x"}}, published) == expected


def test_check_passes_when_the_variable_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(MAP_VARIABLE, json.dumps(MAP))
    assert sync("hyperi-io", check=True)[1] == 0


@pytest.mark.parametrize(
    ("value", "needle"),
    [
        pytest.param(
            json.dumps({**MAP, "floor": {"linux-x64": {"medium": "arc-native-8x16"}}}),
            "extra    floor.linux-x64.medium",
            id="drift",
        ),
        pytest.param("{not json", "not valid JSON", id="bad-json"),
        pytest.param("[]", "must be a mapping", id="not-a-mapping"),
    ],
)
def test_check_fails_on_drift_or_a_bad_variable(
    monkeypatch: pytest.MonkeyPatch, value: str, needle: str
) -> None:
    monkeypatch.setenv(MAP_VARIABLE, value)
    text, rc = sync("hyperi-io", check=True)
    assert rc == 1
    assert needle in text
