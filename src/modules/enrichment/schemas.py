"""Contracts for stored vendor figures (ADR 0034).

Every figure here is a vendor's estimate with the date it was fetched. Two
outcomes are stored, because they mean different things on a page: `ok` (the
vendor has a figure) and `no_data` (the vendor was asked and has none). A
keyword or domain with no row at all is a third state, "nobody has asked", and
that one is never written down.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field

from src.core.schemas import StrictModel

__all__ = [
    "DomainTraffic",
    "KeywordVolume",
    "LookupOutcome",
    "PageReadSummary",
    "PageReading",
    "PassSummary",
    "PromptKeyword",
    "PromptRef",
    "ReadingStatus",
    "Resolved",
    "VolumeSource",
]


class LookupOutcome(StrEnum):
    """What the vendor answered."""

    OK = "ok"
    NO_DATA = "no_data"


class KeywordVolume(StrictModel):
    """Monthly searches for one keyword in one regional database."""

    keyword: str = Field(min_length=1, description="The phrase exactly as it was looked up.")
    database: str = Field(min_length=2, max_length=5)
    status: LookupOutcome
    search_volume: int = Field(default=0, ge=0)
    cpc: float = Field(default=0.0, ge=0.0)
    competition: float = Field(default=0.0, ge=0.0, le=1.0)
    fetched_at: datetime


class DomainTraffic(StrictModel):
    """Organic search totals for one domain in one regional database."""

    domain: str = Field(min_length=1)
    database: str = Field(min_length=2, max_length=5)
    status: LookupOutcome
    organic_traffic: int = Field(default=0, ge=0)
    organic_keywords: int = Field(default=0, ge=0)
    rank: int = Field(default=0, ge=0)
    fetched_at: datetime


class PromptKeyword(StrictModel):
    """An analyst's ruling on which keyword a prompt's demand belongs to."""

    prompt_id: str = Field(min_length=1)
    keyword: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=500)
    decided_by: str = Field(default="", max_length=120)
    decided_at: datetime


VolumeSource = Literal["", "mapped", "pipeline", "prompt", "seed"]
"""Where a prompt's volume comes from.

* `mapped`: the keyword an analyst assigned to the prompt.
* `pipeline`: the volume the prompt pipeline stored when it generated the
  prompt from a researched keyword.
* `prompt`: the prompt's own text, looked up as a keyword.
* `seed`: the prompt's core keyword, which other prompts may share.
"""


@dataclass(frozen=True)
class PromptRef:
    """What resolving a prompt's keyword needs to know about it."""

    prompt_id: str
    prompt_text: str
    core_keyword: str = ""
    stored_volume: int = 0


@dataclass(frozen=True)
class Resolved:
    """The keyword behind a prompt, and what is on file for it."""

    keyword: str
    source: VolumeSource
    status: Literal["known", "no_data", "not_looked_up"]
    search_volume: int | None = None
    fetched_at: datetime | None = None


class PassSummary(StrictModel):
    """What one enrichment pass did, and what it left."""

    kind: Literal["volumes", "traffic"]
    database: str
    wanted: int = Field(description="Lookups the pass could have needed, worst case.")
    looked_up: int = 0
    found: int = 0
    no_data: int = 0
    reused: int = Field(default=0, description="Answered from a stored figure still in date.")
    errors: int = 0
    units: int = Field(default=0, description="Semrush units billed by this pass.")
    max_units: int = 0
    stopped: Literal["", "budget", "errors"] = Field(
        default="", description="Why the pass ended early; empty when it finished."
    )
    remaining: int = Field(default=0, description="Lookups still wanted after the pass.")
    last_error: str = ""


class ReadingStatus(StrEnum):
    """How one paid reading of a cited page ended (ADR 0037)."""

    OK = "ok"
    UNDETERMINED = "undetermined"
    """The reader was asked and could not tell from the address and title."""
    UNSCORED = "unscored"
    """The call failed, or the reply left the page out. It will be asked again."""
    REFUSED = "refused"


class PageReading(StrictModel):
    """What the paid reader said about one cited page."""

    page_key: str = Field(min_length=1, description="Host and path, as the overview keys a page.")
    page_type: str = Field(default="", description="A `PageType` value when `status` is ok.")
    status: ReadingStatus
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    title: str = Field(default="", max_length=300, description="The title the reader was shown.")
    model: str
    rubric_version: str
    cost_usd: float = Field(default=0.0, ge=0.0, description="This page's share of its call.")
    read_at: datetime


class PageReadSummary(StrictModel):
    """What one reading pass did, and what it left."""

    wanted: int = Field(description="Cited pages the rules cannot file.")
    already_read: int = Field(default=0, description="Of those, settled by an earlier pass.")
    asked: int = Field(default=0, description="Pages sent to the reader in this pass.")
    filed: int = 0
    undetermined: int = 0
    unscored: int = 0
    refused: int = 0
    calls: int = 0
    spent_usd: float = 0.0
    budget_usd: float = 0.0
    held_for_budget: int = Field(default=0, description="Pages left because of the dollar cap.")
    held_for_cap: int = Field(default=0, description="Pages left because of the page cap.")
    held_for_outage: int = Field(default=0, description="Pages left after repeated failures.")
    skipped_reason: str = ""
