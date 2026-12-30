# Project:   HyperI CI
# File:      src/hyperi_ci/licence_migrate.py
# Purpose:   Bring a repo to the licence its declared classification ships under
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Bring a repo to the licence its declared classification ships under.

The classification is the human's choice, so this only conforms a repo to it:
the bundle's licence files, the ``License:`` and ``SPDX-License-Identifier``
header lines, the root manifest licence fields, and the ``license.workspace``
line in each Cargo workspace member that sets no licence of its own. A
``private_crates`` classification also sets ``publish = false`` on every crate,
and ``deny.toml`` gets what cargo deny needs to pass the crates' own licence.
A header is changed only where its copyright names HYPERI PTY LIMITED, and a
copied-in directory (``quality.dep_licenses.vendored``) never is.
"""

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import tomlkit

from hyperi_ci.common import run_cmd
from hyperi_ci.licenses import licence_in

# A header block is the top of the file.
_HEADER_LINES = 15

_OURS = re.compile(r"copyright.*HYPERI PTY LIMITED", re.IGNORECASE)
_FORMER_NAME = re.compile(r"copyright.*HYPERSEC PTY", re.IGNORECASE)
_LICENSE_LINE = re.compile(
    r"^(?P<lead>[#/*!;<\-\s]*License:\s+)(?P<value>.+?)"
    r"(?P<tail>\s+-{1,2}\s+HYPERI PTY LIMITED.*)?$"
)
_SPDX_LINE = re.compile(
    r"^(?P<lead>[#/*!;<\-\s]*SPDX-License-Identifier:\s*)(?P<value>\S+)(?P<tail>.*)$"
)
_BUNDLE_FILE = re.compile(r"(LICEN[CS]E|COPYING|COMMERCIAL\.md|AI-TRAINING-POLICY\.md)")

# The year placeholder in a bundle template.
_YEAR = b"<YEAR>"

# Manifest key prefix -> the root file it names and the table the key sits in.
_MANIFESTS = (
    ("workspace.package.", "Cargo.toml", ("workspace", "package")),
    ("package.", "Cargo.toml", ("package",)),
    ("project.", "pyproject.toml", ("project",)),
    (".", "package.json", ()),
)


class MigrateError(RuntimeError):
    """The repo cannot be brought to its licence."""


@dataclass(frozen=True, slots=True)
class Change:
    """One value the migration changes."""

    path: str
    before: str
    after: str


@dataclass(slots=True)
class Migration:
    """Everything a migration would write, and what it leaves for a human."""

    licence: str
    changes: list[Change] = field(default_factory=list)
    writes: dict[str, bytes] = field(default_factory=dict)
    leftovers: list[str] = field(default_factory=list)


def rewrite_header(
    text: str, licence: str, own: frozenset[str]
) -> tuple[str, list[tuple[str, str]]]:
    """Return ``text`` with its header's licence lines set to ``licence``.

    Only a value in ``own`` is replaced: another project's licence on a file
    we copied in stays.

    Returns:
        The new text, and each ``(before, after)`` value changed. Unchanged
        when the header's copyright does not name HYPERI PTY LIMITED.

    """
    lines = text.splitlines(keepends=True)
    head = lines[:_HEADER_LINES]
    if not any(_OURS.search(line) for line in head):
        return text, []
    changed: list[tuple[str, str]] = []
    for i, line in enumerate(head):
        body = line.rstrip("\r\n")
        ending = line[len(body) :]
        match = _SPDX_LINE.match(body) or _LICENSE_LINE.match(body)
        if match is None:
            continue
        value = match["value"].strip()
        if value == licence or value not in own:
            continue
        changed.append((value, licence))
        lines[i] = f"{match['lead']}{licence}{match['tail'] or ''}{ending}"
    return "".join(lines), changed


def former_name_lines(text: str) -> list[int]:
    """Return the licence line numbers of a header under the company's former name.

    The copyright line is a human's to change, so these are listed, never rewritten.
    """
    head = text.splitlines()[:_HEADER_LINES]
    if not any(_FORMER_NAME.search(line) for line in head):
        return []
    return [
        number
        for number, line in enumerate(head, 1)
        if _SPDX_LINE.match(line) or _LICENSE_LINE.match(line)
    ]


def _fields_for(
    name: str, fields: Mapping[str, str]
) -> list[tuple[tuple[str, ...], str, Any]]:
    """Return ``(table path, key, value)`` for the fields manifest ``name`` takes."""
    wanted = []
    for key, raw in fields.items():
        value = json.loads(raw) if raw.startswith("[") else raw
        for prefix, file_name, path in _MANIFESTS:
            if file_name == name and key.startswith(prefix):
                wanted.append((path, key[len(prefix) :], value))
                break
    return wanted


def _with_other_texts(
    bundle: Sequence[str], current: Sequence[str], notice: bool
) -> list[str]:
    """Return the bundle's licence files, and every other file the repo lists.

    A file of the bundle the repo is leaving goes, as BUSL's COMMERCIAL.md does.
    """
    kept = [name for name in current if not _BUNDLE_FILE.fullmatch(name)]
    if notice and not any(fnmatch("NOTICE", name) for name in kept):
        kept.insert(0, "NOTICE")
    files = list(dict.fromkeys([*bundle, *kept]))
    return list(current) if set(files) == set(current) else files


def rewrite_manifest(
    name: str, text: str, fields: Mapping[str, str], *, notice: bool = False
) -> tuple[str, list[tuple[str, str]]]:
    """Return a root manifest with ``fields`` set, comments and layout kept.

    Only tables the manifest already has are touched. Setting one of cargo's
    ``license`` and ``license-file`` drops the other beside it, so only the
    licence just set is left.

    Args:
        name: The manifest's file name.
        text: Its text.
        fields: The outbound entry's manifest values.
        notice: Whether the repo has a root NOTICE, which its package must ship.

    Returns:
        The new text, and each ``(before, after)`` value changed.

    """
    wanted = _fields_for(name, fields)
    changed: list[tuple[str, str]] = []
    if name == "package.json":
        document = json.loads(text)
        for _, key, value in wanted:
            if document.get(key) != value:
                changed.append((str(document.get(key)), str(value)))
                document[key] = value
        return (json.dumps(document, indent=2) + "\n" if changed else text), changed
    document = tomlkit.parse(text)
    keys = {(path, key) for path, key, _ in wanted}
    for path, key, value in wanted:
        table: Any = document
        for part in path:
            table = table.get(part) if table is not None else None
        if table is None:
            continue
        other = {"license-file": "license", "license": "license-file"}.get(key)
        if other and other in table and (path, other) not in keys:
            changed.append((str(table[other]), "(removed)"))
            del table[other]
        current = table.get(key)
        if isinstance(value, list):
            listed = current.unwrap() if isinstance(current, list) else []
            value = _with_other_texts(value, listed, notice)
        if current is None or current.unwrap() != value:
            changed.append((str(current), str(value)))
            table[key] = value
    return (tomlkit.dumps(document) if changed else text), changed


def _workspace_members(root: Path, workspace: Mapping[str, Any]) -> list[str]:
    """Return each member's Cargo.toml relative to ``root``, the root's own left out."""
    excluded = {Path(str(path)) for path in workspace.get("exclude", [])}
    found = set()
    for pattern in workspace.get("members", []):
        if str(pattern) in ("", "."):
            continue
        for path in root.glob(str(pattern)):
            manifest = path / "Cargo.toml"
            if path.relative_to(root) not in excluded and manifest.is_file():
                found.add(manifest.relative_to(root).as_posix())
    return sorted(found)


def _inherits(value: object) -> bool:
    """Return whether a member's licence value is ``{ workspace = true }``."""
    return isinstance(value, Mapping) and value.get("workspace") is True


