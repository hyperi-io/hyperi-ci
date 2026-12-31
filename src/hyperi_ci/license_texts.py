# Project:   HyperI CI
# File:      src/hyperi_ci/license_texts.py
# Purpose:   Check and add the third-party texts in LICENSES/ and their NOTICE
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Check and add the third-party texts in LICENSES/ and their NOTICE entries.

The layout is hyperi-io/licensing's LAYOUT.md: ``LICENSES/<component>-<id>.txt``
and ``LICENSES/<component>-NOTICE``, each named in the root NOTICE.
"""

import difflib
import functools
import itertools
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import PurePosixPath

from packaging.licenses import InvalidLicenseExpression, canonicalize_license_expression

from hyperi_ci.license_move import text_hash
from hyperi_ci.license_repo import license_names
from hyperi_ci.license_rules import spdx_ids, spdx_text

FOLDER = "LICENSES"
_TITLE = "Third-party components"
NOTICE = "NOTICE"
OWNER = "HYPERI PTY LIMITED"

# The copyright line is part of what these licences make us keep.
NEEDS_HOLDER = frozenset({"MIT", "ISC", "BSD-2-Clause", "BSD-3-Clause", "BSD-4-Clause"})
_HOLDER = re.compile(
    r"\W*(?:.{0,40}\s)?(?:copyright|\(c\)|\u00a9)\s*(?!notice|holder|owner)\S",
    re.IGNORECASE,
)
# A line above the terms with these words alone can't be a term of its own.
_TITLE_LINE = re.compile(
    r"\W*(?:(?:the|mit|expat|x11|isc|zlib|bsd|apache|unicode|boost|software|new|"
    r"original|simplified|revised|modified|clear|\d-clause|v?\d[\d.]*|licen[cs]e)"
    r"\b\W*)*|\W*(?:mit no attribution|historical permission notice and disclaimer|"
    r"all rights reserved)\W*",
    re.IGNORECASE,
)
_COPYRIGHT_LINE = re.compile(
    r"\W*(?:.{0,40}\s)?(?:copyright\s*(?!notice|holder|owner)\S|\(c\)\s*\d{4}|\u00a9)",
    re.IGNORECASE,
)
_LINE_CHARS = 500
_APACHE_END = re.compile(r"END\s+OF\s+TERMS\s+AND\s+CONDITIONS")
_COPYLEFT = re.compile(
    r"\W*(?:the )?"
    r"(GNU (?:AFFERO |LESSER |LIBRARY )?GENERAL PUBLIC LICENSE|Server Side Public License)"
    r"\W*(?:\w*PL\W*)?(?:v(?:ersion)?\W*\d.*)?",
    re.IGNORECASE,
)
_FOR_ONE = re.compile(
    r"(.*[^.])\.(?:LICEN[CS]E|COPYING)(?:\.(?:md|txt))?", re.IGNORECASE
)
# By its capitals, because license.svg and licence.py aren't one.
_ANY_ENDING = re.compile(r"(?:LICEN[CS]E|COPYING|UNLICENSE)[.-][\w.-]+")
_PLACEHOLDER = re.compile(
    r"<(?:year|copyright holders?|owner)>|\[(?:year|yyyy|fullname|name of copyright owner)\]",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z]{3,}")
# Not the middle of a URL or of a longer path.
_NAMED_PATH = re.compile(
    rf"(?<![\w./:-])(?:\./)?((?:{FOLDER}|third_party)/[^\s,;:()'\"`<>]+)"
)
# zlib's own terms say "altered source versions must be plainly marked".
_SAYS_CHANGED = re.compile(
    r"\b(modif(?:ied|ications?)|change[ds]|adapted|altered(?! source versions))\b",
    re.IGNORECASE,
)
_LABELS = ("Files", "Licence", "Notice")

# Upstream's own wording is what we must ship, so a text only has to resemble
# the licence it's named for.
_RESEMBLES = 0.7

# Where a changed file says so.
_TOP_LINES = 30

# Where a licence has its title, after a copyright line or two.
_OPENS = 2000


class TextError(ValueError):
    """A third-party text can't be added as asked."""


