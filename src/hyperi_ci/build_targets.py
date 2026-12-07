# Project:   HyperI CI
# File:      src/hyperi_ci/build_targets.py
# Purpose:   The Rust targets a project declares, read in the plan job
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""The Rust targets a project lists under ``build.rust.targets``.

The Rust Plan builds its matrix from these, so a project whose release build
does not fit the arm64 runner still releases amd64 (issue #127). An empty list
means every target.

Stdlib-only, importing nothing heavier than :mod:`hyperi_ci.project_config`,
because the predict-version composite loads it by path where hyperi-ci is not
installed.
"""

# KEEP on a 3.14 floor, where this import is otherwise wrong (issue #184).
# GitHub runs the composite's scripts before any install, on whatever python3
# the runner has, which may predate our floor.
# predict-version loads this file by path on the runner's python3, which may predate 3.14.
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from hyperi_ci.project_config import read_project_config

#: Where the list lives in the project config.
TARGETS_KEY = "build.rust.targets"

#: What an empty list builds in CI.
DEFAULT_CI_TRIPLES = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu")

#: Every target CI builds, as (os, arch). The pair names the shipped binary.
TARGET_OS_ARCH = {
    "x86_64-unknown-linux-gnu": ("linux", "amd64"),
    "aarch64-unknown-linux-gnu": ("linux", "arm64"),
    "x86_64-pc-windows-msvc": ("windows", "amd64"),
    "x86_64-apple-darwin": ("darwin", "amd64"),
    "aarch64-apple-darwin": ("darwin", "arm64"),
}

#: The GitHub-hosted runner for each target outside Linux, used when its
#: variable in RUNNER_VARIABLES is unset. Free on a public repo only.
HOSTED_RUNNERS = {
    "x86_64-pc-windows-msvc": "windows-2025",
    "x86_64-apple-darwin": "macos-26-intel",
    "aarch64-apple-darwin": "macos-26",
}

#: The repo or org variable that moves each target's leg off GitHub-hosted.
RUNNER_VARIABLES = {
    "x86_64-pc-windows-msvc": "GH_RUNNER_WINDOWS",
    "x86_64-apple-darwin": "GH_RUNNER_MACOS_INTEL",
    "aarch64-apple-darwin": "GH_RUNNER_MACOS",
}

# GitHub-hosted Windows and macOS labels, billed per minute on a private repo.
_HOSTED_LABEL = re.compile(r"^(windows|macos)-(latest|\d+)")


def os_legs(
    targets: Sequence[str], runners: Mapping[str, str] | None = None
) -> list[dict[str, str]]:
    """Return one build leg per listed target outside Linux, in listed order.

    Args:
        targets: The declared ``build.rust.targets``.
        runners: Runner label per target, read from RUNNER_VARIABLES. A blank
            or missing one keeps the GitHub-hosted default.

    Returns:
        Matrix entries carrying ``target``, ``runner`` and ``os_arch``.

    """
    chosen = runners or {}
    legs: list[dict[str, str]] = []
    for target in dict.fromkeys(targets):
        if target not in HOSTED_RUNNERS:
            continue
        runner = chosen.get(target, "").strip() or HOSTED_RUNNERS[target]
        os_name, arch = TARGET_OS_ARCH[target]
        legs.append(
            {"target": target, "runner": runner, "os_arch": f"{os_name}-{arch}"}
        )
    return legs


def os_test_runners(legs: Sequence[dict[str, str]]) -> list[str]:
    """Return each runner the Windows and macOS Test legs use, once, in leg order."""
    return list(dict.fromkeys(leg["runner"] for leg in legs))


def hosted_legs(legs: Sequence[dict[str, str]]) -> list[str]:
    """Return the variable to set for each leg still on a GitHub-hosted label.

    A private repo is billed for these, so its Plan fails on any of them.
    """
    return [
        RUNNER_VARIABLES[leg["target"]]
        for leg in legs
        if _HOSTED_LABEL.match(leg["runner"])
    ]


def unbuilt_targets(targets: Sequence[str]) -> list[str]:
    """Return the listed targets CI has no leg for."""
    return [target for target in targets if target not in TARGET_OS_ARCH]


def declared_targets(config: dict[str, Any]) -> list[str]:
    """Return ``build.rust.targets`` from a parsed config.

    Args:
        config: The parsed project config.

    Returns:
        The listed targets, empty when none are listed.

    Raises:
        ValueError: If the key holds something other than a list of strings.

    """
    build = config.get("build")
    rust = build.get("rust") if isinstance(build, dict) else None
    targets = rust.get("targets") if isinstance(rust, dict) else None
    if targets is None:
        return []
    if not isinstance(targets, list) or not all(
        isinstance(target, str) for target in targets
    ):
        raise ValueError(
            f"{TARGETS_KEY} must be a list of target triples, not {targets!r}"
        )
    return [target.strip() for target in targets if target.strip()]


def ci_targets(config: dict[str, Any]) -> tuple[str, ...]:
    """Return the targets CI builds: the declared list, else the default pair.

    An unreadable list falls back to the default pair too, and the Plan job
    reports it.
    """
    try:
        return tuple(declared_targets(config)) or DEFAULT_CI_TRIPLES
    except ValueError:
        return DEFAULT_CI_TRIPLES


def read_rust_targets(root: Path) -> tuple[list[str], str]:
    """Read the targets the project lists.

    Args:
        root: The checkout root.

    Returns:
        The targets (empty meaning every target), and why the list could not
        be read, else empty. An unreadable list returns no targets.

    """
    project = read_project_config(root)
    if project.data is None:
        return [], project.unreadable
    try:
        return declared_targets(project.data), ""
    except ValueError as exc:
        return [], f"{project.name}: {exc}"
