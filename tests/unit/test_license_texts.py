# Project:   HyperI CI
# File:      tests/unit/test_license_texts.py
# Purpose:   Third-party licence texts, their NOTICE entries and `licenses add`
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Third-party licence texts, their NOTICE entries and ``licenses add``."""

import re
import textwrap

import pytest
from typer.testing import CliRunner

from hyperi_ci import license_repo, license_texts
from hyperi_ci.cli import app
from hyperi_ci.common import run_cmd
from hyperi_ci.license_repo import RepoReadError
from hyperi_ci.license_rules import spdx_ids, spdx_text

MIT_TEMPLATE = spdx_text("MIT") or ""
MIT = MIT_TEMPLATE.replace("<year> <copyright holders>", "2019 Jane Doe")
HYPHENED = MIT.replace("NONINFRINGEMENT", "NON-INFRINGEMENT")
CC0 = spdx_text("CC0-1.0") or ""
MPL = spdx_text("MPL-2.0") or ""
APACHE = spdx_text("Apache-2.0") or ""
_END = "END OF TERMS AND CONDITIONS"
MOVED = (
    APACHE.partition("APPENDIX")[0]
    .replace(_END, "")
    .replace("4. Redis", f"{_END}\n4. Redis")
)
WRAPPED = "\n".join(textwrap.fill(line, 72) for line in APACHE.splitlines())


@pytest.mark.parametrize(
    ("name", "licence"),
    [
        ("fast-MIT.txt", "MIT"),
        ("a-long-name-BSD-3-Clause.txt", "BSD-3-Clause"),
        ("pride-and-prejudice-CC0-1.0.txt", "CC0-1.0"),
        (
            "llvm-Apache-2.0-WITH-LLVM-exception.txt",
            "Apache-2.0 WITH LLVM-exception",
        ),
        ("nasa-LicenseRef-freely-redistributed.txt",
         "LicenseRef-freely-redistributed"),
        ("MIT.txt", None),
        ("fast-MIT.md", None),
        ("fast-Nonsense.txt", None),
    ],
)  # fmt: skip
def test_a_file_name_ends_with_its_licence(name, licence):
    assert license_texts.licence_id(name) == licence


@pytest.mark.parametrize(
    ("name", "text", "problem", "note"),
    [
        ("fast-MIT.txt", MIT, "", ""),
        ("fast-MIT.txt", MIT_TEMPLATE, "placeholder", ""),
        ("fast-MIT.txt", "\n", "empty", None),
        # setuptools' own text names no holder.
        ("s-MIT.txt", MIT.replace("Copyright (c) 2019 Jane Doe", ""), "", "no copyright"),
        ("uap-Apache-2.0.txt", "Apache License, Version 2.0\n", "", "not the full"),
        ("fast-BSD-3-Clause.txt", MIT, "", "not the full"),
        ("fast-MIT-0.txt", MIT, "", "reads as MIT, not MIT-0"),
        ("site-MIT.txt", f"{MIT}\n{CC0}", "", "has the MIT text and more, and reads as CC0"),
        ("site-MIT.txt", f"{HYPHENED}\n{CC0}", "", "has the MIT text and more"),
        ("x-LicenseRef-odd.txt", "Do what you like.\n", "", ""),
        ("fast-NOTICE", "Fast\n", "", ""),
        ("fast.md", MIT, "is not named", None),
    ],
)  # fmt: skip
def test_what_is_wrong_with_a_text_and_what_is_worth_a_look(name, text, problem, note):
    said = license_texts.text_problem(name, text)
    assert problem in said and bool(problem) == bool(said)
    if note is not None:
        noted = license_texts.text_note(name, text)
        assert note in noted and bool(note) == bool(noted)


@pytest.mark.parametrize("name", sorted(spdx_ids()))
def test_each_licence_is_itself_with_a_holder_filled_in(name):
    text = spdx_text(name) or ""
    for old, new in (("<year>", "2020"), ("<YEAR>", "2020"), ("[yyyy]", "2020")):
        text = text.replace(old, new)
    text = re.sub(
        r"<(copyright holders?|owner)>", "Jane Doe", text, count=1, flags=re.I
    )
    assert license_texts.exact_licence(text) == name


@pytest.mark.parametrize(
    "name", ["MIT", "Apache-2.0", "BSD-2-Clause", "ISC", "MPL-2.0"]
)
def test_a_text_is_recognised_over_its_look_alikes(name):
    assert license_texts.recognise_text(spdx_text(name) or "") == name
    assert license_texts.recognise_text("Do what you like.") is None


@pytest.mark.parametrize(
    ("text", "licence"),
    [
        (MIT, "MIT"),
        (MIT.replace("MIT License", "The MIT License (MIT)"), "MIT"),
        (MIT.replace("Jane Doe", "Jane Doe\nAll rights reserved."), "MIT"),
        # Wrapped, a term can start like a copyright line, and it's still a term.
        (WRAPPED, "Apache-2.0"),
        (WRAPPED.replace("(c) You must", "(c) You need not"), None),
        # Older copies word the appendix their own way, and some leave it out.
        (APACHE.replace("[", "{").replace("]", "}"), "Apache-2.0"),
        (APACHE.partition("APPENDIX")[0], "Apache-2.0"),
        (
            APACHE.replace("[yyyy] [name of copyright owner]", "2015 IBM Corp."),
            "Apache-2.0",
        ),
        (f"{APACHE}\nYou may not sell it.\n", None),
        (APACHE.replace("You may obtain", "You may not sell it. You may obtain"), None),
        (f"No commercial use under this license.\n{APACHE}", None),
        (f"Commercial Use Requires A Separate License\n{APACHE}", None),
        (APACHE.replace("Apache License", "Apache License (not for sale)", 1), None),
        (f"{APACHE}\n(c) You may not sell this work.\n", None),
        (APACHE.replace("END OF TERMS AND", "END OF TERMS\nAND"), "Apache-2.0"),
        (MOVED, None),
        (MIT.replace("MIT License", "The MIT license (MIT)\n====="), "MIT"),
        (
            APACHE.replace("END OF TERMS", "10. You may not sell it.\nEND OF TERMS"),
            None,
        ),
        # The JSON licence is MIT and one more sentence.
        (f"{MIT}\nThe Software shall be used for Good, not Evil.\n", None),
        (MIT.replace("sublicense, ", ""), None),
        ("", None),
    ],
)
def test_only_every_word_of_a_licence_is_that_licence(text, licence):
    assert license_texts.exact_licence(text) == licence


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_a_new_entry_leaves_every_other_line_as_it_was(ending):
    path = "LICENSES/b-MIT.txt"
    lines = ["x", "Copyright 2026 HyperI", "", "", "", "    kept  ", "", "end"]
    notice = ending.join(lines)
    new = license_texts.name_text(notice, path)
    assert new.startswith(notice + ending)
    entry = ["Third-party components", "", "b, MIT", f"  Licence: {path}", ""]
    assert new.removeprefix(notice + ending) == ending + ending.join(entry)
    assert license_texts.unnamed(new, [path]) == []
    assert license_texts.without_files(new) == [path]
    owned = license_texts.with_owner(notice, 2026)
    assert owned == notice.replace(
        "x", f"x{ending}Copyright 2026 HYPERI PTY LIMITED", 1
    )


@pytest.mark.parametrize(
    ("path", "answer"),
    [
        ("LICENSES/LogTriage-CC-BY-4.0.txt", True),
        ("LICENSES/attack_data-Apache-2.0.txt", True),
        ("LICENSES/attack-data-NOTICE", True),
        ("LICENSES/black-MIT.txt", False),
        # "categories" and "expressions" credit nobody.
        ("LICENSES/go-BSD-3-Clause.txt", False),
        ("LICENSES/express-MIT.txt", False),
        ("LICENSES/odd.md", False),
        # The project's own name, its owner and our section title.
        ("LICENSES/thing-MIT.txt", False),
        ("LICENSES/hyperi-MIT.txt", False),
        ("LICENSES/components-MIT.txt", False),
        ("LICENSES/logtriage-mit.txt", True),
    ],
)
def test_a_component_credited_in_prose_is_found(path, answer):
    notice = "thing\nCopyright 2026 HyperI\n\nThird-party components\n\nRegular "
    notice += "expressions, log lines by logtriage and Splunk Attack Data. Categories."
    assert license_texts.credited(notice, path) is answer


def test_a_glob_or_a_folder_in_a_notice_names_what_it_covers():
    notice = "See LICENSES/a-*.txt and third_party/fast/."
    assert license_texts.unnamed(notice, ["LICENSES/a-MIT.txt"]) == []
    paths = ["LICENSES/a-MIT.txt", "third_party/fast/x.c"]
    assert license_texts.dead_paths(notice, paths) == []
    assert license_texts.dead_paths(notice, []) == [
        "LICENSES/a-*.txt",
        "third_party/fast",
    ]


def test_a_path_in_a_notice_is_a_whole_path():
    notice = (
        "x\nCopyright 2026 HyperI\n\nSee https://example.com/LICENSES/a.txt and "
        "src/third_party/b.\n\nfast, MIT\n  Files: src/gone.c, src/fast.c, any (part)\n"
        "  Licence: legal/gone.txt\n"
    )
    dead = license_texts.dead_paths(notice, ["src/fast.c"])
    assert dead == ["legal/gone.txt", "src/gone.c"]


@pytest.mark.parametrize(
    ("top", "answer"),
    [
        ("# Changed by us: no globals.\n", True),
        ("/* Altered source versions must be plainly marked as such. */\n", False),
        ("x = 1\n", False),
    ],
)
def test_a_changed_file_says_so_in_words_of_its_own(top, answer):
    assert license_texts.says_changed(top) is answer


def test_an_mpl_entry_says_where_its_source_is():
    path = "LICENSES/tls-MPL-2.0.txt"
    bare = f"tls, MPL-2.0\n  Licence: {path}\n"
    assert license_texts.missing_source(bare, [path]) == [path]
    told = f"tls (https://example.com/tls), MPL-2.0\n  Licence: {path}\n"
    assert license_texts.missing_source(told, [path]) == []
    for name in ("LICENSES/*", "LICENSES/tls-*.txt"):
        said = f"All texts are in {name}.\n"
        assert license_texts.missing_source(said, [path]) == [path]
        assert license_texts.missing_source(f"{said}\n{told}", [path]) == []
    assert license_texts.missing_source("Nothing.\n", [path]) == []


@pytest.fixture
def add(tmp_path):
    """Return a function that runs ``licenses add`` in a folder with a copied file."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src/fast.py").write_text("x = 1\n", encoding="utf-8")
    # Without one, a temp folder inside a checkout would be that checkout.
    run_cmd(["git", "init", "-q", str(tmp_path)])
    marker = tmp_path / ".hyperi-classification"
    marker.write_text("product\n", encoding="utf-8")
    text = tmp_path / "text"

    def _add(body, *args):
        text.write_bytes(body if isinstance(body, bytes) else body.encode("utf-8"))
        command = ["licenses", "add", "fast", "--from", str(text), *args]
        return CliRunner().invoke(app, [*command, "-C", str(tmp_path)])

    return _add


