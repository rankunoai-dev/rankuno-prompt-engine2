"""Where the client stands against its rivals, per prompt, topic and source (ADR 0033).

One rule sorts everything. For a set of stored answers, count the answers
that name the client and the answers that name the rival named most:

    open     nobody is named
    missing  a rival is named, the client is not
    unique   the client is named, no rival is
    weak     both are named, the client in fewer answers
    strong   both are named, the client in more
    shared   both are named, in the same number

That is the market's rule. The addition is `settled`: true only when the 95%
Wilson intervals of the two rates do not overlap. Two answers cannot settle
anything, so a prompt on one platform is almost always provisional; a topic
pooling sixty answers usually is not. A gap opened by one stray mention is
shown as what it is.

Rivals are the project's configured competitors plus the discovered brands an
analyst accepted. A brand counts by the exact word-bounded matcher tracking
uses, over the stored answer text; the model that proposed a brand has no say
in how often it appears.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from pydantic import Field

from src.core.domains import normalize_domain, registrable_domain
from src.core.schemas import StrictModel
from src.core.stats import wilson_interval
from src.integrations.schemas import Engine
from src.modules.prompt_tracking.mentions import CLIENT, term_regex
from src.modules.prompt_tracking.schemas import AnswerSample, ClientProfile
from src.modules.research.brands import brand_key, clean_text
from src.modules.research.schemas import (
    BrandCandidate,
    BrandDecision,
    BrandKind,
    BrandSighting,
    DecisionStatus,
)
from src.modules.research.volume import ai_adjusted_volume, is_search_query

__all__ = [
    "ALL_ENGINES",
    "AnswerFacts",
    "Bucket",
    "Entity",
    "MatrixRow",
    "PromptInfo",
    "SourceRow",
    "answer_facts",
    "candidates",
    "classify",
    "entities_for",
    "prompt_rows",
    "reader_recall",
    "source_rows",
    "topic_rows",
]

ALL_ENGINES = "ALL"
_MAX_SPELLINGS = 8
_MIN_SITE_NAME = 5
_SQUASH = re.compile(r"[^a-z0-9]")


class Bucket(StrEnum):
    """Where the client stands against the rival named most."""

    OPEN = "open"
    MISSING = "missing"
    WEAK = "weak"
    SHARED = "shared"
    STRONG = "strong"
    UNIQUE = "unique"


@dataclass(frozen=True)
class Entity:
    """A name the matcher counts: the client, a configured competitor or an accepted brand."""

    key: str
    label: str
    terms: tuple[str, ...]
    origin: str  # client | configured | accepted


@dataclass(frozen=True)
class PromptInfo:
    """What the tracker holds about one prompt."""

    prompt_text: str
    subtopic: str = ""
    core_keyword: str = ""
    search_volume: int = 0
    volume_keyword: str = ""
    """The keyword `search_volume` belongs to, when several prompts may share one."""


@dataclass(frozen=True)
class AnswerFacts:
    """One stored answer reduced to who it names and what it cites."""

    prompt_id: str
    engine: str
    named: frozenset[str]
    domains: tuple[str, ...]
    urls: tuple[str, ...]
    brands: int | None = None


class MatrixRow(StrictModel):
    """The client against its rivals over one set of answers."""

    level: str = Field(pattern="^(prompt|prompt_engine|topic)$")
    key: str
    label: str
    engine: str = ALL_ENGINES
    subtopic: str = ""
    prompts: int = Field(default=1, ge=0)
    answers: int = Field(ge=0)
    client: int = Field(ge=0)
    client_low: float = 0.0
    client_high: float = 0.0
    top_rival: str = ""
    top_rival_answers: int = 0
    rivals: dict[str, int] = Field(default_factory=dict)
    brands_per_answer: float | None = Field(
        default=None, description="Mean distinct brands named, where the answers were read."
    )
    sources: int = Field(default=0, ge=0, description="Distinct cited domains.")
    bucket: Bucket
    settled: bool
    search_volume: int = 0
    ai_volume: int | None = None


class SourceRow(StrictModel):
    """One cited domain: who is named in the answers that cite it."""

    domain: str
    owner: str = Field(default="", description="'client', a competitor label, or empty.")
    answers: int = Field(ge=0, description="Answers citing the domain.")
    prompts: int = Field(ge=0)
    urls: int = Field(ge=0)
    client: int = Field(ge=0)
    top_rival: str = ""
    top_rival_answers: int = 0
    rivals: dict[str, int] = Field(default_factory=dict)
    bucket: Bucket
    settled: bool


def classify(client: int, rival: int, answers: int) -> tuple[Bucket, bool]:
    """Bucket by counts, and whether the two 95% intervals stand apart."""
    if client == 0 and rival == 0:
        bucket = Bucket.OPEN
    elif client == 0:
        bucket = Bucket.MISSING
    elif rival == 0:
        bucket = Bucket.UNIQUE
    elif client < rival:
        bucket = Bucket.WEAK
    elif client > rival:
        bucket = Bucket.STRONG
    else:
        bucket = Bucket.SHARED
    ours, theirs = wilson_interval(client, answers), wilson_interval(rival, answers)
    settled = (
        ours is not None and theirs is not None and (ours[1] < theirs[0] or theirs[1] < ours[0])
    )
    return bucket, settled


# -- who counts ---------------------------------------------------------------------


def entities_for(client: ClientProfile, decisions: Sequence[BrandDecision]) -> list[Entity]:
    """The client, then configured competitors, then accepted brands, with every alias folded in."""
    aliases: dict[str, list[str]] = defaultdict(list)
    for d in decisions:
        if d.status is DecisionStatus.ALIAS and d.merged_into:
            aliases[d.merged_into].extend(d.terms or [d.name])

    def _terms(base: Sequence[str], *targets: str) -> tuple[str, ...]:
        out: list[str] = []
        for term in [*base, *(t for target in targets for t in aliases.get(target, []))]:
            if term.strip() and term.casefold() not in {o.casefold() for o in out}:
                out.append(term.strip())
        return tuple(sorted(out, key=len, reverse=True))

    entities = [Entity(CLIENT, client.brand_name, _terms(client.brand_terms(), CLIENT), "client")]
    by_label: dict[str, list[str]] = defaultdict(list)
    for term, label in client.competitor_terms().items():
        by_label[label].append(term)
    taken = {CLIENT}
    for label, terms in by_label.items():
        entities.append(Entity(label, label, _terms(terms, label, brand_key(label)), "configured"))
        taken.update({label, brand_key(label)})
    for d in decisions:
        if d.status is DecisionStatus.RIVAL and d.brand_key not in taken:
            accepted = _terms(d.terms or [d.name], d.brand_key)
            entities.append(Entity(d.brand_key, d.name, accepted, "accepted"))
            taken.add(d.brand_key)
    return entities


def candidates(
    sightings: Sequence[BrandSighting],
    decisions: Sequence[BrandDecision],
    *,
    answers_read: int,
    exact: Mapping[str, int] | None = None,
) -> list[BrandCandidate]:
    """Discovered brands pooled over the answers read, most widely named first.

    `answers` is where the reader found the brand, which is a floor: it misses
    some mentions. `exact` maps an entity key to the answers the matcher finds
    it in; a ruled or configured brand carries that figure as `answers_exact`.
    """
    counts = exact or {}
    ruled = {d.brand_key: d for d in decisions}
    groups: dict[str, list[BrandSighting]] = defaultdict(list)
    for s in sightings:
        groups[s.brand_key].append(s)
    out: list[BrandCandidate] = []
    for key, rows in groups.items():
        answers = {(s.prompt_id, s.run_id, s.engine.value, s.captured_at.isoformat()) for s in rows}
        kinds = Counter(s.kind.value for s in rows)
        spellings = Counter(form for s in rows for form in s.as_written)
        known = next((s.known_as for s in rows if s.known_as), "")
        decision = ruled.get(key)
        status = decision.status.value if decision else "configured" if known else "pending"
        band = wilson_interval(min(len(answers), answers_read), answers_read) or (0.0, 0.0)
        out.append(
            BrandCandidate(
                brand_key=key,
                name=Counter(s.name for s in rows).most_common(1)[0][0],
                kind=BrandKind(kinds.most_common(1)[0][0]),
                kinds=dict(kinds),
                spellings=[form for form, _ in spellings.most_common(_MAX_SPELLINGS)],
                answers=len(answers),
                answers_exact=counts.get(key if status == "rival" else known)
                if status in ("rival", "configured")
                else None,
                prompts=len({s.prompt_id for s in rows}),
                engines=sorted({s.engine.value for s in rows}),
                occurrences=sum(s.occurrences for s in rows),
                mean_order=round(sum(s.order for s in rows) / len(rows), 2),
                share=round(min(len(answers) / answers_read, 1.0), 4) if answers_read else 0.0,
                share_low=band[0],
                share_high=band[1],
                known_as=known,
                status=status,
                merged_into=decision.merged_into if decision else None,
            )
        )
    return sorted(out, key=lambda c: (-c.prompts, -c.answers, c.name.casefold()))


# -- what each answer says ------------------------------------------------------------


def _patterns(entities: Sequence[Entity]) -> list[tuple[str, re.Pattern[str]]]:
    """One word-bounded, case-insensitive pattern per entity, over all its terms."""
    return [
        (e.key, re.compile(rf"(?<!\w)(?:{'|'.join(term_regex(t) for t in e.terms)})(?!\w)", re.I))
        for e in entities
        if e.terms
    ]


def reader_recall(
    samples: Sequence[AnswerSample],
    entities: Sequence[Entity],
    sightings: Sequence[BrandSighting],
) -> tuple[int, int]:
    """Of the mentions the matcher finds in read answers, how many the reader also found.

    Returns `(found, expected)` over every (entity, answer) pair. It is measured
    on the client and the accepted and configured rivals, the only names whose
    exact count is known, and it is the honest caveat on the candidate list: a
    brand the reader skipped everywhere is not on it.
    """
    read: dict[tuple[str, str, str, str], list[BrandSighting]] = defaultdict(list)
    for s in sightings:
        read[(s.prompt_id, s.run_id, s.engine.value, s.captured_at.isoformat())].append(s)
    patterns = _patterns(entities)
    found = expected = 0
    for sample in samples:
        key = (
            sample.prompt_id,
            sample.run_id,
            sample.engine.value,
            sample.captured_at.isoformat(),
        )
        if key not in read:
            continue
        text = clean_text(sample.answer_text)
        for _, pattern in patterns:
            if not pattern.search(text):
                continue
            expected += 1
            found += any(
                pattern.search(form) for s in read[key] for form in (s.name, *s.as_written)
            )
    return found, expected


def answer_facts(
    samples: Sequence[AnswerSample],
    entities: Sequence[Entity],
    *,
    sightings: Sequence[BrandSighting] = (),
) -> list[AnswerFacts]:
    """Each answer that has text, reduced to the entities it names and the domains it cites."""
    patterns = _patterns(entities)
    read: dict[tuple[str, str, str, str], set[str]] = defaultdict(set)
    for s in sightings:
        key = (s.prompt_id, s.run_id, s.engine.value, s.captured_at.isoformat())
        read[key].add(s.brand_key)
    facts: list[AnswerFacts] = []
    for sample in samples:
        text = clean_text(sample.answer_text)
        if not text:
            continue
        key = (
            sample.prompt_id,
            sample.run_id,
            sample.engine.value,
            sample.captured_at.isoformat(),
        )
        facts.append(
            AnswerFacts(
                prompt_id=sample.prompt_id,
                engine=sample.engine.value,
                named=frozenset(k for k, pattern in patterns if pattern.search(text)),
                domains=tuple(sorted({normalize_domain(d) for d in sample.cited_domains if d})),
                urls=tuple(sorted({c.url for c in sample.citation_links})),
                brands=len(read[key]) if key in read else None,
            )
        )
    return facts


def _standing(
    facts: Sequence[AnswerFacts], labels: Mapping[str, str]
) -> tuple[int, dict[str, int], str, int]:
    """Answers naming the client, answers per rival, and the rival named most."""
    client = sum(1 for f in facts if CLIENT in f.named)
    counts: Counter[str] = Counter()
    for f in facts:
        counts.update(k for k in f.named if k != CLIENT)
    rivals = {
        labels.get(k, k): n for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    }
    top, top_n = next(iter(rivals.items()), ("", 0))
    return client, rivals, top, top_n


def _row(  # noqa: PLR0913 - one argument per column group
    level: str,
    key: str,
    label: str,
    facts: Sequence[AnswerFacts],
    labels: Mapping[str, str],
    *,
    engine: str = ALL_ENGINES,
    subtopic: str = "",
    prompts: int = 1,
    search_volume: int = 0,
    ai_volume: int | None = None,
) -> MatrixRow:
    client, rivals, top, top_n = _standing(facts, labels)
    bucket, settled = classify(client, top_n, len(facts))
    band = wilson_interval(client, len(facts)) or (0.0, 0.0)
    read = [f.brands for f in facts if f.brands is not None]
    return MatrixRow(
        level=level,
        key=key,
        label=label,
        engine=engine,
        subtopic=subtopic,
        prompts=prompts,
        answers=len(facts),
        client=client,
        client_low=band[0],
        client_high=band[1],
        top_rival=top,
        top_rival_answers=top_n,
        rivals=rivals,
        brands_per_answer=round(sum(read) / len(read), 1) if read else None,
        sources=len({d for f in facts for d in f.domains}),
        bucket=bucket,
        settled=settled,
        search_volume=search_volume,
        ai_volume=ai_volume,
    )


def _volume(info: PromptInfo, engines: Sequence[str]) -> int | None:
    """AI-adjusted volume summed over the platforms that answered; None when unknown."""
    query = is_search_query(info.prompt_text, info.core_keyword or info.prompt_text)
    parts = [ai_adjusted_volume(info.search_volume, Engine(e), search_query=query) for e in engines]
    known = [p for p in parts if p is not None]
    return sum(known) if known else None


def prompt_rows(
    facts: Sequence[AnswerFacts],
    entities: Sequence[Entity],
    prompts: Mapping[str, PromptInfo],
    *,
    by_engine: bool = False,
) -> list[MatrixRow]:
    """One row per prompt, pooled over platforms, or per prompt and platform."""
    labels = {e.key: e.label for e in entities}
    groups: dict[tuple[str, str], list[AnswerFacts]] = defaultdict(list)
    for f in facts:
        groups[(f.prompt_id, f.engine if by_engine else ALL_ENGINES)].append(f)
    rows: list[MatrixRow] = []
    for (prompt_id, engine), group in groups.items():
        info = prompts.get(prompt_id, PromptInfo(prompt_text=prompt_id))
        engines = [engine] if by_engine else sorted({f.engine for f in group})
        rows.append(
            _row(
                "prompt_engine" if by_engine else "prompt",
                prompt_id,
                info.prompt_text,
                group,
                labels,
                engine=engine,
                subtopic=info.subtopic,
                search_volume=info.search_volume,
                ai_volume=_volume(info, engines),
            )
        )
    return sorted(rows, key=lambda r: (r.subtopic, r.label.casefold(), r.engine))


def topic_rows(
    facts: Sequence[AnswerFacts],
    entities: Sequence[Entity],
    prompts: Mapping[str, PromptInfo],
) -> list[MatrixRow]:
    """One row per subtopic, pooling every answer to every prompt in it."""
    labels = {e.key: e.label for e in entities}
    groups: dict[str, list[AnswerFacts]] = defaultdict(list)
    for f in facts:
        info = prompts.get(f.prompt_id)
        groups[(info.subtopic if info else "") or "(no topic)"].append(f)
    rows: list[MatrixRow] = []
    for topic, group in groups.items():
        ids = sorted({f.prompt_id for f in group})
        engines = sorted({f.engine for f in group})
        # A keyword several prompts share is one market's demand: count it once.
        once = list({(prompts[i].volume_keyword or i): i for i in ids if i in prompts}.values())
        volumes = [
            _volume(prompts[i], [e for e in engines if any(f.engine == e for f in group)])
            for i in once
        ]
        known = [v for v in volumes if v is not None]
        rows.append(
            _row(
                "topic",
                topic,
                topic,
                group,
                labels,
                subtopic=topic,
                prompts=len(ids),
                search_volume=sum(prompts[i].search_volume for i in once),
                ai_volume=sum(known) if known else None,
            )
        )
    return sorted(rows, key=lambda r: r.label.casefold())


def source_rows(
    facts: Sequence[AnswerFacts], entities: Sequence[Entity], client: ClientProfile
) -> list[SourceRow]:
    """One row per cited domain: who is named in the answers that cite it, most cited first."""
    labels = {e.key: e.label for e in entities}
    owners = {normalize_domain(d): CLIENT for d in client.domains}
    names = list(client.competitor_names)
    for i, domain in enumerate(client.competitor_domains):
        owners.setdefault(
            normalize_domain(domain), names[i] if i < len(names) else normalize_domain(domain)
        )
    # An accepted rival has no domain on file. Its own site is recognised when the
    # site's name is the brand's name run together: worldtradecopiers.com.
    by_name: dict[str, str] = {}
    for e in entities:
        if e.origin != "client":
            for text in (e.label, *e.terms):
                squashed = _SQUASH.sub("", brand_key(text))
                if len(squashed) >= _MIN_SITE_NAME:
                    by_name.setdefault(squashed, e.label)
    groups: dict[str, list[AnswerFacts]] = defaultdict(list)
    for f in facts:
        for domain in f.domains:
            groups[domain].append(f)
    rows: list[SourceRow] = []
    for domain, group in groups.items():
        client_n, rivals, top, top_n = _standing(group, labels)
        bucket, settled = classify(client_n, top_n, len(group))
        suffix = "." + domain
        rows.append(
            SourceRow(
                domain=domain,
                owner=next(
                    (o for d, o in owners.items() if domain == d or domain.endswith("." + d)), ""
                )
                or by_name.get(_SQUASH.sub("", registrable_domain(domain).split(".")[0]), ""),
                answers=len(group),
                prompts=len({f.prompt_id for f in group}),
                urls=len(
                    {
                        u
                        for f in group
                        for u in f.urls
                        if (host := normalize_domain(u)) == domain or host.endswith(suffix)
                    }
                ),
                client=client_n,
                top_rival=top,
                top_rival_answers=top_n,
                rivals=rivals,
                bucket=bucket,
                settled=settled,
            )
        )
    return sorted(rows, key=lambda r: (-r.answers, r.domain))
