"""One record per stored answer: who it names and in what order, what it cites (ADR 0039).

Whether an answer names or links a brand is decided by the Visibility
overview's own reader (`_read_answer`), so the two tabs cannot disagree about
one brand. Its private helpers are imported on purpose, as it imports the
workbook's. This module adds three things: naming order, which answers can be
compared at all, and the scored sentences of each answer.

An answer is comparable when every tracked brand could have been looked for in
it. Old captures kept a cut excerpt and no text; a rival accepted since cannot
be found there, so counting them would hold the rival at zero while the client
keeps its stored verdict. They are left out and reported. An answer a platform
returned with nothing in it does name nobody, and stays in.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from src.modules.prompt_tracking.mentions import CLIENT, detect_mentions
from src.modules.prompt_tracking.schemas import ClientProfile
from src.modules.reporting.visibility import (
    _NO_TOPIC,
    _Answer,
    _Profile,
    _profile,
    _prompt_meta,
    _read_answer,
    _scored_sentences,
    _to_the_second,
)
from src.modules.reporting.workbook import collect
from src.modules.research.brands import clean_text
from src.modules.research.matrix import _patterns, entities_for
from src.modules.research.schemas import BrandDecision

__all__ = ["AnswerSet", "BrandAnswer", "Question", "ScoredLine", "read_answers"]


@dataclass(frozen=True)
class Question:
    """A tracked prompt as the page files it."""

    prompt_id: str
    text: str
    topic: str
    intent: str
    names: str
    """`client`, `rival` or `none`: whom the question itself names, read today."""


@dataclass(frozen=True)
class ScoredLine:
    """One scored sentence of an answer, about one tracked or untracked brand."""

    brand: str
    polarity: str
    text: str
    phrases: tuple[str, ...] = ()
    """What the judge said the sentence is about. Themes are built from these (ADR 0041)."""


@dataclass(frozen=True)
class BrandAnswer:
    """One comparable answer."""

    base: _Answer
    question: Question
    named: frozenset[str]
    """Tracked brands the answer names, by label."""
    order: Mapping[str, int]
    """Label -> place among the tracked brands found in the text, 1 first."""
    cited: frozenset[str]
    """Tracked brands whose own site the answer links."""
    sentiment: Mapping[str, Counter[str]] = field(default_factory=dict)
    """Label -> scored sentences by polarity."""
    lines: tuple[ScoredLine, ...] = ()
    """The same sentences one by one, with their text."""
    claims: str = ""
    """Which page the platform linked to which sentence, as stored (JSON)."""


@dataclass(frozen=True)
class AnswerSet:
    """Every comparable answer of a project, and what was left out."""

    answers: list[BrandAnswer]
    profile: _Profile
    labels: tuple[str, ...]
    """Tracked brands, the client first."""
    topics: list[str]
    unreadable: int = 0
    other_prompts: int = 0

    @property
    def client(self) -> str:
        """The client's label."""
        return self.labels[0]


def _question_names(text: str, client: ClientProfile) -> str:
    """Whom the question names. Read now: the stored flag predates later aliases."""
    named = {m.entity for m in detect_mentions(clean_text(text), client)}
    if CLIENT in named:
        return "client"
    return "rival" if named else "none"


