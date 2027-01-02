# Project:   HyperI CI
# File:      tests/unit/test_static_libs.py
# Purpose:   Tests for the static-libs prefix builder
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

import hashlib
import io
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from hyperi_ci import static_libs as sl
from hyperi_ci import versions
from hyperi_ci.common import run_cmd


def _tarball(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class TestPins:
    def test_shipped_pins_are_complete_and_in_build_order(self) -> None:
        pins = versions.static_libs()
        assert list(pins) == ["openssl", "zlib", "zstd", "librdkafka", "abseil", "re2"]
        for name, pin in pins.items():
            assert len(pin["sha256"]) == 64, name
            assert pin["url"].startswith("https://"), name
            assert "{version}" in pin["url"], name
        assert pins["openssl"]["version"].startswith(pins["openssl"]["lts"] + ".")

    @pytest.mark.parametrize(
        ("section", "missing"),
        [
            pytest.param(None, "`static_libs` is missing", id="no-section"),
            pytest.param(
                {"zlib": {"version": "1", "url": "u"}}, "zlib.sha256", id="no-sha"
            ),
            pytest.param({"zlib": "1.3"}, "zlib.version", id="not-a-mapping"),
        ],
    )
    def test_a_broken_section_fails_closed(
        self, monkeypatch: pytest.MonkeyPatch, section: object, missing: str
    ) -> None:
        monkeypatch.setattr(versions, "_data", lambda: {"static_libs": section})
        with pytest.raises(KeyError, match=missing):
            versions.static_libs()


class TestEveryPinHasARecipe:
    @pytest.mark.parametrize("name", list(versions.static_libs()))
    def test_recipe(self, name: str, tmp_path: Path) -> None:
        steps = sl._recipe(name, tmp_path, 4)
        assert steps
        assert all(step.argv for step in steps)

    def test_librdkafka_leaves_out_gssapi_and_curl_and_downloads_nothing(
        self, tmp_path: Path
    ) -> None:
        configure = sl._recipe("librdkafka", tmp_path, 4)[0].argv
        for flag in (
            "--disable-gssapi",
            "--disable-curl",
            "--no-download",
            "--enable-ssl",
        ):
            assert flag in configure

    def test_openssl_reads_the_system_ca_store(self, tmp_path: Path) -> None:
        assert "--openssldir=/etc/ssl" in sl._recipe("openssl", tmp_path, 4)[0].argv

    @pytest.mark.parametrize(
        ("name", "testing_off"),
        [
            pytest.param("abseil", "-DABSL_BUILD_TESTING=OFF", id="abseil"),
            pytest.param("re2", "-DRE2_BUILD_TESTING=OFF", id="re2"),
        ],
    )
    def test_cmake_libraries_build_static_pic_archives_into_lib(
        self, tmp_path: Path, name: str, testing_off: str
    ) -> None:
        configure, build, install = (s.argv for s in sl._recipe(name, tmp_path, 4))
        for flag in (
            f"-DCMAKE_INSTALL_PREFIX={tmp_path}",
            f"-DCMAKE_PREFIX_PATH={tmp_path}",
            "-DCMAKE_INSTALL_LIBDIR=lib",
            "-DCMAKE_POSITION_INDEPENDENT_CODE=ON",
            "-DBUILD_SHARED_LIBS=OFF",
            testing_off,
        ):
            assert flag in configure
        assert build[-2:] == ("--parallel", "4")
        assert install == ("cmake", "--install", "build")

    def test_abseil_builds_before_re2_which_needs_it(self) -> None:
        names = list(versions.static_libs())
        assert names.index("abseil") < names.index("re2")

    def test_an_unknown_library_has_no_recipe(self, tmp_path: Path) -> None:
        with pytest.raises(KeyError, match="static_libs.lz4"):
            sl._recipe("lz4", tmp_path, 4)


def _prefix(
    tmp_path: Path, *, archives: tuple[str, ...], rdkafka_pc: str | None
) -> Path:
    prefix = tmp_path / "prefix"
    (prefix / "lib" / "pkgconfig").mkdir(parents=True)
    for name in archives:
        (prefix / "lib" / name).write_bytes(b"!<arch>\n")
    if rdkafka_pc is not None:
        (prefix / "lib" / "pkgconfig" / "rdkafka.pc").write_text(rdkafka_pc)
    return prefix


class TestCheck:
    @pytest.mark.parametrize(
        ("archives", "pc", "problems"),
        [
            pytest.param(sl._ARCHIVES, "Libs.private: -lssl -lzstd", [], id="complete"),
            pytest.param(
                tuple(a for a in sl._ARCHIVES if a != "librdkafka.a"),
                "Libs: -lrdkafka",
                ["missing lib/librdkafka.a"],
                id="no-rdkafka-a",
            ),
            pytest.param(
                tuple(a for a in sl._ARCHIVES if a != "libre2.a"),
                "Libs: -lrdkafka",
                ["missing lib/libre2.a"],
                id="no-re2-a",
            ),
            pytest.param(
                sl._ARCHIVES, None, ["missing lib/pkgconfig/rdkafka.pc"], id="no-pc"
            ),
            pytest.param(
                sl._ARCHIVES,
                "Libs.private: -lsasl2 -lcurl",
                ["rdkafka.pc links sasl2", "rdkafka.pc links curl"],
                id="gssapi-and-curl-leaked",
            ),
        ],
    )
    def test_check(
        self,
        tmp_path: Path,
        archives: tuple[str, ...],
        pc: str | None,
        problems: list[str],
    ) -> None:
        assert (
            sl._check(_prefix(tmp_path, archives=archives, rdkafka_pc=pc)) == problems
        )


class TestRelocatable:
    def test_every_pc_names_its_prefix_relative_to_itself(self, tmp_path: Path) -> None:
        prefix = _prefix(tmp_path, archives=(), rdkafka_pc=None)
        pc = prefix / "lib" / "pkgconfig" / "rdkafka.pc"
        pc.write_text(
            f"prefix={prefix}\nlibdir={prefix}/lib\nLibs.private: -L{prefix}/lib -lssl\n"
        )
        sl._make_relocatable(prefix)
        assert pc.read_text() == (
            "prefix=${pcfiledir}/../..\nlibdir=${prefix}/lib\n"
            "Libs.private: -L${prefix}/lib -lssl\n"
        )

    def test_prune_keeps_only_archives_headers_and_pc_files(
        self, tmp_path: Path
    ) -> None:
        prefix = _prefix(tmp_path, archives=("libz.a",), rdkafka_pc="x")
        (prefix / "lib" / "librdkafka.so.1").write_bytes(b"elf")
        (prefix / "include").mkdir()
        for unwanted in ("bin", "share"):
            (prefix / unwanted).mkdir()
        sl._prune(prefix)
        assert sorted(p.name for p in prefix.iterdir()) == ["include", "lib"]
        assert not list((prefix / "lib").glob("*.so*"))


def _ar(lib: Path, archive: str, members: dict[str, bytes]) -> None:
    """Append ``members`` to ``archive`` in ``lib``, a ``#`` suffix letting a name repeat."""
    for i, (name, data) in enumerate(members.items()):
        src = lib / f"src-{archive}-{i}" / name.split("#")[0]
        src.parent.mkdir(parents=True)
        src.write_bytes(data)
        run_cmd(["ar", "q", archive, str(src)], cwd=lib, capture=True)


@pytest.mark.skipif(
    sys.platform != "linux" or shutil.which("ar") is None,
    reason="the merge runs on the Linux build host with GNU ar, whose MRI mode BSD ar lacks",
)
class TestMergeArchives:
    @staticmethod
    def _lib(tmp_path: Path, *, with_re2: bool, with_absl: bool) -> Path:
        lib = tmp_path / "prefix" / "lib"
        lib.mkdir(parents=True)
        if with_re2:
            _ar(lib, "libre2.a", {"re2.o": b"re2"})
        if with_absl:
            _ar(lib, "libabsl_hash.a", {"hash.o": b"a", "city.o": b"b"})
            # A member name abseil reuses across archives must survive the merge.
            _ar(lib, "libabsl_log.a", {"hash.o#2": b"c"})
        return lib

    def test_every_absl_member_lands_in_libre2_and_the_parts_stay(
        self, tmp_path: Path
    ) -> None:
        lib = self._lib(tmp_path, with_re2=True, with_absl=True)
        assert sl._merge_archives(lib.parent) == []
        assert sorted(sl._members(lib / "libre2.a") or []) == [
            "city.o",
            "hash.o",
            "hash.o",
            "re2.o",
        ]
        assert sl._members(lib / "libabsl_hash.a") == ["hash.o", "city.o"]
        assert not list(lib.glob("merged-*"))

    @pytest.mark.parametrize(
        ("with_re2", "with_absl"),
        [
            pytest.param(False, True, id="no-re2"),
            pytest.param(True, False, id="no-absl"),
        ],
    )
    def test_a_merge_with_a_side_missing_is_reported(
        self, tmp_path: Path, with_re2: bool, with_absl: bool
    ) -> None:
        lib = self._lib(tmp_path, with_re2=with_re2, with_absl=with_absl)
        assert sl._merge_archives(lib.parent) == [
            "cannot merge lib/libabsl_*.a into lib/libre2.a"
        ]

    def test_an_unreadable_part_is_reported_and_libre2_is_untouched(
        self, tmp_path: Path
    ) -> None:
        lib = self._lib(tmp_path, with_re2=True, with_absl=False)
        (lib / "libabsl_bad.a").write_bytes(b"not an archive")
        before = (lib / "libre2.a").read_bytes()
        assert sl._merge_archives(lib.parent) == [
            "ar cannot read the archives merged into lib/libre2.a"
        ]
        assert (lib / "libre2.a").read_bytes() == before


class TestMissingTools:
    def test_every_recipe_tool_and_ar_is_named_when_path_is_empty(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path))
        pins = {"zlib": {"patch": "x.patch"}, "abseil": {}}
        assert sl._missing_tools(pins, tmp_path) == ["ar", "cmake", "make", "patch"]
        assert sl._missing_tools({"zlib": {}}, tmp_path) == ["ar", "make"]

    def test_a_build_without_its_tools_stops_before_downloading(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path))
        monkeypatch.setattr(sl, "target_triple", lambda: "x86_64-unknown-linux-gnu")
        monkeypatch.setattr(
            sl, "curl_fetch", lambda *_a, **_k: pytest.fail("downloaded a source")
        )
        assert sl.build(tmp_path / "prefix", tmp_path / "work") == 1
        assert not (tmp_path / "work").exists()


