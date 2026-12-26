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
``invalid``. ``-strict`` is on unless ``quality.kubeconform.strict`` reads as off.

A ``quality.kubeconform.schema_locations`` URL is downloaded by kubeconform and
cached per kubeconform pin for at most 7 days. It can spend all its own tries on
a refused download within a second, so the gate runs it again with waits.

A green run means no violation it could check: skipped kinds are unchecked,
and multi-source ArgoCD apps render with in-repo defaults only.
"""

import contextlib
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


def _schema_locations(config: CIConfig, manifests: list[Path]) -> list[str]:
    """Return the schema search path: Kubernetes, CRD catalogue, then extras.

    Extras come from the ``quality.kubeconform.schema_locations`` list.

    Raises:
        SchemaFetchError: A catalogue could not be fetched.

    """
    locs = k8s_schemas.locations(manifests, strict=strict(config))
    extra = config.get("quality.kubeconform.schema_locations", [])
    if isinstance(extra, list):
        locs.extend(str(x) for x in extra)
    return locs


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


def strict(config: CIConfig) -> bool:
    """Return whether ``-strict`` is on: ``quality.kubeconform.strict``, default on.

    ``-strict`` rejects a field the schema does not define and a key set twice,
    the two mistakes the API server silently drops on apply.
    """
    raw = config.get("quality.kubeconform.strict")
    return raw is None or truthy(raw)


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
) -> list[fdg.Finding] | int:
    """Run kubeconform, again with waits while a schema download fails.

    A run keeps the schemas it did fetch in the cache, so the next one asks only
    for the rest.
    """
    retries = limit("limits.download_retries")
    retry = 0
    while True:
        found = fdg.run_check(
            "kubeconform",
            cmd,
            mode,
            lambda result: _parse(result.stdout),
            timeout=timeout,
        )
        if isinstance(found, int) or retry == retries:
            return found
        failed = [f for f in found if f.rule == _DOWNLOAD_RULE]
        if not failed:
            return found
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

    try:
        locations = _schema_locations(config, manifests)
    except k8s_schemas.SchemaFetchError as exc:
        return fdg.checked_nothing("kubeconform", mode, str(exc))

    cmd = [exe, "-output", "json", "-summary", "-ignore-missing-schemas"]
    cmd += ["-cache", str(_schema_cache())]
    if strict(config):
        cmd.append("-strict")
    for loc in locations:
        cmd += ["-schema-location", loc]
    cmd += [str(p) for p in manifests]

    info(f"  kubeconform: validating {len(manifests)} manifest file(s)...")
    found = _validate(cmd, mode, timeout)
    if isinstance(found, int):
        return found

    fdg.report("kubeconform", found, mode, sarif_path=sarif_path)

    return fdg.verdict(
        "kubeconform", len(found), mode, "all manifests valid (unknown CRDs skipped)"
    )
