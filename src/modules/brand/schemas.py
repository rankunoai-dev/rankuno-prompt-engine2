"""What the brand performance views return and store (ADR 0039, 0040, 0041, 0042)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Literal

from pydantic import Field

from src.core.schemas import StrictModel
from src.modules.reporting.visibility import VisibilityRate, VisibilityRun
from src.modules.research.matrix import Bucket

__all__ = [
    "AdviceCard",
    "AdviceFact",
    "AdviceFactChange",
    "AdviceRuling",
    "AdviceSection",
    "AdviceStatus",
    "AdviceSummary",
    "BrandAdvice",
    "BrandEngine",
    "BrandPerformance",
    "BrandRow",
    "BrandScope",
    "BrandSentiment",
    "BrandSentimentView",
    "BrandTally",
    "BrandTheme",
    "BrandThemes",
    "BrandTopic",
    "BrandTrend",
    "NamingOrder",
    "Polarity",
    "Priority",
    "QuestionEngine",
    "QuestionKind",
    "QuestionRow",
    "SentimentBrand",
    "SentimentReach",
    "SentimentEngine",
    "SentimentPhrase",
    "SentimentPlatform",
    "SentimentSentence",
    "SentimentSource",
    "SentimentTally",
    "SentimentTopic",
    "SourceOwner",
    "SourceRow",
    "ThemeCoverage",
    "ThemePhrase",
    "ThemeQuote",
    "ThemeRow",
    "ThemeRuling",
    "ThemeSortSummary",
    "ThemeStatus",
    "ThemeTally",
    "TrendBrand",
    "TrendCell",
    "TrendChange",
    "TrendPoint",
    "TrendScope",
    "UnreviewedBrands",
]

QuestionKind = Literal["client", "rival", "none"]
"""Which brand the question itself names. The client wins when it names both."""
SourceOwner = Literal["client", "competitor", "platform", "other"]
"""Whose site a source is. `platform` is an engine's own search or map link."""


class BrandScope(StrictModel):
    """The answers every table on the page was counted over."""

    lob: str
    brand: str
    period: str = Field(
        description="`all`, the month `YYYY-MM` or week `YYYY-Www` the runs started in, or "
        "the days `from..to`."
    )
    available_periods: list[str] = Field(
        default_factory=list, description="Months that hold a run, newest first."
    )
    available_weeks: list[str] = Field(
        default_factory=list, description="ISO weeks that hold a run, newest first."
    )
    runs: list[VisibilityRun] = Field(default_factory=list)
    engines: list[str] = Field(default_factory=list)
    topics: list[str] = Field(
        default_factory=list, description="Every topic on offer, whatever the topic filter is."
    )
    prompts: int = 0
    answers: int = 0
    empty_answers: int = Field(
        default=0, description="Answers the platform returned with no text; kept in every total."
    )
    unreadable_answers: int = Field(
        default=0,
        description="Answers stored as a cut excerpt only. A rival cannot be looked for in "
        "them, so they are in no figure.",
    )
    other_prompts: int = Field(
        default=0,
        description="Prompts with answers in this line of business that the project does not "
        "track. In no figure.",
    )
    citations: int = Field(
        default=0, description="Cited pages, once per answer, without platform links."
    )
    platform_citations: int = Field(
        default=0, description="Links to an engine's own search results or maps, once per answer."
    )


class NamingOrder(StrictModel):
    """How early a brand is named among the tracked brands of the same answer."""

    mean: float | None = Field(default=None, description="1 is named first. None if never placed.")
    placed: int = Field(default=0, description="Answers the mean is taken over.")
    first: int = Field(default=0, description="Answers naming it before every other tracked brand.")


class BrandSentiment(StrictModel):
    """The scored sentences about one brand."""

    positive: int = 0
    neutral: int = 0
    negative: int = 0
    not_about: int = Field(default=0, description="The name meant something else. In no share.")
    answers: int = Field(default=0, description="Answers holding a scored sentence about it.")
    favourable: VisibilityRate = Field(
        description="Positive sentences over all scored ones. No trials means not scored."
    )


