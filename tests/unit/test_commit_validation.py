# Project:   HyperI CI
# File:      tests/unit/test_commit_validation.py
# Purpose:   Tests for commit message validation
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from hyperi_ci.cli import app
from hyperi_ci.quality import commit_validation as cv
from hyperi_ci.quality.commit_validation import (
    ValidationResult,
    format_rejection,
    format_type_list,
    validate_message,
)
from tests.git_helpers import commit, git, init_repo


@pytest.mark.parametrize(
    ("message", "code", "says"),
    [
        pytest.param("fix: correct the parser", 0, "", id="valid"),
        pytest.param("fixed the parser", 1, "Computer says no", id="invalid"),
        pytest.param(None, 1, "Cannot read the commit message file", id="no-file"),
    ],
)
def test_check_commit_reads_a_message_file(
    tmp_path: Path, message: str | None, code: int, says: str
) -> None:
    path = tmp_path / "MSG"
    if message is not None:
        path.write_text(message, encoding="utf-8")
    result = CliRunner().invoke(app, ["check-commit", str(path)])
    assert result.exit_code == code
    assert says in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)


# ---------------------------------------------------------------------------
# Valid messages
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "fix: correct null pointer in parser",
        "sec: patch SQL injection vulnerability",
        "security: patch SQL injection vulnerability",
        "spike: evaluate new serialisation library",
        "chore: update dependencies",
        "docs: update README",
        "test: add integration tests for parser",
        "refactor: extract validation helper",
        "ci: add matrix builds for multiple Python versions",
        "infra: provision new k8s nodes",
        "ops: rotate API keys",
        "cleanup: remove deprecated handler",
        "data: migrate events schema to v3",
        "debt: address legacy timeout handling",
        "design: update component interaction diagram",
        "meta: update team contribution process",
        "review: audit logging configuration",
        "ui: align button styles with design system",
        "perf: optimise batch processing throughput",
        "hotfix: prevent crash on empty payload",
        "fix: abc",
        "fix: " + "a" * 100,
        "fix: handle empty config",
        "Merge branch 'main' into feature/something",
        "chore: version 1.2.3 [skip ci]",
        "chore: version 1.2.3-dev.4 [skip ci]",
    ],
    ids=lambda message: message[:40],
)
def test_valid_message(message: str) -> None:
    result = validate_message(message)
    assert result.valid is True
    assert result.error_type == ""


def test_feat_with_scope_requires_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """`feat:` is gated behind HYPERCI_ALLOW_FEAT: a MINOR bump needs a deliberate opt-in."""
    # `hyperi-ci push --allow-feat` exports the variable to the test phase too.
    monkeypatch.delenv("HYPERCI_ALLOW_FEAT", raising=False)
    result = validate_message("feat(auth): add OAuth2 support")
    assert result.valid is False
    assert result.error_type == "feat_without_opt_in"

    monkeypatch.setenv("HYPERCI_ALLOW_FEAT", "1")
    result = validate_message("feat(auth): add OAuth2 support")
    assert result.valid is True
    assert result.error_type == ""


# ---------------------------------------------------------------------------
# Rejections: each message and the error types it may carry
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "error_types"),
    [
        ("updated the readme file", ("no_prefix",)),
        ("", ("no_prefix",)),
        (": missing type", ("no_prefix",)),
        ("   ", ("no_prefix",)),
        ("update: something useful", ("unknown_type",)),
        ("fixx: close to fix but not quite", ("unknown_type",)),
        ("Fix: capitalised prefix should fail", ("no_prefix", "unknown_type")),
        ("fix: ab", ("description_too_short",)),
        ("fix: a", ("description_too_short",)),
        ("fix: ", ("description_too_short", "no_prefix")),
        ("fix: " + "a" * 101, ("description_too_long",)),
        ("fix: " + "a" * 200, ("description_too_long",)),
        ("fix: This starts with a capital letter", ("uppercase_description",)),
        ("fix: ALL CAPS DESCRIPTION", ("uppercase_description",)),
        ("fix: fix bug\n\nGenerated with Claude Code", ("ai_attribution",)),
        (
            "fix: add feature\n\nCo-Authored-By: Claude <noreply@anthropic.com>",
            ("ai_attribution",),
        ),
        (
            "feat: new feature\n\nCo-Authored-By: Copilot <noreply@github.com>",
            ("ai_attribution",),
        ),
        (
            "fix: patch\n\nCo-Authored-By: Gemini <noreply@google.com>",
            ("ai_attribution",),
        ),
        ("chore: update config\n\nAssisted by Cursor IDE", ("ai_attribution",)),
    ],
    ids=lambda value: value[:40] if isinstance(value, str) else "",
)
def test_rejected_message(message: str, error_types: tuple[str, ...]) -> None:
    result = validate_message(message)
    assert result.valid is False
    assert result.error_type in error_types


# ---------------------------------------------------------------------------
# Bump-discipline gates
# ---------------------------------------------------------------------------


