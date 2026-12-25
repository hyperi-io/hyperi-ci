# Project:   HyperI CI
# File:      tests/unit/test_blocked_words.py
# Purpose:   Tests for the blocked-words gate
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import json
from pathlib import Path

import pytest

from hyperi_ci.ci_env import CI_ENV_VARS
from hyperi_ci.config import load_config
from hyperi_ci.quality import blocked_words as bw
from tests.git_helpers import commit, git, init_repo

# Invented names, so the test tree never holds a real customer.
WORDS = "Acmecorp, Globex\n# a comment\n\n  initech  "


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(WORDS, ["acmecorp", "globex", "initech"], id="mixed"),
        pytest.param("", [], id="empty"),
        pytest.param("# only a comment\n , ,\n", [], id="no-entries"),
    ],
)
def test_parse_words(text: str, expected: list[str]) -> None:
    assert bw.parse_words(text) == expected


def test_load_words_prefers_the_env_var_then_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = tmp_path / "blocked-words"
    monkeypatch.delenv(bw.ENV_VAR, raising=False)
    assert bw.load_words(local) == []
    local.write_text("Globex\n", encoding="utf-8")
    assert bw.load_words(local) == ["globex"]
    monkeypatch.setenv(bw.ENV_VAR, "Acmecorp")
    assert bw.load_words(local) == ["acmecorp"]


@pytest.mark.parametrize(
    ("excluded", "expected"),
    [
        pytest.param([], ["notes.txt:1", "third/data/a.json:2"], id="none"),
        pytest.param(["third/data"], ["notes.txt:1"], id="directory"),
        pytest.param(["third/data/a.json"], ["notes.txt:1"], id="file"),
        pytest.param(
            ["third/dat"], ["notes.txt:1", "third/data/a.json:2"], id="prefix"
        ),
        pytest.param(["absent"], ["notes.txt:1", "third/data/a.json:2"], id="no-match"),
    ],
)
def test_scan_files_leaves_out_excluded_paths(
    tmp_path: Path, excluded: list[str], expected: list[str]
) -> None:
    repo = init_repo(tmp_path / "repo")
    (repo / "notes.txt").write_text("globex\n", encoding="utf-8")
    (repo / "third" / "data").mkdir(parents=True)
    (repo / "third" / "data" / "a.json").write_text("{\n acmecorp\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "chore: data")
    assert bw.scan_files(bw.parse_words(WORDS), repo, excluded) == expected


PRIVATE = {"private": True}


def _pr_event(
    tmp_path: Path,
    base: str,
    title: str,
    body: str,
    repository: dict | None = PRIVATE,
) -> Path:
    payload = tmp_path / "event.json"
    payload.write_text(
        json.dumps(
            {
                "pull_request": {
                    "base": {"sha": base},
                    "title": title,
                    "body": body,
                },
                "repository": repository,
            }
        ),
        encoding="utf-8",
    )
    return payload


@pytest.mark.parametrize(
    ("words", "mode", "file_text", "message", "title", "body", "rc", "hit"),
    [
        pytest.param(WORDS, None, "clean\n", "fix: clean", "t", "b", 0, "", id="clean"),
        pytest.param(
            WORDS,
            None,
            "a\nfor ACMECORP\n",
            "fix: x",
            "t",
            "b",
            1,
            "notes.txt:2",
            id="file-any-case",
        ),
        pytest.param(
            WORDS, None, "a\n", "fix: for globex", "t", "b", 1, "commit ", id="message"
        ),
        pytest.param(
            WORDS, None, "a\n", "fix: x", "Initech fix", "b", 1, "PR title", id="title"
        ),
        pytest.param(
            WORDS,
            None,
            "a\n",
            "fix: x",
            "t",
            "see globex-prod",
            1,
            "PR body",
            id="body-substring",
        ),
        pytest.param(
            WORDS,
            "warn",
            "acmecorp\n",
            "fix: x",
            "t",
            "b",
            0,
            "notes.txt:1",
            id="warn-mode",
        ),
        pytest.param("", None, "acmecorp\n", "fix: x", "t", "b", 0, "", id="no-list"),
    ],
)
def test_run(  # noqa: PLR0913
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    words: str,
    mode: str | None,
    file_text: str,
    message: str,
    title: str,
    body: str,
    rc: int,
    hit: str,
) -> None:
    repo = init_repo(tmp_path / "repo")
    base = commit(repo, "chore: base")
    (repo / "notes.txt").write_text(file_text, encoding="utf-8")
    if mode:
        (repo / ".hyperi-ci.yaml").write_text(
            f"quality:\n  blocked_words:\n    mode: {mode}\n    reason: test\n",
            encoding="utf-8",
        )
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", message)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(_pr_event(tmp_path, base, title, body)))
    monkeypatch.setenv(bw.ENV_VAR, words)
    monkeypatch.setattr(bw, "LOCAL_FILE", tmp_path / "absent")
    lines: list[str] = []
    for name in ("info", "success", "warn", "error"):
        monkeypatch.setattr(bw, name, lines.append)

    assert bw.run(load_config(reload=True, project_dir=repo), root=repo) == rc
    shown = "\n".join(lines)
    assert hit in shown
    # A finding names the place, never the word.
    assert not any(w in shown.lower() for w in bw.parse_words(WORDS))


@pytest.mark.parametrize(
    ("tool", "message", "rc", "shown"),
    [
        pytest.param(
            "blocked-words", "fix: x", 0, "third not scanned (upstream)", id="ignored"
        ),
        pytest.param("semgrep", "fix: x", 1, "third/a.txt:1", id="other-tool"),
        pytest.param(
            "blocked-words", "fix: globex", 1, "commit ", id="commit-still-scanned"
        ),
    ],
)
def test_run_honours_ignore_entries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
    message: str,
    rc: int,
    shown: str,
) -> None:
    repo = init_repo(tmp_path / "repo")
    base = commit(repo, "chore: base")
    (repo / "third").mkdir()
    (repo / "third" / "a.txt").write_text("acmecorp\n", encoding="utf-8")
    (repo / ".hyperi-ci.yaml").write_text(
        f"quality:\n  ignore:\n    - tool: {tool}\n      id: third\n      reason: upstream\n",
        encoding="utf-8",
    )
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", message)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(_pr_event(tmp_path, base, "t", "b")))
    monkeypatch.setenv(bw.ENV_VAR, WORDS)
    lines: list[str] = []
    for name in ("info", "success", "warn", "error"):
        monkeypatch.setattr(bw, name, lines.append)

    assert bw.run(load_config(reload=True, project_dir=repo), root=repo) == rc
    assert shown in "\n".join(lines)


