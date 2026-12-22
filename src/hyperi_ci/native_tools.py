# Project:   HyperI CI
# File:      src/hyperi_ci/native_tools.py
# Purpose:   Pinned release binaries: the test opt-in, the quality gates, the bake
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Pinned release binaries for a project's tests, the quality gates and the bake.

Every release binary hyperi-ci downloads comes through the table below. The
test stage installs each tool in ``test.native_tools`` before the language
handler runs. The quality gates and ``lint-iac`` fetch theirs through
:func:`ci_binary` when the runner has none, and the runner-image bake writes
sccache through :func:`install_into`.

Each tool is checked against the digest in versions.yaml before anything is
unpacked. Apart from the baked sccache it lands in the hyperi-ci cache, one
directory per version, arch and pinned digest, so a re-issued pin never reuses
the old copy, and a cached raw binary is re-hashed before it is trusted.
Nothing needs sudo, so it works on an ARC pod and a hosted runner. The
directory goes on the front of this process's PATH, so for the tests the pinned
build wins over a copy in the runner image. A quality gate uses an existing
copy and installs only without one.

Linux only. Elsewhere a copy already on PATH is used with a warning, and a
missing one fails the stage with install advice. The one exception is
:func:`install_os_release`, which install-native-deps uses on Windows and macOS
when brew or choco left a tool missing, and a hosted Rust stage uses for sccache.
"""

import contextlib
import hashlib
import json
import os
import platform
import re
import shutil
import sys
import tarfile
import tempfile
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO
from urllib.parse import quote, unquote

from hyperi_ci.ci_env import machine_arch
from hyperi_ci.common import download_to_file, error, info, is_ci, run_cmd, warn
from hyperi_ci.config import CIConfig
from hyperi_ci.tools import missing_tool_notice
from hyperi_ci.upgrade import CACHE_DIR
from hyperi_ci.versions import tool_sha256, tool_version

CONFIG_KEY = "test.native_tools"


@dataclass(frozen=True, slots=True)
class NativeTool:
    """One tool's Linux release asset.

    ``url`` is a format string over ``{version}`` (verbatim from versions.yaml),
    ``{bare}`` (without the leading ``v``), ``{numeric}`` (the dotted numbers
    alone, so ``v26.10.2.103-stable`` gives ``26.10.2.103``), ``{arch}`` and
    ``{asset}``. ``arch`` maps ``amd64`` / ``arm64`` to the spelling of the
    digest keys in versions.yaml, and ``asset`` overrides it for the URL alone.
    With ``archive`` set the asset is a ``.tar.gz``, ``.tgz`` or ``.whl`` holding
    one regular file named after the tool, otherwise it is the binary itself.

    ``member`` is the path inside the archive to the binary, as its trailing
    components, when a plain file name is not unique there. It defaults to the
    tool's name.

    ``links`` names extra files installed beside the binary as symlinks to it,
    for a multi-call binary that dispatches on its own name.

    ``probe`` confirms the installed binary runs. Only a tool with one is
    offered to ``test.native_tools``.
    """

    url: str
    archive: bool = True
    arch: dict[str, str] | None = None
    asset: dict[str, str] | None = None
    member: str | None = None
    links: tuple[str, ...] = ()
    probe: tuple[str, ...] = ()


_MUSL_ARCH = {"amd64": "x86_64", "arm64": "aarch64"}

# The ClickHouse tarball is about 265 MB and holds an 890 MB binary, which the
# 180s default cannot move on a slow link.
_DOWNLOAD_MAX_TIME = 600
# Bytes read or written at a time, so no asset is ever held whole in memory.
_CHUNK = 1024 * 1024

_GITHUB_API = "https://api.github.com"
_GITHUB_RELEASE_ASSET = re.compile(
    r"^https://github\.com/(?P<repo>[^/]+/[^/]+)/releases/download/"
    r"(?P<tag>[^/]+)/(?P<asset>[^/]+)$"
)

_TOOLS: dict[str, NativeTool] = {
    "actionlint": NativeTool(
        url=(
            "https://github.com/rhysd/actionlint/releases/download/"
            "{version}/actionlint_{bare}_linux_{arch}.tar.gz"
        ),
    ),
    # PyPI's wheel carries the same static musl binary the GitHub release did.
    "alint": NativeTool(
        url=(
            "https://files.pythonhosted.org/packages/py3/a/alint/"
            "alint-{bare}-py3-none-manylinux_2_17_{arch}.musllinux_1_2_{arch}.whl"
        ),
        arch=_MUSL_ARCH,
        member="scripts/alint",
    ),
    "clickhouse": NativeTool(
        url=(
            "https://github.com/ClickHouse/ClickHouse/releases/download/"
            "{version}/clickhouse-common-static-{numeric}-{arch}.tgz"
        ),
        member="usr/bin/clickhouse",
        links=("clickhouse-local",),
        probe=("local", "--version"),
    ),
    "cosign": NativeTool(
        url=(
            "https://github.com/sigstore/cosign/releases/download/"
            "{version}/cosign-linux-{arch}"
        ),
        archive=False,
    ),
    "gitleaks": NativeTool(
        url=(
            "https://github.com/gitleaks/gitleaks/releases/download/"
            "{version}/gitleaks_{bare}_linux_{arch}.tar.gz"
        ),
        arch={"amd64": "x64"},
    ),
    "hadolint": NativeTool(
        url=(
            "https://github.com/hadolint/hadolint/releases/download/"
            "{version}/hadolint-linux-{arch}"
        ),
        archive=False,
        arch={"amd64": "x86_64"},
    ),
    "helm": NativeTool(
        url="https://get.helm.sh/helm-{version}-linux-{arch}.tar.gz",
        probe=("version", "--short"),
    ),
    "kube-linter": NativeTool(
        url=(
            "https://github.com/stackrox/kube-linter/releases/download/"
            "{version}/kube-linter-linux{asset}"
        ),
        archive=False,
        asset={"amd64": "", "arm64": "_arm64"},
    ),
    "kubeconform": NativeTool(
        url=(
            "https://github.com/yannh/kubeconform/releases/download/"
            "{version}/kubeconform-linux-{arch}.tar.gz"
        ),
    ),
    "kustomize": NativeTool(
        url=(
            "https://github.com/kubernetes-sigs/kustomize/releases/download/"
            "kustomize%2F{version}/kustomize_{version}_linux_{arch}.tar.gz"
        ),
        probe=("version",),
    ),
    "lychee": NativeTool(
        url=(
            "https://github.com/lycheeverse/lychee/releases/download/"
            "lychee-v{version}/lychee-{asset}-unknown-linux-musl.tar.gz"
        ),
        asset=_MUSL_ARCH,
    ),
    "sccache": NativeTool(
        url=(
            "https://github.com/mozilla/sccache/releases/download/"
            "{version}/sccache-{version}-{arch}-unknown-linux-musl.tar.gz"
        ),
        arch=_MUSL_ARCH,
    ),
    "tofu": NativeTool(
        url=(
            "https://github.com/opentofu/opentofu/releases/download/"
            "{version}/tofu_{bare}_linux_{arch}.tar.gz"
        ),
        probe=("version",),
    ),
}

_NUMERIC = re.compile(r"\d+(?:\.\d+)*")


class NativeToolError(ValueError):
    """``test.native_tools`` is malformed or names a tool hyperi-ci cannot install."""


def known_tools() -> list[str]:
    """Every tool name ``test.native_tools`` accepts, sorted."""
    return sorted(name for name, tool in _TOOLS.items() if tool.probe)


def requested_tools(config: CIConfig) -> list[str]:
    """Return the tools the project listed, in order, without duplicates.

    Raises:
        NativeToolError: The value is not a list of names, or a name is not one
            hyperi-ci can install (refused, not skipped, because the tests
            need it).

    """
    raw = config.get(CONFIG_KEY)
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(n, str) for n in raw):
        raise NativeToolError(
            f"{CONFIG_KEY} must be a list of tool names, such as [helm]; got {raw!r}"
        )
    names = list(dict.fromkeys(raw))
    known = known_tools()
    unknown = [n for n in names if n not in known]
    if unknown:
        raise NativeToolError(
            f"{CONFIG_KEY} names a tool hyperi-ci cannot install: "
            f"{', '.join(repr(n) for n in unknown)}. "
            f"Known: {', '.join(known)}"
        )
    return names


def _asset_url(name: str, arch: str) -> tuple[str, str]:
    """Return ``name``'s release URL for ``arch`` and the digest key it is checked by.

    Args:
        name: A key of the tool registry.
        arch: ``amd64`` or ``arm64``.

    """
    tool = _TOOLS[name]
    version = tool_version(name)
    numeric = _NUMERIC.match(version.removeprefix("v"))
    key = (tool.arch or {}).get(arch, arch)
    url = tool.url.format(
        version=version,
        bare=version.removeprefix("v"),
        numeric=numeric[0] if numeric else "",
        arch=key,
        asset=(tool.asset or {}).get(arch, key),
    )
    return url, key


def _linux_arch() -> str | None:
    """The asset arch for this host, or None off Linux or on an unknown CPU."""
    return machine_arch() if sys.platform == "linux" else None


def _pinned_digest(name: str, arch: str) -> str:
    """Return the sha256 versions.yaml pins for ``name``'s ``arch`` asset, lower-cased."""
    _, key = _asset_url(name, arch)
    return tool_sha256(name, key).strip().lower()


