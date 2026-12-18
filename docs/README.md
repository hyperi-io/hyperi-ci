# hyperi-ci docs

One CLI (`hyperi-ci`) plus a thin set of GitHub Actions reusable workflows.
Consumers add a tiny `ci.yml` that calls `<lang>-ci.yml@main`; everything
language-aware - quality, test, build, publish - runs in the CLI, identically
on a laptop and in CI. The workflows do GitHub-side orchestration only:
predict-and-gate, container build, tag, publish.

This is the index. Read [architecture.md](architecture.md) for how the two
sides fit, [flow.md](flow.md) for how a push becomes a release, and
[migration/ONBOARDING.md](migration/onboarding.md) to move a repo onto it.

---

## The deal

| Add this to a repo | And you get | Without |
|---|---|---|
| `ci.yml` calling `<lang>-ci.yml@main` (+ `secrets: inherit`) | plan-and-gate, quality, test, multi-arch build, container, tag, publish | Writing any pipeline YAML beyond a few lines |
| `.hyperi-ci.yaml` | language detection, release routing, build tiers, container mode | A bespoke CI config schema per repo |
| nothing else | semantic-release tagging, version stamping, SHA-pinned deps, fork safety, ARC/free runner choice | Wiring semantic-release, Renovate, runner labels yourself |
| `hyperi-ci check` locally | the same quality+test path CI runs - ~95% confidence pre-push | "works locally, fails in CI" |

The CLI owns the work and the workflows are runner glue around it. That keeps the
cost of moving CI from GitHub Actions to Buildkite, one day, bounded to the glue.

---

## 10,000-foot view

```mermaid
flowchart TB
    accTitle: L2 Services -- hyperi-ci
    accDescr: A consumer's ci.yml calls a hyperi-ci language workflow. Its plan job gates quality, test and build, which hand to the release tail, and every job runs the hyperi-ci CLI, which dispatches to the language handlers and their tools.
    subgraph Consumer["Consumer repo"]
        CI["ci.yml (tiny)<br/>uses: hyperi-ci/lang-ci.yml@main"]
    end

    subgraph HCI["hyperi-ci repo - GitHub Actions side"]
        L["lang-ci.yml<br/>(rust / python / ts / go)"]
        P["job: plan<br/>predict-version"]
        Q["job: quality"]
        T["job: test"]
        B["job: build (matrix)"]
        RT["_release-tail.yml<br/>container, tag, publish"]
        COMP["composites:<br/>predict-version, setup-runtime, setup-semantic-release<br/>setup-osv-scanner, setup-go-tools, setup-rust-tools, setup-nextest<br/>release-branch-guard"]
    end

    subgraph CLI["hyperi-ci CLI - the work"]
        D["detect, config, dispatch"]
        H["languages/lang/{quality,test,build,release}.py"]
        Tools["ruff/pytest, cargo, eslint/vitest, go"]
    end

    CI -.callable workflow.-> L
    L --> P --> Q & T & B --> RT
    P -.uses.-> COMP
    RT -.uses.-> COMP
    Q & T & B & RT --> D --> H --> Tools

    class P core
    class Consumer,HCI,CLI group
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
    classDef core fill:#DCEBF7,stroke:#0072B2,stroke-width:2px,color:#0B2A3F
    classDef group fill:none,stroke:#64748B,stroke-width:1px,stroke-dasharray:2 4
```

*Figure 1. L2 Services -- hyperi-ci.* Up: top of hyperi-ci.

---

## Where to read what

### Start here

- [agents.md](agents.md) - binding on coding agents and hand-written patches
  alike: what to read before editing, the conventions no linter enforces, what
  counts as evidence. Pairs with CONTRIBUTING.md's "For coding agents", which
  owns the `ci-test-*` fixture rules
- [architecture.md](architecture.md) - the two sides (workflows + CLI) and the
  two-level workflow model; the job contract, composite-sharing rule and
  container build are split into their own pages, linked from here
- [ci-job-contract.md](ci-job-contract.md) - the job list, the gate outputs
  `plan` computes, what runs for which trigger, branch-mode, a merge queue,
  and arm64 parity
- [container-builds.md](container-builds.md) - the release-tail's container
  job: Dockerfile-only builds, build-arg placeholders, when a container failure
  blocks the release
