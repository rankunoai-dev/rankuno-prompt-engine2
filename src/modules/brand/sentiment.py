"""The Sentiment tab: how stored answers describe each tracked brand (ADR 0044).

Nothing is judged here. The counts are of sentences an earlier paid pass scored,
read through the brand comparison's own reader, so a figure on this tab equals
the one the comparison would give for the same filters.

* **Two rates, no score.** Positive and negative sentences are each shown over
  every scored sentence, with the count. One number out of a hundred would hide
  that most sentences are neutral, and cannot be checked by hand (ADR 0034).
* **Not scored is not zero.** A brand nobody has read is named in a list, never
  drawn as an empty bar.
* **Cited beside is not caused by.** A site is counted for the answers that cite
  it, and apart from that for the sentences the platform itself linked to it. Only
  the second ties a page to a sentence, and most platforms make few such links.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal, cast, get_args

from src.core.domains import registrable_domain
from src.modules.brand.answers import AnswerSet, BrandAnswer
from src.modules.brand.rollup import _source_owner, empty_reason, read_scope
from src.modules.brand.schemas import (
    BrandSentimentView,
    Polarity,
    QuestionKind,
    SentimentBrand,
    SentimentEngine,
    SentimentPhrase,
    SentimentPlatform,
    SentimentReach,
    SentimentSentence,
    SentimentSource,
    SentimentTally,
    SentimentTopic,
    SourceOwner,
)
from src.modules.brand.themes import _quotable, _readable
from src.modules.prompt_tracking.schemas import ClientProfile
from src.modules.reporting.visibility import _rate, page_key
from src.modules.reporting.workbook import NOT_ABOUT
from src.modules.research.schemas import BrandDecision

__all__ = ["DEFAULT_SENTENCES", "MAX_SENTENCES", "build_brand_sentiment"]

DEFAULT_SENTENCES: Final = 5_000
MAX_SENTENCES: Final = 20_000
_PHRASES: Final = 30
_TILE_PHRASES: Final = 3
_SOURCES: Final = 50
_THIN: Final = 0.5
_ORDER: Final = {"negative": 0, "positive": 1, "neutral": 2}


@dataclass(frozen=True)
class _Said:
    """One scored sentence and the answer it is from."""

    brand: str
    polarity: str
    text: str
    phrases: tuple[str, ...]
    answer: BrandAnswer
    url: str | None


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def _linked(answer: BrandAnswer) -> dict[str, str]:
    """Sentence to the page the platform attached to it. Unreadable means none."""
    try:
        claims = json.loads(answer.claims or "[]")
    except ValueError:
        return {}
    found: dict[str, str] = {}
    for claim in claims if isinstance(claims, list) else []:
        if not isinstance(claim, dict):
            continue
        sentence, url = _plain(str(claim.get("sentence") or "")), str(claim.get("url") or "")
        if sentence and url.lower().startswith(("http://", "https://")):
            found.setdefault(sentence, url)
    return found


def _sentences(data: AnswerSet) -> tuple[list[_Said], int]:
    """Every scored sentence, and how many of the client's were not about it after all."""
    known = frozenset(get_args(Polarity))
    tracked = frozenset(data.labels)
    said: list[_Said] = []
    not_about = 0
    for answer in data.answers:
        if not answer.lines:
            continue
        links = _linked(answer)
        for line in answer.lines:
            # A pass also scores brands a reader found and nobody accepted as a rival.
            if line.brand not in tracked:
                continue
            if line.polarity == NOT_ABOUT:
                not_about += line.brand == data.client
            elif line.polarity in known:
                said.append(
                    _Said(
                        line.brand,
                        line.polarity,
                        line.text,
                        line.phrases,
                        answer,
                        links.get(_plain(line.text)),
                    )
                )
    return said, not_about


def _tally(said: Iterable[_Said]) -> SentimentTally:
    counts: Counter[str] = Counter()
    answers = set()
    for one in said:
        counts[one.polarity] += 1
        answers.add(one.answer.base.key)
    scored = counts.total()
    return SentimentTally(
        positive=counts["positive"],
        neutral=counts["neutral"],
        negative=counts["negative"],
        scored=scored,
        answers=len(answers),
        favourable=_rate(counts["positive"], scored),
        critical=_rate(counts["negative"], scored),
        neutral_share=_rate(counts["neutral"], scored).rate,
    )


def _owner(data: AnswerSet, brand: str) -> Literal["client", "competitor"]:
    return "client" if brand == data.client else "competitor"


