# Project:   HyperI CI
# File:      src/hyperi_ci/release_names.py
# Purpose:   Check a release name and render where it shows
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Release names: ``grippo v0.5.10 sandline``.

A repo lists its names by version in ``release.names``. A repo that cuts its own
releases renders one with ``hyperi-ci release-title``.
"""

import re
from dataclasses import dataclass

MAX_NAME_LENGTH = 40

_NUMBER = r"(?:0|[1-9][0-9]*)"
_VERSION = re.compile(rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}")
# A stack hotfix ships as a GA under its release's name.
_NAMED = re.compile(rf"{_VERSION.pattern}(?:-fix\.[1-9][0-9]*)?")


@dataclass(frozen=True, slots=True)
class NamedRelease:
    """The two places a name shows.

    Attributes:
        title: The GitHub release title.
        notes_line: The first line of the release notes.
    """

    title: str
    notes_line: str


def _text_problem(value: object) -> str | None:
    """Say why ``value`` can't stand in a one-line title, or None when it can."""
    if not isinstance(value, str):
        return f"{value!r} is not text -- put it in quotes"
    if not value or value != value.strip():
        return f"{value!r} is empty, or starts or ends with a space"
    if not (value.isascii() and value.isprintable()):
        return f"{value!r} is not one line of printable ASCII"
    return None


def _name_problem(name: object) -> str | None:
    """Say why ``name`` can't be a release name, or None when it can."""
    problem = _text_problem(name)
    if problem is None and len(str(name)) > MAX_NAME_LENGTH:
        return f"{name!r} is {len(str(name))} characters, over {MAX_NAME_LENGTH}"
    return problem


def names_problems(names: object) -> list[str]:
    """List what is wrong with a ``release.names`` value.

    YAML reads the key ``1.10`` as the number 1.1 and the name ``on`` as True, so
    anything that isn't text is refused rather than converted.
    """
    if not isinstance(names, dict):
        return [f"`release.names: {names!r}` is not a mapping of version to name"]
    problems = []
    for version, name in names.items():
        if not isinstance(version, str) or not _VERSION.fullmatch(version):
            problems.append(f"`release.names`: {version!r} is not an X.Y.Z version")
        if problem := _name_problem(name):
            problems.append(f"`release.names`: the name for {version}: {problem}")
    return problems


def name_release(product: str, version: str, name: str) -> NamedRelease:
    """Render a named release.

    Args:
        product: What the name belongs to, a repo or a stack.
        version: ``X.Y.Z``, or ``X.Y.Z-fix.N`` for a stack hotfix, with or without
            a leading ``v``. Shown as given.
        name: The release name.

    Raises:
        ValueError: The product or name breaks the naming rule, or the version is
            not a GA version.
    """
    if not _NAMED.fullmatch(version.removeprefix("v")):
        raise ValueError(
            f"{version!r} is not an X.Y.Z or X.Y.Z-fix.N release, so it takes no name"
        )
    if problem := _text_problem(product):
        raise ValueError(f"the product {problem}")
    if problem := _name_problem(name):
        raise ValueError(f"the name {problem}")
    title = f"{product} {version} {name}"
    return NamedRelease(title=title, notes_line=f"This is {title}.")


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def skipped_versions(names: dict[str, str], tags: list[str], version: str) -> list[str]:
    """Return the named versions this release jumped over.

    Args:
        names: A checked ``release.names``.
        tags: The repo's tags. Any that isn't a plain ``vX.Y.Z`` is ignored.
        version: The version being released. A fork's ``1.2.3+x.4`` skips nothing.

    Returns:
        Each named version between the previous release and this one, oldest
        first. Empty when no earlier release exists to measure from.
    """
    if not _VERSION.fullmatch(version):
        return []
    released = [_key(tag[1:]) for tag in tags if _VERSION.fullmatch(tag[1:])]
    earlier = [key for key in released if key < _key(version)]
    if not earlier:
        return []
    between = [name for name in names if max(earlier) < _key(name) < _key(version)]
    return sorted(between, key=_key)