- [linux-packages.md](linux-packages.md) - `linux-repo.yml`: signed apt, dnf
  and apk repositories on R2, keys from OpenBao, client setup
- [workflow-composites.md](workflow-composites.md) - what's shared vs
  duplicated across languages, and why our own workflow refs stay `@main`
- [test-tiers.md](test-tiers.md) - the core and full test tiers, `--tier`, and
  the per-run notice of what was left out; the Test job's token and timeout inputs
- [flow.md](flow.md) - push/dispatch -> gate -> version -> build -> tag -> publish,
  one semantic-release computation driving every stage
- [releasing.md](releasing.md) - `hyperi-ci release` to release or retry HEAD
  on demand, which ref a dispatch releases from, and the dispatch rules
- [versioning.md](versioning.md) - the git tag is the only truth; VERSION and
  CHANGELOG are outputs; how a tag-less repo gets its first version
- [versioning-commit-back.md](versioning-commit-back.md) - how VERSION gets
  committed back after a release, why not `@semantic-release/git`, and the
  other stamped files
- [versioning-and-the-suite.md](versioning-and-the-suite.md) - per-repo versions
  vs DFE stack versions, and which ladder owns `rc`
- [prereleases.md](prereleases.md) - cut `1.2.0-beta.1` off a branch, stable
  sequence untouched; tier and version identity as separate knobs
- [description.md](description.md) - the one-line description every registry
  duplicates, resolved from the manifest; `[workspace.package]` for a workspace
- [labels.md](labels.md) - the org issue label manifest, `issues.areas`, and `hyperi-ci labels --check`
- [migration/ONBOARDING.md](migration/onboarding.md) - put a repo on hyperi-ci
- [self-update.md](self-update.md) - how the CLI keeps itself current: the
  `live` / `stable` channels, freeze, and the gates that hold an update back

### Quality gate

- [quality-gate.md](quality-gate.md) - mode resolution (blocking/warn/disabled), relaxing a security gate, missing/mispinned tools locally vs CI
- [quality-gate-tools.md](quality-gate-tools.md) - the per-tool reference: what each tool scans, its config knobs, Container + k8s + IaC linting, the advisory checks
- [dependency-licences.md](dependency-licences.md) - the dependency-licence gate: policy table, modes, answering an ask, the citable output
- [quality-gate-doc-linting.md](quality-gate-doc-linting.md) - the six `lint-docs` checks, gate semantics, adoption impact
- [quality-gate-overrides.md](quality-gate-overrides.md) - `--strict`, `HYPERCI_QUALITY_SKIP`, and `quality.ignore`

### Dependencies & supply chain

- [dependencies/DEPS-PINNING.md](dependencies/deps-pinning.md) - Renovate SHA-pins Actions; `/deps` script + `src/hyperi_ci/config/versions.yaml` pin tools and runtimes; 7-day cooldown; the hard rules
- [dependencies/WORKFLOW-PINNING.md](dependencies/workflow-pinning.md) - why our
  own reusable workflows stay `@main`, the interface gate that makes that safe,
  and the decision record for issue #31 (the trilemma + what we accept)
- [dependencies/vendored-files.md](dependencies/vendored-files.md) - `hyperi-ci vendor sync` / `check`: files mirrored one way from another repo at a pinned ref, the lock, and the Renovate regex for the pin

### Languages

