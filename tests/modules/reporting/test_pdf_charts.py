"""The report's charts: what the fact sheet gives them, and what they refuse to draw."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import pytest
from pypdf import PdfReader
from reportlab.graphics.shapes import Polygon, PolyLine, String
from reportlab.lib import colors

from src.integrations.schemas import Engine
from src.modules.control_plane.schemas import (
    ConsolidatedPosition,
    Consolidation,
    EngineHealth,
    PositionsView,
)
from src.modules.reporting import pdf_charts as charts
from src.modules.reporting.facts import ENGINE_ORDER, build_fact_sheet
from src.modules.reporting.narrative import allowed_numbers, model_payload, template_narrative
from src.modules.reporting.pdf import render
from src.modules.reporting.schemas import (
    MAX_TREND_WINDOWS,
    OverlapCombo,
    OverlapFact,
    PairState,
    PairStatesFact,
    SentimentFact,
    TrendWindow,
)
from tests.modules.reporting.conftest import NOW, position

WIDTH = 480.0
AIO, CHATGPT, PERPLEXITY, GEMINI = (
    Engine.GOOGLE_AI_OVERVIEW,
    Engine.CHATGPT_SEARCH,
    Engine.PERPLEXITY,
    Engine.GEMINI,
)


def _window(index: int, rows: list[ConsolidatedPosition]) -> PositionsView:
    """A whole earlier consolidation, `index` weeks before the fixture's window."""
    at = NOW - timedelta(weeks=index)
    return PositionsView(
        consolidation=Consolidation(
            id=f"cons-w{index:02d}",
            project_id="proj0001",
            consolidated_at=at,
            window_runs=3,
            prompts=len({r.prompt_id for r in rows}),
            trigger="auto",
        ),
        positions=rows,
    )


def _verdict(
    prompt: str,
    engine: Engine,
    *,
    cited: bool = False,
    mentioned: bool = False,
    rivals: dict[str, int] | None = None,
    failed: int = 0,
) -> ConsolidatedPosition:
    """One pair with its majority verdicts set outright."""
    row = position(prompt, engine, samples=4, cited=4 if cited else 0, failed=failed)
    return row.model_copy(
        update={"cited": cited, "mentioned": mentioned, "competitor_citations": rivals or {}}
    )


def _strings(drawing) -> list[str]:
    return [shape.text for shape in drawing.contents if isinstance(shape, String)]


def _text(data: bytes) -> str:
    return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)


def _sheet(project, insights, positions, **kwargs):
    return build_fact_sheet(project, insights, positions, brand=project.brand, **kwargs)


# --------------------------------------------------------------- the fact sheet


def test_platforms_come_in_one_fixed_order_with_both_stored_bands(project, insights, positions):
    """The mention rate carries its band like the cited rate; nothing is recomputed."""
    insights.health = [
        EngineHealth(
            engine=GEMINI,
            verdict="invisible",
            cited_rate=0.0,
            mention_rate=0.08,
            mention_rate_low=0.03,
            mention_rate_high=0.18,
            samples=60,
            crawls=3,
            volatility=0.0,
            prompts=2,
        ),
        insights.health[0],
    ]
    sheet = _sheet(project, insights, positions)
    assert [e.engine for e in sheet.engines] == [CHATGPT, GEMINI]
    gemini = sheet.engines[1]
    assert (gemini.mention_rate_low, gemini.mention_rate_high) == (0.03, 0.18)
    # a band the read model does not carry stays absent rather than being worked out here
    assert sheet.engines[0].mention_rate_low is None
    assert [e for e in ENGINE_ORDER if e in {CHATGPT, GEMINI}] == [CHATGPT, GEMINI]


