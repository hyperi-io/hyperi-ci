# Rust benches

Instruction counts for gungraun and criterion benches, the `bench:` block, and the before/after table the bench standard asks for. The CI build pipeline is [rust.md](rust.md).

---

## Instruction counts

gungraun's harness refuses a `gungraun-runner` of any other version. `hyperi-ci bench install-runner` installs the one the workspace needs:

- The version is the `gungraun` package `cargo metadata` resolves in that job, never a committed Cargo.lock, which a library doesn't have.
- Each version installs once under `$CARGO_HOME/gungraun-runner/<version>`, so a match installs nothing. `GUNGRAUN_RUNNER` points the harness at it (and goes to `$GITHUB_ENV` in CI).
- Pass the bench features (`--features`, `--all-features`): only the resolve graph for them counts. No gungraun, or two versions, fails.
- `--copy-to <dir>` also copies the runner beside a built bench binary, to take both to another host.

It runs the same locally and through `hyperi-ai remote run`.

For criterion benches, `hyperi-ci bench perf-stat` counts each criterion benchmark's user-space instructions (`perf stat -e instructions:u`), with no change to the benches. Criterion picks its iteration count from timing, so a normal run's count moves with load. Each benchmark runs once instead (`<bench> --test --exact <id>`), which repeats: one iteration plus harness start-up, the same on both sides of a diff.

`--package`, `--bench` and `--features` select what builds. It writes a JSON list of `package`, `target`, `benchmark` and `instructions` to stdout or `--out`. An empty result, a failed `--list`, a requested target with no executable, a duplicate id or an uncounted benchmark fails.

On a hybrid CPU perf prints one line per core type. Only the lines for the core types the process is pinned to count, and each must have counted (`cpu_core` for CPUs 0 and 2, the P-cores on desktop-ubuntu). Pinning and holding the bench host are yours: run it under `taskset -c 0,2` on desktop-ubuntu with its lease held. A `--test` pass carries about 1.4M instructions of criterion start-up, so compare a benchmark only with itself.

## The bench: block

`.hyperi-ci.yaml` names where a repo's bench rows come from, for the bench table verbs. Each source is a gungraun bench, which hyperi-ci builds and reads, or a `command` that builds its own binaries and prints one `BENCH_ROW <json>` line per row.

```yaml
bench:
  version: 1
  profile: release          # the cargo profile every bench builds with
  fixtures: bench/fixtures  # relative to the repo root
  control_arm: W0/noop      # its delta checks for drift
  sources:
    - kind: gungraun
      package: grippo-bench
      target: app
      features: [fast]
      default_features: true
    - kind: command
      name: vs_crates
      build: [cargo, bench, --no-run, -p, grippo, --bench, vs_crates]
      run: [scripts/vs_crates_rows.py]
```

A `BENCH_ROW` line carries `id`, `kind`, `tool`, `build_class`, `n`, `b`, `unit`, `path_label`, `metric` and `value`, and ids are unique in a run. Both shapes are JSON Schemas, so a bad block or line lists every problem with its path. A misspelled key fails too.

## bench table

`hyperi-ci bench table --before R1 --after R2 --build-only --out DIR` builds both revisions into one bundle: each extracted in turn into one directory, built `--locked`, with each side's runner, fixtures, manifest and MD5SUMS. A `command` source builds into `BENCH_OUT`. `table --reuse DIR` checks the sums, runs both sides in three ABBA blocks (six reads a side) under your pin and lease, and writes `DIR/table.tsv`. The required arms are the BEFORE revision's committed `docs/performance.tsv` rows with `required` true, so a candidate that drops an arm fails even if its own TSV drops it too.

Between the two, once the bench binaries are built, `table --wait-load DIR --cpus 0,2` waits up to 15 minutes for the 1-minute load to fall under 0.1. It then warms each listed CPU with a 45 s busy loop and saves the reading that cleared the wait in `DIR/load_1m.json`. `--reuse` records that reading as `load_1m` and fails without it. Picking the CPUs stays with you.