def sha256_file(path: Path) -> str:
    """Return the sha256 of ``path``, read in chunks."""
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def github_release_source(url: str) -> tuple[str, str, str] | None:
    """Return ``(owner/repo, tag, asset)`` for a github.com release download URL."""
    found = _GITHUB_RELEASE_ASSET.match(url)
    if found is None:
        return None
    return found["repo"], unquote(found["tag"]), unquote(found["asset"])


def _api_download(name: str, repo: str, tag: str, asset: str, dest: Path) -> bool:
    """Fetch a release asset through the GitHub REST API.

    github.com's download link and the API are served separately, and one has
    answered 504 for an asset the other served.
    """
    listing = dest.with_name(dest.name + ".release.json")
    release = f"{_GITHUB_API}/repos/{repo}/releases/tags/{quote(tag, safe='')}"
    if not download_to_file(f"{name} release", release, listing):
        return False
    try:
        assets = json.loads(listing.read_text(encoding="utf-8")).get("assets", [])
    except (OSError, ValueError, AttributeError) as exc:
        error(f"  {name}: unreadable release listing from the GitHub API: {exc}")
        return False
    finally:
        listing.unlink(missing_ok=True)
    ids = [
        a.get("id") for a in assets if isinstance(a, dict) and a.get("name") == asset
    ]
    if not ids:
        error(f"  {name}: release {tag} of {repo} lists no asset {asset}")
        return False
    return download_to_file(
        name,
        f"{_GITHUB_API}/repos/{repo}/releases/assets/{ids[0]}",
        dest,
        max_time=_DOWNLOAD_MAX_TIME,
        extra=("-H", "Accept: application/octet-stream"),
    )


