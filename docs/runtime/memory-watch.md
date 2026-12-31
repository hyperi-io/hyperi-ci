# Memory watch

A hosted runner's tests share a cgroup with the runner agent, and the public pool gives them swap up to twice RAM ([runners.md](runners.md#the-public-pool)). Tests thrashing that swap starve the agent. GitHub then reports "The hosted runner lost communication with the server" and keeps no log of the step.

`test.memory_watch` fails the stage before that, so the log stays. It watches the Rust test command and each Python binding's wheel build and pytest run, on Linux only. The default `auto` turns it on for a free GitHub-hosted runner and leaves it off elsewhere:

```yaml
test:
  memory_watch:
    enabled: auto   # true, false or auto
    abort_stall_percent: 50   # 0 logs and never stops
    abort_after_samples: 4
    abort_below_available_percent: 20   # 100 counts the stall alone
    abort_min_anon_refault_mib: 1
```

Every 30s it logs:

```text
memory watch 90s: 1.2 GiB available, swap 6.3 GiB used, full stall 62%, refaults 48211 anon, 9032 file, cpu wait 71%, io stall 3%, disk 9.1 GiB free; largest: <5 processes by RSS>
memory watch 90s: running <8 tests, longest-running first>
```

Available is the smaller of the host's `MemAvailable` and the cgroup's headroom under its `memory.max` or `memory.high`. The host figure counts page cache as free and `memory.high` counts it as used, so a throttled cgroup stalls with the host figure high.

Full stall is the share of the interval every task in the cgroup was waiting on memory (PSI "full"), read from the cgroup's `memory.pressure`. A kernel without PSI logs `no PSI` and never stops.

Refaults are the pages the cgroup faulted back in over the interval, from `workingset_refault_anon` and `workingset_refault_file` in its `memory.stat`. Anon pages come back from swap, so a climb there is thrash. File pages come back from disk, and a climb there alone is page-cache reclaim, which a link step under rust-lld stalls on with swap flat.

CPU wait and IO stall are the whole machine's, from `/proc/pressure`: the share of the interval some task waited for a CPU, and every task waited on the disk. They never stop a run. They are there for a lost runner whose last line shows memory to spare.

A stalled heartbeat counts toward a stop only when both hold:

- at least `abort_min_anon_refault_mib` of anon pages came back over the interval. At 100 `abort_below_available_percent` this is what separates a thrash from a link step: a rust-lld link has stalled at 100% with 13 GiB available and 9.5 MiB of anon refaults a heartbeat. A kernel before 5.9 has no split counters, logs `refaults unknown` and counts on the stall alone
- available memory is under `abort_below_available_percent` of the memory limit, the smaller of the cgroup limit and total RAM. Direct reclaim and compaction stall tasks with plenty free. An unknown limit counts on the stall alone

After `abort_after_samples` heartbeats in a row that count, the watch SIGTERMs the watched command and everything under it. A heartbeat later it SIGKILLs anything left, and the stage fails naming the setting. The defaults stop a run after 2 minutes with tasks stalled half the time, which a healthy run never reaches.

The second line names the tests nextest is running. `cargo test` runs its tests as threads of one process, so it names none. A heartbeat stalled past `abort_stall_percent` skips the line, because reading the names can stall too.

On a GitHub-hosted runner each line also goes to `$RUNNER_TEMP/hyperci-test-record.txt` with its time, after a first line naming the CPU, memory and runner image. The Rust Test job uploads that file every 30 seconds for 5 minutes, then every two minutes up to an hour, as the artifacts `runner-record-rust-<job id>-a` and `-b`. After a lost runner, read the newer of the two:

```bash
gh run download <run-id> --pattern 'runner-record-*'
```

They expire after 3 days.
