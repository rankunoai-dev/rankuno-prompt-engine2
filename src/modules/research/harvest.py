"""New prompts from the Google pages the tracker already paid for (ADR 0035).

Every Google page captured for a tracked prompt carries two lists the tracker
stores and never read: the "People also ask" questions and the related
searches. Both are what people ask beside the prompts a client already tracks,
which makes them the cheapest source of prompts the client does not track yet.
This module turns those lists into a candidate list. It calls no vendor and no
model, so building the list costs nothing.

Four rules, each one a reader can check by hand:

* **One candidate per wording.** `How does a copier lease work?` and `How do
  copier leases work?` are one question. Two texts are the same candidate when
  they hold the same words once case, punctuation, word order, plurals, `-ing`
  and filler words are set aside (`variant_key`). Synonyms are not folded:
  `copier` and `photocopier` stay two candidates, because deciding they mean
  the same thing takes knowledge of the trade that a rule does not have.
* **New is measured against the tracked set.** A candidate whose wording is a
  tracked prompt is `tracked`; one that differs only in the ways above is a
  `variant` and says of which prompt; everything else is `new`.
* **Evidence is a count, not a score.** A candidate is ranked by how many
  tracked prompts' pages showed it. There is no weighting to tune and nothing
  to take on trust: `38 of 49` can be recounted from the stored pages.
* **Nothing is dropped.** A candidate that names a brand, or that reads like a
  job hunt or a forum lookup, is listed with the reason beside it. An analyst
  rules on it (`track` or `dismissed`); a rule never removes a row.

The texts come from a search engine's page and are untrusted. They are only
ever compared, counted and written to a cell here. An analyst reads one before
it becomes a tracked prompt, which is the first moment it is sent anywhere.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Final

from src.integrations.schemas import Engine
from src.modules.prompt_tracking.intent_filter import IntentClassifier
from src.modules.prompt_tracking.mentions import term_regex
from src.modules.prompt_tracking.schemas import OrganicRankSnapshot
from src.modules.research.matrix import Entity, PromptInfo
from src.modules.research.schemas import BrandCandidate, BrandDecision, DecisionStatus
from src.modules.research.schemas import PromptDecision as Ruling
from src.modules.research.volume import ai_adjusted_volume

__all__ = [
    "MAX_PROMPT_CHARS",
    "Harvest",
    "Harvested",
    "Novelty",
    "PromptCandidate",
    "QuerySource",
    "from_pages",
    "known_brands",
    "prompt_candidates",
    "prompt_key",
    "variant_key",
]

MIN_PROMPT_CHARS: Final = 3
MAX_PROMPT_CHARS: Final = 300
"""Longer than any question a result page shows; a longer text is not a prompt."""

_APOSTROPHES: Final = re.compile("['\u2018\u2019\u02bc`]")
_NOT_WORD: Final = re.compile(r"[^\w\s]|_")
_VOWEL: Final = re.compile(r"[aeiouy]")
# Words that carry no part of the question. Question words and modals stay:
# "how", "why" and "can" change what is being asked.
_FILLER: Final = frozenset(
    {
        *("a", "an", "the", "to", "of", "for", "in", "on", "at", "and", "or"),
        *("is", "are", "was", "do", "does", "did"),
        *("it", "i", "you", "we", "me", "my", "your", "our"),
    }
)
_MIN_STEM: Final = 3
_MIN_ING_WORD: Final = 6

# Shapes that are rarely worth tracking for a client. A match is shown beside
# the candidate; it never removes it.
_FLAGS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    (
        "jobs or careers",
        re.compile(r"\b(?:jobs?|salar(?:y|ies)|careers?|hiring|internships?)\b", re.I),
    ),
    ("investor query", re.compile(r"\b(?:stocks?|share price|ticker|investors?)\b", re.I)),
    (
        "study or training",
        re.compile(r"\b(?:courses?|certifications?|degrees?|tutorials?)\b", re.I),
    ),
    (
        "looks up a site or a contact",
        re.compile(
            r"\b(?:reddit|quora|youtube|wikipedia|log ?in|phone number|customer service)\b", re.I
        ),
    ),
)


class QuerySource(StrEnum):
    """Which list on the result page a text came from."""

    QUESTION = "people_also_ask"
    SEARCH = "related_search"


class Novelty(StrEnum):
    """How a candidate stands against the prompts the project tracks."""

    NEW = "new"
    VARIANT = "variant"
    TRACKED = "tracked"


@dataclass(frozen=True)
class Harvested:
    """One text a stored result page showed beside a tracked prompt."""

    text: str
    source: QuerySource
    prompt_id: str
    run_id: str
    captured_at: datetime


@dataclass(frozen=True)
class Harvest:
    """Every text read from a project's stored result pages, and how many pages that was."""

    queries: tuple[Harvested, ...] = ()
    pages: int = 0
    prompts: int = 0


