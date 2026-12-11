# Project:   HyperI CI
# File:      tests/unit/test_runner_rules.py
# Purpose:   Tests for the workflow runner rules (a lint-iac check)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for hyperi_ci.quality.runner_rules."""

from pathlib import Path

import pytest

from hyperi_ci.config import CIConfig
from hyperi_ci.quality import runner_rules

_MAP = (
    "${{ fromJSON(vars.HYPERCI_RUNNERS || '{}')[(github.event.pull_request.head.repo"
    ".fork || github.event.repository.visibility == 'public') && 'public' || "
    "'private']['linux-x64'].light }}"
)


def _cfg(**quality: object) -> CIConfig:
    return CIConfig(_raw={"quality": quality} if quality else {})


def _rules(line: str) -> set[str]:
    code, comment = runner_rules.split_comment(line)
    return {rule for rule, _ in runner_rules.check_line(code, comment)}


def _workflow(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / ".github" / "workflows" / "ci.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (f"    runs-on: {_MAP}", set()),
        ("    runs-on: ${{ inputs.runner }}", set()),
        (
            "    runs-on: ubuntu-24.04  # runner-literal: links against this glibc",
            set(),
        ),
        ("    runs-on: arc-native-8x16  # runner-literal: GPU pool only", set()),
        ("      - run: docker build -t arc-native-cache .", set()),
        ("      - name: Build nscloud-image", set()),
        ("    name: arc-runner-canary", set()),
        ("      - 'containers/arc-runner/**'", set()),
        ("      - nscloud-cache-dir/", set()),
        ("#   runs-on: ubuntu-latest", set()),
        ("      - uses: actions/checkout@v6  # ubuntu-latest", set()),
        (
            "    runs-on: ${{ vars.GH_RUNNER_DEFAULT || 'ubuntu-latest' }}",
            {"runner/variable", "runner/latest-label"},
        ),
        (
            "    runs-on: ${{ vars.GH_RUNNER_PYTHON }}  # runner-literal: legacy",
            {"runner/variable"},
        ),
        (
            "    runs-on: ${{ github.event.repository.private && 'arc-vanilla-4x8'"
            " || 'ubuntu-24.04' }}",
            {"runner/private-flag"},
        ),
        ("    runs-on: ubuntu-latest", {"runner/latest-label"}),
        ('    runs-on: "macos-latest"', {"runner/latest-label"}),
        ("        os: [ubuntu-latest, windows-latest]", {"runner/latest-label"}),
        ("    runs-on: arc-native-8x16", {"runner/self-hosted-literal"}),
        (
            "    runs-on: arc-native-8x16  # runner-literal:",
            {"runner/self-hosted-literal"},
        ),
        (
            "        runner: nscloud-ubuntu-24.04-arm64-4x16",
            {"runner/self-hosted-literal"},
        ),
        ("          - arc-vanilla-4x8", {"runner/self-hosted-literal"}),
        (
            '          - "nscloud-macos-tahoe-arm64-6x14"',
            {"runner/self-hosted-literal"},
        ),
        ("    runs-on: [self-hosted, arc-native-4x8]", {"runner/self-hosted-literal"}),
    ],
)
def test_check_line(line: str, expected: set[str]) -> None:
    assert _rules(line) == expected


@pytest.mark.parametrize(
    ("line", "code", "comment"),
    [
        ("runs-on: x # why", "runs-on: x ", " why"),
        ('run: echo "a # b"', 'run: echo "a # b"', ""),
        ("run: echo 'a # b' # c", "run: echo 'a # b' ", " c"),
        ("run: echo a#b", "run: echo a#b", ""),
        ("# whole line", "", " whole line"),
        ("", "", ""),
    ],
)
def test_split_comment(line: str, code: str, comment: str) -> None:
    assert runner_rules.split_comment(line) == (code, comment)


class TestScan:
    def test_finding_points_at_the_line(self, tmp_path: Path) -> None:
        path = _workflow(tmp_path, "jobs:", "  a:", "    runs-on: ubuntu-latest")
        found = runner_rules.scan(path, tmp_path)
        assert [(f.path, f.line, f.rule) for f in found] == [
            (".github/workflows/ci.yml", 3, "runner/latest-label")
        ]

    def test_unreadable_file_is_a_finding(self, tmp_path: Path) -> None:
        found = runner_rules.scan(tmp_path / "missing.yml", tmp_path)
        assert [f.rule for f in found] == ["runner/unreadable"]


class TestRun:
    def test_blocking_fails_on_a_finding(self, tmp_path: Path) -> None:
        path = _workflow(tmp_path, "    runs-on: ubuntu-latest")
        cfg = _cfg(runner_rules="blocking")
        assert runner_rules.run([path], cfg, root=tmp_path) == 1

    def test_blocking_passes_on_the_map(self, tmp_path: Path) -> None:
        path = _workflow(tmp_path, f"    runs-on: {_MAP}")
        cfg = _cfg(runner_rules="blocking")
        assert runner_rules.run([path], cfg, root=tmp_path) == 0

    def test_default_warn_does_not_gate(self, tmp_path: Path) -> None:
        path = _workflow(tmp_path, "    runs-on: ubuntu-latest")
        assert runner_rules.run([path], _cfg(), root=tmp_path) == 0

    def test_disabled_skips(self, tmp_path: Path) -> None:
        path = _workflow(tmp_path, "    runs-on: ubuntu-latest")
        cfg = _cfg(runner_rules="disabled")
        assert runner_rules.run([path], cfg, root=tmp_path) == 0

    def test_no_workflows_is_not_a_failure(self, tmp_path: Path) -> None:
        cfg = _cfg(runner_rules="blocking")
        assert runner_rules.run([], cfg, root=tmp_path) == 0

    @pytest.mark.parametrize(
        ("tool", "path", "code"),
        [
            ("runner-rules", ".github/workflows/ci.yml", 0),
            ("runner-rules", ".github/workflows/other.yml", 1),
            ("blocked-words", ".github/workflows/ci.yml", 1),
        ],
        ids=["ignored-path", "other-path", "other-tool"],
    )
    def test_an_ignored_workflow_is_not_checked(
        self, tmp_path: Path, tool: str, path: str, code: int
    ) -> None:
        workflow = _workflow(tmp_path, "    runs-on: ubuntu-latest")
        ignore = [{"tool": tool, "id": path, "reason": "upstream's file in a fork"}]
        cfg = _cfg(runner_rules="blocking", ignore=ignore)
        assert runner_rules.run([workflow], cfg, root=tmp_path) == code


def test_own_workflows_follow_the_rules() -> None:
    root = Path(__file__).resolve().parents[2]
    workflows = sorted((root / ".github" / "workflows").glob("*.yml"))
    found = [f for path in workflows for f in runner_rules.scan(path, root)]
    assert found == []
