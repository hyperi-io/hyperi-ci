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
other paths, so ``--reuse`` can measure what a rebuild alone moves. ``--recheck``
builds both revisions once more, in turn in one fresh path, for a row whose
delta is near its build floor.
"""

import hashlib
import json
import os
import re
import shutil
import tarfile
import time
import tomllib
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from hyperi_ci.common import error, info, run_cmd, success, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import bench_tsv, gungraun
from hyperi_ci.languages.rust.bench_config import (
    BenchBlock,
    BenchConfigError,
    Source,
    load_block,
)

SIDES = ("before", "after")
# Rebuilds of the BEFORE revision in other paths, for the build floor.
FLOOR_SIDES = ("floor-2", "floor-3")
# Both revisions rebuilt in one fresh path, to settle a delta near the build floor.
RECHECK_SIDES = ("recheck-before", "recheck-after")
SRC_DIR = ".bench-src"
# Every side runs from this one path, because a different path alone can move an
# instruction count by 2%.
RUN_DIR = "running"
# The overlay moves the crates whose names start with this, and nothing else.
GUNGRAUN_FAMILY = "gungraun"
LOCK = "Cargo.lock"
# Cargo's defaults for the profile settings that move an instruction count.
_RELEASE_PROFILE = {"opt-level": 3, "lto": False, "codegen-units": 16}
_DEV_PROFILE = {"opt-level": 0, "lto": False, "codegen-units": 256}
# The committed or generated lockfile before the overlay, kept for audit.
ORIGINAL_LOCK = "Cargo.original.lock"
MANIFEST = "manifest.json"
SUMS = "MD5SUMS"
# The committed baseline, one row an arm a revision.
BASELINE_TSV = "docs/performance.tsv"
# Beside the baseline, one reads file a run id, holding its cold calibration.
READS_DIR = "performance-reads"
# The harness whose `proof` bench reads the instruction counter's floor, by its
# package name, then the name it had in grippo-rs.
HARNESSES = ("bench-harness", "grippo-bench-harness")
HARNESS = HARNESSES[0]
PROOF = "proof"
# A package's version in `cargo tree` output, the mark on a repeated subtree,
# and a path or git source, which differs between checkouts of one commit.
_VERSION = re.compile(r" v\d+\.\d+\.\d+\S*")
_REPEAT_MARK = re.compile(r" \(\*\)$")
_SOURCE = re.compile(r" \([^()]*[/\\][^()]*\)")


class BundleError(RuntimeError):
    """A side could not be built into the bundle."""


@dataclass(frozen=True, slots=True)
class Side:
    """One revision of the comparison.

    Attributes:
        name: ``before``, ``after``, a floor rebuild or a recheck rebuild.
        rev: The git revision.
        src_dir: Where the revision is extracted and built, under the repo.
        overlay_to: The gungraun version the overlay moves this side to.
        generated_lock: The lockfile generated for a revision that commits
            none, empty when it commits one or isn't a cargo tree.

    """

    name: str
    rev: str
    src_dir: str = SRC_DIR
    overlay_to: str = ""
    generated_lock: str = ""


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


def _committed(repo: Path, rev: str, name: str) -> str | None:
    shown = run_cmd(
        ["git", "show", f"{rev}:{name}"], check=False, capture=True, cwd=repo
    )
    return (shown.stdout or "") if shown.returncode == 0 else None


def generate_lock(repo: Path, rev: str) -> str:
    """Return the lockfile cargo generates for ``rev``, empty when it commits one.

    A revision with no Cargo.toml at its root isn't a cargo tree and gets none.

    Raises:
        BundleError: Cargo can't generate one.

    """
    if _committed(repo, rev, LOCK) is not None:
        return ""
    if _committed(repo, rev, "Cargo.toml") is None:
        return ""
    tree = repo / f"{SRC_DIR}-lock"
    try:
        extract(repo, rev, tree)
        result = run_cmd(
            ["cargo", "generate-lockfile"], check=False, capture=True, cwd=tree
        )
        if result.returncode != 0:
            raise BundleError(
                f"{rev} commits no {LOCK} and cargo can't generate one\n"
                f"{(result.stderr or '')[-1000:]}"
            )
        return (tree / LOCK).read_text(encoding="utf-8")
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def _dated_now(member: tarfile.TarInfo, dest: str) -> tarfile.TarInfo:
    """Apply the ``data`` filter and give the file the current time."""
    return tarfile.data_filter(member, dest).replace(mtime=time.time(), deep=False)


def extract(repo: Path, rev: str, dest: Path) -> str:
    """Replace ``dest`` with the tree at ``rev`` and return the full commit id.

    Files take the time of extraction. Cargo reuses a build newer than its
    sources, and its build directory can outlive ``dest``, so a commit's own
    time would keep the other revision's binary.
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
    # _dated_now applies the "data" filter, which refuses absolute paths, ".." and
    # links out.
    # nosemgrep: trailofbits.python.tarfile-extractall-traversal.tarfile-extractall-traversal
    with tarfile.open(tar_path) as tar:
        tar.extractall(dest, filter=_dated_now)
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
    """Build a gungraun bench in ``tree`` and copy its executable to ``dest``.

    Raises:
        BundleError: The build failed, or cargo returned an executable older
            than ``tree``, which another revision or run built.

    """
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
    # gungraun bakes GUNGRAUN_RUNNER into the binary at compile time, and a bundle
    # runs its own runner from PATH on whatever host reads it.
    result = run_cmd(
        cmd, check=False, capture=True, cwd=tree, unset=(gungraun.RUNNER_ENV,)
    )
    if result.returncode != 0:
        raise BundleError(
            f"{source.name}: cargo bench --no-run failed\n{(result.stderr or '')[-2000:]}"
        )
    built = _executable(result.stdout or "", source.target)
    if built.stat().st_mtime < (tree / "Cargo.toml").stat().st_mtime:
        raise BundleError(
            f"{source.name}: cargo reused {built}, built before this revision was "
            "extracted"
        )
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, dest / source.name)


