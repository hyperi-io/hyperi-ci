# Project:   HyperI CI
# File:      tests/unit/test_linux_repo.py
# Purpose:   apt, rpm and apk repository helpers that need no repo tools
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import base64
import dataclasses
import gzip
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

import pytest

from hyperi_ci import common, linux_repo
from hyperi_ci.common import run_cmd
from hyperi_ci.linux_repo import (
    ALPINE_KEY,
    Package,
    RepoError,
    Target,
    apk_index_entry,
    apk_signature_segment,
    apt_suite,
    check_apk_package,
    check_sums,
    gzip_members,
    parse_apkindex,
    prune,
    publish,
    signing_key,
)
from hyperi_ci.release import binaries

TARGET = Target("app", "release", 10, "app-release", "kv/ci/app/package-signing")


@pytest.mark.parametrize(
    ("channel", "suite"),
    [("release", "stable"), ("beta", "beta"), ("alpha", "alpha")],
)
def test_apt_suite(channel: str, suite: str) -> None:
    assert apt_suite(channel) == suite


def test_parse_apkindex_reads_each_entry() -> None:
    text = "C:Q1abc=\nP:app\nV:1.2.0-r0\nA:x86_64\n\nP:app\nV:1.3.0-r0\nA:aarch64\n"

    assert parse_apkindex(text) == [
        {"C": "Q1abc=", "P": "app", "V": "1.2.0-r0", "A": "x86_64"},
        {"P": "app", "V": "1.3.0-r0", "A": "aarch64"},
    ]


@pytest.mark.parametrize("text", ["", "\n\n"])
def test_parse_apkindex_of_nothing(text: str) -> None:
    assert parse_apkindex(text) == []


def _numeric(a: str, b: str) -> int:
    key_a, key_b = [int(x) for x in a.split(".")], [int(x) for x in b.split(".")]
    return (key_a > key_b) - (key_a < key_b)


def _pkgs(*specs: tuple[str, str, str]) -> list[Package]:
    return [Package(Path(f"{n}-{v}.{a}"), n, v, a) for n, v, a in specs]


@pytest.mark.parametrize(
    ("keep", "stale"),
    [
        (2, {"app-1.2.0.amd64", "app-1.9.0.amd64"}),
        (3, {"app-1.2.0.amd64"}),
        (4, set()),
        (0, set()),
        (-1, set()),
    ],
)
def test_prune_keeps_the_newest_per_name_and_arch(keep: int, stale: set[str]) -> None:
    packages = _pkgs(
        ("app", "1.10.0", "amd64"),
        ("app", "1.2.0", "amd64"),
        ("app", "1.9.0", "amd64"),
        ("app", "1.11.0", "amd64"),
        ("app", "1.2.0", "arm64"),
        ("tool", "0.1.0", "amd64"),
    )

    assert {p.path.name for p in prune(packages, keep, _numeric)} == stale


def test_signature_segment_is_one_member_with_no_end_of_archive() -> None:
    signature = b"\x01" * 256
    segment = gzip.decompress(apk_signature_segment(signature, "app.rsa.pub"))

    # One 512-byte header, then the signature padded to a block, nothing after.
    assert len(segment) == 1024
    with tarfile.open(fileobj=io.BytesIO(segment + b"\0" * 1024)) as tar:
        (member,) = tar.getmembers()
        assert member.name == ".SIGN.RSA512.app.rsa.pub"
        extracted = tar.extractfile(member)
        assert extracted is not None
        assert extracted.read() == signature


def test_signature_segment_pads_a_short_signature() -> None:
    segment = gzip.decompress(apk_signature_segment(b"sig", "k.rsa.pub"))

    assert len(segment) == 1024
    assert segment[512:515] == b"sig"
    assert segment[515:] == b"\0" * 509


def _tar_gz(files: dict[str, bytes], *, end: bool = True) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, body in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(body)
            tar.addfile(member, io.BytesIO(body))
    data = raw.getvalue()
    # apk's signature and control streams stop before the end-of-archive blocks.
    if not end:
        data = data[: -2 * tarfile.BLOCKSIZE].rstrip(b"\0")
        data += b"\0" * (-len(data) % tarfile.BLOCKSIZE)
    return gzip.compress(data, mtime=0)