def read_answers(  # noqa: PLR0913 - the scope's filters, each named
    conn: sqlite3.Connection,
    client: ClientProfile,
    decisions: Sequence[BrandDecision],
    run_ids: list[str],
    prompt_ids: Collection[str],
    *,
    engines: Collection[str] | None = None,
    topic: str | None = None,
    names: str | None = None,
) -> AnswerSet:
    """Read the project's answers of `run_ids` once.

    Args:
        conn: A connection to the tracker database. Only read.
        client: The project's brand, domains and rivals.
        decisions: The analyst's rulings on discovered brands.
        run_ids: The runs of the period.
        prompt_ids: The prompts the project tracks. Two projects can share a
            line of business; the answers to one's prompts are not the other's.
        engines: Platforms to keep; `None` keeps all.
        topic: Keep one topic; `None` keeps all.
        names: Keep questions naming `client`, `rival` or `none`.
    """
    profile = _profile(client, decisions)
    own = client.brand_name
    entities = entities_for(client, decisions)
    labels = {e.key: own if e.key == CLIENT else profile.label(e.label) for e in entities}
    patterns = [(labels[key], pattern) for key, pattern in _patterns(entities)]
    tracked = tuple(dict.fromkeys([own, *(label for label, _ in patterns)]))
    known = frozenset(tracked)
    wanted = {e.upper() for e in engines} if engines else None
    meta = _prompt_meta(conn, client.lob)
    questions: dict[str, Question] = {}
    others: set[str] = set()
    unreadable = 0
    kept: list[BrandAnswer] = []
    for pair in collect(conn, client.lob, run_ids) if run_ids else []:
        prompt_id = str(pair["prompt_id"])
        if prompt_id not in prompt_ids:
            others.add(prompt_id)
            continue
        question = questions.get(prompt_id)
        if question is None:
            question = questions[prompt_id] = Question(
                prompt_id=prompt_id,
                text=str(pair["prompt"] or ""),
                topic=str(pair["section"] or _NO_TOPIC),
                intent=meta.get(prompt_id, {}).get("intent") or "UNKNOWN",
                names=_question_names(str(pair["prompt"] or ""), profile.client),
            )
        if (
            (wanted is not None and str(pair["engine"]).upper() not in wanted)
            or (topic and question.topic != topic)
            or (names and question.names != names)
        ):
            continue
        for sample in pair["samples"]:
            text = str(sample["answer_text"] or "").strip()
            if not text and str(sample["answer_excerpt"] or "").strip():
                unreadable += 1
                continue
            base = _read_answer(sample, pair, profile)
            named = (base.rivals_named & known) | ({own} if base.mentioned else set())
            kept.append(
                BrandAnswer(
                    base=base,
                    question=question,
                    named=frozenset(named),
                    order=_naming_order(clean_text(text), patterns, named),
                    cited=(base.rivals_cited & known) | ({own} if base.cited else frozenset()),
                    claims=str(sample["citation_claims"] or ""),
                )
            )
    return AnswerSet(
        answers=_with_sentiment(conn, client.lob, run_ids, kept, profile),
        profile=profile,
        labels=tracked,
        topics=sorted({q.topic for q in questions.values()}),
        unreadable=unreadable,
        other_prompts=len(others),
    )


def _naming_order(
    text: str, patterns: Sequence[tuple[str, re.Pattern[str]]], named: Collection[str]
) -> dict[str, int]:
    """Place of each named brand by where its first spelling starts.

    Where two brands start at the same character, one name contains the other
    ("Copier Express NYC" and "Copier Express"); the longer match comes first.
    """
    at: dict[str, tuple[int, int]] = {}
    for label, pattern in patterns:
        if label not in named:
            continue
        found = pattern.search(text)
        if found:
            spot = (found.start(), -found.end())
            at[label] = min(at.get(label, spot), spot)
    ranked = sorted(at, key=lambda label: (at[label], label))
    return {label: place for place, label in enumerate(ranked, 1)}


def _with_sentiment(
    conn: sqlite3.Connection,
    lob: str,
    run_ids: list[str],
    answers: list[BrandAnswer],
    profile: _Profile,
) -> list[BrandAnswer]:
    """The same answers, each holding the scored sentences found in it."""
    if not answers:
        return answers
    tallies: dict[tuple[str, str, str, str], dict[str, Counter[str]]] = defaultdict(
        lambda: defaultdict(Counter)
    )
    lines: dict[tuple[str, str, str, str], list[ScoredLine]] = defaultdict(list)
    in_scope = {_to_the_second(a.base.key) for a in answers}
    for row in _scored_sentences(conn, lob, run_ids, in_scope, profile):
        tallies[row.answer][row.brand][row.polarity] += 1
        lines[row.answer].append(ScoredLine(row.brand, row.polarity, row.sentence, row.phrases))
    return [
        BrandAnswer(
            base=a.base,
            question=a.question,
            named=a.named,
            order=a.order,
            cited=a.cited,
            sentiment=dict(tallies.get(_to_the_second(a.base.key), {})),
            lines=tuple(lines.get(_to_the_second(a.base.key), ())),
            claims=a.claims,
        )
        for a in answers
    ]
