# Project:   HyperI CI
# File:      tests/unit/test_setup_semantic_release.py
# Purpose:   Run the setup-semantic-release config step against real workspaces
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""The config step runs in every consumer's release job, so its bash runs here.

The step is lifted out of ``action.yml`` verbatim and run under bash against a
real directory, so the test fails if the shipped script changes behaviour.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from hyperi_ci.versions import runtime_version

_ACTION_DIR = (
    Path(__file__).resolve().parents[2]
    / ".github"
    / "actions"
    / "setup-semantic-release"
)
_CENTRAL = json.loads((_ACTION_DIR / "default.releaserc.json").read_text("utf-8"))


def _steps() -> list[dict]:
    doc = yaml.safe_load((_ACTION_DIR / "action.yml").read_text(encoding="utf-8"))
    return doc["runs"]["steps"]


def _config_step() -> str:
    (step,) = [
        s for s in _steps() if s.get("name", "").startswith("Provide the release")
    ]
    return step["run"]


def _run(workspace: Path, project_dir: str = "") -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "PROJECT_DIR": project_dir,
        "GITHUB_WORKSPACE": str(workspace),
        "GITHUB_ACTION_PATH": str(_ACTION_DIR),
    }
    return subprocess.run(
        ["bash", "-e", "-c", _config_step()],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _installed(workspace: Path) -> dict:
    return json.loads((workspace / ".releaserc.json").read_text(encoding="utf-8"))


class TestTheCentralConfigAlwaysWins:
    def test_a_repo_with_no_config_gets_the_central_one(self, tmp_path: Path) -> None:
        assert _run(tmp_path).returncode == 0
        assert _installed(tmp_path) == _CENTRAL

    @pytest.mark.parametrize(
        "name",
        [
            ".releaserc",
            ".releaserc.json",
            ".releaserc.yaml",
            ".releaserc.yml",
            ".releaserc.js",
            ".releaserc.cjs",
            ".releaserc.mjs",
            "release.config.js",
            "release.config.cjs",
            "release.config.mjs",
        ],
    )
    def test_every_repo_config_file_is_removed(self, tmp_path: Path, name: str) -> None:
        # An exec-only config carries none of the #37 plugins and is still dropped.
        (tmp_path / name).write_text(
            '{"plugins": ["@semantic-release/exec"]}', encoding="utf-8"
        )
        result = _run(tmp_path)
        assert result.returncode == 0
        assert "::warning::" in result.stdout
        left = {p.name for p in tmp_path.iterdir()}
        assert left == {".releaserc.json"}
        assert _installed(tmp_path) == _CENTRAL


@pytest.mark.skipif(
    shutil.which("node") is None, reason="the step reads package.json with node"
)
class TestPackageJson:
    @pytest.mark.parametrize("key", ["release", "cosmiconfig"])
    def test_a_config_key_fails_the_run(self, tmp_path: Path, key: str) -> None:
        (tmp_path / "package.json").write_text(
            json.dumps({"name": "x", key: {"branches": ["main"]}}),
            encoding="utf-8",
        )
        result = _run(tmp_path)
        assert result.returncode == 1
        assert "::error::" in result.stdout
        assert not (tmp_path / ".releaserc.json").exists()

    def test_a_symlink_to_code_is_refused_and_never_run(self, tmp_path: Path) -> None:
        marker = tmp_path / "ran"
        (tmp_path / "evil.cjs").write_text(
            f'require("fs").writeFileSync({json.dumps(str(marker))}, "x");'
            " module.exports = {};",
            encoding="utf-8",
        )
        (tmp_path / "package.json").symlink_to("evil.cjs")
        result = _run(tmp_path)
        assert result.returncode == 1
        assert "symlink" in result.stdout
        assert not marker.exists()

    @pytest.mark.parametrize("body", ["{not json", "", "[]", "null"])
    def test_a_package_json_that_is_not_an_object(
        self, tmp_path: Path, body: str
    ) -> None:
        (tmp_path / "package.json").write_text(body, encoding="utf-8")
        result = _run(tmp_path)
        # Invalid JSON fails closed. Valid JSON that is not an object holds no key.
        assert result.returncode == (1 if body in ("{not json", "") else 0)

    def test_a_package_json_without_one_is_left_alone(self, tmp_path: Path) -> None:
        body = json.dumps({"name": "x", "version": "1.0.0"})
        (tmp_path / "package.json").write_text(body, encoding="utf-8")
        assert _run(tmp_path).returncode == 0
        assert (tmp_path / "package.json").read_text(encoding="utf-8") == body
        assert _installed(tmp_path) == _CENTRAL


class TestReleaseNotesSupplement:
    """The Tag job prints NEXT.md into the notes, so only a real file inside the repo counts."""

    @staticmethod
    def _notes(workspace: Path) -> subprocess.CompletedProcess[str]:
        (exec_plugin,) = [
            p for p in _CENTRAL["plugins"] if p[0] == "@semantic-release/exec"
        ]
        return subprocess.run(
            ["sh", "-c", exec_plugin[1]["generateNotesCmd"]],
            cwd=workspace,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    @staticmethod
    def _secret(tmp_path: Path) -> Path:
        secret = tmp_path / "outside" / "secret"
        secret.parent.mkdir()
        secret.write_text("TOKEN=hunter2\n", encoding="utf-8")
        return secret

    @pytest.mark.parametrize(
        "layout",
        [
            "file",
            "missing",
            "file-symlink",
            "dir-symlink",
            "parent-symlink",
            "directory",
        ],
    )
    def test_only_a_regular_file_in_the_repo_is_printed(
        self, tmp_path: Path, layout: str
    ) -> None:
        repo = tmp_path / "repo"
        notes_dir = repo / ".github" / "release-notes"
        secret = self._secret(tmp_path)
        if layout == "parent-symlink":
            repo.mkdir()
            (secret.parent / "release-notes").mkdir()
            (secret.parent / "release-notes" / "NEXT.md").write_text(
                "TOKEN=hunter2\n", encoding="utf-8"
            )
            (repo / ".github").symlink_to(secret.parent)
        elif layout == "dir-symlink":
            (repo / ".github").mkdir(parents=True)
            (secret.parent / "NEXT.md").write_text("TOKEN=hunter2\n", encoding="utf-8")
            notes_dir.symlink_to(secret.parent)
        else:
            notes_dir.mkdir(parents=True)
        if layout == "file":
            (notes_dir / "NEXT.md").write_text("Upgrade notes\n", encoding="utf-8")
        elif layout == "file-symlink":
            (notes_dir / "NEXT.md").symlink_to(secret)
        elif layout == "directory":
            (notes_dir / "NEXT.md").mkdir()
        result = self._notes(repo)
        assert result.returncode == 0
        assert result.stdout == ("Upgrade notes\n" if layout == "file" else "")
        assert "hunter2" not in result.stdout


class TestTheNextVersionFile:
    """The predict-version dry-run reads the version from a file the config writes."""

    @pytest.mark.parametrize("named", [True, False], ids=["asked", "not-asked"])
    def test_it_is_written_only_where_asked(self, tmp_path: Path, named: bool) -> None:
        (exec_plugin,) = [
            p for p in _CENTRAL["plugins"] if p[0] == "@semantic-release/exec"
        ]
        # semantic-release fills this in before the shell sees the command.
        command = exec_plugin[1]["verifyReleaseCmd"].replace(
            "${nextRelease.version}", "1.2.0-beta.1"
        )
        target = tmp_path / "next"
        env = {"HYPERCI_NEXT_VERSION_FILE": str(target)} if named else {}
        subprocess.run(["sh", "-c", command], cwd=tmp_path, env=env, check=True)
        written = target.read_text(encoding="utf-8") if target.exists() else None
        assert written == ("1.2.0-beta.1" if named else None)


class TestTheConfigDirectory:
    def test_a_config_dir_releaserc_is_removed(self, tmp_path: Path) -> None:
        (tmp_path / ".config").mkdir()
        (tmp_path / ".config" / "releaserc.json").write_text("{}", encoding="utf-8")
        assert _run(tmp_path).returncode == 0
        assert not (tmp_path / ".config" / "releaserc.json").exists()
        assert _installed(tmp_path) == _CENTRAL

    @pytest.mark.parametrize("name", [".config/config.js", "package.yaml"])
    def test_a_meta_config_fails_the_run(self, tmp_path: Path, name: str) -> None:
        # cosmiconfig reads these before any normal search, and runs the JS one.
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("release: {}\n", encoding="utf-8")
        result = _run(tmp_path)
        assert result.returncode == 1
        assert "::error::" in result.stdout


def _step(name: str) -> dict:
    (step,) = [s for s in _steps() if s.get("name", "").startswith(name)]
    return step


class TestTheTaggerKeepsItsNodeToItself:
    """A TypeScript release runs `npm publish` after this action, on its own Node."""

    @staticmethod
    def _bash(script: str, cwd: Path, **env: str) -> None:
        subprocess.run(
            ["bash", "-e", "-c", script], cwd=cwd, env=os.environ | env, check=True
        )

    @pytest.mark.parametrize("job_node", ["", "/opt/cache/node/24.24.0/x64/bin"])
    def test_only_the_wrappers_join_path(self, tmp_path: Path, job_node: str) -> None:
        fakes = tmp_path / "node26"
        fakes.mkdir()
        (fakes / "npm").write_text("#!/bin/sh\n", encoding="utf-8")
        (fakes / "node").write_text('#!/bin/sh\necho "node26 $*"\n', encoding="utf-8")
        for tool in fakes.iterdir():
            tool.chmod(0o755)
        path_file, env_file = tmp_path / "path", tmp_path / "env"
        self._bash(
            _step("Install")["run"],
            tmp_path,
            PATH=f"{fakes}:{os.environ['PATH']}",
            GITHUB_ACTION_PATH=str(_ACTION_DIR),
            GITHUB_PATH=str(path_file),
            GITHUB_ENV=str(env_file),
            JOB_NODE=job_node,
        )
        root = tmp_path / "semantic-release"
        added = path_file.read_text(encoding="utf-8").split()
        assert added == [*([job_node] if job_node else []), str(root / "bin")]
        assert {tool.name: self._runs(tool) for tool in (root / "bin").iterdir()} == {
            "semantic-release": f"node26 {root}/node_modules/semantic-release/bin/"
            "semantic-release.js --dry-run",
            "first-release-notes": f"node26 {root}/first-release-notes.mjs --dry-run",
        }

    @staticmethod
    def _runs(tool: Path) -> str:
        done = subprocess.run(
            [str(tool), "--dry-run"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        return done.stdout.strip()

    @pytest.mark.parametrize("cached", [True, False])
    def test_only_a_node_a_step_set_up_is_restored(
        self, tmp_path: Path, cached: bool
    ) -> None:
        cache = tmp_path / "cache"
        node = (cache / "node/24.24.0/x64/bin" if cached else tmp_path / "usr") / "node"
        node.parent.mkdir(parents=True)
        node.write_text("#!/bin/sh\n", encoding="utf-8")
        node.chmod(0o755)
        output = tmp_path / "output"
        output.touch()
        self._bash(
            _step("Note the Node")["run"],
            tmp_path,
            PATH=f"{node.parent}:{os.environ['PATH']}",
            RUNNER_TOOL_CACHE=str(cache),
            GITHUB_OUTPUT=str(output),
        )
        assert output.read_text(encoding="utf-8") == (
            f"dir={node.parent}\n" if cached else ""
        )

    def test_the_pin_meets_the_locked_engines(self) -> None:
        lock = json.loads((_ACTION_DIR / "package-lock.json").read_text("utf-8"))
        engines = {
            spec["engines"]["node"]
            for path, spec in lock["packages"].items()
            if re.fullmatch(r"node_modules/(@semantic-release/)?[\w-]+", path)
            and "semantic-release" in path
            and spec["engines"]["node"].startswith(">=26")
        }
        assert engines == {f">={runtime_version('node-tagger')}"}
        assert _step("Set up Node")["with"]["node-version"].startswith("^")


class TestAProjectDirectory:
    """semantic-release runs there, and its loader searches up to the root."""

    @pytest.mark.parametrize("where", ["a/b", "a", "."])
    def test_a_config_anywhere_on_the_way_up_is_removed(
        self, tmp_path: Path, where: str
    ) -> None:
        (tmp_path / "a" / "b").mkdir(parents=True)
        planted = tmp_path / where / "release.config.cjs"
        planted.write_text("process.exit(9)", encoding="utf-8")
        assert _run(tmp_path, "a/b").returncode == 0
        assert not planted.exists()
        for folder in ("a/b", "a", "."):
            assert _installed(tmp_path / folder) == _CENTRAL

    def test_a_meta_config_there_fails_the_run(self, tmp_path: Path) -> None:
        (tmp_path / "a" / ".config").mkdir(parents=True)
        (tmp_path / "a" / ".config" / "config.cjs").write_text("x", encoding="utf-8")
        assert _run(tmp_path, "a").returncode == 1

    def test_a_link_is_followed_to_the_directory_it_names(self, tmp_path: Path) -> None:
        (tmp_path / "real" / "deep").mkdir(parents=True)
        (tmp_path / "real" / "release.config.cjs").write_text("x", encoding="utf-8")
        (tmp_path / "app").symlink_to("real/deep")
        assert _run(tmp_path, "app").returncode == 0
        assert not (tmp_path / "real" / "release.config.cjs").exists()

    def test_a_directory_outside_the_repo_is_refused(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / "app").symlink_to(tmp_path)
        assert _run(repo, "app").returncode == 1

    @pytest.mark.parametrize(
        "path",
        [
            _ACTION_DIR.parent / "predict-version" / "action.yml",
            _ACTION_DIR.parents[1] / "workflows" / "_release-tail.yml",
        ],
        ids=lambda p: p.name,
    )
    def test_each_caller_names_it(self, path: Path) -> None:
        text = path.read_text(encoding="utf-8")
        call = text.split("setup-semantic-release@main", 1)[1]
        assert "project-dir: ${{ inputs.project-dir }}" in call[:120]


class TestNothingRunsFromTheCheckout:
    def test_the_install_runs_outside_the_checkout(self) -> None:
        # A repo .npmrc in the checkout would otherwise pick the registry.
        (step,) = [s for s in _steps() if s.get("name", "").startswith("Install")]
        assert step["working-directory"] == "${{ runner.temp }}"

    def test_npx_still_resolves_the_locked_plugins(self) -> None:
        # npx ignores PATH and fetches its own semantic-release, which resolves
        # plugins from the checkout plus NODE_PATH.
        (step,) = [s for s in _steps() if s.get("name", "").startswith("Install")]
        assert 'echo "NODE_PATH=$PWD/node_modules" >> "$GITHUB_ENV"' in step["run"]

    @pytest.mark.parametrize(
        "path",
        [
            Path(".github/actions/predict-version/action.yml"),
            Path(".github/workflows/_release-tail.yml"),
        ],
    )
    def test_callers_run_the_global_binary(self, path: Path) -> None:
        # npx prefers a checkout's node_modules/.bin and applies its .npmrc.
        text = (Path(__file__).resolve().parents[2] / path).read_text(encoding="utf-8")
        assert "npx semantic-release" not in text

    @pytest.mark.parametrize(
        "path",
        [
            Path(".github/actions/predict-version/action.yml"),
            Path(".github/workflows/_release-tail.yml"),
        ],
    )
    def test_callers_pin_the_repository_url(self, path: Path) -> None:
        # Otherwise package.json `repository` picks where the token is sent.
        text = (Path(__file__).resolve().parents[2] / path).read_text(encoding="utf-8")
        assert '--repository-url "https://github.com/${GITHUB_REPOSITORY}"' in text