def test_gzip_members_splits_concatenated_streams() -> None:
    members = [gzip.compress(b"one"), gzip.compress(b""), gzip.compress(b"three")]

    assert gzip_members(b"".join(members)) == members
    assert gzip_members(b"") == []


@pytest.mark.parametrize(
    "data", [b"not gzip", gzip.compress(b"cut short")[:-6]], ids=["junk", "cut"]
)
def test_gzip_members_rejects_bad_data(data: bytes) -> None:
    with pytest.raises(RepoError):
        gzip_members(data)


def _apk(data: bytes, *, datahash: str | None = None) -> tuple[bytes, str]:
    """Return an apk-shaped package around ``data`` and its index ``C:`` value."""
    datahash = datahash or hashlib.sha256(data).hexdigest()
    pkginfo = f"pkgname = app\npkgver = 1.0-r0\ndatahash = {datahash}\n".encode()
    control = _tar_gz({".PKGINFO": pkginfo}, end=False)
    signature = _tar_gz({".SIGN.RSA.k.rsa.pub": b"sig"}, end=False)
    checksum = base64.b64encode(hashlib.sha1(control).digest()).decode()  # noqa: S324
    return signature + control + data, f"Q1{checksum}"


DATA = gzip.compress(b"sbin/apk.static body")


@pytest.mark.parametrize(
    ("package", "checksum", "fault"),
    [
        (_apk(DATA)[0], _apk(DATA)[1], None),
        (_apk(DATA)[0], "Q1AAAAAAAAAAAAAAAAAAAAAAAAAAA=", "control stream"),
        (_apk(DATA)[0][: -len(DATA)] + gzip.compress(b"x"), _apk(DATA)[1], "data"),
        (_apk(DATA, datahash="0" * 64)[0], _apk(DATA, datahash="0" * 64)[1], "data"),
        (gzip.compress(b"a") + gzip.compress(b"b"), "Q1", "not signature"),
    ],
    ids=["good", "wrong-checksum", "swapped-data", "wrong-datahash", "two-streams"],
)
def test_check_apk_package(package: bytes, checksum: str, fault: str | None) -> None:
    if fault is None:
        check_apk_package(package, checksum)
        return
    with pytest.raises(RepoError, match=fault):
        check_apk_package(package, checksum)


