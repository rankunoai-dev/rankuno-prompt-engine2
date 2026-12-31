"""What AI answers say about each brand, by theme (ADR 0041).

A theme pass (`theme_sorter`) stores two things: the themes, and which theme
each of the judge's phrases belongs to. Everything on this view is counted from
the stored sentences on request:

* **A count is a number of scored sentences.** "Service: 6 positive, 4
  negative" is ten stored sentences an analyst can read. No score is made from
  them (ADR 0034).
* **A sentence counts once per theme and brand**, however many of its phrases
  fall there. A sentence about two things counts under both themes, so theme
  counts do not add up to the sentence total, and the view says so.
* **A quote is a stored sentence, word for word.** Markup is taken off (a
  link keeps its label and loses its address) and no word is changed. The same
  sentence in many answers, or in two markups, is quoted once, with how many
  answers carry it. A heading or a name on its own is counted like any scored
  sentence and never quoted.
* **A theme nobody reviewed is marked.** Its name is a model's until an
  analyst approves it; a dismissed theme keeps its phrases out of the others
  and shows no quote.
* **The scope is the page's.** Period and filters resolve through the same
  reader, so a theme can be checked against the brand table above it.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Final

from src.modules.brand.answers import AnswerSet
from src.modules.brand.rollup import empty_reason, read_scope
from src.modules.brand.schemas import (
    BrandScope,
    BrandTheme,
    BrandThemes,
    Polarity,
    QuestionKind,
    ThemeCoverage,
    ThemePhrase,
    ThemeQuote,
    ThemeRow,
    ThemeTally,
)
from src.modules.brand.trend import _n
from src.modules.prompt_tracking.schemas import ClientProfile

# The brand reader's own patterns, on purpose: one rule for what a link and emphasis are.
from src.modules.research.brands import _EMPHASIS, _LINK, _URL, SampleKey, clean_text
from src.modules.research.schemas import BrandDecision

__all__ = ["DEFAULT_QUOTES", "MAX_QUOTES", "build_brand_themes", "themes_of"]

DEFAULT_QUOTES: Final = 3
MAX_QUOTES: Final = 10
_POLARITIES: Final[tuple[Polarity, ...]] = ("positive", "negative", "neutral")
_TOP_PHRASES: Final = 6
_QUOTE_CHARS: Final = 400
_ESCAPE: Final = re.compile(r"\\([^\w\s])")
_BARS: Final = re.compile(r"\s*\|\s*")
_LEAD: Final = re.compile(r"^(?:[-*•–—>]+|\d{1,2}[.)])\s+")
_STOP: Final = re.compile(r"[.!?][\"')\]]*$")
_SENTENCE_WORDS: Final = 3
_CLAUSE_WORDS: Final = 6


@dataclass
class _Quote:
    text: str
    engine: str
    prompt: str
    phrases: dict[str, None] = field(default_factory=dict)
    answers: set[SampleKey] = field(default_factory=set)


@dataclass
class _Theme:
    """What the scope holds under one theme."""

    by_brand: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    holders: dict[str, set[SampleKey]] = field(default_factory=lambda: defaultdict(set))
    phrases: Counter[str] = field(default_factory=Counter)
    quotes: dict[tuple[str, str], _Quote] = field(default_factory=dict)


def _tally(found: _Theme, brand: str, client: str) -> ThemeTally:
    counts = found.by_brand.get(brand, Counter())
    return ThemeTally(
        brand=brand,
        owner="client" if brand == client else "competitor",
        positive=counts["positive"],
        neutral=counts["neutral"],
        negative=counts["negative"],
        answers=len(found.holders.get(brand, ())),
    )


def _sentences(tally: ThemeTally) -> int:
    return tally.positive + tally.neutral + tally.negative


def _cut(text: str) -> str:
    clean = " ".join(text.split())
    return clean if len(clean) <= _QUOTE_CHARS else clean[: _QUOTE_CHARS - 1].rstrip() + "…"


def _readable(text: str) -> str:
    """A stored sentence as a reader sees it: the same words without the markup.

    A link keeps its label and loses its address. Emphasis marks, backslash
    escapes and a leading list marker go, and a table bar becomes a dot between
    its cells. No word is added, dropped or changed.
    """
    plain = _EMPHASIS.sub("", _URL.sub("", _LINK.sub(r"\1", text)))
    plain = _BARS.sub(" · ", _ESCAPE.sub(r"\1", plain))
    return _LEAD.sub("", " ".join(plain.split()).strip("· ")).strip()


def _quotable(text: str) -> int | None:
    """Where a sentence stands as a quote: 0 a whole sentence, 1 a long clause, None neither.

    An answer's headings and bare names are scored like any sentence, and read
    as noise when quoted: "Acme 5500 System:" says nothing.
    """
    words = len(text.split())
    if _STOP.search(text) and words >= _SENTENCE_WORDS:
        return 0
    return 1 if words >= _CLAUSE_WORDS and not text.endswith(":") else None


def _quotes(found: _Theme, brand: str, each: int) -> list[ThemeQuote]:
    """The most repeated sentences of each polarity, positive first.

    Whole sentences come before long clauses, then the one in the most answers.
    """
    out: list[ThemeQuote] = []
    for polarity in _POLARITIES:
        pool = [
            (rank, quote)
            for (kind, _), quote in found.quotes.items()
            if kind == polarity and (rank := _quotable(quote.text)) is not None
        ]
        pool.sort(
            key=lambda item: (item[0], -len(item[1].answers), len(item[1].text), item[1].text)
        )
        out.extend(
            ThemeQuote(
                brand=brand,
                polarity=polarity,
                sentence=_cut(quote.text),
                engine=quote.engine,
                prompt=quote.prompt,
                phrases=list(quote.phrases),
                answers=len(quote.answers),
            )
            for _, quote in pool[:each]
        )
    return out


def _collect(
    data: AnswerSet, filed: dict[str, str], known: Collection[str], shown: Collection[str], who: str
) -> tuple[dict[str, _Theme], ThemeCoverage, set[str]]:
    """Walk every scored sentence about a tracked brand once."""
    tracked = set(data.labels)
    themes: dict[str, _Theme] = defaultdict(_Theme)
    coverage = ThemeCoverage()
    seen: set[str] = set()
    for answer in data.answers:
        for line in answer.lines:
            if line.brand not in tracked or line.polarity not in _POLARITIES:
                continue
            coverage.sentences += 1
            if not line.phrases:
                continue
            coverage.with_phrases += 1
            seen.update(line.phrases)
            under: dict[str, list[str]] = {}
            for phrase in line.phrases:
                key = filed.get(phrase)
                if key and key in known:
                    under.setdefault(key, []).append(phrase)
            coverage.in_themes += any(key in shown for key in under)
            for key, phrases in under.items():
                found = themes[key]
                found.by_brand[line.brand][line.polarity] += 1
                found.holders[line.brand].add(answer.base.key)
                found.phrases.update(phrases)
                if line.brand != who:
                    continue
                plain = _readable(line.text)
                # Keyed on the words alone, so one sentence in two markups is one quote.
                quote = found.quotes.setdefault(
                    (line.polarity, clean_text(plain).casefold()),
                    _Quote(text=plain, engine=answer.base.engine, prompt=answer.question.text),
                )
                # Of two spellings of the same words, show the same one whatever the order read.
                quote.text = min(quote.text, plain, key=lambda text: (len(text), text))
                quote.phrases.update(dict.fromkeys(phrases))
                quote.answers.add(answer.base.key)
    return themes, coverage, seen


def _notes(
    data: AnswerSet, themes: Sequence[BrandTheme], rows: Sequence[ThemeRow], cover: ThemeCoverage
) -> list[str]:
    """What a reader must know before quoting a theme."""
    if not data.answers:
        return [empty_reason(data)]
    notes: list[str] = []
    if not themes:
        notes.append(
            "Themes have not been built for this project. Building them is a paid step an "
            "owner starts from the command line, and it prints its price first."
        )
    if not cover.sentences:
        notes.append(
            "No sentence in this scope has been scored, so there is nothing to group. "
            "Scoring sentiment is a separate paid step."
        )
        return notes
    pending = sum(t.status == "pending" for t in themes)
    if pending:
        one = pending == 1
        notes.append(
            f"{_n(pending, 'theme')} {'has' if one else 'have'} not been reviewed. A model "
            f"wrote {'its name' if one else 'their names'}: approve, rename or dismiss "
            f"{'it' if one else 'them'} before quoting."
        )
    if cover.unsorted and themes:
        one = cover.unsorted == 1
        notes.append(
            f"{_n(cover.unsorted, 'phrase')} in this scope {'is' if one else 'are'} newer than "
            f"the last theme pass and {'is' if one else 'are'} in no theme yet."
        )
    if sum(1 for row in rows if _sentences(row.client) or row.rivals) > 1:
        notes.append(
            "A sentence about two things counts under both themes, so theme counts do not add "
            "up to the number of sentences."
        )
    return notes


def build_brand_themes(  # noqa: PLR0913 - the scope's filters, each named
    conn: sqlite3.Connection,
    client: ClientProfile,
    prompt_ids: Collection[str],
    *,
    themes: Sequence[BrandTheme] = (),
    phrases: Sequence[ThemePhrase] = (),
    decisions: Sequence[BrandDecision] = (),
    period: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    engines: Collection[str] | None = None,
    topic: str | None = None,
    names: QuestionKind | None = None,
    quotes_for: str | None = None,
    quotes: int = DEFAULT_QUOTES,
) -> BrandThemes:
    """Group the scored sentences of a scope by theme, for every tracked brand.

    Args:
        conn: A connection to the tracker database. Only read.
        client: The project's brand, domains and rivals.
        prompt_ids: The prompts the project tracks.
        themes: The project's stored themes.
        phrases: Where a pass filed each phrase.
        decisions: The analyst's rulings on discovered brands.
        period: `latest` (default), `all`, a month `YYYY-MM` or a week `YYYY-Www`.
        date_from: First day to read. Dates win over `period`.
        date_to: Last day to read.
        engines: Platforms to keep; `None` keeps every platform sampled.
        topic: Keep one topic.
        names: Keep questions that name the client, a rival, or neither.
        quotes_for: The tracked brand to quote; the client when `None`.
        quotes: Sentences quoted per theme and polarity.

    Raises:
        ValueError: `period` or the dates are not accepted, or `quotes_for` is
            not a tracked brand.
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
    return themes_of(
        data, scope, themes=themes, phrases=phrases, quotes_for=quotes_for, quotes=quotes
    )


