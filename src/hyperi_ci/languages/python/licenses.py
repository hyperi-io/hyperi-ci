# Project:   HyperI CI
# File:      src/hyperi_ci/languages/python/licenses.py
# Purpose:   Python dependency-licence gate (pip-licenses -> licence policy)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Python dependency-licence gate.

pip-licenses reads the project's environment from outside it, so its own
dependencies are never judged. Only the lock's runtime set (every extra, no
dev group, not the project itself) is judged, each as an unmodified import.
"""

import importlib.metadata
import json
import shutil
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from packaging.licenses import InvalidLicenseExpression, canonicalize_license_expression
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name, canonicalize_version

from hyperi_ci.common import error, info, run_cmd, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.quality_common import (
    emit_tool_output,
    resolve_tool_mode,
    uvx_from,
)
from hyperi_ci.quality.dep_licenses import (
    Finding,
    Mode,
    NoticeEntry,
    Override,
    Policy,
    PolicyError,
    Verdict,
    fail,
    find_override,
    judge,
    load_settings,
    notice_entry,
    project_path,
    quote,
)
from hyperi_ci.quality.licence_files import (
    LICENCE_PREFIXES,
    NOTICE_PREFIXES,
    PackageFiles,
    is_named,
    is_text,
    package_files,
    read_texts,
)
from hyperi_ci.quality.vendored_licenses import finish_with_copied_in
from hyperi_ci.versions import tool_version

# The lock's shipped set: every extra, no dependency group, not the project.
_RUNTIME_EXPORT = [
    "uv",
    "export",
    "--frozen",
    "--no-dev",
    "--all-extras",
    "--no-hashes",
    "--no-header",
    "--no-annotate",
    "--no-emit-project",
    "--no-emit-workspace",
    "--no-emit-local",
    "--format",
    "requirements-txt",
]

_UNKNOWN = "UNKNOWN"

_PROJECT_PYTHON = [
    "uv",
    "run",
    "--no-sync",
    "python",
    "-c",
    "import platform, sys; print(sys.executable, platform.python_version(), "
    "*filter(None, sys.path), sep='\\n')",
]


def runtime_packages(
    export_text: str, python_version: str
) -> tuple[dict[str, str], list[str]]:
    """Return the pins a ``uv export`` installs here, and those it does not.

    Args:
        export_text: requirements.txt text with ``name==version`` lines.
        python_version: Full version of the project's Python. A marker read
            against hyperi-ci's own Python picks the wrong pin of a package
            the lock forks by version.

    Returns:
        Canonical name to version for every requirement this platform installs
        (empty for a git or URL reference), and the names no line installs
        here.

    """
    environment = {
        "python_full_version": python_version,
        "python_version": ".".join(python_version.split(".")[:2]),
    }
    pins: dict[str, str] = {}
    elsewhere: list[str] = []
    for line in export_text.splitlines():
        text = line.strip()
        if not text or text.startswith(("#", "-")):
            continue
        try:
            requirement = Requirement(text)
        except InvalidRequirement:
            continue
        name = canonicalize_name(requirement.name)
        marker = requirement.marker
        if marker is not None and not marker.evaluate(environment):
            elsewhere.append(name)
            continue
        # A git or URL reference has no `==` pin, and it still ships.
        versions = [s.version for s in requirement.specifier if s.operator == "=="]
        pins[name] = versions[0] if versions else ""
    return pins, [name for name in dict.fromkeys(elsewhere) if name not in pins]


def installed_files(
    sites: Sequence[str], versions: Mapping[str, str]
) -> dict[str, PackageFiles]:
    """Return the licence and notice files each installed package ships.

    Read from the wheel's own dist-info, because pip-licenses returns one text
    of the several a package such as numpy ships.

    Args:
        sites: The project interpreter's ``sys.path``.
        versions: Canonical name to locked version, empty when it has no pin.

    Returns:
        The files by canonical name.

    """
    installed: dict[str, dict[str, Path]] = {}
    for site in sites:
        # A removed package can leave a dist-info with no METADATA.
        for metadata in sorted(Path(site).glob("*.dist-info/METADATA")):
            info_dir = metadata.parent
            name, _, version = info_dir.stem.rpartition("-")
            copies = installed.setdefault(canonicalize_name(name), {})
            copies.setdefault(canonicalize_version(version), info_dir)
    found = {}
    for name, version in versions.items():
        copies = installed.get(name)
        if not copies:
            warn(f"  dep licences: no dist-info for {name}, so its texts are not read")
            continue
        # An upgrade can leave the old version's dist-info behind.
        first = next(iter(copies.values()))
        found[name] = _wheel_files(copies.get(canonicalize_version(version), first))
    return found


def _wheel_files(info_dir: Path) -> PackageFiles:
    # uv can install a wheel as links into its cache, so no owner is checked.
    files = package_files(info_dir, info_dir.stem)
    dist = importlib.metadata.Distribution.at(info_dir)
    # The wheel's own files sit directly in `licenses`, a copied-in one's deeper.
    direct = [path for path in files.folder if path.parent.parent == info_dir]
    # Some wheels ship theirs only beside the code, as <package>/LICENSE.
    beside = [
        info_dir.parent / file
        for file in dist.files or []
        if len(file.parts) == 2 and file.parts[0] not in ("..", "/")
    ]

    def own(at_root: Sequence[Path], prefixes: tuple[str, ...]) -> list[Path]:
        in_info = [*at_root, *(path for path in direct if is_named(path, prefixes))]
        return in_info or sorted(
            path
            for path in beside
            if is_named(path, prefixes)
            and path.is_file()
            and is_text(path, info_dir.stem)
        )

    licences = own(files.licences, LICENCE_PREFIXES)
    notices = own(files.notices, NOTICE_PREFIXES)
    # An older wheel keeps the rest its metadata names in the dist-info itself.
    declared = dist.metadata.get_all("License-File") or []
    flat = [info_dir / name for name in declared if Path(name).name == name]
    others = [
        path for path in flat if path.is_file() and is_text(path, info_dir.stem)
    ] + list(files.folder)
    return PackageFiles(
        info_dir,
        licences,
        notices,
        [path for path in others if path not in (*licences, *notices)],
    )


def declared_licence(record: Mapping[str, Any]) -> str:
    """Return the most specific licence a pip-licenses ``--from=all`` record declares.

    ``License-Expression`` first, then a ``License`` field that parses as SPDX,
    then the trove classifiers, then whatever ``License`` holds. pip-licenses'
    own ``mixed`` order puts the classifiers first, so ``License: BSD-3-Clause``
    reads as a bare ``BSD License``.

    Args:
        record: One pip-licenses JSON record.

    Returns:
        The licence to judge, ``UNKNOWN`` when the record declares none.

    """
    expression = str(record.get("License-Expression") or _UNKNOWN)
    if expression != _UNKNOWN:
        return expression
    metadata = str(record.get("License-Metadata") or _UNKNOWN)
    try:
        canonicalize_license_expression(metadata)
    except InvalidLicenseExpression:
        classifier = str(record.get("License-Classifier") or _UNKNOWN)
        return classifier if classifier != _UNKNOWN else metadata
    return metadata


def findings_for(
    packages: Sequence[Mapping[str, Any]],
    runtime: Mapping[str, str],
    policy: Policy,
    overrides: Sequence[Override],
    files: Mapping[str, PackageFiles] | None = None,
) -> list[Finding]:
    """Judge each runtime package pip-licenses reported.

    A runtime package pip-licenses did not report is ask: it was never seen.

    Args:
        packages: pip-licenses JSON records.
        runtime: Canonical name to version for the lock's shipped set.
        policy: The effective policy.
        overrides: The repo's per-dependency answers.
        files: The :func:`installed_files`, quoted when metadata declares nothing.

    Returns:
        One finding per runtime package.

    """
    by_name = {canonicalize_name(str(p.get("Name", ""))): p for p in packages}
    findings = []
    for name, version in sorted(runtime.items()):
        package = by_name.get(name)
        if package is None:
            findings.append(
                Finding(
                    "pypi",
                    name,
                    version,
                    None,
                    "missing",
                    "in uv.lock but not installed: an extra the venv was not synced with? Run `uv sync --all-extras`",
                    Mode.IMPORT,
                    Verdict.ASK,
                    (),
                    "missing",
                )
            )
            continue
        version = version or str(package.get("Version") or "")
        override = find_override(overrides, "pypi", name, version)
        if override is not None:
            raw, source, evidence = override.licence, "override", override.reason
        else:
            raw, source = str(package.get("License") or ""), "metadata"
            evidence = "License"
        spdx, verdict, obligations, rule = judge(
            raw, Mode.IMPORT, policy, override=override is not None
        )
        shipped = (files or {}).get(name)
        if rule == "undeclared" and shipped and shipped.licences:
            source = "license-file"
            first = project_path(shipped.licences[0])
            evidence = f"{first}: {quote(read_texts(shipped.licences))}"
        findings.append(
            Finding(
                "pypi",
                str(package.get("Name")),
                version,
                spdx,
                source,
                evidence,
                Mode.IMPORT,
                verdict,
                obligations,
                rule,
            )
        )
    return findings


def _pip_licenses_cmd(python: str, output: Path) -> list[str]:
    spec = f"pip-licenses=={tool_version('pip-licenses')}"
    return [
        *uvx_from(spec),
        "pip-licenses",
        "--python",
        python,
        "--format=json",
        "--from=all",
        # pip-licenses otherwise drops its own dependencies (wcwidth, prettytable).
        "--with-system",
        "--output-file",
        str(output),
    ]


def run_gate(config: CIConfig, mode: str | None = None) -> bool:
    """Run the dependency-licence gate for a Python project.

    Args:
        config: Merged CI configuration.
        mode: ``blocking`` or ``warn``, default the configured mode.

    Returns:
        True if the pipeline should continue, False on a blocking failure.

    """
    mode = mode or resolve_tool_mode("dep_licenses", config, default="warn")
    if mode == "disabled":
        return True
    try:
        policy, overrides = load_settings(config)
    except PolicyError as exc:
        error(f"  dep licences: {exc}")
        return False
    if not Path("uv.lock").is_file():
        info("  dep licences: no uv.lock, so only copied-in files are judged")
        return finish_with_copied_in(config, [], [], policy, {}, mode, overrides)
    if not shutil.which("uv"):
        return fail("  dep licences: uv is not installed, nothing checked", mode)

    exported = run_cmd(_RUNTIME_EXPORT, check=False, capture=True)
    if exported.returncode != 0:
        emit_tool_output("uv export", exported.stderr)
        return fail("  dep licences: could not export uv.lock, nothing checked", mode)
    # `uv run` resolves the project's own environment, where `uv python find`
    # follows an inherited VIRTUAL_ENV.
    found = run_cmd(_PROJECT_PYTHON, check=False, capture=True)
    interpreter = found.stdout.splitlines()
    if found.returncode != 0 or len(interpreter) < 3:
        return fail("  dep licences: no project interpreter, nothing checked", mode)
    python, python_version, *sites = interpreter

    runtime, elsewhere = runtime_packages(exported.stdout, python_version)
    if elsewhere:
        info(f"  dep licences: not installed on this platform: {', '.join(elsewhere)}")

    with tempfile.TemporaryDirectory(prefix="hyperi-ci-licences-") as tmp:
        output = Path(tmp) / "licences.json"
        result = run_cmd(_pip_licenses_cmd(python, output), check=False, capture=True)
        if result.returncode != 0 or not output.is_file():
            emit_tool_output("pip-licenses", result.stderr)
            return fail("  dep licences: pip-licenses failed, nothing checked", mode)
        packages = [
            {**record, "License": declared_licence(record)}
            for record in json.loads(output.read_text(encoding="utf-8"))
        ]

    files = installed_files(sites, runtime)
    findings = findings_for(packages, runtime, policy, overrides, files)
    tools = {"pip-licenses": tool_version("pip-licenses")}
    entries = notice_entries(files, findings)
    return finish_with_copied_in(
        config, findings, entries, policy, tools, mode, overrides
    )


def notice_entries(
    files: Mapping[str, PackageFiles], findings: Sequence[Finding]
) -> list[NoticeEntry]:
    """Pair each finding with the licence and notice texts its package shipped."""
    entries = []
    for finding in findings:
        shipped = files.get(canonicalize_name(finding.name))
        if shipped is None:
            entries.append(NoticeEntry(finding, None, None))
        else:
            entries.append(notice_entry(finding, shipped))
    return entries
