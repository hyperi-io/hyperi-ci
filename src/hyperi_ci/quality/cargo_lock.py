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

from hyperi_ci.common import get_exclude_dirs, info, run_cmd
from hyperi_ci.config import CIConfig
from hyperi_ci.deps.surfaces import repo_files
from hyperi_ci.languages.quality_common import resolve_tool_mode
from hyperi_ci.quality import findings as fdg
from hyperi_ci.quality.targets import exclude_set, is_pruned
from hyperi_ci.tools import missing_tool

_TOOL = "cargo-lock"
_STALE = "--locked was passed"


def _lock_paths(root: Path, config: CIConfig) -> list[str]:
    """Return every tracked ``Cargo.lock`` the config doesn't exclude, repo-relative."""
    prune = exclude_set(get_exclude_dirs(config._raw, root=root))
    paths, _ = repo_files(root)
    out = []
    for name in paths:
        lock = root / name
        # git lists a deleted file until the deletion is staged.
        if lock.name != "Cargo.lock" or not lock.is_file():
            continue
        parents = [lock, *(p for p in lock.parents if root in p.parents)]
        if not any(is_pruned(p, root, prune) for p in parents):
            out.append(name)
    return out


def _finding(lock: str, rule: str, message: str) -> fdg.Finding:
    """Return an error-level finding on ``lock``."""
    return fdg.Finding(
        tool=_TOOL, path=lock, line=None, level="error", rule=rule, message=message
    )


def scan(root: Path, config: CIConfig) -> tuple[list[fdg.Finding], list[str]]:
    """Check each tracked ``Cargo.lock``.

    Returns:
        A finding for each one cargo would have to rewrite, and a line for each
        one it could not resolve for another reason (no network, a broken
        manifest).

    """
    out: list[fdg.Finding] = []
    unresolved: list[str] = []
    for lock in _lock_paths(root, config):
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
            ],
            check=False,
            capture=True,
            # cargo reads its config and toolchain file from the directory it runs in.
            cwd=manifest.parent,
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
            unresolved.append(f"could not resolve {lock}: {first}")
    return out, unresolved


def run(
    config: CIConfig,
    *,
    project_root: Path | None = None,
    sarif_path: str | Path | None = None,
) -> int:
    """Report committed ``Cargo.lock`` files a ``--locked`` build would reject.

    Returns 0 unless a blocking mode found something, or in CI could not check a
    lock.
    """
    mode = resolve_tool_mode("cargo_lock", config, language="rust")
    if mode == "disabled":
        info(f"  {_TOOL}: disabled")
        return 0
    if shutil.which("cargo") is None:
        return missing_tool("cargo", mode, purpose=f"the {_TOOL} check")

    found, unresolved = scan(project_root or Path.cwd(), config)
    fdg.report(_TOOL, found, mode, sarif_path=sarif_path)
    if unresolved:
        unchecked = fdg.checked_nothing(_TOOL, mode, "; ".join(unresolved))
        return max(unchecked, fdg.verdict(_TOOL, len(found), mode, "") if found else 0)
    return fdg.verdict(_TOOL, len(found), mode, "every Cargo.lock matches its manifest")
