# Project:   HyperI CI
# File:      tests/unit/test_vendor.py
# Purpose:   Tests for one-way file mirroring from another repo at a pinned ref
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import hashlib
import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from hyperi_ci import config as config_module
from hyperi_ci import vendor
from hyperi_ci.cli import app
from hyperi_ci.config import CIConfig

SOURCE = "hyperi-io/scalo-rs"
SCHEMA = b'{"type": "object"}\r\n'
SKELETON = b'{{ include "scalo-service.all" . }}\n'
UPSTREAM = {
    (SOURCE, "v2.14.1", "charts/scalo-service/schema/v4.json"): SCHEMA,
    (SOURCE, "v2.14.1", "charts/scalo-service/skeleton/all.yaml"): SKELETON,
    (SOURCE, "v2.15.0", "charts/scalo-service/schema/v4.json"): b"{}\n",
    (SOURCE, "v2.15.0", "charts/scalo-service/skeleton/all.yaml"): SKELETON,
}


def fetch(source: str, ref: str, path: str) -> bytes:
    """Serve files from UPSTREAM the way GitHub serves a repo at a ref."""
    try:
        return UPSTREAM[(source, ref, path)]
    except KeyError:
        raise vendor.VendorError(f"404 {source}@{ref}:{path}") from None


def _config(ref: str = "v2.14.1", **files: str) -> CIConfig:
    files = files or {
        "charts/scalo-service/schema/v4.json": "src/scalo/data/contract.schema.json",
        "charts/scalo-service/skeleton/all.yaml": "src/scalo/data/all.yaml",
    }
    return CIConfig(_raw={"vendor": [{"source": SOURCE, "ref": ref, "files": files}]})


@pytest.fixture
def synced(tmp_path: Path) -> Path:
    assert vendor.sync(_config(), tmp_path, fetch) == 2
    return tmp_path


class TestSync:
    def test_sync_writes_each_file_byte_for_byte(self, synced: Path) -> None:
        assert (synced / "src/scalo/data/contract.schema.json").read_bytes() == SCHEMA
        assert (synced / "src/scalo/data/all.yaml").read_bytes() == SKELETON

    def test_sync_writes_the_lock(self, synced: Path) -> None:
        lock = yaml.safe_load((synced / vendor.LOCK_FILE).read_text(encoding="utf-8"))
        assert lock["files"]["src/scalo/data/contract.schema.json"] == {
            "source": SOURCE,
            "ref": "v2.14.1",
            "path": "charts/scalo-service/schema/v4.json",
            "sha256": hashlib.sha256(SCHEMA).hexdigest(),
        }

    def test_a_destination_outside_the_repo_writes_nothing(
        self, tmp_path: Path
    ) -> None:
        config = _config(**{"charts/scalo-service/schema/v4.json": "../escape.json"})
        with pytest.raises(vendor.VendorError, match="outside"):
            vendor.sync(config, tmp_path / "repo", fetch)
        assert not (tmp_path / "escape.json").exists()

    def test_a_failed_fetch_writes_nothing(self, tmp_path: Path) -> None:
        with pytest.raises(vendor.VendorError, match="404"):
            vendor.sync(_config(ref="v9.9.9"), tmp_path, fetch)
        assert list(tmp_path.iterdir()) == []

    def test_no_vendor_block_writes_no_lock(self, tmp_path: Path) -> None:
        assert vendor.sync(CIConfig(_raw={}), tmp_path, fetch) == 0
        assert not (tmp_path / vendor.LOCK_FILE).exists()

    def test_a_source_that_is_not_owner_repo_fails(self, tmp_path: Path) -> None:
        config = CIConfig(
            _raw={"vendor": [{"source": "scalo-rs", "ref": "v1", "files": {}}]}
        )
        with pytest.raises(vendor.VendorError, match="owner/repo"):
            vendor.sync(config, tmp_path, fetch)


def _echo(source: str, ref: str, path: str) -> bytes:
    """Serve any pin, so a test sees what sync does when every fetch succeeds."""
    return f"{source}@{ref}:{path}\n".encode()


def _entry(files: dict, ref: str = "v1", source: str = "o/r") -> CIConfig:
    return CIConfig(_raw={"vendor": [{"source": source, "ref": ref, "files": files}]})


