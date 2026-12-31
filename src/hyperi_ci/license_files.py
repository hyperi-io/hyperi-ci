# Project:   HyperI CI
# File:      src/hyperi_ci/license_files.py
# Purpose:   Read and set the licence our file headers and manifests name
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Read and set the licence our file headers and manifests name.

Every function takes text and returns text, so a dry run and a write are the
same code. The caller says which values may be replaced, because somebody
else's licence on a file we copied in must stay.
"""

import json
import re
import tomllib
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import tomlkit
import yaml

MANIFESTS = ("Cargo.toml", "pyproject.toml", "package.json")

# A header block is near the top of the file, below a shebang or a banner.
_HEADER_LINES = 40
# Past this a line is minified code or data, and the patterns are slow on it.
_LINE_CHARS = 500

_OURS = re.compile(r"copyright.*HYPERI PTY LIMITED", re.IGNORECASE)
# A line that opens with a notice needs no year: `Copyright The Fast Authors`.
_COPYRIGHT = re.compile(
    r"\bcopyright\b.*(\d{4}|\(c\))"
    r"|^\W*(SPDX-FileCopyrightText:|copyright\s+[^\W\d]|\u00a9|\(c\)\s*\d{4})",
    re.IGNORECASE,
)
_FORMER_NAME = re.compile(r"copyright.*HYPERSEC", re.IGNORECASE)
# The value is one id or a whole expression, and the rest of the line stays.
_LICENSE_LINE = re.compile(
    r"^(?P<lead>[#/*!;<\-\s]*(?:License:\s+|SPDX-License-Identifier:\s*))"
    r"(?P<value>\w[\w.+-]*\w(?: (?:AND|OR|WITH) \w[\w.+-]*\w)*)(?P<tail>.*)$"
)
# The right edge of a boxed header, or an aligned comment close.
_EDGE = re.compile(r"\s{2,}([*#|/]+|-->)\s*")

_LICENSING = re.compile(r"^licensing:[ \t]*(#.*)?\r?\n", re.MULTILINE)
_MOVES = re.compile(r"^  moves:[ \t]*(\[\][ \t]*)?(#.*)?\r?\n", re.MULTILINE)

# A value that points at the LICENSE file can't disagree with it.
_FILE = "file:"
_NPM_POINTER = "SEE LICENSE IN LICENSE"

type Replace = Callable[[str | None], bool]


@dataclass(frozen=True, slots=True)
class Header:
    """The licence lines in a file header that names us.

    Attributes:
        named: Line number and the licence it names.
        shared: The header names another holder too, or our former name.

    """

    named: tuple[tuple[int, str], ...]
    shared: bool


def _head(text: str) -> list[str]:
    lines = text.splitlines()[:_HEADER_LINES]
    return [line if len(line) <= _LINE_CHARS else "" for line in lines]


def _license_lines(head: Iterable[str]) -> list[tuple[int, str]]:
    return [
        (number, match["value"])
        for number, line in enumerate(head, 1)
        if (match := _LICENSE_LINE.match(line))
    ]


def header_licenses(text: str) -> list[str]:
    """Return each licence a file header names, whoever holds the copyright."""
    return [value for _, value in _license_lines(_head(text))]


def read_header(text: str) -> Header | None:
    """Return a file's header licence lines, None when the header isn't ours."""
    head = _head(text)
    former = any(_FORMER_NAME.search(line) for line in head)
    if not former and not any(_OURS.search(line) for line in head):
        return None
    others = [x for x in head if _COPYRIGHT.search(x) and not _OURS.search(x)]
    return Header(tuple(_license_lines(head)), former or bool(others))


def set_header(text: str, lines: Iterable[int], licence: str) -> str:
    """Return ``text`` with ``licence`` on each header line number in ``lines``."""
    out = text.splitlines(keepends=True)
    for number in lines:
        line = out[number - 1]
        body = line.rstrip("\r\n")
        match = _LICENSE_LINE.match(body)
        if match is None:
            continue
        tail = match["tail"]
        if edge := _EDGE.fullmatch(tail):
            width = len(match["value"]) + len(tail.rstrip()) - len(licence)
            tail = " " + edge[1].rjust(max(width - 1, 1))
        out[number - 1] = f"{match['lead']}{licence}{tail}{line[len(body) :]}"
    return "".join(out)


def parse(name: str, text: str) -> None:
    """Raise ValueError for a manifest that isn't valid TOML or JSON."""
    if name == "package.json":
        json.loads(text)
    else:
        tomlkit.parse(text)


