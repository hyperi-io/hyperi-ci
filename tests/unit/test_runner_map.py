# Project:   HyperI CI
# File:      tests/unit/test_runner_map.py
# Purpose:   Runner labels resolve from the map, never from hyperi-ci
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import json
from typing import Any

import pytest

from hyperi_ci.config import load_org_config
from hyperi_ci.runner_map import (
    HOME_ORG,
    JOB_PLATFORMS,
    RunnerMapError,
    load,
    merge,
    outside_org,
    paid_entries,
    paid_labels,
    resolve,
    size_for,
)


def _sizes(prefix: str) -> dict[str, str]:
    return {size: f"{prefix}-{size}" for size in ("small", "medium", "large")}


MAP: dict[str, Any] = {
    "private": {
        "linux-x64": _sizes("arc"),
        "linux-arm64": _sizes("ns-arm"),
        "windows-x64": _sizes("ns-win"),
        "macos-arm64": _sizes("ns-mac"),
    },
    "public": {
        "linux-x64": {s: "ubuntu-latest" for s in ("small", "medium", "large")},
        "linux-arm64": {s: "ubuntu-24.04-arm" for s in ("small", "medium", "large")},
        "windows-x64": {s: "windows-2025" for s in ("small", "medium", "large")},
        "macos-arm64": {s: "macos-26" for s in ("small", "medium", "large")},
    },
    "jobs": {"default": "small", "rust": {"quality": "medium", "build": "large"}},
}


@pytest.mark.parametrize(
    ("org", "override", "error"),
    [
        ("", "", "HYPERCI_RUNNERS is not set"),
        ("   ", "", "HYPERCI_RUNNERS is not set"),
        ("[1, 2]", "", "must be a mapping, not list"),
        ("private:\n  linux-x64: {}", "", "HYPERCI_RUNNERS is not valid JSON"),
        (json.dumps(MAP), '["a"]', "HYPERCI_RUNNERS_OVERRIDE must be a mapping"),
        (json.dumps(MAP), "{", "HYPERCI_RUNNERS_OVERRIDE is not valid JSON"),
    ],
)
def test_an_unusable_map_fails_loudly(org: str, override: str, error: str) -> None:
    with pytest.raises(RunnerMapError, match=error):
        load(org, override)


@pytest.mark.parametrize(
    ("owner", "outside"),
    [("", False), ("hyperi-io", False), ("HyperI-IO", False), ("acme", True)],
)
def test_only_a_known_other_account_is_outside_our_org(
    monkeypatch: pytest.MonkeyPatch, owner: str, outside: bool
) -> None:
    monkeypatch.delenv("GITHUB_ORG", raising=False)
    assert load_org_config(reload=True).github_org == HOME_ORG
    assert outside_org(owner) is outside


def test_a_public_run_with_no_map_takes_the_shipped_public_labels() -> None:
    runner_map, allow_paid = load("", "", "public")
    assert "private" not in runner_map
    assert not allow_paid
    labels = resolve(runner_map, "public", "rust", ("aarch64-apple-darwin",))
    assert paid_labels(labels) == [f"{job}={label}" for job, label in labels.items()]


@pytest.mark.parametrize(
    ("org", "override", "allow_paid"),
    [
        (json.dumps(MAP), "", False),
        (json.dumps({**MAP, "allow_paid": True}), "", False),
        (json.dumps(MAP), '{"allow_paid": true}', True),
        (json.dumps(MAP), '{"allow_paid": "yes"}', False),
    ],
)
def test_only_the_repo_override_can_allow_paid(
    org: str, override: str, allow_paid: bool
) -> None:
    runner_map, allowed = load(org, override)
    assert allowed is allow_paid
    assert "allow_paid" not in runner_map


def test_the_override_replaces_only_the_keys_it_names() -> None:
    merged = merge(MAP, {"private": {"windows-x64": {"large": "repo-win"}}})
    assert merged["private"]["windows-x64"] == {
        "small": "ns-win-small",
        "medium": "ns-win-medium",
        "large": "repo-win",
    }
    assert merged["private"]["linux-x64"] == MAP["private"]["linux-x64"]
    assert MAP["private"]["windows-x64"]["large"] == "ns-win-large"


