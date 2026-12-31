# Project:   HyperI CI
# File:      src/hyperi_ci/cli.py
# Purpose:   CLI entry point for hyperi-ci tool (Typer via scalo)
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""CLI entry point for HyperI CI.

Conventions (all commands):
    -V, --version      Show version and exit (global only)
    -C, --project-dir  Project root directory
    -n, --dry-run      Show what would happen without executing
    -f, --force        Skip confirmations / overwrite (semantics per-command)

New commands keep these short flags: -n is only ever --dry-run, -C is only ever
--project-dir, and --force is documented per command because its meaning varies.
"""

import json
import os
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from hyperi_ci import __version__
from hyperi_ci.check_lock import check_lock
from hyperi_ci.config import CIConfig, ConfigError, load_config
from hyperi_ci.detect import detect_language
from hyperi_ci.dispatch import VALID_STAGES, run_stage
from hyperi_ci.languages.tiering import TIER_EXPORT_ENV, SuiteTier
from hyperi_ci.memory_scope import run_in_memory_scope
from hyperi_ci.repo_path import checkout_root
from hyperi_ci.stamp import SKIP_STAMP_CMD_ENV
from hyperi_ci.tools import could_not_run
from hyperi_ci.version_source import build_version

if TYPE_CHECKING:
    from hyperi_ci import license_check

app = typer.Typer(
    name="hyperi-ci",
    help="HyperI CI -- polyglot CI/CD tool",
    no_args_is_help=True,
)

ProjectDirOpt = Annotated[
    str | None,
    typer.Option("--project-dir", "-C", help="Project root directory"),
]
RunIdArg = Annotated[
    str | None,
    typer.Argument(help="Run ID (resolves HEAD's own run if omitted)"),
]
WorkflowOpt = Annotated[
    str | None,
    typer.Option(
        "--workflow",
        "-w",
        help=(
            "Workflow name to pin on (e.g. 'Test'). Defaults to the "
            "name this project's .github/workflows/ci.yml declares; "
            "an ambiguous choice is refused, never guessed."
        ),
    ),
]
RepoOpt = Annotated[
    str | None,
    typer.Option(
        "--repo",
        "-R",
        help="Target repo as owner/name. Defaults to the cwd's git remote.",
    ),
]
PrOpt = Annotated[
    int | None,
    typer.Option("--pr", help="Pin to this pull request's head commit."),
]
BranchOpt = Annotated[
    str | None,
    typer.Option(
        "--branch",
        help="Pin to the newest commit on this branch that has runs.",
    ),
]
CommitOpt = Annotated[
    str | None,
    typer.Option("--commit", help="Pin to this commit instead of HEAD."),
]
ReleaseTagArg = Annotated[
    str | None,
    typer.Argument(help="Existing tag to re-release (e.g. v1.3.0 or 'latest')"),
]
ListTagsOpt = Annotated[
    bool,
    typer.Option("--list", help="List unreleased version tags"),
]
DispatchDryRunOpt = Annotated[
    bool,
    typer.Option("--dry-run", "-n", help="Show what would be dispatched"),
]
TargetVersionArg = Annotated[
    str | None,
    typer.Argument(help="Specific version to install (default: latest)"),
]
PreOpt = Annotated[
    bool,
    typer.Option("--pre", help="Include pre-releases when resolving latest"),
]


def _source_checkout() -> str | None:
    """Return the checkout path when this is an editable install, else None.

    PEP 610 records the origin of a non-index install in ``direct_url.json``,
    with ``dir_info.editable`` set for an editable one. Reported because a
    checkout's ``hyperi-ci`` shim precedes the installed tool on PATH inside the
    project, and a version with no provenance gets read as the released one.

    Returns:
        Filesystem path of the checkout, or None for an ordinary install.

    """
    try:
        raw = distribution("hyperi-ci").read_text("direct_url.json")
    except Exception:
        return None
    if not raw:
        return None
    try:
        origin = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(origin, dict) or not origin.get("dir_info", {}).get("editable"):
        return None
    url = origin.get("url")
    if not isinstance(url, str):
        return None
    return url.removeprefix("file://") or None


def _checkout_version(checkout: str) -> str:
    """Return the version a checkout would build as, not its frozen metadata.

    An editable install bakes the version into ``.dist-info`` at sync time and
    never revisits it, so the frozen number drifts from the tree on every
    release. Re-resolving through the build back-end's own function avoids a
    re-sync.

    ``HYPERCI_VERSION`` is excluded because it is process-wide, not scoped to a
    tree, and would report another project's version under this checkout's path.

    Args:
        checkout: Filesystem path of the editable checkout.

    Returns:
        A bare ``X.Y.Z``, falling back to the frozen metadata if the checkout
        can no longer be read -- ``--version`` must not be the thing that fails.

    """
    try:
        return build_version(Path(checkout), allow_env=False)
    except Exception as exc:  # noqa: BLE001 - --version must not be the failure
        # The fallback is the frozen number this function replaces, so say so.
        from hyperi_ci.common import warn

        warn(
            f"cannot resolve the checkout's version ({exc}) -- showing the installed one"
        )
        return __version__


def _version_callback(value: bool) -> None:
    if value:
        checkout = _source_checkout()
        if checkout:
            typer.echo(
                f"hyperi-ci {_checkout_version(checkout)} (editable checkout: {checkout})"
            )
        else:
            typer.echo(f"hyperi-ci {__version__}")
        raise typer.Exit()


@app.callback()
def _main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            help="Show version and exit",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """HyperI CI -- polyglot CI/CD tool."""
    from hyperi_ci.upgrade import maybe_auto_update

    maybe_auto_update()


_TIER_HELP = (
    "Test tier: core (the project's default selection) or full (also the "
    "deselected and ignored tests). Overrides test.tier and HYPERCI_TEST_TIER."
)


def _apply_test_tier(tier: SuiteTier | None) -> None:
    """Hand ``--tier`` to the config cascade, above the env var it overwrites."""
    if tier is not None:
        os.environ[TIER_EXPORT_ENV] = tier.value


@app.command()
def run(
    stage: Annotated[str, typer.Argument(help="Stage to run")],
    project_dir: ProjectDirOpt = None,
    tier: Annotated[
        SuiteTier | None,
        typer.Option("--tier", help=_TIER_HELP),
    ] = None,
) -> None:
    """Run a CI stage (setup, quality, test, build, release)."""
    if stage not in VALID_STAGES:
        typer.echo(f"Invalid stage: {stage}", err=True)
        typer.echo(f"Valid stages: {', '.join(VALID_STAGES)}", err=True)
        raise typer.Exit(1)
    if tier is not None and stage != "test":
        typer.echo(f"--tier applies to the test stage, not {stage}", err=True)
        raise typer.Exit(1)

    _apply_test_tier(tier)
    dir_path = Path(project_dir) if project_dir else None
    rc = run_stage(stage, project_dir=dir_path)
    raise typer.Exit(rc)


@app.command()
def check(
    project_dir: ProjectDirOpt = None,
    full: Annotated[
        bool,
        typer.Option("--full", help="Include build stage (native target only)"),
    ] = False,
    quick: Annotated[
        bool,
        typer.Option(
            "--quick",
            help=(
                "Quality checks only (skip tests). Runs the commands the repo "
                "names in `quality.local_gates` and `iac.generated`."
            ),
        ),
    ] = False,
    strict: Annotated[
        bool,
        typer.Option(
            "--strict",
            help=(
                "Fail on warn-tier quality findings (ty, semgrep, "
                "docstrings, ...) too - a zero-warnings pre-push gate that "
                "surfaces everything CI would show, before the push."
            ),
        ),
    ] = False,
    tier: Annotated[
        SuiteTier | None,
        typer.Option("--tier", help=_TIER_HELP),
    ] = None,
) -> None:
    """Run local pre-push checks (quality + test by default).

    A merge to main whose pushed range is not release-worthy runs no
    quality or test job in CI, so this local run is the only gate it gets.

    With ``--strict``, warn-tier quality findings (which CI tolerates but
    prints) fail the run. Fix each, or flag it to ignore. A tool not
    installed locally (and with no uv fallback) is still warn-skipped under
    ``--strict``, because strict enforces what runs, not what your machine
    has. CI is the backstop.

    ``--tier full`` runs the tests the project deselects or ignores by
    default as well. ``--full`` is unrelated: it adds the build stage.
    """
    # Resolved once: the first stage chdirs into it, so a relative path would
    # point somewhere else for every stage after.
    dir_path = Path(project_dir).resolve() if project_dir else None

    if strict:
        os.environ["HYPERCI_QUALITY_STRICT"] = "1"
    _apply_test_tier(tier)

    stages = ["quality"]
    if not quick:
        stages.append("test")
    if full:
        stages.append("build")

    with check_lock():
        scoped_rc = run_in_memory_scope()
        if scoped_rc is not None:
            raise typer.Exit(scoped_rc)
        rc = 0
        for stage in stages:
            rc = run_stage(stage, project_dir=dir_path, local=True)
            if rc != 0:
                break
        _name_unchecked()

    raise typer.Exit(rc)


def _name_unchecked() -> None:
    """End a local check by naming what could not run here."""
    from hyperi_ci.common import warn

    if names := could_not_run():
        warn(
            f"Not checked here, so CI can still fail on them: {', '.join(names)}. "
            "The install lines are above."
        )


_SARIF_HELP = (
    "Write combined SARIF here (opt-in). hyperi-ci never uploads it; a "
    "caller that wants it in code scanning uploads it itself."
)


def _lint_iac(
    directory: str, sarif: str | None, dimensions: tuple[str, ...] | None = None
) -> int:
    """Load the directory's config and run lint-iac over it."""
    from hyperi_ci.quality import lint_iac

    root = Path(directory)
    config = load_config(project_dir=root)
    return lint_iac.run(
        root, config, sarif_path=sarif, dimensions=dimensions or lint_iac.DIMENSIONS
    )


@app.command(name="lint-iac")
def lint_iac_cmd(
    directory: Annotated[
        str,
        typer.Argument(
            help="Directory to lint (charts, manifests, tofu, ansible, compose)"
        ),
    ] = ".",
    sarif: Annotated[str | None, typer.Option("--sarif", help=_SARIF_HELP)] = None,
    project_dir: Annotated[
        str | None,
        typer.Option(
            "--project-dir", "-C", help="Project root directory (same as DIRECTORY)"
        ),
    ] = None,
) -> None:
    """Lint the infrastructure code in a repo, every dimension it holds.

    Each dimension switches on by marker: Dockerfiles (hadolint), compose files
    (resolution and image pins), Helm charts (render per ci values, render
    twice, kubeconform -strict), kustomizations, plain manifests, kube-linter
    and Checkov (advisory), OpenTofu (fmt, init, validate per root), ansible
    (galaxy install, ansible-lint, yamllint), ``iac.generated`` entries
    (regenerate and fail on a diff), GitHub Actions workflows (actionlint), and
    the org runner rules.

    Dimensions run one at a time with a per-tool timeout
    (``iac.timeout_seconds``). It never plans, applies, installs a chart or
    starts a cluster, so it needs no credentials.
    """
    if project_dir is not None and directory not in (".", project_dir):
        raise typer.BadParameter(
            f"DIRECTORY {directory!r} and --project-dir {project_dir!r} disagree; "
            "pass one of them"
        )
    raise typer.Exit(_lint_iac(project_dir or directory, sarif))


def _deprecated_verb(old: str) -> None:
    """Say once that ``old`` is now an alias of lint-iac."""
    from hyperi_ci.common import announce

    announce(
        f"`hyperi-ci {old}` is deprecated and runs part of `hyperi-ci lint-iac`; "
        "call lint-iac instead",
        "hyperi-ci deprecated verb",
    )


@app.command(name="lint-manifests")
def lint_manifests_cmd(
    directory: Annotated[
        str,
        typer.Argument(help="Directory to lint (Helm charts / k8s manifests / IaC)"),
    ] = ".",
    sarif: Annotated[str | None, typer.Option("--sarif", help=_SARIF_HELP)] = None,
) -> None:
    """Deprecated: runs lint-iac's helm, kustomize, manifests, kube-linter and checkov."""
    from hyperi_ci.quality import lint_iac

    _deprecated_verb("lint-manifests")
    raise typer.Exit(_lint_iac(directory, sarif, lint_iac.MANIFEST_DIMENSIONS))


@app.command(name="lint-compose")
def lint_compose_cmd(
    directory: Annotated[
        str,
        typer.Argument(help="Directory to lint (docker-compose files)"),
    ] = ".",
    sarif: Annotated[str | None, typer.Option("--sarif", help=_SARIF_HELP)] = None,
) -> None:
    """Deprecated: runs lint-iac's compose dimension."""
    from hyperi_ci.quality import lint_iac

    _deprecated_verb("lint-compose")
    raise typer.Exit(_lint_iac(directory, sarif, lint_iac.COMPOSE_DIMENSIONS))


@app.command(name="lint-docs")
def lint_docs_cmd(
    directory: Annotated[
        str,
        typer.Argument(help="Directory to lint (markdown documentation)"),
    ] = ".",
    sarif: Annotated[str | None, typer.Option("--sarif", help=_SARIF_HELP)] = None,
) -> None:
    """Check the markdown documentation in this repo.

    Runs six checks: doc-paths (a doc naming a file the repo no longer has),
    doc-links (lychee over internal links and anchors, offline), mermaid-parse
    (every fenced block against mermaid's own grammar), diagram-check (the
    HyperI diagram standard, through merrow), markdownlint
    (mechanical syntax) and the docs-untouched nudge.

    All six start at ``warn`` and gate only where a repo has promoted them, so
    adopting this does not turn an existing docs tree red. The same checks run
    inside ``hyperi-ci run quality``. This verb is for a docs repo that has no
    language pipeline to hang them off.
    """
    from hyperi_ci.project_config import find_config
    from hyperi_ci.quality import lint_docs

    root = Path(directory)
    # `lint-docs docs` from a repo root takes the root's config, not none.
    config = load_config(project_dir=root if find_config(root) else Path.cwd())
    rc = lint_docs.run(root, config, sarif_path=sarif)
    raise typer.Exit(rc)