@pytest.mark.parametrize(
    ("marker", "org", "exit_code", "said"),
    [
        ("product", None, 0, "GitHub didn't say whether o/r is a fork"),
        ("product", "fork", 1, "a fork keeps"),
        ("product", "product", 0, "wrote NOTICE"),
        # The repo's own files settle it, so nothing is asked.
        ("fork", "never asked", 1, "a fork keeps"),
        ("", None, 2, "did not answer"),
    ],
)
def test_add_works_offline_and_still_finds_a_fork(
    add, tmp_path, monkeypatch, marker, org, exit_code, said
):
    asked = []

    def _org_class(slug):
        asked.append(slug)
        if org is None:
            raise RepoReadError("GitHub did not answer")
        return org

    monkeypatch.setattr(license_repo, "_org_class", _org_class)
    url = "https://github.com/o/r/"
    run_cmd(["git", "-C", str(tmp_path), "remote", "add", "origin", url])
    text = f"{marker}\n" if marker else ""
    (tmp_path / ".hyperi-classification").write_text(text, encoding="utf-8")
    result = add(MIT, "--files", "src/fast.py")
    assert (result.exit_code, said in result.output) == (exit_code, True), result.output
    assert (tmp_path / "NOTICE").exists() is (exit_code == 0)
    assert asked == ([] if marker == "fork" else ["o/r"])