class TestFetchSource:
    @pytest.fixture
    def served(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
        body: dict[str, bytes] = {}

        def fake_fetch(
            url: str, dest: Path, **_: object
        ) -> subprocess.CompletedProcess[str]:
            dest.write_bytes(body["data"])
            return subprocess.CompletedProcess([url], 0, "200", "")

        monkeypatch.setattr(sl, "curl_fetch", fake_fetch)
        return body

    @staticmethod
    def _pin(data: bytes, digest: str | None = None) -> dict[str, str]:
        return {
            "version": "1.0",
            "url": "https://example.test/x-{version}.tar.gz",
            "sha256": digest or hashlib.sha256(data).hexdigest(),
        }

    def test_a_good_archive_unpacks_to_its_top_directory(
        self, served: dict[str, bytes], tmp_path: Path
    ) -> None:
        served["data"] = _tarball({"x-1.0/configure": b"#!/bin/sh\n"})
        top = sl._fetch_source("x", self._pin(served["data"]), tmp_path)
        assert top == tmp_path / "x" / "x-1.0"
        assert (top / "configure").is_file()

    @pytest.mark.parametrize(
        ("members", "wrong_digest"),
        [
            pytest.param({"x-1.0/configure": b"a"}, True, id="digest-mismatch"),
            pytest.param(
                {"a/configure": b"a", "b/configure": b"b"}, False, id="two-tops"
            ),
        ],
    )
    def test_a_bad_archive_is_refused(
        self,
        served: dict[str, bytes],
        tmp_path: Path,
        members: dict[str, bytes],
        wrong_digest: bool,
    ) -> None:
        served["data"] = _tarball(members)
        pin = self._pin(served["data"], "0" * 64 if wrong_digest else None)
        assert sl._fetch_source("x", pin, tmp_path) is None


class TestPatchSource:
    """A pin's patch applies to its source in full, or the build stops."""

    DIFF = b"--- a/src/x.c\n+++ b/src/x.c\n@@ -1,3 +1,3 @@\n one\n-two\n+TWO\n three\n"

    @pytest.mark.parametrize(
        ("source", "digest_matches", "applied"),
        [
            pytest.param("one\ntwo\nthree\n", True, True, id="applies"),
            pytest.param("0\n0\none\ntwo\nthree\n", True, True, id="moved-lines"),
            pytest.param("one\ntwo\nfour\n", True, False, id="changed-context"),
            pytest.param("one\nTWO\nthree\n", True, False, id="already-upstream"),
            pytest.param("one\ntwo\nthree\n", False, False, id="edited-patch"),
        ],
    )
    def test_a_patch_applies_whole_or_fails(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        source: str,
        digest_matches: bool,
        applied: bool,
    ) -> None:
        (tmp_path / "x.patch").write_bytes(self.DIFF)
        monkeypatch.setattr(sl, "_PATCHES", tmp_path)
        tree = tmp_path / "x-1.0"
        (tree / "src").mkdir(parents=True)
        (tree / "src" / "x.c").write_text(source)
        digest = hashlib.sha256(self.DIFF).hexdigest() if digest_matches else "0" * 64
        pin = {"version": "1.0", "patch": "x.patch", "patch_sha256": digest}

        assert sl._patch_source("x", pin, tree) is applied
        changed = source.replace("two", "TWO") if applied else source
        assert (tree / "src" / "x.c").read_text() == changed

    @pytest.mark.parametrize("fits", [True, False])
    def test_a_build_compiles_the_patched_source_or_nothing(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fits: bool
    ) -> None:
        (tmp_path / "x.patch").write_bytes(self.DIFF)
        archive = _tarball({"x-1.0/src/x.c": b"one\ntwo\nthree\n" if fits else b"0\n"})
        compiled = tmp_path / "compiled.c"
        pin = {
            "version": "1.0",
            "url": "https://example.test/x-{version}.tar.gz",
            "sha256": hashlib.sha256(archive).hexdigest(),
            "patch": "x.patch",
            "patch_sha256": hashlib.sha256(self.DIFF).hexdigest(),
        }

        def fetch(
            url: str, dest: Path, **_: object
        ) -> subprocess.CompletedProcess[str]:
            dest.write_bytes(archive)
            return subprocess.CompletedProcess([url], 0, "200", "")

        monkeypatch.setattr(sl, "_PATCHES", tmp_path)
        monkeypatch.setattr(sl, "curl_fetch", fetch)
        monkeypatch.setattr(sl, "target_triple", lambda: "x86_64-unknown-linux-gnu")
        monkeypatch.setattr(sl, "static_libs", lambda: {"x": pin})
        step = sl._Step(("cp", "src/x.c", str(compiled)))
        monkeypatch.setattr(sl, "_recipe", lambda *_: [step])

        # The one-file source makes no archives, so a good compile stops after it.
        assert sl.build(tmp_path / "prefix", tmp_path / "work", jobs=1) == 1
        assert compiled.exists() is fits
        if fits:
            assert compiled.read_text() == "one\nTWO\nthree\n"

    def test_a_patch_that_is_not_there_is_reported(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(sl, "_PATCHES", tmp_path)
        pin = {"version": "1.0", "patch": "gone.patch", "patch_sha256": "0" * 64}
        assert sl._patch_source("x", pin, tmp_path) is False

    def test_every_pinned_patch_ships_and_matches_its_digest(self) -> None:
        pins = versions.static_libs().values()
        pinned = {p["patch"]: p["patch_sha256"] for p in pins if "patch" in p}
        shipped = {
            f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sl._PATCHES.glob("*")
        }
        assert shipped == pinned


class TestReleaseTag:
    def test_the_tag_names_the_versions_and_is_stable(self) -> None:
        tag = sl.release_tag()
        pins = versions.static_libs()
        assert tag.startswith(
            f"static-libs-rdkafka{pins['librdkafka']['version']}-"
            f"openssl{pins['openssl']['version']}-"
        )
        assert tag == sl.release_tag()
        assert not tag.startswith("v")

    @pytest.mark.parametrize(
        ("field", "value", "moves"),
        [
            pytest.param("repo", "someone/else", False, id="updater-repo"),
            pytest.param("tag_prefix", "release-", False, id="updater-prefix"),
            pytest.param("sha256", "0" * 64, True, id="source-digest"),
            pytest.param("patch_sha256", "0" * 64, True, id="patch-digest"),
        ],
    )
    def test_only_build_inputs_move_the_tag(
        self, monkeypatch: pytest.MonkeyPatch, field: str, value: str, moves: bool
    ) -> None:
        before = sl.release_tag()
        pins = versions.static_libs()
        pins["zlib"] = {**pins["zlib"], field: value}
        monkeypatch.setattr(sl, "static_libs", lambda: pins)
        assert (sl.release_tag() != before) is moves

    def test_a_changed_recipe_gets_a_new_tag(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = sl.release_tag()
        real = sl._recipe

        def one_more_flag(name: str, prefix: Path, jobs: int) -> list[sl._Step]:
            steps = real(name, prefix, jobs)
            if name == "zlib":
                steps[0] = sl._Step((*steps[0].argv, "--zlib-compat"))
            return steps

        monkeypatch.setattr(sl, "_recipe", one_more_flag)
        assert sl.release_tag() != before

    def test_a_changed_merge_gets_a_new_tag(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = sl.release_tag()
        monkeypatch.setattr(sl, "_MERGES", (("libre2.a", "libabsl_s*.a"),))
        assert sl.release_tag() != before


class TestPublish:
    @staticmethod
    def _out(tmp_path: Path, triples: tuple[str, ...]) -> Path:
        out = tmp_path / "out"
        out.mkdir()
        for triple in triples:
            for suffix in (".tar.gz", ".tar.gz.sha256", ".json"):
                (out / f"hyperi-static-libs-{triple}{suffix}").write_text("x")
        return out

    def test_an_existing_release_is_left_alone(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        seen: list[list[str]] = []

        def fake_gh(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            seen.append(args)
            return subprocess.CompletedProcess(args, 0, "", "")

        monkeypatch.setattr(sl, "gh_run", fake_gh)
        assert (
            sl.publish(self._out(tmp_path, tuple(sl._TRIPLES.values())), target="abc")
            == 0
        )
        assert [args[:2] for args in seen] == [["release", "view"]]

    @pytest.mark.parametrize(
        ("triples", "rc"),
        [
            pytest.param(tuple(sl._TRIPLES.values()), 0, id="both-arches"),
            pytest.param(("x86_64-unknown-linux-gnu",), 1, id="arm64-missing"),
        ],
    )
    def test_a_new_release_needs_every_arch_and_is_never_latest(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        triples: tuple[str, ...],
        rc: int,
    ) -> None:
        seen: list[list[str]] = []

        def fake_gh(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            seen.append(args)
            missing = args[:2] == ["release", "view"]
            return subprocess.CompletedProcess(args, 1 if missing else 0, "", "")

        monkeypatch.setattr(sl, "gh_run", fake_gh)
        assert sl.publish(self._out(tmp_path, triples), target="abc") == rc
        creates = [args for args in seen if args[:2] == ["release", "create"]]
        if rc:
            assert not creates
            return
        (create,) = creates
        assert "--latest=false" in create
        assert create[create.index("--target") + 1] == "abc"
        assert sum(a.endswith(".tar.gz") for a in create) == len(sl._TRIPLES)


class TestFetchRelease:
    """A Rust build fetches the pinned release's prefix for its own target."""

    _TRIPLE = "x86_64-unknown-linux-gnu"

    def test_the_shipped_release_pin_covers_both_arches(self) -> None:
        tag, digests = versions.static_libs_release()
        assert tag.startswith("static-libs-rdkafka")
        assert set(digests) == set(sl._TRIPLES.values())
        assert all(len(d) == 64 for d in digests.values())

    @staticmethod
    def _release(
        monkeypatch: pytest.MonkeyPatch, data: bytes, digest: str
    ) -> list[str]:
        urls: list[str] = []

        def fake_fetch(
            url: str, dest: Path, **_: object
        ) -> subprocess.CompletedProcess[str]:
            urls.append(url)
            dest.write_bytes(data)
            return subprocess.CompletedProcess([url], 0, "200", "")

        monkeypatch.setattr(sl, "curl_fetch", fake_fetch)
        monkeypatch.setattr(
            sl,
            "static_libs_release",
            lambda: ("static-libs-x", {TestFetchRelease._TRIPLE: digest}),
        )
        return urls

    @staticmethod
    def _archive(*, with_rdkafka: bool = True) -> bytes:
        members = {f"hyperi-static-libs/lib/{a}": b"!<arch>\n" for a in sl._ARCHIVES}
        if not with_rdkafka:
            del members["hyperi-static-libs/lib/librdkafka.a"]
        members["hyperi-static-libs/lib/pkgconfig/rdkafka.pc"] = b"Libs: -lrdkafka\n"
        return _tarball(members)

    def test_a_good_archive_gives_its_prefix(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        data = self._archive()
        urls = self._release(monkeypatch, data, hashlib.sha256(data).hexdigest())
        prefix = sl.fetch(self._TRIPLE, tmp_path)
        assert prefix is not None
        assert prefix.name == "hyperi-static-libs"
        assert (prefix / "lib" / "librdkafka.a").is_file()
        assert urls == [
            "https://downloads.hyperi.io/hyperi-ci/static-libs/static-libs-x/"
            f"hyperi-static-libs-{self._TRIPLE}.tar.gz"
        ]

    @pytest.mark.parametrize(
        ("spec", "base"),
        [
            pytest.param(
                {"base_url": "https://downloads.example/x/"},
                "https://downloads.example/x",
                id="configured",
            ),
            pytest.param({}, versions.GITHUB_RELEASES_BASE, id="unset-is-github"),
        ],
    )
    def test_the_base_url_comes_from_one_versions_key(
        self, monkeypatch: pytest.MonkeyPatch, spec: dict[str, str], base: str
    ) -> None:
        monkeypatch.setattr(versions, "_data", lambda: {"static_libs_release": spec})
        assert versions.static_libs_base_url() == base

    @pytest.mark.parametrize(
        ("triple", "wrong_digest", "with_rdkafka"),
        [
            pytest.param(
                "aarch64-unknown-linux-gnu", False, True, id="unpinned-triple"
            ),
            pytest.param(_TRIPLE, True, True, id="digest-mismatch"),
            pytest.param(_TRIPLE, False, False, id="incomplete-prefix"),
        ],
    )
    def test_a_bad_release_gives_no_prefix(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        triple: str,
        wrong_digest: bool,
        with_rdkafka: bool,
    ) -> None:
        data = self._archive(with_rdkafka=with_rdkafka)
        digest = "0" * 64 if wrong_digest else hashlib.sha256(data).hexdigest()
        self._release(monkeypatch, data, digest)
        assert sl.fetch(triple, tmp_path) is None

    @pytest.mark.parametrize(
        ("existing", "want"),
        [
            pytest.param(None, "/p/lib/pkgconfig", id="unset"),
            pytest.param(
                "/usr/lib/pkgconfig", "/p/lib/pkgconfig:/usr/lib/pkgconfig", id="kept"
            ),
        ],
    )
    def test_link_env_puts_the_prefix_first(
        self, monkeypatch: pytest.MonkeyPatch, existing: str | None, want: str
    ) -> None:
        if existing is None:
            monkeypatch.delenv("PKG_CONFIG_PATH", raising=False)
        else:
            monkeypatch.setenv("PKG_CONFIG_PATH", existing)
        env = sl.link_env(Path("/p"))
        assert env == {
            "PKG_CONFIG_PATH": want,
            "RDKAFKA_STATIC": "1",
            "OPENSSL_STATIC": "1",
            "OPENSSL_DIR": "/p",
        }


class TestBuild:
    def test_an_existing_prefix_is_refused(self, tmp_path: Path) -> None:
        prefix = tmp_path / "prefix"
        prefix.mkdir()
        assert sl.build(prefix, tmp_path / "work") == 1

    def test_package_writes_the_archive_and_its_digest(self, tmp_path: Path) -> None:
        prefix = _prefix(tmp_path, archives=("libz.a",), rdkafka_pc="x")
        (prefix / sl.MANIFEST).write_text('{"target": "x86_64-unknown-linux-gnu"}')
        archive = sl.package(prefix, tmp_path / "out")
        assert archive.name == "hyperi-static-libs-x86_64-unknown-linux-gnu.tar.gz"
        assert (
            tmp_path / "out" / "hyperi-static-libs-x86_64-unknown-linux-gnu.json"
        ).is_file()
        digest, name = archive.with_name(archive.name + ".sha256").read_text().split()
        assert name == archive.name
        assert digest == hashlib.sha256(archive.read_bytes()).hexdigest()
        with tarfile.open(archive) as tar:
            assert "hyperi-static-libs/lib/libz.a" in tar.getnames()


def test_mirror_without_r2_credentials_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("R2_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("R2_SECRET_ACCESS_KEY", raising=False)
    assert sl.mirror(["static-libs-x"], tmp_path) == 1
