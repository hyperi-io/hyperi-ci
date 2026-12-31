# Project:   HyperI CI
# File:      tests/unit/test_license_check.py
# Purpose:   Comparing a repo with the licence standard, and aligning it
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Comparing a repo with the licence standard, and aligning it.

A repo with no remote uses its own history as the record of what it has given
out, so these run on real git repos and reach no network.
"""

import json
import subprocess
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest
from typer.testing import CliRunner

from hyperi_ci import license_check
from hyperi_ci.cli import app
from hyperi_ci.license_add import add_component
from hyperi_ci.license_check import Status, align, inspect
from hyperi_ci.license_move import text_hash
from hyperi_ci.license_repo import DeclaredClass, Published, RepoReadError
from hyperi_ci.license_rules import load_rules, spdx_text
from hyperi_ci.license_texts import Component

ROOT = Path(__file__).parents[2]
APACHE = spdx_text("Apache-2.0") or ""
MIT = (spdx_text("MIT") or "").replace(
    "<year> <copyright holders>", "2025 HYPERI PTY LIMITED"
)
# Apache-2.0 without its appendix, the same licence in fewer words.
TERMS_ONLY = "".join(APACHE.partition("END OF TERMS AND CONDITIONS")[:2]) + "\n"
MPL = spdx_text("MPL-2.0") or ""
BUNDLE = {
    name: (ROOT / name).read_text(encoding="utf-8")
    for name in ("LICENSE", "COMMERCIAL.md", "AI-TRAINING-POLICY.md")
}
OSS = {".hyperi-ci.yaml": "classification: oss\n", "CONTRIBUTING.md": "x\n"}
APACHE_REPO = {**OSS, "LICENSE": APACHE, "NOTICE": "x\nCopyright 2026 HyperI\n"}
PRODUCT = {
    ".hyperi-ci.yaml": "classification: product\n",
    "SECURITY.md": "x\n",
    "robots.txt": "x\n",
    **BUNDLE,
}
INTERNAL = {".hyperi-ci.yaml": "classification: internal\n"}
_C = "# Copyright: (c) 2026 HYPERI PTY LIMITED\n"
_OWNER = "HYPERI PTY LIMITED (ABN 31 622 581 748). All rights reserved."


def _git(root, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(
        ["git", "-C", str(root), *identity, "-c", "commit.gpgsign=false", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def make(tmp_path):
    """Return a function that commits files to a new repo."""

    def _make(files):
        root = tmp_path / "thing"
        root.mkdir()
        _git(root, "init", "-q", "-b", "main")
        _write(root, files)
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "--no-verify", "--allow-empty", "-m", "x")
        return root

    return _make


def _write(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(text.encode("utf-8"))


def _tree(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


def _template(source, name):
    return BUNDLE.get(name, f"{name} from {source}\n")


def _errors(report):
    return [(f.rule, f.path) for f in report.findings if f.level == "error"]


@pytest.mark.parametrize("files", [APACHE_REPO, {**OSS, "LICENSE": MIT}, PRODUCT])
def test_a_repo_at_the_standard_is_left_as_it_is(make, files):
    root = make(files)
    before = _tree(root)
    report, written = align(root, fetch=_template)
    assert (report.status, report.exit_code, written) == (Status.ALIGNED, 0, [])
    assert _tree(root) == before


_SYNC = "DO NOT EDIT. Published from o/private SECURITY.md. Change it there."


@pytest.mark.parametrize("name", ["SECURITY.md", "robots.txt"])
@pytest.mark.parametrize("has_it", [True, False])
def test_the_template_repos_own_first_line_goes_nowhere_else(make, name, has_it):
    above = f"<!-- {_SYNC} -->\n" if name.endswith(".md") else f"# {_SYNC}\n"
    files = {**PRODUCT, name: f"{above}ours\n"}
    root = make(files if has_it else {k: v for k, v in PRODUCT.items() if k != name})
    report, written = align(root, fetch=lambda source, name: f"{above}theirs\n")
    assert (report.status, written) == (Status.ALIGNED, [name])
    text = (root / name).read_text(encoding="utf-8")
    assert text == ("ours\n" if has_it else "theirs\n")


@pytest.mark.parametrize("nested", ["worktree", "submodule"])
def test_a_nested_repo_named_licence_is_not_a_licence_file(make, nested):
    root = make(APACHE_REPO)
    if nested == "worktree":
        _git(root, "worktree", "add", "-q", ".worktrees/licence")
        _git(root, "worktree", "add", "-q", ".worktrees/other")
    else:
        _git(root, "init", "-q", "licence")
        _git(
            root / "licence", "commit", "-q", "--no-verify", "--allow-empty", "-m", "x"
        )
        _git(root, "add", "licence")
        _git(root, "commit", "-q", "--no-verify", "-m", "x")
    report, written = align(root, fetch=_template)
    assert (report.status, report.findings, written) == (Status.ALIGNED, [], [])


@pytest.mark.parametrize(
    ("files", "move"),
    [
        # Source available to open.
        ({**PRODUCT, ".hyperi-ci.yaml": "classification: oss\n"}, "widen"),
        # Open to source available.
        ({**APACHE_REPO, ".hyperi-ci.yaml": "classification: product\n"}, "tighten"),
        # Open to closed.
        ({**APACHE_REPO, ".hyperi-ci.yaml": "classification: internal\n"}, "tighten"),
        # Its config asks for the other open licence.
        (
            {
                **APACHE_REPO,
                ".hyperi-ci.yaml": "classification: oss\nlicensing:\n  license: MIT\n",
            },
            "swap",
        ),
        (OSS, "first-given"),
        ({".hyperi-ci.yaml": "classification: product\n"}, "first-given"),
        # Something already names another licence, so closing it is no first.
        ({**INTERNAL, "a.py": f"# License: MIT\n{_C}"}, "first-given"),
        ({**INTERNAL, "a.py": "# SPDX-License-Identifier: MIT\n"}, "first-given"),
        ({**INTERNAL, "package.json": '{"license": "MIT"}'}, "first-given"),
        # Two licences to choose from, and a term added to our copyright line.
        ({**INTERNAL, "LICENSE-MIT": MIT, "LICENSE-APACHE": APACHE}, "unknown"),
        (
            {
                **OSS,
                "LICENSE": MIT.replace("LIMITED", "LIMITED. No commercial use."),
            },
            "unknown",
        ),
        (
            {**APACHE_REPO, "LICENSE": APACHE.replace("(50%)", "(51%)")},
            "unknown",
        ),
    ],
)
def test_a_licence_change_writes_nothing_and_needs_the_user(make, files, move):
    root = make(files)
    before = _tree(root)
    report, written = align(root, fetch=_template)
    assert (report.move, report.status) == (move, Status.NEEDS_USER)
    assert (report.exit_code, written) == (3, [])
    assert _tree(root) == before


@pytest.mark.parametrize(
    "edit",
    [
        {"LICENSE": MIT},
        {"LICENSE": APACHE + "\nNo commercial use.\n"},
        {"LICENSE": BUNDLE["LICENSE"]},
        {"LICENSE": BUNDLE["LICENSE"], "a.py": f"# License: BUSL-1.1\n{_C}"},
    ],
)
def test_an_edited_license_goes_back_to_the_one_given_out(make, edit, monkeypatch):
    root = make(APACHE_REPO)
    given = license_check.published(root)
    _write(root, edit)
    assert ("license-file", "LICENSE") in _errors(inspect(root))
    before = _tree(root)
    report, written = align(root, fetch=_template)
    # Going back would lose the edit while no commit has it.
    assert (report.exit_code, written) == (1, [])
    assert _errors(report) == [("uncommitted", "LICENSE")]
    assert _tree(root) == before
    monkeypatch.setattr(license_check, "published", lambda _root: given)
    _git(root, "commit", "-qam", "x")
    report, _ = align(root, fetch=_template)
    assert report.exit_code == 0
    assert (root / "LICENSE").read_text(encoding="utf-8") == APACHE


_PARTS = MIT.split("\n\n")


@pytest.mark.parametrize(
    "edited",
    [
        "\n\n".join(_PARTS[:-1]) + "\n",
        "\n\n".join([*_PARTS[:-2], _PARTS[-1].rstrip(), _PARTS[-2]]) + "\n",
    ],
    ids=["a paragraph gone", "two paragraphs swapped"],
)
def test_text_taken_out_of_a_license_is_an_edit_too(make, edited):
    root = make({**OSS, "LICENSE": MIT})
    _write(root, {"LICENSE": edited})
    report, written = align(root, fetch=_template)
    assert (_errors(report), written) == ([("uncommitted", "LICENSE")], [])
    assert (root / "LICENSE").read_text(encoding="utf-8") == edited


def test_an_edit_that_is_not_utf_8_is_never_deleted(make):
    root = make({**OSS, "NOTICE": APACHE_REPO["NOTICE"], "COPYING": APACHE})
    (root / "COPYING").write_bytes(b"Copyright Zo\xeb\n")
    report, written = align(root, fetch=_template)
    assert (report.exit_code, written) == (1, ["LICENSE"])
    assert ("license-file", "COPYING") in _errors(report)
    assert (root / "COPYING").read_bytes() == b"Copyright Zo\xeb\n"


def test_a_notice_nobody_can_read_stops_before_a_write(make):
    root = make({**APACHE_REPO, "package.json": '{"name": "x"}\n'})
    (root / "NOTICE").write_bytes(b"Zo\xeb\n  Files: lib\n")
    before = _tree(root)
    assert "package.json" in inspect(root).writes
    report, written = align(root, fetch=_template)
    assert (report.exit_code, written, _tree(root)) == (1, [], before)
    assert (report.status, _errors(report)) == (
        Status.DIFFERS,
        [("notice", "NOTICE")],
    )


def test_a_notice_nobody_can_read_is_fine_with_nothing_to_write(make):
    root = make(PRODUCT)
    (root / "NOTICE").write_bytes(b"Zo\xeb\n")
    report, written = align(root, fetch=_template)
    assert (report.status, report.exit_code, written) == (Status.ALIGNED, 0, [])


_THEIRS = MIT.replace("HYPERI PTY LIMITED", "Jane Doe")
MIT_TEXT = (spdx_text("MIT") or "").encode()
_GPL = "      GNU GENERAL PUBLIC LICENSE\n       Version 3, 29 June 2007\n"
_LGPL = _GPL.replace("GENERAL", "LESSER GENERAL")
_FAST = "\nFast, MIT\n  Files: lib/fast.json\n  Licence: LICENSES/fast-MIT.txt\n"


@pytest.mark.parametrize(
    ("files", "notice", "found"),
    [
        ({"lib/fast.LICENSE": _THEIRS}, "", ["error lib/fast.LICENSE"]),
        ({"lib/fast.licence.txt": _THEIRS}, "", ["error lib/fast.licence.txt"]),
        # NOTICE says what it's for, by the file beside it or by its own name.
        ({"lib/fast.LICENSE": _THEIRS, "LICENSES/fast-MIT.txt": _THEIRS}, _FAST, []),
        ({"lib/fast.LICENSE": _THEIRS}, "\nX, MIT\n  Licence: lib/fast.LICENSE\n", []),
        # REUSE's kind has no licence in it.
        ({"lib/fast.json.license": "SPDX-License-Identifier: _THEIRS\n"}, "", []),
        (
            {"lib/fast/a.c": "", "lib/fast.LICENSE": _THEIRS},
            "\nF, MIT\n  Files: lib/fast/\n",
            [],
        ),
        ({"lib/fast.LICENSE": "Keep out.\n", "lib/..LICENSE": _THEIRS}, "", []),
        ({"lib/LICENSE.MIT": _THEIRS}, "", ["note lib/LICENSE.MIT"]),
        ({"LICENSE.csv": "a,b\n", "lib/LICENSE.JSON": "{}\n"}, "", []),
        ({"data/x/LICENSE.GPL": _GPL}, "", ["error data/x/LICENSE.GPL"]),
        ({"LICENSE.GPL": _GPL}, "", ["error LICENSE.GPL"]),
        ({"LICENSE.GPL": f"Copyright 2020 Jo\n{_GPL}"}, "", ["error LICENSE.GPL"]),
        (
            {"lib/LICENSE.GPL": "GNU Affero General Public License v3.0\n"},
            "",
            ["error lib/LICENSE.GPL"],
        ),
        ({"lib/LICENSE.GPL": "GNU LESSER GENERAL PUBLIC LICENSE\n"}, "", []),
        # Only a licence we can read is another one to take.
        (
            {"lib/LICENSE.GPL": _GPL, "lib/LICENSE.MIT": ""},
            "",
            ["error lib/LICENSE.GPL"],
        ),
        ({"data/x/COPYING": _GPL}, "", ["error data/x/COPYING", "note data/x/COPYING"]),
        ({"lib/fast.LICENSE": _GPL}, "", ["error lib/fast.LICENSE"]),
        ({"tests/x/LICENSE.GPL": _GPL}, "", []),
        # LGPL-3.0 ships with the GPL text.
        (
            {"l/LICENSE.GPL": _GPL, "l/COPYING.LESSER": _LGPL},
            "",
            ["note l/LICENSE.GPL"],
        ),
        (
            {"LICENSE.GPL": _GPL, "LICENSE.MIT": _THEIRS},
            "",
            ["note LICENSE.GPL", "note LICENSE.MIT"],
        ),
        (
            {"lib/fast.LICENSE": _GPL, "lib/fast.COPYING": _THEIRS},
            "\nSee lib/fast.COPYING\n",
            ["note lib/fast.LICENSE"],
        ),
        (
            {"docs/LICENSE.csv": 'name\n"GNU General Public License"\n"MIT License"\n'},
            "",
            [],
        ),
        # Either one will do, so taking the other is fine.
        (
            {"lib/LICENSE.GPL": _GPL, "lib/LICENSE.MIT": _THEIRS},
            "",
            ["note lib/LICENSE.GPL", "note lib/LICENSE.MIT"],
        ),
    ],
)
def test_a_licence_for_one_file_and_a_copyleft_one(make, files, notice, found):
    notice = f"{APACHE_REPO['NOTICE']}{notice}"
    extra = {"lib/fast.json": "{}\n", "NOTICE": notice, **files}
    report = inspect(make({**APACHE_REPO, **extra}))
    said = [f for f in report.findings if f.rule == "component"]
    assert sorted(f"{f.level} {f.path}" for f in said) == found


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        (
            "Accepting Warranty",
            "Taking Warranty",
            [
                "reads like Apache-2.0, with other words in 1 place",
                'has "9. Taking Warranty", and Apache-2.0 has "9. Accepting Warranty"',
            ],
        ),
        ("work of authorship,", "work of authorship", ["and other punctuation"]),
    ],
)
def test_an_unknown_text_says_where_it_differs(make, old, new, said):
    text = APACHE_REPO["LICENSE"].replace(old, new, 1)
    assert text != APACHE_REPO["LICENSE"]
    report = inspect(make({**APACHE_REPO, "LICENSE": text}))
    found = [f.text for f in report.findings if f.rule == "text"]
    assert report.exit_code == 3 and len(found) == len(said)
    assert all(x in y for x, y in zip(said, found, strict=True))


@pytest.mark.parametrize("notice", ["\nFast, MIT\n  Licence: COPYING\n", ""])
@pytest.mark.parametrize(
    "theirs",
    [_THEIRS.encode(), _LGPL.encode(), b"Keep out.\n", b"Zo\xeb, MIT\n", MIT_TEXT],
)
def test_align_never_deletes_a_root_licence_not_ours(make, monkeypatch, notice, theirs):
    files = {k: v for k, v in APACHE_REPO.items() if k != "LICENSE"}
    files |= {"LICENSE.md": APACHE_REPO["LICENSE"], "NOTICE": f"{_OWNER}\n{notice}"}
    root = make(files)
    (root / "COPYING").write_bytes(theirs)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "-m", "x")
    main = Published({"LICENSE": APACHE_REPO["LICENSE"]})
    monkeypatch.setattr(license_check, "published", lambda _root: main)
    report, _ = align(root, fetch=_template)
    assert _errors(report) == ([] if notice else [("license-file", "COPYING")])
    assert (root / "COPYING").read_bytes() == theirs
    assert (root / "LICENSE").is_file() and not (root / "LICENSE.md").exists()


def test_a_file_notice_says_was_copied_in_is_never_a_template(make):
    entry = "Fast, MIT\n  Files: COMMERCIAL.md\n  Licence: LICENSES/fast-MIT.txt\n"
    theirs = {"COMMERCIAL.md": "Fast's terms.\n", "LICENSES/fast-MIT.txt": MIT}
    root = make({**PRODUCT, **theirs, "NOTICE": f"{_OWNER}\n\n{entry}"})
    report, _ = align(root, fetch=_template)
    assert ("bundle", "COMMERCIAL.md") in _errors(report)
    assert (root / "COMMERCIAL.md").read_text(encoding="utf-8") == "Fast's terms.\n"


@pytest.mark.parametrize(
    ("text", "found"),
    [("x = 1\n", 1), ("# Modified\nx\n", 0), ("# Modifications (c) 2026 Us\n", 0)],
)
def test_a_file_notice_says_we_changed_has_to_say_so(make, text, found):
    entry = "Fast, MIT, modified\n  Files: a.py\n  Licence: LICENSES/fast-MIT.txt\n"
    notice = f"{APACHE_REPO['NOTICE']}\n{entry}"
    files = {"a.py": text, "LICENSES/fast-MIT.txt": MIT, "NOTICE": notice}
    report = inspect(make({**APACHE_REPO, **files}))
    assert [f.level for f in report.findings if f.path == "a.py"] == ["note"] * found


def test_a_stop_in_a_later_pass_puts_back_what_the_first_wrote(make):
    policy = "AI-TRAINING-POLICY.md"
    root = make({k: v for k, v in PRODUCT.items() if k != policy})
    copy = {"p/package.json": '{"name": "p"}\n', f"p/{policy}": f"{BUNDLE[policy]}\n"}
    _write(root, copy)
    before = _tree(root)
    report, written = align(root, fetch=_template)
    # The root file goes in first, and only then is the copy out of date.
    assert (_errors(report), written) == ([("uncommitted", f"p/{policy}")], [])
    assert (report.status, _tree(root)) == (Status.DIFFERS, before)


def test_an_error_part_way_puts_back_what_was_written(make, monkeypatch):
    root = make({**OSS, "LICENSE": APACHE, "a.py": "x\n"})
    before = _tree(root)
    calls = []

    def _inspect(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise RepoReadError("GitHub did not answer")
        return inspect(*args, **kwargs)

    monkeypatch.setattr(license_check, "inspect", _inspect)
    with pytest.raises(RepoReadError):
        align(root, fetch=_template)
    assert len(calls) == 2 and _tree(root) == before


@pytest.mark.parametrize(
    ("notice", "exit_code"),
    [
        ("thing\n", 0),
        # Only the first licence line is a header's, so a set of lines misses it.
        (f"{_C}# License: BUSL-1.1\n" + "x\n" * 45 + "# License: BUSL-1.1\n", 1),
    ],
)
def test_an_uncommitted_notice_only_gains_lines(make, notice, exit_code):
    root = make({**OSS, "LICENSE": APACHE})
    _write(root, {"NOTICE": notice})
    report, written = align(root, fetch=_template)
    assert report.exit_code == exit_code, report
    kept = (root / "NOTICE").read_text(encoding="utf-8")
    assert (kept == notice) if exit_code else kept.startswith(notice)
    assert written == ([] if exit_code else ["NOTICE"])


@pytest.mark.parametrize("marker", ["fork", "spike", ""])
def test_add_writes_nothing_where_align_only_reports(make, tmp_path, marker):
    config = f"classification: {marker}\n" if marker else "x: 1\n"
    root = make({".hyperi-ci.yaml": config, "a.py": "x\n"})
    before = _tree(root)
    (tmp_path / "text").write_text(MIT, encoding="utf-8")
    options = ["--from", str(tmp_path / "text"), "--files", str(root / "a.py")]
    command = ["licenses", "add", "fast", *options, "--project-dir", str(root)]
    result = CliRunner().invoke(app, command)
    assert result.exit_code == 1 and "nothing is written here" in result.output
    assert _tree(root) == before


def _named(table):
    return f'[{table}]\nname = "fast"\nlicense = "BUSL-1.1"\n'


@pytest.mark.parametrize(
    ("listed", "name", "text"),
    [
        ("lib/fast", "lib/fast/package.json", '{"name": "fast"}\n'),
        ("lib/fast\n  Files: other", "lib/fast/package.json", '{"name": "fast"}\n'),
        ("lib/fast/", "lib/fast/Cargo.toml", _named("package")),
        ("lib/*.py", "lib/fast.py", "x = 1\n"),
        ("lib/fast.py", "lib/fast.py", f"# License: BUSL-1.1\n{_C}x = 1\n"),
        ("lib/pyproject.toml", "lib/pyproject.toml", _named("project")),
    ],
)
def test_a_file_only_the_notice_says_was_copied_in_is_left_alone(
    make, listed, name, text
):
    entry = f"fast 1.0, MIT\n  Files: README.md, {listed}\n"
    notice = f"{APACHE_REPO['NOTICE']}\n{entry}  Licence: LICENSES/fast-MIT.txt\n"
    theirs = {name: text, "LICENSES/fast-MIT.txt": MIT.replace("HYPERI", "A.")}
    root = make({**APACHE_REPO, **theirs, "README.md": "x\n", "NOTICE": notice})
    report, _ = align(root, fetch=_template)
    assert (root / name).read_text(encoding="utf-8") == text
    assert not [f for f in report.findings if f.path == name]
    # Without that line it reads as ours.
    if text != "x = 1\n":
        (root / "NOTICE").write_text(APACHE_REPO["NOTICE"], encoding="utf-8")
        assert name in inspect(root).writes


def test_what_add_wrote_never_stops_align(make, tmp_path):
    root = make({**APACHE_REPO, "a.py": "x\n", "README.md": "x\n"})
    text = tmp_path / "text"
    text.write_text(MIT.replace("HYPERI PTY LIMITED", "A. Person"), encoding="utf-8")
    add_component(root, Component("fast", "", files=["a.py"]), str(text))
    _write(root, {"pyproject.toml": '[project]\nname = "thing"\n'})
    report, written = align(root, fetch=_template)
    assert report.exit_code == 0
    assert "pyproject.toml" in written


@pytest.mark.parametrize("marker", ["product", "internal"])
def test_editing_the_class_never_moves_the_licence(make, marker):
    root = make(APACHE_REPO)
    _write(root, {".hyperi-ci.yaml": f"classification: {marker}\n"})
    report, written = align(root, fetch=_template)
    assert (report.exit_code, written) == (3, [])


@pytest.fixture
def closed(monkeypatch):
    """Give the internal licence a text and its other file, and return both."""
    name = "LicenseRef-HyperI-Proprietary"
    texts = {
        "LICENSE": f"Copyright (c) <YEAR> {_OWNER}\nKeep out.\n",
        "AI-TRAINING-POLICY.md": "No training.\n",
    }
    rules = load_rules()
    first, second = (text_hash(x, rules.policy.owners) for x in texts.values())
    licence = replace(
        rules.licenses[name],
        texts=(first,),
        files={"AI-TRAINING-POLICY.md": (second,)},
    )
    policy = replace(rules.policy, texts={**rules.policy.texts, first: name})
    changed = replace(rules, policy=policy, licenses={**rules.licenses, name: licence})
    monkeypatch.setattr(license_check, "load_rules", lambda: changed)
    return texts


def test_an_internal_repo_that_names_no_licence_gets_its_first(make, closed):
    header = f"# License: Proprietary\n{_C}"
    wheel = {"pyproject.toml": _WHEEL, "w/pyproject.toml": _WHEEL}
    root = make({**INTERNAL, "a.py": header, **wheel})
    report = inspect(root)
    assert (report.move, report.status) == ("first-closed", Status.DIFFERS)

    def fetch(source, name):
        return closed.get(name, "x\n")

    report, _ = align(root, fetch=fetch)
    assert (report.move, report.exit_code) == ("first-closed", 0)
    assert "<YEAR>" not in (root / "LICENSE").read_text(encoding="utf-8")
    # A wheel nobody publishes needs no licence files.
    assert not (root / "w/LICENSE").exists()
    # The answer is the same before the first push, and after a commit.
    assert align(root, fetch=fetch)[1] == []
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "-m", "x")
    assert inspect(root, given=Published({})).move == "first-closed"


@pytest.mark.parametrize("name", ["LICENSE", "COMMERCIAL.md"])
def test_a_fetched_text_the_rules_do_not_know_is_never_written(make, name):
    root = make({**PRODUCT, "a.py": f"# License: FSL-1.1-ALv2\n{_C}"})
    (root / name).unlink()
    before = _tree(root)
    with pytest.raises(RepoReadError, match="nothing is written"):
        align(root, fetch=lambda _source, _name: "Do what you like.\n")
    assert _tree(root) == before


@pytest.mark.parametrize(
    ("org", "status"), [("fork", Status.REPORTED), ("spike", Status.ALIGNED)]
)
def test_a_branch_cannot_turn_a_fork_into_ours(make, monkeypatch, org, status):
    root = make({**PRODUCT, "a.py": f"# License: FSL-1.1-ALv2\n{_C}"})
    said = DeclaredClass("product", ".hyperi-ci.yaml", org)
    monkeypatch.setattr(license_check, "declared_class", lambda *_: said)
    assert align(root, fetch=_template)[0].status == status


@pytest.mark.parametrize(
    ("files", "code"),
    [
        # Upstream's licence, a stage with none yet, another holder, no class.
        ({".hyperi-ci.yaml": "classification: fork\n", "LICENSE": "GPL"}, 0),
        ({".hyperi-classification": "spike\n"}, 0),
        ({**OSS, "LICENSE": MIT.replace("HYPERI PTY LIMITED", "Someone Else")}, 0),
        ({"LICENSE": APACHE}, 1),
        # Our file on a fork.
        ({".hyperi-ci.yaml": "classification: fork\n", "COMMERCIAL.md": "x"}, 1),
    ],
)
def test_some_repos_are_only_reported(make, files, code):
    root = make(files)
    before = _tree(root)
    report, written = align(root, fetch=_template)
    assert (report.status, report.exit_code, written) == (Status.REPORTED, code, [])
    assert _tree(root) == before


_WHEEL = '[project]\nname = "x"\n\n[build-system]\nrequires = []\n'
_TABLE = _WHEEL.replace(
    'name = "x"\n',
    'name = "x"\nlicense = {text = "Apache-2.0"}\n'
    'classifiers = ["License :: OSI Approved", "Typed"]\n',
)
_NPM = {
    "p/package.json": '{"name": "p", "license": "SEE LICENSE IN LICENSE"}',
    "p/LICENSE": BUNDLE["LICENSE"],
    "p/AI-TRAINING-POLICY.md": BUNDLE["AI-TRAINING-POLICY.md"],
}
_CRATE = '[package]\nname = "part"\nlicense = "Apache-2.0"\npublish = false\n'


@pytest.mark.parametrize(
    ("base", "extra", "path", "expected"),
    [
        # Our old licence in a header, then one copied in under another.
        (
            APACHE_REPO,
            {"a.py": f"# License: FSL-1.1-ALv2 - HYPERI PTY LIMITED\n{_C}"},
            "a.py",
            f"# License: Apache-2.0 - HYPERI PTY LIMITED\n{_C}",
        ),
        (PRODUCT, {"a.py": f"# License: MIT\n{_C}"}, "a.py", None),
        (
            APACHE_REPO,
            {"third_party/x/a.py": f"# License: BUSL-1.1\n{_C}"},
            "third_party/x/a.py",
            None,
        ),
        (APACHE_REPO, {"NOTICE": "thing\n"}, "NOTICE", "thing\nCopyright {year}"),
        (
            APACHE_REPO,
            {"LICENSES/fast-MIT.txt": MIT},
            "NOTICE",
            "Third-party components\n\nfast, MIT\n  Licence: LICENSES/fast-MIT.txt\n",
        ),
        (
            APACHE_REPO,
            {"third_party/fast/LICENSE": MIT, "third_party/fast/a.c": "x"},
            "NOTICE",
            "fast, MIT\n  Files: third_party/fast/\n",
        ),
        (
            APACHE_REPO,
            {"Dockerfile": 'LABEL org.opencontainers.image.licenses="BUSL-1.1"\n'},
            "Dockerfile",
            'LABEL org.opencontainers.image.licenses="Apache-2.0"\n',
        ),
        (
            APACHE_REPO,
            {"README.md": "![x](https://img.shields.io/badge/license-BUSL--1.1-blue)"},
            "README.md",
            "![x](https://img.shields.io/badge/license-Apache--2.0-blue)",
        ),
        (
            APACHE_REPO,
            {"pyproject.toml": _WHEEL},
            "pyproject.toml",
            'license = "Apache-2.0"\n',
        ),
        (
            PRODUCT,
            {"pyproject.toml": _WHEEL + "\n"},
            "pyproject.toml",
            'license-files = ["LICENSE", "COMMERCIAL.md", "AI-TRAINING-POLICY.md"]',
        ),
        (
            {**PRODUCT, "COMMERCIAL.md": "Free for everybody.\n"},
            {},
            "COMMERCIAL.md",
            BUNDLE["COMMERCIAL.md"],
        ),
        # A private helper needs no licence of its own.
        (APACHE_REPO, {"tool/package.json": "{}"}, "tool/package.json", None),
        # The words are MIT's, and nobody holds the copyright.
        (
            {**OSS, "LICENSE": spdx_text("MIT") or ""},
            {},
            "LICENSE",
            " HYPERI PTY LIMITED\n\nPermission is",
        ),
        (
            APACHE_REPO,
            {"pyproject.toml": _TABLE},
            "pyproject.toml",
            'license = "Apache-2.0"\nclassifiers = ["Typed"]\n',
        ),
        # Copied in with the repo's own licence, then a crate of ours with it.
        (
            APACHE_REPO,
            {"vendor/fast/LICENSE": APACHE, "vendor/fast/a.c": "x"},
            "NOTICE",
            "fast, Apache-2.0\n  Files: vendor/fast/\n",
        ),
        (
            APACHE_REPO,
            {"part/LICENSE": APACHE, "part/a.c": "x"},
            "NOTICE",
            "part, Apache-2.0\n  Files: part/\n",
        ),
        (
            APACHE_REPO,
            {"part/LICENSE": APACHE, "part/Cargo.toml": _CRATE},
            "NOTICE",
            None,
        ),
        (
            APACHE_REPO,
            {
                "part/LICENSE": APACHE.replace(
                    "[yyyy] [name of copyright owner]", "2026 HyperSec"
                ),
                "part/a.c": "x",
            },
            "NOTICE",
            None,
        ),
        # A workspace can hold a crate that was copied in.
        (
            APACHE_REPO,
            {
                "Cargo.toml": '[workspace]\nmembers = ["third_party/x"]\n',
                "third_party/x/Cargo.toml": '[package]\nname = "x"\n',
            },
            "third_party/x/Cargo.toml",
            None,
        ),
        # A label from a variable, and one for a licence we never use.
        (
            APACHE_REPO,
            {"a.py": 'x["org.opencontainers.image.licenses"] = spdx\n'},
            "a.py",
            None,
        ),
        (
            APACHE_REPO,
            {"Dockerfile": 'LABEL org.opencontainers.image.licenses="Zlib"\n'},
            "Dockerfile",
            None,
        ),
        # A template's manifest is no manifest yet.
        (APACHE_REPO, {"t/package.json": "{{ x }}"}, "t/package.json", None),
        # A folder of licences credits nothing.
        (
            APACHE_REPO,
            {"docs/legal/LICENSE": MIT, "docs/legal/Zlib.txt": "x"},
            "NOTICE",
            None,
        ),
        # It covers some of the folder, and a person knows what.
        (
            APACHE_REPO,
            {"rules/LICENSE-MICROSOFT.txt": MIT, "rules/a.yaml": "x: 1\n"},
            "NOTICE",
            None,
        ),
    ],
)
def test_align_fixes_one_file_and_then_has_nothing_to_do(
    make, base, extra, path, expected
):
    root = make({**base, **extra})
    before = (root / path).read_text(encoding="utf-8")
    report, _ = align(root, fetch=_template)
    after = (root / path).read_text(encoding="utf-8")
    if expected is None:
        assert after == before
    else:
        year = after.partition("Copyright ")[2][:4]
        assert expected.replace("{year}", year) in after
    assert report.exit_code == 0
    assert align(root, fetch=_template)[1] == []


@pytest.mark.parametrize(
    ("base", "extra", "finding"),
    [
        # What a person or an agent has to settle.
        (APACHE_REPO, {"AI-TRAINING-POLICY.md": "x"}, "bundle"),
        (APACHE_REPO, {"COPYING": APACHE}, "license-file"),
        (APACHE_REPO, {"pyproject.toml": "[project\n"}, "manifest"),
        # Copied in under terms we don't know word for word.
        (
            APACHE_REPO,
            {"third_party/x/LICENSE": f"{MIT}For good only.\n", "third_party/x/a": ""},
            "notice",
        ),
        # Ours once, by its name in it.
        (
            APACHE_REPO,
            {"sub/LICENSE": "HyperSec EULA\n", "sub/a.py": "x = 1\n"},
            "component",
        ),
        (PRODUCT, {**_NPM, "p/COMMERCIAL.md": "Free for everybody.\n"}, "package"),
        (APACHE_REPO, {"Cargo.toml": '[package]\nlicense = "Zlib"\n'}, "manifest"),
        (APACHE_REPO, {"sub/LICENSE": BUNDLE["LICENSE"]}, "component"),
        (APACHE_REPO, {"LICENSES/MIT.txt": MIT}, "texts"),
        (
            APACHE_REPO,
            {"NOTICE": "x\nCopyright 2026 HyperI\nSee LICENSES/gone-MIT.txt.\n"},
            "notice",
        ),
        # NOTICE credits it in prose, so an entry would credit it twice.
        (
            APACHE_REPO,
            {
                "NOTICE": "x\nCopyright 2026 HyperI\nHolds Fast.\n",
                "LICENSES/fast-MIT.txt": MIT,
            },
            "notice",
        ),
        # An entry align writes can't say where an MPL part's source is.
        (APACHE_REPO, {"LICENSES/tls-MPL-2.0.txt": MPL}, "notice"),
        (
            APACHE_REPO,
            {
                "a.py": f"# License: BUSL-1.1\n# Copyright (c) 2020 Someone\n{_C}",
            },
            "header",
        ),
    ],
)
def test_what_align_leaves_is_listed_and_fails_the_check(make, base, extra, finding):
    root = make({**base, **extra})
    report, _ = align(root, fetch=_template)
    assert finding in {rule for rule, _ in _errors(report)}
    assert report.exit_code == 1


def test_a_folder_under_an_old_licence_of_ours_is_left_whole(make):
    old = {"sub/LICENSE": BUNDLE["LICENSE"], "sub/a.py": f"# License: BUSL-1.1\n{_C}"}
    root = make({**APACHE_REPO, **old})
    report, written = align(root, fetch=_template)
    assert (report.exit_code, written) == (1, [])


@pytest.mark.parametrize("name", ["NOTICE", "LICENSE"])
@pytest.mark.parametrize("kind", ["link", "latin-1"])
def test_a_file_that_cannot_be_read_as_text_is_listed_and_kept(
    make, tmp_path, name, kind
):
    root = make({**APACHE_REPO, "LICENSES/fast-MIT.txt": MIT})
    outside = tmp_path / "outside"
    outside.write_bytes("Zo\u00eb\n".encode("latin-1"))
    (root / name).unlink()
    if kind == "link":
        (root / name).symlink_to(outside)
    else:
        (root / name).write_bytes(outside.read_bytes())
    report, _ = align(root, fetch=_template)
    assert name in {path for _, path in _errors(report)}
    assert (root / name).is_symlink() is (kind == "link")
    assert outside.read_bytes() == (root / name).read_bytes()


def test_a_file_git_ignores_is_kept(make):
    root = make({**PRODUCT, ".gitignore": "robots.txt\n"})
    report, written = align(root, fetch=_template)
    assert (_errors(report), written) == ([("bundle", "robots.txt")], [])
    assert (root / "robots.txt").read_text(encoding="utf-8") == "x\n"


def test_deny_never_passes_a_licence_that_is_not_the_repos(make):
    deny = '[licenses]\nallow = ["MIT"]\n'
    crate = '[package]\nname = "x"\nlicense = "Zlib"\n'
    root = make({**APACHE_REPO, "Cargo.toml": crate, "deny.toml": deny})
    align(root, fetch=_template)
    assert (root / "deny.toml").read_text(encoding="utf-8") == deny


def test_a_cargo_workspace_ends_with_every_crate_shipping_its_licence(make):
    crate = '[package]\nname = "{}"\n{}'
    root = make(
        {
            **APACHE_REPO,
            "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n\n[workspace.package]\n',
            "crates/a/Cargo.toml": crate.format("a", ""),
            "crates/b/Cargo.toml": crate.format("b", "publish = false\n"),
            "fuzz/Cargo.toml": crate.format("fuzz", ""),
            "deny.toml": '[licenses]\nallow = ["MIT"]\n',
        }
    )
    report, _ = align(root, fetch=_template)
    assert report.exit_code == 0

    def read(name):
        return tomllib.loads((root / name).read_text(encoding="utf-8"))

    assert read("Cargo.toml")["workspace"]["package"]["license"] == "Apache-2.0"
    assert read("crates/a/Cargo.toml")["package"]["license"] == {"workspace": True}
    assert read("deny.toml")["licenses"]["allow"] == ["MIT", "Apache-2.0"]
    assert (root / "crates/a/LICENSE").readlink() == Path("../../LICENSE")
    # One left behind by a file that moved.
    (root / "crates/a/NOTICE").unlink()
    (root / "crates/a/NOTICE").symlink_to("../gone")
    assert align(root, fetch=_template)[0].exit_code == 0
    assert (root / "crates/a/NOTICE").read_text() == APACHE_REPO["NOTICE"]
    assert not (root / "crates/b/LICENSE").exists()
    # A fuzz crate outside the workspace is nobody's package.
    assert "license" not in read("fuzz/Cargo.toml")["package"]


def test_which_components_one_crate_of_several_holds_is_not_guessed(make):
    root = make(
        {
            **APACHE_REPO,
            "LICENSES/fast-MIT.txt": MIT,
            "Cargo.toml": '[workspace]\nmembers = ["a", "b"]\n',
            "a/Cargo.toml": '[package]\nname = "a"\nlicense = "Apache-2.0"\n',
            "b/Cargo.toml": '[package]\nname = "b"\nlicense = "Apache-2.0"\n',
        }
    )
    report, _ = align(root, fetch=_template)
    assert (root / "a/LICENSE").is_symlink() and not (root / "a/NOTICE").exists()
    left = {(f.path, f.text) for f in report.findings if f.level == "error"}
    said = "its package leaves out NOTICE, LICENSES/*"
    assert left == {("a/Cargo.toml", said), ("b/Cargo.toml", said)}


def test_two_texts_of_one_component_each_get_an_entry(make):
    texts = {"LICENSES/fast-MIT.txt": MIT, "LICENSES/fast-Apache-2.0.txt": APACHE}
    root = make({**APACHE_REPO, **texts})
    assert align(root, fetch=_template)[0].exit_code == 0
    notice = (root / "NOTICE").read_text(encoding="utf-8")
    assert all(f"  Licence: {path}\n" in notice for path in texts)


def test_an_npm_package_gets_copies_that_follow_the_root(make):
    package = '{"name": "x", "license": "Apache-2.0"}'
    root = make(
        {
            **APACHE_REPO,
            "a/package.json": package,
            "b/package.json": package,
            "b/LICENSE": TERMS_ONLY,
        }
    )
    report, _ = align(root, fetch=_template)
    assert report.exit_code == 0
    for name in ("a/LICENSE", "b/LICENSE"):
        assert not (root / name).is_symlink()
        assert (root / name).read_text(encoding="utf-8") == APACHE


def test_a_private_internal_repo_fails_on_its_license_alone(make):
    root = make({**INTERNAL, "Cargo.toml": '[package]\nname = "x"\n'})
    report = inspect(root)
    assert {rule for rule, _ in _errors(report)} == {"license-file"}
    public = inspect(root, given=Published({}, private=False))
    assert "manifest" in {rule for rule, _ in _errors(public)}


def test_line_endings_outside_the_change_stay(make):
    text = f"# License: FSL-1.1-ALv2\r\n{_C}x = 1\r\n"
    root = make({**APACHE_REPO, "a.py": text})
    align(root, fetch=_template)
    assert (root / "a.py").read_bytes() == text.replace(
        "FSL-1.1-ALv2", "Apache-2.0"
    ).encode()


def test_a_template_that_cannot_be_read_stops_before_the_first_write(make):
    root = make({**PRODUCT, "a.py": f"# License: FSL-1.1-ALv2\n{_C}"})
    (root / "SECURITY.md").unlink()
    before = _tree(root)

    def fetch(source, name):
        raise RepoReadError(f"{source} has no {name}")

    with pytest.raises(RepoReadError):
        align(root, fetch=fetch)
    assert _tree(root) == before


def test_the_commands_exit_as_they_say(make, tmp_path):
    root = make({**APACHE_REPO, "a.py": f"# License: FSL-1.1-ALv2\n{_C}"})

    def run(*args):
        return CliRunner().invoke(app, ["licenses", *args, "-C", str(root)])

    checked = run("check", "--json")
    assert checked.exit_code == 1
    [finding] = [f for f in json.loads(checked.output)["findings"] if f["aligns"]]
    assert (finding["path"], finding["line"]) == ("a.py", 1)
    aligned = run("align")
    assert aligned.exit_code == 0 and "wrote a.py" in aligned.output
    assert run("check").exit_code == 0
    _write(root, {".hyperi-ci.yaml": "classification: product\n"})
    moved = run("align")
    assert moved.exit_code == 3 and "nothing is written" in moved.output
    _write(root, {".hyperi-ci.yaml": "classification: [\n"})
    assert run("check").exit_code == 2
