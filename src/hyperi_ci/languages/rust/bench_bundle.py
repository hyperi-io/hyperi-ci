# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/bench_bundle.py
# Purpose:   Build two revisions' benches into one portable, checksummed bundle
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""Build the bench sources of two revisions the same way, into one bundle.

Each revision is extracted in turn into the same directory, so both build at
one path and differ only in their source. Its lockfile and ``bench:`` block are
saved first, and every build runs ``--locked``. The bundle holds what
``table --reuse`` needs on a host with no checkout: executables, the
gungraun-runner each lockfile resolves, the fixtures, a manifest and MD5SUMS.
"""

import hashlib
import json
import os
import shutil
import tarfile
from dataclasses import dataclass
from pathlib import Path

import yaml

from hyperi_ci.common import error, info, run_cmd, success
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import gungraun
from hyperi_ci.languages.rust.bench_config import (
    BenchBlock,
    BenchConfigError,
    Source,
    load_block,
)

SIDES = ("before", "after")
SRC_DIR = ".bench-src"
MANIFEST = "manifest.json"
SUMS = "MD5SUMS"
# The committed baseline, one row an arm a revision (bench standard section 7).
BASELINE_TSV = "docs/performance.tsv"


class BundleError(RuntimeError):
    """A side could not be built into the bundle."""


@dataclass(frozen=True, slots=True)
class Side:
    """One revision of the comparison.

    Attributes:
        name: ``before`` or ``after``.
        rev: The git revision.

    """

    name: str
    rev: str


def extract(repo: Path, rev: str, dest: Path) -> str:
    """Replace ``dest`` with the tree at ``rev`` and return the full commit id.

    Files take the time of extraction, so cargo rebuilds what changed.
    """
    commit = run_cmd(
        ["git", "rev-parse", "--verify", f"{rev}^{{commit}}"],
        check=False,
        capture=True,
        cwd=repo,
    )
    if commit.returncode != 0:
        raise BundleError(f"{rev} is not a commit in {repo}")
    tar_path = dest.with_name(dest.name + ".tar")
    archive = run_cmd(
        [
            "git",
            "archive",
            "--format=tar",
            f"--output={tar_path}",
            commit.stdout.strip(),
        ],
        check=False,
        capture=True,
        cwd=repo,
    )
    if archive.returncode != 0:
        raise BundleError(f"git archive {rev} failed")
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    with tarfile.open(tar_path) as tar:
        tar.extractall(dest, filter="data")
    tar_path.unlink()
    return commit.stdout.strip()


def side_block(tree: Path) -> BenchBlock:
    """Return the bench: block the tree's own .hyperi-ci.yaml declares."""
    path = tree / ".hyperi-ci.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
    try:
        block = load_block(CIConfig(_raw=raw or {}))
    except BenchConfigError as exc:
        raise BundleError(f"{tree.name}: {exc}") from exc
    if block is None:
        raise BundleError("the revision has no bench: block")
    return block


def _features(source: Source) -> list[str]:
    args = ["--features", ",".join(source.features)] if source.features else []
    return [*args, *([] if source.default_features else ["--no-default-features"])]


def _executable(output: str, target: str) -> Path:
    for line in reversed(output.splitlines()):
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (
            message.get("executable")
            and (message.get("target") or {}).get("name") == target
        ):
            return Path(message["executable"])
    raise BundleError(f"no executable for bench target {target}")


def build_gungraun(tree: Path, source: Source, profile: str, dest: Path) -> None:
    """Build a gungraun bench in ``tree`` and copy its executable to ``dest``."""
    cmd = [
        "cargo",
        "bench",
        "-p",
        source.package,
        "--bench",
        source.target,
        *_features(source),
    ]
    cmd += [
        "--profile",
        profile,
        "--locked",
        "--no-run",
        "--message-format=json-render-diagnostics",
    ]
    result = run_cmd(cmd, check=False, capture=True, cwd=tree)
    if result.returncode != 0:
        raise BundleError(
            f"{source.name}: cargo bench --no-run failed\n{(result.stderr or '')[-2000:]}"
        )
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(_executable(result.stdout or "", source.target), dest / source.name)


