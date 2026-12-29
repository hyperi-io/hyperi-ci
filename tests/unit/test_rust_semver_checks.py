# Project:   HyperI CI
# File:      tests/unit/test_rust_semver_checks.py
# Purpose:   Tests for the public-API break check
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Public-API break check tests.

The case that matters most is the skip: a binary-only crate must be reported
as having nothing to check, never as having been checked and found clean.

The exit codes are the second half of that. Only 100 is a verdict; 101 is
cargo's error code and means the comparison never happened, so reporting it as
a breaking change is a flatly wrong diagnosis on a first release.
"""

import json
import subprocess
from email.message import Message
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request

import pytest

from hyperi_ci import tools
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import semver_checks


def _config(mode: str = "warn") -> CIConfig:
    return CIConfig(
        _raw={"quality": {"rust": {"semver_checks": mode}}},
    )


class TestItSkipsWhatItCannotCheck:
    def test_disabled_does_not_run(self, tmp_path: Path) -> None:
        assert (
            semver_checks.run(_config("disabled"), ["lib"], project_root=tmp_path) == 0
        )

    def test_a_project_with_no_library_crate_is_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No public API to break, and that must not read as a pass."""
        said = _fake_tool(monkeypatch, 101, ci=True)

        assert semver_checks.run(_config(), [], project_root=tmp_path) == 0
        assert any("no library crate" in line for line in said)


@pytest.fixture
def lib_crate(tmp_path: Path) -> Path:
    """A crate with a lib target, so the check reaches the tool."""
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "lib"\nversion = "0.2.0"\n', encoding="utf-8"
    )
    src = tmp_path / "src"
    src.mkdir()
    (src / "lib.rs").write_text("pub fn f() {}\n", encoding="utf-8")
    return tmp_path


def _fake_tool(
    monkeypatch: pytest.MonkeyPatch, code: int, output: str = "", *, ci: bool = False
) -> list[str]:
    """Put the tool on PATH with a fixed exit code; return what it says.

    The module logs through loguru, which writes to the stderr it captured at
    import, so capsys never sees it. Collecting the helpers tests the same
    thing more directly: what this module chose to report.

    ``ci`` is pinned rather than read from the environment, because the suite
    itself runs under CI and no verdict fails there.
    """
    said: list[str] = []
    for module in (semver_checks, tools):
        monkeypatch.setattr(module, "is_ci", lambda: ci)
    monkeypatch.setattr(semver_checks.shutil, "which", lambda _: "/usr/bin/x")
    monkeypatch.setattr(
        semver_checks,
        "run_cmd",
        lambda *a, **k: subprocess.CompletedProcess(
            args=[], returncode=code, stdout=output, stderr=""
        ),
    )
    for name in ("info", "warn", "error", "success"):
        monkeypatch.setattr(semver_checks, name, said.append)
    return said