@app.command()
def deps(
    action: Annotated[
        str,
        typer.Argument(
            help="scan (default, everything) | drift | gaps | show <surface>",
        ),
    ] = "scan",
    surface: Annotated[
        str | None,
        typer.Argument(help="Surface id, for `show`"),
    ] = None,
    project_dir: Annotated[
        str | None,
        typer.Option("--root", "-C", help="Repository root (default: cwd)"),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Machine-readable output"),
    ] = False,
    full: Annotated[
        bool,
        typer.Option("--full", help="Lift the display cap on detail lists"),
    ] = False,
    kind: Annotated[
        str | None,
        typer.Option(
            "--kind",
            help="Limit to one surface kind (python, rust, node, container, ci, ...)",
        ),
    ] = None,
) -> None:
    """Enumerate dependency surfaces, audit floors against the lock, name gaps.

    The preventative half of the dependency chain: it runs locally, before a
    change reaches CI, and reports what you are about to leave stale. Renovate
    is the remediation half. See docs/dependencies/deps-pinning.md.

    Bare ``deps`` (and ``deps scan``) prints surfaces and their three states,
    every extracted pin, every dependency group with its declared constraint,
    floor-vs-lock drift, and what Renovate will never see. ``deps show
    <surface>`` dumps one surface uncapped.

    Every manifest in the tree is parsed in one pass and each ecosystem
    reported separately. Language toolchains (cargo, uv, npm) enrich the
    result when installed and are skipped silently when not.

    Exit codes: ``drift`` exits 1 when it finds drift, so it can gate a script.
    Everything else is a report and exits 0.
    """
    from hyperi_ci import deps as _deps
    from hyperi_ci.deps import render

    root = Path(project_dir) if project_dir else Path.cwd()

    if action == "scan":
        payload = _deps.report(root, kind=kind or "")
        typer.echo(
            json.dumps(payload, indent=2) if as_json else render.report(payload, full)
        )
        raise typer.Exit(0)
    if action == "drift":
        result = _deps.drift(root)
        typer.echo(
            json.dumps(result, indent=2) if as_json else render.drift_only(result, full)
        )
        raise typer.Exit(1 if result["drift"] else 0)
    if action == "gaps":
        result = _deps.gaps(root, _deps.scan(root))
        typer.echo(
            json.dumps(result, indent=2) if as_json else render.gaps_only(result)
        )
        raise typer.Exit(0)
    if action == "show":
        if not surface:
            typer.echo("deps show: needs a surface id", err=True)
            raise typer.Exit(2)
        detail = _deps.show(root, surface)
        typer.echo(json.dumps(detail, indent=2) if as_json else render.show(detail))
        raise typer.Exit(1 if "error" in detail else 0)

    typer.echo(f"deps: unknown action {action!r}", err=True)
    raise typer.Exit(2)


