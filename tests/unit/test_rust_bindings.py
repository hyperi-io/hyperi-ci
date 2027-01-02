# Project:   HyperI CI
# File:      tests/unit/test_rust_bindings.py
# Purpose:   Tests for maturin binding discovery, wheel argv, stamping and publish
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import base64
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from typing import Any

import pytest
from scalo.logger import logger

from hyperi_ci.config import CIConfig
from hyperi_ci.languages.python import parallel
from hyperi_ci.languages.python import release as py_release
from hyperi_ci.languages.rust import baseline_wheel, bindings, cpu_floor
from hyperi_ci.memwatch import WatchSettings
from hyperi_ci.stamp import STAMPED_ENV, StampError
from hyperi_ci.versions import tool_version

MATURIN = '[build-system]\nbuild-backend = "maturin"\n'
_NOTICES = "THIRD-PARTY-NOTICES"
BINDING_CARGO = '[package]\nname = "x-py"\nversion = "0.1.0"\n\n[workspace]\n'


def _config(python_bindings: dict[str, Any] | None = None) -> CIConfig:
    raw = {"build": {"python_bindings": python_bindings}} if python_bindings else {}
    return CIConfig(_raw=raw)


def _binding(root: Path, name: str, pyproject: str = MATURIN) -> Path:
    path = root / name
    path.mkdir()
    (path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    (path / "Cargo.toml").write_text(BINDING_CARGO, encoding="utf-8")
    return path


_REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"
_CRATE = '[package]\nname = "{}"\nversion = "{}"\nedition = "2021"\n{}'


def _registry_core(version: str) -> str:
    return (
        f'[[package]]\nname = "core"\nversion = "{version}"\nsource = "{_REGISTRY}"\n'
    )


def _lock(
    *,
    xpy: str = "0.1.0",
    core: str = "0.1.0",
    serde: str = "1.0.0",
    checksum: str = "aa",
    deps: str = '"core", "serde"',
    extra: str = "",
    lock_version: int = 4,
) -> str:
    return (
        f"version = {lock_version}\n\n"
        f'[[package]]\nname = "x-py"\nversion = "{xpy}"\ndependencies = [{deps}]\n\n'
        f'[[package]]\nname = "core"\nversion = "{core}"\n\n'
        f'[[package]]\nname = "serde"\nversion = "{serde}"\n'
        f'source = "{_REGISTRY}"\nchecksum = "{checksum}"\n\n{extra}'
    )


def _path_crates(root: Path) -> list[str]:
    """Lay out a root crate ``core`` with an x-py binding over it, locked at 0.1.0.

    Returns the ``cargo metadata`` argv for the binding, offline.
    """
    deps = '\n[dependencies]\ncore = { path = ".." }\n\n[workspace]\n'
    for crate, name, tail in ((root, "core", ""), (root / "x-py", "x-py", deps)):
        (crate / "src").mkdir(parents=True)
        (crate / "src" / "lib.rs").write_text("", encoding="utf-8")
        manifest = _CRATE.format(name, "0.1.0", tail)
        (crate / "Cargo.toml").write_text(manifest, encoding="utf-8")
    cargo = ["cargo", "metadata", "--format-version", "1", "--offline"]
    argv = [*cargo, "--manifest-path", str(root / "x-py" / "Cargo.toml")]
    subprocess.run(argv, check=True, capture_output=True)
    return argv


def _stamp_crates(root: Path, version: str) -> None:
    for manifest in (root / "Cargo.toml", root / "x-py" / "Cargo.toml"):
        text = manifest.read_text(encoding="utf-8")
        stamped = text.replace('"0.1.0"', f'"{version}"', 1)
        manifest.write_text(stamped, encoding="utf-8")


class TestFindBindings:
    def test_finds_maturin_projects_one_level_down_only(self, tmp_path: Path) -> None:
        _binding(tmp_path, "b-py", MATURIN + '[project]\nrequires-python = ">=3.14"\n')
        _binding(tmp_path, "a-py")
        _binding(
            tmp_path, "docs", '[build-system]\nbuild-backend = "hatchling.build"\n'
        )
        (tmp_path / "deep" / "x-py").mkdir(parents=True)
        (tmp_path / "deep" / "x-py" / "pyproject.toml").write_text(MATURIN)
        (tmp_path / "broken").mkdir()
        (tmp_path / "broken" / "pyproject.toml").write_text("not = [toml")

        found = bindings.find_bindings(_config(), tmp_path)

        assert [(b.path.name, b.requires_python) for b in found] == [
            ("a-py", ""),
            ("b-py", ">=3.14"),
        ]

    @pytest.mark.parametrize(
        ("setting", "expected"),
        [
            ({"enabled": False}, []),
            ({"paths": ["b-py"]}, ["b-py"]),
            ({"paths": []}, ["a-py", "b-py"]),
        ],
    )
    def test_config_turns_off_or_names_bindings(
        self, tmp_path: Path, setting: dict[str, Any], expected: list[str]
    ) -> None:
        _binding(tmp_path, "a-py")
        _binding(tmp_path, "b-py")

        found = bindings.find_bindings(_config(setting), tmp_path)

        assert [b.path.name for b in found] == expected

    @pytest.mark.parametrize(
        ("paths", "message"),
        [
            (["docs"], "has no pyproject.toml built by maturin"),
            (["missing"], "has no pyproject.toml built by maturin"),
            (["../elsewhere"], "must be relative to the repo root"),
            ("a-py", "must be a list of paths"),
        ],
    )
    def test_a_bad_paths_entry_is_refused(
        self, tmp_path: Path, paths: object, message: str
    ) -> None:
        _binding(tmp_path, "a-py")
        _binding(
            tmp_path, "docs", '[build-system]\nbuild-backend = "hatchling.build"\n'
        )

        with pytest.raises(ValueError, match=message):
            bindings.find_bindings(_config({"paths": paths}), tmp_path)


class TestTestPythons:
    @pytest.mark.parametrize(
        ("setting", "expected"),
        [
            (None, []),
            ([], []),
            (["3.14", "3.15"], ["3.14", "3.15"]),
            ([" 3.14t "], ["3.14t"]),
        ],
    )
    def test_the_list_is_read_in_order(
        self, setting: object, expected: list[str]
    ) -> None:
        config = _config({"test_pythons": setting} if setting is not None else None)

        assert bindings.binding_pythons(config) == expected

    @pytest.mark.parametrize("setting", ["3.15", [3.15], [""], ["3.14", None]])
    def test_anything_but_a_list_of_versions_is_refused(self, setting: object) -> None:
        with pytest.raises(ValueError, match="test_pythons must be a list"):
            bindings.binding_pythons(_config({"test_pythons": setting}))

    def test_a_bad_list_fails_the_test_stage(self, tmp_path: Path) -> None:
        _binding(tmp_path, "a-py")
        config = _config({"test_pythons": "3.15"})

        assert bindings.test_bindings(config, tmp_path, "x86_64-unknown-linux-gnu") == 1


class TestBindingPytestWorkers:
    @pytest.fixture(autouse=True)
    def _clean_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HYPERCI_TEST_WORKERS", raising=False)
        monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
        monkeypatch.setattr(parallel, "xdist_version", lambda _cmd: (3, 8))

    @pytest.mark.parametrize(
        ("parallel_setting", "pytest_section", "expected_tail"),
        [
            (3, "", ["-n", "3", "--dist", "worksteal"]),
            (3, '[tool.pytest.ini_options]\naddopts = "-n 2"\n', []),
            (3, '[tool.pytest.ini_options]\naddopts = "-p no:xdist"\n', []),
            (False, "", []),
            (
                False,
                '[dependency-groups]\ntest = ["hypothesis==6.170.17"]\n',
                [],
            ),
        ],
    )
    def test_the_binding_suite_runs_on_xdist_unless_told_not_to(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        parallel_setting: object,
        pytest_section: str,
        expected_tail: list[str],
    ) -> None:
        path = _binding(tmp_path, "a-py", MATURIN + pytest_section)
        (path / "tests").mkdir()
        pytest_runs: list[list[str]] = []

        def fake_stream(cmd: list[str], **_kwargs: Any) -> tuple[int, str]:
            if cmd[0] == "uv" and "--isolated" in cmd:
                pytest_runs.append(cmd)
            else:
                out = Path(cmd[cmd.index("--out") + 1])
                (out / "a_py-0.1.0-cp315-cp315-linux_x86_64.whl").touch()
            return 0, ""

        monkeypatch.setattr(bindings, "stream_cmd", fake_stream)
        config = CIConfig(_raw={"test": {"python": {"parallel": parallel_setting}}})

        rc = bindings.test_bindings(config, tmp_path, "x86_64-unknown-linux-gnu")

        assert rc == 0
        [argv] = pytest_runs
        tests_at = argv.index(str(path / "tests"))
        assert "pytest-xdist" in argv[:tests_at]
        assert ("hypothesis==6.170.17" in argv) == (
            "dependency-groups" in pytest_section
        )
        assert argv[tests_at + 1 :] == expected_tail

    def test_a_run_the_memory_watch_stops_fails_the_stage(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (_binding(tmp_path, "a-py", MATURIN) / "tests").mkdir()
        runs: list[list[str]] = []

        class _Stopped:
            aborted = True

            def __init__(
                self, _settings: WatchSettings, *, record: Path | None
            ) -> None:
                assert record == Path("record")

            def __call__(self, _elapsed: float, _pid: int) -> None:
                pass

        def fake_stream(cmd: list[str], **kwargs: Any) -> tuple[int, str]:
            runs.append(cmd)
            assert isinstance(kwargs["on_heartbeat"], _Stopped)
            return 0, ""

        monkeypatch.setattr(bindings, "MemoryWatch", _Stopped)
        monkeypatch.setattr(bindings, "record_file", lambda: Path("record"))
        monkeypatch.setattr(bindings, "stream_cmd", fake_stream)

        rc = bindings.test_bindings(
            CIConfig(_raw={}),
            tmp_path,
            "x86_64-unknown-linux-gnu",
            WatchSettings(50, 4),
        )

        assert rc == 1
        [build] = runs
        assert "--isolated" not in build


class TestTestRequirements:
    @pytest.mark.parametrize(
        ("groups", "expected"),
        [
            ("", []),
            ('[dependency-groups]\nlint = ["ruff"]\n', []),
            (
                '[dependency-groups]\ntest = ["hypothesis==6.170.17", "mypy"]\n',
                ["hypothesis==6.170.17", "mypy"],
            ),
            ('[dependency-groups]\nTest = ["mypy"]\n', ["mypy"]),
            (
                "[dependency-groups]\n"
                'typing = ["mypy"]\n'
                'test = ["hypothesis", {include-group = "typing"}]\n',
                ["hypothesis", "mypy"],
            ),
        ],
    )
    def test_the_test_group_is_read_and_expanded(
        self, tmp_path: Path, groups: str, expected: list[str]
    ) -> None:
        path = _binding(tmp_path, "a-py", MATURIN + groups)

        found = bindings.test_requirements(bindings.Binding(path, ""))

        assert found == expected

    @pytest.mark.parametrize(
        ("groups", "message"),
        [
            ('[dependency-groups]\ntest = "mypy"\n', "must be a list"),
            ("[dependency-groups]\ntest = [3]\n", "neither a requirement"),
            (
                '[dependency-groups]\ntest = [{include-group = "missing"}]\n',
                "group missing must be a list",
            ),
            (
                '[dependency-groups]\ntest = [{include-group = "test"}]\n',
                "includes itself",
            ),
            ('dependency-groups = ["x"]\n', "must be a table"),
        ],
    )
    def test_a_bad_group_is_refused(
        self, tmp_path: Path, groups: str, message: str
    ) -> None:
        path = _binding(tmp_path, "a-py", groups + MATURIN)

        with pytest.raises(ValueError, match=message):
            bindings.test_requirements(bindings.Binding(path, ""))


class TestWheels:
    @pytest.mark.parametrize(
        ("target", "expected"),
        [
            (
                "x86_64-unknown-linux-gnu",
                [
                    ("x86_64-unknown-linux-gnu", "manylinux_2_28"),
                    ("x86_64-unknown-linux-musl", "musllinux_1_2"),
                ],
            ),
            (
                "aarch64-unknown-linux-gnu",
                [
                    ("aarch64-unknown-linux-gnu", "manylinux_2_28"),
                    ("aarch64-unknown-linux-musl", "musllinux_1_2"),
                ],
            ),
            ("aarch64-apple-darwin", [("aarch64-apple-darwin", "")]),
            ("x86_64-pc-windows-msvc", [("x86_64-pc-windows-msvc", "")]),
        ],
    )
    def test_each_leg_builds_its_own_arch(
        self, target: str, expected: list[tuple[str, str]]
    ) -> None:
        specs = bindings.wheel_specs(target)

        assert [(s.target, s.compatibility) for s in specs] == expected

    def test_a_linux_release_wheel_uses_zig_and_the_pinned_maturin(
        self, tmp_path: Path
    ) -> None:
        binding = bindings.Binding(tmp_path / "x-py", "")
        spec = bindings.WheelSpec("x86_64-unknown-linux-musl", "musllinux_1_2")

        argv = bindings.build_argv(binding, spec, tmp_path / "out", release=True)

        assert argv[:4] == [
            "uvx",
            "--from",
            f"maturin[zig]=={tool_version('maturin')}",
            "maturin",
        ]
        assert argv[argv.index("--out") + 1] == str(tmp_path / "out")
        assert argv[argv.index("--target") + 1] == "x86_64-unknown-linux-musl"
        assert argv[argv.index("--manifest-path") + 1] == str(
            tmp_path / "x-py" / "Cargo.toml"
        )
        assert argv[-4:] == ["--release", "--zig", "--compatibility", "musllinux_1_2"]

    def test_a_native_debug_wheel_has_no_zig_and_no_release(
        self, tmp_path: Path
    ) -> None:
        binding = bindings.Binding(tmp_path, "")
        spec = bindings.WheelSpec("aarch64-apple-darwin")

        argv = bindings.build_argv(binding, spec, tmp_path, release=False)

        assert "--zig" not in argv
        assert "--release" not in argv

    @pytest.mark.parametrize(("lock", "locked"), [(True, True), (False, False)])
    def test_a_binding_with_its_own_lock_builds_locked(
        self, tmp_path: Path, lock: bool, locked: bool
    ) -> None:
        if lock:
            (tmp_path / "Cargo.lock").write_text("version = 4\n", encoding="utf-8")
        binding = bindings.Binding(tmp_path, "")
        spec = bindings.WheelSpec("x86_64-unknown-linux-gnu")

        argv = bindings.build_argv(binding, spec, tmp_path / "out", release=True)

        assert ("--locked" in argv) is locked

    @pytest.mark.parametrize(
        ("before", "after", "equal"),
        [
            pytest.param(
                _lock(), _lock(xpy="0.4.7", core="0.4.7"), True, id="local-moved"
            ),
            pytest.param(
                _lock(
                    deps='"core 0.1.0", "core 0.4.7", "serde"',
                    extra=_registry_core("0.4.7"),
                ),
                _lock(
                    core="0.4.7",
                    deps=f'"core 0.4.7", "core 0.4.7 ({_REGISTRY})", "serde"',
                    extra=_registry_core("0.4.7"),
                ),
                True,
                id="local-moved-onto-a-registry-namesake",
            ),
            pytest.param(_lock(), _lock(serde="1.0.1"), False, id="registry-moved"),
            pytest.param(_lock(), _lock(checksum="bb"), False, id="checksum-changed"),
            pytest.param(
                _lock(), _lock(extra=_registry_core("2.0.0")), False, id="package-added"
            ),
            pytest.param(
                _lock(), _lock(deps='"core", "log", "serde"'), False, id="dep-added"
            ),
            pytest.param(_lock(), _lock(lock_version=3), False, id="format-changed"),
            pytest.param(_lock(), _lock(), True, id="unchanged"),
            pytest.param(
                _lock(), _lock(core="0.2.0"), False, id="unstamped-local-drift"
            ),
        ],
    )
    def test_only_a_stamp_explains_a_lock_change(
        self, before: str, after: str, equal: bool
    ) -> None:
        stale = bindings.moved_beyond_stamp(before, after, "0.4.7")

        assert stale is not equal

    def test_no_stamp_leaves_the_lock_and_runs_no_cargo(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "Cargo.lock").write_text(_lock(), encoding="utf-8")
        monkeypatch.setenv("PATH", str(tmp_path / "no-bin"))

        rc = bindings.refresh_stamped_lock(bindings.Binding(tmp_path, ""), tmp_path)

        assert rc == 0
        assert (tmp_path / "Cargo.lock").read_text(encoding="utf-8") == _lock()

    @pytest.mark.skipif(shutil.which("cargo") is None, reason="needs cargo")
    @pytest.mark.parametrize("stale", [False, True], ids=["current", "stale"])
    def test_a_stamped_lock_refreshes_only_when_otherwise_current(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stale: bool
    ) -> None:
        argv = _path_crates(tmp_path)
        lock = tmp_path / "x-py" / "Cargo.lock"
        committed = lock.read_bytes()
        if stale:
            util = tmp_path / "util"
            (util / "src").mkdir(parents=True)
            (util / "src" / "lib.rs").write_text("", encoding="utf-8")
            manifest = _CRATE.format("util", "0.1.0", "")
            (util / "Cargo.toml").write_text(manifest, encoding="utf-8")
            binding = tmp_path / "x-py" / "Cargo.toml"
            text = binding.read_text(encoding="utf-8")
            added = text.replace(
                "[workspace]", 'util = { path = "../util" }\n[workspace]'
            )
            binding.write_text(added, encoding="utf-8")
        _stamp_crates(tmp_path, "0.4.7")
        monkeypatch.setenv(STAMPED_ENV, "0.4.7")

        binding = bindings.Binding(tmp_path / "x-py", "")
        rc = bindings.refresh_stamped_lock(binding, tmp_path)

        assert rc == (1 if stale else 0)
        if stale:
            assert lock.read_bytes() == committed
        else:
            subprocess.run([*argv, "--locked"], check=True, capture_output=True)
            assert 'name = "core"\nversion = "0.4.7"' in lock.read_text("utf-8")

    def test_an_interpreter_goes_to_maturin_only_when_named(
        self, tmp_path: Path
    ) -> None:
        binding = bindings.Binding(tmp_path, "")
        spec = bindings.WheelSpec("x86_64-unknown-linux-gnu")

        named = bindings.build_argv(
            binding, spec, tmp_path, release=False, interpreter="/py/3.15/bin/python"
        )
        unnamed = bindings.build_argv(binding, spec, tmp_path, release=False)

        assert named[named.index("--interpreter") + 1] == "/py/3.15/bin/python"
        assert "--interpreter" not in unnamed

    @pytest.mark.parametrize(
        ("setting", "expected"),
        [
            (
                "",
                ["LICEN[CS]E*", "COPYING*", "NOTICE*", "AUTHORS*", _NOTICES],
            ),
            ('license-files = ["LICENSES/*"]\n', ["LICENSES/*", _NOTICES]),
        ],
        ids=["unset", "set"],
    )
    @pytest.mark.parametrize("committed", [None, b"an old copy\n"])
    def test_the_notices_are_named_for_the_build_and_put_back(
        self, tmp_path: Path, setting: str, expected: list[str], committed: bytes | None
    ) -> None:
        text = f'{MATURIN}\n[project]\nname = "x"  # kept\n{setting}'
        binding = bindings.Binding(_binding(tmp_path, "x-py", text), "")
        pyproject = binding.path / "pyproject.toml"
        notices = binding.path / _NOTICES
        if committed:
            notices.write_bytes(committed)

        with (
            pytest.raises(RuntimeError, match="maturin"),
            bindings.shipping_notices(binding, "crate licences\n"),
        ):
            project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
            assert project["license-files"] == expected
            assert notices.read_text(encoding="utf-8") == "crate licences\n"
            raise RuntimeError("maturin")

        assert pyproject.read_text(encoding="utf-8") == text
        assert (notices.read_bytes() if notices.is_file() else None) == committed

    @pytest.mark.skipif(shutil.which("cargo") is None, reason="needs cargo")
    @pytest.mark.parametrize("own_lock", [True, False], ids=["lock", "no-lock"])
    @pytest.mark.parametrize(
        ("project", "rc"),
        [('\n[project]\nname = "x"\n', 0), ("", 1)],
        ids=["project", "no-project"],
    )
    def test_a_wheel_ships_the_licences_of_the_crates_it_links(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        own_lock: bool,
        project: str,
        rc: int,
    ) -> None:
        root = tmp_path / "repo"
        third = tmp_path / "third"
        _path_crates(root)
        (third / "src").mkdir(parents=True)
        (third / "src" / "lib.rs").write_text("", encoding="utf-8")
        manifest = _CRATE.format("third", "2.0.0", 'license = "MIT"\n')
        (third / "Cargo.toml").write_text(manifest, encoding="utf-8")
        (third / "LICENSE").write_text("Copyright Third\n", encoding="utf-8")
        # The binding links our own core crate, which copied code in.
        (root / "LICENSES").mkdir()
        (root / "LICENSES" / "zlib-Zlib.txt").write_text("zlib text", encoding="utf-8")
        cargo = root / "x-py" / "Cargo.toml"
        text = cargo.read_text(encoding="utf-8")
        linked = 'third = { path = "../../third" }\n\n[workspace]'
        cargo.write_text(text.replace("[workspace]", linked), encoding="utf-8")
        lock = cargo.with_name("Cargo.lock")
        if own_lock:
            subprocess.run(
                ["cargo", "metadata", "--offline", "--format-version", "1"],
                check=True,
                capture_output=True,
                cwd=cargo.parent,
            )
        else:
            lock.unlink()
        (root / "x-py" / "pyproject.toml").write_text(
            MATURIN + project, encoding="utf-8"
        )
        # Stands in for maturin, which compiles for minutes: keeps what it was given.
        stub = tmp_path / "bin" / "uvx"
        stub.parent.mkdir()
        stub.write_text(
            f"#!/bin/sh\ncp x-py/{_NOTICES} dist/wheels/\n", encoding="utf-8"
        )
        stub.chmod(0o755)
        monkeypatch.setenv("PATH", str(stub.parent), prepend=os.pathsep)
        monkeypatch.setenv("CARGO_NET_OFFLINE", "true")
        monkeypatch.chdir(root)

        assert bindings.build_wheels(_config(), ["aarch64-apple-darwin"], root) == rc

        shipped = root / "dist" / "wheels" / _NOTICES
        assert shipped.is_file() is (rc == 0)
        if rc == 0:
            notices = shipped.read_text(encoding="utf-8")
            assert "third 2.0.0 (MIT)" in notices
            assert "Copyright Third" in notices
            _, _, ours = notices.partition("core 0.1.0")
            assert "LICENSES/zlib-Zlib.txt:\n\nzlib text" in ours
            assert "standard text" not in ours

    def test_no_bindings_builds_nothing(self, tmp_path: Path) -> None:
        rc = bindings.build_wheels(_config(), ["x86_64-unknown-linux-gnu"], tmp_path)

        assert rc == 0
        assert not (tmp_path / "dist").exists()


_FAKE_UVX = """#!{python}
# maturin writes a wheel whose module names the flags it was built with, and
# keeps a copy. Anything else goes to the real uvx.
import base64, hashlib, os, shutil, sys, zipfile
from pathlib import Path

args = sys.argv[1:]
if "maturin" not in args:
    os.execv({uvx!r}, ["uvx", *args])
flags = os.environ.get("RUSTFLAGS", "")
# With none named, maturin tags by the glibc each build links against.
plat = "manylinux_2_34" if "target-cpu=x86-64" in flags else "manylinux_2_39"
if "--compatibility" in args:
    plat = args[args.index("--compatibility") + 1]
plat += "_x86_64"
name = f"x-0.1.0-cp311-abi3-{{plat}}.whl"
files = {{
    "x/__init__.py": b"",
    "x/_x.abi3.so": f"flags={{flags}}".encode(),
    "x-0.1.0.dist-info/METADATA": b"Metadata-Version: 2.4\\nName: x\\nVersion: 0.1.0\\n",
    "x-0.1.0.dist-info/WHEEL": (
        f"Wheel-Version: 1.0\\nRoot-Is-Purelib: false\\nTag: cp311-abi3-{{plat}}\\n"
    ).encode(),
}}
record = ""
for path, data in files.items():
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
    record += f"{{path}},sha256={{digest.decode()}},{{len(data)}}\\n"
files["x-0.1.0.dist-info/RECORD"] = (record + "x-0.1.0.dist-info/RECORD,,\\n").encode()
out = Path(args[args.index("--out") + 1]) / name
with zipfile.ZipFile(out, "w") as wheel:
    for path, data in files.items():
        wheel.writestr(path, data)
made = Path({made!r})
made.mkdir(exist_ok=True)
shutil.copy(out, made / f"{{len(list(made.iterdir()))}}-{{name}}")
"""

_FAKE_UV = """#!/bin/sh
echo "$@" >> "$(dirname "$0")/uv.log"
case "$1 $2" in
  "venv --no-project")
    for last; do :; done
    mkdir -p "$last/bin" && : > "$last/bin/python" ;;
esac
"""


def _stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


_FAKE_QEMU = """#!{python}
# Runs the check's Python for real, with the fake package in reach.
import sys
from pathlib import Path

args = sys.argv[1:]
Path({log!r}).write_text(" ".join(args), encoding="utf-8")
if {rc}:
    sys.exit({rc})
sys.path.insert(0, {site!r})
exec(args[args.index("-c") + 1], {{"__name__": "__main__"}})
"""

# Importing it "loads" the extension module X_LOADS names, the plain one by default.
_FAKE_PACKAGE = """import os, sys, types

module = types.ModuleType("x._x")
module.__file__ = "/site/" + os.environ.get("X_LOADS", "x/_x.base.abi3.so")
sys.modules["x._x"] = module
"""


def _call(then: str = "", loads: str = "x/_x.base.abi3.so") -> dict[str, Any]:
    call = f"import os, sys\nos.environ['X_LOADS'] = '{loads}'\nimport x\n{then}"
    return {"x86_64_baseline_call": call}


@pytest.mark.skipif(
    sys.platform != "linux" or shutil.which("uvx") is None,
    reason="shell stubs, and uvx runs the pinned wheel",
)
class TestBaselineBuild:
    @pytest.fixture
    def stubs(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        fake = _FAKE_UVX.format(
            python=sys.executable,
            uvx=shutil.which("uvx"),
            made=str(tmp_path / "made"),
        )
        _stub(bin_dir, "uvx", fake)
        _stub(bin_dir, "rustup", "#!/bin/sh\n")
        monkeypatch.setenv("PATH", str(bin_dir), prepend=os.pathsep)
        monkeypatch.setenv("CARGO_NET_OFFLINE", "true")
        monkeypatch.delenv("CARGO_ENCODED_RUSTFLAGS", raising=False)
        monkeypatch.setenv("RUSTFLAGS", "-Cdebuginfo=0")
        return bin_dir

    @staticmethod
    def _on(**extra: Any) -> CIConfig:
        return _config(
            {"x86_64_baseline": True, "x86_64_baseline_call": "import x", **extra}
        )

    @pytest.mark.skipif(shutil.which("cargo") is None, reason="needs cargo")
    @pytest.mark.parametrize("on", [False, True], ids=["off", "on"])
    def test_only_the_glibc_wheel_gains_the_plain_module(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        stubs: Path,
        on: bool,
    ) -> None:
        root = tmp_path / "repo"
        _path_crates(root)
        pyproject = root / "x-py" / "pyproject.toml"
        pyproject.write_text(MATURIN + '[project]\nname = "x"\n', encoding="utf-8")
        monkeypatch.chdir(root)
        config = self._on() if on else _config()

        rc = bindings.build_wheels(config, ["x86_64-unknown-linux-gnu"], root)

        assert rc == 0
        made = {p.name: p for p in (tmp_path / "made").iterdir()}
        shipped = {p.name: p for p in (root / "dist" / "wheels").glob("*.whl")}
        assert len(made) == (3 if on else 2)
        glibc = "x-0.1.0-cp311-abi3-manylinux_2_28_x86_64.whl"
        musl = "x-0.1.0-cp311-abi3-musllinux_1_2_x86_64.whl"
        untouched = {musl: made[f"{len(made) - 1}-{musl}"]}
        if not on:
            untouched[glibc] = made[f"0-{glibc}"]
        for name, built in untouched.items():
            assert shipped[name].read_bytes() == built.read_bytes()
        if not on:
            return
        with zipfile.ZipFile(shipped[glibc]) as wheel:
            assert wheel.read("x/_x.abi3.so") == b"flags=-Cdebuginfo=0"
            plain = wheel.read("x/_x.base.abi3.so")
            assert plain == b"flags=-Cdebuginfo=0 -C target-cpu=x86-64"
            digest = base64.urlsafe_b64encode(hashlib.sha256(plain).digest())
            row = f"x/_x.base.abi3.so,sha256={digest.decode().rstrip('=')},{len(plain)}"
            assert row in wheel.read("x-0.1.0.dist-info/RECORD").decode()
        assert os.environ["RUSTFLAGS"] == "-Cdebuginfo=0"

    @pytest.mark.parametrize(
        ("name", "inherited", "kept"),
        [
            (
                "RUSTFLAGS",
                "-C target-cpu=x86-64-v3 -Cdebuginfo=0 -Ctarget-feature=+avx2",
                "-Cdebuginfo=0",
            ),
            (
                "RUSTFLAGS",
                "-Ctarget-cpu=native  -C target-feature=+avx2 -C debuginfo=0",
                "-C debuginfo=0",
            ),
            (
                "CARGO_ENCODED_RUSTFLAGS",
                "-C\x1ftarget-cpu=x86-64-v3\x1f-Ctarget-feature=+avx2\x1f-Clink-arg=a b",
                "-Clink-arg=a b",
            ),
        ],
        ids=["split-cpu", "joined-cpu", "encoded"],
    )
    def test_the_plain_build_drops_the_cpu_flags_it_inherits(
        self, tmp_path: Path, name: str, inherited: str, kept: str
    ) -> None:
        env = {name: inherited}
        separator = "\x1f" if name.startswith("CARGO") else " "

        with baseline_wheel.plain_x86_64(tmp_path, env):
            assert env[name] == separator.join([kept, "-C", "target-cpu=x86-64"])

        assert env == {name: inherited}

    @pytest.mark.parametrize(
        ("setting", "tested", "target", "qemu_rc", "rc", "emulated"),
        [
            ({}, True, "x86_64-unknown-linux-gnu", 0, 0, True),
            ({}, True, "x86_64-unknown-linux-gnu", 1, 1, True),
            ({}, True, "x86_64-unknown-linux-gnu", None, 0, False),
            (_call("sys.exit(0)"), True, "x86_64-unknown-linux-gnu", 0, 0, True),
            (_call("sys.exit(3)"), True, "x86_64-unknown-linux-gnu", 0, 1, True),
            (
                _call("sys.exit(0)", loads="x/_x.abi3.so"),
                True,
                "x86_64-unknown-linux-gnu",
                0,
                1,
                True,
            ),
            (_call("os._exit(0)"), True, "x86_64-unknown-linux-gnu", 0, 1, True),
            (
                _call(loads="other/_x.base.abi3.so"),
                True,
                "x86_64-unknown-linux-gnu",
                0,
                1,
                True,
            ),
            (
                {"test_pythons": ["3.14"]},
                False,
                "x86_64-unknown-linux-gnu",
                0,
                0,
                True,
            ),
            (
                _call(loads="x/_x.abi3.so"),
                False,
                "x86_64-unknown-linux-gnu",
                0,
                1,
                True,
            ),
            ({}, False, "aarch64-unknown-linux-gnu", 1, 0, False),
            ({}, True, "aarch64-unknown-linux-gnu", 1, 0, False),
            ({"x86_64_baseline": False}, True, "x86_64-unknown-linux-gnu", 1, 0, False),
            (
                {"x86_64_baseline_call": ""},
                True,
                "x86_64-unknown-linux-gnu",
                0,
                1,
                False,
            ),
        ],
        ids=[
            "runs",
            "fails",
            "no-qemu",
            "exit-0",
            "exit-nonzero",
            "exit-0-not-loaded",
            "_exit-0",
            "other-package-loaded",
            "no-tests",
            "no-tests-not-loaded",
            "no-tests-other-arch",
            "other-arch",
            "off",
            "no-call",
        ],
    )
    def test_the_binding_tests_run_the_plain_module_under_qemu(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        stubs: Path,
        setting: dict[str, Any],
        tested: bool,
        target: str,
        qemu_rc: int | None,
        rc: int,
        emulated: bool,
    ) -> None:
        pyproject = MATURIN + '[project]\nrequires-python = ">=3.12"\n'
        binding = _binding(tmp_path, "x-py", pyproject)
        if tested:
            (binding / "tests").mkdir()
        log = tmp_path / "qemu.log"
        site = tmp_path / "site"
        (site / "x").mkdir(parents=True)
        (site / "x" / "__init__.py").write_text(_FAKE_PACKAGE, encoding="utf-8")
        _stub(stubs, "uv", _FAKE_UV)
        if qemu_rc is None:
            monkeypatch.setattr(cpu_floor, "_QEMU", "no-such-qemu")
        else:
            fake = _FAKE_QEMU.format(
                python=sys.executable, log=str(log), rc=qemu_rc, site=str(site)
            )
            _stub(stubs, "qemu-x86_64", fake)
        monkeypatch.setattr(cpu_floor, "is_ci", lambda: False)
        monkeypatch.setattr(parallel, "xdist_version", lambda _cmd: (3, 8))
        monkeypatch.chdir(tmp_path)
        said: list[str] = []
        sink = logger.add(said.append, level="DEBUG", format="{message}")

        try:
            got = bindings.test_bindings(self._on(**setting), tmp_path, target)
        finally:
            logger.remove(sink)

        assert got == rc
        assert any("checked for -cpu" in line for line in said) is (
            emulated and rc == 0
        )
        uv_log = stubs / "uv.log"
        uv_ran = uv_log.read_text(encoding="utf-8") if uv_log.is_file() else ""
        assert ("pytest" in uv_ran) is (
            tested and setting.get("x86_64_baseline_call") != ""
        )
        assert log.is_file() is emulated
        if emulated:
            ran = log.read_text(encoding="utf-8")
            assert ran.startswith("-cpu qemu64 ")
            assert "import x" in ran
            assert "_x.base.abi3.so" in ran
            assert "venv --no-project --python >=3.12 " in uv_ran


class TestStamp:
    def test_stamps_cargo_and_a_static_pyproject_version(self, tmp_path: Path) -> None:
        static = _binding(
            tmp_path, "a-py", MATURIN + '[project]\nname = "a"\nversion = "0.0.1"\n'
        )
        dynamic = _binding(
            tmp_path, "b-py", MATURIN + '[project]\nname = "b"\ndynamic = ["version"]\n'
        )
        before = (dynamic / "pyproject.toml").read_text()

        bindings.stamp(_config(), tmp_path, "2.3.0")

        assert 'version = "2.3.0"' in (static / "Cargo.toml").read_text()
        assert 'version = "2.3.0"' in (static / "pyproject.toml").read_text()
        assert 'version = "2.3.0"' in (dynamic / "Cargo.toml").read_text()
        assert (dynamic / "pyproject.toml").read_text() == before

    @pytest.mark.parametrize(
        ("dependency", "expected"),
        [
            ('[dependencies]\ncore = { path = "../core", version = "0.1.0" }', "0.4.7"),
            ('[dependencies.core]\npath = "../core"\nversion = "=0.1.0"', "=0.4.7"),
            ('[dependencies]\ncore.path = "../core"\ncore.version = "~0.1"', "~0.4.7"),
            (
                "[target.'cfg(unix)'.build-dependencies]\n"
                'core = { version = "^0.1", path = "../core" } # shared',
                "^0.4.7",
            ),
            (
                '[workspace.dependencies]\ncore = { path = "../core", version = "0.1" }',
                "0.4.7",
            ),
            (
                '[dependencies]\ncore = { path = "../core", version = ">=0.1, <0.5" }',
                None,
            ),
            ('[dependencies]\ncore = { path = "../own", version = "3.1.0" }', None),
            ('[dependencies]\ncore = { path = "../gone", version = "3.1.0" }', None),
            ('[dependencies]\ncore = "0.1.0"', None),
        ],
        ids=[
            "inline",
            "sub-table",
            "dotted",
            "target-build",
            "workspace",
            "range-stays",
            "own-version-stays",
            "missing-crate-stays",
            "registry-stays",
        ],
    )
    def test_a_pin_on_a_stamped_crate_follows(
        self, tmp_path: Path, dependency: str, expected: str | None
    ) -> None:
        """A 0.x pin left behind excludes the stamped crate, so the wheel can't build."""
        for name, version in (
            ("core", "version.workspace = true"),
            ("own", 'version = "3.1.0"'),
        ):
            (tmp_path / name).mkdir()
            (tmp_path / name / "Cargo.toml").write_text(
                f'[package]\nname = "{name}"\n{version}\n', encoding="utf-8"
            )
        cargo = _binding(tmp_path, "a-py") / "Cargo.toml"
        package = '[package]\nname = "x-py"\nversion = "{}"\n\n'
        cargo.write_text(package.format("0.1.0") + dependency + "\n", encoding="utf-8")

        bindings.stamp(_config(), tmp_path, "0.4.7")

        old = re.search(r'version = "([^"]+)"', dependency)
        moved = dependency.replace(old[1], expected) if old and expected else dependency
        assert (
            cargo.read_text(encoding="utf-8") == package.format("0.4.7") + moved + "\n"
        )

    def test_an_unreadable_paths_list_fails_the_stamp(self, tmp_path: Path) -> None:
        with pytest.raises(StampError, match="must be a list of paths"):
            bindings.stamp(_config({"paths": "a-py"}), tmp_path, "2.3.0")


class TestPublish:
    @pytest.mark.parametrize(
        ("name", "version", "expected"),
        [
            ("grippo-2.3.0-cp314-abi3-manylinux_2_28_x86_64.whl", "2.3.0", True),
            ("grippo-2.3.0b1-cp314-abi3-macosx_11_0_arm64.whl", "2.3.0-beta.1", True),
            ("grippo-0.1.0-cp314-abi3-win_amd64.whl", "2.3.0", False),
            ("grippo-2.3.0-cp314-abi3-win_amd64.whl", "", False),
            ("not-a-wheel", "2.3.0", False),
        ],
    )
    def test_a_wheel_must_carry_the_release_version(
        self, name: str, version: str, expected: bool
    ) -> None:
        assert bindings.carries_version(name, version) is expected

    def _wheels(self, root: Path, *names: str) -> None:
        out = root / bindings.WHEEL_DIR
        out.mkdir(parents=True)
        for name in names:
            (out / name).write_bytes(b"")

    @pytest.mark.parametrize(
        ("setting", "version", "rc", "uploads"),
        [
            (None, "2.3.0", 0, False),
            ({"publish": False}, "2.3.0", 0, False),
            ({"publish": "yes"}, "2.3.0", 0, False),
            ({"publish": True}, "", 1, False),
            ({"publish": True}, "2.4.0", 1, False),
            ({"publish": True}, "2.3.0", 0, True),
        ],
    )
    def test_uploads_only_when_opted_in_and_stamped(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        setting: dict[str, Any] | None,
        version: str,
        rc: int,
        uploads: bool,
    ) -> None:
        self._wheels(
            tmp_path,
            "x-2.3.0-cp314-abi3-manylinux_2_28_x86_64.whl",
            "x-2.3.0-cp314-abi3-musllinux_1_2_x86_64.whl",
        )
        calls: list[list[str]] = []

        def upload(files: list[str]) -> int:
            calls.append(files)
            return 0

        monkeypatch.setattr(py_release, "publish_pypi", upload)

        assert bindings.publish(_config(setting), tmp_path, version) == rc
        assert bool(calls) is uploads
        if uploads:
            assert [Path(f).name for f in calls[0]] == [
                "x-2.3.0-cp314-abi3-manylinux_2_28_x86_64.whl",
                "x-2.3.0-cp314-abi3-musllinux_1_2_x86_64.whl",
            ]

    def test_no_wheels_is_nothing_to_do(self, tmp_path: Path) -> None:
        assert bindings.publish(_config({"publish": True}), tmp_path, "2.3.0") == 0

    def test_the_upload_names_the_files_and_keeps_the_token_out_of_argv(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[tuple[list[str], dict[str, str] | None]] = []

        class _Done:
            returncode = 0
            stdout = ""
            stderr = ""

        def fake_run(cmd: list[str], **kwargs: Any) -> _Done:
            seen.append((cmd, kwargs.get("env")))
            return _Done()

        monkeypatch.setenv("PYPI_TOKEN", "fake-pypi-token")
        monkeypatch.setattr(py_release, "run_cmd", fake_run)

        assert py_release.publish_pypi(["dist/wheels/a.whl"]) == 0
        assert seen == [
            (
                ["uv", "publish", "--no-config", "dist/wheels/a.whl"],
                {"UV_PUBLISH_TOKEN": "fake-pypi-token"},
            )
        ]
