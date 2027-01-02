# Project:   HyperI CI
# File:      src/hyperi_ci/languages/rust/bindings.py
# Purpose:   Test, build, stamp and publish a Rust repo's maturin Python bindings
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Python bindings of a Rust crate, built by maturin (PyO3).

A binding is a directory one level below the repo root holding a
``pyproject.toml`` whose build backend is maturin. ``build.python_bindings``
in ``.hyperi-ci.yaml`` turns them off (``enabled: false``), names the
directories (``paths``) and opts in to the PyPI upload (``publish: true``).

Wheels land in ``dist/wheels/``. The binary publisher reads only the top level
of ``dist/``, so a wheel never reaches GitHub Releases or R2. A Linux leg
builds a manylinux and a musllinux wheel for its own arch with ``--zig``.
Windows and macOS legs build natively.
"""

import os
import re
import tempfile
import tomllib
import zipfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import tomlkit
from packaging.version import InvalidVersion, Version

from hyperi_ci.common import (
    echo_chunk,
    error,
    group,
    info,
    run_cmd,
    stream_cmd,
    success,
    warn,
)
from hyperi_ci.config import CIConfig
from hyperi_ci.crate_shape import maturin_pyproject
from hyperi_ci.languages.python.parallel import parallel_args
from hyperi_ci.languages.rust import baseline_wheel, cpu_floor, licenses
from hyperi_ci.languages.rust._manifest import stamp_path_pins
from hyperi_ci.memwatch import MemoryWatch, WatchSettings, record_file
from hyperi_ci.quality.dep_licenses import NOTICES_OUTPUT
from hyperi_ci.stamp import (
    STAMPED_ENV,
    StampError,
    replace_toml_table_version,
    repo_paths,
)
from hyperi_ci.versions import tool_version

ENABLED_KEY = "build.python_bindings.enabled"
PATHS_KEY = "build.python_bindings.paths"
PUBLISH_KEY = "build.python_bindings.publish"
TEST_PYTHONS_KEY = "build.python_bindings.test_pythons"

# The PEP 735 dependency group whose requirements join the binding's test env.
TEST_GROUP = "test"

WHEEL_DIR = Path("dist") / "wheels"

# What maturin ships as licence files when pyproject.toml names none. Setting
# `license-files` turns these off.
_DEFAULT_LICENSE_FILES = ("LICEN[CS]E*", "COPYING*", "NOTICE*", "AUTHORS*")

MANYLINUX = "manylinux_2_28"
MUSLLINUX = "musllinux_1_2"

# name-version-[build-]python-abi-platform.whl
_WHEEL_NAME = re.compile(r"^[^-]+-(?P<version>[^-]+)-")


@dataclass(frozen=True, slots=True)
class Binding:
    """One maturin project inside the repo.

    Attributes:
        path: The directory holding its pyproject.toml and Cargo.toml.
        requires_python: ``[project] requires-python``, empty when unset.

    """

    path: Path
    requires_python: str


@dataclass(frozen=True, slots=True)
class WheelSpec:
    """One ``maturin build``: a Rust target, and the Linux tag it must meet.

    Attributes:
        target: Rust target triple.
        compatibility: manylinux or musllinux tag, empty for a native build.

    """

    target: str
    compatibility: str = ""


def _maturin_binding(pyproject: Path) -> Binding | None:
    """Return the binding ``pyproject`` declares, or None unless maturin builds it."""
    data = maturin_pyproject(pyproject)
    if data is None:
        return None
    requires = data.get("project", {}).get("requires-python", "")
    return Binding(pyproject.parent, requires if isinstance(requires, str) else "")


def find_bindings(config: CIConfig, root: Path) -> list[Binding]:
    """Return the repo's maturin bindings, the listed ones or those one level down.

    Args:
        config: Merged CI configuration.
        root: Repo root.

    Returns:
        The bindings, empty when there are none or they are turned off.

    Raises:
        ValueError: ``build.python_bindings.paths`` breaks a
            :func:`~hyperi_ci.stamp.repo_paths` rule, or names a directory
            with no maturin ``pyproject.toml``.

    """
    if config.get(ENABLED_KEY, True) is False:
        return []
    listed = repo_paths(config.get(PATHS_KEY), root, PATHS_KEY)
    if not listed:
        found = (_maturin_binding(p) for p in sorted(root.glob("*/pyproject.toml")))
        return [binding for binding in found if binding]
    bindings = []
    for rel in listed:
        binding = _maturin_binding(root / rel / "pyproject.toml")
        if binding is None:
            raise ValueError(
                f"{PATHS_KEY}: {rel} has no pyproject.toml built by maturin"
            )
        bindings.append(binding)
    return bindings


def wheel_specs(target: str) -> list[WheelSpec]:
    """Return the wheels a build leg for ``target`` produces.

    A Linux gnu leg builds a manylinux wheel and a musllinux one for the same
    arch. Any other target builds one native wheel.
    """
    if target.endswith("-unknown-linux-gnu"):
        musl = target.removesuffix("-gnu") + "-musl"
        return [WheelSpec(target, MANYLINUX), WheelSpec(musl, MUSLLINUX)]
    return [WheelSpec(target)]


def build_argv(
    binding: Binding,
    spec: WheelSpec,
    out: Path,
    *,
    release: bool,
    interpreter: str = "",
) -> list[str]:
    """Return the ``maturin build`` argv for one wheel, run through the pinned maturin.

    ``interpreter`` is a Python executable to build for, empty for maturin's own
    choice.
    """
    argv = [
        "uvx",
        "--from",
        f"maturin[zig]=={tool_version('maturin')}",
        "maturin",
        "build",
        "--manifest-path",
        str(binding.path / "Cargo.toml"),
        "--target",
        spec.target,
        "--out",
        str(out),
    ]
    # A stale committed lock fails the build here instead of being rewritten.
    if (binding.path / "Cargo.lock").is_file():
        argv.append("--locked")
    if release:
        argv.append("--release")
    if interpreter:
        argv += ["--interpreter", interpreter]
    if spec.compatibility:
        argv += ["--zig", "--compatibility", spec.compatibility]
    return argv


def resolution(lock_text: str) -> tuple:
    """Return what a Cargo.lock resolves, with the versions of local crates left out.

    A local crate is an entry with no source, the version a release stamp moves.
    Each dependency is resolved to the package it names, so cargo writing a
    reference with or without a version or source changes nothing here.
    """
    data = tomllib.loads(lock_text)
    packages = data.get("package", [])
    by_name: dict[str, list[dict]] = {}
    for package in packages:
        by_name.setdefault(package["name"], []).append(package)

    def identity(package: dict) -> tuple[str, str, str]:
        source = package.get("source", "")
        return package["name"], source, package["version"] if source else ""

    def target(reference: str) -> tuple[str, ...]:
        name, _, rest = reference.partition(" ")
        version, _, source = rest.partition(" ")
        source = source.removeprefix("(").removesuffix(")")
        found = [
            p
            for p in by_name.get(name, [])
            if version in ("", p["version"]) and source in ("", p.get("source"))
        ]
        # Cargo names a sourced package's source only when a local one shares it.
        if len(found) > 1 and not source:
            found = [p for p in found if "source" not in p]
        return identity(found[0]) if len(found) == 1 else ("unresolved", reference)

    entries = sorted(
        (
            identity(p),
            p.get("checksum", ""),
            tuple(sorted(target(d) for d in p.get("dependencies", []))),
        )
        for p in packages
    )
    unused = sorted(identity(p) for p in data.get("patch", {}).get("unused", []))
    return data.get("version"), entries, unused, data.get("metadata")


def _local_versions(lock_text: str) -> list[tuple[str, str]]:
    packages = tomllib.loads(lock_text).get("package", [])
    return [(p["name"], p["version"]) for p in packages if "source" not in p]


def moved_beyond_stamp(before: str, after: str, version: str) -> bool:
    """Say whether a lock changed in any way a release stamp to ``version`` can't explain.

    Only a local crate may move, and only to ``version``.
    """
    if resolution(after) != resolution(before):
        return True
    kept = set(_local_versions(before))
    return any(v != version and (n, v) not in kept for n, v in _local_versions(after))


def refresh_stamped_lock(binding: Binding, root: Path) -> int:
    """Write the stamped versions into a binding's own Cargo.lock, through cargo.

    Runs only after ``stamp-version`` in this job, which sets the manifests and
    no lockfile. Any other change means the committed lock was stale, so the
    original bytes go back and the build fails as ``--locked`` would.

    Returns:
        Exit code (0 = success, including no stamp or no lock).

    """
    version = os.environ.get(STAMPED_ENV, "")
    lock = binding.path / "Cargo.lock"
    if not version or not lock.is_file():
        return 0
    name = f"{binding.path.name}/Cargo.lock"
    manifest = str(binding.path / "Cargo.toml")
    argv = ["cargo", "metadata", "--format-version", "1", "--manifest-path", manifest]
    try:
        before = lock.read_bytes()
    except OSError as exc:
        error(f"could not read {name}: {exc}")
        return 1
    rc = 1
    try:
        result = run_cmd(argv, check=False, capture=True, cwd=root)
        if result.returncode != 0:
            error(result.stderr.strip() or f"cargo metadata exited {result.returncode}")
            rc = result.returncode
        elif moved_beyond_stamp(
            before.decode("utf-8"), lock.read_text(encoding="utf-8"), version
        ):
            error(
                f"{name} is stale beyond the release version: run "
                "`cargo metadata --format-version 1` in the binding and commit the lock"
            )
        else:
            info(f"Stamped {name}: {version}")
            rc = 0
    except (OSError, ValueError, KeyError) as exc:
        error(f"could not check {name}: {exc}")
    if rc != 0:
        _restore(lock, before)
    return rc


def _restore(lock: Path, before: bytes) -> None:
    """Put a lock's committed bytes back, if anything changed them."""
    try:
        if not lock.is_file() or lock.read_bytes() != before:
            lock.write_bytes(before)
    except OSError as exc:
        error(f"could not restore {lock}: {exc}")