@app.command()
def push(
    publish: Annotated[
        bool,
        typer.Option(
            "--release",
            "--publish",  # deprecated spelling, still accepted
            help=(
                "Stamp HEAD with the `Release: true` trailer before pushing -- "
                "the single CI run tags and publishes via the version-first "
                "pipeline. (--publish is the deprecated spelling.)"
            ),
        ),
    ] = False,
    bump_patch: Annotated[
        bool,
        typer.Option(
            "--bump-patch",
            help=(
                "Force a +0.0.1 patch release even when HEAD commits "
                "aren't release-worthy (e.g. docs-only). Adds a "
                "`fix(release): force patch bump` marker commit and "
                "publishes. Implies --release."
            ),
        ),
    ] = False,
    bump_minor: Annotated[
        bool,
        typer.Option(
            "--bump-minor",
            help=(
                "Force a +0.1.0 minor release even when HEAD commits "
                "aren't release-worthy. Adds a "
                "`feat(release): force minor bump` marker commit and "
                "publishes. Implies --release. (A major ships as "
                "`hyperi-ci release --version X.0.0`.)"
            ),
        ),
    ] = False,
    no_ci: Annotated[
        bool,
        typer.Option(
            "--no-ci",
            help="Amend last commit with [skip ci] and push. Main or beta only: "
            "a squash merge would carry the marker into main.",
        ),
    ] = False,
    hotfix: Annotated[
        str | None,
        typer.Option(
            "--hotfix",
            help=(
                "Release X.Y.Z straight away on a release.candidates repo, "
                "with no release candidate. Takes the reason, a CVE, advisory "
                "or incident id, and adds it as a `Hotfix:` trailer. Implies "
                "--release. From main only."
            ),
        ),
    ] = None,
    allow_feat: Annotated[
        bool,
        typer.Option(
            "--allow-feat",
            help=(
                "Equivalent to setting HYPERCI_ALLOW_FEAT=1 -- opts in to a "
                "feat: commit (MINOR bump). Required when HEAD is a feat: "
                "commit and you're using --release, since the trailer "
                "amend re-invokes the commit-msg hook gate."
            ),
        ),
    ] = False,
    allow_breaking: Annotated[
        bool,
        typer.Option(
            "--allow-breaking",
            help=(
                "Equivalent to setting HYPERCI_ALLOW_BREAKING=1 -- opts in "
                "to a commit containing the BREAKING-CHANGE marker (MAJOR "
                "bump). Required when HEAD has the marker and you're "
                "using --release."
            ),
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", "-n", help="Show what would happen without pushing"),
    ] = False,
    force: Annotated[
        bool,
        typer.Option(
            "--force", "-f", help="Skip pre-push checks (does NOT force-push)"
        ),
    ] = False,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Push with pre-checks. Replaces bare ``git push``.

    Default flow: runs quality + test checks, rebases, then pushes.

    Without ``--release`` nothing ships: the CI run builds, tags and
    publishes nothing, and runs quality + test only when the pushed
    range is release-worthy.

    With ``--release`` (canonical) or ``--publish`` (deprecated): amends
    the head commit with the ``Release: true`` trailer, then pushes. The
    CI run predicts the next version, stamps it into Cargo.toml/VERSION
    before build, creates the tag, and publishes to all configured
    registries in one workflow.

    With ``--bump-patch`` or ``--bump-minor``: same as ``--release`` but
    adds an empty release-marker commit on top of HEAD, for shipping a
    release whose actual commits are no-bump types (``docs:``, ``chore:``).
    The marker is a real commit with a conventional message stating the
    forced bump.

    With ``--no-ci``: amends the last commit with ``[skip ci]`` and
    pushes (skips CI altogether). Refused off main and beta, because a squash
    merge would carry the marker into main and skip its CI and release run.
    """
    from hyperi_ci.push import push as do_push

    if bump_patch and bump_minor:
        typer.echo("--bump-patch and --bump-minor are mutually exclusive", err=True)
        raise typer.Exit(1)
    bump = "patch" if bump_patch else "minor" if bump_minor else None

    # The commit-msg hook that fires during the trailer amend reads these env
    # vars, so the flags must be translated before pushing.
    if allow_feat:
        os.environ["HYPERCI_ALLOW_FEAT"] = "1"
    if allow_breaking:
        os.environ["HYPERCI_ALLOW_BREAKING"] = "1"

    dir_path = Path(project_dir) if project_dir else None
    rc = do_push(
        publish=publish,
        no_ci=no_ci,
        bump=bump,
        dry_run=dry_run,
        force=force,
        project_dir=dir_path,
        hotfix=hotfix,
    )
    raise typer.Exit(rc)


@app.command()
def init(
    project_dir: ProjectDirOpt = None,
    language: Annotated[
        str | None,
        typer.Option("--language", "-l", help="Override detected language"),
    ] = None,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            "-f",
            help="Overwrite existing files, keeping .hyperi-ci.yaml (init-specific)",
        ),
    ] = False,
    only: Annotated[
        list[str] | None,
        typer.Option(
            "--only",
            help="Rewrite just this output, e.g. CONTRIBUTING.md (repeatable)",
        ),
    ] = None,
    seed_tag: Annotated[
        bool,
        typer.Option(
            "--seed-tag/--no-seed-tag",
            help="Create the repo's first v* tag when it has none",
        ),
    ] = True,
    schedule_only: Annotated[
        bool,
        typer.Option(
            "--schedule-only",
            help="Add the nightly schedule to an existing ci.yml, write nothing else",
        ),
    ] = False,
) -> None:
    """Initialise a project for hyperi-ci (generates config, Makefile, workflow).

    Also seeds the repo's first `v*` git tag when it has none, from the
    version the project declares in its own manifest (`--no-seed-tag` to
    skip). The version pipeline reads tags, so a tag-less repo has nothing
    to release from.

    The ci.yml carries a nightly `schedule:` cron at a per-repo time inside
    `test.full.schedule_window_utc`, which runs the full test tier.
    `--schedule-only` adds that trigger to a ci.yml already in place.

    `--force` here overwrites existing files, unlike `push --force`, which
    skips pre-push checks. It keeps an existing `.hyperi-ci.yaml`, which holds
    the repo's own settings. `--only <file>` rewrites just the named outputs
    and seeds no tag, so `--only CONTRIBUTING.md` takes a new template alone.
    """
    from hyperi_ci.init import init_project

    dir_path = Path(project_dir) if project_dir else Path.cwd()
    rc = init_project(
        dir_path,
        language=language,
        force=force,
        seed_tag=seed_tag,
        schedule_only=schedule_only,
        only=only or (),
    )
    raise typer.Exit(rc)


@app.command()
def detect(
    project_dir: ProjectDirOpt = None,
) -> None:
    """Detect project language."""
    dir_path = Path(project_dir) if project_dir else None
    language = detect_language(dir_path)
    if language:
        typer.echo(language)
    else:
        typer.echo("unknown", err=True)
        raise typer.Exit(1)


@app.command(name="stamp-version")
def stamp_version_cmd(
    version: Annotated[
        str,
        typer.Argument(help="Release version to stamp (with or without leading v)"),
    ],
    project_dir: ProjectDirOpt = None,
    no_stamp_cmd: Annotated[
        bool,
        typer.Option(
            "--no-stamp-cmd",
            envvar=SKIP_STAMP_CMD_ENV,
            help=(
                "Write VERSION and the manifest but do not run release.stamp_cmd, "
                "for a job holding credentials the repo's code must not reach."
            ),
        ),
    ] = False,
) -> None:
    """Stamp the version into VERSION + the language manifest.

    Run by every language workflow before build. Writes the VERSION file
    and delegates the manifest stamp (Cargo.toml / pyproject.toml /
    package.json) to the detected language. Go is a no-op (version
    injected via ldflags).
    """
    from hyperi_ci.stamp import stamp_version

    dir_path = Path(project_dir) if project_dir else None
    raise typer.Exit(
        stamp_version(version, project_dir=dir_path, run_stamp_cmd=not no_stamp_cmd)
    )


@app.command()
def describe(
    project_dir: ProjectDirOpt = None,
    check: Annotated[
        bool,
        typer.Option("--check", help="Report drift against the GitHub repo blurb"),
    ] = False,
    show_source: Annotated[
        bool,
        typer.Option("--source", help="Also print where the description came from"),
    ] = False,
) -> None:
    """Print the project description every registry duplicates.

    Resolved from `.hyperi-ci.yaml` `description`, else the manifest that owns
    the published artefact (`[workspace.package]` for a Cargo workspace), else
    the GitHub repo blurb. This is what lands in
    `org.opencontainers.image.description` and on GHCR's package page.

    `--check` compares the resolved value against the GitHub repo description
    and reports drift. Where `.hyperi-ci.yaml` sets `description`, the hero
    text, it also compares the manifest and the README, and any drift fails.
    It never writes: the repo blurb is a repository setting.
    """
    from hyperi_ci.common import error, info, success, warn
    from hyperi_ci.description_source import (
        HeroConfigError,
        declared_hero,
        github_description,
        hero_drift,
        resolve_description,
    )

    dir_path = Path(project_dir) if project_dir else None
    cfg = load_config(reload=True, project_dir=dir_path)

    try:
        hero = declared_hero(cfg)
        resolved = resolve_description(cfg, root=dir_path, allow_github=not check)
    except HeroConfigError as exc:
        error(f".hyperi-ci.yaml: {exc}")
        raise typer.Exit(1) from exc
    if not resolved:
        error(
            "No description found. Add one to the manifest "
            "(Cargo.toml [workspace.package] for a workspace), or set "
            "`description:` in .hyperi-ci.yaml."
        )
        raise typer.Exit(1)

    text, source = resolved
    typer.echo(f"{text}\t{source}" if show_source else text)

    if not check:
        raise typer.Exit(0)

    blurb = github_description(cwd=dir_path)
    if hero is not None:
        if blurb is None:
            warn("GitHub repo description is unset or could not be read")
        drift = hero_drift(hero, root=dir_path, about=blurb)
        for surface, found in drift:
            error(f"{surface} differs from the hero text in .hyperi-ci.yaml:")
            error(f"  {surface}: {found or '(none found)'}")
        if drift:
            info(f"Hero text: {text}")
            raise typer.Exit(1)
        surfaces = "Manifest and README" if blurb is None else "Manifest, README, About"
        success(f"{surfaces} match the hero text")
        raise typer.Exit(0)
    if blurb is None:
        warn("GitHub repo description is unset or could not be read")
    elif blurb != text:
        warn(f"GitHub repo description differs from {source}:")
        warn(f"  {source}: {text}")
        warn(f"  GitHub:  {blurb}")
        info(f'Align it with: gh repo edit --description "{text}"')
    else:
        success("GitHub repo description matches")
    raise typer.Exit(0)


@app.command()
def labels(
    project_dir: ProjectDirOpt = None,
    check: Annotated[
        bool,
        typer.Option(
            "--check", help="Report label drift and untriaged issues on GitHub"
        ),
    ] = False,
    repo: Annotated[
        str | None,
        typer.Option(
            "--repo",
            help="Check owner/name, reading its config from the default branch",
        ),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Print the manifest and this repo's areas as JSON, or with "
            "--stale the stale report",
        ),
    ] = False,
    stale: Annotated[
        bool,
        typer.Option(
            "--stale",
            help="Report horizon labels past their release limit, gate conflicts "
            "and untriaged issues",
        ),
    ] = False,
    manifest_file: Annotated[
        str | None,
        typer.Option(
            "--manifest",
            help="Read the label manifest from this file instead of the org's "
            ".github repo",
        ),
    ] = None,
) -> None:
    """Print the labels the org issue standard expects on this repo.

    The manifest is `--manifest FILE`, else `issues.labels.path` in the org's
    `.github` repo, else the neutral default shipped in the package. The org
    is the `--repo` owner, else `GITHUB_REPOSITORY_OWNER`, else the owner of
    the project's `origin` remote. Areas come from `.hyperi-ci.yaml`
    `issues.areas`, one `area/<name>` label each.

    `--check` reads the repo's labels and open issues through `gh api` and
    reports missing, drifted and extra labels, and open issues with no gate
    label, more than one, no issue type, or no area label where areas are
    declared. It never writes. Exit 0 when clean, 1 on any finding, 2 when the
    check could not run, which includes an org manifest that exists but cannot
    be read or validated. `--stale` exits 2 on that too.

    `--json` prints the whole manifest plus the repo's areas, for consumers
    that cannot import `hyperi_ci.labels`. Its shape is versioned by `schema`.
    It includes the release horizons, each program's resolved release lines,
    read from the program's version source through `gh api`, and `source`,
    the manifest's provenance.

    `--stale` reports open issues whose horizon label has waited
    `issues.horizons` releases of its own scope since it was applied, plus gate
    conflicts and untriaged issues. Report only: exit 0 whatever it finds, 2
    when GitHub could not be read. `--json` prints it as JSON.
    """
    from hyperi_ci.common import error, info
    from hyperi_ci.description_source import repo_slug
    from hyperi_ci.gh import require_gh

    if check and stale:
        error("--check and --stale are separate modes -- pass one")
        raise typer.Exit(2)
    manifest_path = Path(manifest_file) if manifest_file else None
    if stale:
        dir_arg = Path(project_dir) if project_dir else None
        _labels_stale(dir_arg, repo, as_json, manifest_path)
        return
    from hyperi_ci.labels import (
        AreasError,
        ManifestError,
        expected_labels,
        load_manifest,
        manifest_json,
        parse_areas,
        resolve_org,
    )
    from hyperi_ci.labels_check import (
        Report,
        check_issues,
        check_labels,
        fetch,
        print_report,
        remote_areas,
    )

    if check and as_json:
        error("--check and --json are separate modes -- pass one")
        raise typer.Exit(2)

    dir_path = Path(project_dir) if project_dir else None
    try:
        if repo:
            if not require_gh():
                raise typer.Exit(2)
            areas = remote_areas(repo)
        else:
            cfg = load_config(
                reload=True, project_dir=dir_path, report_removed=not as_json
            )
            areas = parse_areas(cfg.setting("issues.areas"))
        manifest = load_manifest(
            manifest_path, org=resolve_org(repo, dir_path), strict=check
        )
        wanted = expected_labels(areas, manifest=manifest)
    except (AreasError, ManifestError) as exc:
        error(str(exc))
        raise typer.Exit(2) from exc

    if as_json:
        typer.echo(json.dumps(manifest_json(areas, manifest=manifest), indent=2))
        raise typer.Exit(0)

    if not check:
        for label in wanted:
            typer.echo(f"{label.name}\t{label.color}\t{label.description}")
        raise typer.Exit(0)

    if not require_gh():
        raise typer.Exit(2)
    target = repo or repo_slug(dir_path)
    if not target:
        error("Cannot tell which GitHub repo this is -- pass --repo owner/name")
        raise typer.Exit(2)

    present, issues, why = fetch(target)
    if why:
        error(f"Cannot read {target} (is gh authenticated? `gh auth status`): {why}")
        raise typer.Exit(2)

    report = Report()
    check_labels(present, areas, report, manifest=manifest)
    check_issues(issues, areas, report, manifest=manifest)
    info(f"labels: manifest from {manifest.source.describe()}")
    print_report(target, report)
    raise typer.Exit(0 if report.clean else 1)


def _labels_stale(
    dir_path: Path | None,
    repo: str | None,
    as_json: bool,
    manifest_path: Path | None,
) -> None:
    """Run `labels --stale`: exit 0 with the report, 2 when it could not run."""
    from hyperi_ci.common import error, info
    from hyperi_ci.config import shipped_default
    from hyperi_ci.description_source import repo_slug
    from hyperi_ci.gh import require_gh
    from hyperi_ci.horizons import (
        CONFIG_KEY,
        HorizonConfigError,
        HorizonReadError,
        overlay,
        parse_thresholds,
        print_stale,
        report_json,
        stale_report,
    )
    from hyperi_ci.labels import ManifestError, load_manifest, resolve_org
    from hyperi_ci.labels_check import RemoteConfigError, remote_issues

    if not require_gh():
        raise typer.Exit(2)
    target = repo or repo_slug(dir_path)
    if not target:
        error("Cannot tell which GitHub repo this is -- pass --repo owner/name")
        raise typer.Exit(2)
    try:
        if repo:
            raw = overlay(
                shipped_default(CONFIG_KEY), remote_issues(repo).get("horizons")
            )
        else:
            cfg = load_config(
                reload=True, project_dir=dir_path, report_removed=not as_json
            )
            raw = cfg.setting(CONFIG_KEY)
        manifest = load_manifest(manifest_path, org=resolve_org(target), strict=True)
        thresholds = parse_thresholds(raw, manifest=manifest)
    except (HorizonConfigError, ManifestError, RemoteConfigError) as exc:
        error(str(exc))
        raise typer.Exit(2) from exc

    info(f"labels: manifest from {manifest.source.describe()}")
    try:
        report = stale_report(target, thresholds, manifest=manifest)
    except HorizonReadError as exc:
        error(f"Cannot read {target} (is gh authenticated? `gh auth status`): {exc}")
        raise typer.Exit(2) from exc

    if as_json:
        typer.echo(json.dumps(report_json(report), indent=2))
    else:
        print_stale(report)
    raise typer.Exit(0)


@app.command("audit-callers")
def audit_callers(
    org: Annotated[
        str | None,
        typer.Option("--org", help="Sweep every repo in this org, reading main"),
    ] = None,
    repo: Annotated[
        str | None,
        typer.Option("--repo", help="Audit one repo (owner/name), reading main"),
    ] = None,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Report consumers whose ci.yml has fallen behind the dispatch contract.

    `workflow_dispatch.inputs` only work when declared in the workflow that
    receives the event, so a reusable workflow cannot add them to its caller.
    Every consumer declares and forwards them itself, and drifts on its own
    (issue #88).

    Reports three faults: an input not declared at all (the HTTP 422), one
    declared but not passed in `with:` (accepted then silently ignored), and
    one declared `required: true` (which breaks every dispatch that does not
    send it).

    An optional input such as `test-tier` is held to the last two only. A
    caller without it is noted, not counted as drifted.

    Never writes. The caller file belongs to the consumer repo.
    """
    from hyperi_ci.caller_audit import (
        OPTIONAL_CALLER_INPUTS,
        RUST_OPTIONAL_CALLER_INPUTS,
        audit_local,
        audit_repo,
    )
    from hyperi_ci.common import error, info, success, warn
    from hyperi_ci.gh import org_repos

    if org and repo:
        error("Use --org or --repo, not both")
        raise typer.Exit(2)

    if org:
        targets = org_repos(org)
        if not targets:
            error(f"No repos readable in {org}")
            raise typer.Exit(1)
        reports = [audit_repo(name) for name in targets]
        # A repo with no ci.yml, or one that calls nothing of ours, is not a consumer.
        reports = [r for r in reports if r.calls is not None]
    elif repo:
        reports = [audit_repo(repo)]
    else:
        reports = [audit_local(Path(project_dir) if project_dir else None)]

    drifted = [r for r in reports if not r.ok]
    for report in reports:
        if report.ok:
            continue
        if report.error:
            warn(f"{report.repo}: {report.error}")
            continue
        warn(f"{report.repo} ({report.calls}):")
        for finding in report.findings:
            warn(f"  {finding.describe()}")

    for name in (*OPTIONAL_CALLER_INPUTS, *RUST_OPTIONAL_CALLER_INPUTS):
        lacking = [r.repo for r in reports if name in r.optional_absent]
        if lacking:
            info(
                f"{len(lacking)} caller(s) do not declare optional input {name} "
                "(not drift; `hyperi-ci init` adds it)"
            )

    info(f"Audited {len(reports)} caller(s)")
    if not drifted:
        success("Every caller honours the dispatch contract")
        raise typer.Exit(0)

    error(f"{len(drifted)} caller(s) drifted -- a release from HEAD will fail")
    info("Fix in the consumer repo's .github/workflows/ci.yml, or re-run")
    info("`hyperi-ci init` there to regenerate it.")
    raise typer.Exit(1)


@app.command("audit-gates")
def audit_gates(
    org: Annotated[
        str | None,
        typer.Option("--org", help="Sweep every repo in this org"),
    ] = None,
    repo: Annotated[
        str | None,
        typer.Option("--repo", help="Audit one repo (owner/name)"),
    ] = None,
    max_age_days: Annotated[
        float,
        typer.Option("--max-age-days", help="How old an answer may be"),
    ] = 7.0,
    workflow: Annotated[
        str,
        typer.Option("--workflow", help="Workflow file holding the gate"),
    ] = "ci.yml",
    limit: Annotated[
        int,
        typer.Option("--limit", help="How many runs back to look"),
    ] = 20,
    include_prerelease: Annotated[
        bool,
        typer.Option(
            "--include-prerelease",
            help="Audit pre-GA repos too (skipped by default)",
        ),
    ] = False,
    skip: Annotated[
        list[str] | None,
        typer.Option("--skip", help="Repo to leave out (repeatable)"),
    ] = None,
) -> None:
    """Report repos whose quality gate has not actually EXECUTED.

    A run whose gate was skipped still concludes `success`, so the repo reports
    green while nothing was verified. The run-level conclusion is the lie, so
    this reads job level and asks when each gate last produced a verdict
    (issue #96).

    A FAILING gate is deliberately not reported -- GitHub already shows a red
    repo as red, and pre-GA repos are expected to be red. Only the invisible
    fault is reported: a gate that never ran.

    Repos declaring a pre-GA `release.channel` are skipped, since a dormant
    gate is expected there; `--include-prerelease` audits them anyway. What was
    skipped is always named, never dropped silently.

    Never writes.
    """
    from hyperi_ci.common import error, info, success, warn
    from hyperi_ci.gate_audit import audit_repo, is_prerelease
    from hyperi_ci.gh import org_repos

    if org and repo:
        error("Use --org or --repo, not both")
        raise typer.Exit(2)
    if not org and not repo:
        error("Give --org or --repo -- there is no local equivalent to audit")
        raise typer.Exit(2)

    targets = org_repos(org) if org else [repo or ""]
    if not targets:
        error(f"No repos readable in {org}")
        raise typer.Exit(1)

    excluded = {name.strip() for name in (skip or []) if name.strip()}
    if excluded:
        targets = [
            t for t in targets if t not in excluded and t.split("/")[-1] not in excluded
        ]
        info(
            f"Skipping {len(excluded)} repo(s) by request: {', '.join(sorted(excluded))}"
        )

    if org and not include_prerelease:
        prerelease = [t for t in targets if is_prerelease(t)]
        if prerelease:
            targets = [t for t in targets if t not in set(prerelease)]
            info(
                f"Skipping {len(prerelease)} pre-GA repo(s) -- a dormant gate is "
                f"expected there: {', '.join(sorted(prerelease))}"
            )

    reports = [
        audit_repo(name, max_age_days=max_age_days, workflow=workflow, limit=limit)
        for name in targets
    ]
    if org:
        # A repo that never runs the workflow is not a consumer.
        reports = [r for r in reports if r.error is None]
    if not reports:
        error(f"No repo in {org} runs {workflow}")
        raise typer.Exit(1)

    drifted = [r for r in reports if not r.ok]
    for report in reports:
        if report.ok:
            continue
        if report.error:
            warn(f"{report.repo}: {report.error}")
            continue
        warn(f"{report.repo}:")
        for finding in report.findings:
            warn(f"  {finding.describe()}")

    info(f"Audited {len(reports)} repo(s)")
    if not drifted:
        success(f"Every gate has answered within {max_age_days:.0f} days")
        raise typer.Exit(0)

    never = [r for r in drifted if any(f.kind == "never" for f in r.findings)]
    if never:
        error(f"{len(never)} repo(s) report green having never run their gate")
    if len(drifted) > len(never):
        error(
            f"{len(drifted) - len(never)} repo(s) have not run their gate in "
            f"{max_age_days:.0f} days"
        )
    info("Land a change through a PR to force the gate, or schedule a full")
    info("run so the answer is never older than the window.")
    raise typer.Exit(1)


@app.command(name="release-notify")
def release_notify_cmd(
    version: Annotated[
        str,
        typer.Argument(help="Version released (with or without leading v)"),
    ],
    outcome: Annotated[
        str,
        typer.Option("--outcome", help="success, failure or commit-back-failed"),
    ] = "success",
    run_url: Annotated[
        str,
        typer.Option("--run-url", help="Link to the run, for an issue"),
    ] = "",
    project_dir: ProjectDirOpt = None,
) -> None:
    """Announce a release, or record that one failed.

    `--outcome success` comments on every issue and PR carried by the release;
    `--outcome failure` opens a tracker issue so a release that dies overnight
    is waiting in the morning; `--outcome commit-back-failed` records a release
    that shipped but could not push VERSION and CHANGELOG.md back to main. All
    are idempotent, and all always exit 0 -- a notification must never be the
    thing that fails a release. A success that is a hotfix on a
    `release.candidates` repo is also reported to the alert bridge.

    Slack is off unless `notify.slack.webhook_env` names an env var holding a
    webhook URL.
    """
    from hyperi_ci.release_notify import (
        notify_commit_back_failed,
        notify_failure,
        notify_hotfix,
        notify_slack,
        notify_success,
    )

    dir_path = Path(project_dir) if project_dir else None
    cfg = load_config(reload=True, project_dir=dir_path)
    bare = version.removeprefix("v")

    if outcome == "failure":
        rc = notify_failure(version=version, run_url=run_url)
        notify_slack(cfg, text=f"Release of v{bare} FAILED")
    elif outcome == "commit-back-failed":
        rc = notify_commit_back_failed(version=version, run_url=run_url)
        notify_slack(cfg, text=f"Released v{bare}, but its commit-back to main FAILED")
    else:
        cwd = str(dir_path) if dir_path else None
        rc = notify_success(version=version, cwd=cwd)
        notify_hotfix(cfg, version=version, cwd=cwd)
        notify_slack(cfg, text=f"Released v{bare}")
    raise typer.Exit(rc)


@app.command()
def preflight(
    project_dir: ProjectDirOpt = None,
) -> None:
    """Verify publish credentials before anything is built.

    semantic-release's `verifyConditions` equivalent. Checks only the
    destinations this project actually publishes to, and only blocks on the
    ones whose handler hard-fails without a token -- a missing
    CARGO_REGISTRY_TOKEN otherwise surfaces after a 40-minute Rust build.
    Outside CI it is a no-op.
    """
    from hyperi_ci.preflight import run_preflight

    dir_path = Path(project_dir) if project_dir else None
    cfg = load_config(reload=True, project_dir=dir_path)
    raise typer.Exit(run_preflight(cfg, project_dir=dir_path))


@app.command(name="release-commit")
def release_commit_cmd(
    version: Annotated[
        str,
        typer.Argument(help="Version just released (with or without leading v)"),
    ],
    branch: Annotated[
        str,
        typer.Option("--branch", help="Branch to update"),
    ] = "main",
    project_dir: ProjectDirOpt = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Report what would be committed"),
    ] = False,
    from_tag: Annotated[
        bool,
        typer.Option(
            "--from-tag",
            envvar="HYPERCI_RELEASE_FROM_TAG",
            help="The release dispatched an existing tag: build the CHANGELOG "
            "entry from GitHub's notes onto the branch's own copy",
        ),
    ] = False,
) -> None:
    """Commit the rendered VERSION + CHANGELOG.md back to the branch.

    Runs after the tag exists, and only ever adds an UNTAGGED commit -- the
    property whose absence made `@semantic-release/git` orphan tags (issue
    #37). Uses the GitHub Git Data API, so it works from a checkout with
    `persist-credentials: false`. Idempotent: a branch already matching the
    rendered artefacts is left alone.
    """
    from hyperi_ci.release_commit import commit_release_artefacts

    dir_path = Path(project_dir) if project_dir else None
    raise typer.Exit(
        commit_release_artefacts(
            version=version,
            branch=branch,
            project_dir=dir_path,
            dry_run=dry_run,
            from_tag=from_tag,
        )
    )


@app.command(name="release-prepare")
def release_prepare_cmd(
    version: Annotated[
        str,
        typer.Argument(help="Version being released (with or without leading v)"),
    ],
    out: Annotated[
        str,
        typer.Option("--out", help="Directory to write the prepared artefacts to"),
    ],
    phase: Annotated[
        str,
        typer.Option(
            "--phase",
            help=(
                "stamp: stamp and copy the stamp_paths files to --out. "
                "package: checks and packing, prepared.json to --out. "
                "all: both, stamped files under --out/stamped."
            ),
        ),
    ] = "all",
    project_dir: ProjectDirOpt = None,
) -> None:
    """Stamp the release and run everything in it that executes repo code.

    The half of a release that holds no credentials: the version stamp and
    `release.stamp_cmd`, cargo-semver-checks and `cargo package`, `npm pack`.
    `run release` with HYPERCI_RELEASE_PREPARED naming the package output then
    only uploads (issue #409). The two phases exist so the stamp outputs can
    leave the job before the packaging code runs.
    """
    from hyperi_ci.release_prepare import Phase, prepare_release

    try:
        chosen = Phase(phase)
    except ValueError:
        typer.echo(f"--phase must be one of {', '.join(Phase)}", err=True)
        raise typer.Exit(1) from None
    dir_path = Path(project_dir) if project_dir else None
    raise typer.Exit(
        prepare_release(version, out_dir=Path(out), phase=chosen, project_dir=dir_path)
    )


@app.command(name="release-verify")
def release_verify_cmd(
    project_dir: ProjectDirOpt = None,
) -> None:
    """Check the prepared release against this run before anything is tagged.

    Reads HYPERCI_RELEASE_PREPARED and HYPERCI_VERSION, and fails when the
    directory is unusable or was prepared for another version or language.
    """
    from hyperi_ci.dispatch import check_prepared

    root = Path(project_dir) if project_dir else Path.cwd()
    language = detect_language(root)
    if not language:
        typer.echo("Could not detect project language", err=True)
        raise typer.Exit(1)
    raise typer.Exit(check_prepared(language))


@app.command(name="publish-charts")
def publish_charts_cmd(
    charts: Annotated[
        list[str] | None,
        typer.Option(
            "--charts",
            help="Chart directory or glob, relative to the project root "
            "(repeatable). Overrides release.helm.charts and runs whatever "
            "release.helm.enabled says.",
        ),
    ] = None,
    registry: Annotated[
        str | None,
        typer.Option("--registry", help="oci:// URL. Overrides release.helm.registry"),
    ] = None,
    version: Annotated[
        str | None,
        typer.Option(
            "--version",
            help="Chart version, used verbatim. Default: the release version "
            "(HYPERCI_VERSION, then VERSION, then the latest tag)",
        ),
    ] = None,
    image: Annotated[
        str | None,
        typer.Option(
            "--image",
            envvar="HYPERCI_CHART_IMAGE",
            help="The pushed image, <repo>:<tag>@sha256:<digest>, that the "
            "release.helm.contract chart pins. Required when a contract is set",
        ),
    ] = None,
    output: Annotated[
        str,
        typer.Option(
            "--output", "-o", help="text, or json for a result list on stdout"
        ),
    ] = "text",
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", "-n", help="Package the charts, push nothing"),
    ] = False,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Package Helm charts and push them to an OCI registry.

    The committed charts in release.helm.charts go first. Without --charts, a
    set release.helm.contract adds the chart `chart assemble` builds from it,
    and fails when no --image is given. A version the registry already holds is
    not pushed again; its existing digest is reported. A glob skips library
    charts, and a library chart named by its exact directory is published.
    Logs go to stderr, so `--output json` leaves stdout as one JSON list of
    {chart, version, digest, ref, signed}.
    """
    from hyperi_ci.release.charts import as_json, publish_charts

    if output not in {"text", "json"}:
        typer.echo("--output must be text or json", err=True)
        raise typer.Exit(2)
    root = Path(project_dir) if project_dir else Path.cwd()
    cfg = load_config(project_dir=root, report_removed=output == "text")
    rc, results = publish_charts(
        cfg,
        root,
        charts=charts,
        registry=registry,
        version=version,
        image=image or None,
        dry_run=dry_run,
    )
    if output == "json":
        typer.echo(json.dumps(as_json(results), indent=2))
    raise typer.Exit(rc)


chart_app = typer.Typer(help="Build Helm charts from a deployment contract")
app.add_typer(chart_app, name="chart")


@chart_app.command(name="assemble")
def chart_assemble_cmd(
    image: Annotated[
        str,
        typer.Option("--image", help="The pushed image, <repo>:<tag>@sha256:<digest>"),
    ],
    output_dir: Annotated[
        str | None,
        typer.Option(
            "--output-dir", help="Where the chart dir goes. Default: a new temp dir"
        ),
    ] = None,
    library_dir: Annotated[
        str | None,
        typer.Option(
            "--library-dir",
            help="An unpacked scalo-service chart to read instead of pulling one. "
            "The chart's charts/ is then left for helm dependency build",
        ),
    ] = None,
    binary: Annotated[
        str | None,
        typer.Option(
            "--binary", help="Command whose generate-artefacts emits the contract"
        ),
    ] = None,
    registry: Annotated[
        str | None,
        typer.Option("--registry", help="oci:// URL. Overrides release.helm.registry"),
    ] = None,
    version: Annotated[
        str | None,
        typer.Option("--version", help="Chart version. Default: the release version"),
    ] = None,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Assemble a thin chart on scalo-service from release.helm.contract.

    The contract is validated against the schema the scalo-service chart
    ships, and the chart is written outside the repo. Its directory is the
    only line on stdout, and nothing is printed when the project sets no
    contract.
    """
    from hyperi_ci.release.assemble import assemble_chart

    root = Path(project_dir) if project_dir else Path.cwd()
    rc, chart = assemble_chart(
        load_config(project_dir=root),
        root,
        image=image,
        output_dir=Path(output_dir) if output_dir else None,
        library_dir=Path(library_dir) if library_dir else None,
        binary=binary,
        registry=registry,
        version=version,
    )
    if chart is not None:
        typer.echo(str(chart))
    raise typer.Exit(rc)


runner_app = typer.Typer(help="The runner map and runner-fit records")
app.add_typer(runner_app, name="runner")


@runner_app.command(name="report")
def runner_report_cmd(
    repos: Annotated[
        list[str],
        typer.Argument(help="owner/name, or a bare name for hyperi-io"),
    ],
    run: Annotated[
        int | None,
        typer.Option("--run", help="Read this run only. Needs a single repo"),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Print the records as JSON"),
    ] = False,
) -> None:
    """Table each repo's latest Rust Build runner-fit records, one row per arch."""
    from hyperi_ci.gh import require_gh
    from hyperi_ci.runner_report import report

    if run is not None and len(repos) != 1:
        typer.echo("--run needs exactly one repo", err=True)
        raise typer.Exit(2)
    if not require_gh():
        raise typer.Exit(1)
    text, rc = report(repos, run_id=run, as_json=as_json)
    typer.echo(text)
    raise typer.Exit(rc)


@runner_app.command(name="sync")
def runner_sync_cmd(
    check: Annotated[
        bool,
        typer.Option("--check", help="Report drift and exit 1, write nothing"),
    ] = False,
) -> None:
    """Publish config/runners.json to the org variable HYPERCI_RUNNERS.

    ``--check`` reads the variable from the environment when CI passes it in,
    else through gh.
    """
    from hyperi_ci.config import load_org_config
    from hyperi_ci.gh import require_gh
    from hyperi_ci.runner_sync import sync

    if not check and not require_gh():
        raise typer.Exit(1)
    text, rc = sync(load_org_config().github_org, check=check)
    typer.echo(text, err=rc != 0)
    raise typer.Exit(rc)


bench_app = typer.Typer(help="Benchmark tooling for Rust workspaces")
app.add_typer(bench_app, name="bench")


_BenchFeatures = Annotated[
    list[str] | None,
    typer.Option("--features", help="Bench features to enable (repeatable)"),
]
_BenchAllFeatures = Annotated[
    bool, typer.Option("--all-features", help="Enable every feature")
]


def _feature_args(features: list[str] | None, all_features: bool) -> list[str]:
    """Return cargo's feature flags for the bench verbs."""
    if all_features:
        return ["--all-features"]
    return ["--features", ",".join(features)] if features else []


@bench_app.command(name="install-runner")
def bench_install_runner_cmd(
    project_dir: ProjectDirOpt = None,
    features: _BenchFeatures = None,
    all_features: _BenchAllFeatures = False,
    copy_to: Annotated[
        Path | None,
        typer.Option(
            "--copy-to", help="Also copy the runner here, beside a bench binary"
        ),
    ] = None,
) -> None:
    """Install the gungraun-runner matching the workspace's gungraun version.

    The version is what `cargo metadata` resolves with the bench features.
    Each version installs under $CARGO_HOME/gungraun-runner/<version>, so a
    match installs nothing, and GUNGRAUN_RUNNER is exported (to $GITHUB_ENV in
    CI). No gungraun, or more than one version, fails.
    """
    from hyperi_ci.languages.rust.gungraun import install_runner

    root = Path(project_dir) if project_dir else Path.cwd()
    feature_args = _feature_args(features, all_features)
    raise typer.Exit(install_runner(root, feature_args=feature_args, copy_to=copy_to))


@bench_app.command(name="perf-stat")
def bench_perf_stat_cmd(
    project_dir: ProjectDirOpt = None,
    package: Annotated[
        list[str] | None,
        typer.Option("--package", "-p", help="Only this package (repeatable)"),
    ] = None,
    bench: Annotated[
        list[str] | None,
        typer.Option("--bench", help="Only this bench target (repeatable)"),
    ] = None,
    features: _BenchFeatures = None,
    all_features: _BenchAllFeatures = False,
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Write the JSON here instead of stdout"),
    ] = None,
) -> None:
    """Count each criterion benchmark's user-space instructions with perf stat.

    Each benchmark runs once (criterion --test), so the count repeats and a PR
    can be diffed against main. Writes a JSON list keyed package, target and
    benchmark. An empty result, a failed listing, a missing requested target,
    a duplicate id or an uncounted benchmark fails. Pin the CPU and hold the
    bench host yourself.
    """
    from hyperi_ci.languages.rust.perf_bench import run

    root = Path(project_dir) if project_dir else Path.cwd()
    feature_args = _feature_args(features, all_features)
    rc, text = run(root, package or [], bench or [], feature_args)
    if out is not None:
        out.write_text(text, encoding="utf-8", newline="\n")
    elif text:
        typer.echo(text, nl=False)
    raise typer.Exit(rc)