class BrandEngine(StrictModel):
    """One brand on one platform."""

    engine: str
    named: VisibilityRate
    share: float | None = Field(default=None, description="Of this platform's mentions.")
    order: NamingOrder
    sentiment: BrandSentiment


class BrandRow(StrictModel):
    """One tracked brand over the whole scope."""

    brand: str
    owner: Literal["client", "competitor"]
    named: VisibilityRate
    share: float | None = Field(
        default=None,
        description="Answers naming it over the same count summed for every tracked brand. "
        "The shares add to 1.",
    )
    order: NamingOrder
    cited: VisibilityRate = Field(description="Answers linking one of the brand's own pages.")
    sentiment: BrandSentiment
    engines: list[BrandEngine] = Field(default_factory=list)


class UnreviewedBrands(StrictModel):
    """Names a reader found that no analyst has ruled on. In no share."""

    brands: int = 0
    mentions: int = Field(default=0, description="Answers naming each, summed over the brands.")
    answers_read: int = 0
    names: list[str] = Field(default_factory=list, description="The most widely named.")


class BrandTally(StrictModel):
    """One brand inside one question, site or page."""

    brand: str
    owner: Literal["client", "competitor"]
    answers: int = Field(description="Answers of the row naming the brand.")
    order: float | None = Field(default=None, description="Mean naming order in those answers.")
    positive: int = 0
    scored: int = Field(default=0, description="Scored sentences about it in those answers.")


class QuestionEngine(StrictModel):
    """One question on one platform."""

    engine: str
    answers: int
    outcome: Bucket
    brands: list[BrandTally] = Field(default_factory=list)


class QuestionRow(StrictModel):
    """One tracked question, pooled over its platforms."""

    prompt_id: str
    prompt: str
    topic: str
    intent: str
    names: QuestionKind
    answers: int
    client: VisibilityRate
    outcome: Bucket = Field(description="The client against the rival named most (ADR 0033).")
    settled: bool = Field(description="The two 95% ranges do not overlap.")
    top_rival: str = ""
    brands: list[BrandTally] = Field(default_factory=list)
    engines: list[QuestionEngine] = Field(default_factory=list)


class SourceRow(StrictModel):
    """A cited site, or a cited page."""

    key: str = Field(description="The domain, or the page's address without its scheme.")
    domain: str
    owner: SourceOwner
    owner_brand: str = Field(default="", description="The tracked brand whose site it is.")
    title: str = ""
    page_type: str = Field(default="", description="Pages only: the kind of page (ADR 0037).")
    pages: int = 1
    citations: int = Field(description="Its cited pages, each once per answer.")
    share: float | None = Field(
        default=None, description="Of all citations. None for a platform's own links."
    )
    answers: int
    prompts: int
    engines: list[str] = Field(default_factory=list)
    brands: list[BrandTally] = Field(
        default_factory=list, description="Brands named in the answers citing it."
    )


class BrandTopic(StrictModel):
    """One topic of the question set, split by intent."""

    topic: str
    prompts: int
    share: float = Field(description="Of the questions in scope.")
    answers: int
    client: VisibilityRate
    intents: dict[str, int] = Field(default_factory=dict, description="Questions per intent.")


class BrandPerformance(StrictModel):
    """Tracked brands, questions and sources over one set of answers."""

    scope: BrandScope
    brands: list[BrandRow] = Field(default_factory=list)
    unreviewed: UnreviewedBrands = Field(default_factory=UnreviewedBrands)
    questions: list[QuestionRow] = Field(default_factory=list)
    topics: list[BrandTopic] = Field(default_factory=list)
    domains: list[SourceRow] = Field(default_factory=list)
    pages: list[SourceRow] = Field(default_factory=list)
    platform_links: list[SourceRow] = Field(
        default_factory=list,
        description="An engine's own search and map links by kind. In no share or total.",
    )
    total_questions: int = 0
    question_outcomes: dict[str, int] = Field(
        default_factory=dict,
        description=(
            "Questions by standing, counted over all of them and not only over the "
            "rows kept, so a cut table cannot understate a count."
        ),
    )
    total_domains: int = 0
    total_pages: int = 0
    notes: list[str] = Field(default_factory=list)


