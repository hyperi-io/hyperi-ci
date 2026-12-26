# Project:   HyperI CI
# File:      tests/unit/test_rust_workspace.py
# Purpose:   Rust test and lint commands cover every root-package workspace member
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import tomllib
from pathlib import Path
from typing import Any

import pytest

from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import quality as rust_quality
from hyperi_ci.languages.rust import release as rust_release
from hyperi_ci.languages.rust import test as rust_test
from hyperi_ci.languages.rust._manifest import (
    feature_resolver,
    is_root_package_workspace,
)
from hyperi_ci.languages.rust.build import stamp_manifest
from hyperi_ci.languages.rust.release import (
    crates_io_packages,
    workspace_publish_args,
)
from hyperi_ci.languages.rust.test import _build_test_cmd, _run_coverage
from hyperi_ci.languages.tiering import SuiteTier

MODULE = "hyperi_ci.languages.rust.test"
QUALITY = "hyperi_ci.languages.rust.quality"

ROOT_PACKAGE_WORKSPACE = """\
[package]
name = "root"
version = "0.1.0"
edition = "2024"

[workspace]
members = ["member"]
"""

VIRTUAL_WORKSPACE = """\
[workspace]
members = ["a", "b"]
resolver = "3"
"""

SINGLE_CRATE = """\
[package]
name = "solo"
version = "0.1.0"
edition = "2024"
"""

DEFAULT_MEMBERS = ROOT_PACKAGE_WORKSPACE + 'default-members = [".", "member"]\n'

# Every shape where a bare cargo command already covers what the repo means.
UNCHANGED_SHAPES = [
    pytest.param(VIRTUAL_WORKSPACE, id="virtual"),
    pytest.param(SINGLE_CRATE, id="single-crate"),
    pytest.param(DEFAULT_MEMBERS, id="default-members"),
]

LLVM_COV_PREFIX = ["cargo", "llvm-cov", "nextest", "--lcov", "--output-path"]
TARPAULIN_PREFIX = [
    "cargo",
    "tarpaulin",
    "--out",
    "Lcov",
    "--out",
    "Html",
    "--output-dir",
    "test-results",
]


def _write_manifest(root: Path, text: str) -> None:
    (root / "Cargo.toml").write_text(text, encoding="utf-8", newline="\n")


class TestDetection:
    """Only a root `[package]` beside `[workspace]` narrows cargo's default."""

    def test_root_package_workspace(self, tmp_path: Path) -> None:
        _write_manifest(tmp_path, ROOT_PACKAGE_WORKSPACE)
        assert is_root_package_workspace(tmp_path) is True

    def test_virtual_workspace(self, tmp_path: Path) -> None:
        _write_manifest(tmp_path, VIRTUAL_WORKSPACE)
        assert is_root_package_workspace(tmp_path) is False

    def test_single_crate(self, tmp_path: Path) -> None:
        _write_manifest(tmp_path, SINGLE_CRATE)
        assert is_root_package_workspace(tmp_path) is False

    def test_default_members_is_the_repos_own_choice(self, tmp_path: Path) -> None:
        """`--workspace` would override `default-members`, so it is left alone."""
        _write_manifest(tmp_path, DEFAULT_MEMBERS)
        assert is_root_package_workspace(tmp_path) is False

    def test_no_manifest(self, tmp_path: Path) -> None:
        assert is_root_package_workspace(tmp_path) is False

    def test_malformed_manifest_leaves_the_argv_alone(self, tmp_path: Path) -> None:
        """cargo reports a broken manifest itself, on the unchanged command."""
        _write_manifest(tmp_path, "[package\nname = ")
        assert is_root_package_workspace(tmp_path) is False

    def test_undecodable_bytes_do_not_raise(self, tmp_path: Path) -> None:
        """A stray non-UTF-8 byte in a comment must not take the stage down."""
        raw = b"# caf\xe9\n" + ROOT_PACKAGE_WORKSPACE.encode("utf-8")
        (tmp_path / "Cargo.toml").write_bytes(raw)
        assert is_root_package_workspace(tmp_path) is True