def harness(lock_text: str) -> tuple[str, str]:
    """Return the harness package and version a Cargo.lock resolves, empty when none.

    Raises:
        BundleError: The lockfile resolves more than one, under either name.

    """
    found = {
        (name, version)
        for name, version, _ in lock_packages(lock_text)
        if name in HARNESSES
    }
    if len(found) > 1:
        listed = sorted(f"{name} {version}" for name, version in found)
        raise BundleError(f"the lockfile resolves several harnesses: {listed}")
    return found.pop() if found else ("", "")


def build_proof(tree: Path, profile: str, dest: Path) -> tuple[str, str]:
    """Build the harness's ``proof`` bench into ``dest/proof`` if the lockfile has it.

    The proof gets its own runner when the side built none for its sources. A
    failed proof never fails the bundle.

    Returns:
        The harness version, empty when the tree isn't on the harness, and why
        the proof didn't build, empty when it did.

    """
    lock = tree / LOCK
    if not lock.is_file():
        return "", ""
    package, version = "", ""
    try:
        package, version = harness(lock.read_text(encoding="utf-8"))
        if not version:
            return "", ""
        proof = Source(kind="gungraun", name=PROOF, package=package, target=PROOF)
        build_gungraun(tree, proof, profile, dest / PROOF)
        if not (
            dest / "runner" / gungraun.RUNNER
        ).is_file() and gungraun.install_runner(tree, copy_to=dest / PROOF):
            raise BundleError(f"no gungraun-runner for {package}'s proof bench")
    except (BundleError, OSError) as exc:
        shutil.rmtree(dest / PROOF, ignore_errors=True)
        return version or HARNESS, f"the proof didn't build: {exc}"
    return version, ""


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


@contextmanager
def run_dir(out: Path, side: str) -> Generator[Path]:
    """Move a side to ``out/running`` while it runs, then back."""
    running = out / RUN_DIR
    (out / side).rename(running)
    try:
        yield running
    finally:
        running.rename(out / side)


def restore_run_dir(out: Path) -> None:
    """Move back a side that a killed run left in ``out/running``."""
    running = out / RUN_DIR
    if running.is_dir():
        manifest = json.loads((running / MANIFEST).read_text(encoding="utf-8"))
        running.rename(out / manifest["side"])


