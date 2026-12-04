# Runners and the build environment

CI runs on GitHub-hosted runners or self-hosted ARC runners (Actions Runner Controller on the DevEx RKE2 cluster). What the ARC image holds and how apt dependencies reach it is [runner-image.md](runner-image.md). Rebuilding it and redeploying the scale sets is [arc-operations.md](arc-operations.md).

## Runner policy

- A public repo runs every job on GitHub's free runners: `ubuntu-latest` and `ubuntu-26.04-arm`, 4 CPUs and 15.6 GiB each.
- A private repo runs x64 on ARC, which is never billed. Setting `GH_RUNNER_MODE=free` on the repo moves it to GitHub-hosted runners, billed at 2 vCPU and 8 GB.
- A pull request from a fork always runs free, whatever `runner-mode` says, so outside code never reaches ARC.
- arm64 always runs on `ubuntu-26.04-arm`. ARC has no arm64 nodes, and an arm64 build never runs under emulation on an x64 runner. The container stage refuses one in CI.
- Every build ships x64 and arm64 by default: binaries, packages and GHCR images (`release.container.platforms` lists `linux/amd64` and `linux/arm64`). Single-arch is a project exception.
- A public repo whose build outgrows a free runner, or the 6-hour job limit, moves to ARC with `runner-mode: self-hosted`. Every ARC set but the two 4-CPU ones scales to zero, so the big runners hold no RAM until a job asks for one.
- The default is right for nearly every repo, so a new repo sets nothing. No org-wide `GH_RUNNER_MODE` is set. A `runner-mode`, a `runner-*` input or a `runs-on` label in a repo marks an exception, with its reason on the same line. The org's `GH_RUNNER_*` variables pick the ARC size per language in self-hosted mode and are not exceptions.

hyperi-ci's own workflows follow the same rule. Their x64 jobs run on `GH_RUNNER_DEFAULT` (`GH_RUNNER_PYTHON` for CI) while the repo is private, and on `ubuntu-latest` while it's public.

Taking every caller private together, and back, is [lockdown.md](lockdown.md).

The org has 60 concurrent GitHub-hosted jobs on its plan, shared by every repo. Each Rust Build's runner-fit record (below) says whether its runner is the right size.

## Runner modes

| Mode | Runners | Cache | Toolchain |
|---|---|---|---|
| `self-hosted` | ARC runners on the DevEx RKE2 cluster for x64, `ubuntu-26.04-arm` for arm64 | persistent NFS sccache/ccache | pre-baked in the runner image |
| `free` | GitHub-hosted `ubuntu-latest` and `ubuntu-26.04-arm` | none between runs | installed per job by `setup-runtime` |

Plan resolves the mode once, in `predict-version`'s `runner_mode.py`, and every later job reads its `runner-mode` output. The caller's `runner-mode` input wins, then `GH_RUNNER_MODE`. With neither set, a public repo runs free and a private or internal one self-hosted. Visibility comes from the event payload, else the repositories API. A repo whose visibility cannot be read runs self-hosted. Plan and Commit messages start before the mode exists, so they read the payload's visibility themselves, and a payload with no repository lands them on `GH_RUNNER_DEFAULT`.

In `free` mode each Rust Quality, Test and Build job adds a swap file in `$RUNNER_TEMP` before cargo runs. It brings swap up to twice the runner's RAM, at most 32 GiB and at most a quarter of the free disk, so a build that outgrows 15.6 GiB runs slower instead of being killed. The `cargo jobs:` log line and the runner-fit record carry the swap size. Other modes never add swap.

A job fits its runner when it has no OOM kills and its full memory stall is under about 1% of its time. Both are on every phase line. `memory.peak` is no guide, because it counts page cache, which a Rust build fills to the limit.

Resolution, highest wins:

```mermaid
flowchart TD
    A["inputs.runner-mode (ci.yml)"] -->|set| R{"mode == free?"}
    B["vars.GH_RUNNER_MODE"] -->|else| R
    V["repo visibility: public = free"] -->|else| R
    R -->|yes| F["ubuntu-latest"]
    R -->|no| J["inputs.runner-JOB"]
    J -->|unset| L["vars.GH_RUNNER_LANG"]
    L -->|unset| D["vars.GH_RUNNER_DEFAULT"]
    D -->|unset| U["ubuntu-latest"]
```

**The org variables are the SSoT for runner selection.** GitHub evaluates `runs-on` before any of our code runs, so no file in this repo can be consulted at selection time. Change a runner with `gh variable set`, not a commit:

