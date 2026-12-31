# Project:   HyperI CI
# File:      tests/unit/test_license_files.py
# Purpose:   Reading and setting the licence in file headers and manifests
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Reading and setting the licence in file headers and manifests."""

import pytest

from hyperi_ci.license_files import (
    agrees,
    allow_in_deny,
    drop_license_classifiers,
    header_licenses,
    inherit_license,
    manifest_values,
    plain_license,
    read_header,
    set_header,
    set_license_files,
    set_manifest,
    unpublish,
    workspace_members,
)

_C = "# Copyright: (c) 2026 HYPERI PTY LIMITED\n"
_FAR = "#\n" * 20


@pytest.mark.parametrize(
    ("text", "value", "expected"),
    [
        (
            f"# License:   FSL-1.1-ALv2 -- HYPERI PTY LIMITED\n{_C}",
            "FSL-1.1-ALv2",
            f"# License:   MIT -- HYPERI PTY LIMITED\n{_C}",
        ),
        (
            f"// SPDX-License-Identifier: BUSL-1.1\r\n{_C}",
            "BUSL-1.1",
            f"// SPDX-License-Identifier: MIT\r\n{_C}",
        ),
        (
            "<!-- License: BUSL-1.1 / Copyright (c) 2026 HYPERI PTY LIMITED -->\n",
            "BUSL-1.1",
            "<!-- License: MIT / Copyright (c) 2026 HYPERI PTY LIMITED -->\n",
        ),
        # A box keeps its right edge.
        (
            f"{_C} * License: BUSL-1.1       *\n",
            "BUSL-1.1",
            f"{_C} * License: MIT            *\n",
        ),
        (
            f"License: BUSL-1.1     -->\n{_C}",
            "BUSL-1.1",
            f"License: MIT          -->\n{_C}",
        ),
        (
            f"{_FAR}# License: Proprietary\n{_C}",
            "Proprietary",
            f"{_FAR}# License: MIT\n{_C}",
        ),
        (
            f"# License: MIT AND Apache-2.0\n{_C}",
            "MIT AND Apache-2.0",
            f"# License: MIT\n{_C}",
        ),
    ],
)
def test_a_header_line_changes_and_the_rest_of_it_stays(text, value, expected):
    header = read_header(text)
    assert header is not None and not header.shared
    [(line, named)] = header.named
    assert named == value
    assert set_header(text, [line], "MIT") == expected


@pytest.mark.parametrize(
    ("text", "shared"),
    [
        ("# License: MIT\n# Copyright (c) 2020 Someone Else\n", None),
        ("# License: MIT\nprint('copyright')\n", None),
        (f"# License: MIT\n# Copyright (c) 2020 Someone Else\n{_C}", True),
        ("# License: MIT\n# Copyright (c) 2024 HyperSec Pty Ltd\n", True),
        (f"{_C}# Copyright The Fast Authors\n", True),
        (f"{_C}# SPDX-FileCopyrightText: 2019 Acme\n", True),
        (f"{_C}# \u00a9 Acme\n", True),
        (f"{_C}# Reads each copyright line.\n", False),
    ],
)
def test_somebody_elses_header_is_not_ours(text, shared):
    header = read_header(text)
    assert (header.shared if header else None) is shared


def test_a_long_line_is_data_and_any_holders_licence_is_named():
    text = "x" * 501 + "\n# License: MIT\n# Copyright (c) 2020 Someone Else\n"
    assert header_licenses(text) == ["MIT"]
    assert header_licenses(f"# License: MIT{' ' * 500}\n") == []


def test_a_licence_named_in_the_body_is_no_header():
    header = read_header(_C + "x\n" * 60 + "# License: MIT\n")
    assert header is not None and header.named == ()


@pytest.mark.parametrize(
    ("name", "text", "values"),
    [
        ("Cargo.toml", '[package]\nlicense = "MIT"\n', ["MIT"]),
        ("Cargo.toml", "[package]\nlicense.workspace = true\n", ["file:LICENSE"]),
        ("Cargo.toml", '[package]\nlicense-file = "../LICENSE"\n', ["file:../LICENSE"]),
        ("Cargo.toml", "[workspace]\nmembers = []\n", []),
        ("Cargo.toml", '[workspace.package]\nedition = "2024"\n', [None]),
        ("pyproject.toml", '[project]\nlicense = { text = "MIT" }\n', ["MIT"]),
        (
            "pyproject.toml",
            '[project]\nlicense = { file = "LICENSE" }\n',
            ["file:LICENSE"],
        ),
        ("package.json", '{"license": "MIT"}', ["MIT"]),
        ("package.json", "{}", [None]),
        ("package.json", "[]", []),
    ],
)
def test_what_a_manifest_names(name, text, values):
    assert manifest_values(name, text) == values


@pytest.mark.parametrize(
    ("value", "answer"),
    [
        ("MIT", True),
        ("file:LICENSE", True),
        ("file:../../LICENSE", True),
        ("SEE LICENSE IN LICENSE", True),
        ("file:COMMERCIAL.md", False),
        ("Apache-2.0", False),
    ],
)
def test_a_pointer_to_license_never_disagrees(value, answer):
    assert agrees(value, {"MIT"}) is answer


@pytest.mark.parametrize(
    ("name", "text", "value", "expected"),
    [
        (
            "Cargo.toml",
            '[package]\nname = "x"\nlicense = "OLD"  # ours\n',
            "MIT",
            '[package]\nname = "x"\nlicense = "MIT"  # ours\n',
        ),
        (
            "Cargo.toml",
            '[package]\nlicense = "OLD"\n',
            "file:LICENSE",
            '[package]\nlicense-file = "LICENSE"\n',
        ),
        ("Cargo.toml", '[package]\nlicense = "Zlib"\n', "MIT", None),
        (
            "pyproject.toml",
            '[project]\nname = "x"\n',
            "MIT",
            '[project]\nname = "x"\nlicense = "MIT"\n',
        ),
        # A table the manifest doesn't have is never added.
        ("pyproject.toml", "[tool.ruff]\nline-length = 88\n", "MIT", None),
        (
            "package.json",
            '{\n    "name": "\u00e9",\n    "license": "OLD"\n}\n',
            "MIT",
            '{\n    "name": "\u00e9",\n    "license": "MIT"\n}\n',
        ),
        ("package.json", '{"license": "Zlib"}', "MIT", None),
        ("package.json", "[]", "MIT", None),
        # Only the one value changes, and a nested key of the same name stays.
        (
            "package.json",
            '{\r\n\t"a": {"license": "OLD"},\r\n\t"files": ["x", "y"],'
            '\r\n\t"license": "OLD"\r\n}',
            "MIT",
            '{\r\n\t"a": {"license": "OLD"},\r\n\t"files": ["x", "y"],'
            '\r\n\t"license": "MIT"\r\n}',
        ),
        (
            "package.json",
            '{\n  "name": "x",\n  "files": ["a", "b"]\n}\n',
            "MIT",
            '{\n  "name": "x",\n  "license": "MIT",\n  "files": ["a", "b"]\n}\n',
        ),
        ("package.json", "{}", "MIT", '{\n  "license": "MIT"\n}\n'),
    ],
)
def test_only_an_accepted_value_is_replaced(name, text, value, expected):
    new = set_manifest(name, text, value, lambda now: now in (None, "OLD"))
    assert new == (text if expected is None else expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", '["LICENSE", "NOTICE"]'),
        ('license-files = ["LICENSE", "x/*"]\n', '["LICENSE", "x/*", "NOTICE"]'),
        # Named already, and the file isn't there yet.
        ('license-files = ["LICENSE", "NOTICE"]\n', '["LICENSE", "NOTICE"]'),
    ],
)
def test_license_files_keeps_the_projects_own_entries(text, expected):
    new = set_license_files(f"[project]\n{text}", ["LICENSE", "NOTICE"], ["NOTICE"])
    assert new == f"[project]\nlicense-files = {expected}\n"


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_license_files_goes_right_after_license(ending):
    lines = ["[project]", 'name = "x"', 'license = "MIT"  # ours', 'version = "1"', ""]
    new = set_license_files(ending.join(lines), ["LICENSE"], [])
    lines.insert(3, 'license-files = ["LICENSE"]')
    assert new == ending.join(lines)


def test_a_licence_table_becomes_the_string():
    text = '[project]\nlicense = {file = "LICENSE"}\nname = "x"\n'
    new = plain_license(text, "MIT")
    assert new == '[project]\nlicense = "MIT"\nname = "x"\n'
    for kept in (new, "[tool.x]\n"):
        assert plain_license(kept, "Zlib") == kept


def test_a_licence_classifier_goes_and_the_others_stay():
    text = (
        '[project]\nclassifiers = [\n    "License :: OSI Approved",\n    "Typed",\n]\n'
    )
    new = drop_license_classifiers(text)
    assert "License ::" not in new and '"Typed"' in new
    assert drop_license_classifiers(new) == new


_SHARED = '[workspace]\n\n[workspace.package]\nlicense = "MIT"\n'


@pytest.mark.parametrize(
    ("member", "expected"),
    [
        ('name = "a"  # keep\n', 'name = "a"  # keep\nlicense.workspace = true\n'),
        (
            "license-file.workspace = true  # keep\nx = 1\n",
            "license.workspace = true  # keep\nx = 1\n",
        ),
        ("license-file = { workspace = true }\n", "license = { workspace = true }\n"),
        ('license-file = "LICENSE"\n', None),
        ('license = "Zlib"\n', None),
    ],
)
def test_a_member_inherits_the_licence_the_root_sets(member, expected):
    text = f"[package]\n{member}"
    new = inherit_license(_SHARED, text)
    assert new == (text if expected is None else f"[package]\n{expected}")
    assert inherit_license("[workspace]\n", text) == text


def test_workspace_members_leaves_out_what_the_workspace_excludes(tmp_path):
    cargo = '[workspace]\nmembers = [".", "crates/*"]\nexclude = ["crates/skip"]\n'
    for name in ("a", "skip", "empty"):
        (tmp_path / "crates" / name).mkdir(parents=True)
    for name in ("a", "skip"):
        (tmp_path / "crates" / name / "Cargo.toml").write_text("", encoding="utf-8")
    files = {"crates/a/Cargo.toml", "crates/skip/Cargo.toml"}
    assert workspace_members(tmp_path, cargo, files) == ["crates/a/Cargo.toml"]
    # Copied in, so it isn't one of the repo's own.
    assert workspace_members(tmp_path, cargo, set()) == []
    assert workspace_members(tmp_path, "[package]\n", files) == []
    beside = tmp_path / "repo"
    beside.mkdir()
    outside = '[workspace]\nmembers = ["../crates/a"]\n'
    assert workspace_members(beside, outside, files) == []


def test_unpublish_keeps_a_choice_already_made():
    assert unpublish("[package]\n") == "[package]\npublish = false\n"
    for text in ("[package]\npublish = true\n", "[workspace]\n"):
        assert unpublish(text) == text


@pytest.mark.parametrize(
    ("text", "allow", "private", "expected"),
    [
        (
            '[licenses]\nallow = ["MIT"]  # ours\n',
            "X",
            True,
            '[licenses]\nallow = ["MIT", "X"]  # ours\nprivate = {ignore = true}\n',
        ),
        (
            '[advisories]\nyanked = "deny"\n',
            "X",
            False,
            '[advisories]\nyanked = "deny"\n\n[licenses]\nallow = ["X"]\n',
        ),
        (
            '[licenses]\nprivate = { ignore = false, registries = ["r"] }\n',
            None,
            True,
            '[licenses]\nprivate = { ignore = true, registries = ["r"] }\n',
        ),
        ('[licenses]\nallow = ["X"]\nprivate = { ignore = true }\n', "X", True, None),
        ('[licenses]\nallow = ["MIT"]\n', None, False, None),
    ],
)
def test_deny_passes_the_repos_own_crates(text, allow, private, expected):
    new = allow_in_deny(text, allow, private=private)
    assert new == (text if expected is None else expected)
