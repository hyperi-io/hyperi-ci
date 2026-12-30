# Project:   HyperI CI
# File:      tests/unit/test_k8s_schemas.py
# Purpose:   Tests for the local Kubernetes and CRD schema copies
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for hyperi_ci.quality.k8s_schemas, against a git repository on disk."""

import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from hyperi_ci.common import run_cmd
from hyperi_ci.config import CIConfig
from hyperi_ci.quality import k8s_schemas, kubeconform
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
        "readme.md",
    ):
        path = repo / file
        path.parent.mkdir(parents=True, exist_ok=True)
        # The certificate schema rejects a manifest with no spec, once it is read.
        schema = '{"required": ["spec"]}' if "certificate" in file else "{}"
        path.write_text(f"{schema}\n", encoding="utf-8")
    _git(repo, "init", "-q")
    # GitHub serves a filtered fetch of any commit. A local repository refuses both.
    _git(repo, "config", "uploadpack.allowFilter", "true")
    _git(repo, "config", "uploadpack.allowAnySHA1InWant", "true")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "chore: schemas")
    pin = _git(repo, "rev-parse", "HEAD")

    found = _Catalogue(repo, tmp_path / "cache", [], [])
    real_download = k8s_schemas._download

    def _download(name: str, folders: list[str], clone: Path) -> str:
        found.clones.append(list(folders))
        return real_download(name, folders, clone)

    limits = {
        "limits.download_retries": 2,
        "limits.download_retry_window_seconds": 600,
        "limits.schema_fetch_seconds": 60,
    }
    monkeypatch.setattr(k8s_schemas, "_download", _download)
    monkeypatch.setattr(k8s_schemas, "_source", lambda _name: repo.as_uri())
    monkeypatch.setattr(k8s_schemas, "tool_version", lambda _name: pin)
    monkeypatch.setattr(k8s_schemas, "CACHE_DIR", found.cache)
    monkeypatch.setattr(k8s_schemas, "limit", limits.__getitem__)
    # Its own clock: subprocess sleeps on the shared one while git exits.
    clock = SimpleNamespace(
        monotonic=time.monotonic, time=time.time, sleep=found.waits.append
    )
    monkeypatch.setattr(k8s_schemas, "time", clock)
    return found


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

    def test_a_group_named_like_a_file_is_an_empty_folder(
        self, catalogue: _Catalogue
    ) -> None:
        copy = k8s_schemas.fetch(CRDS, ["readme.md"])
        assert list((copy / "readme.md").iterdir()) == []

    def test_a_failed_fetch_is_retried_then_named_and_not_waited_on_again(
        self, catalogue: _Catalogue, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(k8s_schemas, "_source", lambda _name: "file:///nowhere")
        for _ in range(2):
            with pytest.raises(
                SchemaFetchError, match="could not fetch file:///nowhere: fatal: "
            ):
                k8s_schemas.fetch(CRDS, ["cert-manager.io"])
        assert len(catalogue.waits) == 2
        pinned = catalogue.copy(CRDS)
        assert list(pinned.parent.iterdir()) == [pinned]
        assert list(pinned.iterdir()) == []

    def test_no_retry_starts_past_the_window(
        self, catalogue: _Catalogue, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(k8s_schemas, "_source", lambda _name: "file:///nowhere")
        monkeypatch.setattr(
            k8s_schemas, "limit", lambda key: 2 if "retries" in key else 0.4
        )
        monkeypatch.setattr(k8s_schemas, "backoff", lambda _retry: 1.0)
        with pytest.raises(SchemaFetchError):
            k8s_schemas.fetch(CRDS, ["cert-manager.io"])
        assert catalogue.waits == []

    @pytest.mark.parametrize("step", ["fetch", "checkout"])
    def test_a_git_killed_mid_step_does_not_spoil_the_retry(
        self, catalogue: _Catalogue, monkeypatch: pytest.MonkeyPatch, step: str
    ) -> None:
        killed: list[Path] = []

        def _run_cmd(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
            git_dir = Path(cmd[2]) / ".git"
            if step in cmd and not killed:
                killed.append(git_dir)
                # What git holds in the two steps, and a kill leaves behind.
                (git_dir / "shallow.lock").touch()
                (git_dir / "index.lock").touch()
                raise subprocess.TimeoutExpired(cmd, 1)
            return run_cmd(cmd, **kw)

        monkeypatch.setattr(k8s_schemas, "run_cmd", _run_cmd)
        copy = k8s_schemas.fetch(CRDS, ["cert-manager.io"])
        assert (copy / "cert-manager.io" / "certificate_v1.json").is_file()
        assert len(killed) == len(catalogue.waits) == 1

    def test_no_git_is_named(
        self, catalogue: _Catalogue, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path))
        with pytest.raises(SchemaFetchError, match="No such file.*git"):
            k8s_schemas.fetch(CRDS, ["cert-manager.io"])
        assert catalogue.waits == []

    def test_a_cache_that_cannot_be_written_is_named(
        self, catalogue: _Catalogue
    ) -> None:
        catalogue.cache.write_text("a file", encoding="utf-8")
        with pytest.raises(SchemaFetchError, match="could not fetch"):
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

    def test_what_no_run_used_for_a_week_is_dropped(
        self, catalogue: _Catalogue
    ) -> None:
        pin = catalogue.copy(CRDS)
        ages = {"old": 8, ".fetch-abandoned": 8, "recent": 6, ".fetch-running": 0}
        for name, days in ages.items():
            entry = pin.with_name(name)
            (entry / "a.io").mkdir(parents=True)
            then = time.time() - days * 86400
            os.utime(entry, (then, then))
        k8s_schemas.fetch(CRDS, ["cert-manager.io"])
        kept = sorted(p.name for p in pin.parent.iterdir())
        assert kept == sorted([".fetch-running", "recent", pin.name])


class TestLocations:
    @pytest.mark.parametrize(
        ("strict", "folder"), [(True, _STRICT), (False, "master-standalone")]
    )
    def test_kubernetes(self, catalogue: _Catalogue, strict: bool, folder: str) -> None:
        assert k8s_schemas.kubernetes(strict=strict) == (
            f"{catalogue.copy(KUBERNETES)}/{folder}/"
            "{{.ResourceKind}}{{.KindSuffix}}.json"
        )
        assert catalogue.clones == [[folder]]

    def test_a_catalogue_that_moved_its_schemas_fails(
        self, catalogue: _Catalogue, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # kubeconform skips a kind with no schema, so this would pass everything.
        _git(catalogue.repo, "rm", "-rq", _STRICT)
        _git(catalogue.repo, "commit", "-q", "-m", "chore: move the schemas")
        moved = _git(catalogue.repo, "rev-parse", "HEAD")
        monkeypatch.setattr(k8s_schemas, "tool_version", lambda _name: moved)
        with pytest.raises(SchemaFetchError, match=f"no schemas in {_STRICT}"):
            k8s_schemas.kubernetes(strict=True)

    def test_each_crd_group_is_fetched_once(self, catalogue: _Catalogue) -> None:
        versions = ["cert-manager.io/v1", "argoproj.io/v1alpha1", "cert-manager.io/v2"]
        assert k8s_schemas.crds(versions) == (
            f"{catalogue.copy(CRDS)}/"
            "{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"
        )
        assert catalogue.clones == [["argoproj.io", "cert-manager.io"]]

    @pytest.mark.parametrize(
        "version",
        [
            "",
            "v1",
            "/v1",
            "../v1",
            "..",
            "-c/v1",
            "--upload-pack.sh/v1",
            "A B/v1",
            ".git/x",
        ],
    )
    def test_text_that_is_no_group_is_never_a_folder(
        self, catalogue: _Catalogue, version: str
    ) -> None:
        assert k8s_schemas.crds([version]) is None
        assert catalogue.clones == []


@pytest.mark.parametrize("version", ["cert-manager.io/v1", ">-\n  cert-manager.io/v1"])
@pytest.mark.skipif(
    shutil.which("kubeconform") is None, reason="kubeconform not installed"
)
def test_kubeconform_reads_the_fetched_copies(
    catalogue: _Catalogue, tmp_path: Path, version: str
) -> None:
    """A ConfigMap that breaks no schema, and a CRD that breaks the catalogue's."""
    manifest = tmp_path / "all.yaml"
    manifest.write_text(
        "apiVersion: v1\nkind: ConfigMap\nmetadata: {name: x}\n"
        f"---\napiVersion: {version}\nkind: Certificate\nmetadata: {{name: c}}\n",
        encoding="utf-8",
    )
    assert kubeconform.run([manifest], CIConfig(_raw={})) == 1
    assert catalogue.clones == [[_STRICT], ["cert-manager.io"]]


@pytest.mark.parametrize("name", [KUBERNETES, CRDS])
def test_each_catalogue_is_pinned_to_a_commit_on_github(name: str) -> None:
    assert re.fullmatch(r"[0-9a-f]{40}", tool_version(name))
    assert tool_field(name, "release_source") == "commits"
    assert k8s_schemas._source(name).startswith("https://github.com/")
