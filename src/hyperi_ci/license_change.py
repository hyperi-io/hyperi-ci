# Project:   HyperI CI
# File:      src/hyperi_ci/license_change.py
# Purpose:   Move repos from one licence to another, once a person has said so
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Move repos from one licence to another, once a person has said so.

The caller names the licence each repo has, the one it gets and the class it
ends up with, and a repo that doesn't match stops the whole run before the
first write. The move goes into the config file, which is what lets
``licenses check`` accept the branch before it merges.
"""

import functools
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import yaml

from hyperi_ci import classification, license_files
from hyperi_ci.common import run_cmd
from hyperi_ci.license_check import (
    LICENSE,
    Before,
    Fetch,
    Inspection,
    Report,
    Template,
    align,
    fetch_template,
    filled,
    given_hash,
    given_license,
    names_another_holder,
    notice_unread,
    uncommitted,
)
from hyperi_ci.license_move import Move, decide, recognise, text_hash
from hyperi_ci.license_repo import (
    NONE,
    Published,
    declared_class,
    license_names,
    local_name,
    published,
)
from hyperi_ci.license_rules import SPDX_SOURCE, License, Rules, load_rules
from hyperi_ci.project_config import find_config, lookup, read_project_config

_CLASS_LINE = re.compile(r"^classification:[^\r\n]*", re.MULTILINE)

# It turns AI crawlers away, a limit an open licence doesn't have. The other files
# a repo gets when missing suit any licence.
_ROBOTS = "robots.txt"

_KEEPS = {
    Move.WIDEN: "This can't be taken back for a version once it's released.",
    Move.TIGHTEN: "Every version already released stays under {was}.",
    Move.SWAP: "Every version already released stays under {was}.",
    Move.FIRST_GIVEN: "A version released with a licence before keeps it.",
    Move.UNKNOWN: "Every version already released keeps the text it has.",
}


class ChangeError(ValueError):
    """A repo isn't as the caller said, or can't take the licence."""


@dataclass(slots=True)
class Change:
    """One repo's move.

    Attributes:
        root: The checkout.
        repo: ``owner/name``, or the folder's name with no remote.
        said: What a person should know about it.
        writes: Path to new text, for the files only a move touches.
        removes: Paths that go with the old licence.
        given: The repo's licence as it will be, for the fixes after the move.
        before: Every file as it was, to undo the move with.
        written: Every path changed.
        report: The check after it.

    """

    root: Path
    repo: str
    said: list[str]
    writes: dict[str, str]
    removes: list[str]
    given: Published
    before: Before
    written: list[str] = field(default_factory=list)
    report: Report | None = None


@dataclass(slots=True)
class _Old:
    """What a move does to the files of the licence a repo leaves.

    Attributes:
        gone: Paths that go.
        writes: Path to new text.
        said: What stays and a person should look at.

    """

    gone: list[str] = field(default_factory=list)
    writes: dict[str, str] = field(default_factory=dict)
    said: list[str] = field(default_factory=list)


def _git(root: Path, *args: str) -> list[str]:
    result = run_cmd(["git", "-C", str(root), *args], check=False, capture=True)
    if result.returncode != 0:
        raise ChangeError(f"{root}: git {args[0]} failed: {result.stderr.strip()}")
    end = "\0" if "-z" in args else "\n"
    return [part for part in result.stdout.split(end) if part]


def _texts(licence: License, rules: Rules, year: int, fetch: Fetch) -> dict[str, str]:
    """Return every text the licence brings, fetched and checked."""
    name = licence.name if licence.source == SPDX_SOURCE else LICENSE
    wanted = {LICENSE: Template(licence.source, name, year, licence.texts[0])}
    for file, known in licence.files.items():
        wanted[file] = Template(licence.source, file, year, known[0])
    for file, source in licence.extras.items():
        wanted[file] = Template(source, file, year)
    owners = rules.policy.owners
    return {file: filled(new, owners, fetch) for file, new in wanted.items()}


def _pointed_at(seen: Inspection, name: str) -> bool:
    folder = PurePosixPath(name).parent
    for base in license_files.MANIFESTS:
        path = (folder / base).as_posix()
        text = seen.read(path) if path in seen.mine else None
        values = license_files.manifest_values(base, text) if text else []
        # With no spelling accepted, only a pointer to LICENSE agrees.
        if any(value and license_files.agrees(value, ()) for value in values):
            return True
    return False


def _old_files(
    root: Path,
    old: License | None,
    new: License,
    rules: Rules,
    texts: dict[str, str],
    fetch: Fetch,
) -> _Old:
    """Work out what becomes of the old licence's files.

    A LICENSE copy goes unless a manifest points at it, because Apache-2.0's text
    names nobody and one on its own reads as somebody else's. ``align`` puts back
    the ones a package ships. A file somebody edited isn't the old licence's any
    more, so it stays, and so does one that may be a copied-in part's.
    """
    policy = rules.policy
    # A repo whose LICENSE we don't know can still hold another licence's files.
    others = [one for one in rules.licenses.values() if one.name != new.name]
    companions = {
        (base, known)
        for one in others
        for base in one.files
        for known in one.files[base]
    }
    seen = Inspection(root, Report(root.name, "", ""), old or new, rules)
    seen.sort_files()
    out = _Old()
    was_open = old is not None and old.level == 2
    if old is not None and was_open:
        _refuse_unclear(seen, old)
        copied = sorted(seen.components)
        out.said += [f"{x} keeps its licence, as a copied-in part" for x in copied]
    for name in seen.mine:
        path = PurePosixPath(name)
        text = seen.read(name)
        if text is None or seen.is_sample(name):
            continue
        if (path.name, text_hash(text, policy.owners)) in companions:
            if path.name not in new.files:
                out.gone.append(name)
            elif text != texts[path.name]:
                out.writes[name] = texts[path.name]
        elif old and "/" in name and license_names([path.name]):
            if recognise(text, policy) != old.name:
                continue
            beside = [(path.parent / one).as_posix() for one in license_files.MANIFESTS]
            # LICENSE-APACHE beside LICENSE can cover one part of the package.
            plain = path.stem.casefold() in ("license", "licence", "copying")
            ours = plain and (seen.has_owner(text) or any(map(seen.is_ours, beside)))
            if was_open and not ours:
                out.said.append(f"{name} stays, because it may be somebody else's")
            elif path.name == LICENSE and _pointed_at(seen, name):
                out.writes[name] = texts[LICENSE]
            else:
                out.gone.append(name)
    _what_named_them(seen, old, new, fetch, out)
    return out


def _refuse_unclear(seen: Inspection, old: License) -> None:
    """Refuse a nested package under the open licence that doesn't say whose it is.

    Every manifest naming that licence is rewritten, and packages get our files.
    """
    unclear = []
    for name in seen.mine:
        path = PurePosixPath(name)
        text = seen.read(name)
        if (
            path.name not in license_files.MANIFESTS
            or "/" not in name
            or text is None
            or seen.is_sample(name)
            or seen.is_ours(name)
        ):
            continue
        # One with its own LICENSE is set aside once the repo's licence differs.
        if any(license_names([x.name]) for x in (seen.root / path.parent).iterdir()):
            continue
        values = license_files.manifest_values(path.name, text)
        if any(value in old.spellings for value in values):
            unclear.append(name)
    if unclear:
        raise ChangeError(
            f"{seen.root}: {', '.join(unclear)} could be somebody else's. Put it in "
            "with `licenses add`, or name us in it"
        )


def _what_named_them(
    seen: Inspection, old: License | None, new: License, fetch: Fetch, out: _Old
) -> None:
    """Drop the links, lists and allowances that only the old licence needed."""
    root = seen.root
    robots = root / _ROBOTS
    extra = old is not None and _ROBOTS in set(old.extras) - set(new.extras)
    if old is not None and extra and _ROBOTS in seen.mine and not robots.is_symlink():
        ours = fetch(old.extras[_ROBOTS], _ROBOTS).encode("utf-8")
        if robots.read_bytes() == ours:
            out.gone.append(_ROBOTS)
        else:
            out.said.append(f"{_ROBOTS} stays, and may still turn AI crawlers away")
    going = {(root / name).resolve() for name in out.gone}
    names = [name for name in seen.mine if not seen.is_sample(name)]
    links = [name for name in names if (root / name).is_symlink()]
    out.gone += [name for name in links if (root / name).resolve() in going]
    for name in names:
        folder = PurePosixPath(name).parent
        text = seen.read(name)
        if PurePosixPath(name).name != "pyproject.toml" or text is None:
            continue
        inside = {
            PurePosixPath(x).relative_to(folder).as_posix(): x in out.gone
            for x in seen.files
            if PurePosixPath(x).is_relative_to(folder)
        }
        gone = [x for x, goes in inside.items() if goes]
        kept = [x for x, goes in inside.items() if not goes]
        fewer = license_files.drop_license_files(text, gone, kept)
        if fewer != text:
            out.writes[name] = fewer
    deny = seen.root_file("deny.toml")
    # A dependency can be under an open licence, so that id stays allowed.
    if deny is not None and old is not None and old.level < 2:
        fewer = license_files.drop_from_deny(deny, old.spellings - new.spellings)
        if fewer != deny:
            out.writes["deny.toml"] = fewer


def _config(root: Path, class_name: str, move: dict[str, str]) -> dict[str, str]:
    """Return the config or marker file with the class and the move in it."""
    path = find_config(root)
    if path is None:
        return {classification.DOTFILE_NAME: f"{class_name}\n"}
    text = before = path.read_bytes().decode("utf-8")
    line = f"classification: {class_name}"
    if _CLASS_LINE.search(text):
        text = _CLASS_LINE.sub(line, text, count=1)
    else:
        text = f"{text.rstrip()}\n\n{line}\n" if text.strip() else f"{line}\n"
    try:
        wanted = {**(yaml.safe_load(before) or {}), "classification": class_name}
        same = yaml.safe_load(text) == wanted
    except (yaml.YAMLError, TypeError) as exc:
        raise ChangeError(f"{path.name} can't be read: {exc}") from exc
    if not same:
        raise ChangeError(f"{path.name}'s classification isn't on one line")
    return {path.name: license_files.with_move(text, move)}


def _refusal(
    root: Path, given: Published, rules: Rules, was: str, to: str
) -> str | None:
    """Return why a repo can't make the move, None when it can."""
    repo = given.slug or root.name
    declared = declared_class(root, given.slug)
    has = given_license(given, rules) or NONE
    chosen = lookup(read_project_config(root).data, "licensing.license")
    if "fork" in (declared.name, declared.org):
        return f"{repo} is a fork, which keeps its upstream's licence"
    if repo.casefold() in {name.casefold() for name in rules.reported_repos}:
        return f"{repo}'s LICENSE files are the templates"
    if has != was:
        return f"{repo} has {has}, not {was}"
    if has == to:
        return f"{repo} is under {to} already"
    if any(names_another_holder(text, rules) for text in given.texts.values()):
        return f"{repo}'s LICENSE names another holder"
    if notice_unread(root):
        return f"{repo}'s NOTICE can't be read, so what was copied in is unknown"
    if chosen and chosen != to:
        return f"{repo}'s config picks {chosen} in licensing.license"
    return _files_refusal(root, repo, given, rules)