class TestFeatGate:
    """`feat:` is gated behind HYPERCI_ALLOW_FEAT.

    Rationale: HyperI policy is `feat:` RARELY (genuinely new user-facing
    feature). LLM/automation tendency is to over-bump by labeling small
    additions as `feat:`. The gate forces a deliberate opt-in decision.
    """

    def test_feat_without_opt_in_rejected(self, monkeypatch) -> None:
        monkeypatch.delenv("HYPERCI_ALLOW_FEAT", raising=False)
        result = validate_message("feat: add new endpoint")
        assert result.valid is False
        assert result.error_type == "feat_without_opt_in"
        assert "MINOR bump" in result.reason
        assert "HYPERCI_ALLOW_FEAT" in result.reason

    @pytest.mark.parametrize(
        ("value", "valid"), [("1", True), ("true", True), ("0", False)]
    )
    def test_the_env_var_spellings(self, monkeypatch, value: str, valid: bool) -> None:
        monkeypatch.setenv("HYPERCI_ALLOW_FEAT", value)
        result = validate_message("feat: add daemon mode")
        assert result.valid is valid
        assert result.error_type == ("" if valid else "feat_without_opt_in")


class TestFeatTrailerSurvivesTheSquash:
    """The env var dies at the squash button; the trailer rides the message (#131)."""

    @pytest.mark.parametrize(
        ("message", "valid"),
        [
            pytest.param(
                "feat: add daemon mode\n\nWhy it exists.\n\nAllow-Feat: true\n",
                True,
                id="trailer",
            ),
            pytest.param(
                "feat: add daemon mode (#209)\n\n"
                "* feat: add daemon mode\n\n"
                "Allow-Feat: true\n\n"
                "* fix: tidy the helper\n",
                True,
                id="squashed-shape",
            ),
            pytest.param(
                "feat: add daemon mode\n\nallow-feat:   TRUE\n",
                True,
                id="case-and-spacing",
            ),
            pytest.param("feat: add daemon mode\n\nAllow-Feat: yes\n", True, id="yes"),
            pytest.param("feat: add daemon mode\n\nAllow-Feat: 1\n", True, id="one"),
            pytest.param(
                "feat: add daemon mode\n\nAllow-Feat: false\n", False, id="falsy"
            ),
        ],
    )
    def test_the_trailer_decides(self, monkeypatch, message: str, valid: bool) -> None:
        monkeypatch.delenv("HYPERCI_ALLOW_FEAT", raising=False)
        result = validate_message(message)
        assert result.valid is valid
        assert result.error_type == ("" if valid else "feat_without_opt_in")

    def test_the_rejection_names_the_trailer(self, monkeypatch) -> None:
        monkeypatch.delenv("HYPERCI_ALLOW_FEAT", raising=False)
        assert "Allow-Feat" in validate_message("feat: add daemon mode").reason

    def test_it_does_not_unlock_a_breaking_change(self, monkeypatch) -> None:
        # Major bumps stay human-only -- the trailer confirms `feat:` and nothing else.
        monkeypatch.delenv("HYPERCI_ALLOW_FEAT", raising=False)
        monkeypatch.delenv("HYPERCI_ALLOW_BREAKING", raising=False)
        msg = "feat: add daemon mode\n\nBREAKING CHANGE: drops v1\n\nAllow-Feat: true\n"
        result = validate_message(msg)
        assert result.valid is False
        assert result.error_type == "breaking_change_without_opt_in"