- [languages/RUST.md](languages/rust.md) - what channel-gated optimisation buys (jemalloc + LTO, PGO, BOLT), the build-channel matrix, Tier 1, the Build job's time limit
- [languages/rust-bench.md](languages/rust-bench.md) - instruction counts, the `bench:` block, and running the ABBA before/after bench table
- [languages/rust-bench-reads.md](languages/rust-bench-reads.md) - what a bench read must meet: fingerprints, comparable and sink arms, read ticks, cold arms and the setup proof
- [languages/rust-bench-verdicts.md](languages/rust-bench-verdicts.md) - bench verdicts, the baseline and its lockfiles, run provenance, rechecks near the build floor
- [languages/rust-tier2.md](languages/rust-tier2.md) - the Tier 2 (PGO + BOLT) `.hyperi-ci.yaml` opt-in, workload script contract, skip-optimize, opt-out
- [languages/rust-llvm.md](languages/rust-llvm.md) - how the LLVM major for linking and BOLT is chosen, installed and pinned, and how to move to a new one
- [languages/rust-static-libs.md](languages/rust-static-libs.md) - static librdkafka, OpenSSL, zstd and zlib: the build, the pkg-config link interface, the pins and the release tag
- [languages/rust-python-bindings.md](languages/rust-python-bindings.md) - maturin (PyO3) bindings in a Rust repo: detection, binding tests, manylinux/musllinux/macOS/Windows wheels, the opt-in PyPI upload
- [languages/RUST-RELEASE-VERIFICATION.md](languages/rust-release-verification.md) - the Tier 2 dispatch timeline, binary and log markers, release cost
- [languages/RUST-TROUBLESHOOTING.md](languages/rust-troubleshooting.md) - symptom-to-fix tables, canary lessons
- [languages/RUST-LOCAL-DEV.md](languages/rust-local-dev.md) - per-project target dirs, sccache, mold, parallelism
- [languages/PYTHON.md](languages/python.md) - uv, wheel/sdist, PyPI
  publish, the eager-import and sdist-exclude gotchas
- [languages/TYPESCRIPT.md](languages/typescript.md) - npm/yarn/pnpm detection,
  Corepack, `install-deps`
- [languages/GO.md](languages/go.md) - go vet/test/build, go-proxy + GH-release
  binaries

### Runtime & build environment

- [runtime/RUNNERS.md](runtime/runners.md) - the runner path by visibility, the runner map, scale-set names,
  runner tiers, the NFS sccache/ccache cache, split-runner multi-arch, no
  cross-compilation
- [runtime/lockdown.md](runtime/lockdown.md) - `hyperi-ci lockdown`: every public caller private together while hyperi-ci is private, and back
- [runtime/RUNNER-IMAGE.md](runtime/runner-image.md) - the dep-install SSOT (`install-toolchains` / `install-native-deps`), the YAML schema, `bake: false`
- [runtime/ARC-OPERATIONS.md](runtime/arc-operations.md) - rebuild the image, redeploy the scale sets, roll a change to the fleet
- [runtime/BUILD-TIMES.md](runtime/build-times.md) - CI times and memory peaks per DFE repo, free vs paid runners
- [runtime/MEMORY-WATCH.md](runtime/memory-watch.md) - a Rust Test job GitHub lost with no log: log memory every 30s and stop on a held memory stall
- [runtime/PGO-BOLT.md](runtime/pgo-bolt.md) - how to write a PGO workload script
- [runtime/TESTENV.md](runtime/testenv.md) - Redpanda / ClickHouse compose
  patterns for integration tests inside the 4 GB CI deck

### Testing a change before it ships

- [testing/FIXTURE-GIT.md](testing/fixture-git.md) - the fixture fleet and
  `scripts/rehearse-branch.py`, the canary: it runs a branch's workflows and
  CLI against a fixture through a draft PR, which always runs checks
- [testing/NEGATIVE-CASES.md](testing/negative-cases.md) - the planted failures
  under a fixture's `.ci-negative/`, and the runner that refuses the ones that
  go green

### Migration & history

- The JFrog registry migration record lives in hyperi-infra docs/JFROG.md.
  JFrog was decommissioned on 2026-11-02, so no artifact repo is left there.
- [migration/CODEBERG.md](migration/codeberg.md) and
  [migration/CODEBERG-SECRETS-AND-CI.md](migration/codeberg-secrets-and-ci.md) -
  Codeberg + Buildkite portability notes (aspirational)
- [lessons.md](lessons.md) - the war stories: every gotcha that cost a
  re-dispatch, by language and subsystem

### Workflow artefacts (not user docs)

- `superpowers/` - in-flight design specs and execution plans
  (gitignored; never published, so it is absent from a fresh checkout)

---

## Project facts

| | |
|---|---|
| Package | [hyperi-ci](https://pypi.org/project/hyperi-ci/) on PyPI |
| Runtime dependency | [scalo](https://pypi.org/project/scalo/), so a broken scalo breaks CI for every repo |
| Languages | Rust, Python, TypeScript, Go |
| Self-hosting | hyperi-ci runs its own CI through its own reusable workflow |
| Used by | dfe-engine, dfe-receiver, dfe-loader, dfe-archiver, dfe-fetcher, scalo-rs, scalo-py, the dfe-transform-* canaries |
