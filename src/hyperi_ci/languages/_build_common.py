# Project:   HyperI CI
# File:      src/hyperi_ci/languages/_build_common.py
# Purpose:   Shared helpers used by per-language build modules
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Toolchain-independent helpers shared by the per-language build modules."""

import hashlib
import struct
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import BinaryIO

from hyperi_ci.common import error, group, info

_ELF_MAGIC = b"\x7fELF"

# Section index escapes for a table too large for the 16-bit header fields:
# the real count and string-table index then live in section 0.
_SHN_XINDEX = 0xFFFF


def human_size(size: int) -> str:
    """Convert bytes to a human-readable size (e.g. 1024 -> "1K")."""
    for unit in ("B", "K", "M", "G"):
        if size < 1024:
            return f"{size}{unit}"
        size //= 1024
    return f"{size}T"


# Each artefact gets one sibling per algorithm. SHA-256 stays for every reader
# that already checks it, and SHA-512 is the strong one.
CHECKSUM_ALGORITHMS = ("sha256", "sha512")
CHECKSUM_SUFFIXES = tuple(f".{name}" for name in CHECKSUM_ALGORITHMS)


def generate_checksums(output_dir: Path) -> None:
    """Write per-binary ``{binary}.sha256`` and ``{binary}.sha512`` files.

    Each sibling holds ``<digest>  <filename>``, the format ``sha256sum -c`` and
    ``sha512sum -c`` expect. One file per binary, not an aggregate, lets
    multi-arch matrix builds upload to the same R2 path without overwriting
    each other.

    Checksum files are never summed themselves, so the call is idempotent.
    """
    count = 0
    for f in sorted(output_dir.iterdir()):
        if not f.is_file() or f.suffix in CHECKSUM_SUFFIXES:
            continue
        data = f.read_bytes()
        for algorithm in CHECKSUM_ALGORITHMS:
            digest = hashlib.new(algorithm, data).hexdigest()
            sum_path = f.with_name(f"{f.name}.{algorithm}")
            sum_path.write_text(f"{digest}  {f.name}\n", encoding="utf-8", newline="\n")
            info(f"Wrote {sum_path.name}")
        count += 1
    if count:
        info(f"Per-binary checksums written ({count} file(s)) to {output_dir}/")


def run_destinations(
    destinations: Iterable[str],
    publishers: dict[str, tuple[str, Callable[[], int]]],
    language: str,
) -> int:
    """Run each destination's publisher in its own log group, stopping at a failure.

    Args:
        destinations: Destination names, in the order to publish.
        publishers: Destination name to ``(group title, publish function)``.
        language: Name used in the unknown-destination error.

    Returns:
        Exit code (0 = success). An unknown destination fails with 1.

    """
    for dest in destinations:
        entry = publishers.get(dest)
        if entry is None:
            error(f"Unknown {language} publish destination: {dest}")
            return 1
        title, publish = entry
        with group(title):
            rc = publish()
        if rc != 0:
            return rc
    return 0


def _elf_section_entry(
    handle: BinaryIO, offset: int, *, is_64: bool, order: str
) -> tuple[int, int, int, int]:
    """Read one section header as ``(name, offset, size, link)``."""
    layout = order + ("IIQQQQI" if is_64 else "IIIIIII")
    handle.seek(offset)
    raw = handle.read(struct.calcsize(layout))
    name, _, _, _, sh_offset, sh_size, sh_link = struct.unpack(layout, raw)
    return name, sh_offset, sh_size, sh_link


def elf_section_names(path: Path) -> set[str]:
    """Return the section names of an ELF file.

    Reads only the header, section table and section-name string table, so a
    large binary costs a few kilobytes of I/O and needs no binutils.

    Args:
        path: File to inspect.

    Returns:
        The section names, or an empty set when the file is missing, not ELF,
        or truncated.

    """
    try:
        with path.open("rb") as handle:
            ident = handle.read(16)
            if len(ident) < 16 or ident[:4] != _ELF_MAGIC:
                return set()
            is_64 = ident[4] == 2
            order = "<" if ident[5] == 1 else ">"
            # Offsets below are relative to the end of e_ident.
            if is_64:
                header = handle.read(48)
                (shoff,) = struct.unpack_from(order + "Q", header, 24)
                shentsize, shnum, shstrndx = struct.unpack_from(
                    order + "HHH", header, 42
                )
            else:
                header = handle.read(36)
                (shoff,) = struct.unpack_from(order + "I", header, 16)
                shentsize, shnum, shstrndx = struct.unpack_from(
                    order + "HHH", header, 30
                )
            if not shoff or not shentsize:
                return set()

            def entry(index: int) -> tuple[int, int, int, int]:
                return _elf_section_entry(
                    handle, shoff + index * shentsize, is_64=is_64, order=order
                )

            if shnum == 0:
                shnum = entry(0)[2]
            if shstrndx == _SHN_XINDEX:
                shstrndx = entry(0)[3]

            _, strtab_offset, strtab_size, _ = entry(shstrndx)
            handle.seek(strtab_offset)
            strtab = handle.read(strtab_size)

            names: set[str] = set()
            for index in range(shnum):
                name_offset = entry(index)[0]
                end = strtab.find(b"\0", name_offset)
                name = strtab[name_offset : end if end >= 0 else None]
                if name:
                    names.add(name.decode("ascii", errors="replace"))
            return names
    except (OSError, struct.error):
        return set()
