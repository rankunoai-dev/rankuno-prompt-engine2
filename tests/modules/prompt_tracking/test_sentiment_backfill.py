"""Sentiment over stored answers (ADR 0037): capped, never destructive, paid for once."""

from __future__ import annotations

from datetime import timedelta

import pytest

from src.core.config import Settings
from src.core.errors import IntegrationError
from src.integrations.anthropic_judge import StructuredReply
from src.integrations.schemas import Engine
from src.modules.prompt_tracking.sentiment import RUBRIC_VERSION, judge_samples
from src.modules.prompt_tracking.sentiment_backfill import backfill_sentiment, plan_backfill
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from tests.modules.prompt_tracking.test_sentiment import (
    CLIENT,
    MENTIONS,
    NOW,
    FakeJudge,
    _label_all,
    _mention,
    _reply,
    _sample,
    db,  # noqa: F401 - the fixture
)

MODEL = FakeJudge.model  # priced: $1 in, $5 out per million tokens
LATER = NOW + timedelta(days=3)


def outage() -> IntegrationError:
    return IntegrationError("anthropic", "529 overloaded")


@pytest.fixture
def one_at_a_time(settings: Settings) -> Settings:
    return settings.model_copy(update={"sentiment_batch_size": 1})


def run(db: TimeSeriesDB, judge: FakeJudge, samples, settings: Settings, **limits):  # noqa: F811
    limits.setdefault("budget_usd", 1.0)
    limits.setdefault("max_sentences", 100)
    return backfill_sentiment(db, judge, samples, CLIENT, settings, now=lambda: LATER, **limits)


def polarity(db: TimeSeriesDB) -> dict[tuple[str, str], tuple[str, str]]:  # noqa: F811
    return {
        (r.entity, r.sentence): (r.status, r.polarity) for r in db.judgements_for(run_ids=["run1"])
    }


# -- the plan --------------------------------------------------------------------------


def test_the_plan_counts_the_calls_and_prices_the_text_it_would_send(db, settings):  # noqa: F811
    samples = [_sample(MENTIONS), _sample(MENTIONS[4:], engine=Engine.GEMINI)]
    plan = plan_backfill(db, samples, CLIENT, settings, model=MODEL, max_sentences=100)
    assert (plan.sentences, plan.settled, plan.to_ask, plan.over_cap) == (6, 0, 6, 0)
    assert plan.calls == 2  # one platform to a call
    # A call is never priced below the flat estimate, and a long batch is priced by its text.
    assert plan.worst_usd >= 2 * settings.cost_anthropic_judge_call_usd
    assert db.judgements_for(run_ids=["run1"]) == []  # planning writes nothing

    capped = plan_backfill(db, samples, CLIENT, settings, model=MODEL, max_sentences=4)
    assert (capped.to_ask, capped.over_cap) == (4, 2)
    unpriced = plan_backfill(db, samples, CLIENT, settings, model="mystery", max_sentences=100)
    assert unpriced.worst_usd == pytest.approx(2 * settings.cost_anthropic_judge_call_usd)


def test_the_plan_and_the_pass_agree_on_what_is_asked(db, settings):  # noqa: F811
    samples = [_sample(MENTIONS)]
    plan = plan_backfill(db, samples, CLIENT, settings, model=MODEL, max_sentences=100)
    summary = run(db, FakeJudge([_label_all("neutral")]), samples, settings)
    assert (summary.asked, summary.calls) == (plan.to_ask, plan.calls)
    assert summary.spent_usd <= plan.worst_usd


# -- one pass --------------------------------------------------------------------------


