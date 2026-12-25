# Project:   HyperI CI
# File:      tests/unit/test_rust_cpu_floor.py
# Purpose:   Tests for the x86_64 CPU floor on Rust target rustflags
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for :mod:`hyperi_ci.languages.rust.cpu_floor` and its callers."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from hyperi_ci import dispatch
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import build, cpu_floor, pgo
from hyperi_ci.languages.rust.cpu_floor import (
    config_target_cpu,
    floor_for,
    suspended,
    target_cpu,
    target_rustflags_key,
    with_floor,
)

GNU = "x86_64-unknown-linux-gnu"
MUSL = "x86_64-unknown-linux-musl"
GNU_KEY = target_rustflags_key(GNU)
FLOOR = "-C target-cpu=x86-64-v3 -C target-feature=+pclmulqdq"
MOLD = "-C link-arg=-fuse-ld=mold"


def _config(**floor: Any) -> CIConfig:
    return CIConfig(_raw={"build": {"rust": {"cpu_floor": {"enabled": True, **floor}}}})


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repo dir with an empty CARGO_HOME beside it."""
    (tmp_path / "home").mkdir()
    (tmp_path / "repo").mkdir()
    return tmp_path / "repo"


def _environ(repo: Path, **extra: str) -> dict[str, str]:
    return {"CARGO_HOME": str(repo.parent / "home"), **extra}


@pytest.mark.parametrize(
    ("flags", "cpu"),
    [
        (["-C", "target-cpu=x86-64-v3"], "x86-64-v3"),
        (["-Ctarget-cpu=native"], "native"),
        (["-C", "target-cpu=x86-64", "-C", "target-cpu=x86-64-v4"], "x86-64-v4"),
        (["-C", "target-feature=+crt-static"], None),
        ([], None),
        (["-C"], None),
    ],
)
def test_target_cpu_takes_the_last_one(flags: list[str], cpu: str | None) -> None:
    assert target_cpu(flags) == cpu


@pytest.mark.parametrize(
    ("config_toml", "found"),
    [
        (None, None),
        (f'[target.{GNU}]\nrustflags = ["-C", "target-cpu=native"]\n', "native"),
        (f'[target.{GNU}]\nrustflags = "-C target-cpu=x86-64-v3"\n', "x86-64-v3"),
        ('[target.\'cfg(unix)\']\nrustflags = ["-C", "target-cpu=x86-64"]\n', "x86-64"),
        (f'[target.{MUSL}]\nrustflags = ["-C", "target-cpu=native"]\n', None),
        ('[build]\nrustflags = ["-C", "target-cpu=native"]\n', None),
        (f'[target.{GNU}]\nrustflags = ["-C", "link-arg=-fuse-ld=mold"]\n', None),
        ("not = [toml", None),
    ],
)
def test_config_target_cpu(
    repo: Path, config_toml: str | None, found: str | None
) -> None:
    if config_toml is not None:
        _write(repo / ".cargo" / "config.toml", config_toml)
    assert config_target_cpu(GNU, repo, repo.parent / "home") == found


def test_config_target_cpu_reads_cargo_home(repo: Path) -> None:
    _write(
        repo.parent / "home" / "config.toml",
        f'[target.{GNU}]\nrustflags = ["-C", "target-cpu=native"]\n',
    )
    assert config_target_cpu(GNU, repo, repo.parent / "home") == "native"


@pytest.mark.parametrize(
    ("config", "extra_env", "repo_cpu", "expected"),
    [
        (CIConfig(_raw={}), {}, None, {}),
        (_config(enabled=False), {}, None, {}),
        (_config(), {}, None, {GNU: FLOOR, MUSL: FLOOR}),
        (_config(), {"RUSTFLAGS": "-C opt-level=3"}, None, {}),
        (_config(), {"CARGO_ENCODED_RUSTFLAGS": ""}, None, {}),
        (_config(), {}, "x86-64-v3", {GNU: FLOOR, MUSL: FLOOR}),
        (_config(), {}, "native", {MUSL: FLOOR}),
        (_config(targets=[GNU]), {}, None, {GNU: FLOOR}),
        (
            _config(rustflags=["-C", "target-feature=+avx2"]),
            {},
            "native",
            {
                GNU: "-C target-feature=+avx2",
                MUSL: "-C target-feature=+avx2",
            },
        ),
        (_config(rustflags="x86-64-v3"), {}, None, {GNU: FLOOR, MUSL: FLOOR}),
        (_config(rustflags=[]), {}, None, {GNU: FLOOR, MUSL: FLOOR}),
        (_config(targets="gnu"), {}, None, {GNU: FLOOR, MUSL: FLOOR}),
    ],
    ids=[
        "shipped-auto-no-lock",
        "off",
        "on",
        "rustflags-env",
        "encoded-rustflags-env",
        "repo-sets-the-same-cpu",
        "repo-sets-another-cpu",
        "one-target",
        "floor-without-a-cpu",
        "rustflags-not-a-list",
        "rustflags-empty",
        "targets-not-a-list",
    ],
)
def test_floor_for(
    repo: Path,
    config: CIConfig,
    extra_env: dict[str, str],
    repo_cpu: str | None,
    expected: dict[str, str],
) -> None:
    if repo_cpu:
        _write(
            repo / ".cargo" / "config.toml",
            f'[target.{GNU}]\nrustflags = ["-C", "target-cpu={repo_cpu}"]\n',
        )
    assert floor_for(config, _environ(repo, **extra_env), repo) == expected


_SCALO_LOCK = 'version = 4\n\n[[package]]\nname = "scalo"\nversion = "2.40.0"\n'
_OTHER_LOCK = 'version = 4\n\n[[package]]\nname = "scalo-macros"\nversion = "1.0.0"\n'


@pytest.mark.parametrize(
    ("enabled", "lock", "expected"),
    [
        ("auto", _SCALO_LOCK, {GNU: FLOOR, MUSL: FLOOR}),
        ("auto", _OTHER_LOCK, {}),
        ("auto", "not = [toml", {}),
        ("auto", None, {}),
        (True, _OTHER_LOCK, {GNU: FLOOR, MUSL: FLOOR}),
        (False, _SCALO_LOCK, {}),
        ("yes", _SCALO_LOCK, {}),
    ],
    ids=[
        "auto-links-scalo",
        "auto-without-scalo",
        "auto-bad-lock",
        "auto-no-lock",
        "true-floors-without-scalo",
        "false-wins-over-scalo",
        "unknown-value-is-off",
    ],
)
def test_auto_floors_only_a_scalo_build(
    repo: Path, enabled: object, lock: str | None, expected: dict[str, str]
) -> None:
    if lock is not None:
        _write(repo / "Cargo.lock", lock)
    config = _config(enabled=enabled)
    assert floor_for(config, _environ(repo), repo) == expected


def test_the_shipped_default_is_auto(repo: Path) -> None:
    _write(repo / "Cargo.lock", _SCALO_LOCK)
    assert floor_for(CIConfig(_raw={}), _environ(repo), repo) == {
        GNU: FLOOR,
        MUSL: FLOOR,
    }


@pytest.mark.parametrize("runner", [None, MOLD], ids=["no-runner-value", "arc-mold"])
def test_stage_adds_the_floor_and_puts_the_runner_value_back(
    repo: Path, runner: str | None
) -> None:
    environ = _environ(repo)
    if runner:
        environ[GNU_KEY] = runner

    with cpu_floor.cpu_floor(_config(targets=[GNU]), environ, cwd=repo):
        assert environ[GNU_KEY] == " ".join(p for p in (runner, FLOOR) if p)
        assert (
            with_floor(GNU, "-C link-arg=-fuse-ld=lld")
            == f"-C link-arg=-fuse-ld=lld {FLOOR}"
        )
        with suspended(environ):
            assert environ.get(GNU_KEY) == runner
        assert environ[GNU_KEY].endswith(FLOOR)

    assert environ.get(GNU_KEY) == runner
    assert with_floor(GNU, MOLD) == MOLD


def test_stage_restores_on_error(repo: Path) -> None:
    environ = _environ(repo, **{GNU_KEY: MOLD})
    with pytest.raises(RuntimeError), cpu_floor.cpu_floor(_config(), environ, cwd=repo):
        raise RuntimeError
    assert environ[GNU_KEY] == MOLD
    assert with_floor(GNU, "") == ""


def test_floor_off_changes_nothing(repo: Path) -> None:
    environ = _environ(repo, **{GNU_KEY: MOLD})
    with cpu_floor.cpu_floor(_config(enabled=False), environ, cwd=repo):
        assert environ[GNU_KEY] == MOLD
        with suspended(environ):
            assert environ[GNU_KEY] == MOLD


@pytest.mark.parametrize(
    ("target", "linker_flags"),
    [
        (GNU, "-C link-arg=-fuse-ld=lld"),
        ("aarch64-unknown-linux-gnu", "-C link-arg=-fuse-ld=lld"),
    ],
)
def test_bolt_link_steps_keep_the_floor(
    repo: Path, monkeypatch: pytest.MonkeyPatch, target: str, linker_flags: str
) -> None:
    monkeypatch.setattr(pgo, "_a53_linker_env", lambda *_a: {})
    key = target_rustflags_key(target)
    with cpu_floor.cpu_floor(_config(targets=[GNU]), _environ(repo), cwd=repo):
        bolt = pgo._bolt_build_env(target)[key]
        direct = pgo._direct_bolt_link_env(target, None)[key]
    floor = f" {FLOOR}" if target == GNU else ""
    assert bolt == f"{linker_flags}{floor}"
    assert direct == f"{linker_flags}{floor} -C link-arg=-Wl,--emit-relocs"


def test_mold_relink_keeps_the_floor(repo: Path) -> None:
    pipeline = SimpleNamespace(target=GNU, build_env=None, mold=False)
    with cpu_floor.cpu_floor(_config(), _environ(repo), cwd=repo):
        pgo._Pipeline.use_mold(pipeline)  # ty: ignore[invalid-argument-type]
    assert pipeline.build_env == {GNU_KEY: f"{MOLD} {FLOOR}"}


def test_dispatch_runs_a_rust_stage_on_the_floor(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repo)
    monkeypatch.setenv("CARGO_HOME", str(repo.parent / "home"))
    monkeypatch.setenv("CARGO_BUILD_JOBS", "2")
    monkeypatch.setenv(GNU_KEY, MOLD)
    for name in ("RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS"):
        monkeypatch.delenv(name, raising=False)
    seen: dict[str, str | None] = {}

    def run(_config: CIConfig, *, extra_env: dict[str, str] | None = None) -> int:
        seen["inside"] = os.environ.get(GNU_KEY)
        return 0

    handler = SimpleNamespace(run=run)
    monkeypatch.setattr(dispatch, "_find_handler_module", lambda *_a: handler)

    assert dispatch._dispatch_to_handler("rust", "test", _config()) == 0
    assert seen["inside"] == f"{MOLD} {FLOOR}"
    assert os.environ[GNU_KEY] == MOLD


def test_wheel_builds_run_without_the_floor(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hyperi_ci.languages.rust import bindings

    monkeypatch.setenv(GNU_KEY, MOLD)
    seen: list[str | None] = []

    def run_cmd(cmd: list[str], **_k: Any) -> SimpleNamespace:
        seen.append(os.environ.get(GNU_KEY))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(bindings, "run_cmd", run_cmd)
    binding = bindings.Binding(path=repo, requires_python="")
    with cpu_floor.cpu_floor(_config(), cwd=repo):
        rc = bindings._build_one(
            binding, bindings.WheelSpec(GNU), repo / "out", repo, host=GNU
        )
        assert os.environ[GNU_KEY] == f"{MOLD} {FLOOR}"
    assert rc == 0
    assert seen == [MOLD]


# Stands in for qemu-x86_64: plan.json beside it says how each run ends, keyed
# by CPU, or "libc" / "sysroot libc" for the harness control. calls.log
# records each run's argv.
_FAKE_QEMU = """#!{python}
import json, os, signal, sys, time
from pathlib import Path
here = Path(sys.argv[0]).parent
args = sys.argv[1:]
with (here / "calls.log").open("a") as log:
    log.write(json.dumps(args) + "\\n")