def test_overlap_counts_each_prompt_in_exactly_one_combination(project, insights, positions):
    """Verdicts, not rates; a pair nobody answered gives no verdict at all."""
    positions.positions = [
        _verdict("p1", AIO, cited=True),
        _verdict("p1", CHATGPT, cited=True),
        _verdict("p1", GEMINI),
        _verdict("p2", CHATGPT, cited=True),
        _verdict("p2", AIO),
        _verdict("p3", GEMINI),
        _verdict("p4", AIO, cited=True, failed=4),  # never answered
    ]
    overlap = _sheet(project, insights, positions).citation_overlap
    assert overlap is not None
    assert overlap.engines == [AIO, CHATGPT, GEMINI]
    assert overlap.prompts == 3 and overlap.none == 1
    assert [(c.engines, c.prompts) for c in overlap.combos] == [
        ([CHATGPT], 1),
        ([AIO, CHATGPT], 1),
    ]
    assert overlap.per_engine == {AIO: 1, CHATGPT: 2, GEMINI: 0}
    assert sum(c.prompts for c in overlap.combos) + overlap.none == overlap.prompts


def test_one_platform_has_nothing_to_overlap(project, insights, positions):
    positions.positions = [p for p in positions.positions if p.engine is CHATGPT]
    assert _sheet(project, insights, positions).citation_overlap is None


def test_every_answered_pair_is_in_exactly_one_state(project, insights, positions):
    """Cited beats named beats a rival's link; the four add up to the pairs."""
    positions.positions = [
        _verdict("p1", CHATGPT, cited=True, mentioned=True, rivals={"sap.com": 2}),
        _verdict("p2", CHATGPT, mentioned=True, rivals={"sap.com": 1}),
        _verdict("p3", CHATGPT, rivals={"coupa.com": 1}),
        _verdict("p4", CHATGPT),
        _verdict("p5", CHATGPT),
        _verdict("p6", CHATGPT, cited=True, failed=4),  # never answered: in no state
    ]
    states = _sheet(project, insights, positions).pair_states
    assert states is not None and states.total == 5
    assert [(s.key, s.pairs) for s in states.states] == [
        ("cited", 1),
        ("named", 1),
        ("rival", 1),
        ("absent", 2),
    ]
    assert sum(s.pairs for s in states.states) == states.total
    assert sum(s.share for s in states.states) == pytest.approx(1.0)
    assert states.states[3].share == pytest.approx(0.4)


def test_the_trend_pools_each_window_and_stops_at_the_one_reported(project, insights, positions):
    """Oldest first, counts before rates, a silent platform is a gap, the future is left out."""
    earlier = [
        _window(
            2,
            [
                position("p1", CHATGPT, samples=10, cited=9),
                position("p2", CHATGPT, samples=2, cited=0),
                position("p1", GEMINI, samples=4, cited=0, failed=4),
            ],
        ),
        _window(1, [position("p1", CHATGPT, samples=8, cited=2)]),
        _window(-1, [position("p1", CHATGPT, samples=8, cited=8)]),  # consolidated later
    ]
    trend = _sheet(project, insights, positions, earlier_windows=earlier).trend
    assert [w.consolidation_id for w in trend] == ["cons-w02", "cons-w01", "cons0002"]
    # 9 of 12 answers, not the mean of 90% and 0%
    assert trend[0].cited_rate == {CHATGPT: pytest.approx(0.75)}
    assert trend[0].answers == 12
    assert GEMINI not in trend[0].cited_rate  # no answer: a gap, never a zero
    assert trend[2].cited_rate == {CHATGPT: pytest.approx(0.5), GEMINI: 0.0}
    assert trend[2].answers == 120


def test_the_trend_keeps_the_newest_windows_only(project, insights, positions):
    earlier = [_window(i, [position("p1", CHATGPT, samples=4, cited=1)]) for i in range(1, 20)]
    trend = _sheet(project, insights, positions, earlier_windows=earlier).trend
    assert len(trend) == MAX_TREND_WINDOWS
    assert trend[-1].consolidation_id == "cons0002"
    assert trend[0].consolidation_id == f"cons-w{MAX_TREND_WINDOWS - 1:02d}"


