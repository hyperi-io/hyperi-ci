# Project:   HyperI CI
# File:      tests/unit/test_push.py
# Purpose:   Tests for push command (--publish trailer-amend flow)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from hyperi_ci.push import (
    _check_dirty_tree,
    _check_not_ci_commit,
    _check_push_target,
    _run_check,
    push,
)
from hyperi_ci.vocabulary import has_release_trailer


def _git_replies(**by_key: str):
    """Stand in for `git config --get`, keyed on the setting being read."""

    def _run(cmd: list[str], **kwargs: object) -> MagicMock:
        key = cmd[-1]
        return MagicMock(stdout=by_key.get(key, ""), returncode=0)

    return _run


class TestPushTargetIsCheckedBeforeTheGates:
    """A worktree branch tracking `main` cannot push, and the suite cannot
    change that -- so the answer is taken before 11 minutes of tests, not
    after (issue #210)."""

    def test_a_mismatched_upstream_is_refused(self) -> None:
        with (
            patch("hyperi_ci.push.get_current_branch", return_value="fix/x"),
            patch(
                "hyperi_ci.push.run_cmd",
                side_effect=_git_replies(**{"branch.fix/x.merge": "refs/heads/main"}),
            ),
        ):
            assert _check_push_target(cwd=None) == 1

    def test_a_matching_upstream_passes(self) -> None:
        with (
            patch("hyperi_ci.push.get_current_branch", return_value="fix/x"),
            patch(
                "hyperi_ci.push.run_cmd",
                side_effect=_git_replies(**{"branch.fix/x.merge": "refs/heads/fix/x"}),
            ),
        ):
            assert _check_push_target(cwd=None) == 0

    def test_no_upstream_passes_because_first_push_handles_it(self) -> None:
        """`-u origin <branch>` is the first-push path; this must not pre-empt it."""
        with (
            patch("hyperi_ci.push.get_current_branch", return_value="fix/x"),
            patch("hyperi_ci.push.run_cmd", side_effect=_git_replies()),
        ):
            assert _check_push_target(cwd=None) == 0

    def test_a_slash_in_the_branch_name_is_not_mistaken_for_a_remote(self) -> None:
        """`branch.<n>.merge` names the branch, so there is no remote to strip."""
        with (
            patch("hyperi_ci.push.get_current_branch", return_value="feat/a/b"),
            patch(
                "hyperi_ci.push.run_cmd",
                side_effect=_git_replies(
                    **{"branch.feat/a/b.merge": "refs/heads/feat/a/b"}
                ),
            ),
        ):
            assert _check_push_target(cwd=None) == 0

    def test_a_push_default_that_ignores_names_is_left_alone(self) -> None:
        """Under `current` or `upstream` the mismatch is legal -- do not invent
        a failure git would not raise."""
        for mode in ("current", "upstream", "matching"):
            with (
                patch("hyperi_ci.push.get_current_branch", return_value="fix/x"),
                patch(
                    "hyperi_ci.push.run_cmd",
                    side_effect=_git_replies(
                        **{
                            "push.default": mode,
                            "branch.fix/x.merge": "refs/heads/main",
                        }
                    ),
                ),
            ):
                assert _check_push_target(cwd=None) == 0, mode

    def test_a_detached_head_is_not_judged(self) -> None:
        with patch("hyperi_ci.push.get_current_branch", return_value=None):
            assert _check_push_target(cwd=None) == 0

    def test_the_suite_never_starts_when_the_push_cannot_happen(self) -> None:
        """The whole bug: 23 minutes of green tests, then a refusal that was
        knowable before the first one ran. Checking the probe in isolation
        does not prove the ordering, so prove the ordering."""
        from hyperi_ci.push import _default_push

        with (
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._check_push_target", return_value=1),
            patch("hyperi_ci.push._run_check", return_value=0) as suite,
            patch("hyperi_ci.push._rebase_and_push", return_value=0) as pushed,
        ):
            assert _default_push(dry_run=False, force=False, cwd=None) == 1
        suite.assert_not_called()
        pushed.assert_not_called()

    def test_publish_push_checks_it_too(self) -> None:
        from hyperi_ci.push import _publish_push

        with (
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._check_push_target", return_value=1),
            patch("hyperi_ci.push._run_check", return_value=0) as suite,
        ):
            assert _publish_push(dry_run=False, force=False, bump=None, cwd=None) == 1
        suite.assert_not_called()


