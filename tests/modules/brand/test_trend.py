"""Brand performance over time (ADR 0040), over the small market of `test_visibility`.

Three runs. Who each answer names, in order:

    week 47 (20 Nov)   P1 ChatGPT   Flynn's
    week 49 (5 Dec)    P1 ChatGPT   CARR, LDI
                       P2 ChatGPT   -
                       P3 ChatGPT   Flynn's
                       P4 ChatGPT   -
    week 51 (18 Dec)   P1 ChatGPT   LDI
                       P1 Overview  Flynn's, CARR
                       P2 ChatGPT   -
                       P2 Overview  (no text)
                       P3 ChatGPT   Flynn's
                       P4 ChatGPT   -

So Flynn's is named in 1 of 1, then 1 of 4, then 2 of 6; weeks 48 and 50 hold no run.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from src.core.sqlite import connect
from src.modules.brand.periods import Grain
from src.modules.brand.rollup import build_brand_performance
from src.modules.brand.schemas import BrandTrend, TrendBrand
from src.modules.brand.trend import build_brand_trend
from src.modules.prompt_tracking.schemas import MentionJudgement
from src.modules.prompt_tracking.sentiment import RUBRIC_VERSION, sentence_key
from src.modules.reporting.visibility import Enrichment
from src.modules.research.schemas import DecisionStatus
from tests.modules.reporting.test_visibility import (
    CHATGPT,
    CLIENT,
    DEC_B,
    OVERVIEW,
    P1,
    P3,
    PROMPTS,
    RUN_B,
    RUN_NOV,
    ruling,
    seed,
)

ALL = list(PROMPTS)
WEEKS = ["2026-W47", "2026-W48", "2026-W49", "2026-W50", "2026-W51"]


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(seed(tmp_path / "t.sqlite").path)
    yield connection
    connection.close()


@pytest.fixture
def weekly(conn: sqlite3.Connection) -> BrandTrend:
    return build_brand_trend(conn, CLIENT, ALL, grain="week")


def line(trend: BrandTrend, name: str) -> TrendBrand:
    return next(b for b in trend.brands if b.brand == name)


def named(trend: BrandTrend, name: str) -> list[tuple[int, int] | None]:
    return [(c.named.hits, c.named.total) if c else None for c in line(trend, name).points]


def test_one_point_a_week_and_a_week_without_a_run_is_a_gap(weekly: BrandTrend) -> None:
    assert [p.key for p in weekly.points] == WEEKS
    assert [(p.runs, p.answers, p.prompts) for p in weekly.points] == [
        (1, 1, 1),
        (0, 0, 0),
        (1, 4, 4),
        (0, 0, 0),
        (1, 6, 4),
    ]
    assert (weekly.points[0].start, weekly.points[0].end) == (
        date(2026, 11, 16),
        date(2026, 11, 22),
    )
    assert named(weekly, "Flynn's") == [(1, 1), None, (1, 4), None, (2, 6)]
    assert named(weekly, "CARR") == [(0, 1), None, (1, 4), None, (1, 6)]
    assert any("2 weeks " in note and "gaps, not as zero" in note for note in weekly.notes)


def test_share_and_naming_order_are_counted_inside_each_period(weekly: BrandTrend) -> None:
    ours, carr, ldi = (line(weekly, name).points for name in ("Flynn's", "CARR", "LDI"))
    assert [c.share for c in (ours[2], carr[2], ldi[2]) if c] == [0.3333, 0.3333, 0.3333]
    assert [c.share for c in (ours[4], carr[4], ldi[4]) if c] == [0.5, 0.25, 0.25]
    assert [c.order.mean for c in (ours[4], carr[4], ldi[4]) if c] == [1.0, 2.0, 1.0]
    assert carr[0] is not None
    assert (carr[0].share, carr[0].order.mean) == (0.0, None)


def test_the_client_comes_first_then_rivals_by_how_often_they_are_named(
    weekly: BrandTrend,
) -> None:
    assert [(b.brand, b.owner, b.named) for b in weekly.brands] == [
        ("Flynn's", "client", 4),
        ("CARR", "competitor", 2),
        ("LDI", "competitor", 2),
    ]


@pytest.mark.parametrize(("grain", "period"), [("month", "2026-12"), ("week", "2026-W51")])
def test_a_point_is_the_page_for_that_period(
    conn: sqlite3.Connection, grain: Grain, period: str
) -> None:
    trend = build_brand_trend(conn, CLIENT, ALL, grain=grain)
    page = build_brand_performance(conn, CLIENT, ALL, period=period)
    at = [p.key for p in trend.points].index(period)
    assert trend.points[at].answers == page.scope.answers
    for row in page.brands:
        cell = line(trend, row.brand).points[at]
        assert cell is not None
        assert (cell.named, cell.share, cell.order, cell.cited) == (
            row.named,
            row.share,
            row.order,
            row.cited,
        )


def test_months_pool_the_runs_that_started_in_them(conn: sqlite3.Connection) -> None:
    monthly = build_brand_trend(conn, CLIENT, ALL, grain="month")
    assert [(p.key, p.runs, p.answers) for p in monthly.points] == [
        ("2026-11", 1, 1),
        ("2026-12", 2, 10),
    ]
    assert named(monthly, "Flynn's") == [(1, 1), (3, 10)]


def test_a_period_asked_something_else_says_what_changed(weekly: BrandTrend) -> None:
    assert [c.model_dump() for c in weekly.changes] == [
        {
            "index": 2,
            "prompts_added": 3,
            "prompts_removed": 0,
            "engines_added": [],
            "engines_removed": [],
        },
        {
            "index": 4,
            "prompts_added": 0,
            "prompts_removed": 0,
            "engines_added": [OVERVIEW.value],
            "engines_removed": [],
        },
    ]
    assert any("questions asked changed" in note for note in weekly.notes)
    assert any("platforms sampled changed" in note for note in weekly.notes)


def test_same_questions_only_keeps_what_every_period_asked(conn: sqlite3.Connection) -> None:
    trend = build_brand_trend(conn, CLIENT, ALL, grain="week", matched=True)
    assert (trend.scope.matched, trend.scope.prompts, trend.scope.answers) == (True, 1, 4)
    assert [p.answers for p in trend.points] == [1, 0, 1, 0, 2]
    assert named(trend, "Flynn's") == [(1, 1), None, (0, 1), None, (1, 2)]
    assert all(not (c.prompts_added or c.prompts_removed) for c in trend.changes)
    assert any("1 question was asked in every period" in note for note in trend.notes)
    assert not any("questions asked changed" in note for note in trend.notes)


def test_no_question_in_every_period_is_said_not_drawn(tmp_path: Path) -> None:
    store = seed(tmp_path / "n.sqlite")
    with sqlite3.connect(store.path) as raw:
        raw.execute("DELETE FROM answer_samples WHERE prompt_id = ? AND run_id != ?", (P1, RUN_NOV))
    with connect(store.path) as conn:
        trend = build_brand_trend(conn, CLIENT, ALL, grain="week", matched=True)
        loose = build_brand_trend(conn, CLIENT, ALL, grain="week")
    assert [p.answers for p in loose.points] == [1, 0, 3, 0, 4]
    assert (trend.points, trend.brands) == ([], [])
    assert trend.notes == ["No question was asked in every period shown."]


def test_a_filter_that_matches_nothing_is_an_empty_trend(conn: sqlite3.Connection) -> None:
    empty = build_brand_trend(conn, CLIENT, ALL, grain="week", topic="Nope", matched=True)
    assert (empty.points, empty.brands) == ([], [])
    assert empty.notes == ["No stored answer matches these dates and filters."]


def test_filters_and_days_narrow_the_axis(conn: sqlite3.Connection) -> None:
    december = build_brand_trend(conn, CLIENT, ALL, grain="week", date_from=date(2026, 12, 1))
    assert [p.key for p in december.points] == ["2026-W49", "2026-W50", "2026-W51"]
    assert (
        "1 week between the first and the last holds no answer in this scope. It is drawn as "
        "a gap, not as zero."
    ) in december.notes
    # Both December runs asked the same four questions, so nothing is left out.
    same = build_brand_trend(
        conn, CLIENT, ALL, grain="week", date_from=date(2026, 12, 1), matched=True
    )
    assert (
        "Same questions only: 4 questions were asked in every period shown; none is left out."
    ) in same.notes
    overview = build_brand_trend(conn, CLIENT, ALL, grain="week", engines=[OVERVIEW.value])
    assert [(p.key, p.answers) for p in overview.points] == [("2026-W51", 2)]
    assert any("Only one week holds a run" in note for note in overview.notes)


def test_only_the_newest_periods_are_kept_and_the_rest_counted(conn: sqlite3.Connection) -> None:
    trend = build_brand_trend(conn, CLIENT, ALL, grain="week", points=1)
    assert [p.key for p in trend.points] == ["2026-W51"]
    # Weeks 47 and 49 hold a run and are left off; the empty weeks are not counted.
    assert "The newest 1 period is shown; 2 older weeks with a run are not." in trend.notes
    most = build_brand_trend(conn, CLIENT, ALL, grain="week", points=4)
    # Four periods are kept; the empty week that would open the axis is dropped.
    assert [p.key for p in most.points] == ["2026-W49", "2026-W50", "2026-W51"]
    assert "The newest 3 periods are shown; 1 older week with a run is not." in most.notes


def test_sentiment_is_per_period_and_unscored_is_not_zero(tmp_path: Path) -> None:
    store = seed(tmp_path / "s.sqlite")
    text = "Flynn's is well reviewed."
    store.record_judgements(
        [
            MentionJudgement(
                prompt_id=P3,
                run_id=RUN_B,
                engine=CHATGPT,
                captured_at=DEC_B,
                entity="client",
                term="client",
                sentence_sha1=sentence_key(text),
                sentence=text,
                status="ok",
                polarity="positive",
                attributes=[],
                confidence=0.9,
                model="test-judge",
                rubric_version=RUBRIC_VERSION,
                judged_at=DEC_B,
            )
        ]
    )
    with connect(store.path) as conn:
        trend = build_brand_trend(conn, CLIENT, ALL, grain="week")
    scored = [
        (c.favourable.hits, c.favourable.total) if c else None
        for c in line(trend, "Flynn's").points
    ]
    assert scored == [(0, 0), None, (1, 1), None, (0, 0)]
    last = line(trend, "Flynn's").points[4]
    assert last is not None
    assert last.favourable.rate is None


def test_a_rival_accepted_today_is_counted_back_through_every_period(
    conn: sqlite3.Connection,
) -> None:
    extra = Enrichment(decisions=[ruling("Xerox", DecisionStatus.RIVAL)])
    trend = build_brand_trend(conn, CLIENT, ALL, grain="week", enrichment=extra)
    # "CARR, LDI and Xerox", "Xerox says" on 5 Dec; "Xerox too", "CARR and Xerox" on 18 Dec.
    assert named(trend, "Xerox") == [(0, 1), None, (2, 4), None, (2, 6)]


def test_a_period_kept_only_as_excerpts_is_a_gap_with_a_reason(tmp_path: Path) -> None:
    store = seed(tmp_path / "x.sqlite")
    with sqlite3.connect(store.path) as raw:
        raw.execute("UPDATE answer_samples SET answer_text = '' WHERE run_id = ?", (RUN_B,))
    with connect(store.path) as conn:
        trend = build_brand_trend(conn, CLIENT, ALL, grain="week")
        only = build_brand_trend(
            conn, CLIENT, ALL, grain="week", date_from=date(2026, 12, 1), date_to=date(2026, 12, 6)
        )
    assert named(trend, "Flynn's") == [(1, 1), None, None, None, (2, 6)]
    assert trend.scope.unreadable_answers == 4
    assert any("4 older answers kept only a cut excerpt" in note for note in trend.notes)
    assert only.points == []
    assert "kept only a cut excerpt" in only.notes[0]


def test_no_run_is_an_empty_trend_with_a_reason(conn: sqlite3.Connection) -> None:
    trend = build_brand_trend(conn, CLIENT.model_copy(update={"lob": "Nothing"}), ALL)
    assert (trend.points, trend.brands, trend.changes) == ([], [], [])
    assert trend.notes == ["No stored answer matches these dates and filters."]


@pytest.mark.parametrize("grain", ["week", "month"])
def test_a_run_with_an_unreadable_start_is_in_no_period(tmp_path: Path, grain: Grain) -> None:
    """Read as year 1, it used to stretch the axis over two thousand years."""
    store = seed(tmp_path / "u.sqlite")
    with sqlite3.connect(store.path) as raw:
        raw.execute("UPDATE runs SET started_at = 'not a date' WHERE run_id = ?", (RUN_NOV,))
    with connect(store.path) as conn:
        trend = build_brand_trend(conn, CLIENT, ALL, grain=grain, points=104)
    assert [p.key for p in trend.points] == (WEEKS[2:] if grain == "week" else ["2026-12"])
    assert "1 run has no readable start time, so it is in no period." in trend.notes
    assert not any("older" in note for note in trend.notes)
