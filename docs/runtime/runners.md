# Runners and the build environment

CI runs on three providers: GitHub-hosted runners, self-hosted ARC runners (Actions Runner Controller on the DevEx RKE2 cluster) and Namespace. What the ARC image holds and how apt dependencies reach it is [runner-image.md](runner-image.md). Rebuilding it and redeploying the scale sets is [arc-operations.md](arc-operations.md).

## The path

A repo that sets nothing lands on the right runner from its visibility, the job's platform and the job's size. Overrides are the exception.

| Repo | Linux x64 | Linux arm64 | Windows | macOS |
|---|---|---|---|---|
| Private or internal | ARC | Namespace | Namespace | Namespace |
| Public, or a PR from a fork | GitHub free | GitHub free | GitHub free | GitHub free |

These are the labels each pool and size resolves to, from [`runners.json`](../../src/hyperi_ci/config/runners.json). A test fails when this table and the file differ.

| Pool | Platform | light | small | medium | large |
|---|---|---|---|---|---|
| private | linux-x64 | arc-vanilla-4x8 | arc-native-4x8 | arc-native-8x16 | arc-native-16x32 |
| private | linux-arm64 | nscloud-ubuntu-24.04-arm64-4x8 | nscloud-ubuntu-24.04-arm64-4x8 | nscloud-ubuntu-24.04-arm64-8x16 | nscloud-ubuntu-24.04-arm64-16x32 |
| private | windows-x64 | nscloud-windows-2022-amd64-8x16 | nscloud-windows-2022-amd64-8x16 | nscloud-windows-2022-amd64-8x16 | nscloud-windows-2022-amd64-8x16 |
| private | macos-arm64 | nscloud-macos-tahoe-arm64-6x14 | nscloud-macos-tahoe-arm64-6x14 | nscloud-macos-tahoe-arm64-6x14 | nscloud-macos-tahoe-arm64-6x14 |
| public | linux-x64 | ubuntu-24.04 | ubuntu-24.04 | ubuntu-24.04 | ubuntu-24.04 |
| public | linux-arm64 | ubuntu-24.04-arm | ubuntu-24.04-arm | ubuntu-24.04-arm | ubuntu-24.04-arm |
| public | windows-x64 | windows-2025 | windows-2025 | windows-2025 | windows-2025 |
| public | macos-arm64 | macos-26 | macos-26 | macos-26 | macos-26 |

- A private repo never runs on a billed GitHub runner. A billed label in a private run needs `"allow_paid": true` in that repo's override, else Plan fails before any billed job starts.
- A fork PR always takes the public pool and ignores every override, so outside code never reaches ARC or Namespace.
- Public Linux runs Ubuntu 24.04, the ARC image's distro. 26.04's glibc start files are marked x86-64-v3, so a release binary linked there can refuse a pre-Haswell CPU. Both are 4 vCPU, 16 GB and free on a public repo.
- arm64 never runs under emulation on an x64 runner. The container stage refuses one in CI.
- Every build ships x64 and arm64 by default: binaries, packages and GHCR images (`release.container.platforms` lists `linux/amd64` and `linux/arm64`). Single-arch is a project exception.

Taking every caller private together, and back, is [lockdown.md](lockdown.md). The org has 60 concurrent GitHub-hosted jobs on its plan, shared by every repo.

## Sizing a job

The map sizes each job for its work, never larger. When a job doesn't fit:

1. Read its runner-fit record (below). OOM kills or a full memory stall over about 1% of the job's time mean it doesn't fit.
2. Rework the job first: fewer cargo jobs, a split test run, a lighter feature set.
3. A private repo still short takes a larger size through its override. A bigger runner finishing sooner usually costs about the same.
4. A public repo still short moves the named jobs to private-pool labels through its override, which the org admin approves. Fork PRs keep the free runners.

## The runner map

Every runner label lives in [`src/hyperi_ci/config/runners.json`](../../src/hyperi_ci/config/runners.json), and workflows read its copy in the JSON org variable `HYPERCI_RUNNERS`. It is a variable because GitHub evaluates `runs-on` before any of our code runs, and an expression can read JSON with `fromJSON`. Moving a job to another provider is a reviewed edit to the file, then `hyperi-ci runner sync`, not a release. hyperi-ci's CI fails while the variable differs from the file, and tests hold the file to the policy above.