def _fetch_pinned(name: str, arch: str, dest: Path) -> bool:
    """Download ``name`` for ``arch`` into ``dest``, False after logging why not."""
    url, _ = _asset_url(name, arch)
    return fetch_verified(name, url, _pinned_digest(name, arch), dest)


def fetch_verified(name: str, url: str, expected: str, dest: Path) -> bool:
    """Download ``url`` into ``dest`` and check its sha256, False after logging why not.

    A pinned URL is not integrity: a release asset can be re-uploaded under the
    same tag, and these bytes are exec'd in every consumer's CI. The digest
    covers the raw download, before anything is unpacked.
    """
    fetched = download_to_file(name, url, dest, max_time=_DOWNLOAD_MAX_TIME)
    if not fetched and (source := github_release_source(url)):
        info(f"  {name}: retrying through the GitHub API")
        fetched = _api_download(name, *source, dest)
    if not fetched:
        return False
    try:
        got = sha256_file(dest)
    except OSError as exc:
        error(f"  {name}: cannot read the download back: {exc}")
        return False
    if got != expected:
        error(
            f"  {name}: SHA256 mismatch - refusing to install "
            f"(expected {expected}, got {got})"
        )
        return False
    return True


def _archive_member(name: str, url: str, files: list[tuple[str, int]]) -> str | None:
    """Return the path of the one file at the tool's member path, None after logging.

    ``files`` is each regular file in the archive as ``(path, size)``. Two that
    match are refused rather than settled by archive order.
    """
    wanted = tuple((_TOOLS[name].member or name).split("/"))
    matches = [
        (path, size)
        for path, size in files
        if PurePosixPath(path).parts[-len(wanted) :] == wanted
    ]
    if len(matches) > 1:
        paths = ", ".join(path for path, _ in matches)
        error(f"  {name}: {len(matches)} files named '{name}' in {url}: {paths}")
        return None
    if not matches or not matches[0][1]:
        error(f"  {name}: no '{name}' file in {url}")
        return None
    return matches[0][0]


