# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/_manifest.py
# Purpose:   Cargo.toml facts and dependency pins
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Read a Cargo.toml for the facts the Rust stages act on, and stamp its pins."""

import re
import tomllib
from collections.abc import Iterator, MutableMapping
from pathlib import Path
from typing import Any

import tomlkit

_SINGLE_REQUIREMENT = re.compile(r"(?P<op>[=^~]?)\s*\d[\w.+-]*")
_DEPENDENCY_TABLES = ("dependencies", "dev-dependencies", "build-dependencies")


def _root_manifest(project_dir: Path | None) -> dict[str, Any] | None:
    """Return the parsed root Cargo.toml, or None when missing or unparseable."""
    manifest = (project_dir or Path.cwd()) / "Cargo.toml"
    try:
        return tomllib.loads(manifest.read_text(encoding="utf-8", errors="replace"))
    except (OSError, tomllib.TOMLDecodeError):
        return None


def split_feature_sets(features: str) -> list[str]:
    """Split pipe-separated feature sets, each run on its own.

    cargo's ``--features`` is additive, so mutually exclusive sets such as
    jemalloc and mimalloc need separate invocations.
    """
    if features in ("all", "default"):
        return [features]
    return [f.strip() for f in features.split("|") if f.strip()]


def _table(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def is_workspace(project_dir: Path | None = None) -> bool:
    """Return True when the root manifest has a ``[workspace]`` table.

    Args:
        project_dir: Directory holding the root Cargo.toml; the cwd if None.

    """
    data = _root_manifest(project_dir)
    return data is not None and isinstance(data.get("workspace"), dict)


def kani_flags(project_dir: Path | None = None) -> set[str]:
    """Return the names of the flags ``cargo kani`` takes from the root manifest.

    Args:
        project_dir: Directory holding the root Cargo.toml; the cwd if None.

    """
    data = _root_manifest(project_dir) or {}
    flags: set[str] = set()
    for keys in (("workspace", "metadata"), ("package", "metadata"), ()):
        table: object = data
        for key in (*keys, "kani", "flags"):
            table = table.get(key) if isinstance(table, dict) else None
        if isinstance(table, dict):
            flags.update(table)
    return flags


def is_root_package_workspace(project_dir: Path | None = None) -> bool:
    """Return True when a bare cargo command covers only the root package.

    That is a root manifest with both ``[package]`` and ``[workspace]`` and no
    ``default-members``, which is the repo's own choice and must not be
    overridden. A virtual workspace, or a missing or unparseable manifest,
    answers False.

    Args:
        project_dir: Directory holding the root Cargo.toml; the cwd if None.

    Returns:
        Whether cargo needs ``--workspace`` to reach every member.

    """
    data = _root_manifest(project_dir)
    if data is None:
        return False
    workspace = data.get("workspace")
    return (
        isinstance(data.get("package"), dict)
        and isinstance(workspace, dict)
        and "default-members" not in workspace
    )


def feature_resolver(project_dir: Path | None = None) -> int | None:
    """Return the cargo feature resolver version the root Cargo.toml selects.

    A ``resolver`` key under ``[workspace]`` or ``[package]`` wins. Without
    one, a root package takes it from its edition (2021 selects 2, 2024 and
    later 3, anything older 1), and a virtual workspace gets 1, as cargo does.

    Args:
        project_dir: Directory holding the root Cargo.toml; the cwd if None.

    Returns:
        The resolver version, or None when the manifest is missing or
        unparseable, or declares a resolver that is not a number.

    """
    data = _root_manifest(project_dir)
    if data is None:
        return None
    workspace = _table(data, "workspace")
    package = _table(data, "package")
    declared = workspace.get("resolver", package.get("resolver"))
    if declared is not None:
        try:
            return int(str(declared))
        except ValueError:
            return None
    if not package:
        return 1 if workspace else None
    edition = package.get("edition", "2015")
    if isinstance(edition, dict) and edition.get("workspace") is True:
        edition = _table(workspace, "package").get("edition", "2015")
    try:
        year = int(str(edition))
    except ValueError:
        return None
    if year >= 2024:
        return 3
    return 2 if year >= 2021 else 1


def _takes_stamped_version(crate_dir: Path, root: Path) -> bool:
    """Say whether the crate in ``crate_dir`` gets its version from the root stamp."""
    if crate_dir.resolve() == root.resolve():
        return True
    package = _table(_root_manifest(crate_dir) or {}, "package")
    return package.get("version") == {"workspace": True}


def _dependencies(manifest: dict[str, Any]) -> Iterator[Any]:
    """Yield every dependency entry, the workspace and per-target tables included."""
    yield from _table(_table(manifest, "workspace"), "dependencies").values()
    for owner in (manifest, *_table(manifest, "target").values()):
        for key in _DEPENDENCY_TABLES:
            yield from _table(owner, key).values()


def stamp_path_pins(text: str, crate_dir: Path, root: Path, version: str) -> str:
    """Move a Cargo.toml's pins on the crates the root stamp versions to ``version``.

    Only a ``path`` entry with a single-version requirement moves, keeping its
    ``=``, ``^`` or ``~``. A range such as ``>=0.1, <0.3`` is the repo's own
    choice and stays.

    Args:
        text: The Cargo.toml content.
        crate_dir: Its directory, which each ``path`` is relative to.
        root: The repo root, whose Cargo.toml the release stamps.
        version: The version being stamped.

    Returns:
        The content with its pins moved, unchanged when there are none.

    """
    manifest = tomlkit.parse(text)
    moved = False
    for spec in _dependencies(manifest):
        if not isinstance(spec, MutableMapping) or not {"path", "version"} <= set(spec):
            continue
        single = _SINGLE_REQUIREMENT.fullmatch(str(spec["version"]).strip())
        if single and _takes_stamped_version(crate_dir / str(spec["path"]), root):
            spec["version"] = f"{single['op']}{version}"
            moved = True
    return tomlkit.dumps(manifest) if moved else text
