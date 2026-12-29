"""Which keyword a prompt's demand belongs to, and what is on file for it."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.modules.enrichment.keywords import MAX_PHRASE_CHARS, candidates, lookup_phrase, resolve
from src.modules.enrichment.schemas import KeywordVolume, LookupOutcome, PromptRef

NOW = datetime(2026, 12, 28, 9, tzinfo=UTC)
QUESTION = "Which triple quadrupole should I buy for pesticide residue analysis?"
OWN = "which triple quadrupole should i buy for pesticide residue analysis"
SEED = "mass spectrometry"


def vol(keyword: str, volume: int | None) -> KeywordVolume:
    """A stored lookup; `None` is the vendor saying it has no data."""
    return KeywordVolume(
        keyword=keyword,
        database="us",
        status=LookupOutcome.NO_DATA if volume is None else LookupOutcome.OK,
        search_volume=volume or 0,
        fetched_at=NOW,
    )


def on_file(*rows: KeywordVolume) -> dict[str, KeywordVolume]:
    return {row.keyword: row for row in rows}


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("Which is better: LC-MS/MS or GC-MS?", "which is better lc-ms/ms or gc-ms"),
        ("Flynn\u2019s copier lease near me", "flynn's copier lease near me"),
        ("  Copier   Leasing\tNYC ", "copier leasing nyc"),
        ("C++ vs C# \u2014 which; first?", "c++ vs c# which first"),
        ("What is the price of a 3.5 L pump (2026)?", "what is the price of a 3.5 l pump 2026"),
        ("sciex.com reviews.", "sciex.com reviews"),
        ("R&D spend_per head", "r&d spend per head"),
        ("\u201cbest\u201d CRM\u2026 for SMBs!", "best crm for smbs"),
        ("-- what's 'this' -", "what's this"),
        ("\uff26\uff35\uff2c\uff2c width", "full width"),
        ("?!", ""),
        ("", ""),
    ],
)
def test_a_phrase_is_looked_up_the_way_it_would_be_typed(text: str, phrase: str) -> None:
    assert lookup_phrase(text) == phrase


@pytest.mark.parametrize("text", ["a;b", "one; two ;three", ";", "x\u037ey"])
def test_a_lookup_phrase_never_carries_the_vendor_column_separator(text: str) -> None:
    assert ";" not in lookup_phrase(text)


def test_a_search_query_has_one_candidate_itself() -> None:
    prompt = PromptRef("p1", "Copier Leasing NYC", core_keyword="copier leasing nyc")
    assert candidates(prompt) == [("copier leasing nyc", "prompt")]


def test_a_question_is_tried_as_itself_then_as_its_core_keyword() -> None:
    prompt = PromptRef("p1", QUESTION, core_keyword="Mass Spectrometry")
    assert candidates(prompt) == [(OWN, "prompt"), (SEED, "seed")]


def test_a_text_no_vendor_could_index_is_not_a_candidate() -> None:
    prompt = PromptRef("p1", "word " * MAX_PHRASE_CHARS, core_keyword=SEED)
    assert candidates(prompt) == [(SEED, "seed")]


def test_an_assigned_keyword_is_the_only_candidate() -> None:
    prompt = PromptRef("p1", QUESTION, core_keyword=SEED)
    assert candidates(prompt, "Triple Quadrupole Mass Spectrometer") == [
        ("triple quadrupole mass spectrometer", "mapped")
    ]
    # A ruling that normalises to nothing leaves no candidate, not the automatic ones.
    assert candidates(prompt, "?!") == []


def test_the_prompts_own_text_wins_when_it_has_a_volume() -> None:
    prompt = PromptRef("p1", QUESTION, core_keyword=SEED)
    found = resolve(prompt, on_file(vol(OWN, 70), vol(SEED, 40_000)))
    assert (found.keyword, found.source, found.status) == (OWN, "prompt", "known")
    assert found.search_volume == 70
    assert found.fetched_at == NOW


def test_the_core_keyword_stands_in_once_the_text_is_known_to_have_none() -> None:
    prompt = PromptRef("p1", QUESTION, core_keyword=SEED)
    found = resolve(prompt, on_file(vol(OWN, None), vol(SEED, 40_000)))
    assert (found.keyword, found.source, found.search_volume) == (SEED, "seed", 40_000)


def test_the_core_keyword_does_not_stand_in_while_the_text_is_unasked() -> None:
    prompt = PromptRef("p1", QUESTION, core_keyword=SEED)
    found = resolve(prompt, on_file(vol(SEED, 40_000)))
    assert (found.keyword, found.status, found.search_volume) == (OWN, "not_looked_up", None)


def test_a_volume_of_zero_is_not_a_volume() -> None:
    prompt = PromptRef("p1", QUESTION, core_keyword=SEED)
    found = resolve(prompt, on_file(vol(OWN, 0), vol(SEED, 40_000)))
    assert (found.keyword, found.source) == (SEED, "seed")


def test_no_data_anywhere_is_no_data_under_the_last_keyword_tried() -> None:
    prompt = PromptRef("p1", QUESTION, core_keyword=SEED)
    found = resolve(prompt, on_file(vol(OWN, None), vol(SEED, None)))
    assert (found.keyword, found.source, found.status) == (SEED, "seed", "no_data")
    assert found.search_volume is None


def test_the_volume_the_pipeline_stored_needs_no_lookup() -> None:
    prompt = PromptRef("p1", QUESTION, core_keyword="Triple Quad", stored_volume=1900)
    found = resolve(prompt, {})
    assert (found.keyword, found.source, found.status) == ("triple quad", "pipeline", "known")
    assert found.search_volume == 1900
    assert found.fetched_at is None


def test_an_assigned_keyword_overrides_the_pipelines_volume() -> None:
    prompt = PromptRef("p1", QUESTION, core_keyword="Triple Quad", stored_volume=1900)
    pending = resolve(prompt, {}, mapped="LC-MS system")
    assert (pending.keyword, pending.source, pending.status) == (
        "lc-ms system",
        "mapped",
        "not_looked_up",
    )
    known = resolve(prompt, on_file(vol("lc-ms system", 880)), mapped="LC-MS system")
    assert (known.status, known.search_volume) == ("known", 880)
    # And when the vendor has nothing for it, the answer is "no data", not the seed.
    none = resolve(prompt, on_file(vol("lc-ms system", None), vol(SEED, 9)), mapped="LC-MS system")
    assert (none.status, none.search_volume) == ("no_data", None)


def test_a_prompt_with_nothing_to_look_up_is_no_data() -> None:
    found = resolve(PromptRef("p1", "?!", core_keyword=""), {})
    assert (found.keyword, found.source, found.status) == ("", "", "no_data")