def _open_binary(
    name: str, url: str, asset: Path, stack: contextlib.ExitStack
) -> IO[bytes] | None:
    """Open the tool's bytes in the download for streaming, None after logging."""
    if not _TOOLS[name].archive:
        return stack.enter_context(asset.open("rb"))
    if url.endswith(".whl"):
        wheel = stack.enter_context(zipfile.ZipFile(asset))
        files = [(i.filename, i.file_size) for i in wheel.infolist() if not i.is_dir()]
        path = _archive_member(name, url, files)
        if path is None:
            return None
        return stack.enter_context(zipfile.Path(wheel, at=path).open("rb"))
    archive = stack.enter_context(tarfile.open(asset, "r:gz"))
    files = [(m.name, m.size) for m in archive.getmembers() if m.isfile()]
    path = _archive_member(name, url, files)
    return archive.extractfile(path) if path else None


def _write_binary(name: str, url: str, asset: Path, bin_dir: Path) -> Path | None:
    """Stream the tool out of the verified ``asset`` into ``bin_dir``.

    The bytes go to a unique temp name and are then renamed: no truncated
    binary, no overwritten running copy, no clash between concurrent installs,
    and a failed write leaves any copy already there untouched.
    """
    binary = bin_dir / name
    partial: Path | None = None
    try:
        with contextlib.ExitStack() as stack:
            source = _open_binary(name, url, asset, stack)
            if source is None:
                return None
            bin_dir.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(
                dir=bin_dir, prefix=f".{name}.", suffix=".partial"
            )
            partial = Path(tmp)
            with os.fdopen(fd, "wb") as out:
                shutil.copyfileobj(source, out, _CHUNK)
        partial.chmod(0o755)
        os.replace(partial, binary)
    except (OSError, EOFError, tarfile.TarError, zipfile.BadZipFile, zlib.error) as exc:
        error(f"  {name}: cannot write {binary}: {exc}")
        if partial is not None:
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
        return None
    return binary


def _link_aliases(name: str, bin_dir: Path) -> None:
    """Point each of the tool's ``links`` at its binary, replacing a stale link.

    Raises:
        OSError: A link could not be made. The links made before it are removed.

    """
    made: list[Path] = []
    try:
        for alias in _TOOLS[name].links:
            staged = bin_dir / f".{alias}.{os.getpid()}.link"
            staged.unlink(missing_ok=True)
            staged.symlink_to(name)
            os.replace(staged, bin_dir / alias)
            made.append(bin_dir / alias)
    except OSError:
        for link in made:
            with contextlib.suppress(OSError):
                link.unlink(missing_ok=True)
        raise


def install_into(name: str, bin_dir: Path) -> Path | None:
    """Write the pinned ``name`` into ``bin_dir``, replacing any copy there.

    The download lands in a scratch directory and is hashed in chunks, then the
    binary is streamed out of it, so no step holds the asset in memory.

    Args:
        name: A key of the tool registry.
        bin_dir: The directory to write the binary into.

    Returns:
        The binary's path, or None after logging why there is none: a host
        other than Linux x86_64 or aarch64, a failed download, a digest
        mismatch, an archive without the binary, or a directory that cannot be
        written. A failed install leaves no new binary or link behind.

    """
    arch = _linux_arch()
    if arch is None:
        error(f"  {name}: no pinned build for {sys.platform} {platform.machine()}")
        return None
    url, _ = _asset_url(name, arch)
    with tempfile.TemporaryDirectory(prefix="hyperi-ci-tool-") as scratch:
        asset = Path(scratch) / "asset"
        if not _fetch_pinned(name, arch, asset):
            return None
        binary = _write_binary(name, url, asset, bin_dir)
    if binary is None:
        return None
    try:
        _link_aliases(name, bin_dir)
    except OSError as exc:
        error(f"  {name}: cannot link {', '.join(_TOOLS[name].links)}: {exc}")
        with contextlib.suppress(OSError):
            binary.unlink(missing_ok=True)
        return None
    return binary


@dataclass(frozen=True, slots=True)
class OsReleaseTool:
    """One tool's Windows and macOS release archives.

    ``url`` is a format string over ``{version}``, ``{bare}`` and ``{asset}``.
    ``assets`` maps ``(platform.system(), arch)`` to the asset's platform
    spelling, which is also its digest key in versions.yaml. ``member`` is the
    binary's path in the archive, a format string over ``{version}`` and
    ``{asset}``, without the ``.exe`` Windows adds. ``tree`` is a directory of a
    zip unpacked beside the binary, which protoc needs to find the well-known
    types. ``tarball`` reads a ``.tar.gz`` in place of a zip.
    """

    url: str
    assets: dict[tuple[str, str], str]
    member: str
    tree: str = ""
    tarball: bool = False


