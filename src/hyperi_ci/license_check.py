# Project:   HyperI CI
# File:      src/hyperi_ci/license_check.py
# Purpose:   Compare a repo with the licence standard, and align what differs
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Compare a repo with the licence standard, and align what differs.

:func:`inspect` works out every difference and what would fix it, and writes
nothing. :func:`align` writes those fixes. Neither ever changes a repo's
licence: where the one it has isn't the one it should have, the report says so
and holds no fix at all.
"""

import os
import re
import tomllib
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from hyperi_ci import classification, license_files, license_packages, license_texts
from hyperi_ci.common import run_cmd
from hyperi_ci.gh import RepoFileError, read_repo_file
from hyperi_ci.license_move import decide, is_owner_line, recognise, text_hash
from hyperi_ci.license_repo import (
    NONE,
    DeclaredClass,
    Published,
    RepoReadError,
    declared_class,
    history_texts,
    license_names,
    local_name,
    newest_move,
    published,
)
from hyperi_ci.license_rules import SPDX_SOURCE, License, Rules, load_rules, spdx_text
from hyperi_ci.project_config import find_config, lookup, read_project_config

LICENSE = "LICENSE"
NOTICE = license_texts.NOTICE

# Test data and samples hold licence files and headers that aren't the repo's.
_SAMPLES = frozenset({"tests", "test", "fixtures", "testdata", "examples"})
_COPIED = frozenset({"third_party", "vendor", "node_modules"})

# What was true when it was written stays as it was.
_HISTORY = re.compile(r"(CHANGELOG|CHANGES|HISTORY|RELEASE)", re.IGNORECASE)

_HOLDER_LINE = re.compile(r"\bcopyright\b.*(\d{4}|\(c\))", re.IGNORECASE)
_NAMES_US = re.compile(r"\b(hyperi|hypersec)\b", re.IGNORECASE)
_PLACEHOLDER = re.compile(r"[<\[]")
# LICENSE-MICROSOFT.txt beside files of ours covers some of them, not all.
# How many of an unknown text's differences `check` prints.
_PLACES = 5
_FOR_A_PART = re.compile(r"[a-z]+[-_]", re.IGNORECASE)
_IMAGE_LABEL = re.compile(
    r"(org\.opencontainers\.image\.licenses[\"']?\s*[=:]\s*[\"']?)([\w.+-]+)"
)
_BADGE = re.compile(r"(shields\.io/badge/licen[cs]e-)((?:[^-\s)]|--)+)(-)", re.I)
# What the template repo's own sync puts above a file, untrue in any other repo.
_SYNC_LINE = re.compile(r"\A(?:<!--|#) DO NOT EDIT\. Published from [^\n]*\n")
_YEAR = re.compile(r"\b(20\d{2})\b")

# Past this a file is data, and no header or manifest is near it.
_MAX_BYTES = 2 * 1024 * 1024
_PASSES = 4


class Level(StrEnum):
    """Whether a finding fails the check."""

    ERROR = "error"
    NOTE = "note"


class Status(StrEnum):
    """What the check says about the repo as a whole."""

    ALIGNED = "aligned"
    DIFFERS = "differs"
    NEEDS_USER = "needs-user"
    REPORTED = "reported"


@dataclass(frozen=True, slots=True)
class Finding:
    """One difference from the standard.

    Attributes:
        rule: Which rule, as a short name.
        path: The file, "" for the repo.
        text: What is wrong.
        line: Its line, 0 for the whole file.
        level: Whether it fails the check.
        aligns: ``licenses align`` fixes it.

    """

    rule: str
    path: str
    text: str
    line: int = 0
    level: Level = Level.ERROR
    aligns: bool = False


@dataclass(frozen=True, slots=True)
class Template:
    """A file whose text is fetched only when it's written.

    Attributes:
        source: The repo folder it comes from, or ``spdx``.
        name: Its name there, or the SPDX id.
        year: The year for the owner line.
        known: The hash its text must have, "" for one the rules don't pin.

    """

    source: str
    name: str
    year: int
    known: str = ""


@dataclass(slots=True)
class Report:
    """What :func:`inspect` found.

    Attributes:
        repo: ``owner/name``, or the folder's name with no remote.
        class_name: The class it declares, "" for none.
        class_source: Where that was declared.
        has: The licence it has, "" for none, a hash for an unknown text.
        wants: The licence it should have, "" when it's only reported.
        move: How the two compare, "" when it's only reported.
        status: The answer.
        findings: Every difference.
        writes: Path to the text a fix gives it.
        links: Path to the link target a fix gives it.
        removes: Paths a fix deletes.

    """

    repo: str
    class_name: str
    class_source: str
    has: str = ""
    wants: str = ""
    move: str = ""
    status: Status = Status.ALIGNED
    findings: list[Finding] = field(default_factory=list)
    writes: dict[str, str | Template] = field(default_factory=dict)
    links: dict[str, str] = field(default_factory=dict)
    removes: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        """0 aligned, 1 has differences, 3 a licence move that needs the user."""
        if self.status is Status.NEEDS_USER:
            return 3
        return int(any(f.level is Level.ERROR for f in self.findings))

    def as_json(self) -> dict[str, object]:
        """Return the report without the texts a fix would write."""
        keep = ("repo", "class_name", "class_source", "has", "wants", "move", "status")
        return {
            **{name: getattr(self, name) for name in keep},
            "findings": [asdict(finding) for finding in self.findings],
        }


type Fetch = Callable[[str, str], str]


def fetch_template(source: str, name: str) -> str:
    """Return a template's text from ``source``, ``owner/repo[/folder]``.

    Raises:
        RepoReadError: GitHub didn't answer, or has no such file.

    """
    owner, repo, *folder = source.split("/")
    path = "/".join([*folder, name])
    try:
        text = read_repo_file(f"{owner}/{repo}", path)
    except RepoFileError as exc:
        raise RepoReadError(str(exc)) from exc
    if text is None:
        raise RepoReadError(f"{source} has no {name}, or this login can't read it")
    return text


def _repo_files(root: Path) -> list[str]:
    listed = run_cmd(
        ["git", "-C", str(root), "ls-files", "-z"]
        + ["--cached", "--others", "--exclude-standard"],
        check=False,
        capture=True,
    )
    if listed.returncode != 0:
        raise RepoReadError(f"{root} is not a git checkout")
    names = sorted({name for name in listed.stdout.split("\0") if name})
    # git lists a nested worktree or a submodule as one folder.
    paths = [(name, root / name) for name in names]
    return [n for n, p in paths if p.exists() and (p.is_symlink() or not p.is_dir())]


class Inspection:
    """One repo's checks, each reading what the ones before it would write."""

    def __init__(
        self,
        root: Path,
        report: Report,
        licence: License,
        rules: Rules,
        also_ours: Collection[str] = (),
    ) -> None:
        """Read the repo's file list.

        Args:
            root: The repo root.
            report: Where each finding goes.
            licence: The licence it should have.
            rules: The licence rules.
            also_ours: More licence values a fix may replace.

        """
        self.root = root
        self.report = report
        self.licence = licence
        self.rules = rules
        self.files = _repo_files(root)
        settled = licence.spellings | set(licence.manifest.values())
        self.own = (rules.own | set(also_ours)) - settled
        self.year = datetime.now(UTC).year
        self.owners = [x for x in rules.policy.owners if not _PLACEHOLDER.search(x)]
        # The files that are neither copied in nor broken, once `sort_files` ran.
        self.mine: tuple[str, ...] = ()
        self.copied: set[str] = set(_copied_in(root))
        self.copied |= set(license_texts.copied_paths(_read(root / NOTICE) or ""))
        # Each copied-in folder to the licence file in it.
        self.components: dict[str, str] = {}
        self._texts: dict[str, str | None] = {}

    def add(self, rule: str, path: str, text: str, **more: object) -> None:
        """Record a finding."""
        self.report.findings.append(Finding(rule, path, text, **more))  # ty: ignore[invalid-argument-type]

    def write(self, rule: str, path: str, text: str, new: str | Template) -> bool:
        """Record a finding and the text that fixes it.

        A file that's there and can't be read, or that git ignores, is only
        listed, and the answer is False: a write would lose what it holds.
        """
        if os.path.lexists(self.root / path):
            held = "is a link or isn't UTF-8 text" if self.read(path) is None else ""
            # By letter case too, because LICENSE and License can be one file.
            if path.casefold() not in {name.casefold() for name in self.files}:
                held = held or "is ignored by git"
            if self._is_copied(path):
                held = held or "was copied in, NOTICE says"
            if held:
                self.add(rule, path, f"{held}, so it isn't touched")
                return False
        self.add(rule, path, text, aligns=True)
        self.report.writes[path] = new
        return True

    def read(self, name: str) -> str | None:
        """Return a file as the fixes so far leave it, None for data or no file."""
        planned = self.report.writes.get(name)
        if isinstance(planned, str):
            return planned
        if name not in self._texts:
            self._texts[name] = _read(self.root / name)
        return self._texts[name]

    def _is_copied(self, name: str) -> bool:
        parts = set(PurePosixPath(name).parts)
        return bool(_COPIED & parts) or self._in_copied(name)

    def _in_copied(self, name: str) -> bool:
        return any(
            name == path or name.startswith(f"{path}/") or fnmatchcase(name, path)
            for path in self.copied
        )

    def sort_files(self) -> None:
        """Set aside what was copied in, and each manifest that can't be read."""
        self._find_components()
        self._loose_texts()
        mine = []
        for name in self.files:
            if name.startswith(f"{license_texts.FOLDER}/") or self._is_copied(name):
                continue
            if not self.is_sample(name) and (problem := self._broken(name)):
                # A template's manifest has placeholders in it.
                level = Level.NOTE if "/" in name else Level.ERROR
                self.add("manifest", name, problem, level=level)
                continue
            mine.append(name)
        self.mine = tuple(mine)

    @staticmethod
    def is_sample(name: str) -> bool:
        """Return True for a file in a test or example folder."""
        return bool(_SAMPLES & set(PurePosixPath(name).parts[:-1]))

    def _broken(self, name: str) -> str:
        base = PurePosixPath(name).name
        if base not in license_files.MANIFESTS and name != "deny.toml":
            return ""
        text = self.read(name)
        if text is None:
            return "is a link or isn't UTF-8 text, so it isn't checked"
        try:
            license_files.parse(base, text)
        except ValueError as exc:
            return f"can't be parsed: {exc}"
        return ""

    def root_file(self, name: str) -> str | None:
        """Return a root file of ours as the fixes so far leave it."""
        return self.read(name) if name in self.mine else None

    def has_owner(self, text: str) -> bool:
        """Return True when a text has a whole copyright line of ours."""
        return any(is_owner_line(line, self.owners) for line in text.splitlines())

    def class_marker(self, declared: DeclaredClass) -> None:
        """Check the repo says its class where a clone can see it."""
        if declared.disagrees:
            self.add(
                "class",
                declared.source,
                f"says {declared.name}, and the org property says {declared.org}",
                level=Level.NOTE,
            )
        if declared.source != classification.SOURCE_ORG:
            return
        text = "the class is only on the org property, so a clone can't see it"
        config = find_config(self.root)
        if config is None:
            self.write("class", classification.DOTFILE_NAME, text, f"{declared.name}\n")
            return
        body = (self.read(config.name) or "").rstrip("\n")
        line = f"classification: {declared.name}\n"
        new = f"{body}\n\n{line}" if body else line
        self.write("class", config.name, text, new)

    def license_file(self, given: Published) -> None:
        """Check the root LICENSE."""
        policy, licence = self.rules.policy, self.licence
        at_root = (name for name in self.files if "/" not in name)
        named = []
        notice = self.read(NOTICE) or ""
        for name in license_names(at_root):
            if name == LICENSE or self._is_ours(name, given):
                named.append(name)
            elif not (self._is_copied(name) or license_texts.mentions(notice, name)):
                said = "isn't our licence, so NOTICE should say what it's for"
                self.add("license-file", name, said)
        for name in named[1:]:
            self.add("license-file", name, "is a second licence file in the root")
        current = named[0] if named else ""
        text = self.read(current) if current else None
        found = recognise(text, policy) if text is not None else None
        newest = text is not None and text_hash(text, policy.owners) == licence.texts[0]
        # SPDX's forms are all the same terms, so any of them stays.
        right = found == licence.name and (newest or licence.source == SPDX_SOURCE)
        nobodys = licence.name in license_texts.NEEDS_HOLDER and text is not None
        if nobodys and right and not self.has_owner(text or ""):
            right = False
        if right and text is not None:
            if current != LICENSE and self.write(
                "license-file", LICENSE, f"is named {current}", text
            ):
                self.report.removes.append(current)
            return
        why = "is missing"
        if found == licence.name:
            why = f"is an older {licence.name}"
            if licence.source == SPDX_SOURCE:
                why = "names no copyright holder"
        elif text is not None:
            why = f"is not {licence.name} as the default branch has it"
        new: str | Template = self._license_template(text)
        kept = next(iter(given.texts.values()), "")
        if licence.source == SPDX_SOURCE and found != licence.name and kept:
            new = kept
        if self.write("license-file", LICENSE, why, new) and named[:1] != [LICENSE]:
            self.report.removes += named[:1]

    def _is_ours(self, name: str, given: Published) -> bool:
        """Return True for a text that's surely ours, so `align` can move it."""
        text = self.read(name)
        if text is None or self._is_copied(name):
            return False
        ours = recognise(text, self.rules.policy) == self.licence.name
        published = text in given.texts.values()
        return ours or published or _NAMES_US.search(text) is not None

    def _license_template(self, text: str | None) -> Template:
        year = _YEAR.search(text or "")
        name = self.licence.name if self.licence.source == SPDX_SOURCE else LICENSE
        when = int(year[1]) if year else self.year
        return Template(self.licence.source, name, when, self.licence.texts[0])

    def bundle_files(self) -> None:
        """Check the files that go with the licence."""
        licence, owners = self.licence, self.rules.policy.owners
        for name, known in licence.files.items():
            text = self.read(name) if name in self.files else None
            digest = "" if text is None else text_hash(text, owners)
            if digest == known[0]:
                continue
            why = "is missing" if text is None else "has other words than the template"
            if digest in known:
                why = "is an older version"
            year = _YEAR.search(text or "")
            when = int(year[1]) if year else self.year
            new = Template(licence.source, name, when, known[0])
            self.write("bundle", name, why, new)
        for name, source in licence.extras.items():
            text = self.read(name) or ""
            if name not in self.files:
                new = Template(source, name, self.year)
                self.write("bundle", name, "is missing", new)
            elif (own := _SYNC_LINE.sub("", text)) != text:
                said = "says it's published from the template repo"
                self.write("bundle", name, said, own)
        others = {
            name: other.name
            for other in self.rules.licenses.values()
            for name in other.files
            if name not in licence.files
        }
        for name, other in others.items():
            if name in self.files:
                self.add("bundle", name, f"goes with {other}, not {licence.name}")

    def _find_components(self) -> None:
        """Find each folder with a LICENSE of its own, which is a copied-in part."""
        policy = self.rules.policy
        old: set[str] = set()
        for name in self.files:
            path = PurePosixPath(name)
            if len(path.parts) < 2 or not license_names([path.name]):
                continue
            if self.is_sample(name) or path.parts[0] == license_texts.FOLDER:
                continue
            if (self.root / name).is_symlink():
                continue
            folder = path.parent.as_posix()
            text = self.read(name) or ""
            found = recognise(text, policy)
            if not self._is_copied(name):
                ours = found is None and _NAMES_US.search(text) is not None
                if ours or (found is not None and policy.levels[found] < 2):
                    if found != self.licence.name:
                        said = f"is {found}" if found else "names us and is unknown"
                        said += ", so it looks like an old licence of ours"
                        self.add("component", name, said)
                        old.add(folder)
                    continue
                if found == self.licence.name and (
                    self.has_owner(text) or self._claims(folder)
                ):
                    continue
                if _FOR_A_PART.match(path.name):
                    said = "covers something beside it, so NOTICE should say what"
                    self.add("component", name, said, level=Level.NOTE)
                    continue
            beside = [x for x in self.files if x.startswith(f"{folder}/")]
            if all(license_texts.is_text_name(PurePosixPath(x).name) for x in beside):
                said = "is a licence with nothing beside it, so what is it for?"
                self.add("component", name, said, level=Level.NOTE)
                continue
            above = [x.as_posix() for x in path.parent.parents]
            same = any(
                self.read(self.components[x]) == text
                for x in above
                if x in self.components
            )
            if not same:
                self.components.setdefault(folder, name)
        self.copied |= old | set(self.components)

    def _loose_texts(self) -> None:
        """Check each ``x.LICENSE`` and ``LICENSE.GPL``, and any copyleft text.

        Their names say too little, so the text decides what they are.
        """
        notice = self.read(NOTICE) or ""
        theirs = []
        for name in self.files:
            path = PurePosixPath(name)
            thing = license_texts.covers(path.name)
            usual = bool(license_names([path.name]))
            loose = thing or (license_texts.may_be_licence(path.name) and not usual)
            if not loose and not ("/" in name and usual):
                continue
            if self.is_sample(name) or path.parts[0] == license_texts.FOLDER:
                continue
            text = self.read(name) or ""
            if title := license_texts.copyleft(text):
                self._copyleft(path, title)
                theirs.append(name)
                continue
            reads = license_texts.recognise_text(text) if loose else None
            if reads is None or _NAMES_US.search(text):
                continue
            files = self._covered(path, thing)
            theirs += [name, *files]
            if license_texts.mentions(notice, name) or any(
                self._in_copied(x) for x in (name, *files)
            ):
                continue
            said = f"reads as {reads}, and NOTICE doesn't say what it's for"
            if thing:
                said += ". Add it with `licenses add`"
            level = Level.ERROR if thing else Level.NOTE
            self.add("component", name, said, level=level)
        self.copied |= set(theirs)

    def _covered(self, path: PurePosixPath, thing: str) -> list[str]:
        """Return the files an ``x.LICENSE`` is for: ``x``, ``x.*`` and ``x/``."""
        if not thing:
            return []
        its = path.with_name(thing).as_posix()
        starts = (f"{its}.", f"{its}/")
        return [
            x
            for x in self.files
            if (x == its or x.startswith(starts)) and x != path.as_posix()
        ]

    def _copyleft(self, path: PurePosixPath, title: str) -> None:
        said = f"is the {title}, so what it covers can't be in a repo of ours"
        other = self._other_licence(path)
        if other:
            said = f"is the {title}, so NOTICE should say we took it under {other}"
        level = Level.NOTE if other else Level.ERROR
        self.add("component", path.as_posix(), said, level=level)

    def _other_licence(self, path: PurePosixPath) -> str:
        """Return a text beside one that offers another licence, "" for none."""
        thing = license_texts.covers(path.name)
        for name in self.files:
            beside = PurePosixPath(name)
            base = beside.name
            loose = license_texts.may_be_licence(base)
            # The repo's own LICENSE is no choice for a part of it.
            usual = "/" in name and license_texts.is_text_name(base)
            same = license_texts.covers(base) == thing if thing else loose or usual
            if beside.parent != path.parent or not same:
                continue
            text = self.read(name) or ""
            if license_texts.copyleft(text):
                continue
            if license_texts.recognise_text(text) or license_texts.gnu_title(text):
                return base
        return ""

    def _claims(self, folder: str) -> bool:
        """Return True when a manifest in ``folder`` names the repo's licence."""
        for base in license_files.MANIFESTS:
            text = self.read(f"{folder}/{base}")
            if text is None or self._broken(f"{folder}/{base}"):
                continue
            values = license_files.manifest_values(base, text)
            if any(
                x and license_files.agrees(x, self.licence.spellings) for x in values
            ):
                return True
        return False

    def is_ours(self, manifest: str) -> bool:
        """Return True for a package that says it's ours or takes a workspace value.

        An open licence's id is no evidence, because a copied-in package can have
        the same one, and nor is a dependency of ours.
        """
        text = self.read(manifest)
        if text is None or self._broken(manifest):
            return False
        package = license_files.identity(PurePosixPath(manifest).name, text)
        inherits = any(
            isinstance(value, Mapping) and value.get("workspace")
            for value in package.values()
        )
        return inherits or _NAMES_US.search(str(package)) is not None

    def headers(self) -> None:
        """Check the licence our file headers name."""
        licence, own = self.licence, self.own
        for name in self.mine:
            text = self.read(name)
            header = license_files.read_header(text) if text else None
            if text is None or header is None:
                continue
            fix = []
            for line, value in header.named:
                if value in licence.spellings:
                    continue
                if value in own and not header.shared:
                    fix.append(line)
                    said = f"header says {value}"
                    self.add("header", name, said, line=line, aligns=True)
                elif value in own:
                    said = f"header says {value} beside another holder's name"
                    self.add("header", name, said, line=line)
                else:
                    said = f"header says {value}, so was it copied in?"
                    self.add("header", name, said, line=line, level=Level.NOTE)
            if fix:
                new = license_files.set_header(text, fix, licence.name)
                self.report.writes[name] = new

    def manifests(self) -> None:
        """Check the licence each manifest names."""
        licence, own = self.licence, self.own
        listed = license_packages.packages(self.root, self.mine)
        published = {package.manifest for package in listed} - self._inheriting()
        for path in self.mine:
            name = PurePosixPath(path).name
            text = self.read(path)
            if name not in license_files.MANIFESTS or text is None:
                continue
            if self.is_sample(path):
                continue
            # A fuzz crate or a private helper needs no licence of its own.
            fill = "/" not in path or path in published

            def replaced(value: str | None, fill: bool = fill) -> bool:
                return fill if value is None else value in own

            values = license_files.manifest_values(name, text)
            for value in values:
                if replaced(value):
                    said = f"names {value}" if value else "names no licence"
                    self.add("manifest", path, said, aligns=True)
                elif value is not None and not self._agrees(value):
                    self.add("manifest", path, f"names {value}, not {licence.name}")
            new = license_files.set_manifest(
                name, text, licence.manifest[name], replaced
            )
            if name == "pyproject.toml":
                new = self._pep639(path, new)
            if new != text:
                self.report.writes[path] = new
        self._cargo()

    def _pep639(self, path: str, text: str) -> str:
        """Return a pyproject.toml whose licence is the string, and said once."""
        [value] = license_files.manifest_values("pyproject.toml", text) or [None]
        if value is None or not license_files.agrees(value, self.licence.spellings):
            return text
        new = license_files.plain_license(text, self.licence.manifest["pyproject.toml"])
        if new != text:
            said = "has its licence in a table, which PEP 639 deprecates"
            self.add("manifest", path, said, aligns=True)
        plain = license_files.drop_license_classifiers(new)
        if plain != new:
            said = "has a License classifier beside its licence"
            self.add("manifest", path, said, aligns=True)
        return plain

    def _inheriting(self) -> set[str]:
        """Return the workspace members a root ``[workspace.package]`` can serve."""
        cargo = self.root_file("Cargo.toml")
        if cargo is None:
            return set()
        shared = tomllib.loads(cargo).get("workspace", {})
        if "package" not in shared:
            return set()
        return set(license_files.workspace_members(self.root, cargo, self.mine))

    def _agrees(self, value: str) -> bool:
        # A crate with a copied-in part names both, joined with AND.
        spellings = self.licence.spellings
        terms = value.split(" AND ")
        return license_files.agrees(value, spellings) or bool(spellings & set(terms))

    def _cargo(self) -> None:
        cargo = self.root_file("Cargo.toml")
        if cargo is None:
            return
        closed = self.licence.level == 0
        members = license_files.workspace_members(self.root, cargo, self.mine)
        for name in ["Cargo.toml", *members]:
            text = self.read(name)
            if text is None:
                continue
            new = text
            if name != "Cargo.toml":
                new = license_files.inherit_license(cargo, text)
                if new != text:
                    self.write("manifest", name, "doesn't inherit the licence", new)
            if closed and (private := license_files.unpublish(new)) != new:
                self.write("manifest", name, "can be published", private)
        deny = self.root_file("deny.toml")
        if deny is not None:
            values = license_files.manifest_values("Cargo.toml", cargo)
            allow = next((v for v in values if v in self.licence.spellings), None)
            new = license_files.allow_in_deny(deny, allow, private=closed)
            if new != deny:
                self.write("deny", "deny.toml", "doesn't pass the repo's crates", new)

    def fixed_forms(self) -> None:
        """Check image labels and README badges, which have one form each."""
        spdx = self.licence.name
        for name in self.mine:
            if _SAMPLES & set(PurePosixPath(name).parts):
                continue
            text = self.read(name)
            if text is None:
                continue
            if "org.opencontainers.image.licenses" in text:
                self._replace(name, text, _IMAGE_LABEL, "label", spdx)
            if PurePosixPath(name).name.upper().startswith("README"):
                self._replace(name, text, _BADGE, "badge", spdx.replace("-", "--"))

    def _replace(
        self, name: str, text: str, pattern: re.Pattern[str], rule: str, value: str
    ) -> None:
        new = text
        for match in reversed(list(pattern.finditer(text))):
            said = match[2].replace("--", "-").replace("_", " ")
            line = text.count("\n", 0, match.start()) + 1
            if said in self.own:
                self.add(rule, name, f"says {said}", line=line, aligns=True)
                new = new[: match.start(2)] + value + new[match.end(2) :]
            elif said not in self.licence.spellings and re.search("[A-Z]", said):
                # Lower case alone is a variable, or a badge for something else.
                level = Level.ERROR if said in self.rules.licenses else Level.NOTE
                self.add(rule, name, f"says {said}", line=line, level=level)
        if new != text:
            self.report.writes[name] = new

    def texts(self) -> None:
        """Check LICENSES/, copied-in folders and the root NOTICE."""
        folder = f"{license_texts.FOLDER}/"
        texts = [name for name in self.files if name.startswith(folder)]
        for path in texts:
            name = path.removeprefix(folder)
            body = self.read(path) or ""
            if problem := license_texts.text_problem(name, body):
                self.add("texts", path, problem)
            elif note := license_texts.text_note(name, body):
                self.add("texts", path, note, level=Level.NOTE)
        notice = self.read(NOTICE) if NOTICE in self.files else None
        if notice is None:
            if not (self.licence.notice or texts or self.components):
                return
            repo = self.report.repo.rsplit("/", 1)[-1]
            notice = license_texts.new_notice(repo, self.year)
            if not self.write("notice", NOTICE, "is missing", notice):
                return
        if self.licence.notice and not self.has_owner(notice):
            notice = license_texts.with_owner(notice, self.year)
            said = "has no copyright line of ours"
            self.write("notice", NOTICE, said, notice)
        new = notice
        for path in license_texts.unnamed(notice, texts):
            if license_texts.credited(notice, path):
                said = f"credits a component without naming its text, {path}"
                self.add("notice", NOTICE, said)
                continue
            known = license_texts.licence_id(path.removeprefix(folder)) is not None
            self.add("notice", NOTICE, f"does not name {path}", aligns=known)
            if known:
                new = license_texts.name_text(new, path)
        for folder in license_texts.unnamed_folders(notice, sorted(self.components)):
            file = self.components[folder]
            text = self.read(file) or ""
            licence = recognise(text, self.rules.policy)
            licence = licence or license_texts.exact_licence(text)
            said = f"does not name {folder}"
            if licence is None:
                said += f", and {file} is no text known here, so read it and add it"
            self.add("notice", NOTICE, said, aligns=licence is not None)
            if licence is not None:
                new = license_texts.name_folder(new, folder, file, licence)
        if new != notice:
            self.report.writes[NOTICE] = new
        for path in license_texts.dead_paths(notice, self.files):
            self.add("notice", NOTICE, f"names {path}, which does not exist")
        for path in license_texts.without_files(notice):
            said = f"doesn't say which files {path} is for"
            self.add("notice", NOTICE, said, level=Level.NOTE)
        mpl = [x for x in texts if license_texts.licence_id(x) == "MPL-2.0"]
        for file in self.components.values():
            if license_texts.exact_licence(self.read(file) or "") == "MPL-2.0":
                mpl.append(file)
        for path in license_texts.missing_source(new, mpl):
            self.add("notice", NOTICE, f"doesn't say where the source of {path} is")
        for path in license_texts.modified_files(notice):
            text = self.read(path) if path in self.files else None
            if text is not None and not license_texts.says_changed(text):
                # A JSON file, for one, has nowhere to say so.
                said = "NOTICE says it's modified, and it doesn't"
                self.add("notice", path, said, level=Level.NOTE)

    def packages(self) -> None:
        """Check that each published package ships the licence files."""
        ship = [n for n in (LICENSE, *self.licence.files, NOTICE) if n in self.files]
        found = license_packages.packages(self.root, self.mine)
        if self.licence.level == 0:
            # An internal npm package still goes to a registry.
            found = [x for x in found if x.manifest.endswith("package.json")]
        for package in found:
            missing = license_packages.left_out(self.root, package, ship)
            here = self.root / package.folder
            # Which components one package of several holds is for a person to say.
            shared = len(found) > 1 and (self.root / license_texts.FOLDER).is_dir()
            parts = {NOTICE, f"{license_texts.FOLDER}/*"} if shared else set()
            kind = PurePosixPath(package.manifest).name
            wheel = kind == "pyproject.toml"
            absent = [n for n in missing if not (here / n.removesuffix("/*")).exists()]
            if package.listed is not None and not wheel:
                # A crate's `include` and npm's `files` are lists of its own.
                parts |= set(missing) - set(absent)
            if kind == "package.json":
                # npm leaves a link out of the package, so it takes copies.
                parts.add(f"{license_texts.FOLDER}/*")
            self._stale_copies(package, ship)
            if left := [name for name in missing if name in parts]:
                said = f"its package leaves out {', '.join(left)}"
                self.add("package", package.manifest, said)
            missing = [name for name in missing if name not in parts]
            if not missing:
                continue
            said = f"its package leaves out {', '.join(missing)}"
            self.add("package", package.manifest, said, aligns=True)
            for name in absent:
                if name in parts:
                    continue
                target = name.removesuffix("/*")
                if kind == "package.json":
                    path = (package.folder / target).as_posix()
                    if (body := self.read(target)) is not None:
                        self.report.writes[path] = body
                    continue
                up = os.path.relpath(self.root / target, here)
                path = (package.folder / target).as_posix()
                self.report.links[path] = Path(up).as_posix()
            text = self.read(package.manifest) if wheel else None
            if text is not None:
                needs = license_packages.required(self.root, package, ship)
                needs = [name for name in needs if name not in parts]
                new = license_files.set_license_files(text, needs, missing)
                self.report.writes[package.manifest] = new

    def _stale_copies(
        self, package: license_packages.Package, ship: Sequence[str]
    ) -> None:
        """Bring a package's own copies of our licence files up to the root's."""
        for name in ship:
            path = (package.folder / name).as_posix()
            # A NOTICE of its own names only what the package holds.
            if name == NOTICE or path == name or path not in self.files:
                continue
            copy, text = self.read(path), self.read(name)
            if copy is None or text is None or copy == text:
                continue
            policy = self.rules.policy
            old = recognise(copy, policy) == self.licence.name
            if name != LICENSE:
                old = text_hash(copy, policy.owners) in self.licence.files[name]
            if old:
                self.write("package", path, "is an old copy of the root's", text)
            else:
                self.add("package", path, "isn't the root's, and no text of ours")

    def mentions(self) -> None:
        """List each other line that names a licence of ours the repo isn't under."""
        # "Proprietary" alone is an ordinary word.
        other = self.own - {"Proprietary"}
        names = "|".join(re.escape(name) for name in sorted(other, key=len)[::-1])
        pattern = re.compile(rf"(?<![\w.-])(?:{names})(?![\w.-])")
        bundle = {LICENSE, NOTICE, *self.licence.files, *self.licence.extras}
        seen = {(f.path, f.line) for f in self.report.findings if f.line}
        for name in self.mine:
            if name in bundle or _HISTORY.match(PurePosixPath(name).name):
                continue
            if name.endswith(".lock"):
                continue
            for number, line in enumerate((self.read(name) or "").splitlines(), 1):
                match = pattern.search(line)
                if match and (name, number) not in seen:
                    said = f"names {match[0]}"
                    self.add("mention", name, said, line=number, level=Level.NOTE)

    def names_another(self) -> bool:
        """Return True when anything names a licence the repo isn't getting.

        A repo with no LICENSE on GitHub can still have given one out, in its
        history, a manifest or a header.
        """
        policy, spellings = self.rules.policy, self.licence.spellings
        texts: list[str | None] = [*history_texts(self.root).values()]
        root = [name for name in self.files if "/" not in name]
        texts += [self.read(name) for name in license_names(root)]
        if any(x is None or recognise(x, policy) != self.licence.name for x in texts):
            return True
        for name in self.mine:
            text = self.read(name)
            if text is None or self.is_sample(name):
                continue
            base = PurePosixPath(name).name
            named = license_files.header_licenses(text)
            if base in license_files.MANIFESTS:
                named += [x for x in license_files.manifest_values(base, text) if x]
            if any(not license_files.agrees(value, spellings) for value in named):
                return True
        return False