@contextmanager
def shipping_notices(binding: Binding, text: str) -> Generator[None]:
    """Have maturin ship ``text`` in each wheel's ``licenses/`` while this holds.

    maturin takes licence files only from ``[project] license-files``, relative
    to the pyproject. Both files are put back on the way out.

    Raises:
        ValueError: The pyproject has no ``[project]`` table to name them in.

    """
    pyproject = binding.path / "pyproject.toml"
    notices = binding.path / NOTICES_OUTPUT.name
    document = tomlkit.parse(pyproject.read_text(encoding="utf-8"))
    project = document.get("project")
    if not isinstance(project, dict):
        raise ValueError(
            f"{binding.path.name}/pyproject.toml has no [project] table, so its "
            f"wheels can't carry {notices.name}"
        )
    named = project.get("license-files", _DEFAULT_LICENSE_FILES)
    project["license-files"] = [*named, notices.name]
    before = {p: p.read_bytes() if p.is_file() else None for p in (pyproject, notices)}
    try:
        notices.write_text(text, encoding="utf-8", newline="\n")
        pyproject.write_text(tomlkit.dumps(document), encoding="utf-8", newline="\n")
        yield
    finally:
        for path, content in before.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(content)


def build_wheels(config: CIConfig, targets: Sequence[str], root: Path) -> int:
    """Build every binding's release wheels for the leg's targets into dist/wheels/.

    Args:
        config: Merged CI configuration.
        targets: The Rust targets this leg built.
        root: Repo root.

    Returns:
        Exit code (0 = success, including no bindings).

    """
    try:
        bindings = find_bindings(config, root)
        baseline = bool(baseline_wheel.baseline_call(config))
    except ValueError as exc:
        error(str(exc))
        return 1
    if not bindings:
        return 0
    out = root / WHEEL_DIR
    out.mkdir(parents=True, exist_ok=True)
    for binding in bindings:
        rc = refresh_stamped_lock(binding, root)
        if rc != 0:
            return rc
    specs = [(target, spec) for target in targets for spec in wheel_specs(target)]
    for binding in bindings:
        manifest = binding.path / "Cargo.toml"
        triples = sorted({spec.target for _, spec in specs})
        notices = licenses.binding_notices(config, manifest, triples)
        if notices is None:
            error(f"{NOTICES_OUTPUT.name} not written for {binding.path.name}")
            return 1
        try:
            with shipping_notices(binding, notices):
                rc = _build_all(binding, specs, out, root, baseline=baseline)
        except ValueError as exc:
            error(str(exc))
            return 1
        if rc != 0:
            return rc
    built = sorted(p.name for p in out.glob("*.whl"))
    success(f"Built {len(built)} wheel(s): {', '.join(built)}")
    return 0