class TestPushFlagValidation:
    """Test mutually exclusive flags."""

    def test_publish_and_no_ci_mutually_exclusive(self) -> None:
        rc = push(publish=True, no_ci=True)
        assert rc == 1

    def test_default_push_accepted(self) -> None:
        with patch("hyperi_ci.push._default_push", return_value=0) as mock:
            rc = push()
            assert rc == 0
            mock.assert_called_once()

    def test_a_relative_project_dir_survives_the_quality_chdir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "proj").mkdir()
        monkeypatch.chdir(tmp_path)
        stages: list[Path] = []

        def chdir_like_run_stage(stage: str, *, project_dir: Path, local: bool) -> int:
            os.chdir(project_dir.resolve())
            stages.append(project_dir)
            return 0

        monkeypatch.setattr("hyperi_ci.dispatch.run_stage", chdir_like_run_stage)
        for name in ("_check_dirty_tree", "_check_push_target", "_rebase_and_push"):
            monkeypatch.setattr(f"hyperi_ci.push.{name}", lambda *, cwd: 0)

        assert push(project_dir=Path("proj")) == 0
        assert stages == [tmp_path / "proj", tmp_path / "proj"]

    @pytest.mark.parametrize(
        ("rust", "on_path", "host", "remote_rc", "expected", "where"),
        [
            pytest.param(
                True, True, "dev.example", 0, 0, "remote", id="rust-offloaded"
            ),
            pytest.param(True, True, "dev.example", 1, 1, "remote", id="remote-fails"),
            pytest.param(True, True, "dev.example", 255, 0, "skipped", id="never-ran"),
            pytest.param(True, True, "", 0, 0, "local", id="no-host"),
            pytest.param(True, True, "self", 0, 0, "local", id="host-self"),
            pytest.param(True, False, "dev.example", 0, 0, "local", id="no-hyperi-ai"),
            pytest.param(False, True, "dev.example", 0, 0, "local", id="python-repo"),
        ],
    )
    def test_rust_checks_run_on_the_offload_host(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        rust: bool,
        on_path: bool,
        host: str,
        remote_rc: int,
        expected: int,
        where: str,
    ) -> None:
        if rust:
            (tmp_path / "Cargo.toml").write_text("[package]\nname = 'x'\n")
        else:
            (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
        ran: list[str] = []

        def fake_run_cmd(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess:
            if cmd[1:3] == ["config", "get"]:
                return subprocess.CompletedProcess(cmd, 0, f"{host}\n", "")
            ran.append("remote")
            return subprocess.CompletedProcess(cmd, remote_rc, "", "")

        def fake_stage(stage: str, *, project_dir: Path, local: bool) -> int:
            ran.append("local")
            return 0

        monkeypatch.setattr(
            "hyperi_ci.push.shutil.which",
            lambda name: "/usr/bin/hyperi-ai" if on_path else None,
        )
        monkeypatch.setattr("hyperi_ci.push.run_cmd", fake_run_cmd)
        monkeypatch.setattr("hyperi_ci.dispatch.run_stage", fake_stage)

        assert _run_check(cwd=str(tmp_path)) == expected
        if where == "local":
            assert ran == ["local", "local"]
        else:
            assert ran == ["remote"]

    def test_publish_flag_routes_to_publish_push(self) -> None:
        with patch("hyperi_ci.push._publish_push", return_value=0) as mock:
            rc = push(publish=True)
            assert rc == 0
            mock.assert_called_once()

    def test_no_ci_flag_routes_to_skip_ci_push(self) -> None:
        with patch("hyperi_ci.push._skip_ci_push", return_value=0) as mock:
            rc = push(no_ci=True)
            assert rc == 0
            mock.assert_called_once()


class TestCheckDirtyTree:
    """Test dirty tree detection."""

    def test_clean_tree_returns_zero(self) -> None:
        result = MagicMock(stdout="", returncode=0)
        with patch("hyperi_ci.push.run_cmd", return_value=result):
            assert _check_dirty_tree(cwd=None) == 0

    def test_dirty_tree_returns_one(self) -> None:
        result = MagicMock(stdout=" M src/file.py\n", returncode=0)
        with patch("hyperi_ci.push.run_cmd", return_value=result):
            assert _check_dirty_tree(cwd=None) == 1


class TestCheckNotCICommit:
    """Test CI bot commit detection."""

    @pytest.mark.parametrize(
        ("message", "rc"),
        [
            ("fix: update config parser", 0),
            ("chore: version 1.5.0 [skip ci]", 1),
            ("chore(release): 2.0.0 [skip ci]", 1),
            (None, 0),
        ],
    )
    def test_the_last_commit_decides(self, message: str | None, rc: int) -> None:
        with patch("hyperi_ci.push._get_last_commit_message", return_value=message):
            assert _check_not_ci_commit(cwd=None) == rc


@pytest.mark.parametrize(
    ("body", "found"),
    [
        pytest.param("Long body explaining why.", False, id="none"),
        pytest.param("Publish: true", True, id="present"),
        pytest.param("publish: true", True, id="any-case-key"),
        pytest.param("Publish: TRUE", True, id="any-case-value"),
        pytest.param("  Publish:   true  ", True, id="whitespace"),
        pytest.param("Publish: false", False, id="false"),
        pytest.param("Published-by: someone", False, id="other-key"),
    ],
)
def test_has_publish_trailer(body: str, found: bool) -> None:
    assert has_release_trailer(f"fix: thing\n\n{body}\n") is found


@pytest.fixture
def fresh_repo(tmp_path: Path) -> str:
    """A new repo on `main` with no upstream.

    `_default_push` reads the branch config of the repo it is pointed at, so a
    test run from a worktree branch tracking `main` would otherwise fail on the
    push-target check instead of the thing it means to test.
    """
    subprocess.run(["git", "init", "-q", "-b", "main", str(tmp_path)], check=True)
    return str(tmp_path)


class TestDefaultPush:
    """Test default push flow."""

    def test_dirty_tree_aborts(self, fresh_repo: str) -> None:
        with patch("hyperi_ci.push._check_dirty_tree", return_value=1):
            from hyperi_ci.push import _default_push

            rc = _default_push(dry_run=False, force=False, cwd=fresh_repo)
            assert rc == 1

    def test_check_failure_aborts(self, fresh_repo: str) -> None:
        with (
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=1) as mock_check,
        ):
            from hyperi_ci.push import _default_push

            rc = _default_push(dry_run=False, force=False, cwd=fresh_repo)
            assert rc == 1
            mock_check.assert_called_once()

    def test_force_skips_check(self, fresh_repo: str) -> None:
        with (
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check") as mock_check,
            patch("hyperi_ci.push._rebase_and_push", return_value=0),
        ):
            from hyperi_ci.push import _default_push

            rc = _default_push(dry_run=False, force=True, cwd=fresh_repo)
            assert rc == 0
            mock_check.assert_not_called()

    def test_dry_run_no_side_effects(self, fresh_repo: str) -> None:
        with (
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0),
            patch("hyperi_ci.push._rebase_and_push") as mock_push,
        ):
            from hyperi_ci.push import _default_push

            rc = _default_push(dry_run=True, force=False, cwd=fresh_repo)
            assert rc == 0
            mock_push.assert_not_called()