def inherit_member_licences(
    root: Path, cargo: str
) -> list[tuple[str, str, list[tuple[str, str]]]]:
    """Point each workspace member that sets no licence at the workspace's.

    crates.io wants a licence in every published crate's own manifest, and the
    root's ``[workspace.package]`` value reaches a member only through
    ``license.workspace = true``. A member inheriting the key the root no
    longer sets fails cargo metadata, so that key is renamed in place. A
    member with its own licence keeps it.

    Returns:
        ``(manifest, new text, changes)`` for each member manifest changed.

    Raises:
        MigrateError: A member inherits the old key in a form that cannot be
            renamed in place.

    """
    workspace = tomlkit.parse(cargo).get("workspace")
    if workspace is None:
        return []
    shared = workspace.get("package")
    if shared is None:
        return []
    key = next((k for k in ("license", "license-file") if k in shared), None)
    if key is None:
        return []
    other = "license-file" if key == "license" else "license"
    stale = re.compile(
        rf"^(\s*){re.escape(other)}(?=\s*(?:\.\s*workspace|=\s*\{{\s*workspace)\s*=)",
        re.MULTILINE,
    )
    changed = []
    for name in _workspace_members(root, workspace):
        text = (root / name).read_text(encoding="utf-8")
        member = tomlkit.parse(text)
        package = member.get("package")
        if package is None or key in package:
            continue
        if other not in package:
            package.add(tomlkit.key([key, "workspace"]), True)
            new, before = tomlkit.dumps(member), "None"
        elif _inherits(package[other]):
            new, count = stale.subn(rf"\g<1>{key}", text, count=1)
            if not count:
                raise MigrateError(
                    f"{name} inherits {other} from the workspace, which now sets "
                    f"{key}: change it to {key}.workspace = true"
                )
            before = f"{other}.workspace = true"
        else:
            continue
        changed.append((name, new, [(before, f"{key}.workspace = true")]))
    return changed


