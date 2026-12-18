# Reusable-workflow pinning - gate-only (issue #31)

Renovate SHA-pins **third-party** actions ([deps-pinning.md](deps-pinning.md)).
hyperi-ci's **own** reusable workflows reference their siblings + composites at
`@main`, on purpose. This is the decision record for why, what breaks if you
get it wrong, and the gate that makes `@main` safe.

**Status:** Accepted, 2026-05-29, supersedes the "atomic frozen graph
(A-decouple)" proposal.

## The problem

The language reusable workflows (`rust-ci.yml`, `python-ci.yml`, ...) call their
sibling composites + `_release-tail.yml` at `@main`. A consumer SHA-pins the
*caller* (via Renovate), but those internals resolve **live from `main`** at run
time. So a breaking interface change on `main` **retroactively breaks every
pinned consumer** at startup - 0 jobs, no logs. It bit scalo-py once. The
pin is skin-deep: the *cost* of pinning without the *benefit*.

```mermaid
flowchart LR
    accTitle: L4 Detail -- Pinned caller, floating internals
    accDescr: A consumer pins rust-ci.yml to a SHA, but rust-ci.yml calls the release tail and the composites at main. An interface change on main then fails every pinned consumer's workflow graph at once, with no jobs and no logs.
    subgraph C["Consumer repo"]
        CP["ci.yml<br/>rust-ci.yml@<b>sha</b> (pinned)"]
    end
    subgraph M["hyperi-ci @main (live)"]
        RC["rust-ci.yml"]
        SR["_release-tail.yml@main"]
        CMP["composites@main"]
    end
    CP -->|"pinned to a SHA"| RC
    RC -->|"@main — floats"| SR
    RC -->|"@main — floats"| CMP
    SR -.->|"interface regresses on main"| BREAK["graph fails to compile<br/>0 jobs, no logs<br/>(all pinned consumers, at once)"]
    class BREAK error
    class C,M group
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
    classDef error fill:#FBE3D6,stroke:#C2410C,stroke-width:1px,color:#4A1A05
    classDef group fill:none,stroke:#64748B,stroke-width:1px,stroke-dasharray:2 4
```

*Figure 1. L4 Detail -- Pinned caller, floating internals.* Up: [L2 Services -- hyperi-ci](../README.md).

Same root cause as the old tag-orphaning bug: **coupling correctness to a
mutable git ref** (there, "tags reachable from HEAD"; here, "`@main` siblings").

## The trilemma - pick two

You can have any **two** of: keep semantic-release, a frozen (tamper-proof)
graph, a seamless dev loop.

```mermaid
flowchart TB
    accTitle: L4 Detail -- Pinning options
    accDescr: Three goals: keep semantic-release, a frozen workflow graph and a seamless dev loop. Gate-only, the choice, keeps semantic-release and the dev loop. A v2 major tag keeps semantic-release and mostly freezes the graph. A-decouple freezes the graph and keeps the dev loop but needs a bespoke checker.
    KSR["keep<br/>semantic-release"]
    FG["frozen<br/>graph"]
    SDL["seamless<br/>dev loop"]
    GO["<b>Gate-only</b> ✓ chosen<br/>keep-SR + dev-loop"]
    V2["@v2 major tag<br/>keep-SR + ~frozen"]
    AD["A-decouple<br/>frozen + dev-loop<br/>(✗ bespoke oracle)"]
    KSR --- GO --- SDL
    KSR --- V2 --- FG
    FG --- AD --- SDL
    class GO core
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
    classDef core fill:#DCEBF7,stroke:#0072B2,stroke-width:2px,color:#0B2A3F
```

*Figure 2. L4 Detail -- Pinning options.* Up: L4 Detail -- Pinned caller, floating internals.

| Option | keep semantic-release | frozen graph | seamless dev loop | cost |
|---|---|---|---|---|
| **Gate-only** yes | yes | no | yes | none beyond a source-side gate (+ branch protection when it matters) |
| `@v2` major tag | yes | ~ band | no | composite edits **inert on `main` until `v2` advances** |
| Freeze-on-main | yes | yes | no | re-adds committed-back `@semantic-release/git` (orphaning) + inert edits |
| A-decouple | no **bespoke oracle** | yes | yes | bespoke oracle + tagger + freezer replacing semantic-release's version+tag |