```bash
gh variable list --org hyperi-io          # what is set now
gh variable set GH_RUNNER_RUST --org hyperi-io --body arc-native-16x32
```

A repo overrides the org default with a repo-level variable of the same name, or per job with the `runner-quality` / `runner-test` / `runner-build` / `runner-build-arm64` workflow inputs, which only self-hosted mode reads.

The chain each job takes:

| Job | Chain | Why |
|---|---|---|
| Quality, Test, Build | `free` -> `runner-<job>` input (or `test-matrix` for Test) -> `GH_RUNNER_<LANG>` -> `GH_RUNNER_DEFAULT` -> `ubuntu-latest` | needs the language toolchain |
| Rust Quality | `free` -> `runner-quality` input -> `GH_RUNNER_RUST_QUALITY` -> `GH_RUNNER_RUST` -> `GH_RUNNER_DEFAULT` -> `ubuntu-latest` | fits `arc-native-8x16`, leaving 16x32 to Build |
| Rust Test | `free` -> `test-matrix` or `runner-test` input -> `GH_RUNNER_RUST_TEST` -> `GH_RUNNER_RUST` -> `GH_RUNNER_DEFAULT` -> `ubuntu-latest` | fits the free runner's 16 GB, so `arc-native-8x16`, leaving 16x32 to Build |
| Plan, Commit messages | explicit `free`, or no explicit mode and a public payload -> `ubuntu-latest`, else `GH_RUNNER_DEFAULT` | start before Plan resolves the mode. Need only git, python3 and uv |
| Gate, release tail (x64) | `free` -> `GH_RUNNER_DEFAULT` -> `ubuntu-latest` | need only uv. The tail takes Plan's mode as its `runner-mode` input |
| arm64 build legs and parity build | `free` -> `ubuntu-26.04-arm`, else `runner-build-arm64` input -> `ubuntu-26.04-arm` | the parity build skips PGO and BOLT, so it takes the same runner |
| arm64 container leg | `ubuntu-26.04-arm` | arm64 images build natively, never under emulation on x64 |

Plan reads `.hyperi-ci.yaml` inside the `predict-version` composite, which runs every config reader under `uv run --with pyyaml` (version: `tools.pyyaml` in `versions.yaml`). No image needs PyYAML or yq. A config that exists and cannot be read raises a `::warning::` naming the file, and its settings take their defaults.

If uv cannot install or cannot fetch PyYAML, the readers fall back to the runner's python3 with a `config readers` warning. A registry outage degrades Plan to defaults rather than failing it.

## The runner vocabulary

The self-hosted fleet is ARC scale sets on two axes:

| Axis | Value | Meaning |
|---|---|---|
| type | `vanilla` | stock runner + internal CA + docker CLI + uv. Fast start. |
| type | `native` | vanilla plus the compiler estate - rustup stable and nightly, the cargo tools, Go, Node, LLVM, the distro gcc, and the shared sccache/crate cache. |
| type | `debian` | vanilla on Debian Trixie, for .deb builds, which have to happen on the distro they target. No toolchain. |
| size | `4x8` | 4 CPUs and 8 GiB |
| size | `8x16`, `16x32` | the steps up, 2 GiB a CPU |

**A job addresses a scale set as `arc-<type>-<CPU>x<GiB>`**, for example:

| Label | Use |
|---|---|
| `arc-vanilla-4x8` | what a repo gets when it asks for nothing |
| `arc-vanilla-16x32` | grunt without the compiler estate |
| `arc-native-4x8` | a hyperi-ci project that is not Rust: it wants the toolchain, not sixteen cores to run ruff |
| `arc-native-16x32` | Rust |
| `arc-debian-4x8` | .deb packaging |

All nine type and size pairs exist. Each set also answers its `arc-<type>-<N>cpu` name. The deployed matrix is in hyperi-infra `ansible/playbooks/k8s-arc-runners.yml`.

ARC registers a set's labels with GitHub only when it creates the set. A label added to a set that is then upgraded in place never routes, so a label change means recreating the set, then running one job on the label before any variable points at it. **A `runs-on` value that no set answers to queues SILENTLY**, with the listener reporting `assigned job=0`. It does not fail, it waits.

The native image is about 21 GB, so prefer a vanilla set when nothing in the compiler estate is needed.

## Self-hosted runner tiers