def missing_lock(directory: Path) -> bool:
    """Say whether a side built from a cargo tree lacks its effective lockfile."""
    manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    cargo = manifest.get("lockfile") or manifest.get("feature_digests")
    return bool(cargo) and not (directory / LOCK).is_file()


def _toml(path: Path) -> dict[str, Any]:
    """Return the file's table, empty when it's absent or cargo couldn't read it."""
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return {}


def _cargo_config(tree: Path) -> dict[str, Any]:
    folder = tree / ".cargo"
    return _toml(folder / "config") or _toml(folder / "config.toml")


def profile_settings(tree: Path, profile: str) -> dict[str, Any]:
    """Return the profile's opt-level, lto and codegen-units as cargo resolves them.

    ``.cargo/config.toml`` overrides Cargo.toml key by key, and a setting neither
    names comes down the profile's ``inherits`` chain to cargo's own default.
    """
    manifest = _toml(tree / "Cargo.toml").get("profile", {})
    config = _cargo_config(tree).get("profile", {})
    settings: dict[str, Any] = {}
    name, seen = profile, set[str]()
    while name not in seen:
        seen.add(name)
        table = {**manifest.get(name, {}), **config.get(name, {})}
        for key in _RELEASE_PROFILE:
            if key in table:
                settings.setdefault(key, table[key])
        name = table.get("inherits") or {"bench": "release", "test": "dev"}.get(
            name, name
        )
    defaults = _DEV_PROFILE if name == "dev" else _RELEASE_PROFILE
    return {key: settings.get(key, value) for key, value in defaults.items()}


def config_rustflags(tree: Path) -> dict[str, Any]:
    """Return the ``rustflags`` the tree's cargo config sets, by table.

    Empty when the environment sets them, because cargo then reads no config.
    """
    if "CARGO_ENCODED_RUSTFLAGS" in os.environ or "RUSTFLAGS" in os.environ:
        return {}
    cargo = _cargo_config(tree)
    tables = {"build": cargo.get("build", {})}
    tables |= {f"target.{k}": v for k, v in cargo.get("target", {}).items()}
    return {
        name: table["rustflags"]
        for name, table in tables.items()
        if isinstance(table, Mapping) and "rustflags" in table
    }


def _provenance(tree: Path, profile: str) -> dict[str, Any]:
    rustc = run_cmd(["rustc", "-vV"], check=False, capture=True, cwd=tree)
    lock = tree / LOCK
    return {
        "rustc": (rustc.stdout or "").strip(),
        "rustflags": os.environ.get("RUSTFLAGS", ""),
        "config_rustflags": config_rustflags(tree),
        "profile": profile,
        "profile_settings": profile_settings(tree, profile),
        "cargo_lock": hashlib.sha256(lock.read_bytes()).hexdigest()
        if lock.is_file()
        else "",
    }


def feature_set_digest(tree_text: str) -> str:
    """Return a sha256 of each package name's resolved features, versions left out.

    ``tree_text`` is ``cargo tree -e features --prefix none`` output, so a
    version-only ``cargo update`` doesn't move the digest, and neither does
    a path or git source.
    """
    entries = {
        _SOURCE.sub("", _VERSION.sub("", _REPEAT_MARK.sub("", line))).strip()
        for line in tree_text.splitlines()
    }
    entries.discard("")
    return hashlib.sha256("\n".join(sorted(entries)).encode()).hexdigest()


