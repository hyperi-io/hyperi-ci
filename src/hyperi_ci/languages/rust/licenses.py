# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/licenses.py
# Purpose:   Rust dependency-licence gate (cargo metadata -> licence policy)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Rust dependency-licence gate.

A crate is shipped when ``cargo tree`` lists it through normal, non-proc-macro
edges for one of the build's targets, so dev and build dependencies, proc-macros
and crates for other platforms are not judged. ``cargo metadata`` supplies each
crate's exact SPDX ``license`` expression and its files. Every shipped crate is
linked into the binary, so it is judged as ``static``.
"""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from hyperi_ci.build_targets import ci_targets
from hyperi_ci.common import error, info, run_cmd, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.quality_common import emit_tool_output, resolve_tool_mode
from hyperi_ci.languages.rust.targets import cargo_metadata
from hyperi_ci.license_rules import load_rules
from hyperi_ci.quality.dep_licenses import (
    Finding,
    Mode,
    NoticeEntry,
    Override,
    Policy,
    PolicyError,
    blocking,
    fail,
    find_override,
    judge,
    load_settings,
    notice_entry,
    notices_text,
    own_and_copied,
    project_path,
    quote,
)
from hyperi_ci.quality.licence_files import (
    PackageFiles,
    is_text,
    named_texts,
    owned,
    package_files,
    read_texts,
)
from hyperi_ci.quality.vendored_licenses import finish_with_copied_in, scan
from hyperi_ci.repo_path import checkout_root

# Every feature, so a crate only a release build turns on is judged too.
_METADATA = [
    "cargo",
    "metadata",
    "--format-version",
    "1",
    "--locked",
    "--all-features",
]

_SLASH = re.compile(r"\s*/\s*")


class CratesUnreadError(Exception):
    """cargo could not say which crates a build links."""


def _for_manifest(cmd: Sequence[str], manifest: Path | None) -> list[str]:
    """Point a cargo call at ``manifest``, ``--locked`` only if it has its own lock.

    maturin builds a binding with no lock too, and cargo writes one then.
    """
    if manifest is None:
        return list(cmd)
    locked = manifest.with_name("Cargo.lock").is_file()
    kept = [arg for arg in cmd if locked or arg != "--locked"]
    return [*kept, "--manifest-path", str(manifest)]


def tree_command(target: str) -> list[str]:
    """Return the cargo tree call listing what a build for ``target`` links."""
    return [
        "cargo",
        "tree",
        "--locked",
        "--workspace",
        "--all-features",
        "--edges",
        "normal,no-proc-macro",
        "--target",
        target,
        "--prefix",
        "none",
        "--format",
        "{p}",
        "--color",
        "never",
    ]


def tree_packages(text: str) -> set[tuple[str, str]]:
    """Return the ``(name, version)`` of every package a cargo tree listing names.

    Args:
        text: ``cargo tree --prefix none --format {p}`` output, where each line
            starts ``name vX.Y.Z``.

    Returns:
        The packages, version without its ``v``.

    """
    found: set[tuple[str, str]] = set()
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[1].startswith("v"):
            found.add((fields[0], fields[1][1:]))
    return found


def shipped_packages(
    metadata: Mapping[str, Any], linked: set[tuple[str, str]]
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    """Return the packages the build links, third-party and then the workspace's.

    cargo tree resolves features and platforms the way a build does, which
    cargo metadata's graph does not: it merges dev-dependency features, keeps
    optional crates only a weak ``dep?/feature`` names, and covers every
    platform.

    Args:
        metadata: ``cargo metadata --format-version 1`` output, for each
            package's licence fields and files.
        linked: :func:`tree_packages` over every build target.

    Returns:
        The third-party packages, and the workspace members, each in id order.

    """
    members = set(metadata.get("workspace_members", []))
    packages = sorted(
        (
            p
            for p in metadata.get("packages", [])
            if (p["name"], p["version"]) in linked
        ),
        key=lambda p: p["id"],
    )
    return (
        [p for p in packages if p["id"] not in members],
        [p for p in packages if p["id"] in members],
    )


def crate_files(package: Mapping[str, Any]) -> PackageFiles:
    """Return the licence and notice files a crate ships, its ``license-file`` first.

    A registry crate holds all it ships. A git or path crate may quote its
    checkout too, and any crate our repo.
    """
    name = str(package.get("name"))
    crate_dir = Path(package["manifest_path"]).parent
    from_registry = str(package.get("source") or "").startswith(("registry", "sparse"))
    owners = [crate_dir if from_registry else checkout_root(crate_dir), checkout_root()]
    files = package_files(crate_dir, name, owners)
    declared = crate_dir / str(package.get("license_file") or "")
    if not (
        declared.is_file() and owned(declared, owners, name) and is_text(declared, name)
    ):
        return files
    return replace(
        files,
        licences=[declared, *(p for p in files.licences if p != declared)],
        folder=[p for p in files.folder if p != declared],
    )


def from_our_repo(package: Mapping[str, Any], policy: Policy) -> bool:
    """Return True when cargo fetched the crate from one of the policy's own repos.

    Cargo records the source itself, so a crate can't claim one it lacks.
    """
    source = str(package.get("source") or "")
    return any(
        re.match(
            rf"git\+(https://|ssh://git@){re.escape(org)}/[\w-][\w.-]*([?#]|$)",
            source,
            re.I,
        )
        for org in policy.first_party_repos
    )


def findings_for(
    packages: Sequence[Mapping[str, Any]],
    policy: Policy,
    overrides: Sequence[Override],
) -> list[Finding]:
    """Judge each shipped crate as a static link.

    Args:
        packages: The shipped packages from ``cargo metadata``.
        policy: The effective policy.
        overrides: The repo's per-dependency answers.

    Returns:
        One finding per crate.

    """
    findings = []
    for package in packages:
        name, version = str(package["name"]), str(package["version"])
        override = find_override(overrides, "crates", name, version)
        if override is not None:
            raw, source, evidence = override.licence, "override", override.reason
        else:
            raw, source, evidence = package.get("license"), "metadata", "license"
            if raw:
                # crates.io reads the legacy `MIT/Apache-2.0` form as an OR.
                raw = _SLASH.sub(" OR ", str(raw))
        ours = override is None and from_our_repo(package, policy)
        spdx, verdict, obligations, rule = judge(
            raw, Mode.STATIC, policy, override=ours or override is not None
        )
        if ours and rule == "first-party":
            evidence = f"license, from {package['source']}"
        if rule == "undeclared":
            files = crate_files(package).licences
            if files:
                source = "license-file"
                evidence = f"{project_path(files[0])}: {quote(read_texts(files))}"
        findings.append(
            Finding(
                "crates",
                name,
                version,
                spdx,
                source,
                evidence,
                Mode.STATIC,
                verdict,
                obligations,
                rule,
            )
        )
    return findings


def notice_entries(
    packages: Sequence[Mapping[str, Any]], findings: Sequence[Finding]
) -> list[NoticeEntry]:
    """Pair each finding with the licence and notice texts in its crate."""
    by_key = {(str(p["name"]), str(p["version"])): p for p in packages}
    entries = []
    for finding in findings:
        package = by_key.get((finding.name, finding.version))
        if package is None:
            entries.append(NoticeEntry(finding, None, None))
            continue
        entries.append(notice_entry(finding, crate_files(package)))
    return entries


def own_entries(
    packages: Sequence[Mapping[str, Any]], policy: Policy
) -> list[NoticeEntry]:
    """Return the third-party texts our own linked crates and repo root keep.

    The root's are listed once, under the first crate by name.
    """
    root = checkout_root()
    shared = package_files(root, root.name, [root]).folder
    ours = load_rules().own
    listed: set[Path] = set()
    entries = []
    for package in sorted(packages, key=lambda p: str(p["name"])):
        files = crate_files(package)
        files = replace(files, folder=[*files.folder, *shared])
        shared = ()
        (finding,) = findings_for([package], policy, [])
        _own, copied = own_and_copied(files, finding.spdx)
        copied = [
            path
            for path in copied
            if path.stem not in ours and path.resolve() not in listed
        ]
        listed.update(path.resolve() for path in copied)
        texts = named_texts(dict.fromkeys(copied), files.root)
        if texts:
            text = f"Third-party texts in this source:\n\n{texts}"
            # Our own licence's obligations are not a dependency's.
            entries.append(NoticeEntry(replace(finding, obligations=()), text, None))
    return entries


def linked_crates(
    targets: Sequence[str], manifest: Path | None = None
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    """Return the crates a build for any of ``targets`` links.

    Args:
        targets: Rust target triples.
        manifest: The Cargo.toml to read, default the current directory's.

    Returns:
        The ``cargo metadata`` packages of the third-party crates, and of the
        workspace's own.

    Raises:
        CratesUnreadError: cargo is not installed, or one of its calls failed.

    """
    # The no-deps metadata in targets.py has no dependency graph.
    try:
        result = run_cmd(_for_manifest(_METADATA, manifest), check=False, capture=True)
    except OSError as exc:
        raise CratesUnreadError("cargo is not installed, nothing checked") from exc
    if result.returncode != 0:
        emit_tool_output("cargo metadata", result.stderr)
        raise CratesUnreadError("cargo metadata failed, nothing checked")
    linked: set[tuple[str, str]] = set()
    for target in targets:
        cmd = _for_manifest(tree_command(target), manifest)
        tree = run_cmd(cmd, check=False, capture=True)
        if tree.returncode != 0:
            emit_tool_output("cargo tree", tree.stderr)
            raise CratesUnreadError(f"cargo tree for {target} failed")
        linked |= tree_packages(tree.stdout)
    info(f"  dep licences: crates linked for {', '.join(targets)}")
    return shipped_packages(json.loads(result.stdout), linked)


def binding_notices(
    config: CIConfig, manifest: Path, targets: Sequence[str]
) -> str | None:
    """Return THIRD-PARTY-NOTICES for a Python binding's wheels.

    A binding is usually its own cargo workspace, which the gate's read of the
    repo root never sees. A held licence is a warning here, as it is for the
    binaries' notices.

    Args:
        config: Merged CI configuration.
        manifest: The binding's Cargo.toml.
        targets: Every Rust target its wheels are built for.

    Returns:
        The text, or None when the crates or the repo's settings were not read.

    """
    try:
        policy, overrides = load_settings(config)
        packages, own = linked_crates(targets, manifest)
        _copied, copied_entries, problems = scan(config, policy)
    except (PolicyError, CratesUnreadError) as exc:
        error(f"  dep licences: {exc}")
        return None
    if problems:
        error(f"  dep licences: {'; '.join(problems)}")
        return None
    # The repo's own crates are path dependencies of the binding's workspace.
    ours = {p["manifest_path"] for p in (cargo_metadata() or {}).get("packages", [])}
    own += [p for p in packages if p["manifest_path"] in ours]
    packages = [p for p in packages if p["manifest_path"] not in ours]
    findings = findings_for(packages, policy, overrides)
    for finding in blocking(findings):
        warn(f"  {finding.line()}")
    entries = [*notice_entries(packages, findings), *own_entries(own, policy)]
    return notices_text([*entries, *copied_entries], overrides)


def run_gate(config: CIConfig, mode: str | None = None) -> bool:
    """Run the dependency-licence gate for a Rust project.

    Args:
        config: Merged CI configuration.
        mode: ``blocking`` or ``warn``, default the configured mode.

    Returns:
        True if the pipeline should continue, False on a blocking failure.

    """
    mode = mode or resolve_tool_mode("dep_licenses", config, default="warn")
    if mode == "disabled":
        return True
    if not Path("Cargo.lock").is_file():
        return fail("  dep licences: no Cargo.lock, nothing checked", mode)
    try:
        policy, overrides = load_settings(config)
    except PolicyError as exc:
        error(f"  dep licences: {exc}")
        return False

    targets = ci_targets(config._raw)
    try:
        packages, own = linked_crates(targets)
    except CratesUnreadError as exc:
        return fail(f"  dep licences: {exc}", mode)
    findings = findings_for(packages, policy, overrides)
    tools = {"cargo metadata": "format-version 1", "cargo tree": ",".join(targets)}
    entries = [*notice_entries(packages, findings), *own_entries(own, policy)]
    return finish_with_copied_in(
        config, findings, entries, policy, tools, mode, overrides
    )
