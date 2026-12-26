# Project:   HyperI CI
# File:      tests/unit/test_rust_quality.py
# Purpose:   Tests for Rust quality checks, specifically feature_matrix
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust.quality import (
    _deny_warnings,
    _doc_feature_args,
    _doc_warnings,
    _feature_set_findings,
    _run_feature_matrix,
    _run_feature_matrix_tests,
    _run_matrix_pass,
    _run_rustdoc,
    run_package_check,
)

_TARGETS_RUN_CMD = "hyperi_ci.languages.rust.targets.run_cmd"

# What the matrix appends under the default warn mode.
_CAP = ["--", "--cap-lints", "warn"]


def _cargo_args(cmd: list[str]) -> list[str]:
    """The command up to clippy's `--`, where cargo and cargo-hack flags live."""
    return cmd[: cmd.index("--")] if "--" in cmd else cmd


@pytest.fixture(autouse=True)
def _pinned_cargo_hack(monkeypatch: pytest.MonkeyPatch) -> None:
    """Treat the pinned cargo-hack as present, so no test probes or installs it.

    The install itself is covered in test_tool_pins.py.
    """
    monkeypatch.setattr(
        "hyperi_ci.languages.rust.quality._ensure_cargo_hack", lambda: True
    )


def _make_config(fm: dict[str, Any] | None) -> CIConfig:
    raw: dict[str, Any] = {"quality": {"rust": {}}}
    if fm is not None:
        raw["quality"]["rust"]["feature_matrix"] = fm
    return CIConfig(_raw=raw)


class TestFeatureMatrixOptOut:
    """Opt-out validation -- must always include a reason."""

    def test_opt_out_without_reason_fails(self) -> None:
        config = _make_config({"enabled": False})
        assert _run_feature_matrix(config) is False

    def test_opt_out_with_empty_reason_fails(self) -> None:
        config = _make_config({"enabled": False, "reason": "   "})
        assert _run_feature_matrix(config) is False

    def test_opt_out_with_reason_passes(self) -> None:
        config = _make_config({"enabled": False, "reason": "tracked in #42"})
        assert _run_feature_matrix(config) is True