# -- over time (ADR 0040) -------------------------------------------------------------


class TrendPoint(StrictModel):
    """One week or month on the time axis."""

    key: str = Field(description="`2026-W51` or `2026-12`.")
    start: date
    end: date
    runs: int = 0
    answers: int = Field(default=0, description="Zero where no run started in the period: a gap.")
    prompts: int = 0
    engines: list[str] = Field(default_factory=list)


class TrendCell(StrictModel):
    """One brand in one period, counted as the brand table counts it."""

    named: VisibilityRate
    share: float | None = Field(
        default=None, description="Its share of the period's tracked mentions."
    )
    order: NamingOrder
    cited: VisibilityRate
    favourable: VisibilityRate = Field(
        description="Positive sentences over scored ones; no trials means not scored."
    )
    critical: VisibilityRate = Field(
        description="Negative sentences over scored ones; no trials means not scored."
    )


class TrendBrand(StrictModel):
    """A tracked brand across the periods."""

    brand: str
    owner: Literal["client", "competitor"]
    named: int = Field(default=0, description="Answers naming it over all periods shown.")
    points: list[TrendCell | None] = Field(
        default_factory=list, description="One per period; null where the period is a gap."
    )


class TrendChange(StrictModel):
    """A period that was not asked what the period before it was asked."""

    index: int = Field(description="Position of the period on the time axis.")
    prompts_added: int = 0
    prompts_removed: int = 0
    engines_added: list[str] = Field(default_factory=list)
    engines_removed: list[str] = Field(default_factory=list)


class TrendScope(StrictModel):
    """What the trend was counted over."""

    lob: str
    brand: str
    grain: Literal["week", "month"]
    matched: bool = Field(
        default=False, description="Only questions answered in every period shown are counted."
    )
    engines: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    answers: int = 0
    prompts: int = 0
    unreadable_answers: int = 0


class BrandTrend(StrictModel):
    """Every tracked brand, period by period."""

    scope: TrendScope
    points: list[TrendPoint] = Field(default_factory=list)
    brands: list[TrendBrand] = Field(default_factory=list)
    changes: list[TrendChange] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


# -- themes (ADR 0041) ---------------------------------------------------------------

ThemeStatus = Literal["pending", "approved", "dismissed"]
"""`pending` until an analyst rules: the name was written by a model."""
Polarity = Literal["positive", "neutral", "negative"]


def _now() -> datetime:
    return datetime.now(UTC)


class BrandTheme(StrictModel):
    """One theme of a project, as stored."""

    project_id: str
    theme_key: str
    label: str = Field(description="The name shown. An analyst can change it.")
    proposed_label: str = Field(description="The name the model wrote, kept for the record.")
    status: ThemeStatus = "pending"
    model: str = ""
    rubric_version: str = ""
    cost_usd: float = Field(default=0.0, description="Its share of the call that proposed it.")
    created_at: datetime = Field(default_factory=_now)
    decided_by: str = ""
    decided_at: datetime | None = None


class ThemePhrase(StrictModel):
    """Where the model filed one phrase."""

    project_id: str
    phrase: str
    theme_key: str = Field(default="", description="Empty when no theme fits the phrase.")
    model: str = ""
    rubric_version: str = ""
    cost_usd: float = 0.0
    sorted_at: datetime = Field(default_factory=_now)


class ThemeSortSummary(StrictModel):
    """What one theme pass did, and what it left for the next one."""

    phrases: int = Field(default=0, description="Distinct phrases the project holds.")
    already_sorted: int = 0
    asked: int = 0
    filed: int = Field(default=0, description="Phrases the model put under a theme.")
    no_theme: int = Field(default=0, description="Phrases the model said fit no theme.")
    unsorted: int = Field(default=0, description="Asked about, with no usable reply.")
    themes_proposed: int = 0
    labels_dropped: int = Field(
        default=0, description="Proposed names the checks refused, or beyond the limit."
    )
    calls: int = 0
    spent_usd: float = 0.0
    budget_usd: float = 0.0
    held_for_budget: int = 0
    held_for_cap: int = 0
    held_for_outage: int = 0
    held_without_themes: int = Field(
        default=0, description="Not asked about: the proposing call gave no usable theme."
    )
    skipped_reason: str = ""