@pytest.mark.parametrize(
    ("ci", "repository", "places_shown"),
    [
        pytest.param(True, {"private": False}, False, id="public"),
        pytest.param(True, None, False, id="payload-without-a-repo"),
        pytest.param(True, {}, False, id="visibility-missing"),
        pytest.param(True, PRIVATE, True, id="private"),
        pytest.param(False, {"private": False}, True, id="local"),
    ],
)
@pytest.mark.parametrize("mode", ["blocking", "warn"])
def test_run_leaves_places_out_of_a_public_log(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    ci: bool,
    repository: dict | None,
    places_shown: bool,
) -> None:
    repo = init_repo(tmp_path / "repo")
    base = commit(repo, "chore: base")
    (repo / "notes.txt").write_text("a\nacmecorp\n", encoding="utf-8")
    (repo / ".hyperi-ci.yaml").write_text(
        f"quality:\n  blocked_words:\n    mode: {mode}\n    reason: test\n",
        encoding="utf-8",
    )
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "fix: for globex")
    sha = git(repo, "rev-parse", "HEAD")[:8]
    event = _pr_event(tmp_path, base, "Initech fix", "see globex", repository)
    monkeypatch.chdir(repo)
    for name in CI_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    if ci:
        monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv(bw.ENV_VAR, WORDS)
    lines: list[str] = []
    for name in ("info", "success", "warn", "error"):
        monkeypatch.setattr(bw, name, lines.append)

    rc = bw.run(load_config(reload=True, project_dir=repo), root=repo)
    assert rc == (1 if mode == "blocking" else 0)
    shown = "\n".join(lines)
    for hit in ("notes.txt:2", f"commit {sha}", "PR title names", "PR body names"):
        assert (hit in shown) is places_shown
    assert "4 place(s)" in shown


@pytest.mark.parametrize(
    ("payload", "how"),
    [
        pytest.param({"repository": {"fork": False}}, "warn", id="our-repo"),
        pytest.param({"repository": {"fork": True}}, "info", id="a-fork"),
        pytest.param(
            {"pull_request": {"head": {"repo": {"fork": True}}}}, "notice", id="fork-pr"
        ),
        pytest.param(
            {"pull_request": {"head": {"repo": None}}}, "warn", id="deleted-head-repo"
        ),
    ],
)
def test_a_missing_list_is_reported_to_whoever_can_act(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: dict, how: str
) -> None:
    event = tmp_path / "event.json"
    event.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.delenv(bw.ENV_VAR, raising=False)
    monkeypatch.setattr(bw, "LOCAL_FILE", tmp_path / "absent")
    monkeypatch.setattr(bw, "is_ci", lambda: True)
    said: list[str] = []
    for name in ("info", "warn"):
        monkeypatch.setattr(bw, name, lambda _msg, name=name: said.append(name))
    monkeypatch.setattr(bw, "announce", lambda *_a, level: said.append(level))
    assert bw.run(load_config(reload=True, project_dir=tmp_path), root=tmp_path) == 0
    assert said == [how]