def _read(path: Path) -> str | None:
    # A link's target is read under its own name.
    if path.is_symlink() or not path.is_file() or path.stat().st_size > _MAX_BYTES:
        return None
    try:
        # read_text would turn CRLF into LF, and a fix would rewrite every line.
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return None


def notice_unread(root: Path) -> bool:
    """Return True when there is a NOTICE and its text can't be read."""
    return os.path.lexists(root / NOTICE) and _read(root / NOTICE) is None


def _copied_in(root: Path) -> list[str]:
    config = read_project_config(root).data
    entries = lookup(config, "quality.dep_licenses.vendored")
    if not isinstance(entries, list):
        return []
    paths = [str(x.get("path", "")) for x in entries if isinstance(x, Mapping)]
    # `./third_party/x/` is written too.
    folders = [PurePosixPath(path.strip("/")).as_posix() for path in paths]
    return [folder for folder in folders if folder != "."]


def given_license(given: Published, rules: Rules) -> str:
    """Return the licence a repo has given out, "" for none.

    With more than one text they must all be the same licence.
    """
    policy = rules.policy
    found = {recognise(text, policy) for text in given.texts.values()}
    if len(found) == 1 and (one := found.pop()):
        return one
    if len(given.texts) == 1:
        [text] = given.texts.values()
        return f"unknown:{text_hash(text, policy.owners)}"
    return f"more than one licence, {', '.join(given.texts)}" if given.texts else ""


