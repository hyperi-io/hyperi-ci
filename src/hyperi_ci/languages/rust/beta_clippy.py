# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/beta_clippy.py
# Purpose:   Decide when clippy also runs on the beta toolchain, and install it
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""The opt-in clippy pass on beta Rust, ``quality.rust.clippy_beta``.

Beta is the next stable, so its lints show up to six weeks before they can fail
a pull request. The pass runs on a scheduled run on a free runner and nowhere
else, so it never holds up a pull request or costs a paid minute.
"""

import os
import re
import subprocess
from collections.abc import Mapping

from hyperi_ci.common import info, run_cmd, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.quality_common import checked_mode, is_skipped
from hyperi_ci.swap import HOST_ENV, MODE_ENV

TOOLCHAIN = "beta"
LABEL_ENV = "HYPERCI_RUNNER_LABEL"

# GitHub bills a larger runner on a public repo too, and its label is any other name.
_FREE_LABEL = re.compile(r"ubuntu-(?:latest|\d\d\.\d\d)(?:-arm)?")
_INSTALL_TIMEOUT_SECS = 600


def _why_not(env: Mapping[str, str]) -> str | None:
    """Return why this run takes no beta pass, or None when it does."""
    if env.get("GITHUB_EVENT_NAME") != "schedule":
        return "it runs on a scheduled run only"
    label = env.get(LABEL_ENV, "").strip()
    free = (
        env.get(MODE_ENV) == "free"
        and env.get(HOST_ENV) == "github-hosted"
        and _FREE_LABEL.fullmatch(label)
    )
    return None if free else f"runner '{label or 'unknown'}' is not a free one"


def ready(config: CIConfig) -> bool:
    """Install beta clippy when the repo opted in and this run may use it.

    Args:
        config: Merged CI configuration.

    Returns:
        True when ``cargo +beta clippy`` is ready to run.

    """
    raw = config.setting("quality.rust.clippy_beta")
    mode, _ = checked_mode("quality.rust.clippy_beta", raw, "disabled")
    if mode == "disabled" or is_skipped("clippy_beta"):
        return False
    if reason := _why_not(os.environ):
        info(f"  clippy on beta Rust: skipped, {reason}")
        return False
    install = ["rustup", "toolchain", "install", TOOLCHAIN, "--profile", "minimal"]
    install += ["--component", "clippy", "--no-self-update"]
    try:
        result = run_cmd(
            install, check=False, capture=True, timeout=_INSTALL_TIMEOUT_SECS
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        warn(f"  clippy on beta Rust: not run, rustup failed: {exc}")
        return False
    if result.returncode != 0:
        detail = (result.stderr or "").strip() or f"exit {result.returncode}"
        warn(f"  clippy on beta Rust: not run, rustup failed: {detail}")
        return False
    return True
