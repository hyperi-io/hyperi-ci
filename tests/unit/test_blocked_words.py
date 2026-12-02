# Project:   HyperI CI
# File:      tests/unit/test_blocked_words.py
# Purpose:   Tests for the blocked-words gate
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import json
from pathlib import Path

import pytest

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


def _pr_event(tmp_path: Path, base: str, title: str, body: str) -> Path:
    payload = tmp_path / "event.json"
    payload.write_text(
        json.dumps(
            {"pull_request": {"base": {"sha": base}, "title": title, "body": body}}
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
