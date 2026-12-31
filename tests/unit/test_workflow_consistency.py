# Project:   HyperI CI
# File:      tests/unit/test_workflow_consistency.py
# Purpose:   Mechanical drift-prevention for cross-language workflow gates
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Workflow consistency tests.

Each `<lang>-ci.yml` file follows the contract in `docs/ci-job-contract.md`:
plan job first, downstream jobs gate on `plan.outputs.run-checks` (for
quality / test) or `plan.outputs.run-build` (for build).

Because the gate strings are duplicated across four files (deliberately
- see docs/workflow-composites.md "what's shared vs duplicated"), drift is
the main maintenance risk. This test catches drift mechanically: every gate
must match the canonical strings below.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml

from hyperi_ci.languages.rust import beta_clippy
from tests.git_helpers import commit, init_repo

WORKFLOW_DIR = Path(__file__).parent.parent.parent / ".github" / "workflows"
LANGUAGE_WORKFLOWS = ("rust-ci.yml", "python-ci.yml", "ts-ci.yml", "go-ci.yml")

# Canonical gate strings. If you need to change one of these, change it
# here AND in every language workflow in the same commit. Anything else
# is drift.
CHECKS_GATE = "needs.plan.outputs.run-checks == 'true'"
BUILD_GATE = "needs.plan.outputs.run-build == 'true'"

# Jobs that must exist in every language workflow with the listed gates.
EXPECTED_JOBS: dict[str, str] = {
    "quality": CHECKS_GATE,
    "test": CHECKS_GATE,
    "build": BUILD_GATE,
}

# Rust splits run-build between its plain build and the phased PGO + BOLT build.
GATE_OVERRIDES: dict[tuple[str, str], str] = {
    ("rust-ci.yml", "build"): "needs.plan.outputs.run-plain-build == 'true'",
}


def _load_workflow(name: str) -> dict:
    path = WORKFLOW_DIR / name
    if not path.is_file():
        pytest.skip(f"{name} not present yet (mid-rollout)")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


class TestSetupRuntimeInstall:
    """setup-runtime runs `install-native-deps` through its own `hyperci-install`
    input, so a caller that omits it installs native deps with the published
    release and ignores HYPERCI_INSTALL_OVERRIDE."""

    def test_every_call_forwards_the_workflow_install_command(self) -> None:
        calls = []
        for path in sorted(WORKFLOW_DIR.glob("*.yml")):
            jobs = _load_workflow(path.name).get("jobs") or {}
            for job_name, job in jobs.items():
                for step in job.get("steps") or []:
                    if "actions/setup-runtime@" in str(step.get("uses", "")):
                        calls.append((path.name, job_name, step))
        assert calls, "no setup-runtime calls found -- the test is looking wrong"
        for wf, job_name, step in calls:
            forwarded = (step.get("with") or {}).get("hyperci-install")
            assert forwarded == "${{ env.HYPERCI_INSTALL }}", (
                f"{wf}.{job_name}: setup-runtime must get "
                "`hyperci-install: ${{ env.HYPERCI_INSTALL }}`"
            )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    @pytest.mark.parametrize("job_name", ["quality", "test", "build"])
    def test_language_jobs_install_the_runtime_through_the_composite(
        self, workflow_name: str, job_name: str
    ) -> None:
        steps = _load_workflow(workflow_name)["jobs"][job_name]["steps"]
        calls = [s for s in steps if "actions/setup-runtime@" in str(s.get("uses", ""))]
        assert len(calls) == 1, f"{workflow_name}.{job_name}: one setup-runtime call"
        inline = [
            s.get("name")
            for s in steps
            if re.search(
                r"install-native-deps|uv python install", str(s.get("run", ""))
            )
        ]
        assert not inline, (
            f"{workflow_name}.{job_name}: {inline} copy what setup-runtime does"
        )

    @pytest.mark.parametrize("job_name", ["quality", "test", "build"])
    def test_python_jobs_force_the_project_interpreter(self, job_name: str) -> None:
        # Every runner ships SOME python3, so without the force the project ran
        # on whatever the image carried rather than its declared floor (#150).
        steps = _load_workflow("python-ci.yml")["jobs"][job_name]["steps"]
        call = next(
            s for s in steps if "actions/setup-runtime@" in str(s.get("uses", ""))
        )
        assert call["with"]["python-version"] == (
            "${{ needs.plan.outputs.python-version }}"
        )
        assert call["with"]["force-python-install"] == "true"


_CLI_CREDENTIALS = "hyperi-io/hyperi-ci/.github/actions/cli-credentials@main"

# Jobs that run only when a release publishes, which a rehearsal never does.
# prepare holds no secret at all (test_release_split.py).
_PUBLISH_ONLY_JOBS = {
    "_release-tail.yml:prepare",
    "_release-tail.yml:prepare-failed",
    "_release-tail.yml:tag-and-release",
    "linux-repo.yml:publish",
}


def _jobs_running_the_cli() -> list:
    """Every job with a step that reads HYPERCI_INSTALL, found by content."""
    found = []
    for path in sorted(WORKFLOW_DIR.glob("*.yml")):
        for job_name, job in (_load_workflow(path.name).get("jobs") or {}).items():
            steps = job.get("steps") or []
            if any("HYPERCI_INSTALL" in str(s) for s in steps):
                found.append(pytest.param(steps, id=f"{path.name}:{job_name}"))
    return found


def _rehearsed_jobs() -> list:
    return [p for p in _jobs_running_the_cli() if p.id not in _PUBLISH_ONLY_JOBS]


class TestRehearsalCliCredentials:
    """A rehearsal installs the CLI from a branch of the private hyperi-ci repo.

    The job token can't clone it (issue #1037), so every job a rehearsal runs
    sets up the CI tools App credential before its first CLI install.
    """

    def test_discovery_finds_jobs(self) -> None:
        assert len(_rehearsed_jobs()) > 30

    def test_every_publish_only_job_exists(self) -> None:
        ids = {p.id for p in _jobs_running_the_cli()}
        assert _PUBLISH_ONLY_JOBS <= ids, _PUBLISH_ONLY_JOBS - ids

    @pytest.mark.parametrize("steps", _rehearsed_jobs())
    def test_the_credential_step_comes_first(self, steps: list[dict]) -> None:
        first = next(s for s in steps if "HYPERCI_INSTALL" in str(s))
        assert first.get("uses") == _CLI_CREDENTIALS, (
            f"{first.get('name')!r} reads HYPERCI_INSTALL before cli-credentials"
        )
        assert first["if"] == (
            "contains(env.HYPERCI_INSTALL, 'git+https://github.com/hyperi-io/hyperi-ci')"
        )
        assert first["with"] == {
            "client-id": "${{ vars.CI_TOOLS_APP_CLIENT_ID }}",
            "private-key": "${{ secrets.CI_TOOLS_APP_PRIVATE_KEY }}",
        }

    def test_the_token_reaches_hyperi_ci_alone(self) -> None:
        path = ACTIONS_DIR / "cli-credentials" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        mint = action["runs"]["steps"][0]["with"]
        assert mint["repositories"] == "hyperi-ci"
        permissions = {k: v for k, v in mint.items() if k.startswith("permission-")}
        assert permissions == {"permission-contents": "read"}


def _truthy(value: object) -> bool:
    """A `with:` value that is not literally off: true, "true" or an expression."""
    return str(value).strip().lower() != "false"


def _jobs_saving_the_uv_cache(workflow_name: str) -> list[str]:
    """Jobs of one workflow whose setup-uv writes the cache at job end.

    A direct setup-uv call saves when `enable-cache` is on and `save-cache` is
    not off (setup-uv's own default, `auto`, saves). The setup-uv composite
    saves when `enable-cache` is on and `save-cache` (default true) is not off.
    A setup-runtime call saves when both `enable-uv-cache` and `save-uv-cache`
    are on.
    """
    saving = []
    for job_name, job in (_load_workflow(workflow_name).get("jobs") or {}).items():
        for step in job.get("steps") or []:
            uses = str(step.get("uses", ""))
            args = step.get("with") or {}
            if uses.startswith("astral-sh/setup-uv@"):
                saves = _truthy(args.get("enable-cache", "auto")) and _truthy(
                    args.get("save-cache", "auto")
                )
            elif "actions/setup-uv@" in uses:
                saves = _truthy(args.get("enable-cache", "false")) and _truthy(
                    args.get("save-cache", "true")
                )
            elif "actions/setup-runtime@" in uses:
                saves = _truthy(args.get("enable-uv-cache", "false")) and _truthy(
                    args.get("save-uv-cache", "false")
                )
            else:
                continue
            if saves:
                saving.append(job_name)
                break
    return saving


@pytest.mark.parametrize(
    "rel",
    [
        *(f"workflows/{name}" for name in LANGUAGE_WORKFLOWS),
        "workflows/iac-ci.yml",
        "workflows/linux-repo.yml",
        "workflows/_release-tail.yml",
        "actions/setup-runtime/action.yml",
    ],
)
def test_the_cli_install_holds_third_party_deps_to_the_cooldown(rel: str) -> None:
    from hyperi_ci.channel import COOLDOWN_DAYS

    text = (WORKFLOW_DIR.parent / rel).read_text(encoding="utf-8")
    commands = re.findall(r"uvx [^'\"]*--no-cache --refresh [^'\"]*hyperi-ci", text)
    assert len(commands) == 1, rel
    flags = commands[0].split()
    assert flags[flags.index("--exclude-newer") + 1] == f"P{COOLDOWN_DAYS}D", rel
    exempt = {
        flags[i + 1] for i, f in enumerate(flags) if f == "--exclude-newer-package"
    }
    # scalo needs a recent grippo, so holding grippo back holds scalo back too.
    assert exempt == {"hyperi-ci=P0D", "scalo=P0D", "grippo=P0D"}, rel


class TestOneJobSavesTheUvCache:
    """Parallel jobs of one run share a setup-uv cache key, so a second saver
    warns "Unable to reserve cache ... another job may be creating this cache"
    on every run. Exactly one job saves and the rest restore only."""

    def test_quality_is_the_only_saver(self) -> None:
        assert _jobs_saving_the_uv_cache("python-ci.yml") == ["quality"]

    def test_ci_never_enables_the_setup_uv_cache(self) -> None:
        # On ARC, UV_CACHE_DIR is the NFS cache every pod shares, so a save
        # archives it whole and a restore unpacks into it.
        for job_name, job in _load_workflow("ci.yml")["jobs"].items():
            for step in job.get("steps") or []:
                if "setup-uv@" in str(step.get("uses", "")):
                    enabled = (step.get("with") or {}).get("enable-cache", "auto")
                    assert not _truthy(enabled), f"ci.{job_name}: {step.get('name')}"

    def test_python_ci_caches_uv_on_github_hosted_runners_only(self) -> None:
        hosted_only = "${{ runner.environment == 'github-hosted' }}"
        gates = {}
        for job_name, job in _load_workflow("python-ci.yml")["jobs"].items():
            for step in job.get("steps") or []:
                if "actions/setup-runtime@" in str(step.get("uses", "")):
                    gates[job_name] = (step.get("with") or {}).get("enable-uv-cache")
        assert gates
        assert {job: g for job, g in gates.items() if g != hosted_only} == {}

    @pytest.mark.parametrize(
        "workflow_name",
        ["rust-ci.yml", "go-ci.yml", "ts-ci.yml", "_release-tail.yml", "ci.yml"],
    )
    def test_workflows_that_do_not_cache_uv_save_nothing(
        self, workflow_name: str
    ) -> None:
        assert _jobs_saving_the_uv_cache(workflow_name) == []

    def test_the_saver_is_not_a_matrix_job(self) -> None:
        # Matrix legs on one OS share a key, so a matrix saver races itself.
        job = _load_workflow("python-ci.yml")["jobs"]["quality"]
        assert "matrix" not in (job.get("strategy") or {})

    def test_setup_runtime_saves_only_when_asked(self) -> None:
        path = WORKFLOW_DIR.parent / "actions" / "setup-runtime" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert action["inputs"]["save-uv-cache"]["default"] == "false"
        uv_steps = [
            s
            for s in action["runs"]["steps"]
            if "actions/setup-uv@" in str(s.get("uses", ""))
        ]
        assert uv_steps, "no setup-uv steps found -- the test is looking wrong"
        for step in uv_steps:
            assert step["with"]["save-cache"] == "${{ inputs.save-uv-cache }}", (
                f"{step['name']}: save-cache must follow the save-uv-cache input"
            )


class TestPrepareInstallsNativeDeps:
    """cargo-semver-checks builds the crate in `prepare`, on a runner with no C
    compiler, so without native deps it reaches no verdict (issue #678)."""

    @staticmethod
    def _steps() -> list[dict]:
        return _load_workflow("_release-tail.yml")["jobs"]["prepare"]["steps"]

    def _install(self) -> tuple[int, dict]:
        found = [
            (i, s)
            for i, s in enumerate(self._steps())
            if "install-native-deps" in str(s.get("run", ""))
        ]
        assert len(found) == 1, "prepare must run install-native-deps exactly once"
        return found[0]

    def test_rust_installs_through_the_workflow_install_command(self) -> None:
        _, step = self._install()
        assert step["run"] == "${{ env.HYPERCI_INSTALL }} install-native-deps rust"
        assert step["if"] == "inputs.language == 'rust'"

    def test_it_runs_after_checkout_and_before_the_semver_check(self) -> None:
        steps = self._steps()
        index, _ = self._install()
        checkout = next(
            i for i, s in enumerate(steps) if "actions/checkout@" in str(s.get("uses"))
        )
        names = [s.get("name") for s in steps]
        # The manifest scan needs the checkout; the package phase runs semver.
        assert checkout < index < names.index("Check and package the release")

    def test_it_runs_after_the_rust_toolchain(self) -> None:
        """The cargo-installed groups skip with a warning when cargo is absent."""
        index, _ = self._install()
        names = [s.get("name") for s in self._steps()]
        assert names.index("Install Rust toolchain") < index


class TestGoSetupOnSelfHosted:
    """A self-hosted runner skips setup-go only when its own Go satisfies go.mod.

    Namespace runners are self-hosted but carry a Go older than the fleet's
    go.mod, which then asks for a toolchain that does not exist.
    """

    JOBS = ("quality", "test", "build")

    @staticmethod
    def _steps(job: str) -> list[dict]:
        return _load_workflow("go-ci.yml")["jobs"][job]["steps"]

    @pytest.mark.parametrize("job", JOBS)
    def test_the_check_runs_only_on_self_hosted_with_local_go(self, job: str) -> None:
        check = next(s for s in self._steps(job) if s.get("id") == "local-go")
        assert check["if"] == "${{ runner.environment == 'self-hosted' }}"
        assert check["env"] == {"GOTOOLCHAIN": "local"}
        assert check["shell"] == "bash"
        assert "go list -m" in check["run"]

    @pytest.mark.parametrize("job", JOBS)
    def test_setup_go_follows_the_check_and_reads_its_verdict(self, job: str) -> None:
        steps = self._steps(job)
        ids = [s.get("id") for s in steps]
        setup = [
            i
            for i, s in enumerate(steps)
            if str(s.get("uses", "")).startswith("actions/setup-go@")
        ]
        assert len(setup) == 1, job
        assert ids.index("local-go") < setup[0]
        assert steps[setup[0]]["if"] == (
            "${{ runner.environment != 'self-hosted'"
            " || steps.local-go.outputs.usable != 'true' }}"
        )


