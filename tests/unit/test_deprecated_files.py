# Project:   HyperI CI
# File:      tests/unit/test_deprecated_files.py
# Purpose:   Tests for the config-driven deprecated-file hygiene nudge
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
from pathlib import Path

import pytest

from hyperi_ci import common
from hyperi_ci.quality import deprecated_files as dep
from hyperi_ci.versions import runtime_version


def test_table_loads_and_lists_releaserc_yaml() -> None:
    # The packaged table is the SSoT for "files hyperi-ci no longer wants".
    paths = {e["path"] for e in dep._load_table()}
    assert ".releaserc.yaml" in paths
    assert ".releaserc.yml" in paths


def test_scan_clean_repo_is_empty(tmp_path: Path) -> None:
    assert dep.scan(tmp_path) == []


def test_scan_flags_deprecated_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".releaserc.yaml").write_text("branches: [main]\n", encoding="utf-8")
    monkeypatch.setattr(common, "is_github_actions", lambda: False)
    assert dep.scan(tmp_path) == [".releaserc.yaml"]


def test_scan_reports_every_present_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".releaserc.yaml").write_text("x: 1\n", encoding="utf-8")
    (tmp_path / ".releaserc.yml").write_text("x: 1\n", encoding="utf-8")
    monkeypatch.setattr(common, "is_github_actions", lambda: False)
    assert set(dep.scan(tmp_path)) == {".releaserc.yaml", ".releaserc.yml"}


def test_scan_emits_one_github_annotation_under_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The annotation reaches the run summary; a logger warning there would be
    # a second annotation for the same file.
    said: list[str] = []
    (tmp_path / ".releaserc.yaml").write_text("x: 1\n", encoding="utf-8")
    monkeypatch.setattr(common, "is_github_actions", lambda: True)
    monkeypatch.setattr(common, "warn", said.append)
    fired = dep.scan(tmp_path)
    out = capsys.readouterr().out
    assert fired == [".releaserc.yaml"]
    warnings = [line for line in out.splitlines() if line.startswith("::warning")]
    assert len(warnings) == 1, out
    assert warnings[0].startswith("::warning title=hyperi-ci deprecated file::")
    assert ".releaserc.yaml" in warnings[0]
    assert said == []


def test_scan_is_a_log_line_off_github_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    said: list[str] = []
    (tmp_path / ".releaserc.yaml").write_text("x: 1\n", encoding="utf-8")
    monkeypatch.setattr(common, "is_github_actions", lambda: False)
    monkeypatch.setattr(common, "warn", said.append)
    dep.scan(tmp_path)
    assert "::warning" not in capsys.readouterr().out
    assert len(said) == 1, said
    assert ".releaserc.yaml" in said[0]


def test_missing_table_is_nonfatal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A missing/unreadable table must never raise - it is a nudge, not a gate.
    monkeypatch.setattr(dep, "_TABLE_PATH", tmp_path / "does-not-exist.yaml")
    assert dep.scan(tmp_path) == []


def test_malformed_table_is_nonfatal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Unparseable YAML (yaml.YAMLError, NOT a ValueError) must not raise.
    bad = tmp_path / "bad.yaml"
    bad.write_text("files: [unclosed\n", encoding="utf-8")
    monkeypatch.setattr(dep, "_TABLE_PATH", bad)
    assert dep.scan(tmp_path) == []


def test_non_mapping_table_is_nonfatal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Valid YAML but a top-level list (not a mapping) must not crash on .get().
    listy = tmp_path / "list.yaml"
    listy.write_text("- a\n- b\n", encoding="utf-8")
    monkeypatch.setattr(dep, "_TABLE_PATH", listy)
    assert dep.scan(tmp_path) == []


@pytest.mark.parametrize(
    ("workflow", "warned"),
    [
        # hyperi-ai: installs and runs its own semantic-release on its config.
        (
            "      - name: Run semantic-release\n        run: npx semantic-release\n",
            False,
        ),
        # dfe-docker: predict-version installs the central config first.
        (
            "      - uses: hyperi-io/hyperi-ci/.github/actions/predict-version@main\n"
            "      - run: semantic-release --repository-url x\n",
            True,
        ),
        # A consumer calling a language workflow runs nothing itself.
        ("    uses: hyperi-io/hyperi-ci/.github/workflows/rust-ci.yml@main\n", True),
        # A comment naming semantic-release is not a run.
        ("      # semantic-release tags main\n      - run: make test\n", True),
    ],
)
def test_releaserc_is_live_when_a_workflow_runs_its_own_release(
    tmp_path: Path, workflow: str, warned: bool
) -> None:
    (tmp_path / ".releaserc.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "release.yml").write_text(
        "jobs:\n  r:\n    steps:\n" + workflow, encoding="utf-8"
    )
    assert (".releaserc.json" in dep.scan(tmp_path)) is warned


_FLOOR = runtime_version("python")


@pytest.mark.parametrize(
    ("uvx_line", "expected"),
    [
        pytest.param(f"uvx --python {_FLOOR} hyperi-ci check-commit", None, id="floor"),
        pytest.param("uvx --python 3.14 hyperi-ci check-commit", "3.14", id="old-pin"),
        pytest.param("uvx --python=3.13 hyperi-ci check-commit", "3.13", id="equals"),
        pytest.param("uvx hyperi-ci check-commit", "none", id="unpinned"),
        pytest.param("hyperi-ci check-commit", None, id="no-uvx"),
    ],
)
def test_stale_commit_hook_names_an_old_uvx_pin(
    tmp_path: Path, uvx_line: str, expected: str | None
) -> None:
    """An old pin resolves an old hyperi-ci, which checks commits by old rules."""
    hook = tmp_path / ".githooks" / "commit-msg"
    hook.parent.mkdir()
    hook.write_text(
        "elif command -v uvx >/dev/null 2>&1; then\n"
        f'    {uvx_line} "$1"\n'
        'echo "hyperi-ci not found"\n',
        encoding="utf-8",
    )
    assert dep.stale_commit_hook(tmp_path) == expected


def test_no_commit_hook_is_not_stale(tmp_path: Path) -> None:
    assert dep.stale_commit_hook(tmp_path) is None


def test_scan_flags_a_stale_commit_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said: list[str] = []
    hook = tmp_path / ".githooks" / "commit-msg"
    hook.parent.mkdir()
    hook.write_text('uvx --python 3.14 hyperi-ci check-commit "$1"\n')
    monkeypatch.setattr(common, "is_github_actions", lambda: False)
    monkeypatch.setattr(common, "warn", said.append)
    assert dep.scan(tmp_path) == [".githooks/commit-msg"]
    assert "init --only .githooks/commit-msg" in said[0]


def test_the_hook_init_writes_is_not_stale(tmp_path: Path) -> None:
    from hyperi_ci.init import init_project

    (tmp_path / "pyproject.toml").write_text("[project]\n")
    init_project(tmp_path, only=[dep.COMMIT_HOOK])
    assert dep.stale_commit_hook(tmp_path) is None
