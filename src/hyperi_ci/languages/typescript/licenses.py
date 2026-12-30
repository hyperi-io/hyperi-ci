# Project:   HyperI CI
# File:      src/hyperi_ci/languages/typescript/licenses.py
# Purpose:   npm dependency-licence gate (license-checker -> licence policy)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""npm dependency-licence gate.

license-checker-rseidelsohn reads the installed ``node_modules``, so npm, pnpm
and yarn projects are judged the same way, and ``--production`` leaves dev
dependencies out. A workspace root keeps the packages ``npm ls --omit=dev``
lists instead. Each package is loaded unmodified at runtime, so it is judged as
an ``import``.
"""

import json
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from hyperi_ci.common import error, info, run_cmd
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.quality_common import emit_tool_output, resolve_tool_mode
from hyperi_ci.quality.dep_licenses import (
    Finding,
    Mode,
    NoticeEntry,
    Override,
    Policy,
    PolicyError,
    fail,
    find_override,
    judge,
    load_settings,
    notice_entry,
    project_path,
    quote,
)
from hyperi_ci.quality.licence_files import PackageFiles, package_files, read_texts
from hyperi_ci.quality.vendored_licenses import finish_with_copied_in
from hyperi_ci.repo_path import checkout_root
from hyperi_ci.versions import tool_version

# license-checker marks a licence it guessed from file text with a trailing `*`.
_GUESSED = "*"

# license-checker 5.0.1 prints this, exits 0 and writes no file when the
# production set is empty, as in a repo that only installs dev tooling.
_NOTHING_SHIPPED = "No packages found in this path"


def _split_key(key: str) -> tuple[str, str]:
    # `@scope/name@1.2.3` splits on its last `@`.
    name, _, version = key.rpartition("@")
    return name, version


def _package_files(record: Mapping[str, Any], name: str) -> PackageFiles:
    if not record.get("path"):
        return PackageFiles(Path())
    root = Path(str(record["path"]))
    # A workspace package can link to a text in the repo root.
    return package_files(root, name, [root, checkout_root()])


def _licence_expression(record: Mapping[str, Any]) -> str | None:
    raw = record.get("licenses")
    # An old-style `licenses` array lists alternatives.
    expression = " OR ".join(raw) if isinstance(raw, list) else raw
    if not expression or str(expression).endswith(_GUESSED):
        return None
    return str(expression)


def findings_for(
    records: Mapping[str, Mapping[str, Any]],
    policy: Policy,
    overrides: Sequence[Override],
) -> list[Finding]:
    """Judge each production package license-checker reported.

    Args:
        records: license-checker JSON, keyed ``name@version``.
        policy: The effective policy.
        overrides: The repo's per-dependency answers.

    Returns:
        One finding per package.

    """
    findings = []
    for key in sorted(records):
        record = records[key]
        name, version = _split_key(key)
        override = find_override(overrides, "npm", name, version)
        if override is not None:
            raw, source, evidence = override.licence, "override", override.reason
        else:
            raw, source, evidence = _licence_expression(record), "metadata", "license"
        spdx, verdict, obligations, rule = judge(
            raw, Mode.IMPORT, policy, override=override is not None
        )
        if rule == "undeclared":
            files = _package_files(record, name).licences
            if files:
                source = "license-file"
                evidence = f"{project_path(files[0])}: {quote(read_texts(files))}"
        findings.append(
            Finding(
                "npm",
                name,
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


def notice_entries(
    records: Mapping[str, Mapping[str, Any]], findings: Sequence[Finding]
) -> list[NoticeEntry]:
    """Pair each finding with the licence and notice texts in its package dir."""
    entries = []
    for finding in findings:
        record = records[f"{finding.name}@{finding.version}"]
        entries.append(notice_entry(finding, _package_files(record, finding.name)))
    return entries


def _checker_cmd(output: Path, *, production: bool) -> list[str]:
    package = "license-checker-rseidelsohn"
    return [
        "npx",
        "--yes",
        f"{package}@{tool_version(package)}",
        "--start",
        ".",
        *(["--production"] if production else []),
        "--json",
        "--excludePrivatePackages",
        "--out",
        str(output),
    ]


def workspace_names(own: Mapping[str, Any]) -> set[str]:
    """Return the names of the root's workspace packages, the project's own code."""
    patterns = own.get("workspaces", [])
    # yarn also takes `{"packages": [...]}`.
    if isinstance(patterns, Mapping):
        patterns = patterns.get("packages", [])
    names = set()
    for pattern in patterns:
        for manifest in Path().glob(f"{pattern}/package.json"):
            name = json.loads(manifest.read_text(encoding="utf-8")).get("name")
            if name:
                names.add(name)
    return names


def _keys(tree: Mapping[str, Any], own: set[str]) -> set[str]:
    keys = set()
    for alias, node in tree.get("dependencies", {}).items():
        # `--long` gives the real name, which license-checker keys an alias by.
        name = node.get("name") or alias
        local = str(node.get("resolved", "")).startswith("file:") or name in own
        if node.get("version") and not node.get("missing") and not local:
            keys.add(f"{name}@{node['version']}")
        keys |= _keys(node, own)
    return keys


def production_keys(own: set[str]) -> set[str] | None:
    """Return ``name@version`` for every production package npm lists, else None.

    license-checker's ``--production`` follows only the root's own
    ``dependencies``, so it finds nothing under a workspace root. ``npm ls``
    follows the workspace packages, in a yarn or an npm tree. The packages
    named in ``own`` are left out.
    """
    # npm ls exits 1 on a peer or extraneous problem and still prints the tree.
    result = run_cmd(
        ["npm", "ls", "--all", "--omit=dev", "--json", "--long"],
        check=False,
        capture=True,
    )
    try:
        return _keys(json.loads(result.stdout), own)
    except (json.JSONDecodeError, AttributeError):
        return None


def run_gate(config: CIConfig, mode: str | None = None) -> bool:
    """Run the dependency-licence gate for an npm, pnpm or yarn project.

    Args:
        config: Merged CI configuration.
        mode: ``blocking`` or ``warn``, default the configured mode.

    Returns:
        True if the pipeline should continue, False on a blocking failure.

    """
    mode = mode or resolve_tool_mode("dep_licenses", config, default="warn")
    if mode == "disabled":
        return True
    if not Path("node_modules").is_dir():
        return fail("  dep licences: no node_modules, nothing checked", mode)
    try:
        policy, overrides = load_settings(config)
    except PolicyError as exc:
        error(f"  dep licences: {exc}")
        return False

    own = json.loads(Path("package.json").read_text(encoding="utf-8"))
    workspaces = "workspaces" in own
    with tempfile.TemporaryDirectory(prefix="hyperi-ci-licences-") as tmp:
        output = Path(tmp) / "licences.json"
        cmd = _checker_cmd(output, production=not workspaces)
        try:
            result = run_cmd(cmd, check=False, capture=True)
            shipped = production_keys(workspace_names(own)) if workspaces else None
        except OSError:
            return fail("  dep licences: npx is not installed, nothing checked", mode)
        said = f"{result.stdout}\n{result.stderr}"
        if result.returncode == 0 and _NOTHING_SHIPPED in said:
            info("  dep licences: no production npm dependencies")
            records = {}
        elif result.returncode != 0 or not output.is_file():
            emit_tool_output("license-checker", result.stderr)
            return fail("  dep licences: license-checker failed, nothing checked", mode)
        else:
            records = json.loads(output.read_text(encoding="utf-8"))

    if workspaces:
        if shipped is None:
            return fail("  dep licences: npm ls failed, nothing checked", mode)
        missed = sorted(shipped - records.keys())
        if missed:
            return fail(
                f"  dep licences: license-checker missed {len(missed)} packages "
                f"npm ls lists, e.g. {', '.join(missed[:5])}",
                mode,
            )
        records = {key: record for key, record in records.items() if key in shipped}
    # A project without `"private": true` lists itself, and it is not a dependency.
    records.pop(f"{own.get('name')}@{own.get('version')}", None)
    findings = findings_for(records, policy, overrides)
    tools = {"license-checker-rseidelsohn": tool_version("license-checker-rseidelsohn")}
    entries = notice_entries(records, findings)
    return finish_with_copied_in(
        config, findings, entries, policy, tools, mode, overrides
    )