program = args[args.index("-cpu") + 2]
key = args[args.index("-cpu") + 1]
if Path(program).name.startswith("libc.so"):
    key = "sysroot libc" if "-L" in args else "libc"
plan = json.loads((here / "plan.json").read_text()).get(key, [0, ""])
if plan == "sigill":
    os.kill(os.getpid(), signal.SIGILL)
if plan == "hang":
    time.sleep(30)
sys.stderr.write(plan[1])
sys.exit(plan[0])
"""

REFUSES = [
    1,
    "error: this CPU reports no CPUID leaf 7.\n"
    "This build needs an x86-64-v3 CPU with PCLMULQDQ: Intel Haswell (2013)...\n",
]
RUNS = [0, ""]


@pytest.fixture
def fake_qemu(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Put a fake qemu-x86_64 on PATH. Call the result with each CPU's plan."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    qemu = bin_dir / "qemu-x86_64"
    qemu.write_text(_FAKE_QEMU.format(python=sys.executable), encoding="utf-8")
    qemu.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    def plan(below: object, at: object, **control: object) -> Path:
        runs = {"Westmere": below, "Haswell": at}
        runs |= {key.replace("_", " "): value for key, value in control.items()}
        # A crash holds the process while the host's crash handler reads it, so
        # only a plan that hangs gets the short limit.
        if "hang" in runs.values():
            monkeypatch.setattr(cpu_floor, "_QEMU_TIMEOUT", 2)
        (bin_dir / "plan.json").write_text(json.dumps(runs), encoding="utf-8")
        return qemu

    return plan


@pytest.mark.parametrize(
    ("below", "at", "failing"),
    [
        (REFUSES, RUNS, []),
        (REFUSES, [2, "error: unexpected argument '--version'\n"], []),
        (REFUSES, "hang", []),
        ("sigill", RUNS, ["Westmere: killed by SIGILL"]),
        (RUNS, RUNS, ["Westmere: exit 0"]),
        ([1, "config not found\n"], RUNS, ["Westmere: exit 1 (config not found)"]),
        ("hang", RUNS, ["Westmere: still running after 2s"]),
        (REFUSES, "sigill", ["Haswell: killed by SIGILL"]),
        (REFUSES, REFUSES, ["Haswell: exit 1 (error: this CPU reports"]),
    ],
    ids=[
        "refuses-then-runs",
        "floor-cpu-exits-nonzero",
        "floor-cpu-keeps-running",
        "no-check-sigill",
        "no-check-runs",
        "exit-1-without-the-message",
        "below-floor-hangs",
        "floor-cpu-sigill",
        "floor-cpu-refused",
    ],
)
def test_floor_problems(
    fake_qemu: Any, tmp_path: Path, below: object, at: object, failing: list[str]
) -> None:
    qemu = fake_qemu(below, at)
    problems = cpu_floor.floor_problems(str(qemu), tmp_path / "app-linux-amd64")
    assert len(problems) == len(failing)
    for problem, part in zip(problems, failing, strict=True):
        assert f"app-linux-amd64 on -cpu {part}" in problem
    if failing and failing[0].startswith("Westmere"):
        assert "scalo::require_cpu_floor!()" in problems[0]


def test_floor_problems_without_scalo_names_the_config(
    fake_qemu: Any, tmp_path: Path
) -> None:
    qemu = fake_qemu("sigill", RUNS)
    problems = cpu_floor.floor_problems(str(qemu), tmp_path / "app", scalo=False)
    assert len(problems) == 1
    assert "scalo::" not in problems[0]
    assert "build.rust.cpu_floor.enabled: auto" in problems[0]
    assert "build.rust.cpu_floor.check: warn" in problems[0]


@pytest.mark.parametrize(
    ("lock", "expected"),
    [
        ('[[package]]\nname = "scalo"\nversion = "2.40.0"\n', True),
        ('[[package]]\nname = "scalo-macros"\nversion = "1.0.0"\n', False),
        ('[[package]]\nname = "grippo"\nversion = "0.5.0"\n', False),
        ("version = 4\n", False),
        ("not = [toml", False),
        (None, False),
    ],
    ids=["scalo", "similar-name", "other-crate", "no-packages", "malformed", "no-lock"],
)
def test_links_scalo(tmp_path: Path, lock: str | None, expected: bool) -> None:
    if lock is not None:
        (tmp_path / "Cargo.lock").write_text(lock, encoding="utf-8")
    assert cpu_floor.links_scalo(tmp_path) is expected


@pytest.mark.parametrize(
    ("mode", "below", "passes"),
    [
        ("blocking", REFUSES, True),
        ("blocking", "sigill", False),
        ("warn", "sigill", True),
        ("disabled", "sigill", True),
    ],
)
def test_check_binary_modes(
    fake_qemu: Any, tmp_path: Path, mode: str, below: object, passes: bool
) -> None:
    fake_qemu(below, RUNS)
    assert cpu_floor.check_binary(tmp_path / "app", mode) is passes


@pytest.mark.parametrize(
    ("ci", "installs", "passes"),
    [(False, False, True), (True, False, False)],
    ids=["local-skips", "ci-install-fails"],
)
def test_check_binary_without_qemu(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ci: bool,
    installs: bool,
    passes: bool,
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(cpu_floor, "is_ci", lambda: ci)
    monkeypatch.setattr(cpu_floor, "apt_install", lambda _p: 0 if installs else 100)
    assert cpu_floor.check_binary(tmp_path / "app", "blocking") is passes


LIBC = Path("/usr/lib/x86_64-linux-gnu/libc.so.6")
LOADER = Path("/usr/lib64/ld-linux-x86-64.so.2")


@pytest.fixture
def userland(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Stand in for ldd, dpkg and apt. Call the result with what each returns."""
    sysroot = tmp_path / "sysroot"

    def set_up(
        libs: list[Path], owner: str | None = "libc6", built: str | None = None
    ) -> Path:
        which = shutil.which
        apt_tools = ("dpkg-query", "apt-get")
        monkeypatch.setattr(
            cpu_floor.shutil,
            "which",
            lambda n: f"/usr/bin/{n}" if n in apt_tools else which(n),
        )
        monkeypatch.setattr(cpu_floor, "_shared_libs", lambda _b: libs)
        monkeypatch.setattr(cpu_floor, "_owner", lambda _p: owner)
        monkeypatch.setattr(
            cpu_floor, "_baseline_sysroot", lambda _pkgs: built or sysroot
        )
        return sysroot

    return set_up