def _build_all(
    binding: Binding,
    specs: Sequence[tuple[str, WheelSpec]],
    out: Path,
    root: Path,
    *,
    baseline: bool,
) -> int:
    """Build each wheel of one binding, stopping at the first that fails."""
    for host, spec in specs:
        label = f"{binding.path.name} {spec.target} {spec.compatibility}".strip()
        with group(f"Python wheel: {label}"):
            rc = _build_one(binding, spec, out, root, host=host)
            if rc == 0 and baseline and spec.target == baseline_wheel.TARGET:
                rc, _member = _add_baseline(binding, spec, out, root, release=True)
            if rc != 0:
                error(f"maturin build failed: {label}")
                return rc
    return 0


def _add_baseline(
    binding: Binding,
    spec: WheelSpec,
    out: Path,
    root: Path,
    *,
    release: bool,
    interpreter: str = "",
    watch: WatchSettings | None = None,
) -> tuple[int, str]:
    """Build the module again for plain x86-64 and add it to the wheel in ``out``.

    Returns:
        The exit code, and the added member's name when it is 0.

    """
    info(f"Building {binding.path.name} again for plain x86-64")
    with tempfile.TemporaryDirectory(prefix="hyperi-ci-baseline-") as plain:
        argv = build_argv(
            binding,
            spec,
            Path(plain),
            release=release,
            interpreter=interpreter,
        )
        with (
            cpu_floor.suspended(),
            baseline_wheel.plain_x86_64(binding.path / "target"),
        ):
            rc = _watched(argv, root, watch)
        if rc != 0:
            return rc, ""
        wheels = sorted(Path(plain).glob("*.whl"))
        if len(wheels) != 1:
            error(f"expected one wheel from maturin, found {len(wheels)}")
            return 1, ""
        try:
            target = baseline_wheel.first_build(out, wheels[0])
            return 0, baseline_wheel.add_module(target, wheels[0])
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            error(f"plain x86-64 module not added to {wheels[0].name}: {exc}")
            return 1, ""


