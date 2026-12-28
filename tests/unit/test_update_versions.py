# Project:   HyperI CI
# File:      tests/unit/test_update_versions.py
# Purpose:   Tests for the version SSOT sync script
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for scripts/update-versions.py version-pin regexes."""

import importlib.util
import io
import json
import re
from pathlib import Path

import pytest
import yaml

from hyperi_ci.channel import COOLDOWN_DAYS

_SPEC = importlib.util.spec_from_file_location(
    "update_versions",
    Path(__file__).resolve().parents[2] / "scripts" / "update-versions.py",
)
assert _SPEC is not None and _SPEC.loader is not None  # always resolves for a real file
update_versions = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(update_versions)


class TestSemanticReleaseInstall:
    """The release tagger installs exactly the tree the committed lock holds.

    `semantic-release@25` once floated on its major, so an upstream 25.x
    reached every repo's release tagging with no cooldown. The direct pins are
    `tools:` entries, and `npm ci` installs the whole tree from the lock.
    """

    ROOT = Path(__file__).resolve().parents[2]
    ACTION_DIR = ROOT / ".github" / "actions" / "setup-semantic-release"

    def _lock(self) -> dict:
        return json.loads((self.ACTION_DIR / "package-lock.json").read_text("utf-8"))

    def test_the_action_installs_from_the_lock(self) -> None:
        action = yaml.safe_load((self.ACTION_DIR / "action.yml").read_text("utf-8"))
        runs = " ".join(s.get("run", "") for s in action["runs"]["steps"])
        assert "npm ci --ignore-scripts" in runs
        assert "npm install" not in runs

    def test_the_committed_manifest_is_the_rendered_one(self) -> None:
        from hyperi_ci.release import semantic_release

        committed = json.loads((self.ACTION_DIR / "package.json").read_text("utf-8"))
        assert committed == semantic_release.manifest(), (
            "run `uv run scripts/relock-node-tools.py`"
        )

    def test_the_lock_root_matches_the_manifest(self) -> None:
        from hyperi_ci.release import semantic_release

        root = self._lock()["packages"][""]
        assert root["name"] == semantic_release.MANIFEST_NAME
        assert root["dependencies"] == semantic_release.manifest()["dependencies"]

    def test_each_pin_names_this_lock(self) -> None:
        from hyperi_ci.release import semantic_release

        tools = update_versions._load_versions()["tools"]
        for name in semantic_release.TOOLS:
            assert self.ROOT / tools[name]["lockfile"] == self.ACTION_DIR / (
                "package-lock.json"
            ), name

    def test_the_37_git_plugin_is_not_installed(self) -> None:
        # Nothing depends on it and no honoured config loads it (issue #37).
        assert "node_modules/@semantic-release/git" not in self._lock()["packages"]


class TestMajorHold:
    """`major:` keeps a held tool off a major a known incompatibility rules out."""

    def test_a_held_tool_never_resolves_past_its_major(self) -> None:
        spec = {"version": "9.3.1", "major": 9, "npm": "preset"}
        releases = [_rel("9.3.1", 90), _rel("9.4.0", 30), _rel("10.4.0", 30)]
        assert update_versions._tool_releases(spec, releases) == [
            releases[0],
            releases[1],
        ]

    def test_without_a_hold_every_major_is_eligible(self) -> None:
        releases = [_rel("9.3.1", 90), _rel("10.4.0", 30)]
        assert update_versions._tool_releases({"version": "9.3.1"}, releases) == (
            releases
        )


from datetime import UTC, date, datetime  # noqa: E402


def _rel(
    tag: str, days_ago: int, *, prerelease: bool = False, draft: bool = False
) -> dict:
    from datetime import timedelta

    ts = (datetime(2026, 5, 28, tzinfo=UTC) - timedelta(days=days_ago)).isoformat()
    return {
        "tag_name": tag,
        "published_at": ts,
        "prerelease": prerelease,
        "draft": draft,
    }


class TestCooldownSelection:
    """Pick the newest release that has aged past the cooldown."""

    NOW = datetime(2026, 5, 28, tzinfo=UTC)

    def test_skips_releases_younger_than_cooldown(self) -> None:
        # newest is 2 days old (too fresh) → fall back to the 10-day-old one
        releases = [_rel("v8.1.0", 2), _rel("v8.0.0", 10), _rel("v7.0.0", 60)]
        sel = update_versions._select_pinned_release(releases, self.NOW, 7)
        assert sel["tag_name"] == "v8.0.0"

    def test_returns_newest_when_all_aged(self) -> None:
        releases = [_rel("v8.1.0", 8), _rel("v8.0.0", 30)]
        sel = update_versions._select_pinned_release(releases, self.NOW, 7)
        assert sel["tag_name"] == "v8.1.0"

    def test_skips_prerelease_and_draft(self) -> None:
        releases = [
            _rel("v9.0.0-rc1", 20, prerelease=True),
            _rel("v8.9.9", 20, draft=True),
            _rel("v8.0.0", 20),
        ]
        sel = update_versions._select_pinned_release(releases, self.NOW, 7)
        assert sel["tag_name"] == "v8.0.0"

    def test_none_when_all_too_fresh(self) -> None:
        releases = [_rel("v8.1.0", 1), _rel("v8.0.0", 3)]
        assert update_versions._select_pinned_release(releases, self.NOW, 7) is None

    def test_none_when_empty(self) -> None:
        assert update_versions._select_pinned_release([], self.NOW, 7) is None

    def test_default_applies_the_seven_day_soak(self) -> None:
        # Callers that pass nothing must still get the cooldown, or waiving it
        # becomes the accidental default.
        releases = [_rel("v8.1.0", 2), _rel("v8.0.0", 10)]
        sel = update_versions._select_pinned_release(releases, self.NOW)
        assert sel["tag_name"] == "v8.0.0"


class TestNowWaivesTheSoak:
    """`--now` means as-of-now; the soak stays the default."""

    NOW = datetime(2026, 5, 28, tzinfo=UTC)

    def test_override_takes_a_release_published_today(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        releases = [_rel("v9.0.0", 0), _rel("v8.0.0", 30)]
        assert update_versions._select_pinned_release(releases, self.NOW) is not None
        monkeypatch.setattr(update_versions, "_COOLDOWN_OVERRIDE", 0)
        sel = update_versions._select_pinned_release(releases, self.NOW)
        assert sel["tag_name"] == "v9.0.0"

    def test_without_the_override_that_release_is_held(self) -> None:
        releases = [_rel("v9.0.0", 0), _rel("v8.0.0", 30)]
        sel = update_versions._select_pinned_release(releases, self.NOW)
        assert sel["tag_name"] == "v8.0.0", "a same-day release must not be taken"

    def test_an_explicit_argument_still_wins(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The override must not silently outrank a caller that asked for a
        # specific window.
        monkeypatch.setattr(update_versions, "_COOLDOWN_OVERRIDE", 0)
        releases = [_rel("v9.0.0", 1), _rel("v8.0.0", 30)]
        sel = update_versions._select_pinned_release(releases, self.NOW, 7)
        assert sel["tag_name"] == "v8.0.0"

    def test_the_tag_walk_honours_the_override_too(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # `release_source: tags` reads the window through _cooldown() directly.
        assert update_versions._cooldown() == COOLDOWN_DAYS
        monkeypatch.setattr(update_versions, "_COOLDOWN_OVERRIDE", 0)
        assert update_versions._cooldown() == 0

    def test_missing_timestamp_skipped(self) -> None:
        # timestamp-required rule: no published_at -> not eligible
        bad = {
            "tag_name": "v9",
            "published_at": None,
            "prerelease": False,
            "draft": False,
        }
        releases = [bad, _rel("v8.0.0", 20)]
        sel = update_versions._select_pinned_release(releases, self.NOW, 7)
        assert sel["tag_name"] == "v8.0.0"

    def test_highest_semver_not_newest_published(self) -> None:
        # The download-artifact bug: an old backport republished most recently
        # must NOT outrank the real latest. Order is newest-published first.
        releases = [_rel("v3.1.0-node20", 20), _rel("v8.0.1", 60), _rel("v8.0.0", 90)]
        sel = update_versions._select_pinned_release(releases, self.NOW, 7)
        assert sel["tag_name"] == "v8.0.1"

    def test_skips_non_semver_tags(self) -> None:
        releases = [_rel("v3.1.0-node20", 30), _rel("nightly", 30)]
        assert update_versions._select_pinned_release(releases, self.NOW, 7) is None


class TestEveryThirdPartyActionIsShaPinned:
    """A bare tag can be force-moved; a SHA cannot.

    Renovate pins and bumps `uses:` refs, but only after the fact, on its own
    schedule. This fails the PR that adds an unpinned ref instead.

    Same-org refs are exempt: they float `@main` by design (docs/dependencies/
    workflow-pinning.md). Scope is every file the rewriter walks.
    """

    def _offenders(self, text: str) -> list[str]:
        """Third-party `uses:` refs in ``text`` whose rev is not a 40-hex SHA."""
        found = []
        for ref in re.findall(r"^\s*(?:-\s*)?uses:\s*(\S+)", text, re.MULTILINE):
            if ref.startswith(("./", "hyperi-io/")):
                continue
            _, _, rev = ref.partition("@")
            if not re.fullmatch(r"[0-9a-f]{40}", rev):
                found.append(ref)
        return found

    def test_catches_a_bare_tag(self) -> None:
        """The shape that slipped through: an action in neither map."""
        bad = "    steps:\n      - uses: actions/create-github-app-token@v3\n"
        assert self._offenders(bad) == ["actions/create-github-app-token@v3"]

    def test_allows_a_sha_and_exempts_same_org(self) -> None:
        ok = (
            "      - uses: actions/checkout@" + "3" * 40 + " # v7.0.1\n"
            "      - uses: hyperi-io/hyperi-ci/.github/actions/predict-version@main\n"
            "      - uses: ./.github/actions/setup-runtime\n"
        )
        assert self._offenders(ok) == []

    def test_the_real_pipeline_has_none(self) -> None:
        offenders = []
        for path in update_versions._find_workflow_files():
            offenders += [
                f"{path.name}: {ref}"
                for ref in self._offenders(path.read_text(encoding="utf-8"))
            ]
        assert not offenders, "not SHA-pinned: " + "; ".join(offenders)


class TestDiscoveryIsByContentNotLocation:
    """Every workflow-shaped YAML in the repo must be one the rewriter walks.

    Both guards - this script and Renovate - key on LOCATION (`.github/`), so
    a workflow file kept anywhere else goes unpinned and nothing reports it.

    So this asserts the inverse: find files by SHAPE, then require discovery to
    cover them. A new workflow-shaped YAML anywhere in the tree fails here
    until it is either discovered or exempted on purpose.
    """

    # Not source. `.github` is deliberately absent - it is source.
    _SKIP_DIRS = {
        ".git",
        ".venv",
        ".worktrees",
        # Claude Code's own worktree root, which holds a whole second checkout.
        ".claude",
        ".hyperi-ai",
        ".tmp",
        ".pytest_cache",
        ".ruff_cache",
        "node_modules",
        "dist",
        "__pycache__",
    }

    # Workflow-shaped files deliberately outside the rewriter's reach. Empty,
    # and adding to it is a decision that needs a reason next to it.
    _EXEMPT: set[str] = set()

    def _is_workflow_shaped(self, text: str) -> bool:
        """True if any line is an action reference, not merely the word uses.

        Anchored at the key so a regex string (`- 'uses:\\s*...'` in
        dep-surfaces.yaml) and prose in a comment do not count.
        """
        for ref in re.findall(r"^\s*(?:-\s*)?uses:\s*(\S+)", text, re.MULTILINE):
            if ref.startswith("./") or ("/" in ref and "@" in ref):
                return True
        return False

    def test_no_workflow_shaped_yaml_escapes_discovery(self) -> None:
        root = update_versions._ROOT
        walked = {p.resolve() for p in update_versions._find_workflow_files()}

        missed = []
        for path in root.rglob("*.y*ml"):
            if self._SKIP_DIRS & set(path.relative_to(root).parts):
                continue
            if path.resolve() in walked:
                continue
            rel = str(path.relative_to(root))
            if rel in self._EXEMPT:
                continue
            if self._is_workflow_shaped(path.read_text(encoding="utf-8")):
                missed.append(rel)

        assert not missed, (
            "workflow-shaped YAML the version rewriter never sees, so its pins "
            "are unenforced: " + "; ".join(sorted(missed))
        )

    def test_it_would_have_caught_the_templates(self, tmp_path) -> None:
        """Guard against the check passing because the shape test is too narrow."""
        assert self._is_workflow_shaped(
            "    steps:\n      - uses: actions/checkout@v4\n"
        )
        assert self._is_workflow_shaped("      - uses: ./.github/actions/setup\n")
        # The two real non-workflow hits: a comment, and a regex in config.
        assert not self._is_workflow_shaped("# the last `uses:` in .github/\n")
        assert not self._is_workflow_shaped("      - 'uses:\\s*(?P<dep>[^\\s@]+)@'\n")


class TestValidateLocally:
    """Local gates for --auto-update (replaces the remote ci-test-* trigger,
    which validated @main rather than the unpushed bumps)."""

    def _bad_tree(self, tmp_path: Path, content: str) -> Path:
        wf_dir = tmp_path / "workflows"
        wf_dir.mkdir()
        (wf_dir / "broken.yml").write_text(content)
        return wf_dir

    def test_catches_unparseable_yaml(self, monkeypatch, tmp_path: Path) -> None:
        wf_dir = self._bad_tree(tmp_path, "jobs:\n  x: [unclosed\n")
        monkeypatch.setattr(update_versions, "_ROOT", tmp_path)
        monkeypatch.setattr(update_versions, "_WORKFLOWS_DIR", wf_dir)
        monkeypatch.setattr(update_versions, "_ACTIONS_DIR", tmp_path / "none")
        failures = update_versions._validate_locally()
        assert len(failures) == 1
        assert failures[0].startswith("YAML parse:")

    def test_catches_ssot_drift(self, monkeypatch, tmp_path: Path) -> None:
        # A runtime literal behind the SSOT is drift. The SSOT is stubbed to
        # the one runtime, so no missing pin file can fail the gate instead.
        wf_dir = self._bad_tree(
            tmp_path,
            "jobs:\n  x:\n    steps:\n      - run: uv python install 3.11\n",
        )
        monkeypatch.setattr(update_versions, "_ROOT", tmp_path)
        monkeypatch.setattr(update_versions, "_WORKFLOWS_DIR", wf_dir)
        monkeypatch.setattr(update_versions, "_ACTIONS_DIR", tmp_path / "none")
        monkeypatch.setattr(
            update_versions, "_load_versions", lambda: {"runtimes": {"python": "3.14"}}
        )
        failures = update_versions._validate_locally()
        assert failures == ["SSOT sync: --check found drift after --apply"]

    def test_real_repo_passes_all_gates(self) -> None:
        # Full run against the actual repo -- YAML parse, SSOT sync, and the
        # nested workflow pytest gates. Slowish (spawns pytest) but real:
        # no mocks, and it IS the post-apply state --auto-update relies on.
        assert update_versions._validate_locally() == []


# --- tools: mirrored CLI pins ---------------------------------------------
#
# `tools:` entries are consumed from Python / composite-action source rather
# than a `uses:` line, so each version is COPIED into one file and anchored
# there by a `# hyperi-ci:pin tools.<name>` marker.


class TestToolPinPattern:
    """The marker is what makes a pin enforceable - and rewritable safely."""

    def test_matches_yaml_default_line(self) -> None:
        text = "    # hyperi-ci:pin tools.osv-scanner\n    default: v2.4.0\n"
        match = update_versions._pin_pattern("tools.osv-scanner").search(text)
        assert match is not None
        assert match.group(2) == "v2.4.0"

    def test_matches_python_constant(self) -> None:
        # Same marker, different language: one pattern must read both shapes
        # or each file would need its own bespoke regex.
        text = '# hyperi-ci:pin tools.gitleaks\n_GITLEAKS_VERSION = "v8.30.1"\n'
        match = update_versions._pin_pattern("tools.gitleaks").search(text)
        assert match is not None
        assert match.group(2) == "v8.30.1"

    def test_no_match_without_marker(self) -> None:
        # An unmarked pin must go unmatched so it is REPORTED. Matching it
        # anyway is what a bare `default:`/`_VERSION =` regex would do, and
        # that rewrites every tool in a shared file to the same version.
        text = '_GITLEAKS_VERSION = "v8.30.1"\n'
        assert update_versions._pin_pattern("tools.gitleaks").search(text) is None

    def test_no_match_on_another_tools_marker(self) -> None:
        # setup-go-tools/action.yml carries three tools with identical
        # `default:` lines - a pattern must only ever answer to its own name.
        text = "    # hyperi-ci:pin tools.gosec\n    default: v2.27.1\n"
        assert update_versions._pin_pattern("tools.golangci-lint").search(text) is None

    def test_digit_inside_identifier_is_not_the_version(self) -> None:
        # Requiring a `=`/`:` before the token is what stops the rewrite
        # landing inside `_SHA256` and corrupting the identifier.
        text = '# hyperi-ci:pin tools.gitleaks\n_SHA256 = "v1.2.3"\n'
        match = update_versions._pin_pattern("tools.gitleaks").search(text)
        assert match is not None
        assert match.group(2) == "v1.2.3"

    def test_trailing_comment_survives_a_rewrite(self) -> None:
        # The token must end at the version: swallowing the trailing comment
        # would silently delete the note explaining the pin.
        text = "# hyperi-ci:pin tools.gitleaks\n    default: v1.2.3  # note\n"
        out = update_versions._pin_pattern("tools.gitleaks").sub(
            update_versions._pin_replacement("v9.9.9"), text
        )
        assert out == "# hyperi-ci:pin tools.gitleaks\n    default: v9.9.9  # note\n"

    def test_adjacent_markers_resolve_independently(self) -> None:
        # Two tools, one file, same line shape - the case an explicit marker
        # exists for. Rewriting gosec must leave govulncheck alone.
        text = (
            "    # hyperi-ci:pin tools.gosec\n"
            "    default: v2.27.1\n"
            "    # hyperi-ci:pin tools.govulncheck\n"
            "    default: v1.1.4\n"
        )
        gosec = update_versions._pin_pattern("tools.gosec").search(text)
        govulncheck = update_versions._pin_pattern("tools.govulncheck").search(text)
        assert gosec is not None and gosec.group(2) == "v2.27.1"
        assert govulncheck is not None and govulncheck.group(2) == "v1.1.4"

        out = update_versions._pin_pattern("tools.gosec").sub(
            update_versions._pin_replacement("v2.28.0"), text
        )
        assert "    default: v2.28.0\n" in out
        assert "    default: v1.1.4\n" in out


class TestPinReplacement:
    """A re.sub REPLACEMENT, not a pattern - different escaping rules."""

    def test_keeps_the_prefix_group(self) -> None:
        assert update_versions._pin_replacement("v2.4.0") == r"\g<1>v2.4.0"

    def test_backslash_in_version_does_not_corrupt_the_sub(self) -> None:
        # Only `\` is special in a replacement. Left raw, `\2` would expand to
        # group 2 (the OLD version) instead of landing literally; re.escape
        # would be the opposite error and emit a literal `v2\.4\.0`.
        text = "# hyperi-ci:pin tools.gitleaks\n    default: v1.0.0\n"
        out = update_versions._pin_pattern("tools.gitleaks").sub(
            update_versions._pin_replacement(r"v1\2"), text
        )
        assert "    default: v1\\2\n" in out
        assert "v1.0.0" not in out


def _pin_versions(version: str = "v8.30.1", pin: str = "pin.py") -> dict:
    return {"tools": {"gitleaks": {"version": version, "pin": pin}}}


_PIN_BODY = 'header\n# hyperi-ci:pin tools.gitleaks\n_VERSION = "v8.30.1"\n'
_DRIFTED_BODY = 'header\n# hyperi-ci:pin tools.gitleaks\n_VERSION = "v8.0.0"\n'


def _pin_tree(tmp_path: Path, monkeypatch, body: str | None = _PIN_BODY) -> Path:
    """Isolated repo: an empty workflow dir plus one tool-pin file."""
    (tmp_path / "workflows").mkdir()
    pin = tmp_path / "pin.py"
    if body is not None:
        pin.write_text(body, encoding="utf-8")
    monkeypatch.setattr(update_versions, "_ROOT", tmp_path)
    monkeypatch.setattr(update_versions, "_WORKFLOWS_DIR", tmp_path / "workflows")
    monkeypatch.setattr(update_versions, "_ACTIONS_DIR", tmp_path / "none")
    return pin


class TestRuntimePins:
    """A runtime literal in a workflow is enforced the same way a tool pin is.

    Before the markers went in, `runtimes.python` was read by nothing: the
    `default: "3.12"` lines agreed with the SSOT by coincidence, and --check
    could neither see a drift nor --apply repair one.
    """

    WORKFLOW = (
        "on:\n"
        "  workflow_call:\n"
        "    inputs:\n"
        "      python-version:\n"
        "        type: string\n"
        "        # hyperi-ci:pin runtimes.python\n"
        '        default: "3.11"\n'
    )

    @staticmethod
    def _versions() -> dict:
        return {"runtimes": {"python": {"version": "3.12", "pin": "wf.yml"}}}

    def _tree(self, tmp_path: Path, monkeypatch, body: str) -> Path:
        workflow = tmp_path / "wf.yml"
        workflow.write_text(body, encoding="utf-8")
        (tmp_path / "workflows").mkdir()
        monkeypatch.setattr(update_versions, "_ROOT", tmp_path)
        monkeypatch.setattr(update_versions, "_WORKFLOWS_DIR", tmp_path / "workflows")
        monkeypatch.setattr(update_versions, "_ACTIONS_DIR", tmp_path / "none")
        return workflow

    def test_a_drifted_literal_is_reported(self, tmp_path: Path, monkeypatch) -> None:
        self._tree(tmp_path, monkeypatch, self.WORKFLOW)
        problems = update_versions._pin_mismatches(self._versions())
        assert len(problems) == 1
        assert "wf.yml:7:" in problems[0]
        assert "runtimes.python 3.11 -> 3.12" in problems[0]

    def test_apply_rewrites_it(self, tmp_path: Path, monkeypatch) -> None:
        workflow = self._tree(tmp_path, monkeypatch, self.WORKFLOW)
        monkeypatch.setattr(update_versions, "_load_versions", self._versions)
        assert update_versions._apply(self._versions()) == 0
        assert '        default: "3.12"\n' in workflow.read_text(encoding="utf-8")
        assert update_versions._pin_mismatches(self._versions()) == []

    def test_a_deleted_marker_is_unenforceable(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        # The failure the declared `pin:` list exists to catch: drop the marker
        # and nothing holds the literal, so --check has to say so.
        self._tree(
            tmp_path,
            monkeypatch,
            self.WORKFLOW.replace("        # hyperi-ci:pin runtimes.python\n", ""),
        )
        problems = update_versions._pin_mismatches(self._versions())
        assert len(problems) == 1
        assert "no `# hyperi-ci:pin runtimes.python` marker found" in problems[0]
        assert update_versions._UNFIXABLE in problems[0]

    def test_every_marked_runtime_pin_is_declared(self) -> None:
        """A marker the SSOT's `pin:` list does not name is held by nothing."""
        root = Path(__file__).resolve().parents[2]
        runtimes = update_versions._load_versions()["runtimes"]
        marker = re.compile(r"#\s*hyperi-ci:pin\s+runtimes\.([\w-]+)\s*$", re.M)
        undeclared = []
        for path in sorted((root / ".github").rglob("*.yml")):
            rel = path.relative_to(root).as_posix()
            for name in marker.findall(path.read_text(encoding="utf-8")):
                pins = (runtimes.get(name) or {}).get("pin") or []
                if rel not in ([pins] if isinstance(pins, str) else pins):
                    undeclared.append(f"{rel}: runtimes.{name}")
        assert not undeclared

    def test_the_release_tail_node_default_is_enforced(self) -> None:
        """Checked against the real tree: a drifted SSOT names the file."""
        versions = update_versions._load_versions()
        current = versions["runtimes"]["node"]["version"]
        versions["runtimes"]["node"]["version"] = "99"
        problems = update_versions._pin_mismatches(versions)
        assert any(
            p.lstrip().startswith(".github/workflows/_release-tail.yml:")
            and f"runtimes.node {current} " in p
            for p in problems
        ), problems

    def test_a_bare_runtime_is_not_a_malformed_entry(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        # `rust: stable` and `llvm: "23"` are mirrored nowhere, so a scalar is
        # the normal shape rather than a broken one.
        self._tree(tmp_path, monkeypatch, self.WORKFLOW)
        pins, problems = update_versions._marker_pins(
            {"runtimes": {"rust": "stable", "llvm": "23"}}, "runtimes"
        )
        assert (pins, problems) == ([], [])


class TestToolPins:
    """Every malformed entry must yield a REASON, never be warned past.

    Warn-and-continue dropped the tool out of every downstream check, so a
    broken entry left the gate green while the pin stopped being enforced.

    The reason is a string, not a count, and each one carries the _UNFIXABLE
    tag: --check has to tell "run --apply" (fixable version drift) apart from
    "fix this by hand" (nothing to anchor a rewrite to). A bare count cannot,
    and the first attempt at that advice matched substrings nothing emitted -
    so the branch was dead and every malformed entry got told to run --apply.
    """

    def test_good_entry_resolves(self, tmp_path: Path, monkeypatch) -> None:
        _pin_tree(tmp_path, monkeypatch)
        pins, problems = update_versions._marker_pins(_pin_versions())
        assert problems == []
        assert len(pins) == 1
        path, _pattern, version, name = pins[0]
        assert path == tmp_path / "pin.py"
        assert (version, name) == ("v8.30.1", "tools.gitleaks")

    def test_missing_version_is_unenforceable(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        _pin_tree(tmp_path, monkeypatch)
        pins, problems = update_versions._marker_pins(
            {"tools": {"gitleaks": {"pin": "pin.py"}}}
        )
        assert pins == []
        assert len(problems) == 1
        assert update_versions._UNFIXABLE in problems[0]

    def test_no_pin_key_means_nothing_to_enforce(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        """A Python-only tool reads the SSOT at runtime, so it has no copy.

        `pin:` exists for a value GitHub parses before our code runs; its
        absence is the normal case, not a fault.
        """
        _pin_tree(tmp_path, monkeypatch)
        pins, problems = update_versions._marker_pins(
            {"tools": {"gitleaks": {"version": "v8.30.1"}}}
        )
        assert pins == []
        assert problems == []

    def test_missing_version_is_still_unenforceable(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        """A tool with no version at all is a broken entry either way."""
        _pin_tree(tmp_path, monkeypatch)
        pins, problems = update_versions._marker_pins(
            {"tools": {"gitleaks": {"pin": "pin.py"}}}
        )
        assert pins == []
        assert len(problems) == 1
        assert update_versions._UNFIXABLE in problems[0]

    def test_nonexistent_pin_file_is_unenforceable(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        # Renaming a pin file without updating `pin:` is the live failure:
        # nothing holds the version, and nothing says so.
        _pin_tree(tmp_path, monkeypatch)
        pins, problems = update_versions._marker_pins(_pin_versions(pin="gone.py"))
        assert pins == []
        assert len(problems) == 1
        # Name the offending path: "1 entry malformed" sends nobody anywhere.
        assert "gone.py" in problems[0]
        assert update_versions._UNFIXABLE in problems[0]

    def test_non_mapping_entry_is_unenforceable(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        _pin_tree(tmp_path, monkeypatch)
        pins, problems = update_versions._marker_pins(
            {"tools": {"gitleaks": "v8.30.1"}}
        )
        assert pins == []
        assert len(problems) == 1
        assert update_versions._UNFIXABLE in problems[0]

    def test_malformed_entry_does_not_hide_the_good_ones(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        # One bad entry must not abort the scan - the rest still get enforced.
        _pin_tree(tmp_path, monkeypatch)
        pins, problems = update_versions._marker_pins(
            {
                "tools": {
                    "broken": {"pin": "pin.py"},
                    "gitleaks": {"version": "v8.30.1", "pin": "pin.py"},
                }
            }
        )
        assert len(problems) == 1
        assert "broken" in problems[0]
        assert [p[3] for p in pins] == ["tools.gitleaks"]

    def test_digests_mirror_into_composite_actions_only(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        """A workflow handing the version to an installer action takes no digest.

        The installer action fetches the binary itself, so only a composite
        action, which runs before hyperi-ci exists, carries the digest.
        """
        _pin_tree(tmp_path, monkeypatch)
        action = tmp_path / "actions" / "setup-x" / "action.yml"
        action.parent.mkdir(parents=True)
        action.write_text("", encoding="utf-8")
        monkeypatch.setattr(update_versions, "_ACTIONS_DIR", tmp_path / "actions")
        digest = "a" * 64
        pins, problems = update_versions._marker_pins(
            {
                "tools": {
                    "gitleaks": {
                        "version": "v8.30.1",
                        "pin": ["pin.py", "actions/setup-x/action.yml"],
                        "sha256": {"amd64": digest},
                    }
                }
            }
        )
        assert problems == []
        assert [(p[0].name, p[3]) for p in pins] == [
            ("pin.py", "tools.gitleaks"),
            ("action.yml", "tools.gitleaks"),
            ("action.yml", "tools.gitleaks.sha256.amd64"),
        ]


class TestToolMismatches:
    def test_in_step_pin_reports_nothing(self, tmp_path: Path, monkeypatch) -> None:
        _pin_tree(tmp_path, monkeypatch)
        assert update_versions._pin_mismatches(_pin_versions()) == []

    def test_drift_reports_token_and_the_pin_line(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        _pin_tree(tmp_path, monkeypatch, _DRIFTED_BODY)
        problems = update_versions._pin_mismatches(_pin_versions())
        assert len(problems) == 1
        # The match SPANS the marker, so reporting match.start() would point
        # the reader at line 2 (the marker) rather than line 3 (the pin).
        assert "pin.py:3:" in problems[0]
        assert "v8.0.0" in problems[0]
        assert "v8.30.1" in problems[0]
        # The version TOKEN, not the whole match: echoing group(0) prints the
        # marker line too, i.e. a multi-line mess.
        assert "hyperi-ci:pin" not in problems[0]

    def test_missing_marker_is_reported_not_ignored(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        # Rewriting zero lines and staying green is how a pin drifts for nine
        # months unnoticed.
        _pin_tree(tmp_path, monkeypatch, '_VERSION = "v8.30.1"\n')
        problems = update_versions._pin_mismatches(_pin_versions())
        assert len(problems) == 1
        assert "no `# hyperi-ci:pin tools.gitleaks` marker found" in problems[0]

    def test_malformed_entry_surfaces(self, tmp_path: Path, monkeypatch) -> None:
        # The reason travels through to --check, naming the tool and flagging
        # that --apply cannot repair it.
        _pin_tree(tmp_path, monkeypatch)
        problems = update_versions._pin_mismatches(
            {"tools": {"gitleaks": {"pin": "pin.py"}}}
        )
        assert len(problems) == 1
        assert "gitleaks" in problems[0]
        assert update_versions._UNFIXABLE in problems[0]


class TestToolReleases:
    """rustsec is a MONOREPO - every crate tags as `<crate>/vX.Y.Z`."""

    RELEASES = [
        {"tag_name": "cargo-audit/v0.22.3", "published_at": "2026-05-01T00:00:00Z"},
        {"tag_name": "platforms/v4.0.0", "published_at": "2026-05-02T00:00:00Z"},
        {"tag_name": "rustsec/v0.30.0", "published_at": "2026-05-03T00:00:00Z"},
    ]

    def test_tag_prefix_selects_the_crate_and_strips_the_prefix(self) -> None:
        # Unstripped, `cargo-audit/v0.22.3` is not bare semver, so
        # _parse_semver rejects it and the tool reads as permanently current.
        out = update_versions._tool_releases(
            {"tag_prefix": "cargo-audit/"}, self.RELEASES
        )
        assert [r["tag_name"] for r in out] == ["v0.22.3"]

    def test_other_release_keys_survive_the_strip(self) -> None:
        # published_at must ride along or the cooldown gate has nothing to
        # judge and every release silently drops out.
        out = update_versions._tool_releases(
            {"tag_prefix": "cargo-audit/"}, self.RELEASES
        )
        assert out[0]["published_at"] == "2026-05-01T00:00:00Z"

    def test_no_tag_prefix_passes_through_untouched(self) -> None:
        releases = [{"tag_name": "v8.30.1", "published_at": "2026-05-01T00:00:00Z"}]
        assert update_versions._tool_releases({}, releases) == releases


class TestLatestToolRelease:
    """(tag, status) - the status is load-bearing, not decoration.

    Collapsing these into a bare None made --stable render an API failure as
    "(up to date)": a rate-limited `gh` reported every tool green.
    """

    NOW = datetime(2026, 5, 28, tzinfo=UTC)

    def _gh(self, monkeypatch, payload) -> None:
        # No network: _gh_json is the only door out, so stub it there.
        monkeypatch.setattr(update_versions, "_gh_json", lambda _path: payload)

    def test_ok_for_a_newer_aged_release(self, monkeypatch) -> None:
        self._gh(monkeypatch, [_rel("v8.30.1", 20), _rel("v8.0.0", 90)])
        assert update_versions._latest_tool_release(
            {"repo": "gitleaks/gitleaks", "version": "v8.0.0"}, self.NOW
        ) == ("v8.30.1", "ok")

    def test_current_when_already_on_the_best_candidate(self, monkeypatch) -> None:
        self._gh(monkeypatch, [_rel("v8.30.1", 20), _rel("v8.0.0", 90)])
        assert update_versions._latest_tool_release(
            {"repo": "gitleaks/gitleaks", "version": "v8.30.1"}, self.NOW
        ) == (None, "current")

    def test_no_candidate_when_everything_is_inside_the_cooldown(
        self, monkeypatch
    ) -> None:
        self._gh(monkeypatch, [_rel("v8.31.0", 1)])
        assert update_versions._latest_tool_release(
            {"repo": "gitleaks/gitleaks", "version": "v8.30.1"}, self.NOW
        ) == (None, "no-candidate")

    def test_lookup_failed_on_api_error(self, monkeypatch) -> None:
        # An unreachable API is NOT a current tool. Rendering it as "current"
        # is a silent skip wearing a green hat.
        self._gh(monkeypatch, None)
        assert update_versions._latest_tool_release(
            {"repo": "gitleaks/gitleaks", "version": "v8.30.1"}, self.NOW
        ) == (None, "lookup-failed")

    def test_lookup_failed_without_repo(self, monkeypatch) -> None:
        self._gh(monkeypatch, [_rel("v8.30.1", 20)])
        assert update_versions._latest_tool_release(
            {"version": "v8.30.1"}, self.NOW
        ) == (
            None,
            "lookup-failed",
        )

    def test_cooldown_excluded_newer_pin_is_current_not_a_downgrade(
        self, monkeypatch
    ) -> None:
        # The live gosec case: v2.28.0 is pinned but still inside the cooldown,
        # so the best AGED candidate is the older v2.27.1. Calling that an
        # "update" would have --auto-update roll the tool backwards.
        self._gh(monkeypatch, [_rel("v2.28.0", 2), _rel("v2.27.1", 30)])
        assert update_versions._latest_tool_release(
            {"repo": "securego/gosec", "version": "v2.28.0"}, self.NOW
        ) == (None, "current")

    def test_v_less_ssot_value_does_not_gain_a_v(self, monkeypatch) -> None:
        # cargo-deny: the download URL is built from this string verbatim, so
        # a re-added `v` 404s the install.
        self._gh(monkeypatch, [_rel("v0.20.3", 20)])
        assert update_versions._latest_tool_release(
            {"repo": "EmbarkStudios/cargo-deny", "version": "0.20.2"}, self.NOW
        ) == ("0.20.3", "ok")

    def test_v_less_upstream_tag_stays_v_less(self, monkeypatch) -> None:
        self._gh(monkeypatch, [_rel("0.20.3", 20)])
        assert update_versions._latest_tool_release(
            {"repo": "EmbarkStudios/cargo-deny", "version": "0.20.2"}, self.NOW
        ) == ("0.20.3", "ok")

    def test_monorepo_tag_prefix_resolves(self, monkeypatch) -> None:
        self._gh(
            monkeypatch, [_rel("cargo-audit/v0.22.3", 20), _rel("platforms/v4.0.0", 20)]
        )
        assert update_versions._latest_tool_release(
            {
                "repo": "rustsec/rustsec",
                "version": "v0.22.2",
                "tag_prefix": "cargo-audit/",
            },
            self.NOW,
        ) == ("v0.22.3", "ok")

    def test_monorepo_without_tag_prefix_finds_nothing(self, monkeypatch) -> None:
        # Proves tag_prefix is load-bearing: the prefixed tags are not bare
        # semver, so an unfiltered scan reports "nothing aged past cooldown"
        # forever while cargo-audit quietly goes unmanaged.
        self._gh(
            monkeypatch, [_rel("cargo-audit/v0.22.3", 20), _rel("platforms/v4.0.0", 20)]
        )
        assert update_versions._latest_tool_release(
            {"repo": "rustsec/rustsec", "version": "v0.22.2"}, self.NOW
        ) == (None, "no-candidate")


@pytest.mark.parametrize(
    ("script", "reason"),
    [
        ("echo 'gh: IP not permitted (HTTP 403)' >&2; exit 1", "HTTP 403"),
        ("exit 4", "exit 4"),
        ("echo '<!DOCTYPE html>'", "Expecting value"),
    ],
)
def test_a_failed_api_call_prints_its_reason(
    monkeypatch, tmp_path: Path, capsys, script: str, reason: str
) -> None:
    gh = tmp_path / "gh"
    gh.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    assert update_versions._gh_json("/repos/o/r/releases") is None
    printed = capsys.readouterr().out
    assert "/repos/o/r/releases" in printed
    assert reason in printed


def test_an_ip_allow_list_refusal_is_asked_again_without_the_token(
    monkeypatch, tmp_path: Path
) -> None:
    gh = tmp_path / "gh"
    gh.write_text(
        "#!/bin/sh\n"
        "echo 'gh: the `o` organization has an IP allow list enabled (HTTP 403)' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    asked: list[object] = []

    def urlopen(url: object, **_kwargs: object) -> io.BytesIO:
        asked.append(url)
        return io.BytesIO(b'[{"tag_name": "v2.16.0"}]')

    monkeypatch.setattr(update_versions.urllib.request, "urlopen", urlopen)
    assert update_versions._gh_json("/repos/o/r/releases") == [{"tag_name": "v2.16.0"}]
    # A plain URL carries no Authorization header.
    assert asked == ["https://api.github.com/repos/o/r/releases"]


class TestTagReleaseSource:
    """`release_source: tags` for a repo that stopped cutting GitHub Releases.

    golang/vuln's last release is v1.1.4 (2025-01), so the releases API reports
    govulncheck current forever while the tags carry four more minors.
    """

    NOW = datetime(2026, 5, 28, tzinfo=UTC)

    @staticmethod
    def _api(monkeypatch, tags: object, dates: dict[str, str]) -> None:
        def _fake(path: str) -> object:
            if path.startswith("/repos/golang/vuln/tags"):
                return tags
            tag = path.rsplit("/", 1)[-1]
            if tag not in dates:
                return None
            return {"commit": {"committer": {"date": dates[tag]}}}

        monkeypatch.setattr(update_versions, "_gh_json", _fake)

    def test_highest_aged_tag_wins(self, monkeypatch) -> None:
        self._api(
            monkeypatch,
            [{"name": "v1.8.0"}, {"name": "v1.1.4"}],
            {"v1.8.0": "2026-05-01T00:00:00Z", "v1.1.4": "2025-01-01T00:00:00Z"},
        )
        assert update_versions._latest_tool_release(
            {"repo": "golang/vuln", "version": "v1.1.4", "release_source": "tags"},
            self.NOW,
        ) == ("v1.8.0", "ok")

    def test_the_cooldown_still_applies(self, monkeypatch) -> None:
        self._api(
            monkeypatch,
            [{"name": "v1.9.0"}, {"name": "v1.8.0"}],
            {"v1.9.0": "2026-05-27T00:00:00Z", "v1.8.0": "2026-05-01T00:00:00Z"},
        )
        assert update_versions._latest_tool_release(
            {"repo": "golang/vuln", "version": "v1.8.0", "release_source": "tags"},
            self.NOW,
        ) == (None, "current")

    def test_without_the_key_the_releases_api_reports_it_frozen(
        self, monkeypatch
    ) -> None:
        # Proves release_source is load-bearing: the same repo read through
        # releases/ has nothing past v1.1.4 to find.
        monkeypatch.setattr(update_versions, "_gh_json", lambda _path: [])
        assert update_versions._latest_tool_release(
            {"repo": "golang/vuln", "version": "v1.1.4"}, self.NOW
        ) == (None, "no-candidate")

    def test_unreachable_tags_api_is_a_lookup_failure(self, monkeypatch) -> None:
        self._api(monkeypatch, None, {})
        assert update_versions._latest_tool_release(
            {"repo": "golang/vuln", "version": "v1.1.4", "release_source": "tags"},
            self.NOW,
        ) == (None, "lookup-failed")


class TestCommitReleaseSource:
    """`release_source: commits` for a data repo that tags nothing we read."""

    NOW = datetime(2026, 5, 28, tzinfo=UTC)

    @pytest.mark.parametrize(
        ("aged", "compared", "answer"),
        [
            ([{"sha": "new"}], {"status": "ahead"}, ("new", "ok")),
            ([{"sha": "new"}], {"status": "identical"}, (None, "current")),
            ([{"sha": "new"}], {"status": "behind"}, (None, "current")),
            ([{"sha": "new"}], {"status": "diverged"}, (None, "no-candidate")),
            ([{"sha": "new"}], None, (None, "lookup-failed")),
            ([], None, (None, "no-candidate")),
            (None, None, (None, "lookup-failed")),
        ],
    )
    def test_the_newest_aged_commit_that_leads_on_from_the_pin(
        self,
        monkeypatch: pytest.MonkeyPatch,
        aged: list[dict[str, str]] | None,
        compared: dict[str, str] | None,
        answer: tuple[str | None, str],
    ) -> None:
        asked: list[str] = []

        def _fake(path: str) -> object:
            asked.append(path)
            return compared if "/compare/pin...new?" in path else aged

        monkeypatch.setattr(update_versions, "_gh_json", _fake)
        monkeypatch.setattr(update_versions, "_cooldown", lambda: 7)
        spec = {"repo": "a/schemas", "version": "pin", "release_source": "commits"}
        assert update_versions._latest_tool_release(spec, self.NOW) == answer
        assert "until=2026-05-21T00:00:00Z" in asked[0]


class TestPypiReleaseSource:
    """`pypi:` for a quality tool uvx resolves, which has no GitHub release."""

    NOW = datetime(2026, 5, 28, tzinfo=UTC)

    @staticmethod
    def _pypi(monkeypatch, releases: object) -> None:
        monkeypatch.setattr(
            update_versions,
            "_pypi_releases",
            lambda _package: releases,
        )

    def test_newest_soaked_version_wins(self, monkeypatch) -> None:
        self._pypi(
            monkeypatch,
            [
                {"tag_name": "1.176.1", "published_at": "2026-05-01T00:00:00Z"},
                {"tag_name": "1.177.0", "published_at": "2026-05-27T00:00:00Z"},
            ],
        )
        assert update_versions._latest_tool_release(
            {"pypi": "semgrep", "version": "1.175.0"}, self.NOW
        ) == ("1.176.1", "ok")

    def test_a_two_component_version_is_not_skipped(self, monkeypatch) -> None:
        # vulture ships `2.16`; a three-component-only parse left it unmanaged.
        self._pypi(
            monkeypatch,
            [{"tag_name": "2.16", "published_at": "2026-05-01T00:00:00Z"}],
        )
        assert update_versions._latest_tool_release(
            {"pypi": "vulture", "version": "2.15"}, self.NOW
        ) == ("2.16", "ok")

    def test_unreachable_pypi_is_a_lookup_failure(self, monkeypatch) -> None:
        self._pypi(monkeypatch, None)
        assert update_versions._latest_tool_release(
            {"pypi": "semgrep", "version": "1.175.0"}, self.NOW
        ) == (None, "lookup-failed")

    def test_yanked_files_are_dropped(self, monkeypatch) -> None:
        payload = {
            "releases": {
                "1.0.0": [
                    {"upload_time_iso_8601": "2026-01-01T00:00:00Z", "yanked": False}
                ],
                "1.1.0": [
                    {"upload_time_iso_8601": "2026-02-01T00:00:00Z", "yanked": True}
                ],
            }
        }

        class _Response:
            def __enter__(self) -> object:
                return self

            def __exit__(self, *_exc: object) -> bool:
                return False

            def read(self) -> bytes:
                return json.dumps(payload).encode()

        monkeypatch.setattr(
            update_versions.urllib.request, "urlopen", lambda *_a, **_k: _Response()
        )
        assert update_versions._pypi_releases("thing") == [
            {"tag_name": "1.0.0", "published_at": "2026-01-01T00:00:00Z"}
        ]


class TestStaticLibsBump:
    """static_libs pins move to the newest upstream, and the release pin follows."""

    YAML = (
        "static_libs:\n"
        "  # comment kept\n"
        "  zlib:\n"
        '    version: "1.3.2"\n'
        "    repo: madler/zlib\n"
        "    sha256: " + "a" * 64 + "\n"
        "  librdkafka:\n"
        '    version: "2.16.0"\n'
        "    commit: " + "c" * 40 + "\n"
        "    sha256: " + "b" * 64 + "\n"
        "\n"
        "static_libs_release:\n"
        "  tag: static-libs-old\n"
        "  sha256:\n"
        "    x86_64-unknown-linux-gnu: " + "1" * 64 + "\n"
        "    aarch64-unknown-linux-gnu: " + "2" * 64 + "\n"
    )

    def test_an_entry_rewrite_touches_only_that_entry(self) -> None:
        out = update_versions._set_section_fields(
            self.YAML,
            "static_libs",
            {"version": "2.17.0", "sha256": "d" * 64, "commit": "e" * 40},
            entry="librdkafka",
        )
        data = yaml.safe_load(out)
        assert data["static_libs"]["librdkafka"] == {
            "version": "2.17.0",
            "commit": "e" * 40,
            "sha256": "d" * 64,
        }
        assert data["static_libs"]["zlib"]["sha256"] == "a" * 64
        assert "  # comment kept\n" in out

    def test_the_release_rewrite_sets_the_tag_and_each_triple(self) -> None:
        out = update_versions._set_section_fields(
            self.YAML,
            "static_libs_release",
            {
                "tag": "static-libs-new",
                "sha256.x86_64-unknown-linux-gnu": "3e" * 32,
                "sha256.aarch64-unknown-linux-gnu": "4e" * 32,
            },
        )
        release = yaml.safe_load(out)["static_libs_release"]
        assert release == {
            "tag": "static-libs-new",
            "sha256": {
                "x86_64-unknown-linux-gnu": "3e" * 32,
                "aarch64-unknown-linux-gnu": "4e" * 32,
            },
        }
        assert yaml.safe_load(out)["static_libs"]["zlib"]["version"] == "1.3.2"

    @staticmethod
    def _rel(tag: str, *assets: str) -> dict:
        return {
            "tag_name": tag,
            "published_at": "2026-10-01T00:00:00Z",
            "assets": [{"name": a} for a in assets],
        }

    _OPENSSL = {
        "version": "3.5.9",
        "lts": "3.5",
        "repo": "openssl/openssl",
        "tag_prefix": "openssl-",
        "url": "https://github.com/openssl/openssl/releases/download/openssl-{version}/openssl-{version}.tar.gz",
        "sha256": "f" * 64,
    }
    _RDKAFKA = {
        "version": "2.16.0",
        "repo": "confluentinc/librdkafka",
        "url": "https://github.com/confluentinc/librdkafka/archive/refs/tags/v{version}.tar.gz",
        "commit": "c" * 40,
        "sha256": "b" * 64,
    }
    _ABSEIL = {
        "version": "20260817.0",
        "repo": "abseil/abseil-cpp",
        "tag_prefix": "",
        "url": "https://github.com/abseil/abseil-cpp/releases/download/{version}/abseil-cpp-{version}.tar.gz",
        "sha256": "a" * 64,
    }
    _RE2 = {
        "version": "2025-11-05",
        "repo": "google/re2",
        "tag_prefix": "",
        "url": "https://github.com/google/re2/releases/download/{version}/re2-{version}.tar.gz",
        "sha256": "e" * 64,
    }

    @pytest.mark.parametrize(
        ("spec", "releases", "recorded", "want", "status"),
        [
            pytest.param(
                _OPENSSL,
                ["openssl-4.1.0", "openssl-3.6.6", "openssl-3.5.10", "openssl-3.5.9"],
                {"openssl-3.5.10.tar.gz": "9" * 64},
                {"version": "3.5.10", "sha256": "9" * 64},
                "ok",
                id="openssl-stays-on-its-lts-line",
            ),
            pytest.param(
                _OPENSSL, ["openssl-3.5.9"], {}, None, "current", id="openssl-current"
            ),
            pytest.param(
                _OPENSSL,
                ["openssl-3.5.10"],
                {},
                None,
                "lookup-failed",
                id="no-digest-anywhere",
            ),
            pytest.param(
                _RDKAFKA,
                ["v2.17.0", "v2.16.0"],
                {},
                {"version": "2.17.0", "sha256": "8" * 64, "commit": "7" * 40},
                "ok",
                id="rdkafka-archive-digest-and-commit",
            ),
            pytest.param(
                _ABSEIL,
                ["20260526.rc1", "20260817.0", "20260526.0", "v1.0.0"],
                {},
                None,
                "current",
                id="abseil-bare-tags-skip-an-rc",
            ),
            pytest.param(
                _RE2,
                ["2024-07-02", "2026-01-10", "2025-11-05", "nightly"],
                {"re2-2026-01-10.tar.gz": "6" * 64},
                {"version": "2026-01-10", "sha256": "6" * 64},
                "ok",
                id="re2-date-tags-order-by-date",
            ),
        ],
    )
    def test_newest_static_lib(
        self,
        monkeypatch: pytest.MonkeyPatch,
        spec: dict,
        releases: list[str],
        recorded: dict[str, str],
        want: dict | None,
        status: str,
    ) -> None:
        monkeypatch.setattr(
            update_versions, "_gh_json", lambda _path: [self._rel(t) for t in releases]
        )
        monkeypatch.setattr(update_versions, "_release_digests", lambda *_a: recorded)
        monkeypatch.setattr(update_versions, "_downloaded_sha256", lambda _u: "8" * 64)
        monkeypatch.setattr(update_versions, "_tag_commit", lambda *_a: "7" * 40)
        assert update_versions._newest_static_lib(spec) == (want, status)

    @pytest.mark.parametrize(
        ("pinned", "recorded", "want"),
        [
            pytest.param("static-libs-new", {"x": "1" * 64}, None, id="already-pinned"),
            pytest.param("static-libs-old", None, None, id="not-published-yet"),
            pytest.param(
                "static-libs-old",
                {
                    "hyperi-static-libs-x86_64-unknown-linux-gnu.tar.gz": "3" * 64,
                    "hyperi-static-libs-x86_64-unknown-linux-gnu.json": "5" * 64,
                    "hyperi-static-libs-aarch64-unknown-linux-gnu.tar.gz": "4" * 64,
                },
                (
                    "static-libs-new",
                    {
                        "x86_64-unknown-linux-gnu": "3" * 64,
                        "aarch64-unknown-linux-gnu": "4" * 64,
                    },
                ),
                id="published-and-unpinned",
            ),
        ],
    )
    def test_the_release_pin_follows_a_published_release(
        self,
        monkeypatch: pytest.MonkeyPatch,
        pinned: str,
        recorded: dict[str, str] | None,
        want: tuple | None,
    ) -> None:
        import hyperi_ci.static_libs

        monkeypatch.setattr(
            hyperi_ci.static_libs, "release_tag", lambda: "static-libs-new"
        )
        monkeypatch.setattr(update_versions, "_release_digests", lambda *_a: recorded)
        versions = {"static_libs_release": {"tag": pinned}}
        assert update_versions._published_static_release(versions) == want


class TestSetToolVersionInYaml:
    """Block-scoped AND `tools:`-anchored rewrite of one tool's version."""

    YAML = (
        "earlier:\n"
        "  gitleaks:\n"
        "    version: v1.0.0\n"
        "\n"
        "tools:\n"
        "  # do not hand-edit\n"
        "  gitleaks:\n"
        "    version: v8.30.1\n"
        "    repo: gitleaks/gitleaks\n"
        "  osv-scanner:\n"
        "    version: v2.4.0\n"
        "\n"
        "watch:\n"
        "  gitleaks:\n"
        "    version: v0.0.1\n"
        "\n"
        "runtimes:\n"
        '  python: "3.12"\n'
    )

    def test_rewrites_only_the_named_tool(self) -> None:
        out = update_versions._set_tool_version_in_yaml(
            self.YAML, "gitleaks", "v8.31.0"
        )
        assert '  gitleaks:\n    version: "v8.31.0"\n' in out
        assert "  osv-scanner:\n    version: v2.4.0\n" in out

    def test_a_two_component_version_is_quoted(self) -> None:
        # Unquoted, `version: 2.20` reads back as the float 2.2 and the pin
        # silently becomes a version that was never released.
        out = update_versions._set_tool_version_in_yaml(self.YAML, "gitleaks", "2.20")
        assert '    version: "2.20"\n' in out
        assert yaml.safe_load(out)["tools"]["gitleaks"]["version"] == "2.20"

    def test_a_name_shared_with_an_earlier_section_only_touches_tools(self) -> None:
        # The rewrite starts at `tools:`, so a same-named entry above it stays.
        out = update_versions._set_tool_version_in_yaml(
            self.YAML, "gitleaks", "v8.31.0"
        )
        assert "earlier:\n  gitleaks:\n    version: v1.0.0\n" in out

    def test_does_not_bleed_into_later_sections(self) -> None:
        # The tools: block must end at the next top-level key, or a rewrite
        # walks on into watch:/runtimes:.
        out = update_versions._set_tool_version_in_yaml(
            self.YAML, "gitleaks", "v8.31.0"
        )
        assert "watch:\n  gitleaks:\n    version: v0.0.1\n" in out
        assert '  python: "3.12"\n' in out

    def test_comments_survive(self) -> None:
        # yaml.safe_dump would strip every comment in the file - the whole
        # reason this edits lines directly.
        out = update_versions._set_tool_version_in_yaml(
            self.YAML, "gitleaks", "v8.31.0"
        )
        assert "  # do not hand-edit\n" in out

    def test_unknown_tool_is_a_no_op(self) -> None:
        assert (
            update_versions._set_tool_version_in_yaml(self.YAML, "nope", "v9")
            == self.YAML
        )


class TestReportWatchlist:
    """`watch:` prints at the moment someone is already updating deps."""

    WATCH = {
        "watch": {
            "uv-audit": {
                "what": "replace pip-audit with `uv audit`",
                "blocked_by": "experimental as of uv 0.11.29 - gated\nbehind --preview-features",
                "gate": "`uv audit` runs with no experimental warning",
                "issue": 68,
            }
        }
    }

    def test_prints_what_reason_gate_and_issue(self, capsys) -> None:
        update_versions._report_watchlist(self.WATCH)
        out = capsys.readouterr().out
        assert "uv-audit (#68)" in out
        assert "replace pip-audit with `uv audit`" in out
        # blocked_by carries the REASON. Declaring it and never printing it is
        # how a watchlist decays into nags nobody can evaluate.
        assert "blocked by: experimental as of uv 0.11.29 - gated behind" in out
        # gate is the checkable exit condition - without it the entry is a vibe.
        assert "ready when: `uv audit` runs with no experimental warning" in out

    def test_silent_without_a_watch_section(self, capsys) -> None:
        update_versions._report_watchlist({"tools": {}})
        assert capsys.readouterr().out == ""


class TestRewriteReturnCodes:
    """--check and --apply MUST agree on an unenforceable pin."""

    def test_missing_marker_fails_check_and_apply(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        _pin_tree(tmp_path, monkeypatch, '_VERSION = "v8.30.1"\n')
        assert update_versions._check(_pin_versions()) == 1
        assert update_versions._apply(_pin_versions()) == 1

    def test_bad_pin_path_fails_check_and_apply(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        _pin_tree(tmp_path, monkeypatch)
        versions = _pin_versions(pin="gone.py")
        assert update_versions._check(versions) == 1
        assert update_versions._apply(versions) == 1

    def test_in_step_pin_is_green_everywhere(self, tmp_path: Path, monkeypatch) -> None:
        _pin_tree(tmp_path, monkeypatch)
        assert update_versions._check(_pin_versions()) == 0
        assert update_versions._apply(_pin_versions()) == 0

    def test_rewrite_counts_a_missing_marker_as_unenforceable(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        # Nothing to anchor a rewrite to, so 0 changes - and that 0 must not
        # read as success.
        _pin_tree(tmp_path, monkeypatch, '_VERSION = "v8.30.1"\n')
        assert update_versions._rewrite_to_ssot(_pin_versions(), verb="Updated") == (
            0,
            1,
        )

    def test_rewrite_pulls_a_drifted_pin_back_to_ssot(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        pin = _pin_tree(tmp_path, monkeypatch, _DRIFTED_BODY)
        assert update_versions._rewrite_to_ssot(_pin_versions(), verb="Updated") == (
            1,
            0,
        )
        assert pin.read_text(encoding="utf-8") == _PIN_BODY


class TestStableFlag:
    """`--stable` reports, and no flag defaults to `--check`."""

    def _dispatch(self, monkeypatch, argv: list[str], verb: str) -> list[str]:
        called: list[str] = []
        monkeypatch.setattr(update_versions, "_load_versions", lambda: {})
        monkeypatch.setattr(
            update_versions,
            verb,
            lambda _versions, **_kwargs: called.append(verb) or 0,
        )
        monkeypatch.setattr("sys.argv", ["update-versions.py", *argv])
        assert update_versions.main() == 0
        return called

    def test_stable_dispatches_the_report(self, monkeypatch) -> None:
        assert self._dispatch(monkeypatch, ["--stable"], "_stable") == ["_stable"]

    def test_no_flag_still_defaults_to_check(self, monkeypatch) -> None:
        assert self._dispatch(monkeypatch, [], "_check") == ["_check"]


_RESOLVER_YAML = (
    "tools:\n"
    "  plain:\n"
    "    version: v1.0.0\n"
    "    repo: o/plain\n"
    "  digested:\n"
    "    version: v1.0.0\n"
    "    repo: o/digested\n"
    "    sha256:\n"
    f"      amd64: {'a' * 64}\n"
    "  locked:\n"
    "    version: 1.0.0\n"
    "    npm: locked\n"
    "    lockfile: lock.json\n"
    "  current:\n"
    "    version: v2.0.0\n"
    "    repo: o/current\n"
    "  down:\n"
    "    version: v1.0.0\n"
    "    repo: o/down\n"
    # npm-sourced and lock-free, as the semantic-release toolchain is.
    "  tagger:\n"
    "    version: 25.0.9\n"
    "    npm: tagger\n"
    "\n"
    "runtimes:\n"
    '  python: "3.14"\n'
)

_UPSTREAM = {
    "o/plain": ("v1.1.0", "ok"),
    "o/digested": ("v1.1.0", "ok"),
    "locked": ("1.1.0", "ok"),
    "o/current": (None, "current"),
    "o/down": (None, "lookup-failed"),
    "tagger": ("25.1.0", "ok"),
}


class TestOneResolver:
    """`--stable` is the dry run of `--auto-update`: one resolver feeds both.

    Two copies of the resolution drifted before: the report missed tag_prefix
    while the update saw it, so the two disagreed about cargo-audit.
    """

    NOW = datetime(2026, 5, 28, tzinfo=UTC)

    @staticmethod
    def _upstream(monkeypatch) -> None:
        monkeypatch.setattr(
            update_versions,
            "_latest_tool_release",
            lambda spec, _now: _UPSTREAM[spec.get("repo") or spec.get("npm")],
        )
        monkeypatch.setattr(update_versions, "_gh_json", lambda _path: None)

    @staticmethod
    def _ssot(tmp_path: Path, monkeypatch) -> Path:
        (tmp_path / "workflows").mkdir()
        versions_file = tmp_path / "versions.yaml"
        versions_file.write_text(_RESOLVER_YAML, encoding="utf-8")
        monkeypatch.setattr(update_versions, "_ROOT", tmp_path)
        monkeypatch.setattr(update_versions, "_VERSIONS_FILE", versions_file)
        monkeypatch.setattr(update_versions, "_WORKFLOWS_DIR", tmp_path / "workflows")
        monkeypatch.setattr(update_versions, "_ACTIONS_DIR", tmp_path / "none")
        monkeypatch.setattr(update_versions, "_validate_locally", lambda: [])
        return versions_file

    def test_resolve_splits_writes_from_hand_bumps(self, monkeypatch) -> None:
        self._upstream(monkeypatch)
        res = update_versions._resolve(yaml.safe_load(_RESOLVER_YAML), self.NOW)
        assert res.tools == {"plain": "v1.1.0", "tagger": "25.1.0"}
        assert (res.manual, res.lookup_failures) == (2, 1)

    def test_stable_reports_the_writes_and_writes_nothing(
        self, tmp_path: Path, monkeypatch, capsys
    ) -> None:
        self._upstream(monkeypatch)
        versions_file = self._ssot(tmp_path, monkeypatch)
        assert update_versions._stable(yaml.safe_load(_RESOLVER_YAML)) == 0
        assert versions_file.read_text(encoding="utf-8") == _RESOLVER_YAML
        out = capsys.readouterr().out
        assert "2 update(s) --auto-update would write." in out
        # No release to read digests from, so the digest-pinned tool is held.
        assert (
            "o/digested: v1.0.0 -> v1.1.0 (release lookup failed -- bump by hand)"
            in out
        )

    def test_auto_update_writes_exactly_what_stable_reports(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        self._upstream(monkeypatch)
        versions_file = self._ssot(tmp_path, monkeypatch)
        before = yaml.safe_load(_RESOLVER_YAML)
        planned = update_versions._resolve(before, self.NOW)

        assert update_versions._auto_update(before) == 0

        after = yaml.safe_load(versions_file.read_text(encoding="utf-8"))
        for name, spec in before["tools"].items():
            want = planned.tools.get(name, spec["version"])
            assert after["tools"][name]["version"] == want, name

    def test_a_hand_bump_still_fails_the_drift_audit(self, monkeypatch) -> None:
        # The weekly audit must keep flagging a tool it cannot bump itself.
        self._upstream(monkeypatch)
        versions = {
            "tools": {"locked": yaml.safe_load(_RESOLVER_YAML)["tools"]["locked"]}
        }
        assert update_versions._stable(versions, fail_on_drift=True) == 1


_OLD_X64, _OLD_ARM = "a" * 64, "b" * 64
_NEW_X64, _NEW_ARM = "c" * 64, "d" * 64


def _gh_release(assets: dict[str, str | None]) -> dict:
    """A GitHub release payload: asset name -> sha256, or None for no digest."""
    return {
        "assets": [
            {"name": name, "digest": f"sha256:{digest}" if digest else None}
            for name, digest in assets.items()
        ]
    }


class TestDigestBump:
    """A digest-pinned tool bumps only with the new release's recorded sha256.

    Each pinned key is matched to its asset by digest, so the arch spelling
    (x64, amd64, x86_64) and the libc (cargo-audit's musl amd64, gnu arm64) come
    from the pin itself rather than a name template restated here.
    """

    NOW = datetime(2026, 5, 28, tzinfo=UTC)
    SPEC = {
        "version": "v8.30.1",
        "repo": "gitleaks/gitleaks",
        "sha256": {"x64": _OLD_X64, "arm64": _OLD_ARM},
    }

    @staticmethod
    def _api(monkeypatch, releases: dict[str, dict]) -> list[str]:
        asked: list[str] = []

        def _fake(path: str) -> object:
            asked.append(path)
            return releases.get(path)

        monkeypatch.setattr(update_versions, "_gh_json", _fake)
        return asked

    @staticmethod
    def _gitleaks(new_arm: str | None = _NEW_ARM) -> dict[str, dict]:
        return {
            "/repos/gitleaks/gitleaks/releases/tags/v8.30.1": _gh_release(
                {
                    "gitleaks_8.30.1_darwin_x64.tar.gz": "e" * 64,
                    "gitleaks_8.30.1_linux_x64.tar.gz": _OLD_X64,
                    "gitleaks_8.30.1_linux_arm64.tar.gz": _OLD_ARM,
                }
            ),
            "/repos/gitleaks/gitleaks/releases/tags/v8.31.0": _gh_release(
                {
                    "gitleaks_8.31.0_linux_x64.tar.gz": _NEW_X64,
                    "gitleaks_8.31.0_linux_arm64.tar.gz": new_arm,
                }
            ),
        }

    def test_each_key_carries_across_to_the_new_release(self, monkeypatch) -> None:
        self._api(monkeypatch, self._gitleaks())
        assert update_versions._bumped_digests(self.SPEC, "v8.31.0") == (
            {"x64": _NEW_X64, "arm64": _NEW_ARM},
            "",
        )

    def test_one_missing_digest_holds_the_whole_tool(self, monkeypatch) -> None:
        self._api(monkeypatch, self._gitleaks(new_arm=None))
        digests, why = update_versions._bumped_digests(self.SPEC, "v8.31.0")
        assert digests is None
        assert "gitleaks_8.31.0_linux_arm64.tar.gz" in why

    def test_a_pin_off_github_is_held(self, monkeypatch) -> None:
        # helm: the tarballs come from get.helm.sh, so no release asset carries
        # the pinned digest and nothing can be carried across.
        self._api(
            monkeypatch,
            {
                "/repos/helm/helm/releases/tags/v4.3.0": _gh_release({}),
                "/repos/helm/helm/releases/tags/v4.4.0": _gh_release({}),
            },
        )
        spec = {"version": "v4.3.0", "repo": "helm/helm", "sha256": {"amd64": "f" * 64}}
        digests, why = update_versions._bumped_digests(spec, "v4.4.0")
        assert digests is None
        assert "pinned amd64 digest" in why

    def test_unreachable_release_is_held(self, monkeypatch) -> None:
        self._api(monkeypatch, {})
        assert update_versions._bumped_digests(self.SPEC, "v8.31.0") == (
            None,
            "release lookup failed",
        )

    def test_a_tags_only_repo_is_held_without_asking_for_releases(
        self, monkeypatch
    ) -> None:
        # rustup tags releases but cuts no GitHub Release, so there are no asset
        # digests to read and the lookup would only 404.
        asked = self._api(monkeypatch, {})
        spec = {
            "version": "1.29.1",
            "repo": "rust-lang/rustup",
            "release_source": "tags",
            "sha256": {"x86_64": _OLD_X64},
        }
        assert update_versions._bumped_digests(spec, "1.29.2") == (
            None,
            "no GitHub release to read digests from",
        )
        assert asked == []

    def test_the_shipped_bake_pins_go_to_a_hand_bump(self, monkeypatch) -> None:
        # nvm releases carry no assets, so no digest can be carried across.
        tools = update_versions._load_versions()["tools"]
        nvm = tools["nvm"]
        self._api(
            monkeypatch,
            {
                f"/repos/nvm-sh/nvm/releases/tags/{nvm['version']}": _gh_release({}),
                "/repos/nvm-sh/nvm/releases/tags/v9.9.9": _gh_release({}),
            },
        )
        digests, why = update_versions._bumped_digests(nvm, "v9.9.9")
        assert digests is None
        assert "pinned script digest" in why
        digests, why = update_versions._bumped_digests(tools["rustup"], "9.9.9")
        assert digests is None
        assert why == "no GitHub release to read digests from"

    def test_monorepo_tag_is_one_path_segment(self, monkeypatch) -> None:
        # cargo-audit tags as `cargo-audit/vX`; unencoded, the slash splits the
        # API path and the lookup 404s.
        asked = self._api(
            monkeypatch,
            {
                "/repos/rustsec/rustsec/releases/tags/cargo-audit%2Fv0.22.2": (
                    _gh_release(
                        {"cargo-audit-x86_64-unknown-linux-musl-v0.22.2.tgz": _OLD_X64}
                    )
                ),
                "/repos/rustsec/rustsec/releases/tags/cargo-audit%2Fv0.22.3": (
                    _gh_release(
                        {"cargo-audit-x86_64-unknown-linux-musl-v0.22.3.tgz": _NEW_X64}
                    )
                ),
            },
        )
        spec = {
            "version": "v0.22.2",
            "repo": "rustsec/rustsec",
            "tag_prefix": "cargo-audit/",
            "sha256": {"amd64": _OLD_X64},
        }
        assert update_versions._bumped_digests(spec, "v0.22.3") == (
            {"amd64": _NEW_X64},
            "",
        )
        assert len(asked) == 2

    def test_an_asset_name_without_the_version_keeps_its_name(
        self, monkeypatch
    ) -> None:
        # hadolint ships `hadolint-linux-x86_64` under every tag.
        self._api(
            monkeypatch,
            {
                "/repos/hadolint/hadolint/releases/tags/v2.15.1": _gh_release(
                    {"hadolint-linux-x86_64": _OLD_X64}
                ),
                "/repos/hadolint/hadolint/releases/tags/v2.16.0": _gh_release(
                    {"hadolint-linux-x86_64": _NEW_X64}
                ),
            },
        )
        spec = {
            "version": "v2.15.1",
            "repo": "hadolint/hadolint",
            "sha256": {"x86_64": _OLD_X64},
        }
        assert update_versions._bumped_digests(spec, "v2.16.0") == (
            {"x86_64": _NEW_X64},
            "",
        )

    def test_auto_update_writes_version_and_digests_together(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        self._api(monkeypatch, self._gitleaks())
        monkeypatch.setattr(
            update_versions, "_latest_tool_release", lambda _s, _n: ("v8.31.0", "ok")
        )
        ssot = (
            "tools:\n"
            "  gitleaks:\n"
            "    version: v8.30.1\n"
            "    repo: gitleaks/gitleaks\n"
            "    sha256:\n"
            "      # x64 is what upstream calls amd64.\n"
            f"      x64: {_OLD_X64}\n"
            f"      arm64: {_OLD_ARM}\n"
            "  hadolint:\n"
            "    version: v2.15.1\n"
            "    sha256:\n"
            f"      x64: {_OLD_X64}\n"
        )
        versions_file = tmp_path / "versions.yaml"
        versions_file.write_text(ssot, encoding="utf-8")
        (tmp_path / "workflows").mkdir()
        monkeypatch.setattr(update_versions, "_ROOT", tmp_path)
        monkeypatch.setattr(update_versions, "_VERSIONS_FILE", versions_file)
        monkeypatch.setattr(update_versions, "_WORKFLOWS_DIR", tmp_path / "workflows")
        monkeypatch.setattr(update_versions, "_ACTIONS_DIR", tmp_path / "none")
        monkeypatch.setattr(update_versions, "_validate_locally", lambda: [])

        assert update_versions._auto_update(yaml.safe_load(ssot)) == 0

        text = versions_file.read_text(encoding="utf-8")
        tools = yaml.safe_load(text)["tools"]
        assert tools["gitleaks"]["version"] == "v8.31.0"
        assert tools["gitleaks"]["sha256"] == {"x64": _NEW_X64, "arm64": _NEW_ARM}
        assert "      # x64 is what upstream calls amd64.\n" in text
        # hadolint has no repo, so it is reported and left exactly as it was.
        assert tools["hadolint"] == {"version": "v2.15.1", "sha256": {"x64": _OLD_X64}}

    def test_a_write_that_misses_a_digest_is_reverted(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        # Flow-style sha256 defeats the line editor: the version would move and
        # the old digest stay, so the update must undo itself.
        self._api(monkeypatch, self._gitleaks())
        monkeypatch.setattr(
            update_versions, "_latest_tool_release", lambda _s, _n: ("v8.31.0", "ok")
        )
        ssot = (
            "tools:\n"
            "  gitleaks:\n"
            "    version: v8.30.1\n"
            "    repo: gitleaks/gitleaks\n"
            f"    sha256: {{x64: {_OLD_X64}, arm64: {_OLD_ARM}}}\n"
        )
        versions_file = tmp_path / "versions.yaml"
        versions_file.write_text(ssot, encoding="utf-8")
        (tmp_path / "workflows").mkdir()
        monkeypatch.setattr(update_versions, "_ROOT", tmp_path)
        monkeypatch.setattr(update_versions, "_VERSIONS_FILE", versions_file)
        monkeypatch.setattr(update_versions, "_WORKFLOWS_DIR", tmp_path / "workflows")
        monkeypatch.setattr(update_versions, "_ACTIONS_DIR", tmp_path / "none")
        monkeypatch.setattr(update_versions, "_validate_locally", lambda: [])

        assert update_versions._auto_update(yaml.safe_load(ssot)) == 1
        assert versions_file.read_text(encoding="utf-8") == ssot

    def test_the_shipped_lychee_entry_finds_its_prefixed_tags(
        self, monkeypatch
    ) -> None:
        # lychee moved from `vX.Y.Z` to `lychee-vX.Y.Z` at 0.16, so without
        # tag_prefix the newest parseable tag is v0.15.1 and the pin reads as
        # current forever.
        spec = dict(update_versions._load_versions()["tools"]["lychee"])
        spec["version"] = "0.24.2"
        monkeypatch.setattr(
            update_versions,
            "_gh_json",
            lambda _path: [
                _rel("lychee-v0.25.0", 20),
                _rel("lychee-lib-v0.25.0", 20),
                _rel("v0.15.1", 900),
            ],
        )
        assert update_versions._latest_tool_release(spec, self.NOW) == (
            "0.25.0",
            "ok",
        )


class TestRuntimeDrift:
    """The runtime drift report: reads upstream, writes nothing, never fails."""

    TODAY = date(2026, 10, 9)
    SSOT = {"runtimes": {"python": {"version": "3.14"}, "node": "24", "llvm": "23"}}
    SCHEDULE = {
        "v22": {"lts": "2024-10-29", "maintenance": "2025-10-21"},
        "v23": {"maintenance": "2025-04-01"},
        "v24": {"lts": "2025-10-28", "maintenance": "2026-10-20"},
        "v26": {"lts": "2026-10-28", "maintenance": "2027-10-20"},
    }

    def _upstream(self, monkeypatch, *, llvm_tags=("llvmorg-23.1.3",), down=False):
        releases = [
            {"tag_name": tag, "prerelease": "rc" in tag, "draft": False}
            for tag in llvm_tags
        ]
        monkeypatch.setattr(update_versions, "_gh_json", lambda _p: releases or None)

        def opener(*_a, **_k):
            if down:
                raise OSError("unreachable")
            return io.BytesIO(json.dumps(self.SCHEDULE).encode())

        monkeypatch.setattr(update_versions.urllib.request, "urlopen", opener)

    def _levels(self):
        out = update_versions._runtime_drift(self.SSOT, self.TODAY)
        return {m.split(":")[0]: lvl for lvl, m in out}

    def test_no_drift(self, monkeypatch) -> None:
        self._upstream(monkeypatch)
        assert self._levels() == {"python": "skipped", "node": "ok", "llvm": "ok"}

    def test_llvm_behind_the_latest_major(self, monkeypatch) -> None:
        self._upstream(monkeypatch, llvm_tags=("llvmorg-24.1.0", "llvmorg-23.1.3"))
        assert self._levels()["llvm"] == "drift"

    def test_release_candidate_is_not_the_latest(self, monkeypatch) -> None:
        self._upstream(monkeypatch, llvm_tags=("llvmorg-24.1.0-rc1", "llvmorg-23.1.3"))
        assert self._levels()["llvm"] == "ok"

    def test_node_behind_the_active_lts(self, monkeypatch) -> None:
        self._upstream(monkeypatch)
        out = update_versions._runtime_drift(self.SSOT, date(2026, 11, 1))
        assert ("drift", "node: 24 but latest LTS is 26") in out

    @pytest.mark.parametrize(
        ("pinned", "level"), [("24.13", "ok"), ("22.13", "drift"), ("2.4", "drift")]
    )
    def test_a_minor_pin_is_checked_on_its_major(
        self, monkeypatch, pinned: str, level: str
    ) -> None:
        self._upstream(monkeypatch)
        ssot = {"runtimes": {"node-tagger": {"version": pinned}}}
        assert update_versions._runtime_drift(ssot, self.TODAY)[0][0] == level

    def test_gap_between_lts_lines_is_still_checked(self, monkeypatch) -> None:
        # v24 enters maintenance 2026-10-20, v26 enters LTS 2026-10-28.
        self._upstream(monkeypatch)
        out = update_versions._runtime_drift(self.SSOT, date(2026, 10, 24))
        assert ("ok", "node: 24 (matches latest LTS)") in out

    def test_unreachable_is_not_a_pass(self, monkeypatch) -> None:
        self._upstream(monkeypatch, llvm_tags=(), down=True)
        levels = self._levels()
        assert levels["llvm"] == levels["node"] == "unchecked"

    def test_report_warns_on_drift_and_writes_nothing(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        self._upstream(monkeypatch, llvm_tags=("llvmorg-24.1.0",))
        warned: list[str] = []
        monkeypatch.setattr(update_versions, "warn", warned.append)
        monkeypatch.setattr(update_versions, "info", lambda _m: None)
        monkeypatch.chdir(tmp_path)
        assert update_versions._report_runtime_drift(self.SSOT, self.TODAY) == 1
        assert warned == ["runtime llvm: 23 but latest llvm-project release is 24"]
        assert list(tmp_path.iterdir()) == []

    GO_DL = [
        {"version": "go1.27.2", "stable": True},
        {"version": "go1.26.8", "stable": True},
    ]

    def _go(self, monkeypatch, releases=None, *, down=False) -> None:
        def opener(*_a, **_k):
            if down:
                raise OSError("unreachable")
            return io.BytesIO(json.dumps(releases or self.GO_DL).encode())

        monkeypatch.setattr(update_versions.urllib.request, "urlopen", opener)

    def test_go_behind_go_dev_stable(self, monkeypatch) -> None:
        self._go(monkeypatch)
        out = update_versions._runtime_drift(
            {"runtimes": {"go": {"version": "1.27.1"}}}, self.TODAY
        )
        assert out == [("drift", "go: 1.27.1 but go.dev stable is 1.27.2")]

    def test_go_matches_go_dev_stable(self, monkeypatch) -> None:
        self._go(monkeypatch)
        out = update_versions._runtime_drift(
            {"runtimes": {"go": {"version": "1.27.2"}}}, self.TODAY
        )
        assert out == [("ok", "go: 1.27.2 (matches go.dev stable)")]

    def test_go_unreachable_is_not_a_pass(self, monkeypatch) -> None:
        self._go(monkeypatch, down=True)
        [(level, _msg)] = update_versions._runtime_drift(
            {"runtimes": {"go": {"version": "1.27.1"}}}, self.TODAY
        )
        assert level == "unchecked"

    def test_go_release_candidate_is_not_stable(self, monkeypatch) -> None:
        self._go(
            monkeypatch,
            [{"version": "go1.28rc1", "stable": False}, *self.GO_DL],
        )
        assert update_versions._latest_go() == "1.27.2"

    def test_stable_stays_zero_on_drift(self, monkeypatch) -> None:
        self._upstream(monkeypatch, llvm_tags=("llvmorg-24.1.0",))
        monkeypatch.setattr(
            update_versions, "_resolve", lambda *_a: update_versions._Resolution()
        )
        monkeypatch.setattr(update_versions, "warn", lambda _m: None)
        monkeypatch.setattr(update_versions, "info", lambda _m: None)
        assert update_versions._stable(self.SSOT, fail_on_drift=True) == 0
