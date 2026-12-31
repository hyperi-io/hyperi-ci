# Project:   HyperI CI
# File:      src/hyperi_ci/license_repo.py
# Purpose:   Read the class a repo declares and the licence it has given out
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Read the class a repo declares and the licence it has given out.

The licence is read from GitHub's default branch, because that is what the
world has. No ``HYPERCI_*`` or ``GITHUB_*`` variable changes an answer here.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from hyperi_ci import classification
from hyperi_ci.common import run_cmd
from hyperi_ci.description_source import remote_slug
from hyperi_ci.gh import RepoFileError, gh_api, read_repo_file
from hyperi_ci.project_config import lookup, read_project_config

# LICENSE-MIT and LICENSE-2.0.rst are licence files too, and license.py isn't.
_LICENSE_FILE = re.compile(
    r"(LICEN[CS]E|COPYING|UNLICENSE)([-_]([\w-]|\.\d)*)?(\.(md|txt|rst|adoc|html))?",
    re.IGNORECASE,
)

# Classes that are a stage of a repo's life, and take no licence yet.
_STAGES = frozenset({"spike", "alpha"})


# What a move from no licence at all starts from.
NONE = "none"


class RepoReadError(RuntimeError):
    """The repo's class or licence could not be read, which is never "none"."""


@dataclass(frozen=True, slots=True)
class DeclaredClass:
    """The class a repo declares.

    Attributes:
        name: The canonical class, ``spike`` or ``alpha`` as written, or "" when
            nothing declares one.
        source: The file or org property that declared it.
        org: What the org property says, "" when it says nothing.

    """

    name: str
    source: str
    org: str

    @property
    def disagrees(self) -> bool:
        """Return True when the repo and its org property name different classes."""
        return bool(self.name and self.org and self.name != self.org)


@dataclass(frozen=True, slots=True)
class Published:
    """The licence a repo has given out.

    Attributes:
        texts: Each licence file in its root, or each version of one that its
            history holds when it has no remote.
        slug: ``owner/name`` on GitHub, "" for a repo with no remote.
        private: Whether the repo is private. A repo with no remote is.

    """

    texts: Mapping[str, str]
    slug: str = ""
    private: bool = True


def license_names(names: Iterable[str]) -> list[str]:
    """Return the licence files among file names, LICENSE itself first."""
    found = [name for name in names if _LICENSE_FILE.fullmatch(name)]
    return sorted(found, key=lambda name: (name != "LICENSE", name))


def _class_name(value: object) -> str:
    # `classification: false` is a mistake, not a repo with no class.
    raw = "" if value is None else str(value).strip().casefold()
    return raw if raw in _STAGES or not raw else classification.normalise(raw)


def _dotfile_class(root: Path) -> str:
    marker = root / classification.DOTFILE_NAME
    if not marker.is_file():
        return ""
    for line in marker.read_text(encoding="utf-8").splitlines():
        value = line.partition("#")[0].strip()
        if value:
            # Some hold the config file's own `classification: oss` line.
            return _class_name(value.removeprefix("classification:"))
    return ""


def _org_class(slug: str) -> str:
    result = gh_api([f"repos/{slug}/properties/values"])
    if not isinstance(result.data, list):
        raise RepoReadError(result.reason or f"{slug}'s org properties are not a list")
    for entry in result.data:
        if isinstance(entry, dict) and entry.get("property_name") == "classification":
            return _class_name(entry.get("value"))
    return ""


def declared_class(root: Path, slug: str = "") -> DeclaredClass:
    """Return the class a repo declares: its config, its dotfile, then the org.

    Args:
        root: The checkout root.
        slug: ``owner/name``, to read the org property too. "" reads files alone.

    Returns:
        The class, its source and what the org property says.

    Raises:
        RepoReadError: A file or the org property could not be read, or names a
            class that does not exist.

    """
    try:
        project = read_project_config(root)
        if project.unreadable:
            raise RepoReadError(f"{project.name}: {project.unreadable}")
        in_config = _class_name((project.data or {}).get("classification"))
        in_dotfile = _dotfile_class(root)
        org = _org_class(slug) if slug else ""
    except (ValueError, OSError) as exc:
        raise RepoReadError(str(exc)) from exc
    for name, source in (
        (in_config, project.name),
        (in_dotfile, classification.DOTFILE_NAME),
        (org, classification.SOURCE_ORG),
    ):
        if name:
            return DeclaredClass(name, source, org)
    return DeclaredClass("", classification.SOURCE_UNDECLARED, org)


