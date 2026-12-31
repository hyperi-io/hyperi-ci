# Project:   HyperI CI
# File:      src/hyperi_ci/license_rules.py
# Purpose:   Load config/license-policy.yaml and pick the licence a repo takes
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Load ``config/license-policy.yaml`` and pick the licence a repo should have."""

import functools
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from hyperi_ci.license_move import Policy

_CONFIG = Path(__file__).resolve().parent / "config"
_SPDX = _CONFIG / "licence-texts" / "spdx"

# A licence whose text ships in this package names this as its source.
SPDX_SOURCE = "spdx"


class LicenseChoiceError(ValueError):
    """The licence a repo chose is not one its class may take."""


@dataclass(frozen=True, slots=True)
class License:
    """One licence of ours and the files that go with it.

    Attributes:
        name: Its SPDX id or LicenseRef.
        level: 0 closed, 1 source available, 2 open.
        source: The repo folder its files come from, or ``spdx``.
        spellings: The manifest and header values that name it.
        manifest: Manifest file name to the value written there.
        texts: Hashes of its published texts, newest first.
        files: What ships beside LICENSE, to the hashes of its published texts.
        extras: What a repo gets when it has none, to the folder it comes from.
        notice: Every repo under it has a NOTICE.

    """

    name: str
    level: int
    source: str
    spellings: frozenset[str]
    manifest: Mapping[str, str]
    texts: tuple[str, ...]
    files: Mapping[str, tuple[str, ...]]
    extras: Mapping[str, str]
    notice: bool


@dataclass(frozen=True, slots=True)
class Rules:
    """The licence rules.

    Attributes:
        policy: What license_move.py compares with.
        licenses: Licence name to its entry.
        classes: Class to the licences it may take, a new repo's first.
        reported_classes: Classes that are checked and never written.
        reported_repos: Repos that are checked and never written.
        own: Every licence id we have used, the only values a fix replaces.
        cases: Moves with a known answer.

    """

    policy: Policy
    licenses: Mapping[str, License]
    classes: Mapping[str, tuple[str, ...]]
    reported_classes: frozenset[str]
    reported_repos: frozenset[str]
    own: frozenset[str]
    cases: tuple[tuple[str | None, str, bool, str], ...]

    def wanted(self, class_name: str, chosen: str, has: str | None) -> str:
        """Return the licence a repo should have.

        Args:
            class_name: The class it declares.
            chosen: ``licensing.license`` in its config file, "" when unset.
            has: The licence it has.

        Raises:
            LicenseChoiceError: The class may not take the chosen licence.

        """
        allowed = self.classes[class_name]
        if chosen and chosen not in allowed:
            raise LicenseChoiceError(
                f"licensing.license is {chosen}, and a {class_name} repo takes "
                f"{' or '.join(allowed)}"
            )
        if chosen:
            return chosen
        return has if has in allowed else allowed[0]


def spdx_text(name: str) -> str | None:
    """Return the SPDX list's text for ``name``, None when it isn't bundled."""
    path = _SPDX / f"{name}.txt"
    return path.read_text(encoding="utf-8") if path.is_file() else None


def spdx_ids() -> list[str]:
    """Return the id of each SPDX text this package has."""
    return sorted(path.stem for path in _SPDX.glob("*.txt"))


@functools.cache
def load_rules() -> Rules:
    """Return the shipped licence rules."""
    path = _CONFIG / "license-policy.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    licenses = {
        name: License(
            name=name,
            level=entry["level"],
            source=entry.get("source", ""),
            spellings=frozenset(entry["spellings"]),
            manifest=entry.get("manifest", {}),
            texts=tuple(entry["texts"]),
            files={f: tuple(known) for f, known in entry.get("files", {}).items()},
            extras=entry.get("extras", {}),
            notice=entry.get("notice", False),
        )
        for name, entry in raw["licenses"].items()
    }
    return Rules(
        policy=Policy(
            levels={name: lic.level for name, lic in licenses.items()},
            texts={text: name for name, lic in licenses.items() for text in lic.texts},
            owners=tuple(raw["owners"]),
        ),
        licenses=licenses,
        classes={name: tuple(names) for name, names in raw["classes"].items()},
        reported_classes=frozenset(raw["never_written"]["classes"]),
        reported_repos=frozenset(raw["never_written"]["repos"]),
        own=frozenset(raw["own"]),
        cases=tuple((has, to, named, move) for has, to, named, move in raw["cases"]),
    )
