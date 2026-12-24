#!/usr/bin/env python3
# Project:   HyperI CI
# File:      .github/actions/predict-version/runner_mode.py
# Purpose:   Resolve the run's runner mode from repo visibility
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Write ``runner-mode`` (``free`` or ``self-hosted``) to ``$GITHUB_OUTPUT``.

A public repository and a pull request from a fork run free, a private or
internal repository self-hosted. A repo outside our org with no runner map also
runs free, on GitHub's runners at its owner's cost. Visibility comes from the
event payload, else the repositories API, because a schedule event's payload is
not documented to carry the repository. A repository of ours whose visibility
cannot be read runs self-hosted, which is never billed.
"""

# KEEP: runs on the runner's python3, which may predate the 3.14 floor (#184).
from __future__ import annotations

import json
import os
import sys
import types
import urllib.error
import urllib.request
from pathlib import Path

FREE = "free"
SELF_HOSTED = "self-hosted"
_API = "https://api.github.com"
_PACKAGE = Path(__file__).resolve().parents[3] / "src" / "hyperi_ci"


def _load_package() -> None:
    # hyperi_ci/__init__ reads installed package metadata, which is absent here.
    if "hyperi_ci" not in sys.modules:
        package = types.ModuleType("hyperi_ci")
        package.__path__ = [str(_PACKAGE)]
        sys.modules["hyperi_ci"] = package


def _visibility_from_api(repo: str, token: str) -> str:
    request = urllib.request.Request(
        f"{_API}/repos/{repo}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
            visibility = json.load(response).get("visibility")
    except (urllib.error.URLError, OSError, ValueError):
        return ""
    return visibility if isinstance(visibility, str) else ""


def resolve(
    payload_visibility: str, lookup, fork_pr: bool = False, no_map: bool = False
) -> tuple[str, str]:
    """Return the mode and the reason, for the log.

    Args:
        payload_visibility: ``github.event.repository.visibility``, empty when
            the payload has no repository.
        lookup: Called with no arguments for the API's visibility when the
            payload is silent. Returns it, or empty when it cannot be read.
        fork_pr: The run is a pull request from a fork. Its code never runs
            on self-hosted runners.
        no_map: The repo is outside our org and sets no runner map.

    Returns:
        ``(mode, reason)``.

    """
    if fork_pr:
        return FREE, "pull request from a fork, never self-hosted"
    if no_map:
        return FREE, "no runner map, so GitHub's own runners"
    visibility, source = payload_visibility, "the event payload"
    if not visibility:
        visibility, source = lookup(), "the repositories API"
    if not visibility:
        return SELF_HOSTED, "repository visibility unknown, so self-hosted"
    if visibility == "public":
        return FREE, f"public repository ({source})"
    return SELF_HOSTED, f"{visibility} repository ({source})"


def run() -> int:
    """Resolve the mode and write the output. Never fails the step."""
    _load_package()
    from hyperi_ci.runner_map import outside_org

    repo = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    mode, reason = resolve(
        os.environ.get("REPO_VISIBILITY", "").strip().lower(),
        lambda: _visibility_from_api(repo, token) if repo and token else "",
        fork_pr=os.environ.get("FORK_PR", "").strip().lower() == "true",
        no_map=outside_org(os.environ.get("GITHUB_REPOSITORY_OWNER", ""))
        and not os.environ.get("RUNNERS", "").strip(),
    )
    line = f"runner-mode={mode}\n"
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)
    else:
        sys.stdout.write(line)
    print(f"::notice title=runner mode::{mode}: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(run())
