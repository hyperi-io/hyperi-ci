# Project:   HyperI CI
# File:      tests/unit/test_apt_retry.py
# Purpose:   Every apt-get call hyperi-ci runs survives a mirror mid-sync
#
# License:   BUSL-1.1
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Every apt-get call hyperi-ci runs retries.

A mirror caught mid-sync serves an index whose size disagrees with its Release
file. apt 2.8.3 fails that fetch once and exits 100 without honouring
``Acquire::Retries``, so the update itself has to be re-run after a pause. A
failure confined to a source hyperi-ci installs nothing from is not retried.

apt can also hang for good part-way through a fetch, so each fetch has a time
limit and a stopped one is run again.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

_ARCHIVE = "http://azure.archive.ubuntu.com/ubuntu/dists/resolute/InRelease"
_LLVM_REPO = "https://apt.llvm.org/resolute/"
_LLVM = "https://apt.llvm.org/resolute/dists/llvm-toolchain-resolute-23/InRelease"
_MICROSOFT = "https://packages.microsoft.com/ubuntu/26.04/prod/dists/resolute/InRelease"


def _failed(*urls: str) -> str:
    lines = [
        f"E: Failed to fetch {url}  403  Forbidden [IP: 1.2.3.4 443]" for url in urls
    ]
    return "\n".join(["Hit:1 http://azure.archive.ubuntu.com/ubuntu resolute", *lines])


@pytest.mark.parametrize(
    ("updates", "repo_urls", "expected_updates", "slept", "logged"),
    [
        pytest.param([(0, "")], (), 1, [], [], id="clean"),
        pytest.param(
            [(100, _failed(_ARCHIVE)), (0, "")], (), 2, [15], [], id="archive-mid-sync"
        ),
        pytest.param(
            [(100, "E: Could not get lock /var/lib/apt/lists/lock")],
            (),
            4,
            [15, 30, 45],
            ["warning"],
            id="no-fetch-line",
        ),
        pytest.param(
            [(100, _failed(_MICROSOFT))], (), 1, [], ["info"], id="unused-source"
        ),
        pytest.param(
            [(100, _failed(_MICROSOFT, _LLVM))],
            (_LLVM_REPO,),
            4,
            [15, 30, 45],
            ["warning"],
            id="used-repo-and-unused",
        ),
        pytest.param(
            [(100, _failed(_LLVM))], (), 1, [], ["info"], id="repo-not-needed-now"
        ),
        pytest.param(
            [(100, _failed(_MICROSOFT, _ARCHIVE)), (0, "")],
            (),
            2,
            [15],
            [],
            id="archive-and-unused",
        ),
        pytest.param(
            [(124, _failed(_MICROSOFT)), (0, "")], (), 2, [15], ["info"], id="stalled"
        ),
        pytest.param(
            [(137, ""), (-9, "")],
            (),
            2,
            [15],
            ["info", "info", "warning"],
            id="stalled-every-time",
        ),
    ],
)
def test_apt_update_retries_only_sources_in_use(
    monkeypatch: pytest.MonkeyPatch,
    updates: list[tuple[int, str]],
    repo_urls: tuple[str, ...],
    expected_updates: int,
    slept: list[float],
    logged: list[str],
) -> None:
    from hyperi_ci import native_deps

    update_calls: list[list[str]] = []
    download_calls: list[list[str]] = []
    install_calls: list[list[str]] = []
    sleeps: list[float] = []
    logs: list[str] = []

    def fake_stream_cmd(cmd: list[str], **_: object) -> tuple[int, str]:
        if cmd[-1] == "--download-only":
            download_calls.append(cmd)
            return 0, ""
        update_calls.append(cmd)
        return updates[min(len(update_calls), len(updates)) - 1]

    def fake_run_cmd(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        install_calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(native_deps, "sudo_prefix", lambda: ["sudo"])
    monkeypatch.setattr(native_deps, "stream_cmd", fake_stream_cmd)
    monkeypatch.setattr(native_deps, "run_cmd", fake_run_cmd)
    monkeypatch.setattr(native_deps, "_ensure_ubuntu_archive", lambda: None)
    monkeypatch.setattr(native_deps.time, "sleep", sleeps.append)
    monkeypatch.setattr(native_deps, "info", lambda _m: logs.append("info"))
    monkeypatch.setattr(
        native_deps.logger, "warning", lambda *_a, **_k: logs.append("warning")
    )

    assert native_deps.apt_install(["curl"], repo_urls) == 0
    assert len(update_calls) == expected_updates
    apt_get = ["apt-get", "-o", "Acquire::Retries=5"]
    bounded = ["sudo", "timeout", "-k", "10"]
    assert all(c == [*bounded, "300", *apt_get, "update"] for c in update_calls)
    install = [*apt_get, "install", "-y", "--no-install-recommends", "curl"]
    assert download_calls == [[*bounded, "480", *install, "--download-only"]]
    assert install_calls == [["sudo", *install]]
    assert sleeps == slept
    assert logs == logged


@pytest.mark.skipif(shutil.which("timeout") is None, reason="needs timeout(1)")
@pytest.mark.parametrize(
    ("hangs", "times", "exit_code", "installs", "expected_calls"),
    [
        pytest.param(
            "update", 1, 0, True, "update update download install", id="update"
        ),
        pytest.param(
            "download", 1, 0, True, "update download download install", id="download"
        ),
        pytest.param(
            "download", 9, 0, False, "update download download", id="download-each-time"
        ),
        pytest.param("", 0, 100, False, "update download", id="no-such-package"),
    ],
)
def test_a_hung_fetch_is_stopped_and_run_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    hangs: str,
    times: int,
    exit_code: int,
    installs: bool,
    expected_calls: str,
) -> None:
    """A stand-in apt-get hangs on the first runs of one step, ignoring SIGTERM."""
    from hyperi_ci import native_deps

    calls = tmp_path / "calls"
    apt_get = tmp_path / "apt-get"
    apt_get.write_text(
        f"""#!/bin/sh
case "$*" in
    *--download-only) step=download ;;
    *install*) step=install ;;
    *) step=update ;;
esac
echo "$step" >> "{calls}"
if [ "$step" = "{hangs}" ] && [ "$(grep -c "$step" "{calls}")" -le {times} ]; then
    trap "" TERM
    while :; do sleep 0.1; done
fi
[ "$step" = update ] || exit {exit_code}
""",
        encoding="utf-8",
    )
    apt_get.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    limits = {
        "limits.apt_update_attempts": 4,
        "limits.apt_stalled_attempts": 2,
        "limits.apt_update_seconds": 3 if hangs == "update" else 30,
        "limits.apt_download_seconds": 3 if hangs == "download" else 30,
    }
    monkeypatch.setattr(native_deps, "limit", limits.__getitem__)
    monkeypatch.setattr(native_deps, "APT_KILL_AFTER", "1")
    monkeypatch.setattr(native_deps, "APT_UPDATE_BACKOFF_SECONDS", 0)
    monkeypatch.setattr(native_deps, "sudo_prefix", lambda: [])
    monkeypatch.setattr(native_deps, "_ensure_ubuntu_archive", lambda: None)

    assert (native_deps.apt_install(["curl"]) == 0) is installs
    assert calls.read_text(encoding="utf-8").split() == expected_calls.split()
