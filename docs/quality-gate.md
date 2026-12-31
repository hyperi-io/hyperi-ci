<!--
# Project:   HyperI CI

# File:      docs/quality-gate.md

# Purpose:   Reference for the quality stage - tools, modes, --strict, skip hatch

#

# License:   BUSL-1.1 - HYPERI PTY LIMITED

# Copyright: (c) 2026 HYPERI PTY LIMITED
-->

# Quality gate

The quality stage runs a fixed set of tools and decides, per tool, whether a
finding is fatal. Two cross-language scanners (gitleaks, semgrep) run once at
the dispatch level; the rest run in the per-language handler. Each tool's
**effective mode** is resolved from config, an optional strict upgrade, and a
force-skip escape hatch, in that precedence.

Same code runs locally (`hyperi-ci check`) and in CI (`hyperi-ci run quality`).
The gates differ only in how a missing tool is handled (below).

A local check also runs one at a time per host, and on Linux with a user systemd it runs in a scope capped at the host's free memory less 2 GiB. A rustc that outgrows the cap swaps or is killed inside the check instead of the host OOM killer picking from the editor and other sessions. `HYPERCI_MEMORY_SCOPE=off` runs it without the scope.

A check that `hyperi-ai remote run` admits on a shared host gets a grant in `HYPERI_BUDGET_MEM_MB` and `HYPERI_BUDGET_CPUS`. With both set to positive integers it takes no lock and no scope, and it sizes cargo jobs and test workers to the grant, or to free memory where that is less. Admission accounts for each job's memory, so several checks share the host at once.

## Effective mode - how a tool's fate is decided

Bottom line: **skip beats strict beats configured mode.** A force-skip disables
the tool; otherwise strict upgrades a `warn` tool to `blocking`; otherwise the
configured mode stands.

```mermaid
flowchart LR
    accTitle: L4 Detail -- Tool mode resolution
    accDescr: A tool listed in HYPERCI_QUALITY_SKIP is disabled with a CI warning. Otherwise its configured mode applies. A security tool turned below its shipped default with no reason fails the stage, and any other downgrade warns. Under --strict a warn mode becomes blocking.
    sk{"In the skip<br/>variable?"} -->|yes| d["Disabled,<br/>warned"]
    sk -->|no| sec{"Security gate<br/>off, no reason?"}
    sec -->|yes| f["Stage fails"]
    sec -->|no| st{"--strict and<br/>warn mode?"}
    st -->|yes| b["Blocking"]
    st -->|no| k["Mode kept"]
    class sk,sec,st decision
    class f error
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
    classDef decision fill:#FCF1D6,stroke:#9A6700,stroke-width:1px,color:#3D2A00
    classDef error fill:#FBE3D6,stroke:#C2410C,stroke-width:1px,color:#4A1A05
```

*Figure 1. L4 Detail -- Tool mode resolution.* Up: [L3 Components -- CI run](flow.md).

Resolution lives in `src/hyperi_ci/languages/quality_common.py`
(`resolve_tool_mode`, `note_gate_downgrade`,
`apply_strict`, `is_skipped`) and is shared by the per-language handlers and
the dispatch-level gitleaks / semgrep modules, so the precedence is identical
everywhere.

## Modes

| Mode | Finding behaviour |
|---|---|
| `blocking` | A finding fails the stage (non-zero exit) |
| `warn` | A finding prints but does not fail |
| `disabled` | The tool does not run |

A tool may also fail the stage with **zero findings** when it cannot do its job, because a `blocking` scanner that is not scanning is not a pass. That covers gitleaks with a rule-less or canary-blinded config (below). The mode still governs severity, so `warn` downgrades it to a warning.

`quality.rust.clippy_examples` lints example targets (`cargo clippy --examples`) with the relaxations tests get. It ships `warn`, never runs above `clippy`'s mode, and is skipped when no package has an example.

`quality.rust.clippy_beta: warn` runs clippy a second time on beta Rust, to show the next stable's lints before they fail a pull request. It ships `disabled` and never fails the stage. It runs only on a scheduled run whose Quality job is on a free GitHub runner (a public repo on a plain label such as `ubuntu-24.04`), and any other run logs why it was skipped. The repo's own `ci.yml` needs a `schedule:` trigger.

A `bench:` gungraun package that the workspace's `default-members` leaves out gets its own clippy pass on Linux (`cargo clippy --all-targets -p <package>`), with the source's features and the relaxations tests get. A bare cargo command never reaches it otherwise.

