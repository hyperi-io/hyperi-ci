#!/usr/bin/env python3
# Project:   HyperI CI
# File:      .github/actions/predict-version/runner_labels.py
# Purpose:   Write every job's runner label, read from the org runner map
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Write ``runners``, ``os-build-matrix`` and ``os-test-include``.

``runners`` is a JSON object of job key to label, which every later job reads
with ``fromJSON``. The labels come from ``HYPERCI_RUNNERS`` merged with the
repo's ``HYPERCI_RUNNERS_OVERRIDE`` (``src/hyperi_ci/runner_map.py``). A free
run takes the ``public`` pool, every other run the ``private`` one.

The step fails when the map is unusable. On a private repo without the
override's ``allow_paid`` it also fails on a free run, and on a GitHub-hosted
label anywhere in the ``private`` pool.

Env: ``REPO_PRIVATE``, ``RUNNERS``, ``RUNNERS_OVERRIDE``, ``RUNNER_MODE`` (the resolved mode),
``RUNNER_LANGUAGE``, ``OS_TARGETS`` (space-separated) and ``IGNORED_INPUTS``
(the runner inputs a caller set, which the map replaces).
"""

# KEEP: runs on the runner's python3, which may predate the 3.14 floor (#184).
from __future__ import annotations

import json
import os
import sys
import types
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[3] / "src" / "hyperi_ci"


def _load_package() -> None:
    # hyperi_ci/__init__ reads installed package metadata, which is absent here.
    if "hyperi_ci" not in sys.modules:
        package = types.ModuleType("hyperi_ci")
        package.__path__ = [str(_PACKAGE)]
        sys.modules["hyperi_ci"] = package


def run() -> int:
    """Resolve the labels and write the outputs."""
    _load_package()
    from hyperi_ci.build_targets import os_legs, os_test_runners
    from hyperi_ci.runner_map import (
        OVERRIDE_VARIABLE,
        RunnerMapError,
        load,
        paid_entries,
        resolve,
    )

    pool = "public" if os.environ.get("RUNNER_MODE") == "free" else "private"
    os_targets = tuple(os.environ.get("OS_TARGETS", "").split())
    try:
        runner_map, allow_paid = load(
            os.environ.get("RUNNERS", ""), os.environ.get("RUNNERS_OVERRIDE", "")
        )
        labels = resolve(
            runner_map, pool, os.environ.get("RUNNER_LANGUAGE", ""), os_targets
        )
    except RunnerMapError as exc:
        print(f"::error title=runner map::{exc}")
        return 1

    legs = os_legs(os_targets, labels)
    test_include = [{"os": runner} for runner in os_test_runners(legs)]
    lines = (
        f"runners={json.dumps(labels)}\n"
        f"os-build-matrix={json.dumps({'include': legs})}\n"
        f"os-test-include={json.dumps(test_include)}\n"
    )
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(lines)
    else:
        sys.stdout.write(lines)

    ignored = os.environ.get("IGNORED_INPUTS", "").split()
    if ignored:
        print(
            f"::warning title=runner inputs ignored::{' '.join(ignored)} no longer "
            f"choose a runner. Set {OVERRIDE_VARIABLE} on the repo, or drop them"
        )
    if os.environ.get("REPO_PRIVATE") == "true" and not allow_paid:
        if pool == "public":
            print(
                "::error title=GitHub-hosted runner on a private repo::runner-mode "
                "free takes GitHub's runners, which bill a private repo. Drop it, "
                f"or set allow_paid in {OVERRIDE_VARIABLE}"
            )
            return 1
        paid = paid_entries(runner_map)
        if paid:
            print(
                "::error title=GitHub-hosted runner on a private repo::GitHub bills "
                f"{', '.join(paid)} on a private repo. Map them to ARC or Namespace "
                f"labels, or set allow_paid in {OVERRIDE_VARIABLE}"
            )
            return 1
    print(f"::notice title=runners ({pool})::{json.dumps(labels)}")
    return 0


if __name__ == "__main__":
    sys.exit(run())
