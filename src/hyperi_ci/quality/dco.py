# Project:   HyperI CI
# File:      src/hyperi_ci/quality/dco.py
# Purpose:   DCO 1.1 sign-off check on pull request commits in general-oss repos
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Require a ``Signed-off-by`` from each commit's author on general-oss PRs.

General-oss repos (Apache-2.0 or MIT, published by HyperI) take outside
contributions under DCO 1.1. Every non-merge commit in a pull request must
carry ``Signed-off-by: <author name> <author email>``. Internal, product and
fork repos have no inbound rule, so the check skips them.
"""

import os
from pathlib import Path

from hyperi_ci.classification import resolve_checkout
from hyperi_ci.commit_range import git_out, resolve_range
from hyperi_ci.common import error, info, success, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.quality_common import resolve_tool_mode

TOOL = "dco"

FIX = "git rebase --signoff <base>, then push the branch"

_FIELD = "\x1f"
_RECORD = "\x1e"
_FORMAT = f"%H{_FIELD}%an <%ae>{_FIELD}%(trailers:key=Signed-off-by,valueonly,separator=%x1f){_RECORD}"
# GitHub's noreply address for a GitHub App's commits: <id>+<app>[bot]@...
_BOT_EMAIL = "[bot]@users.noreply.github.com>"


def unsigned(git_range: str, root: Path) -> list[tuple[str, str]]:
    """Return ``(sha, author)`` for each non-merge commit its author never signed off.

    A GitHub App's commits (Renovate, Dependabot) are skipped: a bot is not a
    person who can certify the DCO.
    """
    out = git_out(["log", "--no-merges", f"--format={_FORMAT}", git_range], root)
    missing = []
    for record in out.split(_RECORD):
        sha, _, rest = record.strip().partition(_FIELD)
        if not sha:
            continue
        author, _, trailers = rest.partition(_FIELD)
        signers = {s.strip() for s in trailers.split(_FIELD)}
        if author.endswith(_BOT_EMAIL):
            continue
        if author not in signers:
            missing.append((sha, author))
    return missing


def run(config: CIConfig, *, root: Path | None = None) -> int:
    """Check the pull request's commits for DCO sign-offs, returning the exit code."""
    root = root or Path.cwd()
    mode = resolve_tool_mode("dco", config, default="blocking")
    if mode == "disabled":
        info(f"  {TOOL}: disabled")
        return 0
    resolution, _ = resolve_checkout(root)
    if resolution.effective != "general-oss":
        info(f"  {TOOL}: not required for a {resolution.effective} repo")
        return 0
    if os.environ.get("GITHUB_EVENT_NAME") != "pull_request":
        info(f"  {TOOL}: checked on pull requests only")
        return 0

    emit = warn if mode == "warn" else error
    git_range, _commits, resolved = resolve_range()
    if not resolved or git_range is None:
        emit(f"  {TOOL}: could not resolve the pull request's commits to check")
        return 1 if mode == "blocking" else 0
    missing = unsigned(git_range, root)
    if not missing:
        success(f"  {TOOL}: every commit in {git_range} is signed off by its author")
        return 0
    for sha, author in missing:
        emit(f"  {TOOL}: commit {sha[:12]} has no 'Signed-off-by: {author}'")
    emit(f"  {TOOL}: DCO 1.1 needs each author's own sign-off. Fix: {FIX}")
    return 1 if mode == "blocking" else 0
