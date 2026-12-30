# Project:   HyperI CI
# File:      src/hyperi_ci/quality/licence_files.py
# Purpose:   Find the licence and notice texts in a package's own files
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Find the licence and notice texts in a package's own files.

A crate, an npm package, a wheel's dist-info and a copied-in directory all name
these files the same way, so every ecosystem's reader starts here.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath

from hyperi_ci.common import warn
from hyperi_ci.repo_path import is_inside

LICENCE_PREFIXES = ("LICENSE", "LICENCE", "COPYING", "UNLICENSE")
NOTICE_PREFIXES = ("NOTICE",)

# hatchling once wrote a wheel's texts to `license_files`.
_FOLDERS = frozenset({"LICENSES", "LICENCES", "LICENSE_FILES"})

# A folder with one of those names can be the package's own code or data.
_CODE = frozenset(
    ".c .cc .cjs .cpp .css .cts .go .h .java .js .json .jsx .map .mjs .mts .py .pyc "
    ".rb .rs .sh .toml .ts .tsx .yaml .yml".split()
)

# No licence text is near this, and the whole file goes into the notices.
_MAX_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class PackageFiles:
    """The licence and notice files one package ships.

    Attributes:
        root: The package's directory, which each path is shown relative to.
        licences: The package's own licence files.
        notices: Its NOTICE files.
        folder: The other texts in its ``LICENSES`` folder.

    """

    root: Path
    licences: Sequence[Path] = ()
    notices: Sequence[Path] = ()
    folder: Sequence[Path] = ()

    def named_by(self, ids: Iterable[str]) -> list[Path]:
        """Return the texts directly in the folder named by one of the SPDX ``ids``."""
        names = frozenset(ids)
        named = [path for path in self.folder if path.stem in names]
        # A wheel's can be `licenses/LICENSES/MIT.txt`.
        return [
            path
            for path in named
            if {part.upper() for part in path.relative_to(self.root).parts[:-1]}
            <= _FOLDERS
        ]


def is_named(path: PurePath, prefixes: tuple[str, ...]) -> bool:
    """Return True for a text file whose name starts with one of ``prefixes``."""
    return path.name.upper().startswith(prefixes) and path.suffix.lower() not in _CODE


def owned(path: Path, owners: Sequence[Path], name: str) -> bool:
    """Return True for a file the published notices may quote.

    A link or a ``license-file`` can point anywhere on the machine.
    """
    if any(is_inside(path, owner) for owner in owners):
        return True
    warn(f"  dep licences: {name} names {path}, outside its own source")
    return False


def package_files(
    root: Path, name: str, owners: Sequence[Path] | None = None
) -> PackageFiles:
    """Return the licence and notice files the package at ``root`` ships.

    Args:
        root: The package's directory.
        name: The package's name, for a warning.
        owners: The directories a file must resolve inside, None for no check.

    Returns:
        The files, each list sorted by path. Empty when ``root`` is not there.

    """
    if not root.is_dir():
        return PackageFiles(root)
    named = [
        path
        for path in sorted(root.iterdir())
        if path.is_file() and is_named(path, LICENCE_PREFIXES + NOTICE_PREFIXES)
    ]
    folder = _folder_files(root)
    if owners is not None:
        named = [path for path in named if owned(path, owners, name)]
        folder = [path for path in folder if owned(path, owners, name)]
    return PackageFiles(
        root,
        [p for p in named if is_named(p, LICENCE_PREFIXES) and is_text(p, name)],
        [p for p in named if is_named(p, NOTICE_PREFIXES) and is_text(p, name)],
        [p for p in folder if is_text(p, name)],
    )


def _folder_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for folder in root.iterdir():
        if folder.is_dir() and folder.name.upper() in _FOLDERS:
            # rglob does not enter a linked directory, so the link stays listed
            # for `is_text` to name.
            found += [p for p in folder.rglob("*") if p.is_file() or p.is_symlink()]
    return sorted(path for path in found if path.suffix.lower() not in _CODE)


def is_text(path: Path, name: str) -> bool:
    """Return True for a file the notices can hold, and warn about any other."""
    if not path.is_file():
        reason = "a linked directory or a dead link"
    elif path.stat().st_size > _MAX_BYTES:
        reason = f"over {_MAX_BYTES} bytes"
    elif b"\0" in path.read_bytes():
        reason = "not text"
    else:
        return True
    warn(f"  dep licences: {name}: {path} is {reason}, so the notices leave it out")
    return False


def read_texts(paths: Iterable[Path]) -> str | None:
    """Return the files' text joined, else None when they hold none."""
    texts = [p.read_text(encoding="utf-8", errors="replace").strip() for p in paths]
    return "\n\n".join(text for text in texts if text) or None


def named_texts(paths: Iterable[Path], root: Path) -> str | None:
    """Return each file's text under its path relative to ``root``."""
    named = [
        f"{path.relative_to(root, walk_up=True).as_posix()}:\n\n{text}"
        for path in paths
        if (text := read_texts([path]))
    ]
    return "\n\n".join(named) or None
