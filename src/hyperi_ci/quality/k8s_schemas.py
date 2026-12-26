# Project:   HyperI CI
# File:      src/hyperi_ci/quality/k8s_schemas.py
# Purpose:   Local copies of the Kubernetes and CRD schemas kubeconform reads
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Local copies of the Kubernetes and CRD schemas kubeconform reads.

kubeconform downloads one file per kind from raw.githubusercontent.com, and
GitHub limits anonymous downloads per address, which hosted runners share. So
each catalogue is fetched with git instead, one fetch at the commit pinned in
``versions.yaml``, into the hyperi-ci cache. A second run at the same pin needs
no network.
"""

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterable, Sequence
from pathlib import Path

from hyperi_ci.common import backoff, info, run_cmd
from hyperi_ci.config import limit
from hyperi_ci.upgrade import CACHE_DIR
from hyperi_ci.versions import tool_field, tool_version

KUBERNETES = "kubernetes-json-schema"
CRDS = "crds-catalog"

# kubeconform fills these templates in per resource.
_KUBERNETES_FILE = "{{.ResourceKind}}{{.KindSuffix}}.json"
_CRD_FILE = "{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"

# A manifest can hold any text as its group, and a group becomes a folder name.
_GROUP = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?")

_UNUSED_DAYS = 7

# A git hook sets these, and with them git would act on the user's repository.
_GIT_REPO_ENV = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_DIR",
    "GIT_INDEX_FILE",
    "GIT_NAMESPACE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_QUARANTINE_PATH",
    "GIT_SHALLOW_FILE",
    "GIT_WORK_TREE",
)

# Why a catalogue could not be fetched, so lint-iac's next check doesn't wait again.
_failed: dict[str, str] = {}


class SchemaFetchError(RuntimeError):
    """A schema catalogue could not be fetched."""


def _source(name: str) -> str:
    """Return the git URL of a catalogue in ``versions.yaml``."""
    return f"https://github.com/{tool_field(name, 'repo')}"


def _git(clone: Path, *args: str) -> str:
    """Run git in ``clone`` and return why it failed, or an empty string."""
    cmd = ["git", "-C", str(clone)]
    # The user's hooks and line-ending conversion have no place in a cache.
    cmd += ["-c", f"core.hooksPath={os.devnull}", "-c", "core.autocrlf=false"]
    timeout = limit("limits.schema_fetch_seconds")
    try:
        result = run_cmd(
            [*cmd, *args],
            check=False,
            capture=True,
            env={"GIT_TERMINAL_PROMPT": "0"},
            unset=_GIT_REPO_ENV,
            timeout=timeout,
            own_group=True,
        )
    except subprocess.TimeoutExpired:
        return f"git {args[0]} gave no result within {timeout}s"
    if result.returncode == 0:
        return ""
    lines = (result.stderr or "").strip().splitlines()
    # The first error is the cause. Later ones only say what it stopped.
    causes = [ln for ln in lines if ln.startswith(("fatal:", "error:"))] or lines[-1:]
    return causes[0] if causes else f"git {args[0]} exited {result.returncode}"


def _download(name: str, folders: Sequence[str], clone: Path) -> str:
    """Check ``folders`` of a catalogue out at its pin, into the empty ``clone``.

    Returns:
        Why the network steps failed, or an empty string.

    Raises:
        SchemaFetchError: A step that uses no network failed.

    """
    for step in (
        ("init", "-q"),
        ("remote", "add", "origin", _source(name)),
        ("sparse-checkout", "set", "--cone", *folders),
    ):
        if why := _git(clone, *step):
            raise SchemaFetchError(f"could not set up a clone of {name}: {why}")
    fetch_args = ("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin")
    # The checkout downloads the files the filter left out.
    return _git(clone, *fetch_args, tool_version(name)) or _git(
        clone, "checkout", "-q", "FETCH_HEAD"
    )


def _add(name: str, folders: Sequence[str], pinned: Path) -> None:
    """Fetch ``folders`` into ``pinned``, with waits between failed attempts.

    Raises:
        SchemaFetchError: No attempt worked within ``limits.download_retries``
            and ``limits.download_retry_window_seconds``, or twice
            ``limits.schema_fetch_seconds`` when that is longer.

    """
    retries = limit("limits.download_retries")
    window = max(
        limit("limits.download_retry_window_seconds"),
        2 * limit("limits.schema_fetch_seconds"),
    )
    give_up = time.monotonic() + window
    retry = 0
    while True:
        # A git that was killed leaves lock files, so each attempt has a new clone.
        with tempfile.TemporaryDirectory(
            dir=pinned.parent, prefix=".fetch-", ignore_cleanup_errors=True
        ) as tmp:
            why = _download(name, folders, Path(tmp))
            if not why:
                for folder in folders:
                    _store(Path(tmp) / folder, pinned / folder)
                return
        retry += 1
        delay = backoff(retry)
        if retry > retries or time.monotonic() + delay > give_up:
            raise SchemaFetchError(f"could not fetch {_source(name)}: {why}")
        info(f"  {name}: {why}, retrying in {delay:.1f}s (retry {retry} of {retries})")
        time.sleep(delay)


def _store(fetched: Path, target: Path) -> None:
    """Move a fetched folder into place, or make an empty one if there is none."""
    if not fetched.is_dir():
        target.mkdir(exist_ok=True)
        return
    try:
        fetched.rename(target)
    except OSError:
        # A run beside this one may have put the same folder there first.
        if not target.is_dir():
            raise


def _drop_unused(catalogue: Path, keep: Path) -> None:
    """Remove other pins and abandoned clones that no run has used for a week."""
    cutoff = time.time() - _UNUSED_DAYS * 86400
    for entry in catalogue.iterdir():
        with contextlib.suppress(OSError):
            if entry != keep and entry.stat().st_mtime < cutoff:
                # Renamed first, so a removal cut short leaves no partial copy.
                doomed = entry.rename(entry.with_name(f".drop-{entry.name}"))
                shutil.rmtree(doomed)


def fetch(name: str, folders: Sequence[str]) -> Path:
    """Return the local copy of a catalogue at its pin, holding ``folders``.

    Only folders the copy lacks are fetched. One the catalogue does not have is
    kept as an empty folder, so it is not asked for again.

    Raises:
        SchemaFetchError: The catalogue could not be fetched or stored, now or
            earlier in this process.

    """
    catalogue = CACHE_DIR / "k8s-schemas" / name
    pinned = catalogue / tool_version(name)
    try:
        pinned.mkdir(parents=True, exist_ok=True)
        os.utime(pinned)
        _drop_unused(catalogue, pinned)
        missing = [f for f in folders if not (pinned / f).is_dir()]
        if not missing:
            return pinned
        if name in _failed:
            raise SchemaFetchError(_failed[name])
        info(f"  {name}: fetching {len(missing)} folder(s) at {pinned.name[:12]}")
        _add(name, missing, pinned)
    except SchemaFetchError as exc:
        _failed[name] = str(exc)
        raise
    except OSError as exc:
        raise SchemaFetchError(f"could not fetch {name} into {pinned}: {exc}") from exc
    return pinned


def kubernetes(*, strict: bool) -> str:
    """Return the schema location of the kinds Kubernetes itself defines.

    Raises:
        SchemaFetchError: The catalogue could not be fetched, or has no schemas
            where they are expected. kubeconform skips a kind with no schema, so
            an empty folder would pass every manifest.

    """
    folder = "master-standalone-strict" if strict else "master-standalone"
    schemas = fetch(KUBERNETES, [folder]) / folder
    if not any(schemas.glob("*.json")):
        raise SchemaFetchError(f"{_source(KUBERNETES)} has no schemas in {folder}")
    return f"{schemas}/{_KUBERNETES_FILE}"


def crds(api_versions: Iterable[str]) -> str | None:
    """Return the schema location of the CRDs in ``api_versions``.

    Returns:
        The location, or None when no API version names a group.

    Raises:
        SchemaFetchError: The catalogue could not be fetched.

    """
    named = {v.partition("/")[0] for v in api_versions if "/" in v}
    groups = sorted(group for group in named if _GROUP.fullmatch(group))
    return f"{fetch(CRDS, groups)}/{_CRD_FILE}" if groups else None
