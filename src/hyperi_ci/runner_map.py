# Project:   HyperI CI
# File:      src/hyperi_ci/runner_map.py
# Purpose:   Resolve every job's runner label from the org runner map
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Resolve each CI job's runner label from the runner map.

The org variable ``HYPERCI_RUNNERS`` holds the map, and a repo's
``HYPERCI_RUNNERS_OVERRIDE`` is merged over it key by key::

    {
      "private": {"linux-x64": {"light": "...", "small": "...", "large": "..."},
                  "linux-arm64": {...}, "windows-x64": {...},
                  "macos-arm64": {...}},
      "public":  {...the same platforms...},
      "jobs":    {"default": "light",
                  "rust": {"quality": "small", "build": "large"}}
    }

A size is any name the jobs use, and each platform a job runs on must carry
it. A private repo's run fails when a label it resolves is GitHub-hosted,
because GitHub bills it, unless the repo's override sets ``"allow_paid": true``.

GitHub gives a pull request from a fork no variables, and a contributor's own
fork has none, so a public run with no map takes the ``public`` pool of the
shipped ``config/runners.json``. So does every run of a repo outside our org. A
private run of ours with no map fails.

Both are JSON, so a workflow expression reads them with ``fromJSON`` too. The
predict-version composite loads this file by path, so it is stdlib only.
"""

# KEEP: predict-version loads this file by path on the runner's python3,
# which may predate the 3.14 floor (issue #184).
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

#: The org whose private repos never run on a billed GitHub runner. The
#: composite has no YAML reader, so a test holds this to config/org.yaml.
HOME_ORG = "hyperi-io"

#: Org variable holding the map.
MAP_VARIABLE = "HYPERCI_RUNNERS"

#: Repo variable merged over the org map, the only place allow_paid counts.
OVERRIDE_VARIABLE = "HYPERCI_RUNNERS_OVERRIDE"

POOLS = ("private", "public")

_SHIPPED = Path(__file__).parent / "config" / "runners.json"

#: The platform each Linux job key runs on.
JOB_PLATFORMS = {
    "default": "linux-x64",
    "quality": "linux-x64",
    "test": "linux-x64",
    "build": "linux-x64",
    "build-arm64": "linux-arm64",
    "check-arm64": "linux-arm64",
    "container-arm64": "linux-arm64",
}

#: Rust targets built outside Linux, by the platform key that runs them.
TARGET_PLATFORMS = {
    "x86_64-pc-windows-msvc": "windows-x64",
    "aarch64-apple-darwin": "macos-arm64",
}

# GitHub-hosted standard labels, billed per minute on a private repo.
_GITHUB_HOSTED = re.compile(r"^(ubuntu|windows|macos)-(latest|\d)")


class RunnerMapError(ValueError):
    """The runner map is missing, unreadable, or lacks an entry a job needs."""


def outside_org(owner: str) -> bool:
    """Return whether ``owner`` is a known GitHub account other than our org."""
    return owner.strip().lower() not in ("", HOME_ORG)


def _parse(text: str, name: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise RunnerMapError(f"{name} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise RunnerMapError(f"{name} must be a mapping, not {type(data).__name__}")
    return data


def merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Return ``base`` with ``override`` merged over it, mappings key by key."""
    merged = dict(base)
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(current, Mapping) and isinstance(value, Mapping):
            merged[key] = merge(current, value)
        else:
            merged[key] = value
    return merged


def _shipped_public() -> dict[str, Any]:
    """Return the shipped map without its private pool."""
    shipped = _parse(_SHIPPED.read_text(encoding="utf-8"), _SHIPPED.name)
    return {key: value for key, value in shipped.items() if key != "private"}


