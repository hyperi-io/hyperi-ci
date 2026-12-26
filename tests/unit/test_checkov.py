# Project:   HyperI CI
# File:      tests/unit/test_checkov.py
# Purpose:   Tests for the Checkov IaC security advisory
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for hyperi_ci.quality.checkov."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from hyperi_ci.config import CIConfig
from hyperi_ci.quality import checkov
from hyperi_ci.quality import findings as fdg
from hyperi_ci.versions import tool_field

_SKIP = "HYPERCI_QUALITY_SKIP"

_SARIF = json.dumps(
    {
        "runs": [
            {
                "tool": {"driver": {"name": "checkov", "rules": []}},
                "results": [
                    {
                        "ruleId": "CKV_K8S_20",
                        "level": "error",
                        "message": {"text": "containers should not run as root"},
                        "locations": [
                            {
                                "physicalLocation": {
                                    "artifactLocation": {"uri": "chart/deploy.yaml"}
                                }
                            }
                        ],
                    }
                ],
            }
        ]
    }
)


def _cfg(raw: dict | None = None) -> CIConfig:
    return CIConfig(_raw=raw or {})


def _stub(
    monkeypatch: pytest.MonkeyPatch, sarif_text: str, *, has_tool: bool = True
) -> dict:
    """Stub the checkov invocation; write the sarif the module will read back."""
    captured: dict = {}
    monkeypatch.setattr(checkov, "_base_cmd", lambda: ["checkov"] if has_tool else None)

    def _run(cmd, **kw):  # noqa: ANN001, ANN003
        captured["cmd"] = cmd
        # Emulate checkov writing results_sarif.sarif into --output-file-path.
        out_idx = cmd.index("--output-file-path") + 1
        (Path(cmd[out_idx]) / "results_sarif.sarif").write_text(
            sarif_text, encoding="utf-8"
        )
        return SimpleNamespace(stdout="", returncode=0)

    monkeypatch.setattr(checkov, "run_cmd", _run)
    return captured


def test_base_cmd_runs_on_the_pinned_interpreter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # pycares 4.x has no wheel past cp314, so checkov on 3.15 builds C and fails.
    seen: dict = {}

    def _resolve(cmd: list[str], **kw: str) -> list[str]:
        seen.update(kw)
        return cmd

    monkeypatch.setattr(checkov, "resolve_tool_cmd", _resolve)
    checkov._base_cmd()
    assert seen["python"] == tool_field("checkov", "python") == "3.14"


