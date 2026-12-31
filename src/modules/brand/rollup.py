"""Brand performance: one set of answers, counted by brand, question and source (ADR 0039).

Rules every table here follows:

* **Share of mentions is a plain share.** An answer names a brand once however
  often it repeats it; a brand's share is its answers over the same count
  summed for every tracked brand, so the shares add to 100%. Naming order is
  shown beside it and never mixed in: a weighted score cannot be checked by
  hand (ADR 0034).
* **Naming order is taken only where the brand is named**, among tracked
  brands, and always travels with the number of answers behind it.
* **Not scored is not zero.** Favourable has no trials for a brand whose
  sentences nobody has read, and the page prints that in words.
* **An engine's own links are not sources.** Google's answers link map searches
  and result pages; left in, they top the source table of a local business.
* **Unreviewed names stay outside.** A discovered brand joins the comparison
  when an analyst accepts it (ADR 0033), and is counted apart until then.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Sequence
from datetime import date
from typing import Final, Literal

from src.modules.brand.answers import AnswerSet, BrandAnswer, read_answers
from src.modules.brand.periods import resolve_period
from src.modules.brand.schemas import (
    BrandEngine,
    BrandPerformance,
    BrandRow,
    BrandScope,
    BrandSentiment,
    BrandTally,
    BrandTopic,
    NamingOrder,
    QuestionEngine,
    QuestionKind,
    QuestionRow,
    SourceOwner,
    SourceRow,
    UnreviewedBrands,
)
from src.modules.prompt_tracking.schemas import ClientProfile
from src.modules.reporting.visibility import (
    DEFAULT_ROW_LIMIT,
    Enrichment,
    VisibilityRun,
    _brand_rows,
    _brands,
    _counted_already,
    _owns,
    _page_kinds,
    _rate,
)
from src.modules.reporting.workbook import NOT_ABOUT
from src.modules.research.brands import SampleKey, brand_key
from src.modules.research.matrix import Bucket, classify
from src.modules.research.schemas import BrandDecision

__all__ = [
    "build_brand_performance",
    "empty_reason",
    "is_platform_link",
    "performance_of",
    "read_scope",
]

_PLATFORM_LINKS: Final = {
    "google.com": frozenset({"search", "searchviewer", "maps", "goto", "url"}),
    "bing.com": frozenset({"search", "maps", "ck"}),
}
_UNREVIEWED_NAMES: Final = 8
_SHORT_NAME_FLOOR: Final = 10
_SHORT_NAME_FACTOR: Final = 1.5
_THIN_SENTIMENT: Final = 0.5


def is_platform_link(key: str) -> bool:
    """True for a page key that is an engine's own search, map or redirect link."""
    host, _, path = key.partition("/")
    first = path.split("?")[0].split("/")[0].lower()
    return first in _PLATFORM_LINKS.get(host.lower().removeprefix("www."), frozenset())


# -- one brand over some answers ----------------------------------------------------


def _order(answers: Iterable[BrandAnswer], brand: str) -> NamingOrder:
    places = [a.order[brand] for a in answers if brand in a.order]
    return NamingOrder(
        mean=round(sum(places) / len(places), 2) if places else None,
        placed=len(places),
        first=places.count(1),
    )


def _sentiment(answers: Iterable[BrandAnswer], brand: str) -> BrandSentiment:
    total: Counter[str] = Counter()
    holding = 0
    for answer in answers:
        found = answer.sentiment.get(brand)
        if not found:
            continue
        total.update(found)
        holding += any(n for polarity, n in found.items() if polarity != NOT_ABOUT)
    scored = total["positive"] + total["neutral"] + total["negative"]
    return BrandSentiment(
        positive=total["positive"],
        neutral=total["neutral"],
        negative=total["negative"],
        not_about=total[NOT_ABOUT],
        answers=holding,
        favourable=_rate(total["positive"], scored),
    )


def _naming(answers: Sequence[BrandAnswer], brand: str) -> int:
    return sum(brand in a.named for a in answers)


def _owner(data: AnswerSet, brand: str) -> Literal["client", "competitor"]:
    return "client" if brand == data.client else "competitor"


