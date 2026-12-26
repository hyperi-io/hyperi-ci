# Rust benches

Instruction counts for gungraun and criterion benches, the `bench:` block, and running the before/after table the bench standard asks for. What a read must meet is [rust-bench-reads.md](rust-bench-reads.md), and how a row gets its verdict is [rust-bench-verdicts.md](rust-bench-verdicts.md). The CI build pipeline is [rust.md](rust.md).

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

`hyperi-ci bench table --before R1 --after R2 --build-only --out DIR` builds both revisions into one bundle: each extracted in turn into one directory, built `--locked`, with each side's runner, fixtures, manifest and MD5SUMS. Each side keeps its committed `docs/performance.tsv` and the `docs/performance-reads/` files that TSV's run ids name, so a moved bundle keeps its cold calibration. Benches build with `GUNGRAUN_RUNNER` unset, because gungraun bakes it into the binary at compile time. So a bench finds the bundle's own runner on PATH on whichever host reads it. A `command` source builds into `BENCH_OUT`. `table --reuse DIR` checks the sums, runs both sides in three ABBA blocks (six reads a side) under your pin and lease, and writes `DIR/table.tsv`. The required arms are the BEFORE revision's committed `docs/performance.tsv` rows with `required` true, so a candidate that drops an arm fails even if its own TSV drops it too.

Cargo's build directory can outlive the extracted tree, so the extracted files take the time of extraction and cargo rebuilds them. A gungraun bench binary older than its tree fails the build. When both revisions build the same binary the build warns: that is right where the change is outside the bench's code, and its rows can only read no change.

Between the two, once the bench binaries are built, `table --wait-load DIR --cpus 0,2` waits up to 15 minutes for the 1-minute load to fall under 0.1. It then warms each listed CPU with a 45 s busy loop and saves the reading that cleared the wait in `DIR/load_1m.json`. `--reuse` records that reading as `load_1m` and fails without it. Picking the CPUs stays with you.

An owner-approved drop goes in as `--drop ID=REASON`: the arm reports as dropped, and its baseline row keeps the reason in `dropped_reason`. A repo with no baseline yet, or a `docs/performance.tsv` holding only its header, runs `--first-baseline`, which requires every arm of the AFTER side's static inventory and fails any arm the inventory and the observed rows disagree on. It runs six ABBA blocks, so each arm's noise floor reads 12 runs.

Every source and the setup proof run with `BENCH_FIXTURES` set to the side's fixtures, else an empty `corpus/` in the side, because bench-harness's `config()` panics with no corpus. A gungraun source also runs with `BENCH_ROWS_FILE`, a file in its home emptied before each run and read after it. gungraun's perf tool keeps a benchmark's stdout, so teardown appends its `observed` lines there. Both variables need the harness's `pass_through_env`. A gungraun source that prints no summary fails, unless `GUNGRAUN_FILTER` is set.

Each ABBA block gives two pairs, the first A with the first B and the second B with the second A. `delta_pct` is the median of the six pair deltas, and `pairs` keeps them raw. When the first and second pairs' medians differ by more than the noise floor, the verdict is `inconclusive (halves split, rerun)`. Drift and interference on one read a block both split the halves, and six reads a side can't tell them apart.

## Filtered reruns and row ids

A rerun under `GUNGRAUN_FILTER` checks only the required arms it asked for: a gungraun arm whose `bench_key` (else its id) the pattern matches, and every `command` arm. The rest print `not requested`. The reads file records the pattern, no `performance.tsv` is written, and a pattern that matches no required arm fails. `--first-baseline` takes no filter.

A gungraun row's id is its summary's `module_path::id` (the module path alone when the benchmark has no id). An inventory row that names that key in `bench_key` gives the count its own id and `n` instead. Two rows naming one key fail the run.