def _reads_like(given: Published, report: Report) -> list[Finding]:
    """Return what an unknown text reads like, and where its words differ."""
    if not report.has.startswith("unknown:"):
        return []
    [(name, text)] = given.texts.items()
    licence = license_texts.recognise_text(text)
    if licence is None:
        return []
    places = license_texts.differences(text, licence)
    many = f"{len(places)} place{'' if len(places) == 1 else 's'}"
    said = f"reads like {licence}, with other words in {many}"
    if not places:
        said = f"has the words of {licence}, and other punctuation"
    found = [said, *places[:_PLACES]]
    if (more := len(places) - _PLACES) > 0:
        found.append(f"and {more} more")
    return [Finding("text", name, x, level=Level.NOTE) for x in found]


def given_hash(given: Published, rules: Rules) -> str:
    """Return the hash of the licence a repo has given out, "" for none."""
    hashes = [text_hash(x, rules.policy.owners) for x in given.texts.values()]
    return " ".join(sorted(set(hashes)))


def _moved(root: Path, given: Published, rules: Rules) -> Published | None:
    """Return the licence the newest recorded move gives the repo, None without one.

    It counts only in the repo it was made in, while the default branch still has
    the licence it left and LICENSE here is the one it went to. An older record
    was used up when it merged.
    """
    text = _read(root / LICENSE)
    here = recognise(text, rules.policy) if text is not None else None
    if here is None or text is None:
        return None
    if not given.slug:
        # The history is the record here, and it has the new text once committed.
        texts = given.texts.items()
        before = {k: v for k, v in texts if recognise(v, rules.policy) != here}
        given = replace(given, texts=before)
    left = {
        "repo": given.slug or local_name(root),
        "from": given_license(given, rules) or NONE,
        "text": given_hash(given, rules),
        "to": here,
    }
    left["gives"] = text_hash(text, rules.policy.owners)
    newest = newest_move(root)
    if all(newest.get(key) == value for key, value in left.items()):
        return replace(given, texts={LICENSE: text})
    return None


