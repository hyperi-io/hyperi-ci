# Project:   HyperI CI
# File:      tests/unit/test_rust_sccache.py
# Purpose:   The hosted-runner sccache setup around a Rust stage
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

from pathlib import Path

import pytest
import yaml

from hyperi_ci.languages.rust import sccache

HOSTED = {"RUNNER_ENVIRONMENT": "github-hosted", "SCCACHE_DIR": "/cache/sccache"}


def _hosted(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {**HOSTED, "SCCACHE_DIR": str(tmp_path / "cache" / "sccache"), **extra}


def _fake_sccache(tmp_path: Path, rc: int = 0) -> tuple[Path, Path]:
    calls = tmp_path / "calls"
    binary = tmp_path / "sccache"
    binary.write_text(
        f'#!/bin/sh\necho "$@" >> {calls}\n'
        '[ "$1" = --show-stats ] && echo "Cache hits 7"\n'
        f"[ {rc} -ne 0 ] && echo 'server unreachable' >&2\nexit {rc}\n",
        encoding="utf-8",
    )
    binary.chmod(0o755)
    return binary, calls


def _never() -> Path:
    raise AssertionError("sccache must not be installed here")


@pytest.mark.parametrize(
    "environ",
    [
        pytest.param({"SCCACHE_DIR": "/c"}, id="not-hosted"),
        pytest.param(
            {"RUNNER_ENVIRONMENT": "self-hosted", "SCCACHE_DIR": "/c"}, id="arc"
        ),
        pytest.param({"RUNNER_ENVIRONMENT": "github-hosted"}, id="no-dir"),
        pytest.param({**HOSTED, "SCCACHE_DIR": ""}, id="empty-dir"),
        pytest.param({**HOSTED, "RUSTC_WRAPPER": "/opt/sccache"}, id="wrapper-set"),
    ],
)
def test_nothing_changes_off_a_hosted_opt_in(
    monkeypatch: pytest.MonkeyPatch, environ: dict[str, str]
) -> None:
    monkeypatch.setattr(sccache, "_install", _never)
    env = dict(environ)
    with sccache.hosted_sccache(env):
        assert env == environ
    assert env == environ


def test_a_hosted_stage_compiles_through_sccache_then_restores_the_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    binary, calls = _fake_sccache(tmp_path)
    monkeypatch.setattr(sccache, "_install", lambda: binary)
    original = _hosted(tmp_path, CARGO_INCREMENTAL="1")
    env = dict(original)
    with sccache.hosted_sccache(env):
        assert env["RUSTC_WRAPPER"] == str(binary)
        assert env["CARGO_INCREMENTAL"] == "0"
        assert env["SCCACHE_CACHE_SIZE"] == "2G"
        assert env["SCCACHE_IDLE_TIMEOUT"] == "0"
    assert env == original
    # The workflow's save step needs the dir even when nothing compiled.
    assert Path(env["SCCACHE_DIR"]).is_dir()
    assert calls.read_text(encoding="utf-8").split() == [
        "--show-stats",
        "--stop-server",
    ]


@pytest.mark.parametrize(
    ("key", "value"),
    [("SCCACHE_CACHE_SIZE", "5G"), ("SCCACHE_IDLE_TIMEOUT", "300")],
)
def test_a_value_the_repo_set_is_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, key: str, value: str
) -> None:
    binary, _ = _fake_sccache(tmp_path)
    monkeypatch.setattr(sccache, "_install", lambda: binary)
    env = _hosted(tmp_path, **{key: value})
    with sccache.hosted_sccache(env):
        assert env[key] == value
    assert env[key] == value


def test_the_env_is_restored_when_the_stage_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    binary, calls = _fake_sccache(tmp_path)
    monkeypatch.setattr(sccache, "_install", lambda: binary)
    original = _hosted(tmp_path)
    env = dict(original)
    with pytest.raises(RuntimeError), sccache.hosted_sccache(env):
        raise RuntimeError("cargo blew up")
    assert env == original
    assert "--stop-server" in calls.read_text(encoding="utf-8")


@pytest.mark.parametrize("failure", ["install", "dir"])
def test_a_failed_setup_compiles_cold(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failure: str
) -> None:
    warned: list[str] = []
    binary, _ = _fake_sccache(tmp_path)
    monkeypatch.setattr(
        sccache, "_install", lambda: None if failure == "install" else binary
    )
    monkeypatch.setattr(sccache, "warn", warned.append)
    original = _hosted(tmp_path)
    if failure == "dir":
        # A file where a parent directory should be.
        (tmp_path / "cache").write_text("", encoding="utf-8")
    env = dict(original)
    with sccache.hosted_sccache(env):
        assert "RUSTC_WRAPPER" not in env
    assert env == original
    assert len(warned) == 1


def test_a_failing_stats_call_warns_with_its_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    warned: list[str] = []
    binary, _ = _fake_sccache(tmp_path, rc=2)
    monkeypatch.setattr(sccache, "_install", lambda: binary)
    monkeypatch.setattr(sccache, "warn", warned.append)
    with sccache.hosted_sccache(_hosted(tmp_path)):
        pass
    assert len(warned) == 2
    assert "--show-stats exited 2" in warned[0]
    assert "server unreachable" in warned[0]


def test_a_stop_with_no_server_running_is_quiet(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    warned: list[str] = []
    binary = tmp_path / "sccache"
    binary.write_text(
        '#!/bin/sh\n[ "$1" = --show-stats ] && exit 0\n'
        "echo 'Stopping sccache server...'\n"
        'echo "sccache: error: couldn\'t connect to server" >&2\nexit 2\n',
        encoding="utf-8",
    )
    binary.chmod(0o755)
    monkeypatch.setattr(sccache, "_install", lambda: binary)
    monkeypatch.setattr(sccache, "warn", warned.append)
    with sccache.hosted_sccache(_hosted(tmp_path)):
        pass
    assert warned == []


def test_a_missing_binary_at_report_time_only_warns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    warned: list[str] = []
    monkeypatch.setattr(sccache, "_install", lambda: tmp_path / "gone")
    monkeypatch.setattr(sccache, "warn", warned.append)
    original = _hosted(tmp_path)
    env = dict(original)
    with sccache.hosted_sccache(env):
        pass
    assert env == original
    assert warned


# docs/runtime/runners.md, "Build cache": what an ARC pod sets for itself.
_POD_SETS = {"SCCACHE_DIR", "RUSTC_WRAPPER", "CCACHE_DIR", "CARGO_INCREMENTAL"}


def test_no_env_entry_overrides_what_an_arc_pod_sets() -> None:
    """An env entry wins over the pod even when empty, and sccache then writes to ``""``."""
    path = Path(__file__).parents[2] / ".github" / "workflows" / "rust-ci.yml"
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    scopes = [
        scope for job in jobs.values() for scope in (job, *(job.get("steps") or []))
    ]
    assert not [s.get("name") for s in scopes if _POD_SETS & set(s.get("env") or {})]

    writers = [s for s in scopes if "SCCACHE_DIR=" in str(s.get("run", ""))]
    assert len(writers) == 2
    assert all("runner.environment != 'self-hosted'" in s["if"] for s in writers)