@pytest.mark.parametrize(
    ("libs", "control", "owner", "built", "uses_sysroot", "problem"),
    [
        ([], {"libc": "sigill"}, "libc6", None, False, None),
        ([LIBC, LOADER], {}, "libc6", None, False, None),
        ([LIBC, LOADER], {"libc": "sigill"}, "libc6", None, True, None),
        (
            [LIBC, LOADER],
            {"libc": "sigill", "sysroot_libc": "sigill"},
            "libc6",
            None,
            False,
            "the baseline libc from libc6 fails on -cpu Westmere",
        ),
        ([LIBC], {"libc": "sigill"}, None, None, False, "no dpkg package owns"),
        (
            [LIBC],
            {"libc": [132, ""]},
            "libc6",
            "apt-get update exit 100 (E: no network)",
            False,
            "apt-get update exit 100",
        ),
    ],
    ids=[
        "static-binary",
        "host-libc-runs",
        "host-libc-sigill-baseline-runs",
        "baseline-libc-sigill",
        "library-without-a-package",
        "apt-fails",
    ],
)
def test_userland(
    fake_qemu: Any,
    userland: Any,
    tmp_path: Path,
    libs: list[Path],
    control: dict[str, object],
    owner: str | None,
    built: str | None,
    uses_sysroot: bool,
    problem: str | None,
) -> None:
    qemu = fake_qemu(REFUSES, RUNS, **control)
    sysroot = userland(libs, owner, built)
    got, harness = cpu_floor._userland(str(qemu), tmp_path / "app")
    assert got == (sysroot if uses_sysroot else None)
    assert (harness is None) is (problem is None)
    if problem:
        assert harness is not None
        assert problem in harness
    log = qemu.parent / "calls.log"
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    assert any(LIBC.name in c for c in calls) is bool(libs)


