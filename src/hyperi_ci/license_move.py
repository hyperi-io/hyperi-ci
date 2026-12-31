# Project:   HyperI CI
# File:      src/hyperi_ci/license_move.py
# Purpose:   Decide whether a repo's licence is changing, and which way
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Decide whether a repo's licence is changing, and which way.

The rules are in ``config/license-policy.yaml``. A text is known by the hash of
its words and punctuation in order, so one with a clause cut out is unknown.
Every licence matcher tried still names an edited text.
"""

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

_QUOTES = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'"})
# What a template, a wrapped copy and a Markdown copy lay out differently.
_LAYOUT = frozenset("-=*_#>|`\u2013\u2014\u2022")
_TOKEN = re.compile(r"[^\W_]+|[^\w\s]|_")
_YEARS = r"\d{4}(?: ?- ?\d{4})?"


class Move(StrEnum):
    """How a repo's licence compares with the one it should have."""

    SAME = "same"
    WIDEN = "widen"
    TIGHTEN = "tighten"
    SWAP = "swap"
    FIRST_CLOSED = "first-closed"
    FIRST_GIVEN = "first-given"
    UNKNOWN = "unknown"

    @property
    def needs_user(self) -> bool:
        """Return True for a move only the user may approve."""
        return self not in (Move.SAME, Move.FIRST_CLOSED)


@dataclass(frozen=True, slots=True)
class Policy:
    """The held licence rules.

    Attributes:
        levels: Licence id to its level: 0 closed, 1 source available, 2 open.
        texts: Text hash to the licence id it is.
        owners: Whole copyright lines that are ours, ``{years}`` for the years.

    """

    levels: Mapping[str, int]
    texts: Mapping[str, str]
    owners: tuple[str, ...]


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text.removeprefix("\ufeff"))
    text = text.translate(_QUOTES).casefold()
    return text.replace("``", '"').replace("''", '"')


def _line(text: str) -> str:
    return " ".join(_plain(text).strip(" \t*#>|`").split())


def is_owner_line(line: str, owners: Iterable[str]) -> bool:
    """Return True for a whole copyright line of ours, or a licence's placeholder."""
    plain = _line(line)
    for owner in owners:
        before, marker, after = _line(owner).partition("{years}")
        years = _YEARS if marker else ""
        if re.fullmatch(re.escape(before) + years + re.escape(after), plain):
            return True
    return False


def text_hash(text: str, owners: Iterable[str]) -> str:
    """Return the hash of a licence's words and punctuation, owner lines set aside."""
    owners = tuple(owners)
    body = "\n".join(x for x in text.splitlines() if not is_owner_line(x, owners))
    tokens = [t for t in _TOKEN.findall(_plain(body)) if t not in _LAYOUT]
    return hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()


def recognise(text: str, policy: Policy) -> str | None:
    """Return the licence ``text`` is, word for word, else None."""
    return policy.texts.get(text_hash(text, policy.owners))


def decide(has: str | None, wants: str, policy: Policy, *, named: bool) -> Move:
    """Return the move from the licence a repo has to the one it should have.

    Args:
        has: The licence its LICENSE is, None when it has no LICENSE.
        wants: The licence it should have.
        policy: The held rules.
        named: Whether anything in the repo names a licence other than ``wants``,
            which a repo with no LICENSE can still do in its history, a manifest
            or a header.

    Returns:
        The move. A licence with no level is unknown.

    """
    to = policy.levels.get(wants)
    if to is None:
        return Move.UNKNOWN
    if has is None:
        return Move.FIRST_CLOSED if to == 0 and not named else Move.FIRST_GIVEN
    level = policy.levels.get(has)
    if level is None:
        return Move.UNKNOWN
    if has == wants:
        return Move.SAME
    if level == to:
        return Move.SWAP
    return Move.WIDEN if to > level else Move.TIGHTEN