class TestPublishPush:
    """Test --publish flow (trailer-amend, single CI run)."""

    def test_not_on_main_aborts(self, tmp_path: Path) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="feat/thing"),
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=False, force=False, bump=None, cwd=str(tmp_path))
            assert rc == 1

    def test_a_declared_prerelease_branch_is_allowed(self, tmp_path: Path) -> None:
        # issue #144: a beta cut off a prerelease branch is a release, so the
        # CLI must not refuse the push the CI gate is ready to act on.
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="beta"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0),
            patch(
                "hyperi_ci.push._get_last_commit_message", return_value="fix: a thing"
            ),
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=True, force=True, bump=None, cwd=str(tmp_path))
            assert rc == 0

    def test_a_repo_config_cannot_declare_its_own_prerelease_branch(
        self, tmp_path: Path
    ) -> None:
        # CI never loads it, so the push is refused at the branch check.
        (tmp_path / ".releaserc.json").write_text(
            '{"branches": ["main", {"name": "next", "prerelease": true}]}',
            encoding="utf-8",
            newline="\n",
        )
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="next"),
            patch("hyperi_ci.push._check_dirty_tree") as dirty,
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=False, force=False, bump=None, cwd=str(tmp_path))
            assert rc == 1
            dirty.assert_not_called()

    def test_no_gh_cli_aborts(self) -> None:
        with patch("hyperi_ci.push.require_gh", return_value=False):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=False, force=False, bump=None, cwd=None)
            assert rc == 1

    def test_dirty_tree_aborts(self) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=1),
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=False, force=False, bump=None, cwd=None)
            assert rc == 1

    def test_check_failure_aborts(self) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=1),
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=False, force=False, bump=None, cwd=None)
            assert rc == 1

    @pytest.mark.parametrize(
        ("head", "hotfix", "added"),
        [
            pytest.param("fix: thing\n", None, ["Release: true"], id="release"),
            pytest.param(
                "fix: thing\n",
                "CVE-2026-1",
                ["Release: true", "Hotfix: CVE-2026-1"],
                id="hotfix",
            ),
            pytest.param(
                "fix: thing\n\nRelease: true\n",
                "CVE-2026-1",
                ["Hotfix: CVE-2026-1"],
                id="hotfix-on-a-release-head",
            ),
        ],
    )
    def test_amends_the_missing_trailers_then_pushes(
        self, head: str, hotfix: str | None, added: list[str]
    ) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0),
            patch("hyperi_ci.push._get_last_commit_message", return_value=head),
            patch("hyperi_ci.push._amend_trailers", return_value=0) as mock_amend,
            patch("hyperi_ci.push._pull_rebase", return_value=0),
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(
                dry_run=False, force=False, bump=None, cwd=None, hotfix=hotfix
            )
            assert rc == 0
            mock_amend.assert_called_once_with(added, cwd=None)
            mock_push.assert_called_once()

    @pytest.mark.parametrize(
        ("branch", "hotfix", "no_ci"),
        [("main", "  ", False), ("main", "CVE-1", True), ("beta", "CVE-1", False)],
        ids=["no-reason", "with-no-ci", "off-main"],
    )
    def test_a_hotfix_is_refused(self, branch: str, hotfix: str, no_ci: bool) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value=branch),
            patch("hyperi_ci.push._amend_trailers", return_value=0) as mock_amend,
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            from hyperi_ci.push import push

            assert push(hotfix=hotfix, no_ci=no_ci) == 1
            mock_amend.assert_not_called()
            mock_push.assert_not_called()

    def test_skips_amend_when_trailer_already_present(self) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0),
            patch(
                "hyperi_ci.push._get_last_commit_message",
                return_value="fix: thing\n\nPublish: true\n",
            ),
            patch("hyperi_ci.push._amend_trailers", return_value=0) as mock_amend,
            patch("hyperi_ci.push._pull_rebase", return_value=0),
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=False, force=False, bump=None, cwd=None)
            assert rc == 0
            mock_amend.assert_not_called()
            mock_push.assert_called_once()

    def test_dry_run_no_amend_no_push(self) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0),
            patch(
                "hyperi_ci.push._get_last_commit_message",
                return_value="fix: thing\n",
            ),
            patch("hyperi_ci.push._amend_trailers", return_value=0) as mock_amend,
            patch("hyperi_ci.push._pull_rebase", return_value=0),
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=True, force=False, bump=None, cwd=None)
            assert rc == 0
            mock_amend.assert_not_called()
            mock_push.assert_not_called()