def test_userland_without_apt(
    fake_qemu: Any, userland: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    qemu = fake_qemu(REFUSES, RUNS, libc="sigill")
    userland([LIBC])
    which = shutil.which
    monkeypatch.setattr(
        cpu_floor.shutil, "which", lambda n: None if n == "apt-get" else which(n)
    )
    _, harness = cpu_floor._userland(str(qemu), tmp_path / "app")
    assert harness == "apt-get not on PATH to fetch baseline packages"


@pytest.mark.parametrize(
    ("control", "mode", "passes", "message"),
    [
        ({"libc": "sigill"}, "blocking", True, None),
        (
            {"libc": "sigill", "sysroot_libc": "sigill"},
            "blocking",
            False,
            "harness invalid, not app",
        ),
        ({"libc": "sigill", "sysroot_libc": "sigill"}, "warn", True, None),
    ],
    ids=["baseline-sysroot-passes", "harness-blocks", "harness-warns"],
)
def test_check_binary_on_an_above_floor_host(
    fake_qemu: Any,
    userland: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    control: dict[str, object],
    mode: str,
    passes: bool,
    message: str | None,
) -> None:
    qemu = fake_qemu(REFUSES, RUNS, **control)
    sysroot = userland([LIBC, LOADER])
    errors: list[str] = []
    monkeypatch.setattr(cpu_floor, "error", errors.append)
    assert cpu_floor.check_binary(tmp_path / "app", mode) is passes
    calls = [
        json.loads(c)
        for c in (qemu.parent / "calls.log").read_text(encoding="utf-8").splitlines()
    ]
    app_runs = [c for c in calls if c[-2:] == [str(tmp_path / "app"), "--version"]]
    if passes and mode == "blocking":
        assert [c[:2] for c in app_runs] == [["-L", str(sysroot)]] * 2
    if message:
        assert any(message in e for e in errors)
        assert not app_runs


_ELF = Path("/bin/true")
_NEEDS_BINUTILS = pytest.mark.skipif(
    not _ELF.is_file() or not shutil.which("objcopy") or not shutil.which("readelf"),
    reason="needs /bin/true, objcopy and readelf",
)


def _notes(path: Path) -> str:
    return subprocess.run(
        ["readelf", "-n", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


@_NEEDS_BINUTILS
def test_the_copy_has_no_isa_note(tmp_path: Path) -> None:
    assert "ISA needed" in _notes(_ELF)
    copy = cpu_floor._without_isa_note(_ELF, tmp_path)
    assert copy == tmp_path / _ELF.name
    assert "ISA needed" not in _notes(copy)
    assert "NT_GNU_BUILD_ID" in _notes(copy)


@pytest.mark.parametrize("missing", [True, False], ids=["no-objcopy", "objcopy-fails"])
def test_the_binary_as_built_when_no_copy_is_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: bool
) -> None:
    binary = tmp_path / "app"
    binary.write_text("not an ELF", encoding="utf-8")
    if missing:
        monkeypatch.setattr(cpu_floor.shutil, "which", lambda _n: None)
    work = tmp_path / "work"
    work.mkdir()
    assert cpu_floor._without_isa_note(binary, work) == binary


@_NEEDS_BINUTILS
def test_check_binary_runs_the_copy(fake_qemu: Any, tmp_path: Path) -> None:
    app = tmp_path / "app"
    shutil.copy(_ELF, app)
    qemu = fake_qemu(REFUSES, RUNS)
    assert cpu_floor.check_binary(app, "blocking") is True
    runs = [
        json.loads(c)
        for c in (qemu.parent / "calls.log").read_text(encoding="utf-8").splitlines()
    ]
    programs = [Path(c[c.index("-cpu") + 2]) for c in runs]
    app_runs = [p for p in programs if p.name == "app"]
    assert len(app_runs) == 2
    assert app not in app_runs


@pytest.mark.skipif(
    shutil.which("ldd") is None or shutil.which("dpkg-query") is None,
    reason="needs ldd and dpkg",
)
def test_shared_libs_and_owner_on_this_host() -> None:
    libs = cpu_floor._shared_libs(Path("/bin/ls"))
    libc = cpu_floor._libc(libs)
    assert libc is not None
    assert all(lib.is_absolute() for lib in libs)
    assert cpu_floor._owner(libc) == "libc6"
    assert cpu_floor._owner(Path("/no/such/file.so")) is None


def test_shared_libs_of_a_non_elf_file(tmp_path: Path) -> None:
    script = tmp_path / "app"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    assert cpu_floor._shared_libs(script) == []


@pytest.fixture
def start_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Point the start files at one temp file and readelf at a fake that prints ``notes``."""
    bin_dir = tmp_path / "readelf-bin"
    bin_dir.mkdir()
    crt = tmp_path / "Scrt1.o"
    crt.write_bytes(b"")
    monkeypatch.setattr(cpu_floor, "_START_FILES", (crt,))
    monkeypatch.setattr(cpu_floor, "_WARNED", set())
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    def notes(text: str) -> None:
        readelf = bin_dir / "readelf"
        readelf.write_text(f"#!{sys.executable}\nprint({text!r})\n", encoding="utf-8")
        readelf.chmod(0o755)

    return notes


V3_NOTE = "      Properties: x86 ISA needed: x86-64-baseline, x86-64-v2, x86-64-v3"


@pytest.mark.parametrize(
    ("notes", "level"),
    [
        (V3_NOTE, "x86-64-v3"),
        ("      Properties: x86 ISA needed: x86-64-baseline", "x86-64-baseline"),
        ("      Properties: x86 feature: IBT, SHSTK", None),
    ],
    ids=["amd64v3", "baseline", "no-isa-note"],
)
def test_userland_isa_level(start_file: Any, notes: str, level: str | None) -> None:
    start_file(notes)
    assert cpu_floor.userland_isa_level() == level


def test_userland_isa_level_without_start_files(
    start_file: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    start_file(V3_NOTE)
    monkeypatch.setattr(cpu_floor, "_START_FILES", (tmp_path / "missing.o",))
    assert cpu_floor.userland_isa_level() is None


@pytest.mark.parametrize(
    ("notes", "warned"),
    [(V3_NOTE, 1), ("      Properties: x86 ISA needed: x86-64-baseline", 0)],
    ids=["v3-userland-warns-once", "baseline-userland-silent"],
)
def test_floor_off_warns_on_a_raised_userland(
    start_file: Any,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    notes: str,
    warned: int,
) -> None:
    start_file(notes)
    warnings: list[str] = []
    monkeypatch.setattr(cpu_floor, "warn", warnings.append)
    for _ in range(2):
        assert floor_for(_config(enabled=False), _environ(repo), repo) == {}
    assert len(warnings) == warned
    if warned:
        assert "x86-64-v3" in warnings[0]


def test_floor_on_never_warns_about_the_userland(
    start_file: Any, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start_file(V3_NOTE)
    warnings: list[str] = []
    monkeypatch.setattr(cpu_floor, "warn", warnings.append)
    assert floor_for(_config(), _environ(repo), repo)
    assert warnings == []


@pytest.mark.parametrize(
    ("value", "mode"),
    [
        (None, "blocking"),
        ("warn", "warn"),
        ("disabled", "disabled"),
        ("off", "blocking"),
    ],
)
def test_check_mode(value: str | None, mode: str) -> None:
    raw = {} if value is None else {"check": value}
    assert cpu_floor.check_mode(_config(**raw)) == mode


@pytest.mark.parametrize(
    ("floored", "mode", "rc"),
    [(True, "blocking", 1), (True, "warn", 0), (False, "blocking", 0)],
    ids=["floor-blocks", "floor-warns", "no-floor-no-check"],
)
def test_packaging_checks_floor_binaries(
    fake_qemu: Any,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    floored: bool,
    mode: str,
    rc: int,
) -> None:
    fake_qemu("sigill", RUNS)
    monkeypatch.chdir(repo)
    monkeypatch.delenv("CARGO_TARGET_DIR", raising=False)
    built = repo / "target" / GNU / "release" / "app"
    _write(built, "binary")
    monkeypatch.setattr(build, "_strip_binary", lambda *_a: True)
    monkeypatch.setattr(build, "_verify_binary", lambda *_a: True)
    config = _config(targets=[GNU]) if floored else _config(enabled=False)
    with cpu_floor.cpu_floor(config, _environ(repo), cwd=repo):
        assert build._package_binaries([GNU], ["app"], floor_check=mode) == rc
