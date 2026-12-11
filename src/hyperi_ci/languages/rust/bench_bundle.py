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

Where the two lockfiles resolve different gungraun versions, the older side
builds with a bench-only overlay that moves only the gungraun crates to the
newer version. ``--build-floor`` builds the BEFORE revision twice more, in two
other paths, so ``--reuse`` can measure what a rebuild alone moves.
"""

import hashlib
import json
import os
import shutil
import tarfile
import tomllib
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
# Rebuilds of the BEFORE revision in other paths, for the build floor.
FLOOR_SIDES = ("floor-2", "floor-3")
SRC_DIR = ".bench-src"
# The overlay moves the crates whose names start with this, and nothing else.
GUNGRAUN_FAMILY = "gungraun"
OVERLAY_LOCK = "Cargo.overlay.lock"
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
        name: ``before``, ``after`` or a floor rebuild.
        rev: The git revision.
        src_dir: Where the revision is extracted and built, under the repo.
        overlay_to: The gungraun version the overlay moves this side to.

    """

    name: str
    rev: str
    src_dir: str = SRC_DIR
    overlay_to: str = ""


def lock_packages(text: str) -> set[tuple[str, str, str]]:
    """Return every (name, version, source) entry of a Cargo.lock."""
    packages = tomllib.loads(text).get("package", [])
    return {(p["name"], p["version"], p.get("source", "")) for p in packages}


def gungraun_version(text: str) -> str:
    """Return the gungraun version a Cargo.lock resolves, empty when it has none.

    Raises:
        BundleError: The lockfile resolves more than one gungraun.

    """
    versions = {v for name, v, _ in lock_packages(text) if name == GUNGRAUN_FAMILY}
    if len(versions) > 1:
        raise BundleError(f"the lockfile resolves several gungraun: {sorted(versions)}")
    return versions.pop() if versions else ""


def _version_key(version: str) -> tuple[int, ...]:
    core = version.split("-", 1)[0].split("+", 1)[0]
    return tuple(int(part) for part in core.split(".") if part.isdigit())


def overlay_target(before: str, after: str) -> tuple[str, str]:
    """Return which side needs the overlay and the version it moves to.

    Args:
        before: The BEFORE lockfile's gungraun version, empty for none.
        after: The AFTER lockfile's gungraun version, empty for none.

    Returns:
        ``("", "")`` when the sides agree or either has no gungraun.

    """
    if not before or not after or before == after:
        return "", ""
    if _version_key(before) < _version_key(after):
        return "before", after
    return "after", before


def moved_outside_family(old: str, new: str) -> list[str]:
    """Return each lock entry outside the gungraun crates that changed."""
    changed = lock_packages(old) ^ lock_packages(new)
    return sorted(
        f"{name} {version}"
        for name, version, _ in changed
        if not name.startswith(GUNGRAUN_FAMILY)
    )


def apply_overlay(tree: Path, version: str) -> str:
    """Move the tree's gungraun crates to ``version`` and return the new lockfile.

    Raises:
        BundleError: Cargo can't move them, or moving them moves anything else,
            which makes the pair incomparable.

    """
    lock = tree / "Cargo.lock"
    original = lock.read_text(encoding="utf-8")
    for crate in (GUNGRAUN_FAMILY, f"{GUNGRAUN_FAMILY}-runner"):
        resolved = {
            v
            for n, v, _ in lock_packages(lock.read_text(encoding="utf-8"))
            if n == crate
        }
        if not resolved or resolved == {version}:
            continue
        result = run_cmd(
            ["cargo", "update", "-p", crate, "--precise", version],
            check=False,
            capture=True,
            cwd=tree,
        )
        if result.returncode != 0:
            raise BundleError(
                f"incomparable: cargo can't move {crate} to {version}\n"
                f"{(result.stderr or '')[-1000:]}"
            )
    overlaid = lock.read_text(encoding="utf-8")
    moved = moved_outside_family(original, overlaid)
    if moved:
        raise BundleError(
            f"incomparable: moving gungraun to {version} moves {', '.join(moved)}"
        )
    return overlaid


