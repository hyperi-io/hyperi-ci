# Project:   HyperI CI
# File:      src/hyperi_ci/container/labels.py
# Purpose:   OCI image label generation for container builds
#
# License:   BUSL-1.1
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""OCI-standard label generation for container image builds."""

from datetime import UTC, datetime

_OCI_KEY_PREFIX = "org.opencontainers.image."
_VENDOR = "HYPERI PTY LIMITED"
# A fork belongs to its upstream, and general OSS ships under neutral branding.
_UNBRANDED = frozenset({"fork", "general-oss"})


def oci_created() -> str:
    """Return the current UTC time in the ``org.opencontainers.image.created`` form."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_oci_labels(
    *,
    repo: str,
    revision: str,
    version: str,
    title: str,
    licenses: str,
    classification: str,
    ours: bool = True,
    description: str = "",
    optimized: bool = True,
    created: str | None = None,
) -> dict[str, str]:
    """Build a dict of OCI-standard image labels.

    Args:
        repo: GitHub repository in ``owner/name`` form.
        revision: Git commit SHA or ref.
        version: Semantic version string.
        title: Human-readable image title.
        licenses: SPDX licence id for the image.
        classification: The repo's effective category. ``fork`` and
            ``general-oss`` images carry no vendor label.
        ours: Whether the repo is in our org. Another owner's image names no
            vendor.
        description: Optional image description.
        optimized: Whether the build ran its optimisation stage. False stamps
                   ``io.hyperi.optimized=false``, so an image cut for a fast
                   deploy-and-test loop can be told apart from a full release
                   without benchmarking it.
        created: The ``org.opencontainers.image.created`` value. None stamps
                 the current time. Per-arch builds of one image pass the
                 same value so every image carries one timestamp.

    Returns:
        Mapping of label keys to values.

    """
    if created is None:
        created = oci_created()

    labels: dict[str, str] = {
        "org.opencontainers.image.source": f"https://github.com/{repo}",
        "org.opencontainers.image.revision": revision,
        "org.opencontainers.image.version": version,
        "org.opencontainers.image.created": created,
        "org.opencontainers.image.title": title,
        "org.opencontainers.image.description": description,
        "org.opencontainers.image.licenses": licenses,
        "io.hyperi.profile": "production",
        "io.hyperi.optimized": "true" if optimized else "false",
    }

    if ours and classification not in _UNBRANDED:
        labels["org.opencontainers.image.vendor"] = _VENDOR

    return labels


def labels_to_build_args(labels: dict[str, str]) -> list[str]:
    """Convert a label dict to sorted ``--label key=value`` CLI argument pairs.

    Args:
        labels: Mapping of label keys to values.

    Returns:
        Flat list of alternating ``--label`` flags and ``key=value`` strings,
        sorted by key.

    """
    return [
        arg for key in sorted(labels) for arg in ("--label", f"{key}={labels[key]}")
    ]


def labels_to_index_annotation_args(labels: dict[str, str]) -> list[str]:
    """Mirror the non-empty ``org.opencontainers.image.*`` labels onto the index.

    GHCR reads a multi-arch package's description from the image index
    annotations, not from the per-arch image labels.

    Args:
        labels: Mapping of label keys to values.

    Returns:
        Flat list of alternating ``--annotation`` flags and
        ``index:key=value`` strings, sorted by key.

    """
    args: list[str] = []
    for key in sorted(labels):
        if key.startswith(_OCI_KEY_PREFIX) and labels[key]:
            args.append("--annotation")
            args.append(f"index:{key}={labels[key]}")
    return args