def load(
    org_text: str, override_text: str = "", pool: str = "private"
) -> tuple[dict[str, Any], bool]:
    """Parse the org map and the repo override, and merge them.

    Args:
        org_text: ``HYPERCI_RUNNERS``, JSON.
        override_text: ``HYPERCI_RUNNERS_OVERRIDE``, empty when unset.
        pool: The run's pool. ``public`` takes the shipped labels when the org
            map is unset.

    Returns:
        The merged map, and whether the override sets ``allow_paid``.

    Raises:
        RunnerMapError: If a private run's org map is unset, or either text is
            unreadable.

    """
    if org_text.strip():
        runner_map = _parse(org_text, MAP_VARIABLE)
    elif pool == "public":
        runner_map = _shipped_public()
    else:
        raise RunnerMapError(
            f"{MAP_VARIABLE} is not set, so a private run has no runner labels"
        )
    runner_map.pop("allow_paid", None)
    if not override_text.strip():
        return runner_map, False
    override = _parse(override_text, OVERRIDE_VARIABLE)
    allow_paid = override.pop("allow_paid", False) is True
    return merge(runner_map, override), allow_paid


def size_for(runner_map: Mapping[str, Any], language: str, job: str) -> str:
    """Return the size a job takes: ``jobs.<language>.<job>``, else ``jobs.default``.

    Raises:
        RunnerMapError: If neither names a size.

    """
    jobs = runner_map.get("jobs")
    if not isinstance(jobs, Mapping):
        raise RunnerMapError(f"{MAP_VARIABLE} has no jobs mapping")
    per_language = jobs.get(language)
    size = per_language.get(job) if isinstance(per_language, Mapping) else None
    size = size or jobs.get("default")
    if not isinstance(size, str) or not size.strip():
        raise RunnerMapError(
            f"jobs.{language}.{job} and jobs.default give {size!r}, not a size name"
        )
    return size.strip()


def label(runner_map: Mapping[str, Any], pool: str, platform: str, size: str) -> str:
    """Return ``<pool>.<platform>.<size>``.

    Raises:
        RunnerMapError: If the entry is missing or empty.

    """
    platforms = runner_map.get(pool)
    sizes = platforms.get(platform) if isinstance(platforms, Mapping) else None
    value = sizes.get(size) if isinstance(sizes, Mapping) else None
    if not isinstance(value, str) or not value.strip():
        raise RunnerMapError(f"{MAP_VARIABLE} has no {pool}.{platform}.{size}")
    return value.strip()


def resolve(
    runner_map: Mapping[str, Any],
    pool: str,
    language: str,
    os_targets: tuple[str, ...] = (),
) -> dict[str, str]:
    """Return the label for every job key of one language's run.

    Args:
        runner_map: The merged map.
        pool: ``private`` or ``public``.
        language: The workflow's key under ``jobs``.
        os_targets: Rust targets built outside Linux. Each adds its platform
            key, at the ``build`` job's size.

    Returns:
        Job key to label: each key of JOB_PLATFORMS, and a platform key per
        OS target.

    Raises:
        RunnerMapError: If the pool is unknown or an entry is missing.

    """
    if pool not in POOLS:
        raise RunnerMapError(f"pool must be one of {', '.join(POOLS)}, not {pool!r}")
    resolved = {
        job: label(runner_map, pool, platform, size_for(runner_map, language, job))
        for job, platform in JOB_PLATFORMS.items()
    }
    build_size = size_for(runner_map, language, "build")
    for target in os_targets:
        platform = TARGET_PLATFORMS[target]
        resolved[platform] = label(runner_map, pool, platform, build_size)
    return resolved


def paid_labels(labels: Mapping[str, str]) -> list[str]:
    """Return each ``<job>=<label>`` of one run's labels that GitHub hosts and bills."""
    return [
        f"{job}={label}"
        for job, label in labels.items()
        if _GITHUB_HOSTED.match(label.strip())
    ]


def paid_entries(runner_map: Mapping[str, Any]) -> list[str]:
    """Return each ``<pool>.<platform>.<size>`` outside ``public`` on a GitHub label.

    Every entry is checked, not one run's jobs, because a workflow may read any
    entry of the map directly.
    """
    paid = []
    for pool, platforms in runner_map.items():
        if pool in ("public", "jobs") or not isinstance(platforms, Mapping):
            continue
        for platform, sizes in platforms.items():
            if not isinstance(sizes, Mapping):
                continue
            for size, value in sizes.items():
                if isinstance(value, str) and _GITHUB_HOSTED.match(value.strip()):
                    paid.append(f"{pool}.{platform}.{size}")
    return paid
