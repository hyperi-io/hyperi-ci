# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/release.py
# Purpose:   Rust release handler (crates.io)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Rust release handler -- checks and packages a crate, then publishes it.

``prepare`` runs everything that executes the crate's own code
(cargo-semver-checks, ``cargo package``) before any tag is cut. ``run``
uploads, and classifies the crate itself even when prepared, so a forged
``prepared.json`` cannot put a binary application on crates.io. A workspace with
an application publishes only the crates whose manifest names crates.io.

cargo cannot publish a ``.crate`` it did not pack, so the upload repackages
with ``--no-verify``, which runs no build script. Upload cargo calls run from
an empty directory with ``--manifest-path``, because ``.cargo/config.toml``
and ``rust-toolchain.toml`` in the working directory can name a program to run.

A workspace with more than one crate for crates.io is packed and published
with ``--workspace``, which cargo runs in dependency order.
"""

import json
import os
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from hyperi_ci import release_prepare
from hyperi_ci.common import (
    URL_ERRORS,
    error,
    group,
    info,
    resolve_release_version,
    run_cmd,
    success,
    url_read,
    warn,
)
from hyperi_ci.config import CIConfig
from hyperi_ci.languages._build_common import run_destinations
from hyperi_ci.languages.rust import bindings, semver_checks
from hyperi_ci.languages.rust.build import binary_targets, stamp_manifest

CRATE_FACT = "crate"


# Every target kind cargo-semver-checks can compare.
_LIBRARY_KINDS = {"lib", "rlib", "dylib", "cdylib", "staticlib", "proc-macro"}


class CargoMetadataError(Exception):
    """``cargo metadata`` failed, so whether there is a crate is unknown."""


def _sync_cargo_toml_version(version: str) -> bool:
    """Stamp the committed Cargo.toml to the release version before publish.

    Uses the build's `stamp_manifest` so the two stamps cannot drift.
    Returns False only if there is no Cargo.toml.
    """
    if not Path("Cargo.toml").exists():
        error("Cargo.toml not found")
        return False
    stamp_manifest(version, Path.cwd())
    return True


def _cargo_away(root: Path, args: list[str], **kwargs: Any) -> Any:
    """Run ``cargo <args> --manifest-path <root>/Cargo.toml`` from an empty directory."""
    with tempfile.TemporaryDirectory(prefix="hyperi-ci-cargo-") as away:
        return run_cmd(
            ["cargo", *args, "--manifest-path", str(root / "Cargo.toml")],
            cwd=away,
            check=False,
            **kwargs,
        )


def _metadata(root: Path) -> dict[str, Any]:
    """Return ``cargo metadata --no-deps`` for the workspace at ``root``.

    Raises:
        CargoMetadataError: cargo could not answer.

    """
    try:
        result = _cargo_away(
            root, ["metadata", "--no-deps", "--format-version=1"], capture=True
        )
    except OSError as exc:
        raise CargoMetadataError(f"cargo could not run: {exc}") from exc
    if result.returncode != 0:
        raise CargoMetadataError((result.stderr or "").strip()[-500:])
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise CargoMetadataError(f"unreadable cargo metadata: {exc}") from exc


def crates_io_packages(meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the workspace packages crates.io takes: no ``publish`` key, or one naming it."""
    return [
        package
        for package in meta.get("packages", [])
        if package.get("publish") is None or "crates-io" in package["publish"]
    ]


