# Project:   HyperI CI
# File:      tests/unit/test_license_repo.py
# Purpose:   Reading a repo's class and the licence it has given out
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Reading a repo's class and the licence it has given out."""

import subprocess

import pytest

from hyperi_ci import license_repo
from hyperi_ci.description_source import remote_slug
from hyperi_ci.gh import ApiResult
from hyperi_ci.license_repo import (
    RepoReadError,
    declared_class,
    history_texts,
    published,
)

_EMPTY = "gh: This repository is empty. (HTTP 404)"


def _git(root, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(
        ["git", "-C", str(root), *identity, "-c", "commit.gpgsign=false", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    return tmp_path


def _commit(root, files):
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "-m", "x")


@pytest.fixture
def github(monkeypatch):
    """Answer ``gh api`` from a dict of endpoint to data, or to gh's stderr."""
    answers = {}

    def gh_api(args):
        answer = answers.get(args[0], "gh: Not Found (HTTP 404)")
        if isinstance(answer, str):
            return ApiResult(None, f"gh api {args[0]} failed: {answer}", answer)
        return ApiResult(answer, "", None)

    monkeypatch.setattr(license_repo, "gh_api", gh_api)
    monkeypatch.setattr(
        license_repo, "read_repo_file", lambda slug, name, ref=None: f"{name} at {ref}"
    )
    return answers


_CONFIG = ".hyperi-ci.yaml"
_DOTFILE = ".hyperi-classification"
_ORG = "github-org-property"


@pytest.mark.parametrize(
    ("file", "text", "org", "name", "source"),
    [
        (_CONFIG, "classification: oss\n", None, "general-oss", _CONFIG),
        (".hyperi-ci.yml", "classification: product\n", None, "product", None),
        (_DOTFILE, "fork\n", None, "fork", _DOTFILE),
        # The dotfile sometimes holds the config file's own line.
        (_DOTFILE, "# x\nclassification: oss  # y\n", "oss", "general-oss", _DOTFILE),
        (_CONFIG, "language: rust\n", "product", "product", _ORG),
        # A spike is not an internal repo, whose licence it would be given.
        (_CONFIG, "", "spike", "spike", _ORG),
        (_CONFIG, "classification: oss\n", "spike", "general-oss", _CONFIG),
        (_CONFIG, "", None, "", "undeclared"),
    ],
)
def test_the_class_is_read_as_it_is_written(
    tmp_path, monkeypatch, github, file, text, org, name, source
):
    # The environment decides a build's class, never a licence.
    monkeypatch.setenv("HYPERCI_CLASSIFICATION", "internal")
    (tmp_path / file).write_text(text, encoding="utf-8")
    properties = [{"property_name": "classification", "value": org}]
    github["repos/o/r/properties/values"] = properties

    found = declared_class(tmp_path, "o/r")

    assert (found.name, found.source) == (name, source or file)
    assert found.disagrees is (org == "spike" and name == "general-oss")


@pytest.mark.parametrize(
    "files",
    [
        {".hyperi-ci.yaml": "classification: open\n"},
        {".hyperi-ci.yaml": "classification: false\n"},
        {".hyperi-ci.yaml": "a: [\n"},
    ],
)
def test_a_class_that_cannot_be_read_is_an_error(tmp_path, files):
    for file, text in files.items():
        (tmp_path / file).write_text(text, encoding="utf-8")
    with pytest.raises(RepoReadError):
        declared_class(tmp_path)


def test_an_org_property_that_does_not_answer_is_an_error(tmp_path, github):
    with pytest.raises(RepoReadError, match="404"):
        declared_class(tmp_path, "o/r")


def test_the_licence_comes_from_the_default_branch(repo, github, monkeypatch):
    # A checkout's own LICENSE, or CI's repo name, is not what was given out.
    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/else")
    _commit(repo, {"LICENSE": "edited here"})
    _git(repo, "remote", "add", "origin", "git@github.com:o/old-name.git")
    github["repos/o/old-name"] = {"private": False, "full_name": "o/r"}
    files = [
        {"name": "README.md", "type": "file"},
        {"name": "license.py", "type": "file"},
        {"name": "COPYING", "type": "file"},
        {"name": "LICENSE-MIT", "type": "symlink"},
        {"name": "LICENSES", "type": "dir"},
    ]
    github["repos/o/r/contents"] = files
    github["repos/o/r/contents?ref=abc"] = [{"name": "LICENSE", "type": "file"}]

    found = published(repo)
    assert found.texts == {n: f"{n} at None" for n in ("COPYING", "LICENSE-MIT")}
    assert (found.slug, found.private) == ("o/r", False)
    assert published(repo, ref="abc").texts == {"LICENSE": "LICENSE at abc"}


@pytest.mark.parametrize(
    ("names", "found"),
    [
        (["COPYING", "LICENSE"], ["LICENSE", "COPYING"]),
        (["LICENSE.rst", "Licence.txt"], ["LICENSE.rst", "Licence.txt"]),
        (["LICENSE-MITRE.txt", "LICENSE-APACHE-2.0"],
         ["LICENSE-APACHE-2.0", "LICENSE-MITRE.txt"]),
        (["license.py", "licence_files.py", "LICENSES", "licensing.md"], []),
    ],
)  # fmt: skip
def test_which_root_files_hold_a_licence(names, found):
    assert license_repo.license_names(names) == found


def test_no_answer_is_never_no_licence(repo, github, tmp_path_factory):
    _git(repo, "remote", "add", "origin", "https://github.com/o/r")
    with pytest.raises(RepoReadError, match="404"):
        published(repo)
    github["repos/o/r"] = {"private": True}
    with pytest.raises(RepoReadError, match="404"):
        published(repo)
    github["repos/o/r/contents"] = _EMPTY
    assert published(repo).texts == {}
    with pytest.raises(RepoReadError, match="git remote failed"):
        published(tmp_path_factory.mktemp("bare"))


@pytest.mark.parametrize(
    ("url", "slug"),
    [
        ("git@github.com:o/r.git", "o/r"),
        ("ssh://git@github.com:22/o/r", "o/r"),
        ("https://x@github.com/o/r.git/", "o/r"),
        ("https://notgithub.com/o/r", None),
        ("https://example.invalid/github.com/o/r", None),
        ("https://github.com/o", None),
    ],
)
def test_only_a_github_host_gives_a_repo_name(repo, url, slug):
    _git(repo, "remote", "add", "origin", url)
    assert remote_slug(repo) == slug


@pytest.mark.parametrize(
    ("origin", "other", "setting", "slug"),
    [
        ("o/r", "o/new", "branch.main.pushRemote", "o/new"),
        ("o/r", "O/new", "remote.pushDefault", "O/new"),
        # Its upstream, which can be a template with another licence.
        ("o/r", "o/new", "branch.main.remote", "o/r"),
        ("o/r", "o/new", None, "o/r"),
        # A contributor's fork, which can have any licence.
        ("o/r", "someone/r", "branch.main.pushRemote", "o/r"),
        (None, "someone/r", "branch.main.pushRemote", None),
    ],
)
def test_the_remote_git_pushes_to_names_the_repo(repo, origin, other, setting, slug):
    if origin:
        _git(repo, "remote", "add", "origin", f"https://github.com/{origin}.git")
    _git(repo, "remote", "add", "other", f"https://github.com/{other}.git")
    if setting:
        _git(repo, "config", setting, "other")
    assert remote_slug(repo) == slug


def test_a_push_setting_is_a_named_remote_and_its_push_url(repo):
    url = "https://github.com/o/r.git"
    _git(repo, "remote", "add", "origin", url)
    _git(repo, "config", "remote.pushDefault", "https://github.com/o/new.git")
    assert remote_slug(repo) == "o/r"
    _git(repo, "remote", "add", "ga", "https://github.com/o/archive.git")
    _git(repo, "remote", "set-url", "--push", "ga", url)
    _git(repo, "config", "remote.pushDefault", "ga")
    assert remote_slug(repo) == "o/r"


def test_a_remote_that_is_not_github_is_an_error(repo):
    _git(repo, "remote", "add", "origin", "https://example.invalid/o/r.git")
    with pytest.raises(RepoReadError, match="not a GitHub repo"):
        published(repo)


def test_with_no_remote_every_version_in_the_history_counts(repo):
    assert published(repo).texts == {}
    assert history_texts(repo) == {}
    _commit(repo, {"COPYING": "terms\n", "docs.md": "LICENSE"})
    # An edit nobody committed is not a version of anything.
    (repo / "COPYING").write_text("edited\n", encoding="utf-8")
    assert list(published(repo).texts.values()) == ["terms\n"]
    # A second commit doesn't replace the first, on any branch.
    _git(repo, "checkout", "-q", "-b", "side")
    _commit(repo, {"COPYING": "other terms\n"})
    (repo / "COPYING").unlink()
    _commit(repo, {"README.md": "x"})
    assert sorted(published(repo).texts.values()) == ["other terms\n", "terms\n"]


def test_a_shallow_clone_proves_no_history(repo, tmp_path_factory):
    _commit(repo, {"a": "1"})
    _commit(repo, {"b": "2"})
    clone = tmp_path_factory.mktemp("clone")
    source = f"file://{repo}"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", source, str(clone)], check=True
    )
    with pytest.raises(RepoReadError, match="shallow"):
        history_texts(clone)
    _git(clone, "remote", "remove", "origin")
    with pytest.raises(RepoReadError, match="shallow"):
        published(clone)