@pytest.fixture(scope="module")
def alpine_like_key(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Return a private key and its public key, named the way Alpine names keys."""
    directory = tmp_path_factory.mktemp("apk-key")
    private = directory / "private.pem"
    public = directory / "test@example.org-1.rsa.pub"
    run_cmd(["openssl", "genrsa", "-out", str(private), "2048"], capture=True)
    run_cmd(
        ["openssl", "rsa", "-in", str(private), "-pubout", "-out", str(public)],
        capture=True,
    )
    return private, public


def _signed_index(
    private: Path, key_name: str, apkindex: str, kind: str, scratch: Path
) -> bytes:
    body = _tar_gz({"DESCRIPTION": b"v3.24", "APKINDEX": apkindex.encode()})
    (scratch / "body").write_bytes(body)
    digest = {"RSA": "sha1", "RSA512": "sha512"}[kind]
    run_cmd(
        ["openssl", "dgst", f"-{digest}", "-sign", str(private)]
        + ["-out", str(scratch / "sig"), str(scratch / "body")],
        capture=True,
    )
    signature = (scratch / "sig").read_bytes()
    return _tar_gz({f".SIGN.{kind}.{key_name}": signature}, end=False) + body


INDEX = (
    "C:Q1abc=\nP:apk-tools-static\nV:3.0.13-r0\nA:x86_64\n\nP:other\nV:1\nA:x86_64\n"
)


@pytest.mark.parametrize("kind", ["RSA", "RSA512"])
def test_apk_index_entry_reads_a_signed_index(
    alpine_like_key: tuple[Path, Path], tmp_path: Path, kind: str
) -> None:
    private, public = alpine_like_key
    index = _signed_index(private, public.name, INDEX, kind, tmp_path)

    entry = apk_index_entry(index, "apk-tools-static", "x86_64", public, tmp_path)

    assert entry == {
        "C": "Q1abc=",
        "P": "apk-tools-static",
        "V": "3.0.13-r0",
        "A": "x86_64",
    }


@pytest.mark.parametrize(
    ("signer", "name", "arch", "fault"),
    [
        ("other@example.org-2.rsa.pub", "apk-tools-static", "x86_64", "no signature"),
        (None, "missing", "x86_64", "lists no missing"),
        (None, "apk-tools-static", "aarch64", "lists no apk-tools-static"),
    ],
    ids=["other-key", "missing-name", "other-arch"],
)
def test_apk_index_entry_refuses(
    alpine_like_key: tuple[Path, Path],
    tmp_path: Path,
    signer: str | None,
    name: str,
    arch: str,
    fault: str,
) -> None:
    private, public = alpine_like_key
    index = _signed_index(private, signer or public.name, INDEX, "RSA", tmp_path)

    with pytest.raises(RepoError, match=fault):
        apk_index_entry(index, name, arch, public, tmp_path)


def test_apk_index_entry_refuses_a_tampered_index(
    alpine_like_key: tuple[Path, Path], tmp_path: Path
) -> None:
    private, public = alpine_like_key
    signature, _ = gzip_members(
        _signed_index(private, public.name, INDEX, "RSA", tmp_path)
    )
    forged = _tar_gz(
        {"DESCRIPTION": b"v3.24", "APKINDEX": INDEX.replace("13", "99").encode()}
    )

    with pytest.raises(RepoError, match="openssl"):
        apk_index_entry(
            signature + forged, "apk-tools-static", "x86_64", public, tmp_path
        )


def test_alpine_key_ships_as_a_public_key() -> None:
    assert ALPINE_KEY.read_text(encoding="utf-8").startswith(
        "-----BEGIN PUBLIC KEY-----"
    )


@pytest.mark.parametrize("index_there", [True, False])
def test_a_dropped_pin_is_an_error_only_when_the_fallback_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, index_there: bool
) -> None:
    errors: list[str] = []

    def curl(url: str, dest: Path, **_kw: object) -> subprocess.CompletedProcess:
        found = index_there and url.endswith("/APKINDEX.tar.gz")
        if found:
            dest.write_bytes(b"index")
        return subprocess.CompletedProcess(["curl"], 0 if found else 22, "", "")

    def unsigned(*_a: object) -> dict[str, str]:
        raise RepoError("reached the index")

    monkeypatch.setattr(linux_repo.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(common, "curl_fetch", curl)
    monkeypatch.setattr(common, "error", errors.append)
    monkeypatch.setattr(linux_repo, "apk_index_entry", unsigned)

    fault = "reached the index" if index_there else "could not download"
    with pytest.raises(RepoError, match=fault):
        linux_repo.fetch_apk_tool(tmp_path)

    failed = [] if index_there else ["Failed to download APKINDEX (curl exit 22)"]
    assert errors == failed


PRIMARY = "sec:u:255:22:AAAA:1:::u:::scSC:::{serial}:::ed25519:::0:\nfpr:::::::::PRIMARYFPR:\n"
SIGN_SUB = "ssb:u:255:22:BBBB:1::::::s:::+:::ed25519::\nfpr:::::::::SUBFPR:\n"
ENC_SUB = "ssb:u:255:18:CCCC:1::::::e:::+:::cv25519::\nfpr:::::::::ENCFPR:\n"


@pytest.mark.parametrize(
    ("listing", "chosen"),
    [
        (PRIMARY.format(serial="+") + SIGN_SUB, "PRIMARYFPR!"),
        (PRIMARY.format(serial="#") + SIGN_SUB, "SUBFPR!"),
        (PRIMARY.format(serial="#") + ENC_SUB + SIGN_SUB, "SUBFPR!"),
        (PRIMARY.format(serial="#") + ENC_SUB, None),
        ("", None),
    ],
)
def test_signing_key_skips_a_stripped_primary(listing: str, chosen: str | None) -> None:
    assert signing_key(listing) == chosen


_TARBALL = b"agent tarball"
_DIGESTS = {
    "SHA256SUMS": hashlib.sha256(_TARBALL).hexdigest(),
    "SHA384SUMS": hashlib.sha384(_TARBALL).hexdigest(),
}


@pytest.mark.parametrize("name", _DIGESTS)
@pytest.mark.parametrize(
    ("listing", "checked", "fault"),
    [
        ("{good}  agent.tar.gz\n", 1, None),
        ("{good} *agent.tar.gz\n\n{good}  sub/agent.tar.gz\n", 2, None),
        ("{zeros}  agent.tar.gz\n", 0, "does not match its {name} entry"),
        ("{good}  gone.tar.gz\n", 0, "{name} names .* does not hold"),
        ("{good}  ../agent.tar.gz\n", 0, "outside its directory"),
        ("{good}agent.tar.gz\n", 0, "{name} line 1 is not"),
        ("{upper}  agent.tar.gz\n", 0, "line 1 is not"),
        ("{other}  agent.tar.gz\n", 0, "line 1 is not"),
        ("\n", 0, "{name} lists no files"),
    ],
)
def test_check_sums(
    tmp_path: Path, name: str, listing: str, checked: int, fault: str | None
) -> None:
    root = tmp_path / "artifact"
    (root / "sub").mkdir(parents=True)
    for path in (root / "agent.tar.gz", root / "sub" / "agent.tar.gz"):
        path.write_bytes(_TARBALL)
    (tmp_path / "agent.tar.gz").write_bytes(_TARBALL)
    good = _DIGESTS[name]
    other = next(digest for key, digest in _DIGESTS.items() if key != name)
    sums = root / name
    sums.write_text(
        listing.format(
            good=good, zeros="0" * len(good), upper=good.upper(), other=other
        ),
        encoding="utf-8",
    )

    if fault is None:
        assert check_sums(sums) == checked
    else:
        with pytest.raises(RepoError, match=fault.format(name=name)):
            check_sums(sums)


@pytest.mark.skipif(shutil.which("gpg") is None, reason="needs gpg")
@pytest.mark.parametrize("names", [["SHA384SUMS"], ["SHA256SUMS", "SHA384SUMS"]])
def test_each_listing_gets_its_own_signature(
    monkeypatch: pytest.MonkeyPatch, names: list[str]
) -> None:
    # Not tmp_path: gpg-agent's socket path has to stay under about 108 bytes.
    with tempfile.TemporaryDirectory(prefix="lr-") as short:
        root = Path(short)
        home = root / "home"
        home.mkdir(mode=0o700)
        gpg = ["gpg", "--homedir", str(home), "--batch", "--passphrase", ""]
        new_key = ["--quick-generate-key", "ci@example.com", "ed25519", "sign", "never"]
        key = root / "gpg.key"
        listings = [root / name for name in names]
        for sums in listings:
            sums.write_text(f"{sums.name}\n", encoding="utf-8")
        monkeypatch.setattr(linux_repo, "_read_key", lambda *_args: key)
        none_found: dict[str, list[Path]] = {"deb": [], "rpm": [], "apk": []}
        r2 = linux_repo._R2(env={}, endpoint="", prefix="")
        try:
            run_cmd([*gpg, *new_key], capture=True)
            run_cmd([*gpg, "-o", str(key), "--export-secret-keys"], capture=True)

            linux_repo._publish(root, r2, none_found, TARGET, listings)

            signed = sorted(path.name for path in root.glob("*.asc"))
            assert signed == [f"{name}.asc" for name in names]
            for sums in listings:
                verify = [*gpg, "--verbose", "--verify", f"{sums}.asc", str(sums)]
                checked = run_cmd(verify, capture=True).stderr
                assert "Good signature" in checked
                assert "digest algorithm SHA512" in checked
        finally:
            stop = ["gpgconf", "--homedir", str(home), "--kill", "gpg-agent"]
            run_cmd(stop, check=False)


APT_BUILT = {
    "dists/stable/InRelease",
    "dists/stable/Release",
    "dists/stable/Release.gpg",
    "dists/stable/main/binary-amd64/Packages",
    "dists/stable/main/binary-amd64/Packages.gz",
    "pool/stable/app_2_amd64.deb",
}


class FakeR2:
    """R2 as the CLI sees it, losing the keys ``sync --delete`` races on."""

    def __init__(self, held: set[str], lost: str = "", list_rc: int = 0) -> None:
        self.held = set(held)
        self.lost = lost
        self.list_rc = list_rc

    def run_cmd(self, cmd: list[str], **_kw: object) -> subprocess.CompletedProcess:
        prefix = "app/apt/"
        out, code = "", 0
        if cmd[2] == "sync":
            local = Path(cmd[3])
            files = {p.relative_to(local).as_posix() for p in local.rglob("*")}
            self.held |= {name for name in files if (local / name).is_file()}
            self.held.discard(self.lost)
            if "--delete" in cmd:
                raced = {a for a in files for b in files if b.startswith(f"{a}.")}
                self.held = (self.held & files) - raced
        elif cmd[2] == "rm":
            self.held.remove(cmd[3].removeprefix(f"s3://bucket/{prefix}"))
        else:
            contents = [{"Key": f"{prefix}{name}"} for name in self.held]
            out, code = json.dumps({"Contents": contents}), self.list_rc
        return subprocess.CompletedProcess(cmd, code, out, "")


@pytest.mark.parametrize(
    ("r2", "fault"),
    [
        (FakeR2(set()), None),
        (FakeR2({*APT_BUILT, "pool/stable/app_1_amd64.deb"}), None),
        (
            FakeR2(set(), lost="dists/stable/main/binary-amd64/Packages"),
            "lacks dists/stable/main/binary-amd64/Packages after",
        ),
        (FakeR2({"pool/stable/app_1_amd64.deb"}, list_rc=254), "could not list"),
    ],
    ids=["first-publish", "drops-the-stale-package", "lost-upload", "list-fails"],
)
def test_upload_leaves_r2_holding_what_was_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, r2: FakeR2, fault: str | None
) -> None:
    for name in APT_BUILT:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding="utf-8")
    monkeypatch.setattr(linux_repo, "run_cmd", r2.run_cmd)
    monkeypatch.setattr(binaries, "run_cmd", r2.run_cmd)
    before = set(r2.held)
    repo = linux_repo._R2(env={}, endpoint="https://r2", prefix="s3://bucket/app")

    if fault is None:
        repo.upload("apt", tmp_path)
        assert r2.held == APT_BUILT
    else:
        with pytest.raises((RepoError, binaries.R2ListError), match=fault):
            repo.upload("apt", tmp_path)
        assert before <= r2.held


@pytest.mark.parametrize(
    ("fields", "good"),
    [
        (("app", "1:1.2.3~rc1-1", "amd64"), True),
        (("app", "1.2.3_rc1-r0", "x86_64"), True),
        (("lib+x", "2.0^git1-1.el9", "noarch"), True),
        (("app", "1') os.execute('id') --", "x86_64"), False),
        (("../../other/app", "1.0-1", "x86_64"), False),
        (("app", "1.0-1", ".."), False),
        (("app", "1.0-1"), False),
        (("app", "", "x86_64"), False),
    ],
    ids=["deb", "apk", "rpm", "lua", "path-name", "path-arch", "short", "empty"],
)
def test_package_fields_are_plain_tokens(
    tmp_path: Path, fields: tuple[str, ...], good: bool
) -> None:
    path = tmp_path / "x.rpm"
    if good:
        assert linux_repo.checked_package(path, *fields).name == fields[0]
        return
    with pytest.raises(linux_repo.RepoError):
        linux_repo.checked_package(path, *fields)


@pytest.mark.parametrize("project", ["../other", "a/b", "", "a b"])
def test_publish_refuses_a_project_that_is_a_path(tmp_path: Path, project: str) -> None:
    (tmp_path / "x.deb").write_bytes(b"")
    target = dataclasses.replace(TARGET, project=project)
    assert linux_repo.publish(tmp_path, target) == 1


def test_publish_with_no_packages_fails(tmp_path: Path) -> None:
    (tmp_path / "app.tar.gz").write_bytes(b"not a package")

    assert publish(tmp_path, TARGET) == 1


@pytest.mark.parametrize("missing", ["R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"])
def test_publish_without_r2_credentials_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "app_amd64.deb").write_bytes(b"deb")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "id")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "secret")
    monkeypatch.delenv(missing)

    assert publish(tmp_path, TARGET) == 1
