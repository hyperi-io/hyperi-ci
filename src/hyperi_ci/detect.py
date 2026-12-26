# Project:   HyperI CI
# File:      src/hyperi_ci/detect.py
# Purpose:   Auto-detect project language from file markers
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Auto-detect project language from file markers.

Override detection:
  1. Environment variable: HYPERI_CI_LANGUAGE=rust
  2. Config file: .hyperi-ci.yaml with 'language: rust'

'none' declares a project with no language, such as charts and OpenTofu.
"""

import os
from pathlib import Path

import yaml

from hyperi_ci.common import warn
from hyperi_ci.project_config import CONFIG_FILES

#: The declared value for a project with no language.
NO_LANGUAGE = "none"

LANGUAGE_MARKERS: dict[str, list[str]] = {
    "python": ["pyproject.toml", "setup.py", "requirements.txt", "setup.cfg"],
    "typescript": ["tsconfig.json"],
    "javascript": ["package.json"],
    "rust": ["Cargo.toml"],
    "golang": ["go.mod", "go.sum"],
}


def _get_override_language(project_dir: Path | None = None) -> str | None:
    """Check for language override from environment or config file."""
    env_lang = os.environ.get("HYPERI_CI_LANGUAGE")
    if env_lang:
        return env_lang.lower().strip()

    project_dir = project_dir or Path.cwd()
    for config_name in CONFIG_FILES:
        config_file = project_dir / config_name
        if not config_file.exists():
            continue
        try:
            with open(config_file, encoding="utf-8") as f:
                config = yaml.safe_load(f)
                if config and isinstance(config, dict):
                    lang = config.get("language")
                    if lang:
                        return str(lang).lower().strip()
        except (OSError, yaml.YAMLError) as exc:
            warn(f"{config_file}: could not read a language override ({exc})")

    return None


def declares_no_language(project_dir: Path | None = None) -> bool:
    """Return True when the environment or config file says ``none``."""
    return _get_override_language(project_dir) == NO_LANGUAGE


def detect_language(project_dir: Path | None = None) -> str | None:
    """Detect primary language from project files.

    Args:
        project_dir: Directory to scan. Defaults to cwd.

    Returns:
        Language name (lowercase), or None if not detected or declared
        ``none``.

    """
    project_dir = project_dir or Path.cwd()

    override = _get_override_language(project_dir)
    if override:
        return None if override == NO_LANGUAGE else override

    for lang, markers in LANGUAGE_MARKERS.items():
        if any((project_dir / marker).exists() for marker in markers):
            if lang == "javascript" and (project_dir / "tsconfig.json").exists():
                continue
            return lang

    return None
