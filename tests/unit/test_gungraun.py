# Project:   HyperI CI
# File:      tests/unit/test_gungraun.py
# Purpose:   gungraun-runner install keyed to the resolved gungraun version
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""The runner install follows what cargo metadata resolves, keyed by version."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from hyperi_ci.languages.rust import gungraun


def _metadata(*versions: str, unresolved: tuple[str, ...] = ()) -> str:
    """cargo metadata with ``versions`` of gungraun in the resolve graph.

    ``unresolved`` versions are listed as packages but sit outside the graph,
    as an optional dependency does when its feature is off.
    """
    packages = [{"id": "serde-1", "name": "serde", "version": "1.0.0"}]
    packages += [{"id": f"g-{v}", "name": "gungraun", "version": v} for v in versions]
    packages += [{"id": f"g-{v}", "name": "gungraun", "version": v} for v in unresolved]
    nodes = [{"id": "serde-1"}] + [{"id": f"g-{v}"} for v in versions]
    return json.dumps({"packages": packages, "resolve": {"nodes": nodes}})


class _Cargo:
    """Answers cargo metadata, cargo install and the runner's --version."""

    def __init__(
        self, metadata: str | None, installed: str | None, install_ok: bool
    ) -> None:
        self.metadata = metadata
        self.installed = installed
        self.install_ok = install_ok
        self.installs: list[list[str]] = []

    def __call__(
        self, cmd: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["cargo", "metadata"]:
            rc = 1 if self.metadata is None else 0
            return subprocess.CompletedProcess(cmd, rc, self.metadata or "", "")
        if cmd[:2] == ["cargo", "install"]:
            self.installs.append(cmd)
            if self.install_ok:
                version = cmd[cmd.index("--version") + 1]
                binary = Path(cmd[cmd.index("--root") + 1]) / "bin" / gungraun.RUNNER
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.write_text("", encoding="utf-8")
                self.installed = version
            return subprocess.CompletedProcess(
                cmd, 0 if self.install_ok else 101, "", "boom"
            )
        out = f"gungraun-runner {self.installed}\n" if self.installed else ""
        return subprocess.CompletedProcess(cmd, 0 if self.installed else 1, out, "")


@pytest.fixture
def cargo_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "cargo"
    monkeypatch.setenv("CARGO_HOME", str(home))
    monkeypatch.delenv("GITHUB_ENV", raising=False)
    monkeypatch.delenv(gungraun.RUNNER_ENV, raising=False)
    return home


def _run(
    monkeypatch: pytest.MonkeyPatch,
    cargo: _Cargo,
    tmp_path: Path,
    copy_to: Path | None = None,
) -> int:
    monkeypatch.setattr(gungraun, "run_cmd", cargo)
    return gungraun.install_runner(tmp_path, copy_to=copy_to)


@pytest.mark.parametrize(
    ("metadata", "installed", "install_ok", "rc", "installs", "exported"),
    [
        pytest.param(_metadata(), None, True, 1, 0, False, id="no-gungraun-fails"),
        pytest.param(
            _metadata(unresolved=("0.20.1",)),
            None,
            True,
            1,
            0,
            False,
            id="feature-off-fails",
        ),
        pytest.param(
            _metadata("0.20.1"), None, True, 0, 1, True, id="missing-installs"
        ),
        pytest.param(
            _metadata("0.20.1"),
            "0.19.4",
            True,
            0,
            1,
            True,
            id="wrong-version-reinstalls",
        ),
        pytest.param(
            _metadata("0.20.1"), "0.20.1", True, 0, 0, True, id="match-skips-install"
        ),
        pytest.param(_metadata("0.20.1"), None, False, 1, 1, False, id="install-fails"),
        pytest.param(
            _metadata("0.19.4", "0.20.1"), None, True, 1, 0, False, id="two-versions"
        ),
        pytest.param(None, None, True, 1, 0, False, id="metadata-fails"),
    ],
)
def test_install_runner(  # noqa: PLR0913
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cargo_home: Path,
    metadata: str | None,
    installed: str | None,
    install_ok: bool,
    rc: int,
    installs: int,
    exported: bool,
) -> None:
    if installed:
        binary = gungraun.runner_path("0.20.1")
        binary.parent.mkdir(parents=True)
        binary.write_text("", encoding="utf-8")
    cargo = _Cargo(metadata, installed, install_ok)
    assert _run(monkeypatch, cargo, tmp_path) == rc
    assert len(cargo.installs) == installs
    assert (
        os.environ.get(gungraun.RUNNER_ENV) == str(gungraun.runner_path("0.20.1"))
    ) is exported


def test_install_is_locked_and_keyed_by_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cargo_home: Path
) -> None:
    cargo = _Cargo(_metadata("0.20.1"), None, True)
    assert _run(monkeypatch, cargo, tmp_path) == 0
    root = str(cargo_home / gungraun.RUNNER / "0.20.1")
    assert cargo.installs == [
        [
            "cargo",
            "install",
            gungraun.RUNNER,
            "--version",
            "0.20.1",
            "--locked",
            "--root",
            root,
        ]
    ]


def test_copy_to_puts_the_runner_beside_a_bench(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cargo_home: Path
) -> None:
    cargo = _Cargo(_metadata("0.20.1"), None, True)
    dest = tmp_path / "out"
    assert _run(monkeypatch, cargo, tmp_path, copy_to=dest) == 0
    assert (dest / gungraun.RUNNER).is_file()


def test_github_env_carries_the_runner_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cargo_home: Path
) -> None:
    gh_env = tmp_path / "github_env"
    monkeypatch.setenv("GITHUB_ENV", str(gh_env))
    cargo = _Cargo(_metadata("0.20.1"), None, True)
    assert _run(monkeypatch, cargo, tmp_path) == 0
    expected = f"{gungraun.RUNNER_ENV}={gungraun.runner_path('0.20.1')}\n"
    assert gh_env.read_text(encoding="utf-8") == expected


def test_bench_features_reach_cargo_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cargo_home: Path
) -> None:
    cargo = _Cargo(_metadata("0.20.1"), None, True)
    seen: list[list[str]] = []

    def recording(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return cargo(cmd, **kw)

    monkeypatch.setattr(gungraun, "run_cmd", recording)
    assert gungraun.install_runner(tmp_path, feature_args=["--features", "bench"]) == 0
    assert seen[0] == ["cargo", "metadata", "--format-version=1", "--features", "bench"]
