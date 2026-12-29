# Project:   HyperI CI
# File:      tests/unit/test_actionlint.py
# Purpose:   Tests for the actionlint workflow lint
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for hyperi_ci.quality.actionlint."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from hyperi_ci import tools
from hyperi_ci.config import CIConfig
from hyperi_ci.quality import actionlint
from hyperi_ci.quality import findings as fdg

_EXPR = {
    "message": 'property "nope" is not defined in object type',
    "filepath": ".github/workflows/ci.yml",
    "line": 12,
    "kind": "expression",
}
_SC_INFO = {
    "message": "shellcheck reported issue in this script: SC2086:info:1:6: Double quote",
    "filepath": ".github/workflows/ci.yml",
    "line": 20,
    "kind": "shellcheck",
}


@pytest.mark.parametrize(
    ("item", "level", "rule", "url_tail"),
    [
        (_EXPR, "error", "expression", "checks.md#expression"),
        (_SC_INFO, "notice", "SC2086", "wiki/SC2086"),
        (
            {**_SC_INFO, "message": "SC2005:warning:1:1: x"},
            "warning",
            "SC2005",
            "SC2005",
        ),
        ({**_SC_INFO, "message": "no code here"}, "error", "shellcheck", "#shellcheck"),
    ],
)
def test_finding_maps_kind_and_shellcheck_severity(
    item: dict, level: str, rule: str, url_tail: str
) -> None:
    found = actionlint.finding(item)
    assert (found.level, found.rule, found.line) == (level, rule, item["line"])
    assert found.url.endswith(url_tail)
    assert found.path == ".github/workflows/ci.yml"


@pytest.mark.parametrize(
    ("stdout", "found"),
    [("[]", []), ('["x"]', []), ("", None), ("not json", None), ("{}", None)],
)
def test_parse_tells_no_findings_from_malformed_output(
    stdout: str, found: list | None
) -> None:
    assert actionlint.parse(stdout) == found


@pytest.mark.parametrize(
    ("own", "label", "known"),
    [
        (None, "ubuntu-24.04-arm", True),
        (None, "ubuntu-26.04", True),
        (None, "arc-native-8x16", True),
        (None, "my-box", False),
        ("self-hosted-runner:\n  labels: [my-box]\n", "my-box", True),
        ("{}\n", "ubuntu-24.04-arm", True),
    ],
    ids=[
        "map-github-label",
        "newer-github-label",
        "map-arc-label",
        "unknown",
        "repo-config",
        "empty-config",
    ],
)
def test_known_labels(tmp_path: Path, own: str | None, label: str, known: bool) -> None:
    if own is not None:
        (tmp_path / ".github").mkdir()
        (tmp_path / ".github" / "actionlint.yaml").write_text(own, encoding="utf-8")
    assert (label in actionlint.known_labels(tmp_path)) is known


def test_discover_takes_yml_and_yaml_only(tmp_path: Path) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    for name in ("b.yml", "a.yaml", "README.md"):
        (workflows / name).write_text("x", encoding="utf-8")
    assert [p.name for p in actionlint.discover_workflows(tmp_path)] == [
        "a.yaml",
        "b.yml",
    ]
    assert actionlint.discover_workflows(tmp_path / "none") == []


@pytest.mark.parametrize(
    ("mode", "items", "returncode", "ci", "rc"),
    [
        pytest.param(None, [_EXPR], 1, False, 0, id="default-warn-never-fails"),
        pytest.param("blocking", [_EXPR], 1, False, 1, id="blocking-error-fails"),
        pytest.param("blocking", [_SC_INFO], 1, False, 0, id="blocking-notice-passes"),
        pytest.param("blocking", [], 0, False, 0, id="clean"),
        pytest.param("blocking", None, 3, True, 1, id="tool-error-fails-in-ci"),
        pytest.param("disabled", [_EXPR], 1, False, 0, id="disabled"),
    ],
)
def test_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str | None,
    items: list[dict] | None,
    returncode: int,
    ci: bool,
    rc: int,
) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text("on: push\n", encoding="utf-8")
    stdout = "" if items is None else json.dumps(items)
    monkeypatch.setattr(actionlint, "ci_binary", lambda _name: "/usr/bin/actionlint")
    monkeypatch.setattr(
        fdg,
        "run_cmd",
        lambda *a, **k: SimpleNamespace(stdout=stdout, returncode=returncode),
    )
    monkeypatch.setattr(fdg, "is_ci", lambda: ci)
    raw = {"quality": {"actionlint": mode}} if mode else {}
    assert actionlint.run(CIConfig(_raw=raw), root=tmp_path) == rc


_NO_BODY = 'step must run script with "run" section or run action with "uses" section'
_STEPS = """\
jobs:
  a:
    steps:
      - name: Stop

        # A comment
        cancel: record
      - wait: [record]
      - wait-all:
      -
        parallel:
          - run: echo
      - name: Record
        background: true
      - name: Empty
        env: { wait: "no" }
      - name: "wrapped
        wait: no"
"""


@pytest.mark.parametrize(
    ("line", "kind", "message", "dropped"),
    [
        (1, "syntax-check", 'unexpected key "background" for step to run', True),
        (1, "syntax-check", 'unexpected key "backgroud" for step to run', False),
        (1, "syntax-check", 'unexpected key "wait" for step to run', False),
        (1, "syntax-check", 'unexpected key "background" for "job" section', False),
        (1, "syntax-check", 'unexpected key "cancel" for "concurrency" section', False),
        (4, "syntax-check", _NO_BODY, True),
        (8, "syntax-check", _NO_BODY, True),
        (9, "syntax-check", _NO_BODY, True),
        (11, "syntax-check", _NO_BODY, True),
        (13, "syntax-check", _NO_BODY, False),
        (15, "syntax-check", _NO_BODY, False),
        (17, "syntax-check", _NO_BODY, False),
        (99, "syntax-check", _NO_BODY, False),
        (None, "syntax-check", _NO_BODY, False),
        (4, "expression", _NO_BODY, False),
    ],
)
def test_only_the_parallel_step_keys_are_let_through(
    tmp_path: Path, line: int | None, kind: str, message: str, dropped: bool
) -> None:
    (tmp_path / "ci.yml").write_text(_STEPS, encoding="utf-8")
    item = {"message": message, "filepath": "ci.yml", "line": line, "kind": kind}
    found = actionlint.finding(item)
    assert actionlint.on_a_parallel_step(found, tmp_path) is dropped


@pytest.mark.parametrize(("key", "rc"), [("background", 0), ("backgroud", 1)])
def test_run_passes_a_parallel_step_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str, rc: int
) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(_STEPS, encoding="utf-8")
    message = f'unexpected key "{key}" for step to run shell command'
    item = {**_EXPR, "message": message, "kind": "syntax-check"}
    monkeypatch.setattr(actionlint, "ci_binary", lambda _name: "/usr/bin/actionlint")
    result = SimpleNamespace(stdout=json.dumps([item]), returncode=1)
    monkeypatch.setattr(fdg, "run_cmd", lambda *a, **k: result)
    config = CIConfig(_raw={"quality": {"actionlint": "blocking"}})
    assert actionlint.run(config, root=tmp_path) == rc


@pytest.mark.parametrize(("ci", "rc"), [(True, 0), (False, 0)])
def test_a_missing_binary_at_warn_never_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ci: bool, rc: int
) -> None:
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text("x", encoding="utf-8")
    monkeypatch.setattr(actionlint, "ci_binary", lambda _name: None)
    monkeypatch.setattr(tools, "is_ci", lambda: ci)
    assert actionlint.run(CIConfig(_raw={}), root=tmp_path) == rc
