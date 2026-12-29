"""Contracts for prompt research (ADR 0033).

Tracking asks "is the client in this answer". Research asks "who else is, and
where does the client stand against them". Everything here describes stored
answers; nothing in this package captures a new one.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import Field

from src.core.schemas import StrictModel
from src.integrations.schemas import Engine

__all__ = [
    "BrandCandidate",
    "BrandDecision",
    "BrandKind",
    "BrandScan",
    "BrandSighting",
    "DiscoveryResult",
    "DecisionStatus",
    "DiscoverySummary",
    "ScanStatus",
]


class BrandKind(StrEnum):
    """What the answer presents a named brand as."""

    COMPANY = "company"
    PRODUCT = "product"
    SOURCE = "source"


class ScanStatus(StrEnum):
    """What happened when one stored answer was read for brands."""

    OK = "ok"
    EMPTY = "empty"
    UNSCORED = "unscored"
    REFUSED = "refused"


class BrandSighting(StrictModel):
    """One brand one stored answer names, checked against the answer's own text.

    The extractor proposes; this row exists only when at least one of the
    spellings it returned occurs in the answer, word-bounded. `known_as` ties
    the brand to the project's own configuration: `client`, a configured
    competitor's label, or empty for a brand nobody configured.
    """

    prompt_id: str = Field(min_length=8, max_length=16)
    run_id: str = ""
    engine: Engine
    captured_at: datetime
    brand_key: str = Field(min_length=1, max_length=80, description="Normalised join key.")
    name: str = Field(min_length=1, max_length=80)
    kind: BrandKind
    as_written: list[str] = Field(min_length=1, max_length=6)
    occurrences: int = Field(ge=1)
    first_offset: int = Field(ge=0)
    order: int = Field(ge=1, description="Rank by first appearance among this answer's brands.")
    known_as: str = Field(default="", description="'client', a competitor label, or empty.")
    model: str = Field(min_length=1)
    rubric_version: str = Field(min_length=1)
    extracted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BrandScan(StrictModel):
    """That one stored answer was read for brands, and how it went.

    A row per answer, whatever happened, so coverage is countable and a second
    pass never pays for an answer the first one already read.
    """

    prompt_id: str = Field(min_length=8, max_length=16)
    run_id: str = ""
    engine: Engine
    captured_at: datetime
    text_sha1: str = Field(min_length=40, max_length=40)
    status: ScanStatus
    brands: int = Field(default=0, ge=0)
    dropped: int = Field(default=0, ge=0, description="Returned names not found in the text.")
    truncated: bool = False
    reused: bool = Field(default=False, description="Copied from an identical answer; no call.")
    cost_usd: float = Field(default=0.0, ge=0.0)
    model: str = Field(min_length=1)
    rubric_version: str = Field(min_length=1)
    scanned_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DiscoverySummary(StrictModel):
    """What one discovery pass did."""

    answers: int = 0
    scanned: int = 0
    reused: int = 0
    empty: int = 0
    unscored: int = 0
    refused: int = 0
    already_scanned: int = 0
    held_for_budget: int = 0
    held_for_cap: int = 0
    held_for_outage: int = 0
    brands: int = 0
    dropped: int = 0
    calls: int = 0
    spent_usd: float = 0.0
    budget_usd: float = 0.0
    skipped_reason: str | None = None


class DiscoveryResult(StrictModel):
    """Rows to store from one pass, with its summary."""

    scans: list[BrandScan] = Field(default_factory=list)
    sightings: list[BrandSighting] = Field(default_factory=list)
    summary: DiscoverySummary = Field(default_factory=DiscoverySummary)


class DecisionStatus(StrEnum):
    """What an analyst decided about a discovered brand."""

    RIVAL = "rival"
    IGNORED = "ignored"
    ALIAS = "alias"


class BrandDecision(StrictModel):
    """An analyst's ruling on one discovered brand, for one project.

    A brand with no ruling is pending and counts for nothing. `rival` makes it
    a competitor in research views, matched by `terms` exactly as a configured
    competitor is. `alias` folds its `terms` into `merged_into`: another
    brand's key, or `client`. `ignored` keeps it out of the candidate list.
    """

    project_id: str = Field(min_length=1)
    brand_key: str = Field(min_length=1, max_length=80)
    status: DecisionStatus
    name: str = Field(min_length=1, max_length=80)
    terms: list[str] = Field(
        default_factory=list, max_length=12, description="Spellings the matcher counts."
    )
    merged_into: str | None = Field(default=None, max_length=80)
    note: str = Field(default="", max_length=300)
    decided_by: str = Field(default="", max_length=80)
    decided_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BrandCandidate(StrictModel):
    """One discovered brand across a project's stored answers, with its ruling if any."""

    brand_key: str
    name: str
    kind: BrandKind
    kinds: dict[str, int] = Field(default_factory=dict)
    spellings: list[str] = Field(default_factory=list)
    answers: int = Field(
        ge=0, description="Stored answers the reader found it in: a floor, not a count."
    )
    answers_exact: int | None = Field(
        default=None,
        description="Answers naming the entity by exact match; set once the brand is ruled on "
        "or configured. The reader misses some mentions, so this can exceed `answers`.",
    )
    prompts: int = Field(ge=0, description="Distinct prompts whose answers the reader found it in.")
    engines: list[str] = Field(default_factory=list)
    occurrences: int = Field(ge=0)
    mean_order: float = Field(ge=0.0, description="Mean rank of first appearance; 1 is first.")
    share: float = Field(ge=0.0, le=1.0, description="answers / answers read.")
    share_low: float = Field(ge=0.0, le=1.0)
    share_high: float = Field(ge=0.0, le=1.0)
    known_as: str = ""
    status: str = Field(default="pending", pattern="^(pending|rival|ignored|alias|configured)$")
    merged_into: str | None = None


class PromptDecisionStatus(StrEnum):
    """An analyst's ruling on a prompt the stored pages suggested."""

    TRACK = "track"
    DISMISSED = "dismissed"


class PromptDecision(StrictModel):
    """An analyst's ruling on one harvested prompt, for one project (ADR 0035).

    A candidate with no ruling is pending. `track` records that the analyst
    wants it in the tracked set; it adds nothing to the project by itself,
    because adding a prompt changes what every later run costs. `dismissed`
    keeps it out of the pending list. The ruling is stored under the
    candidate's variant key, so a second wording of the same question found
    later is already ruled on.
    """

    project_id: str = Field(min_length=1)
    prompt_key: str = Field(min_length=1, max_length=400)
    status: PromptDecisionStatus
    text: str = Field(min_length=3, max_length=300)
    note: str = Field(default="", max_length=300)
    decided_by: str = Field(default="", max_length=80)
    decided_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
