# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/gungraun.py
# Purpose:   Install the gungraun-runner that matches a workspace's gungraun library
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Install the gungraun-runner a workspace's resolved gungraun version needs.

gungraun's benchmark harness refuses a runner of any other version. The
version comes from ``cargo metadata`` after resolution, never a committed
Cargo.lock, because a library commits none. Each version installs under its
own root in ``$CARGO_HOME``, so a second run of the same version installs
nothing, and ``GUNGRAUN_RUNNER`` points the harness at it.
"""

import json
import os
import shutil
from pathlib import Path

from hyperi_ci.common import error, export_env, info, run_cmd, success

LIBRARY = "gungraun"
RUNNER = "gungraun-runner"
RUNNER_ENV = "GUNGRAUN_RUNNER"


def resolved_versions(project_dir: Path) -> set[str] | None:
    """Return the gungraun versions the workspace resolves, None when cargo fails."""
    result = run_cmd(
        ["cargo", "metadata", "--format-version=1"],
        check=False,
        capture=True,
        cwd=project_dir,
    )
    if result.returncode != 0:
        return None
    metadata = json.loads(result.stdout or "{}")
    return {
        str(package["version"])
        for package in metadata.get("packages", [])
        if package.get("name") == LIBRARY
    }


def runner_path(version: str) -> Path:
    """Return where gungraun-runner ``version`` installs."""
    cargo_home = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")
    return cargo_home / RUNNER / version / "bin" / RUNNER


def installed_version(binary: Path) -> str | None:
    """Return the version ``binary --version`` reports, None when it can't run."""
    if not binary.is_file():
        return None
    result = run_cmd([str(binary), "--version"], check=False, capture=True)
    if result.returncode != 0:
        return None
    words = (result.stdout or "").split()
    return words[-1] if words else None


def install_runner(project_dir: Path, *, copy_to: Path | None = None) -> int:
    """Install the matching gungraun-runner and export ``GUNGRAUN_RUNNER``.

    Args:
        project_dir: The Rust workspace whose gungraun version decides.
        copy_to: Also copy the runner into this directory, beside a bench binary.

    Returns:
        0 when the runner matches or the workspace has no gungraun, else 1.

    """
    versions = resolved_versions(project_dir)
    if versions is None:
        error(f"  {RUNNER}: cargo metadata failed in {project_dir}")
        return 1
    if not versions:
        info(f"  {RUNNER}: the workspace does not depend on {LIBRARY}, nothing to do")
        return 0
    if len(versions) > 1:
        error(
            f"  {RUNNER}: the workspace resolves several {LIBRARY} versions: "
            f"{', '.join(sorted(versions))}. One runner can serve only one."
        )
        return 1
    version = versions.pop()
    binary = runner_path(version)
    if installed_version(binary) != version:
        info(f"  {RUNNER}: installing {version} to {binary.parent.parent}")
        root = str(binary.parent.parent)
        install = [
            "cargo",
            "install",
            RUNNER,
            "--version",
            version,
            "--locked",
            "--root",
            root,
        ]
        # From $HOME, so the workspace's rust-toolchain file does not pick the toolchain.
        result = run_cmd(install, check=False, capture=True, cwd=Path.home())
        if result.returncode != 0 or installed_version(binary) != version:
            error(f"  {RUNNER}: cargo install of {version} failed")
            if result.stderr:
                info(result.stderr)
            return 1
    export_env({RUNNER_ENV: str(binary)})
    if copy_to is not None:
        copy_to.mkdir(parents=True, exist_ok=True)
        shutil.copy2(binary, copy_to / RUNNER)
    success(f"  {RUNNER}: {version} at {binary} ({RUNNER_ENV} set)")
    return 0