def unpublish_crates(
    root: Path, cargo: str, read: Callable[[str], str | None]
) -> list[tuple[str, str, list[tuple[str, str]]]]:
    """Set ``publish = false`` on the root package and each workspace member.

    A crate that sets ``publish`` already keeps it.

    Args:
        root: The repo root.
        cargo: The root Cargo.toml, as the migration leaves it.
        read: Returns a member manifest's text, as the migration leaves it.

    Returns:
        ``(manifest, new text, changes)`` for each manifest changed.

    """
    document = tomlkit.parse(cargo)
    workspace = document.get("workspace")
    names = _workspace_members(root, workspace) if workspace is not None else []
    changed = []
    for name in ["Cargo.toml", *names]:
        text = cargo if name == "Cargo.toml" else read(name)
        if text is None:
            continue
        manifest = tomlkit.parse(text)
        package = manifest.get("package")
        if package is None or "publish" in package:
            continue
        package["publish"] = False
        changed.append((name, tomlkit.dumps(manifest), [("None", "publish = false")]))
    return changed


def rewrite_deny(
    text: str, allow: str | None, private: bool
) -> tuple[str, list[tuple[str, str]]]:
    """Return ``deny.toml`` with its ``[licenses]`` passing the crates' own licence.

    Args:
        text: The current deny.toml.
        allow: The crates' licence, added to ``allow`` when missing.
        private: Set ``private.ignore``, so unpublished crates are skipped.

    Returns:
        The new text, and each ``(before, after)`` value changed.

    """
    document = tomlkit.parse(text)
    if "licenses" not in document:
        document["licenses"] = tomlkit.table()
    table: Any = document["licenses"]
    changed: list[tuple[str, str]] = []
    if allow:
        if "allow" not in table:
            table["allow"] = tomlkit.array()
        if allow not in table["allow"].unwrap():
            table["allow"].append(allow)
            changed.append(("not in [licenses] allow", allow))
    if private:
        if "private" not in table:
            entry = tomlkit.inline_table()
            entry["ignore"] = True
            table["private"] = entry
            changed.append(("None", "private = { ignore = true }"))
        elif table["private"].get("ignore") is not True:
            changed.append(
                (str(table["private"].get("ignore")), "private.ignore = true")
            )
            table["private"]["ignore"] = True
    return (tomlkit.dumps(document) if changed else text), changed


def _gh(*args: str) -> bytes:
    result = run_cmd(["gh", "api", *args], check=False, capture=True)
    if result.returncode != 0:
        raise MigrateError(f"gh api {args[-1]}: {result.stderr.strip()}")
    return result.stdout.encode("utf-8")


def fetch_bundle(source: str) -> dict[str, bytes]:
    """Return the licence files of bundle ``source`` (``owner/repo[/dir]``) at HEAD.

    Raises:
        MigrateError: gh failed, or the bundle holds no licence file.

    """
    owner, repo, *rest = source.strip("/").split("/")
    where = f"repos/{owner}/{repo}/contents" + "".join(f"/{part}" for part in rest)
    listing = json.loads(_gh(where))
    names = [
        str(entry["name"])
        for entry in listing
        if entry.get("type") == "file" and _BUNDLE_FILE.match(str(entry["name"]))
    ]
    if not names:
        raise MigrateError(f"{source} holds no licence file")
    raw = "Accept: application/vnd.github.raw+json"
    return {name: _gh("-H", raw, f"{where}/{name}") for name in names}


def _with_year(template: bytes, current: bytes | None) -> bytes:
    """Fill ``<YEAR>``, keeping the year a matching copy already carries."""
    if _YEAR not in template:
        return template
    pattern = rb"(\d{4})".join(re.escape(part) for part in template.split(_YEAR))
    found = re.fullmatch(pattern, current or b"", re.DOTALL)
    year = found.group(1) if found else str(datetime.now(UTC).year).encode()
    return template.replace(_YEAR, year)