@dataclass(frozen=True, slots=True)
class Component:
    """One component to add.

    Attributes:
        name: Its name, as the file names and NOTICE carry it.
        licence: The SPDX id of its text.
        files: The copied files and folders, none for a part we ship and don't copy.
        version: The version copied, "" when it has none.
        source: Where it comes from, "" when unknown.
        modified: We changed the copied files.
        notice: The NOTICE it ships, "" when it ships none.

    """

    name: str
    licence: str
    files: Sequence[str] = ()
    version: str = ""
    source: str = ""
    modified: bool = False
    notice: str = ""


def licence_id(file_name: str) -> str | None:
    """Return the SPDX id a ``<component>-<id>.txt`` name ends with, else None.

    Both halves can hold hyphens, so it's the longest ending that is an id.
    """
    stem, dot, extension = file_name.rpartition(".")
    if not dot or extension != "txt":
        return None
    parts = stem.split("-")
    for start in range(1, len(parts)):
        name = "-".join(parts[start:]).replace("-WITH-", " WITH ")
        try:
            return canonicalize_license_expression(name)
        except InvalidLicenseExpression:
            continue
    return None


def is_text_name(file_name: str) -> bool:
    """Return True for a file named as a licence, or by the SPDX id it's the text of."""
    if license_names([file_name]):
        return True
    try:
        canonicalize_license_expression(file_name.removesuffix(".txt"))
    except InvalidLicenseExpression:
        return False
    return True


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))


def _resembles(text: str, licence: str) -> bool | None:
    reference = spdx_text(licence)
    if reference is None:
        return None
    wanted = _words(reference)
    return len(wanted & _words(text)) / len(wanted) >= _RESEMBLES


def text_problem(file_name: str, text: str) -> str:
    """Return what is wrong with one LICENSES file, "" when nothing is."""
    if not text.strip():
        return "is empty"
    if file_name.endswith(f"-{NOTICE}"):
        return ""
    if licence_id(file_name) is None:
        return "is not named <component>-<SPDX id>.txt or <component>-NOTICE"
    if _PLACEHOLDER.search(text) and licence_id(file_name) in NEEDS_HOLDER:
        return "still has the template's placeholder for the copyright holder"
    return ""


def text_note(file_name: str, text: str) -> str:
    """Return what is worth a look in a LICENSES file its release may really ship.

    setuptools' MIT text names no holder, and some projects ship Apache-2.0's
    short notice as their whole LICENSE.
    """
    licence = licence_id(file_name)
    if licence is None or file_name.endswith(f"-{NOTICE}"):
        return ""
    if _resembles(text, licence) is False:
        return f"is not the full {licence} text, so check its release ships it so"
    if licence in NEEDS_HOLDER and not any(map(_holder_line, text.splitlines())):
        return "names no copyright holder, so check its release names none"
    reads = recognise_text(text)
    if reads in (None, licence):
        return ""
    if _has_all_of(text, licence):
        return f"has the {licence} text and more, and reads as {reads}"
    return f"reads as {reads}, not {licence}"


def _has_all_of(text: str, licence: str) -> bool:
    """Return True when a licence's terms are in ``text``, whole and in order."""
    # No spaces or hyphens, as copies write NONINFRINGEMENT either way.
    wanted, has = (
        re.sub(r"\W+", "", x.casefold())
        for x in (_bare(spdx_text(licence) or ""), text)
    )
    return bool(wanted) and wanted in has


def recognise_text(text: str) -> str | None:
    """Return the licence whose SPDX text ``text`` reads most like, None for none."""
    have = _words(text)
    scored = []
    for name in spdx_ids():
        wanted = _words(spdx_text(name) or "")
        scored.append((len(have & wanted) / len(have | wanted or {""}), name))
    score, best = max(scored, default=(0.0, ""))
    return best if score >= _RESEMBLES else None


def gnu_title(text: str) -> str:
    """Return the GNU or SSPL title a text opens with, else ""."""
    for line in text[:_OPENS].splitlines():
        if title := _COPYLEFT.fullmatch(line):
            return title[1]
        if line.strip() and not _COPYRIGHT_LINE.match(line):
            break
    return ""


def copyleft(text: str) -> str:
    """Return the title of the GPL, AGPL or SSPL a text opens with, else ""."""
    title = gnu_title(text)
    return "" if re.search("lesser|library", title, re.IGNORECASE) else title


def mentions(notice: str, path: str) -> bool:
    """Return True when a NOTICE has a whole path anywhere in it."""
    return bool(re.search(rf"(?<![\w./-]){re.escape(path)}(?![\w/-])", notice))


