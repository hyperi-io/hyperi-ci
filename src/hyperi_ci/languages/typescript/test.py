# Project:   HyperI CI
# File:      src/hyperi_ci/languages/typescript/test.py
# Purpose:   TypeScript test handler (package script and runner detection)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""TypeScript test handler.

The test tier picks the package script: ``test:<tier>`` when package.json
defines one, else ``test``. A tier script runs as the project wrote it, with no
coverage flag appended, because it may not be vitest or jest at all.
"""

import shlex
import shutil
from pathlib import Path, PurePosixPath

from hyperi_ci.common import error, info, run_cmd, success
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.tiering import (
    SuiteTier,
    announce_tier,
    handler_tier,
    warn_full_ran_core,
)
from hyperi_ci.languages.typescript._common import (
    detect_package_manager,
    ensure_pm_available,
    package_script_env,
    package_scripts,
    read_package_json,
)

_DEFAULT_SCRIPT = "test"
_COVERAGE_RUNNERS = ("vitest", "jest")
# Playwright and Cypress exit 1 on `--coverage`.
_NAMED_RUNNERS = (*_COVERAGE_RUNNERS, "playwright", "cypress")
_COMMAND_SEPARATORS = frozenset(";&|()")


def _last_command_runner(script: object) -> str | None:
    """Return the runner named by a script's last command, or None.

    The package manager appends flags to the end of the script, so only its last
    command receives them.
    """
    if not isinstance(script, str):
        return None
    lexer = shlex.shlex(script, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:  # Unbalanced quote
        return None
    runner = None
    for token in tokens:
        if token and set(token) <= _COMMAND_SEPARATORS:
            runner = None
        elif runner is None:
            name = PurePosixPath(token).name
            runner = name if name in _NAMED_RUNNERS else None
    return runner


def _detect_test_runner(config: CIConfig) -> str:
    """Return the configured runner, else the script's, else the installed one.

    A wrapper such as ``turbo run test`` names no runner and falls back to vitest,
    so the coverage flag still reaches the packages it runs.
    """
    configured = config.setting("test.typescript.runner")
    if configured != "auto":
        return configured

    if named := _last_command_runner(package_scripts().get(_DEFAULT_SCRIPT)):
        return named

    dev_deps = read_package_json().get("devDependencies")
    if isinstance(dev_deps, dict) and "jest" in dev_deps and "vitest" not in dev_deps:
        return "jest"
    return "vitest"


def _select_script(test_tier: SuiteTier) -> str:
    """Return ``test:<tier>`` when package.json defines it, else ``test``."""
    tier_script = f"{_DEFAULT_SCRIPT}:{test_tier}"
    if tier_script in package_scripts():
        info(f"  Test script: {tier_script} (package.json defines it)")
        return tier_script
    info(f"  Test script: {_DEFAULT_SCRIPT} (package.json has no {tier_script})")
    return _DEFAULT_SCRIPT


def run(config: CIConfig, extra_env: dict[str, str] | None = None) -> int:
    """Run TypeScript tests."""
    info("Running TypeScript tests...")
    pm = detect_package_manager()
    if not ensure_pm_available(pm):
        error(f"{pm} is not available and could not be installed")
        return 1
    runner = _detect_test_runner(config)
    test_tier = handler_tier(extra_env)
    script = _select_script(test_tier)

    cmd = [pm, "run", script]

    if script == _DEFAULT_SCRIPT and config.setting("test.coverage"):
        if runner in _COVERAGE_RUNNERS:
            cmd.extend(["--", "--coverage"])
        else:
            info(f"  Coverage: not requested ({runner} is not vitest or jest)")

    if test_tier is SuiteTier.FULL and script == _DEFAULT_SCRIPT:
        warn_full_ran_core(f"package.json has no {_DEFAULT_SCRIPT}:{test_tier}")

    result = run_cmd(cmd, check=False, env=package_script_env())
    if test_tier is SuiteTier.FULL and script != _DEFAULT_SCRIPT:
        announce_tier(test_tier, f"ran package script {script}")
    if result.returncode != 0:
        error("TypeScript tests failed")
        return result.returncode

    # Copied to test-results/ for artifact upload.
    results_dir = Path("test-results")
    coverage_dir = Path("coverage")
    if coverage_dir.exists() and coverage_dir.is_dir():
        results_dir.mkdir(exist_ok=True)
        dest = results_dir / "coverage"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(coverage_dir, dest)
        info(f"  Coverage report: {dest}")

    success("TypeScript tests passed")
    return 0