def test_without_a_consolidation_there_is_no_trend_and_no_state(project, insights):
    sheet = _sheet(project, insights, PositionsView())
    assert sheet.trend == [] and sheet.pair_states is None and sheet.citation_overlap is None


def test_named_rivals_and_the_sentiment_counts_reach_the_sheet(project, insights, positions):
    sheet = _sheet(project, insights, positions)
    roles = {c.domain: (c.is_client, c.is_rival) for c in sheet.competitors}
    assert roles == {
        "sap.com": (False, True),
        "coupa.com": (False, True),
        "gep.com": (True, False),
    }
    tone = sheet.sentiment[0]
    assert (tone.positive, tone.neutral, tone.negative) == (20, 17, 7)
    # the stored share is the negative count over the three together
    assert tone.negative / (tone.positive + tone.neutral + tone.negative) == pytest.approx(
        tone.negative_share, abs=0.005
    )


def test_the_narrative_can_neither_see_nor_quote_a_chart_only_figure(
    project, insights, positions, previous_positions
):
    """The whitelist is built from what the model is shown, and the charts are not shown."""
    plain = _sheet(project, insights, positions, previous_positions=previous_positions)
    assert "91" not in allowed_numbers(plain)  # nothing else in this window is 91
    earlier = [_window(i, [position("p1", CHATGPT, samples=100, cited=91)]) for i in (1, 2)]
    charted = _sheet(
        project,
        insights,
        positions,
        previous_positions=previous_positions,
        earlier_windows=earlier,
    )
    assert len(charted.trend) == 3 and charted.trend[0].cited_rate[CHATGPT] == 0.91
    assert model_payload(charted) == model_payload(plain)
    assert allowed_numbers(charted) == allowed_numbers(plain)
    assert "91" not in allowed_numbers(charted)


# ------------------------------------------------------------------ the drawings


def test_a_platform_nobody_measured_is_left_out_not_drawn_at_zero(project, insights, positions):
    sheet = _sheet(project, insights, positions)
    silent = sheet.engines[1].model_copy(update={"samples": 0, "mention_rate": 0.0})
    drawing = charts.rates_chart([sheet.engines[0], silent], WIDTH)
    assert drawing is not None
    texts = _strings(drawing)
    assert "ChatGPT Search" in texts and "Gemini" not in texts
    assert "50%" in texts and "73%" in texts  # whole-number percents, cited then named
    assert charts.rates_chart([silent], WIDTH) is None


def test_two_or_three_platforms_draw_circles_and_four_draw_rows():
    def overlap(engines: list[Engine]) -> OverlapFact:
        return OverlapFact(
            engines=engines,
            prompts=10,
            none=3,
            per_engine=dict.fromkeys(engines, 4),
            combos=[
                OverlapCombo(engines=engines[:1], prompts=3),
                OverlapCombo(engines=engines[:2], prompts=4),
            ],
        )

    two = charts.overlap_chart(overlap([AIO, CHATGPT]), 230)
    assert two is not None
    # all three regions print a count, the empty one included
    assert sorted(t for t in _strings(two) if t.isdigit()) == ["0", "3", "4", "4", "4"]
    three = charts.overlap_chart(overlap([AIO, CHATGPT, GEMINI]), 230)
    assert three is not None
    assert len([t for t in _strings(three) if t.isdigit()]) == 7 + 3
    four = charts.overlap_chart(overlap([AIO, CHATGPT, PERPLEXITY, GEMINI]), 230)
    assert four is not None
    assert {"Google AIO", "ChatGPT", "Perplexity", "Gemini"} <= set(_strings(four))
    assert charts.overlap_chart(None, 230) is None
    assert charts.overlap_chart(overlap([AIO]), 230) is None


