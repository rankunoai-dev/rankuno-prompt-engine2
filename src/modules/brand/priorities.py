"""What to work on first, counted from the page's own tables (ADR 0042).

A priority is a gap the tables already show, restated in one line with the
counts behind it. Nothing here calls a model and nothing is stored: the list is
worked out on every read from the brand table, the question table, the sources
and the themes of the same scope.

* **A priority is a count.** Its size is a number of answers (under "How the
  brand is described", of scored sentences) a reader can find in the table it
  came from. Priorities are ranked by that size inside their section, and the
  sections keep a fixed order, so no score mixes two units (ADR 0034).
* **A comparison is a priority only when it is settled.** Two rates whose 95%
  ranges overlap are too close to call (ADR 0020) and make no priority.
* **Every fact is a sentence written here** from a figure the page prints. A
  fact about one platform names that platform and is marked, so advice written
  from it can be checked for passing it off as the overall figure.
* **A fact about how a rival is described is marked** (ADR 0032): a client's
  report leaves those out.

The advice a model writes from these facts is stored (`advice_store`). On read
each stored card is set beside today's facts: a card whose answers have changed,
or whose facts read differently, says so.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Collection, Iterable, Sequence
from datetime import date
from typing import Final

from src.integrations.schemas import Engine
from src.modules.brand.rollup import empty_reason, performance_of, read_scope
from src.modules.brand.schemas import (
    AdviceCard,
    AdviceFact,
    AdviceFactChange,
    AdviceSection,
    BrandAdvice,
    BrandEngine,
    BrandPerformance,
    BrandRow,
    BrandScope,
    BrandTheme,
    BrandThemes,
    Priority,
    QuestionKind,
    QuestionRow,
    ThemePhrase,
    ThemeRow,
    ThemeTally,
)
from src.modules.brand.themes import themes_of
from src.modules.brand.trend import _n
from src.modules.prompt_tracking.schemas import ClientProfile
from src.modules.reporting.facts import ENGINE_LABELS
from src.modules.reporting.visibility import Enrichment, VisibilityRate
from src.modules.research.matrix import Bucket

__all__ = [
    "SECTIONS",
    "SECTION_LABELS",
    "build_brand_advice",
    "find_priorities",
    "platform_label",
    "scope_fact",
    "scope_hash",
]

SECTIONS: Final[tuple[AdviceSection, ...]] = ("performance", "drivers", "perception", "questions")
SECTION_LABELS: Final[dict[AdviceSection, str]] = {
    "performance": "Brand performance",
    "drivers": "What drives it",
    "perception": "How the brand is described",
    "questions": "What people ask",
}

_MIN_GAP: Final = 3
"""A gap smaller than this many answers or sentences is not worth a line."""
_MIN_PLACED: Final = 5
_EXAMPLES: Final = 3
_SOURCE_ROWS: Final = 50
_TEXT_CHARS: Final = 120


def platform_label(engine: str) -> str:
    """A platform as the reports name it."""
    try:
        return ENGINE_LABELS[Engine(engine)]
    except (KeyError, ValueError):
        return engine.replace("_", " ").title()


def _one_line(text: str) -> str:
    clean = " ".join(text.split())
    return clean if len(clean) <= _TEXT_CHARS else clean[: _TEXT_CHARS - 1].rstrip() + "…"


def _join(items: Sequence[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _of(hits: int, total: int, noun: str) -> str:
    """`12 of 96 answers (13%)`: the count first, the whole-number share after it."""
    share = f" ({round(100 * hits / total)}%)" if total else ""
    return f"{hits} of {total} {noun}{share}"


def _apart(low: VisibilityRate, high: VisibilityRate) -> bool:
    """True when the 95% range of `low` sits wholly under that of `high`."""
    return low.high is not None and high.low is not None and low.high < high.low


def _rate(value: VisibilityRate) -> float:
    return value.rate or 0.0


# -- facts ------------------------------------------------------------------------------


def scope_fact(scope: BrandScope) -> AdviceFact:
    """What every figure was counted over. Carries no date, so advice can quote none."""
    platforms = (
        _join([platform_label(e) for e in scope.engines]) if scope.engines else "no platform"
    )
    return AdviceFact(
        fact_id="scope",
        statement=(
            f"{_n(scope.answers, 'answer')} to {_n(scope.prompts, 'question')} on {platforms}."
        ),
        hits=scope.answers,
        total=scope.answers,
    )


def scope_hash(scope: BrandScope, brands: Sequence[str]) -> str:
    """A fingerprint of the answers and brands a scope compares.

    A new run, a platform added or a rival accepted all change it, and advice
    written before the change then says so.
    """
    parts = [
        scope.lob,
        scope.period,
        *sorted(run.run_id for run in scope.runs),
        str(scope.answers),
        *scope.engines,
        "|",
        *brands,
    ]
    return hashlib.sha1("\x1f".join(parts).encode(), usedforsecurity=False).hexdigest()[:16]


def _named(row: BrandRow, engine: BrandEngine | None = None) -> AdviceFact:
    rate = engine.named if engine else row.named
    where = f" on {platform_label(engine.engine)}" if engine else ""
    return AdviceFact(
        fact_id=f"named:{row.brand}" + (f"@{engine.engine}" if engine else ""),
        statement=f"{row.brand} is named in {_of(rate.hits, rate.total, 'answers')}{where}.",
        brand=row.brand,
        platform=engine.engine if engine else "",
        hits=rate.hits,
        total=rate.total,
    )


def _share(row: BrandRow) -> AdviceFact | None:
    if row.share is None:
        return None
    return AdviceFact(
        fact_id=f"share:{row.brand}",
        statement=(
            f"{row.brand} holds {round(100 * row.share)}% of the mentions of tracked brands."
        ),
        brand=row.brand,
        value=row.share,
    )


def _placed(row: BrandRow) -> AdviceFact:
    order = row.order
    return AdviceFact(
        fact_id=f"order:{row.brand}",
        statement=(
            f"{row.brand} is the first tracked brand named in {order.first} of the "
            f"{order.placed} answers that name it; its average place is {order.mean:.2f}."
        ),
        brand=row.brand,
        hits=order.first,
        total=order.placed,
        value=order.mean,
    )


def _linked(row: BrandRow) -> AdviceFact:
    return AdviceFact(
        fact_id=f"linked:{row.brand}",
        statement=(
            f"A page of {row.brand}'s own site is linked in "
            f"{_of(row.cited.hits, row.cited.total, 'answers')}."
        ),
        brand=row.brand,
        hits=row.cited.hits,
        total=row.cited.total,
    )


def _favourable(row: BrandRow, engine: BrandEngine | None = None) -> AdviceFact:
    rate = (engine.sentiment if engine else row.sentiment).favourable
    where = f" on {platform_label(engine.engine)}" if engine else ""
    return AdviceFact(
        fact_id=f"favourable:{row.brand}" + (f"@{engine.engine}" if engine else ""),
        statement=(
            f"{_of(rate.hits, rate.total, 'scored sentences')} about {row.brand}{where} "
            "are favourable."
        ),
        brand=row.brand,
        platform=engine.engine if engine else "",
        hits=rate.hits,
        total=rate.total,
    )


def _theme_fact(row: ThemeRow, tally: ThemeTally) -> AdviceFact:
    scored = tally.positive + tally.neutral + tally.negative
    said = (
        f"{tally.positive} positive, {tally.neutral} neutral and {tally.negative} negative "
        f"scored sentences about {tally.brand}"
        if scored
        else f"no scored sentence about {tally.brand}"
    )
    return AdviceFact(
        fact_id=f"theme:{row.theme_key}:{tally.brand}",
        statement=f'Theme "{row.label}": {said}.',
        brand=tally.brand,
        hits=tally.negative if tally.owner == "client" else tally.positive,
        total=scored,
        rival_sentiment=tally.owner == "competitor",
    )


def _rival_answers(question: QuestionRow) -> int:
    return next((t.answers for t in question.brands if t.brand == question.top_rival), 0)


# -- brand performance ----------------------------------------------------------------------


def _behind_leader(client: BrandRow, rivals: Sequence[BrandRow]) -> Priority | None:
    ahead = [r for r in rivals if _apart(client.named, r.named)]
    if not ahead:
        return None
    leader = max(ahead, key=lambda r: (r.named.hits, r.brand.casefold()))
    facts = [_named(client), _named(leader), _share(client), _share(leader)]
    return Priority(
        key="behind-leader",
        section="performance",
        title=f"{leader.brand} is named in more answers than {client.brand}",
        size=leader.named.hits - client.named.hits,
        unit="answers",
        facts=[f for f in facts if f is not None],
    )


def _named_late(client: BrandRow, rivals: Sequence[BrandRow]) -> Priority | None:
    order = client.order
    late = order.placed - order.first
    if order.placed < _MIN_PLACED or late <= order.first or order.mean is None:
        return None
    facts = [_placed(client)]
    earliest = max(rivals, key=lambda r: (r.order.first, r.brand.casefold()), default=None)
    if earliest is not None and earliest.order.first and earliest.order.mean is not None:
        facts.append(_placed(earliest))
    return Priority(
        key="named-late",
        section="performance",
        title=f"{client.brand} is more often named after another brand than first",
        size=late,
        unit="answers",
        facts=facts,
    )


def _not_linked(client: BrandRow) -> Priority | None:
    gap = client.named.hits - client.cited.hits
    if gap < _MIN_GAP or not _apart(client.cited, client.named):
        return None
    return Priority(
        key="not-linked",
        section="performance",
        title=f"Answers name {client.brand} more often than they link its site",
        size=gap,
        unit="answers",
        facts=[_named(client), _linked(client)],
    )


# -- what drives it ----------------------------------------------------------------------------


def _platform_low(client: BrandRow) -> Priority | None:
    measured = [e for e in client.engines if e.named.total >= 2]  # noqa: PLR2004 - a range needs two
    if len(measured) < 2:  # noqa: PLR2004 - a comparison needs two platforms
        return None
    best = max(measured, key=lambda e: (_rate(e.named), e.named.total))
    low = [e for e in measured if _apart(e.named, best.named)]
    if not low:
        return None
    worst = min(low, key=lambda e: (_rate(e.named), e.engine))
    return Priority(
        key="platform-low",
        section="drivers",
        title=f"{client.brand} is named least on {platform_label(worst.engine)}",
        size=worst.named.total - worst.named.hits,
        unit="answers",
        facts=[_named(client, worst), _named(client, best), _named(client)],
    )


def _question_examples(
    rows: Sequence[QuestionRow], client: str, *, ours: bool
) -> Iterable[AdviceFact]:
    for question in rows[:_EXAMPLES]:
        theirs = _rival_answers(question)
        mine = f"in {question.client.hits}" if ours else "in none"
        yield AdviceFact(
            fact_id=f"question:{question.prompt_id}",
            statement=(
                f'"{_one_line(question.prompt)}": {question.top_rival} is named in {theirs} of '
                f"{_n(question.answers, 'answer')} and {client} {mine}."
            ),
            brand=client,
            hits=question.client.hits,
            total=question.answers,
        )


def _questions_missing(view: BrandPerformance, client: BrandRow) -> Priority | None:
    rows = [q for q in view.questions if q.outcome is Bucket.MISSING]
    if not rows:
        return None
    answers = sum(q.answers for q in rows)
    lead = AdviceFact(
        fact_id="questions:missing",
        statement=(
            f"In {len(rows)} of the {_n(view.total_questions, 'question')} a rival is named "
            f"and {client.brand} is in no answer ({_n(answers, 'answer')})."
        ),
        brand=client.brand,
        hits=len(rows),
        total=view.total_questions,
    )
    return Priority(
        key="questions-missing",
        section="drivers",
        title=f"Questions where a rival is named and {client.brand} is not",
        size=answers,
        unit="answers",
        facts=[lead, *_question_examples(rows, client.brand, ours=False)],
    )


def _questions_weak(view: BrandPerformance, client: BrandRow) -> Priority | None:
    rows = [q for q in view.questions if q.outcome is Bucket.WEAK and q.settled]
    if not rows:
        return None
    answers = sum(q.answers for q in rows)
    named = sum(q.client.hits for q in rows)
    lead = AdviceFact(
        fact_id="questions:weak",
        statement=(
            f"In {len(rows)} of the {_n(view.total_questions, 'question')} a rival is named "
            f"clearly more often: {client.brand} is in {named} of their {_n(answers, 'answer')}."
        ),
        brand=client.brand,
        hits=len(rows),
        total=view.total_questions,
    )
    return Priority(
        key="questions-weak",
        section="drivers",
        title=f"Questions where a rival is named clearly more often than {client.brand}",
        size=answers - named,
        unit="answers",
        facts=[lead, *_question_examples(rows, client.brand, ours=True)],
    )


def _sources_lean_rival(view: BrandPerformance, client: BrandRow) -> Priority | None:
    leaning: list[tuple[int, AdviceFact]] = []
    for source in view.domains:
        if source.owner != "other":
            continue
        ours = next((t.answers for t in source.brands if t.owner == "client"), 0)
        rival = max(
            (t for t in source.brands if t.owner == "competitor"),
            key=lambda t: (t.answers, t.brand.casefold()),
            default=None,
        )
        if rival is None or rival.answers - ours < _MIN_GAP:
            continue
        fact = AdviceFact(
            fact_id=f"source:{source.key}",
            statement=(
                f"{_one_line(source.key)} is cited in {_n(source.answers, 'answer')}: "
                f"{rival.brand} is named in {rival.answers} of them and {client.brand} in {ours}."
            ),
            brand=client.brand,
            hits=ours,
            total=source.answers,
        )
        leaning.append((rival.answers - ours, fact))
    if not leaning:
        return None
    leaning.sort(key=lambda item: (-item[0], item[1].fact_id))
    return Priority(
        key="sources-lean-rival",
        section="drivers",
        title=f"Sites the answers cite name rivals more often than {client.brand}",
        size=leaning[0][0],
        unit="answers",
        facts=[fact for _, fact in leaning[:_EXAMPLES]],
    )


# -- how the brand is described ----------------------------------------------------------------


def _negative(client: BrandRow) -> Priority | None:
    mood = client.sentiment
    if not mood.negative:
        return None
    fact = AdviceFact(
        fact_id=f"sentiment:{client.brand}",
        statement=(
            f"Of the {_n(mood.favourable.total, 'scored sentence')} about {client.brand}: "
            f"{mood.negative} negative, {mood.neutral} neutral, {mood.positive} positive."
        ),
        brand=client.brand,
        hits=mood.negative,
        total=mood.favourable.total,
    )
    return Priority(
        key="negative-sentences",
        section="perception",
        title=f"Some answers describe {client.brand} negatively",
        size=mood.negative,
        unit="sentences",
        facts=[fact],
    )


def _platform_sentiment(client: BrandRow) -> Priority | None:
    measured = [e for e in client.engines if e.sentiment.favourable.total >= 2]  # noqa: PLR2004
    if len(measured) < 2:  # noqa: PLR2004 - a comparison needs two platforms
        return None
    best = max(
        measured, key=lambda e: (_rate(e.sentiment.favourable), e.sentiment.favourable.total)
    )
    low = [e for e in measured if _apart(e.sentiment.favourable, best.sentiment.favourable)]
    if not low:
        return None
    worst = min(low, key=lambda e: (_rate(e.sentiment.favourable), e.engine))
    rate = worst.sentiment.favourable
    return Priority(
        key="platform-sentiment",
        section="perception",
        title=f"{client.brand} is described least favourably on {platform_label(worst.engine)}",
        size=rate.total - rate.hits,
        unit="sentences",
        facts=[_favourable(client, worst), _favourable(client, best), _favourable(client)],
    )


def _theme_gaps(client: BrandRow, themes: BrandThemes | None) -> Iterable[Priority]:
    for row in themes.themes if themes is not None else ():
        if row.status == "dismissed":
            continue
        unreviewed = row.status == "pending"
        if row.client.negative:
            yield Priority(
                key=f"theme-negative:{row.theme_key}",
                section="perception",
                title=f"{row.label}: some answers criticise {client.brand}",
                size=row.client.negative,
                unit="sentences",
                facts=[_theme_fact(row, row.client)],
                unreviewed=unreviewed,
            )
            continue
        praised = sorted(
            (r for r in row.rivals if r.positive),
            key=lambda r: (-r.positive, r.brand.casefold()),
        )
        said = row.client.positive + row.client.neutral
        if said or not praised or praised[0].positive < _MIN_GAP:
            continue
        yield Priority(
            key=f"theme-rival-only:{row.theme_key}",
            section="perception",
            title=f"{row.label}: rivals are praised and {client.brand} is not mentioned",
            size=praised[0].positive,
            unit="sentences",
            facts=[
                _theme_fact(row, row.client),
                *(_theme_fact(row, r) for r in praised[: _EXAMPLES - 1]),
            ],
            unreviewed=unreviewed,
        )


# -- what people ask ----------------------------------------------------------------------------


def _topic_low(view: BrandPerformance, client: BrandRow) -> Priority | None:
    measured = [t for t in view.topics if t.client.total >= 2]  # noqa: PLR2004 - a range needs two
    if len(measured) < 2:  # noqa: PLR2004 - a comparison needs two topics
        return None
    best = max(measured, key=lambda t: (_rate(t.client), t.client.total))
    low = [t for t in measured if _apart(t.client, best.client)]
    if not low:
        return None
    worst = min(low, key=lambda t: (_rate(t.client), t.topic))
    facts = [
        AdviceFact(
            fact_id=f"topic:{topic.topic}",
            statement=(
                f'Topic "{_one_line(topic.topic)}": {client.brand} is named in '
                f"{_of(topic.client.hits, topic.client.total, 'answers')}, over "
                f"{_n(topic.prompts, 'question')}."
            ),
            brand=client.brand,
            hits=topic.client.hits,
            total=topic.client.total,
        )
        for topic in (worst, best)
    ]
    return Priority(
        key="topic-low",
        section="questions",
        title=f'{client.brand} is named least in the topic "{_one_line(worst.topic)}"',
        size=worst.client.total - worst.client.hits,
        unit="answers",
        facts=facts,
    )


def _questions_open(view: BrandPerformance) -> Priority | None:
    rows = [q for q in view.questions if q.outcome is Bucket.OPEN]
    if not rows:
        return None
    answers = sum(q.answers for q in rows)
    lead = AdviceFact(
        fact_id="questions:open",
        statement=(
            f"In {len(rows)} of the {_n(view.total_questions, 'question')} no tracked brand "
            f"is named in any answer ({_n(answers, 'answer')})."
        ),
        hits=len(rows),
        total=view.total_questions,
    )
    examples = [
        AdviceFact(
            fact_id=f"question:{q.prompt_id}",
            statement=(
                f'"{_one_line(q.prompt)}": no tracked brand is named in {_n(q.answers, "answer")}.'
            ),
            hits=0,
            total=q.answers,
        )
        for q in sorted(rows, key=lambda q: (-q.answers, q.prompt.casefold()))[:_EXAMPLES]
    ]
    return Priority(
        key="questions-open",
        section="questions",
        title="Questions where no tracked brand is named",
        size=answers,
        unit="answers",
        facts=[lead, *examples],
    )


# -- the list -----------------------------------------------------------------------------------


def find_priorities(view: BrandPerformance, themes: BrandThemes | None = None) -> list[Priority]:
    """Every gap the tables of one scope show, largest first inside each section.

    `view` must hold its whole question table. Reads nothing and calls nothing.
    """
    client = next((row for row in view.brands if row.owner == "client"), None)
    if client is None or not view.scope.answers:
        return []
    rivals = [row for row in view.brands if row.owner == "competitor"]
    found = [
        _behind_leader(client, rivals),
        _named_late(client, rivals),
        _not_linked(client),
        _platform_low(client),
        _questions_missing(view, client),
        _questions_weak(view, client),
        _sources_lean_rival(view, client),
        _negative(client),
        _platform_sentiment(client),
        *_theme_gaps(client, themes),
        _topic_low(view, client),
        _questions_open(view),
    ]
    # One or two answers, or sentences, are not a gap: the tables still show them.
    listed = [p for p in found if p is not None and p.size >= _MIN_GAP]
    ranked: list[Priority] = []
    for section in SECTIONS:
        rows = sorted(
            (p for p in listed if p.section == section),
            key=lambda p: (-p.size, p.key),
        )
        for place, priority in enumerate(rows, start=1):
            priority.rank = place
        ranked.extend(rows)
    return ranked


def _against_today(
    card: AdviceCard, today: dict[str, str], fingerprint: str, listed: Collection[str]
) -> AdviceCard:
    """A stored card with what has changed since it was written."""
    moved = [
        AdviceFactChange(fact_id=fact.fact_id, was=fact.statement, now=today.get(fact.fact_id, ""))
        for fact in card.facts
        if today.get(fact.fact_id) != fact.statement
    ]
    return card.model_copy(
        update={
            "current": card.scope_hash == fingerprint,
            "moved": moved,
            "closed": card.priority_key not in listed,
        }
    )


def _notes(view: BrandAdvice, stored: int) -> list[str]:
    """What a reader must know before acting on the list."""
    notes: list[str] = []
    if not view.priorities:
        notes.append(
            "No gap is large enough to list in this scope. A difference whose 95% ranges "
            "overlap is too close to call and makes no priority."
        )
    if any(p.unreviewed for p in view.priorities):
        notes.append(
            "A priority marked not reviewed rests on a theme whose name a model wrote and no "
            "analyst has approved."
        )
    if view.filtered:
        notes.append(
            "Advice is written for a whole period, so it is left out while a filter is on. "
            "The priorities follow the filters."
        )
        return notes
    if not stored:
        notes.append(
            "No advice has been written for this period. Writing it is a paid step an owner "
            "starts from the command line, and it prints its price first."
        )
        return notes
    pending = sum(card.status == "pending" for card in view.cards)
    if pending:
        notes.append(
            f"{_n(pending, 'advice card')} {'has' if pending == 1 else 'have'} not been "
            "reviewed. A model wrote the words from the facts listed under each one: approve or "
            "dismiss a card before a client sees it."
        )
    stale = sum(not card.current or bool(card.moved) or card.closed for card in view.cards)
    if stale:
        notes.append(
            f"{_n(stale, 'advice card')} {'was' if stale == 1 else 'were'} written before the "
            "figures last changed. The facts that moved are listed on the card."
        )
    return notes


def build_brand_advice(  # noqa: PLR0913 - the scope's filters, each named
    conn: sqlite3.Connection,
    client: ClientProfile,
    prompt_ids: Collection[str],
    *,
    cards: Sequence[AdviceCard] = (),
    themes: Sequence[BrandTheme] = (),
    phrases: Sequence[ThemePhrase] = (),
    enrichment: Enrichment | None = None,
    period: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    engines: Collection[str] | None = None,
    topic: str | None = None,
    names: QuestionKind | None = None,
) -> BrandAdvice:
    """The priorities of one scope, and the stored advice set beside today's facts.

    Args:
        conn: A connection to the tracker database. Only read.
        client: The project's brand, domains and rivals.
        prompt_ids: The prompts the project tracks.
        cards: The project's stored advice cards.
        themes: The project's stored themes.
        phrases: Where a theme pass filed each phrase.
        enrichment: What the paid passes have stored; nothing here starts one.
        period: `latest` (default), `all`, a month `YYYY-MM` or a week `YYYY-Www`.
        date_from: First day to read. Dates win over `period`.
        date_to: Last day to read.
        engines: Platforms to keep. Advice is left out while this is set.
        topic: Keep one topic. Advice is left out while this is set.
        names: Keep questions naming the client, a rival, or neither. As above.

    Raises:
        ValueError: `period` is none of the accepted forms, or the dates are out of order.
    """
    extra = enrichment or Enrichment()
    data, scope = read_scope(
        conn,
        client,
        prompt_ids,
        extra.decisions,
        period=period,
        date_from=date_from,
        date_to=date_to,
        engines=engines,
        topic=topic,
        names=names,
    )
    filtered = bool(engines) or topic is not None or names is not None
    if not data.answers:
        return BrandAdvice(scope=scope, filtered=filtered, notes=[empty_reason(data)])
    table = performance_of(data, scope, client, extra, limit=_SOURCE_ROWS, every_question=True)
    grouped = themes_of(data, scope, themes=themes, phrases=phrases, quotes=0)
    priorities = find_priorities(table, grouped)
    fingerprint = scope_hash(scope, data.labels)
    view = BrandAdvice(
        scope=scope, filtered=filtered, scope_hash=fingerprint, priorities=priorities
    )
    newest: dict[str, AdviceCard] = {}
    for card in sorted(cards, key=lambda c: (c.created_at, c.advice_id)):
        if card.period == scope.period:
            newest[card.priority_key] = card
    if not filtered:
        today = {fact.fact_id: fact.statement for p in priorities for fact in p.facts}
        today["scope"] = scope_fact(scope).statement
        order = {p.key: place for place, p in enumerate(priorities)}
        view.cards = [
            _against_today(card, today, fingerprint, order)
            for card in sorted(
                newest.values(),
                key=lambda c: (
                    SECTIONS.index(c.section),
                    order.get(c.priority_key, len(order)),
                    c.priority_key,
                ),
            )
        ]
    view.notes = _notes(view, len(newest))
    return view