The hyperi-infra manifests are the SSoT, including each set's `maxRunners`. Sizing as read from the live AutoscalingRunnerSets on 2026-10-31:

| Tier | CPUs | RAM | Typical use |
|---|---|---|---|
| 4x8 | 4 | 8Gi | lint, test, publish, tag; Python / Node.js builds, small Rust crates |
| 8x16 | 8 | 16Gi | medium Rust builds, integration tests |
| 16x32 | 16 | 32Gi | large Rust release builds, ClickHouse |

There is no 2-CPU tier. Each runner also requests `hyperi.io/arc-mem-gi` equal to its memory, against a 96 per node, so at most three 16x32 runners fit on one node.

cargo starts one rustc per CPU whatever the memory. So every Rust stage caps `CARGO_BUILD_JOBS` at the memory limit over `build.rust.memory_per_job_gib` (default 2). That gives 16 jobs on 16x32, 8 on 8x16 and 4 on 4x8. A workspace with multi-GiB crates raises it. `free` mode plans at least `build.rust.free_memory_per_job_gib` (default 4), so a 15.6 GiB runner gets 3 jobs. Its coverage run plans `build.rust.free_coverage_memory_per_job_gib` (default 6) and gets 2.

The limit comes from the tightest cgroup v2 `memory.max` or `memory.high` (past `memory.high` the kernel throttles the cgroup), then cgroup v1 `memory.limit_in_bytes`, then total RAM, and the stage log names the source. `build.rust.jobs: <n>` fixes the count. `CARGO_BUILD_JOBS` already in the environment is never touched, and a cargo-config `[build] jobs` is left alone unless `build.rust.jobs` is set.

Every Rust Build writes `runner-fit.json` at the project root and a table to the job summary. `rust-ci.yml` uploads it as `runner-fit-<os_arch>`, 30 days, apart from `dist/`. It is written only when the workflow names the runner through `HYPERCI_RUNNER_LABEL`, so a local build leaves no file. A failed Build writes one too.

It holds the arch, runner label, CPU model, CPU budget, memory limit and its source, the cargo jobs, the phases (name, seconds, memory peak) and the total. Per-job peak is the highest memory peak divided by the cargo jobs.

The verdict advises and never changes a runner or fails a Build. The `build.rust.runner_fit` tunables set it:

- `status` is `tight` when the peak leaves less than `min_headroom` of the limit free, `fits` otherwise, and `unknown` when the peak or the limit is missing or the `build.rust.runner_fit` block is malformed.
- `recommended` is the first profile in `profiles` order, for this arch, with a CPU for each cargo job the build ran (at least `min_jobs`) and the memory for that many jobs at the per-job peak with `min_headroom` free. A build that used every CPU is never told to move to fewer. Order the profiles cheapest first.
- `move` is true when that differs from the runner used, and `move_reason` says how.
- A per-job peak more than `per_job_drift` off `build.rust.memory_per_job_gib`, as a fraction (0.25 is 25%), adds a note naming both.

One command tables a fleet round, the newest run with a record per repo, from each repo's latest 20 runs:

```bash
hyperi-ci runner report dfe-loader dfe-receiver   # bare names are hyperi-io/
hyperi-ci runner report hyperi-io/dfe-loader --run 123 --json
```

## Split-runner multi-arch

Multi-arch builds use a native runner per architecture:

| Arch | Runner | Source var |
|---|---|---|
| x86_64 (amd64) | `ubuntu-latest` in free mode, else ARC | `GH_RUNNER_RUST` / `GH_RUNNER_DEFAULT`, `runner-build` input |
| aarch64 (arm64) | GitHub `ubuntu-26.04-arm` | `runner-build-arm64` input in self-hosted mode |