def test_a_pass_scores_the_sentences_nobody_has_scored(db, settings):  # noqa: F811
    judge = FakeJudge([_label_all("positive"), _label_all("negative")])
    samples = [_sample(MENTIONS[:2]), _sample(MENTIONS[4:], engine=Engine.GEMINI)]
    summary = run(db, judge, samples, settings, run_id="backfill-1")
    assert (summary.sentences, summary.asked, summary.scored, summary.calls) == (3, 3, 3, 2)
    assert (summary.unscored, summary.held_for_budget, summary.held_for_cap) == (0, 0, 0)
    # 100 tokens in and 40 out per call at $1 and $5 a million.
    assert summary.spent_usd == pytest.approx(2 * (100 * 1e-6 + 40 * 5e-6))
    assert [c["engine"] for c in judge.contexts] == ["PERPLEXITY", "GEMINI"]
    assert {(c["source"], c["run_id"]) for c in judge.contexts} == {("research", "backfill-1")}
    rows = db.judgements_for(run_ids=["run1"])
    assert {r.polarity for r in rows} == {"positive", "negative"}
    assert {r.rubric_version for r in rows} == {RUBRIC_VERSION}
    assert {r.judged_at for r in rows} == {LATER}


def test_a_second_pass_asks_nothing_and_spends_nothing(db, settings):  # noqa: F811
    samples = [_sample(MENTIONS)]
    run(db, FakeJudge([_label_all("neutral")]), samples, settings)
    before = polarity(db)
    judge = FakeJudge([])
    again = run(db, judge, samples, settings)
    assert judge.calls == []
    assert (again.sentences, again.settled, again.asked, again.spent_usd) == (5, 5, 0, 0.0)
    assert polarity(db) == before


def test_what_a_crawl_scored_is_not_paid_for_again_whatever_model_scored_it(db, settings):  # noqa: F811
    samples = [_sample(MENTIONS[:2])]
    judge_samples(
        db, FakeJudge([_label_all("negative")]), samples, CLIENT, settings, now=lambda: NOW
    )

    class OtherModel(FakeJudge):
        model = "anthropic/claude-haiku-4.5"  # the same judge reached another way

    judge = OtherModel([_label_all("positive")])
    extra = _mention("client", "GEP", "Pricing for GEP is on the high side.")
    summary = run(db, judge, [_sample([*MENTIONS[:2], extra])], settings)
    assert (summary.settled, summary.asked) == (2, 1)
    assert len(judge.calls) == 1 and judge.calls[0]["user"].count("### item") == 1
    verdicts = polarity(db)
    assert verdicts[("client", "GEP SMART is praised for supplier risk tools.")][1] == "negative"
    assert verdicts[("client", "Pricing for GEP is on the high side.")][1] == "positive"


def test_a_sentence_scored_in_one_answer_is_copied_onto_another_for_nothing(db, settings):  # noqa: F811
    first = [_sample(MENTIONS[:1])]
    run(db, FakeJudge([_label_all("positive")]), first, settings)
    later = _sample(MENTIONS[:1], run_id="run2", at=NOW + timedelta(days=1))
    judge = FakeJudge([])
    summary = run(db, judge, [later], settings)
    assert judge.calls == []
    assert (summary.settled, summary.asked, summary.spent_usd) == (1, 0, 0.0)
    copied = db.judgements_for(run_ids=["run2"])
    assert [(r.status, r.polarity, r.run_id) for r in copied] == [("ok", "positive", "run2")]


# -- the caps --------------------------------------------------------------------------


def test_the_pass_stops_before_the_call_that_could_pass_the_budget(db, one_at_a_time):  # noqa: F811
    flat = one_at_a_time.cost_anthropic_judge_call_usd

    def costly(user: str) -> StructuredReply:
        """One verdict that bills exactly the flat estimate: 4,000 tokens in, 200 out."""
        reply = _label_all("neutral")(user)
        return reply.model_copy(update={"input_tokens": 4000, "output_tokens": 200})

    judge = FakeJudge([costly] * 5)
    summary = run(db, judge, [_sample(MENTIONS)], one_at_a_time, budget_usd=flat * 2.5)
    assert summary.calls == 2  # noqa: PLR2004 - a third could reach 3 x flat, past the cap
    assert summary.spent_usd == pytest.approx(flat * 2)
    assert summary.spent_usd <= summary.budget_usd
    assert (summary.asked, summary.scored, summary.held_for_budget) == (2, 2, 3)
    # Nothing is written for a sentence that was never sent: the next pass finds it.
    assert len(db.judgements_for(run_ids=["run1"])) == 2  # noqa: PLR2004
    rest = run(db, FakeJudge([_label_all("neutral")] * 5), [_sample(MENTIONS)], one_at_a_time)
    assert (rest.settled, rest.asked) == (2, 3)


