# Project:   HyperI CI
# File:      tests/unit/test_k8s_schemas.py
# Purpose:   Tests for the local Kubernetes and CRD schema copies
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for hyperi_ci.quality.k8s_schemas, against a git repository on disk."""

import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from hyperi_ci.common import run_cmd
from hyperi_ci.quality import k8s_schemas
from hyperi_ci.quality.k8s_schemas import CRDS, KUBERNETES, SchemaFetchError
from hyperi_ci.versions import tool_field, tool_version

_STRICT = "master-standalone-strict"


def _git(repo: Path, *args: str) -> str:
    """Run git in ``repo`` and return what it printed."""
    identity = ["-c", "user.name=CI", "-c", "user.email=ci@example.invalid"]
    cmd = ["git", "-C", str(repo), *identity, "-c", "commit.gpgsign=false", *args]
    return run_cmd(cmd, capture=True).stdout.strip()


@dataclass(slots=True)
class _Catalogue:
    """The catalogue repository a test fetches from, and the clones made of it."""

    repo: Path
    cache: Path
    clones: list[list[str]]
    waits: list[float]

    def copy(self, name: str) -> Path:
        """Return where the pinned copy of ``name`` belongs."""
        return self.cache / "k8s-schemas" / name / _git(self.repo, "rev-parse", "HEAD")


@pytest.fixture
def catalogue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Catalogue:
    """One repository standing in for both catalogues, pinned at its HEAD."""
    repo = tmp_path / "source"
    for file in (
        f"{_STRICT}/configmap-v1.json",
        "master-standalone/configmap-v1.json",
        "cert-manager.io/certificate_v1.json",
        "argoproj.io/application_v1alpha1.json",
    ):
        path = repo / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n", encoding="utf-8")
    _git(repo, "init", "-q")
    # GitHub serves a filtered fetch of any commit. A local repository refuses both.
    _git(repo, "config", "uploadpack.allowFilter", "true")
    _git(repo, "config", "uploadpack.allowAnySHA1InWant", "true")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "chore: schemas")
    pin = _git(repo, "rev-parse", "HEAD")

    found = _Catalogue(repo, tmp_path / "cache", [], [])
    real_clone = k8s_schemas._clone

    def _clone(name: str, folders: list[str], clone: Path) -> None:
        found.clones.append(list(folders))
        real_clone(name, folders, clone)

    monkeypatch.setattr(k8s_schemas, "_clone", _clone)
    monkeypatch.setattr(k8s_schemas, "_source", lambda _name: repo.as_uri())
    monkeypatch.setattr(k8s_schemas, "tool_version", lambda _name: pin)
    monkeypatch.setattr(k8s_schemas, "CACHE_DIR", found.cache)
    monkeypatch.setattr(k8s_schemas, "limit", lambda _key: 2)
    monkeypatch.setattr(k8s_schemas.time, "sleep", found.waits.append)
    return found


def _manifest(tmp_path: Path, *api_versions: str) -> Path:
    """Write one manifest holding a document for each API version."""
    path = tmp_path / "all.yaml"
    docs = [f"apiVersion: {v}\nkind: X\n" for v in api_versions]
    path.write_text("---\n".join(docs), encoding="utf-8")
    return path


class TestCrdGroups:
    @pytest.mark.parametrize(
        ("text", "groups"),
        [
            ("apiVersion: v1\n", []),
            ("apiVersion: apps/v1\n", []),
            ("apiVersion: cert-manager.io/v1\n", ["cert-manager.io"]),
            ("apiVersion: 'cert-manager.io/v1'\n", ["cert-manager.io"]),
            ('{"apiVersion": "argoproj.io/v1alpha1"}', ["argoproj.io"]),
            ("  - apiVersion: b.io/v1\n---\napiVersion: a.io/v1\n", ["a.io", "b.io"]),
            ("apiVersion: ../../etc.d/v1\n", []),
            ("apiVersion: --upload-pack.sh/v1\n", []),
            ("apiVersion:\n", []),
            ("", []),
        ],
    )
    def test_dotted_groups_only(
        self, tmp_path: Path, text: str, groups: list[str]
    ) -> None:
        path = tmp_path / "a.yaml"
        path.write_text(text, encoding="utf-8")
        assert k8s_schemas.crd_groups([path]) == groups

    def test_an_unreadable_manifest_is_left_to_kubeconform(
        self, tmp_path: Path
    ) -> None:
        assert k8s_schemas.crd_groups([tmp_path / "gone.yaml"]) == []


class TestFetch:
    def test_only_the_folders_a_run_lacks_are_fetched(
        self, catalogue: _Catalogue
    ) -> None:
        first = k8s_schemas.fetch(CRDS, ["cert-manager.io"])
        assert first == catalogue.copy(CRDS)
        assert sorted(p.name for p in first.iterdir()) == ["cert-manager.io"]
        assert (first / "cert-manager.io" / "certificate_v1.json").is_file()

        k8s_schemas.fetch(CRDS, ["argoproj.io", "cert-manager.io"])
        k8s_schemas.fetch(CRDS, ["argoproj.io", "cert-manager.io"])
        assert catalogue.clones == [["cert-manager.io"], ["argoproj.io"]]

    def test_a_group_the_catalogue_lacks_is_asked_for_once(
        self, catalogue: _Catalogue
    ) -> None:
        for _ in range(2):
            copy = k8s_schemas.fetch(CRDS, ["example.internal"])
            assert list((copy / "example.internal").iterdir()) == []
        assert catalogue.clones == [["example.internal"]]

    def test_a_failed_fetch_is_retried_then_named(
        self, catalogue: _Catalogue, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(k8s_schemas, "_source", lambda _name: "file:///nowhere")
        with pytest.raises(SchemaFetchError, match="could not fetch file:///nowhere"):
            k8s_schemas.fetch(CRDS, ["cert-manager.io"])
        assert len(catalogue.waits) == 2
        assert list(catalogue.copy(CRDS).iterdir()) == []

    def test_a_retry_that_works_is_enough(
        self, catalogue: _Catalogue, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        away = catalogue.repo.with_name("away")
        catalogue_repo = catalogue.repo
        copy = catalogue.copy(CRDS)
        catalogue_repo.rename(away)
        monkeypatch.setattr(
            k8s_schemas.time, "sleep", lambda _s: away.rename(catalogue_repo)
        )
        assert k8s_schemas.fetch(CRDS, ["cert-manager.io"]) == copy
        assert (copy / "cert-manager.io" / "certificate_v1.json").is_file()

    def test_no_git_is_named(
        self, catalogue: _Catalogue, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path))
        with pytest.raises(SchemaFetchError, match="could not run git"):
            k8s_schemas.fetch(CRDS, ["cert-manager.io"])

    def test_a_cache_that_cannot_be_written_is_named(
        self, catalogue: _Catalogue
    ) -> None:
        catalogue.cache.write_text("a file", encoding="utf-8")
        with pytest.raises(SchemaFetchError, match="could not store"):
            k8s_schemas.fetch(CRDS, ["cert-manager.io"])

    def test_a_hook_that_binds_git_to_a_repo_leaves_that_repo_alone(
        self, catalogue: _Catalogue, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        mine = tmp_path / "mine"
        mine.mkdir()
        _git(mine, "init", "-q")
        before = (mine / ".git" / "config").read_text(encoding="utf-8")
        copy = catalogue.copy(CRDS)
        monkeypatch.setenv("GIT_DIR", str(mine / ".git"))
        monkeypatch.setenv("GIT_INDEX_FILE", str(mine / ".git" / "index"))
        assert k8s_schemas.fetch(CRDS, ["cert-manager.io"]) == copy
        assert (mine / ".git" / "config").read_text(encoding="utf-8") == before
        assert not (mine / ".git" / "FETCH_HEAD").exists()

    def test_pins_unused_for_a_week_are_dropped(self, catalogue: _Catalogue) -> None:
        old, recent = (catalogue.copy(CRDS).with_name(n) for n in ("old", "recent"))
        for pin, days in ((old, 8), (recent, 6)):
            pin.mkdir(parents=True)
            then = time.time() - days * 86400
            os.utime(pin, (then, then))
        k8s_schemas.fetch(CRDS, ["cert-manager.io"])
        assert not old.exists()
        assert recent.is_dir()


class TestLocations:
    @pytest.mark.parametrize(
        ("strict", "folder"), [(True, _STRICT), (False, "master-standalone")]
    )
    def test_kubernetes_alone_without_a_dotted_group(
        self, catalogue: _Catalogue, tmp_path: Path, strict: bool, folder: str
    ) -> None:
        manifest = _manifest(tmp_path, "v1", "apps/v1")
        assert k8s_schemas.locations([manifest], strict=strict) == [
            f"{catalogue.copy(KUBERNETES)}/{folder}/"
            "{{.ResourceKind}}{{.KindSuffix}}.json"
        ]
        assert catalogue.clones == [[folder]]

    def test_the_groups_the_manifests_name_are_added(
        self, catalogue: _Catalogue, tmp_path: Path
    ) -> None:
        manifest = _manifest(tmp_path, "v1", "cert-manager.io/v1")
        assert k8s_schemas.locations([manifest], strict=True)[1] == (
            f"{catalogue.copy(CRDS)}/"
            "{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"
        )
        assert catalogue.clones == [[_STRICT], ["cert-manager.io"]]

    def test_a_catalogue_that_moved_its_schemas_fails(
        self, catalogue: _Catalogue, tmp_path: Path
    ) -> None:
        # kubeconform skips a kind with no schema, so this would pass everything.
        _git(catalogue.repo, "rm", "-rq", _STRICT)
        _git(catalogue.repo, "commit", "-q", "-m", "chore: move the schemas")
        moved = _git(catalogue.repo, "rev-parse", "HEAD")
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(k8s_schemas, "tool_version", lambda _name: moved)
            with pytest.raises(SchemaFetchError, match=f"no schemas in {_STRICT}"):
                k8s_schemas.locations([_manifest(tmp_path, "v1")], strict=True)


@pytest.mark.parametrize("name", [KUBERNETES, CRDS])
def test_each_catalogue_is_pinned_to_a_commit_on_github(name: str) -> None:
    assert re.fullmatch(r"[0-9a-f]{40}", tool_version(name))
    assert tool_field(name, "release_source") == "commits"
    assert k8s_schemas._source(name).startswith("https://github.com/")
