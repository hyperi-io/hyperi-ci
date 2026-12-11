# Project:   HyperI CI
# File:      tests/unit/test_bench_bundle.py
# Purpose:   table --build-only over a real git repo and a command source
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Both revisions build into one checksummed bundle, and a bad side fails."""

import json
import sys
from pathlib import Path

import pytest

from hyperi_ci.languages.rust import bench_bundle as bb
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
    before = _commit(repo, "one", _config())
    after = _commit(repo, "two", _config())
    out = tmp_path / "bundle"
    assert bb.build_only(repo, before, after, out) == 0
    for side, marker in (("before", "one"), ("after", "two")):
        root = out / side
        assert (root / "cmd" / "rows" / "rows").read_text(encoding="utf-8") == marker
        assert (root / ".hyperi-ci.yaml").is_file()
        manifest = json.loads((root / bb.MANIFEST).read_text(encoding="utf-8"))
        assert manifest["side"] == side
        assert manifest["sources"] == ["rows"]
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
