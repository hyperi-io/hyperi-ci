# Project:   HyperI CI
# File:      tests/unit/test_license_move.py
# Purpose:   Naming a licence text, and deciding when a licence is changing
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Naming a licence text, and deciding when a licence is changing."""

import re
import textwrap
from pathlib import Path

import pytest

from hyperi_ci import classification
from hyperi_ci.license_move import Move, decide, recognise
from hyperi_ci.license_rules import LicenseChoiceError, load_rules, spdx_text

RULES = load_rules()
APACHE = spdx_text("Apache-2.0") or ""
MIT = (spdx_text("MIT") or "").replace(
    "<year> <copyright holders>", "2025-2026 HYPERI PTY LIMITED"
)
BUSL = (Path(__file__).parents[2] / "LICENSE").read_text(encoding="utf-8")
TERMS, END, APPENDIX = APACHE.partition("END OF TERMS AND CONDITIONS")


def _wrapped(text, width):
    paragraphs = (" ".join(part.split()) for part in text.split("\n\n"))
    return "\n\n".join(textwrap.fill(part, width) for part in paragraphs)


def _swapped(text):
    second = text.index("2. Grant of Copyright")
    third, fourth = text.index("3. Grant of Patent"), text.index("4. Redistribution")
    return text[:second] + text[third:fourth] + text[second:third] + text[fourth:]


_KNOWN = {
    "apache": (APACHE, "Apache-2.0"),
    "apache with no appendix": (TERMS + END + "\n", "Apache-2.0"),
    "apache with CRLF and tabs": (
        APACHE.replace("\n", "\r\n").replace("   ", "\t"),
        "Apache-2.0",
    ),
    "apache with curly quotes": (
        re.sub(r'"([^"]*)"', "\u201c\\1\u201d", APACHE),
        "Apache-2.0",
    ),
    "apache as a markdown quote": (
        "".join(f"> {line}\n" for line in APACHE.splitlines()),
        "Apache-2.0",
    ),
    "apache with a BOM": ("\ufeff" + APACHE, "Apache-2.0"),
    "mit": (MIT, "MIT"),
    "mit wrapped": (_wrapped(MIT, 60), "MIT"),
    "busl": (BUSL, "BUSL-1.1"),
}

_EDITED = {
    "warranty clause cut": re.sub(
        r"(?s)7\. Disclaimer of Warranty.*?(?=8\. Limitation)", "", APACHE
    ),
    "clauses swapped": _swapped(APACHE),
    "a number changed": APACHE.replace("(50%)", "(51%)"),
    "a not dropped": APACHE.replace("do not modify the License", "do modify it"),
    "a rider after the terms": TERMS + END + "\n\nNo commercial use.\n" + APPENDIX,
    "a rider at the end": APACHE + "\nNo commercial use.\n",
    "a rider in front": "No commercial use.\n\n" + APACHE,
    "a word added": MIT.replace("free of charge", "free of charge for research"),
    "a rider on our line": MIT.replace("LIMITED", "LIMITED. No commercial use."),
    "a second holder": MIT.replace("LIMITED", "LIMITED\nCopyright (c) 2024 Someone"),
    "a look-alike letter": MIT.replace("free of", "fr\u0435e of"),
    "a hidden character": MIT.replace("free of", "f\u200bree of"),
    "a changed BUSL word": BUSL.replace("Business Source", "Business Open", 1),
    "nothing": "",
    "our line alone": "Copyright (c) 2026 HYPERI PTY LIMITED\n",
}


@pytest.mark.parametrize("name", _KNOWN)
def test_layout_never_changes_which_licence_a_text_is(name):
    text, licence = _KNOWN[name]
    assert recognise(text, RULES.policy) == licence


@pytest.mark.parametrize("name", _EDITED)
def test_a_text_with_other_words_is_unknown(name):
    # The edit must have hit something, or this proves nothing.
    assert _EDITED[name] not in (APACHE, MIT, BUSL)
    assert recognise(_EDITED[name], RULES.policy) is None


@pytest.mark.parametrize("case", RULES.cases, ids=str)
def test_every_case_in_the_policy_gets_its_answer(case):
    has, to, named, move = case
    assert decide(has, to, RULES.policy, named=named) == move


def test_only_a_licence_that_stays_or_starts_closed_needs_nobody():
    free = {move for move in Move if not move.needs_user}
    assert free == {Move.SAME, Move.FIRST_CLOSED}


def test_the_policy_covers_every_class_with_licences_it_knows():
    named = {licence for allowed in RULES.classes.values() for licence in allowed}
    assert named <= set(RULES.licenses)
    assert set(RULES.classes) | RULES.reported_classes >= set(classification.CANONICAL)
    assert not set(RULES.classes) & RULES.reported_classes


@pytest.mark.parametrize(
    ("class_name", "chosen", "has", "wants"),
    [
        ("general-oss", "", None, "Apache-2.0"),
        ("general-oss", "", "MIT", "MIT"),
        ("general-oss", "Apache-2.0", "MIT", "Apache-2.0"),
        ("general-oss", "", "BUSL-1.1", "Apache-2.0"),
        ("product", "", "FSL-1.1-ALv2", "BUSL-1.1"),
        ("internal", "", "unknown text", "LicenseRef-HyperI-Proprietary"),
    ],
)
def test_the_licence_a_repo_should_have(class_name, chosen, has, wants):
    assert RULES.wanted(class_name, chosen, has) == wants


def test_a_class_cannot_choose_a_licence_it_may_not_take():
    with pytest.raises(LicenseChoiceError, match="Apache-2.0"):
        RULES.wanted("product", "Apache-2.0", "BUSL-1.1")