def _tallies(data: AnswerSet, answers: Sequence[BrandAnswer]) -> list[BrandTally]:
    """Every tracked brand these answers name, the most widely named first."""
    rows: list[BrandTally] = []
    for brand in data.labels:
        hits = _naming(answers, brand)
        if not hits:
            continue
        mood = _sentiment(answers, brand)
        rows.append(
            BrandTally(
                brand=brand,
                owner=_owner(data, brand),
                answers=hits,
                order=_order(answers, brand).mean,
                positive=mood.positive,
                scored=mood.favourable.total,
            )
        )
    rows.sort(key=lambda r: (-r.answers, r.order or float("inf"), r.brand.casefold()))
    return rows


# -- tables -------------------------------------------------------------------------


def _brand_table(data: AnswerSet, engines: Sequence[str]) -> list[BrandRow]:
    """Every tracked brand, named or not: a rival at zero is a finding."""
    answers = data.answers
    by_engine = {e: [a for a in answers if a.base.engine == e] for e in engines}
    mentions = sum(len(a.named) for a in answers)
    engine_mentions = {e: sum(len(a.named) for a in group) for e, group in by_engine.items()}

    def _share(hits: int, total: int) -> float | None:
        return round(hits / total, 4) if total else None

    rows = []
    for brand in data.labels:
        hits = _naming(answers, brand)
        per_engine = []
        for engine, group in by_engine.items():
            there = _naming(group, brand)
            per_engine.append(
                BrandEngine(
                    engine=engine,
                    named=_rate(there, len(group)),
                    share=_share(there, engine_mentions[engine]),
                    order=_order(group, brand),
                    sentiment=_sentiment(group, brand),
                )
            )
        rows.append(
            BrandRow(
                brand=brand,
                owner=_owner(data, brand),
                named=_rate(hits, len(answers)),
                share=_share(hits, mentions),
                order=_order(answers, brand),
                cited=_rate(sum(brand in a.cited for a in answers), len(answers)),
                sentiment=_sentiment(answers, brand),
                engines=per_engine,
            )
        )
    rows.sort(key=lambda r: (-r.named.hits, r.order.mean or float("inf"), r.brand.casefold()))
    return rows


def _outcome(data: AnswerSet, tallies: Sequence[BrandTally], total: int) -> tuple[Bucket, bool]:
    """The client against the rival named most, by the research matrix's rule."""
    ours = next((t.answers for t in tallies if t.owner == "client"), 0)
    theirs = max((t.answers for t in tallies if t.owner == "competitor"), default=0)
    return classify(ours, theirs, total)


_LOSING_FIRST: Final = {
    Bucket.MISSING: 0,
    Bucket.WEAK: 1,
    Bucket.SHARED: 2,
    Bucket.STRONG: 3,
    Bucket.UNIQUE: 4,
    Bucket.OPEN: 5,
}


def _question_rows(data: AnswerSet) -> list[QuestionRow]:
    """One row per question, the ones a rival is winning first."""
    grouped: dict[str, list[BrandAnswer]] = defaultdict(list)
    for answer in data.answers:
        grouped[answer.question.prompt_id].append(answer)
    rows: list[QuestionRow] = []
    for prompt_id, answers in grouped.items():
        question = answers[0].question
        tallies = _tallies(data, answers)
        outcome, settled = _outcome(data, tallies, len(answers))
        engines = []
        for engine in sorted({a.base.engine for a in answers}):
            group = [a for a in answers if a.base.engine == engine]
            there = _tallies(data, group)
            engines.append(
                QuestionEngine(
                    engine=engine,
                    answers=len(group),
                    outcome=_outcome(data, there, len(group))[0],
                    brands=there,
                )
            )
        rows.append(
            QuestionRow(
                prompt_id=prompt_id,
                prompt=question.text,
                topic=question.topic,
                intent=question.intent,
                names=_kind(question.names),
                answers=len(answers),
                client=_rate(_naming(answers, data.client), len(answers)),
                outcome=outcome,
                settled=settled,
                top_rival=next((t.brand for t in tallies if t.owner == "competitor"), ""),
                brands=tallies,
                engines=engines,
            )
        )
    rows.sort(
        key=lambda r: (
            _LOSING_FIRST[r.outcome],
            -max((t.answers for t in r.brands if t.owner == "competitor"), default=0),
            r.prompt.casefold(),
        )
    )
    return rows


def _kind(value: str) -> QuestionKind:
    return "client" if value == "client" else "rival" if value == "rival" else "none"


