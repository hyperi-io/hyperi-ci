# Project:   HyperI CI
# File:      tests/unit/test_common.py
# Purpose:   Tests for common utilities
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import contextlib
import errno
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest

from hyperi_ci import common
from hyperi_ci.common import (
    is_prerelease_build,
    normalise_tristate,
    optimize_tier,
    release_unoptimized,
    run_cmd,
    sanitize_ref_name,
    skip_optimize,
)
from hyperi_ci.config import CIConfig

_PLANTED = "no fix yet\n::error title=planted::x\r  ::notice::planted\n##[error]planted"
_PLANTED_COMMANDS = ("::error title=planted", "::notice::planted", "##[error]planted")


class TestLogTextStartsNoCommand:
    """What a GitHub Actions runner reads from our log lines.

    The runner reads a line starting with ``::`` or ``##[`` as a workflow
    command, so a value from repo config could plant one through any log call.
    Our own ``::warning::`` or ``::error`` carrying the text is not one.
    """

    @staticmethod
    def _commands(call: str, env: dict[str, str]) -> list[str]:
        code = f"from hyperi_ci import common\ncommon.{call}({_PLANTED!r})\n"
        result = run_cmd(
            [sys.executable, "-c", code], capture=True, env=env, timeout=60
        )
        output = f"{result.stdout}\n{result.stderr}"
        return [
            line
            for line in output.splitlines()
            if line.lstrip().startswith(_PLANTED_COMMANDS)
        ]

    @pytest.mark.parametrize("call", ["info", "success", "warn", "error"])
    def test_a_planted_line_starts_no_command(self, call: str) -> None:
        env = {"CI": "true", "GITHUB_ACTIONS": "true"}
        assert self._commands(call, env) == []

    def test_the_text_still_reaches_the_log(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(common, "is_github_actions", lambda: True)
        assert common._inert(_PLANTED).splitlines() == [
            "no fix yet",
            "| ::error title=planted::x",
            "|   ::notice::planted",
            "| ##[error]planted",
        ]

    def test_ordinary_multi_line_text_is_untouched(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(common, "is_github_actions", lambda: True)
        text = "help: install it with one of:\n  brew install x\n  cargo install x"
        assert common._inert(text) == text

    def test_outside_github_actions_nothing_changes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(common, "is_github_actions", lambda: False)
        assert common._inert(_PLANTED) == _PLANTED


_CI_VARS = ("CI", "GITHUB_ACTIONS", "GITLAB_CI", "JENKINS_URL", "CIRCLECI", "TRAVIS")


@pytest.mark.parametrize(
    ("log_format", "is_json"),
    [
        pytest.param(None, False, id="default-text"),
        pytest.param("json", True, id="log-format-json"),
    ],
)
def test_a_piped_run_outside_ci_logs_text_unless_asked(
    log_format: str | None, is_json: bool
) -> None:
    code = "from hyperi_ci import common\ncommon.info('format probe')\n"
    result = run_cmd(
        [sys.executable, "-c", code],
        capture=True,
        env={"LOG_FORMAT": log_format} if log_format else None,
        unset=(*_CI_VARS, *(() if log_format else ("LOG_FORMAT",))),
        timeout=60,
    )
    (line,) = [
        ln
        for ln in result.stderr.splitlines() + result.stdout.splitlines()
        if "format probe" in ln
    ]
    assert line.lstrip().startswith("{") is is_json


class TestAnnounce:
    """One report per event: an annotation under GitHub Actions, a log line elsewhere.

    Under GitHub Actions the logger's own warning or error is an annotation too,
    so logging as well as annotating reports the event twice.
    """

    @pytest.fixture
    def logged(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
        said: dict[str, list[str]] = {"warn": [], "error": []}
        monkeypatch.setattr(common, "warn", said["warn"].append)
        monkeypatch.setattr(common, "error", said["error"].append)
        return said

    def test_under_github_actions_it_is_one_escaped_annotation(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        logged: dict[str, list[str]],
    ) -> None:
        monkeypatch.setattr(common, "is_github_actions", lambda: True)
        common.announce("first\n::error::planted", "hyperi-ci test")
        out = capsys.readouterr().out
        assert out == "::warning title=hyperi-ci test::first%0A::error::planted\n"
        assert logged == {"warn": [], "error": []}

    def test_an_error_is_an_error_annotation(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        logged: dict[str, list[str]],
    ) -> None:
        monkeypatch.setattr(common, "is_github_actions", lambda: True)
        common.announce("refused", "hyperi-ci test", level="error")
        assert capsys.readouterr().out == "::error title=hyperi-ci test::refused\n"
        assert logged == {"warn": [], "error": []}

    @pytest.mark.parametrize("level", ["warning", "error"])
    def test_elsewhere_it_is_a_log_line_at_its_level(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        logged: dict[str, list[str]],
        level: Literal["warning", "error"],
    ) -> None:
        monkeypatch.setattr(common, "is_github_actions", lambda: False)
        common.announce("said once", "hyperi-ci test", level=level)
        assert capsys.readouterr().out == ""
        key = "error" if level == "error" else "warn"
        assert logged[key] == ["said once"]
        assert sum(len(v) for v in logged.values()) == 1


class TestNormaliseTristate:
    """The shared on/off/auto coercion for stage gates."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (True, "true"),
            (False, "false"),
            ("true", "true"),
            ("True", "true"),
            ("FALSE", "false"),
            ("auto", "auto"),
            ("Auto", "auto"),
            (None, "auto"),
            ("garbage", "auto"),
        ],
    )
    def test_coercion(self, raw: object, expected: str) -> None:
        assert normalise_tristate(raw, key="publish.container.enabled") == expected

    def test_unknown_value_names_the_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # The warning has to be findable -- a bare "unknown value" tells
        # an operator nothing about which key to go fix. Intercept warn
        # itself; the loguru sink doesn't flush to stderr until teardown.
        warnings: list[str] = []
        monkeypatch.setattr(common, "warn", warnings.append)
        normalise_tristate("yes-please", key="release.container.enabled")
        assert warnings and "release.container.enabled" in warnings[0]

    def test_known_value_is_silent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        warnings: list[str] = []
        monkeypatch.setattr(common, "warn", warnings.append)
        normalise_tristate("auto", key="release.container.enabled")
        assert not warnings


class TestSkipOptimize:
    """issue #132: the language-agnostic "skip the optimisation stage" switch.

    Precedence is the config cascade -- the env var the reusable workflows set
    beats the project's own config key, and both default off so optimisation
    stays on for a repo that asks for nothing.
    """

    @staticmethod
    def _config(value: object) -> CIConfig:
        return CIConfig(_raw={"build": {"skip_optimize": value}})

    def test_default_is_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HYPERCI_SKIP_OPTIMIZE", raising=False)
        assert skip_optimize() is False

    def test_config_key_opts_in(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HYPERCI_SKIP_OPTIMIZE", raising=False)
        assert skip_optimize(self._config(True)) is True

    def test_config_key_absent_is_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HYPERCI_SKIP_OPTIMIZE", raising=False)
        assert skip_optimize(CIConfig(_raw={})) is False

    @pytest.mark.parametrize("raw", ["true", "TRUE", "1", "yes", "on"])
    def test_env_opts_in(self, monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
        monkeypatch.setenv("HYPERCI_SKIP_OPTIMIZE", raw)
        assert skip_optimize() is True

    @pytest.mark.parametrize("raw", ["false", "0", "no", "off"])
    def test_env_opts_out(self, monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
        monkeypatch.setenv("HYPERCI_SKIP_OPTIMIZE", raw)
        assert skip_optimize() is False

    def test_env_beats_the_config_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # A run that explicitly asks for optimisation gets it even in a repo
        # whose config skips by default.
        monkeypatch.setenv("HYPERCI_SKIP_OPTIMIZE", "false")
        assert skip_optimize(self._config(True)) is False

    def test_empty_env_falls_through_to_config(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The workflows always export the var, and it is empty when neither the
        # dispatch input nor the repo variable is set. An empty value must not
        # mask the project's own config.
        monkeypatch.setenv("HYPERCI_SKIP_OPTIMIZE", "")
        assert skip_optimize(self._config(True)) is True


class TestOptimizeTier:
    """issue #257: a run asks for the release optimisation tier by name."""

    def test_unset_asks_for_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HYPERCI_OPTIMIZE_TIER", raising=False)
        assert optimize_tier() == ""

    def test_the_value_is_normalised(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HYPERCI_OPTIMIZE_TIER", " Release ")
        assert optimize_tier() == "release"

    def test_the_release_tier_beats_every_skip(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A repo-wide skip must not strip PGO and BOLT from a run that asked
        # for them by name, and the override is said out loud.
        warnings: list[str] = []
        monkeypatch.setattr(common, "warn", warnings.append)
        monkeypatch.setenv("HYPERCI_OPTIMIZE_TIER", "release")
        monkeypatch.setenv("HYPERCI_SKIP_OPTIMIZE", "true")
        config = CIConfig(_raw={"build": {"skip_optimize": True}})
        assert skip_optimize(config) is False
        assert warnings and "optimize-tier=release" in warnings[0]

    def test_the_release_tier_with_no_skip_is_quiet(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        warnings: list[str] = []
        monkeypatch.setattr(common, "warn", warnings.append)
        monkeypatch.setenv("HYPERCI_OPTIMIZE_TIER", "release")
        monkeypatch.delenv("HYPERCI_SKIP_OPTIMIZE", raising=False)
        assert skip_optimize() is False
        assert not warnings

    def test_an_unknown_tier_leaves_the_skip_alone(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The build refuses the value; skip_optimize must not treat it as a yes.
        monkeypatch.setenv("HYPERCI_OPTIMIZE_TIER", "beta")
        monkeypatch.setenv("HYPERCI_SKIP_OPTIMIZE", "true")
        assert skip_optimize() is True


class TestReleaseUnoptimized:
    """issue #158: consent to release a skipped build is per-run, env only."""

    def test_default_is_no_consent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HYPERCI_RELEASE_UNOPTIMIZED", raising=False)
        assert release_unoptimized() is False

    def test_empty_env_is_no_consent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # The workflows always export it, empty when the input is unset.
        monkeypatch.setenv("HYPERCI_RELEASE_UNOPTIMIZED", "")
        assert release_unoptimized() is False

    def test_true_is_consent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HYPERCI_RELEASE_UNOPTIMIZED", "true")
        assert release_unoptimized() is True


class TestIsPrereleaseBuild:
    """issue #144: version identity, independent of the optimisation tier."""

    def test_env_says_prerelease(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HYPERCI_PRERELEASE", "true")
        assert is_prerelease_build() is True

    def test_env_says_stable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HYPERCI_PRERELEASE", "false")
        monkeypatch.setenv("HYPERCI_VERSION", "1.2.0-beta.1")
        assert is_prerelease_build() is False

    def test_empty_env_falls_back_to_the_version(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The workflows always export it, empty when the plan produced no
        # version -- a local run then answers from the version itself.
        monkeypatch.setenv("HYPERCI_PRERELEASE", "")
        monkeypatch.setenv("HYPERCI_VERSION", "1.2.0-beta.1")
        assert is_prerelease_build() is True

    def test_a_stable_version_is_not_a_prerelease(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("HYPERCI_PRERELEASE", raising=False)
        monkeypatch.setenv("HYPERCI_VERSION", "1.2.0")
        assert is_prerelease_build() is False


class TestSanitizeRefName:
    """Sanitize git ref names for use in file paths."""

    @pytest.mark.parametrize(
        ("ref", "expected"),
        [
            ("fix/reconcile-release", "fix-reconcile-release"),
            ("feat/scope/thing", "feat-scope-thing"),
            ("main", "main"),
            ("v1.2.3", "v1.2.3"),
            ("", ""),
        ],
    )
    def test_the_sanitised_name(self, ref: str, expected: str) -> None:
        assert sanitize_ref_name(ref) == expected


class TestRunCmdUtf8:
    """run_cmd must tolerate non-UTF-8 bytes from subprocesses without
    crashing the caller. GitHub Actions log files in particular contain
    arbitrary build output that may include invalid UTF-8 sequences."""

    def test_decodes_utf8_output(self) -> None:
        """Plain UTF-8 output round-trips cleanly."""
        result = run_cmd(
            ["python3", "-c", "import sys; sys.stdout.write('hello — world')"],
            capture=True,
        )
        assert "hello — world" in result.stdout

    def test_replaces_invalid_utf8_bytes(self) -> None:
        """Invalid UTF-8 bytes (e.g. raw 0xff) must be replaced, not raise."""
        # 0xff is never valid in UTF-8. Without errors="replace" this would
        # raise UnicodeDecodeError when run_cmd tries to decode the captured
        # bytes -- which is exactly what was breaking `hyperi-ci logs`.
        result = run_cmd(
            [
                "python3",
                "-c",
                "import sys; sys.stdout.buffer.write(b'before\\xffafter')",
            ],
            capture=True,
        )
        # We don't pin the exact replacement char (�) -- just that no
        # exception was raised and the surrounding text is intact.
        assert "before" in result.stdout
        assert "after" in result.stdout


class TestRunCmdTimeout:
    """A caller that cannot wait forever bounds the child."""

    def test_a_child_past_its_timeout_is_killed(self) -> None:
        started = time.monotonic()
        with pytest.raises(subprocess.TimeoutExpired):
            run_cmd(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                capture=True,
                timeout=0.5,
            )
        assert time.monotonic() - started < 3


class TestRunCmdMergeStderr:
    """Both streams arrive in one string, in the order the child wrote them."""

    def test_stderr_lands_in_stdout_in_order(self) -> None:
        script = (
            "import sys\n"
            "print('one', flush=True)\n"
            "print('two', file=sys.stderr, flush=True)\n"
            "print('three', flush=True)\n"
        )
        result = run_cmd(
            [sys.executable, "-c", script], capture=True, merge_stderr=True
        )
        assert result.stdout.split() == ["one", "two", "three"]
        assert result.stderr is None

    def test_without_capture_it_is_refused(self) -> None:
        with pytest.raises(ValueError, match="merge_stderr needs capture"):
            run_cmd([sys.executable, "-c", "pass"], merge_stderr=True)


def _kill_grandchild(pidfile: Path) -> None:
    """Kill the pipe-holding grandchild a test recorded, so no reader outlives it."""
    with contextlib.suppress(FileNotFoundError, ValueError, ProcessLookupError):
        os.kill(int(pidfile.read_text(encoding="utf-8")), signal.SIGKILL)


def _failing_read(
    err: int, monkeypatch: pytest.MonkeyPatch
) -> Callable[[common._StreamReader], bytes]:
    """Patch _StreamReader._read to return one real chunk, then raise ``err``."""
    real = common._StreamReader._read
    calls = {"n": 0}

    def read(self: common._StreamReader) -> bytes:
        calls["n"] += 1
        if calls["n"] > 1:
            raise OSError(err, os.strerror(err))
        return real(self)

    monkeypatch.setattr(common._StreamReader, "_read", read)
    return read


class TestRunCmdUnset:
    """`unset` drops a variable from the child alone, whoever set it."""

    @pytest.mark.parametrize(
        "env",
        [
            pytest.param(None, id="inherited"),
            pytest.param({"HYPERCI_UNSET_PROBE": "passed"}, id="passed-in"),
        ],
    )
    def test_the_child_never_sees_it(
        self, monkeypatch: pytest.MonkeyPatch, env: dict | None
    ) -> None:
        monkeypatch.setenv("HYPERCI_UNSET_PROBE", "inherited")
        code = "import os; print(os.environ.get('HYPERCI_UNSET_PROBE', 'gone'))"
        result = common.run_cmd(
            [sys.executable, "-c", code],
            capture=True,
            env=env,
            unset=("HYPERCI_UNSET_PROBE",),
        )
        assert result.stdout.strip() == "gone"
        assert os.environ["HYPERCI_UNSET_PROBE"] == "inherited"


class TestStreamReaderReadErrors:
    """A failed read ends the drain, never the reader thread (issue #426)."""

    def _drain(self, payload: bytes) -> tuple[common._StreamReader, list[str]]:
        read_end, write_end = os.pipe()
        os.write(write_end, payload)
        lines: list[str] = []
        reader = common._StreamReader(read_end, lines.append, None, 1024)
        os.close(read_end)
        reader.run()
        os.close(write_end)
        return reader, lines

    def test_an_unexpected_error_is_kept_and_what_was_read_survives(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _failing_read(errno.ENOTCONN, monkeypatch)
        reader, lines = self._drain(b"one\ntwo")
        assert isinstance(reader.read_error, OSError)
        assert reader.read_error.errno == errno.ENOTCONN
        assert lines == ["one", "two"]

    def test_eio_reads_as_end_of_output(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _failing_read(errno.EIO, monkeypatch)
        reader, lines = self._drain(b"done\n")
        assert reader.read_error is None
        assert lines == ["done"]

    def test_stream_cmd_reports_a_cut_short_drain(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _failing_read(errno.ENOTCONN, monkeypatch)
        warned: list[str] = []
        monkeypatch.setattr(common, "warn", warned.append)
        rc, _ = common.stream_cmd(
            [sys.executable, "-c", "print('a'); print('b')"], on_line=None
        )
        assert rc == 0
        assert len(warned) == 1
        assert "cut short" in warned[0]


class TestStreamCmd:
    """A streamed step returns when its child exits, whatever inherited the pipe."""

    def test_a_grandchild_holding_the_pipe_does_not_hang_it(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The backgrounded sleep keeps stdout open for 30s after the child exits."""
        monkeypatch.setattr(common, "_STREAM_GIVE_UP_SECONDS", 0.5)
        pidfile = tmp_path / "grandchild.pid"
        started = time.monotonic()
        try:
            rc, output = common.stream_cmd(
                [
                    "sh",
                    "-c",
                    'echo parent; sleep 30 & echo $! > "$1"; exit 3',
                    "sh",
                    str(pidfile),
                ],
                on_line=lambda _line: None,
            )
        finally:
            _kill_grandchild(pidfile)
        elapsed = time.monotonic() - started
        assert rc == 3
        assert output == "parent"
        assert elapsed < 5

    def test_a_held_pipe_cannot_feed_it_a_reused_descriptor(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Issue #460: once stream_cmd gives up on a held pipe, the next pipe
        opened in the process must keep its own bytes."""
        monkeypatch.setattr(common, "_STREAM_GIVE_UP_SECONDS", 0.2)
        pidfile = tmp_path / "grandchild.pid"
        lines: list[str] = []
        ticker = (
            "i=0; while [ $i -lt 100 ]; do echo tick; i=$((i+1)); sleep 0.05; done"
            ' & echo $! > "$1"; exit 0'
        )
        try:
            rc, _ = common.stream_cmd(
                ["sh", "-c", ticker, "sh", str(pidfile)], on_line=lines.append
            )
            read_end, write_end = os.pipe()
            try:
                os.write(write_end, b"UNRELATED-DATA\n")
                # Several ticks, so a reader left on a reused number has its turn.
                time.sleep(0.5)
                os.set_blocking(read_end, False)
                try:
                    mine = os.read(read_end, 1024)
                except BlockingIOError:
                    mine = b""
            finally:
                os.close(read_end)
                os.close(write_end)
        finally:
            _kill_grandchild(pidfile)
        assert rc == 0
        assert mine == b"UNRELATED-DATA\n"
        assert "UNRELATED-DATA" not in lines

    def test_a_partial_line_passes_through_before_its_newline(self) -> None:
        """A hung test's id, written with no newline, must reach the log."""
        started = time.monotonic()
        arrivals: list[tuple[float, str]] = []
        rc, _ = common.stream_cmd(
            [
                sys.executable,
                "-c",
                "import sys, time\n"
                "sys.stdout.write('tests/test_x.py::test_hangs ')\n"
                "sys.stdout.flush()\n"
                "time.sleep(3)\n"
                "print('PASSED')\n",
            ],
            on_line=None,
            on_chunk=lambda text: arrivals.append((time.monotonic() - started, text)),
        )
        assert rc == 0
        first_at, first_text = arrivals[0]
        assert first_text.startswith("tests/test_x.py::test_hangs")
        assert first_at < 2.5
        assert "".join(text for _, text in arrivals).endswith("PASSED\n")

    def test_lines_are_split_across_reads_and_the_last_one_is_kept(self) -> None:
        lines: list[str] = []
        common.stream_cmd(
            [
                sys.executable,
                "-c",
                "import sys, time\n"
                "sys.stdout.write('one\\r\\ntw'); sys.stdout.flush(); time.sleep(0.3)\n"
                "sys.stdout.write('o\\nthree')\n",
            ],
            on_line=lines.append,
        )
        assert lines == ["one", "two", "three"]

    def test_the_returned_output_is_a_bounded_tail(self) -> None:
        """A runaway-logging child must not grow the parent without limit."""
        rc, output = common.stream_cmd(
            [
                sys.executable,
                "-c",
                "import sys\n"
                "for i in range(20000):\n"
                "    sys.stdout.write('x' * 50 + '\\n')\n"
                "print('LAST')\n",
            ],
            on_line=None,
        )
        assert rc == 0
        assert len(output) <= common.STREAM_TAIL_CHARS
        assert output.endswith("LAST")

    def test_a_failing_sink_does_not_block_the_child(self) -> None:
        """`hyperi-ci check | head` closes stdout; the pipe must still drain.

        The child writes far past a pipe buffer. If draining stopped at the
        first failed write, the child would block on a full pipe for ever.
        """

        def _closed(_text: str) -> None:
            raise BrokenPipeError("stdout closed")

        outcome: list[BaseException | tuple[int, str]] = []

        def _run() -> None:
            try:
                outcome.append(
                    common.stream_cmd(
                        [
                            sys.executable,
                            "-c",
                            "import sys; sys.stdout.write('y' * 4_000_000)",
                        ],
                        on_line=None,
                        on_chunk=_closed,
                    )
                )
            except BrokenPipeError as exc:
                outcome.append(exc)

        guard = threading.Thread(target=_run, daemon=True)
        guard.start()
        guard.join(timeout=30)
        assert not guard.is_alive(), "stream_cmd hung behind a failed sink"
        assert len(outcome) == 1
        assert isinstance(outcome[0], BrokenPipeError)

    def test_env_reaches_the_child(self) -> None:
        rc, output = common.stream_cmd(
            [
                sys.executable,
                "-c",
                "import os; print(os.environ['HYPERCI_STREAM_PROBE'])",
            ],
            on_line=None,
            env={"HYPERCI_STREAM_PROBE": "cases=64"},
        )
        assert rc == 0
        assert output == "cases=64"


class TestMask:
    """`mask` registers a secret for redaction, so what it emits is security-
    relevant in its own right: the runner parses stdout line by line, and the
    one caller feeds it an R2 secret key straight from the environment."""

    @pytest.mark.parametrize(
        ("secret", "on_actions", "expected"),
        [
            ("s3cret", True, "::add-mask::s3cret\n"),
            ("s3cret", False, ""),
            # The runner unescapes command data, so an unescaped `%` registers a
            # different string and leaves the actual secret unmasked.
            ("ab%25cd", True, "::add-mask::ab%2525cd\n"),
            # One line, so the remainder cannot be parsed as a further command.
            (
                "first\n::set-output name=x::y",
                True,
                "::add-mask::first%0A::set-output name=x::y\n",
            ),
            # The runner rejects a blank mask with a warning, so none is sent.
            ("", True, ""),
            ("   ", True, ""),
            ("\n", True, ""),
            ("\t", True, ""),
        ],
    )
    def test_what_mask_emits(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        secret: str,
        on_actions: bool,
        expected: str,
    ) -> None:
        monkeypatch.setattr(common, "is_github_actions", lambda: on_actions)
        common.mask(secret)
        assert capsys.readouterr().out == expected

    def test_is_flushed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Masking is not retroactive: an unflushed command can reach the log
        after a spawned child has already printed the secret."""
        monkeypatch.setattr(common, "is_github_actions", lambda: True)
        flushed: list[bool] = []
        monkeypatch.setattr(
            "builtins.print", lambda *a, **kw: flushed.append(kw.get("flush", False))
        )
        common.mask("s3cret")
        assert flushed == [True]


class TestEscapeCommandData:
    """The encoding the runner's UnescapeData expects."""

    def test_percent_first_then_line_breaks(self) -> None:
        # `%` must go first, or it would re-encode the `%` the others insert.
        assert common.escape_command_data("a%b\rc\nd") == "a%25b%0Dc%0Ad"

    def test_plain_value_unchanged(self) -> None:
        assert common.escape_command_data("plain-value") == "plain-value"


class TestSetGithubOutput:
    """One ``key=value`` line per output, and never a second smuggled in."""

    @pytest.mark.parametrize(
        ("value", "written"),
        [
            ("1.2.3", "tag=1.2.3\n"),
            ("", "tag=\n"),
            ("v1.2.3\nimage=evil", None),
            ("v1.2.3\rimage=evil", None),
        ],
        ids=["plain", "empty", "newline", "carriage-return"],
    )
    def test_writes_or_refuses(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        value: str,
        written: str | None,
    ) -> None:
        out = tmp_path / "github_output"
        out.write_text("", encoding="utf-8")
        monkeypatch.setenv("GITHUB_OUTPUT", str(out))
        if written is None:
            with pytest.raises(ValueError, match="'tag'"):
                common.set_github_output(digest="sha256:abc", tag=value)
            assert out.read_text(encoding="utf-8") == ""
        else:
            common.set_github_output(tag=value)
            assert out.read_text(encoding="utf-8") == written


class TestPrependPath:
    """A directory reaches this process's PATH and every later step's."""

    @pytest.mark.parametrize("in_actions", [True, False])
    def test_this_process_and_later_steps_see_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, in_actions: bool
    ) -> None:
        gh_path = tmp_path / "github_path"
        gh_path.write_text("", encoding="utf-8")
        monkeypatch.setenv("PATH", "/usr/bin")
        if in_actions:
            monkeypatch.setenv("GITHUB_PATH", str(gh_path))
        else:
            monkeypatch.delenv("GITHUB_PATH", raising=False)
        common.prepend_path(tmp_path / "bin")
        assert os.environ["PATH"] == os.pathsep.join(
            [str(tmp_path / "bin"), "/usr/bin"]
        )
        expected = f"{tmp_path / 'bin'}\n" if in_actions else ""
        assert gh_path.read_text(encoding="utf-8") == expected

    def test_a_line_break_changes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gh_path = tmp_path / "github_path"
        gh_path.write_text("", encoding="utf-8")
        monkeypatch.setenv("GITHUB_PATH", str(gh_path))
        monkeypatch.setenv("PATH", "/usr/bin")
        with pytest.raises(ValueError, match="line break"):
            common.prepend_path(Path("/opt/bin\n/evil"))
        assert os.environ["PATH"] == "/usr/bin"
        assert gh_path.read_text(encoding="utf-8") == ""


class TestExportEnv:
    """A variable reaches this process and, under Actions, every later step."""

    @pytest.mark.parametrize("in_actions", [True, False])
    def test_this_process_and_later_steps_see_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, in_actions: bool
    ) -> None:
        gh_env = tmp_path / "github_env"
        gh_env.write_text("A=1\n", encoding="utf-8")
        if in_actions:
            monkeypatch.setenv("GITHUB_ENV", str(gh_env))
        else:
            monkeypatch.delenv("GITHUB_ENV", raising=False)
        monkeypatch.setenv("EXPORT_ENV_T", "before")
        common.export_env({"EXPORT_ENV_T": "-I/p/include"})
        assert os.environ["EXPORT_ENV_T"] == "-I/p/include"
        expected = "A=1\nEXPORT_ENV_T=-I/p/include\n" if in_actions else "A=1\n"
        assert gh_env.read_text(encoding="utf-8") == expected

    def test_a_line_break_changes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gh_env = tmp_path / "github_env"
        gh_env.write_text("", encoding="utf-8")
        monkeypatch.setenv("GITHUB_ENV", str(gh_env))
        monkeypatch.setenv("EXPORT_ENV_OK", "before")
        with pytest.raises(ValueError, match="line break"):
            common.export_env({"EXPORT_ENV_OK": "1", "EXPORT_ENV_T": "a\nEVIL=1"})
        assert os.environ["EXPORT_ENV_OK"] == "before"
        assert gh_env.read_text(encoding="utf-8") == ""


class TestStripAnsi:
    """Terminal escapes come out; the text around them stays."""

    def test_cargo_colour_is_removed(self) -> None:
        coloured = (
            "\x1b[1m\x1b[33mwarning\x1b[0m\x1b[1m: function `helper` is never used"
            "\x1b[0m\n \x1b[1m\x1b[94m--> \x1b[0msrc/lib.rs:4:4"
        )
        assert common.strip_ansi(coloured) == (
            "warning: function `helper` is never used\n --> src/lib.rs:4:4"
        )

    @pytest.mark.parametrize("end", ["\x07", "\x1b\\"])
    def test_hyperlinks_keep_their_text(self, end: str) -> None:
        linked = f"\x1b]8;;file:///src/lib.rs{end}src/lib.rs\x1b]8;;{end}:4:4"
        assert common.strip_ansi(linked) == "src/lib.rs:4:4"

    def test_plain_text_unchanged(self) -> None:
        assert common.strip_ansi("::group::running `x`") == "::group::running `x`"
