# Project:   HyperI CI
# File:      src/hyperi_ci/license_packages.py
# Purpose:   Say which licence files each published package leaves out
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Say which licence files each published crate, wheel and npm package leaves out.

The answer comes from the manifests and the tree, so it needs no toolchain. A
crate ships its own folder, a wheel what ``license-files`` names, and an npm
package what ``files`` names.
"""

import json
import tomllib
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from typing import Any

from hyperi_ci.license_files import workspace_members
from hyperi_ci.license_texts import FOLDER, NOTICE

# A manifest under one of these is test data or a sample, never published.
_NOT_OURS = frozenset(
    {"tests", "test", "fixtures", "testdata", "examples", "third_party", "vendor"}
)

# What PEP 639 says a wheel ships when the project names no license-files.
_WHEEL_DEFAULTS = ("LICEN[CS]E*", "COPYING*", "NOTICE*", "AUTHORS*")


@dataclass(frozen=True, slots=True)
class Package:
    """One package the repo can publish.

    Attributes:
        manifest: Its manifest, as a path from the root.
        listed: The patterns that say what ships, None when the folder does.
        excluded: Patterns left out of the folder.

    """

    manifest: str
    listed: tuple[str, ...] | None
    excluded: tuple[str, ...] = ()

    @property
    def folder(self) -> PurePosixPath:
        """Its folder, as a path from the root."""
        return PurePosixPath(self.manifest).parent

    def ships(self, name: str) -> bool:
        """Return True when a file in its folder goes into the package."""
        if self.listed is not None:
            return any(_matches(name, pattern) for pattern in self.listed)
        return not any(_matches(name, pattern) for pattern in self.excluded)


def _matches(name: str, pattern: str) -> bool:
    pattern = pattern.removeprefix("./").strip("/")
    return fnmatch(name, pattern) or fnmatch(name, f"{pattern}/*")


def _crates(root: Path, files: Collection[str]) -> list[Package]:
    if "Cargo.toml" not in files:
        return []
    cargo = (root / "Cargo.toml").read_text(encoding="utf-8")
    shared = tomllib.loads(cargo).get("workspace", {}).get("package", {})
    found = []
    for name in ["Cargo.toml", *workspace_members(root, cargo, files)]:
        text = (root / name).read_text(encoding="utf-8")
        package = tomllib.loads(text).get("package")
        if package is None:
            continue
        publish = package.get("publish", True)
        if isinstance(publish, Mapping):
            publish = shared.get("publish", True)
        if not publish:
            continue
        include = package.get("include")
        listed = tuple(include) if isinstance(include, list) else None
        exclude = package.get("exclude")
        excluded = tuple(exclude) if isinstance(exclude, list) else ()
        found.append(Package(name, listed, excluded))
    return found


def _wheel(name: str, document: Mapping[str, Any]) -> Package | None:
    project = document.get("project")
    # With no build backend it's an app's lock file, not a package.
    if project is None or "build-system" not in document:
        return None
    if document.get("tool", {}).get("uv", {}).get("package") is False:
        return None
    if any(str(x).startswith("Private ::") for x in project.get("classifiers", [])):
        return None
    return Package(name, tuple(project.get("license-files", _WHEEL_DEFAULTS)))


def _npm(name: str, document: object) -> Package | None:
    if not isinstance(document, Mapping):
        return None
    if document.get("private") or "name" not in document:
        return None
    files = document.get("files")
    # npm always ships LICENSE.
    return Package(name, ("LICENSE", *files) if isinstance(files, list) else None)


def packages(root: Path, files: Iterable[str]) -> list[Package]:
    """Return each package the repo can publish.

    Args:
        root: The repo root.
        files: The repo's own files, relative to ``root``.

    """
    files = list(files)
    found = _crates(root, frozenset(files))
    for name in files:
        path = PurePosixPath(name)
        if _NOT_OURS & set(path.parts[:-1]):
            continue
        if path.name == "pyproject.toml":
            document = tomllib.loads((root / name).read_text(encoding="utf-8"))
            package = _wheel(name, document)
        elif path.name == "package.json":
            document = json.loads((root / name).read_text(encoding="utf-8"))
            package = _npm(name, document)
        else:
            continue
        if package is not None:
            found.append(package)
    return found


def required(root: Path, package: Package, files: Sequence[str]) -> list[str]:
    """Return the licence files ``package`` must ship, relative to its folder.

    Args:
        root: The repo root.
        package: The package.
        files: LICENSE and what ships beside it, NOTICE included, that the
            repo has in its root.

    Returns:
        The files, ``LICENSES/*`` for the third-party texts. A package with a
        NOTICE of its own holds only some of the components, so it needs only
        the texts that NOTICE names.

    """
    here = root / package.folder
    needs = list(files)
    own = here / NOTICE
    if here != root and own.is_file() and not own.is_symlink():
        named = own.read_text(encoding="utf-8", errors="replace")
        if f"{FOLDER}/" in named:
            needs.append(f"{FOLDER}/*")
    elif NOTICE in needs and (root / FOLDER).is_dir():
        needs.append(f"{FOLDER}/*")
    return needs


def left_out(root: Path, package: Package, files: Sequence[str]) -> list[str]:
    """Return the required licence files the package wouldn't ship.

    The arguments are those of :func:`required`.
    """
    here = root / package.folder
    missing = []
    for name in required(root, package, files):
        folder = here / name.removesuffix("/*")
        each = [name]
        if name.endswith("/*") and folder.is_dir():
            each = [f"{FOLDER}/{path.name}" for path in folder.iterdir()]
        if not folder.exists() or not all(package.ships(x) for x in each):
            missing.append(name)
    return missing