An owner-approved drop goes in as `--drop ID=REASON`: the arm reports as dropped, and its baseline row keeps the reason in `dropped_reason`. A repo with no baseline yet runs `--first-baseline`, which requires every arm of the AFTER side's static inventory and fails any arm the inventory and the observed rows disagree on. It runs six ABBA blocks, so each arm's noise floor reads 12 runs.

Every source runs with `BENCH_FIXTURES` set to the side's fixtures, when it has some. A gungraun source also runs with `BENCH_ROWS_FILE`, a file in its home emptied before each run and read after it. gungraun's perf tool keeps a benchmark's stdout, so teardown appends its `observed` lines there. Both variables need the harness's `pass_through_env`. A gungraun source that prints no summary fails, unless `GUNGRAUN_FILTER` is set.

A rerun under `GUNGRAUN_FILTER` checks only the required arms it asked for: a gungraun arm whose `bench_key` (else its id) the pattern matches, and every `command` arm. The rest print `not requested`. The reads file records the pattern, no `performance.tsv` is written, and a pattern that matches no required arm fails. `--first-baseline` takes no filter.

A gungraun row's id is its summary's `module_path::id` (the module path alone when the benchmark has no id). An inventory row that names that key in `bench_key` gives the count its own id and `n` instead. Two rows naming one key fail the run.

Each ABBA block gives two pairs, the first A with the first B and the second B with the second A. `delta_pct` is the median of the six pair deltas, and `pairs` keeps them raw. When the first and second pairs' medians differ by more than the noise floor, the verdict is `inconclusive (halves split, rerun)`. Drift and interference on one read a block both split the halves, and six reads a side can't tell them apart.

## Fingerprints

Each arm's `observed` or `result` BENCH_ROW carries a `fingerprint` of the input it read, any JSON scalar compared as text. An arm fails when one side's repeats disagree, or when a side reports none. `--allow-no-fingerprint` passes the last case with a status note, for a repo that doesn't emit one yet.

Two sides that report different fingerprints fail the arm only when the fixtures hash and the source's selection tree match across the sides. Otherwise the code that picks the input changed, and the verdict reads `schedule changed: new baseline`. With another difference beside it, the verdict lists both under `incomparable (...)`. Each side's manifest records `selection_trees`, the git tree id per gungraun source of the directory holding its bench target: the crate's directory for a workspace member, `benches/<target>` (or its single file) for the root package. A `command` source's is null, so a mismatch there is always a new baseline.

## Comparable arms

Each bench target writes its static inventory to `<target>-inventory.jsonl` in its gungraun home. The verb removes old ones before a run and reads every one after it. An observed `view_id` that differs from the inventory's fails the run.

