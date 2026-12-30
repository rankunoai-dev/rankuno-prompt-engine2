"""The brand comparison (ADR 0039), over the small market of `test_visibility`.

Ten December answers. Who is named, in order, and what is linked:

    prompt  platform  names            pages linked
    P1      ChatGPT   CARR, LDI        carrxerox.com/x, yelp.com/a
    P1      ChatGPT   LDI              myldi.com, yelp.com/a
    P1      Overview  Flynn's, CARR    carrxerox.com/x, flynns.com
    P2      ChatGPT   -                irs.gov/pub
    P2      ChatGPT   -                -
    P2      Overview  (no text)        -
    P3      ChatGPT   Flynn's          flynns.com/printers, yelp.com/b
    P3      ChatGPT   Flynn's          -
    P4      ChatGPT   -                flynns.com/printers
    P4      ChatGPT   -                irs.gov/pub

So Flynn's is named 3 times, CARR 2, LDI 2: seven mentions, eleven citations.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.core.sqlite import connect
from src.modules.brand.rollup import build_brand_performance, is_platform_link
from src.modules.brand.schemas import BrandPerformance, BrandRow, BrandTally
from src.modules.prompt_tracking.schemas import MentionJudgement
from src.modules.prompt_tracking.sentiment import RUBRIC_VERSION, sentence_key
from src.modules.reporting.visibility import Enrichment, build_overview
from src.modules.research.matrix import Bucket
from tests.modules.reporting.test_visibility import (
    CHATGPT,
    CLIENT,
    DEC_B,
    DEC_C,
    OVERVIEW,
    P1,
    P2,
    P3,
    P4,
    PROMPTS,
    RUN_B,
    RUN_C,
    add_prompt,
    answer,
    key,
    seed,
    sighting,
)

ALL = [P1, P2, P3, P4]


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(seed(tmp_path / "b.sqlite").path)
    yield connection
    connection.close()


@pytest.fixture
def view(conn: sqlite3.Connection) -> BrandPerformance:
    return build_brand_performance(conn, CLIENT, ALL)


def brand(view: BrandPerformance, name: str) -> BrandRow:
    return next(r for r in view.brands if r.brand == name)


def tally(rows: list[BrandTally]) -> dict[str, int]:
    return {r.brand: r.answers for r in rows}


# -- brands ---------------------------------------------------------------------


def test_each_brand_is_counted_once_per_answer(view: BrandPerformance) -> None:
    assert [(r.brand, r.named.hits, r.named.total) for r in view.brands] == [
        ("Flynn's", 3, 10),
        ("CARR", 2, 10),
        ("LDI", 2, 10),
    ]


def test_shares_of_mentions_add_to_one(view: BrandPerformance) -> None:
    assert [r.share for r in view.brands] == [0.4286, 0.2857, 0.2857]


def test_order_is_taken_only_where_the_brand_is_named(view: BrandPerformance) -> None:
    order = {r.brand: (r.order.mean, r.order.placed, r.order.first) for r in view.brands}
    assert order == {"Flynn's": (1.0, 3, 3), "CARR": (1.5, 2, 1), "LDI": (1.5, 2, 1)}


def test_a_link_to_a_brands_own_site_is_its_citation(view: BrandPerformance) -> None:
    assert {r.brand: r.cited.hits for r in view.brands} == {"Flynn's": 3, "CARR": 2, "LDI": 1}


def test_platform_rows_add_up_to_the_brand(view: BrandPerformance) -> None:
    for row in view.brands:
        assert sum(e.named.hits for e in row.engines) == row.named.hits
        assert sum(e.named.total for e in row.engines) == view.scope.answers


def test_the_client_figure_is_the_visibility_tabs_figure(
    conn: sqlite3.Connection, view: BrandPerformance
) -> None:
    headline = build_overview(conn, CLIENT).headline
    assert brand(view, "Flynn's").named == headline.visibility
    assert brand(view, "Flynn's").cited == headline.citations


def test_a_tracked_rival_nobody_names_stays_in_the_table_at_zero(conn: sqlite3.Connection) -> None:
    client = CLIENT.model_copy(
        update={
            "competitor_names": ["CARR", "LDI", "Nobody Inc"],
            "competitor_domains": ["carrxerox.com", "myldi.com", "nobody.com"],
        }
    )
    row = brand(build_brand_performance(conn, client, ALL), "Nobody Inc")
    assert (row.named.hits, row.share, row.order.mean) == (0, 0.0, None)


# -- sentiment --------------------------------------------------------------------


def test_a_brand_nobody_scored_has_no_favourable_share(view: BrandPerformance) -> None:
    favourable = brand(view, "CARR").sentiment.favourable
    assert (favourable.total, favourable.rate) == (0, None)
    assert any("not been read" in note for note in view.notes)


def test_scored_sentences_reach_the_brand_the_question_and_the_source(tmp_path: Path) -> None:
    store = seed(tmp_path / "s.sqlite")
    rows = [
        ("client", "Flynn's is well reviewed.", "positive"),
        ("client", "Flynn's costs more.", "neutral"),
        ("client", "Flynn is a surname.", "not_about_brand"),
    ]
    store.record_judgements(
        [
            MentionJudgement(
                prompt_id=P3,
                run_id=RUN_B,
                engine=CHATGPT,
                captured_at=DEC_B,
                entity=entity,
                term=entity,
                sentence_sha1=sentence_key(text),
                sentence=text,
                status="ok",
                polarity=polarity,
                attributes=[],
                confidence=0.9,
                model="test-judge",
                rubric_version=RUBRIC_VERSION,
                judged_at=DEC_B,
            )
            for entity, text, polarity in rows
        ]
    )
    with connect(store.path) as conn:
        view = build_brand_performance(conn, CLIENT, ALL)
    mood = brand(view, "Flynn's").sentiment
    assert (mood.positive, mood.neutral, mood.negative, mood.not_about) == (1, 1, 0, 1)
    assert (mood.favourable.hits, mood.favourable.total, mood.answers) == (1, 2, 1)
    question = next(q for q in view.questions if q.prompt_id == P3)
    assert (question.brands[0].positive, question.brands[0].scored) == (1, 2)
    yelp = next(d for d in view.domains if d.key == "yelp.com")
    ours = next(t for t in yelp.brands if t.owner == "client")
    assert (ours.positive, ours.scored) == (1, 2)


# -- questions ----------------------------------------------------------------------


def test_questions_say_who_is_ahead_and_put_losses_first(view: BrandPerformance) -> None:
    assert [(q.prompt_id, q.outcome) for q in view.questions][0] == (P1, Bucket.WEAK)
    outcomes = {q.prompt_id: q.outcome for q in view.questions}
    assert outcomes == {
        P1: Bucket.WEAK,
        P2: Bucket.OPEN,
        P3: Bucket.UNIQUE,
        P4: Bucket.OPEN,
    }
    first = view.questions[0]
    assert tally(first.brands) == {"CARR": 2, "LDI": 2, "Flynn's": 1}
    assert first.settled is False
    assert {e.engine: (e.answers, e.outcome) for e in first.engines} == {
        "CHATGPT_SEARCH": (2, Bucket.MISSING),
        "GOOGLE_AI_OVERVIEW": (1, Bucket.SHARED),
    }


def test_whom_a_question_names_is_read_from_its_text_today(conn: sqlite3.Connection) -> None:
    view = build_brand_performance(conn, CLIENT, ALL)
    assert {q.prompt_id: q.names for q in view.questions}[P3] == "client"
    only = build_brand_performance(conn, CLIENT, ALL, names="client")
    assert [q.prompt_id for q in only.questions] == [P3]
    assert only.scope.answers == 2


def test_a_question_about_a_rival_is_not_a_neutral_question(tmp_path: Path) -> None:
    store = seed(tmp_path / "r.sqlite")
    add_prompt(store, "pr-rival05", "is LDI any good", "Companies")
    store.record_samples("pr-rival05", [answer("pr-rival05", CHATGPT, DEC_C, "Yes, LDI.")], RUN_C)
    with connect(store.path) as conn:
        view = build_brand_performance(conn, CLIENT, [*ALL, "pr-rival05"], names="rival")
    assert [q.prompt_id for q in view.questions] == ["pr-rival05"]


def test_topics_share_the_questions_and_keep_their_own_intents(view: BrandPerformance) -> None:
    assert [(t.topic, t.prompts, t.share, t.client.hits) for t in view.topics] == [
        ("Basics", 2, 0.5, 0),
        ("Companies", 2, 0.5, 3),
    ]
    assert view.topics[0].intents == {"INFORMATIONAL": 2}


def test_a_topic_filter_keeps_every_topic_on_offer(conn: sqlite3.Connection) -> None:
    view = build_brand_performance(conn, CLIENT, ALL, topic="Basics")
    assert view.scope.answers == 5
    assert view.scope.topics == ["Basics", "Companies"]


# -- sources ------------------------------------------------------------------------


def test_a_page_counts_once_per_answer_and_shares_add_up(view: BrandPerformance) -> None:
    assert view.scope.citations == 11
    assert {d.key: (d.citations, d.owner, d.owner_brand) for d in view.domains} == {
        "yelp.com": (3, "other", ""),
        "flynns.com": (3, "client", "Flynn's"),
        "carrxerox.com": (2, "competitor", "CARR"),
        "irs.gov": (2, "other", ""),
        "myldi.com": (1, "competitor", "LDI"),
    }
    assert sum(d.share or 0 for d in view.domains) == pytest.approx(1, abs=0.001)
    # Two answers link yelp.com/a, once with a tracking tag: one page, not two.
    yelp = next(d for d in view.domains if d.key == "yelp.com")
    assert (yelp.pages, yelp.answers, yelp.prompts) == (2, 3, 2)
    assert tally(yelp.brands) == {"LDI": 2, "CARR": 1, "Flynn's": 1}


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        ("google.com/maps/search/copiers", True),
        ("www.google.com/search?q=copiers", True),
        ("google.com/searchviewer/abc", True),
        ("patents.google.com/patent/US1", False),
        ("google.com/intl/en/about", False),
        ("m.yelp.com/search?find_desc=copier", False),
        ("", False),
    ],
)
def test_what_counts_as_an_engines_own_link(page: str, expected: bool) -> None:
    assert is_platform_link(page) is expected


def test_an_engines_own_links_are_in_no_share(tmp_path: Path) -> None:
    store = seed(tmp_path / "g.sqlite")
    urls = ("https://www.google.com/maps/search/LDI", "https://www.google.com/maps/search/CARR")
    store.record_samples(P2, [answer(P2, OVERVIEW, DEC_B, "LDI is near you.", urls)], RUN_B)
    with connect(store.path) as conn:
        view = build_brand_performance(conn, CLIENT, ALL)
    assert (view.scope.citations, view.scope.platform_citations) == (11, 2)
    assert not any(row.domain == "google.com" for row in [*view.domains, *view.pages])
    assert [(r.key, r.citations, r.share) for r in view.platform_links] == [
        ("google.com/maps", 2, None)
    ]
    assert sum(d.share or 0 for d in view.domains) == pytest.approx(1, abs=0.001)


def test_a_cut_table_still_says_how_long_it_is(conn: sqlite3.Connection) -> None:
    view = build_brand_performance(conn, CLIENT, ALL, limit=1)
    assert (len(view.domains), view.total_domains) == (1, 5)
    assert (len(view.pages), view.total_pages) == (1, 7)
    assert (len(view.questions), view.total_questions) == (1, 4)
    # The standings are counted over all four questions, not over the one row kept.
    whole = build_brand_performance(conn, CLIENT, ALL)
    assert view.question_outcomes == whole.question_outcomes
    assert sum(view.question_outcomes.values()) == 4
    assert whole.question_outcomes == dict(Counter(q.outcome.value for q in whole.questions))


# -- what is left out, and said ------------------------------------------------------


def test_an_answer_kept_only_as_an_excerpt_is_in_no_figure(tmp_path: Path) -> None:
    store = seed(tmp_path / "x.sqlite")
    with sqlite3.connect(store.path) as raw:
        raw.execute("UPDATE answer_samples SET answer_text = '' WHERE prompt_id = ?", (P3,))
    with connect(store.path) as conn:
        view = build_brand_performance(conn, CLIENT, ALL)
        only = build_brand_performance(conn, CLIENT, [P3])
    assert (view.scope.answers, view.scope.unreadable_answers) == (8, 2)
    assert brand(view, "Flynn's").named.hits == 1
    assert only.brands == []
    assert "kept only a cut excerpt" in only.notes[0]


def test_another_projects_prompts_are_left_out_and_counted(conn: sqlite3.Connection) -> None:
    view = build_brand_performance(conn, CLIENT, [P1, P2])
    assert (view.scope.prompts, view.scope.answers, view.scope.other_prompts) == (2, 6, 2)
    assert any("not tracked by this project" in note for note in view.notes)


def test_a_missing_short_name_is_pointed_out(tmp_path: Path) -> None:
    """ "Waters Corporation" is listed, the answers say "Waters"."""
    store = seed(tmp_path / "w.sqlite")
    stamps = [DEC_C.replace(minute=m) for m in range(1, 13)]
    store.record_samples(
        P2, [answer(P2, CHATGPT, at, f"Waters makes model {at.minute}.") for at in stamps], RUN_C
    )
    client = CLIENT.model_copy(
        update={"competitor_names": ["Waters Corporation"], "competitor_domains": ["waters.com"]}
    )
    extra = Enrichment(
        sightings=[sighting(P2, CHATGPT, at, RUN_C, "Waters") for at in stamps],
        read=frozenset(key(P2, CHATGPT, at, RUN_C) for at in stamps),
    )
    with connect(store.path) as conn:
        view = build_brand_performance(conn, client, ALL, enrichment=extra)
    note = next(n for n in view.notes if "undercounted" in n)
    assert "found it in 12 answers" in note
    assert "match 0" in note


def test_a_brand_with_no_rival_is_told_there_is_nothing_to_compare(
    conn: sqlite3.Connection,
) -> None:
    alone = CLIENT.model_copy(update={"competitor_names": [], "competitor_domains": []})
    view = build_brand_performance(conn, alone, ALL)
    assert [(r.brand, r.named.hits, r.share) for r in view.brands] == [("Flynn's", 3, 1.0)]
    assert any("nothing to compare" in note for note in view.notes)


def test_unreviewed_names_are_counted_apart(conn: sqlite3.Connection) -> None:
    extra = Enrichment(
        sightings=[sighting(P1, CHATGPT, DEC_B, RUN_B, "Xerox")],
        read=frozenset({key(P1, CHATGPT, DEC_B, RUN_B)}),
    )
    view = build_brand_performance(conn, CLIENT, ALL, enrichment=extra)
    assert (view.unreviewed.brands, view.unreviewed.mentions) == (1, 1)
    assert view.unreviewed.names == ["Xerox"]
    assert sum(r.share or 0 for r in view.brands) == pytest.approx(1, abs=0.001)


def test_no_run_is_an_empty_view_with_a_reason(conn: sqlite3.Connection) -> None:
    view = build_brand_performance(conn, CLIENT.model_copy(update={"lob": "Nothing"}), ALL)
    assert (view.scope.answers, view.brands) == (0, [])
    assert view.notes == ["No stored answer matches this period and these filters."]


def test_a_period_that_is_not_one_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="period must be"):
        build_brand_performance(conn, CLIENT, ALL, period="soon")


def test_the_seed_is_the_market_these_figures_were_worked_from() -> None:
    assert set(PROMPTS) == set(ALL)
