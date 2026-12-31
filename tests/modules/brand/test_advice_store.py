"""Where advice cards are kept (ADR 0042): a card and its ruling outlive every later pass."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.modules.brand.advice_store import AdviceStore
from src.modules.brand.schemas import AdviceCard, AdviceFact

NOW = datetime(2026, 12, 30, 9, tzinfo=UTC)
LATER = datetime(2026, 12, 31, 9, tzinfo=UTC)
P = "p1"

SCOPE = AdviceFact(fact_id="scope", statement="100 answers to 20 questions on ChatGPT Search.")
NAMED = AdviceFact(
    fact_id="named:Acme@CHATGPT_SEARCH",
    statement="Acme is named in 6 of 50 answers (12%) on ChatGPT Search.",
    brand="Acme",
    platform="CHATGPT_SEARCH",
    hits=6,
    total=50,
    value=0.12,
)
RIVAL = AdviceFact(
    fact_id="favourable:Globex",
    statement="9 of 10 scored sentences (90%) about Globex are favourable.",
    brand="Globex",
    hits=9,
    total=10,
    value=0.9,
    rival_sentiment=True,
)


def card(advice_id: str, key: str = "platform-low", **given: object) -> AdviceCard:
    fields: dict[str, object] = {
        "project_id": P,
        "advice_id": advice_id,
        "period": "2026-12",
        "scope_hash": "scope-1",
        "priority_key": key,
        "section": "performance",
        "title": "Acme is named least on ChatGPT Search",
        "body": "On ChatGPT Search Acme is named in 6 of 50 answers.",
        "steps": ["Publish a page that answers the question.", "Ask for reviews."],
        "facts": [SCOPE, NAMED],
        "model": "m",
        "rubric_version": "r1",
        "cost_usd": 0.004,
        "created_at": NOW,
    }
    return AdviceCard.model_validate(fields | given)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "tracker.sqlite"


@pytest.fixture
def store(path: Path) -> AdviceStore:
    return AdviceStore(path)


def test_a_card_comes_back_as_it_was_written(store: AdviceStore) -> None:
    written = card("a1", facts=[SCOPE, NAMED, RIVAL])
    assert store.add(written) is True

    assert store.cards(P) == [written]
    assert store.card(P, "a1") == written
    kept = store.cards(P)[0]
    assert (kept.status, kept.decided_by, kept.decided_at) == ("pending", "", None)
    assert [f.fact_id for f in kept.facts] == ["scope", NAMED.fact_id, RIVAL.fact_id]
    assert [(f.hits, f.total, f.value) for f in kept.facts] == [
        (None, None, None),
        (6, 50, 0.12),
        (9, 10, 0.9),
    ]
    assert [f.rival_sentiment for f in kept.facts] == [False, False, True]


def test_cards_are_kept_per_project_oldest_first(store: AdviceStore) -> None:
    store.add(card("b2", created_at=LATER))
    store.add(card("a9", key="behind-leader"))
    store.add(card("a1", key="questions-missing"))
    store.add(card("z1", project_id="other", cost_usd=0.5))

    assert [c.advice_id for c in store.cards(P)] == ["a1", "a9", "b2"]
    assert [c.advice_id for c in store.cards("other")] == ["z1"]
    assert store.cards("nobody") == []
    assert store.card(P, "z1") is None
    assert store.card("nobody", "a1") is None


def test_what_the_stored_cards_cost_is_summed_per_project(store: AdviceStore) -> None:
    assert store.spent_usd(P) == 0.0
    store.add(card("a1", cost_usd=0.004))
    store.add(card("a2", cost_usd=0.0031))
    store.add(card("z1", project_id="other", cost_usd=0.5))
    assert store.spent_usd(P) == 0.0071  # noqa: PLR2004
    assert store.spent_usd("other") == 0.5  # noqa: PLR2004


def test_a_card_that_exists_is_never_written_over(store: AdviceStore) -> None:
    store.add(card("a1"))
    store.rule(P, "a1", status="approved", decided_by="ana", now=LATER)

    again = card("a1", title="Another title", body="Other words.", facts=[SCOPE], steps=["One."])
    assert store.add(again) is False

    kept = store.card(P, "a1")
    assert kept is not None
    assert (kept.title, kept.status, kept.decided_by) == (
        "Acme is named least on ChatGPT Search",
        "approved",
        "ana",
    )
    assert [f.fact_id for f in kept.facts] == ["scope", NAMED.fact_id]
    assert len(kept.steps) == 2  # noqa: PLR2004


def test_a_ruling_is_stamped_and_can_be_taken_back(store: AdviceStore) -> None:
    store.add(card("a1"))

    approved = store.rule(P, "a1", status="approved", decided_by="ana", now=LATER)
    assert approved is not None
    assert (approved.status, approved.decided_by, approved.decided_at) == ("approved", "ana", LATER)
    assert (approved.title, approved.body) == (card("a1").title, card("a1").body)

    dismissed = store.rule(P, "a1", status="dismissed", now=LATER)
    assert dismissed is not None
    assert (dismissed.status, dismissed.decided_by) == ("dismissed", "")

    back = store.rule(P, "a1", status="pending", decided_by="ben")
    assert back is not None
    assert (back.status, back.decided_by) == ("pending", "ben")
    # With no clock handed in, the ruling is stamped with the time it was made.
    assert back.decided_at is not None
    assert back.decided_at != LATER
    assert back.decided_at.tzinfo is not None


def test_ruling_a_card_that_is_not_there_changes_nothing(store: AdviceStore) -> None:
    store.add(card("a1"))
    assert store.rule(P, "nope", status="approved") is None
    assert store.rule("other", "a1", status="approved") is None
    assert [c.status for c in store.cards(P)] == ["pending"]


def test_the_tables_survive_being_opened_again(path: Path) -> None:
    AdviceStore(path).add(card("a1"))
    AdviceStore(path).rule(P, "a1", status="approved", now=LATER)
    assert [(c.advice_id, c.status) for c in AdviceStore(path).cards(P)] == [("a1", "approved")]


def test_a_row_damaged_by_hand_still_reads(store: AdviceStore, path: Path) -> None:
    store.add(card("a1"))
    with sqlite3.connect(path) as conn:
        conn.execute(
            "UPDATE brand_advice SET steps = 'not json', status = 'odd', section = 'odd' "
            "WHERE advice_id = 'a1'"
        )
    damaged = store.card(P, "a1")
    assert damaged is not None
    assert (damaged.steps, damaged.status, damaged.section) == ([], "pending", "performance")

    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE brand_advice SET steps = '{\"a\": 1}' WHERE advice_id = 'a1'")
    listed = store.card(P, "a1")
    assert listed is not None
    assert listed.steps == []