def _topic_rows(data: AnswerSet) -> list[BrandTopic]:
    grouped: dict[str, list[BrandAnswer]] = defaultdict(list)
    for answer in data.answers:
        grouped[answer.question.topic].append(answer)
    total = len({a.question.prompt_id for a in data.answers})
    rows = []
    for topic, answers in grouped.items():
        questions = {a.question.prompt_id: a.question for a in answers}
        rows.append(
            BrandTopic(
                topic=topic,
                prompts=len(questions),
                share=round(len(questions) / total, 4),
                answers=len(answers),
                client=_rate(_naming(answers, data.client), len(answers)),
                intents=dict(sorted(Counter(q.intent for q in questions.values()).items())),
            )
        )
    rows.sort(key=lambda r: (-r.prompts, r.topic))
    return rows


def _source_owner(data: AnswerSet, key: str, domain: str) -> tuple[SourceOwner, str]:
    """Whose page this is. The page decides, so a client's own subdomain is the client's."""
    if is_platform_link(key):
        return "platform", ""
    url = f"https://{key}"
    if _owns(url, domain, data.profile.client_domains):
        return "client", data.client
    rival = data.profile.rival_owning(url, domain)
    return ("competitor", rival) if rival else ("other", "")


def _link_kind(key: str) -> str:
    return "/".join(key.split("?")[0].split("/")[:2])


class _Sources:
    """Cited pages by answer, and the two tables read from them."""

    def __init__(self, data: AnswerSet, stored_kinds: dict[str, str]) -> None:
        self.data = data
        kinds = _page_kinds([a.base for a in data.answers], stored_kinds)
        self.kinds, self.titles = kinds.kinds, kinds.titles
        self.owners = {
            key: _source_owner(data, key, domain)
            for key, domain in {page for a in data.answers for page in a.base.pages}
        }
        cited = [(key, a) for a in data.answers for key, _ in a.base.pages]
        self.platform = sum(self.owners[key][0] == "platform" for key, _ in cited)
        self.citations = len(cited) - self.platform

    def rows(
        self, group_by: Callable[[str, str], str], *, platform: bool = False
    ) -> list[tuple[SourceRow, list[int]]]:
        """One bare row per group with the answers citing it, most cited first.

        `platform` picks the engines' own links; otherwise they are left out.
        """
        cited: Counter[str] = Counter()
        members: dict[str, set[str]] = defaultdict(set)
        holders: dict[str, dict[int, None]] = defaultdict(dict)
        domains: dict[str, str] = {}
        for index, answer in enumerate(self.data.answers):
            for key, domain in answer.base.pages:
                if (self.owners[key][0] == "platform") is not platform:
                    continue
                group = group_by(key, domain)
                cited[group] += 1
                members[group].add(key)
                holders[group].setdefault(index)
                domains[group] = domain
        rows = []
        for group, citations in cited.items():
            answers = [self.data.answers[i] for i in holders[group]]
            owners = {self.owners[key] for key in members[group]}
            # A shared host (substack.com) can hold a client's page and others'.
            owner, brand = next(iter(owners)) if len(owners) == 1 else ("other", "")
            row = SourceRow(
                key=group,
                domain=domains[group],
                owner=owner,
                owner_brand=brand,
                pages=len(members[group]),
                citations=citations,
                share=None if platform else round(citations / self.citations, 4),
                answers=len(answers),
                prompts=len({a.question.prompt_id for a in answers}),
                engines=sorted({a.base.engine for a in answers}),
            )
            rows.append((row, list(holders[group])))
        rows.sort(key=lambda r: (-r[0].citations, -r[0].answers, r[0].key))
        return rows

    def table(self, rows: Sequence[tuple[SourceRow, list[int]]], limit: int) -> list[SourceRow]:
        """The first `limit` rows with their brands, which are costly to count for all."""
        for row, holders in rows[:limit]:
            row.brands = _tallies(self.data, [self.data.answers[i] for i in holders])
        return [row for row, _ in rows[:limit]]

    def domains(self) -> list[tuple[SourceRow, list[int]]]:
        """Cited sites."""
        return self.rows(lambda _key, domain: domain)

    def platform_links(self) -> list[SourceRow]:
        """The engines' own search and map links, by kind: `google.com/maps`."""
        rows = self.rows(lambda key, _domain: _link_kind(key), platform=True)
        return self.table(rows, len(rows))

    def pages(self) -> list[tuple[SourceRow, list[int]]]:
        """Cited pages, with title and kind."""
        rows = self.rows(lambda key, _domain: key)
        for row, _ in rows:
            row.title = self.titles.get(row.key, "")
            row.page_type = self.kinds.get(row.key, "")
        return rows