@bench_app.command(name="table")
def bench_table_cmd(
    out: Annotated[
        Path | None, typer.Option("--out", help="The bundle directory to build")
    ] = None,
    reuse: Annotated[
        Path | None, typer.Option("--reuse", help="Run a built bundle and compare")
    ] = None,
    wait_load: Annotated[
        Path | None,
        typer.Option(
            "--wait-load",
            help="After --build-only, never before: wait for a quiet host, warm"
            " --cpus and save the load reading in this bundle",
        ),
    ] = None,
    cpus: Annotated[
        str,
        typer.Option("--cpus", help="The CPUs --reuse runs pinned to, e.g. 0,2"),
    ] = "",
    project_dir: ProjectDirOpt = None,
    before: Annotated[
        str | None, typer.Option("--before", help="The baseline revision")
    ] = None,
    after: Annotated[
        str | None, typer.Option("--after", help="The candidate revision")
    ] = None,
    build_only: Annotated[
        bool, typer.Option("--build-only", help="Build both sides into --out")
    ] = False,
    allow_no_fingerprint: Annotated[
        bool,
        typer.Option(
            "--allow-no-fingerprint",
            help="Pass an arm a side reports no input fingerprint for",
        ),
    ] = False,
    build_floor: Annotated[
        bool,
        typer.Option(
            "--build-floor",
            help="Also build the --before revision in two more paths",
        ),
    ] = False,
    recheck: Annotated[
        bool,
        typer.Option(
            "--recheck",
            help="Also build both revisions in one fresh path, for --build-floor",
        ),
    ] = False,
    host_class: Annotated[
        str,
        typer.Option(
            "--host-class", help="CPU class and arch for performance.tsv rows"
        ),
    ] = "",
    drop: Annotated[
        list[str] | None,
        typer.Option(
            "--drop",
            help="ID=REASON: a required arm the owner approved dropping (repeatable)",
        ),
    ] = None,
    first_baseline: Annotated[
        bool,
        typer.Option(
            "--first-baseline",
            help="No baseline yet: require the AFTER side's static inventory",
        ),
    ] = False,
    fallback_host: Annotated[
        bool,
        typer.Option(
            "--fallback-host",
            help="Ran on a build mule, not a bench mule: rows stay provisional "
            "unless the job held the bench lease",
        ),
    ] = False,
    equivalent: Annotated[
        list[str] | None,
        typer.Option(
            "--equivalent",
            help="ID=PATH: the owner-approved test that a required arm's old and new"
            " outputs decode to the same records (repeatable)",
        ),
    ] = None,
) -> None:
    """Build two revisions' benches the same way, into one bundle.

    `--build-only` extracts each revision in turn into one directory, saves
    its lockfile, bench: block and docs/performance.tsv, builds every bench
    source with --locked and writes executables, runners, fixtures, a manifest
    and MD5SUMS to --out. `--reuse DIR` checks the sums, runs both sides in
    three ABBA blocks under the caller's pin, and writes DIR/table.tsv: every
    required arm of the BEFORE baseline with a status and verdict. Each arm is
    gated on the larger of its noise floor and the baseline's. A missing arm,
    or an arm whose two sides report different input fingerprints, fails.
    `--drop ID=REASON` reports an owner-approved drop as dropped, not missing.
    `--equivalent ID=PATH` compares an arm's whole rows across a new expected
    digest, labelled `output changed: equivalent`.
    `--first-baseline` requires the AFTER side's static inventory instead, and
    runs six blocks so each floor reads 12 runs.
    `--build-floor` adds two rebuilds of --before for each arm's build floor.
    `--recheck` adds both revisions rebuilt in one fresh path, which settles a
    row whose delta is under twice its build floor. A clean comparison writes DIR/performance.tsv, the AFTER side as baseline
    rows, and every run writes its reads to DIR/performance-reads/. Older
    gungraun on one side builds with an overlay that moves only the gungraun
    crates. `--fallback-host` marks a run on a build mule.

    `--wait-load DIR --cpus 0,2` runs between the two, once the bench binaries
    are built: it waits up to 15 minutes for the 1-minute load to fall under
    0.1, warms each CPU with a 45 s busy loop and saves the reading that cleared
    the wait, which `--reuse` records as load_1m and fails without.
    """
    if wait_load is not None:
        from hyperi_ci.languages.rust import bench_load

        try:
            numbers = [int(c) for c in cpus.split(",") if c.strip()]
            load = bench_load.wait_load(wait_load, numbers)
        except (ValueError, bench_load.LoadError) as exc:
            typer.echo(f"bench table --wait-load: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(f"1-minute load {load:.2f}, saved in {wait_load}")
        raise typer.Exit(0)
    if reuse is not None:
        from hyperi_ci.languages.rust.bench_reuse import reuse as compare

        def pairs(items: list[str] | None, flag: str) -> dict[str, str]:
            parsed: dict[str, str] = {}
            for item in items or []:
                arm, sep, value = item.partition("=")
                if not sep or not arm.strip() or not value.strip():
                    typer.echo(f"{flag} needs ID=VALUE, got {item!r}", err=True)
                    raise typer.Exit(2)
                parsed[arm.strip()] = value.strip()
            return parsed

        rc, text = compare(
            reuse,
            allow_no_fingerprint=allow_no_fingerprint,
            host_class=host_class,
            drops=pairs(drop, "--drop"),
            first_baseline=first_baseline,
            fallback_host=fallback_host,
            equivalents=pairs(equivalent, "--equivalent"),
        )
        if text:
            (reuse / "table.tsv").write_text(text, encoding="utf-8", newline="\n")
            typer.echo(text, nl=False)
        raise typer.Exit(rc)
    from hyperi_ci.languages.rust.bench_bundle import build_only as build

    if not build_only or not before or not after or out is None:
        typer.echo(
            "bench table needs --before, --after, --build-only and --out, "
            "or --reuse DIR",
            err=True,
        )
        raise typer.Exit(2)
    root = Path(project_dir) if project_dir else Path.cwd()
    raise typer.Exit(
        build(root, before, after, out, build_floor=build_floor, recheck=recheck)
    )


mirror_app = typer.Typer(help="Docker Hub images served from the GHCR mirror")
app.add_typer(mirror_app, name="mirror")

_MirrorPath = Annotated[Path, typer.Option("--path", help="Repo checkout to scan")]


@mirror_app.command(name="list")
def mirror_list_cmd(path: _MirrorPath = Path()) -> None:
    """Print the Docker Hub pins a checkout holds, and the mirror ref for each."""
    from hyperi_ci.config import load_org_config
    from hyperi_ci.mirror import load_patterns, scan_tree

    org = load_org_config()
    for pin in sorted(scan_tree(path, load_patterns(org))):
        typer.echo(f"{pin.mirrored(org.mirror_prefix)} {pin.digest}".rstrip())


@mirror_app.command(name="ensure")
def mirror_ensure_cmd(
    path: _MirrorPath = Path(),
    timeout: Annotated[
        int, typer.Option("--timeout", help="Seconds to wait for the mirror run")
    ] = 1800,
    strict: Annotated[
        bool, typer.Option("--strict", help="Fail while any pin is still missing")
    ] = False,
) -> None:
    """Dispatch the mirror for any pin it lacks, and wait for the copy."""
    from hyperi_ci.config import load_org_config
    from hyperi_ci.mirror import ensure

    org = load_org_config()
    raise typer.Exit(ensure(path, org, timeout=timeout, strict=strict))


@mirror_app.command(name="copy")
def mirror_copy_cmd() -> None:
    """Copy the pins in MIRROR_PINS (a JSON list) to the mirror, by digest."""
    from hyperi_ci.config import load_org_config
    from hyperi_ci.mirror import copy, parse_pins

    try:
        pins = parse_pins(os.environ.get("MIRROR_PINS", "[]"))
    except ValueError as exc:
        typer.echo(f"MIRROR_PINS: {exc}", err=True)
        raise typer.Exit(2) from exc
    raise typer.Exit(copy(pins, load_org_config().mirror_prefix))


openbao_app = typer.Typer(help="Secrets from OpenBao, through the job's OIDC token")
app.add_typer(openbao_app, name="openbao")


@openbao_app.command(name="read")
def openbao_read_cmd(
    path: Annotated[
        str, typer.Argument(help="kv-v2 secret as <mount>/<path>, e.g. kv/ci/app/gpg")
    ],
    field: Annotated[str, typer.Option("--field", help="Field of the secret")],
    role: Annotated[str, typer.Option("--role", help="OpenBao jwt role to log in as")],
    out: Annotated[
        Path | None,
        typer.Option("--out", help="File to write, mode 0600. Default: a new one"),
    ] = None,
) -> None:
    """Write one OpenBao secret field to a 0600 file and print its path."""
    from hyperi_ci.common import error
    from hyperi_ci.config import load_org_config
    from hyperi_ci.openbao import OpenBaoError, read_to_file

    try:
        written = read_to_file(
            load_org_config(), role=role, path=path, field=field, out=out
        )
    except OpenBaoError as exc:
        error(str(exc))
        raise typer.Exit(1) from exc
    typer.echo(str(written))


linux_repo_app = typer.Typer(help="Signed apt, rpm and apk repositories on R2")
app.add_typer(linux_repo_app, name="linux-repo")


@linux_repo_app.command(name="publish")
def linux_repo_publish_cmd(
    packages: Annotated[
        Path, typer.Argument(help="Directory of unsigned .deb, .rpm and .apk files")
    ],
    channel: Annotated[
        str, typer.Option("--channel", help="release (apt suite stable), beta, alpha")
    ] = "release",
    keep: Annotated[
        int, typer.Option("--keep", help="Versions kept per package and arch, 0 all")
    ] = 10,
    project: Annotated[
        str | None,
        typer.Option("--project", help="R2 prefix. Default: the repository name"),
    ] = None,
    role: Annotated[
        str | None,
        typer.Option("--role", help="OpenBao jwt role. Default: <project>-release"),
    ] = None,
    key_path: Annotated[
        str | None,
        typer.Option(
            "--key-path",
            help="kv-v2 path of the gpg and apk keys. "
            "Default: kv/ci/<project>/package-signing",
        ),
    ] = None,
) -> None:
    """Sign and publish a release's Linux packages as apt, rpm and apk repos."""
    from hyperi_ci.linux_repo import Target, publish

    name = project or os.environ.get("GITHUB_REPOSITORY", "").rpartition("/")[2]
    if not name:
        typer.echo("--project is needed outside GitHub Actions", err=True)
        raise typer.Exit(2)
    target = Target(
        project=name,
        channel=channel,
        keep=keep,
        role=role or f"{name}-release",
        key_path=key_path or f"kv/ci/{name}/package-signing",
    )
    raise typer.Exit(publish(packages, target))


sign_app = typer.Typer(help="Keyless Sigstore signing of images and checksum files")
app.add_typer(sign_app, name="sign")


@sign_app.command(name="image")
def sign_image_cmd(
    ref: Annotated[str, typer.Argument(help="<repo>@sha256:<digest>, tag optional")],
) -> None:
    """Sign a pushed image by digest. Needs the job's id-token: write."""
    from hyperi_ci.sign import sign_image

    raise typer.Exit(sign_image(ref))


@sign_app.command(name="blob")
def sign_blob_cmd(
    path: Annotated[Path, typer.Argument(help="File to sign, such as SHA256SUMS")],
) -> None:
    """Sign a file and write <file>.sigstore.json beside it."""
    from hyperi_ci.sign import oidc_available, sign_blob

    signed = sign_blob(path.resolve())
    raise typer.Exit(0 if signed or not oidc_available() else 1)


@sign_app.command(name="dist")
def sign_dist_cmd(
    dist: Annotated[
        Path, typer.Argument(help="Directory of release binaries, dist/ by default")
    ] = Path("dist"),
) -> None:
    """Sign every release binary in dist/ to a .sigstore.json bundle beside it."""
    from hyperi_ci.sign import sign_dist

    raise typer.Exit(sign_dist(dist.resolve()))


lockdown_app = typer.Typer(
    help="Take the repos that call hyperi-ci private together, and back"
)
app.add_typer(lockdown_app, name="lockdown")

LockdownOrgOpt = Annotated[
    str | None, typer.Option("--org", help="GitHub org, org.yaml's by default")
]
LockdownRepoOpt = Annotated[
    list[str] | None,
    typer.Option("--repo", help="Only this repo (name or owner/name), repeatable"),
]
LockdownDryRunOpt = Annotated[
    bool, typer.Option("--dry-run", help="Print what would change, change nothing")
]


def _lockdown(action: str, org: str | None, repos: list[str], dry_run: bool) -> None:
    from hyperi_ci import lockdown
    from hyperi_ci.common import error
    from hyperi_ci.config import load_org_config
    from hyperi_ci.gh import require_gh

    if not require_gh():
        raise typer.Exit(1)
    org = org or load_org_config().github_org
    try:
        if action == "status":
            rc = lockdown.status(org)
        elif action == "on":
            rc = lockdown.lock(org, repos, dry_run=dry_run)
        else:
            rc = lockdown.unlock(org, repos, dry_run=dry_run)
    except lockdown.LockdownError as exc:
        error(str(exc))
        rc = 1
    raise typer.Exit(rc)


@lockdown_app.command(name="status")
def lockdown_status_cmd(org: LockdownOrgOpt = None) -> None:
    """List the locked-down repos, the public callers and any non-public package."""
    _lockdown("status", org, [], False)


@lockdown_app.command(name="on")
def lockdown_on_cmd(
    org: LockdownOrgOpt = None,
    repo: LockdownRepoOpt = None,
    dry_run: LockdownDryRunOpt = False,
) -> None:
    """Take every public repo that calls hyperi-ci, or --repo, private.

    Each one gets the hyperi-lockdown topic, which is how `off` finds it. While
    private its x64 jobs run on ARC and arm64 on GitHub-hosted runners.
    """
    _lockdown("on", org, repo or [], dry_run)


@lockdown_app.command(name="off")
def lockdown_off_cmd(
    org: LockdownOrgOpt = None,
    repo: LockdownRepoOpt = None,
    dry_run: LockdownDryRunOpt = False,
) -> None:
    """Make every repo carrying the hyperi-lockdown topic, or --repo, public again."""
    _lockdown("off", org, repo or [], dry_run)


static_libs_app = typer.Typer(help="Static librdkafka, OpenSSL, zstd and zlib")
app.add_typer(static_libs_app, name="static-libs")


@static_libs_app.command(name="build")
def static_libs_build_cmd(
    prefix: Annotated[
        Path, typer.Option("--prefix", help="Install directory, which must not exist")
    ],
    out: Annotated[
        Path, typer.Option("--out", help="Directory for the archive and its .sha256")
    ],
    work: Annotated[
        Path | None,
        typer.Option("--work", help="Scratch directory, a temporary one by default"),
    ] = None,
) -> None:
    """Build the versions.yaml static_libs pins into one prefix and archive it."""
    import tempfile

    from hyperi_ci.static_libs import build, package

    with tempfile.TemporaryDirectory(prefix="hyperi-ci-static-libs-") as scratch:
        rc = build(prefix.resolve(), (work or Path(scratch)).resolve())
    if rc != 0:
        raise typer.Exit(rc)
    package(prefix.resolve(), out.resolve())


@static_libs_app.command(name="publish")
def static_libs_publish_cmd(
    out: Annotated[
        Path, typer.Option("--dir", help="Directory holding every arch's build output")
    ],
    target: Annotated[str, typer.Option("--target", help="Commit to tag")],
) -> None:
    """Create the static-libs GitHub release, unless its tag already exists."""
    from hyperi_ci.gh import require_gh
    from hyperi_ci.static_libs import publish

    if not require_gh():
        raise typer.Exit(1)
    raise typer.Exit(publish(out.resolve(), target=target))


@static_libs_app.command(name="mirror")
def static_libs_mirror_cmd(
    tags: Annotated[
        list[str] | None,
        typer.Argument(
            help="Release tags, the pinned one and the current recipe's by default"
        ),
    ] = None,
) -> None:
    """Copy static-libs release assets from GitHub to R2, unchanged."""
    import tempfile

    from hyperi_ci.gh import require_gh
    from hyperi_ci.static_libs import mirror, release_tag
    from hyperi_ci.versions import static_libs_release

    if not require_gh():
        raise typer.Exit(1)
    wanted = tags or [static_libs_release()[0], release_tag()]
    with tempfile.TemporaryDirectory(prefix="hyperi-ci-static-libs-") as scratch:
        raise typer.Exit(mirror(wanted, Path(scratch)))


vendor_app = typer.Typer(help="Mirror files one way from another repo at a pinned ref")
app.add_typer(vendor_app, name="vendor")


@vendor_app.command(name="sync")
def vendor_sync_cmd(
    project_dir: ProjectDirOpt = None,
) -> None:
    """Fetch every vendor: file at its pinned ref and rewrite the lock file."""
    from hyperi_ci.vendor import run_sync

    root = Path(project_dir) if project_dir else Path.cwd()
    raise typer.Exit(run_sync(load_config(project_dir=root), root))


@vendor_app.command(name="check")
def vendor_check_cmd(
    project_dir: ProjectDirOpt = None,
) -> None:
    """Fail when a vendored file was edited by hand or its pin moved unsynced."""
    from hyperi_ci.vendor import run

    root = Path(project_dir) if project_dir else Path.cwd()
    raise typer.Exit(run(load_config(project_dir=root), root))


licenses_app = typer.Typer(help="The repo's own licence, and its dependencies'")
app.add_typer(licenses_app, name="licenses")


@licenses_app.command(name="judge")
def licenses_judge_cmd(
    licence: Annotated[
        str,
        typer.Argument(help="SPDX id, expression or alias, as an override names it"),
    ],
    mode: Annotated[
        str,
        typer.Option("--mode", help="import, static, vendored or modified"),
    ] = "import",
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Print the answer as JSON"),
    ] = False,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Print the verdict this repo's licence policy gives an override naming LICENCE."""
    from hyperi_ci.quality.dep_licenses import (
        Mode,
        PolicyError,
        judge_override,
        load_settings,
    )

    root = Path(project_dir) if project_dir else Path.cwd()
    if mode not in {m.value for m in Mode}:
        typer.echo(f"--mode {mode!r}: use one of {', '.join(Mode)}", err=True)
        raise typer.Exit(2)
    try:
        policy, _ = load_settings(load_config(project_dir=root))
    except PolicyError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    answer = judge_override(licence, Mode(mode), policy)
    if as_json:
        typer.echo(json.dumps(answer))
        return
    obligations = (
        f" [{', '.join(answer['obligations'])}]" if answer["obligations"] else ""
    )
    typer.echo(
        f"{answer['spdx'] or 'unknown'} {mode} -> {answer['verdict']}{obligations} "
        f"(rule {answer['rule'] or 'none'})"
    )


@licenses_app.command(name="outbound")
def licenses_outbound_cmd(
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Print the answer as JSON"),
    ] = False,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Print the licence this repo's declared classification ships under."""
    from hyperi_ci import licenses
    from hyperi_ci.classification import resolve_checkout

    root = Path(project_dir) if project_dir else Path.cwd()
    try:
        resolution, _ = resolve_checkout(root)
    except (ValueError, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    entry = licenses.outbound(resolution.effective)
    answer = {
        "classification": resolution.value,
        "effective": resolution.effective,
        "source": resolution.source,
        "licences": list(entry.get("licences", ())),
        "bundle": entry.get("bundle"),
        "manifest": dict(entry.get("manifest") or {}),
    }
    if as_json:
        typer.echo(json.dumps(answer))
        return
    bundle = f", bundle {answer['bundle']}" if answer["bundle"] else ""
    typer.echo(
        f"{resolution.effective} ({resolution.source}): "
        f"{', '.join(answer['licences']) or 'none configured'}{bundle}"
    )


# A rule with more findings than this is cut short on screen, never in --json.
_SHOWN_PER_RULE = 10


def _print_license_report(report: license_check.Report) -> None:
    said = f"{report.repo} ({report.class_name or 'no class'}): {report.status}"
    typer.echo(f"{said}, {report.wants}" if report.wants else said)
    by_rule: dict[tuple[str, str], list[license_check.Finding]] = {}
    for finding in report.findings:
        by_rule.setdefault((finding.level, finding.rule), []).append(finding)
    for (level, _), found in sorted(by_rule.items()):
        for finding in found[:_SHOWN_PER_RULE]:
            where = finding.path + (f":{finding.line}" if finding.line else "")
            fixed = "  [align fixes it]" if finding.aligns else ""
            typer.echo(
                f"  {level}: {f'{where} ' if where else ''}{finding.text}{fixed}"
            )
        if (more := len(found) - _SHOWN_PER_RULE) > 0:
            typer.echo(f"  {level}: {more} more like that, --json lists them")
    if report.status == "needs-user":
        typer.echo(f"  this is a licence change ({report.move}), so nothing is written")


@licenses_app.command(name="check")
def licenses_check_cmd(
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Print the report as JSON"),
    ] = False,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Compare this repo's licence files with the standard. Writes nothing.

    Exits 0 when it's aligned, 1 when something differs, 2 on an error and 3
    when the licence itself would have to change.
    """
    from hyperi_ci import license_check
    from hyperi_ci.license_repo import RepoReadError

    root = checkout_root(Path(project_dir) if project_dir else None)
    try:
        report = license_check.inspect(root)
    except (ValueError, OSError, RepoReadError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    if as_json:
        typer.echo(json.dumps(report.as_json()))
    else:
        _print_license_report(report)
    raise typer.Exit(report.exit_code)


@licenses_app.command(name="align")
def licenses_align_cmd(project_dir: ProjectDirOpt = None) -> None:
    """Fix what `licenses check` can fix, the licence itself unchanged.

    Exits as `licenses check` does after the fixes. When the licence would have
    to change it writes nothing and exits 3.
    """
    from hyperi_ci import license_check
    from hyperi_ci.license_repo import RepoReadError

    root = checkout_root(Path(project_dir) if project_dir else None)
    try:
        report, written = license_check.align(root)
    except (ValueError, OSError, RepoReadError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    for path in written:
        typer.echo(f"wrote {path}")
    _print_license_report(report)
    raise typer.Exit(report.exit_code)


@licenses_app.command(name="change")
def licenses_change_cmd(
    repos: Annotated[list[Path], typer.Argument(help="The checkouts to move")],
    was: Annotated[
        str,
        typer.Option(
            "--from", help="The licence they have, as `check` prints it, or none"
        ),
    ],
    to: Annotated[str, typer.Option("--to", help="The licence they get")],
    class_name: Annotated[
        str, typer.Option("--class", help="The class they end up with")
    ],
) -> None:
    """Move repos to another licence, or give them their first. A person decides.

    Every repo is checked before any is written, and one that isn't as you said
    stops them all.
    """
    from hyperi_ci import license_change
    from hyperi_ci.license_repo import RepoReadError

    # An edited copy could answer differently from the released one.
    try:
        released = not distribution("hyperi-ci").read_text("direct_url.json")
    except PackageNotFoundError:
        released = False
    if not released:
        typer.echo("licenses change runs only from a released hyperi-ci", err=True)
        raise typer.Exit(2)
    roots = [path.resolve() for path in repos]
    for root in roots:
        # A mistyped path inside another checkout would move that one.
        if not (root / ".git").exists():
            typer.echo(f"{root} isn't the top of a checkout", err=True)
            raise typer.Exit(2)
    if sys.stdin.isatty():
        for root in roots:
            typed = typer.prompt(f"To move {root.name}, type `{root.name} {to}`")
            if typed.strip() != f"{root.name} {to}":
                typer.echo("that isn't it, so nothing is written", err=True)
                raise typer.Exit(2)
    try:
        moved = license_change.change(roots, was=was, to=to, class_name=class_name)
    except (ValueError, OSError, RepoReadError) as exc:
        for line in (str(exc), *getattr(exc, "__notes__", ())):
            typer.echo(line, err=True)
        raise typer.Exit(2) from exc
    worst = 0
    for item in moved:
        typer.echo(f"{item.repo}:")
        for line in item.said:
            typer.echo(f"  {line}")
        for path in item.written:
            done = "wrote" if (item.root / path).exists() else "removed"
            typer.echo(f"  {done} {path}")
        if item.report is not None:
            _print_license_report(item.report)
            worst = max(worst, item.report.exit_code)
    raise typer.Exit(worst)


@licenses_app.command(name="add")
def licenses_add_cmd(
    component: Annotated[str, typer.Argument(help="Its name, as NOTICE will have it")],
    text_from: Annotated[
        str, typer.Option("--from", help="Its licence text: an https URL or a path")
    ],
    files: Annotated[
        list[str] | None,
        typer.Option("--files", help="A file or folder copied from it. Repeatable"),
    ] = None,
    licence: Annotated[
        str, typer.Option("--license", help="Its SPDX id, when the text can't tell")
    ] = "",
    version: Annotated[str, typer.Option("--version", help="Its version")] = "",
    source: Annotated[
        str, typer.Option("--source", help="Where its source is, needed for MPL-2.0")
    ] = "",
    notice_from: Annotated[
        str, typer.Option("--notice", help="Its NOTICE: an https URL or a path")
    ] = "",
    modified: Annotated[
        bool, typer.Option("--modified", help="We changed the copied files")
    ] = False,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Add a third-party component's licence text and its NOTICE entry."""
    from hyperi_ci.license_add import NothingWrittenError, add_component
    from hyperi_ci.license_repo import RepoReadError
    from hyperi_ci.license_texts import Component

    root = checkout_root(Path(project_dir) if project_dir else None)
    copied = Component(component, licence, files or (), version, source, modified)
    try:
        written, notes = add_component(root, copied, text_from, notice_from)
    except NothingWrittenError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    except (ValueError, OSError, RepoReadError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    for path in written:
        typer.echo(f"wrote {path}")
    for note in notes:
        typer.echo(f"  {note}")


@licenses_app.command(name="notices")
def licenses_notices_cmd(
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Copy THIRD-PARTY-NOTICES here"),
    ] = None,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Write THIRD-PARTY-NOTICES for the dependencies this repo ships.

    A held licence never fails it, the gate does that. It fails only when the
    language's licence tool did not run.
    """
    import contextlib
    import shutil

    from hyperi_ci.languages.python import licenses as python_licences
    from hyperi_ci.languages.rust import licenses as rust_licences
    from hyperi_ci.languages.typescript import licenses as npm_licences
    from hyperi_ci.quality.dep_licenses import fresh_notices

    readers = {
        "python": python_licences,
        "rust": rust_licences,
        "typescript": npm_licences,
    }
    root = (Path(project_dir) if project_dir else Path.cwd()).resolve()
    language = detect_language(root)
    reader = readers.get(language or "")
    if reader is None:
        typer.echo(f"no licence reader for {language or 'this project'}", err=True)
        raise typer.Exit(2)
    with contextlib.chdir(root):
        notices = fresh_notices(reader.run_gate, load_config(project_dir=root))
        written = notices.resolve() if notices else None
    if written is None:
        typer.echo("the licence tool did not run, so no notices", err=True)
        raise typer.Exit(1)
    if output is not None:
        shutil.copyfile(written, output)
        written = output
    typer.echo(str(written))


@app.command(name="seed-version")
def seed_version_cmd(
    project_dir: ProjectDirOpt = None,
    show_source: Annotated[
        bool,
        typer.Option("--source", help="Also print where the version came from"),
    ] = False,
) -> None:
    """Print the version a tag-less repo should start from.

    Read from the project's own manifest (pyproject.toml, Cargo.toml,
    package.json); a project with nothing to declare starts at 0.1.0.
    Prints the bare version to stdout so it can be captured -- the
    predict-version composite uses it to resolve a first release, instead
    of trusting the committed VERSION file (issue #85).
    """
    from hyperi_ci.version_source import seed_version

    dir_path = Path(project_dir) if project_dir else None
    version, source = seed_version(dir_path)
    typer.echo(f"{version}\t{source}" if show_source else version)


@app.command(name="release-title")
def release_title_cmd(
    product: Annotated[
        str, typer.Option("--product", help="Repo or stack the name belongs to")
    ],
    version: Annotated[
        str,
        typer.Option(
            "--version", help="X.Y.Z or X.Y.Z-fix.N, v allowed, shown as given"
        ),
    ],
    name: Annotated[
        str,
        typer.Option("--name", help="Release name: one ASCII line, 40 characters"),
    ],
    notes: Annotated[
        bool,
        typer.Option("--notes", help="Print the notes' first line instead"),
    ] = False,
) -> None:
    """Print the GitHub title of a named release.

    For a repo that cuts its own releases. A repo released by hyperi-ci lists
    its names under `release.names` in .hyperi-ci.yaml instead.
    """
    from hyperi_ci.common import error
    from hyperi_ci.release_names import name_release

    try:
        named = name_release(product, version, name)
    except ValueError as exc:
        error(f"release-title: {exc}")
        raise typer.Exit(1) from None
    typer.echo(named.notes_line if notes else named.title)


@app.command(name="seed-tag")
def seed_tag_cmd(
    project_dir: ProjectDirOpt = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Report what would be tagged, create nothing"),
    ] = False,
) -> None:
    """Create the repo's first v* tag from its declared version.

    Run once, at adoption: the version pipeline reads git tags, and a repo
    with none has nothing to start from. Refuses (successfully) when a v*
    tag already exists -- the repo already has its truth. The tag is a
    starting marker, not a release; the first publish bumps from it.
    """
    from hyperi_ci.seed import seed_tag

    dir_path = Path(project_dir) if project_dir else None
    raise typer.Exit(seed_tag(project_dir=dir_path, dry_run=dry_run))


def _apply_org_classification(cfg: CIConfig, project_dir: Path | None) -> None:
    """Fill an undeclared classification from the GitHub org property.

    The org property is the standard's third rung. It is opt-in rather
    than part of the config load because it costs a network round-trip
    and an outside contributor's clone cannot read it at all.

    Args:
        cfg: The loaded config, mutated in place when the org answers.
        project_dir: Repo root, used to resolve the repo slug.

    """
    from hyperi_ci import classification
    from hyperi_ci.description_source import repo_slug

    repo = repo_slug(project_dir)
    if not repo:
        return
    value = classification.from_org_property(repo)
    if not value:
        return
    cfg.classification = value
    cfg.classification_source = classification.SOURCE_ORG
    cfg.classification_effective = value
    cfg._raw["classification"] = value
    cfg._raw["classification_source"] = classification.SOURCE_ORG
    cfg._raw["classification_effective"] = value


@app.command()
def config(
    project_dir: ProjectDirOpt = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Output as JSON instead of YAML"),
    ] = False,
    org_classification: Annotated[
        bool,
        typer.Option(
            "--org-classification",
            help="Ask the GitHub org for the classification when no in-repo "
            "marker declares one (needs org API access)",
        ),
    ] = False,
) -> None:
    """Show merged configuration (YAML by default, --json for scripts).

    `classification` reports the declared repo category, with
    `classification_source` naming the marker that answered and
    `classification_effective` the category to act on -- `internal` when
    nothing declares one.
    """
    import yaml

    dir_path = Path(project_dir) if project_dir else None
    cfg = load_config(reload=True, project_dir=dir_path, report_removed=not as_json)

    if org_classification and not cfg.classification:
        _apply_org_classification(cfg, dir_path)

    if as_json:
        typer.echo(json.dumps(cfg._raw, indent=2, default=str))
    else:
        typer.echo(yaml.safe_dump(cfg._raw, sort_keys=False, default_flow_style=False))


@app.command()
def trigger(
    workflow: Annotated[
        str,
        typer.Option("--workflow", "-w", help="Workflow filename"),
    ] = "ci.yml",
    ref: Annotated[
        str | None,
        typer.Option("--ref", "-r", help="Branch or tag to run on"),
    ] = None,
    watch_run: Annotated[
        bool,
        typer.Option("--watch", help="Watch run to completion after triggering"),
    ] = False,
    timeout: Annotated[
        int,
        typer.Option("--timeout", "-t", help="Timeout in seconds"),
    ] = 1800,
    interval: Annotated[
        int,
        typer.Option("--interval", "-i", help="Poll interval in seconds"),
    ] = 30,
    inputs: Annotated[
        list[str] | None,
        typer.Option(
            "--input",
            help="workflow_dispatch input as key=value (repeatable)",
        ),
    ] = None,
    repo: Annotated[
        str | None,
        typer.Option(
            "--repo",
            "-R",
            help=("Target repo as owner/name. Defaults to the cwd's git remote."),
        ),
    ] = None,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Trigger a GitHub Actions workflow run.

    Dispatches the workflow via `gh workflow run`. Use --watch to block
    until the run completes -- equivalent to running `hyperi-ci trigger`
    then `hyperi-ci watch` as separate commands.

    --workflow takes any workflow the repo carries, not only the ci.yml
    hyperi-ci scaffolds, and accepts a filename, a bare stem or the
    display name. Pass `--input key=value` once per workflow_dispatch
    input; a workflow declaring required inputs cannot be dispatched
    without them.
    """
    from hyperi_ci.trigger import parse_inputs, trigger_workflow

    try:
        dispatch_inputs = parse_inputs(inputs)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    rc = trigger_workflow(
        workflow=workflow,
        ref=ref,
        inputs=dispatch_inputs,
        watch=watch_run,
        timeout=timeout,
        interval=interval,
        repo=repo,
        project_dir=Path(project_dir) if project_dir else None,
    )
    raise typer.Exit(rc)


@app.command()
def watch(
    run_id: RunIdArg = None,
    workflow: WorkflowOpt = None,
    timeout: Annotated[
        int,
        typer.Option(
            "--timeout",
            "-t",
            help=(
                "Timeout in seconds. Default 3600 (60 min) covers Tier 2 "
                "Rust builds. Pass 0 to disable timeout."
            ),
        ),
    ] = 3600,
    interval: Annotated[
        int,
        typer.Option("--interval", "-i", help="Initial poll interval in seconds"),
    ] = 30,
    repo: Annotated[
        str | None,
        typer.Option(
            "--repo",
            "-R",
            help=(
                "Target repo as owner/name (e.g. hyperi-io/dfe-loader). "
                "Defaults to the cwd's git remote -- set this when watching "
                "a run in a different repo than your cwd."
            ),
        ),
    ] = None,
    pr: Annotated[
        int | None,
        typer.Option(
            "--pr",
            help=(
                "Pin to this pull request's head commit -- the anchor for a "
                "run that fired on pull_request rather than on HEAD."
            ),
        ),
    ] = None,
    branch: BranchOpt = None,
    commit: CommitOpt = None,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Watch a GitHub Actions run to completion.

    With no run ID, watches the run built from the commit at HEAD, pinned
    to the workflow this project declares in ci.yml. Name another with
    --workflow; an ambiguous choice is refused rather than guessed.

    --pr, --branch and --commit reach a run that is not on the current
    branch head. Where nothing resolves, the refusal lists the runs
    GitHub does hold rather than reporting "no runs found".
    """
    from hyperi_ci.watch import watch_run

    rc = watch_run(
        run_id=run_id,
        workflow=workflow,
        branch=branch,
        commit=commit,
        pr=pr,
        timeout=timeout,
        interval=interval,
        repo=repo,
        project_dir=Path(project_dir) if project_dir else None,
    )
    raise typer.Exit(rc)


@app.command()
def rerun(
    run_id: RunIdArg = None,
    workflow: Annotated[
        str | None,
        typer.Option(
            "--workflow",
            "-w",
            help=(
                "Workflow name to pin on when resolving HEAD's run. "
                "Ignored when a run ID is given."
            ),
        ),
    ] = None,
    all_jobs: Annotated[
        bool,
        typer.Option("--all", help="Re-run every job, not just the failed ones"),
    ] = False,
    repo: RepoOpt = None,
    pr: PrOpt = None,
    branch: BranchOpt = None,
    commit: CommitOpt = None,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Re-run a GitHub Actions run, failed jobs only by default.

    For genuine infra incidents -- a GitHub outage, a registry 5xx. A flaky
    test this project owns is a race to fix, not a run to repeat.

    --pr, --branch and --commit reach a run that is not on the current
    branch head.
    """
    from hyperi_ci.rerun import rerun_run

    rc = rerun_run(
        run_id=run_id,
        workflow=workflow,
        branch=branch,
        commit=commit,
        pr=pr,
        repo=repo,
        project_dir=Path(project_dir) if project_dir else None,
        failed_only=not all_jobs,
    )
    raise typer.Exit(rc)


@app.command()
def logs(
    run_id: RunIdArg = None,
    workflow: WorkflowOpt = None,
    job: Annotated[
        str | None,
        typer.Option("--job", "-j", help="Filter by job name (substring)"),
    ] = None,
    step: Annotated[
        str | None,
        typer.Option("--step", "-s", help="Filter by step name (substring)"),
    ] = None,
    grep: Annotated[
        str | None,
        typer.Option("--grep", "-g", help="Filter lines by pattern"),
    ] = None,
    tail: Annotated[
        int | None,
        typer.Option("--tail", help="Show last N lines"),
    ] = None,
    failed: Annotated[
        bool,
        typer.Option("--failed", help="Show only failed job logs"),
    ] = False,
    repo: RepoOpt = None,
    pr: PrOpt = None,
    branch: BranchOpt = None,
    commit: CommitOpt = None,
    project_dir: ProjectDirOpt = None,
) -> None:
    """Fetch and filter GitHub Actions run logs.

    With no run ID, reads the run built from the commit at HEAD, pinned
    to the workflow this project declares in ci.yml. Name another with
    --workflow; an ambiguous choice is refused rather than guessed.
    --failed always names the run it read, so an empty result cannot
    pass for a green build.

    --pr, --branch and --commit reach a run that is not on the current
    branch head; --repo reads one in another repo.
    """
    from hyperi_ci.logs import fetch_logs

    rc = fetch_logs(
        run_id=run_id,
        workflow=workflow,
        branch=branch,
        commit=commit,
        pr=pr,
        repo=repo,
        project_dir=Path(project_dir) if project_dir else None,
        job_filter=job,
        step_filter=step,
        grep_pattern=grep,
        tail_lines=tail,
        failed_only=failed,
    )
    raise typer.Exit(rc)


def _install_each(
    names: list[str],
    category: str,
    project_dir: Path | None,
    dry_run: bool,
    all_mode: bool,
) -> None:
    """Install (or, under --dry-run, list) each name, stopping on the first failure."""
    from hyperi_ci.native_deps import install_native_deps as _install
    from hyperi_ci.native_deps import print_needed

    if not dry_run:
        # The installs' retry counts and time limits come from the loaded config.
        load_config(reload=True, project_dir=project_dir, report_removed=False)
    for name in names:
        if dry_run:
            print_needed(
                name, project_dir=project_dir, category=category, all_mode=all_mode
            )
            continue
        rc = _install(
            name, project_dir=project_dir, category=category, all_mode=all_mode
        )
        if rc != 0:
            raise typer.Exit(rc)


@app.command(name="install-native-deps")
def install_native_deps(
    language: Annotated[
        str,
        typer.Argument(
            help="Language (rust, typescript, golang, python). "
            "Defaults to 'all' = every language.",
        ),
    ] = "all",
    project_dir: ProjectDirOpt = None,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run", "-n", help="Show what would be installed without installing"
        ),
    ] = False,
    all_mode: Annotated[
        bool,
        typer.Option(
            "--all",
            help="Install every entry unconditionally (bypass manifest matching). "
            "Use for runner image bake; stay default for CI-time conditional install.",
        ),
    ] = False,
) -> None:
    """Detect and install native system dependencies for a language.

    Examples:
        hyperi-ci install-native-deps --all        # bake every language
        hyperi-ci install-native-deps rust --all   # bake only Rust
        hyperi-ci install-native-deps              # CI-time: conditional
        hyperi-ci install-native-deps rust         # CI-time: Rust if triggered

    """
    from hyperi_ci.native_deps import _NATIVE_DEPS_DIR

    # `all` fans out to every language YAML in config/native-deps/.
    if language == "all":
        languages = sorted(f.stem for f in _NATIVE_DEPS_DIR.glob("*.yaml"))
    else:
        languages = [language]

    dir_path = Path(project_dir) if project_dir else None
    _install_each(languages, "native-deps", dir_path, dry_run, all_mode)


@app.command(name="install-toolchains")
def install_toolchains(
    family: Annotated[
        str,
        typer.Argument(
            help="Toolchain family (llvm, gcc). Defaults to 'all' = every family.",
        ),
    ] = "all",
    project_dir: ProjectDirOpt = None,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run", "-n", help="Show what would be installed without installing"
        ),
    ] = False,
    all_mode: Annotated[
        bool,
        typer.Option(
            "--all",
            help="Install every entry unconditionally (bypass manifest matching). "
            "Used for runner image bake. Default is conditional install.",
        ),
    ] = False,
) -> None:
    """Install the apt toolchain families: the default LLVM major.

    By default fans out across every family in `config/toolchains/` and
    matches project manifests to decide what to install. Pass `--all` on
    a runner image bake to install every entry of every family regardless
    of manifest. LLVM is always versions.yaml `llvm`, never the designated
    major.

    Examples:
        hyperi-ci install-toolchains --all        # bake everything
        hyperi-ci install-toolchains llvm --all   # bake only LLVM
        hyperi-ci install-toolchains              # CI-time: conditional
        hyperi-ci install-toolchains llvm         # CI-time: LLVM if triggered

    """
    from hyperi_ci.native_deps import _TOOLCHAINS_DIR

    # `all` fans out to every toolchain YAML in config/toolchains/.
    if family == "all":
        families = sorted(f.stem for f in _TOOLCHAINS_DIR.glob("*.yaml"))
    else:
        families = [family]

    dir_path = Path(project_dir) if project_dir else None
    _install_each(families, "toolchains", dir_path, dry_run, all_mode)


