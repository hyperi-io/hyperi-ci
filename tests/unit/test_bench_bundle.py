# Project:   HyperI CI
# File:      tests/unit/test_bench_bundle.py
# Purpose:   table --build-only over a real git repo and a command source
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Both revisions build into one checksummed bundle, and a bad side fails."""

import json
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from hyperi_ci.languages.rust import bench_bundle as bb
from hyperi_ci.languages.rust.bench_config import Source
from tests.git_helpers import git, init_repo

# Writes the revision's marker into BENCH_OUT, so each side's binary differs.
_BUILD = "import os, pathlib; pathlib.Path(os.environ['BENCH_OUT'], 'rows').write_text(pathlib.Path('marker').read_text())"


def _config(build: str = _BUILD) -> str:
    return (
        "bench:\n  version: 1\n  fixtures: fixtures\n  sources:\n"
        f"    - kind: command\n      name: rows\n      build: [{json.dumps(sys.executable)}, -c, {json.dumps(build)}]\n"
        "      run: [./rows]\n"
    )


def _commit(repo: Path, marker: str, config: str | None) -> str:
    (repo / "marker").write_text(marker, encoding="utf-8")
    (repo / "fixtures").mkdir(exist_ok=True)
    (repo / "fixtures" / "input.txt").write_text(f"fixture {marker}", encoding="utf-8")
    if config is not None:
        (repo / ".hyperi-ci.yaml").write_text(config, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"chore: {marker}")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return init_repo(tmp_path / "repo")


def test_both_sides_build_into_one_bundle(repo: Path, tmp_path: Path) -> None:
    reads = repo / "docs" / bb.READS_DIR
    reads.mkdir(parents=True)
    (repo / bb.BASELINE_TSV).write_text("id\trow_kind\trun_id\nW1/a\twhole\tr1\n")
    for run_id in ("r1", "unnamed"):
        (reads / f"{run_id}.json").write_text("{}", encoding="utf-8")
    before = _commit(repo, "one", _config())
    after = _commit(repo, "two", _config())
    out = tmp_path / "bundle"
    assert bb.build_only(repo, before, after, out) == 0
    for side, marker in (("before", "one"), ("after", "two")):
        root = out / side
        assert (root / "cmd" / "rows" / "rows").read_text(encoding="utf-8") == marker
        assert (root / ".hyperi-ci.yaml").is_file()
        assert bb.baseline_reads(root) == [f"docs/{bb.READS_DIR}/r1.json"]
        kept = sorted(p.name for p in (root / "docs" / bb.READS_DIR).iterdir())
        assert kept == ["r1.json"]
        manifest = json.loads((root / bb.MANIFEST).read_text(encoding="utf-8"))
        assert manifest["side"] == side
        assert manifest["repo"] == "repo"
        assert manifest["proof"] == ""
        assert manifest["sources"] == ["rows"]
        assert manifest["selection_trees"] == {"rows": None}
        assert len(manifest["fixtures"]) == 64
        assert bb.check_sums(root) == []
    assert not (repo / bb.SRC_DIR).exists()


def test_a_changed_file_fails_the_sums(repo: Path, tmp_path: Path) -> None:
    rev = _commit(repo, "one", _config())
    out = tmp_path / "bundle"
    assert bb.build_only(repo, rev, rev, out) == 0
    (out / "after" / "cmd" / "rows" / "rows").write_text("tampered", encoding="utf-8")
    assert bb.check_sums(out / "after") == ["after/cmd/rows/rows"]
    assert bb.check_sums(out / "before") == []


def _package(name: str, crate: Path, *targets: tuple[str, str, str]) -> dict:
    return {
        "name": name,
        "manifest_path": str(crate / "Cargo.toml"),
        "targets": [
            {"name": t, "kind": [kind], "src_path": str(crate / src)}
            for t, kind, src in targets
        ],
    }


@pytest.mark.parametrize(
    ("package", "target", "where"),
    [
        pytest.param("app-bench", "instr", "crates/app-bench", id="member-crate"),
        pytest.param("app", "instr", "benches/instr", id="root-package"),
        pytest.param("app", "rows", "benches/rows.rs", id="root-single-file"),
        pytest.param("app", "main", None, id="not-a-bench-target"),
        pytest.param("app", "gone", None, id="no-such-target"),
        pytest.param("other", "instr", None, id="no-such-package"),
        pytest.param("outside", "instr", None, id="outside-the-tree"),
    ],
)
def test_selection_dir_is_the_bench_targets_directory(
    tmp_path: Path, package: str, target: str, where: str | None
) -> None:
    root = tmp_path / "repo"
    packages = [
        _package(
            "app",
            root,
            ("instr", "bench", "benches/instr/main.rs"),
            ("rows", "bench", "benches/rows.rs"),
            ("main", "bin", "src/main.rs"),
        ),
        _package(
            "app-bench",
            root / "crates" / "app-bench",
            ("instr", "bench", "benches/instr.rs"),
        ),
        _package("outside", tmp_path / "elsewhere", ("instr", "bench", "b/i.rs")),
    ]
    source = Source(kind="gungraun", name=target, package=package, target=target)
    got = bb.selection_dir(packages, root.resolve(), source)
    assert got == (Path(where) if where else None)


def test_fixture_fingerprint_follows_content(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x").write_text("1", encoding="utf-8")
    first = bb.fingerprint(tmp_path / "a")
    (tmp_path / "a" / "x").write_text("2", encoding="utf-8")
    assert bb.fingerprint(tmp_path / "a") != first


@pytest.mark.parametrize(
    ("config", "rev"),
    [
        pytest.param(None, "HEAD", id="no-bench-block"),
        pytest.param(_config(build="pass"), "HEAD", id="build-writes-nothing"),
        pytest.param(_config(build="raise SystemExit(3)"), "HEAD", id="build-fails"),
        pytest.param(_config(), "no-such-rev", id="unknown-revision"),
        pytest.param(
            "bench:\n  version: 9\n  sources: []\n", "HEAD", id="invalid-block"
        ),
    ],
)
def test_a_bad_side_fails(
    repo: Path, tmp_path: Path, config: str | None, rev: str
) -> None:
    _commit(repo, "one", config)
    assert bb.build_only(repo, rev, rev, tmp_path / "bundle") == 1
    assert not (repo / bb.SRC_DIR).exists()


def _lock(**versions: str) -> str:
    blocks = [
        f'[[package]]\nname = "{name.replace("_", "-")}"\nversion = "{version}"\n'
        'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        for name, version in versions.items()
    ]
    return "version = 4\n\n" + "\n".join(blocks)


@pytest.mark.parametrize(
    ("version_of", "lock", "expected"),
    [
        pytest.param(
            bb.gungraun_version,
            _lock(gungraun="0.20.1", serde="1.0.0"),
            "0.20.1",
            id="gungraun-resolved",
        ),
        pytest.param(bb.gungraun_version, _lock(serde="1.0.0"), "", id="no-gungraun"),
        pytest.param(bb.gungraun_version, "version = 4\n", "", id="no-packages"),
    ],
)
def test_lock_versions(
    version_of: Callable[[str], str], lock: str, expected: str
) -> None:
    assert version_of(lock) == expected


@pytest.mark.parametrize(
    ("lock", "expected"),
    [
        pytest.param(
            _lock(bench_harness="0.6.0", gungraun="0.20.1"),
            ("bench-harness", "0.6.0"),
            id="its-own-repo",
        ),
        pytest.param(
            _lock(grippo_bench_harness="0.5.0", gungraun="0.20.1"),
            ("grippo-bench-harness", "0.5.0"),
            id="its-grippo-rs-name",
        ),
        pytest.param(_lock(gungraun="0.20.1"), ("", ""), id="not-on-the-harness"),
        pytest.param("version = 4\n", ("", ""), id="no-packages"),
        pytest.param(
            _lock(bench_harness="0.6.0", grippo_bench_harness="0.5.0"),
            "several harnesses: ['bench-harness 0.6.0', 'grippo-bench-harness 0.5.0']",
            id="both-names-fail",
        ),
        pytest.param(
            _lock(bench_harness="0.6.0")
            + "\n"
            + _lock(bench_harness="0.7.0").split("\n\n", 1)[1],
            "several harnesses: ['bench-harness 0.6.0', 'bench-harness 0.7.0']",
            id="two-versions-fail",
        ),
    ],
)
def test_the_harness_resolves_under_either_name(
    lock: str, expected: tuple[str, str] | str
) -> None:
    if isinstance(expected, str):
        with pytest.raises(bb.BundleError, match=re.escape(expected)):
            bb.harness(lock)
    else:
        assert bb.harness(lock) == expected


def test_a_tree_off_the_harness_builds_no_proof(tmp_path: Path) -> None:
    (tmp_path / bb.LOCK).write_text(_lock(gungraun="0.20.1"), encoding="utf-8")
    assert bb.build_proof(tmp_path, "release", tmp_path / "out") == ("", "")
    assert not (tmp_path / "out").exists()


def test_a_proof_that_fails_to_build_never_fails_the_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = _lock(grippo_bench_harness="0.5.0", gungraun="0.20.1")
    (tmp_path / bb.LOCK).write_text(lock, encoding="utf-8")
    # No cargo on PATH, so the proof's build fails.
    monkeypatch.setenv("PATH", str(tmp_path))
    version, why = bb.build_proof(tmp_path, "release", tmp_path / "out")
    assert version == "0.5.0"
    assert why.startswith("the proof didn't build: ")
    assert not (tmp_path / "out" / bb.PROOF).exists()


# Stands in for `cargo bench --no-run`: the "binary" holds the GUNGRAUN_RUNNER
# the build saw, as gungraun's option_env! would bake it.
_CARGO = """
import json, os, pathlib, sys
exe = pathlib.Path.cwd() / "bench-exe"
exe.write_text(os.environ.get("GUNGRAUN_RUNNER", "unset"))
if age := os.environ.get("EXE_MTIME"):
    os.utime(exe, (float(age), float(age)))
