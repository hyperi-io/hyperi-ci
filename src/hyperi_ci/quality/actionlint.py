# Project:   HyperI CI
# File:      src/hyperi_ci/quality/actionlint.py
# Purpose:   actionlint GitHub Actions workflow linting (a lint-iac dimension)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""actionlint over the repo's GitHub Actions workflows.

It checks expressions, contexts, reusable-workflow inputs and secrets, and runs
ShellCheck over each ``run:`` script when ShellCheck is on PATH. Only
error-severity findings fail ``blocking`` mode: ShellCheck's info and style
findings are surfaced as notices.

actionlint's built-in list of runner labels lags GitHub's images, so the newer
ones and every label in the org runner map are passed as known. It also lags the
step syntax, so its findings on GitHub's parallel-step keys are dropped.
"""

import re
import tempfile
from pathlib import Path

import yaml

from hyperi_ci.common import info
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.quality_common import resolve_tool_mode
from hyperi_ci.native_tools import ci_binary
from hyperi_ci.quality import findings as fdg
from hyperi_ci.runner_sync import flatten, source_map
from hyperi_ci.tools import missing_tool

_CHECKS_URL = "https://github.com/rhysd/actionlint/blob/main/docs/checks.md"
#: GitHub-hosted labels the pinned actionlint does not list. Source:
#: https://github.com/actions/runner-images#available-images
_HOSTED_LABELS = (
    "ubuntu-26.04",
    "ubuntu-26.04-arm",
    "windows-11-vs2026-arm",
    "xcode-27",
    "xcode-27-xlarge",
)
#: Step keys that stand in for `run` or `uses`, which the pinned actionlint asks
#: for. Drop them and :func:`on_a_parallel_step` once
#: https://github.com/rhysd/actionlint/pull/694 ships.
_BODY_KEYS = frozenset({"cancel", "parallel", "wait", "wait-all"})
_SHELLCHECK = re.compile(r"\b(SC\d+):(error|warning|info|style):")


def discover_workflows(root: Path) -> list[Path]:
    """Return the workflow files under ``root/.github/workflows``, sorted."""
    workflows = root / ".github" / "workflows"
    if not workflows.is_dir():
        return []
    return sorted(
        p for p in workflows.iterdir() if p.suffix in (".yml", ".yaml") and p.is_file()
    )


def finding(item: dict) -> fdg.Finding:
    """Map one actionlint JSON item to a finding, keeping ShellCheck's severity."""
    message = str(item.get("message", ""))
    kind = str(item.get("kind", ""))
    rule, level, url = kind, "error", f"{_CHECKS_URL}#{kind}" if kind else ""
    shellcheck = _SHELLCHECK.search(message) if kind == "shellcheck" else None
    if shellcheck:
        rule = shellcheck[1]
        level = fdg.normalise_level(shellcheck[2])
        url = f"https://www.shellcheck.net/wiki/{rule}"
    return fdg.Finding(
        tool="actionlint",
        path=str(item.get("filepath", "")),
        line=item.get("line"),
        level=level,
        rule=rule,
        message=message,
        url=url,
    )


def _step_keys(text: str, line: int) -> set[str]:
    """Return the keys of the outermost mapping that opens on the 1-based ``line``."""
    try:
        document = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return set()
    pending: list[yaml.Node | None] = [document]
    # An anchored node can hold itself, so each is visited once.
    seen: set[int] = set()
    for node in pending:
        if node is None or id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, yaml.MappingNode):
            mark = node.start_mark
            if mark is not None and mark.line == line - 1:
                return {str(key.value) for key, _value in node.value}
            pending.extend(value for _key, value in node.value)
        elif isinstance(node, yaml.SequenceNode):
            pending.extend(node.value)
    return set()


def on_a_parallel_step(found: fdg.Finding, root: Path) -> bool:
    """Say whether a finding is only actionlint not knowing the parallel-step keys."""
    if found.rule != "syntax-check":
        return False
    if found.message.startswith('unexpected key "background" for step '):
        return True
    if not found.message.startswith("step must run script") or not found.line:
        return False
    text = (root / found.path).read_text(encoding="utf-8", errors="replace")
    return bool(_step_keys(text, found.line) & _BODY_KEYS)


def parse(stdout: str) -> list[fdg.Finding] | None:
    """Parse actionlint's ``{{json .}}`` array into findings, None if malformed."""
    raw = fdg.load_json(stdout, list)
    if raw is None:
        return None
    return [finding(item) for item in raw if isinstance(item, dict)]


def known_labels(root: Path) -> list[str]:
    """Return the labels actionlint must accept beyond its built-in list.

    They are GitHub's newer ones, the runner map's, and any the repo's own
    actionlint config lists.
    """
    labels = {
        *_HOSTED_LABELS,
        *(
            value
            for path, value in flatten(source_map()).items()
            if isinstance(value, str) and not path.startswith("jobs.")
        ),
    }
    for name in ("actionlint.yaml", "actionlint.yml"):
        own = root / ".github" / name
        if own.is_file():
            data = yaml.safe_load(own.read_text(encoding="utf-8")) or {}
            labels.update((data.get("self-hosted-runner") or {}).get("labels") or [])
    return sorted(labels)


def run(
    config: CIConfig,
    *,
    sarif_path: str | Path | None = None,
    root: Path | None = None,
    timeout: float | None = None,
) -> int:
    """Run actionlint over every workflow under ``root`` (default: the cwd).

    Returns 1 when a blocking gate hits an error-severity finding or a timeout,
    or in CI cannot run or complete, else 0.
    """
    mode = resolve_tool_mode("actionlint", config, default="warn")
    if mode == "disabled":
        info("  actionlint: disabled")
        return 0

    base = (root or Path.cwd()).resolve()
    workflows = discover_workflows(base)
    if not workflows:
        info("  actionlint: no .github/workflows - skipping")
        return 0

    exe = ci_binary("actionlint")
    if not exe:
        return missing_tool("actionlint", mode)

    rels = [str(p.relative_to(base)) for p in workflows]
    info(f"  actionlint: linting {len(rels)} workflow(s)...")
    with tempfile.TemporaryDirectory(prefix="actionlint-") as tmp:
        config_file = Path(tmp) / "actionlint.yaml"
        config_file.write_text(
            yaml.safe_dump({"self-hosted-runner": {"labels": known_labels(base)}}),
            encoding="utf-8",
            newline="\n",
        )
        found = fdg.run_check(
            "actionlint",
            [
                exe,
                "-no-color",
                "-config-file",
                str(config_file),
                "-format",
                "{{json .}}",
                *rels,
            ],
            mode,
            lambda result: parse(result.stdout),
            timeout=timeout,
            cwd=base,
        )
    if isinstance(found, int):
        return found

    found = [f for f in found if not on_a_parallel_step(f, base)]
    fdg.report("actionlint", found, mode, sarif_path=sarif_path)
    errors = sum(1 for f in found if f.level == "error")
    ok = f"{len(found)} finding(s), none error-severity" if found else "passed"
    return fdg.verdict("actionlint", errors, mode, ok)