def _build_one(
    binding: Binding, spec: WheelSpec, out: Path, root: Path, *, host: str
) -> int:
    """Build one wheel, adding the rustup target first when it is not the host's."""
    if spec.target != host:
        added = run_cmd(["rustup", "target", "add", spec.target], check=False)
        if added.returncode != 0:
            return added.returncode
    argv = build_argv(binding, spec, out, release=True)
    # A manylinux tag cannot say x86-64-v3, so pip would install a floor
    # wheel on an older CPU.
    with cpu_floor.suspended():
        return run_cmd(argv, check=False, cwd=root).returncode


def binding_pythons(config: CIConfig) -> list[str]:
    """Return the Pythons ``build.python_bindings.test_pythons`` lists, in order.

    Raises:
        ValueError: The key is not a list of non-empty strings.

    """
    raw = config.get(TEST_PYTHONS_KEY) or []
    if not isinstance(raw, list) or not all(
        isinstance(v, str) and v.strip() for v in raw
    ):
        raise ValueError(
            f"{TEST_PYTHONS_KEY} must be a list of Python versions, such as "
            f'["3.14", "3.15"]; got {raw!r}'
        )
    return [v.strip() for v in raw]


def test_bindings(
    config: CIConfig, root: Path, target: str, watch: WatchSettings | None = None
) -> int:
    """Build each binding's debug wheel and run its ``tests/`` against that wheel.

    With ``build.python_bindings.test_pythons`` set, the wheel is built and
    tested once per listed Python. Otherwise once, on what ``requires-python``
    selects. With no ``tests/``, only the plain build is checked, once.

    Args:
        config: Merged CI configuration.
        root: Repo root.
        target: This host's Rust target.
        watch: Memory watch settings for each build and test run, or None.

    Returns:
        Exit code (0 = success, including no bindings).

    """
    try:
        bindings = find_bindings(config, root)
        pythons = binding_pythons(config)
    except ValueError as exc:
        error(str(exc))
        return 1
    for binding in bindings:
        each = pythons if (binding.path / "tests").is_dir() else []
        for python in each or [""]:
            label = f"{binding.path.name} on {python}" if python else binding.path.name
            with group(f"Python binding tests: {label}"):
                rc = _test_one(config, binding, root, target, python, watch)
                if rc != 0:
                    error(f"Python binding tests failed: {label}")
                    return rc
    return 0


