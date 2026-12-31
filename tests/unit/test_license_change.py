# Project:   HyperI CI
# File:      tests/unit/test_license_change.py
# Purpose:   Moving repos from one licence to another
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Moving repos from one licence to another, on git repos with no remote."""

import functools
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from hyperi_ci import license_change, license_check
from hyperi_ci.cli import app
from hyperi_ci.license_change import ChangeError, change
from hyperi_ci.license_check import align, inspect
from hyperi_ci.license_files import with_move
from hyperi_ci.license_repo import DeclaredClass, Published, RepoReadError
from hyperi_ci.license_rules import spdx_text
from hyperi_ci.license_texts import OWNER

ROOT = Path(__file__).parents[2]
APACHE = spdx_text("Apache-2.0") or ""
BUNDLE = {
    name: (ROOT / name).read_text(encoding="utf-8")
    for name in ("LICENSE", "COMMERCIAL.md", "AI-TRAINING-POLICY.md")
}
_C = "# Copyright: (c) 2026 HYPERI PTY LIMITED\n"
PRODUCT = {
    ".hyperi-ci.yaml": "# ours\nclassification: product  # sold\n",
    "SECURITY.md": "SECURITY.md\n",
    "robots.txt": "robots.txt\n",
    "a.py": f"# License: BUSL-1.1\n{_C}",
    "pyproject.toml": '[project]\nname = "x"\nlicense = "LicenseRef-BUSL-1.1-HyperI"\n',
    "deny.toml": '[licenses]\nallow = ["MIT", "LicenseRef-BUSL-1.1-HyperI"]\n',
    "Cargo.toml": '[package]\nname = "x"\nlicense = "LicenseRef-BUSL-1.1-HyperI"\n',
    "part/Cargo.toml": '[package]\nname = "p"\n',
    "part/LICENSE": BUNDLE["LICENSE"],
    "part/COMMERCIAL.md": BUNDLE["COMMERCIAL.md"],
    "tool/Cargo.toml": '[package]\nname = "t"\nlicense-file = "LICENSE"\n',
    "tool/LICENSE": BUNDLE["LICENSE"],
    **BUNDLE,
}
TO_APACHE = {"was": "BUSL-1.1", "to": "Apache-2.0", "class_name": "general-oss"}
TO_BUSL = {"was": "none", "to": "BUSL-1.1", "class_name": "product"}


def _git(root, *args):
    identity = ["-c", "user.name=Jane", "-c", "user.email=t@example.invalid"]
    subprocess.run(
        ["git", "-C", str(root), *identity, "-c", "commit.gpgsign=false", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def make(tmp_path):
    """Return a function that commits files to a new repo."""

    def _make(files, name="thing"):
        root = tmp_path / name
        root.mkdir()
        _git(root, "init", "-q", "-b", "main")
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "--no-verify", "--allow-empty", "-m", "x")
        return root

    return _make


def _tree(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


def _template(source, name):
    return BUNDLE.get(name, f"{name}\n")


def test_a_product_that_opens_ends_at_the_open_standard(make):
    root = make(PRODUCT)
    _git(root, "tag", "v1.9.0")
    _git(root, "tag", "v1.10.0")
    [done] = change([root], **TO_APACHE, fetch=_template)
    after = {name: body.decode("utf-8") for name, body in _tree(root).items()}
    assert done.report is not None and done.report.exit_code == 0, done.report
    assert after["LICENSE"] == after["tool/LICENSE"] == APACHE
    gone = {"COMMERCIAL.md", "AI-TRAINING-POLICY.md", "robots.txt"}
    assert not (gone | {"part/COMMERCIAL.md", "part/LICENSE"}) & set(after)
    assert "SECURITY.md" in after
    # Nothing of ours is credited as a third party's.
    assert after["NOTICE"].endswith(f" {OWNER}\n")
    assert "# License: Apache-2.0\n" in after["a.py"]
    for name in ("pyproject.toml", "Cargo.toml", "deny.toml"):
        assert "BUSL" not in after[name] and "Apache-2.0" in after[name]
    config = after[".hyperi-ci.yaml"]
    assert config.startswith("# ours\nclassification: general-oss\n")
    [move] = yaml.safe_load(config)["licensing"]["moves"]
    assert (move["from"], move["to"]) == ("BUSL-1.1", "Apache-2.0")
    assert any("can't be taken back" in line for line in done.said)
    assert "2 version tags here, the newest v1.10.0" in done.said


def test_a_record_lets_the_branch_pass_and_nothing_else(make):
    root = make(PRODUCT)
    published = Published({"LICENSE": BUNDLE["LICENSE"]})
    change([root], **TO_APACHE, fetch=_template)
    assert inspect(root, given=published).exit_code == 0
    assert align(root, given=published, fetch=_template)[1] == []
    # Merged, and then with main on another licence than the one it left.
    assert inspect(root, given=Published({"LICENSE": APACHE})).exit_code == 0
    assert inspect(root, given=Published({})).exit_code == 3
    config = root / ".hyperi-ci.yaml"
    recorded = config.read_text(encoding="utf-8")
    config.write_text(recorded.partition("licensing:")[0], encoding="utf-8")
    assert inspect(root, given=published).exit_code == 3
    # The record says Apache, and the branch has something else.
    config.write_text(recorded, encoding="utf-8")
    (root / "LICENSE").write_text(f"{APACHE}No bots.\n", encoding="utf-8")
    assert inspect(root, given=published).exit_code == 3


@pytest.mark.parametrize("config", [True, False])
def test_a_first_licence_is_given_with_its_class(make, config):
    name = ".hyperi-ci.yaml" if config else "README.md"
    root = make({name: "" if config else "x\n", "a.py": "x = 1\n"})
    [done] = change([root], **TO_BUSL, fetch=_template)
    assert done.report is not None and done.report.exit_code == 0
    assert (root / "LICENSE").read_text(encoding="utf-8") == BUNDLE["LICENSE"]
    assert (root / ".hyperi-classification").exists() is not config
    assert any("until it merges" in line for line in done.said) is not config


def test_an_unknown_licence_still_leaves_none_of_our_old_files(make):
    kept = {"docs/COMMERCIAL.md": "Our price list.\n"}
    root = make({**BUNDLE, **kept, "LICENSE": "Ask us first.\n"})
    was = inspect(root).has
    [done] = change([root], **{**TO_APACHE, "was": was}, fetch=_template)
    assert was.startswith("unknown:")
    assert done.report is not None and done.report.exit_code == 0, done.report
    assert set(_tree(root)) == {
        ".hyperi-classification",
        "CONTRIBUTING.md",
        "LICENSE",
        "NOTICE",
        *kept,
    }


def test_a_licence_that_closes_names_everybody_who_wrote_it(make):
    header = f"# License: Apache-2.0\n{_C}"
    files = {".hyperi-ci.yaml": "classification: oss\n", "LICENSE": APACHE}
    deny = '[licenses]\nallow = ["Apache-2.0"]\n'
    root = make({**files, "a.py": header, "deny.toml": deny})
    move = {"was": "Apache-2.0", "to": "BUSL-1.1", "class_name": "product"}
    [done] = change([root], **move, fetch=_template)
    assert "written so far by Jane" in done.said
    assert "License: BUSL-1.1" in (root / "a.py").read_text(encoding="utf-8")
    # A dependency can still be under it.
    assert (root / "deny.toml").read_text(encoding="utf-8") == deny


@pytest.mark.parametrize(
    ("files", "args", "said"),
    [
        (PRODUCT, {"was": "Apache-2.0"}, "has BUSL-1.1, not Apache-2.0"),
        (PRODUCT, {"was": "none"}, "has BUSL-1.1, not none"),
        (PRODUCT, {"class_name": "product"}, "product repo can't be under"),
        (PRODUCT, {"class_name": "nonsense"}, "nonsense repo can't be under"),
        ({**PRODUCT, ".hyperi-ci.yaml": "classification: fork\n"}, {}, "is a fork"),
        (
            {".hyperi-ci.yaml": "classification: oss\n", "LICENSE": APACHE},
            {"was": "Apache-2.0"},
            "already",
        ),
        (
            {**PRODUCT, ".hyperi-ci.yaml": "licensing:\n  license: MIT\n"},
            {},
            "picks MIT",
        ),
        # An unknown text goes by its whole hash.
        ({"LICENSE": "Keep out.\n"}, {"was": "unknown"}, "has unknown:"),
        (
            {**PRODUCT, ".hyperi-ci.yaml": "classification:\n  product\n"},
            {},
            "isn't on one line",
        ),
        # A root licence file beside ours can cover somebody else's code.
        ({**PRODUCT, "LICENSE-MIT": "Copyright A. Person\n"}, {}, "more than one"),
        # Flow style leaves nowhere to put the record.
        (
            {**PRODUCT, ".hyperi-ci.yaml": "licensing: {license: ''}\n"},
            {},
            "no place for a record",
        ),
    ],
)
def test_one_repo_that_is_not_as_said_stops_them_all(make, files, args, said):
    good, bad = make(PRODUCT, "good"), make(files, "bad")
    trees = _tree(good), _tree(bad)
    with pytest.raises(ValueError, match=said):
        change([bad, good], **{**TO_APACHE, **args}, fetch=_template)
    assert (_tree(good), _tree(bad)) == trees


def test_uncommitted_work_a_link_a_garbled_notice_and_an_org_fork_stop_it(
    make, monkeypatch
):
    root, first = make(PRODUCT), make(PRODUCT, "first")
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    before = _tree(first)
    with pytest.raises(ChangeError, match="1 uncommitted"):
        change([first, root], **TO_APACHE, fetch=_template)
    assert _tree(first) == before
    linked = make({k: v for k, v in PRODUCT.items() if k != "LICENSE"}, "linked")
    (linked / "LICENSE").symlink_to("part/LICENSE")
    _git(linked, "add", "-A")
    _git(linked, "commit", "-q", "--no-verify", "-m", "x")
    with pytest.raises(ChangeError, match="is a link"):
        change([linked], **{**TO_APACHE, "was": "none"}, fetch=_template)
    garbled = make(PRODUCT, "garbled")
    (garbled / "NOTICE").write_bytes(b"\xff\n")
    _git(garbled, "add", "-A")
    _git(garbled, "commit", "-q", "--no-verify", "-m", "x")
    with pytest.raises(ChangeError, match="NOTICE can't be read"):
        change([first, garbled], **TO_APACHE, fetch=_template)
    assert _tree(first) == before
    fork = DeclaredClass("product", ".hyperi-ci.yaml", "fork")
    monkeypatch.setattr(license_change, "declared_class", lambda *_: fork)
    with pytest.raises(ChangeError, match="is a fork"):
        change([make(PRODUCT, "fork")], **TO_APACHE, fetch=_template)


_ITEM = '    - from: "a"\n      to: "b"\n'


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("", f"\nlicensing:\n  moves:\n{_ITEM}"),
        ("x: 1  # keep", f"x: 1  # keep\n\nlicensing:\n  moves:\n{_ITEM}"),
        (
            "licensing:  # keep\n  license: MIT\nx: 1\n",
            f"licensing:  # keep\n  moves:\n{_ITEM}  license: MIT\nx: 1\n",
        ),
        (
            "licensing:\n  moves:\n    - from: q\n",
            f"licensing:\n  moves:\n{_ITEM}    - from: q\n",
        ),
        ("licensing:\n  moves: []\n", f"licensing:\n  moves:\n{_ITEM}"),
        ("licensing:\nx: 1\n", f"licensing:\n  moves:\n{_ITEM}x: 1\n"),
        ("licensing: {license: MIT}\n", None),
        ("licensing: MIT\n", None),
        ("licensing:\n  moves: MIT\n", None),
        ("licensing:\n    license: MIT\n", None),
    ],
)
def test_a_move_goes_first_and_the_rest_of_the_file_stays(before, after):
    move = {"from": "a", "to": "b"}
    if after is None:
        with pytest.raises(ValueError, match="the config's `licensing`"):
            with_move(before, move)
    else:
        assert with_move(before, move) == after


_CRATE = '[package]\nname = "{}"\nlicense = "Apache-2.0"\n{}'
_OPEN = {".hyperi-ci.yaml": "classification: oss\n", "LICENSE": APACHE}
_CLOSE = {"was": "Apache-2.0", "to": "BUSL-1.1", "class_name": "product"}


def test_leaving_an_open_licence_touches_nobody_elses_files(make):
    theirs = {
        "crates/fast/Cargo.toml": _CRATE.format("fast", ""),
        "crates/fast/LICENSE": APACHE,
        "tests/data/LICENSE": APACHE,
        "tests/data/pyproject.toml": "{{ name }}\n",
    }
    ours = {
        "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n\n[workspace.package]\n'
        'version = "1.0.0"\nlicense = "Apache-2.0"\n',
        "crates/a/Cargo.toml": _CRATE.format("a", "version.workspace = true\n"),
        "crates/a/LICENSE": APACHE,
    }
    root = make({**_OPEN, **theirs, **ours})
    [done] = change([root], **_CLOSE, fetch=_template)
    after = {name: body.decode("utf-8") for name, body in _tree(root).items()}
    assert {name: after[name] for name in theirs} == theirs
    assert any("crates/fast/LICENSE stays" in line for line in done.said)
    assert after["crates/a/LICENSE"] == BUNDLE["LICENSE"]
    assert "Apache" not in after["Cargo.toml"] + after["crates/a/Cargo.toml"]


@pytest.mark.parametrize(
    "said",
    ["", '\n[dependencies]\nhyperi-ci = "2"\n', 'description = "for HyperI"\n'],
)
def test_a_package_that_does_not_say_whose_it_is_stops_the_move(make, said):
    root = make({**_OPEN, "bare/Cargo.toml": _CRATE.format("bare", said)})
    before = _tree(root)
    with pytest.raises(ChangeError, match="bare/Cargo.toml could be somebody else's"):
        change([root], **_CLOSE, fetch=_template)
    assert _tree(root) == before
    named = _CRATE.format("bare", 'authors = ["HYPERI PTY LIMITED"]\n')
    ours = make({**_OPEN, "bare/Cargo.toml": named}, "ours")
    change([ours], **_CLOSE, fetch=_template)
    assert "BUSL" in (ours / "bare/Cargo.toml").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "line", ["Copyright (c) 2019, Jane Doe", "Copyright 2019 Acme"]
)
def test_somebody_elses_unknown_licence_is_never_replaced(make, line):
    root = make({"LICENSE": f"{line}\nRedistribution and use are permitted.\n"})
    was = inspect(root).has
    with pytest.raises(ChangeError, match="names another holder"):
        change([root], **{**TO_BUSL, "was": was}, fetch=_template)


def test_nothing_still_names_a_file_that_went(make):
    link = "../../COMMERCIAL.md"
    listed = 'license-files = ["LICENSE*", "COMMERCIAL*", "AI-TRAINING-POLICY.md"]\n'
    root = make({**PRODUCT, "pyproject.toml": PRODUCT["pyproject.toml"] + listed})
    (root / "crates" / "a").mkdir(parents=True)
    (root / "crates" / "a" / "COMMERCIAL.md").symlink_to(link)
    (root / "robots.txt").write_text("User-agent: *\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "-m", "x")
    [done] = change([root], **TO_APACHE, fetch=_template)
    assert not (root / "crates" / "a" / "COMMERCIAL.md").is_symlink()
    project = (root / "pyproject.toml").read_text(encoding="utf-8")
    assert "COMMERCIAL" not in project and '"LICENSE*"' in project
    # Not the template's words, so somebody wrote it.
    assert any(line.startswith("robots.txt stays") for line in done.said)


def test_npm_packages_get_the_new_value_and_the_new_policy(make):
    package = '{"name": "p", "license": "SEE LICENSE IN LICENSE"}\n'
    root = make({**PRODUCT, "package.json": package})
    change([root], **TO_APACHE, fetch=_template)
    assert '"Apache-2.0"' in (root / "package.json").read_text(encoding="utf-8")


def test_a_failure_part_way_leaves_every_repo_as_it_was(make, monkeypatch):
    first, second = make(PRODUCT, "first"), make(PRODUCT, "second")
    trees = _tree(first), _tree(second)
    seen = []

    def _align(root, **kwargs):
        seen.append(root)
        if len(seen) == 2:
            raise RepoReadError("GitHub did not answer")
        return align(root, **kwargs)

    monkeypatch.setattr(license_change, "align", _align)
    with pytest.raises(RepoReadError):
        change([first, second], **TO_APACHE, fetch=_template)
    assert seen == [first, second]
    assert (_tree(first), _tree(second)) == trees
    with pytest.raises(ChangeError, match="given twice"):
        change([first, second, first / "."], **TO_APACHE, fetch=_template)


def test_a_licence_only_this_checkout_has_is_never_lost(make, monkeypatch):
    main = Published({"LICENSE": BUNDLE["LICENSE"]}, "o/thing")
    root = make({**PRODUCT, "LICENSE": "A. Person's terms.\n"})
    monkeypatch.setattr(license_change, "published", lambda _root: main)
    product = DeclaredClass("product", ".hyperi-ci.yaml", "")
    monkeypatch.setattr(license_change, "declared_class", lambda *_: product)
    with pytest.raises(ChangeError, match="isn't what its default branch has"):
        change([root], **TO_APACHE, fetch=_template)
    ignored = make({".gitignore": "LICENSE\n"}, "ignored")
    (ignored / "LICENSE").write_text("Ask me.\n", encoding="utf-8")
    monkeypatch.setattr(license_change, "published", lambda _root: Published({}))
    with pytest.raises(ChangeError, match="isn't what its default branch has"):
        change([ignored], **TO_BUSL, fetch=_template)


def test_a_record_counts_once_and_only_where_it_was_made(make, monkeypatch):
    root = make(PRODUCT)
    change([root], **TO_APACHE, fetch=_template)
    was = Published({"LICENSE": BUNDLE["LICENSE"]})
    # No remote, so the commit puts the new text in the history it compares with.
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "-m", "x")
    assert inspect(root).exit_code == 0
    opened = DeclaredClass("general-oss", ".hyperi-ci.yaml", "")
    monkeypatch.setattr(license_check, "declared_class", lambda *_: opened)
    assert inspect(root, given=was).exit_code == 0
    assert inspect(root, given=replace(was, slug="o/copied-config")).exit_code == 3
    config = root / ".hyperi-ci.yaml"
    recorded = config.read_text(encoding="utf-8")
    later = {"repo": "", "from": "Apache-2.0", "to": "BUSL-1.1", "text": "x"}
    config.write_text(with_move(recorded, later), encoding="utf-8")
    assert inspect(root, given=was).exit_code == 3
    # A first entry nobody can read doesn't bring back the one under it.
    broken = recorded.replace("  moves:\n", "  moves:\n    - nonsense\n")
    config.write_text(broken, encoding="utf-8")
    assert inspect(root, given=was).exit_code == 3
    # Nor does the record cover other words than the ones it was made for.
    config.write_text(recorded, encoding="utf-8")
    terms = "".join(APACHE.partition("END OF TERMS AND CONDITIONS")[:2])
    (root / "LICENSE").write_text(f"{terms}\n", encoding="utf-8")
    assert inspect(root, given=was).exit_code == 3


class _Installed:
    def __init__(self, origin):
        self.origin = origin

    def read_text(self, _name):
        return self.origin


def test_the_command_runs_only_from_a_release(make, monkeypatch):
    root = make(PRODUCT)
    options = ["--from", "none", "--to", "BUSL-1.1", "--class", "product"]
    command = ["licenses", "change", *options, str(root)]
    for origin, said in (("{}", "only from a released"), (None, "not none")):
        monkeypatch.setattr(
            "hyperi_ci.cli.distribution", lambda _name, x=origin: _Installed(x)
        )
        result = CliRunner().invoke(app, command)
        assert result.exit_code == 2 and said in result.output
    (root / "sub").mkdir()
    result = CliRunner().invoke(app, [*command, str(root / "sub")])
    assert result.exit_code == 2 and "isn't the top of a checkout" in result.output


def test_the_command_says_what_went_and_what_it_wrote(make, monkeypatch):
    root = make(PRODUCT)
    monkeypatch.setattr("hyperi_ci.cli.distribution", lambda _name: _Installed(None))
    offline = functools.partial(change, fetch=_template)
    monkeypatch.setattr(license_change, "change", offline)
    options = ["--from", "BUSL-1.1", "--to", "Apache-2.0", "--class", "general-oss"]
    result = CliRunner().invoke(app, ["licenses", "change", *options, str(root)])
    assert result.exit_code == 0, result.output
    assert "removed COMMERCIAL.md" in result.output
    assert "wrote LICENSE" in result.output
    assert "can't be taken back" in result.output
