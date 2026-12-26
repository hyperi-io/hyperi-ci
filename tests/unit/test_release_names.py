# Project:   HyperI CI
# File:      tests/unit/test_release_names.py
# Purpose:   Release names in config, titles, notes and the command
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""A name shows on its own GA only, and an unnamed release stays as it was."""

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from hyperi_ci.cli import app
from hyperi_ci.config import CIConfig, ConfigError, load_config
from hyperi_ci.release import binaries
from hyperi_ci.release_names import name_release, skipped_versions

TITLE = "grippo v0.5.10 sandline"


@pytest.mark.parametrize(
    ("product", "version", "name", "problem"),
    [
        ("DFE", "2.2.2", "Richie Benaud", None),
        ("grippo", "v0.5.10", "x" * 40, None),
        ("DFE", "2.2.2-fix.1", "Richie Benaud", None),
        ("DFE", "v2.2.2-fix.12", "Richie Benaud", None),
        ("DFE", "2.2.2-fix.0", "Richie Benaud", "takes no name"),
        ("DFE", "2.2.2-fix", "Richie Benaud", "takes no name"),
        ("DFE", "2.2.2-fix.1-rc.1", "Richie Benaud", "takes no name"),
        ("grippo", "0.5.10", "x" * 41, "41 characters"),
        ("grippo", "0.5.10", "", "is empty"),
        ("grippo", "0.5.10", " sandline", "starts or ends with a space"),
        ("grippo", "0.5.10", "sand\nline", "printable ASCII"),
        ("grippo", "0.5.10", "s\u00e4ndline", "printable ASCII"),
        ("gri\nppo", "0.5.10", "sandline", "the product"),
        ("grippo", "0.5.10-rc.1", "sandline", "takes no name"),
        ("grippo", "0.5", "sandline", "takes no name"),
        ("grippo", "0.5.010", "sandline", "takes no name"),
    ],
)
def test_the_command_renders_or_refuses(
    product: str, version: str, name: str, problem: str | None
) -> None:
    args = ["release-title", "--product", product, "--version", version, "--name", name]
    title = CliRunner().invoke(app, args)
    if problem:
        assert title.exit_code == 1
        with pytest.raises(ValueError, match=problem):
            name_release(product, version, name)
        return
    assert title.output == f"{product} {version} {name}\n"
    notes = CliRunner().invoke(app, [*args, "--notes"])
    assert notes.output == f"This is {product} {version} {name}.\n"


@pytest.mark.parametrize(
    ("names", "problem"),
    [
        ("{0.5.10: sandline, 1.0.0: 'on'}", None),
        ("{1.10: sandline}", "1.1 is not an X.Y.Z version"),
        ("{v0.5.10: sandline}", "'v0.5.10' is not an X.Y.Z version"),
        ("{0.5.10-rc.1: sandline}", "'0.5.10-rc.1' is not an X.Y.Z version"),
        ("{0.5.10-fix.1: sandline}", "'0.5.10-fix.1' is not an X.Y.Z version"),
        ("{0.5.10: on}", "0.5.10: True is not text"),
        ("{0.5.10: 2026-01-01}", "0.5.10: datetime.date.* is not text"),
        ("{0.5.10: }", "0.5.10: None is not text"),
        ("[sandline]", "is not a mapping -- write a mapping, or delete it"),
    ],
)
def test_config_loads_or_names_the_bad_entry(
    tmp_path: Path, names: str, problem: str | None
) -> None:
    (tmp_path / ".hyperi-ci.yaml").write_text(
        f"release:\n  names: {names}\n", encoding="utf-8"
    )
    if problem:
        with pytest.raises(ConfigError, match=problem):
            load_config(reload=True, project_dir=tmp_path)
        return
    config = load_config(reload=True, project_dir=tmp_path)
    assert config.setting("release.names") == {"0.5.10": "sandline", "1.0.0": "on"}


@pytest.mark.parametrize(
    ("tags", "version", "skipped"),
    [
        (["v0.5.9"], "0.5.10", []),
        (["v0.5.9"], "0.6.0", ["0.5.10", "0.5.11"]),
        (["v0.5.9", "v0.6.0"], "0.6.0", ["0.5.10", "0.5.11"]),
        (["v0.5.9", "v0.5.10-rc.1", "v9-old"], "0.6.0", ["0.5.10", "0.5.11"]),
        (["v0.5.10", "v0.5.11"], "0.6.0", []),
        ([], "0.6.0", []),
        (["v0.5.9"], "0.6.0+fork.1", []),
    ],
    ids=["ships", "jumped", "tag-made", "odd-tags", "already-out", "first", "fork"],
)
def test_only_a_version_jumped_over_is_skipped(
    tags: list[str], version: str, skipped: list[str]
) -> None:
    names = {"0.5.11": "b", "0.5.10": "a", "0.7.0": "planned"}
    assert skipped_versions(names, tags, version) == skipped


class FakeGh:
    """Records gh calls and answers for a release with a given title."""

    def __init__(self, *, exists: bool = False, title: str = TITLE) -> None:
        self.exists = exists
        self.title = title
        self.calls: list[list[str]] = []
        self.notes = ""

    def __call__(self, cmd: list[str], **_kw: object) -> subprocess.CompletedProcess:
        self.calls.append(cmd)
        if "--notes-file" in cmd:
            notes = Path(cmd[cmd.index("--notes-file") + 1])
            self.notes = notes.read_text(encoding="utf-8")
        if self.exists and cmd[2] == "create":
            return subprocess.CompletedProcess(cmd, 1, "", "release already exists")
        shown = f"{self.title}\n" if cmd[2] == "view" else ""
        return subprocess.CompletedProcess(cmd, 0, shown, "")

    def verbs(self) -> list[str]:
        """Return the ``gh release`` verbs run, in order."""
        return [cmd[2] for cmd in self.calls]


class TestTheRelease:
    """What reaches ``gh`` for a named, unnamed or prerelease version."""

    NAMES = {"0.5.10": "sandline"}

    def _release(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        gh: FakeGh,
        version: str,
        *,
        channel: str = "release",
    ) -> list[str]:
        warnings: list[str] = []
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("GITHUB_REPOSITORY", "hyperi-io/grippo")
        monkeypatch.setattr(binaries, "run_cmd", gh)
        monkeypatch.setattr(binaries, "warn", warnings.append)
        monkeypatch.setattr(binaries, "resolve_release_version", lambda: version)
        monkeypatch.setattr(binaries, "_release_targets_head", lambda _tag: True)
        monkeypatch.setattr(binaries, "existing_version_tags", lambda: ["v0.5.9"])
        config = CIConfig(_raw={"release": {"names": self.NAMES, "channel": channel}})
        assert binaries.create_github_release(config) == 0
        return warnings

    def test_a_named_ga_carries_the_name(self, monkeypatch, tmp_path) -> None:
        gh = FakeGh()
        assert self._release(monkeypatch, tmp_path, gh, "0.5.10") == []
        assert gh.calls[0][:6] == [
            *["gh", "release", "create", "v0.5.10"],
            *["--title", TITLE],
        ]
        assert gh.notes.startswith(f"This is {TITLE}.\n")
        assert gh.verbs() == ["create", "view"]

    @pytest.mark.parametrize(
        ("version", "channel"),
        [("0.5.9", "release"), ("0.5.10-rc.1", "release"), ("0.5.10", "beta")],
    )
    def test_any_other_release_is_unchanged(
        self, monkeypatch, tmp_path, version: str, channel: str
    ) -> None:
        gh = FakeGh()
        self._release(monkeypatch, tmp_path, gh, version, channel=channel)
        assert len(gh.calls) == 1
        prerelease = [] if version == "0.5.9" else ["--prerelease"]
        assert gh.calls[0] == [
            *["gh", "release", "create", f"v{version}"],
            *["--title", f"v{version}", "--generate-notes", *prerelease],
        ]

    @pytest.mark.parametrize("exists", [False, True])
    def test_a_lost_name_is_put_back(self, monkeypatch, tmp_path, exists: bool) -> None:
        gh = FakeGh(exists=exists, title="v0.5.10")
        self._release(monkeypatch, tmp_path, gh, "0.5.10")
        assert gh.verbs() == ["create", "view", "edit"]
        assert gh.calls[-1][-2:] == ["--title", TITLE]

    def test_a_skipped_name_warns(self, monkeypatch, tmp_path) -> None:
        warnings = self._release(monkeypatch, tmp_path, FakeGh(), "0.6.0")
        assert len(warnings) == 1
        assert "0.5.10 (sandline)" in warnings[0]

    def test_a_failed_title_edit_warns_and_still_ships(
        self, monkeypatch, tmp_path
    ) -> None:
        class NoEdit(FakeGh):
            def __call__(self, cmd, **kw):
                done = super().__call__(cmd, **kw)
                if cmd[2] != "edit":
                    return done
                return subprocess.CompletedProcess(cmd, 1, "", "HTTP 403")

        gh = NoEdit(title="v0.5.10")
        warnings = self._release(monkeypatch, tmp_path, gh, "0.5.10")
        assert len(warnings) == 1
        assert "HTTP 403" in warnings[0]
