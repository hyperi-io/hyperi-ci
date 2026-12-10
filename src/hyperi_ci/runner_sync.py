# Project:   HyperI CI
# File:      src/hyperi_ci/runner_sync.py
# Purpose:   Keep the org runner map variable equal to config/runners.json
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""``hyperi-ci runner sync``: publish ``config/runners.json`` to the org variable.

GitHub evaluates ``runs-on`` before any hyperi-ci code runs, so workflows read
the map from the org variable ``HYPERCI_RUNNERS``. The file is its reviewed and
tested source, and the variable is a copy of it.
"""

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from hyperi_ci.gh import gh_run
from hyperi_ci.runner_map import MAP_VARIABLE

RUNNERS_FILE = Path(__file__).resolve().parent / "config" / "runners.json"


def source_map() -> dict[str, Any]:
    """Return the map in ``config/runners.json``."""
    return json.loads(RUNNERS_FILE.read_text(encoding="utf-8"))


def flatten(value: object, prefix: str = "") -> dict[str, object]:
    """Return every leaf of a nested mapping, keyed by its dotted path."""
    if not isinstance(value, Mapping):
        return {prefix: value}
    leaves: dict[str, object] = {}
    for key, child in value.items():
        leaves.update(flatten(child, f"{prefix}.{key}" if prefix else str(key)))
    return leaves


def differences(source: Mapping[str, Any], published: Mapping[str, Any]) -> list[str]:
    """Return one line per path where the published map differs from the source."""
    want, have = flatten(source), flatten(published)
    lines = []
    for path in sorted(want.keys() | have.keys()):
        if path not in have:
            lines.append(f"missing  {path} = {want[path]}")
        elif path not in want:
            lines.append(f"extra    {path} = {have[path]}")
        elif want[path] != have[path]:
            lines.append(f"differs  {path}: {have[path]} -> {want[path]}")
    return lines


def published_map(org: str) -> tuple[dict[str, Any] | None, str, str]:
    """Return the org variable's map, from the environment when CI passes it in.

    Returns:
        The parsed map, its visibility (empty when read from the environment,
        which does not carry it) and a reason when the map is unset or
        unreadable, in which case the map is None.

    """
    text = os.environ.get(MAP_VARIABLE, "")
    visibility = ""
    if not text.strip():
        endpoint = f"orgs/{org}/actions/variables/{MAP_VARIABLE}"
        result = gh_run(["api", endpoint], check=False)
        if result.returncode != 0:
            return (
                None,
                "",
                f"gh api {endpoint} failed: "
                + ((result.stderr or "").strip() or f"exit {result.returncode}"),
            )
        variable = json.loads(result.stdout)
        text = variable.get("value", "")
        visibility = variable.get("visibility", "")
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, visibility, f"{MAP_VARIABLE} is not valid JSON: {exc}"
    if not isinstance(data, dict):
        return (
            None,
            visibility,
            f"{MAP_VARIABLE} must be a mapping, not {type(data).__name__}",
        )
    return data, visibility, ""


def sync(org: str, *, check: bool) -> tuple[str, int]:
    """Compare the org variable with the file, and write it unless ``check``.

    Returns:
        The report and the exit code: 0 when equal or written, 1 when
        ``check`` finds a difference or gh fails.

    """
    source = source_map()
    published, visibility, reason = published_map(org)
    if published is None and check:
        return reason, 1
    drift = differences(source, published or {})
    # A public repo reads a variable of any other visibility as empty.
    if visibility and visibility != "all":
        drift.append(f"differs  visibility: {visibility} -> all")
    if not drift:
        return f"{MAP_VARIABLE} matches {RUNNERS_FILE.name}", 0
    report = "\n".join(drift)
    if check:
        return (
            f"{MAP_VARIABLE} differs from {RUNNERS_FILE.name}. "
            f"Run `hyperi-ci runner sync` to publish the file:\n{report}",
            1,
        )
    body = json.dumps(source, separators=(",", ":"))
    result = gh_run(
        [
            "variable",
            "set",
            MAP_VARIABLE,
            "--org",
            org,
            "--visibility",
            "all",
            "--body",
            body,
        ],
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or "").strip() or f"exit {result.returncode}"
        return f"gh variable set {MAP_VARIABLE} --org {org} failed: {detail}", 1
    return f"{MAP_VARIABLE} written from {RUNNERS_FILE.name}:\n{report}", 0
