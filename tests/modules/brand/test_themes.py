"""Themes over the small market of `test_visibility` (ADR 0041).

Eight scored sentences in December, each with the judge's phrases:

    #  about    answer             polarity  phrases
    1  Flynn's  P3 ChatGPT run B   positive  good reviews, fair pricing
    2  Flynn's  P3 ChatGPT run C   positive  good service, quick repairs
    3  Flynn's  P1 Overview run C  neutral   copier leasing
    4  Flynn's  P3 ChatGPT run C   negative  slow repairs
    5  CARR     P1 ChatGPT run B   positive  market leader, good service
    6  LDI      P1 ChatGPT run C   positive  popular, manhattan
    7  Flynn's  P3 ChatGPT run B   (a surname, not the brand)
    8  Flynn's  P1 Overview run C  positive  good reviews      (sentence 1 again)

Three themes: Reputation (approved), Service (not reviewed), Pricing
(dismissed). "manhattan" fits no theme; nobody has asked about "copier leasing".
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.core.sqlite import connect
from src.modules.brand.rollup import build_brand_performance
from src.modules.brand.schemas import BrandTheme, BrandThemes, ThemePhrase, ThemeRow
from src.modules.brand.themes import MAX_QUOTES, build_brand_themes
from src.modules.prompt_tracking.schemas import MentionJudgement
from src.modules.prompt_tracking.sentiment import RUBRIC_VERSION, sentence_key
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
    RUN_B,
    RUN_C,
    seed,
)

ALL = [P1, P2, P3, P4]
NOW = datetime(2026, 12, 29, 9, tzinfo=UTC)
PROJECT = "p1"
WELL_REVIEWED = "Flynn's is well reviewed."

SENTENCES = [
    (
        "client",
        P3,
        RUN_B,
        CHATGPT,
        DEC_B,
        WELL_REVIEWED,
        "positive",
        ["good reviews", "fair pricing"],
    ),
    (
        "client",
        P3,
        RUN_C,
        CHATGPT,
        DEC_C,
        "Flynn's has good service.",
        "positive",
        ["good service", "quick repairs"],
    ),
    (
        "client",
        P1,
        RUN_C,
        OVERVIEW,
        DEC_C,
        "Flynn's leases copiers.",
        "neutral",
        ["copier leasing"],
    ),
    (
        "client",
        P3,
        RUN_C,
        CHATGPT,
        DEC_C,
        "Flynn's repairs can be slow.",
        "negative",
        ["slow repairs"],
    ),
    (
        "CARR",
        P1,
        RUN_B,
        CHATGPT,
        DEC_B,
        "CARR leads the market.",
        "positive",
        ["market leader", "good service"],
    ),
    (
        "LDI",
        P1,
        RUN_C,
        CHATGPT,
        DEC_C,
        "LDI is popular with offices.",
        "positive",
        ["popular", "manhattan"],
    ),
    ("client", P3, RUN_B, CHATGPT, DEC_B, "Flynn is a surname.", "not_about_brand", ["surname"]),
    ("client", P1, RUN_C, OVERVIEW, DEC_C, WELL_REVIEWED, "positive", ["good reviews"]),
]

THEMES = [
    BrandTheme(
        project_id=PROJECT,
        theme_key="reputation",
        label="Reputation",
        proposed_label="Reputation",
        status="approved",
        created_at=NOW,
    ),
    BrandTheme(
        project_id=PROJECT,
        theme_key="service",
        label="Service",
        proposed_label="Service",
        created_at=NOW,
    ),
    BrandTheme(
        project_id=PROJECT,
        theme_key="pricing",
        label="Pricing",
        proposed_label="Pricing",
        status="dismissed",
        created_at=NOW,
    ),
]

FILED = {
    "good reviews": "reputation",
    "market leader": "reputation",
    "popular": "reputation",
    "good service": "service",
    "quick repairs": "service",
    "slow repairs": "service",
    "fair pricing": "pricing",
    "manhattan": "",
    "surname": "reputation",
}
PHRASES = [
    ThemePhrase(project_id=PROJECT, phrase=text, theme_key=key, sorted_at=NOW)
    for text, key in FILED.items()
]


def scored(path: Path) -> Path:
    store = seed(path)
    store.record_judgements(
        [
            MentionJudgement(
                prompt_id=prompt,
                run_id=run,
                engine=engine,
                captured_at=at,
                entity=entity,
                term=entity,
                sentence_sha1=sentence_key(text),
                sentence=text,
                status="ok",
                polarity=polarity,
                attributes=phrases,
                confidence=0.9,
                model="test-judge",
                rubric_version=RUBRIC_VERSION,
                judged_at=at,
            )
            for entity, prompt, run, engine, at, text, polarity, phrases in SENTENCES
        ]
    )
    return store.path


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(scored(tmp_path / "t.sqlite"))
    yield connection
    connection.close()


@pytest.fixture
def view(conn: sqlite3.Connection) -> BrandThemes:
    return build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES)


def row(view: BrandThemes, key: str) -> ThemeRow:
    return next(r for r in view.themes if r.theme_key == key)


def counts(tally) -> tuple[int, int, int, int]:
    return (tally.positive, tally.neutral, tally.negative, tally.answers)


# -- counts -----------------------------------------------------------------------------


def test_a_theme_counts_stored_sentences_by_brand_and_polarity(view: BrandThemes) -> None:
    reputation = row(view, "reputation")
    assert counts(reputation.client) == (2, 0, 0, 2)
    assert [(r.brand, *counts(r)) for r in reputation.rivals] == [
        ("CARR", 1, 0, 0, 1),
        ("LDI", 1, 0, 0, 1),
    ]
    assert (reputation.client.owner, reputation.rivals[0].owner) == ("client", "competitor")


def test_a_sentence_counts_once_in_a_theme_however_many_phrases_put_it_there(
    view: BrandThemes,
) -> None:
    service = row(view, "service")
    # Sentence 2 carries two service phrases and is one sentence; 2 and 4 share an answer.
    assert counts(service.client) == (1, 0, 1, 1)
    assert [(r.brand, r.positive) for r in service.rivals] == [("CARR", 1)]
    assert (service.phrases, service.top_phrases[0]) == (3, "good service")


def test_a_sentence_about_two_things_counts_under_both_themes(view: BrandThemes) -> None:
    # Sentence 5 is about CARR's standing and its service.
    assert [r.brand for r in row(view, "reputation").rivals][0] == "CARR"
    assert [r.brand for r in row(view, "service").rivals] == ["CARR"]
    assert any("do not add up" in note for note in view.notes)


def test_a_name_mix_up_is_in_no_theme(view: BrandThemes) -> None:
    # "surname" is filed under Reputation; its sentence is not about the brand.
    assert "surname" not in row(view, "reputation").top_phrases
    assert view.coverage.sentences == 7  # noqa: PLR2004 - eight rows, one a mix-up


def test_no_theme_holds_more_than_the_page_counts_for_the_brand(
    conn: sqlite3.Connection, view: BrandThemes
) -> None:
    page = build_brand_performance(conn, CLIENT, ALL)
    mood = next(b for b in page.brands if b.owner == "client").sentiment
    assert (mood.positive, mood.neutral, mood.negative) == (3, 1, 1)
    for theme in view.themes:
        assert theme.client.positive <= mood.positive
        assert theme.client.negative <= mood.negative
    assert view.scope == page.scope


def test_themes_are_ordered_by_what_they_say_of_the_client_and_dismissed_last(
    view: BrandThemes,
) -> None:
    assert [(r.theme_key, r.status) for r in view.themes] == [
        ("reputation", "approved"),
        ("service", "pending"),
        ("pricing", "dismissed"),
    ]
    assert view.brands == ["Flynn's", "CARR", "LDI"]
    assert view.built is True


# -- coverage ---------------------------------------------------------------------------


def test_coverage_says_how_much_the_themes_hold(view: BrandThemes) -> None:
    cover = view.coverage
    assert (cover.sentences, cover.with_phrases, cover.in_themes) == (7, 7, 6)
    assert (cover.phrases, cover.sorted, cover.dismissed, cover.no_theme, cover.unsorted) == (
        9,
        6,
        1,
        1,
        1,
    )
    assert cover.sorted + cover.dismissed + cover.no_theme + cover.unsorted == cover.phrases


def test_notes_name_what_is_not_reviewed_and_what_is_not_filed(view: BrandThemes) -> None:
    assert (
        "1 theme has not been reviewed. A model wrote its name: approve, rename or dismiss it "
        "before quoting." in view.notes
    )
    assert (
        "1 phrase in this scope is newer than the last theme pass and is in no theme yet."
        in view.notes
    )


def test_plural_notes_read_as_plurals(conn: sqlite3.Connection) -> None:
    pending = [t.model_copy(update={"status": "pending"}) for t in THEMES]
    fewer = [p for p in PHRASES if p.phrase != "manhattan"]
    view = build_brand_themes(conn, CLIENT, ALL, themes=pending, phrases=fewer)
    unreviewed = "3 themes have not been reviewed. A model wrote their names"
    assert any(note.startswith(unreviewed) for note in view.notes)
    assert any(n.startswith("2 phrases in this scope are newer") for n in view.notes)
    assert not any("(s)" in note for note in view.notes)


# -- quotes -----------------------------------------------------------------------------


def test_a_quote_is_the_stored_sentence_once_with_the_answers_that_carry_it(
    view: BrandThemes,
) -> None:
    quotes = row(view, "reputation").quotes
    assert [(q.sentence, q.polarity, q.answers, q.phrases) for q in quotes] == [
        (WELL_REVIEWED, "positive", 2, ["good reviews"]),
    ]
    assert quotes[0].brand == view.quotes_for == "Flynn's"
    assert quotes[0].prompt in {"is Flynn's a good copier company", "best copier leasing companies"}
    service = row(view, "service").quotes
    assert [(q.polarity, q.sentence) for q in service] == [
        ("positive", "Flynn's has good service."),
        ("negative", "Flynn's repairs can be slow."),
    ]
    assert service[0].phrases == ["good service", "quick repairs"]
    assert service[0].engine == "CHATGPT_SEARCH"


def test_a_dismissed_theme_shows_no_quote_and_keeps_its_phrase_out_of_the_others(
    view: BrandThemes,
) -> None:
    pricing = row(view, "pricing")
    assert pricing.quotes == []
    assert counts(pricing.client) == (1, 0, 0, 1)
    assert all("fair pricing" not in q.phrases for r in view.themes for q in r.quotes)


def test_quotes_can_be_about_a_rival_and_never_about_an_untracked_name(
    conn: sqlite3.Connection,
) -> None:
    rival = build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES, quotes_for="CARR")
    assert [q.sentence for q in row(rival, "reputation").quotes] == ["CARR leads the market."]
    assert rival.quotes_for == "CARR"
    with pytest.raises(ValueError, match="not a tracked brand"):
        build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES, quotes_for="Xerox")


def test_the_number_of_quotes_is_capped(conn: sqlite3.Connection) -> None:
    none = build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES, quotes=0)
    assert all(r.quotes == [] for r in none.themes)
    many = build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES, quotes=999)
    assert all(len(r.quotes) <= 3 * MAX_QUOTES for r in many.themes)


FIRST = (P3, RUN_B, CHATGPT, DEC_B)
SECOND = (P1, RUN_C, OVERVIEW, DEC_C)


def praised(path: Path, *said: tuple[tuple, str]) -> BrandThemes:
    """The themes of a market where the client's only scored sentences are these, all kind."""
    store = seed(path)
    store.record_judgements(
        [
            MentionJudgement(
                prompt_id=prompt,
                run_id=run,
                engine=engine,
                captured_at=at,
                entity="client",
                term="client",
                sentence_sha1=sentence_key(text),
                sentence=text,
                status="ok",
                polarity="positive",
                attributes=["good reviews"],
                confidence=0.9,
                model="test-judge",
                rubric_version=RUBRIC_VERSION,
                judged_at=at,
            )
            for (prompt, run, engine, at), text in said
        ]
    )
    with connect(store.path) as conn:
        return build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES)