The verb compares each arm's `expect`, `state_digest`, `end_state_digest`, `cold`, `resettable`, `host` and `schedule` across the sides. `expect` is the fixture's expected digest, null when it has none. An observed row's `digest` is the run's sum, which moves with its `n`, so it isn't compared. On a `command` source, a field only one side reports is no difference, because that baseline predates it. A Gungraun arm missing `expect`, `state_digest`, `end_state_digest`, `cold`, `resettable` or a view id on either side reads `inconclusive (<field> unknown on <side>)`. A difference between two reported values makes the arm a new baseline: its verdict reads `incomparable (...): new baseline, owner's disposition` and the run doesn't fail.

`--equivalent ID=PATH` passes the owner's approval of a new expected digest, with the PR's test that the old and new outputs decode to the same records. When `expect` is the arm's only difference, its whole rows compare and read `output changed: equivalent (<verdict>)`, and `equivalent_test` keeps the path. Its net rows stay incomparable. Any other difference keeps the arm a new baseline, and the status names it after `equivalent not applied:`. A sink arm or a first baseline takes no `--equivalent`.

`host` is an object of `hostname`, `cpu_model` and `kernel`, all strings. A side with no `host` ran in the same job as the other, so it shares that host. An empty part is one the harness couldn't read, and makes the row inconclusive with no rerun, naming the part: `host unreadable (cpu_model) on before`. An observed row with `cpus` but no `host` is malformed and does the same.

`expect_before` and `expect_after` show both sides' expected digests, and the baseline keeps the AFTER side's in its `expect` column. An older baseline's `digest` column held the run's sum, so it's dropped and `expect` reads empty. `view_id_before` and `view_id_after` show both view ids. A row with no byte view, such as a `command` source, reads `none`, and a Gungraun arm that reports no view id reads empty. When the view ids differ, a net row keeps its verdict with the owner's disposition added, and a whole row reads `not judged`.

## Sink arms

An arm whose output an in-process sink drops names the workload's sink-only arm in `sink_arm` (an inventory or result field). Every row has a `row_kind`. The arm's `whole` row is judged on its raw reads. On an instruction metric it gets a `net` row too, where each read on both sides has the sink arm's read from the same run taken off, because a fixed sink cost shrinks the percentage. The net row names the sink arm in `sink_arm`, and in `net_sink` once committed. The sink-only arm gets one `sink` row a run, however many arms name it and whether or not the baseline requires it.

A net row's `net_floor` takes each arm's larger floor (noise or build), converts both to instructions, sums them and divides by the net count: a 200-instruction arm and a 100-instruction sink at 0.5% each give 1.5 on a net of 100, a 1.5% floor. The win rule and `gate` read that floor on net rows. `noise_floor` and `build_floor` stay the whole arm's. Each arm's committed floor, read from its whole or sink row, feeds its side of the sum. A CPU-time arm gets no net row. A sink arm that is a control, is missing from a run, or reads at or above the arm fails the row.

## Read ticks

Each read's `observed` row carries `cpus`, one entry a pinned CPU: `cpu`, `interval_ticks` (its ticks across the counted interval), `sibling_cpu` and `sibling_busy_ticks`. Both sibling fields are null with no SMT sibling, which skips the sibling check, and the status says so. Any of these makes the row inconclusive:

- a read under 200 ticks, so raise N until reads span 400 (a sink-only arm is exempt)
- a sibling busy past 1% of the read's ticks or 2 ticks, whichever is larger
- an observed row without `cpus`

A rerun clears that last one only when the harness writes `cpus`. A side where no observed row has them was built with an older harness. An older BEFORE harness leaves that side out of the checks, and its status reads "no tick data". Its instruction rows keep their verdict, and its CPU-time rows read "not judged". An older AFTER harness fails the run until the harness is updated.

A sink-only read under 200 ticks with its sibling busy within that limit makes the net verdict provisional. Rerun that arm once, and it goes to the owner if still provisional. A read with no observed row, such as a `command` source, gets "tick rules not applied" in its status.

An arm that reports `cold: true` measures once a process, so each of its reads is P processes that run the arm alone (`GUNGRAUN_FILTER` set to its escaped `bench_key`). The read's value is the sum divided by P, and the tick rules check the summed ticks. A baseline grows P until the summed ticks reach 400. One that stops at 200 processes short of that reads `inconclusive (unconfirmed: ...)`. The reads file records P per arm under `processes`, and later runs take it from the BEFORE side's committed reads file. A required cold arm with no recorded P fails the run, so recalibrate the baseline. A process whose `cold` flag, fingerprint or CPUs differ from the first fails the read.

When the AFTER lockfile resolves `grippo-bench-harness`, the bundle builds its `proof` bench too, and each run reads its `setup_only` arms once (`GUNGRAUN_FILTER` `*::setup_only::*`). The reads file records the counts per host, `bare` as `counter_floor` and `burnt` as `burnt_floor`. No row subtracts them. A `burnt` unlike `bare` prints a warning. No proof reading (a failed build or run, no arm or count, `n` not 1) makes every verdict `inconclusive (unconfirmed: ...)`. A repo off the harness prints a warning and its verdicts stand.

## Verdicts and the baseline

Each arm's `verdict` follows the standard on the judged deltas: `pass` when the max is under +2%, `rework` when the min is at or over +5%, `owner's call` when the min is from +2% up to +5%, `inconclusive` otherwise. A required arm whose observed `resettable` is false has no net row, so a whole-arm median at or over +1% adds the owner's disposition to its verdict. A `win` needs every delta below zero by more than the larger of the noise floor and the build floor. `--build-floor` builds `--before` twice more in two other paths, and `--reuse` reports their spread as each arm's `build_floor`. Without it a win reads `pass, win unproven`. A control arm (`control: true`, or the block's `control_arm`) that moves past its noise floor makes every verdict inconclusive. `gate` reads `ungated` when the noise floor or the build floor is over 1%, naming which: the arm stays in the table and needs the owner's call at each GA.

