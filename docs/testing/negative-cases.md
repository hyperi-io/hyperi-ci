# Negative cases - proving a gate BLOCKS, not just that it passes

A sweep over clean fixtures shows a gate passes on clean input. It cannot tell a
blocking gate from a warn-only one, or from a gate that never ran: all three are
the same green tick. `scripts/negative-cases.py` runs trees that DO carry the
defect and refuses the ones that go green.

## What a case is

Data on the fixture's `main`, under `.ci-negative/`, never a long-lived bad
branch. Two files per case:

| File | What it holds |
|---|---|
| `<case>.patch` | the diff that plants the failure, applied to `main` |
| `<case>.yaml` | `expect`, `stage`, `reason`, and the branch to use |

```yaml
case: hadolint-error
patch: hadolint-error.patch
branch: expect-fail/hadolint-error
expect: fail
stage: quality
reason: hadolint
```

| Key | Meaning |
|---|---|
| `case` | the case name; defaults to the file's stem |
| `patch` | the diff to apply, relative to `.ci-negative/` |
| `branch` | the ephemeral branch; defaults to `expect-fail/<case>`, and one outside `expect-fail/` is refused |
| `expect` | always `fail` -- a case that expects a pass is refused |
| `stage` | the job or step whose failure is the pass condition |
| `reason` | the tool that has to FAIL in that job's log: an error line naming it, not a could-not-run line |
| `advisory` | optional; an advisory id the failed log has to name, so the gate failed on the planted defect |
| `pending_release` | `true` while the gate is merged but not yet on PyPI |

The tool's name on its own proves nothing, because every tool prints it when it
passes, is disabled or is skipped. A contract's `rule` (hadolint's `DL3004`) is
not checked: the job log prints the finding's message and never its rule id.

`pending_release` must be a boolean. `"no"` is a truthy string, so a quoted
value is refused rather than coerced.

Keeping the defect as a patch means `main` stays clean, so Dependabot never
opens a PR against a deliberately vulnerable manifest.

`config/fixtures.yaml` marks the fixtures that carry cases with
`negative_cases: true`, and the runner reads that SSoT rather than a list of its
own. A fixture marked there with no readable contract is reported as a problem,
not skipped - otherwise the fleet reports a gate as proven by nothing.

## What the runner does

```mermaid
flowchart TB
    accTitle: L4 Detail -- Negative case run
    accDescr: The runner clones each fixture and checks the case's patch applies. It applies the patch on the expect-fail branch, opens a draft PR and waits for the pull_request run. The run passes when it failed at the declared stage for the declared reason, and is otherwise leaked, wrong-stage or wrong-reason. The PR is then closed.
    subgraph setup["Set up the case"]
        direction LR
        clone["Clone the<br/>fixture"] --> p{"Patch<br/>applies?"}
        p -->|no| s["stale-patch"]
        p -->|yes| c["Apply on<br/>expect-fail"]
        c --> d["Open a<br/>draft PR"]
    end
    subgraph judge["Judge the run"]
        direction LR
        e["Wait for<br/>the run"] --> f{"Failed as<br/>declared?"}
        f -->|yes| g["pass"]
        f -->|no| h["A RED<br/>outcome"]
    end
    setup --> judge
    class p,f decision
    class h,s error
    class setup,judge group
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
    classDef decision fill:#FCF1D6,stroke:#9A6700,stroke-width:1px,color:#3D2A00
    classDef error fill:#FBE3D6,stroke:#C2410C,stroke-width:1px,color:#4A1A05
    classDef group fill:none,stroke:#64748B,stroke-width:1px,stroke-dasharray:2 4
```

*Figure 1. L4 Detail -- Negative case run.* Up: [L2 Services -- hyperi-ci](../README.md).

`leaked`, `wrong-stage`, `wrong-reason` and `stale-patch` are all RED through `sweep-fleet.py`'s `sweep_verdict`, which is the one place a fleet verdict is decided. A case is INCONCLUSIVE when it could not be read, its run was cancelled, or it declared `pending_release`. Inconclusive is not a pass, because the verdict refuses anything that is not `pass`.

## A PULL REQUEST, not a push