def test_the_donut_draws_only_states_that_hold_pairs():
    def states(counts: list[int]) -> PairStatesFact:
        total = sum(counts)
        keys = ["cited", "named", "rival", "absent"]
        return PairStatesFact(
            total=total,
            states=[
                PairState(key=k, label=k.title(), pairs=n, share=n / total if total else 0.0)
                for k, n in zip(keys, counts, strict=True)
            ],
        )

    primary = colors.HexColor("#1f3a5f")
    split = charts.pair_states_chart(states([5, 3, 0, 2]), 230, primary)
    assert split is not None
    assert len([s for s in split.contents if isinstance(s, Polygon)]) == 3
    assert {"50%", "30%", "0%", "20%", "10"} <= set(_strings(split))
    whole = charts.pair_states_chart(states([4, 0, 0, 0]), 230, primary)
    assert whole is not None
    assert not [s for s in whole.contents if isinstance(s, Polygon)]  # one ring, no seam
    assert charts.pair_states_chart(states([0, 0, 0, 0]), 230, primary) is None
    assert charts.pair_states_chart(None, 230, primary) is None


def test_sentiment_bars_need_counts_and_print_the_stored_share():
    def tone(engine: Engine, counts: tuple[int, int, int], share: float) -> SentimentFact:
        positive, neutral, negative = counts
        return SentimentFact(
            engine=engine,
            entity="client",
            judged=sum(counts),
            negative_share=share,
            positive=positive,
            neutral=neutral,
            negative=negative,
        )

    drawing = charts.sentiment_chart([tone(CHATGPT, (20, 17, 7), 0.16)], WIDTH)
    assert drawing is not None
    assert {"16%", "negative", "ChatGPT", "Negative", "Neutral", "Positive"} <= set(
        _strings(drawing)
    )
    # a sheet written before the counts existed has a share and nothing to place
    assert charts.sentiment_chart([tone(CHATGPT, (0, 0, 0), 0.16)], WIDTH) is None
    assert charts.sentiment_chart([], WIDTH) is None


def test_a_trend_needs_three_windows_and_breaks_where_a_platform_was_silent():
    def window(index: int, rates: dict[Engine, float]) -> TrendWindow:
        return TrendWindow(
            consolidation_id=f"c{index}",
            consolidated_at=datetime(2026, 9, 1 + index, tzinfo=UTC),
            answers=40,
            cited_rate=rates,
        )

    two = [window(0, {CHATGPT: 0.2}), window(1, {CHATGPT: 0.3})]
    assert charts.trend_chart(two, WIDTH) is None
    full = [
        window(0, {CHATGPT: 0.2, GEMINI: 0.1}),
        window(1, {CHATGPT: 0.3, GEMINI: 0.1}),
        window(2, {CHATGPT: 0.4}),
        window(3, {CHATGPT: 0.4, GEMINI: 0.2}),
        window(4, {CHATGPT: 0.45, GEMINI: 0.2}),
    ]
    drawing = charts.trend_chart(full, WIDTH)
    assert drawing is not None
    lines = [s for s in drawing.contents if isinstance(s, PolyLine)]
    # ChatGPT is one unbroken line; Gemini is two, either side of the window it missed
    assert len(lines) == 3
    assert {"ChatGPT", "Gemini", "1 Sep", "5 Sep", "0%", "50%"} <= set(_strings(drawing))
    assert "100%" not in _strings(drawing)  # the axis stops at the next quarter above the data
    assert charts.trend_chart([window(i, {}) for i in range(3)], WIDTH) is None


def test_ranked_sources_are_coloured_by_owner_and_keep_their_percentages(
    project, insights, positions
):
    sheet = _sheet(project, insights, positions)
    drawing = charts.sources_chart(sheet.competitors, WIDTH, colors.HexColor("#1f3a5f"))
    assert drawing is not None
    texts = _strings(drawing)
    assert {"The brand's own site", "A named rival", "gep.com", "sap.com"} <= set(texts)
    assert "Another source" not in texts  # no such domain in this window, so no such key
    assert charts.sources_chart([], WIDTH, colors.HexColor("#1f3a5f")) is None