A-decouple is the only option giving a frozen graph *and* a seamless dev loop -
but only by replacing a battle-tested tool with custom code.

## Decision

**Gate-only.** Keep `@main` internals and semantic-release; prevent the breakage
**at source** with a static interface backward-compat gate
(`scripts/check-workflow-interfaces.py`) in hyperi-ci's own Quality job.

## Why

- **KISS. Over-engineered CI kills small teams - repeatedly.** A-decouple meant
  replacing semantic-release (proven) with bespoke release machinery - a custom
  version oracle + off-main `commit-tree` tagger + freezer - that we'd maintain
  and debug forever. A proven tool that's "good enough" wins.
- **The acute pain is already fixed at source.** The gate fails our CI when a
  sibling interface regresses -> the break never ships. A frozen graph is not
  needed to *stop the breakage* - only to make the pin tamper-proof.
- **First-party context.** Consumers are hyperi-io's own repos; hyperi-ci is our
  own tool. The "frozen auditable graph" / tamper-resistance benefit matters far
  more for **third-party** deps (which Renovate SHA-pins) than for our **own**
  internals - those are defended by org access control + the gate, not by pinning.
- **Reversible.** If tamper-resistance ever becomes a hard requirement, `@v2`
  adds a compatible-band frozen graph with a one-line tag-move - still no custom
  oracle.

## The gate

`scripts/check-workflow-interfaces.py`, run in the Quality job (with
`fetch-depth: 0`), diffs each reusable-workflow + composite interface in the
working tree against the **last release tag** and fails on a backward-incompatible
delta:

```mermaid
flowchart LR
    accTitle: L4 Detail -- Interface gate
    accDescr: The gate diffs each workflow and composite interface in the working tree against the last release tag. A removed input, output or secret, a new required input, an optional input made required, or a removed pipeline file fails CI. An additive change or a listed retirement passes.
    T["git describe --tags<br/>(last release)"] --> CMP{"diff each<br/>interface"}
    WT["working tree<br/>workflows + composites"] --> CMP
    CMP -->|"removed input/output/secret"| FAIL
    CMP -->|"new required input (no default)"| FAIL
    CMP -->|"optional → required"| FAIL
    CMP -->|"removed pipeline file (@main ref would 404)"| FAIL
    CMP -->|"additive only (new optional, relaxed)"| PASS["✓ pass"]
    CMP -->|"removal listed in<br/>config/retired-interfaces.yaml"| PASS
    FAIL["✗ fail CI — break never reaches a consumer"]
    class FAIL error
    class CMP decision
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
    classDef decision fill:#FCF1D6,stroke:#9A6700,stroke-width:1px,color:#3D2A00
    classDef error fill:#FBE3D6,stroke:#C2410C,stroke-width:1px,color:#4A1A05
```

*Figure 3. L4 Detail -- Interface gate.* Up: L4 Detail -- Pinning options.

Additive changes (new optional input, relaxed required) pass. Tested in
`tests/unit/test_workflow_interfaces.py`. To make a deliberate major break, cut
it knowingly - the gate forces the choice to be explicit.

### Retiring an interface nothing consumes

The gate compares one interface against the other, so it cannot tell a break
from a cleanup: every removal reads as a regression, and an input, secret or
output nothing consumes would need a major bump to delete. That is the whole
cost of comparing only the two interfaces, and it is why dead declarations
accumulate.

`config/retired-interfaces.yaml` clears one removal per entry, keyed by file,
kind and name. Each carries a `reason` and a `checked` date recording how it was
established that nothing consumes it - the gate refuses an entry missing either,
because an assertion with no evidence is a bypass rather than a retirement. It
prints every entry it honours, so a retirement is visible in the log.

Earning an entry means reading each caller's DEFAULT BRANCH. Removing a declared
secret is a real break for a caller that passes one: GitHub rejects the workflow
with "Invalid input, `<name>` is not defined in the referenced workflow" rather
than ignoring it. A caller using `secrets: inherit` bypasses declaration
entirely and is unaffected either way.