class TestForcedBumpPush:
    """Test --bump-patch / --bump-minor flow.

    When bump is set, _publish_push computes the next version from the
    latest tag, writes it to VERSION, and commits with a conventional
    fix:/feat: marker message + Publish: true trailer. The VERSION
    write is essential -- it makes the commit non-empty so consumer
    `paths-ignore` filters don't skip the CI run.
    """

    def test_bump_patch_creates_marker_commit(self) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0),
            patch("hyperi_ci.push._compute_next_version", return_value="1.5.5"),
            patch(
                "hyperi_ci.push._write_version_and_commit", return_value=0
            ) as mock_marker,
            patch("hyperi_ci.push._pull_rebase", return_value=0),
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=False, force=False, bump="patch", cwd=None)
            assert rc == 0
            mock_marker.assert_called_once()
            kwargs = mock_marker.call_args.kwargs
            assert kwargs["next_version"] == "1.5.5"
            msg = kwargs["message"]
            assert msg.startswith("fix(release): force patch bump v1.5.5\n")
            assert "Release: true" in msg
            mock_push.assert_called_once()

    def test_bump_minor_creates_feat_marker(self) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0),
            patch("hyperi_ci.push._compute_next_version", return_value="1.6.0"),
            patch(
                "hyperi_ci.push._write_version_and_commit", return_value=0
            ) as mock_marker,
            patch("hyperi_ci.push._pull_rebase", return_value=0),
            patch("hyperi_ci.push._push_with_env", return_value=0),
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=False, force=False, bump="minor", cwd=None)
            assert rc == 0
            kwargs = mock_marker.call_args.kwargs
            assert kwargs["next_version"] == "1.6.0"
            msg = kwargs["message"]
            assert msg.startswith("feat(release): force minor bump v1.6.0\n")
            assert "Release: true" in msg

    def test_bump_dry_run_no_commit_no_push(self) -> None:
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0),
            patch("hyperi_ci.push._compute_next_version", return_value="1.5.5"),
            patch(
                "hyperi_ci.push._write_version_and_commit", return_value=0
            ) as mock_marker,
            patch("hyperi_ci.push._pull_rebase", return_value=0),
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=True, force=False, bump="patch", cwd=None)
            assert rc == 0
            mock_marker.assert_not_called()
            mock_push.assert_not_called()

    def test_bump_aborts_when_no_existing_version(self) -> None:
        # No tags AND no VERSION → can't compute next; hard fail.
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0),
            patch("hyperi_ci.push._compute_next_version", return_value=None),
        ):
            from hyperi_ci.push import _publish_push

            rc = _publish_push(dry_run=False, force=False, bump="patch", cwd=None)
            assert rc == 1

    def test_bump_invalid_level_rejected_at_top_level(self) -> None:
        # The push() top-level function validates bump value before
        # dispatching; an unknown level returns 1 without touching git.
        from hyperi_ci.push import push

        rc = push(bump="major")  # not in _BUMP_TO_TYPE
        assert rc == 1

    def test_bump_implies_publish(self) -> None:
        # User passes --bump-patch but not --publish; push() should
        # route to _publish_push anyway (bump implies publish).
        with patch("hyperi_ci.push._publish_push", return_value=0) as mock:
            from hyperi_ci.push import push

            rc = push(bump="patch")
            assert rc == 0
            mock.assert_called_once()
            assert mock.call_args.kwargs["bump"] == "patch"


class TestComputeNextVersion:
    """Test _compute_next_version semver math.

    The tag read is version_source.latest_tag_version's, tested there.
    """

    @staticmethod
    def _next(bump: str, latest: str | None, cwd: Path | None = None) -> str | None:
        from hyperi_ci.push import _compute_next_version

        with patch("hyperi_ci.push.latest_tag_version", return_value=latest):
            return _compute_next_version(bump=bump, cwd=str(cwd) if cwd else None)

    def test_patch_increment(self) -> None:
        assert self._next("patch", "1.5.4") == "1.5.5"

    def test_minor_increment_resets_patch(self) -> None:
        assert self._next("minor", "1.5.4") == "1.6.0"

    def test_no_final_release_tag_bumps_from_the_declared_version(
        self, tmp_path: Path
    ) -> None:
        """No tag, or only prerelease tags, is the initial-release case (issue #85)."""
        (tmp_path / "Cargo.toml").write_text(
            '[package]\nname = "thing"\nversion = "1.4.2"\n', encoding="utf-8"
        )
        assert self._next("patch", None, tmp_path) == "1.4.3"

    def test_no_tags_no_manifest_bumps_from_the_seed_default(
        self, tmp_path: Path
    ) -> None:
        assert self._next("minor", None, tmp_path) == "0.2.0"

    def test_a_stale_version_file_is_not_consulted(self, tmp_path: Path) -> None:
        """VERSION is an artefact this tool writes, never an input (issue #85)."""
        (tmp_path / "VERSION").write_text("2.3.10\n", encoding="utf-8")
        assert self._next("patch", None, tmp_path) == "0.1.1"

    def test_unsupported_bump_returns_none(self) -> None:
        assert self._next("major", "1.5.4") is None