def _tables(name: str, document: Any) -> list[Any]:
    paths = {
        "Cargo.toml": (("workspace", "package"), ("package",)),
        "pyproject.toml": (("project",),),
    }[name]
    found = []
    for path in paths:
        table = document
        for part in path:
            table = table.get(part) if table is not None else None
        if table is not None:
            found.append(table)
    return found


def _value(table: Any) -> str | None:
    raw = table.get("license")
    if isinstance(raw, Mapping):
        if raw.get("workspace") is True:
            return f"{_FILE}LICENSE"
        return str(raw["text"]) if "text" in raw else f"{_FILE}{raw.get('file')}"
    if raw is not None:
        return str(raw)
    file = table.get("license-file")
    if file is None:
        return None
    return f"{_FILE}LICENSE" if isinstance(file, Mapping) else f"{_FILE}{file}"


def manifest_values(name: str, text: str) -> list[str | None]:
    """Return the licence each table of a manifest names, None where one names none.

    A licence file reads as ``file:<path>``, and one inherited from the
    workspace as the root's LICENSE.
    """
    if name == "package.json":
        document = json.loads(text)
        if not isinstance(document, dict):
            return []
        value = document.get("license")
        return [None if value is None else str(value)]
    return [_value(table) for table in _tables(name, tomlkit.parse(text))]


def identity(name: str, text: str) -> dict[str, Any]:
    """Return the parts of a manifest's package that say whose it is."""
    if name == "package.json":
        document = json.loads(text)
        package = document if isinstance(document, dict) else {}
    else:
        table = "package" if name == "Cargo.toml" else "project"
        package = tomllib.loads(text).get(table, {})
    says = {"name", "author", "authors", "maintainers", "homepage", "repository"}
    says |= {"urls", "version", "edition", "license", "description"}
    return {
        key: value for key, value in package.items() if key in says - {"description"}
    }


def agrees(value: str, spellings: Collection[str]) -> bool:
    """Return True for a manifest value that names one of ``spellings`` or LICENSE."""
    pointed = value.startswith(_FILE) and Path(value[len(_FILE) :]).name == "LICENSE"
    return value in spellings or value == _NPM_POINTER or pointed


def set_manifest(name: str, text: str, value: str, replace: Replace) -> str:
    """Return a manifest with ``value`` where ``replace`` accepts the current one.

    Comments and layout stay. Cargo takes ``license`` or ``license-file``, so
    setting one drops the other.

    Args:
        name: The manifest's file name.
        text: Its text.
        value: The licence, or ``file:<path>`` for Cargo's ``license-file``.
        replace: Says whether a current value, None for none, may be replaced.

    """
    if name == "package.json":
        return _set_package_json(text, value, replace)
    document = tomlkit.parse(text)
    changed = False
    for table in _tables(name, document):
        if not replace(_value(table)):
            continue
        new, other = "license", "license-file"
        if value.startswith(_FILE):
            new, other = other, new
        if name == "Cargo.toml" and other in table:
            del table[other]
        table[new] = value.removeprefix(_FILE)
        changed = True
    return tomlkit.dumps(document) if changed else text


def _set_package_json(text: str, value: str, replace: Replace) -> str:
    document = json.loads(text)
    if not isinstance(document, dict):
        return text
    current = document.get("license")
    if not replace(None if current is None else str(current)):
        return text
    wanted = {**document, "license": value}
    quoted = json.dumps(value)
    # A nested table can have the same key, so the edit that reads back as the
    # file with only its licence changed is the right one.
    for key in re.finditer(r'"license"\s*:\s*(?="|\{|\[|null)', text):
        end = json.JSONDecoder().raw_decode(text, key.end())[1]
        new = text[: key.end()] + quoted + text[end:]
        if json.loads(new) == wanted:
            return new
    for key in re.finditer(r'(\s*)"(?:version|name)"\s*:\s*"[^"]*"', text):
        new = f'{text[: key.end()]},{key[1]}"license": {quoted}{text[key.end() :]}'
        if json.loads(new) == wanted:
            return new
    return json.dumps(wanted, indent=2, ensure_ascii=False) + "\n"