def test_add_again_never_loses_an_edit(add, tmp_path):
    assert add(MIT, "--files", "src/fast.py").exit_code == 0
    # The same text again changes nothing.
    assert add(MIT, "--files", "src/fast.py").exit_code == 0
    [text] = (tmp_path / "LICENSES").iterdir()
    text.write_text(f"{MIT}Ours too.\n", encoding="utf-8")
    result = add(MIT, "--files", "src/fast.py")
    assert result.exit_code == 1 and "changes no commit has" in result.output
    assert text.read_text(encoding="utf-8").endswith("Ours too.\n")
    # An ignored file is in no commit either.
    (tmp_path / ".gitignore").write_text("LICENSES/\n", encoding="utf-8")
    assert add(MIT, "--files", "src/fast.py").exit_code == 1
    text.write_text(MIT, encoding="utf-8")
    notice = tmp_path / "NOTICE"
    edited = notice.read_text(encoding="utf-8").replace("fast.py", "fast.py, src/b.py")
    notice.write_text(edited, encoding="utf-8")
    result = add(MIT, "--files", "src/fast.py")
    assert result.exit_code == 1 and "NOTICE has changes" in result.output
    assert notice.read_text(encoding="utf-8") == edited


def test_add_never_writes_through_a_link_in_the_repo(add, tmp_path):
    (tmp_path / "LICENSES").mkdir()
    (tmp_path / "LICENSES/fast-MIT.txt").symlink_to("../src/fast.py")
    result = add(MIT)
    assert result.exit_code == 1 and "is a link" in result.output
    assert (tmp_path / "src/fast.py").read_text(encoding="utf-8") == "x = 1\n"


