# Project:   HyperI CI
# File:      src/hyperi_ci/init.py
# Purpose:   Project scaffolding -- generates config, Makefile, and workflow
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Project initialisation for hyperi-ci.

Generates the files a consumer project needs, skipping a Makefile that already
has CI targets:

  - .hyperi-ci.yaml (CI configuration, language-specific defaults)
  - Makefile (quality/test/build targets)
  - .github/workflows/ci.yml (reusable workflow caller)

No .releaserc is generated: CI supplies a central tagger-only semantic-release
config, and a per-repo one with @semantic-release/git caused the issue #37
tag-rewrite damage.
"""

import json
import tomllib
from collections.abc import Collection, Sequence
from itertools import chain
from pathlib import Path
from typing import Any

import yaml

from hyperi_ci import badges, licenses
from hyperi_ci.channel import COOLDOWN_DAYS
from hyperi_ci.common import error, info, run_cmd, success, warn
from hyperi_ci.config import load_config
from hyperi_ci.crate_shape import crate_only
from hyperi_ci.description_source import repo_slug
from hyperi_ci.detect import detect_language
from hyperi_ci.owner import is_ours, other_owner
from hyperi_ci.preflight import unread_secrets
from hyperi_ci.schedule import (
    ScheduleResult,
    ensure_schedule,
    project_cron,
    schedule_block,
)
from hyperi_ci.seed import existing_version_tags
from hyperi_ci.seed import seed_tag as _seed_tag
from hyperi_ci.versions import runtime_version

_CI_REPO = "hyperi-io/hyperi-ci"
_WORKFLOW_REF = "main"

_LANGUAGE_WORKFLOW_MAP: dict[str, str] = {
    "python": "python-ci.yml",
    "rust": "rust-ci.yml",
    "typescript": "ts-ci.yml",
    "golang": "go-ci.yml",
}

# The secrets each reusable workflow declares in `workflow_call` and reads.
# test_init pins these to the workflow files.
_SHARED_SECRETS = (
    "ALERT_BRIDGE_TOKEN",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
    "DOCKERHUB_USERNAME",
    "DOCKERHUB_TOKEN",
    "GH_APP_PRIVATE_KEY",
    "CI_TOOLS_APP_PRIVATE_KEY",
    "HYPERCI_BLOCKED_WORDS",
)
# Credentials for services only our org runs.
OUR_SECRETS = frozenset(
    {
        "ALERT_BRIDGE_TOKEN",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "CI_TOOLS_APP_PRIVATE_KEY",
    }
)
_LANGUAGE_SECRETS: dict[str, tuple[str, ...]] = {
    "python-ci.yml": ("PYPI_TOKEN",),
    "rust-ci.yml": ("CARGO_REGISTRY_TOKEN",),
    "ts-ci.yml": ("NPM_TOKEN",),
    "go-ci.yml": (),
}

# A called workflow is capped by its caller's grant, and the release tail
# needs all five. id-token signs the release keyless (sign.py).
_CALLER_PERMISSIONS = (
    "contents: write",
    "packages: write",
    "issues: write",
    "pull-requests: write",
    "id-token: write",
)


def caller_secrets(workflow_file: str, unread: Collection[str] = ()) -> tuple[str, ...]:
    """Return the secrets a caller of ``workflow_file`` passes by name.

    A called workflow can read every secret its caller passes, so the
    ``unread`` ones are left out.
    """
    names = (*_LANGUAGE_SECRETS.get(workflow_file, ()), *_SHARED_SECRETS)
    return tuple(name for name in names if name not in unread)


_SCAN_GLOBS = ("*.py", "*.rs", "*.go", "*.ts", "*.sh", "Makefile")


def _read_head(path: Path, size: int) -> str:
    """First ``size`` characters of a file, or "" where it cannot be read as text."""
    try:
        return path.read_text(encoding="utf-8")[:size]
    except (OSError, UnicodeDecodeError):
        return ""


def _licence_in(text: str) -> str | None:
    """The licence whose marker text appears in ``text``, if any."""
    for license_id, markers in licenses.LICENSE_MARKERS.items():
        if any(m in text for m in markers):
            return license_id
    return None


def detect_license(project_dir: Path) -> str:
    """Return the licence the project's classification ships under.

    The classification is the only source for a repo of ours, and an undeclared
    one is internal. A fork and anyone else's repo keep their own licence, read
    from the LICENSE file or source headers, and ``NOASSERTION`` when neither
    names one.

    Args:
        project_dir: Project root directory.

    Returns:
        SPDX licence id (e.g. "LicenseRef-HyperI-Proprietary").

    Raises:
        ValueError: A classification marker holds an unknown value.

    """
    from hyperi_ci.classification import resolve_checkout

    resolution, _ = resolve_checkout(project_dir)
    outbound = licenses.outbound(resolution.effective).get("licences") or []
    if is_ours(project_dir) and outbound and outbound[0] != licenses.INHERIT:
        return str(outbound[0])

    found = _licence_in(_read_head(project_dir / "LICENSE", 2000))
    if found:
        return found

    scanned = chain.from_iterable(project_dir.glob(g) for g in _SCAN_GLOBS)
    for f in chain(scanned, (project_dir / "src").rglob("*.py")):
        found = _licence_in(_read_head(f, 500))
        if found:
            return found

    return "NOASSERTION"


def _detect_submodules(project_dir: Path) -> str:
    """Read the ``submodules`` field from ``.hyperi-ci.yaml`` (else "").

    Space-separated submodule paths the CI test job inits, e.g. ``schemas``.
    Written to both ci.yml (the ``submodules`` input) and the regenerated
    ``.hyperi-ci.yaml``, so it survives re-init.
    """
    ci_config = project_dir / ".hyperi-ci.yaml"
    if ci_config.exists():
        try:
            data = yaml.safe_load(ci_config.read_text(encoding="utf-8")) or {}
            declared = data.get("submodules") if isinstance(data, dict) else None
            if isinstance(declared, str) and declared.strip():
                return declared.strip()
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            pass
    return ""


def _file_header(project_name: str, path: str, purpose: str, license_id: str) -> str:
    """Return a generated file's header, with no notice for an empty ``license_id``."""
    header = (
        f"# Project:   {project_name}\n# File:      {path}\n# Purpose:   {purpose}\n"
    )
    if not license_id:
        return header
    holder = "" if license_id == "BUSL-1.1" else " - HYPERI PTY LIMITED"
    return (
        f"{header}"
        "#\n"
        f"# License:   {license_id}{holder}\n"
        "# Copyright: (c) 2026 HYPERI PTY LIMITED\n"
    )


