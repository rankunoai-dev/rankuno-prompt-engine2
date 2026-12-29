"""Sentiment for answers already stored, on an owner's say-so (ADR 0037).

The judge step of ADR 0021 runs inside a crawl. This is the same judge, rubric
and table, run afterwards over answers a project already holds: a project
captured before a judge key was set, or rivals an analyst accepted after the
crawl, whose sentences the crawl never looked for.

It differs from the crawl's step where running late changes what is safe:

- It has a dollar cap, and stops before the call that could pass it. The cap is
  checked against the most the next call can cost, from the text actually
  being sent, not against a flat per-call estimate.
- It writes a row only for a sentence the judge was asked about. A sentence
  held back by the cap is counted and left alone, so the next pass picks it up.
- It never replaces a verdict on file, with a failure or with another verdict.
  The table's key is the sentence of one answer and has no rubric in it, so a
  second verdict would erase the first together with its model, rubric version
  and date. A sentence scored for an answer under any rubric is therefore left
  alone, even after the rubric moves on. Scoring it again under a newer rubric
  needs the rubric in the key, which is not built.
- It is paid for once: a sentence scored under today's rubric for the same
  target in another answer, by any model, is copied and not asked again, and
  each call's rows are stored as they arrive, so an interrupted pass keeps
  what it paid for.

The caller supplies the answers with their mention sentences already found.
`research.mentions.samples_with_mentions` does that from the stored text with
the project's rulings applied, which is how an accepted rival gets sentences.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Final

from src.core.config import Settings
from src.core.errors import IntegrationError, UpstreamClientError
from src.core.logger import get_logger
from src.core.schemas import StrictModel
from src.integrations.pricing import modelled_cost, price_card
from src.integrations.usage import usage_context
from src.modules.prompt_tracking.schemas import AnswerSample, ClientProfile, MentionJudgement
from src.modules.prompt_tracking.sentiment import (
    _OUTPUT_TOKENS_FLOOR,
    _OUTPUT_TOKENS_PER_ITEM,
    _SYSTEM_RUBRIC,
    RUBRIC_VERSION,
    SentenceCandidate,
    SentimentJudge,
    _parse_batch,
    _row,
    _schema,
    _user_payload,
    select_candidates,
)
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB

__all__ = ["BackfillPlan", "BackfillSummary", "backfill_sentiment", "plan_backfill"]

_logger = get_logger("modules.prompt_tracking.sentiment_backfill")

_NO_CAP: Final = 10**9
# Deliberately low: the worst case for the cap must not undercount input tokens.
_CHARS_PER_INPUT_TOKEN: Final = 3
_FAILURES_BEFORE_STOP: Final = 3
_PRICE_VENDOR: Final = "anthropic"
_Key = tuple[str, str, str, str, str, str]


class BackfillPlan(StrictModel):
    """What a pass would do, worked out without calling anybody."""

    sentences: int = 0
    """Mention sentences found in the answers, after the per-answer limits."""
    settled: int = 0
    """Already scored under today's rubric; a pass copies or keeps these for nothing."""
    to_ask: int = 0
    over_cap: int = 0
    """Beyond the sentence cap; they wait for the next pass."""
    calls: int = 0
    worst_usd: float = 0.0
    """The most the calls could cost before the dollar cap is applied."""


class BackfillSummary(StrictModel):
    """What one pass did."""

    sentences: int = 0
    settled: int = 0
    asked: int = 0
    scored: int = 0
    unscored: int = 0
    refused: int = 0
    calls: int = 0
    spent_usd: float = 0.0
    budget_usd: float = 0.0
    held_for_budget: int = 0
    held_for_cap: int = 0
    held_for_outage: int = 0
    skipped_reason: str = ""


def _key(row: MentionJudgement | SentenceCandidate) -> _Key:
    engine = row.engine if isinstance(row.engine, str) else row.engine.value
    return (
        row.prompt_id,
        row.run_id,
        engine,
        row.captured_at.isoformat(),
        row.entity,
        row.sentence_sha1,
    )