class TestBreakingChangeGate:
    """`BREAKING CHANGE:` in body is gated behind HYPERCI_ALLOW_BREAKING.

    Rationale: semantic-release scans the entire commit body for the
    literal string `BREAKING CHANGE:` and treats it as a footer marker
    triggering a MAJOR bump -- even when written as documentation
    reference. The gate forces a deliberate opt-in.
    """

    def test_breaking_change_without_opt_in_rejected(self) -> None:
        msg = (
            "fix: rename helper function\n\n"
            "Note: BREAKING CHANGE: this rename affects downstream code.\n"
        )
        result = validate_message(msg)
        assert result.valid is False
        assert result.error_type == "breaking_change_without_opt_in"
        assert "MAJOR bump" in result.reason

    def test_breaking_change_with_opt_in_accepted(self, monkeypatch) -> None:
        monkeypatch.setenv("HYPERCI_ALLOW_BREAKING", "1")
        msg = (
            "fix: rename helper function\n\n"
            "BREAKING CHANGE: rename affects downstream callers.\n"
        )
        result = validate_message(msg)
        assert result.valid is True

    def test_breaking_change_mid_body_paragraph_gated(self) -> None:
        # Even when the marker appears mid-paragraph (not as a typical
        # footer at the end), conventional-commits-parser scans the
        # whole body and treats it as a major-bump trigger. The gate
        # must catch this case -- it's exactly how AI agents have
        # accidentally bumped majors in the past (writing
        # "BREAKING CHANGE:" as a documentation reference).
        msg = (
            "fix: tighten commit guidance\n\n"
            "Note that BREAKING CHANGE: footers must be authored by\n"
            "humans, never auto-generated.\n"
        )
        result = validate_message(msg)
        assert result.valid is False
        assert result.error_type == "breaking_change_without_opt_in"

    def test_uppercase_hyphenated_form_also_gated(self) -> None:
        # `BREAKING-CHANGE:` (with hyphen) is ALSO a conventional-commits
        # major-bump trigger. We block it for the same reason -- agents
        # would otherwise write `BREAKING-CHANGE:` as a "documentation
        # reference" and accidentally bump major. The documented escape
        # for documentation references is lowercase or differently-
        # formatted (see test_lowercase_form_not_gated below).
        msg = "fix: rename helper\n\nBREAKING-CHANGE: rename affects callers.\n"
        result = validate_message(msg)
        assert result.valid is False
        assert result.error_type == "breaking_change_without_opt_in"

    def test_lowercase_form_not_gated(self) -> None:
        # semantic-release matches the literal uppercase string only.
        # Free-form body text mentioning 'breaking change' is fine.
        msg = "fix: rephrase docs\n\nThis rephrases the breaking change explanation.\n"
        result = validate_message(msg)
        assert result.valid is True

    def test_descriptive_phrasing_not_gated(self) -> None:
        # Operator-friendly phrases like 'breaking-change footer' or
        # 'breaking change marker' (no colon, no uppercase BREAKING)
        # don't fire. This is the documented escape hatch for
        # commit-body documentation references.
        msg = (
            "fix: tidy commit conventions\n\n"
            "Document the breaking-change footer convention.\n"
            "The breaking change marker is required for major bumps.\n"
        )
        result = validate_message(msg)
        assert result.valid is True


# ---------------------------------------------------------------------------
# format_rejection and format_type_list
# ---------------------------------------------------------------------------


class TestFormatRejection:
    def test_starts_with_computer_says_no(self) -> None:
        result = ValidationResult(
            valid=False, reason="test reason", error_type="no_prefix"
        )
        output = format_rejection(result, "some bad commit message")
        assert output.startswith("Computer says no.")

    def test_includes_original_message(self) -> None:
        original = "this is what I typed"
        result = ValidationResult(
            valid=False, reason="test reason", error_type="no_prefix"
        )
        output = format_rejection(result, original)
        assert original in output

    def test_no_prefix_includes_accepted_prefixes(self) -> None:
        result = ValidationResult(
            valid=False, reason="missing prefix", error_type="no_prefix"
        )
        output = format_rejection(result, "bad message")
        # At minimum, the most common types should appear
        assert "fix:" in output or "feat:" in output or "chore:" in output

    @pytest.mark.parametrize(
        ("reason", "error_type", "original"),
        [
            ("unknown type: xyz", "unknown_type", "xyz: do something"),
            ("description too long", "description_too_long", "fix: " + "a" * 120),
            (
                "AI attribution found",
                "ai_attribution",
                "fix: thing\n\nGenerated with Claude Code",
            ),
        ],
    )
    def test_every_error_type_says_no(
        self, reason: str, error_type: str, original: str
    ) -> None:
        result = ValidationResult(valid=False, reason=reason, error_type=error_type)
        assert "Computer says no." in format_rejection(result, original)

    @pytest.mark.parametrize("original", ["", "\n", "   \n\n"])
    def test_an_empty_message_is_rejected_not_crashed(self, original: str) -> None:
        result = validate_message(original)
        output = format_rejection(result, original)
        assert output.startswith("Computer says no.")
        assert f"Reason: {result.reason}" in output


def test_the_type_list_names_every_release_type() -> None:
    output = format_type_list()
    for t in ("fix", "feat", "chore", "perf", "hotfix", "sec", "security"):
        assert t in output, f"Expected '{t}' in format_type_list() output"


# ---------------------------------------------------------------------------
# Degraded backstop, advisory-vs-fatal (issue #52)
#
# Resolving the range itself is tested in test_commit_range.py, where the
# resolver lives.
# ---------------------------------------------------------------------------


def _write_push_event(tmp_path: Path, before: str, after: str) -> Path:
    payload = tmp_path / "event.json"
    payload.write_text(json.dumps({"before": before, "after": after}))
    return payload