def names_another_holder(text: str, rules: Rules) -> bool:
    """Return True for a text nobody here published with a copyright line not ours."""
    if text_hash(text, rules.policy.owners) in rules.policy.texts:
        return False
    lines = [line for line in text.splitlines() if _HOLDER_LINE.search(line)]
    return any(
        not _NAMES_US.search(line) and not is_owner_line(line, rules.policy.owners)
        for line in lines
    )


def holder_is_another(text: str, rules: Rules) -> bool:
    """Return True for a licence we know with only somebody else's copyright line."""
    lines = text.splitlines()
    holders = [
        line
        for line in lines
        if _HOLDER_LINE.search(line) and not is_owner_line(line, rules.policy.owners)
    ]
    if not holders or any(_NAMES_US.search(line) for line in holders):
        return False
    kept = "\n".join(line for line in lines if line not in holders)
    return recognise(kept, rules.policy) is not None


def only_reported(declared: DeclaredClass, rules: Rules) -> str:
    """Return why nothing is written in a repo of this class, "" when it can be."""
    if not declared.name:
        return "it declares no classification, so there is no licence to check"
    # The org property holds even where a branch edits the repo's own marker.
    if "fork" in (declared.name, declared.org):
        return "a fork keeps its upstream's licence"
    if declared.name in rules.reported_classes:
        return f"a {declared.name} takes no licence yet"
    return ""


