# Project:   HyperI CI
# File:      src/hyperi_ci/lockdown.py
# Purpose:   Swap the repos that call hyperi-ci between public and private
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Lockdown: take the repos that call hyperi-ci private together, and back.

A public repo can't call a private repo's reusable workflows, so when
hyperi-ci goes private every public caller has to follow it. Runners follow
visibility on their own (public on GitHub's free runners, private on ARC for
x64), so the swap is visibility alone.

The callers are derived, never listed: a public repo whose workflows name
``hyperi-io/hyperi-ci/``. Each repo taken private carries the ``TOPIC`` repo
topic, so ``off`` restores exactly those.

GHCR packages keep their visibility when the linked repo changes, but a
package first pushed from a private repo starts private, so every check also
names a container package that isn't public.
"""

from dataclasses import dataclass

from hyperi_ci.common import error, info, success, warn
from hyperi_ci.gh import RepoFileError, gh_api, gh_run, read_repo_file

TOPIC = "hyperi-lockdown"

# A workflow naming this calls hyperi-ci's workflows or composite actions.
CALLER_MARKER = "hyperi-io/hyperi-ci/"

# The org profile repo: private hides the org page from the public.
NEVER = frozenset({".github"})

# Packages meant to stay off the public registry.
PRIVATE_PACKAGES = frozenset({"infra-softether/softether-vpn", "ci-test-ghcr"})


class LockdownError(RuntimeError):
    """GitHub could not answer a question lockdown depends on."""


@dataclass(frozen=True, slots=True)
class Repo:
    """One org repo as lockdown sees it.

    Attributes:
        full_name: ``owner/name``.
        private: Whether the repo is private.
        topics: The repo's topics.

    """

    full_name: str
    private: bool
    topics: tuple[str, ...]

    @property
    def name(self) -> str:
        """Return the repo name without its owner."""
        return self.full_name.split("/", 1)[1]

    @property
    def locked(self) -> bool:
        """Return True when lockdown took this repo private."""
        return TOPIC in self.topics


def _paged(endpoint: str) -> tuple[list[dict], str]:
    """Fetch every page of a list endpoint as one list, with gh's error."""
    result = gh_api([endpoint, "--paginate", "--slurp"])
    if not isinstance(result.data, list):
        return [], result.reason or f"{endpoint} returned no list"
    items: list[dict] = []
    for page in result.data:
        if isinstance(page, list):
            items.extend(entry for entry in page if isinstance(entry, dict))
    return items, ""


def org_repos(org: str) -> list[Repo]:
    """List the org's unarchived repos with visibility and topics.

    Args:
        org: The GitHub org.

    Returns:
        Every unarchived repo.

    Raises:
        LockdownError: The listing failed, so no repo can be judged.

    """
    data, reason = _paged(f"orgs/{org}/repos?per_page=100&type=all")
    if reason:
        raise LockdownError(reason)
    repos: list[Repo] = []
    for entry in data:
        if entry.get("archived"):
            continue
        repos.append(
            Repo(
                full_name=str(entry.get("full_name", "")),
                private=bool(entry.get("private")),
                topics=tuple(entry.get("topics") or ()),
            )
        )
    return repos


def calls_hyperi_ci(full_name: str) -> bool:
    """Return True when any workflow in the repo names hyperi-ci's.

    Args:
        full_name: ``owner/name``.

    Returns:
        True when a file under ``.github/workflows`` contains ``CALLER_MARKER``.

    Raises:
        RepoFileError: A workflow file could not be read.

    """
    listing = gh_api([f"repos/{full_name}/contents/.github/workflows"])
    if not isinstance(listing.data, list):
        return False
    for entry in listing.data:
        path = entry.get("path", "") if isinstance(entry, dict) else ""
        if not path.endswith((".yml", ".yaml")):
            continue
        text = read_repo_file(full_name, path)
        if text and CALLER_MARKER in text:
            return True
    return False


def public_callers(org: str, repos: list[Repo]) -> list[Repo]:
    """Return the public repos that call hyperi-ci, the ones ``on`` takes private.

    Args:
        org: The GitHub org.
        repos: The org's repos.

    Returns:
        Public callers, minus ``NEVER`` and hyperi-ci itself.

    """
    home = f"{org}/hyperi-ci"
    found: list[Repo] = []
    for repo in repos:
        if repo.private or repo.name in NEVER or repo.full_name == home:
            continue
        try:
            if calls_hyperi_ci(repo.full_name):
                found.append(repo)
        except RepoFileError:
            # Unreadable workflows can't be judged, so the repo stays as it is.
            continue
    return found