class TestFromHeadThreading:
    """issue #35: from-head + bump inputs must thread through every layer --
    consumer ci.yml -> <lang>-ci.yml workflow_call -> predict-version (plan) ->
    _release-tail.yml -> Tag & Release. Otherwise `hyperi-ci release` dispatches
    inputs the CI silently ignores."""

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_workflow_call_accepts_from_head_and_bump(self, workflow_name: str) -> None:
        wf = _load_workflow(workflow_name)
        # PyYAML parses bare `on:` as the boolean True (YAML 1.1).
        on = wf.get("on") or wf.get(True, {})
        wc = on.get("workflow_call", {}).get("inputs", {})
        assert "from-head" in wc, f"{workflow_name}: workflow_call missing from-head"
        assert "bump" in wc, f"{workflow_name}: workflow_call missing bump"

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_quality_deepens_history_for_secret_scan(self, workflow_name: str) -> None:
        # The quality checkout is depth-1; gitleaks scans the branch git log
        # for secrets and would only see HEAD without deepened history. Every
        # language workflow must deepen immediately before running quality.
        # (Conventional-commit validation moved to the commit-check job - see
        # TestCommitCheckJob.)
        wf = _load_workflow(workflow_name)
        steps = wf["jobs"]["quality"]["steps"]
        names = [s.get("name") for s in steps]
        assert "Deepen history for secret scan" in names, (
            f"{workflow_name}: quality job missing the history-deepen step"
        )
        i = names.index("Deepen history for secret scan")
        assert names[i + 1] == "Run quality checks", (
            f"{workflow_name}: deepen step must run immediately before quality"
        )
        # Quality runs on a merge queue entry, so the scan needs the history there.
        assert "merge_group" in str(steps[i].get("if", "")), (
            f"{workflow_name}: deepen step must run on merge_group too"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_workflow_call_accepts_submodules(self, workflow_name: str) -> None:
        # All four language workflows expose the optional `submodules`
        # input + init step for public submodules (issue #39). Parity so a
        # rust/go/ts repo with a public submodule works the same as python.
        wf = _load_workflow(workflow_name)
        on = wf.get("on") or wf.get(True, {})
        wc = on.get("workflow_call", {}).get("inputs", {})
        assert "submodules" in wc, f"{workflow_name}: workflow_call missing submodules"
        assert wc["submodules"].get("default", None) == "", (
            f"{workflow_name}: submodules must default to '' (no-op for "
            "consumers that don't set it)"
        )
        # The test job must actually init submodules when the input is set.
        steps = wf["jobs"]["test"]["steps"]
        init = [s for s in steps if s.get("name") == "Init submodules"]
        assert init, f"{workflow_name}: test job missing 'Init submodules' step"
        assert init[0].get("if") == "${{ inputs.submodules != '' }}", (
            f"{workflow_name}: Init submodules must gate on the input"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_call_tag_is_optional(self, workflow_name: str) -> None:
        # A from-head release passes no tag, so a required tag fails the call.
        wf = _load_workflow(workflow_name)
        on = wf.get("on") or wf.get(True, {})
        call_inputs = on["workflow_call"]["inputs"]
        assert call_inputs.get("tag", {}).get("required") is not True, (
            f"{workflow_name}: workflow_call.tag must be optional (issue #35)"
        )
        assert "from-head" in call_inputs and "bump" in call_inputs, (
            f"{workflow_name}: workflow_call missing from-head/bump"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_no_dispatch_trigger(self, workflow_name: str) -> None:
        # Consumers dispatch their own ci.yml, so a callee's dispatch block is dead.
        wf = _load_workflow(workflow_name)
        on = wf.get("on") or wf.get(True, {})
        assert "workflow_dispatch" not in on

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_predict_version_receives_from_head_and_bump(
        self, workflow_name: str
    ) -> None:
        wf = _load_workflow(workflow_name)
        plan = wf["jobs"]["plan"]["steps"]
        predict_step = next(
            s for s in plan if "predict-version" in str(s.get("uses", ""))
        )
        with_inputs = predict_step.get("with", {})
        assert "from-head" in with_inputs and "bump" in with_inputs, (
            f"{workflow_name}.plan: predict-version must receive from-head/bump "
            "so the version is resolved on a from-head dispatch (#35)"
        )

    def test_ci_yml_threads_every_dispatch_input_python_ci_threads(self) -> None:
        # issue #478: ci.yml dogfoods its own version-first pipeline instead of
        # calling python-ci.yml, so its plan job must forward every
        # workflow_dispatch input it declares to predict-version the same way
        # python-ci.yml forwards its own -- else a `tag=` dispatch on hyperi-ci
        # itself reaches the gate as a bare, validate-only run.
        python_wf = _load_workflow("python-ci.yml")
        ci_wf = _load_workflow("ci.yml")

        def predict_with(wf: dict) -> dict:
            step = next(
                s
                for s in wf["jobs"]["plan"]["steps"]
                if "predict-version" in str(s.get("uses", ""))
            )
            return step.get("with", {})

        python_with = predict_with(python_wf)
        ci_with = predict_with(ci_wf)
        ci_dispatch_inputs = (
            (ci_wf.get("on") or ci_wf.get(True, {}))
            .get("workflow_dispatch", {})
            .get("inputs", {})
        )

        for key in ci_dispatch_inputs:
            if key not in python_with:
                continue  # python-ci.yml does not thread this one either
            assert key in ci_with, (
                f"ci.yml.plan: predict-version is missing `{key}`, which "
                f"python-ci.yml threads from its own `inputs.{key}` -- a "
                f"`{key}=` dispatch on hyperi-ci itself never reaches the gate."
            )
            assert ci_with[key] == f"${{{{ inputs.{key} }}}}", (
                f"ci.yml.plan: predict-version's `{key}` is {ci_with[key]!r}, "
                f"expected the dispatch input forwarded verbatim "
                f"(${{{{ inputs.{key} }}}})"
            )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_release_tail_receives_from_head_and_bump(self, workflow_name: str) -> None:
        wf = _load_workflow(workflow_name)
        tail_call = next(
            j
            for j in wf["jobs"].values()
            if "_release-tail.yml" in str(j.get("uses", ""))
        )
        with_inputs = tail_call.get("with", {})
        assert "from-head" in with_inputs and "bump" in with_inputs, (
            f"{workflow_name}: _release-tail call must forward from-head/bump"
        )

    def test_release_tail_accepts_from_head_and_bump(self) -> None:
        wf = _load_workflow("_release-tail.yml")
        on = wf.get("on") or wf.get(True, {})
        wc = on.get("workflow_call", {}).get("inputs", {})
        assert "from-head" in wc and "bump" in wc

    @pytest.mark.parametrize(
        ("merge_result", "ships_container", "tags"),
        [
            pytest.param("success", "true", True, id="image-shipped"),
            # Issue #33: a library's release survives a registry hiccup, and
            # its merge job never runs.
            pytest.param("skipped", "false", True, id="library"),
            # Issue #102: no tag for a version the registry never got.
            pytest.param("failure", "true", False, id="merge-failed"),
            pytest.param("skipped", "true", False, id="a-leg-failed"),
            # Issue #764: a plan that dies before resolve leaves the output empty.
            pytest.param("skipped", "", False, id="plan-died-before-resolve"),
            pytest.param("cancelled", "", False, id="cancelled-before-resolve"),
        ],
    )
    def test_release_tail_tags_only_behind_its_container(
        self, merge_result: str, ships_container: str, tags: bool
    ) -> None:
        wf = _load_workflow("_release-tail.yml")
        plan = wf["jobs"]["container-plan"]
        assert plan.get("outputs", {}).get("ships-container")
        assert "container-plan" in wf["jobs"]["tag-and-release"]["needs"]
        condition = " ".join(str(wf["jobs"]["tag-and-release"]["if"]).split())
        condition = condition.removeprefix("${{").removesuffix("}}")
        context = {
            "inputs.will-publish": "true",
            "needs.prepare.result": "success",
            "needs.container.result": merge_result,
            "needs.container-plan.outputs.ships-container": ships_container,
        }
        assert _fires(condition, context) is tags

    def test_release_tail_tags_head_on_dispatch_auto(self) -> None:
        # semantic-release tags HEAD on from-head + bump=auto (re-uses the
        # push tagger). Forced bumps use tag-head instead.
        steps = _load_workflow("_release-tail.yml")["jobs"]["tag-and-release"]["steps"]
        sr = next(s for s in steps if s.get("name") == "Tag (semantic-release)")
        ifc = str(sr["if"])
        assert "from-head" in ifc and "bump" in ifc and "auto" in ifc, (
            "Tag (semantic-release) if: must extend to from-head + bump=auto"
        )

    def test_release_tail_installs_uv_before_anything_can_fail(self) -> None:
        # The failure notice runs `uvx`; with uv installed after checkout, a
        # checkout failure left the notice with `command not found`.
        steps = _load_workflow("_release-tail.yml")["jobs"]["tag-and-release"]["steps"]
        assert steps[0].get("name") == "Install uv", (
            "_release-tail.tag-and-release: 'Install uv' must be the first step so "
            "the failure notice can run whatever fails after it"
        )
        names = [s.get("name") for s in steps]
        assert names.count("Install uv") == 1, "one uv install per job"

    @pytest.mark.parametrize(
        "job_name", ["container", "prepare", "prepare-failed", "tag-and-release"]
    )
    def test_pre_checkout_setup_uv_ignores_empty_workdir(self, job_name: str) -> None:
        # Every "Install uv" step in these jobs runs before checkout (or, for
        # prepare-failed, in a job that never checks out at all) -- issue #447
        # put it there deliberately, so setup-uv reads no repo
        # `required-version` in a job holding registry credentials. setup-uv
        # then warns "Empty workdir detected" on every run; ignore-empty-workdir
        # is the upstream-documented way to mute that expected warning without
        # changing the checkout order (issue #455).
        steps = _load_workflow("_release-tail.yml")["jobs"][job_name]["steps"]
        install = next(s for s in steps if s.get("name") == "Install uv")
        assert "actions/setup-uv@" in str(install.get("uses", "")), (
            f"_release-tail.{job_name}: 'Install uv' step must use the setup-uv composite"
        )
        assert install.get("with", {}).get("ignore-empty-workdir") is True, (
            f"_release-tail.{job_name}: pre-checkout 'Install uv' must set "
            "ignore-empty-workdir: true (issue #455)"
        )

    def test_release_tail_has_forced_tag_step(self) -> None:
        steps = _load_workflow("_release-tail.yml")["jobs"]["tag-and-release"]["steps"]
        forced = [s for s in steps if s.get("id") == "forcedtag"]
        assert forced, "missing forced-bump tag step (tag-head) for from-head"
        ifc = str(forced[0]["if"])
        # Fires only on from-head with a non-auto bump.
        assert "from-head" in ifc
        assert "bump != 'auto'" in ifc, (
            "forced-tag step must skip when bump == 'auto' (auto uses semantic-release)"
        )
        # The plan's resolved version, never the bump: re-resolving `patch` on a
        # re-run after a first attempt tagged picks the next number.
        assert forced[0]["run"].endswith('tag-head --bump "$RELEASE_VERSION"')
        assert forced[0]["env"]["RELEASE_VERSION"] == "${{ inputs.next-version }}"

    def test_release_tail_commits_the_version_prepare_stamped(self) -> None:
        """VERSION must move, and the stamp must run in a job with no credential.

        The commit tag-and-release checks out still carries the pre-release
        VERSION, so without one written VERSION never moves in any repo on
        this pipeline. The stamp runs release.stamp_cmd, which is repo code, so
        it runs in `prepare`; release-commit restores its stamp_paths files and
        writes VERSION from the release version (issue #409).
        """
        jobs = _load_workflow("_release-tail.yml")["jobs"]
        prepare = jobs["prepare"]["steps"]
        steps = jobs["tag-and-release"]["steps"]
        names = [s.get("name") for s in steps]

        stamp = next(s for s in prepare if s.get("name") == "Stamp the release")
        assert "release-prepare" in stamp["run"] and "--phase stamp" in stamp["run"]
        assert stamp["env"]["RELEASE_VERSION"] == "${{ inputs.next-version }}"

        commit = steps[names.index("Commit rendered release artefacts")]
        assert "HYPERCI_RELEASE_PREPARED" in commit["env"], (
            "release-commit must restore stamp_paths from the prepared directory"
        )
        assert commit["run"].endswith('"$RELEASE_VERSION"')
        assert commit["env"]["RELEASE_VERSION"] == "${{ inputs.next-version }}"
        # A tag dispatch checks out the tagged commit, so its own CHANGELOG.md
        # would move main backwards (issue #350). --from-tag builds on main's copy.
        assert commit["env"]["HYPERCI_RELEASE_FROM_TAG"] == "${{ inputs.tag != '' }}"
        # release-commit refuses an rc on main, and the refusal files an issue.
        assert "inputs.candidate != 'true'" in str(commit["if"]), (
            "release-commit must skip a release candidate"
        )
        assert commit["continue-on-error"] is True, (
            "bookkeeping after a shipped release must not turn it red"
        )

    def test_release_commit_lands_on_the_branch_that_released(self) -> None:
        """A beta release commits back to beta, never main (issue #417).

        The checkout is ``github.ref`` on a push and on a from-head dispatch,
        so its branch is where the release came from. release-commit defaults
        to main, which put a ``1.4.0-beta.1`` VERSION onto main.
        """
        steps = _load_workflow("_release-tail.yml")["jobs"]["tag-and-release"]["steps"]
        commit = next(
            s for s in steps if s.get("name") == "Commit rendered release artefacts"
        )
        assert commit["env"].get("RELEASE_BRANCH") == "${{ github.ref_name }}"
        assert '--branch "$RELEASE_BRANCH"' in commit["run"]

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_build_stamps_on_from_head_dispatch(self, workflow_name: str) -> None:
        # The from-head build-stamp gap (issue #37 / #27): HEAD's committed tree
        # is stale under the tagger-only model, so a from-head release MUST
        # stamp the resolved next-version before building -- else the published
        # binary introspects itself as the old version. The stamp step must
        # fire on push AND on a from-head dispatch.
        wf = _load_workflow(workflow_name)
        build_steps = wf["jobs"]["build"]["steps"]
        stamp = next(
            s for s in build_steps if s.get("name") == "Stamp predicted version"
        )
        ifc = str(stamp["if"])
        assert "inputs.from-head" in ifc, (
            f"{workflow_name}.build: 'Stamp predicted version' must also run on a "
            "from-head dispatch (issue #37) — else the released binary reports a "
            "stale version."
        )
        assert "github.event_name == 'push'" in ifc, (
            f"{workflow_name}.build: stamp must still run on push."
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_build_stamps_on_tag_dispatch(self, workflow_name: str) -> None:
        # The tagged tree carries the release before it: VERSION and the
        # manifest are committed back after the tag. Skipping the stamp built
        # the tag as the previous version, and #105's guard refused it (#352).
        build_steps = _load_workflow(workflow_name)["jobs"]["build"]["steps"]
        stamp = next(
            s for s in build_steps if s.get("name") == "Stamp predicted version"
        )
        assert "inputs.tag != ''" in str(stamp["if"]), (
            f"{workflow_name}.build: 'Stamp predicted version' must also run on a "
            "tag dispatch (issue #352)."
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_build_stamps_with_the_shared_command(self, workflow_name: str) -> None:
        # One stamper for Build, Container and Tag & Publish (issue #348): an
        # inline sed/echo copy drifts from stamp_manifest and never runs
        # release.stamp_cmd, so a wheel or binary misses the regenerated files.
        steps = _load_workflow(workflow_name)["jobs"]["build"]["steps"]
        names = [s.get("name") for s in steps]
        stamp_at = names.index("Stamp predicted version")
        stamp = steps[stamp_at]
        run = str(stamp["run"])
        assert run == '${{ env.HYPERCI_INSTALL }} stamp-version "$NEXT_VERSION"', (
            f"{workflow_name}.build: stamp must call `hyperi-ci stamp-version`, "
            f"not an inline script. Got: {run!r}"
        )
        assert stamp["env"]["NEXT_VERSION"] == (
            "${{ needs.plan.outputs.next-version }}"
        ), f"{workflow_name}.build: stamp must take the plan's next-version via env"
        assert stamp_at < names.index("Run build"), (
            f"{workflow_name}.build: the stamp must run before the build"
        )
        # HYPERCI_INSTALL is `uvx ...`, so uv has to be on the runner first.
        uv_ready = [
            i
            for i, s in enumerate(steps)
            if "actions/setup-runtime@" in str(s.get("uses", ""))
        ]
        assert uv_ready and uv_ready[0] < stamp_at, (
            f"{workflow_name}.build: stamp-version runs through uvx, so uv must be "
            "installed before it"
        )

    def test_container_stamps_predicted_version_before_the_build(self) -> None:
        # The container job checks out HEAD on its own runner, so the Build job's
        # stamp never reaches the tree the Dockerfile copies (dfe-engine#271).
        tail = _load_workflow("_release-tail.yml")["jobs"]
        steps = tail["container-build"]["steps"]
        names = [s.get("name") for s in steps]
        assert "Stamp predicted version" in names, (
            "_release-tail.container-build: no 'Stamp predicted version' step -- "
            "the image is built from the committed placeholder version."
        )
        assert names.index("Stamp predicted version") < names.index(
            "Build container"
        ), "_release-tail.container-build: the stamp must run before the build."
        stamp = steps[names.index("Stamp predicted version")]
        ifc = str(stamp["if"])
        # The leg job runs only when the plan resolved a container to build.
        assert "ships-container == 'true'" in str(tail["container-build"]["if"])
        assert "inputs.will-publish == 'true'" in ifc, (
            "container stamp must only rewrite the tree on a publish run"
        )
        # The tagged tree carries the release before it, so a tag dispatch
        # stamps the tag's version too (issue #352).
        assert "inputs.tag" not in ifc, (
            "container stamp must also run on a tag dispatch"
        )
        assert "stamp-version" in str(stamp["run"]), (
            "container stamp must use the shared `hyperi-ci stamp-version` command"
        )


ACTIONS_DIR = Path(__file__).parent.parent.parent / ".github" / "actions"


def test_predict_version_forced_step_handles_explicit_version() -> None:
    # The forced step resolves ANY non-auto bump -- patch/minor OR an explicit
    # X.Y.Z (the --version override, issue #37) -- so plan stamps exactly what
    # tag-head later tags. Gating only on patch/minor would leave an explicit
    # version unresolved and the build would fail on an empty next-version.
    path = ACTIONS_DIR / "predict-version" / "action.yml"
    action = yaml.safe_load(path.read_text(encoding="utf-8"))
    forced = next(s for s in action["runs"]["steps"] if s.get("id") == "forced")
    ifc = str(forced["if"])
    assert "bump != 'auto'" in ifc and "bump != ''" in ifc, (
        "forced step must fire for any non-auto/non-empty bump (incl. an "
        "explicit X.Y.Z), not only patch/minor"
    )
    # Body must recognise a bare semver and use it verbatim.
    assert r"[0-9]+\.[0-9]+\.[0-9]+" in str(forced["run"]), (
        "forced step body must match a bare X.Y.Z to use it verbatim"
    )


class TestMainOnlyPublishGate:
    """Branch-mode decision 1 (docs/plans/2026-07-branch-mode) as amended by
    issue #144: a push publishes from main, or from a branch the release
    config declares `prerelease` - which spends no stable version. Every
    other ref validates only. The rule lives HERE, in the gate SSOT - not in
    downstream job `if:` conditions. A `Publish: true` trailer on any other
    branch push is ignored LOUDLY (::warning::), never silently."""

    # The comment landmark that opens the trailer decision. Named once so a
    # reword updates one line rather than four ordering assertions.
    TRAILER_DECISION = "push to a release branch"

    def _gate_step(self) -> dict:
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        return next(s for s in action["runs"]["steps"] if s.get("id") == "gate")

    def test_every_publish_passes_the_classification_gate(self) -> None:
        run = str(self._gate_step()["run"])
        publish = run[run.index("publish() {") : run.index("\n}\n")]
        assert "classification_gate.py" in publish
        assert run.count('echo "will-publish=true"') == 1
        assert 'echo "will-publish=true"' in publish
        assert run.count("\n  publish\n") == 2

    def test_push_publish_requires_a_release_ref(self) -> None:
        step = self._gate_step()
        run = str(step["run"])
        assert step["env"]["GIT_REF"] == "${{ github.ref }}"
        assert '"$GIT_REF" != "refs/heads/main"' in run, (
            "gate must test the ref on push before any trailer match"
        )
        # Ordering: the ref guard must EXIT before the trailer match that can
        # set will-publish=true. Substring presence alone would stay green if
        # a refactor moved the guard after the match.
        guard = run.index('!= "refs/heads/main"')
        trailer = run.index(self.TRAILER_DECISION)
        assert guard < trailer, "ref guard must precede the trailer publish decision"
        # The guard block must exit 0 (validate-only), not fall through.
        assert "exit 0" in run[guard:trailer], (
            "ref guard block must exit before the trailer decision"
        )

    def test_a_declared_prerelease_branch_reaches_the_trailer_decision(self) -> None:
        # issue #144: the whole point. A non-main ref that the release config
        # declares prerelease must fall THROUGH the guard, not exit in it.
        run = str(self._gate_step()["run"])
        guard = run.index('!= "refs/heads/main"')
        trailer = run.index(self.TRAILER_DECISION)
        block = run[guard:trailer]
        assert "prerelease_branch.py" in block, (
            "the ref guard must ask the prerelease-branch helper, not "
            "hard-code the branch set"
        )
        assert '"$prerelease" != "true"' in block, (
            "only a ref that is NOT a declared prerelease branch may exit the "
            "guard as validate-only"
        )

    def test_the_prerelease_helper_ships_beside_the_action(self) -> None:
        # The composite loads it by path on a runner with no hyperi-ci
        # installed, so it must live in the action directory.
        helper = ACTIONS_DIR / "predict-version" / "prerelease_branch.py"
        assert helper.is_file(), f"{helper} must exist for the gate to call"

    def test_ignored_trailer_warns_loudly(self) -> None:
        # No silent skips: a trailer on a non-release branch must emit
        # ::warning::.
        run = str(self._gate_step()["run"])
        guard = run.index('!= "refs/heads/main"')
        assert "::warning::" in run[guard:], (
            "ignored trailer on a non-release ref must warn loudly"
        )

    def test_dispatch_is_resolved_before_the_ref_guard(self) -> None:
        # A dispatch is resolved FIRST, before the ref guard - rehearsal
        # dispatches on fixture branches rely on this.
        run = str(self._gate_step()["run"])
        dispatch = run.index("workflow_dispatch")
        guard = run.index('!= "refs/heads/main"')
        assert dispatch < guard, "dispatch bypass must precede the non-main ref guard"

    def test_bare_dispatch_is_validate_only_not_a_refusal(self) -> None:
        # will-publish=false is what keeps a versionless dispatch off the
        # registry (issue #105), and it leaves an on-demand run that publishes
        # nothing expressible (issue #111) where a refusal did not.
        run = str(self._gate_step()["run"])
        block = run[run.index("workflow_dispatch") : run.index(self.TRAILER_DECISION)]
        assert "will-publish=false" in block, (
            "a bare dispatch must resolve validate-only"
        )
        assert "exit 1" not in block, "a bare dispatch must not fail the run"

    def test_bare_dispatch_warns_loudly(self) -> None:
        # No silent no-ops: someone who meant to release must be told that
        # nothing was published.
        run = str(self._gate_step()["run"])
        block = run[run.index("workflow_dispatch") : run.index(self.TRAILER_DECISION)]
        assert "::warning::" in block, (
            "a validate-only dispatch must say nothing was published"
        )

    def test_validate_only_dispatch_still_runs_the_gates(self) -> None:
        # A verification run that compiles nothing verifies nothing, and a
        # skipped gate reads as a pass (issue #96), so run-checks and run-build
        # must both cover a dispatch that is not publishing.
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        derive = next(s for s in action["runs"]["steps"] if s.get("id") == "derive")
        run = str(derive["run"])
        split = run.index("run_build=false")
        assert '"$event_name" == "workflow_dispatch"' in run[:split], (
            "derive must set run_build for a validate-only dispatch"
        )
        assert '"$event_name" == "workflow_dispatch"' in run[split:], (
            "derive must set run_checks for a validate-only dispatch"
        )

    def test_a_skipped_gate_is_a_notice(self) -> None:
        """A docs-only merge or PR skips by design; a warning there is noise."""
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        derive = next(s for s in action["runs"]["steps"] if s.get("id") == "derive")
        lines = [ln for ln in str(derive["run"]).splitlines() if "did NOT run" in ln]
        assert len(lines) == 2
        assert all("::notice::" in line for line in lines)


class TestReleaseWorthyGate:
    """issue #124: the doctrine runs checks on PR review and RELEASE-WORTHY
    pushes, but the code only ever asked for the `Publish: true` trailer --
    which marks a push that PUBLISHES, a strictly smaller set. An ordinary
    squash merge of a `fix:` to main ran no quality, no test, and went green."""

    def _step(self, step_id: str) -> dict:
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        return next(s for s in action["runs"]["steps"] if s.get("id") == step_id)

    def _derive_halves(self) -> tuple[str, str]:
        """The run_build block and everything after it (the run_checks half)."""
        run = str(self._step("derive")["run"])
        start = run.index('if [[ "$will_publish" == "true" ]]; then')
        split = run.index("run_build=false")
        return run[start:split], run[split:]

    def test_run_checks_covers_a_release_worthy_push(self) -> None:
        _build, checks = self._derive_halves()
        assert '"$release_worthy" == "true"' in checks, (
            "derive must set run_checks for a release-worthy push to main"
        )

    def test_run_build_ignores_release_worthiness(self) -> None:
        # The red line in the doctrine: a commit that ships nothing must
        # still compile nothing. Only run_checks widens.
        build, _checks = self._derive_halves()
        assert "release_worthy" not in build, (
            "run_build must NOT key off release-worthiness -- a non-publishing "
            "commit compiles nothing (CI gate doctrine)"
        )

    def test_the_probe_only_runs_on_a_push_to_main(self) -> None:
        # A PR already runs the checks, and a feature-branch push must keep
        # the chore-skip fast path.
        ifc = str(self._step("worthy")["if"])
        assert "github.event_name == 'push'" in ifc, (
            "the worthiness probe must be gated to push events"
        )
        assert "refs/heads/main" in ifc, "the worthiness probe must be gated to main"

    def test_the_probe_does_not_resolve_its_own_range(self) -> None:
        # origin/main..HEAD is EMPTY right after a push to main (issue #52),
        # so a second range resolver here would validate nothing. One resolver,
        # in commit_range, reached through the shipped helper.
        run = str(self._step("worthy")["run"])
        assert "release_worthy.py" in run, "the probe must call the shipped helper"
        assert "git log" not in run, (
            "the probe must not derive a range in shell -- commit_range owns it"
        )

    @pytest.mark.parametrize("helper", ["release_worthy.py", "touched_files.py"])
    def test_the_probe_ships_with_the_action(self, helper: str) -> None:
        # The composite loads it by path out of its own checkout; a rename
        # would leave the step calling a file that is not there.
        assert helper in str(self._step("worthy")["run"])
        path = ACTIONS_DIR / "predict-version" / helper
        assert path.is_file(), f"{path} is referenced by action.yml but missing"


class TestChangedFilesGate:
    """issue #96: a merge to main skipped its checks on commit type alone.

    The derive step is rendered and run, so the test is the shipped shell.
    """

    def _derive(
        self, tmp_path: Path, *, worthy: str, changed: str, touched: str
    ) -> tuple[dict[str, str], str]:
        if not shutil.which("bash"):
            pytest.skip("rendering the step needs bash")
        step = _composite_step("derive")
        values = {
            "will_publish": "false",
            "event_name": "push",
            "branch_build": "",
            "git_ref": "refs/heads/main",
            "release_worthy": worthy,
            "code_changed": changed,
            "touched": touched,
            "version": "",
        }
        env = _render_env(
            step, {expr: values[name] for expr, name in _DERIVE_INPUTS.items()}
        )
        output = tmp_path / "github-output"
        output.write_text("", encoding="utf-8")
        result = subprocess.run(
            ["bash", "-c", _render(str(step["run"]), {})],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            env={
                **os.environ,
                **env,
                "GITHUB_OUTPUT": str(output),
                "GITHUB_ACTION_PATH": str(ACTIONS_DIR / "predict-version"),
                "GITHUB_WORKSPACE": str(tmp_path),
                "CONFIG_PYTHON": sys.executable,
            },
        )
        assert result.returncode == 0, result.stderr
        written = dict(
            line.partition("=")[::2]
            for line in output.read_text(encoding="utf-8").splitlines()
        )
        return written, result.stdout

    def test_a_chore_that_edits_code_runs_the_checks(self, tmp_path: Path) -> None:
        written, _log = self._derive(
            tmp_path, worthy="false", changed="true", touched="1 changed file(s)"
        )
        assert written["run-checks"] == "true"
        # The red line holds: nothing ships, so nothing compiles.
        assert written["run-build"] == "false"
        assert written["run-arm64-check"] == "false"

    def test_a_docs_only_merge_skips_and_says_which_files(self, tmp_path: Path) -> None:
        touched = "only docs and repo metadata changed: README.md"
        written, log = self._derive(
            tmp_path, worthy="false", changed="false", touched=touched
        )
        assert written["run-checks"] == "false"
        [notice] = [ln for ln in log.splitlines() if "did NOT run" in ln]
        assert notice.startswith("::notice::")
        assert touched in notice


class TestUnreleasedWorkIsSaidOutLoud:
    """A validate-only push to main reported success over a release backlog.

    scalo-rs sat 13 releasable commits and 26 days behind crates.io, a
    security floor bump among them, while every run went green. The gate
    warned about the strictly less consequential case three lines up -- a
    trailer on the wrong branch -- and echoed a plain line for this one.
    """

    # Where the no-trailer half of the gate begins.
    TRAILER_DETECTED = "Release trailer detected"

    def _gate_run(self) -> str:
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        gate = next(s for s in action["runs"]["steps"] if s.get("id") == "gate")
        return str(gate["run"])

    def _validate_only_half(self) -> str:
        run = self._gate_run()
        return run[run.index(self.TRAILER_DETECTED) :]

    def test_the_helper_ships_with_the_action(self) -> None:
        # The composite loads it by path out of its own checkout; a rename
        # would leave the step calling a file that is not there.
        helper = ACTIONS_DIR / "predict-version" / "unreleased.py"
        assert helper.is_file(), f"{helper} is referenced by action.yml but missing"

    def test_the_validate_only_branch_asks_what_is_waiting(self) -> None:
        assert "unreleased.py" in self._validate_only_half(), (
            "a validate-only push to a release branch must report what it left "
            "unreleased, not only that it published nothing"
        )

    def test_a_publishing_run_does_not_ask(self) -> None:
        # A run that IS shipping has nothing waiting by definition, and the
        # question costs two git calls.
        run = self._gate_run()
        assert "unreleased.py" not in run[: run.index(self.TRAILER_DETECTED)], (
            "the unreleased-work question belongs on the no-trailer path only"
        )

    def test_the_helper_annotation_reaches_the_log_uncaptured(self) -> None:
        # The helper prints the whole ::warning:: or ::notice:: line, or
        # nothing (test_unreleased_action.py). Capturing it into a variable and
        # echoing it again is where a level or a text could drift.
        [line] = [
            ln
            for ln in self._validate_only_half().splitlines()
            if "unreleased.py" in ln
        ]
        assert (
            line.strip()
            == '"$CONFIG_PYTHON" "$GITHUB_ACTION_PATH/unreleased.py" || true'
        )

    def test_the_helper_runs_on_the_config_reader(self) -> None:
        # It reads release.unreleased_warn_days, which takes PyYAML.
        env = _composite_step("gate")["env"]
        assert env["CONFIG_PYTHON"] == "${{ steps.reader.outputs.python }}"

    def test_the_gate_does_not_restate_the_releasable_types(self) -> None:
        # release_rules.py is the bump SSoT, and it honours a repo
        # .releaserc.json override that a shell copy never would.
        half = self._validate_only_half()
        for commit_type in ("feat", "perf", "fix:"):
            assert commit_type not in half, (
                f"the gate names '{commit_type}' -- ask release_rules through "
                "the helper instead of copying the type list into shell"
            )


class TestBuildChannelIsNotProxied:
    """The Tier 2 (PGO + BOLT) switch keys off the publish decision itself.

    `publish-target` was a proxy for it until v2.1.4 hollowed that input out
    (it is documented in the same file as 'legacy field, ignored'), leaving
    the workflow contradicting itself."""

    def test_no_workflow_level_channel_in_rust_ci(self) -> None:
        # A workflow-level default would apply to every job and put the proxy
        # back without anyone noticing.
        wf = _load_workflow("rust-ci.yml")
        assert "HYPERCI_CHANNEL" not in wf.get("env", {}), (
            "rust-ci.yml must not set HYPERCI_CHANNEL at workflow level -- the "
            "build step owns it, keyed off will-publish"
        )

    def test_the_build_step_keys_the_channel_off_will_publish(self) -> None:
        wf = _load_workflow("rust-ci.yml")
        build = next(
            s for s in wf["jobs"]["build"]["steps"] if s.get("name") == "Run build"
        )
        channel = str(build.get("env", {}).get("HYPERCI_CHANNEL", ""))
        assert "needs.plan.outputs.will-release" in channel, (
            "the build channel must follow the release decision, not a legacy "
            "publish-target proxy"
        )
        assert "publish-target" not in channel, (
            "publish-target is a legacy no-op -- it must not gate Tier 2"
        )

    def test_the_build_step_carries_version_identity_separately(self) -> None:
        # issue #144: tier and identity are independent, so the build needs
        # both. Deriving identity from HYPERCI_CHANNEL would make a fast
        # prerelease unreachable -- a release branch asks for the release tier.
        wf = _load_workflow("rust-ci.yml")
        build = next(
            s for s in wf["jobs"]["build"]["steps"] if s.get("name") == "Run build"
        )
        prerelease = str(build.get("env", {}).get("HYPERCI_PRERELEASE", ""))
        assert "needs.plan.outputs.prerelease" in prerelease, (
            "the build must read version identity from the plan job's prerelease output"
        )
        assert wf["jobs"]["plan"]["outputs"].get("prerelease"), (
            "the plan job must publish the prerelease output the build reads"
        )

    def test_the_release_tail_declares_no_channel(self) -> None:
        # Dead there: the tail runs only `run container` and `run release`,
        # and HYPERCI_CHANNEL is read in exactly one place -- the Rust BUILD
        # stage, which the tail never runs.
        wf = _load_workflow("_release-tail.yml")
        assert "HYPERCI_CHANNEL" not in wf.get("env", {}), (
            "_release-tail.yml sets HYPERCI_CHANNEL but runs no build stage, "
            "so nothing reads it"
        )


class TestBranchModeThreading:
    """Branch-mode decision 2 (docs/plans/2026-07-branch-mode): an opted-in
    pull_request runs build + container. The opt-in threads consumer ci.yml
    -> <lang>-ci.yml (branch-build input, HYPERCI_BRANCH_BUILD var fallback)
    -> predict-version derive (run-build) -> _release-tail container job.
    Arch breadth stays publish-only. The GA publish gate is untouched."""

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_workflow_call_accepts_branch_build(self, workflow_name: str) -> None:
        wf = _load_workflow(workflow_name)
        on = wf.get("on") or wf.get(True, {})
        wc = on.get("workflow_call", {}).get("inputs", {})
        assert "branch-build" in wc, (
            f"{workflow_name}: workflow_call missing branch-build"
        )
        assert wc["branch-build"].get("default", None) == "", (
            f"{workflow_name}: branch-build must default to '' (opt-in)"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_predict_version_receives_branch_build(self, workflow_name: str) -> None:
        wf = _load_workflow(workflow_name)
        plan = wf["jobs"]["plan"]["steps"]
        predict_step = next(
            s for s in plan if "predict-version" in str(s.get("uses", ""))
        )
        got = str(predict_step.get("with", {}).get("branch-build", ""))
        assert "inputs.branch-build" in got and "HYPERCI_BRANCH_BUILD" in got, (
            f"{workflow_name}.plan: predict-version must receive branch-build "
            "with the HYPERCI_BRANCH_BUILD var fallback"
        )

    def test_composite_derives_run_build_from_branch_build(self) -> None:
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert "branch-build" in action.get("inputs", {}), (
            "predict-version composite missing the branch-build input"
        )
        derive = next(s for s in action["runs"]["steps"] if s.get("id") == "derive")
        run = str(derive["run"])
        # Polarity: a PR that changed code AND branch_build=true -> run_build=true.
        assert '"$event_name" == "pull_request" && "${code_changed:-true}"' in run
        assert '"$code_pr" == "true" && "$branch_build" == "true"' in run, (
            "derive must set run_build for opted-in pull_request events"
        )

    def test_go_matrix_arch_breadth_keys_off_will_publish(self) -> None:
        # Go still pays arm64 only on a shipping run. Rust moved to run-build
        # in issue #249 (see TestArm64Parity); Go did not, so the original
        # guard stays here rather than being deleted with it.
        wf = _load_workflow("go-ci.yml")
        plan = wf["jobs"]["plan"]["steps"]
        matrix = next(s for s in plan if s.get("id") == "matrix")
        run = str(matrix["run"]) + str(matrix.get("env", {}))
        assert "steps.predict.outputs.will-release" in run, (
            "go-ci.yml: matrix arch breadth must key off will-release"
        )
        assert "steps.predict.outputs.run-build" not in run, (
            "go-ci.yml: matrix must NOT key off run-build (PR builds would go "
            "multi-arch)"
        )

    def test_release_tail_container_accepts_pull_request(self) -> None:
        wf = _load_workflow("_release-tail.yml")
        ifc = str(wf["jobs"]["container-plan"]["if"])
        assert "github.event_name == 'pull_request'" in ifc, (
            "_release-tail container-plan job must accept pull_request events "
            "(branch-mode dev builds)"
        )
        assert "fork != true" in ifc, (
            "_release-tail container-plan job must keep the fork guard"
        )
        # The legs and the merge need the plan, so the fork guard reaches them too.
        assert "container-plan" in wf["jobs"]["container-build"]["needs"]
        assert "needs.container-plan.result == 'success'" in str(
            wf["jobs"]["container"]["if"]
        )

    def test_release_tail_publish_still_gated_on_will_publish(self) -> None:
        # The GA publish gate is untouched by branch-mode: tag-and-release
        # fires ONLY on will-publish, never for a PR dev build.
        wf = _load_workflow("_release-tail.yml")
        ifc = str(wf["jobs"]["tag-and-release"]["if"])
        assert "inputs.will-publish == 'true'" in ifc, (
            "tag-and-release must stay gated on will-publish"
        )


_GH_EXPRESSION = re.compile(r"\$\{\{.*?\}\}")

#: How the plan's seed step and the tail's first-release step both find a
#: stable tag. They must agree, or the two pick different first versions.
_STABLE_TAG_GREP = "grep -E '^v[0-9]+\\.[0-9]+\\.[0-9]+$'"

# The derive step's inputs, by the expression each is assigned from. Named
# here so a reworded expression fails the render rather than silently leaving
# a literal `${{ ... }}` in the script under test.
_DERIVE_INPUTS = {
    "${{ steps.gate.outputs.will-publish }}": "will_publish",
    "${{ github.event_name }}": "event_name",
    "${{ inputs.branch-build }}": "branch_build",
    "${{ github.ref }}": "git_ref",
    "${{ steps.worthy.outputs.release-worthy }}": "release_worthy",
    "${{ steps.worthy.outputs.code-changed }}": "code_changed",
    "${{ steps.worthy.outputs.touched }}": "touched",
    "${{ steps.rc.outputs.version || steps.predict.outputs.version || steps.firstparent.outputs.version || steps.forkforced.outputs.version || steps.forced.outputs.version || steps.tagged.outputs.version }}": "version",
}

_MATRIX_INPUTS = {
    "${{ steps.predict.outputs.run-build }}": "run-build",
    "${{ steps.predict.outputs.run-arm64-check }}": "run-arm64-check",
}


def _composite_step(step_id: str) -> dict:
    path = ACTIONS_DIR / "predict-version" / "action.yml"
    action = yaml.safe_load(path.read_text(encoding="utf-8"))
    return next(s for s in action["runs"]["steps"] if s.get("id") == step_id)


def _run_step(script: str, *, cwd: Path, env: dict[str, str]) -> dict[str, str]:
    """Run a rendered step and return what it wrote to GITHUB_OUTPUT."""
    output = cwd / "github-output"
    output.write_text("", encoding="utf-8")
    result = subprocess.run(
        ["bash", "-c", script],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env={**os.environ, **env, "GITHUB_OUTPUT": str(output)},
    )
    assert result.returncode == 0, (
        f"rendered step exited {result.returncode}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    written: dict[str, str] = {}
    for line in output.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        written[key] = value
    return written


def _render(script: str, substitutions: dict[str, str], *, leftover: str = "") -> str:
    """Substitute GitHub expressions out of a step body."""
    for expression, value in substitutions.items():
        assert expression in script, f"expression gone from the step: {expression}"
        script = script.replace(expression, value)
    if leftover:
        script = _GH_EXPRESSION.sub(leftover, script)
    assert "${{" not in script, (
        f"an unrendered GitHub expression is left in the script under test:\n{script}"
    )
    return script


def _render_env(
    step: dict, substitutions: dict[str, str], *, leftover: str = ""
) -> dict[str, str]:
    """Substitute GitHub expressions out of a step's env, as the runner does."""
    env = {key: str(value) for key, value in (step.get("env") or {}).items()}
    for expression in substitutions:
        assert any(expression in value for value in env.values()), (
            f"expression gone from the step's env: {expression}"
        )
    rendered: dict[str, str] = {}
    for key, value in env.items():
        for expression, replacement in substitutions.items():
            value = value.replace(expression, replacement)
        if leftover:
            value = _GH_EXPRESSION.sub(leftover, value)
        rendered[key] = value
    return rendered


_RUN_UNLESS_A_NEED_FAILED = (
    "always() && !cancelled() && !contains(needs.*.result, 'failure') && "
)

# Plan outputs derived from predict-version's gates: run-build split into the
# plain and the phased (PGO + BOLT) build, and the arm64 parity leg on its own.
_RUN_BUILD_SPLIT = {
    "run-plain-build": "run-build",
    "run-phased-build": "run-build",
    "run-arm64-parity": "run-arm64-check",
}


def _gate_outputs(expression: str) -> set[str]:
    """The plan outputs whose ``'true'`` makes a job's ``if:`` fire.

    Parsing rather than matching substrings: a clause this cannot read fails
    the test, so a gate rewritten into a shape the model does not cover can
    never pass by looking familiar.
    """
    names = set()
    # A job behind both build paths runs unless one failed, then reads its gates.
    expression = str(expression).removeprefix(_RUN_UNLESS_A_NEED_FAILED)
    # The release stops on a need that timed out too.
    expression = expression.removeprefix("!contains(needs.*.result, 'cancelled') && ")
    for clause in expression.split("||"):
        match = re.fullmatch(
            r"needs\.plan\.outputs\.([a-z0-9-]+) == 'true'", clause.strip()
        )
        assert match, f"gate clause not in the `outputs.X == 'true'` shape: {clause!r}"
        names.add(match.group(1))
    return names


class TestArm64Parity:
    """issue #249: arm64 compiled only on a run that was already publishing.

    So an arm64-only defect first executed during the release meant to ship it,
    and the fix could not be exercised except by publishing again. A BOLT
    refusal over Cortex-A53 veneers reached dfe-receiver exactly that way.

    The tests below RENDER the shipped shell and run it, rather than asserting
    on substrings, because the question is what the matrix actually contains.
    """

    # will-publish, event, ref, release-worthy -- the four cases, in the terms
    # the derive step reads them.
    CASES = {
        "publish run": ("true", "push", "refs/heads/main", "true"),
        "validate-only dispatch": ("false", "workflow_dispatch", "refs/heads/main", ""),
        "release-worthy merge to main": ("false", "push", "refs/heads/main", "true"),
        "non-bumping merge to main": ("false", "push", "refs/heads/main", "false"),
    }

    @staticmethod
    def _rust_project(tmp_path: Path) -> Path:
        root = tmp_path / "repo"
        root.mkdir()
        (root / "Cargo.toml").write_text(
            '[package]\nname = "thing"\nversion = "0.1.0"\n', encoding="utf-8"
        )
        return root

    def _derive(self, case: str, tmp_path: Path) -> dict[str, str]:
        """Run the composite's derive step for one case."""
        if not shutil.which("bash"):
            pytest.skip("rendering the step needs bash")
        will_publish, event, ref, worthy = self.CASES[case]
        step = _composite_step("derive")
        step_env = _render_env(
            step,
            {
                expression: {
                    "will_publish": will_publish,
                    "event_name": event,
                    "branch_build": "",
                    "git_ref": ref,
                    "release_worthy": worthy,
                    "code_changed": "",
                    "touched": "",
                    "version": "1.2.3",
                }[name]
                for expression, name in _DERIVE_INPUTS.items()
            },
        )
        script = _render(str(step["run"]), {})
        root = self._rust_project(tmp_path)
        return _run_step(
            script,
            cwd=root,
            env={
                **step_env,
                "GITHUB_ACTION_PATH": str(ACTIONS_DIR / "predict-version"),
                "GITHUB_WORKSPACE": str(root),
                # What the reader step hands on; test_predict_version_steps
                # runs the real reader.
                "CONFIG_PYTHON": sys.executable,
            },
        )

    def _matrix(
        self, gates: dict[str, str], tmp_path: Path, rust_targets: str = ""
    ) -> list[str]:
        """Run rust-ci.yml's matrix step and return the os_arch legs it emits."""
        plan = _load_workflow("rust-ci.yml")["jobs"]["plan"]["steps"]
        step = next(s for s in plan if s.get("id") == "matrix")
        assert step["env"]["RUST_TARGETS"] == (
            "${{ steps.predict.outputs.rust-targets }}"
        ), "the matrix must take its targets from the composite's output"
        step_env = _render_env(
            step,
            {expression: gates[name] for expression, name in _MATRIX_INPUTS.items()},
            leftover="a-runner",
        )
        script = _render(str(step["run"]), {})
        root = tmp_path / "matrix"
        root.mkdir()
        written = _run_step(
            script, cwd=root, env={**step_env, "RUST_TARGETS": rust_targets}
        )
        return [leg["os_arch"] for leg in json.loads(written["matrix"])["include"]]

    @pytest.mark.parametrize(
        "rust_targets,expected",
        [
            ("", ["linux-amd64", "linux-arm64"]),
            ("x86_64-unknown-linux-gnu", ["linux-amd64"]),
            ("aarch64-unknown-linux-gnu", ["linux-arm64"]),
            (
                "x86_64-unknown-linux-gnu aarch64-unknown-linux-gnu",
                ["linux-amd64", "linux-arm64"],
            ),
            # A list naming neither still builds amd64 rather than nothing.
            ("riscv64gc-unknown-linux-gnu", ["linux-amd64"]),
        ],
    )
    def test_a_release_builds_the_listed_targets(
        self, rust_targets: str, expected: list[str], tmp_path: Path
    ) -> None:
        # issue #127: a project whose release build does not fit the arm64
        # runner lists amd64 alone and still releases.
        gates = {"run-build": "true", "run-arm64-check": "false"}
        assert self._matrix(gates, tmp_path, rust_targets) == expected

    def test_no_plan_step_reads_the_config_with_yq(self) -> None:
        # The ARC vanilla image has no yq, and `|| true` read its absence as
        # "every target" (issue #291).
        for name in LANGUAGE_WORKFLOWS:
            for step in _load_workflow(name)["jobs"]["plan"]["steps"]:
                assert "yq " not in str(step.get("run", "")), (
                    f"{name}.plan: a step reads config with yq"
                )

    def _build_runs(self, gates: dict[str, str]) -> bool:
        jobs = _load_workflow("rust-ci.yml")["jobs"]
        firing = {
            _RUN_BUILD_SPLIT.get(name, name)
            for job in ("build", "build-pgo-profile")
            for name in _gate_outputs(jobs[job]["if"])
        }
        return any(gates.get(name) == "true" for name in firing)

    @pytest.mark.parametrize(
        "case,expected",
        [
            ("publish run", ["linux-amd64", "linux-arm64"]),
            ("validate-only dispatch", ["linux-amd64", "linux-arm64"]),
            ("release-worthy merge to main", ["linux-arm64"]),
        ],
    )
    def test_the_matrix_a_case_actually_builds(
        self, case: str, expected: list[str], tmp_path: Path
    ) -> None:
        gates = self._derive(case, tmp_path)
        assert self._build_runs(gates), f"{case}: the Build job did not fire"
        assert self._matrix(gates, tmp_path) == expected, (
            f"{case}: wrong arches for gates {gates}"
        )

    def test_a_non_bumping_merge_runs_no_build_at_all(self, tmp_path: Path) -> None:
        # The doctrine's red line: a commit that ships nothing compiles
        # nothing. Widening run-build here is what this change must NOT do.
        gates = self._derive("non-bumping merge to main", tmp_path)
        assert gates["run-build"] == "false"
        assert gates["run-arm64-check"] == "false"
        assert not self._build_runs(gates), (
            "a non-bumping merge to main reached the Build job -- that is the "
            "gate doctrine's red line, not a widening"
        )

    def test_run_build_still_ignores_release_worthiness(self, tmp_path: Path) -> None:
        # The parity build must arrive through run-arm64-check alone. If
        # run-build itself widened, the merge would build every arch and run
        # the release tail behind it.
        gates = self._derive("release-worthy merge to main", tmp_path)
        assert gates["run-build"] == "false", (
            "run-build widened to cover a release-worthy merge -- that builds "
            "amd64 and the container too, which this change does not buy"
        )
        assert gates["run-arm64-check"] == "true"

    def test_a_dispatch_owes_no_parity_check(self, tmp_path: Path) -> None:
        # run-build already covers a dispatch, so the parity signal stays off
        # and the matrix comes from run-build alone.
        gates = self._derive("validate-only dispatch", tmp_path)
        assert gates["run-build"] == "true"
        assert gates["run-arm64-check"] == "false"

    def test_the_helper_ships_with_the_action(self) -> None:
        # The composite loads it by path out of its own checkout; a rename
        # would leave the step calling a file that is not there.
        helper = ACTIONS_DIR / "predict-version" / "arm64_check.py"
        assert helper.is_file(), f"{helper} is referenced by action.yml but missing"

    def test_the_composite_publishes_the_output(self) -> None:
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        value = str(action["outputs"]["run-arm64-check"]["value"])
        assert "steps.derive.outputs.run-arm64-check" in value

    def test_only_rust_widens_its_build_gate(self) -> None:
        # python/ts/go have no arm64 leg to run, so the parity signal must not
        # reach their build gates -- it would build everything they have.
        assert "run-arm64-parity" in str(
            _load_workflow("rust-ci.yml")["jobs"]["build"]["if"]
        )
        for name in ("python-ci.yml", "go-ci.yml", "ts-ci.yml", "ci.yml"):
            condition = str(_load_workflow(name)["jobs"]["build"].get("if", ""))
            assert "run-arm64" not in condition, (
                f"{name}: build gate reads run-arm64-check, which only rust-ci.yml "
                "has a matrix leg for"
            )

    def test_a_release_push_never_starts_both_build_paths(self) -> None:
        # predict-version sets run-arm64-check on a release push too, so the
        # plain build must key off the parity-only output, or a GA release
        # runs both paths and uploads build-dist-<arch> twice.
        wf = _load_workflow("rust-ci.yml")
        plain = _gate_outputs(wf["jobs"]["build"]["if"])
        assert plain == {"run-plain-build", "run-arm64-parity"}
        parity = wf["jobs"]["plan"]["outputs"]["run-arm64-parity"]
        assert "steps.predict.outputs.run-build != 'true'" in parity

    def test_a_release_with_no_pgo_builds_plain(self) -> None:
        # A crate (#1038) or a repo with no PGO workload (#1050) releases on one
        # plain leg per arch, not PGO and BOLT jobs that each build plain.
        outputs = _load_workflow("rust-ci.yml")["jobs"]["plan"]["outputs"]
        skip = "steps.predict.outputs.plain-release != 'true'"
        assert outputs["run-phased-build"].rstrip(" }").endswith(f"&& {skip}")
        assert f"&& {skip})" in outputs["run-plain-build"]
        action = yaml.safe_load(
            (ACTIONS_DIR / "predict-version" / "action.yml").read_text(encoding="utf-8")
        )
        assert action["outputs"]["plain-release"]["value"] == (
            "${{ steps.shape.outputs.plain-release }}"
        )
        assert (ACTIONS_DIR / "predict-version" / "crate_shape.py").is_file()

    def test_a_validate_only_phased_build_does_not_read_as_shipping(self) -> None:
        # A literal HYPERCI_CHANNEL would make every phased run a ship signal
        # and refuse bolt-optimize-args on an optimize-tier dispatch.
        jobs = _load_workflow("rust-ci.yml")["jobs"]
        for name in ("build-pgo-profile", "build-pgo-optimize", "build-bolt"):
            step = next(s for s in jobs[name]["steps"] if s.get("name") == "Run build")
            assert "will-release == 'true'" in step["env"]["HYPERCI_CHANNEL"], name

    def test_the_release_tail_skips_a_parity_build(self) -> None:
        # The tail used to be reached exactly when Build ran. A parity build
        # ships nothing, so a container build behind it is cost with no
        # deliverable.
        job = _load_workflow("rust-ci.yml")["jobs"]["release-tail"]
        assert _gate_outputs(job["if"]) == {"run-build"}, (
            "rust-ci.yml release-tail must gate on run-build alone, else the "
            "arm64-parity build drags a container build behind it"
        )


class TestBuildxCgroupParent:
    """issue #284: the buildx builder goes under the runner pod's job cgroup.

    The probe step runs the PUBLISHED CLI, which consumers get only on a
    release while they take this workflow from @main at once. Every test here
    that mentions an older CLI pins the fallback that keeps them green.
    """

    _PARENT = "vars.HYPERCI_BUILDX_CGROUP_PARENT || steps.cgroup.outputs.cgroup-parent"

    def _steps(self) -> list[dict]:
        return _load_workflow("_release-tail.yml")["jobs"]["container-build"]["steps"]

    def _index(self, pred) -> int:
        return next(i for i, s in enumerate(self._steps()) if pred(s))

    def _probe_step(self) -> dict:
        return next(s for s in self._steps() if s.get("id") == "cgroup")

    def _buildx_step(self) -> dict:
        steps = self._steps()
        return next(s for s in steps if "setup-buildx-action" in str(s.get("uses", "")))

    def test_the_probe_runs_after_docker_hub_login_and_before_buildx(self) -> None:
        # After the login, so its buildkit pull is authenticated.
        hub = self._index(lambda s: s.get("name", "").startswith("Docker Hub login"))
        probe = self._index(lambda s: s.get("id") == "cgroup")
        buildx = self._index(lambda s: "setup-buildx-action" in str(s.get("uses", "")))
        assert hub < probe < buildx

    def test_the_probe_is_gated_like_every_docker_step(self) -> None:
        # The whole leg job is gated on the plan, so a library starts no leg.
        job = _load_workflow("_release-tail.yml")["jobs"]["container-build"]
        assert "needs.container-plan.outputs.ships-container == 'true'" in str(
            job["if"]
        )

    def test_the_variable_skips_the_probe(self) -> None:
        cond = str(self._probe_step().get("if", ""))
        assert "vars.HYPERCI_BUILDX_CGROUP_PARENT == ''" in cond

    def test_the_probe_runs_the_published_cli_s_container_stage(self) -> None:
        # `run container` exists in every published release, so no consumer
        # can hit "No such command" before this CLI ships.
        assert self._probe_step()["run"].split() == [
            "${{",
            "env.HYPERCI_INSTALL",
            "}}",
            "run",
            "container",
        ]

    def test_an_older_cli_only_resolves(self) -> None:
        # A release without the probe ignores HYPERCI_CONTAINER_CGROUP_PROBE.
        # Resolve-only keeps it from building the image here instead.
        env = self._probe_step().get("env", {})
        assert env.get("HYPERCI_CONTAINER_CGROUP_PROBE") == "1"
        assert env.get("HYPERCI_CONTAINER_RESOLVE_ONLY") == "1"

    def test_a_failed_probe_never_fails_the_job(self) -> None:
        assert self._probe_step().get("continue-on-error") is True

    def test_driver_opts_fall_back_to_today_when_there_is_no_parent(self) -> None:
        # Variable unset and the probe output empty (older CLI, failed probe,
        # GitHub-hosted runner) => no driver-opts, buildx's own default.
        opts = str(self._buildx_step().get("with", {}).get("driver-opts", ""))
        assert opts == (
            f"${{{{ ({self._PARENT}) && "
            f"format('cgroup-parent={{0}}', {self._PARENT}) || '' }}}}"
        )

    def test_the_variable_beats_the_probe(self) -> None:
        opts = str(self._buildx_step().get("with", {}).get("driver-opts", ""))
        assert opts.index("vars.HYPERCI_BUILDX_CGROUP_PARENT") < opts.index(
            "steps.cgroup.outputs.cgroup-parent"
        )


SKIP_OPTIMIZE_ENV = "${{ inputs.skip-optimize || vars.HYPERCI_SKIP_OPTIMIZE }}"


class TestSkipOptimizeThreading:
    """issue #132: the skip-optimize switch reaches the build stage in every
    language workflow, so a consumer writes the same input whatever it builds."""

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_workflow_call_accepts_skip_optimize(self, workflow_name: str) -> None:
        wf = _load_workflow(workflow_name)
        on = wf.get("on") or wf.get(True, {})
        spec = on.get("workflow_call", {}).get("inputs", {}).get("skip-optimize")
        assert spec is not None, f"{workflow_name}: workflow_call missing skip-optimize"
        # A string input is "" when unset, so `inputs.x || vars.X` falls
        # through to the variable; a boolean false would not.
        assert spec.get("type") == "string"
        assert spec.get("default") == "", (
            f"{workflow_name}: skip-optimize must default to '' -- optimisation "
            "stays ON unless a run asks otherwise"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_env_carries_skip_optimize_to_every_stage(self, workflow_name: str) -> None:
        # Workflow-level env: the build stage reads it through
        # hyperi_ci.common.skip_optimize and a later stage inherits it.
        wf = _load_workflow(workflow_name)
        assert wf.get("env", {}).get("HYPERCI_SKIP_OPTIMIZE") == SKIP_OPTIMIZE_ENV, (
            f"{workflow_name}: HYPERCI_SKIP_OPTIMIZE must be exactly {SKIP_OPTIMIZE_ENV}"
        )

    def test_release_tail_reads_the_variable_too(self) -> None:
        # The callers pass the raw input, so a repo-variable skip reaches the
        # tail only through its own env. Without it the image label and the
        # release notes call an unoptimised binary optimised.
        wf = _load_workflow("_release-tail.yml")
        assert wf.get("env", {}).get("HYPERCI_SKIP_OPTIMIZE") == SKIP_OPTIMIZE_ENV, (
            f"_release-tail.yml: HYPERCI_SKIP_OPTIMIZE must be exactly "
            f"{SKIP_OPTIMIZE_ENV}"
        )


RELEASE_UNOPTIMIZED_ENV = "${{ inputs.release-unoptimized }}"


class TestReleaseUnoptimizedThreading:
    """issue #158: releasing a skipped-optimisation build is its own per-run
    consent, threaded through every language workflow like skip-optimize."""

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_accepts_the_input(self, workflow_name: str) -> None:
        wf = _load_workflow(workflow_name)
        on = wf.get("on") or wf.get(True, {})
        spec = on["workflow_call"]["inputs"].get("release-unoptimized")
        assert spec is not None, (
            f"{workflow_name}: workflow_call missing release-unoptimized"
        )
        assert spec.get("type") == "string"
        assert spec.get("default") == "", "consent must be off unless a run asks"
        assert spec.get("required") is not True

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_env_reads_the_input_and_no_variable(self, workflow_name: str) -> None:
        # A repo variable would make the consent permanent, which is the
        # implicit release this switch exists to prevent.
        wf = _load_workflow(workflow_name)
        value = wf.get("env", {}).get("HYPERCI_RELEASE_UNOPTIMIZED")
        assert value == RELEASE_UNOPTIMIZED_ENV, (
            f"{workflow_name}: HYPERCI_RELEASE_UNOPTIMIZED must be exactly "
            f"{RELEASE_UNOPTIMIZED_ENV}"
        )


class TestJobTimeouts:
    """issue #262: a hung job stops at its own limit, not GitHub's 360 minutes."""

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    @pytest.mark.parametrize("job", ["quality", "build"])
    def test_language_jobs_carry_a_limit(self, workflow_name: str, job: str) -> None:
        minutes = _load_workflow(workflow_name)["jobs"][job].get("timeout-minutes")
        # A caller can raise Build's limit, so there the fallback is the limit.
        if isinstance(minutes, str):
            fallback = re.fullmatch(
                r"\$\{\{ inputs\.build-timeout-minutes \|\| (\d+) \}\}", minutes
            )
            minutes = int(fallback.group(1)) if fallback else None
        assert isinstance(minutes, int) and 0 < minutes < 360, (
            f"{workflow_name}: {job} needs a timeout-minutes below GitHub's 360"
        )

    @pytest.mark.parametrize("job", ["container", "tag-and-release"])
    def test_release_tail_jobs_carry_a_limit(self, job: str) -> None:
        # The limit goes on the tail's own jobs: a `uses:` caller job cannot take one.
        tail_jobs = _load_workflow("_release-tail.yml")["jobs"]
        minutes = tail_jobs[job].get("timeout-minutes")
        assert isinstance(minutes, int) and 0 < minutes < 360, (
            f"_release-tail.yml: {job} needs a timeout-minutes below GitHub's 360"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_the_release_tail_call_carries_none(self, workflow_name: str) -> None:
        jobs = _load_workflow(workflow_name)["jobs"]
        tail = next(
            j for j in jobs.values() if "_release-tail.yml" in str(j.get("uses", ""))
        )
        assert "timeout-minutes" not in tail


OPTIMIZE_TIER_ENV = "${{ inputs.optimize-tier }}"


class TestOptimizeTierThreading:
    """issue #257: a dispatch asks for the release optimisation tier on a run
    that publishes nothing, threaded through every language workflow and the
    tail like release-unoptimized."""

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_accepts_the_input(self, workflow_name: str) -> None:
        wf = _load_workflow(workflow_name)
        on = wf.get("on") or wf.get(True, {})
        spec = on["workflow_call"]["inputs"].get("optimize-tier")
        assert spec is not None, f"{workflow_name}: workflow_call missing optimize-tier"
        assert spec.get("type") == "string"
        assert spec.get("default") == "", "the tier must follow the run unless asked"
        assert spec.get("required") is not True

    @pytest.mark.parametrize(
        "workflow_name", [*LANGUAGE_WORKFLOWS, "_release-tail.yml"]
    )
    def test_env_reads_the_input_and_no_variable(self, workflow_name: str) -> None:
        # A repo variable would put PGO and BOLT on every run of the repo,
        # 52 minutes of arm64 build a time (issue #257).
        wf = _load_workflow(workflow_name)
        value = wf.get("env", {}).get("HYPERCI_OPTIMIZE_TIER")
        assert value == OPTIMIZE_TIER_ENV, (
            f"{workflow_name}: HYPERCI_OPTIMIZE_TIER must be exactly {OPTIMIZE_TIER_ENV}"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_the_tail_is_told(self, workflow_name: str) -> None:
        # The tail's image label and release notes read skip_optimize, which
        # the tier overrides, so the tail needs the same ask the build saw.
        jobs = _load_workflow(workflow_name)["jobs"]
        tail = next(
            j for j in jobs.values() if "_release-tail.yml" in str(j.get("uses", ""))
        )
        assert tail.get("with", {}).get("optimize-tier") == OPTIMIZE_TIER_ENV, (
            f"{workflow_name}: _release-tail call must forward optimize-tier"
        )
        tail_inputs = _load_workflow("_release-tail.yml")
        on = tail_inputs.get("on") or tail_inputs.get(True, {})
        assert "optimize-tier" in on["workflow_call"]["inputs"]


BOLT_ARGS_ENV = "${{ inputs.bolt-optimize-args }}"


class TestBoltOptimizeArgsThreading:
    """issue #262: a validate-only dispatch overrides the BOLT optimise flags,
    so a flag bisect is one dispatch per attempt. Rust only: no other language
    runs BOLT, and the build stage alone reads the value."""

    def test_rust_accepts_the_input(self) -> None:
        wf = _load_workflow("rust-ci.yml")
        on = wf.get("on") or wf.get(True, {})
        spec = on["workflow_call"]["inputs"].get("bolt-optimize-args")
        assert spec is not None, "rust-ci.yml: workflow_call missing bolt-optimize-args"
        assert spec.get("type") == "string"
        assert spec.get("default") == "", "unset must mean the reviewed defaults"
        assert spec.get("required") is not True

    def test_only_the_build_step_reads_it_through_env(self) -> None:
        # Through env so a dispatch value never becomes shell; never a repo
        # variable, which would put unreviewed flags on every run.
        wf = _load_workflow("rust-ci.yml")
        assert "HYPERCI_BOLT_OPTIMIZE_ARGS" not in wf.get("env", {})
        build_jobs = ("build", "build-pgo-profile", "build-pgo-optimize", "build-bolt")
        for job in build_jobs:
            steps = wf["jobs"][job]["steps"]
            run_build = next(s for s in steps if s.get("name") == "Run build")
            assert run_build["env"]["HYPERCI_BOLT_OPTIMIZE_ARGS"] == BOLT_ARGS_ENV
            for step in steps:
                assert "bolt-optimize-args" not in str(step.get("run", "")), step.get(
                    "name"
                )
        text = (WORKFLOW_DIR / "rust-ci.yml").read_text(encoding="utf-8")
        assert text.count("inputs.bolt-optimize-args") == len(build_jobs)

    @pytest.mark.parametrize(
        "workflow_name",
        ["python-ci.yml", "ts-ci.yml", "go-ci.yml", "_release-tail.yml"],
    )
    def test_no_other_workflow_carries_it(self, workflow_name: str) -> None:
        text = (WORKFLOW_DIR / workflow_name).read_text(encoding="utf-8")
        assert "bolt-optimize-args" not in text
        assert "HYPERCI_BOLT_OPTIMIZE_ARGS" not in text


class TestFirstReleaseAndOrphanGuards:
    """issue #37 follow-up: tag-less repos declare their starting version
    via VERSION (shipped verbatim); orphaned-tag repos fail loud at plan
    time instead of predicting a taken/regressed version."""

    def _predict_step(self) -> dict:
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        return next(s for s in action["runs"]["steps"] if s.get("id") == "predict")

    def test_predict_fails_loud_on_orphaned_tags(self) -> None:
        # v* tags in refs but none reachable from HEAD = a past history
        # rewrite (the #37 damage signature). Must fail at plan time with
        # actionable guidance, not predict 1.0.0 and die later on the
        # tag collision.
        run = str(self._predict_step()["run"])
        assert "--merged HEAD" in run, (
            "predict step must check tag reachability (--merged HEAD)"
        )
        # Polarity: tags exist AND none reachable -> error out.
        assert '-n "$tags_all" && -z "$tags_reachable"' in run, (
            "orphan guard polarity: fire when tags exist but none reachable"
        )
        assert "recover-tags.py" in run and "release --version" in run, (
            "orphan-guard error must name the escape hatches"
        )

    def test_predict_first_release_uses_the_declared_version(self) -> None:
        # Tag-less repo: the starting version comes from the project's own
        # manifest via seed_version.py, never from the committed VERSION file
        # (issue #85 -- that file is an artefact, frozen in every repo).
        run = str(self._predict_step()["run"])
        # Polarity: only on a repo with no stable tag, which a candidate's
        # X.Y.Z-rc.N tag is not.
        assert '-z "$tags_stable"' in run, (
            "seed override must fire only on a repo with no stable tag"
        )
        assert _STABLE_TAG_GREP in run
        assert "seed_version.py" in run, (
            "starting version must come from the shared seed resolver"
        )
        assert "-f VERSION" not in run, (
            "predict must not read the VERSION file as an input (issue #85)"
        )

    def test_seed_resolver_ships_with_the_action(self) -> None:
        # The composite loads it by path out of its own checkout; a rename
        # would leave the step calling a file that is not there.
        path = (
            Path(__file__).resolve().parents[2]
            / ".github/actions/predict-version/seed_version.py"
        )
        assert path.is_file(), f"{path} is referenced by action.yml but missing"

    def test_predict_early_collision_guard(self) -> None:
        # Plan-time twin of the _release-tail off-HEAD guard: a predicted
        # version whose tag already exists off-HEAD fails before the build.
        run = str(self._predict_step()["run"])
        assert "refs/tags/v${version}^{commit}" in run, (
            "predict step must check the predicted tag for an off-HEAD collision"
        )

    def test_predict_guard_ordering(self) -> None:
        # The guards and the VERSION override must all run BEFORE the
        # version is emitted to GITHUB_OUTPUT -- substring presence alone
        # would stay green if a refactor moved a guard after the emit,
        # silently disarming it.
        run = str(self._predict_step()["run"])
        emit = run.index('echo "version=$version"')
        assert run.index("--merged HEAD") < emit, (
            "orphan guard must run before the version is emitted"
        )
        assert run.index("seed_version.py") < emit, (
            "seed override must apply before the version is emitted"
        )
        assert run.index("refs/tags/v${version}^{commit}") < emit, (
            "collision guard must run before the version is emitted"
        )
        # The override rewrites $version, so the collision guard must
        # check the FINAL value: override strictly before collision guard.
        assert run.index("seed_version.py") < run.index(
            "refs/tags/v${version}^{commit}"
        ), "collision guard must check the post-override version"

    def test_release_tail_first_release_uses_tag_head(self) -> None:
        # On a tag-less repo the real semantic-release run would tag its
        # own 1.0.0 default, diverging from the plan's resolved starting
        # version. The tail must materialise the plan's next-version via
        # tag-head instead -- one version oracle.
        wf = _load_workflow("_release-tail.yml")
        steps = wf["jobs"]["tag-and-release"]["steps"]
        sr = next(s for s in steps if s.get("name") == "Tag (semantic-release)")
        run = str(sr["run"])
        # Polarity: the -z (tag-less) branch runs tag-head; the else
        # branch runs semantic-release. Substring presence alone would
        # stay green with the branches swapped or the predicate inverted.
        assert f"if [ -z \"$(git tag --list 'v[0-9]*' | {_STABLE_TAG_GREP}" in run, (
            "Tag step must branch on the no-stable-tag (-z) predicate the plan uses"
        )
        idx_if = run.index("if [ -z ")
        idx_tag_head = run.index('tag-head --bump "$RELEASE_VERSION"')
        assert sr["env"]["RELEASE_VERSION"] == "${{ inputs.next-version }}"
        idx_else = run.index("else")
        assert "npx" not in run, "npx loads a checkout's node_modules/.bin and .npmrc"
        idx_sr = run.index("semantic-release", idx_else)
        assert idx_if < idx_tag_head < idx_else < idx_sr, (
            "tag-less branch must be tag-head; the else branch must be "
            "the real semantic-release run"
        )
        # tag-head renders nothing, so the first release's notes come from the
        # script setup-semantic-release puts beside the locked plugins.
        idx_notes = run.index('first-release-notes "$RELEASE_VERSION"')
        assert idx_tag_head < idx_notes < idx_else
        setup = (ACTIONS_DIR / "setup-semantic-release" / "action.yml").read_text(
            encoding="utf-8"
        )
        assert (
            'cp "$GITHUB_ACTION_PATH/first-release-notes.mjs" semantic-release/'
            in setup
        )
        # tag-head goes through `gh api` and needs GH_TOKEN, but semantic-release
        # must see one token variable or it vets auth URLs with a push dry-run.
        assert 'GH_TOKEN="$GITHUB_TOKEN"' in run[idx_if:idx_tag_head], (
            "tag-head must get GH_TOKEN on its own command line"
        )
        assert "GH_TOKEN" not in sr.get("env", {}), (
            "semantic-release must see GITHUB_TOKEN alone (issue #738)"
        )


class TestReleaseTailDecoupling:
    """issue #33: a Container failure must not block the primary publish,
    and a library must not boot Buildx / touch GHCR at all."""

    def _tail(self) -> dict:
        return _load_workflow("_release-tail.yml")

    def test_tag_and_release_decoupled_from_container(self) -> None:
        # `always()` ensures Tag & Release runs even when Container fails
        # or is skipped -- the crate/GH release is never lost to a
        # transient container hiccup.
        job = self._tail()["jobs"]["tag-and-release"]
        assert "always()" in str(job["if"]), (
            "tag-and-release must use always() so a failed/skipped Container "
            "job does not block the publish (issue #33)."
        )

    def test_container_resolves_before_docker(self) -> None:
        # The Docker-touching steps must gate on the resolve step's output
        # so a library never pulls buildkit / logs in to GHCR.
        jobs = self._tail()["jobs"]
        steps = jobs["container-plan"]["steps"]
        assert any(s.get("id") == "resolve" for s in steps), (
            "container-plan job must have a 'resolve' step before Docker setup."
        )
        docker_steps = [
            s
            for s in steps
            if any(k in str(s.get("uses", "")) for k in ("buildx", "login-action"))
        ]
        assert docker_steps, "expected a GHCR login in the container-plan job"
        for s in docker_steps:
            assert "steps.resolve.outputs.build" in str(s.get("if", "")), (
                f"Docker step {s.get('name')!r} must gate on resolve output "
                "so libraries skip Buildx/GHCR (issue #33)."
            )
        # The leg and merge jobs hold every other Docker step and start only
        # when the plan resolved a container.
        for name in ("container-build", "container"):
            assert "needs.container-plan.outputs.ships-container == 'true'" in str(
                jobs[name]["if"]
            ), f"{name} must gate on the plan's resolve output (issue #33)."


class TestCallerSeesTheRelease:
    """A caller's own post-release job reads whether the run released, and at what version."""

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    @pytest.mark.parametrize("output", ["will-release", "next-version"])
    def test_the_plan_output_is_a_workflow_output(
        self, workflow_name: str, output: str
    ) -> None:
        wf = _load_workflow(workflow_name)
        exported = wf[True]["workflow_call"]["outputs"][output]["value"]
        assert exported == f"${{{{ jobs.plan.outputs.{output} }}}}"
        assert output in wf["jobs"]["plan"]["outputs"]


class TestCommitCheckJob:
    """The commit-check job is the landing gate for conventional-commit
    messages: it validates what actually reaches main (push) and gives
    advisory feedback on PRs. Deliberately independent of the run-checks
    gate so a merge to main is validated even when it is not publish-worthy
    (that gate skips non-publish main pushes). See commit_validation.run +
    CLAUDE.md CI gate doctrine.
    """

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_commit_check_job_exists(self, workflow_name: str) -> None:
        wf = _load_workflow(workflow_name)
        assert "commit-check" in wf.get("jobs", {}), (
            f"{workflow_name}: missing the commit-check landing-gate job"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_commit_check_not_gated_on_run_checks(self, workflow_name: str) -> None:
        # The whole point: it must NOT depend on plan.outputs.run-checks (that
        # gate skips non-publish main pushes - exactly where merge-to-main
        # enforcement is needed). It gates on the event instead, and stays
        # independent of plan so it runs in parallel.
        wf = _load_workflow(workflow_name)
        job = wf["jobs"]["commit-check"]
        ifc = str(job.get("if", ""))
        assert "run-checks" not in ifc, (
            f"{workflow_name}: commit-check must NOT gate on run-checks"
        )
        assert "refs/heads/main" in ifc and "pull_request" in ifc, (
            f"{workflow_name}: commit-check must run on push-to-main + PRs"
        )
        assert "needs" not in job, (
            f"{workflow_name}: commit-check must be independent of plan"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_commit_check_runs_on_merge_group(self, workflow_name: str) -> None:
        # issue #422: commit_validation.run() already treats merge_group as
        # FATAL, so the job must trigger on it or that path never runs.
        wf = _load_workflow(workflow_name)
        ifc = str(wf["jobs"]["commit-check"].get("if", ""))
        assert "merge_group" in ifc, (
            f"{workflow_name}: commit-check must run on merge_group (issue #422)"
        )
        assert _fires(ifc, {"github.event_name": "merge_group", "github.ref": ""}), (
            f"{workflow_name}: commit-check's if: does not fire on merge_group"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_commit_check_runs_check_commits(self, workflow_name: str) -> None:
        wf = _load_workflow(workflow_name)
        steps = wf["jobs"]["commit-check"]["steps"]
        # Full history so before..after / base..HEAD resolves without a
        # separate deepen step.
        checkout = next(s for s in steps if "checkout" in str(s.get("uses", "")))
        assert checkout.get("with", {}).get("fetch-depth") == 0, (
            f"{workflow_name}: commit-check checkout must be fetch-depth: 0"
        )
        runs = " ".join(str(s.get("run", "")) for s in steps)
        assert "check-commits" in runs, (
            f"{workflow_name}: commit-check must invoke `hyperi-ci check-commits`"
        )

    @pytest.mark.parametrize("workflow_name", (*LANGUAGE_WORKFLOWS, "ci.yml"))
    def test_commit_check_can_read_the_pr_title_live(self, workflow_name: str) -> None:
        # The payload title is frozen at trigger time and a re-run replays it,
        # so check-commits reads the title from the API with the job token.
        job = _load_workflow(workflow_name)["jobs"]["commit-check"]
        assert job.get("permissions") == {
            "contents": "read",
            "pull-requests": "read",
        }, f"{workflow_name}: commit-check needs pull-requests: read"
        step = next(s for s in job["steps"] if "check-commits" in str(s.get("run")))
        assert (step.get("env") or {}).get("GH_TOKEN") == "${{ github.token }}", (
            f"{workflow_name}: the check-commits step needs GH_TOKEN"
        )


@pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
def test_workflow_has_plan_job_first(workflow_name: str) -> None:
    """Every language workflow's first job must be `plan`."""
    wf = _load_workflow(workflow_name)
    jobs = wf.get("jobs", {})
    job_names = list(jobs.keys())
    assert job_names, f"{workflow_name}: no jobs defined"
    assert job_names[0] == "plan", (
        f"{workflow_name}: first job is '{job_names[0]}', expected 'plan'. "
        f"Plan must run first so downstream jobs can gate on its outputs."
    )


@pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
@pytest.mark.parametrize("job_name,expected_gate", list(EXPECTED_JOBS.items()))
def test_job_uses_canonical_gate(
    workflow_name: str, job_name: str, expected_gate: str
) -> None:
    """Each gated job's `if:` must match the canonical string exactly."""
    wf = _load_workflow(workflow_name)
    jobs = wf.get("jobs", {})
    if job_name not in jobs:
        pytest.fail(
            f"{workflow_name}: missing required job '{job_name}'. "
            f"Every language workflow must have plan/quality/test/build."
        )
    job = jobs[job_name]
    actual = job.get("if", "")
    expected_gate = GATE_OVERRIDES.get((workflow_name, job_name), expected_gate)
    # Allow extra conditions joined with `||` for some jobs (e.g. test
    # job may also need `|| github.event_name == 'workflow_dispatch'`),
    # but the canonical gate string MUST appear unmodified.
    assert expected_gate in actual, (
        f"{workflow_name}.{job_name}: `if:` does not contain canonical "
        f"gate string.\n  expected substring: {expected_gate}\n  "
        f"actual: {actual}"
    )


@pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
def test_plan_job_uses_predict_version_composite(workflow_name: str) -> None:
    """Plan job MUST call the predict-version composite action -- not a
    re-implementation. This is the single source of truth for the gate
    decision logic.
    """
    wf = _load_workflow(workflow_name)
    plan = wf.get("jobs", {}).get("plan", {})
    steps = plan.get("steps", [])
    uses_predict = any("predict-version" in str(step.get("uses", "")) for step in steps)
    assert uses_predict, (
        f"{workflow_name}.plan: must call hyperi-io/hyperi-ci/.github/"
        f"actions/predict-version composite action. Re-implementing the "
        f"gate decision is forbidden — see docs/ci-job-contract.md."
    )


@pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
def test_release_tail_uses_shared_workflow(workflow_name: str) -> None:
    """Release tail MUST be the shared `_release-tail.yml` workflow.
    This is the second of two allowed indirection layers (per
    docs/architecture.md).
    """
    wf = _load_workflow(workflow_name)
    jobs = wf.get("jobs", {})
    # Look for any job that calls _release-tail.yml
    tail_calls = [
        job for job in jobs.values() if "_release-tail.yml" in str(job.get("uses", ""))
    ]
    assert tail_calls, (
        f"{workflow_name}: no job uses _release-tail.yml. "
        f"Every language workflow must delegate container + tag-and-release "
        f"to the shared release-tail workflow."
    )


def _sizes(prefix: str) -> dict[str, str]:
    return {size: f"{prefix}-{size}" for size in ("light", "small", "medium", "large")}


#: A runner map in the shape the org variable HYPERCI_RUNNERS holds.
_RUNNER_MAP = {
    "private": {
        "linux-x64": _sizes("arc"),
        "linux-arm64": _sizes("ns-arm"),
        "windows-x64": _sizes("ns-win"),
        "macos-arm64": _sizes("ns-mac"),
    },
    "public": {
        "linux-x64": _sizes("gh"),
        "linux-arm64": _sizes("gh-arm"),
        "windows-x64": _sizes("gh-win"),
        "macos-arm64": _sizes("gh-mac"),
    },
    "jobs": {"default": "small", "python": {"test": "medium"}},
}

# A `}}` in the default would close the expression in a parser that ignores quotes.
_MAP = (
    "fromJSON(vars.HYPERCI_RUNNERS || "
    '\'{"public":{"linux-x64":{"light":"ubuntu-24.04"} } }\')'
)
_PLAN_RUNNERS = "fromJSON(needs.plan.outputs.runners || '{}')"


@pytest.mark.parametrize("workflow_name", [*LANGUAGE_WORKFLOWS, "ci.yml"])
def test_the_release_waits_for_the_commit_check(workflow_name: str) -> None:
    """Commit messages is skipped off main, so its skip must not stop the release."""
    tail = _load_workflow(workflow_name)["jobs"]["release-tail"]
    assert "commit-check" in tail["needs"]
    condition = str(tail["if"])
    assert condition.startswith("always() && !cancelled()")
    for result in ("failure", "cancelled"):
        assert f"!contains(needs.*.result, '{result}')" in condition


@pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
def test_the_release_waits_for_quality_and_test(workflow_name: str) -> None:
    """Either one failing skips the build, and a skip isn't a failure."""
    jobs = _load_workflow(workflow_name)["jobs"]
    tail = jobs["release-tail"]
    if "needs.build.result == 'success'" in str(tail["if"]):
        assert {"quality", "test"} <= set(jobs["build"]["needs"])
    else:
        assert {"quality", "test"} <= set(tail["needs"])


def test_the_fixture_token_reaches_the_fixture_repos_only() -> None:
    root = Path(__file__).resolve().parents[2]
    fleet = yaml.safe_load((root / "config/fixtures.yaml").read_text(encoding="utf-8"))
    repos = {entry.get("repo") or entry["name"] for entry in fleet["fleet"]}
    steps = [
        step
        for job in _load_workflow("ci.yml")["jobs"].values()
        for step in job.get("steps", [])
        if step.get("id") == "fixture-read-token"
    ]
    assert [set(s["with"]["repositories"].split()) for s in steps] == [repos]


class TestRunnerSelection:
    """Every runner label comes from the runner map, none from a workflow.

    Plan resolves each job's label once (predict-version's runner_labels.py)
    and exports them as JSON. Plan and Commit messages run before that, so
    they index the map themselves. A public repo and a fork PR take the public
    pool, and only the caller's runners-override input moves them.
    """

    POOL = (
        "(github.event.pull_request.head.repo.fork || "
        "github.event.repository.visibility == 'public' || "
        "(github.repository_owner != 'hyperi-io' && !vars.HYPERCI_RUNNERS)) "
        "&& 'public' || 'private'"
    )
    PRE_PLAN = (
        "fromJSON(github.event.pull_request.head.repo.fork != true "
        f"&& inputs.runners-override || '{{}}')[{POOL}]['linux-x64'].light || "
        f"{_MAP}[{POOL}]['linux-x64'].light"
    )
    PRE_PLAN_CHAIN = f"${{{{ {PRE_PLAN} }}}}"
    GATE_CHAIN = f"${{{{ {_PLAN_RUNNERS}.default || {PRE_PLAN} }}}}"
    LANGUAGE = {
        "rust-ci.yml": "rust",
        "python-ci.yml": "python",
        "go-ci.yml": "golang",
        "ts-ci.yml": "typescript",
    }
    PRE_PLAN_JOBS = ("plan", "commit-check")
    # A hard-coded runner label inside an expression. The map's own platform
    # keys, such as 'macos-arm64', are not labels.
    LABEL = re.compile(
        r"'(?!(?:windows|macos)-(?:x64|arm64)')"
        r"(?:ubuntu|windows|macos|arc|nscloud|namespace)-[\w.-]*'"
    )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    @pytest.mark.parametrize("job", PRE_PLAN_JOBS)
    def test_jobs_before_plan_index_the_map(self, workflow_name: str, job: str) -> None:
        runs_on = str(_load_workflow(workflow_name)["jobs"][job]["runs-on"])
        assert runs_on == self.PRE_PLAN_CHAIN, (
            f"{workflow_name}.{job}: runs-on must be the pre-Plan chain.\n"
            f"  expected: {self.PRE_PLAN_CHAIN}\n  actual:   {runs_on}"
        )

    @pytest.mark.parametrize(
        ("context", "runner"),
        [
            ({"github.event.repository.visibility": "public"}, "gh-light"),
            ({"github.event.repository.visibility": "private"}, "arc-light"),
            ({"github.event.repository.visibility": "internal"}, "arc-light"),
            ({}, "arc-light"),
            ({"github.event.pull_request.head.repo.fork": True}, "gh-light"),
            ({"vars.GH_RUNNER_MODE": "free"}, "arc-light"),
            (
                {
                    "vars.GH_RUNNER_MODE": "self-hosted",
                    "github.event.repository.visibility": "public",
                },
                "gh-light",
            ),
            (
                {"vars.HYPERCI_RUNNERS_OVERRIDE": '{"jobs": {"default": "large"}}'},
                "arc-light",
            ),
            (
                {
                    "inputs.runners-override": json.dumps(
                        {"private": {"linux-x64": {"light": "arc-canary"}}}
                    ),
                },
                "arc-canary",
            ),
            (
                {
                    "github.event.repository.visibility": "public",
                    "inputs.runners-override": json.dumps(
                        {"private": {"linux-x64": {"light": "arc-canary"}}}
                    ),
                },
                "gh-light",
            ),
            (
                {
                    "github.event.pull_request.head.repo.fork": True,
                    "inputs.runners-override": json.dumps(
                        {"public": {"linux-x64": {"light": "arc-canary"}}}
                    ),
                },
                "gh-light",
            ),
        ],
        ids=[
            "public",
            "private",
            "internal",
            "no-payload-repo",
            "fork-pr",
            "var-mode-ignored",
            "var-mode-cannot-move-public",
            "repo-override-var-ignored",
            "call-override-moves-plan",
            "public-ignores-a-private-override",
            "fork-pr-ignores-every-override",
        ],
    )
    def test_the_pre_plan_chain_routes(
        self, context: dict[str, object], runner: str
    ) -> None:
        # A payload with no repository must never pick a billed runner.
        rendered = _gh_render(
            self.PRE_PLAN_CHAIN,
            {"vars.HYPERCI_RUNNERS": json.dumps(_RUNNER_MAP), **context},
        )
        assert rendered == runner

    @pytest.mark.parametrize(
        ("context", "runner"),
        [
            pytest.param(
                {"github.event.pull_request.head.repo.fork": True},
                "ubuntu-24.04",
                id="fork-pr",
            ),
            pytest.param(
                {"github.event.repository.visibility": "public"},
                "ubuntu-24.04",
                id="a-contributors-own-fork",
            ),
            pytest.param(
                {
                    "github.event.repository.visibility": "private",
                    "github.repository_owner": "acme",
                },
                "ubuntu-24.04",
                id="another-orgs-private-repo",
            ),
            # GitHub fails our job at startup, unbilled, rather than guess.
            pytest.param(
                {
                    "github.event.repository.visibility": "private",
                    "github.repository_owner": "hyperi-io",
                },
                None,
                id="our-private-repo",
            ),
            pytest.param(
                {"github.repository_owner": "hyperi-io"}, None, id="no-payload-repo"
            ),
        ],
    )
    def test_no_map_runs_free_or_not_at_all(
        self, context: dict[str, object], runner: str | None
    ) -> None:
        assert _gh_render(self.PRE_PLAN_CHAIN, context) == runner

    def test_the_built_in_defaults_match_the_shipped_public_pool(self) -> None:
        shipped = json.loads(
            (
                Path(__file__).resolve().parents[2]
                / "src/hyperi_ci/config/runners.json"
            ).read_text(encoding="utf-8")
        )
        found = set()
        for path in (
            Path(__file__).resolve().parents[2] / ".github" / "workflows"
        ).glob("*.yml"):
            text = path.read_text(encoding="utf-8")
            for default in re.findall(r"vars\.HYPERCI_RUNNERS \|\| '([^']+)'", text):
                assert "}}" not in default, path.name
                for platform, sizes in json.loads(default).get("public", {}).items():
                    found.add(platform)
                    assert sizes == {"light": shipped["public"][platform]["light"]}
        assert "linux-x64" in found

    @pytest.mark.parametrize("workflow_name", [*LANGUAGE_WORKFLOWS, "iac-ci.yml"])
    def test_the_call_override_is_declared(self, workflow_name: str) -> None:
        inputs = _load_workflow(workflow_name)[True]["workflow_call"]["inputs"]
        assert inputs["runners-override"]["default"] == ""

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_plan_hands_the_map_to_the_composite(self, workflow_name: str) -> None:
        plan = _load_workflow(workflow_name)["jobs"]["plan"]
        predict = next(s for s in plan["steps"] if s.get("id") == "predict")
        assert predict["with"]["runners"] == "${{ vars.HYPERCI_RUNNERS }}"
        assert predict["with"]["runners-override"] == (
            "${{ inputs.runners-override || vars.HYPERCI_RUNNERS_OVERRIDE }}"
        )
        assert predict["with"]["language"] == self.LANGUAGE[workflow_name]
        assert plan["outputs"]["runners"] == "${{ steps.predict.outputs.runners }}"

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_the_gate_reads_plans_labels_else_the_map(self, workflow_name: str) -> None:
        runs_on = str(_load_workflow(workflow_name)["jobs"]["gate"]["runs-on"])
        assert runs_on == self.GATE_CHAIN
        context: dict[str, object] = {"vars.HYPERCI_RUNNERS": json.dumps(_RUNNER_MAP)}
        planned = {"needs.plan.outputs.runners": '{"default": "planned"}'}
        assert _gh_render(runs_on, {**context, **planned}) == "planned"
        # Plan failed before writing its labels.
        assert _gh_render(runs_on, context) == "arc-light"

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    @pytest.mark.parametrize("job", ("quality", "test", "build"))
    def test_toolchain_jobs_read_plans_label(
        self, workflow_name: str, job: str
    ) -> None:
        spec = _load_workflow(workflow_name)["jobs"][job]
        runs_on = str(spec["runs-on"])
        if runs_on == "${{ matrix.runner }}":
            pytest.skip("the build matrix is checked by its env below")
        if runs_on == "${{ matrix.os }}":
            runs_on = str(spec["strategy"]["matrix"]["os"])
        rendered = _gh_render(
            runs_on, {"needs.plan.outputs.runners": json.dumps({job: "planned"})}
        )
        assert rendered in ("planned", ["planned"]), runs_on

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_build_matrix_runners_read_the_resolved_labels(
        self, workflow_name: str
    ) -> None:
        # Build legs take their runner from a step env, which runs-on checks miss.
        seen = 0
        for job in _load_workflow(workflow_name)["jobs"].values():
            for step in job.get("steps", []):
                for key, value in (step.get("env") or {}).items():
                    if key.endswith("_RUNNER"):
                        seen += 1
                        assert str(value).startswith(
                            "${{ fromJSON(steps.predict.outputs.runners)"
                        ), (key, value)
        if workflow_name in ("rust-ci.yml", "go-ci.yml"):
            assert seen, f"{workflow_name}: no build matrix runner found"

    @pytest.mark.parametrize(
        "path", sorted(WORKFLOW_DIR.glob("*.yml")), ids=lambda p: p.name
    )
    def test_no_workflow_names_a_runner_label(self, path: Path) -> None:
        live = [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")
        ]
        found = [
            line
            for line in live
            if self.LABEL.search(line)
            or (line.startswith("runs-on:") and "${{" not in line)
            or "GH_RUNNER_" in line
            or "repository.private &&" in line
        ]
        assert not found, f"{path.name}: {found}"

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_plan_resolves_and_exports_the_mode(self, workflow_name: str) -> None:
        plan = _load_workflow(workflow_name)["jobs"]["plan"]
        assert plan["outputs"]["runner-mode"] == (
            "${{ steps.predict.outputs.runner-mode }}"
        )
        predict = next(s for s in plan["steps"] if s.get("id") == "predict")
        assert "runner-mode" not in predict["with"]

    def test_rust_jobs_export_the_resolved_mode_to_the_cli(self) -> None:
        # swap.py and the free memory floor read HYPERCI_RUNNER_MODE.
        wf = _load_workflow("rust-ci.yml")
        assert "HYPERCI_RUNNER_MODE" not in (wf.get("env") or {})
        for job in ("quality", "test", "build"):
            assert wf["jobs"][job]["env"]["HYPERCI_RUNNER_MODE"] == (
                "${{ needs.plan.outputs.runner-mode }}"
            )

    def test_quality_tells_the_cli_its_own_runner_label(self) -> None:
        quality = _load_workflow("rust-ci.yml")["jobs"]["quality"]
        assert quality["env"][beta_clippy.LABEL_ENV] == quality["runs-on"]


class TestReleaseTailRunners:
    """The tail runs on the caller Plan's labels, else on the map's light label.

    A consumer pinned to an older language workflow still calls the tail at
    @main with runner-mode and runner-default but no runners. Both are ignored,
    and repo visibility picks the pool.
    """

    TAIL = "_release-tail.yml"
    X64_JOBS = (
        "container-plan",
        "container",
        "prepare",
        "prepare-failed",
        "tag-and-release",
    )
    NEW_RUNNERS = json.dumps({"default": "x64", "container-arm64": "native-arm64"})

    def _render(self, job: str, context: dict[str, str]) -> object:
        runs_on = str(_load_workflow(self.TAIL)["jobs"][job]["runs-on"])
        return _gh_render(
            runs_on, {"vars.HYPERCI_RUNNERS": json.dumps(_RUNNER_MAP), **context}
        )

    def test_the_legacy_inputs_stay_and_runners_is_optional(self) -> None:
        inputs = _load_workflow(self.TAIL)[True]["workflow_call"]["inputs"]
        assert inputs["runners"].get("required", False) is False
        assert {"runner-mode", "runner-default"} <= inputs.keys()

    @pytest.mark.parametrize("job", X64_JOBS)
    @pytest.mark.parametrize(
        ("context", "runner"),
        [
            ({"inputs.runners": json.dumps({"default": "x64"})}, "x64"),
            (
                {"inputs.runner-mode": "self-hosted", "inputs.runner-default": "pin"},
                "arc-light",
            ),
            (
                {
                    "inputs.runner-mode": "self-hosted",
                    "github.event.repository.visibility": "public",
                },
                "gh-light",
            ),
            ({"github.event.pull_request.head.repo.fork": True}, "gh-light"),
            ({}, "arc-light"),
        ],
        ids=["plan-labels", "legacy-ignored", "legacy-public", "fork-pr", "no-input"],
    )
    def test_every_x64_tail_job_resolves(
        self, job: str, context: dict[str, str], runner: str
    ) -> None:
        assert self._render(job, context) == runner

    @pytest.mark.parametrize(
        ("context", "runner"),
        [
            (
                {"matrix.platform": "linux/arm64", "inputs.runners": NEW_RUNNERS},
                "native-arm64",
            ),
            ({"matrix.platform": "linux/amd64", "inputs.runners": NEW_RUNNERS}, "x64"),
            (
                {
                    "matrix.platform": "linux/arm64",
                    "inputs.runner-mode": "self-hosted",
                    "inputs.runner-default": "pin",
                },
                "ns-arm-light",
            ),
            (
                {
                    "matrix.platform": "linux/arm64",
                    "github.event.repository.visibility": "public",
                },
                "gh-arm-light",
            ),
        ],
        ids=["arm64", "amd64", "legacy-arm64", "public-arm64"],
    )
    def test_the_arm64_container_leg_runs_on_a_native_arm64_runner(
        self, context: dict[str, str], runner: str
    ) -> None:
        """issue #709: an arm64 image builds on arm64, never under QEMU on x64."""
        assert self._render("container-build", context) == runner

    @pytest.mark.parametrize("workflow_name", [*LANGUAGE_WORKFLOWS, "ci.yml"])
    def test_every_caller_passes_plans_labels(self, workflow_name: str) -> None:
        calls = [
            job
            for job in _load_workflow(workflow_name)["jobs"].values()
            if self.TAIL in str(job.get("uses", ""))
        ]
        assert calls, f"{workflow_name}: no job calls {self.TAIL}"
        for job in calls:
            assert job["with"]["runners"] == "${{ needs.plan.outputs.runners }}"


def test_every_workflow_pins_the_cli_interpreter() -> None:
    """issue #157: with nothing pinning it, uvx hands the CLI the project's
    Python and silently installs an older hyperi-ci that allowed that version
    instead of failing.

    ci-test-python-lib (floor >=3.12) ran 2.9.28 while main was on 2.10.2, and
    its quality gate failed on a bug that had already been fixed.
    """
    from hyperi_ci.versions import runtime_version

    expected = f"--python {runtime_version('python')}"
    for name in (
        "python-ci.yml",
        "rust-ci.yml",
        "go-ci.yml",
        "ts-ci.yml",
        "_release-tail.yml",
    ):
        install = str(_load_workflow(name)["env"]["HYPERCI_INSTALL"])
        assert expected in install, (
            f"{name}: HYPERCI_INSTALL must pin the CLI's own interpreter with "
            f"`{expected}`.\n  actual: {install}"
        )
    action = WORKFLOW_DIR.parent / "actions/setup-runtime/action.yml"
    fallback = yaml.safe_load(action.read_text(encoding="utf-8"))["inputs"]
    assert expected in fallback["hyperci-install"]["default"]


# Steps in _release-tail.yml that PUSH to the default branch or create a tag.
# Named by the `name:` field so a reordering does not silently drop one.
_PUSHING_STEPS = (
    "Tag (semantic-release)",
    "Tag HEAD (forced bump / explicit version)",
    "Tag HEAD (fork or release candidate)",
    "Commit rendered release artefacts",
)

_BOT_TOKEN = "${{ steps.bot.outputs.token || secrets.GITHUB_TOKEN }}"


def _tag_and_release_steps() -> list[dict]:
    wf = _load_workflow("_release-tail.yml")
    return wf["jobs"]["tag-and-release"]["steps"]


def test_release_tail_mints_a_bot_token() -> None:
    """The App token must be minted from the Client ID, not the App ID.

    `app-id` is deprecated in actions/create-github-app-token, and the Client
    ID is a different value rather than a rename, so a swap back would fail at
    token-mint time instead of at review.
    """
    steps = _tag_and_release_steps()
    mint = [s for s in steps if s.get("id") == "bot"]
    assert mint, (
        "_release-tail.tag-and-release: no `bot` step minting an App token. "
        "Pushes made as github-actions cannot be excepted from a branch "
        "ruleset and trigger no workflows (issue #86)."
    )
    with_ = mint[0].get("with", {})
    assert "client-id" in with_, "the bot token must be minted from client-id"
    assert "app-id" not in with_, "app-id is deprecated — use client-id"


def _app_token_steps() -> list[tuple[str, str, dict]]:
    """Every create-github-app-token step in every workflow and composite here.

    Found by CONTENT rather than by naming the files that mint one today, so a
    workflow added later is covered without anyone remembering to list it
    (the #98 lesson).
    """
    found = []
    for path in sorted(WORKFLOW_DIR.glob("*.yml")):
        wf = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_name, job in (wf.get("jobs") or {}).items():
            for step in job.get("steps") or []:
                if "create-github-app-token" in str(step.get("uses", "")):
                    found.append((path.name, job_name, step))
    for path in sorted(ACTIONS_DIR.glob("*/action.yml")):
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        for step in (action.get("runs") or {}).get("steps") or []:
            if "create-github-app-token" in str(step.get("uses", "")):
                found.append((f"{path.parent.name}/action.yml", "runs", step))
    return found


def test_some_workflow_mints_an_app_token() -> None:
    # Guards the guard: if the discovery ever returns nothing, the assertions
    # below become vacuous and would pass forever.
    assert _app_token_steps(), "no workflow mints an App token — discovery broke"


def test_no_workflow_mints_an_app_token_from_the_app_id() -> None:
    """`app-id` is deprecated in actions/create-github-app-token (issue #100).

    The numeric App ID is not deprecated at the platform level, but the INPUT
    is, and it warns on every run. The Client ID is a different value rather
    than a rename, so a swap back fails at mint time rather than at review.
    """
    for workflow, job, step in _app_token_steps():
        with_ = step.get("with", {})
        assert "app-id" not in with_, (
            f"{workflow}.{job}: mints an App token from the deprecated `app-id` "
            f"input. Use `client-id: ${{{{ vars.GH_APP_CLIENT_ID }}}}`."
        )
        assert "client-id" in with_, (
            f"{workflow}.{job}: App token step has neither client-id nor app-id"
        )


def test_every_app_token_mint_names_its_permissions() -> None:
    """A mint with no `permission-*` input gets every permission the App holds.

    The token then carries far more than the job uses, across every repo it
    reaches. Naming the permissions caps it at what the step actually needs.
    """
    for workflow, job, step in _app_token_steps():
        with_ = step.get("with") or {}
        perms = {k: v for k, v in with_.items() if k.startswith("permission-")}
        assert perms, (
            f"{workflow}.{job}: step {step.get('name')!r} mints an App token "
            f"with no `permission-*` input, so it gets the App's full set. "
            f"Name the permissions the job uses, e.g. `permission-contents: read`."
        )
        for key, value in perms.items():
            assert value in ("read", "write"), (
                f"{workflow}.{job}: {key} is {value!r}, expected read or write"
            )


@pytest.mark.parametrize("step_name", _PUSHING_STEPS)
def test_pushing_steps_use_the_bot_token(step_name: str) -> None:
    """Every step that writes to the repo must prefer the App token.

    A bare `secrets.GITHUB_TOKEN` here is the regression that reintroduces
    issue #86: the push lands as github-actions, which no ruleset can grant a
    bypass to, so the repo cannot carry required status checks.
    """
    steps = _tag_and_release_steps()
    matching = [s for s in steps if s.get("name") == step_name]
    assert matching, f"_release-tail: step {step_name!r} has gone or been renamed"
    env = matching[0].get("env", {})
    tokens = {k: v for k, v in env.items() if k in ("GH_TOKEN", "GITHUB_TOKEN")}
    assert tokens, f"{step_name}: expected a GH_TOKEN/GITHUB_TOKEN in env"
    for key, value in tokens.items():
        assert value == _BOT_TOKEN, (
            f"{step_name}: {key} is {value!r}, expected the bot token with a "
            f"GITHUB_TOKEN fallback ({_BOT_TOKEN!r})."
        )


_SETUP_SEMANTIC_RELEASE = (
    "Setup semantic-release (shared toolchain -- single source of truth)"
)
_FORK_TAG = "Tag HEAD (fork or release candidate)"
#: The plan outputs that make the tail tag the plan's version with tag-head.
_PLAN_TAGGED = ("fork", "candidate")


class TestReleaseTailForkTagging:
    """A fork or a release candidate is tagged at the plan's version by tag-head.

    Plan's predict-version composite is the only reader of the classification
    and of ``release.candidates``. Its ``fork`` and ``candidate`` outputs reach
    the tail as inputs of the same names.
    """

    def _step(self, name: str) -> dict:
        steps = _tag_and_release_steps()
        return next(s for s in steps if s.get("name") == name)

    @pytest.mark.parametrize(
        ("output", "source"),
        [
            ("fork", "steps.firstparent.outputs.first-parent"),
            ("candidate", "steps.rc.outputs.candidate"),
        ],
    )
    def test_the_composite_declares_the_output(self, output: str, source: str) -> None:
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        outputs = yaml.safe_load(path.read_text(encoding="utf-8"))["outputs"]
        assert (
            outputs[output]["value"]
            == f"${{{{ {source} == 'true' && 'true' || 'false' }}}}"
        )

    @pytest.mark.parametrize("name", _PLAN_TAGGED)
    def test_the_tail_declares_an_optional_input(self, name: str) -> None:
        wf = _load_workflow("_release-tail.yml")
        on = wf.get("on") or wf.get(True, {})
        spec = on["workflow_call"]["inputs"][name]
        assert spec["type"] == "string"
        assert spec["default"] == ""
        assert not spec.get("required", False)

    @pytest.mark.parametrize("name", _PLAN_TAGGED)
    @pytest.mark.parametrize("workflow_name", [*LANGUAGE_WORKFLOWS, "ci.yml"])
    def test_the_plan_output_reaches_the_tail(
        self, workflow_name: str, name: str
    ) -> None:
        jobs = _load_workflow(workflow_name)["jobs"]
        assert (
            jobs["plan"]["outputs"][name] == f"${{{{ steps.predict.outputs.{name} }}}}"
        )
        tail = [j for j in jobs.values() if "_release-tail.yml" in str(j.get("uses"))]
        assert len(tail) == 1, f"{workflow_name}: expected one _release-tail call"
        assert tail[0]["with"][name] == f"${{{{ needs.plan.outputs.{name} }}}}"

    def test_the_tail_reads_no_config_for_the_classification(self) -> None:
        text = (WORKFLOW_DIR / "_release-tail.yml").read_text(encoding="utf-8")
        assert "config --json" not in text
        assert "steps.classification" not in text

    @pytest.mark.parametrize("flag", _PLAN_TAGGED)
    @pytest.mark.parametrize(
        "name", [_SETUP_SEMANTIC_RELEASE, "Tag (semantic-release)"]
    )
    def test_semantic_release_stands_down(self, name: str, flag: str) -> None:
        assert f"inputs.{flag} != 'true'" in str(self._step(name)["if"])

    def test_the_plans_version_is_tagged_with_tag_head(self) -> None:
        step = self._step(_FORK_TAG)
        assert (
            step["run"]
            == '${{ env.HYPERCI_INSTALL }} tag-head --bump "$RELEASE_VERSION"'
        )
        assert step["env"]["RELEASE_VERSION"] == "${{ inputs.next-version }}"
        names = [s.get("name") for s in _tag_and_release_steps()]
        assert names.index(_FORK_TAG) < names.index("Publish")

    _SEMREL = frozenset({_SETUP_SEMANTIC_RELEASE, "Tag (semantic-release)"})

    @pytest.mark.parametrize(
        ("fork", "candidate", "event", "from_head", "bump", "expected"),
        [
            # An older caller passes neither input, which reads as false.
            ("", "", "push", "", "auto", _SEMREL),
            ("false", "false", "push", "", "auto", _SEMREL),
            ("true", "", "push", "", "auto", {_FORK_TAG}),
            ("true", "", "workflow_dispatch", "true", "auto", {_FORK_TAG}),
            ("false", "false", "workflow_dispatch", "true", "patch", set()),
            ("", "true", "push", "", "auto", {_FORK_TAG}),
            ("false", "true", "workflow_dispatch", "true", "auto", {_FORK_TAG}),
            # A forced candidate is tagged by the forced-bump step instead.
            ("false", "true", "workflow_dispatch", "true", "patch", set()),
        ],
    )
    def test_which_tagger_runs(
        self,
        fork: str,
        candidate: str,
        event: str,
        from_head: str,
        bump: str,
        expected: set[str],
    ) -> None:
        context = {
            "github.event_name": event,
            "inputs.from-head": from_head,
            "inputs.bump": bump,
            "inputs.fork": fork,
            "inputs.candidate": candidate,
        }
        taggers = (_SETUP_SEMANTIC_RELEASE, "Tag (semantic-release)", _FORK_TAG)
        fired = {
            name
            for name in taggers
            if _fires(str(self._step(name)["if"]).strip()[3:-2], context)
        }
        assert fired == expected


# Every workflow whose plan job feeds the checks gate, hyperi-ci's own
# included -- a fork PR must reach `plan` in all of them.
_PLAN_WORKFLOWS = (*LANGUAGE_WORKFLOWS, "ci.yml")


@pytest.mark.parametrize("workflow_name", _PLAN_WORKFLOWS)
def test_plan_job_runs_on_a_fork_pr(workflow_name: str) -> None:
    """The plan job must not exclude fork PRs (issue #176).

    Every downstream gate reads `needs.plan.outputs.run-checks`, which is
    empty when plan skips, so a fork PR that cannot reach plan runs no
    quality and no test -- and a skipped required check still satisfies
    branch protection, so it merges green.
    """
    wf = _load_workflow(workflow_name)
    plan = wf["jobs"]["plan"]
    condition = str(plan.get("if", ""))
    assert "fork" not in condition, (
        f"{workflow_name}: the plan job gates on {condition!r}, so a fork PR "
        f"skips it and every check downstream. predict-version only needs "
        f"write access on a push or dispatch, never on a PR."
    )


@pytest.mark.parametrize("workflow_name", _PLAN_WORKFLOWS)
def test_a_terminal_gate_job_always_runs(workflow_name: str) -> None:
    """Every workflow publishes a context a skipped check cannot satisfy.

    Branch protection requiring `ci / Quality` is satisfied by Quality
    skipping, so the doctrine's deliberate skip and a gate that never fired
    look identical from outside the run (issue #177).
    """
    wf = _load_workflow(workflow_name)
    gate = wf["jobs"].get("gate")
    assert gate, f"{workflow_name}: no terminal gate job -- a skip can pass the run"
    assert "always()" in str(gate.get("if", "")), (
        f"{workflow_name}: the gate job is conditional, so it can skip with "
        f"everything else and satisfy branch protection by doing nothing."
    )
    for upstream in ("plan", "quality", "test", "build"):
        assert upstream in gate["needs"], (
            f"{workflow_name}: the gate does not need {upstream!r}, so it "
            f"cannot see whether it ran."
        )


class TestToolDownloadsRetry:
    """A tool download retries, so one transient 5xx cannot fail a release.

    An unretried cargo-semver-checks download in Tag & Release lost a
    dfe-receiver release to a single GitHub 500.
    """

    @staticmethod
    def _downloads() -> list[tuple[str, str]]:
        found = []
        for path in sorted(ACTIONS_DIR.rglob("*.yml")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if re.search(r"\bcurl\b", line) and " -o " in line:
                    name = path.relative_to(ACTIONS_DIR).as_posix()
                    found.append((name, line.strip()))
        return found

    def test_the_scan_finds_the_downloads(self) -> None:
        assert len(self._downloads()) >= 5

    def test_every_download_retries_within_a_bound(self) -> None:
        # The bound keeps six 300 s attempts from eating a 45-minute job limit.
        unretried = [
            (name, line)
            for name, line in self._downloads()
            if "--retry " not in line or "--retry-max-time" not in line
        ]
        assert not unretried, unretried


class TestTestTierThreading:
    """The test tier is resolved once in plan and read by Test and Gate.

    A caller passes nothing today, so every new input carries a default, and
    the tier reaches the Test job and the Gate only through plan outputs.
    """

    @staticmethod
    def _on(wf: dict) -> dict:
        return wf.get("on") or wf.get(True, {})

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_the_call_input_defaults_to_core(self, workflow_name: str) -> None:
        inputs = self._on(_load_workflow(workflow_name))["workflow_call"]["inputs"]
        assert inputs["test-tier"].get("default") == "core"
        assert inputs["test-tier"].get("required") is not True

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_plan_passes_the_input_and_exports_the_tier(
        self, workflow_name: str
    ) -> None:
        plan = _load_workflow(workflow_name)["jobs"]["plan"]
        predict = next(
            s for s in plan["steps"] if "predict-version" in str(s.get("uses", ""))
        )
        assert predict["with"]["test-tier"] == "${{ inputs.test-tier }}"
        outputs = plan["outputs"]
        assert outputs["test-tier"] == "${{ steps.predict.outputs.test-tier }}"
        assert outputs["full-required-for-release"] == (
            "${{ steps.predict.outputs.full-required-for-release }}"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_the_test_job_is_named_and_run_by_tier(self, workflow_name: str) -> None:
        test = _load_workflow(workflow_name)["jobs"]["test"]
        assert (
            test["name"]
            == "Test (${{ needs.plan.outputs.test-tier }}, ${{ matrix.os }})"
        )
        # No job-level tier env: a core run must leave the project's own
        # test.tier in charge, and a full run must fail on a CLI that lacks
        # --tier rather than run core under a full name.
        assert "HYPERCI_TEST_TIER" not in (test.get("env") or {})
        step = next(s for s in test["steps"] if s.get("name") == "Run tests")
        assert step["run"] == (
            "${{ env.HYPERCI_INSTALL }} run test "
            "${{ needs.plan.outputs.test-tier == 'full' && '--tier full' || '' }}"
        )

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_the_gate_receives_tier_and_release(self, workflow_name: str) -> None:
        gate = _load_workflow(workflow_name)["jobs"]["gate"]
        env = next(s for s in gate["steps"] if "gate-check" in str(s.get("run", "")))[
            "env"
        ]
        assert env["HYPERCI_GATE_TEST_TIER"] == "${{ needs.plan.outputs.test-tier }}"
        assert env["HYPERCI_GATE_WILL_RELEASE"] == (
            "${{ needs.plan.outputs.will-release }}"
        )
        assert env["HYPERCI_GATE_FULL_REQUIRED"] == (
            "${{ needs.plan.outputs.full-required-for-release }}"
        )

    def test_rust_os_legs_reach_the_tail_and_the_gate(self) -> None:
        jobs = _load_workflow("rust-ci.yml")["jobs"]
        build_os = jobs["build-os"]
        assert build_os["if"] == (
            "needs.plan.outputs.run-build == 'true' && "
            "needs.plan.outputs.has-os-legs == 'true'"
        )
        assert build_os["strategy"]["matrix"] == (
            "${{ fromJson(needs.plan.outputs.os-build-matrix) }}"
        )
        assert jobs["test"]["strategy"]["matrix"]["include"] == (
            "${{ fromJson(needs.plan.outputs.os-test-include || '[]') }}"
        )
        for job in ("build-os", "test"):
            assert jobs[job]["defaults"]["run"]["shell"] == "bash"
        test_runs = [
            s for s in jobs["test"]["steps"] if "run test" in str(s.get("run", ""))
        ]
        assert len(test_runs) == 2
        for step in test_runs:
            assert step["env"]["HYPERCI_CLIPPY_IN_TEST"] == (
                "${{ runner.os != 'Linux' && 'true' || '' }}"
            )
        assert "build-os" in jobs["release-tail"]["needs"]
        assert "build-os" in jobs["gate"]["needs"]
        env = next(
            s for s in jobs["gate"]["steps"] if "gate-check" in str(s.get("run", ""))
        )["env"]
        assert env["HYPERCI_GATE_BUILD_OS"] == (
            "${{ needs.plan.outputs.has-os-legs == 'true' "
            "&& needs.build-os.result || '' }}"
        )

    @pytest.mark.parametrize(
        "workflow_name", [*LANGUAGE_WORKFLOWS, "iac-ci.yml", "_release-tail.yml"]
    )
    def test_no_shell_step_runs_in_the_project_dir_before_checkout(
        self, workflow_name: str
    ) -> None:
        # The directory only exists once the checkout has run, so bash fails to start.
        for name, job in _load_workflow(workflow_name)["jobs"].items():
            if not (job.get("defaults") or {}).get("run", {}).get("working-directory"):
                continue
            for step in job.get("steps") or []:
                if "actions/checkout" in str(step.get("uses", "")):
                    break
                if "run" in step:
                    assert step.get("working-directory"), (name, step.get("name"))

    @pytest.mark.parametrize(
        "workflow_name", [*LANGUAGE_WORKFLOWS, "iac-ci.yml", "_release-tail.yml"]
    )
    def test_every_job_that_checks_out_runs_in_the_project_dir(
        self, workflow_name: str
    ) -> None:
        project = "${{ inputs.project-dir || '.' }}"
        wf = _load_workflow(workflow_name)
        # PyYAML reads the bare `on:` key as True.
        assert wf[True]["workflow_call"]["inputs"]["project-dir"]["default"] == ""
        for name, job in wf["jobs"].items():
            steps = job.get("steps") or []
            if not any("actions/checkout" in str(s.get("uses", "")) for s in steps):
                continue
            if name == "commit-check":
                continue  # reads only git history, which is repo-wide
            run_defaults = (job.get("defaults") or {}).get("run") or {}
            assert run_defaults.get("working-directory") == project, name
            for step in steps:
                path = str((step.get("with") or {}).get("path", ""))
                for entry in filter(None, (p.strip() for p in path.splitlines())):
                    if entry.startswith(("~", "${{ runner.temp }}")):
                        continue
                    assert entry.startswith(project), (name, entry)

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_non_publishing_runs_have_their_own_concurrency_group(
        self, workflow_name: str
    ) -> None:
        # Sharing main's group, a nightly or a validate-only dispatch would
        # cancel a release in flight, or be cancelled by the next push.
        group = _load_workflow(workflow_name)["concurrency"]["group"]
        assert "github.event_name == 'schedule' && 'schedule'" in group
        assert (
            "github.event_name == 'workflow_dispatch' && inputs.tag == '' "
            "&& inputs.from-head != 'true' && format('dispatch-{0}', github.ref)"
        ) in group

    def test_the_composite_exports_both_outputs(self) -> None:
        path = ACTIONS_DIR / "predict-version" / "action.yml"
        action = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert "test-tier" in action["inputs"]
        assert {"test-tier", "full-required-for-release"} <= set(action["outputs"])

    def test_the_tier_helper_ships_with_the_action(self) -> None:
        helper = ACTIONS_DIR / "predict-version" / "resolve_tier.py"
        assert helper.is_file(), f"{helper} is referenced by action.yml but missing"


_QUEUE_REF = "refs/heads/gh-readonly-queue/main/pr-228-0123456789abcdef"


def _split_top(expression: str, operator: str) -> list[str]:
    """Split on ``operator`` where it sits outside every parenthesis."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(expression):
        char = expression[i]
        depth += char == "("
        depth -= char == ")"
        if depth == 0 and expression.startswith(operator, i):
            parts.append(expression[start:i])
            start = i + len(operator)
            i = start
            continue
        i += 1
    parts.append(expression[start:])
    return [part.strip() for part in parts]


def _fires(expression: str, context: dict[str, str]) -> bool:
    """Evaluate a job ``if:`` of the shapes ci.yml uses, for one event.

    Handles ``||``, ``&&``, parentheses, ``always()`` and ``name ==/!= 'value'``
    or a bare ``true``/``false``. Any other clause, or a name missing from
    ``context``, fails the test rather than reading as false.
    """
    expression = expression.strip()
    ors = _split_top(expression, "||")
    if len(ors) > 1:
        return any(_fires(part, context) for part in ors)
    ands = _split_top(expression, "&&")
    if len(ands) > 1:
        return all(_fires(part, context) for part in ands)
    if expression.startswith("(") and expression.endswith(")"):
        return _fires(expression[1:-1], context)
    # No job in the model fails, times out or is cancelled.
    if expression in ("always()", "!cancelled()") or re.fullmatch(
        r"!contains\(needs\.\*\.result, '(?:failure|cancelled)'\)", expression
    ):
        return True
    match = re.fullmatch(r"([\w.-]+) (==|!=) (?:'([^']*)'|(true|false))", expression)
    assert match, f"clause this model cannot read: {expression!r}"
    name, operator, quoted, literal = match.groups()
    assert name in context, f"no value for {name} in the model"
    value = quoted if quoted is not None else literal
    return (context[name] == value) == (operator == "==")


class TestMergeGroup:
    """hyperi-ci's own ci.yml under a merge queue (issue #228).

    A queue waits on the required checks of a temporary gh-readonly-queue
    branch. No trigger, or a required job that skips, and the queue stalls or
    merges untested. The queue run must check what a PR checks and must never
    build, tag, publish or commit back.
    """

    def _plan(self, event: str, ref: str, tmp_path: Path) -> dict[str, str]:
        """Run the composite's gate and derive steps; return the gate outputs.

        HEAD carries a release trailer, so a queue run that publishes on the
        squash message would show here.
        """
        if not shutil.which("bash") or not shutil.which("python3"):
            pytest.skip("rendering the step needs bash + python3")
        root = tmp_path / "repo"
        root.mkdir(parents=True)
        init_repo(root)
        commit(root, "fix: squash (#228)\n\nRelease: true")
        env = {
            "GITHUB_ACTION_PATH": str(ACTIONS_DIR / "predict-version"),
            "GITHUB_WORKSPACE": str(root),
            "GITHUB_REF": ref,
        }
        gate_step = _composite_step("gate")
        gate = _run_step(
            _render(str(gate_step["run"]), {}),
            cwd=root,
            env={
                **_render_env(
                    gate_step,
                    {
                        "${{ github.event_name }}": event,
                        "${{ github.ref }}": ref,
                        "${{ inputs.tag }}": "",
                        "${{ inputs.from-head }}": "",
                    },
                ),
                **env,
            },
        )
        derive_step = _composite_step("derive")
        derived = _run_step(
            _render(str(derive_step["run"]), {}),
            cwd=root,
            env={
                **_render_env(
                    derive_step,
                    {
                        expression: {
                            "will_publish": gate["will-publish"],
                            "event_name": event,
                            "branch_build": "",
                            "git_ref": ref,
                            "release_worthy": "",
                            "code_changed": "",
                            "touched": "",
                            "version": "",
                        }[name]
                        for expression, name in _DERIVE_INPUTS.items()
                    },
                ),
                **env,
            },
        )
        return {**gate, **derived}

    def _jobs_that_run(self, event: str, ref: str, tmp_path: Path) -> set[str]:
        """Which ci.yml jobs fire for ``event``, under the plan it computes."""
        plan = self._plan(event, ref, tmp_path)
        context = {
            "github.event_name": event,
            "github.ref": ref,
            "github.repository_owner": "hyperi-io",
            "needs.plan.outputs.run-build": plan["run-build"],
            "needs.plan.outputs.run-checks": plan["run-checks"],
            "needs.plan.outputs.will-release": plan["will-publish"],
        }
        fired: set[str] = set()
        for name, job in _load_workflow("ci.yml")["jobs"].items():
            condition = str(job.get("if", ""))
            needs = job.get("needs", [])
            needs = [needs] if isinstance(needs, str) else needs
            # Without a status function a job skips when any need skipped.
            if ("always()" in condition or set(needs) <= fired) and (
                not condition or _fires(condition, context)
            ):
                fired.add(name)
            context[f"needs.{name}.result"] = "success" if name in fired else "skipped"
        return fired

    def test_the_model_reads_every_condition(self) -> None:
        # Guards the model itself: a job gate it cannot parse fails here first.
        context = {
            "github.event_name": "push",
            "github.ref": "refs/heads/main",
            "github.repository_owner": "hyperi-io",
            "needs.plan.outputs.run-build": "true",
            "needs.plan.outputs.run-checks": "true",
            "needs.plan.outputs.will-release": "true",
            "needs.build.result": "success",
        }
        for job in _load_workflow("ci.yml")["jobs"].values():
            if "if" in job:
                _fires(str(job["if"]), context)

    def test_the_workflow_triggers_on_the_queue(self) -> None:
        wf = _load_workflow("ci.yml")
        on = wf.get("on") or wf.get(True, {})
        assert "merge_group" in on, "ci.yml: no merge_group trigger, the queue stalls"
        types = (on["merge_group"] or {}).get("types", ["checks_requested"])
        assert "checks_requested" in types

    def test_a_queue_run_is_validate_only(self, tmp_path: Path) -> None:
        plan = self._plan("merge_group", _QUEUE_REF, tmp_path)
        assert plan["will-publish"] == "false", (
            "a queue run resolved will-release from the squash trailer"
        )
        assert plan["run-build"] == "false"

    def test_the_queue_runs_what_a_pr_runs(self, tmp_path: Path) -> None:
        queue = self._jobs_that_run("merge_group", _QUEUE_REF, tmp_path / "q")
        pr = self._jobs_that_run("pull_request", "refs/pull/228/merge", tmp_path / "p")
        assert {"plan", "commit-check", "quality", "test", "gate"} <= queue
        assert queue == pr - {"rehearsal"}, (
            f"merge_group runs {sorted(queue)}; a PR runs {sorted(pr)}. Only the "
            f"fixture rehearsal may differ."
        )

    def test_the_queue_never_ships(self, tmp_path: Path) -> None:
        queue = self._jobs_that_run("merge_group", _QUEUE_REF, tmp_path)
        assert not queue & {"build", "release-tail"}, (
            f"a queue run reached {sorted(queue & {'build', 'release-tail'})}"
        )

    def test_the_rehearsal_skips_only_in_the_queue_and_in_a_fork(
        self, tmp_path: Path
    ) -> None:
        # Its record names the PR head; the queue commit is a new SHA.
        condition = str(_load_workflow("ci.yml")["jobs"]["rehearsal"]["if"])
        base = {"github.ref": _QUEUE_REF, "github.repository_owner": "hyperi-io"}
        assert not _fires(condition, {**base, "github.event_name": "merge_group"})
        # The gate reads our pull request of that number.
        theirs = {"github.repository_owner": "acme", "github.event_name": "push"}
        assert not _fires(condition, {**base, **theirs})
        for event in ("pull_request", "push", "workflow_dispatch"):
            assert _fires(condition, {**base, "github.event_name": event})

    def test_quality_and_test_are_unconditional(self) -> None:
        # Quality is the ruleset's required context. A condition on it is a
        # way for it to skip, and a skipped required check reads as passing.
        jobs = _load_workflow("ci.yml")["jobs"]
        for name in ("quality", "test"):
            assert "if" not in jobs[name], f"ci.yml {name} gained a condition"
            assert "needs" not in jobs[name], f"ci.yml {name} gained a dependency"

    def test_a_queue_run_has_its_own_concurrency_group(self) -> None:
        # Keyed on github.ref, which is per queue entry. A constant key, or
        # one on the base branch, would let main's push cancel a queue run.
        group = _load_workflow("ci.yml")["concurrency"]["group"]
        assert "github.ref" in group
        assert "base_ref" not in group and "refs/heads/main" not in group


class TestContainerJobGate:
    """Which events run _release-tail.yml's Container plan (issue #479).

    A skipped plan leaves ``ships-container`` empty, which blocks Tag & Release,
    so a publish run must never skip it.
    """

    _BETA = "refs/heads/beta"

    # (event, ref, will-publish, fork PR, Container runs). A fork value of ""
    # stands for the null GitHub reads on any event but a pull_request.
    CASES = (
        ("push", "refs/heads/main", "true", "", True),
        ("push", "refs/heads/main", "false", "", True),
        ("push", _BETA, "true", "", True),
        ("push", _BETA, "false", "", False),
        ("push", "refs/heads/feature/x", "false", "", False),
        ("workflow_dispatch", "refs/heads/main", "true", "", True),
        ("workflow_dispatch", _BETA, "true", "", True),
        ("workflow_dispatch", "refs/heads/feature/x", "false", "", True),
        ("pull_request", "refs/pull/1/merge", "false", "false", True),
        ("pull_request", "refs/pull/1/merge", "false", "true", False),
        ("schedule", "refs/heads/main", "false", "", False),
        ("merge_group", _QUEUE_REF, "false", "", False),
    )

    @staticmethod
    def _runs(event: str, ref: str, will_publish: str, fork: str) -> bool:
        jobs = _load_workflow("_release-tail.yml")["jobs"]
        condition = str(jobs["container-plan"]["if"])
        return _fires(
            condition,
            {
                "github.event_name": event,
                "github.ref": ref,
                "inputs.will-publish": will_publish,
                "github.event.pull_request.head.repo.fork": fork,
            },
        )

    @pytest.mark.parametrize(("event", "ref", "will_publish", "fork", "runs"), CASES)
    def test_container_runs_on(
        self, event: str, ref: str, will_publish: str, fork: str, runs: bool
    ) -> None:
        assert self._runs(event, ref, will_publish, fork) is runs, (
            f"Container on {event} {ref} will-publish={will_publish} "
            f"fork={fork or 'null'}: expected runs={runs}"
        )

    def test_every_publish_run_builds_the_image(self) -> None:
        for event, ref, will_publish, fork, _ in self.CASES:
            if will_publish == "true" and fork != "true":
                assert self._runs(event, ref, will_publish, fork), (
                    f"a publish run on {event} {ref} skips Container, so Tag & "
                    f"Release ships with no image (issue #479)"
                )


class TestContractChartInTheReleaseTail:
    """The release.helm.contract chart reaches the registry.

    A contract chart commits no Chart.yaml, so no file test can gate the step.
    It runs on every release, and the CLI is what says there is nothing to do.
    """

    @staticmethod
    def _jobs() -> dict:
        return _load_workflow("_release-tail.yml")["jobs"]

    def _step(self, job: str, name: str) -> dict:
        return next(s for s in self._jobs()[job]["steps"] if s.get("name") == name)

    def test_the_step_runs_on_every_release(self) -> None:
        # A gate here skipped a contract chart silently between a workflow
        # merge and the CLI release that reads the contract.
        assert "if" not in self._step("tag-and-release", "Publish Helm charts")

    def test_no_job_carries_a_contract_flag(self) -> None:
        for name, job in self._jobs().items():
            assert "helm-contract" not in json.dumps(job), name

    def test_the_step_hands_the_cli_the_pushed_image(self) -> None:
        step = self._step("tag-and-release", "Publish Helm charts")
        assert step["env"]["HYPERCI_CHART_IMAGE"] == (
            "${{ needs.container.outputs.image }}"
        )
        # The CLI assembles and pushes; the workflow only hands it the image.
        assert step["run"] == "${{ env.HYPERCI_INSTALL }} publish-charts"

    def test_the_image_output_is_the_container_builds_own(self) -> None:
        container = self._jobs()["container"]
        assert container["outputs"]["image"] == "${{ steps.build.outputs.image }}"
        build = next(s for s in container["steps"] if s.get("id") == "build")
        assert build["name"] == "Merge the legs into one tagged image"
        assert build["env"]["HYPERCI_CONTAINER_MODE"] == "merge"
        assert build["run"] == "${{ env.HYPERCI_INSTALL }} run container"

    def test_no_job_in_the_tail_runs_the_producer_or_assemble(self) -> None:
        # Tag & Release holds the publish credentials and runs no repo code;
        # `emit` belongs to the Build job.
        for name, job in self._jobs().items():
            for step in job.get("steps", []):
                run = str(step.get("run", ""))
                assert "chart assemble" not in run, f"{name}: {step.get('name')}"
                assert "generate-artefacts" not in run, f"{name}: {step.get('name')}"


@pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
def test_a_caller_with_an_explicit_secrets_list_can_pass_the_app_key(
    workflow_name: str,
) -> None:
    """Tag & Release reads GH_APP_PRIVATE_KEY through `secrets: inherit`.

    A caller that lists its secrets can only pass one the workflow declares, so
    an undeclared key leaves the release tagging as github-actions, and a
    protected main refuses its release commit.
    """
    workflow = _load_workflow(workflow_name)
    triggers = workflow.get("on") or workflow.get(True, {})
    secrets = triggers["workflow_call"]["secrets"]
    assert secrets.get("GH_APP_PRIVATE_KEY") == {"required": False}


class TestIacWorkflow:
    """iac-ci.yml lints an IaC-only repo and does nothing else.

    It takes no secrets and builds, tags and publishes nothing, so a caller can
    run it on a fork PR, and its one job follows the pre-Plan chain.
    """

    @staticmethod
    def _workflow() -> dict:
        return _load_workflow("iac-ci.yml")

    def _job(self) -> dict:
        jobs = self._workflow()["jobs"]
        assert list(jobs) == ["iac"], list(jobs)
        return jobs["iac"]

    def test_the_job_follows_the_pre_plan_chain(self) -> None:
        assert self._job()["runs-on"] == TestRunnerSelection.PRE_PLAN_CHAIN

    def test_it_declares_no_secrets_and_reads_only_contents(self) -> None:
        workflow = self._workflow()
        triggers = workflow.get("on") or workflow.get(True, {})
        assert "secrets" not in triggers["workflow_call"]
        assert workflow["permissions"] == {"contents": "read"}
        assert "permissions" not in self._job()

    def test_the_cli_install_matches_the_language_workflows(self) -> None:
        # A rehearsal sets HYPERCI_INSTALL_OVERRIDE, which only works through
        # the same expression every other workflow reads.
        expected = _load_workflow("python-ci.yml")["env"]["HYPERCI_INSTALL"]
        assert self._workflow()["env"]["HYPERCI_INSTALL"] == expected

    def test_it_runs_every_lint_iac_dimension(self) -> None:
        runs = [str(s.get("run", "")) for s in self._job()["steps"] if "run" in s]
        assert runs == ["${{ env.HYPERCI_INSTALL }} lint-iac ."]

    def test_the_checkout_keeps_no_credential(self) -> None:
        checkout = next(
            s
            for s in self._job()["steps"]
            if str(s.get("uses", "")).startswith("actions/checkout@")
        )
        assert checkout["with"]["persist-credentials"] is False

    def test_its_concurrency_group_differs_from_the_language_workflows(self) -> None:
        # One caller runs both, and a shared group cancels one of them.
        ours = self._workflow()["concurrency"]["group"]
        for name in LANGUAGE_WORKFLOWS:
            assert _load_workflow(name)["concurrency"]["group"] != ours, name


class TestEveryJobChecksOutTheBuiltCommit:
    """A job that checks out the branch head can build or tag a commit Plan never saw (issue #714)."""

    _PIPELINES = (
        "ci.yml",
        "go-ci.yml",
        "python-ci.yml",
        "rust-ci.yml",
        "ts-ci.yml",
        "_release-tail.yml",
    )

    @pytest.mark.parametrize("workflow", _PIPELINES)
    def test_checkouts_pin_the_run_commit(self, workflow: str) -> None:
        for job_id, job in _load_workflow(workflow)["jobs"].items():
            for step in job.get("steps", []):
                if "actions/checkout@" not in str(step.get("uses", "")):
                    continue
                ref = (step.get("with") or {}).get("ref")
                if ref is None:
                    continue
                assert ref == "${{ inputs.tag || github.sha }}", (
                    f"{workflow}:{job_id} checks out {ref}"
                )

    def test_the_tag_guard_runs_after_every_tag_step_and_before_publish(self) -> None:
        steps = _load_workflow("_release-tail.yml")["jobs"]["tag-and-release"]["steps"]
        names = [s.get("name") for s in steps]
        guard = names.index("Guard -- the release tag must be on GitHub at this commit")
        tags = [i for i, n in enumerate(names) if n and n.startswith("Tag ")]
        assert tags and max(tags) < guard < names.index("Publish")
        assert "if" not in steps[guard], "the guard must cover every tagging path"


# The release signal, as far as `concurrency:` can see it (github, inputs and
# vars only). Plan matches the trailer with a regex. This substring test
# approximates it, erring towards treating a run as a release.
_MESSAGE = "github.event.head_commit.message"
_TRAILER = " || ".join(
    f"contains({_MESSAGE}, '{trailer}')"
    for trailer in ("Release: true", "Release:true", "Publish: true", "Publish:true")
)
_PUSH_RELEASE = f"github.event_name == 'push' && ({_TRAILER})"
RELEASE_RUN = f"inputs.tag != '' || inputs.from-head == 'true' || {_PUSH_RELEASE}"
RELEASE_GROUP = (
    f"(inputs.from-head == 'true' || {_PUSH_RELEASE}) "
    "&& format('release-{0}', github.ref)"
)
CANCEL_IN_PROGRESS = "${{ !(" + RELEASE_RUN + ") }}"

_TOKEN = re.compile(
    r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<op>\|\||&&|==|!=|!|\(|\)|\[|\]|,)"
    r"|(?P<name>[A-Za-z_][\w.-]*)|(?P<prop>(?:\.[A-Za-z_][\w-]*)+))"
)


def _gh_index(value: object, key: object) -> object:
    """Look up a property as GitHub does: anything missing reads as null."""
    if isinstance(value, dict):
        return value.get(_gh_str(key))
    return None


def _gh_number(value: object) -> float:
    """GitHub's loose-equality coercion to a number."""
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return float(value)
    text = str(value).strip()
    try:
        return float(text) if text else 0.0
    except ValueError:
        return float("nan")


def _gh_str(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _gh_eval(expression: str, context: Mapping[str, object]) -> object:
    """Evaluate a GitHub expression of the shapes `concurrency:` uses.

    Follows docs.github.com "Evaluate expressions": `&&` / `||` return an
    operand, `==` ignores case and coerces mismatched types to numbers, and
    `contains` casts to string and ignores case. A name absent from
    ``context`` reads as null, as GitHub reads a missing property.
    """
    matches = list(_TOKEN.finditer(expression))
    covered = "".join(m.group(0) for m in matches)
    assert covered.rstrip() == expression.rstrip(), (
        f"untokenised text in {expression!r}"
    )
    tokens = [m.group(0).strip() for m in matches]
    pos = 0

    def peek() -> str | None:
        return tokens[pos] if pos < len(tokens) else None

    def take() -> str:
        nonlocal pos
        pos += 1
        return tokens[pos - 1]

    def postfix(value: object) -> object:
        while peek() == "[" or (peek() or "").startswith("."):
            token = take()
            if token == "[":
                key = either()
                assert take() == "]"
                value = _gh_index(value, key)
            else:
                for part in token[1:].split("."):
                    value = _gh_index(value, part)
        return value

    def primary() -> object:
        token = take()
        if token == "(":
            value = either()
            assert take() == ")"
            return postfix(value)
        if token.startswith("'"):
            return token[1:-1].replace("''", "'")
        if token in ("true", "false"):
            return token == "true"
        if token == "null":
            return None
        if peek() == "(":
            take()
            args = [] if peek() == ")" else [either()]
            while peek() == ",":
                take()
                args.append(either())
            assert take() == ")"
            if token == "contains":
                return _gh_str(args[1]).lower() in _gh_str(args[0]).lower()
            if token == "format":
                text = _gh_str(args[0])
                for i, arg in enumerate(args[1:]):
                    text = text.replace(f"{{{i}}}", _gh_str(arg))
                return postfix(text)
            if token.lower() == "fromjson":
                return postfix(json.loads(_gh_str(args[0])))
            raise AssertionError(f"function this model cannot run: {token}")
        return postfix(context.get(token))

    def compare() -> object:
        left = primary()
        if peek() in ("==", "!="):
            negate = take() == "!="
            right = primary()
            if isinstance(left, str) and isinstance(right, str):
                same = left.lower() == right.lower()
            else:
                same = _gh_number(left) == _gh_number(right)
            return same != negate
        return left

    def unary() -> object:
        if peek() == "!":
            take()
            return not unary()
        return compare()

    def both() -> object:
        value = unary()
        while peek() == "&&":
            take()
            right = unary()
            value = right if value else value
        return value

    def either() -> object:
        value = both()
        while peek() == "||":
            take()
            right = both()
            value = value if value else right
        return value

    result = either()
    assert pos == len(tokens), f"unparsed tail in {expression!r}"
    return result


def _gh_render(template: str, context: Mapping[str, object]) -> object:
    """Render a value holding ``${{ }}`` blocks, as GitHub does for `concurrency:`.

    A folded ``>-`` block keeps the line breaks of its more-indented lines, so
    a block may span lines.
    """
    block = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
    blocks = list(block.finditer(template))
    if len(blocks) == 1 and blocks[0].group(0) == template.strip():
        return _gh_eval(blocks[0].group(1), context)
    return block.sub(lambda m: _gh_str(_gh_eval(m.group(1), context)), template)


class TestKaniEvents:
    """Which events get the Kani job, and which of those only compile."""

    @pytest.mark.parametrize(
        ("event", "ref", "will_release", "runs", "compiles"),
        [
            ("pull_request", "refs/pull/1/merge", "false", True, True),
            ("merge_group", "refs/heads/gh-readonly-queue/main/x", "false", True, True),
            ("push", "refs/heads/main", "false", True, False),
            ("push", "refs/heads/main", "true", True, False),
            ("workflow_dispatch", "refs/heads/main", "true", True, False),
            ("workflow_dispatch", "refs/heads/main", "false", False, False),
            ("push", "refs/heads/fix/x", "false", False, False),
        ],
    )
    def test_only_a_run_before_the_merge_compiles_without_proving(
        self, event: str, ref: str, will_release: str, runs: bool, compiles: bool
    ) -> None:
        jobs = _load_workflow("rust-ci.yml")["jobs"]
        run_kani = jobs["plan"]["outputs"]["run-kani"]
        plan = "steps.predict.outputs."
        context = {
            "github.event_name": event,
            "github.ref": ref,
            f"{plan}will-release": will_release,
            f"{plan}has-kani": "true",
            f"{plan}run-checks": "true",
        }
        assert _gh_render(run_kani, context) is runs
        for needed in ("has-kani", "run-checks"):
            assert not _gh_render(run_kani, {**context, f"{plan}{needed}": "false"})
        [step] = [s for s in jobs["kani"]["steps"] if s.get("name") == "Run Kani"]
        compile_only = step["env"]["HYPERCI_KANI_COMPILE_ONLY"]
        assert _gh_render(compile_only, context) is compiles


class TestAReleaseRunIsNeverCancelled:
    """A newer push must not cancel a release part way through (issue #717).

    A cancel after semantic-release pushed the tag and before Publish leaves a
    tag with no artefact behind it. Release runs get their own group and never
    cancel. Whichever run's `cancel-in-progress` GitHub reads, the old one's or
    the new one's, a release is safe: no other run shares its group, and its
    own value is false.
    """

    _PIPELINES = (*LANGUAGE_WORKFLOWS, "ci.yml")

    @staticmethod
    def _event(
        event: str,
        *,
        ref: str = "refs/heads/main",
        message: str | None = None,
        tag: str | None = "",
        from_head: str | None = "",
    ) -> dict[str, object]:
        return {
            "github.workflow": "CI",
            "github.event_name": event,
            "github.ref": ref,
            "github.event.head_commit.message": message,
            "inputs.tag": tag,
            "inputs.from-head": from_head,
        }

    def _releases(self) -> dict[str, dict[str, object]]:
        return {
            "trailer push": self._event("push", message="fix: x\n\nRelease: true"),
            "legacy trailer push": self._event(
                "push", message="fix: x\n\nPublish: true"
            ),
            "unspaced trailer push": self._event(
                "push", message="fix: x\n\nrelease:true"
            ),
            "prerelease branch push": self._event(
                "push", ref="refs/heads/beta", message="fix: x\n\nRelease: true"
            ),
            "from-head dispatch": self._event("workflow_dispatch", from_head="true"),
            "tag dispatch": self._event("workflow_dispatch", tag="v1.2.3"),
        }

    def _others(self) -> dict[str, dict[str, object]]:
        return {
            "plain push": self._event("push", message="fix: x"),
            # hyperi-ci's own ci.yml has no inputs on a push: they read as null.
            "plain push, no inputs": self._event(
                "push", message="fix: x", tag=None, from_head=None
            ),
            "chore(release) push": self._event(
                "push", message="chore(release): v1.2.3"
            ),
            "pull request": self._event("pull_request", ref="refs/pull/7/merge"),
            "bare dispatch": self._event("workflow_dispatch"),
            "schedule": self._event("schedule"),
        }

    @pytest.mark.parametrize("workflow_name", _PIPELINES)
    def test_the_cancel_expression_is_pinned(self, workflow_name: str) -> None:
        concurrency = _load_workflow(workflow_name)["concurrency"]
        assert concurrency["cancel-in-progress"] == CANCEL_IN_PROGRESS
        assert (
            f"inputs.tag || {RELEASE_GROUP} || github.ref }}}}"
            in (concurrency["group"])
        )

    @pytest.mark.parametrize("workflow_name", _PIPELINES)
    def test_a_release_never_cancels_and_is_never_cancelled(
        self, workflow_name: str
    ) -> None:
        concurrency = _load_workflow(workflow_name)["concurrency"]
        other_groups = {
            _gh_render(concurrency["group"], context)
            for context in self._others().values()
        }
        for case, context in self._releases().items():
            assert _gh_render(concurrency["cancel-in-progress"], context) is False, case
            group = _gh_render(concurrency["group"], context)
            assert group not in other_groups, f"{case} shares {group}"

    @pytest.mark.parametrize("workflow_name", _PIPELINES)
    def test_everything_else_still_cancels(self, workflow_name: str) -> None:
        concurrency = _load_workflow(workflow_name)["concurrency"]
        for case, context in self._others().items():
            assert _gh_render(concurrency["cancel-in-progress"], context) is True, case
        main = _gh_render(concurrency["group"], self._others()["plain push"])
        assert main == "CI-refs/heads/main"

    @pytest.mark.parametrize("workflow_name", LANGUAGE_WORKFLOWS)
    def test_each_monorepo_project_has_its_own_group(self, workflow_name: str) -> None:
        # Two caller jobs on one ref would otherwise cancel each other.
        group = _load_workflow(workflow_name)["concurrency"]["group"]
        rendered = {
            _gh_render(group, {**self._event("push"), "inputs.project-dir": d})
            for d in ("", "scenarios/a", "scenarios/b")
        }
        assert rendered == {
            "CI-refs/heads/main",
            "CI-scenarios/a-refs/heads/main",
            "CI-scenarios/b-refs/heads/main",
        }

    def test_the_model_reads_github_semantics(self) -> None:
        # Guards the evaluator, which the two tests above rest on.
        assert _gh_eval("null != ''", {}) is False
        assert _gh_eval("'A' == 'a'", {}) is True
        assert _gh_eval("contains(null, 'x')", {}) is False
        assert _gh_eval("'' || 'b'", {}) == "b"
        assert _gh_eval("'a' && 'b'", {}) == "b"
        assert _gh_eval("format('r-{0}', 'x')", {}) == "r-x"

    def test_the_failed_release_record_fires_on_a_cancel(self) -> None:
        job = _load_workflow("_release-tail.yml")["jobs"]["tag-and-release"]
        record = next(
            s for s in job["steps"] if s.get("name") == "Record a failed release"
        )
        assert record["if"] == "failure() || cancelled()"
        # always() is what keeps a plain run cancel from stopping the job once
        # it has started, so the tag and Publish land together.
        assert str(job["if"]).strip().startswith("${{ always() &&")


_BRANCH_GUARD = "hyperi-io/hyperi-ci/.github/actions/release-branch-guard@main"


class TestTheBranchGuardRunsBeforeEveryPublish:
    """A release semantic-release tags must not publish once its branch moved.

    The Container push and the Helm charts both publish before the tag, and
    semantic-release tags nothing when the checkout is behind the branch, so a
    merge mid-release left artefacts with no tag (issue #717).
    """

    @staticmethod
    def _steps(job: str) -> list[dict]:
        return _load_workflow("_release-tail.yml")["jobs"][job]["steps"]

    @staticmethod
    def _guard_index(steps: list[dict]) -> int:
        found = [i for i, s in enumerate(steps) if s.get("uses") == _BRANCH_GUARD]
        assert len(found) == 1, f"expected one branch guard, found {len(found)}"
        return found[0]

    def test_it_is_the_last_step_before_the_container_tags(self) -> None:
        # The legs push untagged digests, which no one pulls as a release, so the
        # guard sits before the merge that names them.
        steps = self._steps("container")
        names = [s.get("name") for s in steps]
        merge = names.index("Merge the legs into one tagged image")
        assert self._guard_index(steps) == merge - 1
        for leg_step in self._steps("container-build"):
            assert leg_step.get("uses") != _BRANCH_GUARD

    def test_it_runs_before_the_charts_and_every_tag(self) -> None:
        steps = self._steps("tag-and-release")
        names = [s.get("name") for s in steps]
        guard = self._guard_index(steps)
        tags = [i for i, n in enumerate(names) if n and n.startswith("Tag ")]
        assert guard < names.index("Publish Helm charts") < min(tags)
        assert guard < names.index("Publish")

    def test_the_tail_names_the_image_already_pushed(self) -> None:
        steps = self._steps("tag-and-release")
        guard = steps[self._guard_index(steps)]
        assert guard["with"]["pushed-image"] == "${{ needs.container.outputs.image }}"

    @pytest.mark.parametrize("job", ["container", "tag-and-release"])
    def test_a_re_run_of_a_tagged_release_can_pass(self, job: str) -> None:
        # The guard passes when v<version> already tags github.sha, so a re-run
        # after the tag push completes that release instead of cutting another.
        steps = self._steps(job)
        guard = steps[self._guard_index(steps)]
        assert guard["with"]["version"] == "${{ inputs.next-version }}"

    # (event, tag, from-head, bump, fork, candidate, guarded). Only a release
    # semantic-release tags is guarded: tag-head tags github.sha whatever the tip.
    CASES = (
        ("push", "", "", "auto", "", "", True),
        ("workflow_dispatch", "", "true", "auto", "", "", True),
        ("workflow_dispatch", "", "true", "patch", "", "", False),
        ("workflow_dispatch", "", "true", "1.2.3", "", "", False),
        ("push", "", "", "auto", "true", "", False),
        ("push", "", "", "auto", "", "true", False),
        ("workflow_dispatch", "v1.2.3", "", "auto", "", "", False),
    )

    @pytest.mark.parametrize("job", ["container", "tag-and-release"])
    @pytest.mark.parametrize(
        ("event", "tag", "from_head", "bump", "fork", "candidate", "guarded"), CASES
    )
    def test_it_guards_only_an_auto_bump(
        self,
        job: str,
        event: str,
        tag: str,
        from_head: str,
        bump: str,
        fork: str,
        candidate: str,
        guarded: bool,
    ) -> None:
        steps = self._steps(job)
        condition = str(steps[self._guard_index(steps)]["if"])
        context: dict[str, object] = {
            "github.event_name": event,
            "inputs.tag": tag,
            "inputs.from-head": from_head,
            "inputs.bump": bump,
            "inputs.fork": fork,
            "inputs.candidate": candidate,
            "inputs.will-publish": "true",
            "steps.resolve.outputs.build": "true",
        }
        assert bool(_gh_render(condition, context)) is guarded

    def test_a_validate_only_container_build_is_not_guarded(self) -> None:
        steps = self._steps("container")
        condition = str(steps[self._guard_index(steps)]["if"])
        context: dict[str, object] = {
            "github.event_name": "push",
            "inputs.tag": "",
            "inputs.from-head": "",
            "inputs.bump": "auto",
            "inputs.fork": "",
            "inputs.candidate": "",
            "inputs.will-publish": "false",
            "steps.resolve.outputs.build": "true",
        }
        assert _gh_render(condition, context) is False
