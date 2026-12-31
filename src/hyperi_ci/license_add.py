# Project:   HyperI CI
# File:      src/hyperi_ci/license_add.py
# Purpose:   Fetch a third-party component's licence text and add it to a repo
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Fetch a third-party component's licence text and add it to a repo."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from hyperi_ci.common import curl_read
from hyperi_ci.description_source import remote_slug
from hyperi_ci.license_check import only_reported, uncommitted
from hyperi_ci.license_repo import RepoReadError, declared_class
from hyperi_ci.license_rules import load_rules
from hyperi_ci.license_texts import (
    FOLDER,
    NOTICE,
    Component,
    TextError,
    add,
    exact_licence,
    only_gains,
    recognise_text,
    says_changed,
    text_note,
)
from hyperi_ci.quality.dep_licenses import Mode, Verdict, judge, load_policy
from hyperi_ci.repo_path import confine


class NothingWrittenError(ValueError):
    """The repo's class is never written, or a write would lose an edit."""


def _decoded(body: bytes) -> str:
    # Older releases have Latin-1 texts, and a holder's name must survive.
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("latin-1")


def _text(source: str) -> str:
    """Return the text at an https URL or a path.

    Raises:
        TextError: It could not be read, or it's a web page.

    """
    if "://" not in source:
        return _decoded(Path(source).read_bytes())
    if not source.startswith("https://"):
        raise TextError(f"{source}: only https")
    code, body = curl_read(source)
    if code or not body:
        raise TextError(f"{source} could not be fetched (curl exit {code})")
    text = _decoded(body)
    if text.lstrip()[:15].casefold().startswith(("<!doctype", "<html")):
        raise TextError(f"{source} is a web page, so give the raw file's address")
    return text


def _refuse_or_note(root: Path, slug: str) -> list[str]:
    """Stop where a repo's class is only reported on.

    The class in the repo decides without a network. The org property can still
    say it's a fork, and a new repo isn't on GitHub yet.
    """
    rules, notes = load_rules(), []
    declared = declared_class(root)
    if slug and not (declared.name and only_reported(declared, rules)):
        try:
            declared = declared_class(root, slug)
        except RepoReadError:
            if not declared.name:
                raise
            notes.append(
                f"GitHub didn't say whether {slug} is a fork, so this goes by the "
                "class in the repo"
            )
    if why := only_reported(declared, rules):
        raise NothingWrittenError(f"nothing is written here: {why}")
    return notes


def add_component(
    root: Path, component: Component, text_from: str, notice_from: str = ""
) -> tuple[list[str], list[str]]:
    """Add a component's licence text, its NOTICE and our NOTICE entry.

    Args:
        root: The repo root.
        component: What was copied in. With no licence, a text with exactly the
            SPDX words decides it.
        text_from: Its licence text, an https URL or a path.
        notice_from: The NOTICE it ships, "" when it ships none.

    Returns:
        The paths written, and what is left to do by hand.

    Raises:
        NothingWrittenError: The repo is a fork, a spike or has no class, or a text
            already there has an edit no commit has.
        TextError: A text can't be read or recognised, or we can't ship it.
        RepoPathError: A copied file is outside the repo.
        RepoReadError: The repo's class could not be read anywhere.

    """
    slug = remote_slug(root) or ""
    notes = _refuse_or_note(root, slug)
    text = _text(text_from)
    licence = component.licence or exact_licence(text)
    if licence is None:
        like = recognise_text(text)
        said = (
            f"reads like {like} and has other words" if like else "is one unknown here"
        )
        raise TextError(f"the text {said}, so read it and name it: --license")
    mode = Mode.MODIFIED if component.modified else Mode.VENDORED
    _, verdict, _, rule = judge(licence, mode, load_policy())
    if verdict is Verdict.DENY:
        raise TextError(f"{licence} can't ship in a repo of ours ({rule})")
    paths = [confine(path, root, key="--files") for path in component.files]
    if missing := [str(path) for path in paths if not path.exists()]:
        raise TextError(f"no such file: {', '.join(missing)}")
    files = [path.relative_to(root.resolve()).as_posix() for path in paths]
    if odd := [name for name in files if {",", "\n"} & set(name)]:
        said = f"NOTICE lists files on one line with commas between, so rename {odd[0]}"
        raise TextError(said)
    notice = _text(notice_from) if notice_from else ""
    component = replace(component, licence=licence, files=files, notice=notice)

    ours = root / NOTICE
    writes = add(
        component,
        text,
        # read_text would turn CRLF into LF.
        ours.read_bytes().decode("utf-8") if ours.is_file() else None,
        repo=(slug or root.resolve().name).rsplit("/", 1)[-1],
        year=datetime.now(UTC).year,
    )
    for name, body in writes.items():
        path = confine(name, root, key="its folder")
        if not path.is_file() or (old := path.read_bytes()) == body.encode("utf-8"):
            continue
        # A write would go through a link to a file git knows by another name.
        linked = path != root.resolve() / name
        if not linked and name == NOTICE and only_gains(old.decode("utf-8"), body):
            continue
        if linked or uncommitted(root, name):
            why = "is a link" if linked else "has changes no commit has"
            raise NothingWrittenError(f"nothing is written here: {name} {why}")
    (root / FOLDER).mkdir(exist_ok=True)
    for name, body in writes.items():
        (root / name).write_bytes(body.encode("utf-8"))

    if NOTICE not in writes:
        notes.append(
            f"{NOTICE} has an entry for it in other words, so edit that by hand"
        )
    if verdict is Verdict.ASK:
        notes.append(f"{licence} is on no list ({rule}), so a person decides on it")
    if note := text_note(f"{component.name}-{licence}.txt", text):
        notes.append(f"its text {note}")
    if licence == "Apache-2.0" and not notice:
        notes.append("if its release has a NOTICE, add it with --notice")
    if component.modified:
        notes += [
            f"{name} doesn't say near its top that it was changed"
            for name, path in zip(files, paths, strict=True)
            if path.is_file()
            and not says_changed(path.read_text(encoding="utf-8", errors="replace"))
        ]
    return list(writes), notes