def test_a_long_sentence_is_cut_with_a_mark(tmp_path: Path) -> None:
    long = "Flynn's " + "is praised " * 49 + "by many."  # the store keeps up to 600 characters
    view = praised(tmp_path / "l.sqlite", (FIRST, long))
    quote = row(view, "reputation").quotes[0].sentence
    assert len(quote) == 400  # noqa: PLR2004 - the cut length
    assert quote.endswith("…")


def test_a_quote_loses_its_markup_and_keeps_every_word(tmp_path: Path) -> None:
    view = praised(
        tmp_path / "m.sqlite",
        (
            FIRST,
            "- **Flynn's** is rated 5\\-star by its "
            "[customers](https://example.com/reviews?id=1&ref=(a)).",
        ),
        (SECOND, "| Flynn's | Penn Plaza \\(NYC\\) | Rated 5/5 by customers. |"),
    )
    assert sorted(q.sentence for q in row(view, "reputation").quotes) == [
        "Flynn's is rated 5-star by its customers.",
        "Flynn's · Penn Plaza (NYC) · Rated 5/5 by customers.",
    ]


def test_one_sentence_in_two_markups_is_one_quote_and_still_two_sentences(tmp_path: Path) -> None:
    view = praised(
        tmp_path / "d.sqlite",
        (FIRST, "Flynn's is well reviewed by NYC offices."),
        (SECOND, "[Flynn\u2019s](https://example.com/x) is **well reviewed** by NYC offices."),
    )
    reputation = row(view, "reputation")
    assert [(q.sentence, q.answers) for q in reputation.quotes] == [
        ("Flynn's is well reviewed by NYC offices.", 2)
    ]
    # The count is of stored sentences, and both are stored.
    assert counts(reputation.client) == (2, 0, 0, 2)


