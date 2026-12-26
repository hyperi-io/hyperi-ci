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

The CRD catalogue holds hundreds of API groups, so only the groups the
manifests name are fetched.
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

# A group with no dot (`apps`, `batch`) is built in, so no CRD schema has one.
_CRD_GROUP = re.compile(
    r"""\bapiVersion["']?\s*:\s*["']?([a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)+)/"""
)

_UNUSED_DAYS = 7
_GIT_TIMEOUT_SECS = 120

# A git hook sets these, and with them git would act on the user's repository.
_GIT_REPO_ENV = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_WORK_TREE",
)


class SchemaFetchError(RuntimeError):
    """A schema catalogue could not be fetched."""


def crd_groups(manifests: Iterable[Path]) -> list[str]:
    """Return the dotted API groups the manifests name, sorted.

    A manifest that cannot be read is left for kubeconform to report.
    """
    groups: set[str] = set()
    for path in manifests:
        with contextlib.suppress(OSError):
            text = path.read_text(encoding="utf-8", errors="replace")
            groups.update(_CRD_GROUP.findall(text))
    return sorted(groups)


def _source(name: str) -> str:
    """Return the git URL of a catalogue in ``versions.yaml``."""
    return f"https://github.com/{tool_field(name, 'repo')}"


def _git(clone: Path, *args: str) -> str:
    """Run git in ``clone`` and return why it failed, or an empty string."""
    cmd = ["git", "-C", str(clone)]
    # The user's hooks and line-ending conversion have no place in a cache.
    cmd += ["-c", f"core.hooksPath={os.devnull}", "-c", "core.autocrlf=false"]
    try:
        result = run_cmd(
            [*cmd, *args],
            check=False,
            capture=True,
            env={"GIT_TERMINAL_PROMPT": "0"},
            unset=_GIT_REPO_ENV,
            timeout=_GIT_TIMEOUT_SECS,
            own_group=True,
        )
    except subprocess.TimeoutExpired:
        return f"git {args[0]} gave no result within {_GIT_TIMEOUT_SECS}s"
    except OSError as exc:
        return f"could not run git ({exc})"
    if result.returncode == 0:
        return ""
    lines = (result.stderr or "").strip().splitlines()
    return lines[-1] if lines else f"git {args[0]} exited {result.returncode}"


def _clone(name: str, folders: Sequence[str], clone: Path) -> None:
    """Check ``folders`` of a catalogue out at its pin, into the empty ``clone``.

    Raises:
        SchemaFetchError: git failed, after ``limits.download_retries`` retries
            of the steps that use the network.

    """
    for step in (
        ("init", "-q"),
        ("remote", "add", "origin", _source(name)),
        ("sparse-checkout", "set", "--cone", *folders),
    ):
        if why := _git(clone, *step):
            raise SchemaFetchError(f"could not set up a clone of {name}: {why}")

    fetch_args = ("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin")
    retries = limit("limits.download_retries")
    retry = 0
    while True:
        # The checkout downloads the files the filter left out.
        why = _git(clone, *fetch_args, tool_version(name)) or _git(
            clone, "checkout", "-q", "FETCH_HEAD"
        )
        if not why:
            return
        if retry == retries:
            raise SchemaFetchError(f"could not fetch {_source(name)}: {why}")
        retry += 1
        delay = backoff(retry)
        info(f"  {name}: {why}, retrying in {delay:.1f}s (retry {retry} of {retries})")
        time.sleep(delay)


def _drop_unused(catalogue: Path, keep: Path) -> None:
    """Remove the copies of other pins that no run has used for a week."""
    cutoff = time.time() - _UNUSED_DAYS * 86400
    for pin in catalogue.iterdir():
        with contextlib.suppress(OSError):
            if pin != keep and pin.stat().st_mtime < cutoff:
                shutil.rmtree(pin)


def fetch(name: str, folders: Sequence[str]) -> Path:
    """Return the local copy of a catalogue at its pin, holding ``folders``.

    Only folders the copy lacks are fetched. One the catalogue does not have is
    kept as an empty folder, so it is not asked for again.

    Raises:
        SchemaFetchError: The catalogue could not be fetched or stored.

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
        info(f"  {name}: fetching {len(missing)} folder(s) at {pinned.name[:12]}")
        with tempfile.TemporaryDirectory(
            dir=pinned, prefix=".fetch-", ignore_cleanup_errors=True
        ) as tmp:
            _clone(name, missing, Path(tmp))
            for folder in missing:
                _store(Path(tmp) / folder, pinned / folder)
    except OSError as exc:
        raise SchemaFetchError(f"could not store {name} in {pinned}: {exc}") from exc
    return pinned


def _store(fetched: Path, target: Path) -> None:
    """Move a fetched folder into place, unless a run beside this one did."""
    fetched.mkdir(exist_ok=True)
    try:
        fetched.rename(target)
    except OSError:
        if not target.is_dir():
            raise


def locations(manifests: Sequence[Path], *, strict: bool) -> list[str]:
    """Return kubeconform's schema locations for ``manifests``, all local files.

    Raises:
        SchemaFetchError: A catalogue could not be fetched, or the Kubernetes
            one has no schemas where they are expected. kubeconform skips a kind
            with no schema, so an empty folder would pass every manifest.

    """
    folder = "master-standalone-strict" if strict else "master-standalone"
    kubernetes = fetch(KUBERNETES, [folder]) / folder
    if not any(kubernetes.glob("*.json")):
        raise SchemaFetchError(f"{_source(KUBERNETES)} has no schemas in {folder}")
    found = [f"{kubernetes}/{_KUBERNETES_FILE}"]
    if groups := crd_groups(manifests):
        found.append(f"{fetch(CRDS, groups)}/{_CRD_FILE}")
    return found