def covers(file_name: str) -> str:
    """Return ``x`` for ``x.LICENSE``, the licence of the ``x`` beside it, else ""."""
    found = _FOR_ONE.fullmatch(file_name)
    return found[1] if found else ""


def may_be_licence(file_name: str) -> bool:
    """Return True for a name such as LICENSE.GPL, whose text has to say what it is."""
    return _ANY_ENDING.fullmatch(file_name) is not None


def _holder_line(line: str) -> bool:
    return len(line) <= _LINE_CHARS and _HOLDER.match(line) is not None


def _bare(text: str) -> str:
    """Return a text's terms, without the lines above them or a known appendix."""
    terms, end, rest = _split(text)
    lines = terms.splitlines()
    # Only above the terms: a wrapped term can look like either kind of line.
    above = itertools.takewhile(
        lambda line: (
            _TITLE_LINE.fullmatch(line[: _LINE_CHARS + 1])
            or (len(line) <= _LINE_CHARS and _COPYRIGHT_LINE.match(line))
        ),
        lines,
    )
    kept = "\n".join(lines[len(list(above)) :])
    # Copies fill in the appendix, change its brackets or leave it out.
    published = _split(spdx_text("Apache-2.0") or "")[2]
    if end and _appendix(rest) not in ([], _appendix(published)):
        kept = f"{kept}\n{end}\n{rest}"
    return kept


def _terms(text: str) -> str:
    return text_hash(_bare(text), ())


def _split(text: str) -> tuple[str, str, str]:
    """Return a text's terms, the line Apache-2.0 ends them with, and the rest."""
    found = _APACHE_END.search(text)
    if found is None:
        return text, "", ""
    return text[: found.start()], found[0], text[found.end() :]


def _appendix(rest: str) -> list[str]:
    """Return the words after Apache-2.0's terms, its copyright line set aside."""
    lines = rest.splitlines()
    holder = (n for n, x in enumerate(lines) if re.match(r"\W*Copyright\b", x))
    if (first := next(holder, None)) is not None:
        del lines[first]
    return re.findall(r"\w+", "\n".join(lines))


def differences(text: str, licence: str) -> list[str]:
    """Return each place a text's words aren't those of the licence it reads like.

    Args:
        text: The text, however it's wrapped.
        licence: The SPDX id to compare it with.

    """
    has = _bare(text).split()
    published = _bare(spdx_text(licence) or "").split()
    keys = ([re.sub(r"\W", "", x).casefold() for x in y] for y in (has, published))
    found = []
    matcher = difflib.SequenceMatcher(None, *keys, autojunk=False)
    for kind, i, j, k, m in matcher.get_opcodes():
        if kind != "equal":
            here, there = _quote(has, i, j), _quote(published, k, m)
            found.append(f"has {here}, and {licence} has {there}")
    return found


def _quote(words: Sequence[str], start: int, end: int) -> str:
    """Return a few words with one each side, enough to find them by."""
    first = max(0, start - 1)
    some = words[first : min(end + 1, first + 12)]
    more = " ..." if end + 1 > first + 12 else ""
    return f'"{" ".join(some)}{more}"'


@functools.cache
def _spdx_terms() -> Mapping[str, str]:
    return {_terms(spdx_text(name) or ""): name for name in spdx_ids()}


def exact_licence(text: str) -> str | None:
    """Return the licence whose SPDX words ``text`` has, all of them and no more.

    Its title and copyright lines are set aside. A look-alike such as the JSON
    licence, which is MIT and one more sentence, is None.
    """
    return _spdx_terms().get(_terms(text))


def _named_paths(notice: str) -> set[str]:
    return {x.rstrip("./") for x in _NAMED_PATH.findall(notice)}


def unnamed(notice: str, texts: Iterable[str]) -> list[str]:
    """Return the licence texts the NOTICE doesn't name, by path, glob or folder."""
    named = _named_paths(notice)
    named |= {x for entry in _entries(notice) for x in entry["Licence"]}
    return [
        path
        for path in texts
        if not any(
            path == x or fnmatch(path, x) or path.startswith(f"{x}/") for x in named
        )
    ]


def unnamed_folders(notice: str, folders: Iterable[str]) -> list[str]:
    """Return the copied-in folders whose component the NOTICE doesn't name."""
    return [x for x in folders if not _says(notice, PurePosixPath(x).name)]


