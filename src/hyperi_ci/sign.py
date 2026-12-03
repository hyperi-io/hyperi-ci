# Project:   HyperI CI
# File:      src/hyperi_ci/sign.py
# Purpose:   Keyless Sigstore signing of release images and checksum files
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Keyless Sigstore signing of release images and checksum files.

cosign signs with the job's GitHub OIDC token: Fulcio certifies the workflow
that signed, and the public Rekor log records each signing. The job needs
``id-token: write``, which its caller has to grant. Without it, signing warns
and the release goes on unsigned.

Verify an image with ``cosign verify``, passing
``--certificate-identity-regexp '^https://github.com/hyperi-io/hyperi-ci/'`` and
``--certificate-oidc-issuer https://token.actions.githubusercontent.com``.
"""

import os
from pathlib import Path

from hyperi_ci.common import error, run_cmd, success, warn
from hyperi_ci.native_tools import install_tool

BUNDLE_SUFFIX = ".sigstore.json"


def oidc_available() -> bool:
    """Return True when the job can mint a GitHub OIDC token."""
    return bool(
        os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")
        and os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    )


def digest_ref(ref: str) -> str | None:
    """Return ``ref`` as ``<repo>@sha256:<digest>``, or None when it names no digest.

    A tag can move after signing, so only a digest is signed. A
    ``<repo>:<tag>@sha256:<digest>`` reference drops its tag.
    """
    repo, sep, digest = ref.partition("@")
    if not sep or not digest.startswith("sha256:") or len(digest) != 71:
        return None
    slash = repo.rfind("/")
    colon = repo.rfind(":")
    if colon > slash:
        repo = repo[:colon]
    return f"{repo}@{digest}"


def _cosign() -> str | None:
    bin_dir = install_tool("cosign")
    return str(bin_dir / "cosign") if bin_dir else None


def _unsigned(what: str) -> int:
    warn(
        f"{what} is not signed: the job has no id-token: write, "
        "so the caller's ci.yml has to grant it"
    )
    return 0


def sign_image(ref: str) -> int:
    """Sign the image ``ref`` names and push the signature beside it in its registry.

    Args:
        ref: ``<repo>@sha256:<digest>``, with or without a tag before the ``@``.

    Returns:
        0 when signed, or skipped for want of an OIDC token. 1 when ``ref``
        names no digest or cosign fails.

    """
    pinned = digest_ref(ref)
    if pinned is None:
        error(f"Sign by digest only, and {ref!r} names none")
        return 1
    if not oidc_available():
        return _unsigned(pinned)
    cosign = _cosign()
    if cosign is None:
        return 1
    result = run_cmd([cosign, "sign", "--yes", pinned], capture=True, check=False)
    if result.returncode != 0:
        error(f"cosign sign {pinned} failed: {(result.stderr or '').strip()}")
        return 1
    success(f"Signed {pinned}")
    return 0


def sign_blob(path: Path) -> Path | None:
    """Sign ``path`` and write its Sigstore bundle beside it.

    Args:
        path: The file to sign, such as SHA256SUMS.

    Returns:
        The bundle, or None when it was not signed. A missing OIDC token warns,
        and a cosign failure logs an error.

    """
    if not oidc_available():
        _unsigned(path.name)
        return None
    cosign = _cosign()
    if cosign is None:
        return None
    bundle = path.with_name(path.name + BUNDLE_SUFFIX)
    result = run_cmd(
        [cosign, "sign-blob", "--yes", "--bundle", str(bundle), str(path)],
        capture=True,
        check=False,
    )
    if result.returncode != 0:
        error(f"cosign sign-blob {path.name} failed: {(result.stderr or '').strip()}")
        return None
    success(f"Signed {path.name} ({bundle.name})")
    return bundle
