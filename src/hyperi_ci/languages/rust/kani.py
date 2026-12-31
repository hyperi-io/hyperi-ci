# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/kani.py
# Purpose:   Run Kani proof harnesses with the pinned verifier
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Kani stage: prove a Rust repo's ``#[kani::proof]`` harnesses.

The driver comes from ``cargo install --locked kani-verifier`` at the
versions.yaml pin. Its verifier bundle is downloaded and checked against the
pinned sha256 before ``cargo kani setup --use-local-bundle`` unpacks it, so
setup never fetches anything unchecked. The mode is
``quality.rust.kani``.

``HYPERCI_KANI_COMPILE_ONLY`` compiles the harnesses and proves nothing, which
the workflow sets on a pull request and in a merge queue.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

from hyperi_ci.ci_env import machine_arch
from hyperi_ci.common import env_true, error, info, run_cmd, success, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.crate_shape import kani_in_tests, uses_kani
from hyperi_ci.languages.quality_common import resolve_tool_mode
from hyperi_ci.languages.rust._manifest import is_workspace, kani_flags
from hyperi_ci.native_tools import fetch_verified
from hyperi_ci.tools import matches_pin
from hyperi_ci.versions import tool_sha256, tool_version

_TOOL = "kani-verifier"
_COMPILE_ONLY = "HYPERCI_KANI_COMPILE_ONLY"
_TRIPLES = {"amd64": "x86_64-unknown-linux-gnu", "arm64": "aarch64-unknown-linux-gnu"}


def _cargo_kani_version() -> str | None:
    """What ``cargo kani --version`` prints, or None when cargo cannot run it."""
    try:
        result = run_cmd(
            ["cargo", "kani", "--version"], check=False, capture=True, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return (result.stdout or "").strip() or None


def _install_driver(pinned: str) -> bool:
    """Install the pinned cargo-kani driver unless it already answers."""
    found = _cargo_kani_version()
    if found and matches_pin(pinned, found):
        return True
    info(f"  cargo-kani {found or 'not found'}, pinned {pinned} -- installing")
    install = ["cargo", "install", "--locked", _TOOL, "--version", pinned]
    # From $HOME, so the project's rust-toolchain file does not pick the toolchain.
    result = run_cmd(install, check=False, cwd=Path.home())
    if result.returncode != 0:
        error(f"  failed to install {_TOOL} {pinned}")
        return False
    return True


def _setup_bundle(pinned: str) -> bool:
    """Fetch the pinned verifier bundle, check its sha256 and hand it to setup."""
    arch = machine_arch() if sys.platform == "linux" else None
    triple = _TRIPLES.get(arch or "")
    if arch is None or triple is None:
        error(f"  Kani ships no Linux bundle for {arch or 'this CPU'}")
        return False
    asset = f"kani-{pinned}-{triple}.tar.gz"
    url = f"https://github.com/model-checking/kani/releases/download/kani-{pinned}/{asset}"
    expected = tool_sha256(_TOOL, arch).strip().lower()
    with tempfile.TemporaryDirectory() as scratch:
        bundle = Path(scratch) / asset
        if not fetch_verified(_TOOL, url, expected, bundle):
            return False
        result = run_cmd(
            ["cargo", "kani", "setup", "--use-local-bundle", str(bundle)],
            check=False,
            cwd=Path.home(),
        )
    if result.returncode != 0:
        error("  cargo kani setup failed")
        return False
    return True


def run(config: CIConfig, extra_env: dict[str, str] | None = None) -> int:
    """Prove the repo's Kani harnesses, or only compile them.

    Args:
        config: Merged CI configuration.
        extra_env: Unused, for the stage handler signature.

    Returns:
        Exit code (0 = success, or a failure under ``warn``).

    """
    mode = resolve_tool_mode("kani", config, language="rust")
    if mode == "disabled":
        info("Kani: disabled (quality.rust.kani)")
        return 0
    if not uses_kani(Path.cwd()):
        info("Kani: no proof harnesses, nothing to prove")
        return 0

    pinned = tool_version(_TOOL)
    if not _install_driver(pinned) or not _setup_bundle(pinned):
        return 1

    cmd = ["cargo", "kani"]
    # cargo kani exits 0 over a harness it skipped, so name every place one can
    # be: a crate outside `default-members`, and a crate's `tests/`. Kani puts the
    # manifest's own flags on the same command, and refuses `--package` beside
    # `--workspace` or a flag given twice.
    own = kani_flags()
    if is_workspace() and not own & {"package", "workspace"}:
        cmd.append("--workspace")
    if kani_in_tests(Path.cwd()) and "tests" not in own:
        cmd.append("--tests")
    compile_only = env_true(_COMPILE_ONLY)
    if compile_only:
        cmd.append("--only-codegen")
    info(f"  Running {' '.join(cmd)}")
    rc = run_cmd(cmd, check=False).returncode
    if rc == 0:
        success(
            "Kani: every harness compiles, main and releases prove them"
            if compile_only
            else "Kani: every harness proved"
        )
        return 0
    failed = "a harness doesn't compile" if compile_only else "a harness failed"
    if mode == "warn":
        warn(f"Kani: {failed} (exit {rc}), allowed by quality.rust.kani: warn")
        return 0
    error(f"Kani: {failed} (exit {rc})")
    return rc