def _reported(
    report: Report, declared: DeclaredClass, rules: Rules, given: Published
) -> str:
    """Return why a repo is only reported, "" when it can be aligned."""
    if why := only_reported(declared, rules):
        return why
    if report.repo.casefold() in {name.casefold() for name in rules.reported_repos}:
        return "its LICENSE files are the templates"
    if report.has in ("", *rules.licenses):
        return ""
    if all(holder_is_another(text, rules) for text in given.texts.values()):
        return "its LICENSE names another holder"
    return ""


def _check_reported(
    root: Path, report: Report, declared: DeclaredClass, rules: Rules, why: str
) -> None:
    report.status = Status.REPORTED
    level = Level.NOTE if declared.name else Level.ERROR
    report.findings.append(Finding("reported", "", why, level=level))
    if "fork" not in (declared.name, declared.org):
        return
    ours = {name for lic in rules.licenses.values() for name in lic.files}
    for name in sorted(ours):
        if (root / name).is_file():
            said = "is ours, and a fork keeps upstream's files"
            report.findings.append(Finding("fork", name, said))


def inspect(
    root: Path,
    *,
    ref: str | None = None,
    given: Published | None = None,
    also_ours: Collection[str] = (),
) -> Report:
    """Compare a repo with the licence standard. Nothing is written.

    Args:
        root: The repo root.
        ref: Compare with the licence at this commit on GitHub, not with the
            default branch's.
        given: The licence it has, already read.
        also_ours: More licence values a fix may replace, for a repo that has just
            left one.

    Returns:
        Every difference, with the text that fixes each one ``align`` can.

    Raises:
        RepoReadError: The class or the licence it has could not be read.
        LicenseChoiceError: Its config names a licence its class can't take.

    """
    rules = load_rules()
    given = given or published(root, ref=ref)
    given = _moved(root, given, rules) or given
    declared = declared_class(root, given.slug)
    report = Report(given.slug or root.name, declared.name, declared.source)
    report.has = given_license(given, rules)
    if why := _reported(report, declared, rules, given):
        _check_reported(root, report, declared, rules, why)
        return report

    chosen = str(lookup(read_project_config(root).data, "licensing.license") or "")
    report.wants = rules.wanted(declared.name, chosen, report.has or None)
    checks = Inspection(root, report, rules.licenses[report.wants], rules, also_ours)
    checks.sort_files()
    # Only a closed licence can be a first one nobody has to approve.
    named = bool(report.has) or checks.licence.level > 0 or checks.names_another()
    move = decide(report.has or None, report.wants, rules.policy, named=named)
    report.move = move.value
    if move.needs_user:
        report.status = Status.NEEDS_USER
        said = f"has {report.has or 'no licence'} and should have {report.wants}"
        report.findings = [Finding("move", "", said), *_reads_like(given, report)]
        return report

    checks.class_marker(declared)
    checks.license_file(given)
    checks.bundle_files()
    checks.headers()
    checks.manifests()
    checks.fixed_forms()
    checks.texts()
    checks.packages()
    checks.mentions()
    if checks.licence.level == 0 and given.private:
        # An internal repo ships nothing, so only its LICENSE is pressing.
        report.findings = [
            f if f.rule == "license-file" else replace(f, level=Level.NOTE)
            for f in report.findings
        ]
    if any(f.level is Level.ERROR for f in report.findings):
        report.status = Status.DIFFERS
    return report