Prune an entry once a release has shipped without the interface. The gate
baselines against the last release tag, so the entry stops clearing anything at
that point and reports itself `prunable` - a warning, not a failure.

## Precondition - branch protection (deferred, by decision)

Gate-only is **source-side**: consumers consume `main` live, so the gate must
*block* a regression from reaching `main`. That needs `main` protected so a bad
commit can't land directly. **This is not multi-reviewer co-approval** - for a
small team that's friction without payoff. The minimal config is:

| Setting | Value | Why |
|---|---|---|
| Require a pull request before merging | on | blocks direct `git push` to `main` (the only way the gate can gate) |
| Required approvals | **0** | you self-merge - no second human needed |
| Require status checks -> **Quality** | on | merge button disabled until the interface gate is green |

**Current policy (decided 2026-05-29): OFF.** For a 1-2 person team iterating in
bursts, the gate already *alarms* - any interface regression turns Quality red on
`main` within ~2 min and we fix-forward before a consumer happens to run. The
*barrier* (branch protection) only earns its keep when **more people push to
hyperi-ci**, or **consumers start running unattended / on a schedule we're not
watching**. Flip it on (PR-only + Quality-required + 0 approvals) at that point.
The one cost of turning it on: `hyperi-ci push --release` direct-to-main becomes
push-branch -> open PR -> self-merge.

## The caller floats `@main` too (not just the internals)

Originally the consumer *caller* was SHA-pinned (by Renovate) while the
internals floated `@main` - the worst of both: a pinned caller that still broke
when `main` regressed, **and** consumers frozen off CI fixes (it stuck
scalo-py on v2.6.1, dfe-receiver on v2.6.4). Since the gate already makes
`@main` safe, the caller is now `@main` too: `init` scaffolds
`<lang>-ci.yml@main`, and the org Renovate preset **carves the hyperi-ci caller
out of digest pinning** so it is never re-pinned (see
[deps-pinning.md](deps-pinning.md)). A deliberate `@vN`/`@sha` pin is still
allowed - the carve-out only stops Renovate *imposing* one.

### The credential axis (issue #126)

The sections above are about a bad `main` BREAKING a consumer. The sharper
version is that it also runs WITH that consumer's credentials: every consumer
calls `<lang>-ci.yml@main` with contents, packages, issues and pull-requests
write and passes the org secrets the job needs, so anything landing here runs
with all of that on their next push. **Decision: keep `@main`** -
`standards/universal/ci.md` names this workflow as the explicit exception to
digest pinning, pinning re-creates the frozen-off-CI-fixes problem above, and
the moving-major alternative (#32) was deferred on 2026-05-29.

What actually guards `main` is the `profile-general-oss-integrity` ruleset, and
it carries exactly two rules: `deletion` and `non_fast_forward`. The org's PR
profile keys on the `ci: hyperi-ci` custom property and this repo declares
`ci: custom`, so it never applied here. The trade is therefore not "float
`@main`, and a merge is the gate" - it is "float `@main`, and a direct push to
`main` reaches every consumer's credentials", on the same trigger as above.

## What we consciously accept

- Consumers run hyperi-ci's **latest** `main` (caller and internals both float);
  a bad `main` affects all at once - mitigated by the gate + the `ci-test-*`
  fixtures + fast fix-forward. This is the deliberate trade for always-latest CI.
- The gate catches **structural/interface** breaks, not behavioural; there is no
  tamper-proof audit graph for the orchestration.
- A direct push to `main` here inherits every consumer's write scopes and org
  secrets, and nothing currently blocks such a push (see the credential axis
  above).

## Consequences

- **Removed:** the A-decouple oracle + freezer + their CLI commands + tests
  (`src/hyperi_ci/release/`, `next-version`, `freeze-internals`) - never reached
  PyPI, so no consumer impact.
- **Kept:** semantic-release as the oracle + tagger, `@main` internals, the
  seamless dev loop, and the gate (hardened with the removed-file check).
- **Retained, unrelated:** `@semantic-release/github` - hyperi-ci now creates GH
  Releases again (its deletion had been a migration bug, not part of this
  decision).