Each leg builds its own arch, so no build cross-compiles (see [No cross-compilation](#no-cross-compilation)).

The arm64 leg is added on every run that builds at all, when `run-build` is true (`rust-ci.yml`, *Generate build matrix*). The release channel plays no part, so arm64 code runs before the run meant to ship it (issue #249).

| Run | Architectures |
|---|---|
| PR with `branch-build`, or a validate-only dispatch | x64 + arm64 |
| release run (`Release: true` trailer, or a release dispatch) | x64 + arm64 |
| release-worthy push to main, no trailer | arm64 only |
| `chore:` / `docs:` push to main | nothing builds |

The arm64-only row is the parity check (`run-arm64-check`). A merge that WILL ship gets its arm64 leg compiled while a regression is still attributable, and nothing is published. `build.rust.arm64_on_main: false` opts out.

`build.rust.targets` in `.hyperi-ci.yaml` narrows the matrix to the listed targets. A project whose release build fits no arm64 runner lists `x86_64-unknown-linux-gnu` alone and ships amd64. The legs do not fail fast, so one dying leaves the other's artefact in place.

### Windows and macOS

A Rust project ships Windows or macOS binaries by listing the target in `build.rust.targets`. Nothing builds them otherwise, and a Linux leg still builds beside them. Each runs on a GitHub-hosted runner whatever the runner mode. The Windows leg alone moves to the label in the `GH_RUNNER_WINDOWS` variable, such as `windows-latest` or a self-hosted Windows label. The table lives in `src/hyperi_ci/build_targets.py`.

| Target | Runner | Shipped as |
|---|---|---|
| `x86_64-pc-windows-msvc` | `windows-2025` | `<bin>-windows-amd64.exe` |
| `aarch64-apple-darwin` | `macos-26` | `<bin>-darwin-arm64` |
| `x86_64-apple-darwin` | `macos-26-intel` | `<bin>-darwin-amd64` |

- The `build-os` job builds them plain on every run, GA releases included. PGO and BOLT run on Linux only.
- jemalloc does not build for msvc, so a Windows leg takes `mimalloc` when the repo declares that feature, else the system allocator ([languages/rust.md](../languages/rust.md)).
- The Test job adds one leg per runner. That leg runs clippy before the tests, because the Linux Quality job never compiles `cfg(windows)` or `cfg(target_os = "macos")` code. On a private repo a GitHub-hosted leg skips PRs and branch pushes.
- `test.rust.<windows|macos>` sets that leg's `features`, beating `test.rust.features`. `mode: clippy` lints and runs no tests. `build.rust.<windows|macos>.features` does the same for `build-os`.

  ```yaml
  test:
    rust:
      windows: {features: [config, http], mode: clippy}
  ```

- The binaries reach the GitHub Release and R2 beside the Linux ones, never a container image.
- Signing and installers (Authenticode, MSI, notarisation) stay in the consumer repo, through `release.assets` or its own step.
- GitHub bills a private repo's Windows and macOS minutes at a higher rate than Linux.
- Any other non-Linux triple (Windows arm64, musl) gets a Plan warning and no leg.

Go builds native per arch too. Python wheels and TypeScript are arch-independent and use one runner.

## Build cache (Rust, C/C++)

Compilation caches persist across ephemeral runner pods on a shared NFS-backed PersistentVolume.

| Variable | Value | Purpose |
|---|---|---|
| `SCCACHE_DIR` | `/mnt/cache/sccache` | sccache compilation cache (NFS) |
| `RUSTC_WRAPPER` | `sccache` | route rustc through sccache. The profile-use PGO and BOLT steps set `""`, because sccache loses a reply carrying a crate's missing-profile warnings and cargo waits forever |
| `CCACHE_DIR` | `/mnt/cache/ccache` | C/C++ cache (NFS) |
| `CARGO_INCREMENTAL` | `0` | incompatible with sccache. The `cargo llvm-cov` test run sets `1`, because with it off llvm-cov reports "mismatched data" for cross-crate-inlined functions. That run also sets `RUSTC_WRAPPER=""` |
| `CARGO_REGISTRIES_CRATES_IO_PROTOCOL` | `sparse` | faster registry metadata |
| `LDFLAGS` | `-fuse-ld=mold` | mold linker in place of ld.bfd |

Package-manager metadata caches (Cargo registry, uv, pip, npm) use local `emptyDir` volumes, because metadata-heavy I/O is slow over NFS. The NFS cache is disposable: losing it costs slower first builds, which is why it mounts `async`.

Of the language workflows, only `python-ci.yml` sets `enable-uv-cache` on the `setup-runtime` composite. The others use uv only to run `uvx hyperi-ci`.

Rust `target/` persists in the pod `emptyDir` across a job's steps. The PV/PVC, Dockerfile and Ansible live in hyperi-infra (`k8s/`, `containers/arc-runner/`, `ansible/`). Runners are ephemeral, one job per pod, and scale to zero when idle.

## No cross-compilation

The Rust build compiles only the host's own target. A target for another arch fails the build in CI, where it means a leg landed on the wrong runner, and is skipped with a warning locally. Why the sysroot path went: [lessons.md](../lessons.md#rust-cross-compilation).