def _render_hyperi_ci_yaml(
    language: str,
    project_name: str,
    license_id: str = licenses.DEFAULT_LICENSE,
    submodules: str = "",
    channel: str = "alpha",
) -> str:
    """Render .hyperi-ci.yaml with language-specific defaults.

    ``channel`` is the maturity stage written to ``release.channel``. A new
    project starts at alpha, and one that already has release history starts
    at release.
    """
    config: dict[str, Any] = {
        "language": language,
        # Information-only lifecycle stage: experimental | alpha | beta | ga |
        # legacy | deprecated.
        "project": {"status": "experimental"},
        "quality": {"enabled": True},
        "test": {"enabled": True},
        "build": {"enabled": True, "strategies": ["native"]},
        "release": {"enabled": True, "channel": channel},
    }

    # Typed Any because ty narrows config["build"] to dict[str, bool | list[str]]
    # and rejects the additions below. It is the same dict object.
    build_section: dict[str, Any] = config["build"]
    if language == "rust":
        config["test"]["coverage"] = False
        build_section["rust"] = {
            "features": "all",
            "targets": [],
        }

    elif language == "golang":
        config["test"]["coverage"] = True
        # Under build, where languages/golang/build.py reads them.
        build_section["golang"] = {
            "targets": ["linux/amd64", "linux/arm64", "darwin/arm64"],
            "cgo": False,
        }

    elif language == "typescript":
        config["test"]["coverage"] = True
        # No package_manager key: detect_package_manager() resolves it.

    if submodules:
        config["submodules"] = submodules

    notice = _file_header(project_name, CONFIG, "HyperI CI configuration", license_id)
    header = (
        f"{notice}"
        "#\n"
        "# Override defaults with HYPERCI_* env vars.\n"
        "# Reference: config/defaults.yaml in hyperi-ci.\n"
        "\n"
    )
    return header + yaml.dump(
        config,
        default_flow_style=False,
        sort_keys=False,
    )