def _group_name(name: str) -> str:
    """Normalise a dependency group name the way PEP 735 compares them."""
    return re.sub(r"[-_.]+", "-", name).lower()


def test_requirements(binding: Binding) -> list[str]:
    """Return the requirements of the binding's ``test`` dependency group.

    Reads ``[dependency-groups] test`` (PEP 735) from the binding's
    pyproject.toml and expands ``{include-group = ...}`` entries.

    Args:
        binding: The binding whose pyproject.toml to read.

    Returns:
        The requirement strings in order, empty when there is no such group.

    Raises:
        ValueError: The group or a group it includes is malformed, missing or
            includes itself.

    """
    data = maturin_pyproject(binding.path / "pyproject.toml") or {}
    raw = data.get("dependency-groups", {})
    if not isinstance(raw, dict):
        raise ValueError(f"{binding.path.name}: [dependency-groups] must be a table")
    groups = {_group_name(str(name)): entries for name, entries in raw.items()}
    if TEST_GROUP not in groups:
        return []

    def expand(name: str, seen: tuple[str, ...]) -> list[str]:
        if name in seen:
            raise ValueError(
                f"{binding.path.name}: dependency group {name} includes itself"
            )
        entries = groups.get(name)
        if not isinstance(entries, list):
            raise ValueError(
                f"{binding.path.name}: dependency group {name} must be a list"
            )
        requirements: list[str] = []
        for entry in entries:
            if isinstance(entry, str):
                requirements.append(entry)
            elif isinstance(entry, dict) and isinstance(
                entry.get("include-group"), str
            ):
                included = _group_name(entry["include-group"])
                requirements.extend(expand(included, (*seen, name)))
            else:
                raise ValueError(
                    f"{binding.path.name}: dependency group {name} has an entry "
                    f"that is neither a requirement nor an include-group: {entry!r}"
                )
        return requirements

    return expand(TEST_GROUP, ())


def _interpreter(python: str) -> str | None:
    """Install ``python`` through uv and return its executable, None on failure."""
    if run_cmd(["uv", "python", "install", python], check=False).returncode != 0:
        error(f"uv could not install Python {python}")
        return None
    found = run_cmd(["uv", "python", "find", python], capture=True, check=False)
    path = (found.stdout or "").strip()
    if found.returncode != 0 or not path:
        error(f"uv installed Python {python} but cannot find it")
        return None
    return path


def _watched(argv: list[str], root: Path, watch: WatchSettings | None) -> int:
    """Run ``argv`` in ``root`` under the memory watch, 1 when the watch stopped it."""
    watcher = MemoryWatch(watch, record=record_file()) if watch is not None else None
    rc, _tail = stream_cmd(
        argv, on_line=None, on_chunk=echo_chunk, on_heartbeat=watcher, cwd=root
    )
    return 1 if watcher is not None and watcher.aborted else rc