def test_a_heading_or_a_bare_name_is_counted_and_never_quoted(tmp_path: Path) -> None:
    clause = "Flynn's is praised for fast service by many reviewers"
    view = praised(
        tmp_path / "h.sqlite",
        (FIRST, "Flynn's Office Solutions"),
        (FIRST, "Flynn's 5500 Series:"),
        (FIRST, "[Flynn's](https://maps.example.com/place/1)"),
        (FIRST, clause),
        (SECOND, clause),
        (SECOND, "Flynn's is reliable."),
    )
    reputation = row(view, "reputation")
    # A whole sentence comes first, though the clause without a full stop is in more answers.
    assert [(q.sentence, q.answers) for q in reputation.quotes] == [
        ("Flynn's is reliable.", 1),
        (clause, 2),
    ]
    assert reputation.client.positive == 6  # noqa: PLR2004 - every scored sentence counts


# -- scope ------------------------------------------------------------------------------


def test_filters_narrow_the_themes_as_they_narrow_the_page(conn: sqlite3.Connection) -> None:
    overview = build_brand_themes(
        conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES, engines=["GOOGLE_AI_OVERVIEW"]
    )
    assert overview.scope.engines == ["GOOGLE_AI_OVERVIEW"]
    assert overview.coverage.sentences == 2  # noqa: PLR2004 - sentences 3 and 8
    assert counts(row(overview, "reputation").client) == (1, 0, 0, 1)
    assert row(overview, "reputation").rivals == []
    assert counts(row(overview, "service").client) == (0, 0, 0, 0)