def registry_crates(meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the packages this workspace publishes to crates.io.

    An application leaves ``publish`` unset too, so beside a default binary only
    ``publish = ["crates-io"]`` counts, as in a ``cargo install`` command's manifest.
    """
    packages = crates_io_packages(meta)
    if binary_targets(meta):
        return [package for package in packages if package.get("publish")]
    return packages


def _selection(meta: dict[str, Any]) -> list[str]:
    """Return the cargo args naming the crates to pack, none for a single crate.

    ``--workspace`` would take in the application's own crates, so those
    workspaces name each package.
    """
    packages = registry_crates(meta)
    if binary_targets(meta):
        return [arg for package in packages for arg in ("-p", package["name"])]
    return ["--workspace"] if len(packages) > 1 else []


def _on_crates_io(name: str, version: str) -> bool:
    """Say whether crates.io already has ``name`` at ``version``.

    An unreachable API answers False, so cargo makes the call and its
    "already exists" is caught as on a single crate.
    """
    request = urllib.request.Request(
        f"https://crates.io/api/v1/crates/{name}/{version}",
        headers={"User-Agent": "hyperi-ci (https://github.com/hyperi-io/hyperi-ci)"},
    )
    try:
        url_read(request, timeout=20)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            warn(f"  crates.io lookup of {name} {version} failed: HTTP {exc.code}")
        return False
    except URL_ERRORS as exc:
        warn(f"  crates.io lookup of {name} {version} failed: {exc}")
        return False
    return True


def workspace_publish_args(
    packages: list[dict[str, Any]],
    published: Callable[[str, str], bool],
    *,
    by_name: bool = False,
) -> list[str] | None:
    """Return the ``cargo publish`` args for a multi-crate workspace.

    cargo publishes the members in dependency order. A member already on
    crates.io at its version is excluded, so a re-run after a partial publish
    finishes the rest.

    Args:
        packages: From :func:`registry_crates`.
        published: Answers whether crates.io has a name at a version.
        by_name: Name each crate rather than publish the whole workspace.

    Returns:
        The args, or None when every member is already published.

    """
    done = [p["name"] for p in packages if published(p["name"], p["version"])]
    if len(done) == len(packages):
        return None
    for name in done:
        info(f"  {name} is already on crates.io at this version (skipping)")
    flags = ["--allow-dirty", "--no-verify"]
    if by_name:
        left = [p["name"] for p in packages if p["name"] not in done]
        return ["publish", *flags, *(arg for name in left for arg in ("-p", name))]
    excluded = (arg for name in done for arg in ("--exclude", name))
    return ["publish", "--workspace", *flags, *excluded]


def _publishes_crate(config: CIConfig, meta: dict[str, Any]) -> bool:
    """Say whether this project ships a crate to a registry at all."""
    if binary_targets(meta) and not registry_crates(meta):
        info(
            "Binary application -- skipping crate registry publish (a crate that "
            'should go to crates.io sets publish = ["crates-io"])'
        )
        info("Binary artifacts will be uploaded by the generic binary publisher")
        return False
    if not config.destination_for("cargo"):
        info("No Rust publish destinations configured")
        return False
    if not registry_crates(meta):
        info("Every crate sets publish = false -- skipping crate registry publish")
        return False
    return True


def package_cmd(config: CIConfig, root: Path) -> list[str] | None:
    """Return the ``cargo package`` call for the crates this project publishes.

    Prepare release runs it, and Rust Quality runs it on every push.

    Returns:
        The command, or None when no crate goes to a registry.

    Raises:
        CargoMetadataError: See :func:`_metadata`.

    """
    meta = _metadata(root)
    if not _publishes_crate(config, meta):
        return None
    # --no-verify matches the upload, which builds nothing and runs no build script.
    return ["cargo", "package", "--allow-dirty", "--no-verify", *_selection(meta)]


def library_crates(config: CIConfig, root: Path) -> list[str]:
    """Return the names of the library crates this project publishes.

    Raises:
        CargoMetadataError: See :func:`_metadata`.

    """
    meta = _metadata(root)
    if not _publishes_crate(config, meta):
        return []
    return [
        package["name"]
        for package in registry_crates(meta)
        if any(_LIBRARY_KINDS & set(t["kind"]) for t in package["targets"])
    ]


def _stamp_and_check(config: CIConfig) -> int:
    """Stamp Cargo.toml, then compare the public API with the last release.

    The order is required: before the stamp, semver-checks compares the last
    release against itself and passes vacuously (issue #186).
    """
    version = resolve_release_version()
    if version:
        info(f"Publishing version {version}")
        if not _sync_cargo_toml_version(version):
            return 1
    else:
        warn(
            "No release version resolved -- publishing with existing Cargo.toml version"
        )
    try:
        crates = library_crates(config, Path.cwd())
    except CargoMetadataError as exc:
        error(f"cargo metadata failed, so the crates cannot be listed: {exc}")
        return 1
    with group("Public API compatibility"):
        return semver_checks.run(config, crates)


def prepare(config: CIConfig, out_dir: Path) -> tuple[int, dict[str, Any]]:
    """Run the crate checks that execute repo code, in the job with no secrets.

    Args:
        config: Merged CI configuration.
        out_dir: Prepared directory (unused: cargo cannot publish a prepared
            .crate, so nothing is carried but the decision).

    Returns:
        Exit code, and whether the upload has a crate to publish.

    """
    del out_dir
    try:
        cmd = package_cmd(config, Path.cwd())
    except CargoMetadataError as exc:
        error(f"cargo metadata failed, so the crate cannot be classified: {exc}")
        return 1, {}
    if cmd is None:
        return 0, {CRATE_FACT: False}
    if _stamp_and_check(config) != 0:
        return 1, {}
    with group("Package crate"):
        result = run_cmd(cmd, check=False)
        if result.returncode != 0:
            error("cargo package failed -- nothing is tagged or published")
            return result.returncode, {}
    return 0, {CRATE_FACT: True}


def _publish_crates_io(root: Path) -> int:
    """Publish the crate at ``root`` to crates.io without running its code.

    Requires CARGO_REGISTRY_TOKEN.

    Returns:
        Exit code (0 = success).

    """
    if not os.environ.get("CARGO_REGISTRY_TOKEN"):
        error("CARGO_REGISTRY_TOKEN not set -- cannot publish to crates.io")
        return 1

    try:
        meta = _metadata(root)
    except CargoMetadataError as exc:
        error(f"cargo metadata failed, so the crates cannot be listed: {exc}")
        return 1
    packages = registry_crates(meta)
    by_name = bool(binary_targets(meta))
    args: list[str] | None = ["publish", "--allow-dirty", "--no-verify"]
    if by_name or len(packages) > 1:
        args = workspace_publish_args(packages, _on_crates_io, by_name=by_name)
        if args is None:
            warn("  Every crate is already on crates.io at this version (skipping)")
            return 0
    result = _cargo_away(root, args, capture=True)
    if result.returncode != 0:
        if "already exists" in result.stderr:
            warn("  Crate version already exists on crates.io (skipping)")
            return 0
        error("crates.io publish failed")
        if result.stderr:
            error(result.stderr)
        return result.returncode

    success("Published to crates.io")
    return 0


def run(config: CIConfig, extra_env: dict[str, str] | None = None) -> int:
    """Upload a library crate to its registries, then any opted-in Python wheels.

    With ``HYPERCI_RELEASE_PREPARED`` set this only classifies, stamps and
    publishes. Without it the checks run here first, beside the token.

    Args:
        config: Merged CI configuration.
        extra_env: Additional environment variables.

    Returns:
        Exit code (0 = success).

    """
    ok, prepared = release_prepare.load_or_report("run release")
    if not ok:
        return 1

    root = Path.cwd()
    rc = _publish_crate(config, root, prepared)
    if rc != 0:
        return rc
    return bindings.publish(config, root, resolve_release_version() or "")


def _publish_crate(
    config: CIConfig, root: Path, prepared: release_prepare.Prepared | None
) -> int:
    """Upload the crate when it is a library with a registry destination."""
    try:
        publishes = _publishes_crate(config, _metadata(root))
    except CargoMetadataError as exc:
        error(f"cargo metadata failed, so the crate cannot be classified: {exc}")
        return 1
    if not publishes:
        return 0

    if prepared is not None:
        if prepared.facts.get(CRATE_FACT) is not True:
            error(
                "This is a library crate with a registry destination, but the "
                "prepare job did not check and package it -- refusing to publish"
            )
            return 1
        version = resolve_release_version()
        if version and not _sync_cargo_toml_version(version):
            return 1
    elif _stamp_and_check(config) != 0:
        return 1

    destinations = config.destination_for("cargo")
    info(f"Publishing Rust crate to: {', '.join(destinations)}")
    return run_destinations(
        destinations,
        {"crates-io": ("Publish: crates.io", lambda: _publish_crates_io(root))},
        "Rust",
    )