class TestRun:
    def test_disabled(self, tmp_path: Path) -> None:
        assert checkov.run(tmp_path, _cfg({"quality": {"checkov": "disabled"}})) == 0

    def test_missing_tool_warn_skips(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _stub(monkeypatch, "", has_tool=False)
        assert checkov.run(tmp_path, _cfg()) == 0

    def test_warn_default_never_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _stub(monkeypatch, _SARIF)
        assert checkov.run(tmp_path, _cfg()) == 0

    def test_blocking_fails_on_findings(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _stub(monkeypatch, _SARIF)
        assert checkov.run(tmp_path, _cfg({"quality": {"checkov": "blocking"}})) == 1

    def test_clean_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _stub(
            monkeypatch, json.dumps({"runs": [{"tool": {"driver": {}}, "results": []}]})
        )
        assert checkov.run(tmp_path, _cfg({"quality": {"checkov": "blocking"}})) == 0

    def test_default_frameworks_and_skips(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured = _stub(monkeypatch, _SARIF)
        checkov.run(tmp_path, _cfg())
        cmd = captured["cmd"]
        assert "kubernetes" in cmd and "terraform" in cmd
        assert "--soft-fail" in cmd
        # Default worktree skip-path present.
        assert any(".worktrees" in c for c in cmd)

    def test_config_skip_checks(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured = _stub(monkeypatch, _SARIF)
        checkov.run(tmp_path, _cfg({"quality": {"checkov": {"skip": ["CKV_K8S_1"]}}}))
        cmd = captured["cmd"]
        assert "--skip-check" in cmd and "CKV_K8S_1" in cmd

    def test_force_skip_disables(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(_SKIP, "checkov")
        assert checkov.run(tmp_path, _cfg()) == 0

    def test_strict_upgrades_warn_to_blocking(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # --strict (HYPERCI_QUALITY_STRICT) escalates the default `warn` Checkov
        # to blocking, so a finding now fails.
        monkeypatch.setenv("HYPERCI_QUALITY_STRICT", "1")
        _stub(monkeypatch, _SARIF)
        assert checkov.run(tmp_path, _cfg()) == 1


class TestNoReport:
    def test_the_warning_quotes_the_cause_above_the_hint(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(checkov, "_base_cmd", lambda: ["checkov"])
        stderr = (
            "Resolved 96 packages\n"
            "error: Failed to build `pyyaml==5.4.1`\n"
            "hint: Build failures usually indicate a problem with the package\n"
        )
        monkeypatch.setattr(
            checkov,
            "run_cmd",
            lambda cmd, **kw: SimpleNamespace(stdout="", stderr=stderr, returncode=1),
        )
        said: list[str] = []
        monkeypatch.setattr(checkov, "warn", said.append)
        assert checkov.run(tmp_path, _cfg()) == 0
        assert "Failed to build `pyyaml==5.4.1`" in said[0]

    def test_blocking_fails_on_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(checkov, "_base_cmd", lambda: ["checkov"])
        monkeypatch.setattr(
            checkov,
            "run_cmd",
            lambda cmd, **kw: SimpleNamespace(stdout="", stderr="boom", returncode=2),
        )
        cfg = _cfg({"quality": {"checkov": "blocking"}})
        assert checkov.run(tmp_path, cfg) == 1

    @pytest.mark.parametrize(("mode", "rc"), [("warn", 0), ("blocking", 1)])
    def test_a_report_that_is_not_sarif_is_not_a_clean_pass(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, rc: int
    ) -> None:
        _stub(monkeypatch, "a new report format")
        assert checkov.run(tmp_path, _cfg({"quality": {"checkov": mode}})) == rc


def _chart(root: Path, chart_dir: str) -> None:
    chart = root / chart_dir if chart_dir else root
    (chart / "templates").mkdir(parents=True)
    (chart / "Chart.yaml").write_text("name: web\n", encoding="utf-8")
    (chart / "templates" / "deployment.yaml").write_text("", encoding="utf-8")


def _finding(path: str) -> fdg.Finding:
    return fdg.Finding("checkov", path, 3, "warning", "CKV_K8S_31", "seccomp")


class TestInTree:
    """A rendered-template finding points at the template in the repo."""

    @pytest.mark.parametrize(
        ("chart_dir", "reported", "expected"),
        [
            # helm template writes <chart dir>/<chart name>/templates/...
            (
                "chart",
                "tmps6jyk9ar/chart/web/templates/deployment.yaml",
                "chart/templates/deployment.yaml",
            ),
            (
                "",
                "tmpab12cd34/web/templates/deployment.yaml",
                "templates/deployment.yaml",
            ),
            (
                "charts/app",
                "/tmp/x/tmpab12cd34/charts/app/web/templates/deployment.yaml",
                "charts/app/templates/deployment.yaml",
            ),
        ],
        ids=["a-subdirectory", "the-root", "a-nested-charts-directory"],
    )
    def test_a_chart_path(
        self, tmp_path: Path, chart_dir: str, reported: str, expected: str
    ) -> None:
        _chart(tmp_path, chart_dir)
        assert checkov._in_tree(_finding(reported), tmp_path).path == expected

    def test_a_repo_path_is_left_alone(self, tmp_path: Path) -> None:
        (tmp_path / "manifests").mkdir()
        (tmp_path / "manifests" / "cm.yaml").write_text("", encoding="utf-8")
        found = checkov._in_tree(_finding("manifests/cm.yaml"), tmp_path)
        assert found.path == "manifests/cm.yaml"

    def test_an_unknown_path_is_kept(self, tmp_path: Path) -> None:
        found = checkov._in_tree(_finding("tmpab/elsewhere/x.yaml"), tmp_path)
        assert found.path == "tmpab/elsewhere/x.yaml"
