"""Priorities (ADR 0042): gaps counted from the page's tables, and stored advice beside them.

The finders are pure, so most tests hand them a small table: Acme against Globex
and Initech over 100 answers. The last part reads the market of
`test_visibility` with the scored sentences of `test_themes`, to hold every
fact to the figure the page prints.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.core.sqlite import connect
from src.modules.brand.priorities import (
    SECTIONS,
    build_brand_advice,
    find_priorities,
    platform_label,
    scope_fact,
    scope_hash,
)
from src.modules.brand.rollup import build_brand_performance
from src.modules.brand.schemas import (
    AdviceCard,
    AdviceFact,
    BrandAdvice,
    BrandEngine,
    BrandPerformance,
    BrandRow,
    BrandScope,
    BrandSentiment,
    BrandTally,
    BrandThemes,
    BrandTopic,
    NamingOrder,
    Priority,
    QuestionRow,
    SourceRow,
    ThemeRow,
    ThemeTally,
)
from src.modules.brand.themes import build_brand_themes
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.reporting.visibility import VisibilityRun, _rate
from src.modules.research.matrix import Bucket, classify
from tests.modules.brand.test_theme_sorter import judgement
from tests.modules.brand.test_themes import ALL, PHRASES, THEMES, scored
from tests.modules.reporting.test_visibility import CHATGPT, CLIENT, OVERVIEW, P3

ACME, GLOBEX, INITECH = "Acme", "Globex", "Initech"
CHAT, VIEW, MODE = "CHATGPT_SEARCH", "GOOGLE_AI_OVERVIEW", "GOOGLE_AI_MODE"
NOW = datetime(2026, 12, 30, 9, tzinfo=UTC)


def mood(positive: int = 0, neutral: int = 0, negative: int = 0) -> BrandSentiment:
    return BrandSentiment(
        positive=positive,
        neutral=neutral,
        negative=negative,
        favourable=_rate(positive, positive + neutral + negative),
    )


def on(engine: str, named: tuple[int, int], said: BrandSentiment | None = None) -> BrandEngine:
    return BrandEngine(
        engine=engine, named=_rate(*named), order=NamingOrder(), sentiment=said or mood()
    )


def brand(  # noqa: PLR0913 - one argument per column of the table
    name: str,
    named: int,
    *,
    total: int = 100,
    first: int = 0,
    mean: float | None = None,
    cited: int = 0,
    share: float | None = None,
    said: BrandSentiment | None = None,
    engines: tuple[BrandEngine, ...] = (),
) -> BrandRow:
    return BrandRow(
        brand=name,
        owner="client" if name == ACME else "competitor",
        named=_rate(named, total),
        share=share,
        order=NamingOrder(mean=mean, placed=named if mean is not None else 0, first=first),
        cited=_rate(cited, total),
        sentiment=said or mood(),
        engines=list(engines),
    )


def question(prompt_id: str, text: str, answers: int, ours: int, theirs: int) -> QuestionRow:
    outcome, settled = classify(ours, theirs, answers)
    tallies = [BrandTally(brand=GLOBEX, owner="competitor", answers=theirs)] if theirs else []
    if ours:
        tallies.append(BrandTally(brand=ACME, owner="client", answers=ours))
    return QuestionRow(
        prompt_id=prompt_id,
        prompt=text,
        topic="Buying",
        intent="commercial",
        names="none",
        answers=answers,
        client=_rate(ours, answers),
        outcome=outcome,
        settled=settled,
        top_rival=GLOBEX if theirs else "",
        brands=tallies,
    )


def source(domain: str, answers: int, ours: int, theirs: int, owner: str = "other") -> SourceRow:
    return SourceRow(
        key=domain,
        domain=domain,
        owner=owner,  # type: ignore[arg-type]
        citations=answers,
        answers=answers,
        prompts=1,
        brands=[
            BrandTally(brand=GLOBEX, owner="competitor", answers=theirs),
            BrandTally(brand=ACME, owner="client", answers=ours),
        ],
    )


def topic(name: str, named: tuple[int, int], prompts: int = 4) -> BrandTopic:
    return BrandTopic(
        topic=name, prompts=prompts, share=0.5, answers=named[1], client=_rate(*named)
    )


def table(
    *brands: BrandRow,
    questions: tuple[QuestionRow, ...] = (),
    topics: tuple[BrandTopic, ...] = (),
    domains: tuple[SourceRow, ...] = (),
    answers: int = 100,
) -> BrandPerformance:
    return BrandPerformance(
        scope=BrandScope(
            lob="Widgets",
            brand=ACME,
            period="2026-12",
            runs=[VisibilityRun(run_id="run-a", started_at=NOW)],
            engines=[CHAT, VIEW],
            prompts=20,
            answers=answers,
        ),
        brands=list(brands),
        questions=list(questions),
        topics=list(topics),
        domains=list(domains),
        total_questions=20,
    )


def theme(
    key: str, label: str, ours: tuple[int, int, int], status: str = "approved", **rivals: int
):
    def tally(name: str, counts: tuple[int, int, int]) -> ThemeTally:
        return ThemeTally(
            brand=name,
            owner="client" if name == ACME else "competitor",
            positive=counts[0],
            neutral=counts[1],
            negative=counts[2],
        )

    return ThemeRow(
        theme_key=key,
        label=label,
        status=status,  # type: ignore[arg-type]
        client=tally(ACME, ours),
        rivals=[tally(name, (positive, 0, 0)) for name, positive in rivals.items()],
    )


def themed(*rows: ThemeRow) -> BrandThemes:
    return BrandThemes(
        scope=table().scope, brands=[ACME, GLOBEX, INITECH], built=True, themes=list(rows)
    )


def one(found: list[Priority], key: str) -> Priority:
    return next(p for p in found if p.key == key)


def keys(found: list[Priority]) -> list[str]:
    return [p.key for p in found]


def said(priority: Priority) -> list[str]:
    return [fact.statement for fact in priority.facts]


# -- brand performance -------------------------------------------------------------------


def test_a_settled_lead_is_a_priority_with_both_counts() -> None:
    found = find_priorities(
        table(brand(ACME, 20, share=0.2), brand(GLOBEX, 50, share=0.5), brand(INITECH, 30))
    )
    behind = one(found, "behind-leader")
    assert (behind.section, behind.size, behind.unit, behind.rank) == (
        "performance",
        30,
        "answers",
        1,
    )
    assert behind.title == "Globex is named in more answers than Acme"
    assert said(behind) == [
        "Acme is named in 20 of 100 answers (20%).",
        "Globex is named in 50 of 100 answers (50%).",
        "Acme holds 20% of the mentions of tracked brands.",
        "Globex holds 50% of the mentions of tracked brands.",
    ]
    assert [(f.hits, f.total, f.platform) for f in behind.facts[:2]] == [
        (20, 100, ""),
        (50, 100, ""),
    ]


def test_a_lead_too_close_to_call_is_no_priority() -> None:
    # 20 and 26 of 100: the 95% ranges overlap.
    assert "behind-leader" not in keys(find_priorities(table(brand(ACME, 20), brand(GLOBEX, 26))))
    assert "behind-leader" not in keys(find_priorities(table(brand(ACME, 50), brand(GLOBEX, 20))))


def test_named_after_another_brand_more_often_than_first() -> None:
    found = find_priorities(
        table(brand(ACME, 40, first=10, mean=2.5), brand(GLOBEX, 60, first=45, mean=1.3))
    )
    late = one(found, "named-late")
    assert (late.size, late.unit) == (30, "answers")
    assert said(late) == [
        "Acme is the first tracked brand named in 10 of the 40 answers that name it; "
        "its average place is 2.50.",
        "Globex is the first tracked brand named in 45 of the 60 answers that name it; "
        "its average place is 1.30.",
    ]


@pytest.mark.parametrize(
    ("named", "first"),
    [(40, 20), (40, 30), (4, 0)],  # first in half, in most, and too few answers to say
)
def test_named_first_often_enough_or_too_rarely_named_is_no_priority(
    named: int, first: int
) -> None:
    found = find_priorities(table(brand(ACME, named, first=first, mean=1.5), brand(GLOBEX, 10)))
    assert "named-late" not in keys(found)


def test_named_far_more_often_than_linked() -> None:
    found = find_priorities(table(brand(ACME, 60, cited=10), brand(GLOBEX, 10)))
    gap = one(found, "not-linked")
    assert (gap.size, said(gap)[1]) == (
        50,
        "A page of Acme's own site is linked in 10 of 100 answers (10%).",
    )
    close = find_priorities(table(brand(ACME, 60, cited=55), brand(GLOBEX, 10)))
    assert "not-linked" not in keys(close)


# -- what drives it ----------------------------------------------------------------------


def test_the_weakest_platform_is_a_priority_and_its_facts_say_which_platform() -> None:
    acme = brand(ACME, 46, engines=(on(CHAT, (6, 50)), on(VIEW, (40, 50)), on(MODE, (0, 1))))
    low = one(find_priorities(table(acme, brand(GLOBEX, 10))), "platform-low")
    assert (low.section, low.size) == ("drivers", 44)
    assert low.title == "Acme is named least on ChatGPT Search"
    assert said(low) == [
        "Acme is named in 6 of 50 answers (12%) on ChatGPT Search.",
        "Acme is named in 40 of 50 answers (80%) on Google AI Overview.",
        "Acme is named in 46 of 100 answers (46%).",
    ]
    # One answer on a platform is not a sample, and the overall fact carries no platform.
    assert [f.platform for f in low.facts] == [CHAT, VIEW, ""]
    assert len({f.fact_id for f in low.facts}) == 3  # noqa: PLR2004


def test_platforms_too_close_to_call_make_no_priority() -> None:
    acme = brand(ACME, 45, engines=(on(CHAT, (20, 50)), on(VIEW, (25, 50))))
    assert "platform-low" not in keys(find_priorities(table(acme, brand(GLOBEX, 10))))
    alone = brand(ACME, 6, engines=(on(CHAT, (6, 50)),))
    assert "platform-low" not in keys(find_priorities(table(alone, brand(GLOBEX, 10))))


def test_questions_a_rival_owns_count_their_answers_and_name_three() -> None:
    asked = tuple(question(f"q{i}", f"best widget {i}", 6, 0, 6 - i) for i in range(4))
    found = find_priorities(
        table(
            brand(ACME, 10), brand(GLOBEX, 30), questions=(*asked, question("q9", "ours", 6, 6, 0))
        )
    )
    missing = one(found, "questions-missing")
    assert (missing.size, missing.unit, len(missing.facts)) == (24, "answers", 4)
    assert said(missing)[:2] == [
        "In 4 of the 20 questions a rival is named and Acme is in no answer (24 answers).",
        '"best widget 0": Globex is named in 6 of 6 answers and Acme in none.',
    ]
    assert missing.facts[1].fact_id == "question:q0"


def test_a_question_lost_by_a_settled_margin_is_weak_and_a_close_one_is_not() -> None:
    lost = question("q1", "widget makers", 10, 1, 9)
    close = question("q2", "widget shops", 10, 4, 5)
    found = find_priorities(table(brand(ACME, 10), brand(GLOBEX, 30), questions=(lost, close)))
    weak = one(found, "questions-weak")
    assert weak.size == 9  # noqa: PLR2004 - the answers of the settled question that leave Acme out
    assert said(weak) == [
        "In 1 of the 20 questions a rival is named clearly more often: Acme is in 1 of their "
        "10 answers.",
        '"widget makers": Globex is named in 9 of 10 answers and Acme in 1.',
    ]


def test_a_site_whose_answers_name_a_rival_more_is_a_priority() -> None:
    found = find_priorities(
        table(
            brand(ACME, 10),
            brand(GLOBEX, 30),
            domains=(
                source("reviews.example", 12, 2, 9),
                source("close.example", 12, 5, 6),
                source("globex.example", 20, 0, 20, owner="competitor"),
            ),
        )
    )
    lean = one(found, "sources-lean-rival")
    assert lean.size == 7  # noqa: PLR2004 - nine answers name Globex, two name Acme
    assert said(lean) == [
        "reviews.example is cited in 12 answers: Globex is named in 9 of them and Acme in 2."
    ]


def test_one_or_two_answers_or_sentences_are_not_a_gap() -> None:
    """The tables still show them; the list keeps to gaps of three or more."""
    small = table(
        brand(ACME, 30, cited=30, said=mood(10, 5, 2)),
        brand(GLOBEX, 30),
        questions=(
            question("q1", "best widget", 2, 0, 2),
            question("q2", "what is a widget", 2, 0, 0),
        ),
    )
    themes = themed(theme("service", "Service", (4, 0, 2)))
    assert find_priorities(small, themes) == []
    larger = table(
        brand(ACME, 30, cited=30, said=mood(10, 5, 3)),
        brand(GLOBEX, 30),
        questions=(
            question("q1", "best widget", 3, 0, 3),
            question("q2", "what is a widget", 3, 0, 0),
        ),
    )
    found = find_priorities(larger, themed(theme("service", "Service", (4, 0, 3))))
    assert [(p.key, p.size) for p in found] == [
        ("questions-missing", 3),
        ("negative-sentences", 3),
        ("theme-negative:service", 3),
        ("questions-open", 3),
    ]


# -- how the brand is described ----------------------------------------------------------


def test_negative_sentences_are_a_priority_counted_in_sentences() -> None:
    found = find_priorities(table(brand(ACME, 30, said=mood(10, 5, 3)), brand(GLOBEX, 10)))
    negative = one(found, "negative-sentences")
    assert (negative.section, negative.size, negative.unit) == ("perception", 3, "sentences")
    assert said(negative) == [
        "Of the 18 scored sentences about Acme: 3 negative, 5 neutral, 10 positive."
    ]
    assert "negative-sentences" not in keys(
        find_priorities(table(brand(ACME, 30, said=mood(10, 5))))
    )


def test_the_platform_that_describes_the_brand_least_favourably() -> None:
    acme = brand(
        ACME,
        60,
        said=mood(50, 30, 0),
        engines=(on(CHAT, (30, 50), mood(40, 10)), on(VIEW, (30, 50), mood(10, 20))),
    )
    low = one(find_priorities(table(acme, brand(GLOBEX, 10))), "platform-sentiment")
    assert (low.size, low.unit) == (20, "sentences")
    assert said(low) == [
        "10 of 30 scored sentences (33%) about Acme on Google AI Overview are favourable.",
        "40 of 50 scored sentences (80%) about Acme on ChatGPT Search are favourable.",
        "50 of 80 scored sentences (62%) about Acme are favourable.",
    ]
    assert [f.platform for f in low.facts] == [VIEW, CHAT, ""]


def test_a_theme_with_criticism_and_a_theme_only_rivals_are_praised_in() -> None:
    themes = themed(
        theme("service", "Service", (4, 1, 3), status="pending"),
        theme("price", "Price", (0, 0, 0), Globex=5, Initech=1),
        theme("range", "Range", (0, 0, 0), Globex=2),
        theme("reach", "Reach", (2, 0, 0), Globex=9),
        theme("gone", "Gone", (0, 0, 4), status="dismissed"),
    )
    found = find_priorities(table(brand(ACME, 30), brand(GLOBEX, 10)), themes)
    perception = [p for p in found if p.section == "perception"]
    assert keys(perception) == ["theme-rival-only:price", "theme-negative:service"]
    criticised, absent = perception[1], perception[0]
    assert (criticised.size, criticised.unreviewed) == (3, True)
    assert said(criticised) == [
        'Theme "Service": 4 positive, 1 neutral and 3 negative scored sentences about Acme.'
    ]
    assert (absent.size, absent.unreviewed) == (5, False)
    assert said(absent) == [
        'Theme "Price": no scored sentence about Acme.',
        'Theme "Price": 5 positive, 0 neutral and 0 negative scored sentences about Globex.',
        'Theme "Price": 1 positive, 0 neutral and 0 negative scored sentences about Initech.',
    ]


def test_a_fact_about_how_a_rival_is_described_is_marked() -> None:
    themes = themed(theme("price", "Price", (0, 0, 0), Globex=5))
    absent = one(
        find_priorities(table(brand(ACME, 30), brand(GLOBEX, 10)), themes), "theme-rival-only:price"
    )
    assert [f.rival_sentiment for f in absent.facts] == [False, True]
    everything = find_priorities(
        table(brand(ACME, 20, said=mood(1, 1, 1)), brand(GLOBEX, 50, said=mood(9, 0, 0)))
    )
    assert not any(f.rival_sentiment for p in everything for f in p.facts)


# -- what people ask ---------------------------------------------------------------------


def test_the_topic_the_brand_is_named_least_in() -> None:
    found = find_priorities(
        table(
            brand(ACME, 46),
            brand(GLOBEX, 10),
            topics=(
                topic("Buying", (6, 50), 9),
                topic("Basics", (40, 50), 11),
                topic("Odd", (0, 1)),
            ),
        )
    )
    low = one(found, "topic-low")
    assert (low.section, low.size, low.title) == (
        "questions",
        44,
        'Acme is named least in the topic "Buying"',
    )
    assert said(low) == [
        'Topic "Buying": Acme is named in 6 of 50 answers (12%), over 9 questions.',
        'Topic "Basics": Acme is named in 40 of 50 answers (80%), over 11 questions.',
    ]


def test_questions_no_tracked_brand_is_named_in() -> None:
    found = find_priorities(
        table(
            brand(ACME, 10),
            brand(GLOBEX, 10),
            questions=(
                question("q1", "what is a widget", 6, 0, 0),
                question("q2", "widget tax", 4, 0, 0),
            ),
        )
    )
    open_field = one(found, "questions-open")
    assert (open_field.size, open_field.section) == (10, "questions")
    assert said(open_field) == [
        "In 2 of the 20 questions no tracked brand is named in any answer (10 answers).",
        '"what is a widget": no tracked brand is named in 6 answers.',
        '"widget tax": no tracked brand is named in 4 answers.',
    ]


# -- the list ----------------------------------------------------------------------------


def test_priorities_are_ranked_by_size_inside_a_section_and_sections_keep_their_order() -> None:
    acme = brand(
        ACME,
        20,
        first=2,
        mean=3.0,
        cited=0,
        said=mood(5, 0, 4),
        engines=(on(CHAT, (2, 50)), on(VIEW, (18, 50))),
    )
    found = find_priorities(
        table(
            acme,
            brand(GLOBEX, 70, first=60, mean=1.1),
            questions=(question("q1", "widgets", 6, 0, 6), question("q2", "what", 5, 0, 0)),
        )
    )
    assert keys(found) == [
        "behind-leader",  # 50 answers
        "not-linked",  # 20
        "named-late",  # 16
        "platform-low",  # 48
        "questions-missing",  # 6
        "negative-sentences",
        "questions-open",
    ]
    assert [p.rank for p in found] == [1, 2, 3, 1, 2, 1, 1]
    sections = [p.section for p in found]
    assert sections == sorted(sections, key=SECTIONS.index)


def test_a_table_with_no_client_or_no_answer_has_no_priority() -> None:
    assert find_priorities(table(brand(GLOBEX, 50))) == []
    assert (
        find_priorities(table(brand(ACME, 0, total=0), brand(GLOBEX, 0, total=0), answers=0)) == []
    )


def test_a_long_question_is_cut_to_one_line() -> None:
    text = "best widget\nfor a very long " + "long " * 40 + "office"
    found = find_priorities(
        table(brand(ACME, 10), brand(GLOBEX, 30), questions=(question("q1", text, 6, 0, 6),))
    )
    quoted = one(found, "questions-missing").facts[1].statement
    assert "\n" not in quoted
    assert "…" in quoted
    assert len(quoted) < 220  # noqa: PLR2004


def test_a_platform_is_named_as_the_reports_name_it() -> None:
    assert platform_label("GOOGLE_AI_MODE") == "Google AI Mode"
    assert platform_label("SOME_NEW_ENGINE") == "Some New Engine"


def test_the_scope_fact_counts_answers_and_carries_no_date() -> None:
    fact = scope_fact(table().scope)
    assert fact.statement == "100 answers to 20 questions on ChatGPT Search and Google AI Overview."
    assert (fact.fact_id, "2026" in fact.statement) == ("scope", False)


def test_the_fingerprint_moves_with_the_runs_the_answers_and_the_brands() -> None:
    scope = table().scope
    same = scope_hash(scope, [ACME, GLOBEX])
    assert same == scope_hash(scope.model_copy(), [ACME, GLOBEX])
    later = [*scope.runs, VisibilityRun(run_id="run-b", started_at=NOW)]
    assert same != scope_hash(scope.model_copy(update={"runs": later}), [ACME, GLOBEX])
    assert same != scope_hash(scope.model_copy(update={"answers": 101}), [ACME, GLOBEX])
    assert same != scope_hash(scope, [ACME, GLOBEX, INITECH])
    assert same != scope_hash(scope.model_copy(update={"period": "all"}), [ACME, GLOBEX])


# -- over stored answers -----------------------------------------------------------------


COMPLAINTS = [
    judgement(P3, "Flynn's takes days to answer a service call.", "negative", ["slow repairs"]),
    judgement(P3, "Flynn's technicians often arrive late.", "negative", ["slow repairs"]),
]


def criticised(path: Path) -> Path:
    """The scored market with two more complaints, so its gaps reach three sentences."""
    scored(path)
    TimeSeriesDB(path).record_judgements(COMPLAINTS)
    return path


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(criticised(tmp_path / "t.sqlite"))
    yield connection
    connection.close()


def advice(conn: sqlite3.Connection, **given: object) -> BrandAdvice:
    return build_brand_advice(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES, **given)  # type: ignore[arg-type]


def card(view: BrandAdvice, priority: Priority, **given: object) -> AdviceCard:
    fields: dict[str, object] = {
        "project_id": "p1",
        "advice_id": f"a-{priority.key}",
        "period": view.scope.period,
        "scope_hash": view.scope_hash,
        "priority_key": priority.key,
        "section": priority.section,
        "title": "A title",
        "body": "A body.",
        "steps": ["Do one thing."],
        "facts": [scope_fact(view.scope), *priority.facts],
        "created_at": NOW,
    }
    return AdviceCard(**(fields | given))  # type: ignore[arg-type]


def test_every_fact_is_a_figure_the_page_prints(conn: sqlite3.Connection) -> None:
    view = advice(conn)
    page = build_brand_performance(conn, CLIENT, ALL)
    themes = build_brand_themes(conn, CLIENT, ALL, themes=THEMES, phrases=PHRASES)
    assert view.scope == page.scope
    assert keys(view.priorities) == [
        "negative-sentences",
        "theme-negative:service",
        "questions-open",
    ]
    ours = next(b for b in page.brands if b.owner == "client")
    negative = one(view.priorities, "negative-sentences").facts[0]
    assert (negative.hits, negative.total) == (
        ours.sentiment.negative,
        ours.sentiment.favourable.total,
    )
    service = next(t for t in themes.themes if t.theme_key == "service")
    complaints = one(view.priorities, "theme-negative:service")
    assert (complaints.size, complaints.unreviewed) == (service.client.negative, True)
    assert (negative.hits, complaints.size) == (3, 3)
    open_field = one(view.priorities, "questions-open")
    assert open_field.facts[0].hits == page.question_outcomes[Bucket.OPEN.value]
    assert open_field.facts[0].total == page.total_questions


def test_a_period_with_no_advice_says_how_it_is_written(conn: sqlite3.Connection) -> None:
    view = advice(conn)
    assert (view.cards, view.filtered) == ([], False)
    assert any("No advice has been written" in note for note in view.notes)
    assert any("not reviewed" in note for note in view.notes)


def test_a_stored_card_that_still_holds_is_current(conn: sqlite3.Connection) -> None:
    first = advice(conn)
    stored = card(first, one(first.priorities, "negative-sentences"))
    view = advice(conn, cards=[stored])
    assert [(c.advice_id, c.current, c.moved, c.closed) for c in view.cards] == [
        ("a-negative-sentences", True, [], False)
    ]
    assert any("1 advice card has not been reviewed" in note for note in view.notes)
    approved = advice(conn, cards=[stored.model_copy(update={"status": "approved"})])
    assert not any("not been reviewed" in note for note in approved.notes if "advice card" in note)


def test_a_card_says_which_of_its_facts_have_moved(conn: sqlite3.Connection) -> None:
    first = advice(conn)
    priority = one(first.priorities, "negative-sentences")
    old = priority.facts[0].model_copy(
        update={"statement": "3 of the 9 scored sentences were negative."}
    )
    gone = AdviceFact(fact_id="named:Nobody", statement="Nobody is named in 4 of 9 answers (44%).")
    stored = card(
        first, priority, facts=[scope_fact(first.scope), old, gone], scope_hash="an-older-scope"
    )
    shown = advice(conn, cards=[stored]).cards[0]
    assert shown.current is False
    assert [(m.fact_id, m.was, m.now) for m in shown.moved] == [
        (old.fact_id, old.statement, priority.facts[0].statement),
        ("named:Nobody", gone.statement, ""),
    ]
    assert any(
        "written before the figures last changed" in n for n in advice(conn, cards=[stored]).notes
    )


def test_the_newest_card_of_a_priority_is_the_one_shown(conn: sqlite3.Connection) -> None:
    first = advice(conn)
    priority = one(first.priorities, "negative-sentences")
    older = card(
        first, priority, advice_id="old", title="Older", created_at=NOW - timedelta(days=3)
    )
    newer = card(first, priority, advice_id="new", title="Newer")
    other = card(first, priority, advice_id="nov", period="2026-11")
    view = advice(conn, cards=[newer, older, other])
    assert [c.advice_id for c in view.cards] == ["new"]


def test_cards_follow_the_order_of_the_priorities(conn: sqlite3.Connection) -> None:
    first = advice(conn)
    stored = [card(first, p) for p in reversed(first.priorities)]
    # A card whose gap is no longer counted stays, last in its section.
    closed = card(
        first,
        first.priorities[0],
        advice_id="closed",
        priority_key="platform-sentiment",
        section="perception",
    )
    view = advice(conn, cards=[closed, *stored])
    assert [c.priority_key for c in view.cards] == [
        "negative-sentences",
        "theme-negative:service",
        "platform-sentiment",
        "questions-open",
    ]
    assert [c.closed for c in view.cards] == [False, False, True, False]
    assert any("1 advice card was written before the figures last changed" in n for n in view.notes)


def test_a_filter_keeps_the_priorities_and_leaves_the_advice_out(conn: sqlite3.Connection) -> None:
    first = advice(conn)
    stored = [card(first, p) for p in first.priorities]
    for given in ({"engines": [CHATGPT.value]}, {"topic": "Basics"}, {"names": "none"}):
        view = advice(conn, cards=stored, **given)
        assert (view.filtered, view.cards) == (True, [])
        assert any("left out while a filter is on" in note for note in view.notes)
    # The priorities follow the filter: one platform holds one open answer and no
    # scored complaint, so nothing there is large enough to list.
    one_platform = advice(conn, engines=[OVERVIEW.value])
    assert one_platform.scope.engines == [OVERVIEW.value]
    assert one_platform.priorities == []
    assert any("No gap is large enough" in note for note in one_platform.notes)
    chat = advice(conn, engines=[CHATGPT.value])
    assert keys(chat.priorities)[:2] == ["negative-sentences", "theme-negative:service"]


def test_a_scope_with_no_answer_has_a_reason_and_nothing_else(conn: sqlite3.Connection) -> None:
    view = advice(conn, period="2026-W01")
    assert (view.priorities, view.cards) == ([], [])
    assert view.notes == ["No stored answer matches this period and these filters."]


def test_a_period_that_is_not_one_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="period"):
        advice(conn, period="soon")
