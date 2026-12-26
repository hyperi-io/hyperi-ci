# Contributing

This repository follows the [HyperI contributing guide](https://github.com/hyperi-io/.github/blob/main/.github/CONTRIBUTING.md).

## Run the checks locally before you push

HyperI projects gate every push through CI (lint, format, tests, secret scan,
dependency audit, build). Run the SAME checks locally first so your change lands
green instead of bouncing:

```bash
hyperi-ci check
```

`hyperi-ci` is the HyperI CI CLI (public on PyPI). If you do not have it, install
it once with `uv tool install --python ">=3.15" hyperi-ci`, or run it ad hoc with `uvx --python ">=3.15" hyperi-ci check`. It needs Python 3.15 or later, and without `--python` a host on 3.14 silently installs the last release that ran there. Run it before every push and before opening a pull request.

### What a local green does and does not promise

It runs the same quality and test code CI runs, through the same dispatcher, so
a local green predicts those jobs. It does NOT predict the whole run. These have
no local equivalent and only ever run on a runner:

- the `plan` job and its version prediction
- `commit-check` against what actually lands on `main`
- the `Gate` job
- the container build and the publish tail
- CodeQL

Two more differences worth knowing, because they bite in opposite directions:

- **A missing tool warn-skips locally and FAILS in CI.** A blocking tool you do
  not have installed is an environment gap on your machine and a coverage gap on
  a runner. The check ends by naming what it could not run, so read that line.
- **`check --strict` is stricter than CI.** It promotes `warn` to `blocking`, and
  no workflow sets it. Passing `--strict` locally is a harder gate than the one
  your PR will face.

## For coding agents

An agent working in this repo or any `ci-test-*` fixture is bound by the
following. These are not preferences.

**Fix what you find in a fixture.** The `hyperi-io/ci-test-*` repos are the E2E
validation fleet, listed in `config/fixtures.yaml`, which is the SSoT --
`scripts/check-fixture-fleet.py` holds it to the org. When you touch a fixture
and find a real problem (a CVE, a drifted workflow, stale deps, format drift),
fix it as part of your work. No permission round-trip.

**Never repair a deliberate failure.** Anything under a fixture's
`.ci-negative/` directory, and any `expect-fail/*` branch, is a PLANTED failure.
`scripts/negative-cases.py` asserts CI fails there at a declared stage for a
declared reason, so repairing it breaks the test. They carry DO-NOT-FIX headers;
believe them. A case is a `<case>.patch` plus a `<case>.yaml` contract -
[docs/testing/NEGATIVE-CASES.md](docs/testing/negative-cases.md) has the shape,
and why the runner opens a PR instead of pushing a branch. Move a fixture's
source and a patch can stop applying, which plants nothing at all -- run
`uv run scripts/negative-cases.py --check-patches` after, and fix a stale one
by moving the patch CONTEXT, never the defect.

**Route fixture git through the wrapper.** `python3 scripts/fixture-git.py <repo>
<git-args...>`. A bare `git -C <fixture>` prompts for approval on every call and
stalls an unattended run. Scope is the safety: the wrapper only touches a repo
whose directory name starts `ci-test-`, and refuses `-C` / `--git-dir` /
`--work-tree`.

**The repo name is the authority, never the directory name.** Several local
checkouts have drifted from their upstream names. `git remote get-url origin`
settles it, and `gh --repo` takes nothing else.

**A green test suite does not prove a workflow change.** Rehearse it on a real
fixture, and pass `HYPERCI_INSTALL_OVERRIDE` when the change is in the CLI --
without it the rehearsal runs the PUBLISHED CLI against your branch's workflow
and tests the wrong half. `docs/lessons.md` has the cases.

**The rehearsal is REQUIRED, not advisory.** A PR touching
`.github/workflows/**` or `.github/actions/**` reaches every consumer through
`@main` the moment it merges, so the `Fixture rehearsal` job holds it to a real
run on a real fixture:

```bash
uv run scripts/rehearse-branch.py --branch <your-branch> --repo hyperi-io/<fixture>
```

- The rehearsal writes a RECORD into the fixture's rehearsal PR naming the
  hyperi-ci COMMIT it ran. Push another commit and the gate goes red again.
- Which fixtures it wants comes from `config/fixtures.yaml`, and the job names
  them. CI verifies; you run, because starting a rehearsal needs a GitHub App
  with `workflows: write` that hypersec-ci-bot is not.
- It refuses while a `Fleet sweep` run or a hyperi-infra `arc-runner-images` run is unfinished, or while another rehearsal holds the fixture.
- A change under `.github/actions/**` stays red, because the workflows call composites at `@main` and no rehearsal runs it. A human decides.

**The fleet sweep runs everything against main.** `Fleet sweep` dispatches all
nine fixtures on a merge touching the consumer surface, and weekly, then runs
the planted failures (`uv run scripts/negative-cases.py`). Ran nothing, could
not reach a repo, or a planted failure that went green is a FAILURE, not a pass.
By hand: `uv run scripts/sweep-fleet.py --only <fixture>`.
The sweep waits for a fixture carrying a `rehearse/*` branch, and reads one still held at its deadline as inconclusive.
A run still going at the 50-minute deadline is read for another 50 minutes under a freshly minted App token (`--pending-file`, then `--collect`), because the first token lives 60. One still going after that is INCONCLUSIVE (exit 2), not FLEET RED, though exit 2 still turns the job red.

**A fixture switching a hyperi-ci feature off declares it.** Add a `masks:`
entry to `config/fixtures.yaml` naming the feature, the reason, and the ISSUE
that removes it. The sweep prints them, so a gap stays visible.