class ThemeRuling(StrictModel):
    """An analyst's ruling on one theme. Give exactly one kind of change."""

    status: ThemeStatus | None = None
    label: str | None = Field(default=None, max_length=80)
    merge_into: str | None = Field(
        default=None,
        max_length=64,
        description="The key of the theme that takes this one's phrases. This theme is removed.",
    )
    decided_by: str = Field(default="", max_length=80)


class ThemeTally(StrictModel):
    """The scored sentences of one theme about one brand."""

    brand: str
    owner: Literal["client", "competitor"]
    positive: int = 0
    neutral: int = 0
    negative: int = 0
    answers: int = Field(default=0, description="Answers holding one of those sentences.")


class ThemeQuote(StrictModel):
    """A stored sentence, word for word."""

    brand: str
    polarity: Polarity
    sentence: str
    engine: str
    prompt: str
    phrases: list[str] = Field(
        default_factory=list, description="The phrases that put the sentence in this theme."
    )
    answers: int = Field(default=1, description="Answers that carry this same sentence.")


class ThemeRow(StrictModel):
    """One theme over the scope."""

    theme_key: str
    label: str
    status: ThemeStatus
    phrases: int = Field(default=0, description="Distinct phrases of the scope filed here.")
    top_phrases: list[str] = Field(default_factory=list, description="The most used, first.")
    client: ThemeTally
    rivals: list[ThemeTally] = Field(
        default_factory=list, description="Rivals with a sentence in this theme, most first."
    )
    quotes: list[ThemeQuote] = Field(
        default_factory=list, description="About `quotes_for`. None for a dismissed theme."
    )


class ThemeCoverage(StrictModel):
    """How much of the scope the themes hold. Sentences are about tracked brands only."""

    sentences: int = Field(default=0, description="Scored sentences, without name mix-ups.")
    with_phrases: int = Field(default=0, description="Of them, carrying at least one phrase.")
    in_themes: int = Field(default=0, description="Of them, under a theme that is not dismissed.")
    phrases: int = Field(default=0, description="Distinct phrases on those sentences.")
    sorted: int = Field(default=0, description="Phrases under a theme that is not dismissed.")
    dismissed: int = Field(default=0, description="Phrases under a dismissed theme.")
    no_theme: int = Field(default=0, description="Phrases the model said fit no theme.")
    unsorted: int = Field(default=0, description="Phrases no pass has asked about.")


class BrandThemes(StrictModel):
    """What AI answers say about each brand, grouped into themes."""

    scope: BrandScope
    brands: list[str] = Field(default_factory=list, description="Tracked brands, client first.")
    built: bool = Field(default=False, description="False until a theme pass has run.")
    quotes_for: str = Field(default="", description="The brand the quotes are about.")
    themes: list[ThemeRow] = Field(default_factory=list)
    coverage: ThemeCoverage = Field(default_factory=ThemeCoverage)
    notes: list[str] = Field(default_factory=list)


# -- priorities and advice (ADR 0042) -------------------------------------------------

AdviceSection = Literal["performance", "drivers", "perception", "questions"]
"""The four parts of the page a priority belongs to, in the order they are listed."""
AdviceStatus = Literal["pending", "approved", "dismissed"]
"""`pending` until an analyst rules: the words were written by a model."""


class AdviceFact(StrictModel):
    """One counted statement, written by code from a figure the page prints."""

    fact_id: str = Field(description="Stable for the same figure, so a later read can compare.")
    statement: str
    brand: str = ""
    platform: str = Field(
        default="", description="The platform it is about. Empty: every platform in scope."
    )
    hits: int | None = None
    total: int | None = None
    value: float | None = Field(default=None, description="A figure that is not a count.")
    rival_sentiment: bool = Field(
        default=False,
        description="Says how a rival is described. Kept out of a client's report (ADR 0032).",
    )


