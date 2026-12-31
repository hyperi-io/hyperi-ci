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

from hyperi_ci import dispatch, tools
from hyperi_ci.common import run_cmd
from hyperi_ci.config import CIConfig, load_config
from hyperi_ci.quality import cargo_lock, findings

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
        case "stale-non-ascii":
            _crate(root, stale=False)
            _crate(root / "caf\u00e9", stale=True)
        case "stale-excluded":
            _crate(root, stale=False)
            _crate(root / "tests" / "data", stale=True)
        case "unresolved":
            _crate(root, stale=False)
            _crate(root / "py", stale=False)
            with (root / "py" / "Cargo.toml").open("a", encoding="utf-8") as manifest:
                manifest.write('[dependencies]\ngone = { path = "../gone" }\n')
        case "own-cargo-config":
            # Only a run from `py` reads the config that finds its dependency.
            _crate(root, stale=False)
            _crate(root / "local", stale=False)
            _crate(root / "py", stale=False)
            name = (root / "local" / "Cargo.toml").read_text(encoding="utf-8")
            (root / "local" / "Cargo.toml").write_text(
                name.replace('"c"', '"dep"'), encoding="utf-8"
            )
            (root / "py" / ".cargo").mkdir()
            (root / "py" / ".cargo" / "config.toml").write_text(
                '[patch.crates-io]\ndep = { path = "../local" }\n', encoding="utf-8"
            )
            with (root / "py" / "Cargo.toml").open("a", encoding="utf-8") as manifest:
                manifest.write('[dependencies]\ndep = "0.1.0"\n')
            run_cmd(["cargo", "generate-lockfile", "-q"], cwd=root / "py")
            (root / "local" / "Cargo.lock").unlink()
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
        ("stale-non-ascii", [("caf\u00e9/Cargo.lock", "cargo/stale-lock")]),
        ("stale-excluded", []),
        ("own-cargo-config", []),
    ],
)
def test_scan_reports_each_lock_a_locked_build_would_reject(
    tmp_path: Path, layout: str, expected: list[tuple[str, str]]
) -> None:
    """Report stale and orphaned tracked locks, and leave untracked ones alone."""
    config = CIConfig(_raw={"quality": {"exclude_paths": ["tests/data/"]}})
    found, unresolved = cargo_lock.scan(_repo(tmp_path, layout), config)
    assert [(f.path, f.rule) for f in found] == expected
    assert not unresolved


def test_a_crate_deleted_but_not_staged_is_no_finding(tmp_path: Path) -> None:
    """git lists the lock until the deletion is staged."""
    root = _repo(tmp_path, "stale-nested")
    shutil.rmtree(root / "py")
    assert cargo_lock.scan(root, CIConfig()) == ([], [])


@pytest.mark.parametrize(("in_ci", "exit_code"), [(True, 1), (False, 0)])
def test_a_lock_cargo_cannot_resolve_is_never_called_a_match(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    in_ci: bool,
    exit_code: int,
) -> None:
    """CI fails on it, and a developer's machine lists it as not run."""
    monkeypatch.setattr(findings, "is_ci", lambda: in_ci)
    monkeypatch.setattr(tools, "_NOT_RUN", [])
    said: list[str] = []
    monkeypatch.setattr(findings, "success", said.append)
    root = _repo(tmp_path, "unresolved")
    assert cargo_lock.run(CIConfig(), project_root=root) == exit_code
    assert tools.could_not_run() == ["cargo-lock"]
    assert not said


def test_scan_leaves_the_stale_lock_unchanged(tmp_path: Path) -> None:
    """The check must not rewrite the lock it is checking."""
    root = _repo(tmp_path, "stale")
    before = (root / "Cargo.lock").read_bytes()
    cargo_lock.scan(root, CIConfig())
    assert (root / "Cargo.lock").read_bytes() == before


@pytest.mark.parametrize(
    ("mode", "exit_code"),
    [("warn", 0), ("blocking", 1), ("disabled", 0), (None, 1)],
)
def test_run_decides_by_mode(tmp_path: Path, mode: str | None, exit_code: int) -> None:
    """A stale lock fails a blocking gate, which is what ships."""
    root = _repo(tmp_path, "stale")
    if mode is not None:
        text = f"quality:\n  rust:\n    cargo_lock: {mode}\n"
        (root / ".hyperi-ci.yaml").write_text(text, encoding="utf-8")
    config = load_config(reload=True, project_dir=root)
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