def newest_move(root: Path) -> Mapping[str, object]:
    """Return the first move in the repo's config file, {} without a readable one."""
    moves = lookup(read_project_config(root).data, "licensing.moves")
    first = moves[0] if isinstance(moves, list) and moves else None
    return first if isinstance(first, Mapping) else {}


def local_name(root: Path) -> str:
    """Return what tells a repo with no remote from another, its first commit."""
    first = _git(root, "rev-list", "--max-parents=0", "HEAD").split()
    return f"local:{first[-1]}" if first else ""


def _git(root: Path, *args: str) -> str:
    result = run_cmd(["git", "-C", str(root), *args], check=False, capture=True)
    if result.returncode != 0:
        detail = (result.stderr or "").strip() or f"exit {result.returncode}"
        raise RepoReadError(f"{root}: git {args[0]} failed: {detail}")
    return result.stdout


def published(root: Path, *, ref: str | None = None) -> Published:
    """Return the licence files on the repo's default branch.

    With no remote the local history is the record, so a new project works
    before it is on GitHub.

    Args:
        root: The checkout root.
        ref: Read GitHub at this commit instead, as CI does for a base commit.

    Returns:
        The files, their repo and whether it is private.

    Raises:
        RepoReadError: The repo has a remote that did not answer, or its
            history could not be read.

    """
    if not _git(root, "remote").split():
        return Published(history_texts(root))
    slug = remote_slug(root)
    if slug is None:
        raise RepoReadError(f"{root}: its origin is not a GitHub repo")
    about = gh_api([f"repos/{slug}"])
    if not isinstance(about.data, dict):
        raise RepoReadError(about.reason or f"{slug} could not be read")
    # A renamed repo is known by the name GitHub answers with.
    slug = str(about.data.get("full_name") or slug)
    private = about.data.get("private") is not False
    listing = gh_api([f"repos/{slug}/contents" + (f"?ref={ref}" if ref else "")])
    if listing.stderr and "This repository is empty" in listing.stderr:
        return Published({}, slug, private)
    if not isinstance(listing.data, list):
        raise RepoReadError(listing.reason or f"{slug}'s files could not be read")
    names = [str(e["name"]) for e in listing.data if e.get("type") != "dir"]
    texts = {}
    for name in license_names(names):
        try:
            text = read_repo_file(slug, name, ref=ref)
        except RepoFileError as exc:
            raise RepoReadError(str(exc)) from exc
        if text is None:
            raise RepoReadError(f"{slug}/{name} is listed and could not be read")
        texts[name] = text
    return Published(texts, slug, private)


def history_texts(root: Path) -> dict[str, str]:
    """Return every version of a root licence file that any commit holds.

    The newest alone would let a second commit become the starting licence.

    Raises:
        RepoReadError: The checkout is shallow, or git failed.

    """
    if _git(root, "rev-parse", "--is-shallow-repository").strip() != "false":
        raise RepoReadError(f"{root} is a shallow clone, so its history is unknown")
    # -m, because a merge can change a file neither side did.
    log = _git(root, "log", "--all", "-m", "--format=", "--raw", "--no-abbrev", "-z")
    fields = [field.strip("\n") for field in log.split("\0")]
    blobs: dict[str, str] = {}
    # `:<mode> <mode> <sha> <sha> <status>`, then the path.
    for meta, name in zip(fields, fields[1:], strict=False):
        if meta.startswith(":") and license_names([name]):
            _, mode, _, sha, _ = meta.split()
            if mode.startswith("100"):
                blobs.setdefault(sha, name)
    return {
        f"{name}@{sha[:8]}": _git(root, "cat-file", "blob", sha)
        for sha, name in blobs.items()
    }
