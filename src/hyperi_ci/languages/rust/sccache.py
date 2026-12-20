# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/sccache.py
# Purpose:   Compile through the pinned sccache on GitHub-hosted runners
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""sccache for GitHub-hosted Rust jobs.

The ARC image bakes sccache and sets ``RUSTC_WRAPPER``. A GitHub-hosted runner
has neither, so every crate compiled cold. Where the workflow sets
``SCCACHE_DIR`` (the directory it restores and saves), a Rust stage installs the
pinned sccache and compiles through it.
"""

import functools
import os
import sys
from collections.abc import Generator, MutableMapping
from contextlib import contextmanager
from pathlib import Path

from hyperi_ci.common import info, run_cmd, warn
from hyperi_ci.native_tools import install_os_release, install_root, install_tool
from hyperi_ci.swap import HOST_ENV
from hyperi_ci.versions import tool_version

DIR_ENV = "SCCACHE_DIR"
WRAPPER_ENV = "RUSTC_WRAPPER"
SIZE_ENV = "SCCACHE_CACHE_SIZE"
# Four hosted legs at this size fit GitHub's 10 GB per-repo cache.
DEFAULT_SIZE = "2G"
# The server's own idle exit lands inside a long test run and loses the stage's
# stats, so it runs until the stage stops it.
IDLE_ENV = "SCCACHE_IDLE_TIMEOUT"
# A stage that compiled nothing never started a server, so there is none to stop.
NO_SERVER = "couldn't connect to server"


@functools.cache
def _install() -> Path | None:
    if sys.platform == "linux":
        bin_dir = install_tool("sccache")
        return bin_dir / "sccache" if bin_dir else None
    target = install_root() / "sccache" / tool_version("sccache")
    return install_os_release("sccache", target)


def _report(binary: Path) -> None:
    """Log the stage's hit counts and stop the server, so the cache dir is complete."""
    for arg in ("--show-stats", "--stop-server"):
        try:
            result = run_cmd(
                [str(binary), arg], check=False, capture=True, merge_stderr=True
            )
        except OSError as exc:
            warn(f"  sccache {arg} failed: {exc}")
            return
        output = (result.stdout or "").rstrip()
        if arg == "--stop-server" and NO_SERVER in output:
            return
        if result.returncode != 0:
            warn(f"  sccache {arg} exited {result.returncode}: {output}")
        elif arg == "--show-stats":
            info(f"sccache stats:\n{output}")


@contextmanager
def hosted_sccache(
    environ: MutableMapping[str, str] | None = None,
) -> Generator[None]:
    """Compile through sccache for the duration of a stage on a GitHub-hosted runner.

    Nothing changes unless the runner is GitHub-hosted, ``SCCACHE_DIR`` is set
    and ``RUSTC_WRAPPER`` is not. A failed install warns and compiles cold.

    Args:
        environ: The environment to set it in, ``os.environ`` if None.

    Yields:
        Nothing. The settings are removed again on exit.

    """
    env = os.environ if environ is None else environ
    hosted = env.get(HOST_ENV) == "github-hosted"
    if not hosted or not env.get(DIR_ENV) or env.get(WRAPPER_ENV):
        yield
        return
    binary = _install()
    if binary is None:
        warn("  sccache: no pinned build installed, compiling without a cache")
        yield
        return
    updates = {WRAPPER_ENV: str(binary), "CARGO_INCREMENTAL": "0"}
    if not env.get(SIZE_ENV):
        updates[SIZE_ENV] = DEFAULT_SIZE
    if not env.get(IDLE_ENV):
        updates[IDLE_ENV] = "0"
    # The workflow's save step warns on a missing path, and a coverage-only stage
    # never writes one.
    try:
        Path(env[DIR_ENV]).mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        warn(
            f"  sccache: cannot create {env[DIR_ENV]}, compiling without a cache: {exc}"
        )
        yield
        return
    before = {key: env.get(key) for key in updates}
    env.update(updates)
    info(f"sccache: compiling through {binary}, cache in {env[DIR_ENV]}")
    try:
        yield
    finally:
        _report(binary)
        for key, value in before.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
