#  Project:   HyperI CI
#  File:      tests/unit/test_build_common.py
#  Purpose:   Tests for languages/_build_common.py helpers
#  Language:  Python 3
#
#  License:   Proprietary - HYPERI PTY LIMITED
#  Copyright: (c) 2026 HYPERI PTY LIMITED
"""Unit tests for the shared build helpers."""

import hashlib
from pathlib import Path

import pytest

from hyperi_ci.languages._build_common import (
    elf_section_names,
    generate_checksums,
    human_size,
)


def test_human_size_units() -> None:
    assert human_size(0) == "0B"
    assert human_size(512) == "512B"
    assert human_size(2048) == "2K"
    assert human_size(5 * 1024 * 1024) == "5M"


@pytest.mark.parametrize("algorithm", ["sha256", "sha512"])
def test_generate_checksums_writes_per_binary_files(
    tmp_path: Path, algorithm: str
) -> None:
    for name, content in (
        ("macbash-linux-amd64", b"one"),
        ("macbash-linux-arm64", b"two"),
    ):
        (tmp_path / name).write_bytes(content)

    generate_checksums(tmp_path)

    for name, content in (
        ("macbash-linux-amd64", b"one"),
        ("macbash-linux-arm64", b"two"),
    ):
        digest = hashlib.new(algorithm, content).hexdigest()
        assert (tmp_path / f"{name}.{algorithm}").read_text() == f"{digest}  {name}\n"


@pytest.mark.parametrize("stray", ["stray.sha256", "stray.sha512"])
def test_generate_checksums_never_sums_a_checksum_file(
    tmp_path: Path, stray: str
) -> None:
    (tmp_path / "macbash-linux-amd64").write_bytes(b"a")
    (tmp_path / stray).write_bytes(b"deadbeef  stray\n")

    generate_checksums(tmp_path)

    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [
            "macbash-linux-amd64",
            "macbash-linux-amd64.sha256",
            "macbash-linux-amd64.sha512",
            stray,
        ]
    )


def test_generate_checksums_no_op_on_empty_dir(tmp_path: Path) -> None:
    generate_checksums(tmp_path)
    assert list(tmp_path.iterdir()) == []


class TestElfSectionNames:
    """The section reader behind the BOLT-shipped check (issue #136)."""

    @pytest.mark.parametrize("is_64", [True, False])
    @pytest.mark.parametrize("little", [True, False])
    def test_reads_every_class_and_byte_order(
        self, tmp_path: Path, make_elf, is_64: bool, little: bool
    ) -> None:
        elf = make_elf(
            tmp_path / "bin", [".text", ".note.bolt_info"], is_64=is_64, little=little
        )
        assert elf_section_names(elf) == {".text", ".note.bolt_info", ".shstrtab"}

    def test_a_binary_without_the_note_lacks_it(self, tmp_path: Path, make_elf) -> None:
        elf = make_elf(tmp_path / "bin", [".text", ".comment"])
        assert ".note.bolt_info" not in elf_section_names(elf)

    def test_a_non_elf_file_has_no_sections(self, tmp_path: Path) -> None:
        text = tmp_path / "script.sh"
        text.write_text("#!/bin/sh\n")
        assert elf_section_names(text) == set()

    def test_a_missing_file_has_no_sections(self, tmp_path: Path) -> None:
        assert elf_section_names(tmp_path / "absent") == set()

    def test_a_truncated_elf_has_no_sections(self, tmp_path: Path, make_elf) -> None:
        elf = make_elf(tmp_path / "bin", [".note.bolt_info"])
        elf.write_bytes(elf.read_bytes()[:40])
        assert elf_section_names(elf) == set()
