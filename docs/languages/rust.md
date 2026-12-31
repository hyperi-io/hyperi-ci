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
| + PGO (Tier 2 partial) | ~9 MB | -36% size, +25-40% throughput | a release run with a PGO workload |
| + BOLT (Tier 2 full) | ~9 MB | -36% size, +30-50% throughput | a release run with a PGO workload, Linux |

A non-release run sits between the first two rows, jemalloc with thin LTO, so it gets the allocator gain without the LTO one -- not separately measured.

**Build time cost**: Tier 2 adds about 30 min per arch per release. dfe-loader v1.18.77 took 35-37 min per arch across its three Tier 2 jobs (PGO instrument and profile 16-18 min, PGO optimise 6-7 min, BOLT 10-12 min), against a 6.5 min plain release build. Release runs only.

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
| `release` | a release run | jemalloc | fat | with a workload | with a workload (Linux only) |

**Allocator is jemalloc at every channel, on Linux only.** A macOS or Windows leg takes `mimalloc` when the repo declares that feature, else the system allocator, and says so in a warning. Gate the jemalloc dependency and the `#[global_allocator]` to `target_os = "linux"`.

Rationale:
consistent allocator across alpha/beta/release means fragmentation
patterns, `jeprof` profiles, and crash dumps all look the same regardless
of where a binary came from. ~10s extra compile per build, cached after
first run.

**LTO ramp**: thin at alpha (fast feedback), fat at beta+. Fat LTO
adds 5-10 min per CI run - meaningful friction on an ordinary push,
worth the cost on a release.

**Tier 2 is release-only, and on wherever a PGO workload exists**: `scripts/pgo-workload.sh` in the repo, or `build.rust.optimize.pgo.workload_cmd`. `pgo.enabled: false` turns it off. PGO/BOLT add about 30 min per arch, and a bad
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
[target.'cfg(target_os = "linux")'.dependencies]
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
#[cfg(all(feature = "jemalloc", target_os = "linux"))]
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

## Which crates go to crates.io

A workspace with no default binary publishes every crate that leaves `publish` unset or names `crates-io`. One with a default `[[bin]]` counts as an application and publishes no crate, unless a manifest says otherwise:

```toml
[package]
name = "cargo-thing"
publish = ["crates-io"]
```

Those crates go to crates.io by name and the rest stay out. The binaries still go wherever `release.destinations.binaries` says. A `[[bin]]` with `required-features` doesn't count as a default binary.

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

`build.rust.cpu_floor` builds x86_64 Linux at `-C target-cpu=x86-64-v3 -C target-feature=+pclmulqdq` in every Rust stage. That's AVX2, BMI2, FMA and carry-less multiply, the SIMD paths sonic-rs picks at compile time. The binary then needs Intel Haswell (2013) or AMD Excavator (2015) and later, EPYC 7001 (2017) on servers. A VM needs a CPU type that passes AVX2 through: `host`, `x86-64-v3`, or VMware EVC at Haswell or later, never the default `kvm64` or `qemu64`.

The default, `enabled: auto`, turns it on only where `Cargo.lock` has a `scalo` package, because scalo's guard prints the refusal the check expects. A crate without scalo builds for any x86_64 CPU with no config. `enabled: true` floors every repo, and `enabled: false` turns it off for a scalo app too:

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
- A crate with no scalo dependency can't use the macro, so `auto` leaves it unfloored. One that sets `enabled: true` prints the refusal line below and exits 1 on its own, or sets `check: warn`. The check's error names these options for such a crate.

## CPU floor check

- The build checks each packaged floor binary under `qemu-x86_64`. On `-cpu Westmere` it must exit 1 with scalo's `This build needs an x86-64-v3 CPU with PCLMULQDQ:` line, and on `-cpu Haswell` it must run without SIGILL. CI installs `qemu-user` from apt when it is missing, and a local build without it skips the check with a warning.
- qemu-user runs the host's own loader and libc, and on an amd64v3 userland (GitHub's `ubuntu-26.04` runner) those die under `-cpu Westmere` before the binary starts. So the check first runs the host's libc there. When that fails, the check fetches the baseline build of each package that owns one of the binary's libraries with `apt-get -o APT::Architecture-Variants=`, and runs under `qemu-x86_64 -L` against it. If the baseline libc fails too, the build fails as "harness invalid", not as the binary's fault.
- That runner's `crt1.o` marks every glibc binary linked there "x86 ISA needed: x86-64-v3", and glibc 2.33 or later refuses a marked binary on an older CPU before scalo's check runs. Older glibc ignores the mark, so the check runs a copy without `.note.gnu.property`, the case where only scalo's message stands between the user and a SIGILL. `check: warn` reports a failure without failing the build, and `check: disabled` skips it.
- Opting out on that runner can still give a v3 `-gnu` binary: it inherits the `crt1.o` mark unless stripping drops it, and gcc compiles C dependencies with `-march=x86-64-v3`. The build warns. A stripped pure-Rust binary comes out baseline, so check with `readelf -n` and `qemu-x86_64 -cpu Westmere`. A musl target is unaffected.

---

## Kani proofs

A repo with Kani harnesses gets a `Kani` job. A release run proves them, and so does a push to main unless it changes only docs. A PR and a merge queue compile them with `cargo kani --only-codegen` and prove nothing, so one that no longer builds fails there. Plan looks for `#[kani::proof]` or `cfg(kani)` under a crate's `src` or `tests`, or a `[package.metadata.kani]` or `[workspace.metadata.kani]` table. A repo with none gets no job and installs nothing.

The job runs `hyperi-ci run kani`. It installs the pinned `kani-verifier` (versions.yaml), checks the verifier bundle's sha256, and runs `cargo kani`. It adds `--workspace` in a workspace, and `--tests` where a harness is under `tests/`, because Kani skips those otherwise and still exits 0. Where the manifest's Kani `flags` name a `package`, `workspace` or `tests`, the manifest decides. A failed harness blocks the release. `quality.rust.kani: warn` reports it and passes, and `disabled` skips the job's work.

Kani reads its features and options from Cargo.toml, so a harness behind a feature needs no hyperi-ci setting. It reads the Cargo.toml the job runs in, so a workspace sets `[workspace.metadata.kani]` in the root one:

```toml
[package.metadata.kani]
flags = { features = "spool,transport-udp" }
unstable = { stubbing = true }
```

## References

- [`rust-tier2.md`](rust-tier2.md) - the Tier 2 opt-in, workload script contract, skipping it for one run, and opting out
- [`rust-release-verification.md`](rust-release-verification.md) - the dispatch timeline, the grep markers that prove a tier applied, and what a release costs
- [`rust-troubleshooting.md`](rust-troubleshooting.md) - symptom-to-fix tables and the canary lessons
- [`rust-local-dev.md`](rust-local-dev.md) - per-project target dirs, sccache, mold, parallelism on your own machine
- [`rust-python-bindings.md`](rust-python-bindings.md) - maturin wheels, which stay off the CPU floor
- [`rust-bench.md`](rust-bench.md) - instruction counts, the `bench:` block and the before/after bench table
- [`rust-bench-reads.md`](rust-bench-reads.md) - what each bench read must meet before its arm is judged
- [`rust-bench-verdicts.md`](rust-bench-verdicts.md) - how a bench row gets its verdict, and the baseline
- [`pgo-bolt.md`](../runtime/pgo-bolt.md) - how to write a good PGO workload script
- [`templates/pgo-workload/`](../../templates/pgo-workload/) - reusable workload skeletons
- [`onboarding.md`](../migration/onboarding.md) - general onboarding to hyperi-ci