def _files_refusal(root: Path, repo: str, given: Published, rules: Rules) -> str | None:
    """Return why the licence files here aren't the ones the move starts from."""
    policy = rules.policy
    names = license_names(path.name for path in root.iterdir() if not path.is_dir())
    if links := [name for name in names if (root / name).is_symlink()]:
        return f"{repo}: {links[0]} is a link, so it isn't written"
    texts = [(root / x).read_bytes().decode("utf-8", "replace") for x in names]
    here = {text_hash(text, policy.owners) for text in texts}
    known = {text_hash(text, policy.owners) for text in given.texts.values()}
    # With no remote, `known` has every version in the history.
    if here != known and (given.slug or not here or not here <= known):
        found = ", ".join(names) or "no LICENSE"
        return f"{repo} has {found} here, which isn't what its default branch has"
    if len(known) > 1 and given_license(given, rules) not in rules.licenses:
        return f"{repo} has more than one licence, so sort that out first"
    return None


def plan(root: Path, was: str, to: str, class_name: str, fetch: Fetch) -> Change:
    """Work out one repo's move, writing nothing.

    Args:
        root: The checkout.
        was: The licence it has, as ``licenses check`` prints it, or ``none``.
        to: The licence it gets.
        class_name: The class it ends up with.
        fetch: Returns a template's text from its source and name.

    Raises:
        ChangeError: The repo isn't as the caller said, or can't take ``to``.
        RepoReadError: Its class, its licence or a template could not be read.

    """
    rules = load_rules()
    if to not in rules.classes.get(class_name, ()):
        raise ChangeError(f"a {class_name} repo can't be under {to}")
    if dirty := uncommitted(root):
        raise ChangeError(f"{root} has {len(dirty)} uncommitted changes")
    if _git(root, "rev-parse", "--is-shallow-repository") != ["false"]:
        raise ChangeError(f"{root} is a shallow clone, so its history is unknown")
    given = published(root)
    if refusal := _refusal(root, given, rules, was, to):
        raise ChangeError(refusal)

    new, old = rules.licenses[to], rules.licenses.get(was)
    now = datetime.now(UTC)
    texts = _texts(new, rules, now.year, fetch)
    record = {
        "repo": given.slug or local_name(root),
        "from": was,
        "to": to,
        "text": given_hash(given, rules),
        "gives": text_hash(texts[LICENSE], rules.policy.owners),
        "date": now.date().isoformat(),
    }
    left = _old_files(root, old, new, rules, texts, fetch)
    tracked = _git(root, "ls-files", "-z")
    # Each of these is the licence it leaves, or `_refusal` stopped it.
    at_root = license_names(name for name in tracked if "/" not in name)
    left.gone += [name for name in at_root if name != LICENSE]
    config = _config(root, class_name, record)
    writes = {**left.writes, **config, LICENSE: texts[LICENSE]}
    for name in writes:
        if (root / name).is_symlink():
            raise ChangeError(f"{root}: {name} is a link, so it isn't written")
        if (root / name).exists() and name not in tracked:
            raise ChangeError(f"{root}: git ignores {name}, so it can't be put back")

    move = decide(None if was == NONE else was, to, rules.policy, named=True)
    said = [f"{was} to {to} ({move}). {_KEEPS[move].format(was=was)}", *left.said]
    if new.level == 2 and move is not Move.WIDEN:
        said.append(_KEEPS[Move.WIDEN])
    if tags := _git(root, "tag", "--sort=-version:refname", "--list", "v*"):
        said.append(f"{len(tags)} version tags here, the newest {tags[0]}")
    if find_config(root) is None:
        said.append(
            "no .hyperi-ci.yaml to record it in, so `licenses check` asks for a "
            "person until it merges"
        )
    if move is Move.TIGHTEN:
        authors = sorted(set(_git(root, "log", "--format=%an")))
        said.append(f"written so far by {', '.join(authors)}")
    after = Published({LICENSE: texts[LICENSE]}, given.slug, given.private)
    repo = given.slug or root.name
    removes = sorted(set(left.gone))
    return Change(root, repo, said, writes, removes, after, Before(root))