def dead_paths(notice: str, paths: Iterable[str]) -> list[str]:
    """Return the paths the NOTICE names that don't exist.

    That is each licence path anywhere in it, and each path an entry lists.

    Args:
        notice: The NOTICE's text.
        paths: Every file in the repo.

    """
    known = list(paths)
    listed = {
        path
        for entry in _entries(notice)
        for label in _LABELS
        for path in entry.get(label, ())
        if " " not in path
    }
    return [
        name
        for name in sorted(_named_paths(notice) | listed)
        if not any(
            path == name or path.startswith(f"{name}/") or fnmatch(path, name)
            for path in known
        )
    ]


def _paragraphs(text: str) -> list[str]:
    return re.split(r"\n\s*\n", text)


def _entry(paragraph: str) -> dict[str, list[str]]:
    """Return the paths under each label of a NOTICE entry, {} for other text."""
    found: dict[str, list[str]] = {}
    for line in paragraph.strip().splitlines()[1:]:
        label, colon, value = line.strip().partition(":")
        if colon and label in _LABELS:
            paths = [x.strip().rstrip("/") for x in value.split(",") if x.strip()]
            # An entry can have one Files line a folder.
            found.setdefault(label, []).extend(paths)
    return found


def _entries(notice: str) -> list[dict[str, list[str]]]:
    return [entry for x in _paragraphs(notice) if "Licence" in (entry := _entry(x))]


def copied_paths(notice: str) -> list[str]:
    """Return the files, folders and globs a ``Files:`` line says were copied in.

    Any paragraph's counts, because an entry by hand can lack the other labels.
    """
    listed = [x for part in _paragraphs(notice) for x in _entry(part).get("Files", ())]
    paths = [PurePosixPath(path).as_posix() for path in listed]
    # One that covers the whole repo says nothing.
    return [path for path in paths if path.strip("*/.")]


def missing_source(notice: str, texts: Iterable[str]) -> list[str]:
    """Return the texts that no NOTICE paragraph naming them gives an address for.

    Args:
        notice: The NOTICE's text.
        texts: The paths of the MPL-2.0 texts.

    """
    found = []
    for path in texts:
        naming = [x for x in _paragraphs(notice) if not unnamed(x, [path])]
        if naming and not any("://" in x for x in naming):
            found.append(path)
    return found


def modified_files(notice: str) -> list[str]:
    """Return the paths NOTICE entries marked ``modified`` list on their Files line."""
    found: list[str] = []
    for paragraph in _paragraphs(notice):
        first = paragraph.strip().partition("\n")[0]
        entry = _entry(paragraph)
        if "Licence" in entry and first.rstrip().endswith(", modified"):
            found += entry.get("Files", [])
    return list(dict.fromkeys(found))


def only_gains(old: str, new: str) -> bool:
    """Return True when ``new`` still has every line of ``old``, in order."""
    lines = iter(new.splitlines())
    return all(line in lines for line in old.splitlines())


def says_changed(text: str) -> bool:
    """Return True when a copied file says near its top that it was changed."""
    return bool(_SAYS_CHANGED.search("\n".join(text.splitlines()[:_TOP_LINES])))


def new_notice(name: str, year: int) -> str:
    """Return the two lines every NOTICE of ours opens with."""
    return f"{name}\nCopyright {year} {OWNER}\n"


def add(
    component: Component, text: str, notice: str | None, *, repo: str, year: int
) -> Mapping[str, str]:
    """Return the files adding ``component`` writes: its texts and the NOTICE.

    Args:
        component: What was copied in.
        text: Its licence text, from its own release.
        notice: The root NOTICE's text, None when the repo has none.
        repo: The repo's name, for a new NOTICE.
        year: This year, for a new NOTICE.

    Returns:
        Path to text. A second run returns a NOTICE that hasn't changed. NOTICE
        is left out when it names the text in words of its own, which stay.

    Raises:
        TextError: The text isn't one we can ship under that name.

    """
    if not re.fullmatch(r"[\w.+-]+", component.name):
        raise TextError(f"{component.name!r} can't be part of a file name")
    if re.search(r" (?:AND|OR) ", component.licence):
        raise TextError(f"{component.licence} is two texts, so add each by its own id")
    path = f"{FOLDER}/{component.name}-{_in_file_name(component.licence)}.txt"
    if problem := text_problem(path.removeprefix(f"{FOLDER}/"), text):
        raise TextError(f"the text for {path} {problem}")
    if component.licence == "MPL-2.0" and "://" not in component.source:
        raise TextError("MPL-2.0 needs --source, the address of the source we ship")
    writes = {path: text}
    title = " ".join(x for x in (component.name, component.version) if x)
    where = f" ({component.source})" if component.source else ""
    entry = [f"{title}{where}, {component.licence}"]
    if component.modified:
        entry[0] += ", modified"
    if component.files:
        entry.append(f"  Files: {', '.join(component.files)}")
    entry.append(f"  Licence: {path}")
    if component.notice:
        writes[f"{FOLDER}/{component.name}-{NOTICE}"] = component.notice
        entry.append(f"  Notice: {FOLDER}/{component.name}-{NOTICE}")
    new = _with_entry(notice or new_notice(repo, year), path, entry)
    if new is not None:
        writes[NOTICE] = new
    return writes