_OS_RELEASE_TOOLS: dict[str, OsReleaseTool] = {
    "helm": OsReleaseTool(
        url="https://get.helm.sh/helm-{version}-{asset}.tar.gz",
        assets={("Darwin", "arm64"): "darwin-arm64"},
        member="{asset}/helm",
        tarball=True,
    ),
    "protoc": OsReleaseTool(
        url=(
            "https://github.com/protocolbuffers/protobuf/releases/download/"
            "{version}/protoc-{bare}-{asset}.zip"
        ),
        assets={
            ("Windows", "amd64"): "win64",
            ("Darwin", "arm64"): "osx-aarch_64",
            ("Darwin", "amd64"): "osx-x86_64",
        },
        member="bin/protoc",
        tree="include",
    ),
    "sccache": OsReleaseTool(
        url=(
            "https://github.com/mozilla/sccache/releases/download/"
            "{version}/sccache-{version}-{asset}.tar.gz"
        ),
        assets={
            ("Windows", "amd64"): "x86_64-pc-windows-msvc",
            ("Darwin", "arm64"): "aarch64-apple-darwin",
            ("Darwin", "amd64"): "x86_64-apple-darwin",
        },
        member="sccache-{version}-{asset}/sccache",
        tarball=True,
    ),
}


def _os_release_asset(name: str) -> str | None:
    tool = _OS_RELEASE_TOOLS[name]
    return tool.assets.get((platform.system(), machine_arch() or ""))


def has_os_release(name: str) -> bool:
    """Report whether ``name`` has a pinned release zip for this host."""
    return _os_release_asset(name) is not None


