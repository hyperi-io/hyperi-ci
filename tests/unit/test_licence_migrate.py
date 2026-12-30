# Project:   HyperI CI
# File:      tests/unit/test_licence_migrate.py
# Purpose:   Bringing a repo to the licence its classification ships under
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Bringing a repo to the licence its classification ships under."""

import json
import tomllib

import pytest

from hyperi_ci import licenses
from hyperi_ci.licence_migrate import (
    MigrateError,
    apply,
    plan,
    rewrite_deny,
    rewrite_header,
    rewrite_manifest,
)

OWN = licenses.own_licences()
OURS = "// Copyright (c) 2026 HYPERI PTY LIMITED\n"


@pytest.mark.parametrize(
    ("text", "expected", "changed"),
    [
        (
            "// SPDX-License-Identifier: FSL-1.1-ALv2\n" + OURS,
            "// SPDX-License-Identifier: BUSL-1.1\n" + OURS,
            [("FSL-1.1-ALv2", "BUSL-1.1")],
        ),
        (
            "# License:   Proprietary - HYPERI PTY LIMITED\n# Copyright: (c) 2026 HYPERI PTY LIMITED\n",
            "# License:   BUSL-1.1 - HYPERI PTY LIMITED\n# Copyright: (c) 2026 HYPERI PTY LIMITED\n",
            [("Proprietary", "BUSL-1.1")],
        ),
        (
            "<!--\nLicense:   FSL-1.1-ALv2 -- HYPERI PTY LIMITED\nCopyright: (c) 2026 HYPERI PTY LIMITED\n-->\n",
            "<!--\nLicense:   BUSL-1.1 -- HYPERI PTY LIMITED\nCopyright: (c) 2026 HYPERI PTY LIMITED\n-->\n",
            [("FSL-1.1-ALv2", "BUSL-1.1")],
        ),
        # Someone else's copyright: never ours to relicense.
        (
            "// SPDX-License-Identifier: FSL-1.1-ALv2\n// Copyright (c) Example Ltd\n",
            None,
            [],
        ),
        # Another project's licence on a file we copied in stays.
        ("# License: Apache-2.0\n" + OURS, None, []),
        ("// SPDX-License-Identifier: BUSL-1.1\n" + OURS, None, []),
        # Past the header block is code, not a header.
        (OURS + "\n" * 20 + "// SPDX-License-Identifier: FSL-1.1-ALv2\n", None, []),
        ("", None, []),
    ],
)
def test_rewrite_header(text, expected, changed):
    new, got = rewrite_header(text, "BUSL-1.1", OWN)
    assert (new, got) == (expected if expected is not None else text, changed)


_CARGO = """\
# Project:   x
[package]
name = "x"
license = "FSL-1.1-ALv2"  # set by hand