`quality.rust.cargo_lock` runs `cargo metadata --locked` for every tracked `Cargo.lock`, nested ones included, before anything else in the stage, because one of the repo's `local_gates` that runs cargo would rewrite one. CI builds without `--locked`, so a lock left stale by a version bump stays green there and breaks anyone who builds with `--locked`, such as `cargo install` or `maturin build --locked`. It ships `blocking`. Fix a finding by running `cargo metadata` beside the lock and committing the rewritten file. A lock kept as test data goes in `quality.exclude_paths`. A lock cargo can't resolve, such as one with a private git dependency the job can't read, fails the check in CI and is listed as not run elsewhere. To release an old tag whose lock is stale, set `HYPERCI_QUALITY_SKIP=cargo_lock` for that run. A dependency bump in a crate that a nested workspace uses, such as `fuzz/`, needs that lock refreshed too.

`quality.rust.rustdoc` runs `cargo doc --no-deps --lib --all-features` with the intra-doc link and codeblock lints at warn. It ships `warn`, and `blocking` fails the stage on any doc warning or a failed `cargo doc`. A link to an item behind a feature that is off shows only in a single-feature build, which this check does not run.

`quality.rust.semver_checks` is the exception. A release compares each library crate it publishes, proc macros included. When cargo-semver-checks reaches no verdict (exit 101, typically a failed rustdoc build), the release fails in CI even at `warn`, because the public API was never compared. Locally it warns. A `100` break still follows the mode. To release without the check, set `semver_checks: {mode: disabled, reason: "..."}`. It is not a security gate, so the reason is not enforced, but it prints on every run.

`hyperi-ci check --strict` runs the same check for each library crate a repo publishes, so a break shows before the merge. It compares the tree with the crate's newest stable version on crates.io. It reports only a change that can break a consumer's build, so a new deprecation passes. An accepted entry (below) covers a break when its version is newer than every stable version the project has published. No CI Quality job runs it, because it builds the docs of both versions.

A `100` break the owner has reviewed is accepted for one release by a `quality.ignore` entry with `tool: cargo-semver-checks` and the release version as its `id`. That release logs `accepted for <version>: <reason>` and passes in either mode, and the next release reports a break again.

Set per project in `.hyperi-ci.yaml` under `quality.<lang>.<tool>` (or
`quality.<tool>` for the cross-language `gitleaks` / `semgrep`); defaults live in
`src/hyperi_ci/config/defaults.yaml`.

## Relaxing a security gate

A repo may turn any gate down. A SECURITY gate turned down must say what it is waiting on, and the stage fails without it. The failure names the key and prints the YAML to paste:

```yaml
quality:
  python:
    pip_audit:
      mode: warn
      reason: "diskcache CVE-2025-69872 has no upstream fix; mitigated by pod isolation"
```

The security set is `blocked_words`, `gitleaks`, `semgrep`, `ruff_security`, `pip_audit`,
`audit`, `deny`, `osv_scanner`, `gosec`, `govulncheck`
(`SECURITY_TOOLS` in `quality_common.py`). Every
other tool - `vulture`, `ty`, `eslint`, `fmt`, `clippy`, `ruff` - keeps the bare
`tool: warn` string and only warns.

**"Turned down" is measured against that tool's own shipped default**, not
against `blocking`. semgrep, osv-scanner and ruff_security ship `warn`, so a
repo writing `semgrep: warn` is agreeing with us and owes
no justification; `semgrep: disabled` is below the default and does.

| shipped | configured | security tool | outcome |
|---|---|---|---|
| blocking | warn / disabled | yes | reason REQUIRED, stage fails without one |
| warn | disabled | yes | reason REQUIRED, stage fails without one |
| warn | warn | yes | nothing - it matches the default |
| disabled | anything | yes | nothing is below `disabled` |
| any | anything weaker | no | the existing warning, never a failure |

Where a reason IS given it prints beside the downgrade warning on every run, so
six months later the decision can be re-checked rather than re-litigated. A YAML
comment does not count: hyperi-ci cannot read it into the log.

Two things this does not touch. `--strict` still upgrades `warn` to `blocking`,
and the requirement is evaluated on the CONFIGURED mode, so a local
`check --strict` reports the same config defect CI will rather than hiding it.
`HYPERCI_QUALITY_SKIP` still needs no reason - it exists for a CI that is
already broken.

The same rule has governed `quality.rust.feature_matrix`'s opt-out since it
shipped. Issue #250 closed the gap where dead-code coverage was held to a higher
standard than CVE scanning.