```json
{
  "private": {
    "linux-x64": {"light": "arc-vanilla-4x8", "small": "arc-native-4x8", "medium": "arc-native-8x16", "large": "arc-native-16x32"},
    "linux-arm64": {"light": "nscloud-ubuntu-24.04-arm64-4x8", "...": "..."},
    "windows-x64": {"...": "..."}, "macos-arm64": {"...": "..."}
  },
  "public": {"linux-x64": {"light": "ubuntu-24.04", "...": "..."}, "...": "..."},
  "jobs": {
    "default": "light",
    "rust": {"quality": "medium", "test": "medium", "build": "large", "build-arm64": "large", "check-arm64": "large"},
    "python": {"quality": "small", "test": "small", "build": "small"}
  }
}
```

- A pool maps a platform to sizes, and a size to a label. `private` and `public` serve CI runs.
- A size is any name `jobs` uses. A job takes `jobs.<language>.<job>`, else `jobs.default`, and every platform the job runs on must carry that size or Plan fails naming the missing entry.
- The language keys are `rust`, `python`, `golang` and `typescript`. IaC runs one job at `jobs.default`.
- `static-libs.yml` is the one workflow that names labels: it pins `ubuntu-24.04` and `ubuntu-24.04-arm`, the oldest distro the suite supports, so its archives link on any host.
- A private run fails when a label it resolves is GitHub-hosted (`ubuntu-*`, `windows-*`, `macos-*`). `hyperi-ci runner sync --check` holds the org map itself to the same rule.
- A workflow that calls `predict-version` itself and sets its own `runs-on` leaves the composite's `language` input empty. Plan then skips the map and its `runners` outputs stay empty.

```bash
hyperi-ci runner sync --check   # name each entry the variable has wrong, and a visibility other than all
hyperi-ci runner sync           # write the file to the variable, visible to all repos (org admin)
```

## Which pool

Repo visibility picks the pool, and nothing else does. A public repo and a fork PR take `public`, a private or internal repo `private`. Plan resolves it once, in `predict-version`'s `runner_mode.py`, from the event payload, else the repositories API. A repo whose visibility can't be read runs private.

Plan's `runner_labels.py` then resolves every job's label and hands them on as Plan's `runners` output, which the release tail takes as its `runners` input. Plan, Commit messages and Gate's fallback start before that output exists, so their `runs-on` reads `<pool>.linux-x64.light` itself, from the caller's `runners-override` input, else the map. With the map unset, a private run of ours has an empty `runs-on`, and GitHub fails the job at startup without billing it.

### Contributors' forks

GitHub gives a pull request from a fork no org variables or secrets, and a contributor's own fork has neither. A public run with no map takes the `public` labels hyperi-ci ships, so both run on GitHub's free runners.

Syncing a fork can push our release commit to it. A run in a fork tests and releases nothing, unless the repo declares `classification: fork`.

### Repos outside our org

A repo in another account needs no runner map. Every run takes the `public` labels, a private repo's too, and GitHub bills that repo's owner for a private run. To use your own runners, set `HYPERCI_RUNNERS` to a map with both pools. The ban on billed runners covers our org alone.

### A workflow hyperi-ci doesn't generate

Any other job reads the map with this expression, swapping the platform (`linux-x64`, `linux-arm64`, `windows-x64`, `macos-arm64`) and the size:

```yaml
runs-on: ${{ fromJSON(vars.HYPERCI_RUNNERS || '{"public":{"linux-x64":{"light":"ubuntu-24.04"} } }')[(github.event.pull_request.head.repo.fork || github.event.repository.visibility == 'public' || (github.repository_owner != 'hyperi-io' && !vars.HYPERCI_RUNNERS)) && 'public' || 'private']['linux-x64'].light }}
```

An event with no repository in its payload lands on the private pool, which is never billed. A label that has to stay fixed carries a trailing `# runner-literal: <why>` comment, the one exception the workflow lint accepts.

| Job key | Platform | Jobs |
|---|---|---|
| `default` | `linux-x64` | Plan, Commit messages, Gate, release tail, amd64 container leg |
| `quality`, `test`, `build` | `linux-x64` | Quality, Linux Test, x64 Build |
| `build-arm64` | `linux-arm64` | arm64 build leg |
| `check-arm64` | `linux-arm64` | arm64 parity build, which skips PGO and BOLT |
| `container-arm64` | `linux-arm64` | arm64 container leg, built natively |
| `windows-x64`, `macos-arm64` | the same | Windows and macOS build and test legs, at the `build` size |