def _brands(data: AnswerSet, said: Sequence[_Said]) -> list[SentimentBrand]:
    groups: dict[str, list[_Said]] = defaultdict(list)
    for one in said:
        groups[one.brand].append(one)
    rows = []
    for brand, mine in groups.items():
        by_engine: dict[str, list[_Said]] = defaultdict(list)
        for one in mine:
            by_engine[one.answer.base.engine].append(one)
        rows.append(
            SentimentBrand(
                brand=brand,
                owner=_owner(data, brand),
                tally=_tally(mine),
                engines=[
                    SentimentEngine(engine=engine, tally=_tally(part))
                    for engine, part in sorted(by_engine.items())
                ],
            )
        )
    return sorted(rows, key=lambda r: (r.owner != "client", -r.tally.scored, r.brand.casefold()))


def _topics(mine: Sequence[_Said]) -> list[SentimentTopic]:
    groups: dict[str, list[_Said]] = defaultdict(list)
    for one in mine:
        groups[one.answer.question.topic].append(one)
    rows = [SentimentTopic(topic=topic, tally=_tally(part)) for topic, part in groups.items()]
    return sorted(rows, key=lambda r: (-r.tally.negative, -r.tally.scored, r.topic.casefold()))


def _noise(text: str) -> int:
    """0 for a whole sentence, 1 for a long clause, 2 for a heading or a bare name."""
    standing = _quotable(_readable(text))
    return 2 if standing is None else standing


def _phrases(mine: Sequence[_Said]) -> list[SentimentPhrase]:
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    example: dict[str, str] = {}
    # A heading or a bare link says nothing as an example; a real sentence goes first.
    for one in sorted(mine, key=lambda s: (_ORDER[s.polarity], _noise(s.text))):
        for phrase in {p.casefold() for p in one.phrases}:
            counts[phrase][one.polarity] += 1
            example.setdefault(phrase, _readable(one.text) or one.text)
    rows = [
        SentimentPhrase(
            phrase=phrase,
            positive=n["positive"],
            neutral=n["neutral"],
            negative=n["negative"],
            example=example[phrase],
        )
        for phrase, n in counts.items()
    ]
    return sorted(rows, key=lambda r: (-(r.positive + r.neutral + r.negative), r.phrase.casefold()))


def _shortlist(rows: Sequence[SentimentPhrase], each: int = _PHRASES) -> list[SentimentPhrase]:
    """The most used in criticism, then in praise. One cut for both would lose the rarer."""
    critical = sorted((r for r in rows if r.negative), key=lambda r: -r.negative)[:each]
    praise = sorted((r for r in rows if r.positive), key=lambda r: -r.positive)[:each]
    return critical + [row for row in praise if row not in critical]


def _platforms(
    data: AnswerSet, engines: Sequence[str], mine: Sequence[_Said]
) -> list[SentimentPlatform]:
    rows = []
    for engine in engines:
        part = [s for s in mine if s.answer.base.engine == engine]
        bad = [s for s in part if s.polarity == "negative"]
        worst = _listed(data, sorted(bad, key=lambda s: s.url is None)[:1])
        rows.append(
            SentimentPlatform(
                engine=engine,
                tally=_tally(part),
                phrases=_phrases(part)[:_TILE_PHRASES],
                worst=worst[0] if worst else None,
            )
        )
    return rows


def _sources(data: AnswerSet, mine: Sequence[_Said]) -> list[SentimentSource]:
    """Sites cited in the answers these sentences are from, critical answers first."""
    holders = {one.answer.base.key: one.answer for one in mine}
    critical = {one.answer.base.key for one in mine if one.polarity == "negative"}
    answers: Counter[tuple[str, SourceOwner]] = Counter()
    faulted: Counter[tuple[str, SourceOwner]] = Counter()
    pages: dict[tuple[str, SourceOwner], Counter[str]] = defaultdict(Counter)
    linked: dict[tuple[str, SourceOwner], Counter[str]] = defaultdict(Counter)
    for key, answer in holders.items():
        sites = set()
        for page, domain in answer.base.pages:
            site = (domain, _source_owner(data, page, domain)[0])
            if site[1] == "platform":
                continue
            sites.add(site)
            # Pages of critical answers outrank the rest: those are the ones to open.
            pages[site][page] += 1_000 if key in critical else 1
        answers.update(sites)
        if key in critical:
            faulted.update(sites)
    for one in mine:
        if one.url is not None:
            page, domain = page_key(one.url), registrable_domain(one.url)
            linked[domain, _source_owner(data, page, domain)[0]][one.polarity] += 1
    rows = [
        SentimentSource(
            domain=domain,
            owner=owner,
            url=f"https://{min(pages[domain, owner].items(), key=lambda kv: (-kv[1], kv[0]))[0]}",
            answers=count,
            critical_answers=faulted[domain, owner],
            positive=linked[domain, owner]["positive"],
            neutral=linked[domain, owner]["neutral"],
            negative=linked[domain, owner]["negative"],
        )
        for (domain, owner), count in answers.items()
    ]
    return sorted(rows, key=lambda r: (-r.negative, -r.critical_answers, -r.answers, r.domain))