[dependencies]
serde = "1"
"""

_FIELDS = licenses.outbound("product")["manifest"]


@pytest.mark.parametrize(
    ("name", "text", "expected", "changed"),
    [
        (
            "Cargo.toml",
            _CARGO,
            _CARGO.replace("FSL-1.1-ALv2", "LicenseRef-BUSL-1.1-HyperI"),
            [("FSL-1.1-ALv2", "LicenseRef-BUSL-1.1-HyperI")],
        ),
        # A license-file has no SPDX id for cargo deny, so it goes.
        (
            "Cargo.toml",
            '[workspace.package]\nlicense-file = "LICENSE"\n',
            '[workspace.package]\nlicense = "LicenseRef-BUSL-1.1-HyperI"\n',
            [("LICENSE", "(removed)"), ("None", "LicenseRef-BUSL-1.1-HyperI")],
        ),
        (
            "Cargo.toml",
            '[workspace.package]\nlicense = "LicenseRef-BUSL-1.1-HyperI"\n',
            None,
            [],
        ),
        (
            "pyproject.toml",
            '[project]\nname = "x"\nlicense = "Proprietary"\n',
            '[project]\nname = "x"\nlicense = "LicenseRef-BUSL-1.1-HyperI"\n'
            'license-files = ["LICENSE", "COMMERCIAL.md", "AI-TRAINING-POLICY.md"]\n',
            [
                ("Proprietary", "LicenseRef-BUSL-1.1-HyperI"),
                ("None", "['LICENSE', 'COMMERCIAL.md', 'AI-TRAINING-POLICY.md']"),
            ],
        ),
        # A table the manifest does not have is never added.
        ("pyproject.toml", "[tool.ruff]\nline-length = 88\n", None, []),
        (
            "package.json",
            '{"name": "x", "license": "MIT"}',
            '{\n  "name": "x",\n  "license": "SEE LICENSE IN LICENSE"\n}\n',
            [("MIT", "SEE LICENSE IN LICENSE")],
        ),
    ],
)
def test_rewrite_manifest(name, text, expected, changed):
    new, got = rewrite_manifest(name, text, _FIELDS)
    assert got == changed
    assert new == (expected if expected is not None else text)


_BUSL = ["LICENSE", "COMMERCIAL.md", "AI-TRAINING-POLICY.md"]


@pytest.mark.parametrize(
    ("classification", "listed", "notice", "expected"),
    [
        ("general-oss", ["LICENSE", "NOTICE"], True, None),
        ("general-oss", ["NOTICE", "LICENSE"], True, None),
        ("general-oss", ["LICENSE", "NOTICE*"], True, None),
        ("general-oss", ["LICENSE"], True, ["LICENSE", "NOTICE"]),
        ("general-oss", [], True, ["LICENSE", "NOTICE"]),
        ("general-oss", [], False, ["LICENSE"]),
        # The terms of the licence the repo is leaving do not ship with the new one.
        ("general-oss", [*_BUSL, "NOTICE"], True, ["LICENSE", "NOTICE"]),
        (
            "product",
            ["LICENSE", "LICENSES/*", "third_party/*/LICENSE"],
            False,
            [*_BUSL, "LICENSES/*", "third_party/*/LICENSE"],
        ),
    ],
)
def test_migrate_keeps_the_other_licence_files_a_package_ships(
    tmp_path, classification, listed, notice, expected
):
    entry = licenses.outbound(classification)
    licence = entry["manifest"]["project.license"]
    line = f"license-files = {json.dumps(listed)}\n" if listed else ""
    project = f'[project]\nname = "x"\nlicense = "{licence}"\n{line}'
    files = _repo(
        tmp_path,
        {
            "pyproject.toml": project,
            **({"NOTICE": "third parties\n"} if notice else {}),
        },
    )
    migration = plan(tmp_path, files, entry, OWN, fetch=lambda source: {})
    if expected is None:
        assert migration.changes == []
    else:
        written = tomllib.loads(migration.writes["pyproject.toml"].decode())
        assert written["project"]["license-files"] == expected


_BUNDLE = {
    "LICENSE": b"Business Source License 1.1\nCopyright (c) <YEAR> HYPERI PTY LIMITED\n",
    "COMMERCIAL.md": b"commercial terms\n",
}

_APACHE = {"LICENSE": b"Apache License\nVersion 2.0, January 2004\n"}


def _repo(tmp_path, files):
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return list(files)


def test_plan_conforms_the_repo_and_lists_what_it_left(tmp_path):
    files = _repo(
        tmp_path,
        {
            "LICENSE": "Business Source License 1.1\nCopyright (c) 2024 HYPERI PTY LIMITED\n",
            "Cargo.toml": _CARGO,
            "src/main.rs": "// SPDX-License-Identifier: FSL-1.1-ALv2\n" + OURS,
            "vendor/lib.c": "// SPDX-License-Identifier: FSL-1.1-ALv2\n" + OURS,
            "README.md": "Licensed FSL-1.1-ALv2, see LICENSE.\nNot FSL-1.1-ALv2x.\n",
        },
    )
    migration = plan(
        tmp_path,
        files,
        licenses.outbound("product"),
        OWN,
        vendored=["vendor"],
        fetch=lambda source: _BUNDLE,
    )
    # A LICENSE matching the template with its own year is current.
    assert set(migration.writes) == {"COMMERCIAL.md", "Cargo.toml", "src/main.rs"}
    assert migration.leftovers == ["README.md:1"]
    apply(tmp_path, migration)
    assert (
        (tmp_path / "src/main.rs")
        .read_text()
        .startswith("// SPDX-License-Identifier: BUSL-1.1\n")
    )
    assert "FSL" in (tmp_path / "vendor/lib.c").read_text()
    again = plan(
        tmp_path,
        files,
        licenses.outbound("product"),
        OWN,
        vendored=["vendor"],
        fetch=lambda s: _BUNDLE,
    )
    assert again.changes == []


@pytest.mark.parametrize(
    ("before", "leftovers"),
    [
        pytest.param("BUSL-1.1", [], id="the-target-licence-is-no-leftover"),
        pytest.param("Proprietary", ["README.md:1"], id="an-old-licence-is"),
    ],
)
def test_a_manifest_moving_to_its_spdx_ref_lists_only_old_licences(
    tmp_path, before, leftovers
):
    files = _repo(
        tmp_path,
        {
            "Cargo.toml": _CARGO.replace("FSL-1.1-ALv2", before),
            "src/main.rs": f"// License:   BUSL-1.1 - HYPERI PTY LIMITED\n{OURS}",
            "README.md": f"Licensed {before}, see LICENSE.\n",
        },
    )
    migration = plan(
        tmp_path, files, licenses.outbound("product"), OWN, fetch=lambda s: {}
    )
    assert migration.writes.keys() == {"Cargo.toml"}
    assert migration.leftovers == leftovers


@pytest.mark.parametrize(
    ("header", "leftovers"),
    [
        pytest.param(
            "// Copyright 2025 HyperSec Pty Ltd\n"
            "// SPDX-License-Identifier: LicenseRef-HyperSec-EULA\n",
            ["src/main.rs:2"],
            id="former-name",
        ),
        pytest.param(
            "// License:   Proprietary\n// Copyright: (c) 2025 HYPERSEC PTY LTD\n",
            ["src/main.rs:1"],
            id="one-of-our-licences-is-listed-once",
        ),
        pytest.param("// Copyright 2025 HyperSec Pty Ltd\n", [], id="names-no-licence"),
        pytest.param(
            "// Copyright 2025 Someone Else\n// SPDX-License-Identifier: MIT\n",
            [],
            id="third-party",
        ),
    ],
)
def test_a_former_name_header_is_listed_and_not_changed(tmp_path, header, leftovers):
    files = _repo(
        tmp_path,
        {
            "Cargo.toml": _CARGO.replace("FSL-1.1-ALv2", "Proprietary"),
            "src/main.rs": header,
        },
    )
    migration = plan(
        tmp_path, files, licenses.outbound("product"), OWN, fetch=lambda s: {}
    )
    assert "src/main.rs" not in migration.writes
    assert migration.leftovers == leftovers


def test_a_missing_bundle_file_gets_this_year(tmp_path):
    migration = plan(
        tmp_path, [], licenses.outbound("product"), OWN, fetch=lambda source: _BUNDLE
    )
    licence = migration.writes["LICENSE"]
    assert b"<YEAR>" not in licence and b"Copyright (c) 20" in licence


def test_a_fork_has_nothing_to_migrate(tmp_path):
    with pytest.raises(MigrateError, match="upstream"):
        plan(tmp_path, [], licenses.outbound("fork"), OWN)


def test_an_accepted_licence_the_repo_has_stays(tmp_path):
    mit = "MIT License\n\nCopyright (c) 2026 HYPERI PTY LIMITED\n"
    files = _repo(tmp_path, {"LICENSE": mit, "package.json": '{"license": "MIT"}'})
    with pytest.raises(MigrateError, match="LICENSE is MIT, which"):
        plan(tmp_path, files, licenses.outbound("general-oss"), OWN)
    # A product ships under BUSL alone, so its MIT licence is replaced.
    product = licenses.outbound("product")
    migration = plan(tmp_path, files, product, OWN, fetch=lambda source: _BUNDLE)
    assert "LICENSE" in migration.writes


def test_general_oss_writes_the_apache_licence_and_manifest(tmp_path):
    files = _repo(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "x"\nlicense-file = "LICENSE"\n',
            "pyproject.toml": '[project]\nname = "x"\nlicense = "BUSL-1.1"\n',
            "src/lib.rs": "// SPDX-License-Identifier: BUSL-1.1\n" + OURS,
        },
    )
    entry = licenses.outbound("general-oss")
    assert entry["bundle"].startswith("hyperi-io/hyperi-licensing/")
    migration = plan(tmp_path, files, entry, OWN, fetch=lambda source: _APACHE)
    assert migration.licence == "Apache-2.0"
    assert migration.writes["LICENSE"] == _APACHE["LICENSE"]
    apply(tmp_path, migration)
    cargo = (tmp_path / "Cargo.toml").read_text()
    assert 'license = "Apache-2.0"' in cargo and "license-file" not in cargo
    pyproject = (tmp_path / "pyproject.toml").read_text()
    assert 'license = "Apache-2.0"' in pyproject
    assert 'license-files = ["LICENSE"]' in pyproject
    assert (
        (tmp_path / "src/lib.rs")
        .read_text()
        .startswith("// SPDX-License-Identifier: Apache-2.0\n")
    )
    again = plan(tmp_path, files, entry, OWN, fetch=lambda source: _APACHE)
    assert again.changes == []


def test_migrate_command_is_a_dry_run_without_apply(tmp_path):
    from typer.testing import CliRunner

    from hyperi_ci.cli import app

    result = CliRunner().invoke(app, ["licenses", "migrate", "-C", str(tmp_path)])
    # Not a git checkout: nothing is read or written.
    assert result.exit_code == 2
    assert "not a git checkout" in result.output


def test_workspace_members_inherit_the_licence(tmp_path):
    files = _repo(
        tmp_path,
        {
            "Cargo.toml": (
                '[workspace]\nmembers = ["crates/*"]\nexclude = ["crates/skip"]\n\n'
                '[workspace.package]\nlicense-file = "LICENSE"\n'
            ),
            "crates/a/Cargo.toml": '[package]\nname = "a"  # keep\n',
            "crates/b/Cargo.toml": '[package]\nname = "b"\nlicense = "MIT"\n',
            "crates/skip/Cargo.toml": '[package]\nname = "skip"\n',
        },
    )
    entry = licenses.outbound("general-oss")
    migration = plan(tmp_path, files, entry, OWN, fetch=lambda source: _APACHE)
    assert "crates/b/Cargo.toml" not in migration.writes
    assert "crates/skip/Cargo.toml" not in migration.writes
    apply(tmp_path, migration)
    assert 'license = "Apache-2.0"' in (tmp_path / "Cargo.toml").read_text()
    member = (tmp_path / "crates/a/Cargo.toml").read_text()
    assert member == '[package]\nname = "a"  # keep\nlicense.workspace = true\n'
    again = plan(tmp_path, files, entry, OWN, fetch=lambda source: _APACHE)
    assert again.changes == []


@pytest.mark.parametrize(
    ("classification", "bundle", "root", "member", "expected"),
    [
        (
            "internal",
            _BUNDLE,
            'license = "LicenseRef-HyperI-Proprietary"\n',
            '[package]\nname = "a"\nlicense.workspace = true  # keep\nedition = "2024"\n',
            '[package]\nname = "a"\nlicense-file.workspace = true  # keep\nedition = "2024"\n'
            "publish = false\n",
        ),
        (
            "internal",
            _BUNDLE,
            'license = "LicenseRef-HyperI-Proprietary"\n',
            '[package]\nname = "a"\nlicense = { workspace = true }\n',
            '[package]\nname = "a"\nlicense-file = { workspace = true }\npublish = false\n',
        ),
        (
            "product",
            _BUNDLE,
            'license-file = "LICENSE"\n',
            '[package]\nname = "a"\nlicense-file.workspace = true\n',
            '[package]\nname = "a"\nlicense.workspace = true\n',
        ),
        (
            "general-oss",
            _APACHE,
            'license-file = "LICENSE"\n',
            '[package]\nname = "a"\nlicense-file.workspace = true\n',
            '[package]\nname = "a"\nlicense.workspace = true\n',
        ),
        # A member's own licence is never replaced.
        (
            "product",
            _BUNDLE,
            'license = "LicenseRef-HyperI-Proprietary"\n',
            '[package]\nname = "a"\nlicense = "MIT"\n',
            None,
        ),
    ],
)
def test_a_member_inheriting_the_replaced_key_follows_the_root(
    tmp_path, classification, bundle, root, member, expected
):
    files = _repo(
        tmp_path,
        {
            "Cargo.toml": f'[workspace]\nmembers = ["crates/*"]\n\n[workspace.package]\n{root}',
            "crates/a/Cargo.toml": member,
        },
    )
    entry = licenses.outbound(classification)
    migration = plan(tmp_path, files, entry, OWN, fetch=lambda source: bundle)
    apply(tmp_path, migration)
    got = (tmp_path / "crates/a/Cargo.toml").read_text()
    assert got == (expected if expected is not None else member)
    again = plan(tmp_path, files, entry, OWN, fetch=lambda source: bundle)
    assert again.changes == []


_ADD = ("not in [licenses] allow", "X")
_IGNORE = ("None", "private = { ignore = true }")


@pytest.mark.parametrize(
    ("text", "allow", "private", "expected", "changed"),
    [
        (
            '[licenses]\nallow = ["MIT"]  # ours\nconfidence-threshold = 0.8\n',
            "X",
            True,
            '[licenses]\nallow = ["MIT", "X"]  # ours\nconfidence-threshold = 0.8\n'
            "private = {ignore = true}\n",
            [_ADD, _IGNORE],
        ),
        # No [licenses] table: cargo deny allows nothing, so one is added.
        (
            '[advisories]\nyanked = "deny"\n',
            "X",
            False,
            '[advisories]\nyanked = "deny"\n\n[licenses]\nallow = ["X"]\n',
            [_ADD],
        ),
        (
            '[licenses]\nprivate = { ignore = false, registries = ["r"] }\n',
            None,
            True,
            '[licenses]\nprivate = { ignore = true, registries = ["r"] }\n',
            [("False", "private.ignore = true")],
        ),
        (
            '[licenses]\nallow = ["MIT", "X"]\nprivate = { ignore = true }\n',
            "X",
            True,
            None,
            [],
        ),
        ('[licenses]\nallow = ["MIT"]\n', None, False, None, []),
    ],
)
def test_rewrite_deny(text, allow, private, expected, changed):
    new, got = rewrite_deny(text, allow, private)
    assert (new, got) == (expected if expected is not None else text, changed)


_WORKSPACE = (
    '[workspace]\nmembers = ["crates/*"]\n\n[workspace.package]\nlicense = "BUSL-1.1"\n\n'
    '[package]\nname = "root"\nlicense.workspace = true\n'
)


@pytest.mark.parametrize(
    ("classification", "bundle", "allowed", "unpublished"),
    [
        ("internal", _BUNDLE, ["MIT"], True),
        ("product", _BUNDLE, ["MIT", "LicenseRef-BUSL-1.1-HyperI"], False),
        ("general-oss", _APACHE, ["MIT", "Apache-2.0"], False),
    ],
)
def test_a_cargo_workspace_passes_cargo_deny_after_migrate(
    tmp_path, classification, bundle, allowed, unpublished
):
    import tomllib

    files = _repo(
        tmp_path,
        {
            "Cargo.toml": _WORKSPACE,
            "crates/a/Cargo.toml": '[package]\nname = "a"\nlicense.workspace = true\n',
            "crates/b/Cargo.toml": '[package]\nname = "b"\npublish = true\n',
            "deny.toml": '[licenses]\nallow = ["MIT"]\n',
        },
    )
    entry = licenses.outbound(classification)
    apply(tmp_path, plan(tmp_path, files, entry, OWN, fetch=lambda source: bundle))

    def read(name):
        return tomllib.loads((tmp_path / name).read_text(encoding="utf-8"))

    deny = read("deny.toml")["licenses"]
    assert deny["allow"] == allowed
    assert ("private" in deny) == unpublished
    if unpublished:
        assert deny["private"] == {"ignore": True}
    for name in ("Cargo.toml", "crates/a/Cargo.toml"):
        assert ("publish" in read(name)["package"]) == unpublished
    # A crate that chose to publish keeps its choice.
    assert read("crates/b/Cargo.toml")["package"]["publish"] is True
    again = plan(tmp_path, files, entry, OWN, fetch=lambda source: bundle)
    assert again.changes == []


def test_no_deny_toml_gets_none(tmp_path):
    files = _repo(tmp_path, {"Cargo.toml": '[package]\nname = "x"\n'})
    migration = plan(
        tmp_path, files, licenses.outbound("product"), OWN, fetch=lambda s: _BUNDLE
    )
    assert "deny.toml" not in migration.writes
