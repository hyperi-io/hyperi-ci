# Rust CI Guide

Consumer reference for hyperi-ci's Rust build pipeline. It covers the build tiers (Tier 1 allocator + LTO, Tier 2 PGO + BOLT), what turns each one on, and the `.hyperi-ci.yaml` keys that drive them.

What a release dispatch prints and how to confirm a tier applied is [rust-release-verification.md](rust-release-verification.md). Symptoms and fixes are [rust-troubleshooting.md](rust-troubleshooting.md). Concurrent Rust work on your own machine is [rust-local-dev.md](rust-local-dev.md).

For PGO workload script specifics, see [`pgo-bolt.md`](../runtime/pgo-bolt.md).

---

## What you get

From an initial manual spike on dfe-receiver v1.15.7 (production workload mix -
HTTP/gRPC/OTLP/Kafka). The throughput figures are rough and not yet re-measured:

| Build | Binary size | vs baseline | When it applies |
|---|---|---|---|
| System allocator, thin LTO | ~14 MB | baseline | none -- measurement baseline |
| jemalloc + fat LTO (Tier 1) | ~12 MB | -14% size, +10-20% throughput | a release run |
| + PGO (Tier 2 partial) | ~9 MB | -36% size, +25-40% throughput | a release run, opt-in |
| + BOLT (Tier 2 full) | ~9 MB | -36% size, +30-50% throughput | a release run, opt-in |

A non-release run sits between the first two rows, jemalloc with thin LTO, so it gets the allocator gain without the LTO one -- not separately measured.

**Build time cost**: Tier 2 adds roughly +14 min per arch per release
(PGO instrument ~5 min, workload ~5 min, PGO optimise ~4 min, BOLT ~2 min).
Release runs only.

Both amd64 AND arm64 runners support full Tier 2. BOLT has supported
aarch64 since LLVM 16 and the runner image provides everything for both
architectures.

---

## Build channel x tier matrix

The **build** channel is resolved per run, not from `release.channel`
(`_resolve_build_channel` in `languages/rust/build.py` never reads it): a run
that releases builds at `release`, every other run builds at `alpha`.
`HYPERCI_CHANNEL` in the workflow env forces one. Defaults per build channel
(your `.hyperi-ci.yaml` can override individual keys):

| Build channel | When | Allocator | LTO | PGO | BOLT |
|---|---|---|---|---|---|
| `alpha` | any non-release run | jemalloc | thin | - | - |
| `beta` | `HYPERCI_CHANNEL=beta` only | jemalloc | fat | - | - |
| `release` | a release run | jemalloc | fat | opt-in | opt-in (Linux only) |

**Allocator is jemalloc at every channel.** The one exception is a Windows (`x86_64-pc-windows-msvc`) leg, where tikv-jemallocator does not build: it takes `mimalloc` when the repo declares that feature, else the system allocator, and says so in a warning. Gate the jemalloc dependency to `cfg(not(target_env = "msvc"))`.

Rationale:
consistent allocator across alpha/beta/release means fragmentation
patterns, `jeprof` profiles, and crash dumps all look the same regardless
of where a binary came from. ~10s extra compile per build, cached after
first run.

**LTO ramp**: thin at alpha (fast feedback), fat at beta+. Fat LTO
adds 5-10 min per CI run - meaningful friction on an ordinary push,
worth the cost on a release.

**Tier 2 is release-only, opt-in**: PGO/BOLT add ~20 min per arch, and a bad
workload produces *negative* gains. They fire only on a run that releases -
`hyperi-ci push --release`, `hyperi-ci release`, or a tag / from-head
dispatch - never on an ordinary push to main.

---

## Quickstart

Want Tier 2 running by tomorrow. Follow the checklist; detail sections
below cover each step.