# -- names outside the comparison -----------------------------------------------------


def _unreviewed(
    data: AnswerSet, client: ClientProfile, enrichment: Enrichment
) -> tuple[UnreviewedBrands, frozenset[SampleKey]]:
    """Discovered names nobody has ruled on, and the answers that were read for them."""
    bases = [a.base for a in data.answers]
    found = _brands(bases, enrichment)
    pending = [
        row
        for row in _brand_rows(bases, found, enrichment.decisions, _counted_already(client))
        if row.status == "pending"
    ]
    pending.sort(key=lambda r: (-r.answers.hits, r.name.casefold()))
    return (
        UnreviewedBrands(
            brands=len(pending),
            mentions=sum(r.answers.hits for r in pending),
            answers_read=len(found.read),
            names=[r.name for r in pending[:_UNREVIEWED_NAMES]],
        ),
        found.read,
    )


def _missing_spellings(
    data: AnswerSet, enrichment: Enrichment, read: Collection[SampleKey]
) -> list[tuple[str, int, int]]:
    """Tracked rivals a reader finds far more often than their listed spellings do.

    "Waters Corporation" and "Waters" share a brand key but not a spelling, so
    a project listing only the first counts a quarter of the company's mentions.
    Returns (brand, answers the reader found it in, answers it is counted in).
    """
    seen: dict[str, set[SampleKey]] = defaultdict(set)
    for s in enrichment.sightings:
        key = (s.prompt_id, s.run_id, s.engine.value, s.captured_at.isoformat())
        if key in read:
            seen[s.brand_key].add(key)
    out = []
    for brand in data.labels:
        found = len(seen.get(brand_key(brand), ()))
        counted = sum(brand in a.named and a.base.key in read for a in data.answers)
        if found >= _SHORT_NAME_FLOOR and found >= counted * _SHORT_NAME_FACTOR:
            out.append((brand, found, counted))
    return out


# -- the view --------------------------------------------------------------------------


def _notes(
    scope: BrandScope,
    data: AnswerSet,
    brands: Sequence[BrandRow],
    spellings: Sequence[tuple[str, int, int]],
) -> list[str]:
    """What a reader must know before quoting a figure in this scope."""
    notes: list[str] = []
    if len(data.labels) == 1:
        notes.append(
            "No rival is tracked, so there is nothing to compare: the brand holds every "
            "tracked mention by construction."
        )
    notes.extend(
        f"{brand} is probably undercounted: a reader found it in {found} answers and its "
        f"listed spellings match {counted}. Add its short name to the project before quoting "
        "its figures."
        for brand, found, counted in spellings
    )
    rivals = [r for r in brands if r.owner == "competitor" and r.named.hits]
    named = sum(r.named.hits for r in rivals)
    scored = sum(r.sentiment.answers for r in rivals)
    if named and scored < named * _THIN_SENTIMENT:
        notes.append(
            f"Rival sentiment has been scored for {scored} of the {named} times an answer names "
            "a rival. A rival marked not scored has not been read; it is not disliked."
        )
    if scope.unreadable_answers:
        notes.append(
            f"{scope.unreadable_answers} older answer(s) kept only a cut excerpt. Brands "
            "cannot be compared in them, so they are in no figure here."
        )
    if scope.other_prompts:
        notes.append(
            f"{scope.other_prompts} prompt(s) in this line of business are not tracked by this "
            "project and are left out here. The Visibility tab counts them."
        )
    if scope.empty_answers:
        notes.append(f"{scope.empty_answers} answer(s) came back with no text and stay in totals.")
    if scope.platform_citations:
        notes.append(
            f"{scope.platform_citations} link(s) go to a search engine's own results or maps. "
            "They are kept apart from the sources and are in no share."
        )
    if len(scope.runs) > 1:
        notes.append(f"{len(scope.runs)} runs are pooled: counts over all their answers.")
    return notes


