# Project:   HyperI CI
# File:      tests/unit/test_crate_shape.py
# Purpose:   What a Rust repo ships, read without cargo
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Which Rust releases run no PGO, so they skip the PGO and BOLT jobs (#1038, #1050)."""

from pathlib import Path

import pytest

from hyperi_ci.crate_shape import (
    CONVENTIONAL_WORKLOAD_SCRIPT,
    crate_only,
    declares_binaries,
    plain_release_reason,
    ships_bindings,
    uses_kani,
)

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


_PROOF = "#[cfg(kani)]\nmod proofs {\n    #[kani::proof]\n    fn holds() {}\n}\n"
_MEMBERS = '[workspace]\nmembers = ["crates/*"]\n'


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param({"Cargo.toml": _LIB, "src/lib.rs": _PROOF}, True, id="proof"),
        pytest.param(
            {"Cargo.toml": _LIB, "tests/k.rs": "#[cfg(kani)]\n"}, True, id="cfg-tests"
        ),
        pytest.param(
            {"Cargo.toml": _LIB + "[package.metadata.kani]\n"}, True, id="package-meta"
        ),
        pytest.param(
            {"Cargo.toml": _MEMBERS + "[workspace.metadata.kani]\n"},
            True,
            id="workspace-meta",
        ),
        pytest.param(
            {
                "Cargo.toml": _MEMBERS,
                "crates/a/Cargo.toml": _LIB,
                "crates/a/src/lib.rs": _PROOF,
            },
            True,
            id="member-proof",
        ),
        pytest.param(
            {"Cargo.toml": _LIB, "src/lib.rs": "fn kani() {}\n"}, False, id="no-harness"
        ),
        pytest.param(
            {"Cargo.toml": _LIB, "benches/k.rs": _PROOF}, False, id="outside-src-tests"
        ),
        pytest.param({"Cargo.toml": "[package\n"}, False, id="unreadable"),
        pytest.param({"pyproject.toml": _MATURIN}, False, id="not-rust"),
    ],
)
def test_kani_harnesses_are_found(
    tmp_path: Path, files: dict[str, str], expected: bool
) -> None:
    assert uses_kani(_tree(tmp_path, files)) is expected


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


_SCRIPT = {CONVENTIONAL_WORKLOAD_SCRIPT: "#!/bin/bash\n"}
_BIN = {"Cargo.toml": _LIB, "src/main.rs": ""}


def _pgo(body: str) -> dict[str, str]:
    return {".hyperi-ci.yaml": f"build:\n  rust:\n    optimize:\n      pgo:\n{body}"}


@pytest.mark.parametrize(
    ("files", "reason"),
    [
        (_BIN | _SCRIPT, ""),
        (_BIN | _pgo("        workload_cmd: ./bench\n"), ""),
        (_BIN | _pgo("        enabled: true\n        workload_cmd: ./bench\n"), ""),
        ({"Cargo.toml": _LIB, "py/pyproject.toml": _MATURIN} | _SCRIPT, ""),
        (_BIN, "no PGO workload"),
        (_BIN | _pgo("        enabled: true\n"), "no PGO workload"),
        (_BIN | _pgo('        workload_cmd: ""\n'), "no PGO workload"),
        (_BIN | _SCRIPT | _pgo("        enabled: false\n"), "enabled is false"),
        (
            _BIN
            | {".hyperi-ci.yaml": "build:\n  rust:\n    optimize:\n      pgo: on\n"},
            "no PGO workload",
        ),
        ({"Cargo.toml": _LIB} | _SCRIPT, "no bin target and no maturin binding"),
        ({"pyproject.toml": _MATURIN} | _SCRIPT, ""),
        ({}, ""),
    ],
    ids=[
        "script",
        "workload-cmd",
        "enabled-with-cmd",
        "binding-with-script",
        "no-workload",
        "enabled-without-workload",
        "empty-workload-cmd",
        "turned-off",
        "pgo-not-a-mapping",
        "crate",
        "not-rust",
        "empty",
    ],
)
def test_a_release_builds_plain_when_it_runs_no_pgo(
    tmp_path: Path, files: dict[str, str], reason: str
) -> None:
    found = plain_release_reason(_tree(tmp_path, files))
    assert (found == "") if not reason else (reason in found)