def filled(template: Template, owners: Sequence[str], fetch: Fetch) -> str:
    """Return a template's text with its year in it.

    Raises:
        RepoReadError: It could not be fetched, or isn't the text the rules pin.

    """
    if template.source == SPDX_SOURCE:
        text = spdx_text(template.name) or ""
        owner = f"{template.year} {license_texts.OWNER}"
        text = text.replace("<year> <copyright holders>", owner)
    else:
        text = fetch(template.source, template.name)
        text = _SYNC_LINE.sub("", text).replace("<YEAR>", str(template.year))
    if template.known and text_hash(text, owners) != template.known:
        raise RepoReadError(
            f"{template.name} from {template.source} isn't the text "
            "license-policy.yaml has the hash of, so nothing is written"
        )
    return text


def uncommitted(root: Path, path: str = "") -> set[str]:
    """Return every file with a change, or a whole text, that no commit has.

    Args:
        root: The repo root.
        path: Look at this one alone, and count it when git ignores it.

    """
    command = ["git", "-C", str(root), "status", "--porcelain", "-z", "--no-renames"]
    where = ["--ignored", "--", f":(literal,icase){path}"] if path else ["."]
    result = run_cmd(
        [*command, "--untracked-files=all", *where], check=False, capture=True
    )
    if result.returncode != 0:
        raise RepoReadError(f"git status failed: {result.stderr.strip()}")
    return {entry[3:] for entry in result.stdout.split("\0") if entry}


