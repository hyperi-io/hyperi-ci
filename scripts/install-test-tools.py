#!/usr/bin/env python3
# Project:   HyperI CI
# File:      scripts/install-test-tools.py
# Purpose:   Put the real-binary unit tests' tools on PATH
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Install the tools hyperi-ci's own real-binary tests need on a CI runner.

Uses the quality stage's own pinned installer, so the tests run the exact
binaries the stage would. A directory it installed into is appended to
``$GITHUB_PATH`` for the steps after this one; a copy already on PATH is left
where it is, so the order of PATH for those steps does not change. macOS gets
helm alone, because the other pinned assets are Linux builds.

Usage:  uv run --no-sources python scripts/install-test-tools.py
Exit 1 when lychee, or helm on macOS, fails to install. Any other failed install is a warning
and that tool's real-binary tests skip.
"""

import os
import sys
from pathlib import Path

from hyperi_ci.common import error, info, warn
from hyperi_ci.native_tools import ci_binary, install_os_release, install_root
from hyperi_ci.versions import tool_version

# Tools whose absence only skips their real-binary tests.
OPTIONAL = frozenset({"alint", "kubeconform", "kube-linter", "tofu"})


def _macos_helm() -> str | None:
    """Install the pinned helm on macOS and return its path, None on failure."""
    binary = install_os_release("helm", install_root() / "helm" / tool_version("helm"))
    return str(binary) if binary else None


def main() -> int:
    """Install every tool. Returns an exit code."""
    cache = install_root().resolve()
    bin_dirs: list[str] = []
    macos = sys.platform == "darwin"
    for name in ("helm",) if macos else ("lychee", *sorted(OPTIONAL)):
        exe = _macos_helm() if macos else ci_binary(name)
        if exe is None and name in OPTIONAL:
            warn(f"::warning::{name} install failed, so its real-binary tests skip")
            continue
        if exe is None:
            error(f"{name} install failed")
            return 1
        info(f"{name} installed: {exe}")
        bin_dir = Path(exe).parent
        if bin_dir.resolve().is_relative_to(cache):
            bin_dirs.append(str(bin_dir))

    github_path = os.environ.get("GITHUB_PATH")
    if github_path and bin_dirs:
        with open(github_path, "a", encoding="utf-8", newline="\n") as fh:
            fh.writelines(f"{d}\n" for d in bin_dirs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
