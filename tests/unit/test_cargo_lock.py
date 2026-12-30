# Project:   HyperI CI
# File:      tests/unit/test_cargo_lock.py
# Purpose:   A committed Cargo.lock a --locked build would reject is reported
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Run the stale-lock check against real cargo on throwaway crates.

A crate with no dependencies resolves without the network, so these stay
hermetic. A stale lock is made the way a release makes one: lock at 0.1.0,
then bump the manifest's version.
"""

import shutil
from pathlib import Path

import pytest

from hyperi_ci import dispatch
from hyperi_ci.common import run_cmd
from hyperi_ci.config import CIConfig
from hyperi_ci.quality import cargo_lock

pytestmark = pytest.mark.skipif(
    shutil.which("cargo") is None, reason="cargo not installed"
)

_MANIFEST = '[package]\nname = "c"\nversion = "{version}"\nedition = "2024"\n'


def _crate(directory: Path, *, stale: bool) -> None:
    """Write a dependency-free crate with its lock, stale when asked."""
    (directory / "src").mkdir(parents=True)
    (directory / "src" / "lib.rs").write_text("", encoding="utf-8")
    manifest = directory / "Cargo.toml"
    manifest.write_text(_MANIFEST.format(version="0.1.0"), encoding="utf-8")
    run_cmd(["cargo", "generate-lockfile", "-q", "--manifest-path", str(manifest)])
    if stale:
        manifest.write_text(_MANIFEST.format(version="0.2.0"), encoding="utf-8")


def _repo(tmp_path: Path, layout: str) -> Path:
    """Build the repo ``layout`` names, with only tracked files added to git."""
    root = tmp_path / "repo"
    root.mkdir()
    run_cmd(["git", "init", "-q"], cwd=root)
    untracked: list[str] = []
    match layout:
        case "fresh":
            _crate(root, stale=False)
        case "stale":
            _crate(root, stale=True)
        case "stale-nested":
            _crate(root, stale=False)
            _crate(root / "py", stale=True)
        case "stale-untracked":
            _crate(root, stale=False)
            _crate(root / "scratch", stale=True)
            untracked = ["scratch"]
        case "no-manifest":
            _crate(root, stale=False)
            (root / "orphan").mkdir()
            shutil.copy(root / "Cargo.lock", root / "orphan" / "Cargo.lock")
    run_cmd(["git", "add", "-A", "--", ".", *(f":!{p}" for p in untracked)], cwd=root)
    return root


@pytest.mark.parametrize(
    ("layout", "expected"),
    [
        ("fresh", []),
        ("stale", [("Cargo.lock", "cargo/stale-lock")]),
        ("stale-nested", [("py/Cargo.lock", "cargo/stale-lock")]),
        ("stale-untracked", []),
        ("no-manifest", [("orphan/Cargo.lock", "cargo/lock-without-manifest")]),
    ],
)
def test_scan_reports_each_lock_a_locked_build_would_reject(
    tmp_path: Path, layout: str, expected: list[tuple[str, str]]
) -> None:
    """Report stale and orphaned tracked locks, and leave untracked ones alone."""
    found = cargo_lock.scan(_repo(tmp_path, layout))
    assert [(f.path, f.rule) for f in found] == expected


def test_scan_leaves_the_stale_lock_unchanged(tmp_path: Path) -> None:
    """The check must not rewrite the lock it is checking."""
    root = _repo(tmp_path, "stale")
    before = (root / "Cargo.lock").read_bytes()
    cargo_lock.scan(root)
    assert (root / "Cargo.lock").read_bytes() == before


@pytest.mark.parametrize(
    ("mode", "exit_code"),
    [("warn", 0), ("blocking", 1), ("disabled", 0)],
)
def test_run_decides_by_mode(tmp_path: Path, mode: str, exit_code: int) -> None:
    """A stale lock fails only a blocking gate."""
    root = _repo(tmp_path, "stale")
    config = CIConfig(_raw={"quality": {"rust": {"cargo_lock": mode}}})
    assert cargo_lock.run(config, project_root=root) == exit_code


def test_the_stage_checks_the_lock_before_a_repo_command_rewrites_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A local gate that runs cargo can't hide a stale lock."""
    root = _repo(tmp_path, "stale")
    monkeypatch.chdir(root)
    passes = "blocked_words charset commit_validation gitleaks hadolint lint_docs"
    for name in [*passes.split(), "lint_iac", "repo_advisor", "semgrep"]:
        monkeypatch.setattr(getattr(dispatch, name), "run", lambda *a, **k: 0)
    # The Rust checks still run, on the lock the gate leaves.
    later: list[int] = []

    def _handler(*_args: object, **_kwargs: object) -> int:
        later.append(cargo_lock.run(config))
        return later[-1]

    monkeypatch.setattr(dispatch, "_dispatch_to_handler", _handler)
    gate = {"name": "build", "command": ["cargo", "generate-lockfile", "-q"]}
    quality = {"rust": {"cargo_lock": "blocking"}, "local_gates": [gate]}
    config = CIConfig(_raw={"quality": quality})
    assert dispatch.stage_quality("rust", config, local=True) == 1
    assert later == [0]
