# Project:   HyperI CI
# File:      src/hyperi_ci/languages/typescript/_common.py
# Purpose:   Shared TypeScript/Node utilities
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Shared utilities for TypeScript language handlers."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from hyperi_ci.common import info, run_cmd, warn
from hyperi_ci.versions import tool_npm, tool_version

# turbo holds each task's output until the task ends when it detects CI, so a
# cancelled or hung task leaves nothing in the log (issue #265).
_STREAM_OUTPUT_ENV = {"TURBO_LOG_ORDER": "stream"}

# npm links these last, so all three present means the package is whole.
_COREPACK_SHIMS = ("corepack", "pnpm", "yarn")

# Bounds a hung npm registry.
_NPM_TIMEOUT = 600


def package_script_env() -> dict[str, str]:
    """Return the variables to add when running a package script.

    A value the project already exported wins, so a repo that wants turbo's
    grouped output keeps it.

    Returns:
        Environment overlay for the package-script subprocess.

    """
    return {k: v for k, v in _STREAM_OUTPUT_ENV.items() if k not in os.environ}


def _run_corepack_enable(*args: str) -> subprocess.CompletedProcess[str]:
    """Run ``corepack enable`` with ``args``, capturing its output."""
    return run_cmd(["corepack", "enable", *args], check=False, capture=True)