def _in_file_name(licence: str) -> str:
    return licence.replace(" WITH ", "-WITH-")


def with_owner(notice: str, year: int) -> str:
    """Return a NOTICE with our copyright line under its title."""
    title, _, rest = notice.partition("\n")
    ending = "\r\n" if title.endswith("\r") else "\n"
    return f"{title}\nCopyright {year} {OWNER}{ending}{rest}"


def credited(notice: str, path: str) -> bool:
    """Return True when the NOTICE already names a text's component in its prose."""
    return _says(notice, _component(path))


def _component(path: str) -> str:
    """Return the component a LICENSES path is for, "" for one named otherwise."""
    name = PurePosixPath(path).name
    if name.endswith(f"-{NOTICE}"):
        return name.removesuffix(f"-{NOTICE}")
    licence = licence_id(name)
    if licence is None:
        return ""
    # By length, because a file name can have the id in another letter case.
    return name.removesuffix(".txt")[: -len(licence) - 1]


def _says(notice: str, name: str) -> bool:
    """Return True when the NOTICE has ``name`` as words, however it joins them.

    The project's own title and copyright lines, and our section title, credit
    nobody.
    """
    words = "[\\W_]*".join(re.findall(r"[a-z0-9]+", name.casefold()))
    body = "\n".join(notice.splitlines()[2:]).replace(_TITLE, "").casefold()
    found = re.search(rf"(?<![a-z0-9]){words}(?![a-z0-9])", body)
    return bool(words) and found is not None


def name_text(notice: str, path: str) -> str:
    """Return the NOTICE with an entry for a component it doesn't credit.

    The entry holds what the file name says. Which files came from the
    component isn't in the name, so the entry has no Files line.
    """
    licence = licence_id(PurePosixPath(path).name)
    entry = [f"{_component(path)}, {licence}", f"  Licence: {path}"]
    return _with_entry(notice, path, entry) or notice


def without_files(notice: str) -> list[str]:
    """Return the licence path of each entry with no Files line."""
    return [
        path
        for entry in _entries(notice)
        if "Files" not in entry
        for path in entry["Licence"]
    ]


def name_folder(notice: str, folder: str, licence_file: str, licence: str) -> str:
    """Return the NOTICE with an entry for a folder copied in with its LICENSE."""
    entry = [
        f"{PurePosixPath(folder).name}, {licence}",
        f"  Files: {folder}/",
        f"  Licence: {licence_file}",
    ]
    return _with_entry(notice, licence_file, entry) or notice


def _with_entry(notice: str, path: str, entry: Sequence[str]) -> str | None:
    """Return the NOTICE with ``entry`` at its end, or in place of the one for ``path``.

    Every other line stays as it was, byte for byte. An entry with a line that
    isn't one of our labels was written by hand, so it stays and this is None.
    """
    ending = "\r\n" if "\r\n" in notice else "\n"
    block = ending.join(entry)
    here = f"  Licence: {path}"
    for old in _paragraphs(notice):
        if here in old.splitlines():
            rest = old.strip().splitlines()[1:]
            if not all(x.strip().partition(":")[0] in _LABELS for x in rest):
                return None
            return notice.replace(old.rstrip("\r\n"), block, 1)
    if not notice.endswith("\n"):
        notice += ending
    if _TITLE not in notice:
        block = f"{_TITLE}{ending}{ending}{block}"
    return f"{notice}{ending}{block}{ending}"