@app.command(name="install-all")
def install_all_cmd(
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run", "-n", help="Show what would be installed without installing"
        ),
    ] = False,
    skip_toolchains: Annotated[
        bool,
        typer.Option(
            "--skip-toolchains",
            help="Skip the language toolchain bootstrap (rustup, Go, Node) and "
            "install only the apt-sourced deps.",
        ),
    ] = False,
) -> None:
    """Install everything hyperi-ci might need, for a runner image bake.

    Every toolchain family and every language's native deps, unconditionally --
    no manifest matching, because an image is built without a project in front
    of it. This is the ONE command a runner image Dockerfile calls.

    A pre-baked tool that differs from what hyperi-ci would install gets
    skipped as already-present (silently overriding the pinned version) or
    reinstalled over the top. Baking by this command keeps the image and the
    CI-time install path the same code.

    Entries marked `bake: false` are excluded and stay install-on-demand, for a
    toolset whose packages declare `Conflicts` across versions, where baking
    one version would lock out a job needing another.

    Covers three things, in order: the language toolchains from
    `config/bootstrap.yaml` (rustup, Go, Node), the apt families from
    `config/toolchains/`, then every language's `config/native-deps/`. The
    toolchain LLVM is always versions.yaml `llvm`. The native-deps entries
    follow the designated major, so HYPERCI_LLVM_VERSION or a `.hyperi-ci.yaml`
    in the working directory moves the bolt, lld and clang they install.

    Examples:
        hyperi-ci install-all                   # bake everything
        hyperi-ci install-all --dry-run         # show the plan
        hyperi-ci install-all --skip-toolchains # apt deps only

    """
    from hyperi_ci.bootstrap import install_toolchain_bootstrap, print_bootstrap_plan
    from hyperi_ci.native_deps import _NATIVE_DEPS_DIR, _TOOLCHAINS_DIR, print_needed
    from hyperi_ci.native_deps import install_native_deps as _install

    plan: list[tuple[str, str]] = [
        ("toolchains", f.stem) for f in sorted(_TOOLCHAINS_DIR.glob("*.yaml"))
    ]
    plan += [("native-deps", f.stem) for f in sorted(_NATIVE_DEPS_DIR.glob("*.yaml"))]

    if not plan:
        typer.echo("install-all found no toolchain or native-deps config", err=True)
        raise typer.Exit(1)

    if not dry_run:
        # The installs' retry counts and time limits come from the loaded config.
        load_config(reload=True, report_removed=False)

    # Language toolchains first: the apt families below include the BOLT and
    # lld a Rust build links with.
    if not skip_toolchains:
        typer.echo("install-all: language toolchains", err=True)
        if dry_run:
            print_bootstrap_plan()
        else:
            rc = install_toolchain_bootstrap()
            if rc != 0:
                typer.echo(f"install-all failed on toolchains (exit {rc})", err=True)
                raise typer.Exit(rc)

    for category, name in plan:
        typer.echo(f"install-all: {category}/{name}", err=True)
        if dry_run:
            print_needed(name, category=category, all_mode=True)
            continue
        rc = _install(name, category=category, all_mode=True)
        if rc != 0:
            typer.echo(f"install-all failed on {category}/{name} (exit {rc})", err=True)
            raise typer.Exit(rc)


