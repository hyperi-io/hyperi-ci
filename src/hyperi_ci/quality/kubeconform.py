# Project:   HyperI CI
# File:      src/hyperi_ci/quality/kubeconform.py
# Purpose:   kubeconform k8s manifest schema validation (GATE, Path B)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""kubeconform Kubernetes manifest schema validation, blocking by default.

It takes manifests already rendered by :mod:`hyperi_ci.quality.render` plus
plain ones (Argo CRs, loose YAML). It reads the Kubernetes schemas and the
datreeio CRD catalogue from local copies (:mod:`hyperi_ci.quality.k8s_schemas`),
and ``-ignore-missing-schemas`` reports a CRD with no schema as ``skipped``, not
``invalid``. It runs on the Kubernetes schemas alone first, and what it skips
names the CRD groups to fetch for a second run. ``-strict`` is on unless
``quality.kubeconform.strict`` reads as off.

A ``quality.kubeconform.schema_locations`` URL is downloaded by kubeconform and
cached per kubeconform pin for at most 7 days. It can spend all its own tries on
a refused download within a second, so the gate runs it again with waits.

A green run means no violation it could check: skipped kinds are unchecked,
and multi-source ArgoCD apps render with in-repo defaults only.
"""

import contextlib
import subprocess
import time
from pathlib import Path

from hyperi_ci.common import backoff, info, truthy
from hyperi_ci.config import CIConfig, limit
from hyperi_ci.languages.quality_common import resolve_tool_mode
from hyperi_ci.native_tools import ci_binary
from hyperi_ci.quality import findings as fdg
from hyperi_ci.quality import k8s_schemas
from hyperi_ci.tools import missing_tool
from hyperi_ci.upgrade import CACHE_DIR
from hyperi_ci.versions import tool_version

_CACHE_DAYS = 7

# kubeconform's message once its own tries at a schema URL are spent.
_DOWNLOAD_FAILED = "failed downloading schema"
_DOWNLOAD_RULE = "schema-download"


def _parse(stdout: str) -> list[fdg.Finding] | None:
    """Parse kubeconform ``-output json`` into findings, invalid and error only.

    Malformed output returns None.

    Status spelling varies by version ("INVALID", "statusInvalid"), so it is
    matched case-insensitively by substring.
    """
    doc = fdg.load_report(stdout, "resources", list)
    if doc is None:
        return None
    out: list[fdg.Finding] = []
    for r in doc.get("resources", []) or []:
        if not isinstance(r, dict):
            continue
        status = str(r.get("status", "")).lower()
        if "invalid" not in status and "error" not in status:
            continue
        kind = r.get("kind") or "resource"
        name = r.get("name") or ""
        msg = str(r.get("msg", "schema validation failed"))
        out.append(
            fdg.Finding(
                tool="kubeconform",
                path=str(r.get("filename", "")),
                line=None,
                level="error",
                rule=_DOWNLOAD_RULE if _DOWNLOAD_FAILED in msg else f"schema/{kind}",
                message=f"{kind} {name}: {msg}".strip(),
            )
        )
    return out


def _skipped(stdout: str) -> list[str]:
    """Return the API version of each resource kubeconform had no schema for."""
    doc = fdg.load_report(stdout, "resources", list) or {}
    return [
        str(r.get("version", ""))
        for r in doc.get("resources", [])
        if isinstance(r, dict) and "skipped" in str(r.get("status", "")).lower()
    ]


def strict(config: CIConfig) -> bool:
    """Return whether ``-strict`` is on: ``quality.kubeconform.strict``, default on.

    ``-strict`` rejects a field the schema does not define and a key set twice,
    the two mistakes the API server silently drops on apply.
    """
    raw = config.get("quality.kubeconform.strict")
    return raw is None or truthy(raw)


def _extra_locations(config: CIConfig) -> list[str]:
    """Return the ``quality.kubeconform.schema_locations`` list."""
    extra = config.get("quality.kubeconform.schema_locations", [])
    return [str(x) for x in extra] if isinstance(extra, list) else []


def _schema_cache() -> Path:
    """Return the schema cache for this kubeconform pin, with stale entries dropped.

    A URL can serve new content, so entries older than :data:`_CACHE_DAYS` are
    deleted.
    """
    cache = CACHE_DIR / "kubeconform-schemas" / tool_version("kubeconform")
    cache.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - _CACHE_DAYS * 86400
    for entry in cache.iterdir():
        with contextlib.suppress(OSError):
            if entry.is_file() and entry.stat().st_mtime < cutoff:
                entry.unlink()
    return cache


def _validate(
    cmd: list[str], mode: str, timeout: float | None
) -> tuple[list[fdg.Finding] | int, list[str]]:
    """Run kubeconform, again with waits while a schema download fails.

    A run keeps the schemas it did fetch in the cache, so the next one asks only
    for the rest.

    Returns:
        The findings, or the exit code of a run that gave none, and the API
        versions it had no schema for.

    """
    skipped: list[str] = []

    def parse(result: subprocess.CompletedProcess[str]) -> list[fdg.Finding] | None:
        skipped[:] = _skipped(result.stdout)
        return _parse(result.stdout)

    retries = limit("limits.download_retries")
    retry = 0
    while True:
        found = fdg.run_check(
            "kubeconform",
            cmd,
            mode,
            parse,
            timeout=timeout,
        )
        if isinstance(found, int) or retry == retries:
            return found, skipped
        failed = [f for f in found if f.rule == _DOWNLOAD_RULE]
        if not failed:
            return found, skipped
        retry += 1
        delay = backoff(retry)
        info(
            f"  kubeconform: {failed[0].message}, retrying in {delay:.1f}s "
            f"(retry {retry} of {retries})"
        )
        time.sleep(delay)


def run(
    manifests: list[Path],
    config: CIConfig,
    *,
    sarif_path: str | Path | None = None,
    timeout: float | None = None,
) -> int:
    """Schema-validate ``manifests``, rendered and plain; return the exit code.

    Returns 1 when a blocking gate hits an invalid manifest or a timeout, or in
    CI cannot run or complete; else 0.
    """
    mode = resolve_tool_mode("kubeconform", config, default="blocking")
    if mode == "disabled":
        info("  kubeconform: disabled")
        return 0
    if not manifests:
        info("  kubeconform: no manifests to validate - skipping")
        return 0

    exe = ci_binary("kubeconform")
    if not exe:
        return missing_tool("kubeconform", mode)

    cmd = [exe, "-output", "json", "-summary", "-verbose", "-ignore-missing-schemas"]
    cmd += ["-cache", str(_schema_cache())]
    if strict(config):
        cmd.append("-strict")
    files = [str(p) for p in manifests]

    info(f"  kubeconform: validating {len(manifests)} manifest file(s)...")
    try:
        cmd += ["-schema-location", k8s_schemas.kubernetes(strict=strict(config))]
    except k8s_schemas.SchemaFetchError as exc:
        return fdg.checked_nothing("kubeconform", mode, str(exc))
    found, skipped = _validate([*cmd, *files], mode, timeout)
    if isinstance(found, int):
        return found

    unchecked: int | None = None
    more = _extra_locations(config)
    try:
        if location := k8s_schemas.crds(skipped):
            more.insert(0, location)
    except k8s_schemas.SchemaFetchError as exc:
        unchecked = fdg.checked_nothing("kubeconform", mode, str(exc))
    if more:
        for location in more:
            cmd += ["-schema-location", location]
        found, _ = _validate([*cmd, *files], mode, timeout)
        if isinstance(found, int):
            return max(found, unchecked or 0)
    if unchecked is not None and not found:
        return unchecked

    fdg.report("kubeconform", found, mode, sarif_path=sarif_path)

    failed = fdg.verdict(
        "kubeconform", len(found), mode, "all manifests valid (unknown CRDs skipped)"
    )
    return max(failed, unchecked or 0)