class TestRunDegraded:
    """run() must never silently pass having validated nothing (issue #52)."""

    def test_degraded_validates_head_and_warns(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = init_repo(tmp_path)
        # HEAD is a BAD commit; degraded path must still catch it.
        commit(repo, "seed proper base commit")  # non-conventional but skipped? no
        git(repo, "commit", "--allow-empty", "-q", "-m", "Broken Subject No Prefix")
        monkeypatch.chdir(repo)
        monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
        # Unresolvable: zeros before, no origin.
        payload = _write_push_event(tmp_path, "0" * 40, "HEAD")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(payload))
        monkeypatch.setattr(cv, "is_ci", lambda: True)
        # Capture the (legitimate) degraded warning so it doesn't leak into
        # CI logs from the test run itself.
        warns: list[str] = []
        monkeypatch.setattr(cv, "warn", lambda m: warns.append(m))

        from hyperi_ci.config import CIConfig

        rc = cv.run(CIConfig())
        # Degraded, but HEAD is invalid -> must FAIL, not silent-pass.
        assert rc == 1
        assert any("DEGRADED" in w for w in warns)  # warns loudly, never silent

    def test_degraded_head_valid_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = init_repo(tmp_path)
        commit(repo, "fix: a good head commit")
        monkeypatch.chdir(repo)
        monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
        payload = _write_push_event(tmp_path, "0" * 40, "HEAD")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(payload))
        monkeypatch.setattr(cv, "is_ci", lambda: True)
        monkeypatch.setattr(cv, "warn", lambda _m: None)  # capture degraded warning

        from hyperi_ci.config import CIConfig

        rc = cv.run(CIConfig())
        assert rc == 0


def _write_pr_event(tmp_path: Path, base_sha: str) -> Path:
    payload = tmp_path / "event.json"
    payload.write_text(json.dumps({"pull_request": {"base": {"sha": base_sha}}}))
    return payload


class TestRunAdvisoryOnPR:
    """On a pull_request a failing commit is ADVISORY (warn, exit 0): branch
    commits may be squashed away and are never re-validated on the merge-to-
    main push. The push path stays FATAL (see TestRunDegraded)."""

    def test_pr_failure_is_advisory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = init_repo(tmp_path)
        base = commit(repo, "fix: base")
        # GitHub branch-normalised squashy subject -> no valid prefix.
        git(repo, "commit", "--allow-empty", "-q", "-m", "Feat/bad squashy subject")
        monkeypatch.chdir(repo)
        monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(_write_pr_event(tmp_path, base)))
        monkeypatch.setattr(cv, "is_ci", lambda: True)
        warns: list[str] = []
        errors: list[str] = []
        monkeypatch.setattr(cv, "warn", lambda m: warns.append(m))
        monkeypatch.setattr(cv, "error", lambda m: errors.append(m))

        from hyperi_ci.config import CIConfig

        rc = cv.run(CIConfig())
        # Advisory: a bad commit must NOT hard-fail a PR...
        assert rc == 0
        # ...but the problem is still surfaced, via warn (not error).
        assert any("would fail validation on merge to main" in w for w in warns)
        assert errors == []

    def test_pr_all_valid_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = init_repo(tmp_path)
        base = commit(repo, "fix: base")
        commit(repo, "fix: good change")
        monkeypatch.chdir(repo)
        monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(_write_pr_event(tmp_path, base)))
        monkeypatch.setattr(cv, "is_ci", lambda: True)

        from hyperi_ci.config import CIConfig

        rc = cv.run(CIConfig())
        assert rc == 0


def _write_merge_group_event(tmp_path: Path, base_sha: str, head_sha: str) -> Path:
    payload = tmp_path / "event.json"
    payload.write_text(
        json.dumps({"merge_group": {"base_sha": base_sha, "head_sha": head_sha}})
    )
    return payload


