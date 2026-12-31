# hyperi-ci architecture

> Start here, then [flow.md](flow.md) for the push -> release lifecycle.

## What it is

A single Python CLI (`hyperi-ci`) plus a thin set of GitHub Actions reusable workflows. It runs the same way on a laptop and in CI, for Rust, Python, TypeScript and Go. It replaced about 100 shell scripts, 50+ composite actions and a six-layer dispatch hierarchy.

Two sides, one job each:

- **CLI side** does the work - lint, test, build, publish - via `subprocess` to language tools. No bash logic; 70% of old-CI failures were bash syntax.
- **GitHub Actions side** does orchestration only - job ordering, matrix, caching, secrets, the predict-and-gate, container build, tag, publish.

```mermaid
flowchart TB
    accTitle: L2 Services -- hyperi-ci split
    accDescr: On the GitHub Actions side a consumer's ci.yml calls a reusable language workflow, which runs uvx hyperi-ci for each stage. In the CLI, cli.py hands to dispatch.py, which calls the language handlers and the shared helpers, and the handlers run the language tools.
    subgraph gha["GitHub Actions side"]
        direction LR
        ci["Consumer ci.yml"] -.->|calls| lang["Language workflow"]
        lang --> uvx["uvx hyperi-ci<br/>run a stage"]
    end
    subgraph cli["hyperi-ci CLI"]
        direction LR
        entry["cli.py"] --> dispatch["dispatch.py"]
        dispatch --> handlers["Language<br/>handlers"]
        dispatch --> helpers["Shared<br/>helpers"]
        handlers --> tools["Language tools"]
    end
    gha --> cli
    class gha,cli group
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
    classDef group fill:none,stroke:#64748B,stroke-width:1px,stroke-dasharray:2 4
```

*Figure 1. L2 Services -- hyperi-ci split.* Up: [L2 Services -- hyperi-ci](README.md).

Why the split:

- Workflow files stay tiny, with no logic in YAML.
- A new check is a Python change, tested locally before CI sees it.
- The same code path runs everywhere, so "works locally, fails in CI" mostly goes away.
- Moving off GitHub Actions (to Buildkite, say) means rewriting the glue and keeping the CLI.

## Workflow model - two levels, no deeper

```mermaid
flowchart LR
    accTitle: L3 Components -- Reusable workflow
    accDescr: A consumer's ci.yml calls rust-ci.yml or another language workflow. Its plan job gates quality and test on run-checks and the build matrix on run-build, and all three feed the release tail.
    cc["Consumer ci.yml"] -.->|calls| l["rust-ci.yml"]
    l --> p["Plan job"]
    p -.->|run-checks| q["Quality"]
    p -.->|run-checks| t["Test"]
    p -.->|run-build| b["Build matrix"]
    q --> rt["Release tail"]
    t --> rt
    b --> rt
    class p core
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
    classDef core fill:#DCEBF7,stroke:#0072B2,stroke-width:2px,color:#0B2A3F
```

*Figure 2. L3 Components -- Reusable workflow.* Up: L2 Services -- hyperi-ci split.