def _listed(data: AnswerSet, said: Sequence[_Said]) -> list[SentimentSentence]:
    ordered = sorted(
        said,
        key=lambda s: (
            s.brand != data.client,
            _ORDER[s.polarity],
            s.brand.casefold(),
            s.answer.question.text.casefold(),
            s.answer.base.engine,
        ),
    )
    return [
        SentimentSentence(
            brand=s.brand,
            owner=_owner(data, s.brand),
            polarity=cast("Polarity", s.polarity),
            sentence=_readable(s.text) or s.text,
            engine=s.answer.base.engine,
            prompt_id=s.answer.question.prompt_id,
            captured_at=s.answer.base.key[3],
            url=s.url,
        )
        for s in ordered
    ]


def _coverage(data: AnswerSet, said: Sequence[_Said], not_about: int) -> SentimentReach:
    own: set[tuple[str, ...]] = set()
    rival: set[tuple[str, ...]] = set()
    for one in said:
        (own if one.brand == data.client else rival).add(one.answer.base.key)
    naming_own = {a.base.key for a in data.answers if data.client in a.named}
    naming_rival = {a.base.key for a in data.answers if a.named - {data.client}}
    return SentimentReach(
        naming_client=len(naming_own),
        scored_client=len(own & naming_own),
        naming_rival=len(naming_rival),
        scored_rival=len(rival & naming_rival),
        not_about=not_about,
        linked=sum(s.url is not None for s in said if s.brand == data.client),
    )


def _notes(cover: SentimentReach, view_sentences: int, total: int) -> list[str]:
    notes = []
    if cover.scored_client < cover.naming_client:
        notes.append(
            f"Sentences about the brand have been scored in {cover.scored_client} of the "
            f"{cover.naming_client} answers that name it. The figures cover those answers only."
        )
    if cover.naming_rival and cover.scored_rival < cover.naming_rival * _THIN:
        notes.append(
            f"Rival sentences have been scored in {cover.scored_rival} of the "
            f"{cover.naming_rival} answers that name a rival. A rival marked not scored has not "
            "been read; it is not disliked."
        )
    if view_sentences < total:
        notes.append(f"The list holds the first {view_sentences} of {total} sentences.")
    return notes


def build_brand_sentiment(  # noqa: PLR0913 - the scope's filters, each named
    conn: sqlite3.Connection,
    client: ClientProfile,
    prompt_ids: Collection[str],
    *,
    decisions: Sequence[BrandDecision] = (),
    period: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    engines: Collection[str] | None = None,
    topic: str | None = None,
    names: QuestionKind | None = None,
    limit: int = DEFAULT_SENTENCES,
) -> BrandSentimentView:
    """Count the scored sentences of one scope by brand, platform, topic, phrase and source.

    Args:
        conn: A connection to the tracker database. Only read.
        client: The project's brand, domains and rivals.
        prompt_ids: The prompts the project tracks.
        decisions: The analyst's rulings on discovered brands.
        period: `latest` (default), `all`, a month `YYYY-MM` or a week `YYYY-Www`.
        date_from: First day to read. Dates win over `period`.
        date_to: Last day to read.
        engines: Platforms to keep; `None` keeps every platform sampled.
        topic: Keep one topic.
        names: Keep questions that name the client, a rival, or neither.
        limit: Sentences listed. Every count covers all of them.

    Raises:
        ValueError: `period` is none of the accepted forms, or the dates are out of order.
    """
    data, scope = read_scope(
        conn,
        client,
        prompt_ids,
        decisions,
        period=period,
        date_from=date_from,
        date_to=date_to,
        engines=engines,
        topic=topic,
        names=names,
    )
    if not data.answers:
        return BrandSentimentView(scope=scope, notes=[empty_reason(data)])
    said, not_about = _sentences(data)
    mine = [s for s in said if s.brand == data.client]
    listed = _listed(data, said)
    kept = listed[: max(1, limit)]
    brands = _brands(data, said)
    have = {row.brand for row in brands}
    named = {brand for answer in data.answers for brand in answer.named}
    phrases, sources = _phrases(mine), _sources(data, mine)
    cover = _coverage(data, said, not_about)
    texts = {a.question.prompt_id: a.question.text for a in data.answers}
    return BrandSentimentView(
        scope=scope,
        coverage=cover,
        brands=brands,
        not_scored=[brand for brand in data.labels if brand in named and brand not in have],
        platforms=_platforms(data, scope.engines, mine),
        topics=_topics(mine),
        phrases=_shortlist(phrases),
        total_phrases=len(phrases),
        sources=sources[:_SOURCES],
        total_sources=len(sources),
        sentences=kept,
        total_sentences=len(listed),
        prompts={pid: texts[pid] for pid in sorted({s.prompt_id for s in kept})},
        notes=_notes(cover, len(kept), len(listed)),
    )