def test_a_scope_with_no_answer_says_so(conn: sqlite3.Connection) -> None:
    view = build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES, period="2025-01")
    assert view.notes == ["No stored answer matches this period and these filters."]
    assert view.coverage.sentences == 0
    assert [r.theme_key for r in view.themes] == ["reputation", "service", "pricing"]


def test_a_malformed_period_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError):  # noqa: PT011 - the period's own message
        build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES, period="soon")


# -- before a pass, and before sentiment --------------------------------------------------


def test_a_project_with_no_theme_says_they_are_not_built(conn: sqlite3.Connection) -> None:
    view = build_brand_themes(conn, CLIENT, ALL)
    assert (view.built, view.themes) == (False, [])
    assert view.notes[0].startswith("Themes have not been built for this project.")
    assert (view.coverage.phrases, view.coverage.unsorted) == (9, 9)
    assert not any("newer than the last theme pass" in note for note in view.notes)


def test_a_project_nobody_scored_has_nothing_to_group(tmp_path: Path) -> None:
    with connect(seed(tmp_path / "n.sqlite").path) as conn:
        view = build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES)
    assert view.coverage.sentences == 0
    assert view.notes == [
        "No sentence in this scope has been scored, so there is nothing to group. Scoring "
        "sentiment is a separate paid step."
    ]
    assert all(counts(r.client) == (0, 0, 0, 0) for r in view.themes)


def test_a_phrase_filed_under_a_theme_that_is_gone_counts_as_not_filed(
    conn: sqlite3.Connection,
) -> None:
    view = build_brand_themes(conn, CLIENT, ALL, themes=THEMES[:1], phrases=PHRASES)
    assert [r.theme_key for r in view.themes] == ["reputation"]
    assert view.coverage.unsorted == 5  # noqa: PLR2004 - three service, one pricing, one never asked