@app.command(name="install-deps")
def install_deps_cmd(
    language: Annotated[
        str,
        typer.Argument(help="Language (e.g. typescript)"),
    ],
    project_dir: ProjectDirOpt = None,
) -> None:
    """Install project dependencies for a language."""
    from hyperi_ci.install_deps import install_deps

    dir_path = Path(project_dir) if project_dir else None
    rc = install_deps(language, project_dir=dir_path)
    raise typer.Exit(rc)


@app.command(name="check-commit")
def check_commit_cmd(
    message_file: Annotated[
        str | None,
        typer.Argument(help="Path to commit message file (reads stdin if omitted)"),
    ] = None,
    list_types: Annotated[
        bool,
        typer.Option("--list", help="List all accepted commit types"),
    ] = False,
) -> None:
    """Validate a commit message against conventional commit rules.

    Used by the .githooks/commit-msg hook. Reads a file or stdin.
    """
    from hyperi_ci.quality.commit_validation import (
        format_rejection,
        format_type_list,
        validate_message,
    )

    if list_types:
        typer.echo(format_type_list())
        raise typer.Exit(0)

    if message_file:
        try:
            msg = Path(message_file).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            typer.echo(
                f"Cannot read the commit message file {message_file!r} ({exc}). "
                "Pass a file, or pipe the message on stdin.",
                err=True,
            )
            raise typer.Exit(1) from exc
        msg = msg.strip()
    elif not sys.stdin.isatty():
        msg = sys.stdin.read().strip()
    else:
        typer.echo(
            "No commit message provided. Pass a file or pipe via stdin.", err=True
        )
        raise typer.Exit(1)

    result = validate_message(msg)
    if result.valid:
        raise typer.Exit(0)

    typer.echo(format_rejection(result, msg), err=True)
    raise typer.Exit(1)