def _test_one(
    config: CIConfig,
    binding: Binding,
    root: Path,
    target: str,
    python: str = "",
    watch: WatchSettings | None = None,
) -> int:
    """Build one binding's debug wheel into a temp dir and pytest its tests/.

    ``python`` names the interpreter to build and test on. Empty leaves the
    build to maturin and the test to ``requires-python``. Workers follow
    ``test.python.parallel`` and the binding's own pytest config. The
    binding's ``test`` dependency group joins pytest in the test env.
    """
    tests = binding.path / "tests"
    tested = tests.is_dir()
    try:
        call = baseline_wheel.baseline_call(config)
        if target != baseline_wheel.TARGET:
            call = ""
        if not tested:
            warn(f"{binding.path.name}: no tests/ directory, no tests to run")
            if not call:
                return 0
        extras = test_requirements(binding)
    except ValueError as exc:
        error(str(exc))
        return 1
    interpreter = ""
    if python:
        found = _interpreter(python)
        if found is None:
            return 1
        interpreter = found
    with tempfile.TemporaryDirectory(prefix="hyperi-ci-wheel-") as out:
        argv = build_argv(
            binding,
            WheelSpec(target),
            Path(out),
            release=False,
            interpreter=interpreter,
        )
        with cpu_floor.suspended():
            rc = _watched(argv, root, watch)
        if rc != 0:
            return rc
        wheels = sorted(Path(out).glob("*.whl"))
        if len(wheels) != 1:
            error(f"expected one wheel from maturin, found {len(wheels)}")
            return 1
        if interpreter:
            selector = ["--python", interpreter]
        elif binding.requires_python:
            selector = ["--python", binding.requires_python]
        else:
            selector = []
        member = ""
        if call:
            rc, member = _add_baseline(
                binding,
                WheelSpec(target),
                Path(out),
                root,
                release=False,
                interpreter=interpreter,
                watch=watch,
            )
            if rc != 0:
                return rc
        pytest_cmd = [
            "uv",
            "run",
            "--isolated",
            "--no-project",
            *selector,
            "--with",
            "pytest",
            "--with",
            "pytest-xdist",
            *(arg for extra in extras for arg in ("--with", extra)),
            "--with",
            str(wheels[0]),
            "pytest",
        ]
        args = [str(tests)]
        if tested:
            args.extend(parallel_args(config, args, pytest_cmd, root=binding.path))
            rc = _watched([*pytest_cmd, *args], root, watch)
        if rc == 0 and member:
            rc = baseline_wheel.check(wheels[0], member, call, selector)
    if rc == 0 and tested:
        success(f"Python binding tests passed: {binding.path.name}")
    return rc


def stamp(config: CIConfig, root: Path, version: str) -> None:
    """Stamp ``version`` into each binding's Cargo.toml and any static pyproject version.

    A binding's Cargo.toml sits outside the root workspace, so the root stamp
    never reaches it, and maturin takes the wheel version from it. Its pins on
    the crates the root stamp versions follow, see ``stamp_path_pins``.

    Raises:
        StampError: The bindings list is unreadable, or a version survives the stamp.

    """
    try:
        for binding in find_bindings(config, root):
            for name, table in (
                ("Cargo.toml", "package"),
                ("pyproject.toml", "project"),
            ):
                manifest = binding.path / name
                if not manifest.is_file():
                    continue
                text = manifest.read_text(encoding="utf-8")
                stamped = replace_toml_table_version(text, table, version)
                if name == "Cargo.toml":
                    stamped = stamp_path_pins(stamped, binding.path, root, version)
                if stamped != text:
                    manifest.write_text(stamped, encoding="utf-8", newline="\n")
                    info(f"Stamped {manifest.relative_to(root).as_posix()}: {version}")
    except ValueError as exc:
        raise StampError(str(exc)) from exc


def wheel_version(name: str) -> str:
    """Return the version in a wheel filename, or "" when it has none."""
    match = _WHEEL_NAME.match(name)
    return match["version"] if match else ""


def carries_version(name: str, version: str) -> bool:
    """Say whether a wheel filename holds ``version``, a Cargo prerelease included.

    maturin writes the PEP 440 form, so ``1.2.0-beta.1`` arrives as ``1.2.0b1``.
    """
    try:
        return Version(wheel_version(name)) == Version(version)
    except InvalidVersion:
        return False


def publish(config: CIConfig, root: Path, version: str) -> int:
    """Upload dist/wheels/ to PyPI when ``build.python_bindings.publish`` is true.

    Every wheel must carry ``version``, so a stale or unstamped wheel never
    ships under a release.

    Args:
        config: Merged CI configuration.
        root: Repo root.
        version: The release version, empty when none resolved.

    Returns:
        Exit code (0 = success, or nothing to do).

    """
    wheels = sorted((root / WHEEL_DIR).glob("*.whl"))
    if not wheels:
        return 0
    if config.get(PUBLISH_KEY, False) is not True:
        info(
            f"{len(wheels)} Python wheel(s) built, not uploaded: {PUBLISH_KEY} is not true"
        )
        return 0
    if not version:
        error("No release version resolved -- refusing to upload Python wheels")
        return 1
    stale = [w.name for w in wheels if not carries_version(w.name, version)]
    if stale:
        error(f"Wheels without version {version}: {', '.join(stale)}")
        return 1
    from hyperi_ci.languages.python.release import publish_pypi

    with group("Publish: PyPI (Python bindings)"):
        return publish_pypi([str(w) for w in wheels])
