# Project:   HyperI CI
# File:      src/hyperi_ci/preflight.py
# Purpose:   Check publish credentials before the build, not after it
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Fail a publish run for a missing credential in seconds, not in an hour.

Our semantic-release config is tagger-only and has no ``verifyConditions``
step, so a missing ``CARGO_REGISTRY_TOKEN`` would otherwise surface at publish,
after a 35-45 minute Tier 2 PGO + BOLT Rust build.

Only the destinations the project publishes to are checked, so an opted-out
artefact never asks for its credential.

Severity follows what the publish handler does without the credential:

* **blocking** -- the handler hard-fails (crates.io, npm).
* **warn** -- the handler has a documented fallback (PyPI falls back to OIDC
  trusted publishing) or skips one destination of several (R2). It still
  prints at plan time, as an R2 skip is a partial publish that passes green.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from hyperi_ci.common import error, info, is_ci, success, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.detect import detect_language


@dataclass(frozen=True)
class Requirement:
    """One destination's credentials, and what happens without them."""

    destination: str
    variables: tuple[str, ...]
    blocking: bool
    consequence: str


# Keyed by the destination identifier in `release.destinations`.
_REQUIREMENTS: dict[str, Requirement] = {
    "crates-io": Requirement(
        destination="crates.io",
        variables=("CARGO_REGISTRY_TOKEN",),
        blocking=True,
        consequence="cargo publish cannot authenticate",
    ),
    "npmjs": Requirement(
        destination="npm",
        variables=("NPM_TOKEN",),
        blocking=True,
        consequence="npm publish cannot authenticate",
    ),
    "pypi": Requirement(
        destination="PyPI",
        variables=("PYPI_TOKEN",),
        blocking=False,
        consequence="the upload falls back to OIDC trusted publishing",
    ),
    "r2-binaries": Requirement(
        destination="Cloudflare R2",
        variables=("R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"),
        blocking=False,
        consequence="a release with binaries in dist/ fails at the R2 upload",
    ),
}

# The artefact key each language publishes under, in `destinations`.
_LANGUAGE_ARTEFACT: dict[str, str] = {
    "python": "python",
    "rust": "cargo",
    "typescript": "npm",
    "javascript": "npm",
    "golang": "go",
}

# Checked for every language: any project may ship binaries.
_ALWAYS_CHECKED = ("binaries",)


def _publishes_a_crate(project_dir: Path | None) -> bool | None:
    """Report whether this project publishes a crate, or None when cargo can't say.

    ``languages.rust.release.run`` returns early for a crate with ``[[bin]]``
    targets, or with ``publish = false``, whatever ``destinations.cargo`` says,
    so neither must be asked for a ``CARGO_REGISTRY_TOKEN``.
    """
    from hyperi_ci.languages.rust.build import binary_targets
    from hyperi_ci.languages.rust.release import crates_io_packages
    from hyperi_ci.languages.rust.targets import cargo_metadata

    meta = cargo_metadata(project_dir)
    if meta is None:
        return None
    return not binary_targets(meta) and bool(crates_io_packages(meta))


def _artefact_keys(
    project_dir: Path | None, *, unknown_crate_publishes: bool = False
) -> list[str]:
    """Collect the artefact keys this project's publish stage will touch."""
    language = detect_language(project_dir or Path.cwd())
    keys = list(_ALWAYS_CHECKED)
    artefact = _LANGUAGE_ARTEFACT.get(language or "")
    if artefact == "cargo":
        publishes = _publishes_a_crate(project_dir)
        if not (unknown_crate_publishes if publishes is None else publishes):
            artefact = None
    if artefact:
        keys.insert(0, artefact)
    return keys


def unread_secrets(config: CIConfig, project_dir: Path) -> set[str]:
    """Return the credentials no destination of this project reads.

    A crate cargo can't classify counts as published, so its token stays read.
    """
    every = {name for req in _REQUIREMENTS.values() for name in req.variables}
    if not config.setting("release.enabled"):
        return every
    read = {
        name
        for key in _artefact_keys(project_dir, unknown_crate_publishes=True)
        for destination in config.destination_for(key)
        if destination in _REQUIREMENTS
        for name in _REQUIREMENTS[destination].variables
    }
    return every - read


def check_publish_credentials(
    config: CIConfig, *, project_dir: Path | None = None
) -> int:
    """Report missing credentials for the destinations this project publishes to.

    Args:
        config: Merged CI configuration.
        project_dir: Project root, for language detection. Defaults to cwd.

    Returns:
        0 when nothing blocking is missing, 1 otherwise.

    """
    missing_blocking: list[Requirement] = []
    checked = 0

    for key in _artefact_keys(project_dir):
        for destination in config.destination_for(key):
            requirement = _REQUIREMENTS.get(destination)
            if requirement is None:
                continue
            checked += 1
            absent = [
                name for name in requirement.variables if not os.environ.get(name)
            ]
            if not absent:
                success(f"  {requirement.destination}: credentials present")
                continue
            names = ", ".join(absent)
            if requirement.blocking:
                error(
                    f"  {requirement.destination}: {names} not set -- "
                    f"{requirement.consequence}"
                )
                missing_blocking.append(requirement)
            else:
                warn(
                    f"  {requirement.destination}: {names} not set -- "
                    f"{requirement.consequence}"
                )

    if not checked:
        info("No credential-bearing publish destinations configured")
        return 0

    if missing_blocking:
        names = ", ".join(name for req in missing_blocking for name in req.variables)
        error(
            f"Publish would fail on missing credentials: {names}. "
            "Set them as repository or organisation secrets, or opt out of the "
            "destination with `release.destinations.<artefact>: false`."
        )
        return 1

    success("Publish credentials verified")
    return 0


def run_preflight(config: CIConfig, *, project_dir: Path | None = None) -> int:
    """Run every pre-build check that a publish run depends on.

    Returns:
        0 when the run may proceed, 1 when it would fail later anyway.

    """
    if not is_ci():
        info("Preflight: not in CI -- credentials are a CI concern, skipping")
        return 0
    info("Preflight: verifying publish credentials")
    return check_publish_credentials(config, project_dir=project_dir)