def _render_makefile(
    project_name: str, license_id: str = licenses.DEFAULT_LICENSE
) -> str:
    """Render Makefile content with CI targets."""
    return (
        f"{_file_header(project_name, MAKEFILE, 'CI targets wrapping hyperi-ci', license_id)}"
        "\n"
        ".PHONY: quality test build check\n"
        "\n"
        "quality:\n"
        "\thyperi-ci run quality\n"
        "\n"
        "test:\n"
        "\thyperi-ci run test\n"
        "\n"
        "build:\n"
        "\thyperi-ci run build\n"
        "\n"
        "check:\n"
        "\thyperi-ci check\n"
    )


def _render_workflow(
    project_name: str,
    workflow_file: str,
    license_id: str = licenses.DEFAULT_LICENSE,
    submodules: str = "",
    cron: str | None = None,
    unread: Collection[str] = (),
) -> str:
    """Render consumer .github/workflows/ci.yml content.

    ``cron`` adds the nightly ``schedule:`` trigger, which the plan job runs
    at the full test tier. ``unread`` secrets are not passed on.
    """
    # BOLT is Rust-only, and a caller forwarding an input its reusable
    # workflow does not declare fails to start.
    rust = workflow_file == "rust-ci.yml"
    base = (
        f"{_file_header(project_name, WORKFLOW, 'CI pipeline', license_id)}"
        "\n"
        "name: CI\n"
        "\n"
        '"on":\n'
        "  push:\n"
        '    branches: ["**", "!gh-readonly-queue/**"]\n'
        "  pull_request:\n"
        "    branches: [main]\n"
        "  merge_group:\n"
        "    types: [checks_requested]\n"
        "  workflow_dispatch:\n"
        "    inputs:\n"
        "      tag:\n"
        "        type: string\n"
        "        required: false\n"
        '        default: ""\n'
        '        description: "Tag to re-publish (existing tag). Omit + set from-head to release HEAD."\n'
        "      from-head:\n"
        "        type: string\n"
        "        required: false\n"
        '        default: ""\n'
        "        description: \"'true' to release/retry the current HEAD -- the CI creates the tag (issue #35).\"\n"
        "      bump:\n"
        "        type: string\n"
        "        required: false\n"
        '        default: "auto"\n'
        '        description: "Version resolution for from-head: auto | patch | minor (forced -- release even with no release-worthy commit) | X.Y.Z (exact version)."\n'
        "      skip-optimize:\n"
        "        type: string\n"
        "        required: false\n"
        '        default: ""\n'
        "        description: \"'true' to skip the optimisation stage for this run (Rust: no PGO, no BOLT). Empty = optimisation on.\"\n"
        "      release-unoptimized:\n"
        "        type: string\n"
        "        required: false\n"
        '        default: ""\n'
        "        description: \"'true' to consent, for this run only, to shipping a skipped-optimisation build under a release tag.\"\n"
        "      optimize-tier:\n"
        "        type: string\n"
        "        required: false\n"
        '        default: ""\n'
        "        description: \"'release' to build the release optimisation tier on a run that publishes nothing (Rust: PGO + BOLT).\"\n"
        "      test-tier:\n"
        "        type: choice\n"
        "        required: false\n"
        '        default: "core"\n'
        "        options: [core, full]\n"
        '        description: "full runs the full test tier on this run. core never lowers a tier."\n'
    )
    if rust:
        base += (
            "      bolt-optimize-args:\n"
            "        type: string\n"
            "        required: false\n"
            '        default: ""\n'
            '        description: "Debug only: llvm-bolt flags replacing the BOLT optimise defaults, for a bisect. Needs optimize-tier=release; refused on a run that ships."\n'
        )
    if cron:
        base += schedule_block(cron)
    base += "\npermissions:\n"
    base += "".join(f"  {grant}\n" for grant in _CALLER_PERMISSIONS)
    base += (
        "\n"
        "jobs:\n"
        "  ci:\n"
        f"    uses: {_CI_REPO}/.github/workflows/"
        f"{workflow_file}@{_WORKFLOW_REF}\n"
        "    with:\n"
        "      tag: ${{ inputs.tag || '' }}\n"
        "      from-head: ${{ inputs.from-head || '' }}\n"
        "      bump: ${{ inputs.bump || 'auto' }}\n"
        "      skip-optimize: ${{ inputs.skip-optimize || '' }}\n"
        "      release-unoptimized: ${{ inputs.release-unoptimized || '' }}\n"
        "      optimize-tier: ${{ inputs.optimize-tier || '' }}\n"
        "      test-tier: ${{ inputs.test-tier || 'core' }}\n"
    )
    if rust:
        base += "      bolt-optimize-args: ${{ inputs.bolt-optimize-args || '' }}\n"

    if submodules:
        base += f"      submodules: {submodules}\n"

    base += "    secrets:\n"
    base += "".join(
        f"      {name}: ${{{{ secrets.{name} }}}}\n"
        for name in caller_secrets(workflow_file, unread)
    )
    return base


