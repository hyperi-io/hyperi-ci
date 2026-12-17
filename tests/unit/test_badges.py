# Project:   HyperI CI
# File:      tests/unit/test_badges.py
# Purpose:   The README badge row: which badges, in what order, and the refresh
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import pytest

from hyperi_ci.badges import END, START, RepoFacts, badges, refresh, render


def _alts(facts: RepoFacts) -> list[str]:
    return [badge.split("]")[0].removeprefix("[![") for badge in badges(facts)]


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        pytest.param(
            RepoFacts("o", "r", False, "rust", True, "r"), ["CI"], id="private"
        ),
        pytest.param(
            RepoFacts("o", "r", True, "rust", True, "grippo"),
            ["CI", "Version", "Licence", "MSRV", "docs.rs", "OpenSSF Scorecard"],
            id="public-rust-library",
        ),
        pytest.param(
            RepoFacts("o", "r", True, "rust", False),
            ["CI", "Release", "Licence", "OpenSSF Scorecard"],
            id="public-rust-app",
        ),
        pytest.param(
            RepoFacts("o", "r", True, "python", True, "scalo"),
            ["CI", "Version", "Licence", "Python", "OpenSSF Scorecard"],
            id="public-python-library",
        ),
        pytest.param(
            RepoFacts("o", "r", True, "typescript", True, "pkg"),
            ["CI", "Version", "Licence", "OpenSSF Scorecard"],
            id="public-ts-library",
        ),
        pytest.param(
            RepoFacts("o", "r", True, "golang", False),
            ["CI", "Release", "Licence", "OpenSSF Scorecard"],
            id="public-go",
        ),
    ],
)
def test_the_row_follows_kind_and_visibility(
    facts: RepoFacts, expected: list[str]
) -> None:
    assert _alts(facts) == expected
    assert len(badges(facts)) <= 6


def test_registry_badges_name_the_package() -> None:
    row = badges(RepoFacts("hyperi-io", "grippo-rs", True, "rust", True, "grippo"))
    assert "https://img.shields.io/crates/v/grippo" in row[1]
    assert "https://img.shields.io/crates/msrv/grippo" in row[3]
    assert "github.com/hyperi-io/grippo-rs/badge" in row[5]


@pytest.mark.parametrize(
    ("readme", "expected"),
    [
        pytest.param(
            "# Title\n\nBody.\n", "# Title\n\nBLOCK\n\nBody.\n", id="under-h1"
        ),
        pytest.param("Body.\n", "BLOCK\n\nBody.\n", id="no-h1"),
        pytest.param("", "BLOCK\n", id="empty"),
        pytest.param(
            f"# T\n\n{START}\nold\n{END}\n\nBody.\n",
            "# T\n\nBLOCK\n\nBody.\n",
            id="replaces-old-block",
        ),
    ],
)
def test_refresh_puts_the_block_in_one_place(readme: str, expected: str) -> None:
    assert refresh(readme, "BLOCK") == expected


def test_a_refresh_is_stable() -> None:
    facts = RepoFacts("o", "r", True, "rust", False)
    once = refresh("# T\n\nBody.\n", render(facts))
    assert refresh(once, render(facts)) == once
    assert once.count(START) == 1
