# Rust bench reads

What each read of a [bench table](rust-bench.md) run must meet before its arm is judged. The verdicts are [rust-bench-verdicts.md](rust-bench-verdicts.md).

---

## Run path

Every side is moved to `DIR/running` while it runs, then back. The path a process is given sits in its arguments and environment, and a different one alone can move an instruction count by 2%.

## Fingerprints

Each arm's `observed` or `result` BENCH_ROW carries a `fingerprint` of the input it read, any JSON scalar compared as text. An arm fails when one side's repeats disagree, or when a side reports none. `--allow-no-fingerprint` passes the last case with a status note, for a repo that doesn't emit one yet.

Two sides that report different fingerprints fail the arm only when the fixtures hash and the source's selection tree match across the sides. Otherwise the code that picks the input changed, and the verdict reads `schedule changed: new baseline`. With another difference beside it, the verdict lists both under `incomparable (...)`. Each side's manifest records `selection_trees`, the git tree id per gungraun source of the directory holding its bench target: the crate's directory for a workspace member, `benches/<target>` (or its single file) for the root package. A `command` source's is null, so a mismatch there is always a new baseline.

## Comparable arms

Each bench target writes its static inventory to `<target>-inventory.jsonl` in its gungraun home. The verb removes old ones before a run and reads every one after it. An observed `view_id` that differs from the inventory's fails the run.

The harness sets `diagnosis_n` on every record when `BENCH_N` overrides the counts. Any inventory line or row whose `diagnosis_n` is present and not JSON `false` fails the run before verdicts, with no reads file. The error names `diagnosis_n`, so the run reads as a diagnosis run, not a broken one.