def read_scope(  # noqa: PLR0913 - the scope's filters, each named
    conn: sqlite3.Connection,
    client: ClientProfile,
    prompt_ids: Collection[str],
    decisions: Sequence[BrandDecision],
    *,
    period: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    engines: Collection[str] | None = None,
    topic: str | None = None,
    names: QuestionKind | None = None,
) -> tuple[AnswerSet, BrandScope]:
    """The answers of one period and set of filters, and the scope every view prints.

    The page and its themes both start here, so they count the same answers.

    Raises:
        ValueError: `period` is none of the accepted forms, or the dates are out of order.
    """
    runs, period_name, months, weeks = resolve_period(conn, client.lob, period, date_from, date_to)
    data = read_answers(
        conn,
        client,
        decisions,
        [run_id for run_id, _ in runs],
        frozenset(prompt_ids),
        engines=engines,
        topic=topic,
        names=names,
    )
    scope = BrandScope(
        lob=client.lob,
        brand=client.brand_name,
        period=period_name,
        available_periods=months,
        available_weeks=weeks,
        runs=[VisibilityRun(run_id=run_id, started_at=started) for run_id, started in runs],
        engines=sorted({a.base.engine for a in data.answers}),
        topics=data.topics,
        prompts=len({a.question.prompt_id for a in data.answers}),
        answers=len(data.answers),
        empty_answers=sum(a.base.empty for a in data.answers),
        unreadable_answers=data.unreadable,
        other_prompts=data.other_prompts,
    )
    # Counted here, so every view of a scope states the same number of cited pages.
    cited = [key for a in data.answers for key, _ in a.base.pages]
    scope.platform_citations = sum(is_platform_link(key) for key in cited)
    scope.citations = len(cited) - scope.platform_citations
    return data, scope


def empty_reason(data: AnswerSet) -> str:
    """Why a scope holds no comparable answer, in words."""
    if data.unreadable:
        return (
            f"All {data.unreadable} answers in this scope kept only a cut excerpt, so brands "
            "cannot be compared in them. A new run stores the full text."
        )
    return "No stored answer matches this period and these filters."


def build_brand_performance(  # noqa: PLR0913 - the scope's filters, each named
    conn: sqlite3.Connection,
    client: ClientProfile,
    prompt_ids: Collection[str],
    *,
    period: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    engines: Collection[str] | None = None,
    topic: str | None = None,
    names: QuestionKind | None = None,
    limit: int = DEFAULT_ROW_LIMIT,
    enrichment: Enrichment | None = None,
) -> BrandPerformance:
    """Compare every tracked brand over the project's stored answers.

    Args:
        conn: A connection to the tracker database. Only read.
        client: The project's brand, domains and rivals.
        prompt_ids: The prompts the project tracks.
        period: `latest` (default), `all`, a month `YYYY-MM` or a week `YYYY-Www`.
        date_from: First day to read. Dates win over `period`.
        date_to: Last day to read.
        engines: Platforms to keep; `None` keeps every platform sampled.
        topic: Keep one topic.
        names: Keep questions that name the client, a rival, or neither.
        limit: Rows kept per source table and of the question table. The
            `total_*` fields hold the true lengths.
        enrichment: What the paid passes have stored; nothing here starts one.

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
    return performance_of(data, scope, client, extra, limit=limit)


def performance_of(
    data: AnswerSet,
    scope: BrandScope,
    client: ClientProfile,
    extra: Enrichment,
    *,
    limit: int = DEFAULT_ROW_LIMIT,
    every_question: bool = False,
) -> BrandPerformance:
    """Count a scope that `read_scope` has already read.

    Split from the read so a view built on the page's tables (its priorities)
    counts the same answers without reading them twice. `every_question` keeps
    the whole question table whatever `limit` is.
    """
    if not data.answers:
        return BrandPerformance(scope=scope, notes=[empty_reason(data)])

    sources = _Sources(data, dict(extra.page_types))
    brands = _brand_table(data, scope.engines)
    questions = _question_rows(data)
    domains, pages = sources.domains(), sources.pages()
    unreviewed, read = _unreviewed(data, client, extra)
    cap = max(1, limit)
    return BrandPerformance(
        scope=scope,
        brands=brands,
        unreviewed=unreviewed,
        questions=questions if every_question else questions[:cap],
        topics=_topic_rows(data),
        domains=sources.table(domains, cap),
        pages=sources.table(pages, cap),
        platform_links=sources.platform_links(),
        total_questions=len(questions),
        question_outcomes=dict(Counter(q.outcome.value for q in questions)),
        total_domains=len(domains),
        total_pages=len(pages),
        notes=_notes(scope, data, brands, _missing_spellings(data, extra, read)),
    )