def plain_license(text: str, value: str) -> str:
    """Return a pyproject.toml whose ``license`` table is the string ``value``.

    PEP 639 deprecates the table, and a build backend rejects one beside
    ``license-files``.
    """
    document = tomlkit.parse(text)
    table: Any = document.get("project")
    if table is None or not isinstance(table.get("license"), Mapping):
        return text
    table["license"] = value
    return tomlkit.dumps(document)


def set_license_files(text: str, files: Sequence[str], missing: Sequence[str]) -> str:
    """Return a pyproject.toml whose ``license-files`` names every licence file.

    Args:
        text: The current pyproject.toml.
        files: All of them, for a project with no list, whose defaults go as
            soon as it has one.
        missing: The ones a project's own list leaves out.

    """
    document = tomlkit.parse(text)
    table: Any = document["project"]
    current = table.get("license-files")
    if isinstance(current, list):
        listed = current.unwrap()
        more = [name for name in missing if name not in listed]
        if not more:
            return text
        table["license-files"] = [*listed, *more]
        return tomlkit.dumps(document)
    table["license-files"] = list(files)
    wanted = tomlkit.dumps(document)
    # tomlkit can only add a key at the table's end, far from `license`.
    start = text.find("[project]")
    beside = re.compile(r"^license\s*=[^\r\n]*(\r?\n)", re.MULTILINE)
    if start < 0 or (found := beside.search(text, start)) is None:
        return wanted
    line = f"license-files = {json.dumps(list(files))}{found[1]}"
    new = text[: found.end()] + line + text[found.end() :]
    try:
        same = tomllib.loads(new) == tomllib.loads(wanted)
    except tomllib.TOMLDecodeError:
        return wanted
    return new if same else wanted


def drop_license_files(text: str, gone: Collection[str], kept: Collection[str]) -> str:
    """Return a pyproject.toml whose ``license-files`` still match a file each.

    PEP 639 fails a build on an entry that matches none.

    Args:
        text: The current pyproject.toml.
        gone: The files beside it that go.
        kept: The ones that stay.

    """
    document = tomlkit.parse(text)
    table: Any = document.get("project")
    listed = table.get("license-files") if table is not None else None
    if not isinstance(listed, list):
        return text
    stale = [
        i
        for i, x in enumerate(listed)
        if any(fnmatchcase(name, str(x)) for name in gone)
        and not any(fnmatchcase(name, str(x)) for name in kept)
    ]
    for index in reversed(stale):
        del listed[index]
    return tomlkit.dumps(document) if stale else text


def drop_license_classifiers(text: str) -> str:
    """Return a pyproject.toml without ``License ::`` classifiers.

    PEP 639 makes one beside a ``license`` expression an error.
    """
    document = tomlkit.parse(text)
    table: Any = document.get("project")
    listed = table.get("classifiers") if table is not None else None
    if listed is None:
        return text
    stale = [i for i, x in enumerate(listed) if str(x).startswith("License ::")]
    for index in reversed(stale):
        del listed[index]
    return tomlkit.dumps(document) if stale else text


def workspace_members(root: Path, cargo: str, files: Collection[str]) -> list[str]:
    """Return each workspace member's Cargo.toml, the root's left out.

    Args:
        root: The repo root.
        cargo: Its Cargo.toml.
        files: The repo's own files. A member outside them was copied in, or is
            outside the repo.

    """
    workspace: Any = tomlkit.parse(cargo).get("workspace")
    if workspace is None:
        return []
    excluded = {Path(str(path)) for path in workspace.get("exclude", [])}
    found = set()
    for pattern in workspace.get("members", []):
        if str(pattern) in ("", "."):
            continue
        for path in root.glob(str(pattern)):
            folder = path.relative_to(root)
            manifest = (folder / "Cargo.toml").as_posix()
            if folder not in excluded and manifest in files:
                found.add(manifest)
    return sorted(found)


