# Project:   HyperI CI
# File:      src/hyperi_ci/owner.py
# Purpose:   Whose repo this is, so ours never lends another its name or accounts
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Whose GitHub account a repo belongs to.

Our licence notice, container namespace and binary store apply to our own
repos. Every other repo publishes under its owner.
"""

from pathlib import Path


def other_owner(root: Path | None = None) -> str:
    """Return the repo's GitHub owner when it is not our org, else "".

    An owner nobody can read, such as a checkout with no GitHub remote, also
    gives "".
    """
    from hyperi_ci.config import load_org_config
    from hyperi_ci.description_source import repo_slug

    owner = (repo_slug(root) or "").partition("/")[0]
    return "" if owner.lower() == load_org_config().ghcr_org.lower() else owner


def is_ours(root: Path) -> bool:
    """Return whether a repo is ours: our org owns it, or it declares a category.

    The category answers only where no GitHub owner can be read.

    Raises:
        ValueError: A classification marker holds an unknown value.

    """
    from hyperi_ci.classification import resolve_checkout
    from hyperi_ci.description_source import repo_slug

    if repo_slug(root):
        return not other_owner(root)
    return bool(resolve_checkout(root)[0].value)
