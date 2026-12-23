# Project:   HyperI CI
# File:      src/hyperi_ci/badges.py
# Purpose:   The README badge row init writes between the BADGES markers
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""The README badge row ``init`` writes and refreshes.

One row of flat shields in a fixed order: CI status, version, licence, then
toolchain floor and docs.rs for a library. A private repo gets the CI status
badge alone, because a
shields.io badge reads the repo's public metadata and shows nothing useful
for a private one. The row sits between :data:`START` and :data:`END`, so a
refresh replaces it and touches nothing else in the README.
"""

import re
from dataclasses import dataclass

START = "<!-- BADGES:START -->"
END = "<!-- BADGES:END -->"
_SHIELDS = "https://img.shields.io"
_BLOCK = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
_H1 = re.compile(r"^# .*$", re.MULTILINE)

# Registry badges, by language: (version path, registry page).
_REGISTRY = {
    "rust": ("crates/v", "https://crates.io/crates"),
    "python": ("pypi/v", "https://pypi.org/project"),
    "typescript": ("npm/v", "https://www.npmjs.com/package"),
}


@dataclass(frozen=True, slots=True)
class RepoFacts:
    """What the badge row depends on.

    Attributes:
        owner: GitHub owner, e.g. ``hyperi-io``.
        repo: GitHub repository name.
        public: The repo is public.
        language: hyperi-ci's language name.
        library: The repo ships a library rather than an app.
        package: The registry package name, empty when it publishes none.
        license_id: The SPDX id of the repo's LICENSE file, empty when unknown.

    """

    owner: str
    repo: str
    public: bool
    language: str
    library: bool
    package: str = ""
    license_id: str = ""


def _badge(alt: str, image: str, link: str) -> str:
    return f"[![{alt}]({image})]({link})"


def badges(facts: RepoFacts) -> list[str]:
    """Return the badges for ``facts``, in order."""
    slug = f"{facts.owner}/{facts.repo}"
    home = f"https://github.com/{slug}"
    row = [
        _badge(
            "CI",
            f"{home}/actions/workflows/ci.yml/badge.svg?branch=main",
            f"{home}/actions/workflows/ci.yml",
        )
    ]
    if not facts.public:
        return row

    registry = _REGISTRY.get(facts.language)
    if facts.package and registry:
        path, page = registry
        row.append(
            _badge(
                "Version",
                f"{_SHIELDS}/{path}/{facts.package}",
                f"{page}/{facts.package}",
            )
        )
    else:
        row.append(
            _badge("Release", f"{_SHIELDS}/github/v/release/{slug}", f"{home}/releases")
        )
    # GitHub can't identify BUSL, so github/license has no name to show for it.
    licence = (
        "badge/license-BUSL--1.1-blue"
        if facts.license_id == "BUSL-1.1"
        else f"github/license/{slug}"
    )
    row.append(_badge("Licence", f"{_SHIELDS}/{licence}", f"{home}/blob/main/LICENSE"))
    if facts.library and facts.language == "rust" and facts.package:
        crate = f"https://crates.io/crates/{facts.package}"
        row.append(_badge("MSRV", f"{_SHIELDS}/crates/msrv/{facts.package}", crate))
        row.append(
            _badge(
                "docs.rs",
                f"{_SHIELDS}/docsrs/{facts.package}",
                f"https://docs.rs/{facts.package}",
            )
        )
    elif facts.library and facts.language == "python":
        toml = f"https://raw.githubusercontent.com/{slug}/main/pyproject.toml"
        row.append(
            _badge(
                "Python",
                f"{_SHIELDS}/python/required-version-toml?tomlFilePath={toml}",
                f"{home}/blob/main/pyproject.toml",
            )
        )
    return row


def render(facts: RepoFacts) -> str:
    """Return the marked block holding the badge row."""
    return f"{START}\n{' '.join(badges(facts))}\n{END}"


def unmarked_row(readme: str) -> bool:
    """Return True when a badge line sits before the first ``## `` heading, unmarked."""
    if _BLOCK.search(readme):
        return False
    for line in readme.splitlines():
        if line.startswith("## "):
            return False
        if line.lstrip().startswith("[!["):
            return True
    return False


def refresh(readme: str, block: str) -> str:
    """Put ``block`` into ``readme``.

    Replaces an existing marked block, else goes under the first ``# `` heading,
    else at the top.
    """
    if _BLOCK.search(readme):
        return _BLOCK.sub(lambda _m: block, readme, count=1)
    heading = _H1.search(readme)
    if heading is None:
        return f"{block}\n\n{readme}" if readme else f"{block}\n"
    at = heading.end()
    rest = readme[at:].lstrip("\n")
    tail = f"\n\n{rest}" if rest else "\n"
    return f"{readme[:at]}\n\n{block}{tail}"