- [ ] `Cargo.toml`: `tikv-jemallocator` optional dep, `jemalloc` feature declared, **not** in default features
- [ ] `src/main.rs`: `#[global_allocator]` wired behind `#[cfg(feature = "jemalloc")]`
- [ ] `[profile.release]`: `lto = "thin"` (hyperi-ci overrides to fat), `codegen-units = 1`, `panic = "abort"`, `strip = true`
- [ ] `scripts/pgo-workload.sh`: exercises real hot paths, takes `$1` as binary path, self-terminates at `duration_secs` <!-- doc-paths: ignore -->
- [ ] Workload driver binary (if Rust): declared as `[[bin]]` with `required-features`
- [ ] `.hyperi-ci.yaml`: `build.rust.optimize` stanza with pgo + bolt enabled
- [ ] Release through a release run - `hyperi-ci push --release` or `hyperi-ci release`; Tier 2 never fires on an ordinary push
- [ ] Runner has network egress to `apt.llvm.org` and `crates.io`
- [ ] Local validation: `cargo build --release --features jemalloc && strings target/release/<bin> | grep -i jemalloc` shows symbols
- [ ] Local PGO smoke: `cargo install cargo-pgo && cargo pgo build && ./scripts/pgo-workload.sh <path> && cargo pgo optimize` round-trips cleanly
- [ ] First canary release dispatch: watch for the grep markers in [Verification](rust-release-verification.md#verification)

If any box can't be ticked, stop - ask in #hyperi-ci before dispatching a
release.

---

## Tier 1 - allocator + LTO

### Cargo.toml preconditions

hyperi-ci performs a feature-existence check and skips allocator injection
(with a warning) if the feature isn't declared. Projects that aren't
ready yet keep building with the system allocator, no hard failure.

```toml
[dependencies]
tikv-jemallocator = { version = "0.6", optional = true }

[features]
default = []  # MUST NOT include jemalloc -- hyperi-ci opts in per channel
jemalloc = ["dep:tikv-jemallocator"]

[profile.release]
lto = "thin"        # hyperi-ci overrides to "fat" on a release run
codegen-units = 1
strip = true
panic = "abort"
opt-level = 3
```

**Critical**: `jemalloc` must NOT be in `default` features. hyperi-ci adds
the allocator to whatever `build.rust.features` declares and passes that one
set on every cargo line for the target - plain release, PGO instrument, PGO
optimise and BOLT alike; if it's already on by default you lose the ability
to opt out for debugging or canary comparisons.

**LTO source-level default stays `thin`** - hyperi-ci overrides to `fat`
on a release run via `CARGO_PROFILE_RELEASE_LTO=fat`, so local `cargo build
--release` remains fast while release builds get the fat-LTO benefit.

### main.rs wiring

```rust
#[cfg(feature = "jemalloc")]
#[global_allocator]
static GLOBAL: tikv_jemallocator::Jemalloc = tikv_jemallocator::Jemalloc;
```

Nothing else - no runtime switching, no environment detection. Let cargo
features drive it.

### Binary size overhead

jemalloc adds approximately 400-500 KB to a stripped release binary
(measured on dfe-receiver: +491 KB on a 14 MB baseline, +3.5%).

---

## Tier 2 - PGO + BOLT

[rust-tier2.md](rust-tier2.md) has the `.hyperi-ci.yaml` opt-in and the workload script contract. It also covers runner requirements, reading the result in the log and the LLVM version knob. It ends with running Tier 2 without a release, skipping it for one run and opting out.

---

## The Build job's time limit

The Build job stops at 135 minutes, per matrix leg. That is at least twice the longest successful build across the fleet (issue #262). A Tier 2 release can still outrun it. dfe-transform-elastic's PGO-only Build took 93 minutes on 2026-09-16. BOLT adds an instrument build, a second workload run and an optimise build on top.

A caller raises it in `with:`, the same on every `<lang>-ci.yml`:

```yaml
jobs:
  ci:
    uses: hyperi-io/hyperi-ci/.github/workflows/rust-ci.yml@main
    with:
      build-timeout-minutes: 240
```

Leaving it out, or passing 0, keeps 135. A GitHub-hosted runner stops a job at 360 whatever is set, and a self-hosted one at 7200 (5 days). Pass it as a number, unquoted: a quoted `"240"` is a string, and GitHub refuses the whole run before any job starts. `hyperi-ci init` does not scaffold it.

---

## CPU floor

`build.rust.cpu_floor`, on by default, builds x86_64 Linux at `-C target-cpu=x86-64-v3 -C target-feature=+pclmulqdq` in every Rust stage. That's AVX2, BMI2, FMA and carry-less multiply, the SIMD paths sonic-rs picks at compile time. The binary then needs Intel Haswell (2013) or AMD Excavator (2015) and later, EPYC 7001 (2017) on servers. A VM needs a CPU type that passes AVX2 through: `host`, `x86-64-v3`, or VMware EVC at Haswell or later, never the default `kvm64` or `qemu64`.

A binary that must run on any x86_64 host opts out:

```yaml
build:
  rust:
    cpu_floor:
      enabled: false
```

- The flags go on `CARGO_TARGET_<TRIPLE>_RUSTFLAGS`, after the runner's own (mold on ARC) and kept through the PGO and BOLT link steps.
- Cargo puts that env value after `.cargo/config.toml`, so it would beat the repo's own `target-cpu`. A cargo config setting a different `target-cpu` for the triple, or in a `cfg(...)` table, keeps it, and the log says so.
- `RUSTFLAGS` or `CARGO_ENCODED_RUSTFLAGS` in the environment turns off every target rustflag, the floor included, with a warning.
- maturin wheels stay baseline. No manylinux tag can say x86-64-v3, so pip would install a floor wheel on an older CPU.
- Each floored binary puts `scalo::require_cpu_floor!();` at item level in its `main.rs` (scalo 2.14.48 or later). Without it an older CPU dies on SIGILL with no message. With it the binary prints the floor and exits 1.

## CPU floor check

- The build checks each packaged floor binary under `qemu-x86_64`. On `-cpu Westmere` it must exit 1 with scalo's `This build needs an x86-64-v3 CPU with PCLMULQDQ:` line, and on `-cpu Haswell` it must run without SIGILL. CI installs `qemu-user` from apt when it is missing, and a local build without it skips the check with a warning.
- qemu-user runs the host's own loader and libc, and on an amd64v3 userland (GitHub's `ubuntu-26.04` runner) those die under `-cpu Westmere` before the binary starts. So the check first runs the host's libc there. When that fails, the check fetches the baseline build of each package that owns one of the binary's libraries with `apt-get -o APT::Architecture-Variants=`, and runs under `qemu-x86_64 -L` against it. If the baseline libc fails too, the build fails as "harness invalid", not as the binary's fault.
- That runner's `crt1.o` marks every glibc binary linked there "x86 ISA needed: x86-64-v3", and glibc 2.33 or later refuses a marked binary on an older CPU before scalo's check runs. Older glibc ignores the mark, so the check runs a copy without `.note.gnu.property`, the case where only scalo's message stands between the user and a SIGILL. `check: warn` reports a failure without failing the build, and `check: disabled` skips it.
- Opting out on that runner can still give a v3 `-gnu` binary: it inherits the `crt1.o` mark unless stripping drops it, and gcc compiles C dependencies with `-march=x86-64-v3`. The build warns. A stripped pure-Rust binary comes out baseline, so check with `readelf -n` and `qemu-x86_64 -cpu Westmere`. A musl target is unaffected.

---

## Instruction-count benches (gungraun)

gungraun's harness refuses a `gungraun-runner` of any other version. `hyperi-ci bench install-runner` installs the one the workspace needs:

- The version is the `gungraun` package `cargo metadata` resolves in that job, never a committed Cargo.lock, which a library doesn't have.
- Each version installs once under `$CARGO_HOME/gungraun-runner/<version>`, so a match installs nothing. `GUNGRAUN_RUNNER` points the harness at it (and goes to `$GITHUB_ENV` in CI).
- Pass the bench features (`--features`, `--all-features`): only the resolve graph for them counts. No gungraun, or two versions, fails.
- `--copy-to <dir>` also copies the runner beside a built bench binary, to take both to another host.

It runs the same locally and through `hyperi-ai remote run`.

## Instruction counts for criterion benches

`hyperi-ci bench perf-stat` counts each criterion benchmark's user-space instructions (`perf stat -e instructions:u`), with no change to the benches. Criterion picks its iteration count from timing, so a normal run's count moves with load. Each benchmark runs once instead (`<bench> --test --exact <id>`), which repeats: one iteration plus harness start-up, the same on both sides of a diff.

`--package`, `--bench` and `--features` select what builds. It writes a JSON list of `package`, `target`, `benchmark` and `instructions` to stdout or `--out`. An empty result, a failed `--list`, a requested target with no executable, a duplicate id or an uncounted benchmark fails.

On a hybrid CPU perf prints one line per core type. Only the lines for the core types the process is pinned to count, and each must have counted (`cpu_core` for CPU 0 on desktop-ubuntu). Pinning a CPU and holding the bench host are yours: run it under `taskset -c 0` on desktop-ubuntu with its lease held. A `--test` pass carries about 1.4M instructions of criterion start-up, so compare a benchmark only with itself.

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

`hyperi-ci bench table --before R1 --after R2 --build-only --out DIR` builds both revisions into one bundle: each extracted in turn into one directory, built `--locked`, with each side's runner, fixtures, manifest and MD5SUMS. A `command` source builds into `BENCH_OUT`. `table --reuse DIR` checks the sums, runs both sides interleaved three times under your pin and lease, and writes `DIR/table.tsv`. The required arms are the BEFORE revision's committed `docs/performance.tsv` rows with `required` true, so a candidate that drops an arm fails even if its own TSV drops it too.

A gungraun row's id is its summary's `module_path::id` (the module path alone when the benchmark has no id). Each arm's `observed` or `result` BENCH_ROW carries a `fingerprint` of the input it read, any JSON scalar compared as text. An arm fails when its two sides report different fingerprints, when one side's repeats disagree, or when a side reports none. `--allow-no-fingerprint` passes the last case with a status note, for a repo that doesn't emit one yet.

Each arm's `verdict` follows the standard on its per-repeat deltas: `pass` below +2%, `owner's call` from +2% to +5%, `rework` above +5%, `inconclusive` otherwise. A `win` needs every delta below zero by more than the larger of the noise floor and the build floor. `--build-floor` builds `--before` twice more in two other paths, and `--reuse` reports their spread as each arm's `build_floor`. Without it a win reads `pass, win unproven`. A control arm (`control: true`, or the block's `control_arm`) that moves past its noise floor makes every verdict inconclusive.

When the two lockfiles resolve different gungraun versions, the older side builds with an overlay that moves only the gungraun crates. The overlay lockfile is saved as `Cargo.overlay.lock`, and `table.tsv` names it. If moving gungraun moves any other entry, the pair is incomparable and the build fails. A clean `--reuse` writes `DIR/performance.tsv`, the AFTER side in the 29 committed columns, ready to review and commit as the next baseline. Pass `--host-class` to fill its CPU class.

## References

- [`rust-tier2.md`](rust-tier2.md) - the Tier 2 opt-in, workload script contract, skipping it for one run, and opting out
- [`rust-release-verification.md`](rust-release-verification.md) - the dispatch timeline, the grep markers that prove a tier applied, and what a release costs
- [`rust-troubleshooting.md`](rust-troubleshooting.md) - symptom-to-fix tables and the canary lessons
- [`rust-local-dev.md`](rust-local-dev.md) - per-project target dirs, sccache, mold, parallelism on your own machine
- [`rust-python-bindings.md`](rust-python-bindings.md) - maturin wheels, which stay off the CPU floor
- [`pgo-bolt.md`](../runtime/pgo-bolt.md) - how to write a good PGO workload script
- [`templates/pgo-workload/`](../../templates/pgo-workload/) - reusable workload skeletons
- [`onboarding.md`](../migration/onboarding.md) - general onboarding to hyperi-ci
