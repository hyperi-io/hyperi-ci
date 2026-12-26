# Project:   HyperI CI
# File:      tests/unit/test_dispatch.py
# Purpose:   Unit tests for the stage dispatcher
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from typer.testing import CliRunner

from hyperi_ci import common, dispatch, tools
from hyperi_ci import config as config_module
from hyperi_ci.cli import app
from hyperi_ci.config import CIConfig
from hyperi_ci.dispatch import _find_handler_module

_OWED_TITLE = "hyperi-ci security gate needs a reason"
_REASON = "security gates run in the org-level pipeline for this mirror"


class TestPublishIsAnAliasForRelease:
    """hyperi-io/vector-vrl calls `hyperi-ci run publish` from its own
    workflow, so the old stage name resolves to the release handler."""

    def test_the_alias_reaches_the_same_handler_module(self) -> None:
        assert _find_handler_module("python", "publish") is _find_handler_module(
            "python", "release"
        )

    def test_both_names_are_accepted_stages(self) -> None:
        assert {"release", "publish"} <= set(dispatch.VALID_STAGES)

    def test_the_alias_is_not_rejected_as_unknown(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # An unknown stage returns before the chdir, so reaching it proves
        # `publish` resolved rather than being rejected.
        seen: list[Path] = []
        monkeypatch.setattr("os.chdir", lambda path: seen.append(Path(path)))
        monkeypatch.setattr(dispatch, "detect_language", lambda _dir: None)
        assert dispatch.run_stage("publish", project_dir=tmp_path) == 1
        assert seen == [tmp_path.resolve()]


class TestAFailingHandlerIsNotAMissingOne:
    """A test command killed by SIGHUP returns -1, which once read as "no handler"."""

    @staticmethod
    def _handler(monkeypatch: pytest.MonkeyPatch, rc: int) -> list[str]:
        stub = SimpleNamespace(run=lambda _config, extra_env=None: rc)
        monkeypatch.setattr(dispatch, "_find_handler_module", lambda *_a: stub)
        said: list[str] = []
        monkeypatch.setattr(dispatch, "error", said.append)
        return said

    @pytest.mark.parametrize(
        ("rc", "expected", "signal"),
        [(-1, 129, "signal 1"), (-9, 137, "signal 9"), (0, 0, None), (3, 3, None)],
    )
    def test_the_stage_returns_the_handler_result(
        self,
        monkeypatch: pytest.MonkeyPatch,
        rc: int,
        expected: int,
        signal: str | None,
    ) -> None:
        said = self._handler(monkeypatch, rc)
        assert dispatch.stage_test("python", CIConfig(_raw={})) == expected
        assert not any("No test handler" in line for line in said), said
        assert any(signal in line for line in said) if signal else said == []

    def test_a_missing_handler_still_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(dispatch, "_find_handler_module", lambda *_a: None)
        said: list[str] = []
        monkeypatch.setattr(dispatch, "error", said.append)
        assert dispatch.stage_test("python", CIConfig(_raw={})) == 1
        assert any("No test handler" in line for line in said), said


class TestOnlyTheHandlerModuleItselfMayBeMissing:
    """An import that fails inside a handler module is a packaging bug."""

    @staticmethod
    def _importing_raises(monkeypatch: pytest.MonkeyPatch, exc: ImportError) -> None:
        def _raise(_name: str) -> None:
            raise exc

        monkeypatch.setattr(dispatch.importlib, "import_module", _raise)

    @pytest.mark.parametrize(
        "missing", ["hyperi_ci.languages.python.test", "hyperi_ci.languages.python"]
    )
    def test_the_module_or_its_package_missing_is_no_handler(
        self, monkeypatch: pytest.MonkeyPatch, missing: str
    ) -> None:
        self._importing_raises(monkeypatch, ModuleNotFoundError("gone", name=missing))
        assert _find_handler_module("python", "test") is None

    @pytest.mark.parametrize(
        "exc",
        [
            ModuleNotFoundError("gone", name="tomli_w"),
            ModuleNotFoundError("gone", name="hyperi_ci.languages.py"),
            ModuleNotFoundError("gone"),
            ImportError("cannot import name 'run_clippy'"),
        ],
    )
    def test_any_other_import_failure_propagates(
        self, monkeypatch: pytest.MonkeyPatch, exc: ImportError
    ) -> None:
        self._importing_raises(monkeypatch, exc)
        with pytest.raises(ImportError):
            _find_handler_module("python", "test")


class TestProjectDirReachesTheHandlers:
    """`-C` has to move the process, because handlers run tools in cwd.

    `hyperi-ci run quality -C <other-repo>` resolved the root for language
    detection and config, then ran cargo/uv/npm wherever the shell happened
    to be (issue #109).
    """

    @staticmethod
    def _record_chdir(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
        seen: list[Path] = []
        monkeypatch.setattr("os.chdir", lambda path: seen.append(Path(path)))
        monkeypatch.setattr(dispatch, "detect_language", lambda _dir: None)
        return seen

    def test_chdir_to_project_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = self._record_chdir(monkeypatch)
        assert dispatch.run_stage("quality", project_dir=tmp_path) == 1
        assert seen == [tmp_path.resolve()]

    def test_chdir_to_cwd_when_no_project_dir(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = self._record_chdir(monkeypatch)
        assert dispatch.run_stage("quality") == 1
        assert seen == [Path.cwd().resolve()]

    @pytest.mark.parametrize("stage", ["quality", "test", "build"])
    def test_no_detected_language_fails_every_stage(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str
    ) -> None:
        self._record_chdir(monkeypatch)
        assert dispatch.run_stage(stage, project_dir=tmp_path) == 1

    def test_unknown_stage_does_not_move_the_process(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = self._record_chdir(monkeypatch)
        assert dispatch.run_stage("nonsense", project_dir=tmp_path) == 1
        assert seen == []

    def test_check_gives_every_stage_the_same_relative_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The first stage chdirs into `-C`, so the second must not re-resolve it."""
        project = tmp_path / "proj"
        project.mkdir()
        monkeypatch.chdir(tmp_path)
        seen: list[Path | None] = []

        def _stage(_stage: str, *, project_dir: Path | None, **_kwargs: object) -> int:
            seen.append(project_dir)
            monkeypatch.chdir(project_dir or Path.cwd())
            return 0

        monkeypatch.setattr("hyperi_ci.cli.run_stage", _stage)
        result = CliRunner().invoke(app, ["check", "-C", "proj"])
        assert result.exit_code == 0, result.output
        assert seen == [project.resolve(), project.resolve()]

    @pytest.mark.parametrize("rc", [0, 1], ids=["passes", "fails"])
    def test_check_ends_by_naming_what_could_not_run(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rc: int
    ) -> None:
        monkeypatch.setattr(tools, "_NOT_RUN", [])
        monkeypatch.setattr(tools, "_TURNED_OFF", set())

        def _stage(_stage: str, **_kwargs: object) -> int:
            tools.note_not_run("lychee")
            tools.note_not_run("semgrep", turned_off=True)
            return rc

        said: list[str] = []
        monkeypatch.setattr("hyperi_ci.cli.run_stage", _stage)
        monkeypatch.setattr(common, "warn", said.append)
        result = CliRunner().invoke(app, ["check", "-C", str(tmp_path)])
        assert result.exit_code == rc, result.output
        assert len(said) == 1
        assert "lychee" in said[0]
        assert "semgrep" not in said[0]


class TestADeclaredProjectWithNoLanguage:
    """`language: none` runs the quality stage and says what it skips."""

    @pytest.fixture(autouse=True)
    def _in_tmp(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(config_module, "_config_cache", None)

    @staticmethod
    def _declare(root: Path) -> None:
        (root / ".hyperi-ci.yaml").write_text("language: none\n", encoding="utf-8")

    @pytest.mark.parametrize("rc", [0, 1])
    def test_quality_runs_and_its_result_stands(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rc: int
    ) -> None:
        self._declare(tmp_path)
        seen: list[str] = []

        def _quality(language: str, _config: CIConfig, *, local: bool) -> int:
            seen.append(language)
            return rc

        monkeypatch.setitem(dispatch._STAGE_HANDLERS, "quality", _quality)
        assert dispatch.run_stage("quality", project_dir=tmp_path, local=True) == rc
        assert seen == ["none"]

    @pytest.mark.parametrize("stage", ["test", "build"])
    def test_a_stage_with_nothing_to_run_says_it_was_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str
    ) -> None:
        self._declare(tmp_path)
        said: list[str] = []
        monkeypatch.setattr(dispatch, "info", said.append)
        assert dispatch.run_stage(stage, project_dir=tmp_path) == 0
        assert any(line.startswith(f"{stage} skipped") for line in said), said

    @pytest.mark.parametrize("stage", ["setup", "container", "release", "publish"])
    def test_a_stage_that_ships_something_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str
    ) -> None:
        self._declare(tmp_path)
        said: list[str] = []
        monkeypatch.setattr(dispatch, "error", said.append)
        assert dispatch.run_stage(stage, project_dir=tmp_path) == 1
        assert "needs a language" in said[0]

    def test_an_undeclared_project_fails_and_names_the_setting(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said: list[str] = []
        monkeypatch.setattr(dispatch, "error", said.append)
        assert dispatch.run_stage("test", project_dir=tmp_path) == 1
        assert "`language: none`" in said[0]


class TestAnOwedReasonFailsTheStage:
    """A security gate turned down with no reason fails the quality stage.

    The reader gets the message that names the key and the YAML to paste,
    reported by run_stage, never a traceback.
    """

    @pytest.fixture(autouse=True)
    def _project(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        # run_stage moves the process into the project and caches its config.
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(config_module, "_config_cache", None)
        monkeypatch.setattr(common, "is_github_actions", lambda: False)
        (tmp_path / "pyproject.toml").write_text(
            '[project]\nname = "probe"\nversion = "0.0.0"\n', encoding="utf-8"
        )

    @staticmethod
    def _run(tmp_path: Path, quality: dict[str, object]) -> int:
        (tmp_path / ".hyperi-ci.yaml").write_text(
            yaml.safe_dump({"quality": quality}), encoding="utf-8"
        )
        return dispatch.run_stage("quality", project_dir=tmp_path)

    @staticmethod
    def _errors(monkeypatch: pytest.MonkeyPatch) -> list[str]:
        said: list[str] = []
        monkeypatch.setattr(common, "error", said.append)
        return said

    @staticmethod
    def _annotations(capsys: pytest.CaptureFixture[str]) -> list[str]:
        out = capsys.readouterr().out
        return [
            line
            for line in out.splitlines()
            if line.startswith("::")
            and not line.startswith(("::group::", "::endgroup::"))
        ]

    def test_a_security_gate_down_without_a_reason_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = self._errors(monkeypatch)
        assert self._run(tmp_path, {"alint": "disabled", "gitleaks": "warn"}) == 1
        message = "\n".join(said)
        assert "quality.gitleaks: gitleaks is a security gate" in message
        assert "mode: warn" in message
        assert "reason:" in message

    def test_quality_off_without_a_reason_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = self._errors(monkeypatch)
        assert self._run(tmp_path, {"enabled": False}) == 1
        message = "\n".join(said)
        assert "quality.enabled: false turns off every security gate" in message
        assert "reason:" in message

    def test_quality_off_with_a_reason_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = self._errors(monkeypatch)
        assert self._run(tmp_path, {"enabled": False, "reason": _REASON}) == 0
        assert said == []

    def test_in_ci_the_failure_is_one_error_annotation_on_one_line(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # The annotation reaches the run summary, where a folded log group
        # cannot hide it, and a raw newline would end the command early.
        monkeypatch.setattr(common, "is_github_actions", lambda: True)
        said = self._errors(monkeypatch)
        assert self._run(tmp_path, {"alint": "disabled", "gitleaks": "warn"}) == 1
        annotations = self._annotations(capsys)
        assert len(annotations) == 1, annotations
        assert annotations[0].startswith(f"::error title={_OWED_TITLE}::")
        assert "quality.gitleaks" in annotations[0]
        assert "%0A" in annotations[0]
        # Under GitHub Actions the logger's own line is a second annotation.
        assert said == []


class TestLocalGatesCloseTheCiOnlyHole:
    """A gate that runs only as a CI job makes a local green a lie. A repo
    declares those commands and gets them back in `hyperi-ci check`."""

    @staticmethod
    def _config(gates: object) -> CIConfig:
        return CIConfig(_raw={"quality": {"local_gates": gates}})

    def test_no_declaration_is_a_clean_no_op(self) -> None:
        assert dispatch._run_local_gates(CIConfig(_raw={})) == 0

    def test_a_passing_gate_returns_zero(self) -> None:
        assert (
            dispatch._run_local_gates(
                self._config([{"name": "ok", "command": ["true"]}])
            )
            == 0
        )

    def test_a_failing_gate_fails_the_check(self) -> None:
        """The whole point: CI would have failed, so the local check must."""
        assert (
            dispatch._run_local_gates(
                self._config([{"name": "boom", "command": ["false"]}])
            )
            != 0
        )

    def test_a_malformed_entry_fails_loudly_rather_than_skipping(self) -> None:
        """A silently skipped gate is the defect this exists to close."""
        assert dispatch._run_local_gates(self._config([{"name": "no command"}])) == 1
        assert dispatch._run_local_gates(self._config([{"command": ["true"]}])) == 1
        assert dispatch._run_local_gates(self._config(["not-a-mapping"])) == 1

    def test_the_first_failure_stops_the_rest(self) -> None:
        gates = [
            {"name": "first", "command": ["false"]},
            {"name": "second", "command": ["true"]},
        ]
        assert dispatch._run_local_gates(self._config(gates)) != 0

    def test_this_repo_declares_its_two_ci_only_gates(self) -> None:
        """versions SSOT and workflow interfaces are blocking jobs in ci.yml
        with no other local path. Read by PATH, not `load_config()`, which
        resolves against the working directory and made this pass alone and
        fail in the suite."""
        root = Path(__file__).resolve().parents[2]
        declared = yaml.safe_load(
            (root / ".hyperi-ci.yaml").read_text(encoding="utf-8")
        )["quality"]["local_gates"]
        assert {g["name"] for g in declared} == {
            "version SSOT",
            "workflow interfaces",
        }
