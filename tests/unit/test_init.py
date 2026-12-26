# Project:   HyperI CI
# File:      tests/unit/test_init.py
# Purpose:   Tests for init command and template rendering
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import re
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from hyperi_ci import init as init_module
from hyperi_ci.config import load_config
from hyperi_ci.init import (
    GUIDE_POINTER,
    OUR_SECRETS,
    _has_releaserc,
    _makefile_has_ci_targets,
    _render_hyperi_ci_yaml,
    _render_makefile,
    _render_workflow,
    detect_license,
    init_project,
    render_contributing,
)
from hyperi_ci.preflight import unread_secrets
from hyperi_ci.versions import runtime_version

_R2 = {"R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"}


class TestLicenseConfig:
    """The classification is the only source of a repo's licence."""

    @pytest.mark.parametrize(
        ("config", "files", "expected"),
        [
            # Undeclared is internal, whatever a LICENSE file or a stale key says.
            ("language: python\n", {}, "LicenseRef-HyperI-Proprietary"),
            (
                "language: python\nlicense: BUSL-1.1\n",
                {"LICENSE": "Apache License\nLicensed under the Apache"},
                "LicenseRef-HyperI-Proprietary",
            ),
            ("classification: product\n", {}, "BUSL-1.1"),
            ("classification: oss\nlicense: MIT\n", {}, "Apache-2.0"),
            # A fork keeps its upstream licence, read from LICENSE or headers.
            (
                "classification: fork\n",
                {"LICENSE": "MIT License\nPermission is hereby granted"},
                "MIT",
            ),
            (
                "classification: fork\n",
                {"LICENSE": "Business Source License 1.1\n\nParameters\n"},
                "BUSL-1.1",
            ),
            ("classification: fork\n", {"tool.py": "# License: MIT License\n"}, "MIT"),
            (
                "classification: fork\n",
                {"src/pkg/mod.py": "# License: MIT License\n"},
                "MIT",
            ),
            ("classification: fork\n", {}, "NOASSERTION"),
        ],
    )
    def test_detect_license(
        self, tmp_path: Path, config: str, files: dict[str, str], expected: str
    ) -> None:
        (tmp_path / ".hyperi-ci.yaml").write_text(config, encoding="utf-8")
        for name, text in files.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(text, encoding="utf-8")
        assert detect_license(tmp_path) == expected

    def test_another_owners_licence_is_read_not_assigned(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_REPOSITORY", "acme/thing")
        assert detect_license(tmp_path) == "NOASSERTION"
        (tmp_path / "LICENSE").write_text("MIT License\n", encoding="utf-8")
        assert detect_license(tmp_path) == "MIT"

    def test_scaffold_writes_no_license_key(self, tmp_path: Path) -> None:
        content = yaml.safe_load(_render_hyperi_ci_yaml("python", "p"))
        assert "license" not in content

    def test_scaffold_uses_the_release_namespace(self, tmp_path: Path) -> None:
        content = _render_hyperi_ci_yaml("python", "p")
        assert "release:" in content
        assert "publish:" not in content

    def test_scaffold_omits_the_removed_target_key(self, tmp_path: Path) -> None:
        # `target` is inert and is removed in December 2026 (#151) -- a new
        # project must not start with a key we are deleting.
        content = _render_hyperi_ci_yaml("python", "p")
        assert "target:" not in content


class TestRenderTemplates:
    """Template rendering produces valid content."""

    def test_yaml_contains_language(self, tmp_path: Path) -> None:
        content = _render_hyperi_ci_yaml("python", "my-project")
        assert "language: python" in content

    def test_yaml_contains_project_name(self, tmp_path: Path) -> None:
        content = _render_hyperi_ci_yaml("rust", "my-project")
        assert "my-project" in content

    def test_makefile_contains_targets(self) -> None:
        content = _render_makefile("my-project")
        assert "quality:" in content
        assert "test:" in content
        assert "build:" in content
        assert "hyperi-ci run quality" in content
        assert "hyperi-ci run test" in content
        assert "hyperi-ci run build" in content

    def test_makefile_has_phony(self) -> None:
        content = _render_makefile("my-project")
        assert ".PHONY:" in content

    def test_workflow_references_correct_reusable(self) -> None:
        content = _render_workflow("my-project", "python-ci.yml")
        assert "python-ci.yml@" in content
        assert "hyperi-io/hyperi-ci" in content

    @pytest.mark.parametrize(
        "workflow_file", ["python-ci.yml", "rust-ci.yml", "ts-ci.yml", "go-ci.yml"]
    )
    def test_workflow_passes_exactly_the_declared_secrets(
        self, workflow_file: str
    ) -> None:
        workflows = Path(__file__).resolve().parents[2] / ".github" / "workflows"
        text = (workflows / workflow_file).read_text("utf-8")
        reusable = yaml.safe_load(text)
        tail = (workflows / "_release-tail.yml").read_text("utf-8")
        declared = {
            name
            for name in reusable[True]["workflow_call"]["secrets"]
            if f"secrets.{name}" in text + tail
        }
        caller = yaml.safe_load(_render_workflow("my-project", workflow_file))
        passed = caller["jobs"]["ci"]["secrets"]
        assert set(passed) == declared
        assert all(v == f"${{{{ secrets.{k} }}}}" for k, v in passed.items())

    @pytest.mark.parametrize(
        ("files", "config", "kept"),
        [
            ({"src/lib.rs": ""}, "", {"CARGO_REGISTRY_TOKEN", *_R2}),
            ({"src/main.rs": "fn main() {}"}, "", _R2),
            ({"src/lib.rs": "", "publish": "false"}, "", _R2),
            (
                {"src/lib.rs": "", "publish": "false"},
                "release:\n  destinations:\n    binaries: false\n",
                set(),
            ),
            ({"src/lib.rs": ""}, "release:\n  destinations:\n    cargo: false\n", _R2),
            ({"src/lib.rs": ""}, "release:\n  enabled: false\n", set()),
        ],
        ids=[
            "library",
            "binary-app",
            "publish-false",
            "publish-false-no-binaries",
            "cargo-off",
            "release-off",
        ],
    )
    @pytest.mark.skipif(shutil.which("cargo") is None, reason="needs cargo")
    def test_a_caller_passes_no_credential_its_release_never_reads(
        self, tmp_path: Path, files: dict[str, str], config: str, kept: set[str]
    ) -> None:
        publish = files.pop("publish", "true")
        (tmp_path / "src").mkdir()
        for name, text in files.items():
            (tmp_path / name).write_text(text, encoding="utf-8")
        (tmp_path / "Cargo.toml").write_text(
            f'[package]\nname = "thing"\nversion = "1.0.0"\npublish = {publish}\n',
            encoding="utf-8",
        )
        (tmp_path / ".hyperi-ci.yaml").write_text(
            "language: rust\n" + config, encoding="utf-8"
        )

        assert init_project(tmp_path, seed_tag=False) == 0

        caller = yaml.safe_load(
            (tmp_path / ".github" / "workflows" / "ci.yml").read_text("utf-8")
        )
        passed = set(caller["jobs"]["ci"]["secrets"])
        assert passed & {"CARGO_REGISTRY_TOKEN", *_R2} == kept
        assert "GH_APP_PRIVATE_KEY" in passed

    def test_an_unclassified_crate_keeps_its_token(self, tmp_path: Path) -> None:
        (tmp_path / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
        with patch("hyperi_ci.preflight._publishes_a_crate", return_value=None):
            unread = unread_secrets(load_config(project_dir=tmp_path), tmp_path)
        assert "CARGO_REGISTRY_TOKEN" not in unread

    def test_workflow_grants_what_the_release_tail_needs(self) -> None:
        caller = yaml.safe_load(_render_workflow("my-project", "rust-ci.yml"))
        assert caller["permissions"] == {
            "contents": "write",
            "packages": "write",
            "issues": "write",
            "pull-requests": "write",
            "id-token": "write",
        }
        assert "inherit" not in _render_workflow("my-project", "rust-ci.yml")

    def test_workflow_scaffolds_dispatch_inputs(self) -> None:
        # `hyperi-ci publish` dispatches from-head + bump (issue #35) and the
        # Actions UI offers skip-optimize (issue #132) and optimize-tier
        # (issue #257); the scaffolded ci.yml must declare each and forward it,
        # else the dispatch errors.
        dispatch_inputs = (
            "from-head",
            "bump",
            "skip-optimize",
            "release-unoptimized",
            "optimize-tier",
        )
        for workflow_file in ("python-ci.yml", "rust-ci.yml", "ts-ci.yml", "go-ci.yml"):
            content = _render_workflow("my-project", workflow_file)
            for name in dispatch_inputs:
                assert f"{name}:" in content, f"{workflow_file}: missing {name} input"
                assert f"{name}: ${{{{ inputs.{name}" in content, (
                    f"{workflow_file}: {name} not forwarded"
                )
            # Tag relaxed to optional (else gh workflow run errors on no-tag dispatch)
            assert "required: true" not in content, (
                f"{workflow_file}: tag must be optional for from-head dispatch"
            )

    def test_only_a_rust_caller_scaffolds_bolt_optimize_args(self) -> None:
        # issue #262: rust-ci.yml alone declares the input, and a caller
        # forwarding an undeclared input fails to start.
        for workflow_file in ("python-ci.yml", "rust-ci.yml", "ts-ci.yml", "go-ci.yml"):
            doc = yaml.safe_load(_render_workflow("my-project", workflow_file))
            spec = doc["on"]["workflow_dispatch"]["inputs"].get("bolt-optimize-args")
            forwarded = doc["jobs"]["ci"]["with"].get("bolt-optimize-args")
            if workflow_file != "rust-ci.yml":
                assert spec is None and forwarded is None, workflow_file
                continue
            assert spec["type"] == "string"
            assert spec["default"] == ""
            assert spec["required"] is False
            assert forwarded == "${{ inputs.bolt-optimize-args || '' }}"

    def test_workflow_scaffolds_test_tier_choice(self) -> None:
        # `test-tier: full` reaches the reusable workflow on a dispatch only
        # when the caller declares the input and forwards it.
        for workflow_file in ("python-ci.yml", "rust-ci.yml", "ts-ci.yml", "go-ci.yml"):
            doc = yaml.safe_load(_render_workflow("my-project", workflow_file))
            spec = doc["on"]["workflow_dispatch"]["inputs"]["test-tier"]
            assert spec["type"] == "choice", workflow_file
            assert spec["options"] == ["core", "full"], workflow_file
            assert spec["default"] == "core", workflow_file
            assert spec["required"] is False, workflow_file
            assert spec["description"], workflow_file
            with_block = doc["jobs"]["ci"]["with"]
            assert with_block["test-tier"] == "${{ inputs.test-tier || 'core' }}", (
                workflow_file
            )

    def test_workflow_dispatch_accepts_tag_input(self) -> None:
        # `hyperi-ci publish vX.Y.Z` calls `gh workflow run ci.yml -f
        # tag=vX.Y.Z`. Without a `tag` input on workflow_dispatch the
        # GitHub API returns 422 "Unexpected inputs provided" and
        # publish silently fails. Every scaffolded ci.yml must accept
        # the tag input AND forward it to the language workflow.
        for workflow_file in ("python-ci.yml", "rust-ci.yml", "ts-ci.yml", "go-ci.yml"):
            content = _render_workflow("my-project", workflow_file)
            assert "workflow_dispatch:" in content
            assert "inputs:" in content, (
                f"{workflow_file}: missing workflow_dispatch inputs"
            )
            assert "tag:" in content, f"{workflow_file}: missing tag input"
            assert "tag: ${{ inputs.tag" in content, (
                f"{workflow_file}: tag input not forwarded to language workflow"
            )

    def test_workflow_subscribes_to_merge_group(self) -> None:
        # issue #422: without this trigger a repo that turns on a merge
        # queue gets no commit check on the commit that actually lands.
        for workflow_file in ("python-ci.yml", "rust-ci.yml", "ts-ci.yml", "go-ci.yml"):
            doc = yaml.safe_load(_render_workflow("my-project", workflow_file))
            assert "merge_group" in doc["on"], f"{workflow_file}: missing merge_group"
            assert doc["on"]["merge_group"]["types"] == ["checks_requested"], (
                f"{workflow_file}: merge_group must request checks"
            )

    def test_push_skips_the_merge_queue_branches(self) -> None:
        # A queue entry also pushes gh-readonly-queue/..., and that push run
        # shares the merge_group run's concurrency group, so one would cancel
        # the other and eject the PR from the queue.
        for workflow_file in ("python-ci.yml", "rust-ci.yml", "ts-ci.yml", "go-ci.yml"):
            doc = yaml.safe_load(_render_workflow("my-project", workflow_file))
            branches = doc["on"]["push"]["branches"]
            assert "!gh-readonly-queue/**" in branches, (
                f"{workflow_file}: push must exclude the merge queue's branches"
            )


_OSS = "# Contributing\n\n## Licence\n\nInbound equals outbound.\n"
_INTERNAL = "# Contributing\n\n## Confidentiality\n\nInternal only.\n"
_BUNDLES = {
    "hyperi-io/hyperi-licensing/private/general-oss-template": _OSS,
    "hyperi-io/hyperi-licensing/private/internal-template": _INTERNAL,
    "hyperi-io/licensing": None,
}


class TestRenderContributing:
    """CONTRIBUTING.md comes from the classification's licence bundle."""

    @pytest.fixture(autouse=True)
    def _bundles(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(init_module, "_bundle_contributing", _BUNDLES.__getitem__)
        monkeypatch.delenv("HYPERCI_CLASSIFICATION", raising=False)

    @pytest.mark.parametrize(
        ("classification", "expected"),
        [
            pytest.param("oss", _OSS, id="general-oss-template"),
            pytest.param("hyperi", _INTERNAL, id="internal-template"),
            pytest.param(None, _INTERNAL, id="undeclared-is-internal"),
            pytest.param("product", GUIDE_POINTER, id="busl-pointer"),
            pytest.param("fork", None, id="fork-keeps-upstream"),
        ],
    )
    def test_by_classification(
        self, tmp_path: Path, classification: str | None, expected: str | None
    ) -> None:
        if classification:
            (tmp_path / ".hyperi-classification").write_text(
                f"{classification}\n", encoding="utf-8"
            )
        assert render_contributing(tmp_path) == expected

    @pytest.mark.parametrize(
        ("existing", "kept"),
        [
            pytest.param(
                "old\n\n## Context\n\n### Purpose\nkeep me\n\n## Other\nx\n",
                "## Context\n\n### Purpose\nkeep me\n\n",
                id="section-before-another",
            ),
            pytest.param(
                "old\n## Context\n### Purpose\nlast\n",
                "## Context\n### Purpose\nlast\n",
                id="section-at-end",
            ),
            pytest.param("old\n## Contextual\nno\n", "", id="no-section"),
        ],
    )
    def test_an_existing_context_section_is_kept(
        self, tmp_path: Path, existing: str, kept: str
    ) -> None:
        (tmp_path / ".hyperi-classification").write_text("product\n", encoding="utf-8")
        rendered = render_contributing(tmp_path, existing)
        assert rendered is not None
        assert rendered.startswith(GUIDE_POINTER.rstrip("\n"))
        assert rendered.endswith(kept) if kept else rendered == GUIDE_POINTER

    def test_a_failed_fetch_skips_the_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fail(_source: str) -> str | None:
            raise RuntimeError("gh api: HTTP 401")

        monkeypatch.setattr(init_module, "_bundle_contributing", fail)
        (tmp_path / ".hyperi-classification").write_text("oss\n", encoding="utf-8")
        with pytest.raises(RuntimeError, match="401"):
            render_contributing(tmp_path)


class TestMakefileHasCiTargets:
    """Makefile CI target detection."""

    def test_has_targets(self, tmp_path: Path) -> None:
        (tmp_path / "Makefile").write_text("quality:\n\techo hi\n")
        assert _makefile_has_ci_targets(tmp_path) is True

    def test_no_targets(self, tmp_path: Path) -> None:
        (tmp_path / "Makefile").write_text("clean:\n\trm -rf build\n")
        assert _makefile_has_ci_targets(tmp_path) is False

    def test_no_makefile(self, tmp_path: Path) -> None:
        assert _makefile_has_ci_targets(tmp_path) is False


class TestHasReleaserc:
    """Semantic-release config detection."""

    def test_yaml_detected(self, tmp_path: Path) -> None:
        (tmp_path / ".releaserc.yaml").write_text("branches: [main]\n")
        assert _has_releaserc(tmp_path) is True

    def test_js_detected(self, tmp_path: Path) -> None:
        (tmp_path / "release.config.js").write_text("module.exports = {}\n")
        assert _has_releaserc(tmp_path) is True

    def test_none_found(self, tmp_path: Path) -> None:
        assert _has_releaserc(tmp_path) is False


class TestLanguageSpecificConfig:
    """Language-specific config defaults in generated YAML."""

    def test_python_scaffolds_no_build_type(self) -> None:
        """`build.type` is read by nothing, so a new project does not get one."""
        parsed = yaml.safe_load(_render_hyperi_ci_yaml("python", "test"))
        assert "type" not in parsed["build"]

    def test_rust_workspace_scaffolds_no_workspace_block(self, tmp_path: Path) -> None:
        """Workspaces are detected from Cargo.toml, never declared in config.

        `workspace.enabled` / `workspace.members` were scaffolded for years and
        read by nothing; Rust workspace handling parses `[workspace]` directly.
        """
        (tmp_path / "Cargo.toml").write_text("[workspace]\nmembers = []\n")
        content = _render_hyperi_ci_yaml("rust", "test")
        assert "workspace:" not in content

    def test_golang_targets_land_where_the_handler_reads_them(
        self, tmp_path: Path
    ) -> None:
        """Nested under build:, not top-level.

        `languages/golang/build.py` reads `build.golang.targets`. A top-level
        `golang:` block parses fine and is read by nothing, so the project
        silently builds the single default target instead of these three.
        """
        content = _render_hyperi_ci_yaml("golang", "test")
        parsed = yaml.safe_load(content)
        assert parsed["build"]["golang"]["targets"] == [
            "linux/amd64",
            "linux/arm64",
            "darwin/arm64",
        ]
        assert parsed["build"]["golang"]["cgo"] is False
        assert "golang" not in parsed

    def test_typescript_scaffolds_no_dead_package_manager_key(
        self, tmp_path: Path
    ) -> None:
        """detect_package_manager() never consults config, at any path."""
        parsed = yaml.safe_load(_render_hyperi_ci_yaml("typescript", "test"))
        assert "typescript" not in parsed
        assert "package_manager" not in str(parsed)


class TestInitProject:
    """Full init_project integration tests."""

    def test_generates_all_files(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        rc = init_project(tmp_path)
        assert rc == 0
        assert (tmp_path / ".hyperi-ci.yaml").exists()
        assert (tmp_path / "Makefile").exists()
        assert (tmp_path / ".github" / "workflows" / "ci.yml").exists()
        # No .releaserc is scaffolded (issue #37) -- central tagger-only config.
        assert not (tmp_path / ".releaserc.yaml").exists()

    def test_yaml_has_correct_language(self, tmp_path: Path) -> None:
        (tmp_path / "Cargo.toml").write_text("[package]\n")
        init_project(tmp_path)
        content = (tmp_path / ".hyperi-ci.yaml").read_text()
        assert "language: rust" in content

    def test_skips_existing_without_force(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        existing = "release:\n  channel: beta\n"
        (tmp_path / ".hyperi-ci.yaml").write_text(existing)
        rc = init_project(tmp_path)
        assert rc == 0
        assert (tmp_path / ".hyperi-ci.yaml").read_text() == existing

    def test_force_overwrites_templates_and_keeps_the_config(
        self, tmp_path: Path
    ) -> None:
        """A tuned .hyperi-ci.yaml reset to defaults can flip the release channel."""
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        (tmp_path / ".hyperi-ci.yaml").write_text("release:\n  channel: beta\n")
        (tmp_path / "Makefile").write_text("old\n")
        rc = init_project(tmp_path, force=True, seed_tag=False)
        assert rc == 0
        assert (tmp_path / ".hyperi-ci.yaml").read_text() == (
            "release:\n  channel: beta\n"
        )
        assert "hyperi-ci run quality" in (tmp_path / "Makefile").read_text()

    def test_only_rewrites_the_named_outputs(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        (tmp_path / ".hyperi-ci.yaml").write_text("old\n")
        (tmp_path / "Makefile").write_text("quality:\n\told\n")
        rc = init_project(tmp_path, only=["./.hyperi-ci.yaml"], seed_tag=False)
        assert rc == 0
        assert "language: python" in (tmp_path / ".hyperi-ci.yaml").read_text()
        assert (tmp_path / "Makefile").read_text() == "quality:\n\told\n"
        assert not (tmp_path / ".github").exists()
        assert not (tmp_path / ".githooks").exists()

    @pytest.mark.parametrize("name", ["ci.yml", "LICENSE", ""])
    def test_only_rejects_an_unknown_output(self, tmp_path: Path, name: str) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        assert init_project(tmp_path, only=[name]) == 1
        assert not (tmp_path / ".hyperi-ci.yaml").exists()

    @pytest.mark.parametrize(
        ("manifest", "body", "expected"),
        [
            ("pyproject.toml", '[project]\nname = "agent"\n', "agent"),
            ("Cargo.toml", '[package]\nname = "grippo"\n', "grippo"),
            ("pyproject.toml", "[project]\n", None),
            ("pyproject.toml", "not toml [", None),
        ],
    )
    def test_project_name_comes_from_the_manifest_before_the_directory(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        manifest: str,
        body: str,
        expected: str | None,
    ) -> None:
        """A worktree's directory carries the branch name, not the project's."""
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
        (tmp_path / manifest).write_text(body)
        init_project(tmp_path, seed_tag=False)
        header = (tmp_path / "Makefile").read_text().splitlines()[0]
        assert header == f"# Project:   {expected or tmp_path.name}"

    def test_project_name_comes_from_the_remote_first(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_REPOSITORY", "hyperi-io/hyperi-agent")
        (tmp_path / "pyproject.toml").write_text('[project]\nname = "agent"\n')
        init_project(tmp_path, seed_tag=False)
        header = (tmp_path / "Makefile").read_text().splitlines()[0]
        assert header == "# Project:   hyperi-agent"

    @pytest.mark.parametrize(
        ("repo", "declared", "ours", "our_secrets"),
        [
            pytest.param("acme/thing", "", False, False, id="another-org"),
            pytest.param("acme/thing", "oss", False, False, id="declares"),
            pytest.param("HyperI-io/thing", "", True, True, id="our-org-any-case"),
            pytest.param("", "", False, True, id="no-remote"),
            pytest.param("", "product", True, True, id="declared-only"),
        ],
    )
    def test_only_our_own_repo_carries_our_name(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        repo: str,
        declared: str,
        ours: bool,
        our_secrets: bool,
    ) -> None:
        """Someone else's repo gets no HyperI notice, guide or credential.

        A repo with no owner yet may be ours, so its caller keeps the secrets.
        """
        monkeypatch.setenv("GITHUB_REPOSITORY", repo)
        (tmp_path / "pyproject.toml").write_text('[project]\nname = "thing"\n')
        (tmp_path / "LICENSE").write_text("MIT License\n")
        if declared:
            (tmp_path / ".hyperi-classification").write_text(
                f"{declared}\n", encoding="utf-8"
            )
        assert init_project(tmp_path, seed_tag=False) == 0
        written = {
            name: (tmp_path / name).read_text(encoding="utf-8")
            for name in (".hyperi-ci.yaml", "Makefile", ".github/workflows/ci.yml")
        }
        for name, text in written.items():
            assert ("HYPERI PTY LIMITED" in text) is ours, name
            assert ("# License:" in text) is ours, name
        assert (tmp_path / "CONTRIBUTING.md").exists() is ours
        caller = yaml.safe_load(written[".github/workflows/ci.yml"])
        passed = set(caller["jobs"]["ci"]["secrets"])
        assert bool(passed & OUR_SECRETS) is our_secrets
        everyones = {"PYPI_TOKEN", "GH_APP_PRIVATE_KEY", "HYPERCI_BLOCKED_WORDS"}
        assert everyones <= passed

    def test_an_owner_with_an_alert_bridge_passes_its_token(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_REPOSITORY", "acme/thing")
        (tmp_path / "pyproject.toml").write_text('[project]\nname = "thing"\n')
        (tmp_path / ".hyperi-ci.yaml").write_text(
            "language: python\nnotify:\n  alerts:\n    url: https://a.example/x\n",
            encoding="utf-8",
        )
        assert init_project(tmp_path, seed_tag=False) == 0
        caller = (tmp_path / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        assert "ALERT_BRIDGE_TOKEN" in caller
        assert "R2_ACCESS_KEY_ID" not in caller

    def test_language_override(self, tmp_path: Path) -> None:
        rc = init_project(tmp_path, language="rust")
        assert rc == 0
        content = (tmp_path / ".hyperi-ci.yaml").read_text()
        assert "language: rust" in content

    def test_creates_commit_hook(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        init_project(tmp_path)
        hook = tmp_path / ".githooks" / "commit-msg"
        assert hook.exists()
        assert hook.stat().st_mode & 0o111  # executable
        content = hook.read_text()
        assert "check-commit" in content

    def test_commit_hook_pins_python_for_uvx(self, tmp_path: Path) -> None:
        """An unpinned uvx resolves whatever release the default Python allows."""
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        init_project(tmp_path)
        content = (tmp_path / ".githooks" / "commit-msg").read_text()
        [uvx_line] = [
            ln for ln in content.splitlines() if "uvx" in ln and "hyperi-ci" in ln
        ]
        assert f"--python {runtime_version('python')}" in uvx_line
        # The wait on new releases is the one CI installs hyperi-ci under.
        workflow = Path(__file__).parents[2] / ".github/workflows/python-ci.yml"
        [install] = [
            ln
            for ln in workflow.read_text(encoding="utf-8").splitlines()
            if ln.strip().startswith("HYPERCI_INSTALL:")
        ]
        waits = re.findall(r"--exclude-newer\S* \S+", install)
        assert waits
        assert re.findall(r"--exclude-newer\S* \S+", uvx_line) == waits

    @pytest.mark.parametrize(
        ("fetch", "check", "code", "said"),
        [
            pytest.param(0, 0, 0, "", id="valid-message"),
            pytest.param(0, 1, 1, "", id="rejected-message"),
            pytest.param(
                2, 0, 0, "uvx: no Python\nWarning: hyperi-ci did not", id="no-start"
            ),
        ],
    )
    def test_commit_hook_blocks_only_a_message_it_checked(
        self, tmp_path: Path, fetch: int, check: int, code: int, said: str
    ) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        init_project(tmp_path, only=[".githooks/commit-msg"])
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        uvx = bin_dir / "uvx"
        uvx.write_text(
            f'#!/bin/sh\ncase "$*:{fetch}" in\n*--version:0) exit 0;;\n'
            f'*--version:*) echo "uvx: no Python" >&2; exit {fetch};;\nesac\n'
            f"exit {check}\n"
        )
        uvx.chmod(0o755)
        result = subprocess.run(
            [shutil.which("bash") or "bash", ".githooks/commit-msg", "msg"],
            cwd=tmp_path,
            env={"PATH": str(bin_dir)},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        assert result.returncode == code, result.stderr
        assert said in result.stderr
        assert bool(result.stderr) is bool(said)

    def test_new_project_starts_on_alpha_channel(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        init_project(tmp_path, seed_tag=False)
        parsed = yaml.safe_load((tmp_path / ".hyperi-ci.yaml").read_text())
        assert parsed["release"]["channel"] == "alpha"

    def test_repo_with_version_tag_starts_on_release_channel(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        for args in (
            ["init", "-q"],
            [*identity, "commit", "-q", "--allow-empty", "-m", "chore: start"],
            ["tag", "v1.2.3"],
        ):
            subprocess.run(
                ["git", *args],
                cwd=tmp_path,
                check=True,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
        init_project(tmp_path, seed_tag=False)
        parsed = yaml.safe_load((tmp_path / ".hyperi-ci.yaml").read_text())
        assert parsed["release"]["channel"] == "release"

    def test_no_language_fails(self, tmp_path: Path) -> None:
        rc = init_project(tmp_path)
        assert rc == 1

    def test_creates_github_workflows_dir(self, tmp_path: Path) -> None:
        (tmp_path / "go.mod").write_text("module example\n")
        rc = init_project(tmp_path)
        assert rc == 0
        assert (tmp_path / ".github" / "workflows").is_dir()

    def test_workflow_references_go_template(self, tmp_path: Path) -> None:
        (tmp_path / "go.mod").write_text("module example\n")
        init_project(tmp_path)
        content = (tmp_path / ".github" / "workflows" / "ci.yml").read_text()
        assert "go-ci.yml" in content

    def test_typescript_workflow(self, tmp_path: Path) -> None:
        (tmp_path / "tsconfig.json").write_text("{}\n")
        init_project(tmp_path)
        content = (tmp_path / ".github" / "workflows" / "ci.yml").read_text()
        assert "ts-ci.yml" in content

    def test_skips_makefile_with_ci_targets(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        existing_makefile = "quality:\n\techo existing\n"
        (tmp_path / "Makefile").write_text(existing_makefile)
        rc = init_project(tmp_path)
        assert rc == 0
        assert (tmp_path / "Makefile").read_text() == existing_makefile

    def test_skips_releaserc_when_exists(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\n")
        (tmp_path / ".releaserc.yaml").write_text("branches: [main]\n")
        rc = init_project(tmp_path)
        assert rc == 0
        assert (tmp_path / ".releaserc.yaml").read_text() == "branches: [main]\n"