def _read(path: Path, written: bytes | None) -> str | None:
    try:
        return written.decode("utf-8") if written else path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def plan(
    root: Path,
    files: Iterable[str],
    entry: Mapping[str, Any],
    own: Iterable[str],
    vendored: Iterable[str] = (),
    fetch: Callable[[str], dict[str, bytes]] = fetch_bundle,
) -> Migration:
    """Work out what bringing ``root`` to its outbound ``entry`` would write.

    Args:
        root: The repo root.
        files: The repo's tracked files, relative to ``root``.
        entry: The classification's outbound entry from licensing.yaml.
        own: HyperI's own licences, the only header values replaced.
        vendored: Copied-in directories, never touched.
        fetch: Returns a bundle's licence files by name.

    Returns:
        The migration. Nothing is written.

    Raises:
        MigrateError: The classification has no licence to migrate to, or it
            accepts the one the repo has.

    """
    licences = list(entry.get("licences") or ())
    if not licences or licences[0] == "inherit":
        raise MigrateError(
            "a fork keeps its upstream licence, so there is nothing to do"
        )
    licence_file = root / "LICENSE"
    text = _read(licence_file, None) if licence_file.is_file() else None
    current = licence_in(text or "")
    if current in licences[1:]:
        raise MigrateError(
            f"LICENSE is {current}, which this classification accepts, so there is "
            "nothing to do"
        )
    migration = Migration(licences[0])
    ours = frozenset(own)
    skip = tuple(f"{path.rstrip('/')}/" for path in vendored)
    names = sorted(name for name in files if not name.startswith(skip))

    def record(name: str, content: bytes, changed: Iterable[tuple[str, str]]) -> None:
        migration.writes[name] = content
        migration.changes += [Change(name, before, after) for before, after in changed]

    if bundle := entry.get("bundle"):
        for name, template in sorted(fetch(str(bundle)).items()):
            current = (root / name).read_bytes() if (root / name).is_file() else None
            content = _with_year(template, current)
            if content != current:
                record(
                    name,
                    content,
                    [("differs" if current else "missing", "bundle copy")],
                )

    notice = "NOTICE" in names
    for name in ("Cargo.toml", "pyproject.toml", "package.json"):
        text = _read(root / name, None) if (root / name).is_file() else None
        if text is not None:
            fields = entry.get("manifest") or {}
            new, changed = rewrite_manifest(name, text, fields, notice=notice)
            if changed:
                record(name, new.encode("utf-8"), changed)

    if (root / "Cargo.toml").is_file():
        cargo = _read(root / "Cargo.toml", migration.writes.get("Cargo.toml"))
        for name, new, changed in inherit_member_licences(root, cargo or ""):
            record(name, new.encode("utf-8"), changed)
        private = bool(entry.get("private_crates"))
        if private:
            for name, new, changed in unpublish_crates(
                root,
                cargo or "",
                lambda name: _read(root / name, migration.writes.get(name)),
            ):
                record(name, new.encode("utf-8"), changed)
        deny = (
            _read(root / "deny.toml", None) if (root / "deny.toml").is_file() else None
        )
        if deny is not None:
            fields = entry.get("manifest") or {}
            allow = fields.get("workspace.package.license") or fields.get(
                "package.license"
            )
            new, changed = rewrite_deny(deny, allow, private)
            if changed:
                record("deny.toml", new.encode("utf-8"), changed)

    former: list[str] = []
    for name in names:
        text = _read(root / name, migration.writes.get(name))
        if text is None:
            continue
        new, changed = rewrite_header(text, migration.licence, ours)
        if changed:
            record(name, new.encode("utf-8"), changed)
        former += [f"{name}:{number}" for number in former_name_lines(new)]

    # The licence migrated to is still right wherever it shows, so it's no leftover.
    replaced = sorted(({c.before for c in migration.changes} & ours) - {licences[0]})
    if replaced:
        alternatives = "|".join(re.escape(licence) for licence in replaced)
        mention = re.compile(rf"(?<![\w.-])(?:{alternatives})(?![\w.-])")
        for name in names:
            text = _read(root / name, migration.writes.get(name)) or ""
            for number, line in enumerate(text.splitlines(), 1):
                if mention.search(line):
                    migration.leftovers.append(f"{name}:{number}")
    migration.leftovers += [line for line in former if line not in migration.leftovers]
    return migration


def apply(root: Path, migration: Migration) -> None:
    """Write every file the migration changes."""
    for name, content in migration.writes.items():
        (root / name).write_bytes(content)


def tracked_files(root: Path) -> list[str]:
    """Return the repo's tracked files, relative to ``root``.

    Raises:
        MigrateError: ``root`` is not a git checkout.

    """
    result = run_cmd(
        ["git", "-C", str(root), "ls-files", "-z"], check=False, capture=True
    )
    if result.returncode != 0:
        raise MigrateError(f"{root} is not a git checkout")
    return [name for name in result.stdout.split("\0") if name]