class TestSkipCIPush:
    """Test --no-ci flow."""

    @pytest.fixture(autouse=True)
    def _on_main(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("hyperi_ci.push.get_current_branch", lambda **_kw: "main")

    @pytest.mark.parametrize(
        ("branch", "refused"),
        [
            pytest.param("fix/thing", True, id="feature-branch"),
            pytest.param(None, True, id="detached"),
            pytest.param("main", False, id="main"),
            pytest.param("beta", False, id="beta"),
        ],
    )
    def test_only_main_and_beta_take_the_marker(
        self, monkeypatch: pytest.MonkeyPatch, branch: str | None, refused: bool
    ) -> None:
        """A squash merge copies a branch's [skip ci] into main's commit."""
        monkeypatch.setattr("hyperi_ci.push.get_current_branch", lambda **_kw: branch)
        with (
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._check_not_ci_commit", return_value=0),
            patch("hyperi_ci.push._get_last_commit_message", return_value="fix: thing"),
            patch("hyperi_ci.push.run_cmd") as amend,
            patch("hyperi_ci.push._push_with_env", return_value=0) as pushed,
        ):
            from hyperi_ci.push import _skip_ci_push

            rc = _skip_ci_push(dry_run=False, cwd=None)
        assert rc == int(refused)
        assert amend.called is not refused
        assert pushed.called is not refused

    def test_dirty_tree_aborts(self) -> None:
        with patch("hyperi_ci.push._check_dirty_tree", return_value=1):
            from hyperi_ci.push import _skip_ci_push

            rc = _skip_ci_push(dry_run=False, cwd=None)
            assert rc == 1

    def test_ci_commit_blocked(self) -> None:
        with (
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._check_not_ci_commit", return_value=1),
        ):
            from hyperi_ci.push import _skip_ci_push

            rc = _skip_ci_push(dry_run=False, cwd=None)
            assert rc == 1

    def test_already_skip_ci_warns_and_pushes(self) -> None:
        with (
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._check_not_ci_commit", return_value=0),
            patch(
                "hyperi_ci.push._get_last_commit_message",
                return_value="fix: thing [skip ci]",
            ),
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            from hyperi_ci.push import _skip_ci_push

            rc = _skip_ci_push(dry_run=False, cwd=None)
            assert rc == 0
            mock_push.assert_called_once()

    def test_dry_run_no_amend(self) -> None:
        with (
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._check_not_ci_commit", return_value=0),
            patch(
                "hyperi_ci.push._get_last_commit_message",
                return_value="fix: normal commit",
            ),
            patch("hyperi_ci.push.run_cmd") as mock_cmd,
            patch("hyperi_ci.push._push_with_env") as mock_push,
        ):
            from hyperi_ci.push import _skip_ci_push

            rc = _skip_ci_push(dry_run=True, cwd=None)
            assert rc == 0
            mock_cmd.assert_not_called()
            mock_push.assert_not_called()


class TestPrePushHook:
    """Test pre-push hook generation in init."""

    def test_init_creates_pre_push_hook(self, tmp_path) -> None:
        """Verify init scaffolds the pre-push hook."""
        from hyperi_ci.init import init_project

        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'\n")
        (tmp_path / ".git").mkdir()

        with patch("hyperi_ci.init.detect_language", return_value="python"):
            init_project(tmp_path)

        hook = tmp_path / ".githooks" / "pre-push"
        assert hook.exists()
        assert hook.stat().st_mode & 0o755

        bash = shutil.which("bash") or "bash"
        cli = tmp_path / "bin" / "hyperi-ci"
        cli.parent.mkdir()
        cli.touch(0o755)
        path = f"{cli.parent}{os.pathsep}{os.environ['PATH']}"

        def push(**env: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [bash, str(hook)],
                env={"PATH": path, **env},
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )

        assert push(HYPERCI_PUSH="1").returncode == 0
        blocked = push()
        assert blocked.returncode == 1
        assert blocked.stdout == ""
        assert "hyperi-ci push" in blocked.stderr
        # The message sends people to the checks, never round them.
        assert "--no-ci" not in blocked.stderr
        assert "HYPERCI_PUSH" not in blocked.stderr
        # A contributor without hyperi-ci can't follow it, so theirs goes through.
        path = str(tmp_path / "empty")
        assert push().returncode == 0

    def test_init_preserves_existing_pre_push_hook(self, tmp_path) -> None:
        """Verify init does not overwrite an existing pre-push hook."""
        from hyperi_ci.init import init_project

        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'\n")
        (tmp_path / ".git").mkdir()

        hooks_dir = tmp_path / ".githooks"
        hooks_dir.mkdir()
        hook = hooks_dir / "pre-push"
        hook.write_text("#!/bin/bash\n# custom hook\n")
        hook.chmod(0o755)

        with patch("hyperi_ci.init.detect_language", return_value="python"):
            init_project(tmp_path)

        assert hook.read_text() == "#!/bin/bash\n# custom hook\n"


class TestStageModifiedLockfiles:
    """Verify the marker commit absorbs auto-modified lockfiles."""

    def test_stages_cargo_lock_when_modified(self):
        """Cargo.lock modifications get staged into the marker."""
        from hyperi_ci.push import _stage_modified_lockfiles

        with patch("hyperi_ci.push.run_cmd") as mock_run:
            mock_run.side_effect = [
                # First call: git diff --name-only returns Cargo.lock modified
                MagicMock(stdout="Cargo.lock\n", returncode=0),
                # Second call: git add Cargo.lock succeeds
                MagicMock(stdout="", returncode=0),
            ]
            _stage_modified_lockfiles(cwd=None)

        assert mock_run.call_count == 2
        # First was git diff --name-only
        assert mock_run.call_args_list[0].args[0] == ["git", "diff", "--name-only"]
        # Second was git add Cargo.lock
        assert mock_run.call_args_list[1].args[0] == ["git", "add", "Cargo.lock"]

    def test_stages_multiple_lockfile_types(self):
        """All known lockfile basenames get staged when modified together."""
        from hyperi_ci.push import _stage_modified_lockfiles

        with patch("hyperi_ci.push.run_cmd") as mock_run:
            mock_run.side_effect = [
                MagicMock(
                    stdout="Cargo.lock\nuv.lock\npackage-lock.json\n", returncode=0
                ),
                MagicMock(stdout="", returncode=0),
                MagicMock(stdout="", returncode=0),
                MagicMock(stdout="", returncode=0),
            ]
            _stage_modified_lockfiles(cwd=None)

        assert mock_run.call_count == 4
        staged = [call.args[0][2] for call in mock_run.call_args_list[1:]]
        assert staged == ["Cargo.lock", "uv.lock", "package-lock.json"]

    def test_ignores_non_lockfile_modifications(self):
        """User-modified non-lockfile files are NOT auto-staged."""
        from hyperi_ci.push import _stage_modified_lockfiles

        with patch("hyperi_ci.push.run_cmd") as mock_run:
            mock_run.side_effect = [
                MagicMock(stdout="src/main.rs\nCargo.lock\nREADME.md\n", returncode=0),
                MagicMock(stdout="", returncode=0),
            ]
            _stage_modified_lockfiles(cwd=None)

        # Only Cargo.lock should be added; src/main.rs and README.md ignored.
        assert mock_run.call_count == 2
        assert mock_run.call_args_list[1].args[0] == ["git", "add", "Cargo.lock"]

    def test_stages_lockfile_in_subdirectory(self):
        """Lockfiles in subdirectories (basename match) are staged."""
        from hyperi_ci.push import _stage_modified_lockfiles

        with patch("hyperi_ci.push.run_cmd") as mock_run:
            mock_run.side_effect = [
                MagicMock(stdout="services/api/Cargo.lock\n", returncode=0),
                MagicMock(stdout="", returncode=0),
            ]
            _stage_modified_lockfiles(cwd=None)

        assert mock_run.call_args_list[1].args[0] == [
            "git",
            "add",
            "services/api/Cargo.lock",
        ]

    def test_no_modified_files_is_noop(self):
        """Empty diff output makes the function a no-op."""
        from hyperi_ci.push import _stage_modified_lockfiles

        with patch("hyperi_ci.push.run_cmd") as mock_run:
            mock_run.return_value = MagicMock(stdout="", returncode=0)
            _stage_modified_lockfiles(cwd=None)

        # Only the git diff call should fire; no git add follow-up.
        assert mock_run.call_count == 1


class TestRebaseAndPush:
    """First push of a new branch with no upstream (issue #38).

    A freshly-created local branch has no `@{u}`; the old code ran a bare
    `git pull --rebase` that aborted with "no tracking information" and
    was mislabelled as a rebase CONFLICT. The new-branch path must skip
    the rebase and push with `-u origin <branch>` instead.
    """

    def test_new_branch_unknown_name_errors(self):
        from hyperi_ci.push import _rebase_and_push

        with (
            patch("hyperi_ci.push._has_upstream", return_value=False),
            patch("hyperi_ci.push.get_current_branch", return_value=None),
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            assert _rebase_and_push(cwd=None) == 1
        mock_push.assert_not_called()

    def test_existing_upstream_rebases_then_pushes(self):
        from hyperi_ci.push import _rebase_and_push

        with (
            patch("hyperi_ci.push._has_upstream", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="feat/x"),
            patch("hyperi_ci.push.run_cmd") as mock_run,
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            assert _rebase_and_push(cwd=None) == 0

        commands = [call.args[0] for call in mock_run.call_args_list]
        assert ["git", "pull", "--rebase=merges"] in commands
        mock_push.assert_called_once()

    def test_has_upstream_true_on_zero_exit(self):
        from hyperi_ci.push import _has_upstream

        with patch("hyperi_ci.push.run_cmd") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="origin/main\n")
            assert _has_upstream(cwd=None) is True

    def test_has_upstream_false_on_nonzero_exit(self):
        from hyperi_ci.push import _has_upstream

        with patch("hyperi_ci.push.run_cmd") as mock_run:
            mock_run.return_value = MagicMock(returncode=128, stdout="")
            assert _has_upstream(cwd=None) is False


class TestBumpGate:
    """Predicted-bump gate in the publish path (issue #26)."""

    def _pred(self, bump, last_tag="v1.0.0", minor=None, major=None):
        from hyperi_ci.quality.predicted_bump import BumpPrediction

        return BumpPrediction(
            bump=bump,
            last_tag=last_tag,
            minor_reasons=minor or [],
            major_reasons=major or [],
        )

    def test_patch_passes(self):
        from hyperi_ci.push import _bump_gate

        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("patch"),
        ):
            assert _bump_gate(cwd=None, forced_bump=None) == 0

    def test_minor_blocked_without_optin(self, monkeypatch):
        from hyperi_ci.push import _bump_gate

        monkeypatch.delenv("HYPERCI_ALLOW_MINOR_BUMP", raising=False)
        monkeypatch.delenv("HYPERCI_ALLOW_MAJOR_BUMP", raising=False)
        # HYPERCI_ALLOW_FEAT also satisfies the minor gate -- clear it too,
        # or running the suite under `hyperi-ci push` of a feat commit
        # (which exports it) fails this test on ambient env.
        monkeypatch.delenv("HYPERCI_ALLOW_FEAT", raising=False)
        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("minor", minor=["feat: x"]),
        ):
            assert _bump_gate(cwd=None, forced_bump=None) == 1

    def test_minor_allowed_with_env(self, monkeypatch):
        from hyperi_ci.push import _bump_gate

        monkeypatch.setenv("HYPERCI_ALLOW_MINOR_BUMP", "1")
        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("minor", minor=["feat: x"]),
        ):
            assert _bump_gate(cwd=None, forced_bump=None) == 0

    def test_minor_allowed_by_forced_bump_minor(self, monkeypatch):
        from hyperi_ci.push import _bump_gate

        monkeypatch.delenv("HYPERCI_ALLOW_MINOR_BUMP", raising=False)
        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("minor", minor=["feat: x"]),
        ):
            assert _bump_gate(cwd=None, forced_bump="minor") == 0

    def test_major_blocked_even_with_minor_optin(self, monkeypatch):
        from hyperi_ci.push import _bump_gate

        monkeypatch.setenv("HYPERCI_ALLOW_MINOR_BUMP", "1")
        monkeypatch.delenv("HYPERCI_ALLOW_MAJOR_BUMP", raising=False)
        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("major", major=["feat!: y"]),
        ):
            assert _bump_gate(cwd=None, forced_bump=None) == 1

    def test_major_allowed_with_env(self, monkeypatch):
        from hyperi_ci.push import _bump_gate

        monkeypatch.setenv("HYPERCI_ALLOW_MAJOR_BUMP", "1")
        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("major", major=["feat!: y"]),
        ):
            assert _bump_gate(cwd=None, forced_bump=None) == 0

    def test_none_passes(self):
        from hyperi_ci.push import _bump_gate

        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("none", last_tag=None),
        ):
            assert _bump_gate(cwd=None, forced_bump=None) == 0

    def test_forced_patch_does_not_authorise_minor(self, monkeypatch):
        from hyperi_ci.push import _bump_gate

        monkeypatch.delenv("HYPERCI_ALLOW_MINOR_BUMP", raising=False)
        monkeypatch.delenv("HYPERCI_ALLOW_FEAT", raising=False)
        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("minor", minor=["feat: x"]),
        ):
            assert _bump_gate(cwd=None, forced_bump="patch") == 1

    def test_forced_minor_does_not_authorise_major(self, monkeypatch):
        from hyperi_ci.push import _bump_gate

        monkeypatch.delenv("HYPERCI_ALLOW_MAJOR_BUMP", raising=False)
        monkeypatch.delenv("HYPERCI_ALLOW_BREAKING", raising=False)
        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("major", major=["feat!: y"]),
        ):
            assert _bump_gate(cwd=None, forced_bump="minor") == 1

    def test_allow_feat_authorises_minor(self, monkeypatch):
        # The commit-text opt-in carries the same intent one level up:
        # an operator who set HYPERCI_ALLOW_FEAT to get the feat: commit
        # through must not be re-blocked for the minor it implies.
        from hyperi_ci.push import _bump_gate

        monkeypatch.delenv("HYPERCI_ALLOW_MINOR_BUMP", raising=False)
        monkeypatch.setenv("HYPERCI_ALLOW_FEAT", "1")
        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("minor", minor=["feat: x"]),
        ):
            assert _bump_gate(cwd=None, forced_bump=None) == 0

    def test_allow_breaking_authorises_major(self, monkeypatch):
        from hyperi_ci.push import _bump_gate

        monkeypatch.delenv("HYPERCI_ALLOW_MAJOR_BUMP", raising=False)
        monkeypatch.setenv("HYPERCI_ALLOW_BREAKING", "1")
        with patch(
            "hyperi_ci.quality.predicted_bump.predict_bump",
            return_value=self._pred("major", major=["feat!: y"]),
        ):
            assert _bump_gate(cwd=None, forced_bump=None) == 0


