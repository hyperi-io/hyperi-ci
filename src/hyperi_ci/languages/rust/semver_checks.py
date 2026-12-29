# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/semver_checks.py
# Purpose:   Report a published library's public API break, before and at release
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Check a published library crate for an unannounced breaking change (issue #186).

At release this must run AFTER ``stamp-version``. ``cargo semver-checks`` takes
the current version from Cargo.toml, and before the stamp that is the last
released version, so the tool compares a release against itself and passes
vacuously. ``hyperi-ci check --strict`` has no stamp, so it names each crate and
its newest version on crates.io: left to itself the tool compares with whichever
release the tree's version points at, which can be an old one.

A binary-only crate and a crate not yet on crates.io are skipped, each with
its own log line, so a skip never reads as "ran and found nothing".

A run that reaches no verdict fails in CI whatever the mode, because nothing
was compared. Locally it warns, and only ``disabled`` skips it everywhere.

A break the owner has reviewed is accepted for one release by a
``quality.ignore`` entry with ``tool: cargo-semver-checks`` and the release
version as its ``id``. Any other version still reports the break. Before a
release, an entry newer than every stable version the project has published
accepts it.
"""

import json
import shutil
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path

from packaging.version import InvalidVersion, Version

from hyperi_ci.common import (
    URL_ERRORS,
    ReleaseVersionError,
    announce,
    error,
    info,
    is_ci,
    resolve_release_version,
    run_cmd,
    success,
    url_read,
    warn,
)
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.quality_common import resolve_tool_mode, strict_quality
from hyperi_ci.quality.ignores import IgnoreEntry, for_tool, load_ignores
from hyperi_ci.tools import missing_tool

_TOOL = "cargo-semver-checks"

# The only exit code that means the API broke; 101 is cargo's error and no verdict.
_BREAKING = 100

# Upstream's wording for an unpublished crate; a reworded message fails loudly.
_NO_BASELINE = "{crate} not found in registry"

_TAIL = 20

# Cargo prints the root cause first and the cascade after it, so on a big
# dependency tree the line that names the fault falls out of the tail.
_FIRST_ERRORS = 3


def _first_errors(lines: list[str]) -> list[str]:
    """Return the earliest distinct cargo ``error`` lines, in output order.

    Args:
        lines: The tool's combined stdout and stderr, split into lines.

    Returns:
        Up to ``_FIRST_ERRORS`` stripped lines starting ``error:`` or ``error[``.

    """
    found: list[str] = []
    for line in lines:
        text = line.strip()
        if not text.startswith(("error:", "error[")) or text in found:
            continue
        found.append(text)
        if len(found) == _FIRST_ERRORS:
            break
    return found


def _accepted_break(config: CIConfig) -> IgnoreEntry | None:
    """Return the ``quality.ignore`` entry that accepts a break in this release."""
    try:
        version = resolve_release_version()
    except ReleaseVersionError:
        return None
    if not version:
        return None
    entries = for_tool(load_ignores(config._raw), _TOOL)
    return next((e for e in entries if e.id.removeprefix("v") == version), None)


def published_version(crate: str) -> str | None:
    """Return the newest stable version of ``crate`` on crates.io, None without one.

    Raises:
        OSError: crates.io could not be reached.
        ValueError: Its answer was not a crate record.

    """
    request = urllib.request.Request(
        f"https://crates.io/api/v1/crates/{crate}",
        headers={"User-Agent": "hyperi-ci (https://github.com/hyperi-io/hyperi-ci)"},
    )
    try:
        answer = json.loads(url_read(request, timeout=20))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    try:
        version = answer["crate"]["max_stable_version"]
        if version:
            Version(version)
    except (KeyError, TypeError, InvalidVersion) as exc:
        raise ValueError(f"unexpected answer: {exc!r}") from exc
    return version


def _accepted_ahead(config: CIConfig, newest: str) -> IgnoreEntry | None:
    """Return a ``quality.ignore`` entry for a version later than ``newest``."""
    for entry in for_tool(load_ignores(config._raw), _TOOL):
        try:
            if Version(entry.id) > Version(newest):
                return entry
        except InvalidVersion:
            continue
    return None


def _not_installed(mode: str) -> int:
    """Return 1 for a missing tool that fails the stage, else 0."""
    if not is_ci():
        return missing_tool(_TOOL, mode)
    if mode == "blocking":
        error(f"  {_TOOL}: not installed (required)")
        return 1
    # Annotated rather than logged: a check that quietly did not run is the
    # failure this module exists to catch.
    missing = (
        f"{_TOOL} is not installed on this runner, so the public API was NOT "
        f"checked. This release is unverified for breaking changes."
    )
    announce(missing, "hyperi-ci semver-checks skipped")
    return 0


def _report_break(mode: str, accepted: IgnoreEntry | None, baseline: str) -> int:
    """Return 0 for an accepted break or ``warn`` mode, else 1."""
    if accepted:
        info(f"  {_TOOL}: accepted for {accepted.id}: {accepted.reason}")
        return 0
    message = (
        f"  {_TOOL}: the public API no longer matches the published {baseline}, so a "
        "consumer's build can break. The changes are listed above. If they are "
        f"intended, accept them with a quality.ignore entry (tool: {_TOOL}) whose id "
        "is the version that ships them."
    )
    if mode == "blocking":
        error(message)
        return 1
    warn(message)
    return 0


def _compare(
    root: Path,
    mode: str,
    accepted: IgnoreEntry | None,
    crate: str,
    *,
    published: str = "",
) -> int:
    """Run the tool on ``crate``, against ``published`` where that is named."""
    # On stable, not the project's rust-toolchain.toml: the tool needs a newer
    # rustc than an MSRV pin may give, and the API it compares does not change.
    cmd = ["cargo", "+stable", "semver-checks", "check-release", "--color", "never"]
    # Named, because the tool stops the whole run at a crate it can't find.
    cmd += ["--package", crate]
    if published:
        cmd += ["--baseline-version", published]
        # Not left to the tree's version: read as a major bump, it skips every
        # check and passes. A patch would report a new deprecation as a break.
        cmd += ["--release-type", "minor"]
    result = run_cmd(cmd, cwd=root, capture=True, check=False)
    baseline = f"{crate} {published}".rstrip()
    if result.returncode == 0:
        success(f"  {_TOOL}: public API is compatible with the published {baseline}")
        return 0

    combined = (result.stdout or "") + (result.stderr or "")
    if not published and _NO_BASELINE.format(crate=crate) in combined:
        info(f"  {_TOOL}: {crate} is not published yet -- no baseline to compare with")
        return 0

    if result.returncode == _BREAKING:
        # The tool reports each change on stdout and its progress on stderr.
        for line in (result.stdout or "").strip().splitlines():
            info(f"    {line}")
        return _report_break(mode, accepted, baseline)
    return _report_no_verdict(mode, crate, result.returncode, combined)


def _report_no_verdict(mode: str, crate: str, code: int, output: str) -> int:
    """Print the end of ``output`` and return 1 in CI or blocking mode, else 0."""
    lines = output.strip().splitlines()
    tail = lines[-_TAIL:]
    in_tail = {line.strip() for line in tail}
    first = _first_errors(lines)
    hidden = [line for line in first if line not in in_tail]
    if hidden:
        info("    first errors:")
        for line in hidden:
            info(f"      {line}")
    for line in tail:
        info(f"    {line}")

    message = (
        f"the check of {crate} could not reach a verdict (exit {code}). "
        f"A failed rustdoc build or a registry error lands here, and the "
        f"public API was NOT compared. Fix the error above and re-run."
    )
    if first:
        message += f" First error: {first[0]}"
    # In CI this fails even in warn mode: a green release here would ship an
    # API nobody compared (issue #678).
    if mode == "blocking" or is_ci():
        message += (
            " To release without the check, set quality.rust.semver_checks "
            "to {mode: disabled, reason: ...} in .hyperi-ci.yaml."
        )
        error(f"  {_TOOL}: {message}")
        return 1
    warn(f"  {_TOOL}: {message}")
    return 0


def run(
    config: CIConfig,
    crates: Sequence[str],
    *,
    project_root: Path | None = None,
) -> int:
    """Check each stamped crate's public API against its last published version.

    This must run AFTER `stamp-version`; see the module docstring.

    Args:
        config: Merged CI configuration.
        crates: The library crates this release publishes.
        project_root: Crate root; defaults to the working directory.

    Returns:
        0 when the API is compatible or skipped, or on a break in warn mode.
        1 on a break in blocking mode, and on no verdict in blocking mode or
        in CI.

    """
    mode = resolve_tool_mode("semver_checks", config, language="rust")
    if mode == "disabled":
        info(f"  {_TOOL}: disabled")
        return 0

    if not crates:
        info(f"  {_TOOL}: no library crate -- no public API to break")
        return 0
    if shutil.which(_TOOL) is None:
        return _not_installed(mode)
    root = project_root or Path.cwd()
    accepted = _accepted_break(config)
    codes = [_compare(root, mode, accepted, crate) for crate in crates]
    return int(any(codes))


def run_strict(config: CIConfig, *, project_root: Path | None = None) -> int:
    """Check each published crate of an unstamped tree, under ``--strict`` only.

    It builds the docs of both versions, minutes on a big crate, so no pull
    request waits on it.

    Args:
        config: Merged CI configuration.
        project_root: Workspace root; defaults to the working directory.

    Returns:
        0 when every crate is compatible or skipped, 1 on a break or when a
        crate could not be compared.

    """
    if not strict_quality():
        info(f"  {_TOOL}: not run without --strict")
        return 0
    mode = resolve_tool_mode("semver_checks", config, language="rust")
    if mode == "disabled":
        info(f"  {_TOOL}: disabled")
        return 0
    if not config.setting("release.enabled"):
        info(f"  {_TOOL}: skipped (release.enabled is false)")
        return 0

    # A module-scope import would be circular with release.py.
    from hyperi_ci.languages.rust.release import CargoMetadataError, library_crates

    root = project_root or Path.cwd()
    try:
        crates = library_crates(config, root)
    except CargoMetadataError as exc:
        error(f"  {_TOOL}: could not list the crates to compare: {exc}")
        return 1
    if not crates:
        info(f"  {_TOOL}: skipped (no library crate for a registry)")
        return 0
    if shutil.which(_TOOL) is None:
        return _not_installed(mode)

    published: dict[str, str] = {}
    for crate in crates:
        try:
            version = published_version(crate)
        except (*URL_ERRORS, ValueError) as exc:
            error(f"  {_TOOL}: could not look up {crate} on crates.io: {exc}")
            return 1
        if version:
            published[crate] = version
        else:
            info(f"  {_TOOL}: {crate} has no stable version on crates.io to compare")
    if not published:
        return 0

    # Newer than every crate's version, or an entry outlives its release in a
    # workspace whose crates version apart.
    accepted = _accepted_ahead(config, max(published.values(), key=Version))
    codes = [
        _compare(root, mode, accepted, crate, published=version)
        for crate, version in published.items()
    ]
    return int(any(codes))
