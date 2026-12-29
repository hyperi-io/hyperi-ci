# Rust bench verdicts

How a [bench table](rust-bench.md) row is judged, what the baseline keeps, and the recheck near the build floor. What a read must meet first is [rust-bench-reads.md](rust-bench-reads.md).

---

## Verdicts and the baseline

Each arm's `verdict` follows the standard on the judged deltas: `pass` when the max is under +2%, `rework` when the min is at or over +5%, `owner's call` when the min is from +2% up to +5%, `inconclusive` otherwise. A required arm whose observed `resettable` is false has no net row, so a whole-arm median at or over +1% adds the owner's disposition to its verdict. A `win` needs every delta below zero by more than the larger of the noise floor and the build floor. `--build-floor` builds `--before` twice more in two other paths, and `--reuse` reports their spread as each arm's `build_floor`. Without it a win reads `pass, win unproven`. A control arm (`control: true`, or the block's `control_arm`) that moves past its noise floor makes every verdict inconclusive. `gate` reads `ungated` when the noise floor or the build floor is over 1%, naming which: the arm stays in the table and needs the owner's call at each GA.

An arm's own floor is the spread of its AFTER reads, `100 x (max - min) / median`. `noise_floor` is the larger of that and the floor the BEFORE revision's TSV commits, which `before_noise_floor` shows. The gate, the split check, the control check and the win rule all read `noise_floor`. A row with no noise floor (or no net floor, on a net row) reads `inconclusive (noise floor missing)` or `inconclusive (net floor missing)`, never a floor of 0. An own floor over 1% against a committed one at or under 1% reads `inconclusive (noise floor ... owner's call)`, which needs the owner's disposition at the PR. `DIR/performance.tsv` keeps the AFTER side's own floor.

## Net rows and the whole arm

A [net row](rust-bench-reads.md#sink-arms)'s win or regression counts only when the whole arm's median moves the same way, past the larger of its noise and build floors. A win the whole arm doesn't confirm takes the whole arm's verdict, with "(net win not confirmed by the whole arm)" after it. An unconfirmed `rework` or `owner's call` keeps its verdict and goes to the owner.

## Build facts

A judged row whose sides were built differently names what differs, such as `win (rustc differs, owner's disposition)`:

- `rustc`: the `rustc -vV` output
- `RUSTFLAGS`: the variable, or the tree's `.cargo/config.toml` flags when it's unset
- `profile`: its name, opt-level, lto and codegen-units
- `features`: the source's resolved feature set, versions left out

## The baseline's lockfiles

A revision that commits no Cargo.lock gets one from `cargo generate-lockfile` before either side builds, so the BEFORE rebuilds for the floor resolve the same versions. When the two lockfiles resolve different gungraun versions, the older side builds with an overlay that moves only the gungraun crates, and `table.tsv` names it. If moving gungraun moves any other entry, the pair is incomparable and the build fails. Each side saves its effective `Cargo.lock`, written after generation and the overlay, which every `--locked` build and the runner install use. `Cargo.original.lock` keeps the committed or generated lockfile for audit, and the manifest's `lockfile` says which. `--reuse` rejects a bundle whose cargo side has no effective `Cargo.lock` as incomplete. A clean `--reuse` with no unconfirmed verdict writes `DIR/performance.tsv`, the AFTER side in the 45 committed columns, ready to review and commit as the next baseline. Pass `--host-class` to fill its CPU class. `lock_overlay` names the AFTER side's gungraun overlay, and `schedule` the call schedule's fingerprint on an arm with a sink-only arm. `table` rejects a committed baseline in any other column set. `hyperi-ci bench rewrite-baseline [docs/performance.tsv]` brings an older one across: a missing column reads empty, and an older `digest` (the run's sum) is dropped.

## Run provenance

Every row of one `--reuse` carries its `run_id` (UTC start, then 6 hex), `job_id` (the `HYPERI_JOB_ID` hyperi-ai's job ledger exports, else empty) and `started_at`. `warm_count` is the median of the reads' warm counts, empty on a cold row or when any read lacks one. A rise from before to after prints beside the row. A win whose rise is over 5% of the counted saving (`n` x before median x the delta) waits on the owner, and so does a Gungraun arm's win with a warm count missing on either side. Cold rows skip the check.

`standing` reads `provisional` while `until` lists a condition, else `settled`:

- `#1751` on a CPU-time row, or an arm whose `interference_sensitive` isn't false. An inventory line with `interference_sensitive: false` and a non-empty `threads` list fails the run, because each name is a worker beside the bench's own thread.
- `bench-lease` on every row of a `--fallback-host` run (one on a build mule) whose job didn't hold the bench lease. `hyperi-ai remote run --bench --host MULE` holds it and sets `HYPERI_BENCH_LEASE`. A `--shared` bench job holds none.
- `owner` on a net row whose short sink read left it provisional

`DIR/performance-reads/<run_id>.json` keeps the run's provenance and every read in run order: side, revision, arm, metric, row kind, value, warm count, `cpus` and host. The [host id](rust-bench-reads.md#comparable-arms) stands in for the host's name, so a public repo can commit the file. Net reads sit beside their sink. It's written even when the comparison fails, and commits beside the TSV.

## Rechecks near the build floor

The build floor is a screening bound from three builds. A judged row whose median delta clears its larger floor (noise or build) but is under twice its build floor reads `near build floor: recheck (<verdict>)`, and a headline never quotes it. A net row reads its net floor for both.

`--build-only --recheck`, which needs `--build-floor`, also builds both revisions in turn in one fresh path. With those sides in the bundle, `--reuse` runs one more ABBA pass and writes its median to `recheck_delta_pct`.

A recheck past the larger floor in the same direction gives the row its verdict, and one inside it reads `neutral`. One past it in the opposite direction reads inconclusive and remeasures the build floor of every arm the row read: its own arm, and on a net row its sink arm too. The remeasure is the spread across the run's 4 BEFORE build paths (before, both floor rebuilds and the recheck's). The arm's `build_floor` in `DIR/performance.tsv` becomes the larger of the two, never lower, until a fresh baseline measures it. The row's status gives both values, and each raise goes under `floor_raises` in the run's reads file with its reason. The recheck reads take the tick rules and the split check, and there's no second recheck.