def themes_of(  # noqa: PLR0913 - what a scope is grouped by, each named
    data: AnswerSet,
    scope: BrandScope,
    *,
    themes: Sequence[BrandTheme] = (),
    phrases: Sequence[ThemePhrase] = (),
    quotes_for: str | None = None,
    quotes: int = DEFAULT_QUOTES,
) -> BrandThemes:
    """Group a scope that `read_scope` has already read. See `build_brand_themes`.

    Raises:
        ValueError: `quotes_for` is not a tracked brand.
    """
    who = quotes_for or data.client
    if who not in data.labels:
        msg = f"'{who}' is not a tracked brand of this project."
        raise ValueError(msg)
    by_key = {t.theme_key: t for t in themes}
    shown = {key for key, t in by_key.items() if t.status != "dismissed"}
    filed = {p.phrase: p.theme_key for p in phrases}
    found, cover, seen = _collect(data, filed, by_key.keys(), shown, who)
    for phrase in seen:
        key = filed.get(phrase)
        if key is None or (key and key not in by_key):
            cover.unsorted += 1
        elif not key:
            cover.no_theme += 1
        elif key in shown:
            cover.sorted += 1
        else:
            cover.dismissed += 1
    cover.phrases = len(seen)

    each = max(0, min(quotes, MAX_QUOTES))
    rows: list[ThemeRow] = []
    for theme in themes:
        held = found.get(theme.theme_key, _Theme())
        rivals = [_tally(held, brand, data.client) for brand in data.labels[1:]]
        rows.append(
            ThemeRow(
                theme_key=theme.theme_key,
                label=theme.label,
                status=theme.status,
                phrases=len(held.phrases),
                top_phrases=[p for p, _ in held.phrases.most_common(_TOP_PHRASES)],
                client=_tally(held, data.client, data.client),
                rivals=sorted(
                    (r for r in rivals if _sentences(r)),
                    key=lambda r: (-_sentences(r), r.brand.casefold()),
                ),
                quotes=[] if theme.status == "dismissed" else _quotes(held, who, each),
            )
        )
    rows.sort(
        key=lambda r: (
            r.status == "dismissed",
            -_sentences(r.client),
            -sum(_sentences(t) for t in r.rivals),
            r.label.casefold(),
        )
    )
    return BrandThemes(
        scope=scope,
        brands=list(data.labels),
        built=bool(themes),
        quotes_for=who,
        themes=rows,
        coverage=cover,
        notes=_notes(data, themes, rows, cover),
    )
