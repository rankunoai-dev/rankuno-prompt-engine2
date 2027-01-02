"""Brand performance over time: one point per week or month (ADR 0040).

Every point is counted by the brand table's own code over the answers of the
runs that started in that period, so the newest point and the page above it
cannot disagree. Rules a trend adds:

* **A period nobody ran in is a gap, never a zero.** The line breaks there.
* **A point is only comparable with the last one if the same questions were
  asked of the same platforms.** Where they were not, the point carries what
  changed, and `matched` keeps only the questions asked in every period.
* **Nothing is stored.** A rival accepted today is counted back through every
  period, because the answers are read again.
* **Each period is read on its own**, exactly as the page reads it when that
  period is chosen, so a point and the page for that period are the same count.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Collection
from dataclasses import replace
from datetime import date
from typing import Final

from src.modules.brand.answers import BrandAnswer, read_answers
from src.modules.brand.periods import (
    Grain,
    bucket_bounds,
    bucket_of,
    buckets_between,
    resolve_period,
)
from src.modules.brand.rollup import _brand_table
from src.modules.brand.schemas import (
    BrandTrend,
    QuestionKind,
    TrendBrand,
    TrendCell,
    TrendChange,
    TrendPoint,
    TrendScope,
)
from src.modules.prompt_tracking.schemas import ClientProfile
from src.modules.reporting.visibility import PERIOD_ALL, Enrichment, _rate

__all__ = ["DEFAULT_POINTS", "MAX_POINTS", "build_brand_trend"]

DEFAULT_POINTS: Final = 26
MAX_POINTS: Final = 104


def _same_questions(
    by_bucket: dict[str, list[BrandAnswer]],
) -> tuple[dict[str, list[BrandAnswer]], int, int]:
    """Only the questions answered in every period, how many those are, how many were dropped."""
    asked = [{a.question.prompt_id for a in answers} for answers in by_bucket.values()]
    common = set.intersection(*asked) if asked else set()
    dropped = len(set().union(*asked) - common) if asked else 0
    kept = {
        key: [a for a in answers if a.question.prompt_id in common]
        for key, answers in by_bucket.items()
    }
    return {key: answers for key, answers in kept.items() if answers}, len(common), dropped


def _changes(keys: list[str], by_bucket: dict[str, list[BrandAnswer]]) -> list[TrendChange]:
    """Where a period was asked different questions, or of different platforms, than the last."""
    out: list[TrendChange] = []
    before: tuple[set[str], set[str]] | None = None
    for index, key in enumerate(keys):
        answers = by_bucket.get(key)
        if not answers:
            continue
        now = ({a.question.prompt_id for a in answers}, {a.base.engine for a in answers})
        if before is not None and now != before:
            out.append(
                TrendChange(
                    index=index,
                    prompts_added=len(now[0] - before[0]),
                    prompts_removed=len(before[0] - now[0]),
                    engines_added=sorted(now[1] - before[1]),
                    engines_removed=sorted(before[1] - now[1]),
                )
            )
        before = now
    return out


def _n(count: int, noun: str) -> str:
    """A count with its noun: `1 week`, `2 weeks`."""
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _notes(  # noqa: PLR0913 - each is one fact the page states
    grain: Grain,
    points: list[TrendPoint],
    changes: list[TrendChange],
    matched: tuple[int, int] | None,
    unreadable: int,
    cut: int,
) -> list[str]:
    """What a reader must know before reading a line as a trend."""
    held = sum(1 for p in points if p.answers)
    notes: list[str] = []
    if held == 1:
        notes.append(
            f"Only one {grain} holds a run, so there is no trend yet. The next run gives the "
            "first comparison."
        )
    gaps = len(points) - held
    if gaps:
        notes.append(
            f"{_n(gaps, grain)} between the first and the last "
            + (
                "holds no answer in this scope. It is drawn as a gap, not as zero."
                if gaps == 1
                else "hold no answer in this scope. They are drawn as gaps, not as zero."
            )
        )
    if matched is not None:
        kept, dropped = matched
        notes.append(
            f"Same questions only: {_n(kept, 'question')} {'was' if kept == 1 else 'were'} "
            "asked in every period shown; "
            + (
                f"{_n(dropped, 'other')} {'is' if dropped == 1 else 'are'} left out of every point."
                if dropped
                else "none is left out."
            )
        )
    elif any(c.prompts_added or c.prompts_removed for c in changes):
        notes.append(
            "The questions asked changed between periods, so some movement is the question "
            "set, not the brand. Same questions only compares like with like."
        )
    if any(c.engines_added or c.engines_removed for c in changes):
        notes.append(
            "The platforms sampled changed between periods. Filter to one platform to "
            "compare like with like."
        )
    if unreadable:
        notes.append(
            f"{_n(unreadable, 'older answer')} kept only a cut excerpt. Brands cannot be "
            "compared there, so none of them is in a point."
        )
    if cut:
        notes.append(
            f"The newest {_n(len(points), 'period')} {'is' if len(points) == 1 else 'are'} "
            f"shown; {_n(cut, f'older {grain}')} with a run {'is' if cut == 1 else 'are'} not."
        )
    return notes


def _undated_note(count: int) -> list[str]:
    """Runs that cannot be placed in time are left out, and the page says how many."""
    if not count:
        return []
    verb = (
        "has no readable start time, so it is"
        if count == 1
        else "have no readable start time, so they are"
    )
    return [f"{_n(count, 'run')} {verb} in no period."]


def build_brand_trend(  # noqa: PLR0913 - the scope's filters, each named
    conn: sqlite3.Connection,
    client: ClientProfile,
    prompt_ids: Collection[str],
    *,
    grain: Grain = "week",
    date_from: date | None = None,
    date_to: date | None = None,
    engines: Collection[str] | None = None,
    topic: str | None = None,
    names: QuestionKind | None = None,
    matched: bool = False,
    points: int = DEFAULT_POINTS,
    enrichment: Enrichment | None = None,
) -> BrandTrend:
    """Every tracked brand, period by period, over the project's stored answers.

    Args:
        conn: A connection to the tracker database. Only read.
        client: The project's brand, domains and rivals.
        prompt_ids: The prompts the project tracks.
        grain: One point per `week` or per `month`.
        date_from: First day to read; `None` reads from the first run.
        date_to: Last day to read; `None` reads to the newest run.
        engines: Platforms to keep; `None` keeps every platform sampled.
        topic: Keep one topic.
        names: Keep questions that name the client, a rival, or neither.
        matched: Keep only the questions answered in every period shown.
        points: The most periods to return, newest kept.
        enrichment: What the paid passes have stored; nothing here starts one.

    Raises:
        ValueError: `date_from` is after `date_to`.
    """
    extra = enrichment or Enrichment()
    tracked = frozenset(prompt_ids)
    found, _, _, _ = resolve_period(conn, client.lob, PERIOD_ALL, date_from, date_to)
    # An unreadable stamp is read as year 1. Placed in time, it would open the
    # axis two thousand years early.
    runs = [row for row in found if row[1].year > 1]
    undated = _undated_note(len(found) - len(runs))
    in_period: dict[str, list[str]] = defaultdict(list)
    for run_id, started in runs:
        in_period[bucket_of(started, grain)].append(run_id)
    held = sorted(in_period)
    every = buckets_between(held[0], held[-1], grain) if held else []
    keys = every[-max(1, points) :]
    # One read per period, never one read cut into periods: the reader keeps an
    # answer a platform repeated word for word once per read, so a single read
    # of every run would take repeats out of the later periods.
    reads = {
        key: read_answers(
            conn,
            client,
            extra.decisions,
            in_period[key],
            tracked,
            engines=engines,
            topic=topic,
            names=names,
        )
        for key in keys
        if key in in_period
    }
    by_bucket = {key: read.answers for key, read in reads.items() if read.answers}
    same: tuple[int, int] | None = None
    if matched and by_bucket:
        by_bucket, common, dropped = _same_questions(by_bucket)
        same = (common, dropped)
    unreadable = sum(read.unreadable for read in reads.values())
    scope = TrendScope(
        lob=client.lob,
        brand=client.brand_name,
        grain=grain,
        matched=matched,
        engines=sorted({a.base.engine for read in reads.values() for a in read.answers}),
        topics=sorted({topic for read in reads.values() for topic in read.topics}),
        answers=sum(len(answers) for answers in by_bucket.values()),
        prompts=len({a.question.prompt_id for answers in by_bucket.values() for a in answers}),
        unreadable_answers=unreadable,
    )
    if not by_bucket:
        reason = (
            "No question was asked in every period shown."
            if same is not None
            else f"All {unreadable} answers in these periods kept only a cut excerpt, so brands "
            "cannot be compared in them."
            if unreadable
            else "No stored answer matches these dates and filters."
        )
        return BrandTrend(scope=scope, notes=[reason, *undated])

    # The axis runs from the first period with an answer in scope to the last.
    filled = [key for key in keys if key in by_bucket]
    # Older periods left off the axis, counted only where a run started: an
    # empty week before the first point is nothing a reader is missing.
    cut = sum(1 for key in every[: len(every) - len(keys)] if key in in_period)
    keys = keys[keys.index(filled[0]) : keys.index(filled[-1]) + 1]
    labels = next(iter(reads.values())).labels
    marks: list[TrendPoint] = []
    cells: dict[str, list[TrendCell | None]] = {brand: [] for brand in labels}
    for key in keys:
        first, last = bucket_bounds(key)
        answers = by_bucket.get(key, [])
        marks.append(
            TrendPoint(
                key=key,
                start=first,
                end=last,
                runs=len({a.base.key[1] for a in answers}),
                answers=len(answers),
                prompts=len({a.question.prompt_id for a in answers}),
                engines=sorted({a.base.engine for a in answers}),
            )
        )
        if not answers:
            for brand in labels:
                cells[brand].append(None)
            continue
        for row in _brand_table(replace(reads[key], answers=answers), []):
            cells[row.brand].append(
                TrendCell(
                    named=row.named,
                    share=row.share,
                    order=row.order,
                    cited=row.cited,
                    favourable=row.sentiment.favourable,
                    critical=_rate(row.sentiment.negative, row.sentiment.favourable.total),
                )
            )
    total = {b: sum(c.named.hits for c in found if c) for b, found in cells.items()}
    rivals = sorted(labels[1:], key=lambda b: (-total[b], b.casefold()))
    changes = _changes(keys, by_bucket)
    return BrandTrend(
        scope=scope,
        points=marks,
        brands=[
            TrendBrand(
                brand=brand,
                owner="client" if brand == labels[0] else "competitor",
                named=total[brand],
                points=cells[brand],
            )
            for brand in (labels[0], *rivals)
        ],
        changes=changes,
        notes=[*_notes(grain, marks, changes, same, unreadable, cut), *undated],
    )
