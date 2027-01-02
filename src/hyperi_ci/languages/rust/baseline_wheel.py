# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/baseline_wheel.py
# Purpose:   A second, plain x86-64 build of a wheel's extension module
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""A plain x86-64 build of a wheel's extension module, carried beside the usual one.

The wheel holds ``<package>/<module>.base.<suffix>`` and the package picks at
import. ``build.python_bindings.x86_64_baseline`` turns it on.
"""

import os
import shutil
import tempfile
from collections.abc import Generator, MutableMapping, Sequence
from contextlib import contextmanager
from pathlib import Path

from hyperi_ci.common import error, run_cmd, success
from hyperi_ci.config import CIConfig
from hyperi_ci.languages.rust import cpu_floor
from hyperi_ci.versions import tool_version

BASELINE_KEY = "build.python_bindings.x86_64_baseline"
CALL_KEY = "build.python_bindings.x86_64_baseline_call"
TARGET = "x86_64-unknown-linux-gnu"

_RUSTFLAGS = ("-C", "target-cpu=x86-64")
# qemu's plainest x86-64 model: no SSSE3, no AVX.
_QEMU_CPU = "qemu64"


def baseline_call(config: CIConfig) -> str:
    """Return the Python that exercises the plain build, empty when it is off.

    Raises:
        ValueError: The build is on and no call is set, so nothing would check it.

    """
    if config.get(BASELINE_KEY, False) is not True:
        return ""
    call = config.get(CALL_KEY)
    if not isinstance(call, str) or not call.strip():
        raise ValueError(
            f"{BASELINE_KEY} needs {CALL_KEY}: Python that imports the package and "
            'calls into it, such as "import pkg; pkg.version()"'
        )
    return call.strip()


def _without_cpu_flags(flags: Sequence[str]) -> list[str]:
    """Drop ``target-cpu`` and ``target-feature``, as ``-Cx`` or ``-C x``."""
    kept: list[str] = []
    for flag in flags:
        if kept[-1:] == ["-C"] and flag.startswith(("target-cpu=", "target-feature=")):
            kept.pop()
        elif not flag.startswith(("-Ctarget-cpu=", "-Ctarget-feature=")):
            kept.append(flag)
    return kept


@contextmanager
def plain_x86_64(
    target_dir: Path, environ: MutableMapping[str, str] | None = None
) -> Generator[None]:
    """Have cargo build for any x86-64 CPU, in its own target directory.

    Setting RUSTFLAGS makes cargo read no rustflags from its config files, and
    the environment's own CPU flags are dropped from it.
    """
    env = os.environ if environ is None else environ
    flags, separator = "RUSTFLAGS", " "
    if "CARGO_ENCODED_RUSTFLAGS" in env:
        flags, separator = "CARGO_ENCODED_RUSTFLAGS", "\x1f"
    before = {name: env.get(name) for name in (flags, "CARGO_TARGET_DIR")}
    inherited = [flag for flag in (before[flags] or "").split(separator) if flag]
    env[flags] = separator.join([*_without_cpu_flags(inherited), *_RUSTFLAGS])
    # A shared target directory would rebuild everything on each switch of flags.
    env["CARGO_TARGET_DIR"] = str(
        Path(before["CARGO_TARGET_DIR"] or target_dir) / "x86-64-baseline"
    )
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                env.pop(name, None)
            else:
                env[name] = value


def _wheel_tool(*args: str) -> None:
    """Run the pinned ``wheel`` command.

    Raises:
        ValueError: It failed.

    """
    argv = ["uvx", "--from", f"wheel=={tool_version('wheel')}", "wheel", *args]
    if run_cmd(argv, check=False).returncode != 0:
        raise ValueError(f"wheel {args[0]} failed")


def _unpack(wheel: Path, into: Path) -> Path:
    """Unpack ``wheel`` under ``into`` and return its root."""
    _wheel_tool("unpack", str(wheel), "--dest", str(into))
    (root,) = into.iterdir()
    return root


def _module(root: Path) -> Path:
    """Return the one extension module of an unpacked wheel, relative to its root.

    Raises:
        ValueError: The wheel holds none or more than one.

    """
    found = [
        path.relative_to(root)
        for path in root.rglob("*.so")
        if not path.relative_to(root).parts[0].endswith(".libs")
    ]
    if len(found) != 1:
        names = sorted(path.as_posix() for path in found)
        raise ValueError(f"expected one extension module in the wheel, found {names}")
    return found[0]


def first_build(out: Path, plain: Path) -> Path:
    """Return the glibc wheel in ``out`` that ``plain`` is a second build of.

    With no ``--compatibility`` maturin tags a wheel by the glibc its module
    links against, so the two names can differ in the platform tag.

    Raises:
        ValueError: ``out`` holds none or more than one.

    """
    stem = plain.name.rpartition("-")[0]
    found = [
        wheel
        for wheel in out.glob(f"{stem}-*linux*_x86_64.whl")
        if "musllinux" not in wheel.name
    ]
    if len(found) != 1:
        names = sorted(wheel.name for wheel in found)
        raise ValueError(f"expected one glibc wheel for {stem}, found {names}")
    return found[0]


def add_module(wheel: Path, plain: Path) -> str:
    """Repack ``wheel`` with ``plain``'s module added as ``<module>.base.<suffix>``.

    A library ``plain`` bundles and ``wheel`` lacks goes in too.

    Returns:
        The new member's name.

    Raises:
        ValueError: ``wheel`` would not unpack or repack, or either wheel holds
            no module or more than one.

    """
    with tempfile.TemporaryDirectory(prefix="hyperi-ci-repack-") as work:
        into = Path(work)
        root = _unpack(wheel, into / "wheel")
        other = _unpack(plain, into / "plain")
        module = _module(root)
        stem, _, suffix = module.name.partition(".")
        member = module.with_name(f"{stem}.base.{suffix}")
        shutil.copy2(other / _module(other), root / member)
        for library in other.glob("*.libs/*"):
            target = root / library.relative_to(other)
            if not target.exists():
                target.parent.mkdir(exist_ok=True)
                shutil.copy2(library, target)
        (into / "out").mkdir()
        _wheel_tool("pack", str(root), "--dest-dir", str(into / "out"))
        (packed,) = (into / "out").glob("*.whl")
        # Keeps maturin's filename, which `wheel pack` can spell differently.
        shutil.move(packed, wheel)
    return member.as_posix()


def check(wheel: Path, member: str, call: str, python: Sequence[str]) -> int:
    """Install ``wheel`` and run ``call`` on an emulated CPU that has only x86-64.

    ``python`` is uv's interpreter selector. The run also fails unless the
    plain build is the module that loaded.

    Returns:
        Exit code (0 = success, or no qemu outside CI).

    """
    with tempfile.TemporaryDirectory(prefix="hyperi-ci-baseline-") as work:
        passed = Path(work) / "passed"
        code = (
            "import sys\n"
            "try:\n"
            f"    exec({call!r}, {{'__name__': '__main__'}})\n"
            "except SystemExit as stop:\n"
            "    if stop.code not in (None, 0):\n"
            "        raise\n"
            "loaded = [getattr(m, '__file__', None) or '' for m in list(sys.modules.values())]\n"
            f"if not any(path.endswith({'/' + member!r}) for path in loaded):\n"
            f"    raise SystemExit('the package did not load {member}')\n"
            f"open({str(passed)!r}, 'w').close()\n"
        )
        env = Path(work) / "env"
        interpreter = env / "bin" / "python"
        for argv in (
            ["uv", "venv", "--no-project", *python, str(env)],
            ["uv", "pip", "install", "--python", str(interpreter), str(wheel)],
        ):
            if run_cmd(argv, check=False).returncode != 0:
                return 1
        problem = cpu_floor.run_on_cpu(
            _QEMU_CPU, interpreter, ["-I", "-c", code], also=list(env.rglob(member))
        )
        if problem == cpu_floor.SKIPPED:
            return 0
        # os._exit leaves with code 0 and no check.
        if not problem and not passed.exists():
            problem = "the call ended the process before the check"
    if problem:
        error(f"{wheel.name} on -cpu {_QEMU_CPU}: {problem}")
        return 1
    success(f"{wheel.name}: checked for -cpu {_QEMU_CPU}")
    return 0