def set_visibility(full_name: str, *, private: bool) -> str:
    """Make a repo private or public.

    Args:
        full_name: ``owner/name``.
        private: True for private, False for public.

    Returns:
        gh's error, or "" on success.

    """
    result = gh_run(
        [
            "repo",
            "edit",
            full_name,
            "--visibility",
            "private" if private else "public",
            "--accept-visibility-change-consequences",
        ],
        check=False,
    )
    return "" if result.returncode == 0 else (result.stderr or "").strip()


def set_topic(full_name: str, *, present: bool) -> str:
    """Add or remove ``TOPIC`` on a repo.

    Args:
        full_name: ``owner/name``.
        present: True adds the topic, False removes it.

    Returns:
        gh's error, or "" on success.

    """
    flag = "--add-topic" if present else "--remove-topic"
    result = gh_run(["repo", "edit", full_name, flag, TOPIC], check=False)
    return "" if result.returncode == 0 else (result.stderr or "").strip()


def nonpublic_packages(org: str) -> list[tuple[str, str]]:
    """Return GHCR container packages that aren't public, as (name, visibility).

    Args:
        org: The GitHub org.

    Returns:
        Each non-public package outside ``PRIVATE_PACKAGES``. A failed listing
        is reported as one ``("<listing>", reason)`` row, never as none found.

    """
    packages, reason = _paged(
        f"orgs/{org}/packages?package_type=container&per_page=100"
    )
    if reason:
        return [("<listing>", reason)]
    rows: list[tuple[str, str]] = []
    for package in packages:
        name = str(package.get("name", ""))
        visibility = str(package.get("visibility", ""))
        if visibility != "public" and name not in PRIVATE_PACKAGES:
            rows.append((name, visibility))
    return rows


def _named(org: str, repos: list[Repo], names: list[str]) -> list[Repo]:
    """Return the repos ``names`` asks for, by name or ``owner/name``."""
    wanted = {name if "/" in name else f"{org}/{name}" for name in names}
    return [repo for repo in repos if repo.full_name in wanted]


def _report_packages(org: str) -> int:
    """Name every GHCR container package that isn't public, 1 when any."""
    rows = nonpublic_packages(org)
    for name, visibility in rows:
        error(f"GHCR package {name} is {visibility}, and every package stays public")
    if not rows:
        success("Every GHCR container package is public")
    return 1 if rows else 0


def status(org: str) -> int:
    """Print the locked repos, the public callers and any non-public package.

    Args:
        org: The GitHub org.

    Returns:
        0, or 1 when a GHCR package isn't public.

    """
    repos = org_repos(org)
    locked = [repo for repo in repos if repo.locked]
    callers = public_callers(org, repos)
    info(f"Locked down ({len(locked)}): {', '.join(r.name for r in locked) or 'none'}")
    for repo in locked:
        if not repo.private:
            warn(f"{repo.name} carries {TOPIC} but is public")
    info(
        f"Public callers ({len(callers)}): {', '.join(r.name for r in callers) or 'none'}"
    )
    return _report_packages(org)


def lock(org: str, names: list[str], *, dry_run: bool) -> int:
    """Take the public callers, or ``names``, private and tag each one.

    Args:
        org: The GitHub org.
        names: Repos to take private. Empty takes every public caller.
        dry_run: Print what would change and change nothing.

    Returns:
        0 when every repo moved, 1 when any failed or a package isn't public.

    """
    repos = org_repos(org)
    targets = _named(org, repos, names) if names else public_callers(org, repos)
    targets = [repo for repo in targets if repo.name not in NEVER]
    failed = 0
    for repo in targets:
        if dry_run:
            info(f"would take {repo.full_name} private")
            continue
        # The topic goes first, so a repo the flip half-did is still found by off.
        reason = set_topic(repo.full_name, present=True) or set_visibility(
            repo.full_name, private=True
        )
        if reason:
            error(f"{repo.full_name}: {reason}")
            failed += 1
        else:
            success(f"{repo.full_name} is private")
    return 1 if failed else _report_packages(org)


def unlock(org: str, names: list[str], *, dry_run: bool) -> int:
    """Return the tagged repos, or ``names`` among them, to public and untag them.

    Args:
        org: The GitHub org.
        names: Repos to make public. Empty takes every repo carrying ``TOPIC``.
        dry_run: Print what would change and change nothing.

    Returns:
        0 when every repo moved, 1 when any failed or a package isn't public.

    """
    locked = [repo for repo in org_repos(org) if repo.locked]
    targets = _named(org, locked, names) if names else locked
    failed = 0
    for repo in targets:
        if dry_run:
            info(f"would make {repo.full_name} public")
            continue
        reason = set_visibility(repo.full_name, private=False) or set_topic(
            repo.full_name, present=False
        )
        if reason:
            error(f"{repo.full_name}: {reason}")
            failed += 1
        else:
            success(f"{repo.full_name} is public")
    return 1 if failed else _report_packages(org)