class TestBumpGateWiring:
    """The gate's placement in _publish_push (issue #26 review findings).

    The authoritative gate runs AFTER the pull-rebase so history imported
    from origin is analysed; a gate failure must abort before the push;
    and the forced bump level must be forwarded.
    """

    def _patches(self, **overrides):
        defaults = {
            "require_gh": patch("hyperi_ci.push.require_gh", return_value=True),
            "branch": patch("hyperi_ci.push.get_current_branch", return_value="main"),
            "dirty": patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            "check": patch("hyperi_ci.push._run_check", return_value=0),
            "msg": patch(
                "hyperi_ci.push._get_last_commit_message",
                return_value="fix: thing\n\nPublish: true\n",
            ),
        }
        defaults.update(overrides)
        return defaults

    def test_gate_failure_after_pull_aborts_before_push(self):
        from hyperi_ci.push import _publish_push

        call_order: list[str] = []
        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch(
                "hyperi_ci.push._get_last_commit_message",
                return_value="fix: thing\n\nPublish: true\n",
            ),
            patch(
                "hyperi_ci.push._pull_rebase",
                side_effect=lambda **kw: call_order.append("pull") or 0,
            ),
            patch(
                "hyperi_ci.push._bump_gate",
                side_effect=lambda **kw: call_order.append("gate") or 1,
            ),
            patch("hyperi_ci.push._push_with_env", return_value=0) as mock_push,
        ):
            rc = _publish_push(dry_run=False, force=False, bump=None, cwd=None)

        assert rc == 1
        # Gate ran after the pull (so imported history is analysed) and
        # the push never happened.
        assert call_order == ["pull", "gate"]
        mock_push.assert_not_called()

    def test_gate_receives_forced_bump(self):
        from hyperi_ci.push import _publish_push

        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._compute_next_version", return_value="1.5.5"),
            patch("hyperi_ci.push._write_version_and_commit", return_value=0),
            patch("hyperi_ci.push._pull_rebase", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=0) as mock_gate,
            patch("hyperi_ci.push._push_with_env", return_value=0),
        ):
            rc = _publish_push(dry_run=False, force=False, bump="minor", cwd=None)

        assert rc == 0
        assert mock_gate.call_args.kwargs["forced_bump"] == "minor"

    def test_dry_run_gates_local_range(self):
        # Dry run mutates nothing, so it gates the LOCAL range before the
        # early returns - a blocked bump surfaces without a pull.
        from hyperi_ci.push import _publish_push

        with (
            patch("hyperi_ci.push.require_gh", return_value=True),
            patch("hyperi_ci.push.get_current_branch", return_value="main"),
            patch("hyperi_ci.push._check_dirty_tree", return_value=0),
            patch("hyperi_ci.push._run_check", return_value=0),
            patch("hyperi_ci.push._bump_gate", return_value=1) as mock_gate,
            patch("hyperi_ci.push._pull_rebase", return_value=0) as mock_pull,
        ):
            rc = _publish_push(dry_run=True, force=False, bump=None, cwd=None)

        assert rc == 1
        mock_gate.assert_called_once()
        mock_pull.assert_not_called()