def test_a_pale_brand_colour_does_not_make_the_clients_bar_vanish(project, insights, positions):
    sheet = _sheet(project, insights, positions)
    pale = charts.sources_chart(sheet.competitors, WIDTH, colors.HexColor("#f5e663"))
    dark = charts.sources_chart(sheet.competitors, WIDTH, colors.HexColor("#1f3a5f"))
    assert pale is not None and dark is not None

    def fills(drawing) -> set[str]:
        return {
            shape.fillColor.hexval()
            for shape in drawing.contents
            if getattr(shape, "fillColor", None) is not None and not isinstance(shape, String)
        }

    assert "0xf5e663" not in fills(pale)
    assert "0x1f3a5f" in fills(dark)


# --------------------------------------------------------------- the whole page


def test_the_report_draws_each_chart_it_has_the_data_for(
    project, insights, positions, previous_positions
):
    earlier = [_window(i, [position("p1", CHATGPT, samples=30, cited=20 + i)]) for i in (1, 2, 3)]
    facts = _sheet(
        project,
        insights,
        positions,
        previous_positions=previous_positions,
        earlier_windows=earlier,
    )
    text = _text(render(facts, template_narrative(facts), project.brand, title="t")[0])
    for expected in (
        "Cited with a link",
        "Named in the answer",
        "95% range",
        "Which platforms cite you",
        "Circle sizes are not to scale",
        "Where each prompt stands",
        "4 prompt and platform pair(s) with an answer",
        "Who the answers cite",
        "do not add up to 100%",
        "Cited rate, window by window",
        "One point per consolidation, 4 in all",
        "The split behind those shares",
    ):
        assert expected in text, expected
    # the sections a reader already knows are still there, under the same titles
    for title in ("Platform by platform", "What changed", "How the engines describe you"):
        assert title in text


def test_a_chart_without_its_data_leaves_no_heading_behind(project, insights, positions):
    """Two windows are not a trend, one platform has no overlap, unscored tone has no split."""
    insights.health = insights.health[:1]
    insights.changes = []
    positions.positions = [p for p in positions.positions if p.engine is CHATGPT]
    facts = _sheet(project, insights, positions, include_sentiment=False)
    data, pages = render(facts, template_narrative(facts), project.brand, title="t")
    text = _text(data)
    assert pages >= 2
    for absent in (
        "Which platforms cite you",
        "Cited rate, window by window",
        "What changed",
        "The split behind those shares",
        "How the engines describe you",
    ):
        assert absent not in text, absent
    assert "Where each prompt stands" in text
    assert "Platform by platform" in text


def test_a_window_with_no_positions_still_renders(project, insights):
    """Before the first consolidation every chart steps aside and the report still builds."""
    for health in insights.health:
        health.samples = 0
    facts = _sheet(project, insights, PositionsView(), include_sentiment=False)
    data, _pages = render(facts, template_narrative(facts), project.brand, title="t")
    text = _text(data)
    assert "Platform by platform" in text
    for absent in ("95% range", "Which platforms cite you", "Where each prompt stands"):
        assert absent not in text, absent


def test_four_platforms_get_combination_rows_and_no_claim_about_circles(
    project, insights, positions
):
    positions.positions = [
        _verdict("p1", AIO, cited=True),
        _verdict("p1", CHATGPT, cited=True),
        _verdict("p1", PERPLEXITY),
        _verdict("p1", GEMINI),
        _verdict("p2", PERPLEXITY, cited=True),
        _verdict("p2", GEMINI, cited=True),
    ]
    facts = _sheet(project, insights, positions)
    text = _text(render(facts, template_narrative(facts), project.brand, title="t")[0])
    assert "Which platforms cite you" in text
    assert "2 prompt(s), 0 of them cited on no platform" in text
    assert "Circle sizes" not in text