def inherit_license(cargo: str, member: str) -> str:
    """Return a member manifest that inherits the workspace's licence.

    crates.io wants a licence in every published crate, and the root's value
    reaches one only through ``license.workspace = true``. A member with its own
    licence keeps it. One inheriting the key the root doesn't set moves to the
    one it does, because cargo fails on it.
    """
    root: Any = tomlkit.parse(cargo)
    shared = root.get("workspace", {}).get("package", {})
    key = next((k for k in ("license", "license-file") if k in shared), None)
    document = tomlkit.parse(member)
    package: Any = document.get("package")
    if key is None or package is None or key in package:
        return member
    other = "license-file" if key == "license" else "license"
    if other not in package:
        package.add(tomlkit.key([key, "workspace"]), True)
        return tomlkit.dumps(document)
    # tomlkit can't rename a key in place, which keeps its comment.
    inherited = re.compile(
        rf"^(\s*){other}(?=\s*(?:\.\s*workspace|=\s*\{{\s*workspace)\s*=)", re.MULTILINE
    )
    return inherited.sub(rf"\g<1>{key}", member, count=1)


def unpublish(member: str) -> str:
    """Return a crate manifest with ``publish = false``, unless it sets ``publish``."""
    document = tomlkit.parse(member)
    package: Any = document.get("package")
    if package is None or "publish" in package:
        return member
    package["publish"] = False
    return tomlkit.dumps(document)


def drop_from_deny(text: str, ids: Collection[str]) -> str:
    """Return a deny.toml that no longer allows ``ids``."""
    document = tomlkit.parse(text)
    allowed: Any = document.get("licenses", {}).get("allow", [])
    stale = [i for i, x in enumerate(allowed) if str(x) in ids]
    for index in reversed(stale):
        del allowed[index]
    return tomlkit.dumps(document) if stale else text


def with_move(config: str, move: Mapping[str, str]) -> str:
    """Return a ``.hyperi-ci.yaml`` with ``move`` first under ``licensing.moves``.

    PyYAML would drop every comment on a rewrite, so it's inserted as text.

    Raises:
        ValueError: The file's layout has no place this can put it.

    """
    lines = [f"{key}: {json.dumps(value)}" for key, value in move.items()]
    item = "".join(f"    {'- ' if not i else '  '}{x}\n" for i, x in enumerate(lines))
    before = yaml.safe_load(config) or {}
    licensing = before.get("licensing") or {}
    listed = licensing.get("moves") if isinstance(licensing, Mapping) else 0
    if not isinstance(listed or [], list) or listed == 0:
        raise ValueError("the config's `licensing` isn't a block with a list of moves")
    listed = listed or []
    wanted = {**before, "licensing": {**licensing, "moves": [dict(move), *listed]}}
    body = config if not config or config.endswith("\n") else f"{config}\n"
    if "moves" in licensing:
        new = _MOVES.sub(
            lambda m: (m[0] if listed else "  moves:\n") + item, body, count=1
        )
    elif "licensing" in before:
        new = _LICENSING.sub(lambda m: f"{m[0]}  moves:\n{item}", body, count=1)
    else:
        new = f"{body}\nlicensing:\n  moves:\n{item}"
    try:
        same = yaml.safe_load(new) == wanted
    except yaml.YAMLError:
        same = False
    if not same:
        raise ValueError(
            "the config's `licensing` has no place for a record, so write it as a "
            "plain block with two-space indents first"
        )
    return new


def allow_in_deny(text: str, allow: str | None, *, private: bool) -> str:
    """Return a deny.toml whose ``[licenses]`` passes the repo's own crates.

    Args:
        text: The current deny.toml.
        allow: The crates' licence id, None for crates that name a file.
        private: Skip unpublished crates, which have no id cargo deny knows.

    """
    document = tomlkit.parse(text)
    if "licenses" not in document:
        document["licenses"] = tomlkit.table()
    table: Any = document["licenses"]
    changed = False
    if allow and allow not in table.get("allow", []):
        if "allow" not in table:
            table["allow"] = tomlkit.array()
        table["allow"].append(allow)
        changed = True
    if private and table.get("private", {}).get("ignore") is not True:
        if "private" not in table:
            table["private"] = tomlkit.inline_table()
        table["private"]["ignore"] = True
        changed = True
    return tomlkit.dumps(document) if changed else text