def git(*args: str, cwd: Path) -> str:
    """Run git with a fixed identity and return its stripped stdout."""
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return done.stdout.strip()


def commit(work: Path, name: str) -> None:
    """Commit a one-line file called ``name``."""
    (work / name).write_text(name, encoding="utf-8")
    git("add", name, cwd=work)
    git("commit", "-q", "-m", f"fix: {name}", cwd=work)


def test_pull_rebase_refuses_a_branch_rebased_onto_main(tmp_path: Path) -> None:
    """A rebased branch is refused, not reset to its stale remote copy."""
    from hyperi_ci.push import _pull_rebase, _rewrites

    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    git("clone", "-q", str(origin), str(work), cwd=tmp_path)
    commit(work, "a")
    git("push", "-q", "origin", "main", cwd=work)
    git("switch", "-q", "-c", "feature", cwd=work)
    commit(work, "c")
    git("push", "-q", "-u", "origin", "feature", cwd=work)
    git("switch", "-q", "main", cwd=work)
    commit(work, "b")
    git("push", "-q", "origin", "main", cwd=work)
    git("switch", "-q", "feature", cwd=work)
    git("rebase", "-q", "main", cwd=work)
    rebased = git("rev-parse", "HEAD", cwd=work)

    assert _pull_rebase(cwd=str(work)) == 1
    assert git("rev-parse", "HEAD", cwd=work) == rebased

    other = tmp_path / "other"
    git("clone", "-q", "-b", "feature", str(origin), str(other), cwd=tmp_path)
    (other / "d").write_text("d", encoding="utf-8")
    git("add", "d", cwd=other)
    git("-c", "user.email=mate@example.com", "commit", "-qm", "fix: d", cwd=other)
    git("push", "-q", "origin", "feature", cwd=other)
    git("fetch", "-q", cwd=work)
    assert not _rewrites("@{u}", cwd=str(work))