### Turning the whole stage off

`quality.enabled: false` drops every gate at once, security gates included, so it owes a reason too. It sits beside the switch, as it does for `feature_matrix`:

```yaml
quality:
  enabled: false
  reason: "security gates run in the org-level pipeline for this mirror"
```

Without one, the stage fails and names the security gates the repo loses: gitleaks, semgrep and its language's own. In CI that is the same `::error::` a single relaxed gate raises. A stated reason prints on every run.

`quality.reason` is safe to add before your runner reads it. Older versions ignore the key.

## The rest of the gate: tools, doc-linting and overrides

[quality-gate-tools.md](quality-gate-tools.md) has the per-tool table (gitleaks, semgrep, charset, hadolint, the language handlers). It also has the config knobs: `quality.exclude_paths`, the ruff keys, the Rust feature matrix, and the gitleaks config and its canary. The Container, k8s and IaC linting paths and the two advisory hygiene nudges are there too.

lint-iac runs inside the stage under one umbrella mode, `quality.iac`, which ships `warn`. A repo whose IaC is clean promotes it to `blocking` ([quality-gate-tools.md](quality-gate-tools.md#where-lint-iac-runs)). It is not a security gate, so turning it down owes no reason.

[quality-gate-doc-linting.md](quality-gate-doc-linting.md) covers `hyperi-ci lint-docs <dir>` and the same six checks inside the quality stage (doc-paths, lychee, mermaid-parse, diagram-check, markdownlint, docs-touched). It has gate semantics, how findings surface, config, coverage caveats and adoption impact.

`--strict`, `HYPERCI_QUALITY_SKIP` and `quality.ignore` are in [quality-gate-overrides.md](quality-gate-overrides.md).

## Missing tool - local vs CI

A tool that is not installed and has no `uv`/`uvx` fallback:

- **In CI** (`CI` env set): a `blocking` tool FAILS - every tool must be
  present, and a silent skip would mask a coverage gap.
- **Locally**: it warn-skips and carries on, and `hyperi-ci check` ends by naming
  every check it could not run.

On Linux x86_64 and arm64, a missing release binary (gitleaks, actionlint, hadolint, lychee, the k8s linters, tofu) is fetched at its pin into the hyperi-ci cache, locally as in CI. macOS and Windows use the install line in the message.

This matches the gitleaks stage's existing behaviour (`is_ci()` in
`src/hyperi_ci/common.py`).

A missing tool gets a message that says what to do. A single registry (`src/hyperi_ci/tools.py`) renders a Rust-style notice naming what hyperi-ci needs the tool for, the exact install command(s) and the docs URL. Its `missing_tool_notice()` / `find_tool()` serve gh and the binary upload in `release/binaries.py`. They also serve the scanners under `quality/`: gitleaks, semgrep, osv-scanner, hadolint, the k8s and IaC linters, the doc checks and the alint advisory ([quality-gate-tools.md](quality-gate-tools.md)).

## Installed tool - pinned vs PATH

A tool on PATH at a version other than `versions.yaml` gives a local result CI would not.

- **semgrep and the Python tools** (ruff, ty, vulture, pip-audit) run the pin through `uvx` / `uv run --with` whenever `uv` is installed, whatever is on PATH. ruff and ty take the version `uv.lock` holds, where it holds one. Without `uv` the PATH copy runs, with a warning naming the pin.
- ty runs at the version the project's `uv.lock` locks, where it locks one.
- pip-audit audits the pins in `uv.lock` (`uv export`, then `uvx pip-audit -r`), so an advisory against its own dependencies cannot fail a project that does not use them. A repo with no `uv.lock` is audited as its `.venv` plus pip-audit's dependencies.
- **cargo-hack** is installed at the pin with `cargo install --locked --version`, and a different version is reinstalled over it.
- **cargo-audit, cargo-deny, osv-scanner, golangci-lint, gosec, govulncheck** are not installed locally. When the PATH copy's version is not the pin, the stage warns once per tool and names both. In CI the setup actions install and assert the pin, so the warning stays quiet there.

## See also

- [quality-gate-tools.md](quality-gate-tools.md) -- the per-tool reference, Container + k8s + IaC linting, and the advisory checks
- [quality-gate-doc-linting.md](quality-gate-doc-linting.md) -- the six `lint-docs` checks
- [quality-gate-overrides.md](quality-gate-overrides.md) -- `--strict`, `HYPERCI_QUALITY_SKIP`, `quality.ignore`