class TestRunFatalInMergeQueue:
    """A merge queue tests the squash commit main fast-forwards to (issue
    #228), so a bad subject there is the landing gate firing before the
    landing. Advisory would let it merge and fail post-hoc on the push."""

    def test_queue_failure_is_fatal(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = init_repo(tmp_path)
        base = commit(repo, "fix: base")
        head = commit(repo, "Bad squash subject (#12)")
        monkeypatch.chdir(repo)
        monkeypatch.setenv("GITHUB_EVENT_NAME", "merge_group")
        monkeypatch.setenv(
            "GITHUB_EVENT_PATH", str(_write_merge_group_event(tmp_path, base, head))
        )
        monkeypatch.setattr(cv, "is_ci", lambda: True)
        errors: list[str] = []
        monkeypatch.setattr(cv, "error", lambda m: errors.append(m))

        from hyperi_ci.config import CIConfig

        assert cv.run(CIConfig()) == 1
        assert any("Bad squash subject" in e for e in errors)

    def test_queue_valid_squash_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = init_repo(tmp_path)
        # A bad commit BEFORE base is outside the queue's range and must not count.
        commit(repo, "Old bad subject already on main")
        base = commit(repo, "fix: base")
        head = commit(repo, "fix: the squash that lands (#12)")
        monkeypatch.chdir(repo)
        monkeypatch.setenv("GITHUB_EVENT_NAME", "merge_group")
        monkeypatch.setenv(
            "GITHUB_EVENT_PATH", str(_write_merge_group_event(tmp_path, base, head))
        )
        monkeypatch.setattr(cv, "is_ci", lambda: True)

        from hyperi_ci.config import CIConfig

        assert cv.run(CIConfig()) == 0


_REPO = "hyperi-io/example"
_PR_NUMBER = 207


_PR_PATH = f"repos/{_REPO}/pulls/{_PR_NUMBER}"


def _write_titled_pr_event(
    tmp_path: Path,
    base_sha: str,
    title: str | None,
    body: str = "",
    commits: int | None = None,
) -> Path:
    pr: dict[str, object] = {"number": _PR_NUMBER, "base": {"sha": base_sha}}
    if title is not None:
        pr["title"] = title
        pr["body"] = body
    if commits is not None:
        pr["commits"] = commits
    payload = tmp_path / "event.json"
    payload.write_text(json.dumps({"pull_request": pr}))
    return payload


class _FakeGh:
    """Stands in for `gh api`: records each call and answers with the PR.

    With no PR to answer, the call fails the way a 404 does.
    """

    def __init__(
        self,
        *,
        pr: dict | None = None,
        raises: Exception | None = None,
    ) -> None:
        self.calls: list[list[str]] = []
        self._answers = {_PR_PATH: pr}
        self._raises = raises

    def __call__(
        self, args: list[str], **_kwargs: object
    ) -> subprocess.CompletedProcess:
        self.calls.append(args)
        if self._raises is not None:
            raise self._raises
        answer = self._answers.get(args[-1])
        if answer is None:
            return subprocess.CompletedProcess(["gh", *args], 1, "", "HTTP 404")
        return subprocess.CompletedProcess(["gh", *args], 0, json.dumps(answer), "")


class _Log:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.warns: list[str] = []
        self.errors: list[str] = []
        self.successes: list[str] = []
        monkeypatch.setattr(cv, "warn", self.warns.append)
        monkeypatch.setattr(cv, "error", self.errors.append)
        monkeypatch.setattr(cv, "success", self.successes.append)


@pytest.fixture
def pr_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Set up a pull_request run over a repo with one valid branch commit.

    Returns a callable taking the payload title, the fake `gh`, and whether
    a token is present; it returns the fake so a test can read its calls.
    """
    repo = init_repo(tmp_path)
    base = commit(repo, "fix: base")
    commit(repo, "fix: good branch commit")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_REPOSITORY", _REPO)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("HYPERCI_ALLOW_FEAT", raising=False)
    monkeypatch.setattr(cv, "is_ci", lambda: True)

    def setup(
        payload_title: str | None,
        gh: _FakeGh,
        *,
        token: bool = True,
        body: str = "",
        commits: int | None = None,
    ) -> _FakeGh:
        event = _write_titled_pr_event(tmp_path, base, payload_title, body, commits)
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
        if token:
            monkeypatch.setenv("GH_TOKEN", "fake-token")
        else:
            monkeypatch.delenv("GH_TOKEN", raising=False)
        monkeypatch.setattr(cv, "gh_run", gh)
        return gh

    return setup


def _pr(title: str, commits: int | None = 2, **extra: object) -> dict:
    """A PR object from the API; two commits by default, so the title lands."""
    pr: dict[str, object] = {"title": title, **extra}
    if commits is not None:
        pr["commits"] = commits
    return pr


class TestRunPrTitle:
    """A squash merge of a PR with several commits lands the PR title as the
    subject on main, so a bad title is fatal on the PR even though branch
    commits are advisory (dfe-fetcher #207 landed as ae9046d and failed
    main's push run)."""

    def test_bad_title_is_fatal(self, pr_run, monkeypatch: pytest.MonkeyPatch) -> None:
        log = _Log(monkeypatch)
        pr_run("fix: GA public tree", _FakeGh(pr=_pr("fix: GA public tree")))

        assert cv.run() == 1
        assert any("squash merge makes it the" in e for e in log.errors)
        assert any("(2 commit(s))" in e for e in log.errors)
        assert any("lowercase letter (got 'G')" in e for e in log.errors)

    def test_good_title_passes(self, pr_run, monkeypatch: pytest.MonkeyPatch) -> None:
        log = _Log(monkeypatch)
        pr_run("fix: ga public tree", _FakeGh(pr=_pr("fix: ga public tree")))

        assert cv.run() == 0
        assert any("(PR title; 2 commit(s))" in s for s in log.successes)
        assert log.errors == []
        assert log.warns == []

    def test_live_title_wins_over_the_stale_payload(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        gh = pr_run("fix: GA public tree", _FakeGh(pr=_pr("fix: ga public tree")))

        assert cv.run() == 0
        assert gh.calls == [["api", _PR_PATH]]
        assert log.warns == []

    @pytest.mark.parametrize(
        "gh",
        [
            _FakeGh(),
            _FakeGh(raises=FileNotFoundError("gh")),
            _FakeGh(raises=subprocess.TimeoutExpired("gh", 30)),
        ],
        ids=["api-error", "gh-missing", "timeout"],
    )
    def test_api_failure_falls_back_to_the_payload(
        self, pr_run, monkeypatch: pytest.MonkeyPatch, gh: _FakeGh
    ) -> None:
        log = _Log(monkeypatch)
        pr_run("fix: GA public tree", gh, commits=3)

        assert cv.run() == 1
        assert any("from the event payload" in w for w in log.warns)
        assert any("re-run" in w for w in log.warns)

    def test_no_token_uses_the_payload_without_calling_the_api(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        gh = pr_run("fix: ga public tree", _FakeGh(), token=False)

        assert cv.run() == 0
        assert gh.calls == []
        assert any("no GH_TOKEN" in w for w in log.warns)

    def test_missing_payload_title_skips_with_a_warning(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        pr_run(None, _FakeGh(), token=False)

        assert cv.run() == 0
        assert any("PR title NOT validated" in w for w in log.warns)

    def test_missing_payload_file_skips_with_a_warning(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        pr_run(None, _FakeGh())
        monkeypatch.setenv("GITHUB_EVENT_PATH", "/nonexistent/event.json")

        assert cv.run() == 0
        assert any("PR title NOT validated" in w for w in log.warns)

    def test_bad_branch_commits_stay_advisory_under_a_good_title(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        git(Path.cwd(), "commit", "--allow-empty", "-q", "-m", "WIP Bad Subject")
        pr_run("fix: good title", _FakeGh(pr=_pr("fix: good title")))

        assert cv.run() == 0
        assert any("would fail validation on merge" in w for w in log.warns)
        assert log.errors == []

    def test_feat_title_needs_its_confirmation(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        pr_run("feat: new command", _FakeGh(pr=_pr("feat: new command")))

        assert cv.run() == 1
        assert any("MINOR bump" in e for e in log.errors)

    def test_feat_title_confirmed_by_a_branch_commit_trailer(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        git(
            Path.cwd(),
            "commit",
            "--allow-empty",
            "-q",
            "-m",
            "feat: new command\n\nAllow-Feat: true",
        )
        pr_run("feat: new command", _FakeGh(pr=_pr("feat: new command", body="")))

        assert cv.run() == 0
        assert any("(PR title; " in s for s in log.successes)

    def test_a_trailer_only_in_the_description_does_not_confirm(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The squash body is the branch's commit messages, so the description
        # never lands and main's push run rejects the feat:.
        log = _Log(monkeypatch)
        pr = _pr("feat: new command", body="Adds the command.\n\nAllow-Feat: true")
        pr_run("feat: new command", _FakeGh(pr=pr))

        assert cv.run() == 1
        assert any("does not land the description" in e for e in log.errors)
        assert any("trailer in a commit on the branch" in e for e in log.errors)

    @pytest.mark.parametrize("event", ["push", "merge_group"])
    def test_other_events_never_read_a_title(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str
    ) -> None:
        repo = init_repo(tmp_path)
        base = commit(repo, "fix: base")
        head = commit(repo, "fix: the change that lands")
        monkeypatch.chdir(repo)
        monkeypatch.setenv("GITHUB_EVENT_NAME", event)
        payload = (
            _write_push_event(tmp_path, base, head)
            if event == "push"
            else _write_merge_group_event(tmp_path, base, head)
        )
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(payload))
        monkeypatch.setenv("GITHUB_REPOSITORY", _REPO)
        monkeypatch.setenv("GH_TOKEN", "fake-token")
        monkeypatch.setattr(cv, "is_ci", lambda: True)
        gh = _FakeGh(pr=_pr("Bad Title"))
        monkeypatch.setattr(cv, "gh_run", gh)
        log = _Log(monkeypatch)

        assert cv.run() == 0
        assert gh.calls == []
        assert not any("PR title" in m for m in log.warns + log.successes)


class TestTheSquashSuffixCounts:
    """GitHub appends ` (#N)` to a squash subject, and main's push run
    measures the subject with it."""

    @staticmethod
    def _title(length: int) -> str:
        return "fix: " + "a" * length

    def test_the_real_pr_number_is_reserved(self) -> None:
        # " (#207)" is 7 characters.
        fits = cv._title_result({"title": self._title(93), "number": 207}, [])
        over = cv._title_result({"title": self._title(94), "number": 207}, [])
        assert fits.valid
        assert not over.valid
        assert over.error_type == "description_too_long"
        assert "maximum 93" in over.reason
        assert "(#207)" in over.reason

    def test_an_unknown_number_reserves_eight(self) -> None:
        fits = cv._title_result({"title": self._title(92)}, [])
        over = cv._title_result({"title": self._title(93)}, [])
        assert fits.valid
        assert not over.valid
        assert "maximum 92" in over.reason

    def test_a_one_commit_squash_reserves_it_too(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        _reword_head(self._title(95))
        pr = _pr("fix: good title", commits=1, head={"sha": _head()}, number=207)
        pr_run("fix: good title", _FakeGh(pr=pr))

        assert cv.run() == 1
        assert any("maximum 93" in e for e in log.errors)

    def test_a_plain_commit_keeps_the_full_cap(self) -> None:
        assert cv.validate_message(self._title(100)).valid


def _head() -> str:
    return git(Path.cwd(), "rev-parse", "HEAD")


def _reword_head(message: str) -> None:
    git(Path.cwd(), "commit", "--amend", "--allow-empty", "-q", "-m", message)


class TestRunSquashSubject:
    """GitHub's default squash subject, ``COMMIT_OR_PR_TITLE``, lands a
    one-commit PR's own commit message, so that commit is fatal there and
    the title only advised on."""

    def test_one_commit_bad_subject_good_title_is_fatal(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        _reword_head("Bad Commit Subject")
        pr = _pr("fix: good title", commits=1, head={"sha": _head()})
        pr_run("fix: good title", _FakeGh(pr=pr))

        assert cv.run() == 1
        assert any("one commit failed validation" in e for e in log.errors)
        assert any("Bad Commit Subject" in e for e in log.errors)

    def test_one_commit_good_subject_bad_title_passes_with_advice(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        pr = _pr("fix: GA public tree", commits=1, head={"sha": _head()})
        pr_run("fix: GA public tree", _FakeGh(pr=pr))

        assert cv.run() == 0
        assert log.errors == []
        assert any("will not land" in w for w in log.warns)
        assert any(
            "(commit " in s and "fix: good branch commit" in s for s in log.successes
        )

    def test_several_commits_make_the_title_fatal(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        pr = _pr("fix: GA public tree", commits=2, head={"sha": _head()})
        pr_run("fix: GA public tree", _FakeGh(pr=pr))

        assert cv.run() == 1
        assert any("PR title failed validation (2 commit(s))" in e for e in log.errors)

    @pytest.mark.parametrize(("extra_commits", "rc"), [(0, 0), (1, 1)])
    def test_the_range_counts_when_the_pr_has_no_commits_field(
        self,
        pr_run,
        monkeypatch: pytest.MonkeyPatch,
        extra_commits: int,
        rc: int,
    ) -> None:
        _Log(monkeypatch)
        for n in range(extra_commits):
            commit(Path.cwd(), f"fix: extra commit {n}")
        pr = _pr("fix: GA public tree", commits=None, head={"sha": _head()})
        pr_run("fix: GA public tree", _FakeGh(pr=pr))

        # One commit lands its own good message; two land the bad title.
        assert cv.run() == rc

    def test_an_unreadable_head_commit_falls_back_to_the_title(
        self, pr_run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        log = _Log(monkeypatch)
        pr = _pr("fix: GA public tree", commits=1, head={"sha": "f" * 40})
        pr_run("fix: GA public tree", _FakeGh(pr=pr))

        assert cv.run() == 1
        assert any("Could not read the PR's one commit" in w for w in log.warns)


class TestAPullRequestFromAnotherRepo:
    """Its commit messages reach main in the squash, where a trailer releases."""

    @staticmethod
    def _run(
        repo: Path,
        monkeypatch: pytest.MonkeyPatch,
        messages: list[str],
        source: str | None,
        title: str = "fix: a change",
    ) -> tuple[int, _Log]:
        base = commit(init_repo(repo), "fix: base")
        for message in messages:
            commit(repo, message)
        head_repo = {"full_name": source, "fork": True} if source else None
        pr = {
            "number": _PR_NUMBER,
            "title": title,
            "commits": len(messages) + 1,
            "base": {"sha": base},
            "head": {"sha": git(repo, "rev-parse", "HEAD"), "repo": head_repo},
        }
        event = repo / "event.json"
        event.write_text(json.dumps({"pull_request": pr}), encoding="utf-8")
        monkeypatch.chdir(repo)
        monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
        monkeypatch.setenv("GITHUB_REPOSITORY", _REPO)
        for name in ("GH_TOKEN", "GITHUB_TOKEN", "HYPERCI_ALLOW_FEAT"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(cv, "is_ci", lambda: True)
        log = _Log(monkeypatch)
        return cv.run(), log

    @pytest.mark.parametrize(
        ("message", "source", "expected"),
        [
            ("fix: a\n\nRelease: true", "alice/repo", 1),
            ("fix: a\n\nrelease: TRUE\n\nmore text", "alice/repo", 1),
            ("fix: a\n\nPublish: true", "alice/repo", 1),
            ("fix: a\n\nHotfix: CVE-2026-1", "alice/repo", 1),
            ("feat: a\n\nAllow-Feat: true", "alice/repo", 1),
            ("fix: a\n\nBREAKING CHANGE: b", "alice/repo", 1),
            ("Merge branch 'x'\n\nRelease: true", "alice/repo", 1),
            ("fix: a\n\nsee [CI Skip]", "alice/repo", 1),
            ("fix: a\n\nskip-checks: true", "alice/repo", 1),
            ("fix: a\nRelease: true", "alice/repo", 1),
            ("fix: a\n\n----END----\nRelease: true\nfix: b", "alice/repo", 1),
            ("fix: a\n\nRelease: true", None, 1),
            ("fix: a\n\nRelease: true", _REPO, 0),
            ("fix: a\n\nIt reads the release: notes.", "alice/repo", 0),
        ],
        ids=[
            "release",
            "release-mid-body",
            "legacy-publish",
            "hotfix",
            "allow-feat",
            "breaking",
            "merge-commit",
            "skip-ci",
            "skip-checks",
            "first-paragraph",
            "after-our-own-separator",
            "deleted-fork",
            "our-own-branch",
            "prose",
        ],
    )
    def test_a_release_line_is_refused(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        message: str,
        source: str | None,
        expected: int,
    ) -> None:
        rc, log = self._run(tmp_path, monkeypatch, [message, "fix: b"], source)
        assert rc == expected
        assert any("only a maintainer" in e for e in log.errors) == bool(expected)

    @pytest.mark.parametrize(
        ("title", "expected"),
        [("fix: a bug [skip ci]", 1), ("fix: a bug", 0), ("feat: a parser", 0)],
        ids=["skip-ci", "plain", "feat"],
    )
    def test_the_title_is_held_to_the_same_rule(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        title: str,
        expected: int,
    ) -> None:
        rc, log = self._run(tmp_path, monkeypatch, [title.split(" [")[0]], "a/b", title)
        assert rc == expected
        assert any("PR title" in e for e in log.errors) == bool(expected)
        asked = any("maintainer who merges this" in w for w in log.warns)
        assert asked == title.startswith("feat:")

    def test_main_moving_on_is_not_held_against_the_contributor(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        base = commit(init_repo(tmp_path), "fix: base")
        git(tmp_path, "checkout", "-q", "-b", "theirs")
        commit(tmp_path, "fix: a")
        theirs = git(tmp_path, "rev-parse", "HEAD")
        git(tmp_path, "checkout", "-q", "-")
        commit(tmp_path, "fix: ours\n\nRelease: true")
        git(tmp_path, "merge", "-q", "--no-ff", "-m", "Merge theirs", "theirs")
        head = {"sha": theirs, "repo": {"full_name": "alice/repo"}}
        event = tmp_path / "event.json"
        event.write_text(
            json.dumps({"pull_request": {"base": {"sha": base}, "head": head}}),
            encoding="utf-8",
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
        assert cv._refuse_release_lines(None) == 0

    def test_calling_itself_a_fork_hides_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # `classification: fork` reads the first-parent chain, and a PR's
        # checkout is a merge commit whose first parent is the base branch.
        (tmp_path / ".hyperi-ci.yaml").write_text(
            "classification: fork\n", encoding="utf-8"
        )
        base = commit(init_repo(tmp_path), "fix: base")
        git(tmp_path, "checkout", "-q", "-b", "theirs")
        commit(tmp_path, "fix: a\n\nRelease: true")
        git(tmp_path, "checkout", "-q", "-")
        git(tmp_path, "merge", "-q", "--no-ff", "-m", "Merge theirs", "theirs")
        event = tmp_path / "event.json"
        head = {"repo": {"full_name": "alice/repo"}}
        event.write_text(
            json.dumps({"pull_request": {"base": {"sha": base}, "head": head}}),
            encoding="utf-8",
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
        monkeypatch.setenv("GITHUB_REPOSITORY", _REPO)
        monkeypatch.setattr(cv, "is_ci", lambda: True)
        assert cv.run() == 1


class TestRunLocal:
    """`local=True` (hyperi-ci check pre-push) validates the unpushed range
    outside CI and is FATAL - catch a bad message before the push. Without
    it, run() is a no-op outside CI."""

    def test_local_validates_range_and_is_fatal(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = init_repo(tmp_path)
        # Simulate origin/main at the base, one unpushed bad commit on top.
        commit(repo, "fix: base")
        git(repo, "branch", "origin/main")  # local ref standing in for origin
        git(repo, "commit", "--allow-empty", "-q", "-m", "Broken No Prefix")
        monkeypatch.chdir(repo)
        monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
        monkeypatch.setattr(cv, "is_ci", lambda: False)
        monkeypatch.setattr(cv, "warn", lambda _m: None)
        monkeypatch.setattr(cv, "error", lambda _m: None)

        rc = cv.run(local=True)
        assert rc == 1  # not in CI, but local=True -> fatal on the bad commit

    def test_not_local_and_not_ci_is_noop(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = init_repo(tmp_path)
        git(repo, "commit", "--allow-empty", "-q", "-m", "Broken No Prefix")
        monkeypatch.chdir(repo)
        monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
        monkeypatch.setattr(cv, "is_ci", lambda: False)

        rc = cv.run()  # no local, not CI -> skip entirely
        assert rc == 0