class Priority(StrictModel):
    """A gap the tables show, with the counts behind it. No model writes any of it."""

    key: str = Field(description="Stable for the same kind of gap, so advice can be matched.")
    section: AdviceSection
    rank: int = Field(default=0, description="Within its section; 1 is the largest gap.")
    title: str
    size: int = Field(description="The gap, as a count a reader can find in the tables.")
    unit: Literal["answers", "sentences"]
    facts: list[AdviceFact] = Field(default_factory=list)
    unreviewed: bool = Field(
        default=False, description="Rests on a theme whose name no analyst has reviewed."
    )


class AdviceFactChange(StrictModel):
    """A fact an advice card was written from that reads differently today."""

    fact_id: str
    was: str
    now: str = Field(default="", description="Empty when the figure is no longer counted.")


class AdviceCard(StrictModel):
    """One piece of advice a model wrote from numbered facts, as stored."""

    project_id: str
    advice_id: str
    period: str
    scope_hash: str = Field(description="A fingerprint of the answers it was written from.")
    priority_key: str
    section: AdviceSection
    title: str
    body: str
    steps: list[str] = Field(default_factory=list)
    facts: list[AdviceFact] = Field(
        default_factory=list, description="The facts it cites, as they read when it was written."
    )
    status: AdviceStatus = "pending"
    model: str = ""
    rubric_version: str = ""
    cost_usd: float = 0.0
    created_at: datetime = Field(default_factory=_now)
    decided_by: str = ""
    decided_at: datetime | None = None
    current: bool = Field(
        default=True,
        description="Set on read. False when the answers in scope are not the ones it was "
        "written from.",
    )
    moved: list[AdviceFactChange] = Field(
        default_factory=list, description="Set on read: its facts that read differently today."
    )
    closed: bool = Field(
        default=False,
        description="Set on read. True when the gap it is about is no longer in the list.",
    )


class AdviceRuling(StrictModel):
    """An analyst's ruling on one advice card."""

    status: AdviceStatus
    decided_by: str = Field(default="", max_length=80)


class AdviceSummary(StrictModel):
    """What one advice pass did, and what it left for the next one."""

    priorities: int = Field(default=0, description="Priorities the pass was to write about.")
    already_written: int = 0
    asked: int = 0
    written: int = 0
    rejected: int = Field(default=0, description="Paid for and refused by the checks.")
    reasons: list[str] = Field(default_factory=list, description="Why, one line per refusal.")
    failed: int = Field(default=0, description="Calls the vendor did not answer.")
    calls: int = 0
    spent_usd: float = 0.0
    budget_usd: float = 0.0
    held_for_budget: int = 0
    held_for_outage: int = 0
    skipped_reason: str = ""


class BrandAdvice(StrictModel):
    """What to work on first, and the advice written about it."""

    scope: BrandScope
    filtered: bool = Field(
        default=False,
        description="A filter is on. Priorities follow it; advice is written for the whole "
        "period and is left out.",
    )
    scope_hash: str = ""
    priorities: list[Priority] = Field(default_factory=list)
    cards: list[AdviceCard] = Field(
        default_factory=list, description="The newest card of each priority, for this period."
    )
    notes: list[str] = Field(default_factory=list)


# -- the Sentiment tab (ADR 0044) ---------------------------------------------------


class SentimentTally(StrictModel):
    """Scored sentences about one brand in one slice, by what they say."""

    positive: int = 0
    neutral: int = 0
    negative: int = 0
    scored: int = Field(default=0, description="The three counts added up; the base of each rate.")
    answers: int = Field(default=0, description="Answers holding one of these sentences.")
    favourable: VisibilityRate = Field(description="Positive sentences over the scored ones.")
    critical: VisibilityRate = Field(description="Negative sentences over the scored ones.")
    neutral_share: float | None = Field(
        default=None, description="Neutral sentences over the scored ones; null when none are."
    )