class _Work:
    """The sentences of a pass, sorted into what is free and what must be asked."""

    def __init__(
        self,
        db: TimeSeriesDB,
        samples: Sequence[AnswerSample],
        client: ClientProfile,
        *,
        model: str,
        max_sentences: int,
        now: datetime,
    ) -> None:
        candidates, _ = select_candidates(samples, client, cap=_NO_CAP)
        self.sentences = len(candidates)
        stored = db.judgements_for(
            run_ids=sorted({c.run_id for c in candidates}),
            prompt_ids=sorted({c.prompt_id for c in candidates}),
        )
        # A verdict on file for this very sentence of this very answer, under any
        # rubric. Nothing is written over it: not a failure, not a copy, not a new
        # verdict. The key holds no rubric, so a second row would erase the first.
        self.scored: set[_Key] = {_key(r) for r in stored if r.status == "ok"}
        # The same sentence about the same target scored elsewhere, by any model.
        elsewhere = {
            (r.sentence_sha1, r.entity): r
            for r in stored
            if r.status == "ok" and r.rubric_version == RUBRIC_VERSION
        }
        cached = db.cached_judgements(
            [(c.sentence_sha1, c.entity) for c in candidates],
            model=model,
            rubric_version=RUBRIC_VERSION,
        )
        self.copies: list[MentionJudgement] = []
        self.settled = 0
        pending: list[SentenceCandidate] = []
        for c in candidates:
            if _key(c) in self.scored:
                self.settled += 1
                continue
            hit = cached.get((c.sentence_sha1, c.entity)) or elsewhere.get(
                (c.sentence_sha1, c.entity)
            )
            if hit is None:
                pending.append(c)
                continue
            self.settled += 1
            self.copies.append(
                _row(
                    c,
                    status="ok",
                    polarity=hit.polarity,
                    attributes=hit.attributes,
                    confidence=hit.confidence,
                    model=hit.model,
                    now=now,
                )
            )
        cap = max(0, max_sentences)
        self.to_ask = pending[:cap]
        self.over_cap = len(pending) - len(self.to_ask)

    def batches(self, size: int) -> list[tuple[str, list[SentenceCandidate]]]:
        """Calls to make: one platform at a time, so the ledger row can name it."""
        by_engine: dict[str, list[SentenceCandidate]] = {}
        for c in self.to_ask:
            by_engine.setdefault(c.engine, []).append(c)
        return [
            (engine, items[start : start + size])
            for engine, items in by_engine.items()
            for start in range(0, len(items), size)
        ]


def _max_tokens(items: int) -> int:
    return max(_OUTPUT_TOKENS_FLOOR, _OUTPUT_TOKENS_PER_ITEM * items)


def _worst_case_usd(model: str, batch: list[SentenceCandidate], flat: float) -> float:
    """The most one call can cost: every input character priced high, every output token used."""
    card = price_card(_PRICE_VENDOR, model)
    if card is None:
        return flat
    in_price, out_price, _ = card
    tokens_in = (len(_SYSTEM_RUBRIC) + len(_user_payload(batch))) / _CHARS_PER_INPUT_TOKEN
    return max(flat, (tokens_in * in_price + _max_tokens(len(batch)) * out_price) / 1_000_000)


def plan_backfill(
    db: TimeSeriesDB,
    samples: Sequence[AnswerSample],
    client: ClientProfile,
    settings: Settings,
    *,
    model: str,
    max_sentences: int,
) -> BackfillPlan:
    """Count what a pass would ask and the most it could cost. Reads only; calls nobody."""
    work = _Work(
        db, samples, client, model=model, max_sentences=max_sentences, now=datetime.now(UTC)
    )
    flat = settings.cost_anthropic_judge_call_usd
    batches = work.batches(settings.sentiment_batch_size)
    return BackfillPlan(
        sentences=work.sentences,
        settled=work.settled,
        to_ask=len(work.to_ask),
        over_cap=work.over_cap,
        calls=len(batches),
        worst_usd=round(sum(_worst_case_usd(model, batch, flat) for _, batch in batches), 4),
    )