def _apply(item: Change, was: str, fetch: Fetch) -> None:
    old = load_rules().licenses.get(was)
    # An npm package can point at LICENSE instead of naming an id.
    pointer = old.manifest.get("package.json") if old else None
    also = {*old.spellings, *([pointer] if pointer else [])} if old else set()
    if dirty := uncommitted(item.root):
        raise ChangeError(f"{item.root} changed since it was checked, {min(dirty)}")
    item.before.keep([*item.removes, *item.writes])
    for name in item.removes:
        (item.root / name).unlink()
    for name, text in item.writes.items():
        (item.root / name).write_bytes(text.encode("utf-8"))
    item.report, item.written = align(
        item.root,
        fetch=fetch,
        given=item.given,
        also_ours=also,
        before=item.before,
    )


def change(
    roots: Iterable[Path],
    *,
    was: str,
    to: str,
    class_name: str,
    fetch: Fetch = fetch_template,
) -> Sequence[Change]:
    """Move every repo to ``to``, or none of them.

    A failure part way puts back every file written, in every repo.

    Args:
        roots: The checkouts.
        was: The licence each one has, as ``licenses check`` prints it, or ``none``.
        to: The licence they get.
        class_name: The class they end up with.
        fetch: Returns a template's text from its source and name.

    Returns:
        What was done to each, and the check after it.

    Raises:
        ChangeError: A repo isn't as the caller said, or can't take ``to``.
        RepoReadError: A repo or a template could not be read.

    """
    roots = [root.resolve() for root in roots]
    if len(set(roots)) != len(roots):
        raise ChangeError("the same checkout is given twice")
    # Each text is fetched once, all of them before the first write.
    fetch = functools.cache(fetch)
    changes = [plan(root, was, to, class_name, fetch) for root in roots]
    try:
        for item in changes:
            _apply(item, was, fetch)
    except BaseException as exc:
        for item in changes:
            try:
                item.before.put_back()
            except OSError as why:
                exc.add_note(f"{item.root} is part moved: {why}")
        raise
    return changes
