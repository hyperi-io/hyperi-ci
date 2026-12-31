# Project:   HyperI CI
# File:      src/hyperi_ci/licenses.py
# Purpose:   The licence each classification ships under, and fork licence sniffing
#
# License:   BUSL-1.1
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""The licence each classification ships under, from ``config/license-policy.yaml``.

A repo's licence comes from its classification's outbound entry. A fork keeps
its upstream licence, sniffed from its LICENSE file or source headers.
"""

import json
from collections.abc import Mapping
from typing import Any

from hyperi_ci.license_rules import License, load_rules

# A fork's outbound entry: it keeps its upstream's licence.
INHERIT = "inherit"

_CONTRIBUTING = "CONTRIBUTING.md"


def _entry(licences: tuple[str, ...], first: License) -> dict[str, Any]:
    crate = first.manifest["Cargo.toml"]
    key = "license-file" if crate.startswith("file:") else "license"
    crate = crate.removeprefix("file:")
    return {
        "licences": list(licences),
        # An SPDX licence has no template repo, only the files that go with it.
        "bundle": first.extras.get(_CONTRIBUTING, first.source),
        "manifest": {
            "project.license": first.manifest["pyproject.toml"],
            "project.license-files": json.dumps(["LICENSE", *first.files]),
            f"package.{key}": crate,
            f"workspace.package.{key}": crate,
            ".license": first.manifest["package.json"],
        },
    }


def outbound_table() -> dict[str, Mapping[str, Any]]:
    """Return classification to its outbound licences, bundle and manifest values."""
    rules = load_rules()
    table: dict[str, Mapping[str, Any]] = {
        name: _entry(licences, rules.licenses[licences[0]])
        for name, licences in rules.classes.items()
    }
    return {**table, "fork": {"licences": [INHERIT]}}


def outbound(classification: str) -> Mapping[str, Any]:
    """Return the outbound entry for a canonical classification, {} when none."""
    return outbound_table().get(classification, {})


# The template renderers' default licence, product's.
DEFAULT_LICENSE: str = outbound("product")["licences"][0]

# Substrings identifying a fork's upstream licence from LICENSE-file text or a
# source header. Limited to distinctive wording, as the GPL/LGPL/BSD families
# share too much boilerplate to sniff.
LICENSE_MARKERS: dict[str, tuple[str, ...]] = {
    "BUSL-1.1": ("BUSL-1.1", "Business Source License"),
    "Apache-2.0": ("Apache License", "Licensed under the Apache"),
    "MIT": ("MIT License", "Permission is hereby granted, free of charge"),
    "MPL-2.0": ("Mozilla Public License",),
    "ISC": ("ISC License",),
    "BSL-1.0": ("Boost Software License",),
    "Unlicense": ("This is free and unencumbered software", "Unlicense"),
    "CC0-1.0": ("CC0 1.0 Universal", "Creative Commons Zero"),
    "Zlib": ("zlib License",),
    "AGPL-3.0": ("GNU AFFERO GENERAL PUBLIC LICENSE",),
}


def licence_in(text: str) -> str | None:
    """Return the licence whose marker wording appears in ``text``, else None."""
    for licence, markers in LICENSE_MARKERS.items():
        if any(marker in text for marker in markers):
            return licence
    return None
