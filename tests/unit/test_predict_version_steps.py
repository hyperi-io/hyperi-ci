# Project:   HyperI CI
# File:      tests/unit/test_predict_version_steps.py
# Purpose:   Run the predict-version gate steps for real, per event
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Execute the composite's gate, derive and tier steps under bash.

String assertions on the step body cannot show what a scheduled run decides.
These render each step's ``${{ }}`` expressions for one event and run it in a
throwaway repo whose HEAD carries ``Release: true``, so a schedule branch that
fell through to the trailer check would publish and fail the test.

``python3`` on the step's PATH is this interpreter by default. The config
readers run on whatever the composite's ``reader`` step picks, and a step that
reads its answer runs the real ``reader`` step first under the same PATH and
environment. :class:`TestAPython3WithoutPyYAML` puts a python3 with no PyYAML
first on the PATH to prove the answer no longer depends on the runner's own,
and :class:`TestUvCannotSupplyPyYAML` breaks uv to prove Plan still completes.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from hyperi_ci.versions import tool_version

ACTION_DIR = (
    Path(__file__).resolve().parents[2] / ".github" / "actions" / "predict-version"
)
_EXPRESSION = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None,
    reason="needs bash and git",
)

# The config readers run under uv. Tests that reach one need it on the PATH.
needs_uv = pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")

# HOME moves into the throwaway repo, so uv would otherwise start a cold cache
# and fetch PyYAML afresh for every test.
_UV_CACHE = (
    subprocess.run(
        ["uv", "cache", "dir"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).stdout.strip()
    if shutil.which("uv")
    else ""
)

#: The composite's own input default, which versions.yaml keeps in step.
_INPUTS = {
    "inputs.pyyaml-version": tool_version("pyyaml"),
    "github.event.repository.private": "false",
}


def _sizes(prefix: str) -> dict[str, str]:
    return {size: f"{prefix}-{size}" for size in ("small", "medium", "large")}


#: A runner map in the shape the org variable holds.
_MAP = {
    "private": {
        "linux-x64": _sizes("arc"),
        "linux-arm64": _sizes("ns-arm"),
        "windows-x64": _sizes("ns-win"),
        "macos-arm64": _sizes("ns-mac"),
    },
    "public": {
        "linux-x64": {s: "ubuntu-24.04" for s in ("small", "medium", "large")},
        "linux-arm64": {s: "ubuntu-24.04-arm" for s in ("small", "medium", "large")},
        "windows-x64": {s: "windows-2025" for s in ("small", "medium", "large")},
        "macos-arm64": {s: "macos-26" for s in ("small", "medium", "large")},
    },
    "jobs": {"default": "small", "rust": {"build": "large"}},
}

#: The interpreter the reader step hands every config-reading step.
_READER = "steps.reader.outputs.python"

_MAIN = "refs/heads/main"
#: The central default.releaserc.json declares beta a prerelease branch.
_BETA = "refs/heads/beta"
_FEATURE = "refs/heads/feature/x"

#: The derive step's planned-version expression, first answer wins.
_VERSION_CHAIN = (
    "steps.rc.outputs.version || steps.predict.outputs.version"
    " || steps.firstparent.outputs.version || steps.forkforced.outputs.version"
    " || steps.forced.outputs.version || steps.tagged.outputs.version"
)
#: The rc step's input: the same chain without itself or a tag dispatch.
_RC_INPUT = (
    "steps.predict.outputs.version || steps.firstparent.outputs.version"
    " || steps.forkforced.outputs.version || steps.forced.outputs.version"
)


def _steps() -> dict[str, dict]:
    action = yaml.safe_load((ACTION_DIR / "action.yml").read_text(encoding="utf-8"))
    return {s["id"]: s for s in action["runs"]["steps"] if "id" in s}


def _render(text: str, values: dict[str, str]) -> str:
    def lookup(match: re.Match[str]) -> str:
        expression = match.group(1)
        if expression not in values:
            raise KeyError(f"no test value for ${{{{ {expression} }}}}")
        return values[expression]

    return _EXPRESSION.sub(lookup, text)


def _python3_shim(repo: Path) -> Path:
    shim_dir = repo / ".shim"
    shim_dir.mkdir(exist_ok=True)
    shim = shim_dir / "python3"
    shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    return shim_dir


def _run_step(
    step_id: str,
    values: dict[str, str],
    repo: Path,
    env: dict[str, str] | None = None,
    path_first: Path | None = None,
    returncode: int = 0,
) -> tuple[dict[str, str], str]:
    values = {**_INPUTS, **values}
    step = _steps()[step_id]
    if _READER in str(step.get("env")) and _READER not in values:
        reader, _ = _run_step("reader", {}, repo, env=env, path_first=path_first)
        values[_READER] = reader["python"]
    script = _render(str(step["run"]), values)
    output = repo / ".github_output"
    output.write_text("", encoding="utf-8")
    # The runner's own temp folder sits outside the checkout too.
    runner_temp = repo.parent / f"{repo.name}-runner-temp"
    runner_temp.mkdir(exist_ok=True)
    step_env = {
        key: _render(str(val), values) for key, val in (step.get("env") or {}).items()
    }
    result = subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={
            "PATH": os.pathsep.join(
                [
                    str(path_first or _python3_shim(repo)),
                    os.environ.get("PATH", ""),
                ]
            ),
            "HOME": str(repo),
            **({"UV_CACHE_DIR": _UV_CACHE} if _UV_CACHE else {}),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_ACTION_PATH": str(ACTION_DIR),
            "GITHUB_WORKSPACE": str(repo),
            "RUNNER_TEMP": str(runner_temp),
            # The runner sets GITHUB_REF to github.ref, and helpers read it.
            **({"GITHUB_REF": values["github.ref"]} if "github.ref" in values else {}),
            **step_env,
            **(env or {}),
        },
        check=False,
    )
    assert result.returncode == returncode, result.stdout + result.stderr
    written = dict(
        line.split("=", 1)
        for line in output.read_text(encoding="utf-8").splitlines()
        if "=" in line
    )
    return written, result.stdout


