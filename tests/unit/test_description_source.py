# Project:   HyperI CI
# File:      tests/unit/test_description_source.py
# Purpose:   One description, resolved from the manifest that owns the artefact
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED

"""The description comes from the manifest, and a workspace has an answer too.

`org.opencontainers.image.description` shipped empty in every image because
nothing resolved one. The gap that made a workspace hard: `[package]` lives in
each member and members legitimately differ, so there is no repo-level string
unless `[workspace.package]` carries one.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from hyperi_ci.config import CIConfig, load_config
from hyperi_ci.description_source import (
    Hero,
    HeroConfigError,
    declared_hero,
    github_description,
    hero_drift,
    manifest_description,
    readme_hero,
    repo_slug,
    resolve_description,
)


def _python(root: Path, body: str) -> Path:
    (root / "pyproject.toml").write_text(body, encoding="utf-8")
    return root


def _rust(root: Path, body: str) -> Path:
    (root / "Cargo.toml").write_text(body, encoding="utf-8")
    (root / "src").mkdir(exist_ok=True)
    (root / "src" / "lib.rs").write_text("", encoding="utf-8")
    return root


class TestManifestReading:
    def test_pep_621(self, tmp_path: Path) -> None:
        _python(tmp_path, '[project]\nname = "t"\ndescription = "Does a thing"\n')
        assert manifest_description(tmp_path) == ("Does a thing", "pyproject.toml")

    def test_poetry(self, tmp_path: Path) -> None:
        _python(tmp_path, '[tool.poetry]\nname = "t"\ndescription = "Poetry thing"\n')
        assert manifest_description(tmp_path) == ("Poetry thing", "pyproject.toml")

    def test_rust_package(self, tmp_path: Path) -> None:
        _rust(tmp_path, '[package]\nname = "t"\ndescription = "A crate"\n')
        assert manifest_description(tmp_path) == ("A crate", "Cargo.toml")

    def test_node(self, tmp_path: Path) -> None:
        (tmp_path / "package.json").write_text(
            json.dumps({"name": "t", "description": "A package"}), encoding="utf-8"
        )
        (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
        assert manifest_description(tmp_path) == ("A package", "package.json")

    def test_absent_field(self, tmp_path: Path) -> None:
        _python(tmp_path, '[project]\nname = "t"\n')
        assert manifest_description(tmp_path) is None

    def test_go_has_no_field(self, tmp_path: Path) -> None:
        """go.mod carries no description; pkg.go.dev renders the doc comment."""
        (tmp_path / "go.mod").write_text("module example.com/t\n", encoding="utf-8")
        assert manifest_description(tmp_path) is None

    def test_a_multiline_description_collapses(self, tmp_path: Path) -> None:
        """An OCI label is a single line."""
        _python(
            tmp_path,
            '[project]\nname = "t"\ndescription = """Does a thing\nover two lines"""\n',
        )
        found = manifest_description(tmp_path)
        assert found is not None
        assert found[0] == "Does a thing over two lines"


class TestCargoWorkspace:
    """A workspace has no [package] of its own -- [workspace.package] answers."""

    @pytest.mark.parametrize(
        ("body", "expected"),
        [
            pytest.param(
                '[workspace]\nmembers = ["crates/a"]\n\n'
                '[workspace.package]\ndescription = "The repo-level text"\n',
                ("The repo-level text", "Cargo.toml"),
                id="virtual-manifest-uses-workspace-package",
            ),
            pytest.param(
                # Forced inheritance would flatten distinct crates on crates.io.
                '[workspace.package]\ndescription = "Repo level"\n\n'
                '[package]\nname = "t"\ndescription = "Member specific"\n',
                ("Member specific", "Cargo.toml"),
                id="a-member-keeps-its-own",
            ),
            pytest.param(
                # `description.workspace = true` parses as a table, not a string.
                '[workspace.package]\ndescription = "Shared text"\n\n'
                '[package]\nname = "t"\ndescription.workspace = true\n',
                ("Shared text", "Cargo.toml"),
                id="an-inheriting-member-resolves-to-the-workspace",
            ),
            pytest.param(
                # Reported, not silently blank.
                '[workspace]\nmembers = ["crates/a"]\n\n'
                '[workspace.package]\nversion = "1.0.0"\n',
                None,
                id="a-workspace-with-no-description-has-none",
            ),
        ],
    )
    def test_the_workspace_description(
        self, tmp_path: Path, body: str, expected: tuple[str, str] | None
    ) -> None:
        _rust(tmp_path, body)
        assert manifest_description(tmp_path) == expected


class TestResolutionOrder:
    def test_config_beats_the_manifest(self, tmp_path: Path) -> None:
        _python(tmp_path, '[project]\nname = "t"\ndescription = "From manifest"\n')
        config = CIConfig(_raw={"description": "From config"})
        assert resolve_description(config, root=tmp_path, allow_github=False) == (
            "From config",
            ".hyperi-ci.yaml",
        )

    def test_an_empty_config_value_does_not_win(self, tmp_path: Path) -> None:
        """The default is empty, so it must not shadow a real manifest field."""
        _python(tmp_path, '[project]\nname = "t"\ndescription = "From manifest"\n')
        config = CIConfig(_raw={"description": ""})
        assert resolve_description(config, root=tmp_path, allow_github=False) == (
            "From manifest",
            "pyproject.toml",
        )

    def test_falls_to_github(self, tmp_path: Path) -> None:
        with patch(
            "hyperi_ci.description_source.github_description",
            return_value="From GitHub",
        ):
            assert resolve_description(
                CIConfig(_raw={}), root=tmp_path, repo="o/r"
            ) == ("From GitHub", "GitHub")

    def test_unresolved_returns_none(self, tmp_path: Path) -> None:
        assert (
            resolve_description(CIConfig(_raw={}), root=tmp_path, allow_github=False)
            is None
        )

    def test_github_is_skippable(self, tmp_path: Path) -> None:
        """A local run must not shell out to gh just to read a label."""
        with patch("hyperi_ci.description_source.run_cmd") as spawned:
            resolve_description(CIConfig(_raw={}), root=tmp_path, allow_github=False)
        spawned.assert_not_called()


_HERO = {"headline": "Fast CI for Rust.", "subline": "One CLI, local and in CI."}
_LINE = "Fast CI for Rust. One CLI, local and in CI."


class TestDeclaredHero:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (_HERO, Hero("Fast CI for Rust.", "One CLI, local and in CI.")),
            ({"headline": "  Fast CI\n for Rust. "}, Hero("Fast CI for Rust.")),
            (
                {"headline": "Fast CI for Rust.", "subline": ""},
                Hero("Fast CI for Rust."),
            ),
            ("Fast CI for Rust.", Hero("Fast CI for Rust.")),
            ("", None),
            (None, None),
        ],
        ids=["mapping", "collapses", "empty-subline", "string", "empty", "null"],
    )
    def test_shapes_it_takes(self, value: object, expected: Hero | None) -> None:
        assert declared_hero(CIConfig(_raw={"description": value})) == expected

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ({"subline": "No headline."}, "no headline"),
            ({"headline": "  "}, "no headline"),
            ({"headline": "H.", "tagline": "x"}, "not tagline"),
            (["H."], "not list"),
            (42, "not int"),
        ],
        ids=["no-headline", "blank-headline", "unknown-key", "list", "int"],
    )
    def test_a_bad_shape_fails_loudly(self, value: object, message: str) -> None:
        with pytest.raises(HeroConfigError, match=message):
            declared_hero(CIConfig(_raw={"description": value}))

    def test_one_line_destinations_take_the_joined_form(self, tmp_path: Path) -> None:
        _python(tmp_path, '[project]\nname = "t"\ndescription = "From manifest"\n')
        config = CIConfig(_raw={"description": _HERO})
        assert resolve_description(config, root=tmp_path, allow_github=False) == (
            _LINE,
            ".hyperi-ci.yaml",
        )

    def test_load_config_keeps_the_mapping(self, tmp_path: Path) -> None:
        (tmp_path / ".hyperi-ci.yaml").write_text(
            "description:\n  headline: Fast CI for Rust.\n"
            "  subline: One CLI, local and in CI.\n",
            encoding="utf-8",
        )
        config = load_config(reload=True, project_dir=tmp_path)
        assert declared_hero(config) == Hero(
            "Fast CI for Rust.", "One CLI, local and in CI."
        )


def _readme(root: Path, body: str) -> None:
    (root / "README.md").write_text(body, encoding="utf-8")


class TestReadmeHero:
    @pytest.mark.parametrize(
        "body",
        [
            f"# t\n\n{_LINE}\n",
            "# t\n\n[![CI](x)](y)\n\n**Fast CI for Rust.**\n\nOne CLI, local and in CI.\n",
            "<p>logo</p>\n\n# t\n\nFast CI for Rust.\nOne CLI, local and in CI.\n",
        ],
        ids=["one-line", "badges-bold-two-paragraphs", "branding-above-title"],
    )
    def test_reads_the_hero_under_the_title(self, tmp_path: Path, body: str) -> None:
        _readme(tmp_path, body)
        assert _LINE in (readme_hero(tmp_path) or "")

    @pytest.mark.parametrize(
        ("body", "expected"),
        [
            ("no title here\n", None),
            ("# t\n\n## Install\n\nFast CI for Rust.\n", None),
            ("# t\n\nOne.\n\nTwo.\n\nThree.\n", "One. Two."),
        ],
        ids=["no-title", "heading-first", "stops-at-two-paragraphs"],
    )
    def test_edges(self, tmp_path: Path, body: str, expected: str | None) -> None:
        _readme(tmp_path, body)
        assert readme_hero(tmp_path) == expected

    def test_no_readme(self, tmp_path: Path) -> None:
        assert readme_hero(tmp_path) is None


class TestHeroDrift:
    def _project(self, root: Path, manifest: str, readme: str | None) -> None:
        _python(root, f'[project]\nname = "t"\ndescription = "{manifest}"\n')
        if readme is not None:
            _readme(root, readme)

    def test_every_surface_agrees(self, tmp_path: Path) -> None:
        self._project(tmp_path, _LINE, f"# t\n\n{_LINE}\n")
        hero = Hero(**_HERO)
        assert hero_drift(hero, root=tmp_path, about=_LINE) == []

    def test_names_each_surface_that_differs(self, tmp_path: Path) -> None:
        self._project(tmp_path, "Old words.", "# t\n\nOld words.\n")
        drift = hero_drift(Hero(**_HERO), root=tmp_path, about="Old About.")
        assert drift == [
            ("pyproject.toml", "Old words."),
            ("README.md", "Old words."),
            ("GitHub About", "Old About."),
        ]

    def test_a_missing_surface_is_not_drift(self, tmp_path: Path) -> None:
        # Go has no manifest field, a repo may have no README, and an unreadable
        # About can't be compared.
        (tmp_path / "go.mod").write_text("module x\n", encoding="utf-8")
        assert hero_drift(Hero(**_HERO), root=tmp_path, about=None) == []

    def test_a_readme_without_the_hero_is_drift(self, tmp_path: Path) -> None:
        self._project(tmp_path, _LINE, "# t\n\n## Install\n")
        drift = hero_drift(Hero(**_HERO), root=tmp_path, about=_LINE)
        assert drift == [("README.md", None)]


class TestRepoSlug:
    """GITHUB_REPOSITORY only exists in Actions, so local runs read the remote."""

    @pytest.fixture(autouse=True)
    def no_ci_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)

    def test_env_wins(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_REPOSITORY", "o/from-env")
        with patch("hyperi_ci.description_source.run_cmd") as spawned:
            assert repo_slug() == "o/from-env"
        spawned.assert_not_called()

    @pytest.mark.parametrize(
        "url",
        [
            "git@github.com:hyperi-io/hyperi-ci.git",
            "https://github.com/hyperi-io/hyperi-ci.git",
            "https://github.com/hyperi-io/hyperi-ci",
            "ssh://git@github.com/hyperi-io/hyperi-ci.git",
        ],
    )
    def test_parses_remote_forms(self, url: str) -> None:
        result = MagicMock(returncode=0, stdout=f"{url}\n")
        with patch("hyperi_ci.description_source.run_cmd", return_value=result):
            assert repo_slug() == "hyperi-io/hyperi-ci"

    def test_a_non_github_remote_is_none(self) -> None:
        """Codeberg is on the roadmap; do not guess a slug for it."""
        result = MagicMock(returncode=0, stdout="git@codeberg.org:o/r.git\n")
        with patch("hyperi_ci.description_source.run_cmd", return_value=result):
            assert repo_slug() is None

    def test_no_remote_is_none(self) -> None:
        result = MagicMock(returncode=128, stdout="")
        with patch("hyperi_ci.description_source.run_cmd", return_value=result):
            assert repo_slug() is None

    def test_git_not_installed_is_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """An image bake loads the config, and a slim base has no git."""
        monkeypatch.setenv("PATH", "/nonexistent")
        assert repo_slug() is None


class TestGithubDescription:
    def test_reads_the_repo_blurb(self) -> None:
        result = MagicMock(returncode=0, stdout="What the repo does\n")
        with patch("hyperi_ci.description_source.run_cmd", return_value=result):
            assert github_description("o/r") == "What the repo does"

    def test_an_empty_blurb_is_none(self) -> None:
        result = MagicMock(returncode=0, stdout="\n")
        with patch("hyperi_ci.description_source.run_cmd", return_value=result):
            assert github_description("o/r") is None

    def test_a_failed_lookup_is_none(self) -> None:
        result = MagicMock(returncode=1, stdout="")
        with patch("hyperi_ci.description_source.run_cmd", return_value=result):
            assert github_description("o/r") is None

    def test_no_repo_known(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
        with patch("hyperi_ci.description_source.repo_slug", return_value=None):
            with patch("hyperi_ci.description_source.run_cmd") as spawned:
                assert github_description() is None
        spawned.assert_not_called()


class TestDescribeCheck:
    @pytest.mark.parametrize(
        ("manifest", "about", "exit_code"),
        [
            (_LINE, _LINE, 0),
            ("Old words.", _LINE, 1),
            (_LINE, "Old About.", 1),
            (_LINE, None, 0),
        ],
        ids=["all-agree", "manifest-drift", "about-drift", "about-unreadable"],
    )
    def test_hero_drift_fails_the_check(
        self,
        tmp_path: Path,
        manifest: str,
        about: str | None,
        exit_code: int,
    ) -> None:
        from typer.testing import CliRunner

        from hyperi_ci.cli import app

        _python(tmp_path, f'[project]\nname = "t"\ndescription = "{manifest}"\n')
        _readme(tmp_path, f"# t\n\n{_LINE}\n")
        (tmp_path / ".hyperi-ci.yaml").write_text(
            f"description:\n  headline: {_HERO['headline']}\n"
            f"  subline: {_HERO['subline']}\n",
            encoding="utf-8",
        )
        with patch(
            "hyperi_ci.description_source.github_description", return_value=about
        ):
            result = CliRunner().invoke(
                app, ["describe", "--check", "-C", str(tmp_path)]
            )
        assert result.exit_code == exit_code, result.output

    def test_a_bad_shape_exits_1(self, tmp_path: Path) -> None:
        from typer.testing import CliRunner

        from hyperi_ci.cli import app

        (tmp_path / ".hyperi-ci.yaml").write_text(
            "description:\n  subline: No headline.\n", encoding="utf-8"
        )
        result = CliRunner().invoke(app, ["describe", "-C", str(tmp_path)])
        assert result.exit_code == 1
