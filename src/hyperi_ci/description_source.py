# Project:   HyperI CI
# File:      src/hyperi_ci/description_source.py
# Purpose:   One description, resolved once, for every registry that wants one
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Resolve the one-line project description that every destination duplicates.

PyPI, crates.io, npm, the OCI image label, GHCR's package page and the GitHub
repo blurb all ask for the same sentence. The manifest is the source, not a new
config key, because ``cargo publish`` refuses without ``[package] description``
and PyPI and npm render theirs from the manifest, so a config key would be a
fourth place to disagree.

Resolution order:

1. ``.hyperi-ci.yaml`` ``description``, the committed hero text where a project
   sets it: a string, or a ``headline`` and optional ``subline``. A one-line
   destination takes them joined by a space.
2. The manifest's top-level description, chosen by detected language.
3. The GitHub repo description, which ``docker/metadata-action`` uses by
   default.
4. Nothing, which is reported and never silently blank.

A Cargo workspace has no repo-level description of its own, as ``[package]``
lives in each member and they differ. ``[workspace.package] description`` is
the repo-level answer, and cargo accepts it whether or not any member inherits
it with ``description.workspace = true``.
"""

import json
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from hyperi_ci.common import run_cmd
from hyperi_ci.config import CIConfig
from hyperi_ci.detect import detect_language
from hyperi_ci.version_source import load_toml

_HERO_KEYS = frozenset({"headline", "subline"})


class HeroConfigError(ValueError):
    """``description`` in ``.hyperi-ci.yaml`` holds a shape it can't take."""


@dataclass(frozen=True, slots=True)
class Hero:
    """The hero text ``.hyperi-ci.yaml`` ``description`` declares.

    Attributes:
        headline: The first sentence.
        subline: The optional second sentence, empty when there is none.
    """

    headline: str
    subline: str = ""

    @property
    def line(self) -> str:
        """Return headline and subline joined by a space, for one-line fields."""
        return f"{self.headline} {self.subline}".rstrip()


def _clean(value: object) -> str | None:
    """Collapse a manifest value to a single-line description, or reject it."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text or None


def declared_hero(config: CIConfig) -> Hero | None:
    """Read the hero text from ``.hyperi-ci.yaml`` ``description``.

    Args:
        config: Merged CI configuration.

    Returns:
        The hero, or None when the key is unset or empty.

    Raises:
        HeroConfigError: The value is neither a string nor a mapping of
            ``headline`` and optional ``subline``, or the mapping has no
            headline.

    """
    value = config.setting("description")
    if value is None or isinstance(value, str):
        text = _clean(value)
        return Hero(text) if text else None
    if not isinstance(value, Mapping):
        raise HeroConfigError(
            f"description must be a string or a headline/subline mapping, "
            f"not {type(value).__name__}"
        )
    unknown = sorted(str(key) for key in value if key not in _HERO_KEYS)
    if unknown:
        raise HeroConfigError(
            f"description takes only headline and subline, not {', '.join(unknown)}"
        )
    headline = _clean(value.get("headline"))
    if not headline:
        raise HeroConfigError("description sets a mapping with no headline")
    return Hero(headline, _clean(value.get("subline")) or "")


def _python_description(path: Path) -> str | None:
    """PEP 621 ``[project] description``, else Poetry's."""
    data = load_toml(path)
    project = data.get("project")
    if isinstance(project, dict):
        found = _clean(project.get("description"))
        if found:
            return found
    poetry = data.get("tool", {}).get("poetry")
    if isinstance(poetry, dict):
        return _clean(poetry.get("description"))
    return None


def _rust_description(path: Path) -> str | None:
    """``[package] description``, falling back to the workspace-level one.

    A virtual manifest has no ``[package]`` at all, and a member that sets
    ``description.workspace = true`` parses as a table rather than a string.
    Both resolve to ``[workspace.package]``.
    """
    data = load_toml(path)
    workspace = _clean(data.get("workspace", {}).get("package", {}).get("description"))
    package = data.get("package")
    if isinstance(package, dict):
        found = _clean(package.get("description"))
        if found:
            return found
    return workspace


