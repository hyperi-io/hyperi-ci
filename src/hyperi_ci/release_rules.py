# Project:   HyperI CI
# File:      src/hyperi_ci/release_rules.py
# Purpose:   Commit-type -> version-bump SSoT (semantic-release defaults)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Resolve the version bump a commit type implies.

The source of truth is semantic-release's own default-release-rules
(`@semantic-release/commit-analyzer/lib/default-release-rules.js`). There is no
per-repo override: CI tags every repo with the central config, so a repo's own
release config would only make this prediction disagree with the tag.

The pre-push gate (`hyperi-ci push`) and the commit-msg hook mirror the rules
so they predict semantic-release's bump without a Node install. When git is
unavailable or there is no prior tag the caller treats the result as "no
prediction" and fails open - see :mod:`hyperi_ci.quality.predicted_bump`.

The default rules (commit-analyzer, semantic-release 26):

    breaking (``!``, or a ``breaking_line``)         -> major
    feat                                             -> minor
    fix                                              -> patch
    perf                                             -> patch
    everything else                                  -> no release

``hotfix`` / ``sec`` / ``security`` do not release on their own: ship a
security patch as ``fix(security): ...``.

``revert`` is left out of the map, because its type alone releases nothing. The
message ``git revert`` writes, with ``This reverts commit <sha>.``, is a patch.
"""

# predict-version loads this file by path on the runner's python3, which may predate 3.14.
from __future__ import annotations

import re

# Bump precedence, low -> high.
_BUMP_ORDER = {"none": 0, "patch": 1, "minor": 2, "major": 3}

# Mirror of @semantic-release/commit-analyzer default-release-rules.js
# (semantic-release 26). `breaking` is handled structurally in
# classify_commit (a `!` marker or a breaking line beats any type).
_SEMREL_DEFAULT_BUMP: dict[str, str] = {
    "feat": "minor",
    "fix": "patch",
    "perf": "patch",
    "FEAT": "minor",
    "FIX": "patch",
}

# The conventionalcommits preset's header pattern: a type with no space, colon,
# bracket or `!` in it, any scope, and a space after the colon.
_HEADER_RE = re.compile(r"(?P<type>[^\s:()!]*)(?:\(.*\))?!?: ")
# Matched apart, because a later `): ` in the subject hides the `!` from the above.
_BREAKING_HEADER_RE = re.compile(r"[^\s:()!]*(?:\(.*\))?!: ")
# conventional-commits-parser's note pattern, matched line by line.
_BREAKING_LINE_RE = re.compile(r"(?:\*\s+)?BREAKING[ -]CHANGE:", re.IGNORECASE)
# A `-- text --` line. The parser reads everything below it as that field's value.
_FIELD_LINE_RE = re.compile(r"-(?=.*\w).*-\r?$", re.ASCII)
# The preset's pattern for the message `git revert` writes.
_REVERT_RE = re.compile(
    r"revert:?\s.+?This reverts commit \w*\.", re.IGNORECASE | re.DOTALL
)


def default_type_bump() -> dict[str, str]:
    """Return a fresh copy of the semantic-release default type->bump map."""
    return dict(_SEMREL_DEFAULT_BUMP)


def breaking_line(message: str) -> str:
    """Return the first line after the subject that makes a major, or empty."""
    for line in message.strip("\r\n").split("\n")[1:]:
        if _FIELD_LINE_RE.match(line):
            break
        if _BREAKING_LINE_RE.match(line):
            return line.strip()
    return ""


def classify_commit(message: str, type_bump: dict[str, str] | None = None) -> str:
    """Return the bump a single commit implies.

    ``none`` / ``patch`` / ``minor`` / ``major``. A breaking marker (``!`` on
    any type, or a ``breaking_line``) is a major regardless of type.
    """
    if type_bump is None:
        type_bump = _SEMREL_DEFAULT_BUMP
    if breaking_line(message):
        return "major"
    message = message.lstrip("\r\n")
    if _BREAKING_HEADER_RE.match(message):
        return "major"
    if _REVERT_RE.match(message):
        return "patch"
    m = _HEADER_RE.match(message)
    return type_bump.get(m.group("type"), "none") if m else "none"


def releases(commit_type: str, type_bump: dict[str, str] | None = None) -> bool:
    """Return True when ``commit_type`` alone triggers a release (bump != none)."""
    if type_bump is None:
        type_bump = _SEMREL_DEFAULT_BUMP
    return type_bump.get(commit_type, "none") != "none"