def _feature_digest(tree: Path, source: Source) -> str:
    """Return the source's feature set digest, empty if cargo can't resolve it."""
    graph = run_cmd(
        [
            "cargo",
            "tree",
            "-e",
            "features",
            "--prefix",
            "none",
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
    return feature_set_digest(graph.stdout or "")


def selection_dir(
    packages: Sequence[Mapping[str, Any]], root: Path, source: Source
) -> Path | None:
    """Return the path, relative to ``root``, holding a source's bench target.

    A member crate's whole directory. For a package at the root it is the
    target alone, ``benches/<target>`` or its single file, because the root
    package's other bench targets share ``benches``. None when cargo's metadata
    lists no such target inside ``root``.
    """
    for package in packages:
        if package["name"] != source.package:
            continue
        crate = Path(package["manifest_path"]).parent.resolve()
        for target in package["targets"]:
            if target["name"] != source.target or "bench" not in target["kind"]:
                continue
            src = Path(target["src_path"])
            where = crate if crate != root else src
            if where == src and src.name == "main.rs":
                where = src.parent
            try:
                return where.resolve().relative_to(root)
            except ValueError:
                return None
    return None


def selection_trees(
    repo: Path, commit: str, tree: Path, sources: Sequence[Source]
) -> dict[str, str | None]:
    """Return each source's git tree id of its bench target's directory.

    The reader compares the two sides' ids to tell whether the code that selects
    the fixture records changed. A command source, or one cargo or git can't
    resolve, gets None.
    """
    trees: dict[str, str | None] = {s.name: None for s in sources}
    if not any(s.kind == "gungraun" for s in sources):
        return trees
    metadata = run_cmd(
        ["cargo", "metadata", "--no-deps", "--format-version", "1"],
        check=False,
        capture=True,
        cwd=tree,
    )
    if metadata.returncode != 0:
        return trees
    packages = json.loads(metadata.stdout)["packages"]
    for source in sources:
        if source.kind != "gungraun":
            continue
        where = selection_dir(packages, tree.resolve(), source)
        if where is None:
            continue
        path = "" if where == Path() else where.as_posix()
        tree_id = run_cmd(
            ["git", "rev-parse", "--verify", f"{commit}:{path}"],
            check=False,
            capture=True,
            cwd=repo,
        )
        if tree_id.returncode == 0:
            trees[source.name] = tree_id.stdout.strip()
    return trees


def baseline_reads(side: Path) -> list[str]:
    """Return the reads files ``side``'s baseline TSV names, relative to ``side``.

    One per ``run_id``, whether or not the file exists. Empty without a TSV.
    """
    tsv = side / BASELINE_TSV
    if not tsv.is_file():
        return []
    run_ids = {r.get("run_id", "") for r in bench_tsv.read_rows(tsv)} - {""}
    reads = Path(BASELINE_TSV).parent / READS_DIR
    return [(reads / f"{run_id}.json").as_posix() for run_id in sorted(run_ids)]


def build_side(repo: Path, side: Side, out: Path) -> None:
    """Build every bench source of one revision into ``out/<side>``."""
    tree = repo / side.src_dir
    commit = extract(repo, side.rev, tree)
    block = side_block(tree)
    dest = out / side.name
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    # The reads files carry the cold calibration a later run of the bundle needs.
    for saved in (".hyperi-ci.yaml", BASELINE_TSV, *baseline_reads(tree)):
        if (tree / saved).is_file():
            (dest / saved).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tree / saved, dest / saved)
    lock = tree / LOCK
    if side.generated_lock:
        lock.write_text(side.generated_lock, encoding="utf-8", newline="\n")
    origin = "generated" if side.generated_lock else "committed"
    overlay = ""
    if lock.is_file():
        shutil.copy2(lock, dest / ORIGINAL_LOCK)
        if side.overlay_to:
            old = gungraun_version(lock.read_text(encoding="utf-8"))
            apply_overlay(tree, side.overlay_to)
            overlay = f"gungraun {old} -> {side.overlay_to}"
            info(f"  bench table: {side.name} builds with the overlay {overlay}")
        # Written after generation and the overlay: what every build below locks to.
        shutil.copy2(lock, dest / LOCK)
    else:
        origin = ""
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
    proof, proof_error = (
        build_proof(tree, block.profile, dest) if side.name == "after" else ("", "")
    )
    fixtures = ""
    if block.fixtures and (tree / block.fixtures).is_dir():
        shutil.copytree(tree / block.fixtures, dest / "fixtures")
        fixtures = fingerprint(dest / "fixtures")
    manifest = {
        "side": side.name,
        "repo": repo.name,
        "proof": proof,
        "proof_error": proof_error,
        "rev": side.rev,
        "commit": commit,
        "runner": runner,
        "gungraun": resolved,
        "lockfile": origin,
        "overlay": overlay,
        "feature_digests": feature_digests,
        "fixtures": fixtures,
        "selection_trees": selection_trees(repo, commit, tree, block.sources),
        "sources": [s.name for s in block.sources],
        "provenance": _provenance(tree, block.profile),
    }
    (dest / MANIFEST).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    write_sums(dest)


def same_builds(before: Path, after: Path) -> list[str]:
    """Return each source whose build is byte for byte the same on both sides."""
    names = []
    for built in sorted([*(before / "bin").glob("*"), *(before / "cmd").glob("*")]):
        other = after / built.relative_to(before)
        if built.is_dir():
            same = other.is_dir() and fingerprint(built) == fingerprint(other)
        else:
            same = other.is_file() and built.read_bytes() == other.read_bytes()
        if same:
            names.append(built.name)
    return names


def plan_sides(
    repo: Path,
    before: str,
    after: str,
    *,
    build_floor: bool = False,
    recheck: bool = False,
) -> list[Side]:
    """Return the sides to build, with the overlay on the older gungraun side.

    A revision that commits no lockfile gets one generated here, so every side
    built from it resolves the same versions. Each recheck side builds like the
    side it rechecks, in one path the others don't use.

    Raises:
        BundleError: A lockfile doesn't parse, is ambiguous, or can't be generated.

    """
    generated = {rev: generate_lock(repo, rev) for rev in {before, after}}
    locks = [
        generated[rev] or _committed(repo, rev, LOCK) or "" for rev in (before, after)
    ]
    try:
        needs, version = overlay_target(*(gungraun_version(lock) for lock in locks))
    except tomllib.TOMLDecodeError as exc:
        raise BundleError(f"a Cargo.lock doesn't parse: {exc}") from exc
    sides = [
        Side(
            name,
            rev,
            overlay_to=version if needs == name else "",
            generated_lock=generated[rev],
        )
        for name, rev in zip(SIDES, (before, after), strict=True)
    ]
    if build_floor:
        sides += [
            Side(
                name,
                before,
                f"{SRC_DIR}-{name}",
                sides[0].overlay_to,
                sides[0].generated_lock,
            )
            for name in FLOOR_SIDES
        ]
    if recheck:
        sides += [
            Side(
                name,
                side.rev,
                f"{SRC_DIR}-recheck",
                side.overlay_to,
                side.generated_lock,
            )
            for name, side in zip(RECHECK_SIDES, sides[:2], strict=True)
        ]
    return sides


def build_only(
    repo: Path,
    before: str,
    after: str,
    out: Path,
    *,
    build_floor: bool = False,
    recheck: bool = False,
) -> int:
    """Build both revisions, and the floor and recheck rebuilds asked for, into ``out``.

    A recheck reads the build floor, so it needs the floor rebuilds.
    """
    if recheck and not build_floor:
        error(
            "  bench table: --recheck needs --build-floor, its label reads that floor"
        )
        return 1
    sides: list[Side] = []
    try:
        sides = plan_sides(
            repo, before, after, build_floor=build_floor, recheck=recheck
        )
        for side in sides:
            build_side(repo, side, out)
    except BundleError as exc:
        error(f"  bench table: {exc}")
        return 1
    finally:
        for src_dir in {SRC_DIR, f"{SRC_DIR}-lock", *(side.src_dir for side in sides)}:
            shutil.rmtree(repo / src_dir, ignore_errors=True)
    # Legitimate where the change is outside the bench's code, so not a failure.
    if before != after:
        for name in same_builds(*(out / side for side in SIDES)):
            warn(
                f"  bench table: {name} builds to the same binary at {before} and "
                f"{after}, so its rows can only read no change"
            )
    # Rebuilds left by an earlier run would be read as this one's.
    stale = (() if build_floor else FLOOR_SIDES) + (() if recheck else RECHECK_SIDES)
    for name in (RUN_DIR, *stale):
        shutil.rmtree(out / name, ignore_errors=True)
    success(f"  bench table: {len(sides)} side(s) built into {out}")
    return 0