def _files(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


class TestHostileConfig:
    @pytest.mark.parametrize(
        ("source", "ref", "path"),
        [
            ("o/r", "main/../../../hyperi-io/hyperi-ci/main", "VERSION"),
            ("o/r", "../evil", "VERSION"),
            ("o/r", "main/./x", "VERSION"),
            ("o/r", "/main", "VERSION"),
            ("o/r", "main//x", "VERSION"),
            ("o/r", "v1 x", "VERSION"),
            ("o/r", "v1?x", "VERSION"),
            ("o/r", "v1\n", "VERSION"),
            ("o/r", "v1", "../../../hyperi-io/hyperi-ci/main/VERSION"),
            ("o/r", "v1", "a/../../b"),
            ("o/r", "v1", "/VERSION"),
            ("o/r", "v1", "a//b"),
            ("o/r", "v1", "./VERSION"),
            ("o/r", "v1", ""),
            ("o/..", "v1", "VERSION"),
            ("../r", "v1", "VERSION"),
            ("o/.", "v1", "VERSION"),
            ("o r/x", "v1", "VERSION"),
            ("o/r\n", "v1", "VERSION"),
            ("-o/r", "v1", "VERSION"),
        ],
    )
    def test_a_pin_that_could_leave_its_repo_fetches_nothing(
        self, tmp_path: Path, source: str, ref: str, path: str
    ) -> None:
        fetched: list[tuple[str, str, str]] = []

        def _record(source: str, ref: str, path: str) -> bytes:
            fetched.append((source, ref, path))
            return b"x"

        with pytest.raises(vendor.VendorError):
            vendor.sync(_entry({path: "out.txt"}, ref, source), tmp_path, _record)
        assert fetched == []
        assert list(tmp_path.iterdir()) == []

    def test_fetch_raw_refuses_a_traversing_ref_before_curl(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        urls: list[str] = []

        def _curl(url: str) -> tuple[int, bytes]:
            urls.append(url)
            return 0, b""

        monkeypatch.setattr(vendor, "curl_read", _curl)
        with pytest.raises(vendor.VendorError, match="not a plain git ref"):
            vendor.fetch_raw("o/r", "main/../../../hyperi-io/hyperi-ci/main", "VERSION")
        assert urls == []

    def test_a_private_repo_falls_back_to_the_api(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[tuple[str, str, str]] = []

        def _api(source: str, ref: str, path: str) -> bytes:
            asked.append((source, ref, path))
            return b"private"

        monkeypatch.setattr(vendor, "curl_read", lambda url: (22, b""))
        monkeypatch.setattr(vendor, "_fetch_api", _api)
        assert vendor.fetch_raw("o/r", "v1", "a/b.json") == b"private"
        assert asked == [("o/r", "v1", "a/b.json")]

    def test_both_fetches_failing_names_both(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _api(source: str, ref: str, path: str) -> bytes:
            raise vendor.VendorError("HTTP 404")

        monkeypatch.setattr(vendor, "curl_read", lambda url: (22, b""))
        monkeypatch.setattr(vendor, "_fetch_api", _api)
        with pytest.raises(vendor.VendorError, match=r"curl exit 22, gh api: HTTP 404"):
            vendor.fetch_raw("o/r", "v1", "a/b.json")

    @pytest.mark.parametrize(
        ("payload", "body"),
        [
            ('{"encoding": "base64", "content": "aGVs\\nbG8="}', b"hello"),
            ('{"encoding": "none", "content": ""}', None),
            ("not json", None),
            ('{"encoding": "base64"}', None),
        ],
    )
    def test_contents_body(self, payload: str, body: bytes | None) -> None:
        if body is None:
            with pytest.raises(vendor.VendorError):
                vendor.contents_body(payload)
        else:
            assert vendor.contents_body(payload) == body

    @pytest.mark.parametrize("ref", ["v2.14.1", "main", "release/v2", "0" * 40])
    def test_a_plain_ref_is_fetched(self, tmp_path: Path, ref: str) -> None:
        assert vendor.sync(_entry({"a/b.txt": "b.txt"}, ref), tmp_path, _echo) == 1

    def test_a_failed_write_writes_nothing(self, tmp_path: Path) -> None:
        (tmp_path / "zz").write_text("a file, not a directory", encoding="utf-8")
        config = _entry({"a": "aa.txt", "b": "new/dir/x.txt", "c": "zz/f.txt"})
        with pytest.raises(vendor.VendorError, match="cannot write zz/f.txt"):
            vendor.sync(config, tmp_path, _echo)
        assert _files(tmp_path) == ["zz"]

    @pytest.mark.parametrize("dst", [".", "", "./", "sub", "sub/"])
    def test_a_destination_that_is_a_directory_fails(
        self, tmp_path: Path, dst: str
    ) -> None:
        (tmp_path / "sub").mkdir()
        with pytest.raises(vendor.VendorError, match="is a directory"):
            vendor.sync(_entry({"a": dst}), tmp_path, _echo)
        assert _files(tmp_path) == ["sub"]

    @pytest.mark.parametrize(
        "other", ["./x/y.txt", "x//y.txt", "x/./y.txt", "z/../x/y.txt"]
    )
    def test_two_spellings_of_one_destination_fail(
        self, tmp_path: Path, other: str
    ) -> None:
        with pytest.raises(vendor.VendorError, match="written by two entries"):
            vendor.sync(_entry({"a": "x/y.txt", "b": other}), tmp_path, _echo)
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize(
        "dst", [".git/hooks/pre-commit", ".GIT/config", "x/../.git/config"]
    )
    def test_a_destination_under_git_fails(self, tmp_path: Path, dst: str) -> None:
        (tmp_path / ".git" / "hooks").mkdir(parents=True)
        with pytest.raises(vendor.VendorError, match=r"under \.git/"):
            vendor.sync(_entry({"a": dst}), tmp_path, _echo)
        assert _files(tmp_path) == [".git", ".git/hooks"]

    def test_the_lock_file_as_a_destination_fails(self, tmp_path: Path) -> None:
        with pytest.raises(vendor.VendorError, match="which sync rewrites"):
            vendor.sync(_entry({"a": vendor.LOCK_FILE}), tmp_path, _echo)
        assert list(tmp_path.iterdir()) == []


class TestCheck:
    def test_a_clean_sync_passes(self, synced: Path) -> None:
        assert vendor.check(_config(), synced) == []
        assert vendor.run(_config(), synced) == 0

    def test_a_hand_edit_fails(self, synced: Path) -> None:
        (synced / "src/scalo/data/all.yaml").write_text("edited\n", encoding="utf-8")
        problems = vendor.check(_config(), synced)
        assert problems == [
            f"src/scalo/data/all.yaml: edited by hand -- change it in {SOURCE} and re-sync"
        ]
        assert vendor.run(_config(), synced) == 1

    def test_a_ref_bumped_without_a_sync_fails(self, synced: Path) -> None:
        problems = vendor.check(_config(ref="v2.15.0"), synced)
        assert len(problems) == 2
        assert all("config pins hyperi-io/scalo-rs@v2.15.0" in p for p in problems)
        assert all("the lock has hyperi-io/scalo-rs@v2.14.1" in p for p in problems)

    def test_a_deleted_file_fails(self, synced: Path) -> None:
        (synced / "src/scalo/data/all.yaml").unlink()
        assert vendor.check(_config(), synced) == [
            "src/scalo/data/all.yaml: missing -- run hyperi-ci vendor sync"
        ]

    def test_a_file_dropped_from_config_but_still_locked_fails(
        self, synced: Path
    ) -> None:
        config = _config(
            **{"charts/scalo-service/skeleton/all.yaml": "src/scalo/data/all.yaml"}
        )
        assert vendor.check(config, synced) == [
            f"src/scalo/data/contract.schema.json: in {vendor.LOCK_FILE} but not "
            "in vendor: -- re-sync"
        ]

    def test_no_lock_fails_every_file(self, tmp_path: Path) -> None:
        problems = vendor.check(_config(), tmp_path)
        assert len(problems) == 2
        assert all("the lock has nothing" in p for p in problems)


SCHEMA_DST = "src/scalo/data/contract.schema.json"
KEEP_CRLF = f"{SCHEMA_DST} -text\n"
CRLF_PROBLEM = (
    f"{SCHEMA_DST}: has CRLF line endings, which git stores as LF here, so the "
    f"next clone fails vendor check -- add `{SCHEMA_DST} -text` to .gitattributes"
)


def _repo(root: Path, attributes: str) -> Path:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitattributes").write_text(attributes, encoding="utf-8")
    return root


class TestLineEndings:
    @pytest.mark.parametrize(
        ("attributes", "refused"),
        [
            ("", False),
            ("* text=auto\n", True),
            ("*.json text\n", True),
            ("*.json eol=lf\n", True),
            ("* text=auto\n" + KEEP_CRLF, False),
            ("* -text\n", False),
        ],
        ids=["none", "text-auto", "text", "eol-only", "kept", "binary-all"],
    )
    def test_sync_refuses_a_crlf_file_git_would_store_as_lf(
        self, tmp_path: Path, attributes: str, refused: bool
    ) -> None:
        root = _repo(tmp_path, attributes)
        if not refused:
            assert vendor.sync(_config(), root, fetch) == 2
            assert (root / SCHEMA_DST).read_bytes() == SCHEMA
            return
        with pytest.raises(vendor.VendorError) as exc:
            vendor.sync(_config(), root, fetch)
        assert str(exc.value) == CRLF_PROBLEM
        assert not (root / vendor.LOCK_FILE).exists()
        assert not (root / "src").exists()

    def test_check_names_the_fix_for_a_clone_that_got_lf(self, tmp_path: Path) -> None:
        root = _repo(tmp_path, KEEP_CRLF)
        vendor.sync(_config(), root, fetch)
        (root / SCHEMA_DST).write_bytes(SCHEMA.replace(b"\r\n", b"\n"))
        assert vendor.check(_config(), root) == [CRLF_PROBLEM]

    def test_check_flags_a_crlf_file_once_its_line_is_dropped(
        self, tmp_path: Path
    ) -> None:
        root = _repo(tmp_path, KEEP_CRLF)
        vendor.sync(_config(), root, fetch)
        assert vendor.check(_config(), root) == []
        (root / ".gitattributes").write_text("* text=auto\n", encoding="utf-8")
        assert vendor.check(_config(), root) == [CRLF_PROBLEM]


def test_cli_check_exits_non_zero_on_a_hand_edit(
    synced: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_module, "_config_cache", None)
    raw = _config()._raw
    (synced / ".hyperi-ci.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    result = CliRunner().invoke(app, ["vendor", "check", "-C", str(synced)])
    assert result.exit_code == 0, result.output
    (synced / "src/scalo/data/all.yaml").write_text("edited\n", encoding="utf-8")
    monkeypatch.setattr(config_module, "_config_cache", None)
    result = CliRunner().invoke(app, ["vendor", "check", "-C", str(synced)])
    assert result.exit_code == 1