@app.command(name="check-commits")
def check_commits_cmd() -> None:
    """Validate the conventional-commit messages in the CI push/PR range.

    Landing-gate counterpart to `check-commit` (single message, local
    commit-msg hook). Resolves the range from the CI event - push
    before..after (what lands on main) or PR base..HEAD - validates each
    commit, and is FATAL on push but ADVISORY on pull_request (branch
    commits may be squashed away). CI-only; a no-op locally. Driven by the
    `commit-check` workflow job rather than the run-checks-gated quality
    job, so a merge to main is validated even when not release-worthy.
    """
    from hyperi_ci.quality import blocked_words, deprecated_files
    from hyperi_ci.quality.commit_validation import run

    # commit-check fires on every push/PR, unlike the run-checks-gated quality
    # job, so the deprecated-file nudge and the blocked-words gate run here.
    deprecated_files.scan()
    rc = run()
    raise typer.Exit(max(rc, blocked_words.run(load_config())))


@app.command(name="gate-check")
def gate_check_cmd() -> None:
    """Fail when the checks the gate required did not actually run.

    The terminal job of every language workflow. GitHub counts a SKIPPED
    required check as satisfied, so branch protection naming `ci / Quality` is
    satisfied by Quality not running. This job always runs, so the context it
    publishes cannot be satisfied by a skip (issue #177).

    Reads the plan job's gate and the results of the jobs it governs from the
    environment, because only the workflow knows what the runner decided.
    CI-only; a no-op locally.
    """
    from hyperi_ci.common import error, info, is_ci, success
    from hyperi_ci.gate_result import evaluate

    if not is_ci():
        info("gate-check is a CI-only job -- nothing to decide locally.")
        return

    def _results(*names: str) -> dict[str, str]:
        found = {n: os.environ.get(f"HYPERCI_GATE_{n.upper()}", "") for n in names}
        return {name: result for name, result in found.items() if result}

    verdict = evaluate(
        run_checks=os.environ.get("HYPERCI_GATE_RUN_CHECKS", "") == "true",
        run_build=os.environ.get("HYPERCI_GATE_RUN_BUILD", "") == "true",
        plan=os.environ.get("HYPERCI_GATE_PLAN", ""),
        checks=_results("quality", "test", "kani"),
        build=_results("build", "build_os"),
        branch_push=os.environ.get("GITHUB_EVENT_NAME") == "push"
        and os.environ.get("GITHUB_REF", "") != "refs/heads/main",
    )
    if verdict.ok:
        success(verdict.reason)
        return
    error(verdict.reason)
    print(f"::error title=hyperi-ci gate::{verdict.reason}")
    raise typer.Exit(1)