def _npm_install_corepack(prefix: Path, package: str) -> str | None:
    """Install ``package`` under the npm ``prefix``, returning what went wrong."""
    npm = shutil.which("npm")
    if npm is None:
        return "npm is not on PATH"
    install = [npm, "install", "--global", "--prefix", str(prefix)]
    try:
        prefix.mkdir(parents=True, exist_ok=True)
        # Run from the prefix: a project's .npmrc must not choose the registry.
        cp = run_cmd(
            [*install, "--ignore-scripts", "--no-audit", "--no-fund", package],
            check=False,
            capture=True,
            cwd=prefix,
            timeout=_NPM_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if cp.returncode != 0:
        return (cp.stderr or cp.stdout or "").strip() or f"exit {cp.returncode}"
    return None


def _install_corepack() -> bool:
    """Put the versions.yaml Corepack on PATH, installing it on first use.

    Node ships no Corepack from version 25. The npm package carries the yarn and
    pnpm shims itself, so it needs no ``corepack enable``. Each version has its
    own directory, so a new pin never lands on an older one's files.

    Returns:
        True if its shims are on PATH.

    """
    version = tool_version("corepack")
    prefix = Path.home() / ".corepack" / version
    shims = prefix / "bin"

    def installed() -> bool:
        return all((shims / name).exists() for name in _COREPACK_SHIMS)

    if not installed():
        package = f"{tool_npm('corepack')}@{version}"
        info(f"  this Node has no corepack -- installing {package}")
        problem = _npm_install_corepack(prefix, package)
        if problem or not installed():
            warn(f"could not install {package}: {problem or f'no shims in {shims}'}")
            return False
    os.environ["PATH"] = str(shims) + os.pathsep + os.environ.get("PATH", "")
    return True


def _corepack_enable() -> bool:
    """Enable Corepack, into ``~/.corepack/bin`` when Node's bin is read-only.

    Corepack writes its shims beside its own binary, which a runner image often
    installs root-owned, so a read-only directory goes straight to the user
    directory. That directory is added to PATH. A Node without Corepack gets the
    pinned one.

    Returns:
        True if corepack was enabled successfully.

    """
    corepack = shutil.which("corepack")
    if not corepack:
        return _install_corepack()

    node_bin = Path(corepack).parent
    if os.access(node_bin, os.W_OK):
        cp = _run_corepack_enable()
        if cp.returncode == 0:
            info("  corepack enabled")
            return True
        stderr = cp.stderr.strip() if cp.stderr else "unknown error"
        warn(f"corepack enable failed ({stderr}) -- retrying with user directory")
    else:
        info(f"  {node_bin} is read-only -- enabling corepack in the user directory")

    user_dir = Path.home() / ".corepack" / "bin"
    user_dir.mkdir(parents=True, exist_ok=True)
    cp = _run_corepack_enable("--install-directory", str(user_dir))
    if cp.returncode == 0:
        os.environ["PATH"] = str(user_dir) + os.pathsep + os.environ.get("PATH", "")
        info(f"  corepack enabled (install-directory={user_dir})")
        return True

    warn("corepack enable failed with user directory too")
    return False


def read_package_json(project_dir: Path | None = None) -> dict[str, object]:
    """Return package.json as a dict, empty when it is missing or not a JSON object.

    Args:
        project_dir: Project root. Defaults to cwd.

    Returns:
        The parsed manifest, or an empty dict.

    """
    pkg = (project_dir or Path.cwd()) / "package.json"
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def package_scripts(project_dir: Path | None = None) -> dict[str, object]:
    """Return package.json's ``scripts`` table, empty when there is none."""
    scripts = read_package_json(project_dir).get("scripts")
    return scripts if isinstance(scripts, dict) else {}


def pinned_package_manager(project_dir: Path | None = None) -> str | None:
    """Return the package manager pinned by package.json, or None.

    The ``packageManager`` field is Corepack's contract: when present, only a
    Corepack shim honours the pinned version.

    Args:
        project_dir: Project root. Defaults to cwd.

    Returns:
        One of pnpm/yarn/npm, or None when nothing valid is pinned.

    """
    pm_raw = read_package_json(project_dir).get("packageManager")
    if isinstance(pm_raw, str) and pm_raw:
        name = pm_raw.split("@")[0].strip().lower()
        if name in ("pnpm", "yarn", "npm"):
            return name
    return None


def ensure_pm_available(pm: str, project_dir: Path | None = None) -> bool:
    """Ensure a package manager usable by THIS project is on PATH.

    A ``packageManager`` pin makes a bare global binary of the same name refuse
    to run the project ("the current global version of Yarn is 1.22.22"), so a
    pinned project resolves its PM through Corepack. Any PATH binary serves an
    unpinned one, and npm is always Node's own, as Corepack enables no npm shim.

    Args:
        pm: Package manager name (npm, yarn, pnpm).
        project_dir: Project root, used to read the packageManager pin.

    Returns:
        True if a usable PM is available, False if all attempts failed.

    """
    pinned = pinned_package_manager(project_dir) == pm
    if pm == "npm":
        return True
    if not pinned and shutil.which(pm):
        return True

    # A corepack bin dir from an earlier step already holds pin-safe shims.
    user_dir = Path.home() / ".corepack" / "bin"
    if user_dir.is_dir():
        os.environ["PATH"] = str(user_dir) + os.pathsep + os.environ.get("PATH", "")
        found = shutil.which(pm)
        if found and (not pinned or Path(found).is_relative_to(user_dir)):
            info(f"  {pm} found in {user_dir}")
            return True

    if _corepack_enable():
        return True

    # Without Corepack a global binary is still tried, so a pin mismatch fails
    # the install loudly.
    return shutil.which(pm) is not None


def detect_package_manager(project_dir: Path | None = None) -> str:
    """Detect the package manager from the ``packageManager`` pin, lock file, else npm.

    Args:
        project_dir: Project root. Defaults to cwd.

    Returns:
        One of: pnpm, yarn, npm

    """
    root = project_dir or Path.cwd()

    pinned = pinned_package_manager(root)
    if pinned:
        return pinned

    if (root / "pnpm-lock.yaml").exists():
        return "pnpm"
    if (root / "yarn.lock").exists():
        return "yarn"

    return "npm"


def detect_yarn_version(project_dir: Path | None = None) -> int:
    """Detect whether the project uses Yarn Classic (1) or Yarn Berry (2+).

    Reads the packageManager pin, else runs ``yarn --version``.

    Args:
        project_dir: Project root. Defaults to cwd.

    Returns:
        Major version number (1 or 2+).

    """
    root = project_dir or Path.cwd()

    pm_raw = read_package_json(root).get("packageManager")
    if isinstance(pm_raw, str) and pm_raw.startswith("yarn@"):
        try:
            return int(pm_raw.split("@")[1].split(".")[0])
        except ValueError:
            pass

    try:
        result = run_cmd(["yarn", "--version"], check=False, capture=True, cwd=root)
        if result.returncode == 0:
            return int(result.stdout.strip().split(".")[0])
    except (FileNotFoundError, ValueError, IndexError):
        pass

    return 1


def yarn_frozen_flag(project_dir: Path | None = None) -> str:
    """Return ``--immutable`` for Yarn 2+, else ``--frozen-lockfile``.

    Args:
        project_dir: Project root. Defaults to cwd.

    Returns:
        The CLI flag.

    """
    return (
        "--immutable" if detect_yarn_version(project_dir) >= 2 else "--frozen-lockfile"
    )