@dataclass(frozen=True)
class PromptCandidate:
    """One prompt the stored pages suggest, with the evidence and its ruling if any."""

    key: str
    text: str
    spellings: tuple[str, ...]
    sources: tuple[str, ...]
    question: bool
    seen_on: int
    """Distinct tracked prompts whose page showed it."""
    tracked: int
    """Tracked prompts with a stored page: what `seen_on` is out of."""
    pages: int
    runs: int
    first_seen: datetime
    last_seen: datetime
    topic: str
    surfaced_by: tuple[str, ...]
    novelty: Novelty
    variant_of: str = ""
    names: tuple[str, ...] = ()
    names_client: bool = False
    flag: str = ""
    intent: str = ""
    stage: str = ""
    status: str = "pending"
    search_volume: int | None = None
    ai_volume: int | None = None
    note: str = ""
    decided_by: str = field(default="", compare=False)


def prompt_key(text: str) -> str:
    """The wording of `text` with case, punctuation and spacing set aside."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(_NOT_WORD.sub(" ", _APOSTROPHES.sub("", folded)).split())


def _stem(word: str) -> str:
    """Fold a plural, an `-ing` form and a final `e` onto one spelling. Crude on purpose."""
    if len(word) > _MIN_STEM + 1 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) > _MIN_STEM + 2 and word.endswith("sses"):
        word = word[:-2]
    elif len(word) > _MIN_STEM and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    if len(word) >= _MIN_ING_WORD and word.endswith("ing") and _VOWEL.search(word[:-3]):
        word = word[:-3]
    if len(word) > _MIN_STEM and word.endswith("e"):
        word = word[:-1]
    return word


def variant_key(text: str) -> str:
    """What two wordings of one question share: the key a ruling is stored under.

    Word order, plurals, `-ing` forms and filler words are set aside, so
    `Is it better to lease or buy a copier?` and `is it better to buy or lease
    copiers` have one key. A text made only of filler keeps its exact wording.
    """
    exact = prompt_key(text)
    stems = sorted({_stem(word) for word in exact.split() if word not in _FILLER})
    return " ".join(stems) or exact


def from_pages(pages: Iterable[tuple[str, str, OrganicRankSnapshot]]) -> Harvest:
    """Read the questions and related searches off stored result pages.

    Args:
        pages: (prompt id, run id, stored page) for every page of the project.
    """
    queries: list[Harvested] = []
    prompts: set[str] = set()
    count = 0
    for prompt_id, run_id, page in pages:
        count += 1
        prompts.add(prompt_id)
        lists = (
            (QuerySource.QUESTION, page.paa_questions),
            (QuerySource.SEARCH, page.related_searches),
        )
        for source, texts in lists:
            for raw in texts:
                text = " ".join(str(raw).split())
                if MIN_PROMPT_CHARS <= len(text) <= MAX_PROMPT_CHARS and prompt_key(text):
                    queries.append(Harvested(text, source, prompt_id, run_id, page.captured_at))
    return Harvest(queries=tuple(queries), pages=count, prompts=len(prompts))


def _distinctive(name: str, vocabulary: frozenset[str]) -> bool:
    """True when `name` holds a word the tracked prompts never use."""
    words = [w for w in prompt_key(name).split() if w not in _FILLER]
    return any(_stem(w) not in vocabulary for w in words)


def known_brands(
    entities: Sequence[Entity],
    decisions: Sequence[BrandDecision] = (),
    discovered: Sequence[BrandCandidate] = (),
    *,
    tracked: Iterable[str] = (),
) -> list[Entity]:
    """Every name a candidate can be checked against, and what the project thinks of it.

    The client and its rivals come first (aliases already folded in), then the
    brands an analyst set aside, then the ones nobody has ruled on.

    A brand nobody has ruled on is matched only on spellings that hold a word
    the tracked prompts never use. The reader of answers sometimes returns a
    phrase of the market as a name (`Copier Lease`), and such a "name" would
    otherwise be found in every candidate; `Pahoda Copiers` passes on `pahoda`.

    Args:
        entities: The client and its rivals (`matrix.entities_for`).
        decisions: The project's rulings on brands.
        discovered: The brands found in its answers, with their rulings.
        tracked: The project's tracked prompt texts: the market's own vocabulary.
    """
    vocabulary = frozenset(_stem(w) for text in tracked for w in prompt_key(text).split())
    seen = {e.key for e in entities}
    out = list(entities)
    for decision in decisions:
        if decision.status is DecisionStatus.IGNORED and decision.brand_key not in seen:
            seen.add(decision.brand_key)
            terms = tuple(decision.terms or [decision.name])
            out.append(Entity(decision.brand_key, decision.name, terms, "ignored"))
    for brand in discovered:
        if brand.status != "pending" or brand.brand_key in seen:
            continue
        terms = tuple(s for s in (brand.spellings or [brand.name]) if _distinctive(s, vocabulary))
        if terms:
            seen.add(brand.brand_key)
            out.append(Entity(brand.brand_key, brand.name, terms, "not ruled on"))
    return out


def _name_patterns(brands: Sequence[Entity]) -> list[tuple[Entity, re.Pattern[str]]]:
    """One word-bounded pattern per brand. A blank term is skipped: it would match every text."""
    out: list[tuple[Entity, re.Pattern[str]]] = []
    for entity in brands:
        terms = [term_regex(t) for t in entity.terms if t.strip()]
        if terms:
            out.append((entity, re.compile(rf"(?<!\w)(?:{'|'.join(terms)})(?!\w)", re.I)))
    return out


def _named(
    texts: Sequence[str], patterns: Sequence[tuple[Entity, re.Pattern[str]]]
) -> tuple[tuple[str, ...], bool]:
    labels: list[str] = []
    client = False
    for entity, pattern in patterns:
        if not any(pattern.search(text) for text in texts):
            continue
        if entity.origin == "client":
            client = True
        tag = f" ({entity.origin})" if entity.origin in ("ignored", "not ruled on") else ""
        labels.append(entity.label + tag)
    return tuple(labels), client


def _flag(texts: Sequence[str]) -> str:
    for label, pattern in _FLAGS:
        if any(pattern.search(text) for text in texts):
            return label
    return ""


def _ai_volume(volume: int | None, engines: Sequence[str], *, question: bool) -> int | None:
    if not volume:
        return None
    parts = [ai_adjusted_volume(volume, Engine(e), search_query=not question) for e in engines]
    known = [p for p in parts if p is not None]
    return sum(known) if known else None


def _spellings(group: Sequence[Harvested]) -> list[str]:
    """The wordings in a group, the one on the most prompts' pages first."""
    prompts: dict[str, set[str]] = defaultdict(set)
    first: dict[str, Harvested] = {}
    for h in group:
        exact = prompt_key(h.text)
        prompts[exact].add(h.prompt_id)
        if exact not in first or h.captured_at < first[exact].captured_at:
            first[exact] = h
    ordered = sorted(
        first,
        key=lambda k: (
            -len(prompts[k]),
            first[k].source is not QuerySource.QUESTION,
            first[k].text.casefold(),
        ),
    )
    return [first[k].text for k in ordered]