## Overrides

- The repo variable `HYPERCI_RUNNERS_OVERRIDE` is merged over the org map key by key, so it names only what changes: `gh variable set HYPERCI_RUNNERS_OVERRIDE --repo hyperi-io/<repo> --body '{"jobs":{"rust":{"test":"large"}}}'`.
- `"allow_paid": true` counts only in the override.
- A caller's `runners-override` input beats the repo variable.
- A fork PR ignores both overrides. Its own workflow files can still name any runner, so read the PR's changes under `.github/` before you approve its run.
- The `runner-mode`, `runner-default`, `runner-quality`, `runner-test`, `runner-build`, `runner-build-arm64`, `runner-arm64-check` and `test-matrix` inputs are no longer declared by the language workflows, and `config/retired-interfaces.yaml` records each removal. No `GH_RUNNER_*` variable is read.

### Canary routing

The runner-image canary sends one fixture run to the scale set under test through the fixture's `runners-override` dispatch input, never a repo variable. Every Linux x64 size names that set:

```bash
gh workflow run ci-test-python-app.yml --repo hyperi-io/hyperi-ci-test \
  -f runners-override='{"private":{"linux-x64":{"light":"<set>","small":"<set>","medium":"<set>","large":"<set>"}}}'
```

Only that run moves. Once the canary passes, the map entry changes and `hyperi-ci runner sync` publishes it.

## Enforcement

- Tests hold `runners.json` to the path: private Linux x64 is `arc-*`, the other private platforms are `nscloud-*`, public is GitHub-hosted, and no billed label sits outside the public pool. Another test holds the label table above to the file.
- hyperi-ci's CI fails while `vars.HYPERCI_RUNNERS` differs from the file (`hyperi-ci runner sync --check`).
- `hyperi-ci check` lints every workflow (`quality.runner_rules`, blocking, not capped by `quality.iac`): a `GH_RUNNER_*` read, `repository.private &&`, a `*-latest` label or a self-hosted label without a `# runner-literal:` reason is a finding.

## The public pool

Each Rust Quality, Test and Build job in the public pool adds a swap file in `$RUNNER_TEMP` before cargo runs. It brings swap up to twice the runner's RAM, at most 32 GiB and at most a quarter of the free disk, so a build that outgrows 15.6 GiB runs slower instead of being killed. The `cargo jobs:` log line and the runner-fit record carry the swap size. The private pool never adds swap.

