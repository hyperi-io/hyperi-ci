# Project:   HyperI CI
# File:      src/hyperi_ci/quality/cargo_lock.py
# Purpose:   Catch a committed Cargo.lock that no longer matches its manifest
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Catch a committed ``Cargo.lock`` that no longer matches its manifest.

CI builds without ``--locked``, so cargo rewrites a stale lock in place and the
build stays green. Anyone who builds with ``--locked`` (``cargo install``,
``maturin build --locked``, a packager) then fails. Every tracked lock is
checked, nested ones included, with a full ``cargo metadata --locked``:
``--no-deps`` skips the resolve and passes a stale lock.

Run this before any other command that could run cargo, the repo's own included,
because cargo rewrites a stale lock.
"""

import shutil
from pathlib import Path

from hyperi_ci.common import info, run_cmd, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.deps.surfaces import repo_files
from hyperi_ci.languages.quality_common import resolve_tool_mode
from hyperi_ci.quality import findings as fdg
from hyperi_ci.tools import missing_tool

_TOOL = "cargo-lock"
_STALE = "--locked was passed"


def _lock_paths(root: Path) -> list[str]:
    """Return every tracked ``Cargo.lock`` under ``root``, repo-relative."""
    paths, _ = repo_files(root)
    return [p for p in paths if Path(p).name == "Cargo.lock"]


def _finding(lock: str, rule: str, message: str) -> fdg.Finding:
    """Return an error-level finding on ``lock``."""
    return fdg.Finding(
        tool=_TOOL, path=lock, line=None, level="error", rule=rule, message=message
    )


def scan(root: Path) -> list[fdg.Finding]:
    """Return a finding for each tracked ``Cargo.lock`` cargo would have to rewrite.

    A lock that cargo cannot resolve for another reason (no network, a broken
    manifest) is logged and left to the steps that build it.
    """
    out: list[fdg.Finding] = []
    for lock in _lock_paths(root):
        manifest = root / Path(lock).parent / "Cargo.toml"
        if not manifest.is_file():
            out.append(
                _finding(
                    lock,
                    "cargo/lock-without-manifest",
                    "no Cargo.toml beside this Cargo.lock, so nothing builds "
                    "from it. Delete it, or commit the manifest it belongs to.",
                )
            )
            continue
        result = run_cmd(
            [
                "cargo",
                "metadata",
                "--locked",
                "--format-version",
                "1",
                "--manifest-path",
                str(manifest),
            ],
            check=False,
            capture=True,
            cwd=root,
            # cargo asks rustc its version, and a repo's wrapper may not be up yet.
            env={"RUSTC_WRAPPER": ""},
        )
        if result.returncode == 0:
            continue
        detail = (result.stderr or "").strip()
        if _STALE in detail:
            out.append(
                _finding(
                    lock,
                    "cargo/stale-lock",
                    f"out of date with {manifest.relative_to(root).as_posix()}, "
                    "so any `--locked` build fails. Run `cargo metadata` beside "
                    "it and commit the lock it rewrites.",
                )
            )
        else:
            first = detail.splitlines()[0] if detail else f"exit {result.returncode}"
            warn(f"  {_TOOL}: could not resolve {lock}: {first}")
    return out


def run(
    config: CIConfig,
    *,
    project_root: Path | None = None,
    sarif_path: str | Path | None = None,
) -> int:
    """Report committed ``Cargo.lock`` files a ``--locked`` build would reject.

    Returns 0 unless a blocking mode found something.
    """
    mode = resolve_tool_mode("cargo_lock", config, language="rust", default="warn")
    if mode == "disabled":
        info(f"  {_TOOL}: disabled")
        return 0
    if shutil.which("cargo") is None:
        return missing_tool("cargo", mode, purpose=f"the {_TOOL} check")

    found = scan(project_root or Path.cwd())
    fdg.report(_TOOL, found, mode, sarif_path=sarif_path)
    return fdg.verdict(_TOOL, len(found), mode, "every Cargo.lock matches its manifest")