hyperi-ci's plan job sets `run-checks=false` for a push to a non-main branch,
and skips the quality job for a non-bumping commit type. So a bare branch push
finishes green in seconds having run no gate, which the runner would read as a
leak. Measured on `ci-test-manifests`: the push run for `expect-fail/hadolint-error`
concluded SUCCESS while the pull_request run on the same commit failed at
Quality. The runner therefore opens a draft PR and reads that run, and commits
with a release-worthy `fix:` type.

A fixture job outside the reusable workflow is not gated that way. The
`lint-manifests` case fails on a push as well, but the runner still goes through
a PR so every case is read the same way.

## Matching the declared stage

GitHub reports a job's DISPLAY name, never its YAML key. So `stage` is matched by word against the failed job's name, then against the names of the steps that failed inside it. `quality` matches `ci / Quality`, and `lint-manifests` matches the failed step `Lint manifests, charts and IaC`. Only FAILED steps count - a job that died before reaching the gate did not run the gate.

## Where it runs

In the `Fleet sweep` workflow, not on every PR. The full fleet is nine fixtures, four of them on 16-cpu ARC runners, which costs too much per PR. The negative job runs even when the sweep itself is red, because a red sweep is when "do the gates still block" matters most.

A fixture carrying a `rehearse/*` branch is held by a rehearsal, whose install override reaches every run there. Its cases read unreachable without waiting, because the sweep job before this one already waited.

By hand:

```bash
uv run scripts/negative-cases.py --dry-run
uv run scripts/negative-cases.py --only ci-test-manifests
uv run scripts/negative-cases.py --case hadolint-error --keep
```

## Does the patch still apply

A patch whose context has moved applies to nothing. The case then plants no defect and proves no gate, while the catalogue still lists it as covering one. Without a check, only a weekly sweep notices, after a CI run.

```bash
uv run scripts/negative-cases.py --check-patches
```

`git apply --check` against each fixture's default branch, shallow-cloned.
Measured at 6.0 seconds for the whole catalogue, and it dispatches nothing. A
refused patch is `stale-patch`, which is RED.

The full run does the same check FIRST. A stale case is reported and held back from the push, so it never costs a pull request or the wait after one. The remaining cases still run.

Fix a stale case by moving the patch CONTEXT to match the new source. Never by
moving the planted defect -- that is the test.

## Testing a gate that has not shipped yet

A fixture takes its workflows from `@main` the moment they merge, but its CLI
from PyPI on release. A case for a CLI-side gate still in a branch therefore
fails for the wrong reason until the CLI is pinned:

```bash
uv run scripts/negative-cases.py --cli-branch fix/my-gate
```

That sets `HYPERCI_INSTALL_OVERRIDE` on each fixture for the run and restores the previous value afterwards. `ci-test-manifests` carries a permanent override pinning `@main`, and deleting it would change what the fixture runs. The sweep's own App has no `variables: write`, so `--cli-branch` is a developer command, the same split as `scripts/rehearse-branch.py`.

A fixture whose override already names a hyperi-ci branch belongs to a rehearsal, so it is left alone and its cases read unreachable. While the override is set, a `rehearse/negative-cases-<branch>` marker branch sits on the fixture, so the fleet sweep and the runner-image canary treat it as held. The marker is deleted after the override is restored, and kept if the restore fails.

The sweep cannot pin the CLI, so a case for a merged-but-unreleased gate declares it in the contract instead:

```yaml
pending_release: true
```

Its RED outcomes - `leaked`, `wrong-stage`, `wrong-reason` - then read
`pending-release`, which `sweep_verdict` treats as INCONCLUSIVE. It is not a
pass, so a run carrying one cannot go green. A pending case that PASSES keeps
its pass and says to drop the flag: the gate shipped. A stale patch stays red
either way - the patch has to apply whatever the CLI is running.

## Never repair one

Everything under `.ci-negative/`, and every `expect-fail/*` branch, is a
DELIBERATE failure with a DO-NOT-FIX header. Repairing one silently disarms the
gate it proves. [CONTRIBUTING.md](../../CONTRIBUTING.md#for-coding-agents) makes
that binding on coding agents.