def test_add_refuses_a_name_notice_cannot_list(add, tmp_path):
    (tmp_path / "src/a,b.py").write_text("x\n", encoding="utf-8")
    result = add(MIT, "--files", "src/a,b.py")
    assert result.exit_code == 2 and "commas" in result.output


def test_add_never_writes_through_a_link_out_of_the_repo(add, tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-other"
    outside.mkdir()
    (tmp_path / "LICENSES").symlink_to(outside)
    result = add(MIT, "--files", "src/fast.py")
    assert result.exit_code == 2 and "resolves outside" in result.output
    assert not list(outside.iterdir()) and not (tmp_path / "NOTICE").exists()


def test_add_writes_the_text_the_notice_and_the_entry(add, tmp_path):
    upstream = tmp_path / "upstream"
    upstream.write_text("Fast\nCopyright 2019 Jane Doe\n", encoding="utf-8")
    args = ["--files", "src/fast.py", "--version", "1.4.0", "--modified"]
    args += ["--source", "https://example.com/fast", "--notice", str(upstream)]
    result = add(APACHE, *args)
    assert result.exit_code == 0, result.output
    assert "src/fast.py doesn't say near its top that it was changed" in result.output
    notice = (tmp_path / "NOTICE").read_text(encoding="utf-8")
    assert notice.endswith(
        "Third-party components\n\n"
        "fast 1.4.0 (https://example.com/fast), Apache-2.0, modified\n"
        "  Files: src/fast.py\n"
        "  Licence: LICENSES/fast-Apache-2.0.txt\n"
        "  Notice: LICENSES/fast-NOTICE\n"
    )
    assert (tmp_path / "LICENSES/fast-Apache-2.0.txt").read_text("utf-8") == APACHE
    assert (tmp_path / "LICENSES/fast-NOTICE").read_text("utf-8").startswith("Fast")
    # A second run replaces the entry.
    assert add(APACHE, *args).exit_code == 0
    assert (tmp_path / "NOTICE").read_text(encoding="utf-8") == notice


def test_add_keeps_what_was_there_as_it_was(add, tmp_path):
    notice = tmp_path / "NOTICE"
    before = b"x\r\nCopyright 2026 HyperI\r\n"
    notice.write_bytes(before)
    body = MIT.replace("Jane Doe", "Zo\u00eb").encode("latin-1")
    result = add(body)
    assert result.exit_code == 0, result.output
    text = (tmp_path / "LICENSES/fast-MIT.txt").read_text(encoding="utf-8")
    assert "2019 Zo\u00eb" in text
    after = notice.read_bytes()
    assert after.startswith(before) and after.count(b"\n") == after.count(b"\r\n")
    # An entry written by hand stays, and the person is told.
    by_hand = after.replace(b"fast, MIT\r\n", b"fast, MIT\r\n  Used by the parser.\r\n")
    notice.write_bytes(by_hand)
    result = add(body)
    assert result.exit_code == 0 and "by hand" in result.output
    assert notice.read_bytes() == by_hand


def test_add_names_a_text_with_an_exception_as_check_reads_it(add, tmp_path):
    licence = "Apache-2.0 WITH LLVM-exception"
    assert add(APACHE, "--license", licence).exit_code == 0
    [path] = (tmp_path / "LICENSES").iterdir()
    assert license_texts.licence_id(path.name) == licence


@pytest.mark.parametrize(
    ("body", "args", "said"),
    [
        (MIT, ["--files", "src/gone.py"], "no such file"),
        (MIT, ["--files", "../../etc/passwd"], "outside"),
        (MIT_TEMPLATE, [], "placeholder"),
        ("Do what you like.\n", [], "--license"),
        (MIT, ["--license", "GPL-3.0-only"], "can't ship"),
        (MPL, [], "--source"),
        (MPL, ["--source", "upstream"], "--source"),
        (f"{MIT}Not for evil.\n", [], "reads like MIT"),
        (MIT, ["--license", "MIT AND ISC"], "two texts"),
        (MIT, ["--notice", "http://example.invalid/NOTICE"], "only https"),
    ],
)
def test_add_refuses_and_writes_nothing(add, tmp_path, body, args, said):
    result = add(body, *args)
    assert result.exit_code == 2 and said in result.output
    assert not (tmp_path / "NOTICE").exists()
    assert not list(tmp_path.glob("LICENSES/*"))


def test_add_asks_about_a_licence_on_no_list(add):
    result = add("Do what you like.\n", "--license", "LicenseRef-odd")
    assert result.exit_code == 0 and "a person decides on it" in result.output