GitHub hosts some of these runners on AWS, where swapping to a file [freezes the whole machine](https://github.com/actions/runner-images/issues/15576) and the job is lost with its log. There the jobs add zram instead, compressed swap held in memory. It brings swap up to the size of the RAM, half what a swap file gives, and the pages it holds still take some.

A job fits its runner when it has no OOM kills and its full memory stall is under about 1% of its time. Both are on every phase line. `memory.peak` is no guide, because it counts page cache, which a Rust build fills to the limit.

Plan reads `.hyperi-ci.yaml` inside the `predict-version` composite, which runs every config reader in an environment it builds with PyYAML (version: `tools.pyyaml` in `versions.yaml`). No image needs PyYAML or yq. A config that exists and cannot be read raises a `::warning::` naming the file, and its settings take their defaults.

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

## Runner-fit record

Every Rust Build writes `runner-fit.json` at the project root and a table to the job summary. `rust-ci.yml` uploads it as `runner-fit-<os_arch>`, 30 days, apart from `dist/`. It is written only when the workflow names the runner through `HYPERCI_RUNNER_LABEL`, so a local build leaves no file. A failed Build writes one too.

It holds the arch, runner label, CPU model, CPU budget, memory limit and its source, the cargo jobs, the phases (name, seconds, memory peak) and the total. Per-job peak is the highest memory peak divided by the cargo jobs.

The verdict advises and never changes a runner or fails a Build. The `build.rust.runner_fit` tunables set it:

- `status` is `tight` when the peak leaves less than `min_headroom` of the limit free, `fits` otherwise, and `unknown` when the peak or the limit is missing or the `build.rust.runner_fit` block is malformed.
- `recommended` is the cheapest profile, for this arch, with a CPU for each cargo job the build ran (at least `min_jobs`) and the memory for that many jobs at the per-job peak with `min_headroom` free. A build that used every CPU is never told to move to fewer.
- The profiles are the Linux labels in the map pool that holds the build's own label, sized from their `-<cpus>x<gib>` suffix. A label with no suffix, such as `ubuntu-26.04`, is left out. A `profiles` list of `{label, arch, cpus, memory_gib}`, cheapest first, replaces them.
- `move` is true when that differs from the runner used, and `move_reason` says how.
- A per-job peak more than `per_job_drift` off `build.rust.memory_per_job_gib`, as a fraction (0.25 is 25%), adds a note naming both.

One command tables a fleet round, the newest run with a record per repo, from each repo's latest 20 runs:

```bash
hyperi-ci runner report dfe-loader dfe-receiver   # bare names are hyperi-io/
hyperi-ci runner report hyperi-io/dfe-loader --run 123 --json
```

## Split-runner multi-arch

Multi-arch builds use a native runner per architecture:

| Arch | Map entry |
|---|---|
| x86_64 (amd64) | `<pool>.linux-x64`, job key `build` |
| aarch64 (arm64) | `<pool>.linux-arm64`, job key `build-arm64` |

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

A Rust project ships Windows or macOS binaries by listing the target in `build.rust.targets`, beside its Linux legs. Each leg runs on its platform's map entry at the `build` size (`src/hyperi_ci/build_targets.py`).

| Target | Map platform | Shipped as |
|---|---|---|
| `x86_64-pc-windows-msvc` | `windows-x64` | `<bin>-windows-amd64.exe` |
| `aarch64-apple-darwin` | `macos-arm64` | `<bin>-darwin-arm64` |

macOS is Apple Silicon only. Plan fails a repo listing `x86_64-apple-darwin`, naming that rule. Namespace has no Intel Macs, and GitHub retires its Intel macOS images in 2027.

- The `build-os` job builds them plain on every run, GA releases included. PGO and BOLT run on Linux only.
- jemalloc is Linux-only, so a macOS or Windows leg takes `mimalloc` when the repo declares that feature, else the system allocator ([languages/rust.md](../languages/rust.md)).
- The Test job adds one leg per runner. That leg runs clippy before the tests, because the Linux Quality job never compiles `cfg(windows)` or `cfg(target_os = "macos")` code.
- `test.rust.<windows|macos>` sets that leg's `features`, beating `test.rust.features`. `mode: clippy` lints and runs no tests. `build.rust.<windows|macos>.features` does the same for `build-os`.

  ```yaml
  test:
    rust:
      windows: {features: [config, http], mode: clippy}
  ```

- The binaries reach the GitHub Release and R2 beside the Linux ones, never a container image.
- Signing and installers (Authenticode, MSI, notarisation) stay in the consumer repo, through `release.assets` or its own step.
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

Package-manager metadata caches (Cargo registry, uv, pip, npm) use local `emptyDir` volumes, because metadata-heavy I/O is slow over NFS. On arc-native, `UV_CACHE_DIR` is `/home/runner/_work/_uv`. The NFS cache is disposable: losing it costs slower first builds, which is why it mounts `async`.

Of the language workflows, only `python-ci.yml` sets `enable-uv-cache` on the `setup-runtime` composite, and only on GitHub-hosted runners. On ARC an empty per-pod uv cache syncs `ci-test-python-app` in 7-9 s, the same as with the Actions cache restored, and the restore adds 20-30 s to setup. The others use uv only to run `uvx hyperi-ci`.

A GitHub-hosted runner has no NFS cache and no sccache. There, `rust-ci.yml`'s Quality and Test jobs set `SCCACHE_DIR` to `$RUNNER_TEMP/sccache` and restore it from the Actions cache. The Rust stage then installs the versions.yaml sccache (Linux, macOS, Windows x86_64) and sets `RUSTC_WRAPPER`, `CARGO_INCREMENTAL=0` and a 2G `SCCACHE_CACHE_SIZE` (`languages/rust/sccache.py`). It logs `sccache --show-stats` when the stage ends. Only a push to main or beta saves the directory, so a PR reads main's objects and writes none.

Rust `target/` persists in the pod `emptyDir` across a job's steps. The PV/PVC, Dockerfile and Ansible live in hyperi-infra (`k8s/`, `containers/arc-runner/`, `ansible/`). Runners are ephemeral, one job per pod, and scale to zero when idle.

## No cross-compilation

The Rust build compiles only the host's own target. A target for another arch fails the build in CI, where it means a leg landed on the wrong runner, and is skipped with a warning locally. Why the sysroot path went: [lessons.md](../lessons.md#rust-cross-compilation).