def _committed_lock(repo: Path, rev: str) -> str:
    shown = run_cmd(
        ["git", "show", f"{rev}:Cargo.lock"], check=False, capture=True, cwd=repo
    )
    return (shown.stdout or "") if shown.returncode == 0 else ""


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


def _feature_digest(tree: Path, source: Source) -> str:
    """Return a sha256 of the source's resolved feature graph, empty if cargo can't."""
    graph = run_cmd(
        [
            "cargo",
            "tree",
            "-e",
            "features",
            "-p",
            source.package,
            *_features(source),
            "--locked",
        ],
        check=False,
        capture=True,
        cwd=tree,
    )
    if graph.returncode != 0:
        return ""
    return hashlib.sha256((graph.stdout or "").encode()).hexdigest()


def build_side(repo: Path, side: Side, out: Path) -> None:
    """Build every bench source of one revision into ``out/<side>``."""
    tree = repo / side.src_dir
    commit = extract(repo, side.rev, tree)
    block = side_block(tree)
    dest = out / side.name
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    for saved in ("Cargo.lock", ".hyperi-ci.yaml", BASELINE_TSV):
        if (tree / saved).is_file():
            (dest / saved).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tree / saved, dest / saved)
    lock = tree / "Cargo.lock"
    overlay = ""
    if side.overlay_to:
        old = gungraun_version(lock.read_text(encoding="utf-8"))
        (dest / OVERLAY_LOCK).write_text(
            apply_overlay(tree, side.overlay_to), encoding="utf-8", newline="\n"
        )
        overlay = f"gungraun {old} -> {side.overlay_to}"
        info(f"  bench table: {side.name} builds with the overlay {overlay}")
    resolved = (
        gungraun_version(lock.read_text(encoding="utf-8")) if lock.is_file() else ""
    )
    feature_digests: dict[str, str] = {}
    runner = ""
    for source in block.sources:
        info(f"  bench table: building {side.name} {source.name}")
        if source.kind == "gungraun":
            build_gungraun(tree, source, block.profile, dest / "bin")
            feature_digests[source.name] = _feature_digest(tree, source)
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
        "gungraun": resolved,
        "overlay": overlay,
        "feature_digests": feature_digests,
        "fixtures": fixtures,
        "sources": [s.name for s in block.sources],
        "provenance": _provenance(tree, block.profile),
    }
    (dest / MANIFEST).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    write_sums(dest)


def plan_sides(
    repo: Path, before: str, after: str, *, build_floor: bool = False
) -> list[Side]:
    """Return the sides to build, with the overlay on the older gungraun side.

    Raises:
        BundleError: A committed lockfile doesn't parse or is ambiguous.

    """
    try:
        needs, version = overlay_target(
            gungraun_version(_committed_lock(repo, before)),
            gungraun_version(_committed_lock(repo, after)),
        )
    except tomllib.TOMLDecodeError as exc:
        raise BundleError(f"a committed Cargo.lock doesn't parse: {exc}") from exc
    sides = [
        Side("before", before, overlay_to=version if needs == "before" else ""),
        Side("after", after, overlay_to=version if needs == "after" else ""),
    ]
    if build_floor:
        sides += [
            Side(name, before, f"{SRC_DIR}-{name}", sides[0].overlay_to)
            for name in FLOOR_SIDES
        ]
    return sides


def build_only(
    repo: Path, before: str, after: str, out: Path, *, build_floor: bool = False
) -> int:
    """Build both revisions, and the floor rebuilds when asked, into ``out``."""
    sides: list[Side] = []
    try:
        sides = plan_sides(repo, before, after, build_floor=build_floor)
        for side in sides:
            build_side(repo, side, out)
    except BundleError as exc:
        error(f"  bench table: {exc}")
        return 1
    finally:
        for src_dir in {SRC_DIR, *(side.src_dir for side in sides)}:
            shutil.rmtree(repo / src_dir, ignore_errors=True)
    # A floor left by an earlier --build-floor run would be read as this one's.
    for name in () if build_floor else FLOOR_SIDES:
        shutil.rmtree(out / name, ignore_errors=True)
    success(f"  bench table: {len(sides)} side(s) built into {out}")
    return 0
