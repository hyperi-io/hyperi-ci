# Project:   HyperI CI
# File:      src/hyperi_ci/sign.py
# Purpose:   Keyless Sigstore signing of release images and checksum files
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
r"""Keyless Sigstore signing of release images and checksum files.

cosign signs with the job's GitHub OIDC token: Fulcio certifies the workflow
that signed, and the public Rekor log records each signing. The job needs
``id-token: write``, which its caller has to grant. Without it, signing warns
and the release goes on unsigned.

Every release signs from hyperi-ci's own release tail, so the certificate
identity is the same for every repo. Pin the releasing repo and its ref as well,
or a signature from any repo that calls the release tail passes::

    cosign verify <image> \
      --certificate-identity \
        https://github.com/hyperi-io/hyperi-ci/.github/workflows/_release-tail.yml@refs/heads/main \
      --certificate-oidc-issuer https://token.actions.githubusercontent.com \
      --certificate-github-workflow-repository hyperi-io/<repo> \
      --certificate-github-workflow-ref refs/heads/main

Verify a release file with the same flags on ``cosign verify-blob --bundle
<file>.sigstore.json <file>``.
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


def release_binaries(dist: Path) -> list[Path]:
    """Return the files in ``dist`` a release signs, sorted.

    Every top-level file the publisher uploads, less the checksum files and
    bundles: a bundle already covers its file's bytes.
    """
    from hyperi_ci.languages._build_common import CHECKSUM_SUFFIXES

    if not dist.is_dir():
        return []
    return [
        f
        for f in sorted(dist.iterdir())
        if f.is_file()
        and not f.is_symlink()
        and not f.name.startswith(".")
        and f.suffix not in CHECKSUM_SUFFIXES
        and not f.name.endswith(BUNDLE_SUFFIX)
    ]


def sign_dist(dist: Path) -> int:
    """Sign every release binary in ``dist`` to a Sigstore bundle beside it.

    The publisher uploads every top-level file in ``dist``, so the bundles ship
    to the GitHub release and R2 with their binaries.

    Returns:
        0 when every binary is signed, or none is for want of an OIDC token.
        1 when cosign fails on one.

    """
    binaries = release_binaries(dist)
    if not binaries:
        return 0
    if not oidc_available():
        return _unsigned(f"{len(binaries)} release file(s)")
    return 0 if all(sign_blob(binary) for binary in binaries) else 1
