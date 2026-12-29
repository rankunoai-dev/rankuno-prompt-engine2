"""How the answers describe each brand, on the Visibility overview (ADR 0037).

A small market worked out by hand. `Acme` is the client, `Rival` a configured
competitor, `Northwind Labs` a brand an analyst accepted.

    answer  sentence                        about            verdict
    A1      Acme is reliable.               Acme             positive
            Rival is cheaper than Acme.     Acme             negative
            Rival is cheaper than Acme.     Rival            positive
            Rival is cheaper than Acme.     rival.com        positive   (same brand, counted once)
    A2      Acme is fine.                   Acme             neutral
            Acme anvils fall.               Acme             not about the brand
            Northwind Labs is new.          Northwind Labs   neutral
            Rival was mentioned.            Rival            (the judge refused)
    A3      names Rival, never scored

So Acme has one of each over three sentences in two answers, Rival one positive
sentence in one answer, Northwind Labs one neutral sentence in one answer, and
two of the three answers naming a tracked brand have been scored.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from src.core.sqlite import connect
from src.integrations.schemas import Engine
from src.modules.prompt_tracking.schemas import MentionJudgement
from src.modules.prompt_tracking.sentiment import RUBRIC_VERSION, sentence_key
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.reporting.visibility import Enrichment, VisibilityOverview, build_overview
from tests.modules.reporting.test_citation_mix import (
    AT,
    CLIENT,
    ENGINE,
    NORTHWIND,
    P1,
    P2,
    RUN,
    answer,
    market,
)

A1 = "Acme is reliable. Rival is cheaper than Acme."
A2 = "Acme is fine. Acme anvils fall. Northwind Labs is new. Rival was mentioned."
A3 = "Rival sells widgets too."

ROWS: tuple[tuple[str, int, str, str, str, str], ...] = (
    (P1, 1, "client", "Acme is reliable.", "ok", "positive"),
    (P1, 1, "client", "Rival is cheaper than Acme.", "ok", "negative"),
    (P1, 1, "Rival", "Rival is cheaper than Acme.", "ok", "positive"),
    (P1, 1, "rival.com", "Rival is cheaper than Acme.", "ok", "positive"),
    (P1, 2, "client", "Acme is fine.", "ok", "neutral"),
    (P1, 2, "client", "Acme anvils fall.", "ok", "not_about_brand"),
    (P1, 2, "Northwind Labs", "Northwind Labs is new.", "ok", "neutral"),
    (P1, 2, "Rival", "Rival was mentioned.", "refused", "neutral"),
)


def judgement(  # noqa: PLR0913 - one argument per column of the table above
    prompt_id: str,
    seconds: int,
    entity: str,
    sentence: str,
    status: str,
    polarity: str,
    *,
    engine: Engine = ENGINE,
) -> MentionJudgement:
    return MentionJudgement(
        prompt_id=prompt_id,
        run_id=RUN,
        engine=engine,
        captured_at=AT + timedelta(seconds=seconds),
        entity=entity,
        term=entity,
        sentence_sha1=sentence_key(sentence),
        sentence=sentence,
        status=status,
        polarity=polarity,
        attributes=[],
        confidence=0.9,
        model="test-judge",
        rubric_version=RUBRIC_VERSION,
        judged_at=AT + timedelta(hours=1),
    )


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "sentiment.sqlite"
    market(path, {P1: [answer(P1, 1, A1), answer(P1, 2, A2)], P2: [answer(P2, 3, A3)]}).close()
    TimeSeriesDB(path).record_judgements([judgement(*row) for row in ROWS])
    connection = connect(path)
    yield connection
    connection.close()


@pytest.fixture
def overview(conn: sqlite3.Connection) -> VisibilityOverview:
    return build_overview(conn, CLIENT, enrichment=Enrichment(decisions=[NORTHWIND]))


def test_the_client_comes_first_then_rivals_by_sentences(overview: VisibilityOverview) -> None:
    assert [(row.brand, row.owner) for row in overview.sentiment] == [
        ("Acme", "client"),
        ("Northwind Labs", "competitor"),
        ("Rival", "competitor"),
    ]


def test_the_client_split_is_the_table_worked_by_hand(overview: VisibilityOverview) -> None:
    acme = overview.sentiment[0]
    assert (acme.positive, acme.neutral, acme.negative) == (1, 1, 1)
    assert acme.sentences == 3
    assert acme.answers == 2


def test_a_name_that_meant_something_else_is_in_no_share(overview: VisibilityOverview) -> None:
    acme = overview.sentiment[0]
    assert acme.not_about == 1
    assert acme.sentences == acme.positive + acme.neutral + acme.negative


def test_the_shares_are_the_pooled_counts_over_the_sentences_about_the_brand(
    overview: VisibilityOverview,
) -> None:
    acme = overview.sentiment[0]
    # One of each among three sentences; the fourth meant something else and is in no share.
    assert (acme.negative_share, acme.neutral_share, acme.positive_share) == (0.3333,) * 3
    rival = next(row for row in overview.sentiment if row.brand == "Rival")
    assert (rival.negative_share, rival.neutral_share, rival.positive_share) == (0.0, 0.0, 1.0)


def test_a_brand_with_no_sentence_about_it_has_no_share(conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE mention_judgements SET polarity = 'not_about_brand' WHERE entity = ?",
        ("Northwind Labs",),
    )
    view = build_overview(conn, CLIENT, enrichment=Enrichment(decisions=[NORTHWIND]))
    northwind = next(row for row in view.sentiment if row.brand == "Northwind Labs")
    assert (northwind.sentences, northwind.not_about) == (0, 1)
    assert northwind.negative_share is None
    assert northwind.neutral_share is None
    assert northwind.positive_share is None


def test_two_spellings_of_one_rival_count_a_sentence_once(overview: VisibilityOverview) -> None:
    rival = next(row for row in overview.sentiment if row.brand == "Rival")
    assert (rival.positive, rival.neutral, rival.negative) == (1, 0, 0)
    assert rival.answers == 1


def test_a_sentence_the_judge_refused_is_not_a_verdict(overview: VisibilityOverview) -> None:
    rival = next(row for row in overview.sentiment if row.brand == "Rival")
    assert rival.sentences == 1


def test_an_accepted_brand_has_its_own_row(overview: VisibilityOverview) -> None:
    northwind = next(row for row in overview.sentiment if row.brand == "Northwind Labs")
    assert (northwind.neutral, northwind.sentences, northwind.answers) == (1, 1, 1)


def test_partial_scoring_is_counted_and_said(overview: VisibilityOverview) -> None:
    assert overview.enrichment.answers_naming == 3
    assert overview.enrichment.answers_scored == 2
    assert any("scored in 2 of 3 answers" in note for note in overview.notes)


def test_a_platform_left_out_takes_its_sentences_with_it(conn: sqlite3.Connection) -> None:
    other = build_overview(
        conn,
        CLIENT,
        engines=[Engine.PERPLEXITY.value],
        enrichment=Enrichment(decisions=[NORTHWIND]),
    )
    assert other.sentiment == []


def test_a_verdict_for_an_answer_outside_the_scope_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "stray.sqlite"
    market(path, {P1: [answer(P1, 1, A1)]}).close()
    stray = judgement(P1, 999, "client", "Acme is reliable.", "ok", "positive")
    TimeSeriesDB(path).record_judgements([stray])
    with connect(path) as connection:
        view = build_overview(connection, CLIENT)
    assert view.sentiment == []
    assert view.enrichment.answers_scored == 0


def test_nothing_scored_means_no_rows_and_no_note(tmp_path: Path) -> None:
    path = tmp_path / "none.sqlite"
    with market(path, {P1: [answer(P1, 1, A1)]}) as connection:
        view = build_overview(connection, CLIENT)
    assert view.sentiment == []
    assert view.enrichment.answers_scored == 0
    assert not any("Sentiment has been scored" in note for note in view.notes)