# A repo whose bundle ships no CONTRIBUTING.md (BUSL) points at the org guide.
GUIDE_POINTER = (
    "This repository follows the [HyperI contributing guide]"
    "(https://github.com/hyperi-io/.github/blob/main/.github/CONTRIBUTING.md).\n"
)


def _bundle_contributing(source: str) -> str | None:
    """Return the CONTRIBUTING.md bundle ``source`` ships, None when it has none.

    Raises:
        RuntimeError: gh could not read the bundle.

    """
    owner, repo, *rest = source.strip("/").split("/")
    where = f"repos/{owner}/{repo}/contents" + "".join(f"/{part}" for part in rest)
    listing = run_cmd(["gh", "api", where], check=False, capture=True)
    if listing.returncode != 0:
        raise RuntimeError(f"gh api {where}: {listing.stderr.strip()}")
    names = {str(e.get("name")) for e in json.loads(listing.stdout or "[]")}
    if "CONTRIBUTING.md" not in names:
        return None
    raw = run_cmd(
        [
            "gh",
            "api",
            "-H",
            "Accept: application/vnd.github.raw+json",
            f"{where}/CONTRIBUTING.md",
        ],
        check=False,
        capture=True,
    )
    if raw.returncode != 0:
        raise RuntimeError(f"gh api {where}/CONTRIBUTING.md: {raw.stderr.strip()}")
    return raw.stdout


def _context_section(text: str) -> str:
    """Return the ``## Context`` section of ``text``, up to the next ``## `` heading."""
    lines = text.splitlines(keepends=True)
    try:
        start = next(i for i, line in enumerate(lines) if line.rstrip() == "## Context")
    except StopIteration:
        return ""
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    return "".join(lines[start:end])


def render_contributing(project_dir: Path, existing: str = "") -> str | None:
    """Return the CONTRIBUTING.md the repo's classification ships.

    None for a fork and for a repo that is not ours.

    The text comes from the classification's licence bundle, else the one-line
    pointer to the org guide. An existing ``## Context`` section is kept as is.

    Raises:
        RuntimeError: gh could not read the bundle.

    """
    from hyperi_ci.classification import resolve_checkout

    resolution, _ = resolve_checkout(project_dir)
    if resolution.effective == "fork" or not is_ours(project_dir):
        return None
    source = licenses.outbound(resolution.effective).get("bundle")
    body = (_bundle_contributing(str(source)) if source else None) or GUIDE_POINTER
    context = _context_section(existing)
    if not context:
        return body
    return body.rstrip("\n") + "\n\n" + context


def _write_file(path: Path, content: str, *, force: bool) -> bool:
    """Write a file, respecting the force flag.

    Args:
        path: Destination file path.
        content: File content to write.
        force: Overwrite if file exists.

    Returns:
        True if the file was written.

    """
    if path.exists() and not force:
        warn(f"  Skipped {path.name} (exists, use --force to overwrite)")
        return False

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    success(f"  Created {path.name}")
    return True


