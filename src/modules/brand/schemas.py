"""What the brand performance view returns (ADR 0039)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from src.core.schemas import StrictModel
from src.modules.reporting.visibility import VisibilityRate, VisibilityRun
from src.modules.research.matrix import Bucket

__all__ = [
    "BrandEngine",
    "BrandPerformance",
    "BrandRow",
    "BrandScope",
    "BrandSentiment",
    "BrandTally",
    "BrandTopic",
    "NamingOrder",
    "QuestionEngine",
    "QuestionKind",
    "QuestionRow",
    "SourceOwner",
    "SourceRow",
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
    period: str = Field(description="`all`, or the month `YYYY-MM` the runs fall in.")
    available_periods: list[str] = Field(default_factory=list)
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
    total_domains: int = 0
    total_pages: int = 0
    notes: list[str] = Field(default_factory=list)
