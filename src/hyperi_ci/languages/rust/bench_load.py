# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/bench_load.py
# Purpose:   Wait for a quiet host, warm the pinned CPUs and save the load reading
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""The step between ``table --build-only`` and ``table --reuse``.

The 1-minute load has to fall under 0.1 after the build, and the reading that
cleared the wait is what ``--reuse`` records as ``load_1m``.
"""

import json
import os
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from hyperi_ci.common import run_cmd
from hyperi_ci.languages.rust.bench_bundle import MANIFEST, restore_run_dir

LOAD_FILE = "load_1m.json"
LOAD_CEILING = 0.1
WAIT_SECONDS = 15 * 60
POLL_SECONDS = 15
WARM_SECONDS = 45
# One busy loop a CPU, each ending by timeout (124). --foreground stops timeout
# moving into its own process group, which an interrupt's killpg would miss.
_WARM = (
    'rc=0; pids=; for c in "$@"; do taskset -c "$c" timeout --foreground {s} '
    "sh -c 'while :; do :; done' & pids=\"$pids $!\"; done; "
    'for p in $pids; do wait "$p"; [ "$?" -eq 124 ] || rc=1; done; exit $rc'
)


class LoadError(RuntimeError):
    """The host never went quiet, or the warm-up failed."""


def _load_1m() -> float:
    return os.getloadavg()[0]


def wait_for_quiet(
    read_load: Callable[[], float] = _load_1m,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> float:
    """Return the first 1-minute load under ``LOAD_CEILING``.

    Raises:
        LoadError: The load stayed at or over it for ``WAIT_SECONDS``.

    """
    start = clock()
    while (load := read_load()) >= LOAD_CEILING:
        if clock() - start >= WAIT_SECONDS:
            raise LoadError(
                f"1-minute load {load:.2f} still at or over {LOAD_CEILING:g}"
                f" after {WAIT_SECONDS // 60} minutes"
            )
        sleep(POLL_SECONDS)
    return load


def warm_up(cpus: Sequence[int], run: Callable[..., object] = run_cmd) -> None:
    """Run one busy loop on each CPU for ``WARM_SECONDS``, all at once.

    ``run_cmd`` kills the whole process group on an interrupt or its own timeout.
    """
    cmd = ["sh", "-c", _WARM.format(s=WARM_SECONDS), "warm", *map(str, cpus)]
    run(cmd, own_group=True, timeout=WARM_SECONDS + 30)


def wait_load(
    out: Path,
    cpus: Sequence[int],
    *,
    read_load: Callable[[], float] = _load_1m,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    run: Callable[..., object] = run_cmd,
) -> float:
    """Wait for a quiet host, warm ``cpus``, then save the reading in ``out``.

    The reading is taken before the warm-up and saved only once it succeeds.

    Raises:
        LoadError: No CPU given, the wait timed out or the warm-up failed.

    """
    path = out / LOAD_FILE
    path.unlink(missing_ok=True)
    if not cpus or len(set(cpus)) != len(cpus) or min(cpus) < 0:
        raise LoadError(f"--cpus needs distinct CPU numbers, got {list(cpus)}")
    restore_run_dir(out)
    unbuilt = [s for s in ("before", "after") if not (out / s / MANIFEST).is_file()]
    if unbuilt:
        raise LoadError(
            f"{out} has no built {' or '.join(unbuilt)}: run --build-only first"
        )
    load = wait_for_quiet(read_load, clock, sleep)
    try:
        warm_up(cpus, run)
    except subprocess.CalledProcessError as exc:
        raise LoadError(
            f"warm-up of CPUs {list(cpus)} exited {exc.returncode}"
        ) from exc
    except (subprocess.SubprocessError, OSError) as exc:
        raise LoadError(f"warm-up of CPUs {list(cpus)} failed: {exc}") from exc
    out.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"load_1m": load, "cpus": list(cpus)}) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return load


def saved_load(out: Path) -> float:
    """Return the load reading ``wait_load`` saved in ``out``.

    Raises:
        LoadError: ``out`` has none.

    """
    path = out / LOAD_FILE
    if not path.is_file():
        raise LoadError(f"{out} has no {LOAD_FILE}: run table --wait-load first")
    return float(json.loads(path.read_text(encoding="utf-8"))["load_1m"])