class Before:
    """The repo as ``align`` found it, so it can stop with nothing changed.

    Attributes:
        files: Each path written so far, to its bytes, its link target or None.
        dirty: Every path no commit has as it was, lower-cased, because
            ``License`` and ``LICENSE`` are one file on some disks.

    """

    def __init__(self, root: Path) -> None:
        """Note every path with a change no commit has."""
        self.root = root
        self.files: dict[str, bytes | Path | None] = {}
        self.dirty = {name.casefold() for name in uncommitted(root)}

    def read(self, name: str) -> bytes | Path | None:
        """Return a path's bytes or link target as it was, None without one."""
        if name in self.files:
            return self.files[name]
        path = self.root / name
        if path.is_symlink():
            return path.readlink()
        return path.read_bytes() if path.is_file() else None

    def keep(self, names: Iterable[str]) -> None:
        """Remember each path before it's written."""
        for name in names:
            self.files[name] = self.read(name)

    def put_back(self) -> None:
        """Take every path kept back to what it was."""
        for name, old in self.files.items():
            path = self.root / name
            if path.is_symlink() or old is None or isinstance(old, Path):
                path.unlink(missing_ok=True)
            if isinstance(old, Path):
                path.symlink_to(old)
            elif old is not None:
                path.write_bytes(old)

    def would_lose(self, report: Report, rules: Rules) -> list[str]:
        """Return each licence file whose uncommitted text a fix would lose.

        A fix that only puts lines into a NOTICE loses nothing. In any other text
        a missing or moved line is somebody's edit too.
        """
        companions = {name for one in rules.licenses.values() for name in one.files}
        lost = [*report.links, *report.removes]
        for name, new in report.writes.items():
            base = PurePosixPath(name).name
            if base == NOTICE and isinstance(new, str):
                old = self.read(name)
                was = old.decode("utf-8", "replace") if isinstance(old, bytes) else ""
                if not license_texts.only_gains(was, new):
                    lost.append(name)
            elif (
                license_names([base])
                or base in companions
                or license_texts.FOLDER in PurePosixPath(name).parts
            ):
                lost.append(name)
        return sorted(
            name
            for name in set(lost)
            if name.casefold() in self.dirty and isinstance(self.read(name), bytes)
        )