def _package_json(project_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads((project_dir / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _manifest_name(project_dir: Path, language: str) -> str:
    """Return the package name the language's manifest declares, else ""."""
    if language == "rust":
        package = _load_toml(project_dir / "Cargo.toml").get("package", {})
        return str(package.get("name", ""))
    if language == "python":
        project = _load_toml(project_dir / "pyproject.toml").get("project", {})
        return str(project.get("name", ""))
    if language == "typescript":
        return str(_package_json(project_dir).get("name", ""))
    return ""


def _project_name(project_dir: Path, language: str) -> str:
    """Return the GitHub repo name, else the manifest's name, else the directory's.

    A worktree's directory is named for the branch, not the project.
    """
    slug = repo_slug(project_dir)
    if slug:
        return slug.split("/", 1)[1]
    return _manifest_name(project_dir, language) or project_dir.name


def _library_package(project_dir: Path, language: str) -> tuple[bool, str]:
    """Return whether the repo ships a library, and its registry package name."""
    name = _manifest_name(project_dir, language)
    if language == "rust":
        return crate_only(project_dir), name
    if language == "python":
        project = _load_toml(project_dir / "pyproject.toml").get("project", {})
        return not project.get("scripts"), name
    if language == "typescript":
        data = _package_json(project_dir)
        return bool(data) and "bin" not in data and not data.get("private"), name
    return False, ""


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _refresh_badges(project_dir: Path, language: str) -> bool:
    """Write or refresh README.md's badge row. Returns True when it changed."""
    readme = project_dir / "README.md"
    if not readme.is_file():
        info("  Skipped README badges (no README.md)")
        return False
    slug = repo_slug(project_dir)
    if not slug:
        warn("  Skipped README badges (origin is not a GitHub repo)")
        return False
    owner, repo = slug.split("/", 1)
    seen = run_cmd(
        ["gh", "repo", "view", slug, "--json", "visibility", "--jq", ".visibility"],
        capture=True,
        check=False,
    )
    public = seen.returncode == 0 and seen.stdout.strip().upper() == "PUBLIC"
    library, package = _library_package(project_dir, language)
    facts = badges.RepoFacts(
        owner,
        repo,
        public,
        language,
        library,
        package=package if library else "",
        license_id=_licence_in(_read_head(project_dir / "LICENSE", 2000)) or "",
    )
    text = readme.read_text(encoding="utf-8")
    if badges.unmarked_row(text):
        warn(
            f"  Skipped README badges (a badge row sits outside the markers: "
            f"wrap it in {badges.START} and {badges.END} to let init manage it)"
        )
        return False
    updated = badges.refresh(text, badges.render(facts))
    if updated == text:
        info("  Skipped README badges (already current)")
        return False
    readme.write_text(updated, encoding="utf-8", newline="\n")
    success("  Refreshed the README badge row")
    return True


def _makefile_has_ci_targets(project_dir: Path) -> bool:
    """Check if an existing Makefile already has CI targets.

    Args:
        project_dir: Project root directory.

    Returns:
        True if Makefile has quality/test/build targets.

    """
    makefile = project_dir / "Makefile"
    if not makefile.exists():
        return False

    content = makefile.read_text(encoding="utf-8")
    ci_targets = ["quality:", "test:", "build:"]
    return any(target in content for target in ci_targets)


def _has_releaserc(project_dir: Path) -> bool:
    """Check if semantic-release config already exists."""
    candidates = [
        ".releaserc.yaml",
        ".releaserc.yml",
        ".releaserc.json",
        ".releaserc.js",
        "release.config.js",
        "release.config.cjs",
    ]
    return any((project_dir / name).exists() for name in candidates)


def _add_schedule(project_dir: Path) -> int:
    """Add the nightly schedule to an existing ci.yml, leaving it alone if set."""
    workflow_path = project_dir / ".github" / "workflows" / "ci.yml"
    if not workflow_path.is_file():
        error(f"No {workflow_path.relative_to(project_dir)} to add a schedule to")
        return 1
    cron = project_cron(project_dir)
    match ensure_schedule(workflow_path, cron):
        case ScheduleResult.ADDED:
            success(f"  Added schedule cron '{cron}' to ci.yml")
        case ScheduleResult.PRESENT:
            info("  Skipped ci.yml (already has a schedule trigger)")
        case ScheduleResult.UNSUPPORTED:
            warn("  ci.yml `on:` is not a block mapping: add this by hand")
            info(f"  schedule:\n    - cron: '{cron}'")
            return 1
    return 0


CONFIG = ".hyperi-ci.yaml"
MAKEFILE = "Makefile"
WORKFLOW = ".github/workflows/ci.yml"
CONTRIBUTING = "CONTRIBUTING.md"
README = "README.md"
COMMIT_HOOK = ".githooks/commit-msg"
PRE_PUSH_HOOK = ".githooks/pre-push"
_FIRST_PARTY = ("hyperi-ci", "scalo", "grippo")
OUTPUTS = (
    CONFIG,
    MAKEFILE,
    WORKFLOW,
    CONTRIBUTING,
    README,
    COMMIT_HOOK,
    PRE_PUSH_HOOK,
)


def _hook_uvx() -> str:
    """Return the commit hook's uvx command, with the cooldown CI installs under.

    Unpinned, uv takes the default Python and may resolve a release old enough
    to support it.
    """
    exempt = " ".join(f"--exclude-newer-package {name}=P0D" for name in _FIRST_PARTY)
    return (
        f"uvx --python {runtime_version('python')} "
        f"--exclude-newer P{COOLDOWN_DAYS}D {exempt} hyperi-ci"
    )


def init_project(
    project_dir: Path,
    *,
    language: str | None = None,
    force: bool = False,
    seed_tag: bool = True,
    schedule_only: bool = False,
    only: Sequence[str] = (),
) -> int:
    """Initialise a consumer project for hyperi-ci.

    Args:
        project_dir: Project root directory.
        language: Override detected language.
        force: Overwrite existing files, except a .hyperi-ci.yaml, which holds
            the repo's own settings.
        seed_tag: Create the repo's first v* tag when it has none.
        schedule_only: Add the nightly schedule to the existing ci.yml and
            write nothing else.
        only: Rewrite just these outputs (paths from :data:`OUTPUTS`), whether
            or not they exist, and nothing else.

    Returns:
        Exit code (0 = success).

    """
    project_dir = project_dir.resolve()
    if schedule_only:
        return _add_schedule(project_dir)

    named = {name.removeprefix("./") for name in only}
    unknown = sorted(named - set(OUTPUTS))
    if unknown:
        error(f"--only takes {', '.join(OUTPUTS)}, not {', '.join(unknown)}")
        return 1

    def wanted(name: str) -> bool:
        return not named or name in named

    def overwrite(name: str) -> bool:
        return name in named or (force and name != CONFIG)

    detected = language or detect_language(project_dir)
    if not detected:
        error("Could not detect project language")
        info("Use --language: python, rust, typescript, golang")
        return 1

    project_name = _project_name(project_dir, detected)
    ours = is_ours(project_dir)
    license_id = detect_license(project_dir) if ours else ""
    submodules = _detect_submodules(project_dir)
    noted = f" (license: {license_id})" if license_id else ""
    info(f"Initialising {project_name} as {detected} project{noted}")
    if not ours and not repo_slug(project_dir):
        info(
            "  No GitHub remote and no `classification:`, so no licence notice is "
            "written. A HyperI repo sets one of them first."
        )

    workflow_file = _LANGUAGE_WORKFLOW_MAP.get(detected)
    if not workflow_file:
        warn(f"No reusable workflow for {detected}")
        warn("Generating config only")

    files_written = 0

    # A repo with a v* tag already has release history and keeps shipping GA.
    channel = "release" if existing_version_tags(project_dir) else "alpha"
    config_content = _render_hyperi_ci_yaml(
        detected,
        project_name,
        license_id=license_id,
        submodules=submodules,
        channel=channel,
    )
    config_path = project_dir / CONFIG
    if not wanted(CONFIG):
        pass
    elif force and config_path.exists() and not overwrite(CONFIG):
        info(f"  Kept {CONFIG} (the repo's own settings: --only {CONFIG} resets it)")
    elif _write_file(config_path, config_content, force=overwrite(CONFIG)):
        files_written += 1

    if not wanted(MAKEFILE):
        pass
    elif _makefile_has_ci_targets(project_dir) and not overwrite(MAKEFILE):
        info("  Skipped Makefile (already has CI targets)")
    else:
        makefile_content = _render_makefile(project_name, license_id=license_id)
        if _write_file(
            project_dir / MAKEFILE, makefile_content, force=overwrite(MAKEFILE)
        ):
            files_written += 1

    if workflow_file and wanted(WORKFLOW):
        config = load_config(project_dir=project_dir, reload=True)
        unread = unread_secrets(config, project_dir)
        if other_owner(project_dir):
            unread |= OUR_SECRETS
            if config.setting("notify.alerts.url"):
                unread.discard("ALERT_BRIDGE_TOKEN")
        workflow_content = _render_workflow(
            project_name,
            workflow_file,
            license_id=license_id,
            submodules=submodules,
            cron=project_cron(project_dir),
            unread=unread,
        )
        if _write_file(
            project_dir / WORKFLOW, workflow_content, force=overwrite(WORKFLOW)
        ):
            files_written += 1

    # No .releaserc is scaffolded (issue #37): the setup-semantic-release
    # composite supplies a central tagger-only config at CI time.
    if _has_releaserc(project_dir):
        info("  Existing semantic-release config is ignored at CI time: delete it")

    contributing_path = project_dir / CONTRIBUTING
    if not wanted(CONTRIBUTING):
        pass
    elif not contributing_path.exists() or overwrite(CONTRIBUTING):
        existing = (
            contributing_path.read_text(encoding="utf-8")
            if contributing_path.exists()
            else ""
        )
        try:
            contributing_content = render_contributing(project_dir, existing)
        except RuntimeError as exc:
            warn(f"  Skipped CONTRIBUTING.md: {exc}")
            contributing_content = None
        if contributing_content is None:
            info(
                "  Skipped CONTRIBUTING.md (a fork keeps its upstream's)"
                if ours
                else "  Skipped CONTRIBUTING.md (yours to write)"
            )
        elif _write_file(
            contributing_path, contributing_content, force=overwrite(CONTRIBUTING)
        ):
            files_written += 1
    else:
        info("  Skipped CONTRIBUTING.md (already exists)")

    if wanted(README) and _refresh_badges(project_dir, detected):
        files_written += 1

    hook_path = project_dir / COMMIT_HOOK
    if not wanted(COMMIT_HOOK):
        pass
    elif not hook_path.exists() or overwrite(COMMIT_HOOK):
        hook_path.parent.mkdir(parents=True, exist_ok=True)
        hook_path.write_text(
            "#!/usr/bin/env bash\n"
            "# Conventional commit validation hook\n"
            "# Install: git config core.hooksPath .githooks\n"
            "\n"
            "if command -v hyperi-ci >/dev/null 2>&1; then\n"
            '    hyperi-ci check-commit "$1"\n'
            "elif command -v uvx >/dev/null 2>&1; then\n"
            f"    cli=({_hook_uvx()})\n"
            '    if ! "${cli[@]}" --version >/dev/null; then\n'
            '        echo "Warning: hyperi-ci did not start (the reason is above), so this '
            'commit message was not checked. CI checks it." >&2\n'
            "        exit 0\n"
            "    fi\n"
            '    "${cli[@]}" check-commit "$1"\n'
            "else\n"
            '    echo "Warning: hyperi-ci not found -- skipping commit validation" >&2\n'
            "    exit 0\n"
            "fi\n",
            encoding="utf-8",
            newline="\n",
        )
        hook_path.chmod(0o755)
        info(f"  Created: {hook_path}")
        files_written += 1
    else:
        info("  Skipped .githooks/commit-msg (already exists)")

    pre_push_path = project_dir / PRE_PUSH_HOOK
    if not wanted(PRE_PUSH_HOOK):
        pass
    elif not pre_push_path.exists() or overwrite(PRE_PUSH_HOOK):
        pre_push_path.parent.mkdir(parents=True, exist_ok=True)
        pre_push_path.write_text(
            "#!/usr/bin/env bash\n"
            "# Enforce hyperi-ci push instead of bare git push\n"
            "# hyperi-ci push sets HYPERCI_PUSH=1 before calling git push\n"
            "# A contributor without hyperi-ci pushes as usual\n"
            "\n"
            'if [ "${HYPERCI_PUSH:-}" = "1" ] || ! command -v hyperi-ci >/dev/null 2>&1; then\n'
            "    exit 0\n"
            "fi\n"
            "\n"
            "cat >&2 <<'EOF'\n"
            "\n"
            "  Push blocked. Use hyperi-ci push instead of git push.\n"
            "\n"
            "    hyperi-ci push            # normal push with pre-checks\n"
            "    hyperi-ci push --release  # push + auto-publish if CI passes\n"
            "\n"
            "EOF\n"
            "exit 1\n",
            encoding="utf-8",
            newline="\n",
        )
        pre_push_path.chmod(0o755)
        info(f"  Created: {pre_push_path}")
        files_written += 1
    else:
        info("  Skipped .githooks/pre-push (already exists)")

    if files_written == 0:
        warn("No files written (all already exist)")
    else:
        success(f"Initialised {files_written} file(s)")

    if seed_tag and not named:
        # The version pipeline reads git tags only (issue #85). No-op once any
        # v* tag exists, and a bare directory declines.
        _seed_tag(project_dir=project_dir)

    return 0