An arm's own floor is the spread of its AFTER reads, `100 x (max - min) / median`. `noise_floor` is the larger of that and the floor the BEFORE revision's TSV commits, which `before_noise_floor` shows. The gate, the split check, the control check and the win rule all read `noise_floor`. A row with no noise floor (or no net floor, on a net row) reads `inconclusive (noise floor missing)` or `inconclusive (net floor missing)`, never a floor of 0. An own floor over 1% against a committed one at or under 1% reads `inconclusive (noise floor ... owner's call)`, which needs the owner's disposition at the PR. `DIR/performance.tsv` keeps the AFTER side's own floor.

A revision that commits no Cargo.lock gets one from `cargo generate-lockfile` before either side builds, so the BEFORE rebuilds for the floor resolve the same versions. When the two lockfiles resolve different gungraun versions, the older side builds with an overlay that moves only the gungraun crates, and `table.tsv` names it. If moving gungraun moves any other entry, the pair is incomparable and the build fails. Each side saves its effective `Cargo.lock`, written after generation and the overlay, which every `--locked` build and the runner install use. `Cargo.original.lock` keeps the committed or generated lockfile for audit, and the manifest's `lockfile` says which. `--reuse` rejects a bundle whose cargo side has no effective `Cargo.lock` as incomplete. A clean `--reuse` writes `DIR/performance.tsv`, the AFTER side in the 43 committed columns, ready to review and commit as the next baseline. Pass `--host-class` to fill its CPU class.

## Run provenance

Every row of one `--reuse` carries its `run_id` (UTC start, then 6 hex), `job_id` (the `HYPERI_JOB_ID` hyperi-ai's job ledger exports, else empty) and `started_at`. `warm_count` is the median of the reads' warm counts, empty on a cold row or when any read lacks one. A rise from before to after prints beside the row. A win whose rise is over 5% of the counted saving (`n` x before median x the delta) waits on the owner, and so does a Gungraun arm's win with a warm count missing on either side. Cold rows skip the check.

`standing` reads `provisional` while `until` lists a condition, else `settled`:

- `#1751` on a CPU-time row, or an arm whose `interference_sensitive` isn't false. An inventory line with `interference_sensitive: false` and a non-empty `threads` list fails the run, because each name is a worker beside the bench's own thread.
- `#1613` on every row of a `--fallback-host` run, for a run on a build mule
- `owner` on a net row whose short sink read left it provisional

`DIR/performance-reads/<run_id>.json` keeps the run's provenance and every read in run order: side, revision, arm, metric, row kind, value, warm count, `cpus` and host. Net reads sit beside their sink. It's written even when the comparison fails, and commits beside the TSV.

## Rechecks near the build floor

The build floor is a screening bound from three builds. A judged row whose median delta clears its larger floor (noise or build) but is under twice its build floor reads `near build floor: recheck (<verdict>)`, and a headline never quotes it. A net row reads its net floor for both.

`--build-only --recheck`, which needs `--build-floor`, also builds both revisions in turn in one fresh path. With those sides in the bundle, `--reuse` runs one more ABBA pass and writes its median to `recheck_delta_pct`.

A recheck past the larger floor in the same direction gives the row its verdict, and one inside it reads `neutral`. One past it in the opposite direction reads inconclusive and remeasures the build floor of every arm the row read: its own arm, and on a net row its sink arm too. The remeasure is the spread across the run's 4 BEFORE build paths (before, both floor rebuilds and the recheck's). The arm's `build_floor` in `DIR/performance.tsv` becomes the larger of the two, never lower, until a fresh baseline measures it. The row's status gives both values, and each raise goes under `floor_raises` in the run's reads file with its reason. The recheck reads take the tick rules and the split check, and there's no second recheck.
