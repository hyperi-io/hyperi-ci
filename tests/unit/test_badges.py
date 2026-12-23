# Project:   HyperI CI
# File:      tests/unit/test_badges.py
# Purpose:   The README badge row: which badges, in what order, and the refresh
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

from pathlib import Path
from subprocess import CompletedProcess

import pytest

from hyperi_ci import init
from hyperi_ci.badges import (
    END,
    START,
    RepoFacts,
    badges,
    refresh,
    render,
    unmarked_row,
)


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
            ["CI", "Version", "Licence", "MSRV", "docs.rs"],
            id="public-rust-library",
        ),
        pytest.param(
            RepoFacts("o", "r", True, "rust", False),
            ["CI", "Release", "Licence"],
            id="public-rust-app",
        ),
        pytest.param(
            RepoFacts("o", "r", True, "python", True, "scalo"),
            ["CI", "Version", "Licence", "Python"],
            id="public-python-library",
        ),
        pytest.param(
            RepoFacts("o", "r", True, "typescript", True, "pkg"),
            ["CI", "Version", "Licence"],
            id="public-ts-library",
        ),
        pytest.param(
            RepoFacts("o", "r", True, "golang", False),
            ["CI", "Release", "Licence"],
            id="public-go",
        ),
    ],
)
def test_the_row_follows_kind_and_visibility(
    facts: RepoFacts, expected: list[str]
) -> None:
    assert _alts(facts) == expected


@pytest.mark.parametrize(
    ("license_id", "image"),
    [
        ("BUSL-1.1", "badge/license-BUSL--1.1-blue"),
        ("Apache-2.0", "github/license/o/r"),
        ("", "github/license/o/r"),
    ],
)
def test_the_licence_badge_is_static_for_busl_alone(
    license_id: str, image: str
) -> None:
    row = badges(RepoFacts("o", "r", True, "rust", False, license_id=license_id))
    link = "https://github.com/o/r/blob/main/LICENSE"
    assert row[2] == f"[![Licence](https://img.shields.io/{image})]({link})"


def test_registry_badges_name_the_package() -> None:
    row = badges(RepoFacts("hyperi-io", "grippo-rs", True, "rust", True, "grippo"))
    assert "https://img.shields.io/crates/v/grippo" in row[1]
    assert "https://img.shields.io/crates/msrv/grippo" in row[3]
    assert "https://docs.rs/grippo" in row[4]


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


@pytest.mark.parametrize(
    ("readme", "expected"),
    [
        pytest.param("# T\n\n[![CI](a)](b) [![V](c)](d)\n", True, id="hand-written"),
        pytest.param(f"# T\n\n{START}\n[![CI](a)](b)\n{END}\n", False, id="marked"),
        pytest.param("# T\n\n## Use\n\n[![CI](a)](b)\n", False, id="in-a-section"),
        pytest.param("# T\n\n![diagram](x.svg)\n", False, id="plain-image"),
        pytest.param("", False, id="empty"),
    ],
)
def test_unmarked_row_finds_a_hand_written_badge_row(
    readme: str, expected: bool
) -> None:
    """init leaves a hand-written row alone rather than stacking a second above it."""
    assert unmarked_row(readme) is expected


@pytest.mark.parametrize(
    ("licence", "image"),
    [
        ("Business Source License 1.1\n", "badge/license-BUSL--1.1-blue"),
        ("Apache License\nVersion 2.0\n", "github/license/o/r"),
        (None, "github/license/o/r"),
    ],
)
def test_init_reads_the_licence_file_for_the_badge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, licence: str | None, image: str
) -> None:
    (tmp_path / "README.md").write_text("# T\n", encoding="utf-8")
    if licence is not None:
        (tmp_path / "LICENSE").write_text(licence, encoding="utf-8")
    monkeypatch.setattr(init, "repo_slug", lambda _dir: "o/r")
    public = CompletedProcess([], 0, "PUBLIC\n", "")
    monkeypatch.setattr(init, "run_cmd", lambda *_args, **_kw: public)

    assert init._refresh_badges(tmp_path, "rust")

    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert f"[![Licence](https://img.shields.io/{image})]" in readme
