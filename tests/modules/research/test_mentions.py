"""Mention sentences read again from stored text, with rulings applied (ADR 0037)."""

from __future__ import annotations

from datetime import UTC, datetime

from src.modules.prompt_tracking.mentions import CLIENT
from src.modules.prompt_tracking.schemas import ClientProfile
from src.modules.research.matrix import entities_for
from src.modules.research.mentions import mentions_in, samples_with_mentions
from src.modules.research.schemas import BrandDecision, DecisionStatus
from tests.modules.research.conftest import make_sample

AT = datetime(2026, 12, 29, 9, tzinfo=UTC)
ACME = ClientProfile(
    brand_name="Acme",
    aliases=["Acme Labs"],
    domains=["acme.com"],
    competitor_domains=["rival.com"],
    competitor_names=["Rival"],
    lob="Widgets",
    seed_keywords=["widgets"],
)


def ruling(
    name: str, status: DecisionStatus, *, terms: list[str] | None = None, into: str | None = None
) -> BrandDecision:
    return BrandDecision(
        project_id="p1",
        brand_key=name.casefold(),
        name=name,
        status=status,
        merged_into=into,
        terms=terms or [],
        decided_at=AT,
    )


NORTHWIND = ruling("Northwind Labs", DecisionStatus.RIVAL, terms=["Northwind Labs", "Northwind"])
NW_ALIAS = ruling("NW Labs", DecisionStatus.ALIAS, into="northwind labs")
OWN_ALIAS = ruling("Acme Scientific", DecisionStatus.ALIAS, into=CLIENT)
RULINGS = [NORTHWIND, NW_ALIAS, OWN_ALIAS]

TEXT = (
    "**Acme Labs** makes widgets. Rival is cheaper than Acme. "
    "Northwind Labs is the premium choice. NW Labs also sells gears. "
    "Acme Scientific was renamed in 2020. See https://northwind.example/acme for more. "
    "Nobody mentioned here."
)


def found(text: str, rulings: list[BrandDecision]) -> list[tuple[str, str, str]]:
    return [(m.entity, m.term, m.snippet) for m in mentions_in(text, entities_for(ACME, rulings))]


def test_a_configured_project_is_read_as_capture_reads_it() -> None:
    assert found(TEXT, []) == [
        (CLIENT, "Acme Labs", "Acme Labs makes widgets."),
        # Within a sentence the longer spelling is tried, and so reported, first.
        ("Rival", "Rival", "Rival is cheaper than Acme."),
        (CLIENT, "Acme", "Rival is cheaper than Acme."),
        # Before any ruling, "Acme Scientific" is still a sentence naming Acme.
        (CLIENT, "Acme", "Acme Scientific was renamed in 2020."),
    ]


def test_an_accepted_rival_and_its_other_spellings_are_one_brand() -> None:
    got = found(TEXT, RULINGS)
    northwind = [(term, snippet) for entity, term, snippet in got if entity == "Northwind Labs"]
    assert northwind == [
        ("Northwind Labs", "Northwind Labs is the premium choice."),
        ("NW Labs", "NW Labs also sells gears."),
    ]
    # An alias of the client is the client, reported under the spelling used.
    assert (CLIENT, "Acme Scientific", "Acme Scientific was renamed in 2020.") in got
    assert {entity for entity, _, _ in got} == {CLIENT, "Rival", "Northwind Labs"}


def test_one_sentence_gives_one_mention_per_brand_whatever_it_repeats() -> None:
    got = found("Northwind Labs, or Northwind for short, beats NW Labs of old.", RULINGS)
    assert got == [
        (
            "Northwind Labs",
            "Northwind Labs",
            "Northwind Labs, or Northwind for short, beats NW Labs of old.",
        )
    ]


def test_a_brand_inside_a_web_address_is_not_said() -> None:
    assert (
        found("See https://northwind.example/acme and [the guide](https://acme.com/x).", RULINGS)
        == []
    )
    assert found("Read [Acme's guide](https://rival.com/northwind).", RULINGS) == [
        (CLIENT, "Acme", "Read Acme's guide.")
    ]


def test_typography_does_not_hide_a_name() -> None:
    odd = ClientProfile(
        brand_name="Flynn's", domains=["flynns.com"], lob="Copiers", seed_keywords=["copiers"]
    )
    got = mentions_in("We like Flynn\u2019s for leases.", entities_for(odd, []))
    assert [(m.entity, m.snippet) for m in got] == [(CLIENT, "We like Flynn's for leases.")]
    assert found("", RULINGS) == []
    assert found("   \n ", RULINGS) == []


def test_samples_are_copied_with_the_text_their_sentences_came_from() -> None:
    sample = make_sample(TEXT)
    stored_text, stored_mentions = sample.answer_text, list(sample.mentions)
    (copy,) = samples_with_mentions([sample], ACME, RULINGS)
    assert copy is not sample
    assert (sample.answer_text, sample.mentions) == (stored_text, stored_mentions)  # untouched
    assert "**" not in copy.answer_text and "https://" not in copy.answer_text
    assert {m.entity for m in copy.mentions} == {CLIENT, "Rival", "Northwind Labs"}
    # Every sentence can be found again in the text it travels with (for its neighbours).
    assert all(m.snippet in copy.answer_text for m in copy.mentions)
    assert (copy.prompt_id, copy.run_id, copy.engine, copy.captured_at) == (
        sample.prompt_id,
        sample.run_id,
        sample.engine,
        sample.captured_at,
    )
    assert samples_with_mentions([], ACME, RULINGS) == []
