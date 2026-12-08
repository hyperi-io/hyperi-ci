# Project:   HyperI CI
# File:      tests/unit/test_crate_shape.py
# Purpose:   What a Rust repo ships, read without cargo
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Which Rust repos ship source alone, so a release skips PGO and BOLT (#1038)."""

from pathlib import Path

import pytest

from hyperi_ci.crate_shape import crate_only, declares_binaries, ships_bindings

_LIB = '[package]\nname = "lib"\nversion = "0.1.0"\n'
_MATURIN = '[build-system]\nbuild-backend = "maturin"\n'


def _tree(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"Cargo.toml": _LIB, "src/lib.rs": ""}, False),
        ({"Cargo.toml": _LIB, "src/main.rs": ""}, True),
        ({"Cargo.toml": _LIB, "src/bin/tool.rs": ""}, True),
        ({"Cargo.toml": _LIB, "src/bin/tool/main.rs": ""}, True),
        ({"Cargo.toml": _LIB, "src/bin/README.md": ""}, False),
        ({"Cargo.toml": _LIB + '[[bin]]\nname = "x"\npath = "x.rs"\n'}, True),
        (
            {
                "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n',
                "crates/a/Cargo.toml": _LIB,
                "crates/b/Cargo.toml": _LIB,
            },
            False,
        ),
        (
            {
                "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n',
                "crates/a/Cargo.toml": _LIB,
                "crates/cli/Cargo.toml": _LIB,
                "crates/cli/src/main.rs": "",
            },
            True,
        ),
        (
            {
                "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\nexclude = ["crates/demo"]\n',
                "crates/a/Cargo.toml": _LIB,
                "crates/demo/Cargo.toml": _LIB,
                "crates/demo/src/main.rs": "",
            },
            False,
        ),
        ({"Cargo.toml": "[package\n"}, True),
        (
            {
                "Cargo.toml": '[workspace]\nmembers = ["a"]\n',
                "a/Cargo.toml": "not toml [",
            },
            True,
        ),
        (
            {
                "Cargo.toml": _LIB + '[workspace]\nmembers = [".", "a"]\n',
                "a/Cargo.toml": _LIB,
            },
            False,
        ),
        (
            {
                "Cargo.toml": '[package]\nname = "x"\n[workspace]\nmembers = ["."]\n',
                "src/main.rs": "",
            },
            True,
        ),
        ({"Cargo.toml": '[workspace]\nmembers = ["/abs/*"]\n'}, True),
        ({}, False),
    ],
    ids=[
        "lib",
        "main-rs",
        "bin-file",
        "bin-dir",
        "bin-dir-no-rust",
        "bin-table",
        "workspace-libs",
        "workspace-member-bin",
        "workspace-excluded-bin",
        "unreadable-root",
        "unreadable-member",
        "dot-member-libs",
        "dot-member-bin",
        "absolute-member",
        "no-cargo",
    ],
)
def test_binaries_are_found_the_way_cargo_finds_them(
    tmp_path: Path, files: dict[str, str], expected: bool
) -> None:
    assert declares_binaries(_tree(tmp_path, files)) is expected


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"py/pyproject.toml": _MATURIN}, True),
        (
            {
                "py/pyproject.toml": '[build-system]\nbuild-backend = "hatchling.build"\n'
            },
            False,
        ),
        ({"pyproject.toml": _MATURIN}, False),
        ({"a/b/pyproject.toml": _MATURIN}, False),
        ({"py/pyproject.toml": "not toml ["}, False),
        (
            {
                "py/pyproject.toml": _MATURIN,
                ".hyperi-ci.yaml": "build:\n  python_bindings:\n    enabled: false\n",
            },
            False,
        ),
        (
            {".hyperi-ci.yaml": "build:\n  python_bindings:\n    paths: [bindings]\n"},
            True,
        ),
        ({}, False),
    ],
    ids=[
        "maturin",
        "other-backend",
        "repo-root",
        "two-down",
        "unreadable",
        "turned-off",
        "listed",
        "none",
    ],
)
def test_bindings_are_found_where_the_build_finds_them(
    tmp_path: Path, files: dict[str, str], expected: bool
) -> None:
    assert ships_bindings(_tree(tmp_path, files)) is expected


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"Cargo.toml": _LIB}, True),
        ({"Cargo.toml": _LIB, "src/main.rs": ""}, False),
        ({"Cargo.toml": _LIB, "py/pyproject.toml": _MATURIN}, False),
        ({"pyproject.toml": _MATURIN}, False),
    ],
    ids=["crate", "binary", "binding", "not-rust"],
)
def test_crate_only_needs_neither(
    tmp_path: Path, files: dict[str, str], expected: bool
) -> None:
    assert crate_only(_tree(tmp_path, files)) is expected
