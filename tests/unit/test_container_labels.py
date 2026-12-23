# Project:   HyperI CI
# File:      tests/unit/test_container_labels.py
# Purpose:   Tests for OCI image label generation
#
# License:   BUSL-1.1
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for OCI-standard label generation."""

from typing import Any

import pytest

from hyperi_ci.container.labels import build_oci_labels, labels_to_build_args


def _labels(**given: Any) -> dict[str, str]:
    """Labels of a product image, with ``given`` over the defaults."""
    return build_oci_labels(
        **{
            "repo": "hyperi-io/my-app",
            "revision": "abc1234",
            "version": "1.2.3",
            "title": "My App",
            "licenses": "BUSL-1.1",
            "classification": "product",
            **given,
        }
    )


def test_build_oci_labels_basic() -> None:
    labels = _labels(description="A test application")

    assert (
        labels["org.opencontainers.image.source"]
        == "https://github.com/hyperi-io/my-app"
    )
    assert labels["org.opencontainers.image.revision"] == "abc1234"
    assert labels["org.opencontainers.image.version"] == "1.2.3"
    assert labels["org.opencontainers.image.title"] == "My App"
    assert labels["org.opencontainers.image.description"] == "A test application"
    assert labels["io.hyperi.profile"] == "production"
    # created label must be a non-empty ISO 8601 UTC string
    assert labels["org.opencontainers.image.created"].endswith("Z")
    assert len(labels["org.opencontainers.image.created"]) == 20


@pytest.mark.parametrize(
    ("classification", "licence", "vendor"),
    [
        ("internal", "LicenseRef-HyperI-Proprietary", "HYPERI PTY LIMITED"),
        ("product", "BUSL-1.1", "HYPERI PTY LIMITED"),
        ("fork", "MIT", None),
        ("general-oss", "Apache-2.0", None),
    ],
)
def test_only_a_hyperi_owned_image_names_the_vendor(
    classification: str, licence: str, vendor: str | None
) -> None:
    labels = _labels(classification=classification, licenses=licence)
    assert labels.get("org.opencontainers.image.vendor") == vendor
    assert labels["org.opencontainers.image.licenses"] == licence


def test_a_given_created_is_stamped_as_is() -> None:
    """Every per-arch build of one image carries the plan's one timestamp."""
    labels = _labels(created="2026-10-31T01:02:03Z")
    assert labels["org.opencontainers.image.created"] == "2026-10-31T01:02:03Z"


def test_labels_to_build_args() -> None:
    labels = {
        "org.opencontainers.image.version": "1.0.0",
        "org.opencontainers.image.title": "App",
        "io.hyperi.profile": "production",
    }

    args = labels_to_build_args(labels)

    # Must be flat list of alternating --label and key=value
    assert args[0] == "--label"
    # Rebuild expectation: sorted keys
    sorted_keys = sorted(labels)
    expected: list[str] = []
    for key in sorted_keys:
        expected.append("--label")
        expected.append(f"{key}={labels[key]}")

    assert args == expected


def test_optimized_defaults_to_true() -> None:
    assert _labels()["io.hyperi.optimized"] == "true"


def test_a_skipped_optimisation_is_stamped_on_the_image() -> None:
    """A fast deploy-and-test image must be identifiable without benchmarking."""
    assert _labels(optimized=False)["io.hyperi.optimized"] == "false"