def _node_description(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return _clean(data.get("description")) if isinstance(data, dict) else None


# Routed by detected language, as the manifest owning the published artefact
# describes it (a Rust binary with a Python wrapper takes the Cargo one). Go is
# absent because go.mod carries no description.
_MANIFESTS: dict[str, tuple[str, Callable[[Path], str | None]]] = {
    "python": ("pyproject.toml", _python_description),
    "rust": ("Cargo.toml", _rust_description),
    "typescript": ("package.json", _node_description),
    "javascript": ("package.json", _node_description),
}


def manifest_description(root: Path | None = None) -> tuple[str, str] | None:
    """Read the repo-level description from the project's own manifest.

    Args:
        root: Project root. Defaults to cwd.

    Returns:
        ``(description, manifest_filename)``, or None when the language has no
        such field (Go) or the field is absent.

    """
    base = root or Path.cwd()
    language = detect_language(base)
    entry = _MANIFESTS.get(language or "")
    if entry is None:
        return None
    filename, reader = entry
    path = base / filename
    if not path.is_file():
        return None
    found = reader(path)
    return (found, filename) if found else None


# The host in full, or `notgithub.com` would be asked about on GitHub.
_GITHUB_REMOTE = re.compile(
    r"(?:\w+://)?(?:[^@/]+@)?(?:www\.)?github\.com(?::\d+/|[:/])"
    r"(?P<slug>[^/]+/[^/]+?)(?:\.git)?/?",
    re.IGNORECASE,
)


def repo_slug(cwd: Path | None = None) -> str | None:
    """Resolve ``owner/name``, from CI's env or the git remote.

    ``GITHUB_REPOSITORY`` exists only inside Actions, so a local
    ``describe --check`` reads the remote.
    """
    return os.environ.get("GITHUB_REPOSITORY", "").strip() or remote_slug(cwd)


def remote_slug(cwd: Path | None = None) -> str | None:
    """Return the ``owner/name`` on GitHub this checkout belongs to.

    It's ``origin``, or the remote git is set to push to when both have the same
    owner, as after a repo is replaced. Another owner's is a fork.
    """
    origin = _github_slug(_git_line(["remote", "get-url", "origin"], cwd))
    branch = _git_line(["symbolic-ref", "--quiet", "--short", "HEAD"], cwd)
    # Not the remote a branch tracks, which can be a template's.
    remote = branch and _git_line(["config", f"branch.{branch}.pushRemote"], cwd)
    remote = remote or _git_line(["config", "remote.pushDefault"], cwd)
    # git takes a URL there too, and one can hold a password.
    if not origin or remote not in _git_line(["remote"], cwd).split():
        return origin
    pushed = _github_slug(_git_line(["remote", "get-url", "--push", remote], cwd))
    same = pushed is not None and _owner(pushed) == _owner(origin)
    return pushed if same else origin


def _github_slug(url: str) -> str | None:
    found = _GITHUB_REMOTE.fullmatch(url)
    return found["slug"] if found else None


def _owner(slug: str) -> str:
    return slug.partition("/")[0].casefold()


def _git_line(args: list[str], cwd: Path | None) -> str:
    """Return what a git command prints, "" when it fails or git isn't installed."""
    where = str(cwd) if cwd else None
    try:
        result = run_cmd(["git", *args], capture=True, check=False, cwd=where)
    except FileNotFoundError:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def github_description(
    repo: str | None = None, *, cwd: Path | None = None
) -> str | None:
    """Read the description GitHub shows for the repo.

    ``docker/metadata-action`` falls back to it.
    """
    target = repo or repo_slug(cwd)
    if not target:
        return None
    result = run_cmd(
        ["gh", "repo", "view", target, "--json", "description", "-q", ".description"],
        capture=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return _clean(result.stdout.strip())


def readme_hero(root: Path | None = None) -> str | None:
    """Return the prose of the first two paragraphs under the README's title.

    Badge, image and HTML lines are skipped and bold markers dropped, so a
    headline and subline set on separate lines still read as one text.

    Args:
        root: Project root. Defaults to cwd.

    Returns:
        The collapsed text, or None when there is no README.md or no ``#`` title.

    """
    path = (root or Path.cwd()) / "README.md"
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    title = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if title is None:
        return None
    paragraphs: list[list[str]] = []
    for raw in lines[title + 1 :]:
        line = raw.strip()
        if line.startswith(("#", "```")):
            break
        if not line or line.startswith(("[![", "![", "<")):
            if paragraphs and paragraphs[-1]:
                paragraphs.append([])
            continue
        if not paragraphs:
            paragraphs.append([])
        paragraphs[-1].append(line.replace("**", "").replace("__", ""))
        if len([p for p in paragraphs if p]) > 2:
            break
    prose = [line for para in paragraphs[:2] for line in para]
    return " ".join(" ".join(prose).split()) or None


def hero_drift(
    hero: Hero, *, root: Path | None = None, about: str | None
) -> list[tuple[str, str | None]]:
    """Name each surface whose text differs from the declared hero.

    The manifest and the GitHub About must equal the one-line form. The README
    must carry it under its title. A surface the project lacks is not drift.

    Args:
        hero: The declared hero text.
        root: Project root. Defaults to cwd.
        about: The GitHub About, or None when it could not be read.

    Returns:
        ``(surface, found)`` pairs, empty when every surface agrees.

    """
    base = root or Path.cwd()
    drift: list[tuple[str, str | None]] = []
    manifest = manifest_description(base)
    if manifest and manifest[0] != hero.line:
        drift.append((manifest[1], manifest[0]))
    if (base / "README.md").is_file():
        readme = readme_hero(base)
        if readme is None or hero.line not in readme:
            drift.append(("README.md", readme))
    if about is not None and about != hero.line:
        drift.append(("GitHub About", about))
    return drift


def resolve_description(
    config: CIConfig | None = None,
    *,
    root: Path | None = None,
    repo: str | None = None,
    allow_github: bool = True,
) -> tuple[str, str] | None:
    """Resolve the project description and say where it came from.

    Args:
        config: Merged CI configuration, for the declared hero text.
        root: Project root. Defaults to cwd.
        repo: ``owner/name`` for the GitHub fallback.
        allow_github: Set False to skip the network lookup.

    Returns:
        ``(description, source)`` where source is ``.hyperi-ci.yaml``, a
        manifest filename, or ``GitHub``. None when nothing declares one.

    Raises:
        HeroConfigError: ``description`` holds a shape it can't take.

    """
    if config is not None:
        hero = declared_hero(config)
        if hero:
            return hero.line, ".hyperi-ci.yaml"

    from_manifest = manifest_description(root)
    if from_manifest:
        return from_manifest

    if allow_github:
        from_github = github_description(repo, cwd=root)
        if from_github:
            return from_github, "GitHub"

    return None