_ORDER: Final = {Novelty.NEW: 0, Novelty.VARIANT: 1, Novelty.TRACKED: 2}


def prompt_candidates(  # noqa: PLR0913 - the harvest plus one argument per thing it is checked against
    harvest: Harvest,
    tracked: Mapping[str, PromptInfo],
    *,
    brands: Sequence[Entity] = (),
    decisions: Sequence[Ruling] = (),
    volumes: Mapping[str, int] | None = None,
    engines: Sequence[str] = (),
) -> list[PromptCandidate]:
    """One row per wording the stored pages suggest, the widest-seen new ones first.

    Args:
        harvest: The texts read off the project's stored result pages.
        tracked: The project's tracked prompts, by prompt id.
        brands: Names to check each candidate for (`known_brands`).
        decisions: The project's rulings on candidates.
        volumes: Monthly search volume on file, by `prompt_key` of a text.
        engines: The platforms the project is answered on, for AI-adjusted volume.
    """
    exact_tracked = {prompt_key(p.prompt_text): p.prompt_text for p in tracked.values()}
    variant_tracked: dict[str, str] = {}
    for info in tracked.values():
        variant_tracked.setdefault(variant_key(info.prompt_text), info.prompt_text)
    rulings = {d.prompt_key: d for d in decisions}
    patterns = _name_patterns(brands)
    known = volumes or {}

    groups: dict[str, list[Harvested]] = defaultdict(list)
    for h in harvest.queries:
        groups[variant_key(h.text)].append(h)

    rows: list[PromptCandidate] = []
    for key, group in groups.items():
        spellings = _spellings(group)
        text = spellings[0]
        hit = next((exact_tracked[k] for k in map(prompt_key, spellings) if k in exact_tracked), "")
        if hit:
            novelty, variant_of = Novelty.TRACKED, hit
        elif key in variant_tracked:
            novelty, variant_of = Novelty.VARIANT, variant_tracked[key]
        else:
            novelty, variant_of = Novelty.NEW, ""
        shown: dict[str, set[tuple[str, datetime]]] = defaultdict(set)
        for h in group:
            shown[h.prompt_id].add((h.run_id, h.captured_at))
        per_prompt = {pid: len(pages) for pid, pages in shown.items()}
        topics = Counter(
            tracked[pid].subtopic for pid in per_prompt if pid in tracked and tracked[pid].subtopic
        )
        topic = min(topics, key=lambda t: (-topics[t], t)) if topics else ""
        by = sorted(
            (pid for pid in per_prompt if pid in tracked),
            key=lambda pid: (-per_prompt[pid], tracked[pid].prompt_text.casefold()),
        )
        question = any(h.source is QuerySource.QUESTION for h in group)
        names, names_client = _named(spellings, patterns)
        ruling = rulings.get(key)
        volume = known.get(prompt_key(text))
        intent = IntentClassifier.search_intent(text)
        rows.append(
            PromptCandidate(
                key=key,
                text=text,
                spellings=tuple(spellings[1:]),
                sources=tuple(sorted({h.source.value for h in group})),
                question=question,
                seen_on=len(per_prompt),
                tracked=harvest.prompts,
                pages=sum(per_prompt.values()),
                runs=len({h.run_id for h in group}),
                first_seen=min(h.captured_at for h in group),
                last_seen=max(h.captured_at for h in group),
                topic=topic,
                surfaced_by=tuple(tracked[pid].prompt_text for pid in by),
                novelty=novelty,
                variant_of=variant_of,
                names=names,
                names_client=names_client,
                flag=_flag(spellings),
                intent=intent.value,
                stage=IntentClassifier.decision_stage(text, intent).value,
                status=ruling.status.value if ruling else "pending",
                search_volume=volume if volume else None,
                ai_volume=_ai_volume(volume, engines, question=question),
                note=ruling.note if ruling else "",
                decided_by=ruling.decided_by if ruling else "",
            )
        )
    return sorted(
        rows,
        key=lambda c: (_ORDER[c.novelty], -c.seen_on, -c.pages, not c.question, c.text.casefold()),
    )
