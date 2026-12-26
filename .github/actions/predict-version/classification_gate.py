#!/usr/bin/env python3
# Project:   HyperI CI
# File:      .github/actions/predict-version/classification_gate.py
# Purpose:   Refuse a publish the repo's classification or config forbids
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Exit 1 when the repo's own settings forbid publishing, 3 on a contributor's fork.

The gate step runs this before it writes ``will-publish=true``, so a refusal
fails Plan and nothing is tagged, pushed or uploaded. The decision lives in
``src/hyperi_ci/classification.py``, loaded by path like ``fork_version.py``.

``release.enabled: false`` refuses a run that asks for a release, because the
tag and the container push read no such switch of their own.

``REPO_FORK`` carries ``github.event.repository.fork``. A fork that doesn't
declare ``classification: fork`` is a contributor's copy. Syncing it can push a
release commit, so exit 3 tells the gate to test it and release nothing.

``REPO_PRIVATE`` carries ``github.event.repository.private``. Any ``v*`` tag
in the checkout counts as a prior release. A misspelt
classification refuses, because the publish would otherwise go ahead on a
marker nobody can read. Any other failure warns and lets the publish run.
"""

# KEEP: runs on the runner's python3, which may predate the 3.14 floor (#184).
from __future__ import annotations

import os
import subprocess
import sys
import types
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[3] / "src" / "hyperi_ci"

_TITLE = "classification"

VALIDATE_ONLY = 3


def _load_package() -> None:
    # hyperi_ci/__init__ reads installed package metadata, which is absent here.
    if "hyperi_ci" not in sys.modules:
        package = types.ModuleType("hyperi_ci")
        package.__path__ = [str(_PACKAGE)]
        sys.modules["hyperi_ci"] = package


def _released(workspace: Path) -> bool:
    # Plan checks out with fetch-depth 0, so every tag is present.
    listing = subprocess.run(
        ["git", "-C", str(workspace), "tag", "--list", "v*"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return bool(listing.stdout.strip())


def _releases_off(workspace: Path) -> int:
    try:
        from hyperi_ci.project_config import releases_off

        source = releases_off(workspace)
    except Exception as exc:
        print(f"::warning title=release.enabled::could not be read ({exc})")
        return 0
    if not source:
        return 0
    print(
        f"::error title=release.enabled::{source} sets release.enabled (or the older "
        "publish.enabled) to false, and this run asks for a release. Nothing is "
        "tagged or published. Remove the setting to release this repo."
    )
    return 1


def run() -> int:
    """Check the declared classification and say whether this run may publish."""
    workspace = Path(os.environ.get("GITHUB_WORKSPACE") or ".") / os.environ.get(
        "PROJECT_SUBDIR", ""
    )
    private = os.environ.get("REPO_PRIVATE", "") == "true"
    fork = os.environ.get("REPO_FORK", "") == "true"
    try:
        _load_package()
        from hyperi_ci.classification import publish_refusal, resolve_checkout

        resolution, unreadable = resolve_checkout(workspace)
    except ValueError as exc:
        print(f"::error title={_TITLE}::{exc} Nothing is tagged or published.")
        return 1
    except Exception as exc:
        print(
            f"::warning title={_TITLE}::classification check failed ({exc}) -- "
            f"{'releasing nothing, as a fork' if fork else 'publishing as undeclared'}"
        )
        return VALIDATE_ONLY if fork else 0

    if unreadable:
        print(
            f"::warning title={_TITLE}::{unreadable}, so a classification declared there is not seen"
        )
    if fork and resolution.value != "fork":
        print(
            f"::notice title={_TITLE}::This repo is a fork, so the run tests and "
            "releases nothing. A fork that ships its own releases declares "
            "`classification: fork` in .hyperi-ci.yaml."
        )
        return VALIDATE_ONLY
    refusal = publish_refusal(resolution, private, _released(workspace))
    if refusal:
        print(
            f"::error title={_TITLE}::{refusal}. Nothing is tagged or published. "
            "Change the declaration in .hyperi-ci.yaml or .hyperi-classification "
            "if this repo should publish."
        )
        return 1
    return _releases_off(workspace)


if __name__ == "__main__":
    sys.exit(run())