@pytest.mark.parametrize(
    ("jobs", "language", "job", "size"),
    [
        (MAP["jobs"], "rust", "quality", "medium"),
        (MAP["jobs"], "rust", "test", "small"),
        (MAP["jobs"], "python", "build", "small"),
        ({"default": "small", "rust": "large"}, "rust", "build", "small"),
    ],
)
def test_a_job_takes_its_language_size_else_the_default(
    jobs: dict, language: str, job: str, size: str
) -> None:
    assert size_for({"jobs": jobs}, language, job) == size


@pytest.mark.parametrize(
    ("runner_map", "error"),
    [
        ({}, "has no jobs mapping"),
        ({"jobs": {}}, "give None, not a size name"),
        ({"jobs": {"default": " "}}, "give ' ', not a size name"),
        ({"jobs": {"default": 3}}, "give 3, not a size name"),
    ],
)
def test_a_missing_size_fails(runner_map: dict, error: str) -> None:
    with pytest.raises(RunnerMapError, match=error):
        size_for(runner_map, "rust", "build")


def test_a_size_no_platform_carries_fails_naming_it() -> None:
    runner_map = {**MAP, "jobs": {"default": "light"}}
    with pytest.raises(RunnerMapError, match="no private.linux-x64.light"):
        resolve(runner_map, "private", "rust")


def test_every_job_key_resolves_from_the_pool() -> None:
    resolved = resolve(MAP, "private", "rust")
    assert set(resolved) == set(JOB_PLATFORMS)
    assert resolved["default"] == "arc-small"
    assert resolved["quality"] == "arc-medium"
    assert resolved["build"] == "arc-large"
    assert resolved["build-arm64"] == "ns-arm-small"


def test_os_targets_add_their_platform_at_build_size() -> None:
    resolved = resolve(
        MAP, "private", "rust", ("x86_64-pc-windows-msvc", "aarch64-apple-darwin")
    )
    assert resolved["windows-x64"] == "ns-win-large"
    assert resolved["macos-arm64"] == "ns-mac-large"


def test_intel_macos_has_no_platform() -> None:
    with pytest.raises(KeyError, match="x86_64-apple-darwin"):
        resolve(MAP, "private", "rust", ("x86_64-apple-darwin",))


@pytest.mark.parametrize(
    ("runner_map", "pool", "targets", "error"),
    [
        (MAP, "internal", (), "pool must be one of"),
        ({**MAP, "private": {}}, "private", (), "no private.linux-x64.small"),
        (
            {**MAP, "private": {**MAP["private"], "windows-x64": {"small": "w"}}},
            "private",
            ("x86_64-pc-windows-msvc",),
            "no private.windows-x64.large",
        ),
        (
            {**MAP, "private": {**MAP["private"], "linux-x64": {"small": " "}}},
            "private",
            (),
            "no private.linux-x64.small",
        ),
    ],
)
def test_a_missing_entry_fails_naming_it(
    runner_map: dict, pool: str, targets: tuple[str, ...], error: str
) -> None:
    with pytest.raises(RunnerMapError, match=error):
        resolve(runner_map, pool, "rust", targets)


@pytest.mark.parametrize(
    ("value", "paid"),
    [
        ("ubuntu-latest", True),
        ("ubuntu-24.04-arm", True),
        ("ubuntu-26.04", True),
        (" windows-2025", True),
        ("macos-26-intel", True),
        ("macos-latest", True),
        ("arc-native-16x32", False),
        ("nscloud-ubuntu-24.04-arm64-8x16", False),
        ("namespace-profile-hyperi-amd64-8x16", False),
    ],
)
def test_github_hosted_labels_in_the_private_pool_are_flagged(
    value: str, paid: bool
) -> None:
    runner_map = {**MAP, "private": {**MAP["private"], "linux-arm64": {"large": value}}}
    assert paid_entries(runner_map) == (["private.linux-arm64.large"] if paid else [])
    labels = {"default": "arc-small", "build-arm64": value}
    assert paid_labels(labels) == ([f"build-arm64={value}"] if paid else [])


def test_a_github_label_in_any_non_public_pool_is_flagged() -> None:
    runner_map = {**MAP, "extra": {"linux-x64": {"medium": "ubuntu-24.04"}}}
    assert paid_entries(runner_map) == ["extra.linux-x64.medium"]


@pytest.mark.parametrize(
    "runner_map",
    [
        MAP,
        {},
        {"private": "arc"},
        {"private": {"linux-x64": "arc"}},
        {"jobs": {"default": "ubuntu-24.04"}},
    ],
)
def test_the_public_pool_and_malformed_entries_are_never_flagged(
    runner_map: dict,
) -> None:
    assert paid_entries(runner_map) == []