def test_pull_rebase_refuses_an_amended_commit(tmp_path: Path) -> None:
    """An amend that changed the patch is refused, not replayed onto its old copy."""
    from hyperi_ci.push import _lease, _pull_rebase

    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    git("clone", "-q", str(origin), str(work), cwd=tmp_path)
    commit(work, "a")
    git("push", "-q", "origin", "main", cwd=work)
    git("switch", "-q", "-c", "feature", cwd=work)
    commit(work, "c")
    git("push", "-q", "-u", "origin", "feature", cwd=work)
    pushed = git("rev-parse", "HEAD", cwd=work)
    (work / "e").write_text("e", encoding="utf-8")
    git("add", "e", cwd=work)
    git("commit", "-q", "--amend", "--no-edit", cwd=work)
    amended = git("rev-parse", "HEAD", cwd=work)

    assert _pull_rebase(cwd=str(work)) == 1
    assert git("rev-parse", "HEAD", cwd=work) == amended
    assert git("rev-list", "--count", "main..HEAD", cwd=work) == "1"
    assert _lease("@{u}", cwd=str(work)) == f"=feature:{pushed}"


def test_pull_rebase_keeps_a_merge_from_main(tmp_path: Path) -> None:
    """A branch that merged main pushes as it is, not as copies of main's commits."""
    from hyperi_ci.push import _pull_rebase

    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    git("clone", "-q", str(origin), str(work), cwd=tmp_path)
    commit(work, "a")
    commit(work, "b")
    git("push", "-q", "origin", "main", cwd=work)
    git("switch", "-q", "-c", "feature", "HEAD~1", cwd=work)
    commit(work, "c")
    git("push", "-q", "-u", "origin", "feature", cwd=work)
    git("merge", "-q", "--no-edit", "main", cwd=work)
    merged = git("rev-parse", "HEAD", cwd=work)

    assert _pull_rebase(cwd=str(work)) == 0
    assert git("rev-parse", "HEAD", cwd=work) == merged
    assert git("rev-list", "--count", "origin/feature..HEAD", cwd=work) == "2"


def _two_remotes(tmp_path: Path) -> Path:
    """Return a clone of ``origin.git`` with ``ga.git`` added as a second remote."""
    origin, ga, work = tmp_path / "origin.git", tmp_path / "ga.git", tmp_path / "work"
    for bare in (origin, ga):
        git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    git("clone", "-q", str(origin), str(work), cwd=tmp_path)
    git("remote", "add", "ga", str(ga), cwd=work)
    commit(work, "a")
    git("push", "-q", "origin", "main", cwd=work)
    git("push", "-q", "ga", "main", cwd=work)
    return work


def _holds_feature(bare: Path) -> bool:
    return bool(git("for-each-ref", "refs/heads/feature", cwd=bare))


@pytest.mark.parametrize(
    ("settings", "rc", "lands_in"),
    [
        ({}, 0, "origin"),
        ({"branch.feature.remote": "ga"}, 0, "ga"),
        ({"remote.pushDefault": "ga"}, 0, "ga"),
        (
            {"branch.feature.remote": "origin", "branch.feature.pushRemote": "ga"},
            0,
            "ga",
        ),
        ({"branch.feature.remote": "."}, 0, "origin"),
        ({"branch.feature.remote": "nowhere"}, 1, None),
    ],
    ids=[
        "nothing-set",
        "branch-remote-never-fetched",
        "push-default",
        "push-remote-beats-branch-remote",
        "local-remote",
        "unknown-remote",
    ],
)
def test_a_first_push_goes_to_the_remote_git_would_use(
    tmp_path: Path, settings: dict[str, str], rc: int, lands_in: str | None
) -> None:
    """A branch with no fetched upstream pushes where git would, not to origin (#1053)."""
    from hyperi_ci.push import _rebase_and_push

    work = _two_remotes(tmp_path)
    git("switch", "-q", "-c", "feature", cwd=work)
    commit(work, "b")
    for key, value in settings.items():
        git("config", key, value, cwd=work)

    assert _rebase_and_push(cwd=str(work)) == rc
    for name in ("origin", "ga"):
        assert _holds_feature(tmp_path / f"{name}.git") is (name == lands_in)
    if lands_in == "ga":
        assert git("config", "--get", "branch.feature.remote", cwd=work) == "ga"


def test_a_release_rebase_pulls_from_the_branch_remote(tmp_path: Path) -> None:
    """``push --release`` rebases main onto the remote it tracks (#1053)."""
    from hyperi_ci.push import _pull_rebase

    work = _two_remotes(tmp_path)
    git("config", "branch.main.remote", "ga", cwd=work)
    other = tmp_path / "other"
    git("clone", "-q", str(tmp_path / "ga.git"), str(other), cwd=tmp_path)
    commit(other, "from-ga")
    git("push", "-q", "origin", "main", cwd=other)

    assert _pull_rebase(branch="main", cwd=str(work)) == 0
    assert (work / "from-ga").exists()