def _unpack_tree(archive: zipfile.ZipFile, tree: str, dest: Path) -> int:
    """Unpack every file under ``tree/`` in ``archive`` to ``dest/tree``.

    Returns:
        The number of files written.

    Raises:
        KeyError: A member's path leaves ``dest``.

    """
    root = dest.resolve()
    written = 0
    for member in archive.namelist():
        if not member.startswith(f"{tree}/") or member.endswith("/"):
            continue
        target = (root / member).resolve()
        if not target.is_relative_to(root / tree):
            raise KeyError(f"{member} leaves {tree}/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(member))
        written += 1
    return written


def _tar_member(asset: Path, member: str) -> bytes:
    """Return ``member``'s bytes from the ``.tar.gz`` at ``asset``.

    Raises:
        KeyError: The archive holds no regular file at ``member``.

    """
    with tarfile.open(asset, "r:gz") as archive:
        handle = archive.extractfile(member)
        if handle is None:
            raise KeyError(f"{member} is not a regular file")
        return handle.read()


def install_os_release(name: str, bin_dir: Path) -> Path | None:
    """Write the pinned ``name`` from its Windows or macOS release archive into ``bin_dir``.

    Args:
        name: A key of the Windows and macOS release table.
        bin_dir: The directory to write the binary, and its ``tree``, into.

    Returns:
        The binary's path, or None after logging why there is none: no archive
        for this host, a failed download, a digest mismatch, or an archive
        without the binary or its ``tree``.

    """
    tool = _OS_RELEASE_TOOLS[name]
    system = platform.system()
    key = _os_release_asset(name)
    if key is None:
        error(f"  {name}: no pinned release archive for {system} {platform.machine()}")
        return None
    version = tool_version(name)
    url = tool.url.format(version=version, bare=version.removeprefix("v"), asset=key)
    member = tool.member.format(version=version, asset=key)
    member = f"{member}.exe" if system == "Windows" else member
    binary = bin_dir / PurePosixPath(member).name
    expected = tool_sha256(name, key).strip().lower()
    with tempfile.TemporaryDirectory(prefix="hyperi-ci-tool-") as scratch:
        asset = Path(scratch) / "asset"
        if not fetch_verified(name, url, expected, asset):
            return None
        partial = bin_dir / f".{binary.name}.partial"
        try:
            bin_dir.mkdir(parents=True, exist_ok=True)
            if tool.tarball:
                partial.write_bytes(_tar_member(asset, member))
            else:
                with zipfile.ZipFile(asset) as archive:
                    partial.write_bytes(archive.read(member))
                    if tool.tree and not _unpack_tree(archive, tool.tree, bin_dir):
                        raise KeyError(f"no {tool.tree}/ in the zip")
            partial.chmod(0o755)
            os.replace(partial, binary)
        except (OSError, KeyError, zipfile.BadZipFile, tarfile.TarError) as exc:
            error(f"  {name}: cannot unpack {member} from {url}: {exc}")
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
            return None
    return binary


def install_root(cache_dir: Path = CACHE_DIR) -> Path:
    """Return the directory under ``cache_dir`` that every cached install lives in."""
    return cache_dir / "native-tools"


def _cached_copy_ok(name: str, binary: Path, expected: str) -> bool:
    """Report whether a cached ``binary`` can be used without a fresh download.

    An archive's binary has no pin of its own, so the digest in the directory
    name stands for it. A raw asset IS the pinned file, so it is re-hashed and a
    copy altered on disk is replaced.
    """
    if not binary.is_file():
        return False
    if not all((binary.parent / alias).is_file() for alias in _TOOLS[name].links):
        return False
    if _TOOLS[name].archive:
        return True
    try:
        got = sha256_file(binary)
    except OSError:
        return False
    if got == expected:
        return True
    warn(f"  {name}: cached {binary} does not match the pinned SHA256 - reinstalling")
    return False


def _unpinned_on_path(name: str) -> Path | None:
    """Fall back to a copy already on PATH where no pinned build exists."""
    exe = shutil.which(name)
    if exe is None:
        error(
            missing_tool_notice(
                name,
                purpose=f"the tests this project opted into through {CONFIG_KEY}",
            )
        )
        return None
    warn(
        f"  {name}: using {exe}, not the pinned {tool_version(name)} - "
        f"hyperi-ci installs the pinned build on Linux x86_64 and aarch64 only"
    )
    return Path(exe).parent


def install_tool(name: str, cache_dir: Path = CACHE_DIR) -> Path | None:
    """Return the directory holding the pinned ``name``, installing it on first use.

    Args:
        name: A key of the tool registry.
        cache_dir: The hyperi-ci cache root.

    Returns:
        The directory to put on PATH, or None after logging why there is none.

    """
    arch = _linux_arch()
    if arch is None:
        return _unpinned_on_path(name)

    expected = _pinned_digest(name, arch)
    bin_dir = (
        install_root(cache_dir) / name / f"{tool_version(name)}-{arch}-{expected[:12]}"
    )
    if _cached_copy_ok(name, bin_dir / name, expected):
        return bin_dir
    return bin_dir if install_into(name, bin_dir) else None


def ci_binary(name: str) -> str | None:
    """Return ``name`` from PATH, else the pinned build installed on Linux CI.

    A local run uses what the developer has (the caller warn-skips when absent)
    and CI gets the pinned build, put on the front of PATH so a gate running the
    tool by name finds it. Returns None off CI or off Linux when nothing is on
    PATH, and after logging why when the install fails.
    """
    exe = shutil.which(name)
    if exe:
        return exe
    if not is_ci() or _linux_arch() is None:
        return None
    info(f"  Installing {name} {tool_version(name)}...")
    bin_dir = install_tool(name)
    if bin_dir is None:
        return None
    os.environ["PATH"] = os.pathsep.join([str(bin_dir), os.environ.get("PATH", "")])
    return str(bin_dir / name)


def prepare(config: CIConfig) -> int:
    """Install every tool in ``test.native_tools`` and put it on PATH.

    Returns:
        0 when every listed tool runs (or none is listed), 1 otherwise.

    """
    try:
        names = requested_tools(config)
    except NativeToolError as exc:
        error(str(exc))
        return 1
    if not names:
        return 0

    bin_dirs: list[str] = []
    for name in names:
        info(f"Installing {name} {tool_version(name)} for the tests ({CONFIG_KEY})")
        bin_dir = install_tool(name)
        if bin_dir is None:
            error(f"{name} is not available, so the tests that need it cannot run")
            return 1
        bin_dirs.append(str(bin_dir))
    os.environ["PATH"] = os.pathsep.join([*bin_dirs, os.environ.get("PATH", "")])

    for name in names:
        exe = shutil.which(name)
        if exe is None:
            error(f"  {name}: installed but not found on PATH")
            return 1
        try:
            probe = run_cmd([exe, *_TOOLS[name].probe], check=False, capture=True)
        except OSError as exc:
            error(f"  {name}: {exe} does not run: {exc}")
            return 1
        if probe.returncode != 0:
            error(f"  {name}: {exe} does not run: {probe.stderr.strip()}")
            return 1
        info(f"  {name}: {exe} ({probe.stdout.strip()})")
    return 0
