# Project:   HyperI CI
# File:      src/hyperi_ci/quality/runner_rules.py
# Purpose:   Hold workflow runner choices to the org runner map (a lint-iac check)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Workflow runner rules: every job takes its runner from ``HYPERCI_RUNNERS``.

The org map and the expression that reads it are in docs/runtime/runners.md.
A line is flagged when it:

* reads a ``GH_RUNNER_*`` variable, which the map replaces;
* picks a pool with ``repository.private &&``, which takes the billed branch
  when the event payload carries no repository;
* names a ``*-latest`` GitHub label, whose image moves with no change here;
* names a self-hosted label (``arc-*``, ``nscloud-*``) outside an expression.

A ``# runner-literal: <why>`` comment lets a line name a fixed label. It never
excuses a ``GH_RUNNER_*`` read or the ``repository.private`` form. A workflow a
repo cannot edit, such as a fork's upstream file, is left out with a
``quality.ignore`` entry for ``runner-rules`` whose ``id`` is its repo path.
"""

import re
from pathlib import Path

from hyperi_ci.common import info
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.quality_common import resolve_tool_mode
from hyperi_ci.quality import findings as fdg
from hyperi_ci.quality.ignores import for_tool, load_ignores

TOOL = "runner-rules"
MARKER = "runner-literal:"
_DOC = "docs/runtime/runners.md"

_VARIABLE = re.compile(r"\bGH_RUNNER_[A-Z0-9_]*")
_PRIVATE_FLAG = re.compile(r"repository\.private\s*&&")
_LATEST = re.compile(r"\b(?:ubuntu|windows|macos)-latest\b")
_RUNNER_KEY = re.compile(r"^\s*(?:-\s*)?(?:runs-on|runner|os)\s*:\s*(?P<value>.*)$")
_SCALAR_ITEM = re.compile(r"^\s*-\s+(?P<value>[^:#]*)$")
_SELF_HOSTED = re.compile(r"(?<![\w.-])(?:arc|nscloud)-[A-Za-z0-9.-]+")
_EXPRESSION = re.compile(r"\$\{\{.*?\}\}")
_EXEMPT = re.compile(re.escape(MARKER) + r"\s*\S")


def split_comment(line: str) -> tuple[str, str]:
    """Split a YAML line into its code and its trailing ``#`` comment."""
    quote = ""
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or line[index - 1].isspace()):
            return line[:index], line[index + 1 :]
    return line, ""


def _self_hosted_literal(code: str) -> str | None:
    """Return a self-hosted label named outside an expression, else None.

    A runner key may name one among other values. A bare list item must be the
    label alone, so a path such as ``containers/arc-runner/**`` is not one.
    """
    key = _RUNNER_KEY.match(code)
    if key:
        found = _SELF_HOSTED.search(_EXPRESSION.sub("", key.group("value")))
        return found.group(0) if found else None
    item = _SCALAR_ITEM.match(code)
    if item:
        found = _SELF_HOSTED.fullmatch(item.group("value").strip().strip("\"'"))
        return found.group(0) if found else None
    return None


def check_line(code: str, comment: str) -> list[tuple[str, str]]:
    """Return ``(rule, message)`` for each runner rule one workflow line breaks."""
    out: list[tuple[str, str]] = []
    variable = _VARIABLE.search(code)
    if variable:
        out.append(
            (
                "runner/variable",
                f"reads {variable.group(0)}, which the HYPERCI_RUNNERS map replaces "
                f"- use the map expression in {_DOC}",
            )
        )
    if _PRIVATE_FLAG.search(code):
        out.append(
            (
                "runner/private-flag",
                "`repository.private &&` takes its fallback when the payload has no "
                "repository - pick the pool from `repository.visibility`",
            )
        )
    if _EXEMPT.search(comment):
        return out
    latest = _LATEST.search(code)
    if latest:
        out.append(
            (
                "runner/latest-label",
                f"`{latest.group(0)}` moves to a new image with no change here, and "
                "bills a private repo - read the label from HYPERCI_RUNNERS",
            )
        )
    literal = _self_hosted_literal(code)
    if literal:
        out.append(
            (
                "runner/self-hosted-literal",
                f"`{literal}` is a fixed self-hosted label - read it from "
                f"HYPERCI_RUNNERS, or say why with `# {MARKER} <why>`",
            )
        )
    return out


def scan(path: Path, root: Path) -> list[fdg.Finding]:
    """Return one finding per runner rule broken in the workflow at ``path``."""
    rel = fdg.relpath(path, root)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return [
            fdg.Finding(
                tool=TOOL,
                path=rel,
                line=None,
                level="error",
                rule="runner/unreadable",
                message=f"could not be read ({exc})",
            )
        ]
    out: list[fdg.Finding] = []
    for number, line in enumerate(text.splitlines(), start=1):
        code, comment = split_comment(line)
        for rule, message in check_line(code, comment):
            out.append(
                fdg.Finding(
                    tool=TOOL,
                    path=rel,
                    line=number,
                    level="error",
                    rule=rule,
                    message=message,
                )
            )
    return out


def run(
    workflows: list[Path],
    config: CIConfig,
    *,
    root: Path,
    sarif_path: str | Path | None = None,
) -> int:
    """Check every workflow in ``workflows`` against the runner rules.

    Returns 1 when a blocking gate finds a broken rule, else 0.
    """
    mode = resolve_tool_mode("runner_rules", config, default="blocking")
    if mode == "disabled":
        info(f"  {TOOL}: disabled")
        return 0
    if not workflows:
        info(f"  {TOOL}: no .github/workflows - skipping")
        return 0

    ignored = for_tool(load_ignores(config._raw), TOOL)
    for entry in ignored:
        info(f"  {TOOL}: {entry.id} not checked ({entry.reason})")
    skipped = {entry.id for entry in ignored}

    found: list[fdg.Finding] = []
    for path in workflows:
        if fdg.relpath(path, root) not in skipped:
            found.extend(scan(path, root))

    fdg.report(TOOL, found, mode, sarif_path=sarif_path)
    return fdg.verdict(
        TOOL,
        len(found),
        mode,
        f"{len(workflows)} workflow(s) take their runners from the map",
    )
