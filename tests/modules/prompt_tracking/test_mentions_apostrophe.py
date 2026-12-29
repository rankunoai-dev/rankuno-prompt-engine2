"""An apostrophe in a brand term matches any apostrophe an engine prints (ADR 0033).

Found on real captures: ChatGPT wrote `Flynn’s` where the project listed
`Flynn's`, and seven of sixteen answers naming the client were stored as not
naming it.
"""

from __future__ import annotations

import re

import pytest

from src.modules.prompt_tracking.mentions import CLIENT, detect_mentions, term_regex
from src.modules.prompt_tracking.schemas import ClientProfile
from src.modules.reporting.workbook import _pattern

PROFILE = ClientProfile(
    brand_name="Flynn's",
    aliases=["Flynn's Office Solutions"],
    domains=["flynns.com"],
    competitor_names=["Atlantic, Tomorrow\u2019s Office"],
    competitor_domains=["tomorrowsoffice.com"],
    lob="Copier Leasing NYC",
    seed_keywords=["copier leasing"],
)


@pytest.mark.parametrize("mark", ["'", "\u2019", "\u2018", "\u02bc"])
def test_the_client_is_found_whichever_apostrophe_the_engine_prints(mark: str) -> None:
    text = f"Flynn{mark}s Office Solutions is an authorised Xerox agent in Manhattan."
    found = detect_mentions(text, PROFILE)
    assert [m.entity for m in found] == [CLIENT]
    assert found[0].snippet == text  # the sentence is stored as the engine wrote it


def test_a_term_configured_with_a_curly_apostrophe_matches_a_straight_one() -> None:
    found = detect_mentions("Try Atlantic, Tomorrow's Office for leases.", PROFILE)
    assert [m.entity for m in found] == ["Atlantic, Tomorrow\u2019s Office"]


def test_word_boundaries_and_escaping_still_hold() -> None:
    assert detect_mentions("The Flynnsworth report says nothing.", PROFILE) == []
    assert re.fullmatch(term_regex("A+B (NY)"), "A+B (NY)")
    assert not re.fullmatch(term_regex("A.B"), "AxB")


def test_the_workbook_highlighter_uses_the_same_rule() -> None:
    pattern = _pattern(("Flynn's",))
    assert pattern is not None
    assert pattern.search("Ask Flynn\u2019s today")
