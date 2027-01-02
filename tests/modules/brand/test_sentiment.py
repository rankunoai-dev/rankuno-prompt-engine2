"""The Sentiment tab over the eight scored sentences of `test_themes` (ADR 0044)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.core.sqlite import connect
from src.modules.brand.rollup import build_brand_performance
from src.modules.brand.schemas import BrandSentimentView, SentimentPhrase
from src.modules.brand.sentiment import _shortlist, build_brand_sentiment
from src.modules.brand.trend import build_brand_trend
from tests.modules.brand.test_themes import ALL, WELL_REVIEWED, scored
from tests.modules.reporting.test_visibility import CHATGPT, CLIENT, OVERVIEW, P1, P3, RUN_C, seed

SLOW = "Flynn's repairs can be slow."
REVIEWS = "https://reviews.example/flynns?utm_source=openai"


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = scored(tmp_path / "t.sqlite")
    claims = [
        {"sentence": "  flynn's repairs  can be slow. ", "url": REVIEWS},
        {"sentence": "Flynn's has good service.", "url": "javascript:alert(1)"},
        "not a claim",
    ]
    with sqlite3.connect(path) as raw:
        raw.execute(
            "UPDATE answer_samples SET citation_claims = ? "
            "WHERE prompt_id = ? AND run_id = ? AND engine = ?",
            (json.dumps(claims), P3, RUN_C, CHATGPT),
        )
    raw.close()
    connection = connect(path)
    yield connection
    connection.close()


@pytest.fixture
def view(conn: sqlite3.Connection) -> BrandSentimentView:
    return build_brand_sentiment(conn, CLIENT, ALL)


def _counts(tally) -> tuple[int, int, int, int]:
    return tally.positive, tally.neutral, tally.negative, tally.scored


def test_the_client_comes_first_with_both_rates_over_every_scored_sentence(view) -> None:
    own = view.brands[0]
    assert own.owner == "client"
    assert _counts(own.tally) == (3, 1, 1, 5)
    assert (own.tally.favourable.hits, own.tally.favourable.total) == (3, 5)
    assert (own.tally.critical.hits, own.tally.critical.total) == (1, 5)
    assert own.tally.critical.low is not None
    assert {b.brand: _counts(b.tally) for b in view.brands[1:]} == {
        "CARR": (1, 0, 0, 1),
        "LDI": (1, 0, 0, 1),
    }


def test_the_counts_are_the_comparisons_own(conn, view) -> None:
    compared = {b.brand: b.sentiment for b in build_brand_performance(conn, CLIENT, ALL).brands}
    for row in view.brands:
        assert row.tally.favourable == compared[row.brand].favourable


def test_a_sentence_about_something_else_is_counted_apart(view) -> None:
    assert view.coverage.not_about == 1
    assert view.total_sentences == 7
    assert not any("surname" in s.sentence for s in view.sentences)


def test_each_platform_has_its_split_phrases_and_worst_sentence(view) -> None:
    by = {p.engine: p for p in view.platforms}
    assert set(by) == set(view.scope.engines)
    assert _counts(by[CHATGPT].tally) == (2, 0, 1, 3)
    assert _counts(by[OVERVIEW].tally) == (1, 1, 0, 2)
    assert by[CHATGPT].worst.sentence == SLOW
    assert by[OVERVIEW].worst is None
    assert all(p.phrases for p in by.values() if p.tally.scored)


def test_sentences_list_the_clients_criticism_first(view) -> None:
    assert [(s.owner, s.polarity) for s in view.sentences] == [
        ("client", "negative"),
        *[("client", "positive")] * 3,
        ("client", "neutral"),
        *[("competitor", "positive")] * 2,
    ]
    assert view.sentences[0].sentence == SLOW
    assert {s.prompt_id for s in view.sentences} == set(view.prompts)


def test_a_sentence_carries_the_page_linked_to_it_and_no_unsafe_link(view) -> None:
    assert [s.url for s in view.sentences if s.url] == [REVIEWS]
    assert view.coverage.linked == 1


def test_sources_count_answers_apart_from_linked_sentences(conn, view) -> None:
    cited = build_brand_performance(conn, CLIENT, ALL)
    platform = {row.domain for row in cited.platform_links}
    assert view.sources
    assert not platform & {s.domain for s in view.sources if s.owner == "platform"}
    for row in view.sources:
        assert row.critical_answers <= row.answers
        assert row.url.startswith("https://")
    # The linked page is on no answer's source list, so it makes no row of its own.
    assert sum(s.negative for s in view.sources) == 0


def test_topics_and_phrases_cover_the_client_only(view) -> None:
    assert sum(t.tally.scored for t in view.topics) == 5
    phrases = {p.phrase: p for p in view.phrases}
    assert phrases["slow repairs"].negative == 1
    assert phrases["slow repairs"].example == SLOW
    assert phrases["good reviews"].positive == 2
    assert "market leader" not in phrases


def test_an_example_is_a_plain_sentence_where_there_is_one(conn) -> None:
    conn.execute(
        "UPDATE mention_judgements SET sentence = '[Flynn''s](https://x.example)', "
        "attributes = '[\"good service\"]' WHERE sentence = ?",
        (WELL_REVIEWED,),
    )
    view = build_brand_sentiment(conn, CLIENT, ALL)
    found = {p.phrase: p.example for p in view.phrases}
    assert found["good service"] == "Flynn's has good service."


def test_a_scored_brand_the_project_does_not_track_is_in_no_figure(conn) -> None:
    conn.execute("UPDATE mention_judgements SET entity = 'Passerby' WHERE entity = 'LDI'")
    view = build_brand_sentiment(conn, CLIENT, ALL)
    tracked = {b.brand for b in build_brand_performance(conn, CLIENT, ALL).brands}
    assert {b.brand for b in view.brands} == {CLIENT.brand_name, "CARR"} <= tracked
    assert view.total_sentences == 6


def test_the_trend_counts_each_periods_negative_sentences(conn) -> None:
    trend = build_brand_trend(conn, CLIENT, ALL, grain="week")
    own = next(b for b in trend.brands if b.owner == "client")
    cells = {p.key: c for p, c in zip(trend.points, own.points, strict=True)}
    first, second = cells["2026-W49"], cells["2026-W51"]
    assert (first.critical.hits, first.critical.total, first.critical.rate) == (0, 1, 0.0)
    assert (second.critical.hits, second.critical.total, second.critical.rate) == (1, 4, 0.25)
    assert second.favourable.hits == 2
    # November was sampled and never scored: no base, so no share. A week with no run has no cell.
    assert (cells["2026-W47"].critical.total, cells["2026-W47"].critical.rate) == (0, None)
    assert cells["2026-W50"] is None


def test_much_criticism_does_not_push_praise_off_the_list() -> None:
    bad = [SentimentPhrase(phrase=f"bad {i}", negative=1, example="x") for i in range(9)]
    good = SentimentPhrase(phrase="good", positive=5, example="x")
    both = SentimentPhrase(phrase="both", positive=2, negative=3, example="x")
    kept = [p.phrase for p in _shortlist([*bad, good, both], each=3)]
    assert kept == ["both", "bad 0", "bad 1", "good"]


def test_a_cut_list_says_so_and_counts_stay_whole(conn) -> None:
    view = build_brand_sentiment(conn, CLIENT, ALL, limit=2)
    assert len(view.sentences) == 2
    assert view.total_sentences == 7
    assert view.brands[0].tally.scored == 5
    assert "The list holds the first 2 of 7 sentences." in view.notes


def test_filters_narrow_every_part(conn) -> None:
    view = build_brand_sentiment(conn, CLIENT, ALL, engines=[OVERVIEW])
    assert {s.engine for s in view.sentences} == {OVERVIEW}
    assert [b.brand for b in view.brands] == [CLIENT.brand_name]
    assert set(view.prompts) == {P1}


def test_nothing_scored_is_not_a_zero(tmp_path: Path) -> None:
    connection = connect(seed(tmp_path / "none.sqlite").path)
    view = build_brand_sentiment(connection, CLIENT, ALL)
    empty = build_brand_sentiment(connection, CLIENT, [])
    connection.close()
    assert view.brands == []
    assert CLIENT.brand_name in view.not_scored
    assert all(p.tally.favourable.rate is None for p in view.platforms)
    assert any("scored in 0 of" in note for note in view.notes)
    assert empty.sentences == []
    assert empty.notes


def test_unreadable_claims_cost_the_links_only(conn) -> None:
    conn.execute("UPDATE answer_samples SET citation_claims = 'not json'")
    view = build_brand_sentiment(conn, CLIENT, ALL)
    assert view.total_sentences == 7
    assert view.coverage.linked == 0