class SentimentEngine(StrictModel):
    """One brand on one platform."""

    engine: str
    tally: SentimentTally


class SentimentBrand(StrictModel):
    """One tracked brand with at least one scored sentence."""

    brand: str
    owner: Literal["client", "competitor"]
    tally: SentimentTally
    engines: list[SentimentEngine] = Field(
        default_factory=list, description="Platforms with a scored sentence about it."
    )


class SentimentTopic(StrictModel):
    """The client's sentences in the answers to one topic's questions."""

    topic: str
    tally: SentimentTally


class SentimentPhrase(StrictModel):
    """A short phrase the judge noted in sentences about the client."""

    phrase: str
    positive: int = 0
    neutral: int = 0
    negative: int = 0
    example: str = Field(description="One sentence it was noted in, without its markup.")


class SentimentSource(StrictModel):
    """A site cited in the answers that hold a scored sentence about the client."""

    domain: str
    owner: SourceOwner
    url: str = Field(description="Its page to open first: most cited, critical answers first.")
    answers: int = Field(default=0, description="Of those answers, the ones citing it.")
    critical_answers: int = Field(
        default=0, description="Of `answers`, the ones with a negative sentence. Not a cause."
    )
    positive: int = Field(default=0, description="Positive sentences the platform linked to it.")
    neutral: int = 0
    negative: int = 0


class SentimentSentence(StrictModel):
    """One scored sentence, word for word, without its markup."""

    brand: str
    owner: Literal["client", "competitor"]
    polarity: Polarity
    sentence: str
    engine: str
    prompt_id: str
    captured_at: str
    url: str | None = Field(
        default=None, description="The page the platform linked to this sentence, where it did."
    )


class SentimentPlatform(StrictModel):
    """What one platform says about the client."""

    engine: str
    tally: SentimentTally
    phrases: list[SentimentPhrase] = Field(
        default_factory=list, description="Its most used phrases about the client."
    )
    worst: SentimentSentence | None = Field(
        default=None, description="One negative sentence, with its page where there is one."
    )


class SentimentReach(StrictModel):
    """How much of what the answers say has been read."""

    naming_client: int = Field(default=0, description="Answers naming the client.")
    scored_client: int = Field(default=0, description="Of those, with a scored sentence.")
    naming_rival: int = Field(default=0, description="Answers naming a tracked rival.")
    scored_rival: int = Field(default=0, description="Of those, with a scored rival sentence.")
    not_about: int = Field(
        default=0,
        description="The client's sentences where the name meant something else. In no figure.",
    )
    linked: int = Field(
        default=0, description="The client's sentences the platform linked to a page."
    )


class BrandSentimentView(StrictModel):
    """Everything the Sentiment tab shows, counted from stored sentences."""

    scope: BrandScope
    coverage: SentimentReach = Field(default_factory=SentimentReach)
    brands: list[SentimentBrand] = Field(
        default_factory=list, description="The client first, then rivals by scored sentences."
    )
    not_scored: list[str] = Field(
        default_factory=list, description="Tracked brands that are named and have no score."
    )
    platforms: list[SentimentPlatform] = Field(
        default_factory=list, description="The client only, one per platform sampled."
    )
    topics: list[SentimentTopic] = Field(
        default_factory=list, description="The client only, the most negative sentences first."
    )
    phrases: list[SentimentPhrase] = Field(
        default_factory=list,
        description="The client only: the most used in criticism and the most used in praise.",
    )
    total_phrases: int = 0
    sources: list[SentimentSource] = Field(default_factory=list)
    total_sources: int = 0
    sentences: list[SentimentSentence] = Field(
        default_factory=list,
        description="The client's negative sentences first, then its positive and neutral ones, "
        "then the rivals' in the same order.",
    )
    total_sentences: int = 0
    prompts: dict[str, str] = Field(
        default_factory=dict, description="The question behind each `prompt_id` listed."
    )
    notes: list[str] = Field(default_factory=list)
