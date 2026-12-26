# Project:   HyperI CI
# File:      src/hyperi_ci/quality/checkov.py
# Purpose:   Checkov IaC security scanning (ADVISORY, Path B)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Checkov IaC misconfiguration scanning, advisory by default.

Checkov reads Kubernetes manifests, Helm charts, Kustomize and OpenTofu, and
templates Helm and Kustomize itself. It runs through uvx at the versions.yaml pin.

The default mode is ``warn`` because its 1000+ policies would fail an existing
estate on day one; a repo escalates to ``blocking`` once tuned. Frameworks and
a skip-list keep it off gitleaks' and hadolint's ground.
"""

import dataclasses
import shutil
import subprocess
import tempfile
from pathlib import Path

from hyperi_ci.common import info, run_cmd, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.quality_common import resolve_tool_cmd, resolve_tool_mode
from hyperi_ci.quality import findings as fdg
from hyperi_ci.tools import missing_tool_notice, note_not_run
from hyperi_ci.versions import tool_field, tool_version

_DEFAULT_FRAMEWORKS = ["kubernetes", "helm", "kustomize", "terraform"]
# Regexes for --skip-path: worktree copies and scratch.
_DEFAULT_SKIP_PATHS = [r".*/\.worktrees/.*", r".*/\.tmp/.*"]
# Output lines quoted when checkov exits with no report.
_FAILURE_LINES = 8


def _base_cmd() -> list[str] | None:
    """Return the pinned checkov invocation (uvx, else PATH), or None."""
    cmd = resolve_tool_cmd(
        ["checkov"],
        via="uvx",
        spec=f"checkov=={tool_version('checkov')}",
        python=tool_field("checkov", "python"),
    )
    return cmd if shutil.which(cmd[0]) else None


def _in_tree(finding: fdg.Finding, root: Path) -> fdg.Finding:
    """Point a finding at the longest tail of its path that exists under ``root``.

    Checkov names a rendered Helm template through its own temp dir, with the
    chart's name after the chart's directory, as ``helm template`` writes it:
    ``tmpab12cd34/charts/app/<name>/templates/x.yaml`` for the repo's
    ``charts/app/templates/x.yaml``. Each tail is tried as is, then with the
    segment after a directory holding a Chart.yaml dropped.
    """
    parts = Path(finding.path).parts
    for start in range(len(parts)):
        tail = parts[start:]
        candidates = [tail] + [
            tail[:i] + tail[i + 1 :]
            for i in range(1, len(tail) - 1)
            if (root / Path(*tail[:i]) / "Chart.yaml").is_file()
        ]
        for candidate in candidates:
            if (root / Path(*candidate)).exists():
                return dataclasses.replace(finding, path=Path(*candidate).as_posix())
    return finding


def run(
    root: Path,
    config: CIConfig,
    *,
    sarif_path: str | Path | None = None,
    timeout: float | None = None,
    memory_limit_bytes: int | None = None,
) -> int:
    """Scan ``root`` for IaC misconfigurations; return the exit code.

    Returns 1 only in ``blocking`` mode, on a finding, a timeout, or a failing
    exit with no report. ``memory_limit_bytes`` caps Checkov's address space.
    """
    mode = resolve_tool_mode("checkov", config, default="warn")
    if mode == "disabled":
        info("  checkov: disabled")
        return 0

    base = _base_cmd()
    if base is None:
        # A missing tool warn-skips even in blocking mode.
        note_not_run("checkov")
        warn(missing_tool_notice("checkov"))
        return 0

    frameworks = config.get("quality.checkov.frameworks", _DEFAULT_FRAMEWORKS)
    if not isinstance(frameworks, list):
        frameworks = _DEFAULT_FRAMEWORKS
    skip_checks = config.get("quality.checkov.skip", [])
    skip_paths = list(_DEFAULT_SKIP_PATHS)
    extra_paths = config.get("quality.checkov.skip_paths", [])
    if isinstance(extra_paths, list):
        skip_paths.extend(str(x) for x in extra_paths)

    with tempfile.TemporaryDirectory(prefix="hyperi-checkov-") as out_dir:
        cmd = [
            *base,
            "-d",
            str(root),
            "--framework",
            *[str(f) for f in frameworks],
            "--output",
            "sarif",
            "--output-file-path",
            out_dir,
            "--soft-fail",  # exit 0 regardless; WE decide the gate from findings
            "--compact",
            "--quiet",
        ]
        for sp in skip_paths:
            cmd += ["--skip-path", sp]
        if isinstance(skip_checks, list):
            for chk in skip_checks:
                cmd += ["--skip-check", str(chk)]

        info(f"  checkov: scanning {root} ({', '.join(str(f) for f in frameworks)})...")
        problem = None
        found: list[fdg.Finding] = []
        try:
            result = run_cmd(
                cmd,
                check=False,
                capture=True,
                timeout=timeout,
                memory_limit_bytes=memory_limit_bytes,
                own_group=True,
            )
        except subprocess.TimeoutExpired:
            problem = f"  checkov: no result within {timeout}s"
        except OSError as exc:
            note_not_run("checkov")
            warn(f"  checkov could not be run ({exc}) - advisory only, not failing.")
            return 0
        else:
            sarif_file = Path(out_dir) / "results_sarif.sarif"
            text = sarif_file.read_text(encoding="utf-8") if sarif_file.exists() else ""
            # --soft-fail exits 0 on findings: a failing exit with no report is a crash.
            if result.returncode != 0 and not text:
                tail = (result.stderr or result.stdout).strip().splitlines()
                # uv's last line is a generic hint; the cause sits above it.
                detail = " | ".join(tail[-_FAILURE_LINES:]) if tail else "no output"
                problem = (
                    f"  checkov exited {result.returncode} with no report ({detail})"
                )
            elif (parsed := fdg.parse_sarif(text, "checkov")) is None:
                problem = "  checkov wrote a report that is not SARIF"
            else:
                found = [_in_tree(f, root) for f in parsed]

    if problem is not None:
        note_not_run("checkov")
        if mode == "blocking":
            warn(f"{problem} - failing the gate")
            return 1
        warn(f"{problem} - advisory only, not failing")
        return 0

    fdg.report("checkov", found, mode, sarif_path=sarif_path)

    return fdg.verdict("checkov", len(found), mode, "no findings")