A repo with no language pipeline calls `iac-ci.yml@main` instead: one job running `hyperi-ci lint-iac .`, with no plan, build, release or secrets ([quality-gate-tools.md](quality-gate-tools.md#where-lint-iac-runs)).

Level 1 is the consumer's `ci.yml` calling `<lang>-ci.yml@main`. Level 2 is that language workflow calling the shared `_release-tail.yml` and the composites. There are no `_setup.yml` / `_ci.yml` orchestrator chains. Mature multi-language repos (astral-sh/uv, tokio-rs/tokio, vercel/turborepo) keep CI flat the same way: a plan job and gates.

## Workflow internals: job contract and composites

Each `<lang>-ci.yml` is a `workflow_call` reusable workflow with the same jobs, in the same order, gated on the same `plan` outputs. Only the internals of quality, test and build differ per language: tools, toolchain, cache keys. [ci-job-contract.md](ci-job-contract.md) has the full job list, the gate outputs and what runs for which trigger.

Language-agnostic logic that is identical across languages is a shared composite. Anything needing a per-language carve-out stays inline in that language's workflow. Our reusable workflows reference each other at `@main`, not a pinned SHA, and an interface backward-compat gate makes that safe. The rule and the gate: [workflow-composites.md](workflow-composites.md).

## CLI surface

```text
hyperi-ci run <stage>      setup | quality | test | build | release; test takes --tier core|full
hyperi-ci check [--quick|--full|--strict|--tier full]  pre-push: quality(+test)(+build); --strict fails on warn-tier findings; --tier full runs the ignored tests too
hyperi-ci push [--release]         commit + push, opt-in Release: true trailer
hyperi-ci release [<tag>]          release/retry HEAD, or re-release an existing tag
hyperi-ci stamp-version <v>        write VERSION + manifest (central)
hyperi-ci release-prepare <v> --out <dir> [--phase stamp|package|all]   stamp + run the release's repo code (semver checks, packing) with no credentials; `run release` with HYPERCI_RELEASE_PREPARED=<dir> then only uploads
hyperi-ci release-verify           fail before tagging when the prepared release names another version or language
hyperi-ci publish-charts           package and push committed Helm charts, and the release.helm.contract chart, to an OCI registry
hyperi-ci chart assemble --image <ref>   build a thin chart from release.helm.contract (opt-in; on a release, publish-charts runs it)
hyperi-ci vendor sync | check      mirror files from another repo at a pinned ref (opt-in `vendor:` block)
hyperi-ci deps [drift|gaps|show]   dependency surfaces, floor drift and Renovate gaps
hyperi-ci lint-docs | lint-iac     run the doc checks, or the chart/manifest/tofu/ansible/compose linters, on a directory
hyperi-ci init                     scaffold ci.yml, .hyperi-ci.yaml, Makefile, githooks
hyperi-ci detect | config          show detected language / merged config
hyperi-ci trigger | watch | rerun | logs   drive GitHub Actions from the terminal
hyperi-ci install-toolchains | install-native-deps | install-deps   runner/CI dep install
hyperi-ci update                   self-upgrade the installed tool
hyperi-ci autoupdate               channel (live|stable) / enable / freeze -- see self-update.md
```

### Dispatch

`hyperi-ci run quality` runs `detect.py` to identify the language, from file markers or `.hyperi-ci.yaml` / `HYPERI_CI_LANGUAGE`. `config.py` merges configuration. `dispatch.py` then imports `hyperi_ci.languages.<lang>.<stage>` and calls `run(config, extra_env) -> int`.

```text
src/hyperi_ci/languages/<lang>/{quality,test,build,release}.py
```

## Configuration cascade

Highest wins:

```mermaid
flowchart LR
    accTitle: L4 Detail -- Config cascade
    accDescr: Configuration resolves from CLI flags, then HYPERCI_ environment variables, then .hyperi-ci.yaml, then the shipped defaults.yaml, then values hard-coded in the CLI. The first that sets a key wins.
    A["CLI flags"] --> B["HYPERCI_* env"] --> C[".hyperi-ci.yaml"] --> D["src/hyperi_ci/config/defaults.yaml"] --> E["hardcoded"]
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
```

*Figure 3. L4 Detail -- Config cascade.* Up: L2 Services -- hyperi-ci split.

`load_config()` in `config.py` builds it from the bottom up: shipped defaults, then the project file, then `HYPERCI_*` variables. `__` separates the keys in a variable's name, so `HYPERCI_TEST__MIN_COVERAGE` sets `test.min_coverage`. A name with no `__` splits on every `_`, so `HYPERCI_QUALITY_PYTHON_RUFF` still sets `quality.python.ruff`. An empty variable counts as unset, and `'""'` sets an empty string. CLI flags such as `check --strict` work by exporting a `HYPERCI_*` variable.

A key `defaults.yaml` ships as a mapping takes only a mapping in the project file. Left empty (`release:`) it warns and the shipped mapping applies. Any other value (`release: false`) fails the load and names the fix, here `release: {enabled: false}`, because read past, every key below it would keep its shipped default.

The `limits:` section holds how long hyperi-ci waits and how often it retries: its own downloads, `apt-get update` and package downloads, the PGO workload setup and each semgrep rule. A repo can raise one, up to 10 times the shipped value, with for example `limits: {pgo_setup_seconds: 7200}`. The setup actions that run before hyperi-ci is installed keep their own fixed values.

`.hyperi-ci.yaml` is the per-project source of truth: language, build targets, release. Org-wide settings (GitHub org, GHCR, R2) are a separate file, `src/hyperi_ci/config/org.yaml`, read by `load_org_config()` and not part of the cascade.

Three config homes, each with one job:

| Home | Holds | Managed by |
|---|---|---|
| `src/hyperi_ci/config/*.yaml` (`org`, `defaults`, `versions`, `toolchains`, `native-deps`) | CI logic, routing, registry URLs, runner labels, pinned versions | PR + review; unit-tested |
| GitHub **Vars** | platform infra: the runner map `HYPERCI_RUNNERS` and a repo's `HYPERCI_RUNNERS_OVERRIDE` | `hyperi-ci runner sync` for the map, UI for an override |
| GitHub **Secrets** | credentials: `CARGO_REGISTRY_TOKEN`, `NPM_TOKEN`, `PYPI_TOKEN`, `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY`, `GH_APP_PRIVATE_KEY`, `CI_TOOLS_APP_PRIVATE_KEY`, `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN`, plus `HYPERCI_BLOCKED_WORDS` (a word list, not a credential) | UI, encrypted, scoped |

Rule: CI logic or routing goes in `config/`, platform infra in Vars, a credential in Secrets.

`GH_APP_PRIVATE_KEY` is the release bot, with write on every repo, so only the release tail holds it. Plan runs the repo's dependencies, so its image-mirror token comes from `CI_TOOLS_APP_PRIVATE_KEY` (`hyperi-ci-tools`, which needs actions write on hyperi-ci).

## Release routing and containers

Everything publishes to the OSS registry stack. The destination map, the channels and the Rust build tier are in [flow.md](flow.md) sections 5 and 6.

The release tail builds an image only from the repo's own Dockerfile, and a repo without one ships no container. It decides app-vs-library before Docker boots, and only the Container job logs in to Docker Hub. GHCR auth is the job's `GITHUB_TOKEN`.

A container failure blocks the release only where a container is the deliverable. Full detail, including the build-arg placeholders and why Tag & Release runs no repo code: [container-builds.md](container-builds.md).

## Runner selection (summary)

Every runner label comes from the JSON org variable `HYPERCI_RUNNERS`, by pool, platform and size. A private repo takes the `private` pool (ARC, then Namespace), and a public repo or a fork PR the `public` pool (GitHub's free runners). Only visibility picks the pool. A repo changes its own entries with `HYPERCI_RUNNERS_OVERRIDE`.

Multi-arch uses **native runners per arch** (the map's `linux-x64` and `linux-arm64` entries), and neither the Rust build nor a container image is built for another arch. Tiers and cache: [runtime/runners.md](runtime/runners.md). The dep-install source of truth: [runtime/runner-image.md](runtime/runner-image.md).

## Design principles and repo layout

1. No bash. All logic is Python, and `subprocess.run([...])` takes list args.
2. One version oracle. semantic-release dry-run in `plan` predicts the version every stage stamps. The real run tags HEAD, so the tag is always reachable.
3. uv for everything - venv, sync, lock, tool install, build.
4. Cross-platform - `pathlib`, `shutil.which`, `sys.platform`, on Linux (CI) and macOS (dev).
5. Self-hosting - hyperi-ci runs its own pipeline through its own workflow.
6. KISS - a maintained third-party tool that is good enough beats bespoke CI code. Over-engineered CI kills small teams, so we reject custom machinery (see #31).

```text
.github/
  workflows/   ci.yml (self-host), {python,rust,ts,go}-ci.yml, _release-tail.yml
  actions/     predict-version, setup-runtime, setup-semantic-release,
               setup-osv-scanner, setup-go-tools, setup-rust-tools,
               setup-nextest                                          (pinned tool installs)
               release-branch-guard                                   (stop a release whose branch moved)
               runner-record, runner-record-beat                      (test record that outlives a lost runner)
src/hyperi_ci/
  cli.py, dispatch.py, detect.py, config.py, common.py, stamp.py, init.py
  config/      defaults, org, versions, deprecated-files, toolchains/, native-deps/
  container/   stage, binary_stage, build, cgroup, detect, labels, registry
  release/     assemble, binaries, charts, dispatch
  languages/   python, rust, typescript, golang   (quality|test|build|release)
config/        fixtures, dynamic-config-keys, retired-interfaces   (repo-root, not shipped in the wheel)
scripts/       update-versions.py (/deps), check-workflow-interfaces.py (#31 gate), rehearse-branch.py, sweep-fleet.py, negative-cases.py, fixture-git.py
templates/     pgo-workload/, testenv/
docs/          this tree
VERSION, pyproject.toml, uv.lock
```