@pytest.fixture
def released_head(tmp_path: Path) -> Path:
    """A repo on main whose HEAD commit carries the release trailer."""

    def git(*args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={
                "PATH": os.environ.get("PATH", ""),
                "HOME": str(tmp_path),
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )

    git("init", "-q", "-b", "main")
    git("config", "user.email", "ci@example.invalid")
    git("config", "user.name", "CI")
    (tmp_path / "README").write_text("x\n", encoding="utf-8")
    git("add", "README")
    git("commit", "-q", "-m", "fix: a thing\n\nRelease: true")
    return tmp_path


def _gate_run(
    event: str,
    repo: Path,
    *,
    ref: str = "refs/heads/main",
    tag: str = "",
    from_head: str = "",
    bump: str = "auto",
    private: str = "false",
    fork: str = "false",
    env: dict[str, str] | None = None,
    returncode: int = 0,
) -> tuple[dict[str, str], str]:
    return _run_step(
        "gate",
        {
            "github.event_name": event,
            "github.ref": ref,
            "inputs.tag": tag,
            "inputs.from-head": from_head,
            "inputs.bump": bump,
            "github.event.repository.private": private,
            "github.event.repository.fork": fork,
        },
        repo,
        env=env,
        returncode=returncode,
    )


def _gate(event: str, repo: Path) -> dict[str, str]:
    return _gate_run(event, repo)[0]


def _derive(event: str, will_publish: str, repo: Path) -> dict[str, str]:
    return _run_step(
        "derive",
        {
            "steps.gate.outputs.will-publish": will_publish,
            "github.event_name": event,
            "inputs.branch-build": "",
            "github.ref": "refs/heads/main",
            "steps.worthy.outputs.release-worthy": "",
            "steps.worthy.outputs.code-changed": "",
            "steps.worthy.outputs.touched": "",
            _VERSION_CHAIN: "",
        },
        repo,
    )[0]


def _tier(
    event: str,
    will_publish: str,
    requested: str,
    repo: Path,
    path_first: Path | None = None,
) -> dict[str, str]:
    return _run_step(
        "tier",
        {
            "github.event_name": event,
            "steps.gate.outputs.will-publish": will_publish,
            "inputs.test-tier": requested,
        },
        repo,
        path_first=path_first,
    )[0]


def _targets(repo: Path, path_first: Path | None = None) -> tuple[str, str]:
    written, stdout = _run_step("targets", {}, repo, path_first=path_first)
    return written["rust-targets"], stdout


def test_the_steps_python3_is_this_interpreter(tmp_path: Path) -> None:
    result = subprocess.run(
        ["python3", "-c", "import sys, yaml; print(sys.executable)"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={
            "PATH": f"{_python3_shim(tmp_path)}{os.pathsep}{os.environ.get('PATH', '')}"
        },
        check=True,
    )
    assert result.stdout.strip() == sys.executable


class TestAScheduledRun:
    """A schedule tests at full and never builds or publishes."""

    def test_a_push_with_the_trailer_publishes(self, released_head: Path) -> None:
        # The control: this repo WOULD publish on a push, so the schedule
        # case below is proving something.
        assert _gate("push", released_head)["will-publish"] == "true"

    def test_a_schedule_never_publishes_whatever_the_trailer(
        self, released_head: Path
    ) -> None:
        assert _gate("schedule", released_head)["will-publish"] == "false"

    def test_a_schedule_runs_checks_and_no_build(self, released_head: Path) -> None:
        outputs = _derive("schedule", "false", released_head)
        assert outputs["run-checks"] == "true"
        assert outputs["run-build"] == "false"
        assert outputs["run-arm64-check"] == "false"

    def test_a_schedule_runs_full(self, released_head: Path) -> None:
        assert _tier("schedule", "false", "core", released_head)["test-tier"] == "full"


class TestAContributorsFork:
    """Syncing a fork can push our release commit, which must not release there."""

    @pytest.mark.parametrize(
        ("event", "config", "publishes"),
        [
            pytest.param("push", "", "false", id="sync"),
            pytest.param("workflow_dispatch", "", "false", id="dispatch"),
            pytest.param("push", "classification: product\n", "false", id="product"),
            pytest.param("push", "classification: fork\n", "true", id="declared-fork"),
        ],
    )
    def test_only_a_declared_fork_releases(
        self, released_head: Path, event: str, config: str, publishes: str
    ) -> None:
        (released_head / ".hyperi-ci.yaml").write_text(config, encoding="utf-8")
        outputs, stdout = _gate_run(event, released_head, from_head="true", fork="true")
        assert outputs == {"will-publish": publishes}
        assert ("tests and releases nothing" in stdout) is (publishes == "false")


class TestAMergeQueueEntry:
    """A queue entry is what main fast-forwards to, so it runs the checks."""

    def test_a_queue_entry_runs_checks_and_no_build(self, released_head: Path) -> None:
        outputs = _derive("merge_group", "false", released_head)
        assert outputs["run-checks"] == "true"
        assert outputs["run-build"] == "false"


class TestTheOtherEvents:
    def test_a_pr_runs_core(self, released_head: Path) -> None:
        assert (
            _tier("pull_request", "false", "core", released_head)["test-tier"] == "core"
        )

    def test_a_release_runs_core_until_the_repo_opts_in(
        self, released_head: Path
    ) -> None:
        outputs = _tier("push", "true", "core", released_head)
        assert outputs["test-tier"] == "core"
        assert outputs["full-required-for-release"] == "false"

    def test_an_opted_in_release_runs_full(self, released_head: Path) -> None:
        (released_head / ".hyperi-ci.yaml").write_text(
            "test:\n  full:\n    required_for_release: true\n", encoding="utf-8"
        )
        outputs = _tier("push", "true", "core", released_head)
        assert outputs["test-tier"] == "full"
        assert outputs["full-required-for-release"] == "true"

    def test_a_dispatch_asking_for_full_runs_full(self, released_head: Path) -> None:
        outputs = _tier("workflow_dispatch", "false", "full", released_head)
        assert outputs["test-tier"] == "full"

    def test_a_non_worthy_push_still_skips_the_checks(
        self, released_head: Path
    ) -> None:
        # The schedule clause must not widen run-checks for anything else.
        outputs = _derive("push", "false", released_head)
        assert outputs["run-checks"] == "false"


class TestATagDispatch:
    """A `tag` dispatch re-publishes the tag's own version (issue #352)."""

    def test_a_tag_dispatch_publishes(self, released_head: Path) -> None:
        outputs, _ = _gate_run("workflow_dispatch", released_head, tag="v1.0.4")
        assert outputs["will-publish"] == "true"

    def test_a_tag_dispatch_publishes_from_a_feature_branch(
        self, released_head: Path
    ) -> None:
        # The tag already names the commit, so the dispatch ref does not matter.
        outputs, _ = _gate_run(
            "workflow_dispatch", released_head, ref=_FEATURE, tag="v1.0.4"
        )
        assert outputs["will-publish"] == "true"

    def test_the_version_is_the_tags_own(self, released_head: Path) -> None:
        # The tree says 1.0.3, as a tagged commit does before the commit-back.
        (released_head / "VERSION").write_text("1.0.3\n", encoding="utf-8")
        outputs, _ = _run_step("tagged", {"inputs.tag": "v1.0.4"}, released_head)
        assert outputs == {"version": "1.0.4"}

    def test_a_prerelease_tag_keeps_its_label(self, released_head: Path) -> None:
        outputs, _ = _run_step("tagged", {"inputs.tag": "v1.2.0-beta.1"}, released_head)
        assert outputs == {"version": "1.2.0-beta.1"}

    def test_a_tag_that_names_no_version_fails(self, released_head: Path) -> None:
        output = released_head / ".github_output"
        output.write_text("", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(ACTION_DIR / "tag_version.py")],
            cwd=released_head,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={"RELEASE_TAG": "1.0.4", "GITHUB_OUTPUT": str(output)},
            check=False,
        )
        assert result.returncode == 1
        assert "::error" in result.stdout
        assert output.read_text(encoding="utf-8") == ""

    def test_only_a_tag_dispatch_runs_the_step(self) -> None:
        condition = str(_steps()["tagged"]["if"])
        assert "steps.gate.outputs.will-publish == 'true'" in condition
        assert "github.event_name == 'workflow_dispatch'" in condition
        assert "inputs.tag != ''" in condition

    def test_the_version_output_reads_the_step(self) -> None:
        action = yaml.safe_load((ACTION_DIR / "action.yml").read_text(encoding="utf-8"))
        assert "steps.tagged.outputs.version" in action["outputs"]["version"]["value"]
        assert "steps.tagged.outputs.version" in str(_steps()["derive"]["env"])


class TestAFromHeadDispatch:
    """A from-head dispatch releases only from a release branch (issue #471).

    beta is the central config's declared prerelease branch. A forced bump
    is cut by tag-head through the GitHub API, which ignores the release
    config, so the gate is the only thing that can refuse it.
    """

    @pytest.mark.parametrize(
        ("ref", "bump"),
        [
            (_MAIN, "auto"),
            (_MAIN, "patch"),
            (_MAIN, "2.0.1"),
            (_BETA, "auto"),
        ],
    )
    def test_a_release_branch_publishes(
        self, released_head: Path, ref: str, bump: str
    ) -> None:
        outputs, stdout = _gate_run(
            "workflow_dispatch", released_head, ref=ref, from_head="true", bump=bump
        )
        assert outputs == {"will-publish": "true"}
        assert "::warning" not in stdout

    @pytest.mark.parametrize("bump", ["auto", "patch", "minor", "2.0.1"])
    def test_a_feature_branch_publishes_nothing(
        self, released_head: Path, bump: str
    ) -> None:
        outputs, stdout = _gate_run(
            "workflow_dispatch",
            released_head,
            ref=_FEATURE,
            from_head="true",
            bump=bump,
        )
        assert outputs == {"will-publish": "false"}
        assert f"::warning::from-head dispatch on ref '{_FEATURE}'" in stdout
        assert "validate-only" in stdout

    @pytest.mark.parametrize("bump", ["patch", "minor", "2.0.1"])
    def test_a_forced_bump_on_a_prerelease_branch_publishes_nothing(
        self, released_head: Path, bump: str
    ) -> None:
        # The forced step computes a plain X.Y.Z, so it would cut a stable
        # release off beta.
        outputs, stdout = _gate_run(
            "workflow_dispatch", released_head, ref=_BETA, from_head="true", bump=bump
        )
        assert outputs == {"will-publish": "false"}
        assert f"::warning::Forced bump '{bump}' on prerelease branch" in stdout
        assert "bump=auto" in stdout

    def test_a_repo_config_cannot_name_a_prerelease_branch(
        self, released_head: Path
    ) -> None:
        (released_head / ".releaserc.json").write_text(
            '{"branches": ["main", {"name": "next", "prerelease": true}],'
            ' "plugins": ["@semantic-release/exec"]}\n',
            encoding="utf-8",
        )
        next_ref, _ = _gate_run(
            "workflow_dispatch",
            released_head,
            ref="refs/heads/next",
            from_head="true",
        )
        beta_ref, _ = _gate_run(
            "workflow_dispatch", released_head, ref=_BETA, from_head="true"
        )
        assert next_ref == {"will-publish": "false"}
        assert beta_ref == {"will-publish": "true"}

    def test_a_tag_does_not_unlock_from_head_on_a_feature_branch(
        self, released_head: Path
    ) -> None:
        # tag-head runs on from-head alone, so a tag beside it must not
        # carry a forced bump past the branch rule.
        outputs, _ = _gate_run(
            "workflow_dispatch",
            released_head,
            ref=_FEATURE,
            tag="v1.0.4",
            from_head="true",
            bump="patch",
        )
        assert outputs == {"will-publish": "false"}


class TestAForcedBump:
    """The dispatch's `bump` input is data, never shell."""

    def test_an_explicit_version_is_used_verbatim(self, released_head: Path) -> None:
        outputs, _ = _run_step("forced", {"inputs.bump": "2.0.1"}, released_head)
        assert outputs == {"version": "2.0.1"}

    def test_a_quote_in_the_input_runs_nothing(self, released_head: Path) -> None:
        subprocess.run(
            ["git", "tag", "v1.0.0"],
            cwd=released_head,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        planted = released_head / "planted"
        bump = f"patch'; touch {planted}; echo '"
        _, stdout = _run_step(
            "forced", {"inputs.bump": bump}, released_head, returncode=1
        )
        assert not planted.exists()
        assert "::error::Invalid bump" in stdout


class TestTheClassificationGate:
    """A declared internal repo, or a private product, never publishes."""

    @pytest.mark.parametrize(
        ("config", "dotfile", "private", "env", "refused"),
        [
            pytest.param("", "", "true", {}, "", id="undeclared_private"),
            pytest.param("internal", "", "false", {}, "internal", id="internal"),
            pytest.param("hyperi", "", "false", {}, "internal", id="internal_alias"),
            pytest.param("", "internal", "false", {}, "internal", id="dotfile"),
            pytest.param("product", "", "true", {}, "product", id="private_product"),
            pytest.param("product", "", "false", {}, "", id="public_product"),
            pytest.param("general-oss", "", "true", {}, "", id="oss"),
            pytest.param("fork", "", "true", {}, "", id="fork"),
            pytest.param("interal", "", "false", {}, "interal", id="misspelt"),
            pytest.param(
                "internal",
                "",
                "false",
                {"HYPERCI_CLASSIFICATION": "general-oss"},
                "",
                id="env_override",
            ),
        ],
    )
    @pytest.mark.parametrize("trigger", ["trailer", "dispatch"])
    def test_a_publish_run(
        self,
        released_head: Path,
        config: str,
        dotfile: str,
        private: str,
        env: dict[str, str],
        refused: str,
        trigger: str,
    ) -> None:
        if config:
            (released_head / ".hyperi-ci.yaml").write_text(
                f"classification: {config}\n", encoding="utf-8"
            )
        if dotfile:
            (released_head / ".hyperi-classification").write_text(
                f"{dotfile}\n", encoding="utf-8"
            )
        event = "push" if trigger == "trailer" else "workflow_dispatch"
        outputs, stdout = _gate_run(
            event,
            released_head,
            from_head="true" if trigger == "dispatch" else "",
            private=private,
            env=env,
            returncode=1 if refused else 0,
        )
        if refused:
            assert outputs == {}
            assert "::error title=classification::" in stdout
            assert refused in stdout
        else:
            assert outputs == {"will-publish": "true"}

    def test_a_validate_only_run_is_not_checked(self, released_head: Path) -> None:
        (released_head / ".hyperi-ci.yaml").write_text(
            "classification: internal\n", encoding="utf-8"
        )
        outputs, stdout = _gate_run("push", released_head, ref=_FEATURE)
        assert outputs == {"will-publish": "false"}
        assert "classification" not in stdout


_SEMREL_GATED = "steps.firstparent.outputs.first-parent != 'true'"


def _fork(repo: Path) -> Path:
    (repo / ".hyperi-ci.yaml").write_text("classification: fork\n", encoding="utf-8")
    return repo


@needs_uv
class TestAForkRelease:
    """A fork versions from its first-parent commits, and nothing else does."""

    def test_a_sync_merge_of_upstream_feat_gives_a_patch(
        self, tmp_path: Path, make_fork_history: Callable[..., Path]
    ) -> None:
        repo = _fork(make_fork_history(tmp_path))
        outputs, stdout = _run_step("firstparent", {}, repo)
        assert outputs == {"first-parent": "true", "version": "0.2.9"}
        assert "::notice title=fork release::Predicted next version: v0.2.9" in stdout

    def test_a_repo_that_is_not_a_fork_is_left_to_semantic_release(
        self, tmp_path: Path, make_fork_history: Callable[..., Path]
    ) -> None:
        repo = make_fork_history(tmp_path)
        outputs, stdout = _run_step("firstparent", {}, repo)
        assert outputs == {"first-parent": "false"}
        assert stdout == ""

    def test_a_fork_with_nothing_of_its_own_fails(
        self, tmp_path: Path, make_fork_history: Callable[..., Path]
    ) -> None:
        repo = _fork(make_fork_history(tmp_path))
        for args in (
            ["tag", "v0.2.9"],
            ["commit", "--allow-empty", "-q", "-m", "docs: x"],
        ):
            subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
        outputs, stdout = _run_step("firstparent", {}, repo, returncode=1)
        assert outputs == {}
        assert stdout.startswith("::error title=fork release::No release-worthy")

    def test_a_misspelt_classification_warns_and_falls_back(
        self, tmp_path: Path, make_fork_history: Callable[..., Path]
    ) -> None:
        repo = make_fork_history(tmp_path)
        (repo / ".hyperi-ci.yaml").write_text(
            "classification: frok\n", encoding="utf-8"
        )
        outputs, stdout = _run_step("firstparent", {}, repo)
        assert outputs == {"first-parent": "false"}
        assert stdout.startswith("::warning title=fork release::Unknown classification")

    def test_the_step_runs_only_for_a_stable_release_from_main(self) -> None:
        condition = str(_steps()["firstparent"]["if"])
        assert "steps.gate.outputs.will-publish == 'true'" in condition
        assert "github.ref == 'refs/heads/main'" in condition
        assert "inputs.bump == 'auto'" in condition

    def test_semantic_release_stands_down_for_a_fork(self) -> None:
        action = yaml.safe_load((ACTION_DIR / "action.yml").read_text(encoding="utf-8"))
        steps = action["runs"]["steps"]
        names = [s.get("name", "") for s in steps]
        first_parent = [s.get("id") for s in steps].index("firstparent")
        setup = names.index(
            "Setup semantic-release (shared toolchain -- single source of truth)"
        )
        assert first_parent < setup
        assert _SEMREL_GATED in str(steps[setup]["if"])
        assert _SEMREL_GATED in str(_steps()["predict"]["if"])

    def test_the_version_output_reads_the_step(self) -> None:
        action = yaml.safe_load((ACTION_DIR / "action.yml").read_text(encoding="utf-8"))
        expected = "steps.firstparent.outputs.version"
        assert expected in action["outputs"]["version"]["value"]
        assert expected in str(_steps()["derive"]["env"])


@needs_uv
class TestAForkForcedBump:
    """A forced bump on a fork starts from its own release, not upstream's tag."""

    @pytest.mark.parametrize(
        ("bump", "version"), [("patch", "0.2.9"), ("minor", "0.3.0")]
    )
    def test_a_fork_bumps_from_its_own_tag(
        self,
        tmp_path: Path,
        make_fork_history: Callable[..., Path],
        bump: str,
        version: str,
    ) -> None:
        repo = _fork(make_fork_history(tmp_path))
        outputs, _ = _run_step("forkforced", {"inputs.bump": bump}, repo)
        assert outputs == {"fork-forced": "true", "version": version}

    def test_a_repo_that_is_not_a_fork_is_left_to_the_forced_step(
        self, tmp_path: Path, make_fork_history: Callable[..., Path]
    ) -> None:
        repo = make_fork_history(tmp_path)
        outputs, _ = _run_step("forkforced", {"inputs.bump": "patch"}, repo)
        assert outputs == {"fork-forced": "false"}

    def test_the_step_takes_only_a_bump_level(self) -> None:
        condition = str(_steps()["forkforced"]["if"])
        assert "inputs.bump == 'patch' || inputs.bump == 'minor'" in condition
        assert "steps.forkforced.outputs.fork-forced != 'true'" in str(
            _steps()["forced"]["if"]
        )

    def test_the_version_output_reads_the_step(self) -> None:
        action = yaml.safe_load((ACTION_DIR / "action.yml").read_text(encoding="utf-8"))
        expected = "steps.forkforced.outputs.version"
        assert expected in action["outputs"]["version"]["value"]
        assert expected in str(_steps()["derive"]["env"])


def _commit(repo: Path, message: str, *tags: str) -> None:
    subprocess.run(
        ["git", "commit", "--allow-empty", "-q", "-m", message],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    for tag in tags:
        subprocess.run(["git", "tag", tag], cwd=repo, check=True, capture_output=True)


@needs_uv
class TestAReleaseCandidate:
    """An opted-in repo releases X.Y.Z-rc.N from main, one past its last rc."""

    @pytest.mark.parametrize(
        ("config", "tags", "planned", "expected"),
        [
            pytest.param(None, (), "1.2.3", ("1.2.3", "false"), id="no-config"),
            pytest.param("false", (), "1.2.3", ("1.2.3", "false"), id="off"),
            pytest.param("true", (), "1.2.3", ("1.2.3-rc.1", "true"), id="first"),
            pytest.param("'yes'", (), "1.2.3", ("1.2.3-rc.1", "true"), id="quoted"),
            pytest.param(
                "true",
                ("v1.2.3-rc.1", "v1.2.3-rc.4", "v1.2.2-rc.9", "v1.2.30-rc.7"),
                "1.2.3",
                ("1.2.3-rc.5", "true"),
                id="past-the-highest-of-this-version-only",
            ),
            pytest.param(
                "true", (), "1.2.3-beta.1", ("1.2.3-beta.1", "false"), id="prerelease"
            ),
        ],
    )
    def test_the_version_released(
        self,
        released_head: Path,
        config: str | None,
        tags: tuple[str, ...],
        planned: str,
        expected: tuple[str, str],
    ) -> None:
        if config is not None:
            (released_head / ".hyperi-ci.yaml").write_text(
                f"release:\n  candidates: {config}\n", encoding="utf-8"
            )
        for tag in tags:
            _commit(released_head, f"fix: {tag}", tag)
        outputs, stdout = _run_step("rc", {_RC_INPUT: planned}, released_head)
        assert (outputs["version"], outputs["candidate"]) == expected
        assert stdout.startswith(f"::notice title=release candidate::v{expected[0]}")

    @pytest.mark.parametrize(
        ("body", "trailers", "said"),
        [
            pytest.param(
                "release:\n  candidates: true\n",
                "Hotfix: CVE-2026-1234\nHotfix: INC-77",
                "hotfix, no candidate: CVE-2026-1234 INC-77",
                id="hotfix-trailers-on-one-line",
            ),
            pytest.param(
                "release: [\n", "", "names no candidates", id="unparsed-never-opted-in"
            ),
        ],
    )
    def test_the_ga_ships_with_a_warning(
        self, released_head: Path, body: str, trailers: str, said: str
    ) -> None:
        (released_head / ".hyperi-ci.yaml").write_text(body, encoding="utf-8")
        _commit(released_head, f"fix: patch it\n\nRelease: true\n{trailers}")
        outputs, stdout = _run_step("rc", {_RC_INPUT: "1.2.3"}, released_head)
        assert outputs == {"version": "1.2.3", "candidate": "false"}
        assert stdout.startswith("::warning title=release candidate::v1.2.3")
        assert said in stdout
        assert stdout.count("\n") == 1

    @pytest.mark.parametrize(
        ("planned", "body"),
        [
            ("1.2.3", "release:\n  candidates: [true\n"),
            ("", "release:\n  candidates: true\n"),
        ],
        ids=["unparsed-and-opted-in", "no-version"],
    )
    def test_a_doubtful_answer_fails_the_step(
        self, released_head: Path, planned: str, body: str
    ) -> None:
        (released_head / ".hyperi-ci.yaml").write_text(body, encoding="utf-8")
        outputs, stdout = _run_step(
            "rc", {_RC_INPUT: planned}, released_head, returncode=1
        )
        assert outputs == {}
        assert stdout.startswith("::error title=release candidate::")

    def test_the_step_never_renames_a_tag_dispatch(self) -> None:
        condition = str(_steps()["rc"]["if"])
        assert "steps.gate.outputs.will-publish == 'true'" in condition
        assert "github.ref == 'refs/heads/main'" in condition
        assert "inputs.tag == ''" in condition
        assert "steps.tagged" not in str(_steps()["rc"]["env"])

    def test_the_outputs_read_the_step_first(self) -> None:
        action = yaml.safe_load((ACTION_DIR / "action.yml").read_text(encoding="utf-8"))
        assert action["outputs"]["version"]["value"] == f"${{{{ {_VERSION_CHAIN} }}}}"
        assert "steps.rc.outputs.candidate" in action["outputs"]["candidate"]["value"]
        assert _VERSION_CHAIN in str(_steps()["derive"]["env"])


_AMD64 = "x86_64-unknown-linux-gnu"
_ARM64 = "aarch64-unknown-linux-gnu"


@pytest.fixture(scope="module")
def bare_python3(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A bin directory whose python3 has no PyYAML, as on the ARC vanilla image."""
    if shutil.which("uv") is None:
        pytest.skip("needs uv")
    venv = tmp_path_factory.mktemp("bare") / "venv"
    subprocess.run(
        ["uv", "venv", "--quiet", "--python", sys.executable, str(venv)],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    bin_dir = venv / ("Scripts" if os.name == "nt" else "bin")
    probe = subprocess.run(
        [str(bin_dir / "python3"), "-c", "import yaml"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    # Guards the guard: a python3 that has PyYAML proves nothing below.
    assert probe.returncode != 0, "the bare python3 can import yaml"
    # Shadow any yq on the host too, or the fallback answers in PyYAML's place.
    fake_yq = bin_dir / "yq"
    fake_yq.write_text("#!/bin/sh\nexit 127\n", encoding="utf-8")
    fake_yq.chmod(fake_yq.stat().st_mode | stat.S_IXUSR)
    return bin_dir


@pytest.mark.parametrize(("subdir", "listed"), [("", False), ("scenarios/app", True)])
def test_the_targets_step_reads_the_project_dir(
    tmp_path: Path, subdir: str, listed: bool
) -> None:
    project = tmp_path / "scenarios" / "app"
    project.mkdir(parents=True)
    _rust_repo(
        project, "build:\n  rust:\n    targets:\n      - x86_64-pc-windows-msvc\n"
    )
    outputs, _ = _run_step("targets", {}, tmp_path, env={"PROJECT_SUBDIR": subdir})
    assert outputs["has-os-legs"] == ("true" if listed else "false")


def _rust_repo(repo: Path, config: str) -> Path:
    (repo / "Cargo.toml").write_text(
        '[package]\nname = "thing"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    (repo / ".hyperi-ci.yaml").write_text(config, encoding="utf-8")
    return repo


@needs_uv
class TestAPython3WithoutPyYAML:
    """Every config read in Plan comes out right on a python3 with no PyYAML.

    The ARC vanilla image has python3 but neither PyYAML nor yq. Before the
    readers ran under uv, the tier there came out core for a repo asking for
    full, the arm64 check read nothing, and the Rust matrix built every target
    (issue #291). ``UV_PYTHON_PREFERENCE=only-system`` makes uv take that
    python3 as the base, so the PyYAML the step asks for is what reads the file.
    """

    ENV = {"UV_PYTHON_PREFERENCE": "only-system"}

    def _step(
        self, step_id: str, values: dict[str, str], repo: Path, bare: Path
    ) -> tuple[dict[str, str], str]:
        return _run_step(step_id, values, repo, env=self.ENV, path_first=bare)

    def test_the_project_tier_is_read(
        self, released_head: Path, bare_python3: Path
    ) -> None:
        (released_head / ".hyperi-ci.yaml").write_text(
            "test:\n  tier: full\n", encoding="utf-8"
        )
        outputs, stdout = self._step(
            "tier",
            {
                "github.event_name": "pull_request",
                "steps.gate.outputs.will-publish": "false",
                "inputs.test-tier": "",
            },
            released_head,
            bare_python3,
        )
        assert outputs["test-tier"] == "full", stdout
        assert "test.tier: full" in stdout

    def test_the_release_opt_in_is_read(
        self, released_head: Path, bare_python3: Path
    ) -> None:
        (released_head / ".hyperi-ci.yaml").write_text(
            "test:\n  full:\n    required_for_release: true\n", encoding="utf-8"
        )
        outputs, _ = self._step(
            "tier",
            {
                "github.event_name": "push",
                "steps.gate.outputs.will-publish": "true",
                "inputs.test-tier": "",
            },
            released_head,
            bare_python3,
        )
        assert outputs == {"test-tier": "full", "full-required-for-release": "true"}

    def test_a_tier_typo_still_fails(
        self, released_head: Path, bare_python3: Path
    ) -> None:
        # A per-helper `uv run ... || python3 ...` re-ran this on the bare
        # python3, which cannot read the file, and passed on core.
        (released_head / ".hyperi-ci.yaml").write_text(
            "test:\n  tier: fulll\n", encoding="utf-8"
        )
        _, stdout = _run_step(
            "tier",
            {
                "github.event_name": "pull_request",
                "steps.gate.outputs.will-publish": "false",
                "inputs.test-tier": "",
            },
            released_head,
            env=self.ENV,
            path_first=bare_python3,
            returncode=1,
        )
        assert stdout.startswith("::error title=test tier::test.tier")
        assert "::warning" not in stdout

    def test_a_fork_declared_in_the_config_is_read(
        self,
        tmp_path: Path,
        bare_python3: Path,
        make_fork_history: Callable[..., Path],
    ) -> None:
        repo = _fork(make_fork_history(tmp_path))
        outputs, _ = self._step("firstparent", {}, repo, bare_python3)
        assert outputs == {"first-parent": "true", "version": "0.2.9"}

    def test_the_rust_targets_are_read(
        self, released_head: Path, bare_python3: Path
    ) -> None:
        listed = [_AMD64, "x86_64-pc-windows-msvc", "aarch64-apple-darwin", "riscv"]
        _rust_repo(
            released_head,
            "build:\n  rust:\n    targets:\n"
            + "".join(f"      - {t}\n" for t in listed),
        )
        outputs, stdout = self._step("targets", {}, released_head, bare_python3)
        assert outputs == {
            "rust-targets": " ".join(listed),
            "os-targets": "x86_64-pc-windows-msvc aarch64-apple-darwin",
            "has-os-legs": "true",
        }
        assert "::warning title=rust targets::no CI leg builds riscv" in stdout

    def test_intel_macos_fails_the_plan(
        self, released_head: Path, bare_python3: Path
    ) -> None:
        listed = [_AMD64, "x86_64-apple-darwin", "aarch64-apple-darwin"]
        _rust_repo(
            released_head,
            "build:\n  rust:\n    targets:\n"
            + "".join(f"      - {t}\n" for t in listed),
        )
        outputs, stdout = _run_step(
            "targets",
            {},
            released_head,
            env=self.ENV,
            path_first=bare_python3,
            returncode=1,
        )
        assert outputs["os-targets"] == "aarch64-apple-darwin"
        assert (
            "::error title=rust targets::x86_64-apple-darwin: macOS builds are "
            "arm64 only: list aarch64-apple-darwin" in stdout
        )
        assert "no CI leg builds" not in stdout

    @pytest.mark.parametrize(
        ("files", "expected"),
        [
            ({}, "true"),
            ({"src/main.rs": ""}, "true"),
            ({"src/main.rs": "", "scripts/pgo-workload.sh": ""}, "false"),
            (
                {
                    "py/pyproject.toml": '[build-system]\nbuild-backend = "maturin"\n',
                    "scripts/pgo-workload.sh": "",
                },
                "false",
            ),
            ({"Cargo.toml": "[package\n", "scripts/pgo-workload.sh": ""}, "false"),
        ],
        ids=["crate", "no-workload", "binary", "binding", "unreadable"],
    )
    def test_the_crate_shape_is_read(
        self,
        released_head: Path,
        bare_python3: Path,
        files: dict[str, str],
        expected: str,
    ) -> None:
        _rust_repo(released_head, "build:\n  enabled: true\n")
        for name, text in files.items():
            (released_head / name).parent.mkdir(parents=True, exist_ok=True)
            (released_head / name).write_text(text, encoding="utf-8")
        outputs, _ = self._step("shape", {}, released_head, bare_python3)
        assert outputs == {"plain-release": expected, "has-kani": "false"}

    def test_kani_harnesses_turn_on_the_kani_job(
        self, released_head: Path, bare_python3: Path
    ) -> None:
        _rust_repo(released_head, "build:\n  enabled: true\n")
        proof = released_head / "src" / "lib.rs"
        proof.parent.mkdir(parents=True, exist_ok=True)
        proof.write_text("#[kani::proof]\nfn check() {}\n", encoding="utf-8")
        outputs, stdout = self._step("shape", {}, released_head, bare_python3)
        assert outputs["has-kani"] == "true"
        assert "Kani proof harnesses found" in stdout

    @pytest.mark.parametrize(
        ("targets", "expected"),
        [([_AMD64], "false"), ([_AMD64, _ARM64], "true")],
    )
    def test_the_arm64_check_reads_the_targets(
        self,
        released_head: Path,
        bare_python3: Path,
        targets: list[str],
        expected: str,
    ) -> None:
        listed = "".join(f"      - {target}\n" for target in targets)
        _rust_repo(released_head, f"build:\n  rust:\n    targets:\n{listed}")
        outputs, _ = self._step(
            "derive",
            {
                "steps.gate.outputs.will-publish": "false",
                "github.event_name": "push",
                "inputs.branch-build": "",
                "github.ref": "refs/heads/main",
                "steps.worthy.outputs.release-worthy": "true",
                "steps.worthy.outputs.code-changed": "",
                "steps.worthy.outputs.touched": "",
                _VERSION_CHAIN: "",
            },
            released_head,
            bare_python3,
        )
        assert outputs["run-arm64-check"] == expected


@needs_uv
class TestUvCannotSupplyPyYAML:
    """Plan completes when uv cannot supply PyYAML, and says so.

    A PyPI, astral or GitHub download blip must not fail Plan for every
    consumer. ``offline`` is uv with no network and an empty cache; ``no-uv``
    is the setup-uv step having failed. Either way the reader step falls back
    to the runner's python3 and warns, and each helper then warns that the
    config could not be read on a python3 that has neither PyYAML nor yq.
    """

    CONFIG = (
        "test:\n  tier: full\n"
        f"build:\n  rust:\n    targets:\n      - {_AMD64}\n      - {_ARM64}\n"
    )

    @pytest.fixture(params=["offline", "no-uv"])
    def broken_uv(
        self,
        request: pytest.FixtureRequest,
        tmp_path_factory: pytest.TempPathFactory,
        bare_python3: Path,
    ) -> dict[str, str]:
        env = {"UV_PYTHON_PREFERENCE": "only-system"}
        scratch = tmp_path_factory.mktemp(request.param)
        if request.param == "offline":
            env |= {"UV_OFFLINE": "1", "UV_CACHE_DIR": str(scratch)}
        else:
            fake_uv = scratch / "uv"
            fake_uv.write_text("#!/bin/sh\nexit 127\n", encoding="utf-8")
            fake_uv.chmod(fake_uv.stat().st_mode | stat.S_IXUSR)
            env["PATH"] = os.pathsep.join(
                [str(scratch), str(bare_python3), os.environ.get("PATH", "")]
            )
        # Guards the guard: a uv that can still supply PyYAML proves nothing.
        # The probe sees what the step sees, and no VIRTUAL_ENV with PyYAML.
        probe_env = {
            "PATH": os.pathsep.join([str(bare_python3), os.environ.get("PATH", "")]),
            "HOME": str(scratch),
            **env,
        }
        uv = shutil.which("uv", path=probe_env["PATH"])
        assert uv is not None
        probe = subprocess.run(
            [uv, "run", "--no-project", "--no-config", "--python", "3", "--with"]
            + [f"pyyaml=={tool_version('pyyaml')}", "python", "-c", "import yaml"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=probe_env,
            # Away from this checkout's .venv, which uv would otherwise use.
            cwd=scratch,
            check=False,
        )
        assert probe.returncode != 0, "uv could still supply PyYAML"
        return env

    def test_the_reader_falls_back_to_python3_and_warns(
        self, released_head: Path, bare_python3: Path, broken_uv: dict[str, str]
    ) -> None:
        outputs, stdout = _run_step(
            "reader", {}, released_head, env=broken_uv, path_first=bare_python3
        )
        assert outputs == {"python": "python3"}
        assert stdout.startswith(
            "::warning title=config readers::uv could not provide PyYAML"
        )

    def test_the_tier_step_completes_and_warns(
        self, released_head: Path, bare_python3: Path, broken_uv: dict[str, str]
    ) -> None:
        (released_head / ".hyperi-ci.yaml").write_text(self.CONFIG, encoding="utf-8")
        outputs, stdout = _run_step(
            "tier",
            {
                "github.event_name": "pull_request",
                "steps.gate.outputs.will-publish": "false",
                "inputs.test-tier": "",
            },
            released_head,
            env=broken_uv,
            path_first=bare_python3,
        )
        assert outputs == {"test-tier": "core", "full-required-for-release": "false"}
        assert "::warning title=test tier core::" in stdout
        assert ".hyperi-ci.yaml could not be read" in stdout

    def test_the_targets_step_completes_and_warns(
        self, released_head: Path, bare_python3: Path, broken_uv: dict[str, str]
    ) -> None:
        _rust_repo(released_head, self.CONFIG)
        outputs, stdout = _run_step(
            "targets", {}, released_head, env=broken_uv, path_first=bare_python3
        )
        assert outputs == {"rust-targets": "", "os-targets": "", "has-os-legs": "false"}
        assert "::warning title=rust targets::.hyperi-ci.yaml could not be read" in (
            stdout
        )
        assert "every target builds" in stdout

    def test_the_arm64_check_completes_and_stays_off(
        self, released_head: Path, bare_python3: Path, broken_uv: dict[str, str]
    ) -> None:
        _rust_repo(released_head, self.CONFIG)
        outputs, _ = _run_step(
            "derive",
            {
                "steps.gate.outputs.will-publish": "false",
                "github.event_name": "push",
                "inputs.branch-build": "",
                "github.ref": "refs/heads/main",
                "steps.worthy.outputs.release-worthy": "true",
                "steps.worthy.outputs.code-changed": "",
                "steps.worthy.outputs.touched": "",
                _VERSION_CHAIN: "",
            },
            released_head,
            env=broken_uv,
            path_first=bare_python3,
        )
        assert outputs["run-checks"] == "true"
        assert outputs["run-arm64-check"] == "false"

    @pytest.mark.parametrize(
        ("opted_in", "returncode"), [(False, 0), (True, 1)], ids=["plain", "opted-in"]
    )
    def test_the_rc_step_fails_only_a_repo_that_opted_in(
        self,
        released_head: Path,
        bare_python3: Path,
        broken_uv: dict[str, str],
        opted_in: bool,
        returncode: int,
    ) -> None:
        body = self.CONFIG + ("release:\n  candidates: true\n" if opted_in else "")
        (released_head / ".hyperi-ci.yaml").write_text(body, encoding="utf-8")
        outputs, stdout = _run_step(
            "rc",
            {_RC_INPUT: "1.2.3"},
            released_head,
            env=broken_uv,
            path_first=bare_python3,
            returncode=returncode,
        )
        if opted_in:
            assert outputs == {}
            assert stdout.startswith("::error title=release candidate::")
        else:
            assert outputs == {"version": "1.2.3", "candidate": "false"}
            assert stdout.startswith("::warning title=release candidate::v1.2.3")


@needs_uv
class TestAPlantedInterpreter:
    """A pull request can commit a virtual environment or a module."""

    @needs_uv
    def test_nothing_from_the_checkout_runs(self, released_head: Path) -> None:
        marker = released_head.parent / f"{released_head.name}-ran"
        planted = released_head / ".venv" / "bin" / "python"
        planted.parent.mkdir(parents=True)
        planted.write_text(f"#!/bin/sh\ntouch {marker}\nexit 1\n", encoding="utf-8")
        planted.chmod(0o755)
        (released_head / ".venv" / "pyvenv.cfg").write_text(
            "home = /usr/bin\nversion_info = 3.15.0\n", encoding="utf-8"
        )
        (released_head / "yaml.py").write_text(
            f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8"
        )
        written = _tier("pull_request", "false", "core", released_head)
        assert written["test-tier"] == "core"
        assert not marker.exists()

    @pytest.mark.parametrize(
        ("project_dir", "returncode"),
        [
            ("", 0),
            ("services/api", 0),
            ("a..b", 0),
            ("x\nBASH_ENV=evil.sh", 1),
            ("x\rBASH_ENV=evil.sh", 1),
            ("../elsewhere", 1),
            ("a/..", 1),
            ("/etc", 1),
        ],
    )
    def test_project_dir_names_one_folder_and_no_variable(
        self, tmp_path: Path, project_dir: str, returncode: int
    ) -> None:
        written = tmp_path / "env"
        _run_step(
            "projectdir",
            {"inputs.project-dir": project_dir},
            tmp_path,
            env={"GITHUB_ENV": str(written)},
            returncode=returncode,
        )
        said = written.read_text(encoding="utf-8") if written.exists() else ""
        assert said == ("" if returncode else f"PROJECT_SUBDIR={project_dir}\n")


class TestThePredictedVersion:
    """semantic-release names the version. Its log prints commit bodies, so it can't."""

    @staticmethod
    def _predict(repo: Path, says: str, writes: str, returncode: int = 0):
        shims = _python3_shim(repo)
        fake = shims / "semantic-release"
        write = f'printf %s "{writes}" > "$HYPERCI_NEXT_VERSION_FILE"' if writes else ""
        fake.write_text(f"#!/bin/sh\necho '{says}'\n{write}\n", encoding="utf-8")
        fake.chmod(0o755)
        for args in (["tag", "v1.0.0"], ["commit", "--allow-empty", "-qm", "fix: a"]):
            subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
        return _run_step(
            "predict",
            {"inputs.github-token": "x"},
            repo,
            path_first=shims,
            returncode=returncode,
        )

    @pytest.mark.parametrize("version", ["1.0.1", "1.1.0-beta.1"])
    def test_a_commit_body_cannot_name_it(
        self, released_head: Path, version: str
    ) -> None:
        written, _ = self._predict(
            released_head, "the next release version is 99.0.0", version
        )
        assert written["version"] == version

    def test_a_log_line_alone_releases_nothing(self, released_head: Path) -> None:
        written, stdout = self._predict(
            released_head, "the next release version is 99.0.0", "", returncode=1
        )
        assert written == {}
        assert "No release-worthy commits" in stdout


class TestTheRustTargetsStep:
    """What the Rust matrix is handed, and when it warns."""

    def test_no_list_means_every_target_and_says_nothing(
        self, released_head: Path
    ) -> None:
        _rust_repo(released_head, "language: rust\n")
        assert _targets(released_head) == ("", "")

    def test_the_list_is_space_separated(self, released_head: Path) -> None:
        _rust_repo(
            released_head,
            f"build:\n  rust:\n    targets:\n      - {_AMD64}\n      - {_ARM64}\n",
        )
        assert _targets(released_head)[0] == f"{_AMD64} {_ARM64}"

    def test_another_language_gets_an_empty_list_and_no_warning(
        self, released_head: Path
    ) -> None:
        # Only rust-ci.yml reads this, so a python repo's broken config is
        # the tier step's to report, not this one's.
        (released_head / ".hyperi-ci.yaml").write_text("x: [\n", encoding="utf-8")
        assert _targets(released_head) == ("", "")

    def test_an_unreadable_config_warns_and_builds_every_target(
        self, released_head: Path
    ) -> None:
        _rust_repo(released_head, "build: [unclosed\n")
        targets, stdout = _targets(released_head)
        assert targets == ""
        assert stdout.startswith("::warning title=rust targets::.hyperi-ci.yaml")
        assert "every target builds" in stdout
        assert len(stdout.splitlines()) == 1

    def test_a_target_cannot_write_another_output(self, released_head: Path) -> None:
        _rust_repo(
            released_head, 'build:\n  rust:\n    targets: ["x\\nhas-os-legs=true"]\n'
        )
        written, stdout = _run_step("targets", {}, released_head)
        assert written["has-os-legs"] == "false"
        assert "::warning title=rust targets::" in stdout

    def test_a_list_that_is_not_a_list_warns(self, released_head: Path) -> None:
        _rust_repo(released_head, f"build:\n  rust:\n    targets: {_AMD64}\n")
        targets, stdout = _targets(released_head)
        assert targets == ""
        assert "build.rust.targets must be a list" in stdout


_MAC = "aarch64-apple-darwin"
#: An override sending private macOS jobs to a runner GitHub bills.
_PAID_MAC = {
    "private": {"macos-arm64": {s: "macos-15" for s in ("small", "medium", "large")}}
}


def _runners(
    *,
    runner_map: str = json.dumps(_MAP),
    override: str = "",
    mode: str = "self-hosted",
    private: str = "true",
    os_targets: str = "",
    fork: str = "",
    owner: str = "hyperi-io",
    repo: Path,
    returncode: int = 0,
) -> tuple[dict[str, str], str]:
    return _run_step(
        "runners",
        {
            "github.event.repository.private": private,
            "inputs.runners": runner_map,
            "inputs.runners-override": override,
            "steps.mode.outputs.runner-mode": mode,
            "github.event.pull_request.head.repo.fork": fork,
            "inputs.language": "rust",
            "steps.targets.outputs.os-targets": os_targets,
        },
        repo,
        env={"GITHUB_REPOSITORY_OWNER": owner},
        returncode=returncode,
    )


class TestTheRunnersStep:
    """Every job's runner comes from the map, and a private repo never pays."""

    def test_a_private_run_takes_the_private_pool(self, tmp_path: Path) -> None:
        outputs, stdout = _runners(
            os_targets="x86_64-pc-windows-msvc aarch64-apple-darwin", repo=tmp_path
        )
        runners = json.loads(outputs["runners"])
        assert runners["default"] == "arc-small"
        assert runners["build"] == "arc-large"
        assert runners["build-arm64"] == "ns-arm-small"
        assert json.loads(outputs["os-build-matrix"]) == {
            "include": [
                {
                    "target": "x86_64-pc-windows-msvc",
                    "runner": "ns-win-large",
                    "os_arch": "windows-amd64",
                },
                {
                    "target": "aarch64-apple-darwin",
                    "runner": "ns-mac-large",
                    "os_arch": "darwin-arm64",
                },
            ]
        }
        assert json.loads(outputs["os-test-include"]) == [
            {"os": "ns-win-large"},
            {"os": "ns-mac-large"},
        ]
        assert "::notice title=runners (private)::" in stdout

    def test_a_free_public_run_takes_the_public_pool(self, tmp_path: Path) -> None:
        outputs, _ = _runners(mode="free", private="false", repo=tmp_path)
        assert json.loads(outputs["runners"])["default"] == "ubuntu-24.04"
        assert json.loads(outputs["os-build-matrix"]) == {"include": []}
        assert outputs["os-test-include"] == "[]"

    @pytest.mark.parametrize(
        ("runner_map", "override", "mode", "os_targets", "error"),
        [
            ("", "", "self-hosted", "", "HYPERCI_RUNNERS is not set"),
            ("{", "", "self-hosted", "", "HYPERCI_RUNNERS is not valid JSON"),
            (json.dumps(_MAP), "{", "self-hosted", "", "is not valid JSON"),
            (
                json.dumps({**_MAP, "private": {}}),
                "",
                "self-hosted",
                "",
                "HYPERCI_RUNNERS has no private.linux-x64.small",
            ),
            (json.dumps(_MAP), "", "free", "", "GitHub bills default=ubuntu-24.04"),
            (
                json.dumps(_MAP),
                json.dumps(_PAID_MAC),
                "self-hosted",
                _MAC,
                "GitHub bills macos-arm64=macos-15",
            ),
        ],
    )
    def test_a_private_repo_fails_on_a_bad_or_billed_map(
        self,
        tmp_path: Path,
        runner_map: str,
        override: str,
        mode: str,
        os_targets: str,
        error: str,
    ) -> None:
        _, stdout = _runners(
            runner_map=runner_map,
            override=override,
            mode=mode,
            os_targets=os_targets,
            repo=tmp_path,
            returncode=1,
        )
        assert error in stdout
        assert stdout.count("::error") == 1

    @pytest.mark.parametrize("fork", ["true", ""], ids=["fork-pr", "own-fork"])
    def test_a_public_run_with_no_map_takes_free_runners(
        self, tmp_path: Path, fork: str
    ) -> None:
        outputs, stdout = _runners(
            runner_map="", mode="free", private="false", fork=fork, repo=tmp_path
        )
        labels = json.loads(outputs["runners"])
        assert labels["default"] == "ubuntu-24.04"
        assert labels["build-arm64"] == "ubuntu-24.04-arm"
        assert "::error" not in stdout

    @pytest.mark.parametrize(
        "runner_map", ["", json.dumps(_MAP)], ids=["no-map", "own-map"]
    )
    def test_another_orgs_private_repo_may_pay_for_its_runners(
        self, tmp_path: Path, runner_map: str
    ) -> None:
        outputs, stdout = _runners(
            runner_map=runner_map, mode="free", owner="acme", repo=tmp_path
        )
        assert json.loads(outputs["runners"])["default"] == "ubuntu-24.04"
        assert "::error" not in stdout

    def test_a_billed_label_no_job_resolves_does_not_fail(self, tmp_path: Path) -> None:
        outputs, _ = _runners(override=json.dumps(_PAID_MAC), repo=tmp_path)
        assert json.loads(outputs["runners"])["default"] == "arc-small"

    @pytest.mark.parametrize(
        ("override", "mode", "fork", "default"),
        [
            pytest.param(
                '{"public": {"linux-x64": {"small": "arc-canary"}}}',
                "free",
                "",
                "arc-canary",
                id="override-applies",
            ),
            pytest.param(
                '{"public": {"linux-x64": {"small": "arc-from-fork"}}}',
                "free",
                "true",
                "ubuntu-24.04",
                id="fork-pr-ignores-override",
            ),
        ],
    )
    def test_the_override_applies_except_on_a_fork_pr(
        self, tmp_path: Path, override: str, mode: str, fork: str, default: str
    ) -> None:
        outputs, _ = _runners(
            override=override, mode=mode, private="false", fork=fork, repo=tmp_path
        )
        assert json.loads(outputs["runners"])["default"] == default

    @pytest.mark.parametrize(
        ("override", "mode"),
        [
            ('{"allow_paid": true}', "free"),
            (
                '{"allow_paid": true, "private": {"linux-x64": {"small": "ubuntu-24.04"}}}',
                "self-hosted",
            ),
        ],
    )
    def test_allow_paid_in_the_override_lets_a_private_repo_pay(
        self, tmp_path: Path, override: str, mode: str
    ) -> None:
        outputs, _ = _runners(override=override, mode=mode, repo=tmp_path)
        assert json.loads(outputs["runners"])["default"] == "ubuntu-24.04"

    def test_a_billed_private_entry_does_not_fail_a_public_repo(
        self, tmp_path: Path
    ) -> None:
        billed = {
            **_MAP,
            "private": {**_MAP["private"], "macos-arm64": _sizes("macos")},
        }
        _runners(runner_map=json.dumps(billed), private="false", repo=tmp_path)

    def test_a_caller_naming_no_language_skips_the_map(self) -> None:
        assert _steps()["runners"]["if"] == "inputs.language != ''"


class TestAChoreMergeThatEditsCode:
    """issue #96: the worthy probe and derive, run as shipped, on a push to main."""

    @staticmethod
    def _push(repo: Path, files: dict[str, str]) -> dict[str, str]:
        def git(*args: str) -> str:
            return subprocess.run(
                ["git", *args],
                cwd=repo,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            ).stdout.strip()

        before = git("rev-parse", "HEAD")
        for name, body in files.items():
            (repo / name).write_text(body, encoding="utf-8")
            git("add", name)
        git("commit", "-q", "-m", "chore: tidy")
        event = repo / ".event.json"
        event.write_text(
            f'{{"before": "{before}", "after": "{git("rev-parse", "HEAD")}"}}',
            encoding="utf-8",
        )
        probe, _ = _run_step(
            "worthy",
            {"github.event_name": "push", "github.ref": _MAIN},
            repo,
            env={"GITHUB_EVENT_NAME": "push", "GITHUB_EVENT_PATH": str(event)},
        )
        return probe

    def _derive(self, probe: dict[str, str], repo: Path) -> tuple[dict[str, str], str]:
        return _run_step(
            "derive",
            {
                "steps.gate.outputs.will-publish": "false",
                "github.event_name": "push",
                "inputs.branch-build": "",
                "github.ref": _MAIN,
                "steps.worthy.outputs.release-worthy": probe["release-worthy"],
                "steps.worthy.outputs.code-changed": probe["code-changed"],
                "steps.worthy.outputs.touched": probe["touched"],
                _VERSION_CHAIN: "",
            },
            repo,
        )

    def test_code_runs_the_checks(self, released_head: Path) -> None:
        probe = self._push(released_head, {"app.py": "x = 1\n"})
        assert (probe["release-worthy"], probe["code-changed"]) == ("false", "true")
        outputs, _log = self._derive(probe, released_head)
        assert outputs["run-checks"] == "true"
        assert outputs["run-build"] == "false"

    def test_docs_only_skips_and_names_the_files(self, released_head: Path) -> None:
        probe = self._push(released_head, {"GUIDE.md": "x\n"})
        outputs, log = self._derive(probe, released_head)
        assert outputs["run-checks"] == "false"
        assert (
            "did NOT run on this merge to main: only docs and repo metadata "
            "changed: GUIDE.md." in log
        )


class TestADocsOnlyPullRequest:
    """A PR that changed only docs checks and builds nothing, as main does."""

    @staticmethod
    def _pr(repo: Path, files: dict[str, str]) -> dict[str, str]:
        def git(*args: str) -> str:
            return subprocess.run(
                ["git", *args],
                cwd=repo,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            ).stdout.strip()

        base = git("rev-parse", "HEAD")
        git("checkout", "-q", "-b", "feature")
        for name, body in files.items():
            (repo / name).write_text(body, encoding="utf-8")
            git("add", name)
        git("commit", "-q", "-m", "docs: the guide")
        head = git("rev-parse", "HEAD")
        event = repo / ".event.json"
        event.write_text(
            f'{{"pull_request": {{"base": {{"sha": "{base}"}}, '
            f'"head": {{"sha": "{head}"}}}}}}',
            encoding="utf-8",
        )
        probe, _ = _run_step(
            "worthy",
            {"github.event_name": "pull_request", "github.ref": "refs/pull/1/merge"},
            repo,
            env={"GITHUB_EVENT_NAME": "pull_request", "GITHUB_EVENT_PATH": str(event)},
        )
        return probe

    @pytest.mark.parametrize(
        ("files", "branch_build", "checks", "build"),
        [
            ({"GUIDE.md": "x\n"}, "", "false", "false"),
            ({"GUIDE.md": "x\n"}, "true", "false", "false"),
            ({"GUIDE.md": "x\n", "app.py": "x = 1\n"}, "", "true", "false"),
            ({"GUIDE.md": "x\n", "app.py": "x = 1\n"}, "true", "true", "true"),
        ],
        ids=["docs", "docs-branch-build", "code", "code-branch-build"],
    )
    def test_the_pr_gate_follows_what_it_changed(
        self,
        released_head: Path,
        files: dict[str, str],
        branch_build: str,
        checks: str,
        build: str,
    ) -> None:
        probe = self._pr(released_head, files)
        assert "release-worthy" not in probe
        outputs, log = _run_step(
            "derive",
            {
                "steps.gate.outputs.will-publish": "false",
                "github.event_name": "pull_request",
                "inputs.branch-build": branch_build,
                "github.ref": "refs/pull/1/merge",
                "steps.worthy.outputs.release-worthy": "",
                "steps.worthy.outputs.code-changed": probe["code-changed"],
                "steps.worthy.outputs.touched": probe["touched"],
                _VERSION_CHAIN: "",
            },
            released_head,
        )
        assert (outputs["run-checks"], outputs["run-build"]) == (checks, build)
        if checks == "false":
            assert "did NOT run on this pull request: only docs" in log