@pytest.fixture
def _force_lib_target(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mark "lib target present" for tests that assume the original
    behaviour (cargo invocations include ``--lib``). Bin-only behaviour
    is covered by dedicated tests below.

    Used as ``@pytest.mark.usefixtures("_force_lib_target")`` on classes
    that pre-date the ``_has_lib_target`` gate.
    """
    monkeypatch.setattr(
        "hyperi_ci.languages.rust.quality._has_lib_target", lambda *a, **kw: True
    )


@pytest.mark.usefixtures("_force_lib_target")
class TestFeatureMatrixCommandConstruction:
    """Verify the cargo hack command is built correctly from config."""

    def test_default_invocation(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Default config: --each-feature clippy --lib + no-default-features."""
        captured_cmds: list[list[str]] = []

        def fake_which(name: str) -> str | None:
            return f"/usr/bin/{name}"

        def fake_run_pass(
            tool_name: str, cmd: list[str], label: str, warnings_mode: str
        ) -> bool:
            captured_cmds.append(cmd)
            return True

        monkeypatch.setattr("hyperi_ci.languages.rust.quality.shutil.which", fake_which)
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass", fake_run_pass
        )

        config = _make_config(None)
        assert _run_feature_matrix(config) is True

        assert len(captured_cmds) == 2
        # First: no-default-features pass
        assert captured_cmds[0] == [
            "cargo",
            "clippy",
            "--no-default-features",
            "--lib",
            *_CAP,
        ]
        # Second: each-feature pass
        assert captured_cmds[1] == [
            "cargo",
            "hack",
            "--each-feature",
            "clippy",
            "--lib",
            *_CAP,
        ]

    def test_blocking_does_not_cap_lints(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Under blocking a deny-level lint must still fail the set."""
        captured_cmds: list[list[str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: captured_cmds.append(cmd) or True,
        )

        assert _run_feature_matrix(_make_config({"warnings": "blocking"})) is True

        assert all("--cap-lints" not in cmd for cmd in captured_cmds)

    def test_clippy_disabled_falls_back_to_check(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A repo that turned clippy off gets the old check matrix, uncapped."""
        captured_cmds: list[list[str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: captured_cmds.append(cmd) or True,
        )
        config = CIConfig(_raw={"quality": {"rust": {"clippy": "disabled"}}})

        assert _run_feature_matrix(config, clippy_allows=["-Aclippy::x"]) is True

        assert captured_cmds[0] == ["cargo", "check", "--no-default-features", "--lib"]
        assert captured_cmds[1][3] == "check"
        assert all("--" not in cmd for cmd in captured_cmds)

    def test_the_repo_clippy_allows_reach_every_feature_set(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A lint the repo allowed must not come back once per feature (#375)."""
        captured_cmds: list[list[str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: captured_cmds.append(cmd) or True,
        )

        allows = ["-Aclippy::unused_self"]
        assert _run_feature_matrix(_make_config(None), clippy_allows=allows) is True

        for cmd in captured_cmds:
            assert cmd[-4:] == [*_CAP, "-Aclippy::unused_self"]

    def test_disable_no_default_features_pass(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured_cmds: list[list[str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: captured_cmds.append(cmd) or True,
        )

        config = _make_config({"also_check_no_default_features": False})
        assert _run_feature_matrix(config) is True
        assert len(captured_cmds) == 1
        assert "--no-default-features" not in captured_cmds[0]

    def test_exclude_features(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured_cmds: list[list[str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: captured_cmds.append(cmd) or True,
        )

        config = _make_config({"exclude": ["_internal", "_testing"]})
        assert _run_feature_matrix(config) is True

        each_feature_cmd = captured_cmds[1]
        assert "--exclude-features" in each_feature_cmd
        idx = each_feature_cmd.index("--exclude-features")
        assert each_feature_cmd[idx + 1] == "_internal,_testing"

    def test_mutually_exclusive_pairs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured_cmds: list[list[str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: captured_cmds.append(cmd) or True,
        )

        config = _make_config(
            {
                "mutually_exclusive": [
                    ["native-tls", "rustls"],
                    ["tokio", "async-std"],
                ]
            }
        )
        assert _run_feature_matrix(config) is True

        each_feature_cmd = captured_cmds[1]
        # Should appear twice -- once per pair
        assert each_feature_cmd.count("--mutually-exclusive-features") == 2
        flat = " ".join(each_feature_cmd)
        assert "native-tls,rustls" in flat
        assert "tokio,async-std" in flat

    def test_extra_args_passthrough(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured_cmds: list[list[str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: captured_cmds.append(cmd) or True,
        )

        config = _make_config({"extra_args": ["--workspace", "--verbose"]})
        assert _run_feature_matrix(config) is True
        each_feature_cmd = _cargo_args(captured_cmds[1])
        assert each_feature_cmd[-2:] == ["--workspace", "--verbose"]


class TestFeatureMatrixFailurePropagation:
    """When cargo hack returns non-zero, _run_feature_matrix returns False."""

    def test_returns_false_on_failure(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: False,
        )
        config = _make_config(None)
        assert _run_feature_matrix(config) is False


_DEV_DEPS = '\n[dev-dependencies]\nshared = { path = "../shared", features = ["x"] }\n'


class _RewritingCargo:
    """Stands in for cargo and cargo-hack, writing what --no-dev-deps writes."""

    def __init__(self, manifest: Path) -> None:
        self.manifest = manifest
        self.commands: list[list[str]] = []

    def run(self, cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        self.commands.append(cmd)
        if "--no-dev-deps" in cmd:
            text = self.manifest.read_text(encoding="utf-8")
            self.manifest.write_text(text.replace(_DEV_DEPS, ""), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, stdout="")


@pytest.mark.usefixtures("_force_lib_target")
class TestFeatureMatrixLeavesTheTreeAlone:
    """A commit made mid-run, or after a killed run, sees the real manifest."""

    @pytest.mark.parametrize(
        ("package", "resolver_one"),
        [
            pytest.param(
                '[package]\nname = "app"\nedition = "2024"\n', False, id="2024"
            ),
            pytest.param(
                '[package]\nname = "app"\nedition = "2021"\n', False, id="2021"
            ),
            pytest.param(
                '[package]\nname = "app"\nedition = "2018"\n', True, id="2018"
            ),
        ],
    )
    def test_cargo_toml_is_never_written(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        package: str,
        resolver_one: bool,
    ) -> None:
        manifest = tmp_path / "Cargo.toml"
        manifest.write_text(package + _DEV_DEPS, encoding="utf-8")
        before = (manifest.read_bytes(), manifest.stat().st_mtime_ns)
        cargo = _RewritingCargo(manifest)
        announced: list[str] = []
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("hyperi_ci.languages.rust.quality.run_cmd", cargo.run)
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._package_lib_map", lambda *_a: {}
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.announce",
            lambda msg, _title: announced.append(msg),
        )

        assert _run_feature_matrix(_make_config(None)) is True

        assert [cmd[:2] for cmd in cargo.commands] == [
            ["cargo", "clippy"],
            ["cargo", "hack"],
        ]
        assert (manifest.read_bytes(), manifest.stat().st_mtime_ns) == before
        assert all("--no-dev-deps" not in cmd for cmd in cargo.commands)
        assert len(announced) == int(resolver_one)
        if resolver_one:
            assert 'resolver = "2"' in announced[0]


_AGENT = {
    "workspace_members": ["agent 1.0"],
    "packages": [
        {
            "id": "agent 1.0",
            "name": "agent",
            "features": {
                "default": ["tls"],
                "tls": [],
                "fips": ["dep:x"],
                "full": ["tls", "fips"],
            },
        },
        {"id": "dep 2.0", "name": "dep", "features": {"extra": []}},
    ],
}


@pytest.mark.parametrize(
    ("exclude", "metadata", "expected"),
    [
        pytest.param(None, _AGENT, ["--all-features"], id="no-exclude"),
        pytest.param([], _AGENT, ["--all-features"], id="empty-exclude"),
        pytest.param(
            ["fips"],
            _AGENT,
            ["--features", "agent/default,agent/tls"],
            id="drops-excluded-and-its-enablers",
        ),
        pytest.param(["fips"], None, ["--all-features"], id="no-metadata"),
        pytest.param(["default", "tls", "fips"], _AGENT, [], id="all-excluded"),
    ],
)
def test_doc_feature_args(
    monkeypatch: pytest.MonkeyPatch,
    exclude: list[str] | None,
    metadata: dict[str, Any] | None,
    expected: list[str],
) -> None:
    monkeypatch.setattr(
        "hyperi_ci.languages.rust.quality.cargo_metadata", lambda _cwd: metadata
    )
    fm = None if exclude is None else {"exclude": exclude}
    assert _doc_feature_args(_make_config(fm)) == expected


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (
            "warning: unresolved link to `Foo`\n  --> src/lib.rs:42:5\n   |\n",
            [("src/lib.rs", 42, "unresolved link to `Foo`")],
        ),
        (
            "warning: an option cargo renamed\n\nwarning: bare URL\n --> a.rs:1:2\n",
            [("", None, "an option cargo renamed"), ("a.rs", 1, "bare URL")],
        ),
        ("warning: aws-lc-fips-sys@0.13.4: building with CMake\n", []),
        ("warning: `x` (lib doc) generated 1 warning\n", []),
        ("sccache: warning: The server looks like it shut down\n", []),
    ],
    ids=["located", "no-location", "build-script", "crate-total", "sccache"],
)
def test_doc_warnings_names_each_warning_and_skips_the_noise(
    output: str, expected: list[tuple[str, int | None, str]]
) -> None:
    found = _doc_warnings(output)
    assert [(f.path, f.line, f.message) for f in found] == expected


@pytest.mark.usefixtures("_force_lib_target")
class TestRustdocHint:
    """The rustdoc gate reports by mode, and a failed cargo doc is never silent."""

    def test_disabled_via_config_skips_entirely(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        called = []

        def fake_run(*args: object, **kwargs: object) -> object:
            called.append(args)
            raise AssertionError("subprocess should not run when disabled")

        monkeypatch.setattr("hyperi_ci.languages.rust.quality.run_cmd", fake_run)

        raw = {"quality": {"rust": {"rustdoc_hint": {"enabled": False}}}}
        config = CIConfig(_raw=raw)
        assert _run_rustdoc(config)
        assert called == []

    def test_zero_warnings_emits_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        warnings_emitted: list[str] = []

        class FakeResult:
            returncode = 0
            stdout = "Documenting scalo v2.5.1\nFinished\n"
            stderr = ""

        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.run_cmd",
            lambda *a, **kw: FakeResult(),
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.warn", warnings_emitted.append
        )

        config = _make_config(None)
        assert _run_rustdoc(config)
        assert warnings_emitted == []

    def test_warnings_emit_single_concise_message_with_urls(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        warnings_emitted: list[str] = []

        class FakeResult:
            returncode = 0
            stdout = ""
            stderr = (
                "warning: unresolved link to `Foo`\n"
                "  --> src/lib.rs:42:5\n"
                "warning: bare URL not hyperlink\n"
                "  --> src/lib.rs:50:1\n"
                "warning: `mycrate` (lib doc) generated 2 warnings\n"
            )

        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.run_cmd",
            lambda *a, **kw: FakeResult(),
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.warn", warnings_emitted.append
        )

        config = _make_config(None)
        assert _run_rustdoc(config)

        # Exactly one summary line -- not spam
        assert len(warnings_emitted) == 1
        msg = warnings_emitted[0]
        # Contains correct count (2 actual warnings, summary line subtracted)
        assert "2 doc warning" in msg
        # References the standards URLs
        assert "doc.rust-lang.org/rustdoc" in msg
        assert "api-guidelines" in msg


@pytest.mark.usefixtures("_force_lib_target")
@pytest.mark.parametrize(
    ("mode", "returncode", "stderr", "passes", "said"),
    [
        pytest.param(
            "warn",
            101,
            "error: cannot enable both `a` and `b`\n",
            True,
            "cargo doc failed (exit 101): error: cannot enable both",
            id="failed-warn",
        ),
        pytest.param(
            "blocking",
            101,
            "error: cannot enable both `a` and `b`\n",
            False,
            "cargo doc failed (exit 101)",
            id="failed-blocking",
        ),
        pytest.param(
            "blocking",
            0,
            "warning: unresolved link to `Foo`\n",
            False,
            "1 doc warning",
            id="warnings-blocking",
        ),
        pytest.param(
            "blocking",
            101,
            "error: unresolved link to `AddonBinary`\n"
            "   --> src/deployment/contract.rs:250:65\n"
            "error: could not document `scalo`\n",
            False,
            "error: unresolved link to `AddonBinary` --> "
            "src/deployment/contract.rs:250:65",
            id="failed-with-location",
        ),
        pytest.param(
            "blocking",
            101,
            "\x1b[1m\x1b[91merror\x1b[0m\x1b[1m: unresolved link to `Foo`\x1b[0m\n",
            False,
            "(exit 101): error: unresolved link to `Foo`",
            id="failed-coloured",
        ),
        pytest.param(
            "blocking",
            101,
            "Documenting scalo v2.5.1\n",
            False,
            "(exit 101): no error line",
            id="failed-no-error-line",
        ),
        pytest.param(
            "blocking",
            0,
            "\x1b[1m\x1b[33mwarning\x1b[0m\x1b[1m: unresolved link to `Foo`\x1b[0m\n",
            False,
            "1 doc warning",
            id="warnings-coloured",
        ),
        pytest.param("blocking", 0, "", True, "no doc warnings", id="clean"),
    ],
)
def test_the_gate_reports_by_mode(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    returncode: int,
    stderr: str,
    passes: bool,
    said: str,
) -> None:
    lines: list[str] = []
    envs: list[dict[str, str]] = []

    result = subprocess.CompletedProcess([], returncode, stdout="", stderr=stderr)
    monkeypatch.setattr(
        "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
    )

    def fake_run(*_args: object, env: dict[str, str], **_kw: object) -> object:
        envs.append(env)
        return result

    monkeypatch.setattr("hyperi_ci.languages.rust.quality.run_cmd", fake_run)
    for name in ("warn", "error", "success"):
        monkeypatch.setattr(f"hyperi_ci.languages.rust.quality.{name}", lines.append)
    config = CIConfig(_raw={"quality": {"rust": {"rustdoc": mode}}})
    assert _run_rustdoc(config) is passes
    assert len(lines) == 1
    assert said in lines[0]
    assert envs[0]["CARGO_TERM_COLOR"] == "never"


class TestHasLibTarget:
    """`_has_lib_target` correctly identifies bin-only vs library projects."""

    def test_no_cargo_toml_returns_false(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Override the autouse fixture by re-importing the real fn
        from hyperi_ci.languages.rust.quality import _has_lib_target

        assert _has_lib_target(tmp_path) is False

    def test_bin_only_project_returns_false(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust.quality import _has_lib_target

        (tmp_path / "Cargo.toml").write_text(
            '[package]\nname = "myapp"\nversion = "0.1.0"\n'
        )
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.rs").write_text("fn main() {}\n")

        # Mock cargo metadata to return only a bin target
        class FakeResult:
            returncode = 0
            stdout = '{"packages":[{"name":"myapp","targets":[{"kind":["bin"],"name":"myapp"}]}]}'
            stderr = ""

        monkeypatch.setattr(_TARGETS_RUN_CMD, lambda *a, **kw: FakeResult())
        assert _has_lib_target(tmp_path) is False

    def test_library_project_returns_true(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust.quality import _has_lib_target

        (tmp_path / "Cargo.toml").write_text(
            '[package]\nname = "mylib"\nversion = "0.1.0"\n'
        )

        class FakeResult:
            returncode = 0
            stdout = '{"packages":[{"name":"mylib","targets":[{"kind":["lib"],"name":"mylib"}]}]}'
            stderr = ""

        monkeypatch.setattr(_TARGETS_RUN_CMD, lambda *a, **kw: FakeResult())
        assert _has_lib_target(tmp_path) is True

    def test_mixed_lib_and_bin_returns_true(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust.quality import _has_lib_target

        (tmp_path / "Cargo.toml").write_text(
            '[package]\nname = "myproj"\nversion = "0.1.0"\n'
        )

        class FakeResult:
            returncode = 0
            stdout = (
                '{"packages":[{"name":"myproj","targets":['
                '{"kind":["lib"],"name":"myproj"},'
                '{"kind":["bin"],"name":"myproj"}'
                "]}]}"
            )
            stderr = ""

        monkeypatch.setattr(_TARGETS_RUN_CMD, lambda *a, **kw: FakeResult())
        assert _has_lib_target(tmp_path) is True

    def test_falls_back_to_filesystem_when_cargo_unavailable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust.quality import _has_lib_target

        (tmp_path / "Cargo.toml").write_text(
            '[package]\nname = "mylib"\nversion = "0.1.0"\n'
        )
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "lib.rs").write_text("// lib\n")

        def fake_run(*args, **kwargs):
            raise FileNotFoundError("cargo not on PATH")

        monkeypatch.setattr(_TARGETS_RUN_CMD, fake_run)
        assert _has_lib_target(tmp_path) is True

    def test_filesystem_fallback_returns_false_for_bin_only(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust.quality import _has_lib_target

        (tmp_path / "Cargo.toml").write_text(
            '[package]\nname = "myapp"\nversion = "0.1.0"\n'
        )
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.rs").write_text("fn main() {}\n")

        def fake_run(*args, **kwargs):
            raise FileNotFoundError("cargo not on PATH")

        monkeypatch.setattr(_TARGETS_RUN_CMD, fake_run)
        assert _has_lib_target(tmp_path) is False

    def test_unparseable_metadata_takes_the_filesystem_fallback(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust.quality import _has_lib_target

        (tmp_path / "Cargo.toml").write_text(
            '[package]\nname = "mylib"\nversion = "0.1.0"\n'
        )
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "lib.rs").write_text("// lib\n")

        monkeypatch.setattr(
            _TARGETS_RUN_CMD,
            lambda *a, **kw: subprocess.CompletedProcess(a, 0, stdout="not json"),
        )
        assert _has_lib_target(tmp_path) is True


class TestPackageLibMap:
    """`_package_lib_map` answers per workspace member, or not at all."""

    def test_maps_each_member(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust.quality import _package_lib_map

        (tmp_path / "Cargo.toml").write_text('[workspace]\nmembers = ["a", "b"]\n')
        stdout = (
            '{"packages":['
            '{"name":"a","targets":[{"kind":["rlib"],"name":"a"}]},'
            '{"name":"b","targets":[{"kind":["bin"],"name":"b"}]}'
            "]}"
        )
        monkeypatch.setattr(
            _TARGETS_RUN_CMD,
            lambda *a, **kw: subprocess.CompletedProcess(a, 0, stdout=stdout),
        )
        assert _package_lib_map(tmp_path) == {"a": True, "b": False}

    def test_empty_without_cargo(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from hyperi_ci.languages.rust.quality import _package_lib_map

        (tmp_path / "Cargo.toml").write_text('[package]\nname = "a"\n')

        def fake_run(*args: Any, **kwargs: Any) -> None:
            raise FileNotFoundError("cargo not on PATH")

        monkeypatch.setattr(_TARGETS_RUN_CMD, fake_run)
        assert _package_lib_map(tmp_path) == {}


class TestFeatureMatrixBinOnlyProject:
    """Bin-only Rust crates should run feature_matrix with --bins, not --lib."""

    def test_default_invocation_uses_bins_when_no_lib(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured_cmds: list[list[str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: captured_cmds.append(cmd) or True,
        )
        # Override the autouse "force lib" fixture
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._has_lib_target", lambda *a, **kw: False
        )

        config = _make_config(None)
        assert _run_feature_matrix(config) is True

        assert captured_cmds[0] == [
            "cargo",
            "clippy",
            "--no-default-features",
            "--bins",
            *_CAP,
        ]
        assert captured_cmds[1] == [
            "cargo",
            "hack",
            "--each-feature",
            "clippy",
            "--bins",
            *_CAP,
        ]


class TestFeatureMatrixMixedWorkspace:
    """issue #238: a workspace mixing lib and bin-only members is scoped per member.

    `cargo hack` runs per member, so a workspace-wide `--lib` fails outright on
    a bin-only member with "no library targets found". That is why
    ci-test-rust-workspace had feature_matrix switched off.
    """

    @staticmethod
    def _capture(monkeypatch: pytest.MonkeyPatch, lib_map: dict[str, bool]) -> list:
        captured: list[list[str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: captured.append(cmd) or True,
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._package_lib_map",
            lambda *a, **kw: lib_map,
        )
        return captured

    def test_each_member_gets_the_flag_its_targets_allow(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured = self._capture(monkeypatch, {"the-lib": True, "the-app": False})

        assert _run_feature_matrix(_make_config(None)) is True

        # Sorted by package name, so the-app precedes the-lib.
        assert captured[0] == [
            "cargo",
            "clippy",
            "--no-default-features",
            "-p",
            "the-app",
            "--bins",
            *_CAP,
        ]
        assert captured[1] == [
            "cargo",
            "clippy",
            "--no-default-features",
            "-p",
            "the-lib",
            "--lib",
            *_CAP,
        ]
        hack = [_cargo_args(cmd) for cmd in captured if cmd[1] == "hack"]
        assert [cmd[-2:] for cmd in hack] == [
            ["the-app", "--bins"],
            ["the-lib", "--lib"],
        ]

    def test_a_uniform_workspace_stays_on_one_invocation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No split where every member agrees: same cost as before the fix."""
        captured = self._capture(monkeypatch, {"one": True, "two": True})
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._has_lib_target", lambda *a, **kw: True
        )

        assert _run_feature_matrix(_make_config(None)) is True

        assert len(captured) == 2
        assert not any("-p" in cmd for cmd in captured)

    def test_no_metadata_falls_back_to_the_workspace_answer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An empty map means cargo metadata failed, not that there are no libs."""
        captured = self._capture(monkeypatch, {})
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._has_lib_target", lambda *a, **kw: True
        )

        assert _run_feature_matrix(_make_config(None)) is True

        assert len(captured) == 2
        assert _cargo_args(captured[0]) == [
            "cargo",
            "clippy",
            "--no-default-features",
            "--lib",
        ]


# --- deny.toml advisory-ignore sharing (issue #42) -----------------------
from hyperi_ci.languages.rust.quality import (  # noqa: E402
    _deny_toml_advisory_ignores,
    _merge_deny_advisory_ignores,
)
from hyperi_ci.quality.ignores import IgnoreEntry  # noqa: E402


class TestDenyTomlAdvisoryIgnores:
    def test_no_deny_toml_returns_empty(self, tmp_path: Path) -> None:
        assert _deny_toml_advisory_ignores(tmp_path) == []

    def test_string_and_table_forms(self, tmp_path: Path) -> None:
        (tmp_path / "deny.toml").write_text(
            "[advisories]\n"
            "ignore = [\n"
            '    "RUSTSEC-2024-0436",\n'
            '    { id = "RUSTSEC-2021-0127", reason = "tracked upstream" },\n'
            "]\n"
        )
        ids = _deny_toml_advisory_ignores(tmp_path)
        assert ids == ["RUSTSEC-2024-0436", "RUSTSEC-2021-0127"]

    def test_non_advisory_entries_filtered(self, tmp_path: Path) -> None:
        # deny.toml ignore lists can also carry crate names / licence IDs
        # that mean nothing to cargo-audit / osv-scanner.
        (tmp_path / "deny.toml").write_text(
            '[advisories]\nignore = ["RUSTSEC-2024-0436", "some-crate", "Apache-2.0"]\n'
        )
        assert _deny_toml_advisory_ignores(tmp_path) == ["RUSTSEC-2024-0436"]

    def test_malformed_deny_toml_returns_empty(self, tmp_path: Path) -> None:
        (tmp_path / "deny.toml").write_text("this is = = not valid toml [[[\n")
        assert _deny_toml_advisory_ignores(tmp_path) == []

    def test_no_advisories_section(self, tmp_path: Path) -> None:
        (tmp_path / "deny.toml").write_text('[licenses]\nallow = ["MIT"]\n')
        assert _deny_toml_advisory_ignores(tmp_path) == []


class TestMergeDenyAdvisoryIgnores:
    def test_appends_new_ids(self) -> None:
        merged = _merge_deny_advisory_ignores([], "cargo-audit", ["RUSTSEC-2024-0436"])
        assert [e.id for e in merged] == ["RUSTSEC-2024-0436"]
        assert merged[0].tool == "cargo-audit"
        assert "deny.toml" in merged[0].reason

    def test_dedupes_against_existing(self) -> None:
        existing = [
            IgnoreEntry(tool="cargo-audit", id="RUSTSEC-2024-0436", reason="dup")
        ]
        merged = _merge_deny_advisory_ignores(
            existing, "cargo-audit", ["RUSTSEC-2024-0436", "RUSTSEC-2021-0127"]
        )
        ids = [e.id for e in merged]
        assert ids == ["RUSTSEC-2024-0436", "RUSTSEC-2021-0127"]
        # the pre-existing quality.ignore entry is kept verbatim (its reason)
        assert merged[0].reason == "dup"


# --- feature sets that build with warnings (issue #333) -------------------

# Captured from cargo-hack 0.6.45 on cargo 1.98.1, stdout and stderr on one pipe:
# a crate where feature `a` alone and feature `c` alone each leave a helper dead.
_HACK_WARNINGS_LOCAL = """\
info: --no-dev-deps modifies real `Cargo.toml` while cargo-hack is running and restores it when finished
info: running `cargo check --lib --all-features` on fm-probe (1/6)
    Checking fm-probe v0.1.0 (/work/fm-probe)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.05s

info: running `cargo check --lib --no-default-features --features a` on fm-probe (3/6)
    Checking fm-probe v0.1.0 (/work/fm-probe)
warning: function `helper` is never used
 --> src/lib.rs:4:4
  |
4 | fn helper() -> u32 {
  |    ^^^^^^
  |
  = note: `#[warn(dead_code)]` (part of `#[warn(unused)]`) on by default

warning: `fm-probe` (lib) generated 1 warning
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.04s

info: running `cargo check --lib --no-default-features --features b` on fm-probe (4/6)
    Checking fm-probe v0.1.0 (/work/fm-probe)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.05s

info: running `cargo check --lib --no-default-features --features c` on fm-probe (5/6)
    Checking fm-probe v0.1.0 (/work/fm-probe)
warning: function `other` is never used
 --> src/lib.rs:9:4
  |
9 | fn other() -> u32 {
  |    ^^^^^
  |
  = note: `#[warn(dead_code)]` (part of `#[warn(unused)]`) on by default

warning: `fm-probe` (lib) generated 1 warning
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.04s
"""

# The same run under GITHUB_ACTIONS=true, where cargo-hack opens a log group.
_HACK_WARNINGS_GHA = """\
info: --no-dev-deps modifies real `Cargo.toml` while cargo-hack is running and restores it when finished
::group::running `cargo check --lib --no-default-features --features a` on fm-probe (3/6)
warning: function `helper` is never used
 --> src/lib.rs:4:4
  |
4 | fn helper() -> u32 {
  |    ^^^^^^
  |
  = note: `#[warn(dead_code)]` (part of `#[warn(unused)]`) on by default

warning: `fm-probe` (lib) generated 1 warning
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.01s
::endgroup::
::group::running `cargo check --lib --no-default-features --features b` on fm-probe (4/6)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.01s
::endgroup::
::group::running `cargo check --lib --no-default-features --features c` on fm-probe (5/6)
warning: function `other` is never used
 --> src/lib.rs:9:4
  |
9 | fn other() -> u32 {
  |    ^^^^^
  |
  = note: `#[warn(dead_code)]` (part of `#[warn(unused)]`) on by default

warning: `fm-probe` (lib) generated 1 warning
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.01s
::endgroup::
"""

# The same crate with warnings denied and --keep-going.
_HACK_DENIED = """\
info: running `cargo check --config target.'cfg(all())'.rustflags=["-Dwarnings"] --lib --no-default-features --features a` on fm-probe (3/6)
    Checking fm-probe v0.1.0 (/work/fm-probe)
error: function `helper` is never used
 --> src/lib.rs:4:4
  |
4 | fn helper() -> u32 {
  |    ^^^^^^
  |
  = note: `-D dead-code` implied by `-D warnings`
  = help: to override `-D warnings` add `#[expect(dead_code)]` or `#[allow(dead_code)]`

error: could not compile `fm-probe` (lib) due to 1 previous error
error: process didn't exit successfully: `cargo check --config target.'cfg(all())'.rustflags=["-Dwarnings"] --lib --manifest-path Cargo.toml --no-default-features --features a` (exit status: 101)

info: running `cargo check --config target.'cfg(all())'.rustflags=["-Dwarnings"] --lib --no-default-features --features b` on fm-probe (4/6)
    Checking fm-probe v0.1.0 (/work/fm-probe)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.05s

info: running `cargo check --config target.'cfg(all())'.rustflags=["-Dwarnings"] --lib --no-default-features --features c` on fm-probe (5/6)
    Checking fm-probe v0.1.0 (/work/fm-probe)
error: function `other` is never used
 --> src/lib.rs:9:4
  |
9 | fn other() -> u32 {
  |    ^^^^^
  |
  = note: `-D dead-code` implied by `-D warnings`
  = help: to override `-D warnings` add `#[expect(dead_code)]` or `#[allow(dead_code)]`

error: could not compile `fm-probe` (lib) due to 1 previous error

error: failed to run 2 commands
"""

_PLAIN_CHECK_WARNS = """\
    Checking fm-probe v0.1.0 (/work/fm-probe)
warning: function `helper` is never used
 --> src/lib.rs:4:4
  |
warning: `fm-probe` (lib) generated 1 warning
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.04s
"""

# Feature `a` of the same runs under CARGO_TERM_COLOR=always.
_HACK_WARNINGS_COLOUR = (
    "\x1b[0m\x1b[1minfo\x1b[0m\x1b[1m:\x1b[0m running `cargo check --lib"
    " --no-default-features --features a` on fm-probe (3/6)\n"
    "\x1b[1m\x1b[33mwarning\x1b[0m\x1b[1m: function `helper` is never used\x1b[0m\n"
    " \x1b[1m\x1b[94m--> \x1b[0msrc/lib.rs:4:4\n"
    "  \x1b[1m\x1b[94m|\x1b[0m\n"
    "\n"
    "\x1b[1m\x1b[33mwarning\x1b[0m: `fm-probe` (lib) generated 1 warning\n"
    "\x1b[1m\x1b[92m    Finished\x1b[0m `dev` profile [unoptimized + debuginfo]"
    " target(s) in 0.01s\n"
)

_HACK_DENIED_COLOUR = (
    "\x1b[0m\x1b[1minfo\x1b[0m\x1b[1m:\x1b[0m running `cargo check --lib --config"
    " target.'cfg(all())'.rustflags=[\"-Dwarnings\"] --no-default-features"
    " --features a` on fm-probe (3/6)\n"
    "\x1b[1m\x1b[92m    Checking\x1b[0m fm-probe v0.1.0 (/work/fm-probe)\n"
    "\x1b[1m\x1b[91merror\x1b[0m\x1b[1m: function `helper` is never used\x1b[0m\n"
    " \x1b[1m\x1b[94m--> \x1b[0msrc/lib.rs:4:4\n"
    "  \x1b[1m\x1b[94m|\x1b[0m\n"
    "\n"
    "\x1b[1m\x1b[91merror\x1b[0m: could not compile `fm-probe` (lib) due to 1"
    " previous error\n"
)

_HACK_CMD = ["cargo", "hack", "--each-feature", "check", "--lib"]
_DENY = "target.'cfg(all())'.rustflags=[\"-Dwarnings\"]"


class TestFeatureSetFindings:
    """The parser names each feature set from real cargo-hack output."""

    @pytest.mark.parametrize("output", [_HACK_WARNINGS_LOCAL, _HACK_WARNINGS_GHA])
    def test_each_warned_set_is_named_with_its_first_warning(self, output: str) -> None:
        findings = _feature_set_findings(output, "warning", "unnamed")

        assert [(f.label, f.message) for f in findings] == [
            (
                "--features a on fm-probe",
                "function `helper` is never used (src/lib.rs:4:4)",
            ),
            (
                "--features c on fm-probe",
                "function `other` is never used (src/lib.rs:9:4)",
            ),
        ]

    def test_denied_sets_are_named_as_errors(self) -> None:
        findings = _feature_set_findings(_HACK_DENIED, "error", "unnamed")

        assert [(f.label, f.message) for f in findings] == [
            (
                "--features a on fm-probe",
                "function `helper` is never used (src/lib.rs:4:4)",
            ),
            (
                "--features c on fm-probe",
                "function `other` is never used (src/lib.rs:9:4)",
            ),
        ]

    def test_errors_are_not_counted_as_warnings(self) -> None:
        assert _feature_set_findings(_HACK_DENIED, "warning", "unnamed") == []

    def test_plain_check_output_takes_the_first_label(self) -> None:
        findings = _feature_set_findings(
            _PLAIN_CHECK_WARNS, "warning", "--no-default-features"
        )

        assert [f.label for f in findings] == ["--no-default-features"]

    def test_all_features_and_bare_runs_are_labelled(self) -> None:
        output = (
            "info: running `cargo check --lib --all-features` on x (1/2)\n"
            "warning: unused import: `std::fmt`\n"
            "warning: `x` (lib) generated 1 warning\n"
            "info: running `cargo check --lib --no-default-features` on x (2/2)\n"
            "warning: `x` (lib) generated 1 warning\n"
        )
        findings = _feature_set_findings(output, "warning", "unnamed")

        assert [(f.label, f.message) for f in findings] == [
            ("--all-features on x", "unused import: `std::fmt`"),
            ("--no-default-features on x", ""),
        ]


class TestDenyWarnings:
    """Blocking mode denies warnings without discarding anyone's rustflags."""

    def test_no_env_flags_adds_a_target_entry_after_check(self) -> None:
        cmd, env = _deny_warnings(_HACK_CMD, {})

        assert cmd == [*_HACK_CMD[:4], "--config", _DENY, "--lib"]
        assert env == {}

    def test_existing_rustflags_are_kept(self) -> None:
        cmd, env = _deny_warnings(_HACK_CMD, {"RUSTFLAGS": " -C target-cpu=native "})

        assert cmd == _HACK_CMD
        assert env == {"RUSTFLAGS": "-C target-cpu=native -D warnings"}

    def test_empty_rustflags_still_wins_over_config(self) -> None:
        _, env = _deny_warnings(_HACK_CMD, {"RUSTFLAGS": ""})

        assert env == {"RUSTFLAGS": "-D warnings"}

    def test_encoded_rustflags_take_the_deny_when_set(self) -> None:
        cmd, env = _deny_warnings(
            _HACK_CMD,
            {"CARGO_ENCODED_RUSTFLAGS": "-C\x1ftarget-cpu=native", "RUSTFLAGS": "x"},
        )

        assert cmd == _HACK_CMD
        assert env == {
            "CARGO_ENCODED_RUSTFLAGS": "-C\x1ftarget-cpu=native\x1f-D\x1fwarnings"
        }


def _fake_cargo(
    monkeypatch: pytest.MonkeyPatch, returncode: int, output: str
) -> list[dict[str, Any]]:
    """Record every run_cmd call and answer it with ``output``."""
    calls: list[dict[str, Any]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append({"cmd": cmd, **kwargs})
        return subprocess.CompletedProcess(cmd, returncode, stdout=output)

    monkeypatch.setattr("hyperi_ci.languages.rust.quality.run_cmd", fake_run)
    monkeypatch.setattr(
        "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
    )
    return calls


class TestRunMatrixPass:
    """What each warnings mode runs, and what it reports."""

    def test_warn_names_each_set_and_passes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _fake_cargo(monkeypatch, 0, _HACK_WARNINGS_GHA)
        announced: list[str] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.announce",
            lambda msg, title: announced.append(msg),
        )
        monkeypatch.setenv("RUSTFLAGS", "-C target-cpu=native")

        assert _run_matrix_pass("fm", list(_HACK_CMD), "unnamed", "warn") is True

        assert announced == [
            "feature_matrix: --features a on fm-probe builds with warnings: "
            "function `helper` is never used (src/lib.rs:4:4)",
            "feature_matrix: --features c on fm-probe builds with warnings: "
            "function `other` is never used (src/lib.rs:9:4)",
        ]
        assert calls[0]["cmd"] == _HACK_CMD
        # run_cmd lays these over the process env, so RUSTFLAGS reaches cargo.
        assert calls[0]["env"] == {"CARGO_TERM_COLOR": "never"}
        assert calls[0]["capture"] is True
        assert calls[0]["merge_stderr"] is True

    @pytest.mark.parametrize(
        ("mode", "returncode", "output"),
        [("warn", 0, _HACK_WARNINGS_COLOUR), ("blocking", 101, _HACK_DENIED_COLOUR)],
    )
    def test_coloured_output_still_names_each_set(
        self, monkeypatch: pytest.MonkeyPatch, mode: str, returncode: int, output: str
    ) -> None:
        _fake_cargo(monkeypatch, returncode, output)
        reported: list[str] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.announce",
            lambda msg, title: reported.append(msg),
        )
        monkeypatch.setattr("hyperi_ci.languages.rust.quality.error", reported.append)
        monkeypatch.setattr("hyperi_ci.languages.rust.quality.info", lambda msg: None)

        _run_matrix_pass("fm", list(_HACK_CMD), "unnamed", mode)

        named = [line for line in reported if "--features a on fm-probe" in line]
        assert len(named) == 1
        assert "function `helper` is never used (src/lib.rs:4:4)" in named[0]

    def test_blocking_denies_merges_rustflags_and_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _fake_cargo(monkeypatch, 101, _HACK_DENIED)
        errors: list[str] = []
        monkeypatch.setattr("hyperi_ci.languages.rust.quality.error", errors.append)
        monkeypatch.setattr("hyperi_ci.languages.rust.quality.info", lambda msg: None)
        monkeypatch.setenv("RUSTFLAGS", "-C target-cpu=native")
        monkeypatch.delenv("CARGO_ENCODED_RUSTFLAGS", raising=False)

        assert _run_matrix_pass("fm", list(_HACK_CMD), "unnamed", "blocking") is False

        assert calls[0]["cmd"] == ["cargo", "hack", "--keep-going", *_HACK_CMD[2:]]
        assert calls[0]["env"]["RUSTFLAGS"] == "-C target-cpu=native -D warnings"
        assert errors == [
            "  fm: failed",
            "  fm: --features a on fm-probe: "
            "function `helper` is never used (src/lib.rs:4:4)",
            "  fm: --features c on fm-probe: "
            "function `other` is never used (src/lib.rs:9:4)",
        ]

    def test_blocking_without_env_flags_uses_the_config_entry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _fake_cargo(monkeypatch, 0, "")
        monkeypatch.delenv("RUSTFLAGS", raising=False)
        monkeypatch.delenv("CARGO_ENCODED_RUSTFLAGS", raising=False)
        cmd = ["cargo", "check", "--no-default-features", "--lib"]

        assert _run_matrix_pass("fm", cmd, "--no-default-features", "blocking")

        assert calls[0]["cmd"] == [
            "cargo",
            "check",
            "--config",
            _DENY,
            "--no-default-features",
            "--lib",
        ]
        assert "RUSTFLAGS" not in calls[0]["env"]

    def test_blocking_clippy_puts_the_config_before_the_lint_args(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """--config is a cargo flag, so it must land before clippy's `--`."""
        calls = _fake_cargo(monkeypatch, 0, "")
        monkeypatch.delenv("RUSTFLAGS", raising=False)
        monkeypatch.delenv("CARGO_ENCODED_RUSTFLAGS", raising=False)
        cmd = ["cargo", "clippy", "--lib", "--", "-Aclippy::unused_self"]

        assert _run_matrix_pass("fm", cmd, "--no-default-features", "blocking")

        assert calls[0]["cmd"] == [
            "cargo",
            "clippy",
            "--config",
            _DENY,
            "--lib",
            "--",
            "-Aclippy::unused_self",
        ]

    def test_a_compile_error_fails_in_warn_mode(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_cargo(monkeypatch, 101, _HACK_DENIED)

        assert _run_matrix_pass("fm", list(_HACK_CMD), "unnamed", "warn") is False

    def test_disabled_runs_exactly_what_it_did_before(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _fake_cargo(monkeypatch, 0, _HACK_WARNINGS_GHA)
        ran: list[tuple[list[str], str]] = []
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.run_gate_tool",
            lambda name, cmd, mode, **_kw: ran.append((cmd, mode)) or True,
        )
        monkeypatch.setenv("RUSTFLAGS", "-C target-cpu=native")

        assert _run_matrix_pass("fm", list(_HACK_CMD), "unnamed", "disabled")

        assert ran == [(_HACK_CMD, "blocking")]
        assert calls == []


@pytest.mark.usefixtures("_force_lib_target")
class TestFeatureMatrixWarningsMode:
    """``quality.rust.feature_matrix.warnings`` resolves like every quality mode."""

    @staticmethod
    def _modes(monkeypatch: pytest.MonkeyPatch, fm: dict[str, Any] | None) -> set:
        modes: set[str] = set()
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality.shutil.which", lambda n: f"/usr/bin/{n}"
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._package_lib_map", lambda *a, **kw: {}
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.rust.quality._run_matrix_pass",
            lambda name, cmd, label, mode: modes.add(mode) or True,
        )
        assert _run_feature_matrix(_make_config(fm)) is True
        return modes

    def test_unset_is_warn(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert self._modes(monkeypatch, None) == {"warn"}

    @pytest.mark.parametrize("mode", ["blocking", "warn", "disabled"])
    def test_configured_mode_is_used(
        self, monkeypatch: pytest.MonkeyPatch, mode: str
    ) -> None:
        assert self._modes(monkeypatch, {"warnings": mode}) == {mode}

    def test_strict_upgrades_warn_to_blocking(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("HYPERCI_QUALITY_STRICT", "1")
        assert self._modes(monkeypatch, None) == {"blocking"}

    def test_strict_leaves_disabled_alone(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("HYPERCI_QUALITY_STRICT", "1")
        assert self._modes(monkeypatch, {"warnings": "disabled"}) == {"disabled"}

    def test_a_typo_falls_back_to_warn(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert self._modes(monkeypatch, {"warnings": "block"}) == {"warn"}


class TestAdvisoryDbUnreachable:
    """cargo audit that cannot load its advisory DB retries, then honours the mode."""

    _DB_ERROR = subprocess.CompletedProcess(
        ["cargo", "audit"], 1, "", "error: error loading advisory database: timeout"
    )
    _CLEAN = subprocess.CompletedProcess(["cargo", "audit"], 0, "", "")

    def _run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        results: list[subprocess.CompletedProcess[str]],
        mode: str,
    ) -> tuple[bool, int]:
        from hyperi_ci.languages import quality_common
        from hyperi_ci.languages.rust import quality

        calls = iter(results)
        ran: list[int] = []

        def fake_run(*_a: object, **_k: object) -> subprocess.CompletedProcess[str]:
            ran.append(1)
            return next(calls)

        monkeypatch.setattr(quality_common, "run_cmd", fake_run)
        monkeypatch.setattr(quality_common.shutil, "which", lambda _c: "/usr/bin/cargo")
        monkeypatch.setattr(quality_common.time, "sleep", lambda _s: None)
        ok = quality_common.run_gate_tool(
            "cargo audit",
            ["cargo", "audit"],
            mode,
            retry_unreachable=quality._advisory_db_unreachable,
        )
        return ok, len(ran)

    @pytest.mark.parametrize(("mode", "passes"), [("blocking", False), ("warn", True)])
    def test_never_reachable_follows_the_mode(
        self, monkeypatch: pytest.MonkeyPatch, mode: str, passes: bool
    ) -> None:
        from hyperi_ci.common import URL_ATTEMPTS

        ok, runs = self._run(monkeypatch, [self._DB_ERROR] * URL_ATTEMPTS, mode)
        assert ok is passes
        assert runs == URL_ATTEMPTS

    def test_a_retry_that_reaches_the_db_passes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ok, runs = self._run(monkeypatch, [self._DB_ERROR, self._CLEAN], "blocking")
        assert ok is True
        assert runs == 2

    @pytest.mark.parametrize(
        "stderr",
        [
            "Error: failed to fetch advisory database "
            "https://github.com/RustSec/advisory-db with cli\n\n"
            "Caused by:\n    failed to fetch latest changes\n",
            "Error: failed to load advisory database\n\n"
            "Caused by:\n    I/O error: unexpected end of file\n",
        ],
        ids=["fetch", "load"],
    )
    def test_cargo_deny_db_errors_are_unreachable(self, stderr: str) -> None:
        from hyperi_ci.languages.rust import quality

        result = subprocess.CompletedProcess(["cargo", "deny"], 1, "", stderr)
        assert quality._advisory_db_unreachable(result) is True

    def test_a_cargo_deny_finding_is_not_unreachable(self) -> None:
        from hyperi_ci.languages.rust import quality

        stderr = "error[vulnerability]: Use-after-free in foo\nadvisories FAILED\n"
        result = subprocess.CompletedProcess(["cargo", "deny"], 1, "", stderr)
        assert quality._advisory_db_unreachable(result) is False


_QUALITY = "hyperi_ci.languages.rust.quality"
_TESTS_HACK = [
    "cargo",
    "hack",
    "--keep-going",
    "--each-feature",
    "check",
    "--tests",
]


def _tests_config(mode: object = None, fm: dict[str, Any] | None = None) -> CIConfig:
    rust: dict[str, Any] = {}
    if mode is not None:
        rust["feature_matrix_tests"] = mode
    if fm is not None:
        rust["feature_matrix"] = fm
    return CIConfig(_raw={"quality": {"rust": rust}})


class _GateCalls:
    """Records every command the tests pass hands to ``run_gate_tool``."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str], str]] = []

    def run(self, name: str, cmd: list[str], mode: str, **_kw: Any) -> bool:
        self.calls.append((name, cmd, mode))
        return True


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> _GateCalls:
    rec = _GateCalls()
    monkeypatch.setattr(f"{_QUALITY}.run_gate_tool", rec.run)
    monkeypatch.setattr(f"{_QUALITY}._package_lib_map", lambda *_a: {})
    monkeypatch.setattr(f"{_QUALITY}._has_lib_target", lambda *_a: True)
    return rec


class TestFeatureMatrixTestsPass:
    """``cargo hack --each-feature check --tests`` under its own mode key."""

    @pytest.mark.parametrize(
        ("fm", "workspace", "lib_map", "expected"),
        [
            pytest.param(None, False, {}, [[]], id="default"),
            pytest.param(None, True, {}, [["--workspace"]], id="root-workspace"),
            pytest.param(
                {"extra_args": ["-p", "one"]},
                True,
                {},
                [[]],
                id="repo-scope-is-not-widened",
            ),
            pytest.param(
                None,
                True,
                {"lib": True, "tool": False},
                [["-p", "lib"], ["-p", "tool"]],
                id="mixed-workspace-scopes-each-member",
            ),
        ],
    )
    def test_command_per_scope(
        self,
        monkeypatch: pytest.MonkeyPatch,
        gate: _GateCalls,
        fm: dict[str, Any] | None,
        workspace: bool,
        lib_map: dict[str, bool],
        expected: list[list[str]],
    ) -> None:
        monkeypatch.setattr(f"{_QUALITY}._package_lib_map", lambda *_a: lib_map)
        tail = list(fm["extra_args"]) if fm else []

        assert _run_feature_matrix_tests(_tests_config(fm=fm), workspace=workspace)
        assert [cmd for _n, cmd, _m in gate.calls] == [
            [*_TESTS_HACK, *scope, *tail] for scope in expected
        ]
        assert {name for name, _c, _m in gate.calls} == {"feature_matrix (tests)"}

    def test_exclude_mutex_and_extra_args_reach_cargo_hack(
        self, gate: _GateCalls
    ) -> None:
        fm = {
            "exclude": ["internal"],
            "mutually_exclusive": [["native-tls", "rustls"]],
            "extra_args": ["--verbose"],
        }

        assert _run_feature_matrix_tests(_tests_config(fm=fm))

        assert gate.calls[0][1] == [
            *_TESTS_HACK,
            "--exclude-features",
            "internal",
            "--mutually-exclusive-features",
            "native-tls,rustls",
            "--verbose",
        ]

    @pytest.mark.parametrize(
        ("configured", "strict", "expected"),
        [
            pytest.param(None, False, "warn", id="unset-ships-warn"),
            pytest.param("warn", False, "warn", id="warn"),
            pytest.param("blocking", False, "blocking", id="blocking"),
            pytest.param({"mode": "warn", "reason": "x"}, False, "warn", id="mapping"),
            pytest.param("warn", True, "blocking", id="strict-upgrades-warn"),
            pytest.param("disabled", False, None, id="disabled-runs-nothing"),
        ],
    )
    def test_mode_resolves_like_every_quality_key(
        self,
        monkeypatch: pytest.MonkeyPatch,
        gate: _GateCalls,
        configured: object,
        strict: bool,
        expected: str | None,
    ) -> None:
        if strict:
            monkeypatch.setenv("HYPERCI_QUALITY_STRICT", "1")

        assert _run_feature_matrix_tests(_tests_config(configured)) is True

        assert [mode for _n, _c, mode in gate.calls] == ([expected] if expected else [])

    def test_the_matrix_opt_out_skips_the_pass(self, gate: _GateCalls) -> None:
        fm = {"enabled": False, "reason": "tracked in #42"}

        assert _run_feature_matrix_tests(_tests_config("blocking", fm)) is True

        assert gate.calls == []

    def test_the_shipped_default_is_warn(self) -> None:
        from hyperi_ci.config import packaged_default

        assert packaged_default("quality.rust.feature_matrix_tests", None) == "warn"

    @pytest.mark.parametrize(("mode", "passes"), [("warn", True), ("blocking", False)])
    def test_a_failing_set_fails_only_under_blocking(
        self, monkeypatch: pytest.MonkeyPatch, mode: str, passes: bool
    ) -> None:
        monkeypatch.setattr(f"{_QUALITY}._package_lib_map", lambda *_a: {})
        monkeypatch.setattr(f"{_QUALITY}._has_lib_target", lambda *_a: True)
        monkeypatch.setattr(
            "hyperi_ci.languages.quality_common.shutil.which",
            lambda n: f"/usr/bin/{n}",
        )
        monkeypatch.setattr(
            "hyperi_ci.languages.quality_common.run_cmd",
            lambda cmd, **_kw: subprocess.CompletedProcess(
                cmd, 101, stdout="", stderr="error[E0432]: unresolved import\n"
            ),
        )

        assert _run_feature_matrix_tests(_tests_config(mode)) is passes

    @pytest.mark.parametrize(("mode", "passes"), [("warn", True), ("blocking", False)])
    def test_an_uninstallable_cargo_hack_follows_the_mode(
        self, monkeypatch: pytest.MonkeyPatch, gate: _GateCalls, mode: str, passes: bool
    ) -> None:
        monkeypatch.setattr(f"{_QUALITY}._ensure_cargo_hack", lambda: False)

        assert _run_feature_matrix_tests(_tests_config(mode)) is passes

        assert gate.calls == []


_PACKAGE = ["cargo", "package", "--allow-dirty", "--no-verify"]


class _Cargo:
    """Answers ``cargo metadata`` for the release helpers and ``cargo package`` for the gate."""

    def __init__(
        self,
        *,
        bins: tuple[str, ...] = (),
        members: int = 1,
        metadata_rc: int = 0,
        package_rc: int = 0,
    ) -> None:
        self.bins = bins
        self.members = members
        self.metadata_rc = metadata_rc
        self.package_rc = package_rc
        self.packaged: list[list[str]] = []

    def metadata(self, cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess:
        if self.metadata_rc:
            return subprocess.CompletedProcess(
                cmd,
                self.metadata_rc,
                stdout="",
                stderr="error: failed to parse manifest",
            )
        bins = [{"name": b, "kind": ["bin"]} for b in self.bins]
        packages = [
            {
                "name": f"c{i}",
                "version": "1.0.0",
                "targets": [
                    {"name": f"c{i}", "kind": ["lib"]},
                    *(bins if i == 0 else []),
                ],
            }
            for i in range(self.members)
        ]
        return subprocess.CompletedProcess(
            cmd, 0, stdout=json.dumps({"packages": packages}), stderr=""
        )

    def package(self, cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess:
        self.packaged.append(cmd)
        return subprocess.CompletedProcess(
            cmd,
            self.package_rc,
            stdout="",
            stderr="error: no matching package named `c-formats` found",
        )


class TestPackageCheck:
    """Prepare release's ``cargo package``, run in Quality."""

    @pytest.mark.parametrize(
        ("raw", "cargo", "passes", "packaged"),
        [
            pytest.param({}, _Cargo(), True, [_PACKAGE], id="one-crate"),
            pytest.param(
                {},
                _Cargo(members=2),
                True,
                [[*_PACKAGE, "--workspace"]],
                id="workspace",
            ),
            pytest.param(
                {}, _Cargo(package_rc=101), False, [_PACKAGE], id="unpackageable-blocks"
            ),
            pytest.param(
                {"quality": {"rust": {"package": "warn"}}},
                _Cargo(package_rc=101),
                True,
                [_PACKAGE],
                id="unpackageable-warns",
            ),
            pytest.param({}, _Cargo(bins=("app",)), True, [], id="binary-app-skips"),
            pytest.param(
                {"release": {"enabled": False}},
                _Cargo(),
                True,
                [],
                id="release-off-skips",
            ),
            pytest.param(
                {"release": {"destinations": {"cargo": False}}},
                _Cargo(),
                True,
                [],
                id="no-cargo-destination-skips",
            ),
            pytest.param(
                {"quality": {"rust": {"package": "disabled"}}},
                _Cargo(),
                True,
                [],
                id="disabled",
            ),
            pytest.param(
                {}, _Cargo(metadata_rc=101), False, [], id="metadata-failure-blocks"
            ),
            pytest.param(
                {"quality": {"rust": {"package": "warn"}}},
                _Cargo(metadata_rc=101),
                True,
                [],
                id="metadata-failure-warns",
            ),
        ],
    )
    def test_the_gate(
        self,
        monkeypatch: pytest.MonkeyPatch,
        raw: dict[str, Any],
        cargo: _Cargo,
        passes: bool,
        packaged: list[list[str]],
    ) -> None:
        monkeypatch.setattr("hyperi_ci.languages.rust.release.run_cmd", cargo.metadata)
        monkeypatch.setattr("hyperi_ci.languages.quality_common.run_cmd", cargo.package)
        monkeypatch.setattr(
            "hyperi_ci.languages.quality_common.shutil.which", lambda n: f"/usr/bin/{n}"
        )

        assert run_package_check(CIConfig(_raw=raw)) is passes
        assert cargo.packaged == packaged

    def test_the_shipped_default_is_blocking(self) -> None:
        from hyperi_ci.config import packaged_default

        assert packaged_default("quality.rust.package", None) == "blocking"
