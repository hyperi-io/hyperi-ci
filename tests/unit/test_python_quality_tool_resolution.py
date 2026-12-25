# Project:   HyperI CI
# File:      tests/unit/test_python_quality_tool_resolution.py
# Purpose:   Tests for pinned-vs-PATH quality tool resolution
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""A quality tool found on PATH must never silently beat a pinned spec.

`hyperi-ci check` ran a system vulture 2.14 instead of the pinned 2.16, and
2.14 flagged a finding 2.16 does not -- a local pass/fail that disagreed with
CI, with nothing in the output naming the mismatch.
"""

import shutil
import subprocess

import pytest

from hyperi_ci.languages import quality_common
from hyperi_ci.languages.quality_common import resolve_tool_cmd, uvx_from
from hyperi_ci.versions import runtime_version

# conftest swaps the module attribute out, so the real one is held here.
_GIL_PYTHON = quality_common.gil_python.__wrapped__


class TestGilPython:
    """A bare 3.14 request took a free-threaded 3.14t that semgrep can't install on."""

    @pytest.mark.parametrize(
        ("request_", "uv", "exits", "expected", "calls"),
        [
            pytest.param("3.14", True, [0], "3.14+gil", 1, id="gil-installed"),
            pytest.param(
                "3.14", True, [1, 0, 0], "3.14+gil", 3, id="gil-installed-now"
            ),
            pytest.param("3.14", True, [1, 1, 1], "3.14", 3, id="install-fails"),
            pytest.param("3.14", True, [1, 0, 1], "3.14", 3, id="install-gives-no-gil"),
            pytest.param("3.14t", True, [], "3.14t", 0, id="explicit-variant-kept"),
            pytest.param(
                "/usr/bin/python3", True, [], "/usr/bin/python3", 0, id="path"
            ),
            pytest.param("3.14", False, [], "3.14", 0, id="no-uv"),
        ],
    )
    def test_request(
        self,
        monkeypatch: pytest.MonkeyPatch,
        request_: str,
        uv: bool,
        exits: list[int],
        expected: str,
        calls: int,
    ) -> None:
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/uv" if uv else None)
        ran: list[list[str]] = []

        def fake_run(cmd: list[str], **_k: object) -> subprocess.CompletedProcess:
            ran.append(cmd)
            return subprocess.CompletedProcess(cmd, exits[len(ran) - 1])

        monkeypatch.setattr(quality_common, "run_cmd", fake_run)
        monkeypatch.setattr(quality_common, "warn", lambda _msg: None)

        assert _GIL_PYTHON(request_) == expected
        assert len(ran) == calls
        if calls == 3:
            assert ran[1][:3] == ["uv", "python", "install"]

    def test_uvx_takes_the_gil_request(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(quality_common, "gil_python", lambda v: f"{v}+gil")
        prefix = uvx_from("semgrep==1.2.3", "3.14")
        assert prefix[prefix.index("--python") + 1] == "3.14+gil"


class TestUvxHoldsBackToolDependencies:
    """uvx resolves a pinned tool's dependencies to the newest upload."""

    @pytest.mark.parametrize(
        ("spec", "python", "exempt"),
        [
            ("pip-audit==2.10.0", "3.14", "pip-audit=P0D"),
            ("reuse==6.2.0", None, "reuse=P0D"),
            ("semgrep[extra]==1.2.3", "3.14", "semgrep=P0D"),
            ("bare", None, "bare=P0D"),
        ],
    )
    def test_the_cooldown_spares_only_the_tool(
        self, spec: str, python: str | None, exempt: str
    ) -> None:
        prefix = uvx_from(spec, python)
        assert prefix[0] == "uvx"
        assert ("--python" in prefix) is (python is not None)
        assert prefix[prefix.index("--exclude-newer") + 1] == "P7D"
        assert prefix[prefix.index("--exclude-newer-package") + 1] == exempt
        assert prefix[-2:] == ["--from", spec]


class TestPinnedSpecBeatsPath:
    """A pin is a version CI validated; a same-named PATH tool is not."""

    def test_pinned_spec_runs_through_uvx_even_when_the_tool_is_on_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
        resolved = resolve_tool_cmd(
            ["vulture", "src/"], via="uvx", spec="vulture==2.16"
        )
        assert resolved == [
            "uvx",
            "--python",
            runtime_version("python"),
            "--exclude-newer",
            "P7D",
            "--exclude-newer-package",
            "vulture=P0D",
            "--from",
            "vulture==2.16",
            "vulture",
            "src/",
        ]

    def test_pinned_spec_runs_through_uv_with_even_when_the_tool_is_on_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
        resolved = resolve_tool_cmd(["ty", "check"], via="uv-with", spec="ty==0.1.0")
        prefix = ["uv", "run", "--all-extras", "--with", "ty==0.1.0", "--"]
        assert resolved == [*prefix, "ty", "check"]

    def test_unpinned_spec_on_path_is_unchanged(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An unpinned tool on PATH is taken as it is."""
        monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
        resolved = resolve_tool_cmd(["ruff", "check", "."], via="uv")
        assert resolved == ["ruff", "check", "."]

    def test_path_is_returned_as_given(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``path`` never rewrites the command, even with uv present and a pin."""
        monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
        resolved = resolve_tool_cmd(
            ["vulture", "src/"], via="path", spec="vulture==2.16"
        )
        assert resolved == ["vulture", "src/"]

    def test_pinned_spec_falls_back_to_path_when_uv_is_absent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def which(name: str) -> str | None:
            return None if name == "uv" else f"/usr/bin/{name}"

        monkeypatch.setattr(shutil, "which", which)
        said: list[str] = []
        monkeypatch.setattr(quality_common, "warn", said.append)
        monkeypatch.setattr(quality_common, "installed_version", lambda _binary: None)

        resolved = resolve_tool_cmd(
            ["vulture", "src/"], via="uvx", spec="vulture==2.16"
        )

        assert resolved == ["vulture", "src/"]
        assert len(said) == 1
        assert "vulture==2.16" in said[0]
        assert "uv is not on PATH" in said[0]