def build_command(tree: Path, source: Source, dest: Path) -> None:
    """Run a command source's build with BENCH_OUT pointing at ``dest``."""
    dest.mkdir(parents=True, exist_ok=True)
    env = {"BENCH_OUT": str(dest)}
    result = run_cmd(list(source.build), check=False, capture=True, cwd=tree, env=env)
    if result.returncode != 0:
        raise BundleError(
            f"{source.name}: build failed\n{(result.stderr or '')[-2000:]}"
        )
    if not any(dest.iterdir()):
        raise BundleError(f"{source.name}: build put nothing in BENCH_OUT")


def fingerprint(directory: Path) -> str:
    """Return a sha256 over every file's relative path and content hash."""
    digest = hashlib.sha256()
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        digest.update(path.relative_to(directory).as_posix().encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def write_sums(directory: Path) -> None:
    """Write MD5SUMS for every file under ``directory``."""
    lines = [
        f"{hashlib.md5(p.read_bytes()).hexdigest()}  {p.relative_to(directory).as_posix()}"  # noqa: S324 - copy check, not security
        for p in sorted(directory.rglob("*"))
        if p.is_file() and p.name != SUMS
    ]
    (directory / SUMS).write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
    )


def check_sums(directory: Path) -> list[str]:
    """Return each file under ``directory`` that MD5SUMS does not match."""
    sums = directory / SUMS
    if not sums.is_file():
        return [f"{directory.name}: no {SUMS}"]
    bad = []
    for line in sums.read_text(encoding="utf-8").splitlines():
        expected, _, name = line.partition("  ")
        path = directory / name
        if not path.is_file() or hashlib.md5(path.read_bytes()).hexdigest() != expected:  # noqa: S324 - copy check
            bad.append(f"{directory.name}/{name}")
    return bad


def _provenance(tree: Path, profile: str) -> dict[str, str]:
    rustc = run_cmd(["rustc", "-vV"], check=False, capture=True, cwd=tree)
    return {
        "rustc": (rustc.stdout or "").strip(),
        "rustflags": os.environ.get("RUSTFLAGS", ""),
        "profile": profile,
    }


def build_side(repo: Path, side: Side, out: Path) -> None:
    """Build every bench source of one revision into ``out/<side>``."""
    tree = repo / SRC_DIR
    commit = extract(repo, side.rev, tree)
    block = side_block(tree)
    dest = out / side.name
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    for saved in ("Cargo.lock", ".hyperi-ci.yaml", BASELINE_TSV):
        if (tree / saved).is_file():
            (dest / saved).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tree / saved, dest / saved)
    runner = ""
    for source in block.sources:
        info(f"  bench table: building {side.name} {source.name}")
        if source.kind == "gungraun":
            build_gungraun(tree, source, block.profile, dest / "bin")
            if not runner:
                if gungraun.install_runner(
                    tree, feature_args=_features(source), copy_to=dest / "runner"
                ):
                    raise BundleError(
                        f"{side.name}: no gungraun-runner for its lockfile"
                    )
                runner = (
                    gungraun.installed_version(dest / "runner" / gungraun.RUNNER) or ""
                )
        else:
            build_command(tree, source, dest / "cmd" / source.name)
    fixtures = ""
    if block.fixtures and (tree / block.fixtures).is_dir():
        shutil.copytree(tree / block.fixtures, dest / "fixtures")
        fixtures = fingerprint(dest / "fixtures")
    manifest = {
        "side": side.name,
        "rev": side.rev,
        "commit": commit,
        "runner": runner,
        "fixtures": fixtures,
        "sources": [s.name for s in block.sources],
        "provenance": _provenance(tree, block.profile),
    }
    (dest / MANIFEST).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    write_sums(dest)


def build_only(repo: Path, before: str, after: str, out: Path) -> int:
    """Build both revisions into ``out`` and return the exit code."""
    try:
        for side in (Side("before", before), Side("after", after)):
            build_side(repo, side, out)
    except BundleError as exc:
        error(f"  bench table: {exc}")
        return 1
    finally:
        shutil.rmtree(repo / SRC_DIR, ignore_errors=True)
    runners = {
        json.loads((out / s / MANIFEST).read_text(encoding="utf-8"))["runner"]
        for s in SIDES
    }
    if len(runners) > 1:
        info(
            f"  bench table: the sides resolve different gungraun versions ({', '.join(sorted(runners))}), so their gungraun rows are incomparable"
        )
    success(f"  bench table: both sides built into {out}")
    return 0