def _stops(root: Path, report: Report, rules: Rules, before: Before) -> list[Finding]:
    """Return why the report's fixes can't be written, [] when they can."""
    if notice_unread(root):
        said = "can't be read, so align doesn't know what was copied in"
        return [Finding("notice", NOTICE, f"{said} and writes nothing")]
    said = (
        "has changes no commit has, so align writes nothing. Commit it or put it "
        "back, then run align again"
    )
    lost = before.would_lose(report, rules)
    return [Finding("uncommitted", name, said) for name in lost]


def _apply(root: Path, report: Report, fetch: Fetch, before: Before) -> None:
    """Write the report's fixes, each text fetched and checked before the first."""
    owners = load_rules().policy.owners
    texts = {
        name: filled(new, owners, fetch) if isinstance(new, Template) else new
        for name, new in report.writes.items()
    }
    before.keep([*texts, *report.links, *report.removes])
    # First, because LICENSE and License are one file on some disks.
    for name in report.removes:
        (root / name).unlink()
    for name in (*texts, *report.links):
        # Only a dangling link gets this far, and a write would go through it.
        if (root / name).is_symlink():
            (root / name).unlink()
    for name, text in texts.items():
        (root / name).write_bytes(text.encode("utf-8"))
    for name, target in report.links.items():
        (root / name).symlink_to(target)


def align(
    root: Path,
    *,
    fetch: Fetch = fetch_template,
    given: Published | None = None,
    also_ours: Collection[str] = (),
    before: Before | None = None,
) -> tuple[Report, list[str]]:
    """Write every fix that keeps the licence as it is.

    A fix can bring up the next one, such as a new NOTICE that a wheel must then
    ship, so it checks again until nothing is left to write.

    Args:
        root: The repo root.
        fetch: Returns a template's text from its source and name.
        given: As for :func:`inspect`.
        also_ours: As for :func:`inspect`.
        before: What the caller has written so far, which a stop or an error puts
            back too.

    Returns:
        The last check, and the paths written. Nothing is written when the
        licence itself would change, or while it would lose somebody's
        uncommitted licence text. An error puts back what was written.

    Raises:
        RepoReadError: The repo or a template could not be read.
        LicenseChoiceError: Its config names a licence its class can't take.

    """
    rules = load_rules()
    given = given or published(root)
    before = before or Before(root)
    try:
        for _ in range(_PASSES):
            report = inspect(root, given=given, also_ours=also_ours)
            if not (report.writes or report.links or report.removes):
                break
            # A later pass can find one that the first did not.
            if stops := _stops(root, report, rules, before):
                before.put_back()
                report.findings, report.status = stops, Status.DIFFERS
                return report, []
            _apply(root, report, fetch, before)
    except BaseException:
        before.put_back()
        raise
    return report, sorted(before.files)