def test_it_runs_on_stable_not_the_project_pin(
    lib_crate: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An MSRV rust-toolchain.toml is older than the rustc the tool needs."""
    _fake_tool(monkeypatch, 0)
    calls: list[list[str]] = []

    def record(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess:
        calls.append(cmd)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(semver_checks, "run_cmd", record)
    semver_checks.run(_config("warn"), ["lib"], project_root=lib_crate)
    assert calls[0][:3] == ["cargo", "+stable", "semver-checks"]


class TestOnlyOneExitCodeIsAVerdict:
    """Measured against 0.50.0: 0 compatible, 100 violation, 101 cargo error."""

    def test_zero_is_compatible(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_tool(monkeypatch, 0)
        assert (
            semver_checks.run(_config("blocking"), ["lib"], project_root=lib_crate) == 0
        )

    def test_a_hundred_blocks_and_says_what_to_do(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 100, "semver requires new major version")
        assert (
            semver_checks.run(_config("blocking"), ["lib"], project_root=lib_crate) == 1
        )
        assert any("no longer matches" in line for line in said)

    def test_an_unreached_verdict_does_not_read_as_a_break(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """101 blocks too -- but never claims the API changed."""
        said = _fake_tool(monkeypatch, 101, "error: failed to build rustdoc")
        assert (
            semver_checks.run(_config("blocking"), ["lib"], project_root=lib_crate) == 1
        )
        assert any("check of lib could not reach a verdict" in line for line in said)
        assert not any("no longer matches" in line for line in said)

    def test_warn_mode_never_fails_locally_whatever_the_code(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for code in (100, 101):
            _fake_tool(monkeypatch, code, "x")
            assert semver_checks.run(_config(), ["lib"], project_root=lib_crate) == 0


class TestNoVerdictFailsInCI:
    """Issue #678: two releases shipped green with the API never compared."""

    def test_warn_mode_fails_in_ci(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 101, _rustdoc_failure(noise=0), ci=True)
        assert semver_checks.run(_config(), ["lib"], project_root=lib_crate) == 1
        verdict = [line for line in said if "could not reach a verdict" in line]
        assert len(verdict) == 1
        assert "NOT compared" in verdict[0]
        assert "First error: error: linker `cc` not found" in verdict[0]
        assert "disabled, reason" in verdict[0]

    def test_warn_mode_only_warns_locally(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 101, "error: failed to build rustdoc")
        assert semver_checks.run(_config(), ["lib"], project_root=lib_crate) == 0
        assert any("could not reach a verdict" in line for line in said)

    def test_disabled_skips_in_ci(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 101, "error: x", ci=True)
        assert (
            semver_checks.run(_config("disabled"), ["lib"], project_root=lib_crate) == 0
        )
        assert not any("could not reach a verdict" in line for line in said)

    def test_a_break_still_only_warns_in_ci(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 100, "major needed", ci=True)
        assert semver_checks.run(_config(), ["lib"], project_root=lib_crate) == 0
        assert any("no longer matches" in line for line in said)

    def test_compatible_passes_in_ci(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_tool(monkeypatch, 0, ci=True)
        assert semver_checks.run(_config(), ["lib"], project_root=lib_crate) == 0

    def test_no_baseline_still_passes_in_ci(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_tool(monkeypatch, 101, "lib not found in registry (crates.io)", ci=True)
        assert semver_checks.run(_config(), ["lib"], project_root=lib_crate) == 0


def _rustdoc_failure(noise: int) -> str:
    """Cargo's shape: root cause first, cascade and rustdoc notes after it."""
    return "\n".join(
        [
            "error: linker `cc` not found",
            "  = note: No such file or directory (os error 2)",
            *(f"   Checking dep{n} v0.1.0" for n in range(noise)),
            "error: could not compile `quote` (build script) due to 1 previous error",
            "error: could not compile `libc` (build script) due to 1 previous error",
            "error: failed to build rustdoc for crate lib v0.2.0",
        ]
    )


class TestAnUnreachedVerdictNamesItsCause:
    """Issue #678: the root cause sat above the 20-line tail and was never shown."""

    def test_the_warning_names_the_first_error(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 101, _rustdoc_failure(noise=40))
        assert semver_checks.run(_config(), ["lib"], project_root=lib_crate) == 0
        verdict = [line for line in said if "could not reach a verdict" in line]
        assert len(verdict) == 1
        assert "First error: error: linker `cc` not found" in verdict[0]

    def test_a_root_cause_above_the_tail_is_still_logged(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 101, _rustdoc_failure(noise=40))
        semver_checks.run(_config(), ["lib"], project_root=lib_crate)
        assert any(line.strip() == "error: linker `cc` not found" for line in said)

    def test_an_error_already_in_the_tail_is_not_repeated(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 101, _rustdoc_failure(noise=0))
        semver_checks.run(_config(), ["lib"], project_root=lib_crate)
        assert "    first errors:" not in said
        linker = [
            line for line in said if line.strip() == "error: linker `cc` not found"
        ]
        assert len(linker) == 1

    def test_no_error_line_leaves_the_message_alone(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 101, "registry timed out")
        semver_checks.run(_config(), ["lib"], project_root=lib_crate)
        assert not any("First error" in line for line in said)

    def test_a_break_verdict_does_not_carry_a_first_error(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = _fake_tool(monkeypatch, 100, "error[E0001]: nonsense\nmajor needed")
        semver_checks.run(_config(), ["lib"], project_root=lib_crate)
        assert not any("First error" in line for line in said)


class TestFirstErrors:
    def test_keeps_order_drops_duplicates_and_caps(self) -> None:
        lines = ["  error: a", "error[E1]: b", "error: a", "warning: w", "error: c"]
        lines.append("error: d")
        assert semver_checks._first_errors(lines) == [
            "error: a",
            "error[E1]: b",
            "error: c",
        ]

    def test_empty_output_has_none(self) -> None:
        assert semver_checks._first_errors([]) == []

    def test_a_word_containing_error_is_not_one(self) -> None:
        assert semver_checks._first_errors(["errors: 0", "no error: here"]) == []


class TestMissingToolAnnotates:
    def test_the_annotation_text_is_unchanged(
        self,
        lib_crate: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(semver_checks.shutil, "which", lambda _: None)
        monkeypatch.setattr(semver_checks, "is_ci", lambda: True)
        monkeypatch.setattr("hyperi_ci.common.is_github_actions", lambda: True)
        assert semver_checks.run(_config(), ["lib"], project_root=lib_crate) == 0
        assert capsys.readouterr().out == (
            "::warning title=hyperi-ci semver-checks skipped::"
            "cargo-semver-checks is not installed on this runner, so the public "
            "API was NOT checked. This release is unverified for breaking "
            "changes.\n"
        )


class TestAFirstReleaseHasNothingToBreak:
    def test_an_unpublished_crate_is_skipped_not_failed(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Blocking must not stop a crate's first release over a missing baseline."""
        said = _fake_tool(monkeypatch, 101, "lib not found in registry (crates.io)")
        assert (
            semver_checks.run(_config("blocking"), ["lib"], project_root=lib_crate) == 0
        )
        assert any("no baseline" in line for line in said)

    def test_another_crate_missing_from_the_registry_is_no_first_release(
        self, lib_crate: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_tool(monkeypatch, 101, "dep not found in registry (crates.io)", ci=True)
        assert semver_checks.run(_config(), ["lib"], project_root=lib_crate) == 1

    # The live path belongs to the fixture fleet: the tool resolves its
    # baseline from crates.io, so driving it here is a network wait.


class TestAReviewedBreakIsAcceptedForOneRelease:
    """A `quality.ignore` entry names the one release whose break was reviewed."""

    @pytest.mark.parametrize(
        ("mode", "releasing", "entry_id", "rc", "accepted"),
        [
            pytest.param("warn", "2.14.41", "2.14.41", 0, True, id="warn-match"),
            pytest.param("blocking", "2.14.41", "v2.14.41", 0, True, id="blocking-v"),
            pytest.param("blocking", "2.14.42", "2.14.41", 1, False, id="next-release"),
            pytest.param("blocking", "", "2.14.41", 1, False, id="no-version"),
        ],
    )
    def test_the_entry_covers_its_version_only(
        self,
        lib_crate: Path,
        monkeypatch: pytest.MonkeyPatch,
        mode: str,
        releasing: str,
        entry_id: str,
        rc: int,
        accepted: bool,
    ) -> None:
        monkeypatch.chdir(lib_crate)
        monkeypatch.setenv("HYPERCI_VERSION", releasing)
        monkeypatch.setattr(
            semver_checks, "resolve_release_version", lambda: releasing or None
        )
        said = _fake_tool(monkeypatch, 100, "semver requires new major version")
        config = CIConfig(
            _raw={
                "quality": {
                    "rust": {"semver_checks": mode},
                    "ignore": [
                        {
                            "tool": "cargo-semver-checks",
                            "id": entry_id,
                            "reason": "API moved in lockstep with consumers",
                        }
                    ],
                }
            }
        )
        assert semver_checks.run(config, ["lib"], project_root=lib_crate) == rc
        assert any("accepted for" in line for line in said) is accepted
        assert any("no longer matches" in line for line in said) is not accepted


def test_a_new_crate_does_not_stop_the_others_being_compared(
    lib_crate: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The tool stops at the first unpublished crate, so each gets its own call."""
    said = _fake_tool(monkeypatch, 0)
    answers = {
        "new": (101, "new not found in registry (crates.io)"),
        "old": (100, ""),
        "same": (0, ""),
    }
    compared: list[str] = []

    def tool(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess:
        assert "--baseline-version" not in cmd
        compared.append(cmd[cmd.index("--package") + 1])
        code, output = answers[compared[-1]]
        return subprocess.CompletedProcess(cmd, code, stdout=output, stderr="")

    monkeypatch.setattr(semver_checks, "run_cmd", tool)

    config = _config("blocking")
    assert semver_checks.run(config, list(answers), project_root=lib_crate) == 1
    assert compared == ["new", "old", "same"]
    assert any("new is not published yet" in line for line in said)
    assert any("matches the published old, so" in line for line in said)


class _Strict:
    """A workspace, crates.io and the tool, as ``check --strict`` sees them."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.packages: list[dict[str, Any]] = [self.package("lib")]
        self.metadata_rc = 0
        self.registry: dict[str, Any] = {"lib": "2.15.1"}
        self.exits: dict[str, int] = {}
        self.output = ""
        self.compared: list[list[str]] = []
        self.said = _fake_tool(monkeypatch, 0)
        monkeypatch.setenv("HYPERCI_QUALITY_STRICT", "true")
        monkeypatch.setattr(semver_checks, "run_cmd", self._tool)
        monkeypatch.setattr(semver_checks, "url_read", self._crates_io)
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.release.run_cmd", self._cargo_metadata
        )

    @staticmethod
    def package(name: str, *kinds: str, **fields: Any) -> dict[str, Any]:
        targets = [{"name": name, "kind": [kind]} for kind in kinds or ("lib",)]
        return {"name": name, "version": "0.1.0", "targets": targets, **fields}

    def _cargo_metadata(self, cmd: list[str], **_kw: Any) -> Any:
        return subprocess.CompletedProcess(
            cmd,
            self.metadata_rc,
            stdout=json.dumps({"packages": self.packages}),
            stderr="bad manifest",
        )

    def _crates_io(self, request: Request, *, timeout: float) -> bytes:
        name = request.full_url.rpartition("/")[2]
        answer = self.registry.get(name, HTTPError("u", 404, "", Message(), None))
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, bytes):
            return answer
        return json.dumps({"crate": {"max_stable_version": answer}}).encode()

    def _tool(self, cmd: list[str], **_kw: Any) -> Any:
        self.compared.append(cmd[cmd.index("--package") + 1 :])
        code = self.exits.get(cmd[cmd.index("--package") + 1], 0)
        return subprocess.CompletedProcess(cmd, code, stdout=self.output, stderr="")

    def run(self, **quality: Any) -> int:
        return semver_checks.run_strict(CIConfig(_raw={"quality": quality}))

    def says(self, text: str) -> bool:
        return any(text in line for line in self.said)


@pytest.fixture
def strict(monkeypatch: pytest.MonkeyPatch) -> _Strict:
    return _Strict(monkeypatch)


def _accept(version: str) -> dict[str, str]:
    return {"tool": "cargo-semver-checks", "id": version, "reason": "reviewed"}


class TestBeforeARelease:
    """``check --strict`` compares each published crate of the unstamped tree."""

    def test_the_baseline_is_the_published_version(self, strict: _Strict) -> None:
        """The tool picks an old baseline, or skips, from a stale tree version."""
        assert strict.run() == 0
        named = ["lib", "--baseline-version", "2.15.1", "--release-type", "minor"]
        assert strict.compared == [named]
        assert strict.says("compatible with the published lib 2.15.1")

    @pytest.mark.parametrize(
        ("code", "entry", "rc", "says"),
        [
            pytest.param(100, None, 1, "matches the published lib 2.15.1", id="break"),
            pytest.param(100, "2.15.2", 0, "accepted for 2.15.2", id="accepted"),
            pytest.param(100, "v2.16.0", 0, "accepted for", id="minor"),
            pytest.param(100, "2.15.1", 1, "matches", id="published-entry"),
            pytest.param(100, "soon", 1, "matches", id="not-a-version"),
            pytest.param(101, "2.15.2", 1, "reach a verdict", id="no-verdict"),
        ],
    )
    def test_an_entry_for_a_later_version_accepts_a_break(
        self, strict: _Strict, code: int, entry: str | None, rc: int, says: str
    ) -> None:
        strict.exits = {"lib": code}

        assert strict.run(ignore=[_accept(entry)] if entry else []) == rc
        assert strict.says(says), strict.said

    def test_a_shipped_entry_does_not_cover_a_crate_on_a_lower_version(
        self, strict: _Strict
    ) -> None:
        strict.packages.append(strict.package("small"))
        strict.registry["small"] = "0.3.0"
        strict.exits = {"small": 100}

        assert strict.run(ignore=[_accept("2.15.1")]) == 1
        assert strict.says("matches the published small 0.3.0")

    @pytest.mark.parametrize(
        ("package", "compared"),
        [
            pytest.param(_Strict.package("more"), True, id="lib"),
            pytest.param(_Strict.package("more", "proc-macro"), True, id="proc-macro"),
            pytest.param(_Strict.package("more", "example"), False, id="no-library"),
            pytest.param(_Strict.package("more", publish=[]), False, id="private"),
        ],
    )
    def test_only_published_libraries_are_compared(
        self, strict: _Strict, package: dict[str, Any], compared: bool
    ) -> None:
        strict.packages.append(package)
        strict.registry["more"] = "1.0.0"

        assert strict.run() == 0
        assert [args[0] for args in strict.compared] == ["lib", "more"][: 1 + compared]

    @pytest.mark.parametrize(
        ("answer", "rc", "says"),
        [
            pytest.param(None, 0, "no stable version", id="prerelease-only"),
            pytest.param(
                HTTPError("u", 404, "", Message(), None), 0, "no stable", id="new"
            ),
            pytest.param(
                HTTPError("u", 500, "", Message(), None), 1, "look up lib", id="outage"
            ),
            pytest.param(TimeoutError("slow"), 1, "look up lib", id="timeout"),
            pytest.param(b"<html>", 1, "look up lib", id="not-json"),
            pytest.param(b"null", 1, "look up lib", id="null"),
            pytest.param(b'{"crate": null}', 1, "look up lib", id="no-crate"),
            pytest.param("latest", 1, "look up lib", id="not-a-version"),
        ],
    )
    def test_a_crate_with_no_baseline_never_reads_as_compared(
        self, strict: _Strict, answer: Any, rc: int, says: str
    ) -> None:
        strict.registry["lib"] = answer

        assert strict.run() == rc
        assert strict.says(says), strict.said
        assert strict.compared == []

    def test_a_baseline_the_tool_cannot_find_fails(self, strict: _Strict) -> None:
        """crates.io has it, so "not found in registry" is no unpublished crate."""
        strict.exits = {"lib": 101}
        strict.output = "error: lib not found in registry (crates.io)"

        assert strict.run() == 1
        assert not strict.says("not published yet")

    def test_failed_metadata_fails_and_says_why(self, strict: _Strict) -> None:
        strict.metadata_rc = 101

        assert strict.run(rust={"package": "disabled"}) == 1
        assert strict.says("bad manifest")

    def test_a_missing_tool_is_named_in_the_summary(
        self, strict: _Strict, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(semver_checks.shutil, "which", lambda _: None)
        monkeypatch.setattr(tools, "_NOT_RUN", [])

        assert strict.run() == 0
        assert "cargo-semver-checks" in tools.could_not_run()

    def test_the_baseline_keeps_its_build_metadata(self, strict: _Strict) -> None:
        strict.registry["lib"] = "1.0.0+curl-8.6.0"

        assert strict.run() == 0
        assert strict.compared[0][2] == "1.0.0+curl-8.6.0"

    def test_every_change_is_listed_and_no_bump_is_advised(
        self, strict: _Strict
    ) -> None:
        strict.exits = {"lib": 100}
        strict.output = "\n".join(f"  change {n} in src/lib.rs:{n}" for n in range(60))

        assert strict.run() == 1
        assert sum("src/lib.rs" in line for line in strict.said) == 60
        assert not strict.says("major")

    @pytest.mark.parametrize(
        ("env", "raw", "says"),
        [
            pytest.param("", {}, "not run without --strict", id="not-strict"),
            pytest.param(
                "true",
                {"quality": {"rust": {"semver_checks": "disabled"}}},
                "disabled",
                id="disabled",
            ),
            pytest.param(
                "true",
                {"release": {"enabled": False}},
                "release.enabled is false",
                id="release-off",
            ),
        ],
    )
    def test_a_skip_says_why(
        self,
        strict: _Strict,
        monkeypatch: pytest.MonkeyPatch,
        env: str,
        raw: dict[str, Any],
        says: str,
    ) -> None:
        monkeypatch.setenv("HYPERCI_QUALITY_STRICT", env)
        strict.metadata_rc = 101

        assert semver_checks.run_strict(CIConfig(_raw=raw)) == 0
        assert strict.says(says), strict.said
