# Project:   HyperI CI
# File:      tests/unit/test_lockdown.py
# Purpose:   Tests for the lockdown repo selection
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Lockdown picks which repos go private and which come back.

The GitHub calls are exercised against the live org by hand. These cover
the selection that decides what those calls touch.
"""

import pytest

from hyperi_ci import lockdown
from hyperi_ci.lockdown import TOPIC, Repo

ORG = "hyperi-io"


def _repo(name: str, *, private: bool = False, topics: tuple[str, ...] = ()) -> Repo:
    return Repo(f"{ORG}/{name}", private, topics)


class TestRepo:
    @pytest.mark.parametrize(
        ("topics", "locked"),
        [((), False), (("rust",), False), ((TOPIC,), True), (("rust", TOPIC), True)],
    )
    def test_locked_follows_the_topic(
        self, topics: tuple[str, ...], locked: bool
    ) -> None:
        assert _repo("scalo-rs", topics=topics).locked is locked

    def test_name_drops_the_owner(self) -> None:
        assert _repo("dfe-loader").name == "dfe-loader"


class TestNamed:
    def test_bare_and_full_names_both_match(self) -> None:
        repos = [_repo("dfe-loader"), _repo("scalo-rs"), _repo("merrow")]
        picked = lockdown._named(ORG, repos, ["dfe-loader", f"{ORG}/merrow"])
        assert [r.name for r in picked] == ["dfe-loader", "merrow"]

    def test_unknown_name_matches_nothing(self) -> None:
        assert lockdown._named(ORG, [_repo("dfe-loader")], ["no-such-repo"]) == []

    def test_other_org_is_not_matched(self) -> None:
        assert lockdown._named(ORG, [_repo("dfe-loader")], ["acme/dfe-loader"]) == []


class TestPublicCallers:
    def test_private_never_and_home_are_skipped_without_a_lookup(self) -> None:
        # None of these reaches GitHub: each is excluded before the workflow read.
        repos = [
            _repo("dfe-engine", private=True),
            _repo(".github"),
            _repo("hyperi-ci"),
        ]
        assert lockdown.public_callers(ORG, repos) == []