The verb compares each arm's `expect`, `state_digest`, `end_state_digest`, `cold`, `resettable`, `host` and `schedule` across the sides. `expect` is the fixture's expected digest, null when it has none. An observed row's `digest` is the run's sum, which moves with its `n`, so it isn't compared. On a `command` source, a field only one side reports is no difference, because that baseline predates it. A Gungraun arm missing `expect`, `state_digest`, `end_state_digest`, `cold`, `resettable` or a view id on either side reads `inconclusive (<field> unknown on <side>)`. A difference between two reported values makes the arm a new baseline: its verdict reads `incomparable (...): new baseline, owner's disposition` and the run doesn't fail.

`--equivalent ID=PATH` passes the owner's approval of a new expected digest, with the PR's test that the old and new outputs decode to the same records. When `expect` is the arm's only difference, its whole rows compare and read `output changed: equivalent (<verdict>)`, and `equivalent_test` keeps the path. Its net rows stay incomparable. Any other difference keeps the arm a new baseline, and the status names it after `equivalent not applied:`. A sink arm or a first baseline takes no `--equivalent`.

`host` is an object of `hostname`, `cpu_model` and `kernel`, all strings. The verb replaces `hostname` with an id, `host-` and the first 8 hex digits of its SHA-384, before it compares or writes anything. The id is the same on every run, so anyone who guesses a host's name can confirm it. A side with no `host` ran in the same job as the other, so it shares that host. An empty part is one the harness couldn't read, and makes the row inconclusive with no rerun, naming the part: `host unreadable (cpu_model) on before`. An observed row with `cpus` but no `host` is malformed and does the same.

`expect_before` and `expect_after` show both sides' expected digests, and the baseline keeps the AFTER side's in its `expect` column. An older baseline's `digest` column held the run's sum, so it's dropped and `expect` reads empty. `view_id_before` and `view_id_after` show both view ids. A row with no byte view, such as a `command` source, reads `none`, and a Gungraun arm that reports no view id reads empty. When the view ids differ, a net row keeps its verdict with the owner's disposition added, and a whole row reads `not judged`.

## Sink arms

An arm whose output an in-process sink drops names the workload's sink-only arm in `sink_arm` (an inventory or result field). Every row has a `row_kind`. The arm's `whole` row is judged on its raw reads. On an instruction metric it gets a `net` row too, where each read on both sides has the sink arm's read from the same run taken off, because a fixed sink cost shrinks the percentage. The net row names the sink arm in `sink_arm`, and in `net_sink` once committed. The sink-only arm gets one `sink` row a run, however many arms name it and whether or not the baseline requires it.

A net row's `net_floor` takes each arm's larger floor (noise or build), converts both to instructions, sums them and divides by the net count: a 200-instruction arm and a 100-instruction sink at 0.5% each give 1.5 on a net of 100, a 1.5% floor. The win rule and `gate` read that floor on net rows. `noise_floor` and `build_floor` stay the whole arm's. Each arm's committed floor, read from its whole or sink row, feeds its side of the sum. A CPU-time arm gets no net row. A sink arm that is a control, is missing from a run, or reads at or above the arm fails the row.

## Read ticks

Each read's `observed` row carries `cpus`, one entry a pinned CPU: `cpu`, `interval_ticks` (its ticks across the counted interval), `sibling_cpu` and `sibling_busy_ticks`. Both sibling fields are null with no SMT sibling, which skips the sibling check, and the status says so. Any of these makes the row inconclusive, and [an insensitive arm](#insensitive-arms) skips the first two:

- a read under 200 ticks, so raise N until reads span 400 (a sink-only arm is exempt)
- a sibling busy past 1% of the read's ticks or 2 ticks, whichever is larger
- an observed row without `cpus`

A rerun clears that last one only when the harness writes `cpus`. A side where no observed row has them was built with an older harness. An older BEFORE harness leaves that side out of the checks, and its status reads "no tick data". Its instruction rows keep their verdict, and its CPU-time rows read "not judged". An older AFTER harness fails the run until the harness is updated.

A sink-only read under 200 ticks with its sibling busy within that limit makes the net verdict provisional. Rerun that arm once, and it goes to the owner if still provisional. A read with no observed row, such as a `command` source, gets "tick rules not applied" in its status.

## Insensitive arms

An arm whose inventory says `interference_sensitive: false` on both sides keeps its instruction verdict through a short read or a busy sibling, because neither changes what the bench process counts. A short read adds "short read: CPU-time void" to its status. A CPU-time arm gets no exemption, and neither does an arm one side leaves undeclared.

## Cold arms

An arm is cold when its inventory line says `cold: true`, and a line without `cold` is warm. A cold arm declares `n` 1 there, or the run fails before any read. A non-boolean `cold`, or an observed `cold` that differs from the inventory's, fails the run. It measures once a process, so each of its reads is P processes that run the arm alone (`GUNGRAUN_FILTER` set to its escaped `bench_key`). The read's value is the sum divided by P, and the tick rules check the summed ticks. A baseline grows P until the summed ticks reach 400. The reads file records P per arm under `processes`, and later runs start from the BEFORE side's committed reads file. A required cold arm with no recorded P fails the run, so recalibrate the baseline. A process whose fingerprint or CPUs differ from the first fails the read.

An AFTER read whose summed ticks are under 400 grows P one process at a time, then the run drops its reads and reads both sides again at the new P, which the reads file records.

A cold arm still under 400 ticks at 200 processes is `below_floor`: no reading, no verdict, a `::warning::` annotation, and exit 0. `performance.tsv` is still written, with an empty median, min and max for the arm, and `owner` in its `until`. The reads file lists it under `below_floor`. A later run skips its reads while its fingerprint matches the baseline row's, and a changed fingerprint reads it again at 200. Expect it for any cold call under about 20 ms. Drop the arm with a `dropped_reason`, or move it to a warm arm.

## The setup proof

When the AFTER lockfile resolves the harness, as `bench-harness` (hyperi-io/bench-harness-rs) or its grippo-rs name `grippo-bench-harness`, the bundle builds its `proof` bench too, and each run reads its `setup_only` arms once (`GUNGRAUN_FILTER` `*::setup_only::*`). The reads file records the counts per host id, `bare` as `counter_floor` and `burnt` as `burnt_floor`. No row subtracts them, and no fixed limit applies to either. No proof reading (a failed build or run, no proof executable or one failing MD5SUMS, no arm or count, `n` not 1, `burnt` and `bare` more than 256 instructions apart on a host) makes every verdict `inconclusive (unconfirmed: ...)`, records neither count and never rejects the bundle. A gap past 256 prints both counts and the gap as a warning. A repo off the harness prints a warning and its verdicts stand.

An unconfirmed verdict, from no proof reading, gets a `::warning::` annotation naming the arm and why. The run then writes no `performance.tsv`, keeps its reads file and exits 0.