class TestFeatureResolver:
    """The resolver cargo picks, read from the root manifest as cargo reads it."""

    @pytest.mark.parametrize(
        ("manifest", "expected"),
        [
            pytest.param(SINGLE_CRATE, 3, id="edition-2024"),
            pytest.param('[package]\nedition = "2021"\n', 2, id="edition-2021"),
            pytest.param('[package]\nedition = "2018"\n', 1, id="edition-2018"),
            pytest.param('[package]\nname = "x"\n', 1, id="no-edition-is-2015"),
            pytest.param('[package]\nedition = "2027"\n', 3, id="later-edition"),
            pytest.param(VIRTUAL_WORKSPACE, 3, id="virtual-resolver-3"),
            pytest.param('[workspace]\nmembers = ["a"]\n', 1, id="virtual-no-resolver"),
            pytest.param(
                '[package]\nedition = "2018"\nresolver = "2"\n',
                2,
                id="package-resolver-beats-edition",
            ),
            pytest.param(
                ROOT_PACKAGE_WORKSPACE + 'resolver = "1"\n',
                1,
                id="workspace-resolver-beats-edition",
            ),
            pytest.param(
                "[package]\nedition.workspace = true\n\n"
                '[workspace]\n\n[workspace.package]\nedition = "2021"\n',
                2,
                id="inherited-edition",
            ),
        ],
    )
    def test_resolver(self, tmp_path: Path, manifest: str, expected: int) -> None:
        _write_manifest(tmp_path, manifest)
        assert feature_resolver(tmp_path) == expected

    @pytest.mark.parametrize(
        "manifest",
        [
            pytest.param("[package\nname = ", id="malformed"),
            pytest.param('[workspace]\nresolver = "two"\n', id="resolver-not-a-number"),
            pytest.param('[package]\nedition = "next"\n', id="edition-not-a-number"),
            pytest.param('name = "x"\n', id="neither-package-nor-workspace"),
        ],
    )
    def test_unreadable_answers_none(self, tmp_path: Path, manifest: str) -> None:
        _write_manifest(tmp_path, manifest)
        assert feature_resolver(tmp_path) is None

    def test_no_manifest_answers_none(self, tmp_path: Path) -> None:
        assert feature_resolver(tmp_path) is None


class TestCommandTakesWorkspace:
    @pytest.mark.parametrize(
        ("runner", "prefix"),
        [("nextest", ["cargo", "nextest", "run"]), ("cargo", ["cargo", "test"])],
    )
    def test_core(self, runner: str, prefix: list[str]) -> None:
        cmd = _build_test_cmd("all", runner=runner, workspace=True)
        assert cmd == [*prefix, "--workspace", "--all-features"]

    def test_full_nextest(self) -> None:
        cmd = _build_test_cmd(
            "all", runner="nextest", test_tier=SuiteTier.FULL, workspace=True
        )
        assert cmd == [
            "cargo",
            "nextest",
            "run",
            "--workspace",
            "--all-features",
            "--run-ignored",
            "all",
            "--ignore-default-filter",
        ]

    def test_full_cargo_keeps_workspace_before_the_separator(self) -> None:
        cmd = _build_test_cmd(
            "all", runner="cargo", test_tier=SuiteTier.FULL, workspace=True
        )
        assert cmd == [
            "cargo",
            "test",
            "--workspace",
            "--all-features",
            "--",
            "--include-ignored",
        ]

    def test_rust_tier_subset(self) -> None:
        cmd = _build_test_cmd(
            "default", rust_tier="unit", runner="nextest", workspace=True
        )
        assert cmd == ["cargo", "nextest", "run", "--workspace", "--lib"]

    @pytest.mark.parametrize("runner", ["nextest", "cargo"])
    def test_default_is_unchanged(self, runner: str) -> None:
        assert "--workspace" not in _build_test_cmd("all", runner=runner)


class _Streams:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    def stream(self, cmd: list[str], **_kw: Any) -> Any:
        self.commands.append(cmd)
        return 0, ""


