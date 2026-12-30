# Project:   HyperI CI
# File:      src/hyperi_ci/crate_shape.py
# Purpose:   What a Rust repo ships, read from its files without cargo
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""What a Rust repo ships, read from its files without cargo.

The Rust Plan skips the PGO and BOLT jobs for a repo that ships neither a
binary nor a maturin binding (issue #1038), or has no PGO workload (#1050),
and runs the Kani job only for a repo with proof harnesses.
Plan has no cargo, and the predict-version composite loads this module by path
where hyperi-ci is not installed, so it imports nothing heavier than
:mod:`hyperi_ci.project_config`.
"""

# KEEP: predict-version loads this file by path on the runner's python3, which
# may predate the 3.14 floor (issue #184).
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from hyperi_ci.project_config import setting

BINDINGS_ENABLED_KEY = "build.python_bindings.enabled"
BINDINGS_PATHS_KEY = "build.python_bindings.paths"
PGO_KEY = "build.rust.optimize.pgo"

# Every Rust app on the fleet that profiles keeps its workload at this path, so
# a release can find one without the project naming it.
CONVENTIONAL_WORKLOAD_SCRIPT = "scripts/pgo-workload.sh"


def _load_toml(path: Path) -> dict[str, Any] | None:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def maturin_pyproject(path: Path) -> dict[str, Any] | None:
    """Return the parsed ``pyproject.toml`` at ``path`` when maturin builds it."""
    data = _load_toml(path)
    if data is None or data.get("build-system", {}).get("build-backend") != "maturin":
        return None
    return data


def _crate_dirs(root: Path, manifest: dict[str, Any]) -> list[Path]:
    """Return the root crate, when it is one, and every workspace member."""
    dirs = [root] if "package" in manifest else []
    workspace = manifest.get("workspace", {})
    excluded = {(root / e).resolve() for e in workspace.get("exclude", [])}
    for pattern in workspace.get("members", []):
        # Path.glob rejects ".", which cargo accepts as the root package.
        members = [root] if Path(pattern) == Path(".") else sorted(root.glob(pattern))
        for member in members:
            if (member / "Cargo.toml").is_file() and member.resolve() not in excluded:
                dirs.append(member)
    return list(dict.fromkeys(dirs))


def _crate_declares_binary(crate: Path, manifest: dict[str, Any]) -> bool:
    if manifest.get("bin"):
        return True
    src = crate / "src"
    if (src / "main.rs").is_file():
        return True
    bin_dir = src / "bin"
    if not bin_dir.is_dir():
        return False
    return any(
        (p.is_file() and p.suffix == ".rs") or (p / "main.rs").is_file()
        for p in bin_dir.iterdir()
    )


def declares_binaries(root: Path) -> bool:
    """Return True when the root crate or any workspace member declares a bin target.

    Follows cargo's discovery: ``src/main.rs``, ``src/bin/*.rs``,
    ``src/bin/*/main.rs`` and ``[[bin]]``. A feature-gated bin still counts,
    and so does a manifest that cannot be read.

    Args:
        root: Directory holding the top ``Cargo.toml``.

    Returns:
        False for library crates only, or for no ``Cargo.toml`` at all.

    """
    top = root / "Cargo.toml"
    if not top.is_file():
        return False
    manifest = _load_toml(top)
    if manifest is None:
        return True
    try:
        crates = _crate_dirs(root, manifest)
    except (ValueError, NotImplementedError):
        return True
    for crate in crates:
        crate_manifest = manifest if crate == root else _load_toml(crate / "Cargo.toml")
        if crate_manifest is None or _crate_declares_binary(crate, crate_manifest):
            return True
    return False


def ships_bindings(root: Path) -> bool:
    """Return True when the repo builds maturin bindings.

    Args:
        root: The repo root.

    Returns:
        False when ``build.python_bindings.enabled`` is false. Otherwise True
        when ``build.python_bindings.paths`` lists a directory, or a directory
        one level down holds a ``pyproject.toml`` built by maturin.

    """
    enabled, _ = setting(root, BINDINGS_ENABLED_KEY)
    if enabled is False:
        return False
    paths, _ = setting(root, BINDINGS_PATHS_KEY)
    if paths:
        return True
    return any(maturin_pyproject(p) for p in root.glob("*/pyproject.toml"))


def crate_only(root: Path) -> bool:
    """Return True for a Rust repo that ships source alone: no bin, no bindings."""
    if not (root / "Cargo.toml").is_file():
        return False
    return not declares_binaries(root) and not ships_bindings(root)


def pgo_skip_reason(root: Path) -> str:
    """Return why a release of this repo runs no PGO, or empty when it does.

    Reads ``build.rust.optimize.pgo`` the way
    :func:`hyperi_ci.languages.rust.optimize.resolve_optimization_profile`
    does: PGO defaults on when a workload exists, and a workload is
    ``workload_cmd`` or the conventional script.

    Args:
        root: The repo root.

    Returns:
        A short reason for a notice, or ``""``.

    """
    pgo, _ = setting(root, PGO_KEY)
    pgo = pgo if isinstance(pgo, dict) else {}
    workload = (
        pgo.get("workload_cmd") or (root / CONVENTIONAL_WORKLOAD_SCRIPT).is_file()
    )
    if not workload:
        return f"no PGO workload ({CONVENTIONAL_WORKLOAD_SCRIPT} or {PGO_KEY}.workload_cmd)"
    if not pgo.get("enabled", True):
        return f"{PGO_KEY}.enabled is false"
    return ""


_KANI_MARKERS = ("kani::proof", "cfg(kani)")


def _has_kani_metadata(manifest: dict[str, Any]) -> bool:
    for table in ("package", "workspace"):
        section = manifest.get(table)
        metadata = section.get("metadata") if isinstance(section, dict) else None
        if isinstance(metadata, dict) and "kani" in metadata:
            return True
    return False


def _rs_mentions_kani(folder: Path) -> bool:
    for path in folder.rglob("*.rs"):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if any(marker in text for marker in _KANI_MARKERS):
            return True
    return False


def _kani_crates(root: Path, manifest: dict[str, Any]) -> list[Path]:
    try:
        return _crate_dirs(root, manifest)
    except (ValueError, NotImplementedError):
        return [root]


def kani_in_tests(root: Path) -> bool:
    """Return True when a crate has a Kani harness under ``tests/``.

    ``cargo kani`` skips those and exits 0 unless it's given ``--tests``.

    Args:
        root: Directory holding the top ``Cargo.toml``.

    """
    top = root / "Cargo.toml"
    manifest = _load_toml(top) if top.is_file() else None
    if manifest is None:
        return False
    return any(_rs_mentions_kani(x / "tests") for x in _kani_crates(root, manifest))


def uses_kani(root: Path) -> bool:
    """Return True when the Rust repo has Kani proof harnesses.

    A harness is ``#[kani::proof]`` or ``cfg(kani)`` in a crate's ``src`` or
    ``tests``, or a ``[package.metadata.kani]`` / ``[workspace.metadata.kani]``
    table. A repo with none gets no Kani job.

    Args:
        root: Directory holding the top ``Cargo.toml``.

    Returns:
        False when there is no ``Cargo.toml``, or it cannot be read.

    """
    top = root / "Cargo.toml"
    manifest = _load_toml(top) if top.is_file() else None
    if manifest is None:
        return False
    if _has_kani_metadata(manifest):
        return True
    for crate in _kani_crates(root, manifest):
        crate_manifest = manifest if crate == root else _load_toml(crate / "Cargo.toml")
        if crate_manifest is not None and _has_kani_metadata(crate_manifest):
            return True
        if any(_rs_mentions_kani(crate / top) for top in ("src", "tests")):
            return True
    return False


def plain_release_reason(root: Path) -> str:
    """Return why a release of this Rust repo builds plain, or empty for phased."""
    if not (root / "Cargo.toml").is_file():
        return ""
    if crate_only(root):
        return "no bin target and no maturin binding"
    return pgo_skip_reason(root)