def test_a_cheap_call_leaves_room_for_the_next(db, one_at_a_time):  # noqa: F811
    # The cap is on what was spent plus the most the next call can cost, so calls that
    # bill far less than their worst case let the pass go further on the same budget.
    flat = one_at_a_time.cost_anthropic_judge_call_usd
    summary = run(
        db,
        FakeJudge([_label_all("neutral")] * 5),
        [_sample(MENTIONS)],
        one_at_a_time,
        budget_usd=flat * 2.5,
    )
    assert (summary.calls, summary.held_for_budget) == (5, 0)
    assert summary.spent_usd < flat


def test_the_sentence_cap_holds_the_rest_without_writing_a_row(db, settings):  # noqa: F811
    summary = run(
        db, FakeJudge([_label_all("neutral")]), [_sample(MENTIONS)], settings, max_sentences=2
    )
    assert (summary.asked, summary.scored, summary.held_for_cap) == (2, 2, 3)
    assert len(db.judgements_for(run_ids=["run1"])) == 2  # noqa: PLR2004


@pytest.mark.parametrize(
    ("limits", "reason", "held"),
    [
        ({"budget_usd": 0.0}, "budget is zero", ("held_for_budget", 5)),
        ({"max_sentences": 0}, "cap is zero", ("held_for_cap", 5)),
    ],
)
def test_a_zero_budget_or_cap_asks_nobody(db, settings, limits, reason, held):  # noqa: F811
    judge = FakeJudge([])
    summary = run(db, judge, [_sample(MENTIONS)], settings, **limits)
    assert judge.calls == []
    assert summary.skipped_reason == reason
    assert getattr(summary, held[0]) == held[1]
    assert db.judgements_for(run_ids=["run1"]) == []


def test_three_failures_in_a_row_stop_the_pass_and_invent_nothing(db, one_at_a_time):  # noqa: F811
    judge = FakeJudge([_label_all("neutral"), outage(), outage(), outage(), _label_all("neutral")])
    summary = run(db, judge, [_sample(MENTIONS)], one_at_a_time)
    assert len(judge.calls) == 4  # noqa: PLR2004
    assert summary.skipped_reason == "judge unavailable"
    assert (summary.scored, summary.unscored, summary.held_for_outage) == (1, 3, 1)
    assert len(db.judgements_for(run_ids=["run1"])) == 1  # only what was answered


# -- never destructive -----------------------------------------------------------------


def _stored(db: TimeSeriesDB, run_id: str = "run1") -> set[tuple[str, str, str, str]]:  # noqa: F811
    """What makes a verdict history: its polarity, model, rubric and date."""
    return {
        (r.polarity, r.model, r.rubric_version, r.judged_at.isoformat())
        for r in db.judgements_for(run_ids=[run_id])
    }


def test_a_verdict_on_file_is_never_replaced_when_the_rubric_moves_on(db, settings):  # noqa: F811
    samples = [_sample(MENTIONS[:2])]
    judge_samples(
        db, FakeJudge([_label_all("negative")]), samples, CLIENT, settings, now=lambda: NOW
    )
    before = _stored(db)
    assert {rubric for _, _, rubric, _ in before} == {RUBRIC_VERSION}
    # The rubric moves on. The table's key has no rubric in it, so a second verdict
    # would erase the first: the pass must ask nothing and write nothing.
    judge = FakeJudge([_label_all("positive")])
    with pytest.MonkeyPatch.context() as patch:
        for module in ("sentiment", "sentiment_backfill"):
            patch.setattr(f"src.modules.prompt_tracking.{module}.RUBRIC_VERSION", "2099-01-01.1")
        plan = plan_backfill(db, samples, CLIENT, settings, model=MODEL, max_sentences=100)
        summary = run(db, judge, samples, settings)
    assert (plan.settled, plan.to_ask) == (2, 0)
    assert judge.calls == []
    assert (summary.settled, summary.asked, summary.spent_usd) == (2, 0, 0.0)
    assert _stored(db) == before