@pytest.fixture
def streams(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> _Streams:
    monkeypatch.chdir(tmp_path)
    rec = _Streams()
    monkeypatch.setattr(f"{MODULE}.stream_cmd", rec.stream)
    monkeypatch.setattr(f"{MODULE}.announce_tier", lambda *_a: None)
    monkeypatch.setattr(
        f"{MODULE}.run_cmd",
        lambda *_a, **_k: type("Result", (), {"returncode": 0})(),
    )
    monkeypatch.setattr(f"{MODULE}._has_doctests", lambda: False)
    return rec


def _only_tool(monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    monkeypatch.setattr(
        f"{MODULE}.shutil.which", lambda name: "/usr/bin/x" if name == tool else None
    )


class TestCoverageTakesWorkspace:
    def test_llvm_cov_nextest(
        self, monkeypatch: pytest.MonkeyPatch, streams: _Streams
    ) -> None:
        _only_tool(monkeypatch, "cargo-llvm-cov")
        _run_coverage("all", runner="nextest", workspace=True)
        assert streams.commands == [
            [
                *LLVM_COV_PREFIX,
                "test-results/lcov.info",
                "--workspace",
                "--all-features",
            ]
        ]

    def test_llvm_cov_on_libtest_full(
        self, monkeypatch: pytest.MonkeyPatch, streams: _Streams
    ) -> None:
        _only_tool(monkeypatch, "cargo-llvm-cov")
        _run_coverage("all", runner="cargo", test_tier=SuiteTier.FULL, workspace=True)
        assert streams.commands[0][-4:] == [
            "--workspace",
            "--all-features",
            "--",
            "--include-ignored",
        ]

    def test_tarpaulin(
        self, monkeypatch: pytest.MonkeyPatch, streams: _Streams
    ) -> None:
        _only_tool(monkeypatch, "cargo-tarpaulin")
        _run_coverage("all", runner="cargo", workspace=True)
        assert streams.commands == [
            [*TARPAULIN_PREFIX, "--workspace", "--all-features"]
        ]


# Every command the handler can build, per runner and coverage tool, with the
# manifest deciding whether `--workspace` goes in.
_PATHS = [
    pytest.param("cargo-nextest", False, ["cargo", "nextest", "run"], id="nextest"),
    pytest.param("nothing", False, ["cargo", "test"], id="cargo-test"),
    pytest.param("cargo-llvm-cov", True, LLVM_COV_PREFIX, id="llvm-cov"),
    pytest.param("cargo-tarpaulin", True, TARPAULIN_PREFIX, id="tarpaulin"),
]


class TestRunReadsTheManifest:
    @staticmethod
    def _run(
        monkeypatch: pytest.MonkeyPatch, tool: str, coverage: bool, tier: str
    ) -> int:
        _only_tool(monkeypatch, tool)
        monkeypatch.setattr(f"{MODULE}._has_nextest", lambda: tool != "nothing")
        config = CIConfig(_raw={"test": {"coverage": coverage}})
        return rust_test.run(config, extra_env={"TEST_TIER": tier})

    @pytest.mark.parametrize("tier", ["core", "full"])
    @pytest.mark.parametrize(("tool", "coverage", "prefix"), _PATHS)
    def test_root_package_workspace_tests_every_member(
        self,
        monkeypatch: pytest.MonkeyPatch,
        streams: _Streams,
        tool: str,
        coverage: bool,
        prefix: list[str],
        tier: str,
    ) -> None:
        _write_manifest(Path.cwd(), ROOT_PACKAGE_WORKSPACE)
        assert self._run(monkeypatch, tool, coverage, tier) == 0
        assert len(streams.commands) == 1
        cmd = streams.commands[0]
        assert cmd[: len(prefix)] == prefix
        assert cmd.count("--workspace") == 1
        assert cmd.index("--workspace") < cmd.index("--all-features")

    @pytest.mark.parametrize("manifest", UNCHANGED_SHAPES)
    @pytest.mark.parametrize(("tool", "coverage", "prefix"), _PATHS)
    def test_other_shapes_keep_the_default(
        self,
        monkeypatch: pytest.MonkeyPatch,
        streams: _Streams,
        tool: str,
        coverage: bool,
        prefix: list[str],
        manifest: str,
    ) -> None:
        _write_manifest(Path.cwd(), manifest)
        assert self._run(monkeypatch, tool, coverage, "core") == 0
        assert streams.commands[0][: len(prefix)] == prefix
        assert "--workspace" not in streams.commands[0]


CLIPPY_DENY = ["--", "-D", "warnings", "-D", "clippy::dbg_macro"]


class _Tools:
    """Records every command the quality stage hands to a tool."""

    def __init__(self) -> None:
        self.commands: dict[str, list[str]] = {}
        self.modes: dict[str, str] = {}

    def run_tool(self, tool_name: str, cmd: list[str], mode: str, **_kw: Any) -> bool:
        self.commands[tool_name] = cmd
        self.modes[tool_name] = mode
        return True

    def matrix_pass(
        self, tool_name: str, cmd: list[str], _first_label: str, mode: str
    ) -> bool:
        return self.run_tool(tool_name, cmd, mode)

    def doc(self, cmd: list[str], **_kw: Any) -> Any:
        self.commands["cargo doc"] = cmd
        return type("Result", (), {"stdout": "", "stderr": "", "returncode": 0})()


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> _Tools:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "deny.toml").write_text("", encoding="utf-8")
    rec = _Tools()
    monkeypatch.setattr(f"{QUALITY}.run_gate_tool", rec.run_tool)
    monkeypatch.setattr(f"{QUALITY}._run_matrix_pass", rec.matrix_pass)
    monkeypatch.setattr(f"{QUALITY}.run_cmd", rec.doc)
    monkeypatch.setattr(f"{QUALITY}.shutil.which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(f"{QUALITY}._ensure_cargo_hack", lambda: True)
    monkeypatch.setattr(f"{QUALITY}._has_lib_target", lambda *_a: True)
    monkeypatch.setattr(f"{QUALITY}._has_example_target", lambda *_a: False)
    monkeypatch.setattr(f"{QUALITY}._package_lib_map", lambda *_a: {})
    monkeypatch.setattr(f"{QUALITY}.osv_scanner.run", lambda *_a, **_k: True)
    monkeypatch.setattr(f"{QUALITY}.cargo_flags.run", lambda *_a: 0)
    return rec


def _quality_config(**feature_matrix: Any) -> CIConfig:
    # cargo package reads real cargo metadata, which the stub manifests can't give.
    rust = {"feature_matrix": feature_matrix, "package": "disabled"}
    return CIConfig(_raw={"quality": {"rust": rust}})


class TestLintReadsTheManifest:
    """clippy, cargo deny, the feature matrix and rustdoc are package-scoped."""

    def test_root_package_workspace_is_linted_whole(self, tools: _Tools) -> None:
        _write_manifest(Path.cwd(), ROOT_PACKAGE_WORKSPACE)
        assert rust_quality.run(_quality_config()) == 0
        cmds = tools.commands
        assert cmds["clippy src (all)"] == [
            "cargo",
            "clippy",
            "--workspace",
            "--lib",
            "--bins",
            "--all-features",
            *CLIPPY_DENY,
        ]
        assert cmds["clippy tests (all)"][:6] == [
            "cargo",
            "clippy",
            "--workspace",
            "--tests",
            "--benches",
            "--all-features",
        ]
        assert cmds["cargo deny"] == ["cargo", "deny", "--workspace", "check"]
        assert cmds["feature_matrix (no-default-features)"] == [
            "cargo",
            "clippy",
            "--no-default-features",
            "--workspace",
            "--lib",
            "--",
            "--cap-lints",
            "warn",
        ]
        assert cmds["feature_matrix (each-feature)"] == [
            "cargo",
            "hack",
            "--each-feature",
            "clippy",
            "--workspace",
            "--lib",
            "--",
            "--cap-lints",
            "warn",
        ]
        assert cmds["feature_matrix (tests)"] == [
            "cargo",
            "hack",
            "--keep-going",
            "--each-feature",
            "check",
            "--tests",
            "--workspace",
        ]
        assert cmds["cargo doc"][:3] == ["cargo", "doc", "--workspace"]

    def test_fmt_and_audit_are_already_workspace_wide(self, tools: _Tools) -> None:
        _write_manifest(Path.cwd(), ROOT_PACKAGE_WORKSPACE)
        rust_quality.run(_quality_config())
        assert tools.commands["cargo fmt"] == ["cargo", "fmt", "--check"]
        assert tools.commands["cargo audit"] == ["cargo", "audit"]

    @pytest.mark.parametrize("manifest", UNCHANGED_SHAPES)
    def test_other_shapes_keep_the_default(self, tools: _Tools, manifest: str) -> None:
        _write_manifest(Path.cwd(), manifest)
        assert rust_quality.run(_quality_config()) == 0
        assert all("--workspace" not in cmd for cmd in tools.commands.values())
        assert tools.commands["clippy src (all)"] == [
            "cargo",
            "clippy",
            "--lib",
            "--bins",
            "--all-features",
            *CLIPPY_DENY,
        ]
        assert tools.commands["cargo deny"] == ["cargo", "deny", "check"]


class TestClippyExamples:
    """Examples get the test relaxations, at a mode never above clippy's."""

    @pytest.mark.parametrize(
        ("has_examples", "rust", "expected"),
        [
            pytest.param(True, {}, "warn", id="default-warn"),
            pytest.param(
                True, {"clippy_examples": "blocking"}, "blocking", id="opted-blocking"
            ),
            pytest.param(
                True,
                {"clippy": "warn", "clippy_examples": "blocking"},
                "warn",
                id="capped-at-clippy",
            ),
            pytest.param(True, {"clippy": "disabled"}, None, id="clippy-off"),
            pytest.param(True, {"clippy_examples": "disabled"}, None, id="off"),
            pytest.param(False, {}, None, id="no-examples"),
        ],
    )
    def test_examples_pass(
        self,
        tools: _Tools,
        monkeypatch: pytest.MonkeyPatch,
        has_examples: bool,
        rust: dict[str, str],
        expected: str | None,
    ) -> None:
        monkeypatch.setattr(f"{QUALITY}._has_example_target", lambda *_a: has_examples)
        _write_manifest(Path.cwd(), ROOT_PACKAGE_WORKSPACE)
        config = CIConfig(_raw={"quality": {"rust": {"package": "disabled", **rust}}})
        rust_quality.run_clippy(config)
        assert tools.modes.get("clippy examples (all)") == expected
        if expected:
            cmd = tools.commands["clippy examples (all)"]
            assert cmd[:5] == [
                "cargo",
                "clippy",
                "--workspace",
                "--examples",
                "--all-features",
            ]
            assert "-Aclippy::unwrap_used" in cmd

    def test_a_crate_with_an_examples_dir_has_examples_without_metadata(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(f"{QUALITY}.cargo_metadata", lambda *_a: None)
        (tmp_path / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
        assert not rust_quality._has_example_target(tmp_path)
        (tmp_path / "examples").mkdir()
        assert rust_quality._has_example_target(tmp_path)

    @pytest.mark.parametrize(
        ("kinds", "expected"),
        [
            pytest.param([["lib"], ["example"]], True, id="example"),
            pytest.param([["lib"], ["bin"], ["bench"]], False, id="none"),
        ],
    )
    def test_example_targets_come_from_metadata(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        kinds: list[list[str]],
        expected: bool,
    ) -> None:
        targets = [{"kind": k} for k in kinds]
        metadata = {"packages": [{"name": "a", "targets": targets}]}
        monkeypatch.setattr(f"{QUALITY}.cargo_metadata", lambda *_a: metadata)
        (tmp_path / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
        assert rust_quality._has_example_target(tmp_path) is expected


_BENCH = {
    "version": 1,
    "sources": [
        {
            "kind": "gungraun",
            "package": "app",
            "target": "instr",
            "features": ["bench-internals", "transport-kafka"],
        },
        {"kind": "command", "name": "vs", "build": ["true"], "run": ["true"]},
    ],
}


class TestClippyBenchFeatures:
    @pytest.mark.parametrize(
        ("linux", "bench", "features", "expected"),
        [
            pytest.param(
                True,
                _BENCH,
                "bench-internals",
                [
                    "--features",
                    "bench-internals",
                    "--features",
                    "app/bench-internals,app/transport-kafka",
                ],
                id="linux-adds-the-bench-features",
            ),
            pytest.param(True, _BENCH, "all", ["--all-features"], id="all-covers-them"),
            pytest.param(
                False,
                _BENCH,
                "bench-internals",
                ["--features", "bench-internals"],
                id="off-linux",
            ),
            pytest.param(
                True,
                None,
                "bench-internals",
                ["--features", "bench-internals"],
                id="no-bench-block",
            ),
            pytest.param(
                True,
                {"version": 9},
                "bench-internals",
                ["--features", "bench-internals"],
                id="invalid-block",
            ),
        ],
    )
    def test_the_tests_pass_adds_the_bench_features_on_linux(
        self,
        tools: _Tools,
        monkeypatch: pytest.MonkeyPatch,
        linux: bool,
        bench: dict | None,
        features: str,
        expected: list[str],
    ) -> None:
        monkeypatch.setattr(f"{QUALITY}.is_linux", lambda: linux)
        _write_manifest(Path.cwd(), "[package]\nname = 'app'\n")
        raw: dict[str, Any] = {"quality": {"rust": {"package": "disabled"}}}
        if bench is not None:
            raw["bench"] = bench
        rust_quality.run_clippy(CIConfig(_raw=raw), {"RUST_FEATURES": features})
        cmd = tools.commands[f"clippy tests ({features})"]
        assert cmd[cmd.index("--benches") + 1 : cmd.index("--")] == expected
        assert "app/transport-kafka" not in " ".join(
            tools.commands[f"clippy src ({features})"]
        )


def _bench_metadata(defaults: list[str]) -> dict[str, Any]:
    return {
        "packages": [{"id": "core#1", "name": "core"}, {"id": "app#1", "name": "app"}],
        "workspace_members": ["core#1", "app#1"],
        "workspace_default_members": defaults,
    }


class TestClippyBenchCrates:
    """A gungraun package that default-members leaves out gets its own pass."""

    @pytest.mark.parametrize(
        ("linux", "manifest", "metadata", "linted"),
        [
            pytest.param(
                True,
                "[workspace]\n",
                _bench_metadata(["core#1"]),
                True,
                id="virtual-default-members-skip-it",
            ),
            pytest.param(
                True,
                "[package]\nname = 'core'\n[workspace]\ndefault-members = ['.']\n",
                _bench_metadata(["core#1"]),
                True,
                id="root-package-default-members-skip-it",
            ),
            pytest.param(
                True,
                "[workspace]\n",
                _bench_metadata(["core#1", "app#1"]),
                False,
                id="in-default-scope",
            ),
            pytest.param(
                True,
                "[package]\nname = 'core'\n[workspace]\n",
                _bench_metadata(["core#1"]),
                False,
                id="workspace-flag-covers-it",
            ),
            pytest.param(
                False,
                "[workspace]\n",
                _bench_metadata(["core#1"]),
                False,
                id="off-linux",
            ),
            pytest.param(True, "[workspace]\n", None, False, id="no-metadata"),
        ],
    )
    def test_bench_crate_pass(
        self,
        tools: _Tools,
        monkeypatch: pytest.MonkeyPatch,
        linux: bool,
        manifest: str,
        metadata: dict[str, Any] | None,
        linted: bool,
    ) -> None:
        monkeypatch.setattr(f"{QUALITY}.is_linux", lambda: linux)
        monkeypatch.setattr(f"{QUALITY}.cargo_metadata", lambda *_a: metadata)
        _write_manifest(Path.cwd(), manifest)
        raw = {"quality": {"rust": {"package": "disabled"}}, "bench": _BENCH}
        rust_quality.run_clippy(CIConfig(_raw=raw), {"RUST_FEATURES": "default"})
        tests_pass = " ".join(tools.commands["clippy tests (default)"])
        if not linted:
            assert "clippy bench crates" not in tools.commands
            return
        cmd = tools.commands["clippy bench crates"]
        assert cmd[: cmd.index("--")] == [
            "cargo",
            "clippy",
            "--all-targets",
            "-p",
            "app",
            "--features",
            "app/bench-internals,app/transport-kafka",
        ]
        assert "app/" not in tests_pass

    def test_disabled_clippy_lints_no_bench_crate(
        self, tools: _Tools, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(f"{QUALITY}.is_linux", lambda: True)
        monkeypatch.setattr(
            f"{QUALITY}.cargo_metadata", lambda *_a: _bench_metadata(["core#1"])
        )
        _write_manifest(Path.cwd(), "[workspace]\n")
        rust = {"package": "disabled", "clippy": "disabled"}
        raw = {"quality": {"rust": rust}, "bench": _BENCH}
        rust_quality.run_clippy(CIConfig(_raw=raw), {"RUST_FEATURES": "default"})
        assert "clippy bench crates" not in tools.commands


class TestFeatureMatrixScope:
    """A scope the repo already chose is never doubled or widened."""

    def _each_feature(self, tools: _Tools, **feature_matrix: Any) -> list[str]:
        assert rust_quality._run_feature_matrix(
            _quality_config(**feature_matrix), workspace=True
        )
        cmd = tools.commands["feature_matrix (each-feature)"]
        # Cargo-hack flags sit before clippy's `--`.
        return cmd[: cmd.index("--")] if "--" in cmd else cmd

    def test_extra_workspace_is_not_doubled(self, tools: _Tools) -> None:
        """cargo-hack rejects a second `--workspace` outright."""
        cmd = self._each_feature(tools, extra_args=["--workspace"])
        assert cmd.count("--workspace") == 1

    @pytest.mark.parametrize(
        "extra", [["-p", "one"], ["--package", "one"], ["--package=one"], ["--all"]]
    )
    def test_extra_package_scope_is_kept(self, tools: _Tools, extra: list[str]) -> None:
        cmd = self._each_feature(tools, extra_args=extra)
        assert "--workspace" not in cmd
        assert cmd[-len(extra) :] == extra

    def test_mixed_workspace_keeps_per_member_scoping(
        self, monkeypatch: pytest.MonkeyPatch, tools: _Tools
    ) -> None:
        monkeypatch.setattr(
            f"{QUALITY}._package_lib_map", lambda *_a: {"lib": True, "tool": False}
        )
        rec: list[list[str]] = []
        monkeypatch.setattr(
            f"{QUALITY}._run_matrix_pass", lambda _n, cmd, *_a: rec.append(cmd) or True
        )
        assert rust_quality._run_feature_matrix(_quality_config(), workspace=True)
        assert all("--workspace" not in cmd for cmd in rec)
        assert ["-p", "lib"] == rec[0][3:5]


class TestRustdocCountsEveryCrate:
    def test_one_summary_line_per_crate_is_not_a_finding(
        self, monkeypatch: pytest.MonkeyPatch, tools: _Tools
    ) -> None:
        said: list[str] = []
        stderr = (
            "warning: unresolved link to `Foo`\n"
            "warning: `root` (lib doc) generated 1 warning\n"
            "warning: unresolved link to `Bar`\n"
            "warning: `member` (lib doc) generated 1 warning\n"
        )
        monkeypatch.setattr(
            f"{QUALITY}.run_cmd",
            lambda *_a, **_k: type(
                "Result", (), {"returncode": 0, "stdout": "", "stderr": stderr}
            )(),
        )
        monkeypatch.setattr(f"{QUALITY}.warn", said.append)
        rust_quality._run_rustdoc(_quality_config(), workspace=True)
        assert len(said) == 1
        assert "2 doc warning(s)" in said[0]


def _pkg(name: str, publish: list[str] | None = None) -> dict[str, Any]:
    return {"name": name, "version": "0.2.0", "publish": publish}


class TestWorkspacePublish:
    def test_only_crates_io_bound_packages_count(self) -> None:
        meta = {
            "packages": [
                _pkg("grippo"),
                _pkg("grippo-macros", ["crates-io"]),
                _pkg("bench", []),
                _pkg("internal", ["hyperi"]),
            ]
        }
        names = [p["name"] for p in crates_io_packages(meta)]
        assert names == ["grippo", "grippo-macros"]

    @pytest.mark.parametrize(
        ("binary", "expected", "selection"),
        [
            pytest.param(
                False, ["unset", "named", "tool"], ["--workspace"], id="libraries"
            ),
            pytest.param(
                True, ["named", "tool"], ["-p", "named", "-p", "tool"], id="with-binary"
            ),
        ],
    )
    def test_beside_a_binary_only_a_named_registry_counts(
        self, binary: bool, expected: list[str], selection: list[str]
    ) -> None:
        tool = _pkg("tool", ["crates-io"])
        if binary:
            tool["targets"] = [{"name": "tool", "kind": ["bin"]}]
        meta = {"packages": [_pkg("unset"), _pkg("named", ["crates-io"]), tool]}
        assert [p["name"] for p in rust_release.registry_crates(meta)] == expected
        assert rust_release._selection(meta) == selection

    def test_a_partial_rerun_beside_a_binary_names_what_is_left(self) -> None:
        packages = [_pkg("harness", ["crates-io"]), _pkg("tool", ["crates-io"])]
        args = workspace_publish_args(
            packages, lambda name, _v: name == "harness", by_name=True
        )
        assert args == ["publish", "--allow-dirty", "--no-verify", "-p", "tool"]

    @pytest.mark.parametrize(
        ("on_registry", "expected"),
        [
            pytest.param(set(), [], id="fresh-release"),
            pytest.param({"grippo"}, ["--exclude", "grippo"], id="partial-rerun"),
            pytest.param({"grippo", "grippo-macros"}, None, id="all-published"),
        ],
    )
    def test_publish_args(
        self, on_registry: set[str], expected: list[str] | None
    ) -> None:
        packages = [_pkg("grippo"), _pkg("grippo-macros")]
        args = workspace_publish_args(packages, lambda name, _v: name in on_registry)
        if expected is None:
            assert args is None
        else:
            base = ["publish", "--workspace", "--allow-dirty", "--no-verify"]
            assert args == base + expected


WORKSPACE_DEPS = """\
[package]
name = "grippo"
version.workspace = true

[workspace]
members = ["grippo-macros", "vendored"]

[workspace.package]
version = "0.1.0"

[workspace.dependencies]
grippo = {{ path = ".", version = "{req}" }}
vendored = {{ path = "vendored", version = "3.1.0" }}
serde = "1"
"""


class TestStampMemberDeps:
    def _tree(self, tmp_path: Path, req: str) -> Path:
        (tmp_path / "Cargo.toml").write_text(
            WORKSPACE_DEPS.format(req=req), encoding="utf-8"
        )
        (tmp_path / "vendored").mkdir()
        (tmp_path / "vendored" / "Cargo.toml").write_text(
            '[package]\nname = "vendored"\nversion = "3.1.0"\n', encoding="utf-8"
        )
        return tmp_path

    @pytest.mark.parametrize(
        ("req", "expected"),
        [
            pytest.param("0.1.0", "0.2.0", id="plain"),
            pytest.param("=0.1.0", "=0.2.0", id="exact-kept"),
            pytest.param("~0.1", "~0.2.0", id="tilde-kept"),
            pytest.param(">=0.1, <0.3", ">=0.1, <0.3", id="range-left-alone"),
        ],
    )
    def test_inline_member_dep(self, tmp_path: Path, req: str, expected: str) -> None:
        root = self._tree(tmp_path, req)
        stamp_manifest("0.2.0", root)
        data = tomllib.loads((root / "Cargo.toml").read_text(encoding="utf-8"))
        assert data["workspace"]["package"]["version"] == "0.2.0"
        assert data["workspace"]["dependencies"]["grippo"]["version"] == expected
        # Its own version, not the stamp's: never rewritten.
        assert data["workspace"]["dependencies"]["vendored"]["version"] == "3.1.0"
        assert data["workspace"]["dependencies"]["serde"] == "1"

    def test_sub_table_member_dep(self, tmp_path: Path) -> None:
        (tmp_path / "Cargo.toml").write_text(
            "[workspace]\nmembers = ['core']\n\n"
            "[workspace.package]\nversion = '0.1.0'\n\n"
            "[workspace.dependencies.core]\npath = 'core'\nversion = '0.1.0'\n",
            encoding="utf-8",
        )
        (tmp_path / "core").mkdir()
        (tmp_path / "core" / "Cargo.toml").write_text(
            "[package]\nname = 'core'\nversion.workspace = true\n", encoding="utf-8"
        )
        stamp_manifest("0.2.0", tmp_path)
        data = tomllib.loads((tmp_path / "Cargo.toml").read_text(encoding="utf-8"))
        assert data["workspace"]["dependencies"]["core"]["version"] == "0.2.0"