def _release_impl(
    tag: str | None,
    list_tags: bool,
    dry_run: bool,
    bump: str | None = None,
    version: str | None = None,
) -> None:
    """Shared implementation for the ``release`` command and its ``publish`` alias."""
    from hyperi_ci.common import explicit_version
    from hyperi_ci.release import (
        dispatch_from_head,
        dispatch_publish,
        list_unpublished,
    )

    if list_tags:
        rc = list_unpublished()
        raise typer.Exit(rc)

    # --version (issue #37) rides the `bump` channel the CI already threads, so
    # consumers need no new workflow input. It excludes both a TAG and --bump.
    if version is not None:
        if tag or bump:
            typer.echo(
                "--version is mutually exclusive with a TAG and --bump.",
                err=True,
            )
            raise typer.Exit(1)
        normalised = explicit_version(version)
        if normalised is None:
            typer.echo(
                f"Invalid --version '{version}' -- expected an explicit X.Y.Z.",
                err=True,
            )
            raise typer.Exit(1)
        bump = normalised

    if tag and bump:
        typer.echo(
            "Pass either a TAG (re-publish an existing tag) or --bump "
            "(release the current HEAD) -- not both.",
            err=True,
        )
        raise typer.Exit(1)

    if tag:
        # Idempotent retry of a partial publish.
        rc = dispatch_publish(tag, dry_run=dry_run)
        raise typer.Exit(rc)

    # No tag: release/retry HEAD (issue #35). `bump` is auto (semantic-release
    # picks from commits), patch|minor (forced), or an explicit X.Y.Z.
    rc = dispatch_from_head(bump=bump or "auto", dry_run=dry_run)
    raise typer.Exit(rc)


@app.command()
def release(
    tag: ReleaseTagArg = None,
    bump: Annotated[
        str | None,
        typer.Option(
            "--bump",
            help="Release the current HEAD with a forced bump: patch | minor "
            "(no release-worthy commit needed).",
        ),
    ] = None,
    version: Annotated[
        str | None,
        typer.Option(
            "--version",
            help="Release the current HEAD at an exact X.Y.Z version. Tags HEAD "
            "directly -- use to step past a taken/orphaned tag (issue #37).",
        ),
    ] = None,
    list_tags: ListTagsOpt = False,
    dry_run: DispatchDryRunOpt = False,
) -> None:
    """Release or retry a release -- the CI creates the tag (issue #35).

    The primary path is ``hyperi-ci push --release`` (version-first single run,
    gated by the ``Release: true`` trailer). This command releases or retries
    without an artificial ``fix:`` commit:

    - ``hyperi-ci release`` -- release the current ``main`` HEAD. Dispatches a
      from-head run; the CI resolves the version (semantic-release), tags HEAD,
      and publishes. Also finishes a release that died before the tag was cut.
    - ``hyperi-ci release --bump patch|minor`` -- force a release of HEAD even
      with no release-worthy commit since the last tag.
    - ``hyperi-ci release --version X.Y.Z`` -- release HEAD at an exact version.
      Tags HEAD directly, skipping a taken/orphaned tag the auto tagger would
      otherwise collide with (issue #37).
    - ``hyperi-ci release <tag>`` -- re-dispatch an existing tag (idempotent
      retry of a partial release; fills in registries that were missed).

    The CLI only triggers the workflow; the runner does the tagging and
    publishing, so it works under branch protection and from the Actions UI too.
    """
    _release_impl(
        tag=tag, list_tags=list_tags, dry_run=dry_run, bump=bump, version=version
    )


@app.command()
def publish(
    tag: ReleaseTagArg = None,
    bump: Annotated[
        str | None,
        typer.Option("--bump", help="Forced bump: patch | minor."),
    ] = None,
    version: Annotated[
        str | None,
        typer.Option("--version", help="Release HEAD at an exact X.Y.Z version."),
    ] = None,
    list_tags: ListTagsOpt = False,
    dry_run: DispatchDryRunOpt = False,
) -> None:
    """Run ``release`` under its deprecated name, with every option included."""
    from hyperi_ci.common import warn
    from hyperi_ci.vocabulary import REVERSAL_NOTE

    warn(f"`hyperi-ci publish` is deprecated; use `hyperi-ci release`. {REVERSAL_NOTE}")
    _release_impl(
        tag=tag, list_tags=list_tags, dry_run=dry_run, bump=bump, version=version
    )


@app.command()
def promote(
    tag: Annotated[
        str,
        typer.Argument(help="The release candidate to ship, e.g. v2.2.3-rc.2"),
    ],
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", "-n", help="Show the tag and dispatch only"),
    ] = False,
) -> None:
    """Ship a release candidate as its GA version.

    Tags the candidate's commit ``vX.Y.Z`` and dispatches that tag's release.
    The run rebuilds the commit as a GA, with PGO and BOLT where the project
    builds them, and marks the GitHub Release latest unless a newer GA holds
    it. For a repo that sets ``release.candidates``.
    """
    from hyperi_ci.release.dispatch import promote as promote_candidate

    raise typer.Exit(promote_candidate(tag, dry_run=dry_run))


@app.command(name="tag-head", hidden=True)
def tag_head_cmd(
    bump: Annotated[
        str,
        typer.Option("--bump", help="patch | minor"),
    ],
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", "-n", help="Show what would be tagged"),
    ] = False,
) -> None:
    """CI-internal: create the next tag at HEAD for a forced bump (issue #35).

    Run by the from-head dispatch path in `_release-tail.yml` when
    `bump` is patch/minor. Not a routine command -- operators use
    `hyperi-ci release` instead.
    """
    from hyperi_ci.push import tag_head

    raise typer.Exit(tag_head(bump=bump, dry_run=dry_run))


@app.command()
def update(
    target_version: TargetVersionArg = None,
    pre: PreOpt = False,
) -> None:
    """Update hyperi-ci to its channel's release (or a specific version).

    Which release "latest" means is the channel's decision: `live` (the
    default) takes the newest release on PyPI, `stable` takes the newest one
    that has soaked for 7 days. See `hyperi-ci autoupdate`.
    """
    from hyperi_ci.upgrade import run_upgrade

    rc = run_upgrade(version=target_version, pre=pre)
    raise typer.Exit(rc)


@app.command(hidden=True)
def upgrade(
    target_version: TargetVersionArg = None,
    pre: PreOpt = False,
) -> None:
    """Update hyperi-ci -- the deprecated spelling of `update`.

    The verb is `update` across the toolchain (`hyperi-ai update`). This
    spelling keeps working because it is in docs and CI images; removal is a
    4.0 change.
    """
    from hyperi_ci.common import warn

    warn("`hyperi-ci upgrade` is deprecated -- use `hyperi-ci update`.")
    update(target_version=target_version, pre=pre)


@app.command()
def autoupdate(
    action: Annotated[
        str,
        typer.Argument(
            # No square brackets: rich reads them as markup and eats the text.
            help="status (default) | enable | disable | channel live|stable "
            "| freeze | unfreeze",
        ),
    ] = "status",
    value: Annotated[
        str | None,
        typer.Argument(help="Target channel, for `channel`"),
    ] = None,
) -> None:
    """Show or change how hyperi-ci updates itself.

    Same channels as hyperi-ai, so one mental model covers both:

      live    the newest release on PyPI, adopted as soon as it exists (default)
      stable  the newest release aged past the 7-day cooldown

    hyperi-ci is a PyPI package, so neither channel follows unreleased commits
    the way hyperi-ai's clone does. `freeze` is an orthogonal kill-switch: no
    auto-update on any channel until `unfreeze`, and hyperi-ai's freeze counts
    here too. `disable` stops auto-update while leaving the channel set;
    `HYPERCI_AUTO_UPDATE=false` (what the CI images set) still works and wins.

    State lives in ~/.config/hyperi-ci/channel.json. With none of its own,
    hyperi-ci inherits hyperi-ai's channel choice -- `status` names the source.
    """
    from hyperi_ci import channel as _channel
    from hyperi_ci.upgrade import autoupdate_status

    if action == "status":
        typer.echo(json.dumps(autoupdate_status(), indent=2))
        return

    if action == "channel":
        if value is None:
            name, source = _channel.resolve_channel()
            typer.echo(f"hyperi-ci autoupdate: channel is '{name}' (from {source})")
            return
        try:
            _channel.write_channel(value)
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(1) from exc
        # write_channel normalises hyperi-ai's retired "edge" and "nightly" to "live".
        typer.echo(f"hyperi-ci autoupdate: channel set to '{_channel.read_channel()}'")
        return

    if action in ("enable", "disable"):
        _channel.write_enabled(action == "enable")
        typer.echo(f"hyperi-ci autoupdate: {action}d")
        if os.environ.get("HYPERCI_AUTO_UPDATE", "").lower() in ("true", "false"):
            typer.echo(
                "note: HYPERCI_AUTO_UPDATE is set in this environment and "
                "overrides the stored flag"
            )
        return

    if action == "freeze":
        _channel.freeze()
        typer.echo(
            "hyperi-ci autoupdate: FROZEN (no updates on any channel). "
            "Clear with `hyperi-ci autoupdate unfreeze`."
        )
        return

    if action == "unfreeze":
        _channel.unfreeze()
        typer.echo("hyperi-ci autoupdate: unfrozen")
        if _channel.is_frozen():
            typer.echo(
                "note: still frozen by hyperi-ai -- clear that with "
                "`hyperi-ai autoupdate unfreeze`"
            )
        return

    typer.echo(f"Unknown action: {action}", err=True)
    typer.echo(
        "Valid: status, enable, disable, channel [live|stable], freeze, unfreeze",
        err=True,
    )
    raise typer.Exit(1)


def main() -> int:
    """CLI entry point."""
    # Log lines with arbitrary bytes (gh output, container builds) must not
    # raise UnicodeEncodeError.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")

    # Consumers run an unpinned `uvx hyperi-ci`, so the log is the only record
    # of which version ran.
    from hyperi_ci.common import error, info, is_ci

    if is_ci():
        info(f"hyperi-ci {__version__}")

    # Not in the Typer callback: --version's eager callback exits before it (#163).
    from hyperi_ci.staleness import warn_if_stale

    warn_if_stale()

    try:
        app()
    except ConfigError as exc:
        for line in str(exc).splitlines():
            error(line)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