def test_a_copy_never_lands_on_a_verdict_on_file(db, settings):  # noqa: F811
    old = [_sample(MENTIONS[:1])]
    judge_samples(db, FakeJudge([_label_all("negative")]), old, CLIENT, settings, now=lambda: NOW)
    before = _stored(db)
    later = _sample(MENTIONS[:1], run_id="run2", at=NOW + timedelta(days=1))
    with pytest.MonkeyPatch.context() as patch:
        for module in ("sentiment", "sentiment_backfill"):
            patch.setattr(f"src.modules.prompt_tracking.{module}.RUBRIC_VERSION", "2099-01-01.1")
        # The same sentence is scored afresh in a newer answer, under the newer rubric...
        first = run(db, FakeJudge([_label_all("positive")]), [later], settings)
        # ...and a pass over both answers could copy that verdict onto the older one.
        second = run(db, FakeJudge([]), [*old, later], settings)
    assert (first.asked, first.scored) == (1, 1)
    assert (second.settled, second.asked) == (2, 0)
    assert _stored(db) == before
    assert {polarity for polarity, _, _, _ in _stored(db, "run2")} == {"positive"}


def test_a_failure_never_replaces_a_verdict_on_file(db, settings):  # noqa: F811
    samples = [_sample(MENTIONS[:2])]
    judge_samples(
        db, FakeJudge([_label_all("negative")]), samples, CLIENT, settings, now=lambda: NOW
    )
    # A third sentence is new; the judge refuses the call it is in, then garbles a reply.
    extra = _mention("client", "GEP", "Pricing for GEP is on the high side.")
    wider = [_sample([*MENTIONS[:2], extra])]
    refused = run(db, FakeJudge([_reply([], stop="refusal")]), wider, settings)
    garbled = run(db, FakeJudge([_reply([{"id": 1, "polarity": "glowing"}])]), wider, settings)
    assert (refused.settled, refused.asked, refused.refused) == (2, 1, 1)
    assert (garbled.settled, garbled.asked, garbled.unscored) == (2, 1, 1)
    verdicts = polarity(db)
    assert verdicts[("client", "GEP SMART is praised for supplier risk tools.")] == (
        "ok",
        "negative",
    )
    assert sum(status == "ok" for status, _ in verdicts.values()) == 2  # noqa: PLR2004


def test_a_failure_is_recorded_where_there_is_nothing_to_lose(db, settings):  # noqa: F811
    summary = run(db, FakeJudge([_reply([], stop="refusal")]), [_sample(MENTIONS[:2])], settings)
    assert summary.refused == 2  # noqa: PLR2004
    assert {status for status, _ in polarity(db).values()} == {"refused"}
    # ...and the next pass asks again and replaces the marker with a verdict.
    again = run(db, FakeJudge([_label_all("positive")]), [_sample(MENTIONS[:2])], settings)
    assert (again.settled, again.asked, again.scored) == (0, 2, 2)
    assert set(polarity(db).values()) == {("ok", "positive")}


def test_an_interrupted_pass_keeps_what_it_paid_for(db, one_at_a_time):  # noqa: F811
    class Dies(FakeJudge):
        def classify(self, **kwargs):
            if len(self.calls) == 2:  # noqa: PLR2004
                raise KeyboardInterrupt
            return super().classify(**kwargs)

    with pytest.raises(KeyboardInterrupt):
        run(db, Dies([_label_all("neutral")] * 5), [_sample(MENTIONS)], one_at_a_time)
    assert len(db.judgements_for(run_ids=["run1"])) == 2  # noqa: PLR2004
    rest = run(db, FakeJudge([_label_all("neutral")] * 5), [_sample(MENTIONS)], one_at_a_time)
    assert (rest.settled, rest.asked) == (2, 3)
