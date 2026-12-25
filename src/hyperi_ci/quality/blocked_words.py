# Project:   HyperI CI
# File:      src/hyperi_ci/quality/blocked_words.py
# Purpose:   Fail on text naming a blocked word, such as a customer name
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Fail when tracked files, commit messages or PR text contain a blocked word.

The list names customers, so it never sits in a repo. CI reads it from the
``HYPERCI_BLOCKED_WORDS`` org secret, a local run from
``~/.config/hyperi-ci/blocked-words``. One entry per line or comma, matched
case-insensitively anywhere in the text. A finding names where, never the word,
and a CI log the public can read gives the count alone.
A ``quality.ignore`` entry with ``tool: blocked-words`` names a path the file
scan leaves out, such as third-party test data. Commits and PR text are always
scanned.
"""

import os
from collections.abc import Iterable, Sequence
from pathlib import Path

from hyperi_ci.channel import CONFIG_DIR
from hyperi_ci.ci_env import is_ci
from hyperi_ci.commit_range import commits_in_range, event_payload
from hyperi_ci.common import announce, error, info, run_cmd, success, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.fork_version import check_fork
from hyperi_ci.languages.quality_common import resolve_tool_mode
from hyperi_ci.quality.ignores import for_tool, load_ignores

TOOL = "blocked-words"
ENV_VAR = "HYPERCI_BLOCKED_WORDS"
LOCAL_FILE = CONFIG_DIR / "blocked-words"
# Printed with a tilde, because a CI log would name the runner's home.
LOCAL_FILE_SHOWN = "~/.config/hyperi-ci/blocked-words"


def parse_words(text: str) -> list[str]:
    """Return the lower-cased entries in ``text``, skipping blanks and ``#`` lines."""
    words: list[str] = []
    for line in text.splitlines():
        if line.strip().startswith("#"):
            continue
        words.extend(w.strip().lower() for w in line.split(",") if w.strip())
    return words


def load_words(local_file: Path | None = None) -> list[str]:
    """Return the blocked words from the env var, else the local file, else none."""
    if value := os.environ.get(ENV_VAR, ""):
        return parse_words(value)
    try:
        return parse_words((local_file or LOCAL_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def contains_blocked(text: str, words: Sequence[str]) -> bool:
    """Return True when ``text`` contains any of ``words``, ignoring case."""
    lowered = text.lower()
    return any(w in lowered for w in words)


def scan_files(
    words: Sequence[str], root: Path, excluded: Sequence[str] = ()
) -> list[str]:
    """Return ``path:line`` for each tracked text line holding a blocked word.

    ``git grep`` reads the patterns from stdin, so the words reach no argv.
    ``excluded`` holds repo-relative paths left out of the scan.

    Raises:
        RuntimeError: ``git grep`` could not scan ``root``.

    """
    pathspecs = [f":(exclude){p}" for p in excluded]
    if pathspecs:
        pathspecs = ["--", ".", *pathspecs]
    result = run_cmd(
        ["git", "grep", "-I", "-n", "-i", "-F", "--null", "-f", "-", *pathspecs],
        check=False,
        capture=True,
        cwd=root,
        stdin_text="\n".join(words) + "\n",
    )
    # 1 is "no match". Anything higher means no file was scanned.
    if result.returncode > 1:
        raise RuntimeError(f"git grep failed in {root}: {result.stderr.strip()}")
    # `--null` ends both the path and the line number with NUL, so the matched
    # text, which holds the word, is the third field and is never shown.
    hits: list[str] = []
    for row in result.stdout.splitlines():
        path, lineno, _text = row.split("\0", 2)
        hits.append(f"{path}:{lineno}")
    return hits


def scan_messages(
    commits: Iterable[tuple[str, str]], words: Sequence[str]
) -> list[str]:
    """Return the short hash of each commit whose message holds a blocked word."""
    return [sha[:8] for sha, msg in commits if contains_blocked(msg, words)]


def scan_pr_text(payload: dict, words: Sequence[str]) -> list[str]:
    """Return which of the PR's title and body hold a blocked word."""
    pr = payload.get("pull_request") or {}
    return [
        f"PR {part}"
        for part in ("title", "body")
        if contains_blocked(str(pr.get(part) or ""), words)
    ]


def may_show_places(payload: dict) -> bool:
    """Return True for a local run, or when ``payload`` says the repo is private.

    On a public repo a file and line lead any reader of the log to the word.
    """
    if not is_ci():
        return True
    return (payload.get("repository") or {}).get("private") is True


def _report_no_list(payload: dict) -> None:
    """Say no scan ran, to whoever can act on it.

    GitHub gives a pull request from a fork no secrets, so its reviewer runs the
    scan. The owner of a fork has no list to set.
    """
    head = (payload.get("pull_request") or {}).get("head") or {}
    if (head.get("repo") or {}).get("fork") is True:
        announce(
            "A pull request from a fork gets no list. Before merging it, run "
            "`hyperi-ci check --quick` on the branch.",
            "blocked words not scanned",
            level="notice",
        )
        return
    own_fork = (payload.get("repository") or {}).get("fork") is True
    (warn if is_ci() and not own_fork else info)(
        f"  blocked-words: no list ({ENV_VAR} is unset), so no scan ran. "
        f"Locally, put one entry per line in {LOCAL_FILE_SHOWN}."
    )


def run(config: CIConfig, *, root: Path | None = None) -> int:
    """Scan files, commit messages and PR text, and return the exit code.

    Raises:
        GateReasonRequiredError: The gate is turned below the shipped
            ``blocking`` with no reason beside it.

    """
    mode = resolve_tool_mode("blocked_words", config, default="blocking")
    if mode == "disabled":
        info("  blocked-words: disabled")
        return 0

    words = load_words()
    payload = event_payload()
    if not words:
        _report_no_list(payload)
        return 0

    root = root or Path.cwd()
    ignored = for_tool(load_ignores(config._raw), TOOL)
    for entry in ignored:
        info(f"  blocked-words: {entry.id} not scanned ({entry.reason})")
    # A fork's upstream-sync merge brings history it does not own.
    commits, _resolved = commits_in_range(first_parent=check_fork(root).fork)
    hits = [
        *scan_files(words, root, [e.id for e in ignored]),
        *(f"commit {sha}" for sha in scan_messages(commits, words)),
        *scan_pr_text(payload, words),
    ]
    if not hits:
        success(f"  blocked-words: none of {len(words)} words found")
        return 0

    emit = warn if mode == "warn" else error
    if may_show_places(payload):
        for hit in hits:
            emit(f"  blocked-words: {hit} names a blocked word")
    else:
        emit(
            "  blocked-words: the places are left out because this log may be "
            f"public. To see them, put the list in {LOCAL_FILE_SHOWN} and run "
            "`hyperi-ci check --quick` in a clone. It can't see the PR title or "
            "body, so read those too."
        )
    emit(
        f"  blocked-words: {len(hits)} place(s) name a blocked word. Remove it, "
        "and for a commit message reword the commit before it lands."
    )
    return 0 if mode == "warn" else 1