target = sys.argv[sys.argv.index("--bench") + 1]
print(json.dumps({"executable": str(exe), "target": {"name": target}}))
"""


@pytest.fixture
def fake_cargo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cargo = bin_dir / "cargo"
    cargo.write_text(f"#!{sys.executable}\n{_CARGO}", encoding="utf-8")
    cargo.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    (tmp_path / "Cargo.toml").write_text("", encoding="utf-8")
    return tmp_path


_APP = Source(kind="gungraun", name="app", package="p", target="app")


def test_a_gungraun_build_never_bakes_in_the_build_hosts_runner(
    fake_cargo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GUNGRAUN_RUNNER", "/build-host/gungraun-runner")
    bb.build_gungraun(fake_cargo, _APP, "release", fake_cargo / "out")
    assert (fake_cargo / "out" / "app").read_text(encoding="utf-8") == "unset"


def test_an_executable_older_than_the_tree_fails(
    fake_cargo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EXE_MTIME", "1700000000")
    with pytest.raises(bb.BundleError, match="built before this revision"):
        bb.build_gungraun(fake_cargo, _APP, "release", fake_cargo / "out")
    assert not (fake_cargo / "out").exists()


def test_two_gungraun_versions_in_a_lock_fail() -> None:
    second = _lock(gungraun="0.21.0").split("\n\n", 1)[1]
    lock = _lock(gungraun="0.20.1") + "\n" + second
    with pytest.raises(bb.BundleError, match="several"):
        bb.gungraun_version(lock)


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        pytest.param("0.20.1", "0.20.1", ("", ""), id="same"),
        pytest.param("0.20.1", "0.21.0", ("before", "0.21.0"), id="before-older"),
        pytest.param("0.21.0", "0.20.1", ("after", "0.21.0"), id="after-older"),
        pytest.param("0.9.0", "0.10.0", ("before", "0.10.0"), id="numeric-not-text"),
        pytest.param("", "0.21.0", ("", ""), id="before-has-none"),
    ],
)
def test_overlay_target(before: str, after: str, expected: tuple[str, str]) -> None:
    assert bb.overlay_target(before, after) == expected


@pytest.mark.parametrize(
    ("new", "moved"),
    [
        pytest.param(
            _lock(
                gungraun="0.21.0",
                gungraun_runner="0.21.0",
                gungraun_macros="0.8.0",
                serde="1.0.0",
            ),
            [],
            id="family-only",
        ),
        pytest.param(
            _lock(
                gungraun="0.21.0",
                gungraun_runner="0.21.0",
                gungraun_macros="0.7.0",
                serde="1.0.1",
            ),
            ["serde 1.0.0", "serde 1.0.1"],
            id="serde-moved",
        ),
        pytest.param(
            _lock(
                gungraun="0.21.0",
                gungraun_runner="0.21.0",
                gungraun_macros="0.7.0",
                serde="1.0.0",
                libc="0.2.0",
            ),
            ["libc 0.2.0"],
            id="dependency-added",
        ),
    ],
)
def test_the_overlay_may_move_only_the_gungraun_crates(
    new: str, moved: list[str]
) -> None:
    old = _lock(
        gungraun="0.20.1",
        gungraun_runner="0.20.1",
        gungraun_macros="0.7.0",
        serde="1.0.0",
    )
    assert bb.moved_outside_family(old, new) == moved


def test_plan_sides_puts_the_overlay_on_the_older_side_and_its_floors(
    repo: Path,
) -> None:
    (repo / "Cargo.lock").write_text(_lock(gungraun="0.20.1"), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: old harness")
    before = git(repo, "rev-parse", "HEAD")
    (repo / "Cargo.lock").write_text(_lock(gungraun="0.21.0"), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: new harness")
    after = git(repo, "rev-parse", "HEAD")
    sides = bb.plan_sides(repo, before, after, build_floor=True)
    assert [(s.name, s.overlay_to) for s in sides] == [
        ("before", "0.21.0"),
        ("after", ""),
        ("floor-2", "0.21.0"),
        ("floor-3", "0.21.0"),
    ]
    assert len({s.src_dir for s in sides}) == 3


def test_an_extracted_file_is_newer_than_an_earlier_build(
    repo: Path, tmp_path: Path
) -> None:
    _commit(repo, "one", _config())
    old = {"GIT_COMMITTER_DATE": "1700000000 +0000"}
    git(repo, "commit", "-q", "--amend", "--no-edit", env=old)
    built = tmp_path / "built"
    built.write_text("x", encoding="utf-8")
    bb.extract(repo, "HEAD", tmp_path / "tree")
    extracted = [p for p in (tmp_path / "tree").rglob("*") if p.is_file()]
    assert len(extracted) == 3
    assert min(p.stat().st_mtime for p in extracted) >= built.stat().st_mtime


@pytest.mark.parametrize(
    ("config", "warned"),
    [
        pytest.param(_config(), 0, id="differs"),
        pytest.param(
            _config(_BUILD.replace("pathlib.Path('marker').read_text()", "'x'")),
            1,
            id="same",
        ),
    ],
)
def test_two_revisions_building_one_binary_warn(
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: str,
    warned: int,
) -> None:
    revs = [_commit(repo, marker, config) for marker in ("one", "two")]
    lines: list[str] = []
    monkeypatch.setattr(bb, "warn", lines.append)
    assert bb.build_only(repo, revs[0], revs[1], tmp_path / "bundle") == 0
    assert len(lines) == warned
    assert all("rows builds to the same binary" in line for line in lines)
    assert bb.build_only(repo, revs[0], revs[0], tmp_path / "bundle") == 0
    assert len(lines) == warned


_CRATE = '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2024"\n'


def _cargo_commit(repo: Path, manifest: str | None, lock: str | None) -> str:
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "lib.rs").write_text("", encoding="utf-8")
    for name, text in (("Cargo.toml", manifest), (bb.LOCK, lock)):
        if text is not None:
            (repo / name).write_text(text, encoding="utf-8")
    return _commit(repo, "one", _config())


@pytest.mark.skipif(shutil.which("cargo") is None, reason="needs cargo")
@pytest.mark.parametrize(
    ("manifest", "lock", "origin"),
    [
        pytest.param(_CRATE, None, "generated", id="no-lock"),
        pytest.param(_CRATE, _lock(serde="1.0.0"), "committed", id="committed"),
        pytest.param(None, None, "", id="not-a-cargo-tree"),
    ],
)
def test_each_side_saves_one_effective_lockfile(
    repo: Path, tmp_path: Path, manifest: str | None, lock: str | None, origin: str
) -> None:
    rev = _cargo_commit(repo, manifest, lock)
    sides = bb.plan_sides(repo, rev, rev, build_floor=True)
    generated = {s.generated_lock for s in sides}
    assert len(generated) == 1
    assert bool(generated.pop()) is (origin == "generated")
    out = tmp_path / "bundle"
    assert bb.build_only(repo, rev, rev, out, build_floor=True) == 0
    for side in (*bb.SIDES, *bb.FLOOR_SIDES):
        root = out / side
        manifest_json = json.loads((root / bb.MANIFEST).read_text(encoding="utf-8"))
        assert manifest_json["lockfile"] == origin
        assert (root / bb.LOCK).is_file() is bool(origin)
        assert bb.missing_lock(root) is False
        if origin:
            effective = (root / bb.LOCK).read_text(encoding="utf-8")
            assert effective == (root / bb.ORIGINAL_LOCK).read_text(encoding="utf-8")
            assert manifest_json["provenance"]["cargo_lock"]
        if origin == "generated":
            assert 'name = "demo"' in effective
    assert not list(repo.glob(f"{bb.SRC_DIR}*"))


@pytest.mark.skipif(shutil.which("cargo") is None, reason="needs cargo")
def test_a_lockfile_cargo_cannot_generate_fails_the_build(
    repo: Path, tmp_path: Path
) -> None:
    rev = _cargo_commit(repo, "[package\nname = 'demo'\n", None)
    assert bb.build_only(repo, rev, rev, tmp_path / "bundle") == 1
    assert not list(repo.glob(f"{bb.SRC_DIR}*"))


@pytest.mark.parametrize(
    ("manifest", "has_lock", "missing"),
    [
        pytest.param({"lockfile": "generated"}, False, True, id="generated-gone"),
        pytest.param({"lockfile": "committed"}, True, False, id="committed-kept"),
        pytest.param({"lockfile": ""}, False, False, id="not-cargo"),
        pytest.param({"feature_digests": {"b": "x"}}, False, True, id="older-bundle"),
        pytest.param({}, False, False, id="older-command-bundle"),
    ],
)
def test_a_cargo_side_without_its_lockfile_is_incomplete(
    tmp_path: Path, manifest: dict[str, object], has_lock: bool, missing: bool
) -> None:
    (tmp_path / bb.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    if has_lock:
        (tmp_path / bb.LOCK).write_text("version = 4\n", encoding="utf-8")
    assert bb.missing_lock(tmp_path) is missing


_TREE = """\
grippo v0.4.5 (/src/grippo)
grippo feature "default"
serde v1.0.200
serde feature "derive"
serde_derive v1.0.200 (proc-macro)
serde v1.0.200 (*)
cel v0.16.1 (https://github.com/x/cel#0a1b2c3)
cel v0.16.1 (https://github.com/x/cel#0a1b2c3) (*)
"""


@pytest.mark.parametrize(
    ("other", "same"),
    [
        pytest.param(
            _TREE.replace("1.0.200", "1.0.228"), True, id="a-version-only-update"
        ),
        pytest.param(
            _TREE.replace("serde v1.0.200 (*)\n", ""), True, id="a-repeat-mark"
        ),
        pytest.param(
            _TREE.replace('feature "derive"', 'feature "rc"'),
            False,
            id="a-feature-change",
        ),
        pytest.param(
            _TREE.replace("/src/grippo", "/build/after/grippo"),
            True,
            id="another-checkout-path",
        ),
        pytest.param(_TREE.replace("#0a1b2c3", "#9f8e7d6"), True, id="another-git-sha"),
        pytest.param(_TREE.replace(" (proc-macro)", ""), False, id="a-proc-macro-mark"),
        pytest.param(
            _TREE.replace("serde_derive", "serde_with"), False, id="a-new-package"
        ),
    ],
)
def test_the_feature_digest_ignores_versions_only(other: str, same: bool) -> None:
    assert (bb.feature_set_digest(_TREE) == bb.feature_set_digest(other)) is same


@pytest.mark.parametrize(
    ("manifest", "config", "profile", "expected"),
    [
        pytest.param("", "", "release", (3, False, 16), id="release-defaults"),
        pytest.param("", "", "bench", (3, False, 16), id="bench-inherits-release"),
        pytest.param("", "", "dev", (0, False, 256), id="dev-defaults"),
        pytest.param(
            "[profile.release]\nlto = 'fat'\ncodegen-units = 1\n",
            "",
            "bench",
            (3, "fat", 1),
            id="inherited",
        ),
        pytest.param(
            "[profile.release]\nlto = 'fat'\n"
            "[profile.perf]\ninherits = 'release'\nlto = 'thin'\nopt-level = 's'\n",
            "",
            "perf",
            ("s", "thin", 16),
            id="custom-over-its-parent",
        ),
        pytest.param(
            "[profile.release]\nlto = 'fat'\ncodegen-units = 1\n",
            "[profile.release]\nlto = 'off'\n",
            "release",
            (3, "off", 1),
            id="cargo-config-wins-by-key",
        ),
        pytest.param("[profile.release\n", "", "release", (3, False, 16), id="broken"),
    ],
)
def test_a_sides_profile_settings_are_the_ones_cargo_uses(
    tmp_path: Path, manifest: str, config: str, profile: str, expected: tuple
) -> None:
    (tmp_path / "Cargo.toml").write_text(manifest, encoding="utf-8")
    (tmp_path / ".cargo").mkdir()
    (tmp_path / ".cargo" / "config.toml").write_text(config, encoding="utf-8")
    got = bb.profile_settings(tmp_path, profile)
    assert (got["opt-level"], got["lto"], got["codegen-units"]) == expected


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        pytest.param({}, {"build": ["-O"], "target.x": "-C lto"}, id="config"),
        pytest.param({"RUSTFLAGS": ""}, {}, id="the-environment-wins"),
        pytest.param({"CARGO_ENCODED_RUSTFLAGS": "-O"}, {}, id="encoded"),
    ],
)
def test_a_sides_config_rustflags_count_when_the_environment_sets_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, env: dict, expected: dict
) -> None:
    for name in ("RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    (tmp_path / ".cargo").mkdir()
    (tmp_path / ".cargo" / "config.toml").write_text(
        "[build]\nrustflags = ['-O']\njobs = 2\n[target.x]\nrustflags = '-C lto'\n"
        "[target.y]\nlinker = 'mold'\n",
        encoding="utf-8",
    )
    assert bb.config_rustflags(tmp_path) == expected
