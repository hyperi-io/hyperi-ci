#!/usr/bin/env python3
# Project:   HyperI CI
# File:      .github/actions/predict-version/crate_shape.py
# Purpose:   Write whether a release of this Rust repo builds plain to the step outputs
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Write ``plain-release=true`` when a release of this Rust repo runs no PGO.

That is a repo with no binary and no maturin binding, or with no PGO workload.
rust-ci.yml builds it with one plain leg per arch, never the PGO and BOLT jobs. The reading lives in ``src/hyperi_ci/crate_shape.py``, loaded out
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


def _write(plain: bool) -> None:
    line = f"plain-release={'true' if plain else 'false'}\n"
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
        from hyperi_ci.crate_shape import plain_release_reason

        reason = plain_release_reason(workspace)
    except Exception as exc:
        _write(False)
        print(
            f"::warning title=crate shape::could not read the crate ({exc}) -- "
            "a release keeps the PGO and BOLT jobs"
        )
        return 0
    _write(bool(reason))
    if reason:
        print(
            f"::notice title=crate shape::{reason} -- a release builds plain, "
            "one leg per arch"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
