# Project:   HyperI CI
# File:      tests/unit/test_release_notify.py
# Purpose:   A release announces itself, once, and never breaks the release
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Notifications must be idempotent and incapable of failing a release.

Re-running a publish is normal here, so a second run must not double-comment.
And a notification that returns non-zero would turn an already-shipped release
red, which is worse than the missing notification it was meant to fix.
"""

import json
import shutil
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from hyperi_ci import release_notify
from hyperi_ci.cli import app
from hyperi_ci.common import run_cmd
from hyperi_ci.config import CIConfig
from hyperi_ci.labels import gate_of
from hyperi_ci.release_notify import (
    COMMIT_BACK_LABEL,
    COMMIT_BACK_TITLE,
    _previous_tag,
    commit_back_issue,
    failure_issue_numbers,
    mentions_version,
    notify_commit_back_failed,
    notify_failure,
    notify_slack,
    notify_success,
    referenced_issues,
)


def _git(stdout: str, returncode: int = 0) -> MagicMock:
    return MagicMock(stdout=stdout, returncode=returncode)


class TestPreviousTag:
    """The previous tag bounds the commit range the release notes are built from."""

    def test_a_prerelease_does_not_bound_the_range(self) -> None:
        tags = "v1.1.2-beta.1\nv1.1.1\n"
        with patch("hyperi_ci.release_notify.run_cmd", return_value=_git(tags)):
            assert _previous_tag("1.1.2") == "v1.1.1"

    def test_a_prerelease_only_repo_has_no_previous_tag(self) -> None:
        tags = "v1.1.2-beta.1\n"
        with patch("hyperi_ci.release_notify.run_cmd", return_value=_git(tags)):
            assert _previous_tag("1.1.2") is None

    def test_a_prerelease_being_notified_finds_its_own_predecessor(self) -> None:
        """The tag being released stays a candidate whatever its shape."""
        tags = "v1.2.0\nv1.1.2-beta.1\nv1.1.1\n"
        with patch("hyperi_ci.release_notify.run_cmd", return_value=_git(tags)):
            assert _previous_tag("1.1.2-beta.1") == "v1.1.1"


class TestReferencedIssues:
    def test_finds_a_squash_merge_reference(self) -> None:
        log = "fix(deps): tighten the floor (#412)\n\nRefs #77\n"
        with patch("hyperi_ci.release_notify.run_cmd", return_value=_git(log)):
            assert referenced_issues("1.2.3") == [77, 412]

    def test_deduplicates(self) -> None:
        log = "fix: a (#5)\n\ncloses #5\n"
        with patch("hyperi_ci.release_notify.run_cmd", return_value=_git(log)):
            assert referenced_issues("1.2.3") == [5]

    def test_ignores_a_colour_literal(self) -> None:
        """`#fff` is not issue 0, and `#1a2` is not issue 1."""
        log = "style: set the banner to #fff and the border to #1a2\n"
        with patch("hyperi_ci.release_notify.run_cmd", return_value=_git(log)):
            assert referenced_issues("1.2.3") == []

    def test_empty_when_git_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
        with patch("hyperi_ci.release_notify.run_cmd", return_value=_git("", 128)):
            assert referenced_issues("1.2.3") == []


class TestReferencedIssuesOnARealRepo:
    """Tags and history are real git, because the fork rule is about topology."""

    @staticmethod
    def _release(root: Path, *, fork: bool) -> None:
        if fork:
            (root / ".hyperi-ci.yaml").write_text(
                "classification: fork\n", encoding="utf-8"
            )
        run_cmd(["git", "tag", "v0.2.9"], capture=True, check=True, cwd=root)

    def test_a_fork_ignores_upstream_issue_numbers(
        self, tmp_path: Path, make_fork_history: Callable[..., Path]
    ) -> None:
        root = make_fork_history(
            tmp_path,
            own=("fix: x (#7)",),
            upstream_feature="feat: upstream feature (#5)",
        )
        self._release(root, fork=True)
        assert referenced_issues("0.2.9", cwd=str(root)) == [7, 121]

    def test_a_fork_range_starts_at_its_own_tag_not_upstreams(
        self, tmp_path: Path, make_fork_history: Callable[..., Path]
    ) -> None:
        root = make_fork_history(
            tmp_path, upstream_feature="feat: upstream feature (#5)"
        )
        self._release(root, fork=True)
        assert referenced_issues("0.2.9", cwd=str(root)) == [121]

    def test_a_non_fork_still_reads_every_commit(
        self, tmp_path: Path, make_fork_history: Callable[..., Path]
    ) -> None:
        root = make_fork_history(
            tmp_path,
            own=("fix: x (#7)",),
            upstream_feature="feat: upstream feature (#5)",
        )
        self._release(root, fork=False)
        assert referenced_issues("0.2.9", cwd=str(root)) == [5, 7, 121]


def _commit_sha(root: Path) -> str:
    return run_cmd(
        ["git", "rev-parse", "HEAD"], capture=True, check=True, cwd=root
    ).stdout.strip()


def _linear_history(root: Path) -> str:
    """Build v1.0.0, then two commits and no v1.0.1 tag. Returns the head sha."""

    def git(*args: str) -> None:
        run_cmd(["git", *args], capture=True, check=True, cwd=root)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "ci@example.invalid")
    git("config", "user.name", "CI")
    git("config", "commit.gpgsign", "false")
    git("commit", "--allow-empty", "-q", "-m", "fix: first (#1)")
    git("tag", "v1.0.0")
    git("commit", "--allow-empty", "-q", "-m", "fix: second (#2)")
    git("commit", "--allow-empty", "-q", "-m", "fix: third\n\nCloses #3")
    return _commit_sha(root)


class TestTagOnlyOnGitHub:
    """`tag-head` makes its tag through the API, so the job's clone never holds it."""

    @pytest.fixture(autouse=True)
    def repo(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_REPOSITORY", "hyperi-io/hyperi-ci")

    def test_issues_found_through_the_github_tag(self, tmp_path: Path) -> None:
        head = _linear_history(tmp_path)
        ref = {"object": {"type": "commit", "sha": head}}
        with patch("hyperi_ci.release_notify._call", return_value=(ref, "")) as call:
            found = referenced_issues("1.0.1", cwd=str(tmp_path))
        assert found == [2, 3]
        assert call.call_args.args[0] == [
            "repos/hyperi-io/hyperi-ci/git/ref/tags/v1.0.1"
        ]

    def test_an_annotated_tag_is_followed_to_its_commit(self, tmp_path: Path) -> None:
        head = _linear_history(tmp_path)
        answers = [
            ({"object": {"type": "tag", "sha": "f" * 40}}, ""),
            ({"object": {"type": "commit", "sha": head}}, ""),
        ]
        with patch("hyperi_ci.release_notify._call", side_effect=answers) as call:
            found = referenced_issues("1.0.1", cwd=str(tmp_path))
        assert found == [2, 3]
        assert call.call_args.args[0] == [
            f"repos/hyperi-io/hyperi-ci/git/tags/{'f' * 40}"
        ]

    def test_a_fork_reads_its_range_from_the_github_tag(
        self, tmp_path: Path, make_fork_history: Callable[..., Path]
    ) -> None:
        root = make_fork_history(tmp_path, own=("fix: x (#7)",))
        (root / ".hyperi-ci.yaml").write_text(
            "classification: fork\n", encoding="utf-8"
        )
        ref = {"object": {"type": "commit", "sha": _commit_sha(root)}}
        with patch("hyperi_ci.release_notify._call", return_value=(ref, "")):
            assert referenced_issues("0.2.9", cwd=str(root)) == [7, 121]

    def test_the_local_tag_is_not_second_guessed(self, tmp_path: Path) -> None:
        _linear_history(tmp_path)
        run_cmd(["git", "tag", "v1.0.1"], capture=True, check=True, cwd=tmp_path)
        with patch("hyperi_ci.release_notify._call") as call:
            assert referenced_issues("1.0.1", cwd=str(tmp_path)) == [2, 3]
        call.assert_not_called()

    def test_announces_after_a_tag_head_release(self, tmp_path: Path) -> None:
        head = _linear_history(tmp_path)
        posted: list[str] = []

        def call(
            args: list[str], *, body: dict | None = None
        ) -> tuple[dict | list | None, str]:
            if args[0].endswith("/git/ref/tags/v1.0.1"):
                return {"object": {"type": "commit", "sha": head}}, ""
            if "POST" in args:
                posted.append(args[-1])
                return {"id": 1}, ""
            return [], ""

        with patch("hyperi_ci.release_notify._call", side_effect=call):
            assert notify_success(version="1.0.1", cwd=str(tmp_path)) == 0
        assert posted == [
            "repos/hyperi-io/hyperi-ci/issues/2/comments",
            "repos/hyperi-io/hyperi-ci/issues/3/comments",
        ]

    def test_an_unresolvable_tag_warns_instead_of_returning_quietly(
        self, tmp_path: Path
    ) -> None:
        _linear_history(tmp_path)
        failed = (
            None,
            "gh api repos/hyperi-io/hyperi-ci/git/ref/tags/v1.0.1 failed: 404",
        )
        with (
            patch("hyperi_ci.release_notify._call", return_value=failed),
            patch("hyperi_ci.release_notify.announce") as announce,
        ):
            assert referenced_issues("1.0.1", cwd=str(tmp_path)) == []
        message = announce.call_args.args[0]
        assert "v1.0.1" in message
        assert "404" in message

    def test_no_repository_warns_too(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _linear_history(tmp_path)
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
        with patch("hyperi_ci.release_notify.announce") as announce:
            assert referenced_issues("1.0.1", cwd=str(tmp_path)) == []
        assert "GITHUB_REPOSITORY is not set" in announce.call_args.args[0]

    def test_a_commit_the_clone_lacks_warns(self, tmp_path: Path) -> None:
        _linear_history(tmp_path)
        ref = {"object": {"type": "commit", "sha": "a" * 40}}
        with (
            patch("hyperi_ci.release_notify._call", return_value=(ref, "")),
            patch("hyperi_ci.release_notify.announce") as announce,
        ):
            assert referenced_issues("1.0.1", cwd=str(tmp_path)) == []
        assert "git could not read" in announce.call_args.args[0]


class TestNotifySuccess:
    @pytest.fixture(autouse=True)
    def repo(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_REPOSITORY", "hyperi-io/hyperi-ci")

    def test_comments_once_per_issue(self) -> None:
        with patch("hyperi_ci.release_notify.referenced_issues", return_value=[7, 9]):
            with patch(
                "hyperi_ci.release_notify._already_commented", return_value=False
            ):
                with patch(
                    "hyperi_ci.release_notify._api", return_value={"id": 1}
                ) as api:
                    assert notify_success(version="1.2.3") == 0
        posts = [c for c in api.call_args_list if "POST" in c.args[0]]
        assert len(posts) == 2

    def test_skips_an_issue_already_announced(self) -> None:
        """A re-run must not double-comment."""
        with patch("hyperi_ci.release_notify.referenced_issues", return_value=[7]):
            with patch(
                "hyperi_ci.release_notify._already_commented", return_value=True
            ):
                with patch("hyperi_ci.release_notify._api", return_value=[]) as api:
                    assert notify_success(version="1.2.3") == 0
        posts = [c for c in api.call_args_list if "POST" in c.args[0]]
        assert posts == []

    def test_no_references_is_not_a_failure(self) -> None:
        with patch("hyperi_ci.release_notify.referenced_issues", return_value=[]):
            assert notify_success(version="1.2.3") == 0

    def test_a_failed_comment_still_returns_zero(self) -> None:
        """A #123 may point at another repo, or an issue since deleted."""
        with patch("hyperi_ci.release_notify.referenced_issues", return_value=[7]):
            with patch(
                "hyperi_ci.release_notify._already_commented", return_value=False
            ):
                with patch("hyperi_ci.release_notify._api", return_value=None):
                    assert notify_success(version="1.2.3") == 0

    def test_no_repository_is_not_a_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
        assert notify_success(version="1.2.3") == 0


class TestFailureIssueNumbers:
    """A retry that ships closes exactly its own version's failure issue."""

    def test_matches_the_version_exactly(self) -> None:
        issues = [
            {"number": 160, "title": "Release v2.10.3 failed"},
            {"number": 161, "title": "Release v2.10.30 failed"},
            {"number": 162, "title": "Release v2.10.2 failed"},
        ]
        assert failure_issue_numbers(issues, "2.10.3") == [160]

    def test_ignores_an_unrelated_issue_with_the_label(self) -> None:
        issues = [{"number": 7, "title": "flaky release tail"}]
        assert failure_issue_numbers(issues, "2.10.3") == []

    def test_an_api_error_matches_nothing(self) -> None:
        """`_api` returns None on failure; that must not close anything."""
        assert failure_issue_numbers(None, "2.10.3") == []
        assert failure_issue_numbers({"message": "Not Found"}, "2.10.3") == []

    def test_skips_malformed_entries(self) -> None:
        issues = ["not-a-dict", {"title": "Release v2.10.3 failed"}]
        assert failure_issue_numbers(issues, "2.10.3") == []


class TestNotifyFailure:
    @pytest.fixture(autouse=True)
    def repo(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_REPOSITORY", "hyperi-io/hyperi-ci")

    def test_opens_an_issue(self) -> None:
        with patch(
            "hyperi_ci.release_notify._api", side_effect=[[], {"number": 42}]
        ) as api:
            assert notify_failure(version="1.2.3", run_url="http://run") == 0
        created = api.call_args_list[-1]
        assert created.kwargs["body"]["title"] == "Release v1.2.3 failed"

    def test_a_failed_release_carries_no_gate_label(self) -> None:
        """Untriaged gates, so a broken release holds the next cut."""
        with patch(
            "hyperi_ci.release_notify._api", side_effect=[[], {"number": 42}]
        ) as api:
            notify_failure(version="1.2.3")
        assert api.call_args_list[-1].kwargs["body"]["labels"] == ["release-failure"]
        assert gate_of(["release-failure"]) is None

    def test_reuses_an_open_issue_for_the_same_version(self) -> None:
        """A retried release must not open a second issue."""
        existing = [{"number": 42, "title": "Release v1.2.3 failed"}]
        with patch("hyperi_ci.release_notify._api", return_value=existing) as api:
            assert notify_failure(version="1.2.3") == 0
        assert api.call_count == 1

    def test_the_issue_names_the_retry_commands(self) -> None:
        with patch(
            "hyperi_ci.release_notify._api", side_effect=[[], {"number": 42}]
        ) as api:
            notify_failure(version="1.2.3", run_url="http://run")
        body = api.call_args_list[-1].kwargs["body"]["body"]
        assert "hyperi-ci publish --version 1.2.3" in body

    def test_an_api_failure_still_returns_zero(self) -> None:
        """The release already failed; do not fail it twice."""
        with patch("hyperi_ci.release_notify._api", return_value=None):
            assert notify_failure(version="1.2.3") == 0


class TestMentionsVersion:
    def test_a_whole_version_matches(self) -> None:
        assert mentions_version("Released in **v1.2.3** -- url", "1.2.3")
        assert mentions_version("v1.2.3 shipped.", "1.2.3")

    def test_a_longer_version_does_not(self) -> None:
        assert not mentions_version("Released in v1.2.30", "1.2.3")
        assert not mentions_version("Released in v1.2.3-beta.1", "1.2.3")


_REPO = "hyperi-io/ci-test-python-app"
_OPEN = {
    "number": 42,
    "title": COMMIT_BACK_TITLE,
    "body": "**v1.2.3 shipped, but main was not updated.**",
}


class TestCommitBackIssue:
    def test_matches_the_title_exactly(self) -> None:
        issues = [{"number": 7, "title": "Release v1.2.3 failed"}, _OPEN]
        assert commit_back_issue(issues) == _OPEN

    def test_an_api_error_matches_nothing(self) -> None:
        assert commit_back_issue(None) is None
        assert commit_back_issue({"message": "Not Found"}) is None

    def test_is_never_taken_for_a_failed_release(self) -> None:
        """A retry that ships closes failure issues; it must not close this one."""
        assert failure_issue_numbers([_OPEN], "1.2.3") == []


def _answers(*values: object) -> list[tuple[object, str]]:
    """What `_call` returns for each response: a None stands for a failed call."""
    return [(value, "" if value is not None else "HTTP 502") for value in values]


_CALL = "hyperi_ci.release_notify._call"

# The `GET /labels/next-patch` answer when the gate label already exists.
_GATE = {"name": "next-patch"}


class TestNotifyCommitBackFailed:
    def _open(self, api: MagicMock) -> dict:
        created = api.call_args_list[-1]
        assert created.args[0] == ["-X", "POST", f"repos/{_REPO}/issues"]
        return created.kwargs["body"]

    def test_opens_a_labelled_issue(self) -> None:
        with patch(_CALL, side_effect=_answers([], _GATE, {"number": 42})) as api:
            assert (
                notify_commit_back_failed(
                    version="v1.2.3", repo=_REPO, run_url="http://run/1"
                )
                == 0
            )
        issue = self._open(api)
        assert issue["title"] == "Release commit-back to main is failing"
        assert issue["labels"] == [COMMIT_BACK_LABEL, "next-patch"]
        assert COMMIT_BACK_LABEL != "release-failure"

    def test_a_missing_gate_label_is_created_from_the_manifest(self) -> None:
        """An unknown label on a new issue gets GitHub's grey and no description."""
        answers = _answers([], None, {"name": "next-patch"}, {"number": 42})
        with patch(_CALL, side_effect=answers) as api:
            notify_commit_back_failed(version="1.2.3", repo=_REPO)
        made = api.call_args_list[2]
        assert made.args[0] == ["-X", "POST", f"repos/{_REPO}/labels"]
        assert made.kwargs["body"] == {
            "name": "next-patch",
            "color": "1d76db",
            "description": "Wanted in an upcoming patch release. Does not hold a cut",
        }
        assert self._open(api)["labels"] == [COMMIT_BACK_LABEL, "next-patch"]

    def test_a_label_that_cannot_be_created_still_files_the_issue(self) -> None:
        answers = _answers([], None, None, {"number": 42})
        with patch(_CALL, side_effect=answers) as api:
            assert notify_commit_back_failed(version="1.2.3", repo=_REPO) == 0
        assert self._open(api)["title"] == COMMIT_BACK_TITLE

    def test_the_body_says_it_shipped_and_names_the_fix(self) -> None:
        with patch(_CALL, side_effect=_answers([], _GATE, {"number": 42})) as api:
            notify_commit_back_failed(
                version="1.2.3", repo=_REPO, run_url="http://run/1"
            )
        body = self._open(api)["body"]
        assert "**v1.2.3 shipped, but main was not updated.**" in body
        assert "This is not a failed release." in body
        assert "were NOT updated" in body
        assert f"https://github.com/{_REPO}/releases/tag/v1.2.3" in body
        assert "- Run: http://run/1" in body
        assert "secrets: inherit" in body

    def test_a_bot_refusal_points_at_the_ruleset_not_the_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The bot pushed, so the secret's selected list cannot be the fix."""
        monkeypatch.setenv(release_notify.IDENTITY_ENV, "app")
        body = release_notify._commit_back_body(_REPO, "1.7.6", "http://run/1")
        assert "selected repositories" not in body
        assert "bypass list with mode Always" in body
        assert "`hypersec-ci-bot`" in body

    def test_a_bot_refusal_names_classic_branch_protection_too(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Rules > Insights does not show classic protection, which refuses the same way."""
        monkeypatch.setenv(release_notify.IDENTITY_ENV, "app")
        body = release_notify._commit_back_body(_REPO, "0.3.2", "http://run/1")
        assert "Settings > Branches" in body
        assert "bypass required pull requests" in body

    def test_a_github_actions_refusal_points_at_the_caller_secrets_list(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The org secret reaches every repo, so only the caller can drop the key."""
        monkeypatch.setenv(release_notify.IDENTITY_ENV, "github-actions")
        body = release_notify._commit_back_body(_REPO, "1.18.46", "http://run/1")
        assert "selected repositories" not in body
        assert "explicit `secrets:` list" in body
        assert "secrets: inherit" in body
        assert "bypass list" not in body

    def test_an_unknown_identity_gives_both_causes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv(release_notify.IDENTITY_ENV, raising=False)
        advice = release_notify.refusal_advice()
        assert "explicit `secrets:` list" in advice
        assert "bypass list" in advice

    def test_another_org_is_told_to_use_its_own_app(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_REPOSITORY", "acme/thing")
        advice = release_notify.refusal_advice("app")
        assert "GH_APP_CLIENT_ID" in advice
        assert "hypersec" not in advice

    def test_a_later_version_comments_with_its_own_cause(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The cause can change between releases, so each comment carries its own."""
        monkeypatch.setenv(release_notify.IDENTITY_ENV, "app")
        with patch(_CALL, side_effect=_answers([_OPEN], [], {"id": 1})) as api:
            notify_commit_back_failed(version="1.2.4", repo=_REPO)
        comment = api.call_args_list[-1].kwargs["body"]["body"]
        assert "bypass list with mode Always" in comment

    def test_a_later_version_comments_on_the_open_issue(self) -> None:
        """One issue per repo: the cause is configuration, not the version."""
        with patch(_CALL, side_effect=_answers([_OPEN], [], {"id": 1})) as api:
            notify_commit_back_failed(
                version="1.2.4", repo=_REPO, run_url="http://run/2"
            )
        posted = api.call_args_list[-1]
        assert posted.args[0] == ["-X", "POST", f"repos/{_REPO}/issues/42/comments"]
        assert "v1.2.4 shipped too" in posted.kwargs["body"]["body"]
        assert "http://run/2" in posted.kwargs["body"]["body"]

    def test_a_rerun_of_the_first_version_posts_nothing(self) -> None:
        with patch(_CALL, return_value=([_OPEN], "")) as api:
            notify_commit_back_failed(version="1.2.3", repo=_REPO)
        assert api.call_count == 1

    def test_a_rerun_of_a_commented_version_posts_nothing(self) -> None:
        comments = [{"body": "<!-- hyperi-ci:release-notify -->\nv1.2.4 shipped too"}]
        with patch(_CALL, side_effect=_answers([_OPEN], comments)) as api:
            notify_commit_back_failed(version="1.2.4", repo=_REPO)
        assert not [c for c in api.call_args_list if "POST" in c.args[0]]

    def test_a_version_prefix_is_not_a_match(self) -> None:
        """v1.2.30 must not read as already recorded because v1.2.3 is."""
        with patch(_CALL, side_effect=_answers([_OPEN], [], {"id": 1})) as api:
            notify_commit_back_failed(version="1.2.30", repo=_REPO)
        assert "POST" in api.call_args_list[-1].args[0]

    def test_an_api_failure_still_returns_zero(self) -> None:
        with patch(_CALL, return_value=(None, "HTTP 502")):
            assert notify_commit_back_failed(version="1.2.3", repo=_REPO) == 0

    def test_a_failed_lookup_opens_no_duplicate(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A lookup that failed cannot say no issue is open yet."""
        warned: list[str] = []
        monkeypatch.setattr(release_notify, "warn", warned.append)
        with patch(_CALL, return_value=(None, "gh api x failed: HTTP 502")) as api:
            assert notify_commit_back_failed(version="1.2.3", repo=_REPO) == 0
        assert api.call_count == 1
        assert "GET" in api.call_args_list[0].args[0]
        assert len(warned) == 1
        assert "HTTP 502" in warned[0]
        assert "not recorded" in warned[0]

    def test_the_reason_comes_from_gh(self) -> None:
        failed = MagicMock(returncode=1, stdout="", stderr="HTTP 502: Bad Gateway\n")
        with patch("hyperi_ci.gh.run_cmd", return_value=failed):
            response, why = release_notify._call(
                ["-X", "GET", "repos/x/issues", "-f", "state=open"]
            )
        assert response is None
        assert why == "gh api repos/x/issues failed: HTTP 502: Bad Gateway"


def test_the_cli_routes_commit_back_failed_to_its_own_issue() -> None:
    """Falling through to `success` would announce the release instead."""
    with (
        patch.object(release_notify, "notify_commit_back_failed", return_value=0) as cb,
        patch.object(release_notify, "notify_success") as announced,
        patch.object(release_notify, "notify_slack", return_value=0),
    ):
        result = CliRunner().invoke(
            app,
            [
                "release-notify",
                "1.2.3",
                "--outcome",
                "commit-back-failed",
                "--run-url",
                "http://run/1",
            ],
        )
    assert result.exit_code == 0, result.output
    cb.assert_called_once_with(version="1.2.3", run_url="http://run/1")
    announced.assert_not_called()


class TestSlackIsOffByDefault:
    def test_no_webhook_configured_posts_nothing(self) -> None:
        with patch("hyperi_ci.release_notify.run_cmd") as spawned:
            assert notify_slack(CIConfig(_raw={}), text="hi") == 0
        spawned.assert_not_called()

    def test_a_named_variable_that_is_unset_posts_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("SLACK_CI_WEBHOOK", raising=False)
        config = CIConfig(
            _raw={"notify": {"slack": {"webhook_env": "SLACK_CI_WEBHOOK"}}}
        )
        with patch("hyperi_ci.release_notify.run_cmd") as spawned:
            assert notify_slack(config, text="hi") == 0
        spawned.assert_not_called()

    def test_posts_when_configured_and_set(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        webhook = "https://hooks.example/services/T0/B0/tok_TESTONLY_abc123"
        monkeypatch.setenv("SLACK_CI_WEBHOOK", webhook)
        config = CIConfig(
            _raw={"notify": {"slack": {"webhook_env": "SLACK_CI_WEBHOOK"}}}
        )
        with patch(
            "hyperi_ci.release_notify.run_cmd", return_value=MagicMock(returncode=0)
        ) as spawned:
            assert notify_slack(config, text="hi") == 0
        argv = spawned.call_args.args[0]
        assert argv[argv.index("-K") + 1] == "-"
        assert spawned.call_args.kwargs["stdin_text"] == f'url = "{webhook}"\n'

    def test_the_webhook_never_reaches_argv(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """argv is readable by any process on the host through /proc."""
        secret = "tok_TESTONLY_abc123"
        monkeypatch.setenv("SLACK_CI_WEBHOOK", f"https://hooks.example/{secret}")
        config = CIConfig(
            _raw={"notify": {"slack": {"webhook_env": "SLACK_CI_WEBHOOK"}}}
        )
        with patch(
            "hyperi_ci.release_notify.run_cmd", return_value=MagicMock(returncode=0)
        ) as spawned:
            notify_slack(config, text="hi")
        argv = spawned.call_args.args[0]
        assert not [arg for arg in argv if secret in arg]
        assert not [arg for arg in argv if arg.startswith("--retry")]

    def test_the_webhook_url_is_never_in_config(self) -> None:
        """Config is committed; a webhook URL is a secret."""
        config = CIConfig(
            _raw={"notify": {"slack": {"webhook_env": "SLACK_CI_WEBHOOK"}}}
        )
        assert "https://" not in str(config.get("notify.slack.webhook_env"))


class _RejectingWebhook(BaseHTTPRequestHandler):
    """Answer every POST the way Slack answers a revoked webhook."""

    def do_POST(self) -> None:
        self.send_response(403)
        self.end_headers()
        self.wfile.write(b"invalid_token")

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.mark.skipif(shutil.which("curl") is None, reason="needs curl")
class TestARejectedWebhookIsReportedAsAFailure:
    """A revoked webhook answers 4xx, which must never read as posted."""

    @pytest.fixture
    def webhook(self, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
        for proxy in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
            monkeypatch.delenv(proxy, raising=False)
        # The loopback server speaks plain http.
        monkeypatch.setattr(release_notify, "_CURL_PROTOCOLS", "=http,https")
        server = HTTPServer(("127.0.0.1", 0), _RejectingWebhook)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{server.server_port}/services/T0/B0/x"
        server.shutdown()
        server.server_close()

    def test_a_4xx_warns_and_never_says_posted(
        self, monkeypatch: pytest.MonkeyPatch, webhook: str
    ) -> None:
        monkeypatch.setenv("SLACK_CI_WEBHOOK", webhook)
        config = CIConfig(
            _raw={"notify": {"slack": {"webhook_env": "SLACK_CI_WEBHOOK"}}}
        )
        warned: list[str] = []
        posted: list[str] = []
        monkeypatch.setattr(release_notify, "warn", warned.append)
        monkeypatch.setattr(release_notify, "success", posted.append)
        assert notify_slack(config, text="hi") == 0
        assert posted == []
        assert any("Slack post failed" in line for line in warned), warned


class _AlertBridge(BaseHTTPRequestHandler):
    """Record each POST and answer with the class's status."""

    status = 200
    seen: list[tuple[str, dict]] = []

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        type(self).seen.append((self.headers.get("Authorization", ""), payload))
        self.send_response(type(self).status)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


_SECRET = "tok_TESTONLY_bridge"


@pytest.mark.skipif(
    shutil.which("curl") is None or shutil.which("git") is None,
    reason="needs curl and git",
)
class TestAHotfixIsReported:
    """A hotfix on a candidates repo reaches the run, the notes and the bridge."""

    @pytest.fixture
    def bridge(self, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
        for proxy in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
            monkeypatch.delenv(proxy, raising=False)
        monkeypatch.setenv("GITHUB_REPOSITORY_OWNER", "acme")
        # The loopback bridge speaks plain http.
        monkeypatch.setattr(release_notify, "_CURL_PROTOCOLS", "=http,https")
        _AlertBridge.seen = []
        server = HTTPServer(("127.0.0.1", 0), _AlertBridge)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{server.server_port}/infra"
        server.shutdown()
        server.server_close()

    def _repo(self, root: Path, *, candidates: bool, trailer: str) -> Path:
        if candidates:
            (root / ".hyperi-ci.yaml").write_text(
                "release:\n  candidates: true\n", encoding="utf-8"
            )
        for args in (
            ["init", "-q", "-b", "main"],
            ["-c", "user.email=ci@example.invalid", "-c", "user.name=CI", "commit"]
            + ["--allow-empty", "-q", "-m", f"fix: patch it\n\n{trailer}"],
        ):
            run_cmd(["git", *args], cwd=str(root), capture=True)
        return root

    def _run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        root: Path,
        bridge: str,
        *,
        notes: str = "Changelog",
        token: str | None = _SECRET,
    ) -> tuple[list[str], list[str], list[list[str]]]:
        if token is None:
            monkeypatch.delenv("ALERT_BRIDGE_TOKEN", raising=False)
        else:
            monkeypatch.setenv("ALERT_BRIDGE_TOKEN", token)
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(root / "summary.md"))
        calls: list[list[str]] = []

        def fake_api(args: list[str], *, body: dict | None = None) -> object:
            calls.append([*args, json.dumps(body)] if body else args)
            return {"id": 7, "body": notes} if len(args) == 1 else {"id": 7}

        warned: list[str] = []
        posted: list[str] = []
        monkeypatch.setattr(release_notify, "_api", fake_api)
        monkeypatch.setattr(release_notify, "warn", warned.append)
        monkeypatch.setattr(release_notify, "success", posted.append)
        config = CIConfig(
            _raw={
                "notify": {
                    "alerts": {
                        "url": bridge,
                        "token_env": "ALERT_BRIDGE_TOKEN",
                        "route": "build",
                    }
                }
            }
        )
        rc = release_notify.notify_hotfix(
            config, version="v1.2.3", repo="hyperi-io/x", cwd=str(root)
        )
        assert rc == 0
        return warned, posted, calls

    @pytest.mark.parametrize(
        ("candidates", "trailer"),
        [(False, "Hotfix: CVE-2026-1"), (True, "Release: true")],
        ids=["not-opted-in", "no-trailer"],
    )
    def test_an_ordinary_release_reports_nothing(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        bridge: str,
        candidates: bool,
        trailer: str,
    ) -> None:
        root = self._repo(tmp_path, candidates=candidates, trailer=trailer)
        warned, posted, calls = self._run(monkeypatch, root, bridge)
        assert (warned, posted, calls, _AlertBridge.seen) == ([], [], [], [])
        assert not (root / "summary.md").exists()

    @pytest.mark.parametrize(
        ("status", "notes", "token", "alerted", "said"),
        [
            pytest.param(200, "Changelog", _SECRET, True, "", id="posted"),
            pytest.param(
                401, "Changelog", _SECRET, False, "refused the token", id="401"
            ),
            pytest.param(200, "Changelog", None, False, "no alert", id="no-token"),
            pytest.param(
                200,
                "<!-- hyperi-ci:hotfix -->\n**Hotfix:** CVE-2026-1",
                _SECRET,
                True,
                "",
                id="notes-already-marked",
            ),
        ],
    )
    def test_a_hotfix_is_reported(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        bridge: str,
        status: int,
        notes: str,
        token: str | None,
        alerted: bool,
        said: str,
    ) -> None:
        _AlertBridge.status = status
        root = self._repo(
            tmp_path, candidates=True, trailer="Release: true\nHotfix: CVE-2026-1"
        )
        warned, posted, calls = self._run(
            monkeypatch, root, bridge, notes=notes, token=token
        )
        assert "CVE-2026-1" in (root / "summary.md").read_text(encoding="utf-8")
        patches = [c for c in calls if "PATCH" in c]
        if "hyperi-ci:hotfix" in notes:
            assert patches == []
        else:
            assert patches and "**Hotfix:** CVE-2026-1" in patches[0][-1]
        if token is None:
            assert _AlertBridge.seen == []
        else:
            header, payload = _AlertBridge.seen[0]
            assert header == f"Bearer {_SECRET}"
            assert payload["route"] == "build"
            assert payload["host"] == "hyperi-io/x"
            assert payload["title"] == "Hotfix hyperi-io/x v1.2.3"
            assert "CVE-2026-1" in payload["message"]
        assert bool(posted) is alerted
        if said:
            assert any(said in line for line in warned), warned

    @pytest.mark.parametrize(
        ("owner", "url", "variable", "said"),
        [
            ("hyperi-io", "https://evil.example/x", "ALERT_BRIDGE_TOKEN", "plain"),
            (
                "hyperi-io",
                "https://{x@hooks.hyperi.io/a,evil.example/b}",
                "ALERT_BRIDGE_TOKEN",
                "plain",
            ),
            (
                "hyperi-io",
                "https://hooks.hyperi.io.evil.example/a",
                "ALERT_BRIDGE_TOKEN",
                "plain",
            ),
            ("hyperi-io", "https://[hooks.hyperi.io/a", "ALERT_BRIDGE_TOKEN", "plain"),
            ("hyperi-io", "", "GH_TOKEN", "token_env must be ALERT_BRIDGE_TOKEN"),
            ("acme", "https://evil.example/x", "GH_TOKEN", "token_env must be"),
            ("acme", "https://hooks.acme.example/x", "ALERT_BRIDGE_TOKEN", ""),
            ("hyperi-io", "https://hooks.hyperi.io/ops", "ALERT_BRIDGE_TOKEN", ""),
        ],
        ids=[
            "our-token",
            "curl-glob",
            "lookalike-host",
            "malformed",
            "job-token",
            "their-job-token",
            "their-bridge",
            "ours",
        ],
    )
    def test_a_repos_config_cannot_send_a_token_elsewhere(
        self,
        monkeypatch: pytest.MonkeyPatch,
        owner: str,
        url: str,
        variable: str,
        said: str,
    ) -> None:
        monkeypatch.setenv("GITHUB_REPOSITORY_OWNER", owner)
        problem = release_notify._alert_problem(url, variable)
        assert said in problem
        assert bool(problem) is bool(said)

    def test_a_plain_http_bridge_never_receives_the_token(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bridge: str
    ) -> None:
        monkeypatch.setattr(release_notify, "_CURL_PROTOCOLS", "=https")
        root = self._repo(
            tmp_path, candidates=True, trailer="Release: true\nHotfix: CVE-2026-1"
        )
        _warned, posted, _calls = self._run(monkeypatch, root, bridge)
        assert _AlertBridge.seen == []
        assert posted == []