def backfill_sentiment(  # noqa: PLR0913 - the pass's inputs and its limits, each named
    db: TimeSeriesDB,
    judge: SentimentJudge,
    samples: Sequence[AnswerSample],
    client: ClientProfile,
    settings: Settings,
    *,
    budget_usd: float,
    max_sentences: int,
    run_id: str | None = None,
    progress: Callable[[int, int], None] | None = None,
    now: Callable[[], datetime] | None = None,
) -> BackfillSummary:
    """Score the mention sentences of stored answers that nobody has scored; never raises.

    Args:
        db: Where judgements are read and written.
        judge: The judge client.
        samples: Stored answers, each with its mention sentences found.
        client: The project's brand; names the client to the judge.
        settings: Batch size and the per-call estimate.
        budget_usd: Dollar cap for this pass.
        max_sentences: Most sentences sent to the judge in this pass.
        run_id: Tag for the usage ledger.
        progress: Called with (sentences handled, sentences to handle).
        now: Clock override for tests.
    """
    clock = now or (lambda: datetime.now(UTC))
    stamp = clock()
    model = judge.model
    flat = settings.cost_anthropic_judge_call_usd
    work = _Work(db, samples, client, model=model, max_sentences=max_sentences, now=stamp)
    summary = BackfillSummary(
        sentences=work.sentences,
        settled=work.settled,
        budget_usd=budget_usd,
        held_for_cap=work.over_cap,
    )
    # Verdicts already paid for cost nothing to copy onto the answers that repeat them.
    db.record_judgements(work.copies)
    if budget_usd <= 0 or max_sentences <= 0:
        summary.skipped_reason = "budget is zero" if budget_usd <= 0 else "cap is zero"
        summary.held_for_cap = work.over_cap + len(work.to_ask) if max_sentences <= 0 else 0
        summary.held_for_budget = len(work.to_ask) if budget_usd <= 0 < max_sentences else 0
        return summary

    batches = work.batches(settings.sentiment_batch_size)
    total = len(work.to_ask)
    failures = handled = 0
    for index, (engine, batch) in enumerate(batches):
        left = sum(len(b) for _, b in batches[index:])
        if summary.spent_usd + _worst_case_usd(model, batch, flat) > budget_usd:
            summary.held_for_budget = left
            break
        summary.calls += 1
        summary.asked += len(batch)
        try:
            with usage_context(source="research", run_id=run_id, prompt_id=None, engine=engine):
                reply = judge.classify(
                    system=_SYSTEM_RUBRIC,
                    user=_user_payload(batch),
                    schema=_schema(list(range(1, len(batch) + 1))),
                    max_tokens=_max_tokens(len(batch)),
                    operation="judge_sentiment",
                )
        except (IntegrationError, UpstreamClientError) as exc:
            _logger.warning(
                "sentiment_backfill_call_failed",
                extra={"engine": engine, "items": len(batch), "error": str(exc)[:200]},
            )
            summary.unscored += len(batch)
            failures += 1
            if failures >= _FAILURES_BEFORE_STOP:
                summary.skipped_reason = "judge unavailable"
                summary.held_for_outage = left - len(batch)
                break
        else:
            failures = 0
            cost = modelled_cost(
                _PRICE_VENDOR,
                reply.model,
                input_tokens=reply.input_tokens,
                output_tokens=reply.output_tokens,
                cached_tokens=reply.cached_tokens,
            )
            summary.spent_usd = round(summary.spent_usd + (flat if cost is None else cost), 6)
            rows, scored, unscored = _parse_batch(
                reply, batch, model=reply.model or model, now=stamp
            )
            summary.scored += scored
            summary.unscored += unscored
            if reply.stop_reason == "refusal":
                summary.refused += len(batch)
            # Nothing asked here had a verdict on file; the filter keeps it that way
            # if the selection above ever changes.
            db.record_judgements([r for r in rows if _key(r) not in work.scored])
        handled += len(batch)
        if progress is not None:
            progress(handled, total)
    _logger.info("sentiment_backfill_finished", extra=summary.model_dump())
    return summary
