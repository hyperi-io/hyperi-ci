#!/usr/bin/env python3
# Project:   HyperI CI
# File:      .github/actions/predict-version/crate_shape.py
# Purpose:   Write whether this Rust repo ships source alone to the step outputs
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Write ``crate-only=true`` when the repo ships no binary and no maturin binding.

rust-ci.yml builds such a repo with one plain leg per arch, never the PGO and
BOLT jobs. The reading lives in ``src/hyperi_ci/crate_shape.py``, loaded out
of the action's own checkout by path, because hyperi-ci is not installed in
the caller's job.

Writes ``false`` on ANY failure: that keeps the phased build, which costs
runners but never loses an optimisation.
"""

# KEEP: runs on the runner's python3, which may predate the 3.14 floor (#184).
from __future__ import annotations

import os
import sys
import types
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[3] / "src" / "hyperi_ci"


def _write(crate_only: bool) -> None:
    line = f"crate-only={'true' if crate_only else 'false'}\n"
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)
    else:
        sys.stdout.write(line)


def main() -> int:
    """Read the repo and write the output. Never fails the step."""
    workspace = Path(os.environ.get("GITHUB_WORKSPACE") or ".") / os.environ.get(
        "PROJECT_SUBDIR", ""
    )
    try:
        if "hyperi_ci" not in sys.modules:
            package = types.ModuleType("hyperi_ci")
            package.__path__ = [str(_PACKAGE)]
            sys.modules["hyperi_ci"] = package
        from hyperi_ci.crate_shape import crate_only

        found = crate_only(workspace)
    except Exception as exc:
        _write(False)
        print(
            f"::warning title=crate shape::could not read the crate ({exc}) -- "
            "a release keeps the PGO and BOLT jobs"
        )
        return 0
    _write(found)
    if found:
        print(
            "::notice title=crate shape::no bin target and no maturin binding -- "
            "a release builds plain, one leg per arch"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
