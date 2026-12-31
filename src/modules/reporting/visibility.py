"""The visibility overview: every stored answer in a scope, rolled up once (ADR 0034).

The workbook answers "what happened on each prompt". This answers the question a
client asks first: across everything tracked, how often does the brand appear,
on which platform, beside which sources, and where is it absent while a rival is
present. It is the engine's own version of the overview page the commercial
trackers lead with, built from answers already stored and with three
differences that are deliberate:

* **The headline is a plain rate with its interval.** "Named in 137 of 300
  answers, 46% (40-51%)" can be checked against the Answers sheet. A 0-100
  composite cannot, and the vendors that publish one give no weights.
* **Opportunity lists are ordered by how often something was cited**, never by
  the size of the site or the number of brands in the answer. Both orderings
  put irrelevant rows first in the report this was modelled on.
* **Branded prompts are reported apart.** A prompt that contains the brand name
  lifts the rate without showing any competitive reach.

Answers are read through the workbook's own readers (`collect`, `_citations`,
`_snippets`) rather than a second query, because a page, a sheet and a PDF that
disagree about the same brand is the failure ADR 0029 was written to prevent.
Two rules are this module's own, and both only ever add to what was stored:

* **Named** is the verdict stored at capture, or today's matcher finding the
  brand in the stored text, read as research reads it: link addresses removed,
  so a brand that appears only inside a URL was linked, not named. The matcher
  learned that `Flynn\u2019s` is `Flynn's` after seven answers had been stored
  as silent (ADR 0033); the text recovers them. Captures older than the
  `answer_text` column have no text to re-read and keep their stored verdict.
  How many answers the text recovered is reported, so the gap between this page
  and a sheet is a number, not a puzzle.
* **Cited** compares the link's own host with the configured domains after
  both are normalised, so a project that lists `https://www.brand.com/` or a
  subdomain it alone owns (`brand.substack.com`) is still counted.

Enrichment that costs money (every brand in an answer, search volume, organic
traffic) is read from its own tables when present and is `None` when it is not:
an absent figure is shown as absent, never as zero. Nothing here starts a paid
pass; `Enrichment` only carries what an owner's pass already stored.

Search volume belongs to a keyword, not to a prompt, and several prompts can
resolve to one keyword (`src/modules/enrichment/keywords.py`). Every total here
counts a keyword once: fifty questions imported under `mass spectrometry` are
one market's demand, not fifty. "AI-adjusted volume" is that search volume times
a published per-platform ratio, and "audience" is the same figure times the
share of answers that name the brand. Both are models that order demand. They
are labelled as estimates wherever they are shown.

Rivals are the project's configured competitors plus the discovered brands an
analyst accepted (ADR 0033). A discovered brand nobody has ruled on is listed,
with how often it appears where the client does not, and moves no other figure.

Every citation is also filed by the kind of page it points at (ADR 0037): a
product page, a comparison, a paper, a business listing. The rules in
`enrichment.page_types` read the address and the title and cost nothing; a
page they cannot place takes the verdict a paid reader stored for it, and is
reported as not classified when there is none. The mix is given for the
client's own pages, for each rival's, and for everybody else's, because "what
do the engines cite" and "what of ours do they cite" are different questions.
A rival's site is one of its configured domains, or a site whose name is the
rival's name run together (`thermofisher.com` for an accepted "Thermo
Fisher"), which is how research recognises an accepted brand's site too.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence, Set
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final, Literal, NamedTuple
from urllib.parse import parse_qsl, urlencode, urlsplit

from pydantic import Field

from src.core.domains import normalize_domain, registrable_domain, unwrap_redirect
from src.core.schemas import StrictModel
from src.core.stats import wilson_interval
from src.integrations.schemas import Engine
from src.modules.crawler_logs.normalise import url_key_from_url
from src.modules.enrichment.keywords import lookup_phrase, resolve
from src.modules.enrichment.page_types import PAGE_TYPE_LABELS, PageType, classify_page
from src.modules.enrichment.schemas import (
    DomainTraffic,
    KeywordVolume,
    LookupOutcome,
    PromptRef,
    Resolved,
    VolumeSource,
)
from src.modules.prompt_tracking.mentions import CLIENT, detect_mentions
from src.modules.prompt_tracking.schemas import ClientProfile

# The workbook's private readers are imported on purpose: see the module docstring.
from src.modules.reporting.workbook import (
    NOT_ABOUT,
    _as_utc,
    _citations,
    _loads,
    _snippets,
    collect,
    load_judgements,
    resolve_runs,
)
from src.modules.research.brands import SampleKey, brand_key, clean_text
from src.modules.research.matrix import entities_for
from src.modules.research.schemas import BrandDecision, BrandKind, BrandSighting, DecisionStatus
from src.modules.research.volume import RATIOS_SOURCE, ai_adjusted_volume

__all__ = [
    "DEFAULT_ROW_LIMIT",
    "PERIOD_ALL",
    "PERIOD_LATEST",
    "UNCLASSIFIED",
    "Enrichment",
    "UnfiledPage",
    "VisibilityBrand",
    "VisibilityCitationMix",
    "VisibilityEnrichment",
    "VisibilityHeadline",
    "VisibilityPage",
    "VisibilityPageType",
    "VisibilityPlatform",
    "VisibilityPrompt",
    "VisibilityRate",
    "VisibilityRun",
    "VisibilitySource",
    "VisibilityTopic",
    "VisibilityCounters",
    "VisibilityOverview",
    "VisibilityScope",
    "build_overview",
    "citation_mix_for_runs",
    "page_key",
    "run_months",
    "unfiled_pages",
]

PERIOD_LATEST: Final = "latest"
PERIOD_ALL: Final = "all"
_PERIOD: Final = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_NO_TOPIC: Final = "(no section)"
_BRANDED: Final = "BRANDED"
_MAX_RUNS: Final = 500
DEFAULT_ROW_LIMIT: Final = 200
_SMALL_SAMPLE: Final = 30

# Query parameters that say where a click came from, not which page it reached.
# Chosen from the stored citations, not from a generic list: 4,999 of 6,615
# stored query strings were `utm_source` alone. `v`, `q`, `id` and `page` name
# the page and are kept, so two YouTube videos stay two pages.
_TRACKING_PREFIXES: Final = ("utm_",)
_TRACKING_KEYS: Final = frozenset(
    {
        "gclid",
        "gbraid",
        "wbraid",
        "fbclid",
        "msclkid",
        "msockid",
        "dclid",
        "yclid",
        "srsltid",
        "mc_cid",
        "mc_eid",
        "_hsenc",
        "_hsmi",
        "igshid",
        "ved",
        "usg",
        "sa",
        "y_source",
    }
)
_SEARCH_ENGINE_DOMAINS: Final = frozenset({"google.com", "bing.com", "duckduckgo.com"})
SourceKind = Literal["client", "competitor", "search_engine", "other"]
OwnerKind = Literal["all", "client", "competitor", "third_party"]
UNCLASSIFIED: Final = "unclassified"
"""A page neither the rules nor a stored reading could place. Never folded into "other"."""
_UNCLASSIFIED_LABEL: Final = "Not classified"
_MIX_EXAMPLES: Final = 3
_SQUASH: Final = re.compile(r"[^a-z0-9]")
_MIN_SITE_NAME: Final = 5
"""Shortest brand name trusted as a site's name. Shorter ones collide with words."""
_UNCLASSIFIED_NOTE_SHARE: Final = 0.1
LookupStatus = Literal["known", "no_data", "not_looked_up"]
"""A vendor figure is on file, the vendor has none, or nobody has asked yet."""


# -- response models ----------------------------------------------------------


class VisibilityRate(StrictModel):
    """A pooled count and its Wilson 95% interval.

    `rate` is `None` with no trials, and the bounds are `None` below two trials:
    one answer is not a sample of anything (the workbook's rule, ADR 0029).
    """

    hits: int = Field(ge=0)
    total: int = Field(ge=0)
    rate: float | None = None
    low: float | None = None
    high: float | None = None


class VisibilityRun(StrictModel):
    """One run inside the scope."""

    run_id: str
    started_at: datetime


class VisibilityScope(StrictModel):
    """What the figures were computed over."""

    lob: str
    brand: str
    period: str = Field(description="`all`, or the month `YYYY-MM` the runs fall in.")
    available_periods: list[str] = Field(
        default_factory=list, description="Months that hold at least one run, newest first."
    )
    runs: list[VisibilityRun] = Field(default_factory=list)
    engines: list[str] = Field(default_factory=list)
    prompts: int = 0
    branded_prompts: int = 0
    pairs: int = Field(default=0, description="Prompt x platform pairs with at least one answer.")
    answers: int = 0
    empty_answers: int = Field(
        default=0, description="Answers the platform returned with no text; kept in every total."
    )
    collapsed: int = Field(
        default=0, description="Byte-identical repeats of an answer, counted once (ADR 0029)."
    )
    unanswered_pairs: int = Field(
        default=0,
        description="Pairs a run planned that hold no stored answer. In no rate; named so a "
        "platform that failed is not read as a platform that was never asked.",
    )
    recovered_mentions: int = Field(
        default=0,
        description="Answers whose text names the brand though the row stored at capture "
        "says it does not. Counted as named here; a workbook still shows the stored verdict.",
    )


class VisibilityHeadline(StrictModel):
    """The tiles at the top of the page."""

    visibility: VisibilityRate = Field(description="Answers that name the brand.")
    visibility_mean_of_platforms: float | None = Field(
        default=None,
        description="Plain mean of the per-platform rates, the way Semrush totals its score. "
        "Shown beside the pooled rate so a reader can see when the two differ.",
    )
    non_branded_visibility: VisibilityRate | None = Field(
        default=None, description="The same rate over prompts that do not contain the brand."
    )
    mention_pairs: int = Field(description="Pairs where at least one answer names the brand.")
    citations: VisibilityRate = Field(description="Answers that link a client domain.")
    citation_pairs: int = Field(description="Pairs where at least one answer links the client.")
    cited_without_mention: int = Field(
        description="Answers that link the client and never name it in the text."
    )
    cited_pages: int = Field(description="Distinct client pages linked.")
    search_volume: int | None = Field(
        default=None,
        description="Monthly searches, summed over the distinct keywords behind the prompts. "
        "None when no prompt has a volume on file.",
    )
    volume_keywords: int = Field(default=0, description="Distinct keywords that sum is taken over.")
    ai_volume: int | None = Field(
        default=None,
        description="AI-adjusted search volume: each keyword's monthly searches times the "
        "published ratio for each platform it was tracked on, a keyword counted once per "
        "platform. An estimate that orders demand, not a count of prompts typed.",
    )
    audience: int | None = Field(
        default=None,
        description="The same estimate weighted by the share of answers that name the brand "
        "for that keyword on that platform.",
    )


class VisibilityPlatform(StrictModel):
    """One platform's share of the headline."""

    engine: str
    answers: int
    empty_answers: int = 0
    visibility: VisibilityRate
    mention_pairs: int
    share_of_mentions: float | None = Field(
        default=None, description="This platform's answers naming the brand over all that do."
    )
    citations: VisibilityRate
    cited_pages: int
    cited_pages_share: float | None = Field(
        default=None,
        description="This platform's distinct client pages over all distinct client pages. "
        "Shares overlap, so they do not add to 1.",
    )
    ai_volume: int | None = Field(
        default=None, description="AI-adjusted search volume on this platform alone."
    )
    audience: int | None = None


class VisibilityTopic(StrictModel):
    """One section of the prompt set."""

    topic: str
    prompts: int
    answers: int
    visibility: VisibilityRate
    mention_pairs: int
    citations: VisibilityRate
    intents: dict[str, int] = Field(
        default_factory=dict, description="Prompts per search intent in this section."
    )
    opportunity_pairs: int = Field(
        default=0, description="Pairs where a rival is present and the brand is absent."
    )
    opportunity_prompts: int = 0
    rivals: list[str] = Field(
        default_factory=list, description="Rivals present in the opportunity pairs."
    )
    brands: int | None = Field(
        default=None,
        description="Distinct brands named across this section's answers that were read for "
        "brands; None when none has been read.",
    )
    search_volume: int | None = Field(
        default=None, description="Monthly searches, summed over the section's distinct keywords."
    )
    ai_volume: int | None = None
    audience: int | None = None
    volume_prompts: int = Field(default=0, description="Prompts here with a volume on file.")
    volume_keywords: int = Field(default=0, description="Distinct keywords behind that volume.")
    shared_keywords: int = Field(
        default=0,
        description="How many of those keywords another section's prompts also resolve to. "
        "Their volume is in both sections' totals and once in the headline.",
    )


class VisibilityPrompt(StrictModel):
    """One prompt on one platform."""

    prompt_id: str
    prompt: str
    engine: str
    topic: str
    intent: str = ""
    branded: bool = False
    answers: int
    mentioned_answers: int
    cited_answers: int
    sources: int = Field(description="Distinct domains cited across this pair's answers.")
    urls: int = Field(description="Distinct pages cited across this pair's answers.")
    rivals: list[str] = Field(
        default_factory=list,
        description="Configured and accepted rivals named or linked in the answers.",
    )
    brands: int | None = Field(
        default=None,
        description="Distinct brands named across this pair's answers that were read for "
        "brands; None when none has been read.",
    )
    search_volume: int | None = Field(
        default=None, description="Monthly searches for the keyword behind the prompt."
    )
    ai_volume: int | None = Field(
        default=None, description="That volume times the published ratio for this platform."
    )
    volume_status: LookupStatus = "not_looked_up"
    volume_keyword: str = Field(default="", description="The keyword the volume belongs to.")
    volume_source: VolumeSource = Field(
        default="",
        description="Why that keyword: `mapped` by an analyst, stored by the prompt `pipeline`, "
        "the `prompt` text itself, or the `seed` keyword the prompt was imported under.",
    )
    volume_shared: int = Field(
        default=0,
        description="Prompts in scope whose volume is this same keyword's. Above 1, the volume "
        "is the keyword's and not this prompt's own.",
    )


class VisibilitySource(StrictModel):
    """One cited domain."""

    domain: str
    kind: SourceKind = "other"
    answers: int = Field(description="Answers in this table's universe that cite the domain.")
    prompts: int
    urls: int
    rivals: list[str] = Field(
        default_factory=list, description="Rivals named in the answers that cite it."
    )
    rival_answers: int = Field(default=0, description="How many of those answers name a rival.")
    organic_traffic: int | None = Field(
        default=None, description="Estimated monthly organic visits to the domain (Semrush)."
    )
    organic_keywords: int | None = None
    traffic_status: LookupStatus = "not_looked_up"


class VisibilityPage(StrictModel):
    """One client page."""

    url: str = Field(description="Host and path, with tracking parameters removed.")
    prompts: int
    answers: int
    engines: list[str] = Field(default_factory=list)
    page_type: str = Field(
        default=UNCLASSIFIED, description="The kind of page it is, or `unclassified`."
    )


class VisibilityPageType(StrictModel):
    """One kind of page among one owner's citations."""

    page_type: str = Field(description="A page type, or `unclassified`.")
    label: str
    citations: int = Field(description="Links to pages of this kind, a page once per answer.")
    pages: int = Field(description="Distinct pages of this kind.")
    share: float = Field(description="`citations` over all of this owner's citations.")
    examples: list[str] = Field(
        default_factory=list, description="Its most cited pages, so the label can be checked."
    )


class VisibilityCitationMix(StrictModel):
    """What kinds of page one owner's citations point at."""

    owner: OwnerKind
    name: str = Field(description="The brand, a rival, or the group's own name.")
    citations: int = Field(description="Links to this owner's pages, a page once per answer.")
    pages: int = Field(description="Distinct pages cited.")
    answers: int = Field(description="Answers citing at least one of them.")
    types: list[VisibilityPageType] = Field(
        default_factory=list,
        description="Most cited kind first; `unclassified` last. Shares add up to 1.",
    )


class VisibilitySentiment(StrictModel):
    """How the answers describe one brand, from the sentences a judge model has scored."""

    brand: str
    owner: Literal["client", "competitor"]
    positive: int = 0
    neutral: int = 0
    negative: int = 0
    not_about: int = Field(
        default=0,
        description="Sentences where the name meant something else. They are in no share.",
    )
    sentences: int = Field(
        default=0, description="Sentences scored about the brand: the three counts added up."
    )
    negative_share: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="`negative` over `sentences`, pooled. None when none is about the brand.",
    )
    neutral_share: float | None = Field(
        default=None, ge=0.0, le=1.0, description="`neutral` over `sentences`, on the same terms."
    )
    positive_share: float | None = Field(
        default=None, ge=0.0, le=1.0, description="`positive` over `sentences`, on the same terms."
    )
    answers: int = Field(default=0, description="Answers holding at least one such sentence.")


class VisibilityBrand(StrictModel):
    """One brand the answers name that the project does not list as a competitor."""

    brand_key: str
    name: str
    kind: str = Field(description="company or product, as the answers present it.")
    status: str = Field(description="pending, or rival once an analyst has accepted it.")
    answers: VisibilityRate = Field(
        description="Answers naming it, over the answers read for brands."
    )
    prompts: int
    engines: list[str] = Field(default_factory=list)
    absent_answers: int = Field(
        default=0, description="Answers naming it in which the client is neither named nor linked."
    )
    mean_order: float = Field(
        default=0.0, description="Mean rank of first appearance among an answer's brands."
    )


class VisibilityEnrichment(StrictModel):
    """How much of the scope each paid enrichment has reached. Zero means not run."""

    answers_read: int = Field(default=0, description="Answers in scope read for brands.")
    answers_readable: int = Field(default=0, description="Answers in scope that have text.")
    volume_known: int = Field(default=0, description="Prompts with a search volume on file.")
    volume_no_data: int = Field(default=0, description="Prompts the vendor has no volume for.")
    volume_pending: int = Field(default=0, description="Prompts nobody has looked up.")
    traffic_known: int = Field(default=0, description="Cited domains with traffic on file.")
    traffic_no_data: int = 0
    traffic_pending: int = 0
    volume_as_of: datetime | None = Field(
        default=None, description="When the oldest search volume in use was fetched."
    )
    traffic_as_of: datetime | None = Field(
        default=None, description="When the oldest traffic figure in use was fetched."
    )
    database: str = Field(
        default="", description="The Semrush regional database both are read from."
    )
    shared_volume_prompts: int = Field(
        default=0,
        description="Prompts whose volume is a keyword that another prompt in scope shares.",
    )
    pages_cited: int = Field(default=0, description="Distinct pages cited in scope.")
    pages_by_rule: int = Field(
        default=0, description="Of those, pages the address and title classify."
    )
    pages_by_reader: int = Field(
        default=0, description="Pages classified by a stored reading of the paid reader."
    )
    pages_unclassified: int = Field(default=0, description="Pages nothing has classified.")
    answers_naming: int = Field(
        default=0, description="Answers in scope that name the brand or a rival."
    )
    answers_scored: int = Field(
        default=0, description="Answers in scope with a sentence scored for sentiment."
    )


class VisibilityCounters(StrictModel):
    """True totals behind each table, which may itself be cut at the row limit."""

    performing_topics: int = 0
    topic_opportunities: int = 0
    open_field_topics: int = Field(
        default=0,
        description="Sections where no answer names the brand and no rival is present. "
        "They are in neither topic table.",
    )
    performing_prompts: int = 0
    prompt_opportunities: int = 0
    open_field_pairs: int = Field(
        default=0, description="Pairs with answers where neither the brand nor a rival appears."
    )
    cited_sources: int = 0
    source_opportunities: int = 0
    cited_pages: int = 0
    discovered_brands: int = 0


class VisibilityOverview(StrictModel):
    """Everything the Visibility page shows, from one pass over the stored answers."""

    scope: VisibilityScope
    headline: VisibilityHeadline
    platforms: list[VisibilityPlatform] = Field(default_factory=list)
    performing_topics: list[VisibilityTopic] = Field(default_factory=list)
    topic_opportunities: list[VisibilityTopic] = Field(default_factory=list)
    performing_prompts: list[VisibilityPrompt] = Field(default_factory=list)
    prompt_opportunities: list[VisibilityPrompt] = Field(default_factory=list)
    cited_sources: list[VisibilitySource] = Field(default_factory=list)
    source_opportunities: list[VisibilitySource] = Field(default_factory=list)
    cited_pages: list[VisibilityPage] = Field(default_factory=list)
    citation_mix: list[VisibilityCitationMix] = Field(
        default_factory=list,
        description="Kinds of page cited: all citations, the brand's, each rival's, the rest.",
    )
    sentiment: list[VisibilitySentiment] = Field(
        default_factory=list,
        description="Scored sentences per brand: the client first, then rivals by sentences.",
    )
    discovered_brands: list[VisibilityBrand] = Field(
        default_factory=list,
        description="Brands the answers name that nobody configured, most widely named first.",
    )
    enrichment: VisibilityEnrichment = Field(default_factory=VisibilityEnrichment)
    counters: VisibilityCounters = Field(default_factory=VisibilityCounters)
    notes: list[str] = Field(
        default_factory=list,
        description="Things a reader must know before quoting a figure from this scope.",
    )


# -- helpers ------------------------------------------------------------------


def _rate(hits: int, total: int) -> VisibilityRate:
    """Counts as a `VisibilityRate`; no band below two trials."""
    if total <= 0:
        return VisibilityRate(hits=0, total=0)
    band = wilson_interval(hits, total) if total >= 2 else None
    return VisibilityRate(
        hits=hits,
        total=total,
        rate=round(hits / total, 4),
        low=band[0] if band else None,
        high=band[1] if band else None,
    )


def _is_tracking(key: str) -> bool:
    lowered = key.lower()
    return lowered in _TRACKING_KEYS or lowered.startswith(_TRACKING_PREFIXES)


def page_key(url: str) -> str:
    """One key per cited page: `host/path`, plus any query that names the page.

    Host and path are canonicalised exactly as the crawler-log join does
    (`url_key_from_url`), so a cited page lines up with the log line of the bot
    that fetched it. The query is kept when it is not tracking, sorted, because
    `youtube.com/watch?v=a` and `?v=b` are two pages while `?utm_source=openai`
    is the same page clicked from somewhere else. Fragments are dropped. A
    string that cannot be parsed is returned trimmed rather than raised on: one
    malformed link must not take a client's page down.
    """
    candidate = url.strip()
    if not candidate:
        return ""
    if "://" not in candidate:
        candidate = f"https://{candidate.lstrip('/')}"
    try:
        parts = urlsplit(candidate)
        base = url_key_from_url(candidate)
        kept = sorted(
            (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _is_tracking(k)
        )
    except ValueError:
        return url.strip()
    return f"{base}?{urlencode(kept)}" if kept else base


def run_months(conn: sqlite3.Connection, lob: str) -> list[str]:
    """Months (`YYYY-MM`, UTC) that hold at least one run of `lob`, newest first."""
    rows = conn.execute("SELECT started_at FROM runs WHERE lob = ?", (lob,)).fetchall()
    stamps = (_as_utc(str(row[0])) for row in rows)
    # `_as_utc` answers an unreadable stamp with year 1; such a run has no month.
    return sorted({stamp.strftime("%Y-%m") for stamp in stamps if stamp.year > 1}, reverse=True)


def _month_bounds(month: str) -> tuple[datetime, datetime]:
    year, mon = int(month[:4]), int(month[5:7])
    start = datetime(year, mon, 1, tzinfo=UTC)
    end = datetime(year + (mon == 12), mon % 12 + 1, 1, tzinfo=UTC)
    return start, end


def _resolve_scope(
    conn: sqlite3.Connection, lob: str, period: str | None
) -> tuple[list[tuple[str, datetime]], str, list[str]]:
    """Runs in the period, the period's own name, and every period on offer.

    The default is the newest month that holds a run, pooled. One run alone (the
    workbook's default) would show a project captured one platform per run as a
    single platform; every run ever would mix captures taken months apart.
    """
    months = run_months(conn, lob)
    wanted = (period or PERIOD_LATEST).strip().lower()
    if wanted == PERIOD_ALL:
        runs = resolve_runs(
            conn,
            lob,
            date_from=datetime.min.replace(tzinfo=UTC),
            date_to=datetime.max.replace(tzinfo=UTC),
            limit=_MAX_RUNS,
        )
        return runs, PERIOD_ALL, months
    if wanted == PERIOD_LATEST:
        if not months:
            return [], PERIOD_LATEST, months
        wanted = months[0]
    if not _PERIOD.match(wanted):
        msg = f"period must be 'latest', 'all' or a month like 2026-12; got {period!r}"
        raise ValueError(msg)
    start, end = _month_bounds(wanted)
    in_month = [
        row
        for row in resolve_runs(conn, lob, date_from=start, date_to=end, limit=_MAX_RUNS)
        if row[1] < end
    ]
    return in_month, wanted, months


@dataclass(frozen=True)
class _Profile:
    """The project's brand and rivals, normalised once for every answer."""

    client: ClientProfile
    client_domains: tuple[str, ...]
    rival_domains: dict[str, str]
    """Normalised competitor domain -> the label it is shown under."""
    labels: dict[str, str]
    """Lower-cased stored entity -> the label it is shown under."""
    rival_sites: dict[str, str]
    """A rival's name run together -> its label: `thermofisher` -> "Thermo Fisher Scientific"."""

    def label(self, entity: str) -> str:
        """A stored rival entity (a name, or a bare domain) as the page shows it."""
        return self.labels.get(entity.lower().lstrip("."), entity)

    def rival_owning(self, url: str, domain: str) -> str:
        """The rival this link belongs to, or an empty string.

        A configured domain decides first. Failing that, the site's own name is
        compared with every rival's name run together, which is the only way an
        accepted brand (it has a name and no domain on file) can own a page.
        The client's own sites are never handed to a rival this way.
        """
        configured = next(
            (label for owned, label in self.rival_domains.items() if _owns(url, domain, (owned,))),
            "",
        )
        if configured or not self.rival_sites or _owns(url, domain, self.client_domains):
            return configured
        site = registrable_domain(url) or domain
        return self.rival_sites.get(_SQUASH.sub("", site.split(".")[0].lower()), "")


def _owns(url: str, domain: str, configured: tuple[str, ...]) -> bool:
    """True when the link sits on one of `configured`, or on a subdomain of one.

    The link's own host is compared, not only its registrable domain: a client
    that owns `brand.substack.com` does not own `substack.com`, and one that
    lists `www.brand.com` still owns `brand.com/pricing`.
    """
    host = normalize_domain(url)
    return any(
        host == owned or host.endswith("." + owned) or (not host and domain == owned)
        for owned in configured
    )


def _rival_names(client: ClientProfile) -> dict[str, str]:
    """Competitor domain -> the name it is shown under.

    The workbook zips the two lists, which is right when they are parallel and
    wrong when a project lists three domains and ten names (company names and
    product lines together): the zip would label `shimadzu.com` "Xevo". So the
    zip is trusted only when the lengths agree. Otherwise a domain takes the
    name that is, or contains as a whole word, its own first label
    (`waters.com` -> "Waters Corporation"), and keeps its domain when none does.
    """
    domains = [d for d in (normalize_domain(raw) for raw in client.competitor_domains) if d]
    names = list(client.competitor_names)
    if len(names) == len(domains):
        return dict(zip(domains, names, strict=True))
    out: dict[str, str] = {}
    for domain in domains:
        first = domain.split(".")[0]
        exact = [n for n in names if n.lower() == first]
        partial = [n for n in names if first in re.split(r"[^a-z0-9]+", n.lower())]
        out[domain] = (exact or partial or [domain])[0]
    return out


def _profile(client: ClientProfile, decisions: Sequence[BrandDecision]) -> _Profile:
    """The matcher's view of the project: its own terms plus what an analyst ruled.

    An accepted brand is matched exactly as a configured competitor is, and an
    alias ruling folds its spellings into the brand it names, the client
    included. `entities_for` does the folding so this page and the research
    views cannot count a ruling differently.
    """
    rival_domains = _rival_names(client)
    labels = dict(rival_domains)
    own = {term.casefold() for term in client.brand_terms()}
    own_sites = {_SQUASH.sub("", brand_key(term)) for term in client.brand_terms()}
    aliases = list(client.aliases)
    names: list[str] = []
    sites: dict[str, str] = {}
    for entity in entities_for(client, decisions):
        if entity.origin == "client":
            aliases.extend(term for term in entity.terms if term.casefold() not in own)
            own_sites.update(_SQUASH.sub("", brand_key(term)) for term in entity.terms)
            continue
        labels.setdefault(entity.label.lower(), entity.label)
        for term in entity.terms:
            names.append(term)
            labels.setdefault(term.lower(), entity.label)
        for text in (entity.label, *entity.terms):
            squashed = _SQUASH.sub("", brand_key(text))
            if len(squashed) >= _MIN_SITE_NAME:
                sites.setdefault(squashed, labels.get(entity.label.lower(), entity.label))
    return _Profile(
        client=client.model_copy(update={"aliases": aliases, "competitor_names": names}),
        client_domains=tuple(d for d in (normalize_domain(raw) for raw in client.domains) if d),
        rival_domains=rival_domains,
        labels=labels,
        # A name the client also answers to is the client's site, whoever else uses it.
        rival_sites={name: label for name, label in sites.items() if name not in own_sites},
    )


@dataclass(frozen=True)
class Enrichment:
    """What the paid passes have stored about a project. Every part is optional.

    Building an overview never starts one of those passes; an empty
    `Enrichment` is a project nobody has spent on yet, and every figure that
    would need one is `None`.
    """

    sightings: Sequence[BrandSighting] = ()
    """Brands the stored answers name (ADR 0033), for this project's prompts."""
    read: frozenset[SampleKey] = frozenset()
    """Answers a discovery pass has read, whatever it found in them."""
    decisions: Sequence[BrandDecision] = ()
    """The analyst's rulings on discovered brands, for this project."""
    volumes: Mapping[str, KeywordVolume] = field(default_factory=dict)
    """Stored keyword lookups for the project's market, by looked-up phrase (ADR 0034)."""
    keyword_map: Mapping[str, str] = field(default_factory=dict)
    """Prompt id -> the keyword an analyst assigned to it."""
    traffic: Mapping[str, DomainTraffic] = field(default_factory=dict)
    """Stored organic totals for the project's market, by registrable domain."""
    database: str = ""
    """The Semrush regional database the two mappings above were read for."""
    page_types: Mapping[str, str] = field(default_factory=dict)
    """Page key -> the kind of page a paid reading stored for it (ADR 0037)."""


def _answer_key(prompt_id: str, sample: Any) -> SampleKey:
    """The identity research stores an answer under: timestamps in one spelling."""
    stamp = str(sample["captured_at"] or "")
    with suppress(ValueError):
        stamp = datetime.fromisoformat(stamp).isoformat()
    return (prompt_id, str(sample["run_id"] or ""), str(sample["engine"]), stamp)


@dataclass(frozen=True)
class _Answer:
    """What one stored answer contributes to every table."""

    key: SampleKey
    prompt_id: str
    engine: str
    mentioned: bool
    recovered: bool
    """The text names the brand; the row stored at capture says it does not."""
    cited: bool
    empty: bool
    pages: frozenset[tuple[str, str]]
    """(page key, registrable domain) for every link in the answer."""
    client_pages: frozenset[str]
    rivals_named: frozenset[str]
    rivals_cited: frozenset[str]
    rival_pages: tuple[tuple[str, str], ...] = ()
    """(page key, the rival it belongs to) for every link to a rival's site."""
    titles: tuple[tuple[str, str], ...] = ()
    """(page key, the title the engine showed for it)."""

    @property
    def present(self) -> bool:
        """Named or linked: the workbook's definition of being in the answer."""
        return self.mentioned or self.cited

    @property
    def rivals(self) -> frozenset[str]:
        return self.rivals_named | self.rivals_cited

    @property
    def domains(self) -> frozenset[str]:
        return frozenset(domain for _, domain in self.pages)


def _read_answer(sample: Any, pair: dict[str, Any], profile: _Profile) -> _Answer:
    _lines, urls, domains, _unresolved = _citations(sample)
    pages: set[tuple[str, str]] = set()
    client_pages: set[str] = set()
    rivals_cited: set[str] = set()
    rival_pages: dict[str, str] = {}
    for url, domain in zip(urls, domains, strict=True):
        if not domain:
            continue
        key = page_key(url)
        pages.add((key, domain))
        if _owns(url, domain, profile.client_domains):
            client_pages.add(key)
        elif rival := profile.rival_owning(url, domain):
            rivals_cited.add(rival)
            rival_pages.setdefault(key, rival)

    _client, _rival, stored_named, stored_rivals = _snippets(sample)
    text = str(sample["answer_text"] or "")
    # Read as research reads it: emphasis and link addresses removed, so the
    # brand inside `https://brand.com/x` is a link and not a sentence.
    found = detect_mentions(clean_text(text), profile.client) if text.strip() else []
    text_named = any(m.entity == CLIENT for m in found)
    rivals_named = {profile.label(entity) for entity in stored_rivals}
    rivals_named |= {profile.label(m.entity) for m in found if m.entity != CLIENT}
    return _Answer(
        key=_answer_key(str(pair["prompt_id"]), sample),
        prompt_id=str(pair["prompt_id"]),
        engine=str(pair["engine"]),
        mentioned=stored_named or text_named,
        recovered=text_named and not stored_named,
        # A project always has a domain; one that normalises to nothing (a typo
        # such as "://") falls back to the flag stored at capture.
        cited=bool(client_pages) if profile.client_domains else bool(sample["client_cited"]),
        empty=not (text or str(sample["answer_excerpt"] or "")).strip(),
        pages=frozenset(pages),
        client_pages=frozenset(client_pages),
        rivals_named=frozenset(rivals_named),
        rivals_cited=frozenset(rivals_cited),
        rival_pages=tuple(sorted(rival_pages.items())),
        titles=tuple(sorted(_titles(sample).items())),
    )


def _titles(sample: Any) -> dict[str, str]:
    """Page key -> the title the engine showed for the link, the longest of several.

    Read from the stored links directly: `_citations` returns addresses and
    domains only. The address is unwrapped and keyed exactly as it is there, so
    a title always lands on the page the link was counted under.
    """
    out: dict[str, str] = {}
    for link in _loads(sample["citation_links"]):
        if not isinstance(link, dict):
            continue
        raw = str(link.get("url") or "")
        title = " ".join(str(link.get("title") or "").split())
        if not raw or not title:
            continue
        key = page_key(unwrap_redirect(raw))
        if len(title) > len(out.get(key, "")):
            out[key] = title
    return out


def _prompt_meta(conn: sqlite3.Connection, lob: str) -> dict[str, dict[str, str]]:
    rows = conn.execute(
        "SELECT prompt_id, prompt_type, search_intent, prompt_text, core_keyword, search_volume "
        "FROM prompts WHERE lob = ?",
        (lob,),
    ).fetchall()
    return {
        str(row[0]): {
            "type": str(row[1] or ""),
            "intent": str(row[2] or ""),
            "text": str(row[3] or ""),
            "keyword": str(row[4] or ""),
            "volume": str(row[5] or 0),
        }
        for row in rows
    }


def _source_kind(domain: str, profile: _Profile) -> SourceKind:
    if _owns(domain, domain, profile.client_domains):
        return "client"
    if profile.rival_owning(domain, domain):
        return "competitor"
    if domain in _SEARCH_ENGINE_DOMAINS:
        return "search_engine"
    return "other"


def _traffic_fields(domain: str, traffic: Mapping[str, DomainTraffic]) -> dict[str, Any]:
    """A source's organic totals: on file, asked and absent, or never asked."""
    row = traffic.get(domain)
    if row is None:
        return {"traffic_status": "not_looked_up"}
    if row.status is not LookupOutcome.OK:
        return {"traffic_status": "no_data"}
    return {
        "traffic_status": "known",
        "organic_traffic": row.organic_traffic,
        "organic_keywords": row.organic_keywords,
    }


def _source_rows(
    answers: list[_Answer],
    profile: _Profile,
    traffic: Mapping[str, DomainTraffic],
    *,
    skip: frozenset[str] = frozenset(),
) -> list[VisibilitySource]:
    """Domains cited across `answers`, most-cited first."""
    hits: Counter[str] = Counter()
    prompts: dict[str, set[str]] = defaultdict(set)
    urls: dict[str, set[str]] = defaultdict(set)
    rivals: dict[str, set[str]] = defaultdict(set)
    rival_answers: Counter[str] = Counter()
    for answer in answers:
        for domain in answer.domains:
            if domain in skip:
                continue
            hits[domain] += 1
            prompts[domain].add(answer.prompt_id)
            rivals[domain] |= answer.rivals_named
            rival_answers[domain] += int(bool(answer.rivals_named))
        for key, domain in answer.pages:
            if domain not in skip:
                urls[domain].add(key)
    rows = [
        VisibilitySource(
            domain=domain,
            kind=_source_kind(domain, profile),
            answers=count,
            prompts=len(prompts[domain]),
            urls=len(urls[domain]),
            rivals=sorted(rivals[domain]),
            rival_answers=rival_answers[domain],
            **_traffic_fields(domain, traffic),
        )
        for domain, count in hits.items()
    ]
    rows.sort(key=lambda r: (-r.answers, -r.prompts, r.domain))
    return rows


# -- brands nobody configured ---------------------------------------------------

_SOURCE_KIND: Final = BrandKind.SOURCE


@dataclass(frozen=True)
class _Brands:
    """Discovery rows cut down to the answers in scope."""

    read: frozenset[SampleKey]
    """In-scope answers a pass has read."""
    named: dict[SampleKey, frozenset[str]]
    """Companies and products each read answer names; publications are left out."""
    sightings: tuple[BrandSighting, ...]

    def count(self, answers: Sequence[_Answer]) -> int | None:
        """Distinct brands across the answers that were read; None when none was."""
        read = [a for a in answers if a.key in self.read]
        if not read:
            return None
        return len({key for a in read for key in self.named.get(a.key, frozenset())})


def _sighting_key(sighting: BrandSighting) -> SampleKey:
    return (
        sighting.prompt_id,
        sighting.run_id,
        sighting.engine.value,
        sighting.captured_at.isoformat(),
    )


def _brands(answers: Sequence[_Answer], enrichment: Enrichment) -> _Brands:
    in_scope = {a.key for a in answers}
    named: dict[SampleKey, set[str]] = defaultdict(set)
    kept: list[BrandSighting] = []
    for sighting in enrichment.sightings:
        key = _sighting_key(sighting)
        if key not in in_scope:
            continue
        kept.append(sighting)
        if sighting.kind is not _SOURCE_KIND:
            named[key].add(sighting.brand_key)
    return _Brands(
        read=frozenset(in_scope & enrichment.read),
        named={key: frozenset(keys) for key, keys in named.items()},
        sightings=tuple(kept),
    )


def _merge_target(key: str, merged: Mapping[str, str]) -> str:
    """The brand a spelling was folded into, through any alias that is itself an alias.

    Two rulings that point at each other end on an alias, which is not listed.
    """
    seen = {key}
    while (target := merged.get(key)) is not None and target not in seen:
        seen.add(target)
        key = target
    return key


def _counted_already(client: ClientProfile) -> frozenset[str]:
    """Keys an alias ruling can name that are counted elsewhere: the client, listed rivals."""
    labels = set(client.competitor_terms().values())
    return frozenset({CLIENT, *labels, *(brand_key(label) for label in labels)})


def _brand_rows(
    answers: Sequence[_Answer],
    brands: _Brands,
    decisions: Sequence[BrandDecision],
    counted: frozenset[str] = frozenset({CLIENT}),
) -> list[VisibilityBrand]:
    """Brands the answers name that the project does not list, most widely named first.

    Left out: the client and configured competitors (they are counted already),
    publications named as sources, and anything an analyst ignored. A spelling
    an analyst folded into another brand has no row of its own: its answers are
    counted in the row of the brand it belongs to, each answer once however
    many of the spellings it holds. `counted` holds the keys the page counts
    elsewhere; a spelling folded into one of those is left out here.
    """
    ruled = {d.brand_key: d.status for d in decisions}
    merged = {
        d.brand_key: d.merged_into
        for d in decisions
        if d.status is DecisionStatus.ALIAS and d.merged_into
    }
    hidden = {DecisionStatus.IGNORED, DecisionStatus.ALIAS}
    absent = {a.key for a in answers if not a.present}
    own: dict[str, list[BrandSighting]] = defaultdict(list)
    for sighting in brands.sightings:
        own[sighting.brand_key].append(sighting)
    groups: dict[str, list[BrandSighting]] = defaultdict(list)
    for key, sightings in own.items():
        groups[_merge_target(key, merged)].extend(sightings)
    rows: list[VisibilityBrand] = []
    for key, sightings in groups.items():
        # What the brand is, and what it is called, come from its own rows; the
        # spellings folded into it only add answers.
        mine = own.get(key) or sightings
        kind = Counter(s.kind for s in mine).most_common(1)[0][0]
        if (
            key in counted
            or kind is _SOURCE_KIND
            or ruled.get(key) in hidden
            or any(s.known_as for s in mine)
        ):
            continue
        # An answer holding two spellings of the brand names it once, at the earlier of the two.
        first: dict[SampleKey, int] = {}
        for s in sightings:
            answer = _sighting_key(s)
            first[answer] = min(first.get(answer, s.order), s.order)
        naming = set(first)
        status = ruled.get(key)
        rows.append(
            VisibilityBrand(
                brand_key=key,
                name=Counter(s.name for s in mine).most_common(1)[0][0],
                kind=kind.value,
                status=status.value if status else "pending",
                answers=_rate(len(naming), len(brands.read)),
                prompts=len({s.prompt_id for s in sightings}),
                engines=sorted({s.engine.value for s in sightings}),
                absent_answers=len(naming & absent),
                mean_order=round(sum(first.values()) / len(first), 1),
            )
        )
    rows.sort(key=lambda r: (-r.prompts, -r.answers.hits, r.name.casefold()))
    return rows


# -- search volume ------------------------------------------------------------

_Pairs = dict[tuple[str, str], list[_Answer]]


@dataclass(frozen=True)
class _VolumeTotal:
    """Demand behind a set of pairs, each keyword counted once."""

    search_volume: int | None = None
    ai_volume: int | None = None
    audience: int | None = None
    prompts: int = 0
    keywords: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _Volumes:
    """The keyword and volume behind each prompt in scope."""

    resolved: dict[str, Resolved]
    is_query: dict[str, bool]
    """Prompt id -> the prompt's own text is the keyword: it is searched, not asked."""
    shared: Counter[str]
    """Keyword -> prompts in scope whose volume is that keyword's."""

    def known(self, prompt_id: str) -> Resolved | None:
        """The prompt's resolution when a volume is on file for it."""
        found = self.resolved.get(prompt_id)
        return found if found and found.status == "known" and found.search_volume else None

    def ai(self, prompt_id: str, engine: str) -> int | None:
        """AI-adjusted volume of one pair; None with no volume or no published ratio."""
        found = self.known(prompt_id)
        if found is None or not found.search_volume:
            return None
        try:
            platform = Engine(engine)
        except ValueError:
            return None
        return ai_adjusted_volume(
            found.search_volume, platform, search_query=self.is_query.get(prompt_id, False)
        )

    def fields(self, prompt_id: str, engine: str) -> dict[str, Any]:
        """The volume columns of one prompt row."""
        found = self.resolved.get(prompt_id)
        if found is None:
            return {}
        return {
            "search_volume": found.search_volume if found.status == "known" else None,
            "ai_volume": self.ai(prompt_id, engine),
            "volume_status": found.status,
            "volume_keyword": found.keyword,
            "volume_source": found.source,
            "volume_shared": self.shared.get(found.keyword, 0) if found.status == "known" else 0,
        }

    def total(self, by_pair: _Pairs, keys: Iterable[tuple[str, str]]) -> _VolumeTotal:
        """Demand behind `keys`: a keyword once, and once per platform for the AI figures.

        Pairs that share a keyword on a platform are one unit of demand. Its
        AI-adjusted volume is taken once (the larger ratio when one of the
        prompts is the keyword itself), and its audience weights that by the
        pooled share of those pairs' answers that name the brand.
        """
        volume: dict[str, int] = {}
        prompts: set[str] = set()
        groups: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
        for key in keys:
            found = self.known(key[0])
            if found is None or not found.search_volume:
                continue
            prompts.add(key[0])
            volume[found.keyword] = max(volume.get(found.keyword, 0), found.search_volume)
            groups[(found.keyword, key[1])].append(key)
        if not prompts:
            return _VolumeTotal()
        ai_total, audience, modelled = 0, 0.0, False
        for (_keyword, engine), members in groups.items():
            ai = max((self.ai(prompt_id, engine) or 0) for prompt_id, _ in members)
            if ai <= 0:
                continue
            modelled = True
            ai_total += ai
            answers = [a for member in members for a in by_pair[member]]
            audience += ai * sum(a.mentioned for a in answers) / len(answers)
        return _VolumeTotal(
            search_volume=sum(volume.values()),
            ai_volume=ai_total if modelled else None,
            audience=round(audience) if modelled else None,
            prompts=len(prompts),
            keywords=frozenset(volume),
        )


def _volumes(
    prompt_ids: Iterable[str], meta: dict[str, dict[str, str]], enrichment: Enrichment
) -> _Volumes:
    """Resolve every prompt in scope to its keyword and whatever is on file for it."""
    resolved: dict[str, Resolved] = {}
    is_query: dict[str, bool] = {}
    for prompt_id in prompt_ids:
        row = meta.get(prompt_id)
        if row is None:
            continue
        stored = int(row["volume"]) if row["volume"].lstrip("-").isdigit() else 0
        found = resolve(
            PromptRef(prompt_id, row["text"], core_keyword=row["keyword"], stored_volume=stored),
            enrichment.volumes,
            enrichment.keyword_map.get(prompt_id),
        )
        resolved[prompt_id] = found
        is_query[prompt_id] = bool(found.keyword) and lookup_phrase(row["text"]) == found.keyword
    shared = Counter(
        found.keyword for found in resolved.values() if found.status == "known" and found.keyword
    )
    return _Volumes(resolved=resolved, is_query=is_query, shared=shared)


# -- the rollup ---------------------------------------------------------------


def _platform_rows(
    scope: VisibilityScope, by_pair: _Pairs, volumes: _Volumes
) -> list[VisibilityPlatform]:
    """One row per platform: its rate, and its share of the mentions and pages."""
    answers = [a for group in by_pair.values() for a in group]
    mentions = sum(a.mentioned for a in answers)
    all_pages = {key for a in answers for key in a.client_pages}
    rows: list[VisibilityPlatform] = []
    for engine in scope.engines:
        mine = [a for a in answers if a.engine == engine]
        named = sum(a.mentioned for a in mine)
        pages = {key for a in mine for key in a.client_pages}
        demand = volumes.total(by_pair, [key for key in by_pair if key[1] == engine])
        rows.append(
            VisibilityPlatform(
                engine=engine,
                answers=len(mine),
                empty_answers=sum(a.empty for a in mine),
                visibility=_rate(named, len(mine)),
                mention_pairs=sum(
                    1
                    for key, group in by_pair.items()
                    if key[1] == engine and any(a.mentioned for a in group)
                ),
                share_of_mentions=round(named / mentions, 4) if mentions else None,
                citations=_rate(sum(a.cited for a in mine), len(mine)),
                cited_pages=len(pages),
                cited_pages_share=round(len(pages) / len(all_pages), 4) if all_pages else None,
                ai_volume=demand.ai_volume,
                audience=demand.audience,
            )
        )
    return rows


def _headline(
    by_pair: _Pairs, platforms: list[VisibilityPlatform], branded: set[str], volumes: _Volumes
) -> VisibilityHeadline:
    answers = [a for group in by_pair.values() for a in group]
    demand = volumes.total(by_pair, by_pair)
    rates = [p.visibility.rate for p in platforms if p.visibility.rate is not None]
    unbranded = [a for a in answers if a.prompt_id not in branded]
    return VisibilityHeadline(
        visibility=_rate(sum(a.mentioned for a in answers), len(answers)),
        visibility_mean_of_platforms=round(sum(rates) / len(rates), 4) if rates else None,
        non_branded_visibility=_rate(sum(a.mentioned for a in unbranded), len(unbranded))
        if branded
        else None,
        mention_pairs=sum(1 for group in by_pair.values() if any(a.mentioned for a in group)),
        citations=_rate(sum(a.cited for a in answers), len(answers)),
        citation_pairs=sum(1 for group in by_pair.values() if any(a.cited for a in group)),
        cited_without_mention=sum(1 for a in answers if a.cited and not a.mentioned),
        cited_pages=len({key for a in answers for key in a.client_pages}),
        search_volume=demand.search_volume,
        volume_keywords=len(demand.keywords),
        ai_volume=demand.ai_volume,
        audience=demand.audience,
    )


def _prompt_tables(
    by_pair: _Pairs,
    heads: dict[tuple[str, str], dict[str, Any]],
    meta: dict[str, dict[str, str]],
    branded: set[str],
    brands: _Brands,
    volumes: _Volumes,
) -> tuple[list[VisibilityPrompt], list[VisibilityPrompt], int]:
    """Pairs where the brand is present, pairs a rival holds without it, and the rest's count."""
    performing: list[VisibilityPrompt] = []
    opportunities: list[VisibilityPrompt] = []
    open_field = 0
    for key, group in by_pair.items():
        row = VisibilityPrompt(
            prompt_id=key[0],
            prompt=str(heads[key]["prompt"]),
            engine=key[1],
            topic=str(heads[key]["section"] or _NO_TOPIC),
            intent=meta.get(key[0], {}).get("intent", ""),
            branded=key[0] in branded,
            answers=len(group),
            mentioned_answers=sum(a.mentioned for a in group),
            cited_answers=sum(a.cited for a in group),
            sources=len({d for a in group for d in a.domains}),
            urls=len({k for a in group for k, _ in a.pages}),
            rivals=sorted({r for a in group for r in a.rivals}),
            brands=brands.count(group),
            **volumes.fields(key[0], key[1]),
        )
        if any(a.present for a in group):
            performing.append(row)
        elif row.rivals:
            opportunities.append(row)
        else:
            open_field += 1
    performing.sort(key=lambda r: (-r.mentioned_answers, -r.cited_answers, r.prompt, r.engine))
    opportunities.sort(key=lambda r: (-len(r.rivals), -r.sources, r.prompt, r.engine))
    return performing, opportunities, open_field


def _topic_rows(
    by_pair: _Pairs,
    heads: dict[tuple[str, str], dict[str, Any]],
    meta: dict[str, dict[str, str]],
    lost: set[tuple[str, str]],
    brands: _Brands,
    volumes: _Volumes,
) -> list[VisibilityTopic]:
    """One row per section of the prompt set; `lost` are the opportunity pairs."""
    grouped: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for key in by_pair:
        grouped[str(heads[key]["section"] or _NO_TOPIC)].append(key)
    demands = {topic: volumes.total(by_pair, keys) for topic, keys in grouped.items()}
    sections = Counter(keyword for demand in demands.values() for keyword in demand.keywords)
    rows: list[VisibilityTopic] = []
    for topic, keys in grouped.items():
        group = [a for key in keys for a in by_pair[key]]
        prompt_ids = {key[0] for key in keys}
        gaps = [key for key in keys if key in lost]
        intents = Counter(meta.get(pid, {}).get("intent") or "UNKNOWN" for pid in prompt_ids)
        demand = demands[topic]
        rows.append(
            VisibilityTopic(
                topic=topic,
                prompts=len(prompt_ids),
                answers=len(group),
                visibility=_rate(sum(a.mentioned for a in group), len(group)),
                mention_pairs=sum(1 for key in keys if any(a.mentioned for a in by_pair[key])),
                citations=_rate(sum(a.cited for a in group), len(group)),
                intents=dict(sorted(intents.items())),
                opportunity_pairs=len(gaps),
                opportunity_prompts=len({key[0] for key in gaps}),
                rivals=sorted({r for key in gaps for a in by_pair[key] for r in a.rivals}),
                brands=brands.count(group),
                search_volume=demand.search_volume,
                ai_volume=demand.ai_volume,
                audience=demand.audience,
                volume_prompts=demand.prompts,
                volume_keywords=len(demand.keywords),
                shared_keywords=sum(1 for keyword in demand.keywords if sections[keyword] > 1),
            )
        )
    return rows


def _page_rows(answers: list[_Answer], kinds: Mapping[str, str]) -> list[VisibilityPage]:
    """The client's own pages, by how many distinct prompts they were cited for."""
    prompts: dict[str, set[str]] = defaultdict(set)
    hits: Counter[str] = Counter()
    engines: dict[str, set[str]] = defaultdict(set)
    for answer in answers:
        for key in answer.client_pages:
            prompts[key].add(answer.prompt_id)
            hits[key] += 1
            engines[key].add(answer.engine)
    rows = [
        VisibilityPage(
            url=key,
            prompts=len(prompts[key]),
            answers=hits[key],
            engines=sorted(engines[key]),
            page_type=kinds.get(key, UNCLASSIFIED),
        )
        for key in prompts
    ]
    rows.sort(key=lambda r: (-r.prompts, -r.answers, r.url))
    return rows


# -- what kind of page is cited (ADR 0037) ----------------------------------------


@dataclass(frozen=True)
class _PageKinds:
    """Every cited page's kind, and which of the two readers supplied it."""

    kinds: dict[str, str]
    by_rule: int = 0
    by_reader: int = 0
    titles: dict[str, str] = field(default_factory=dict)
    """The one title each page was filed under."""

    @property
    def unclassified(self) -> int:
        return len(self.kinds) - self.by_rule - self.by_reader


_KNOWN_TYPES: Final = frozenset(member.value for member in PageType)


def _page_kinds(answers: Sequence[_Answer], stored: Mapping[str, str]) -> _PageKinds:
    """File every cited page once, whatever answer cites it.

    A page takes one title for the whole scope (the longest any answer showed),
    so two answers cannot file the same page two ways. The rules decide first:
    they are re-run on every build, so improving one re-files stored citations
    with no migration. A stored reading fills in only where they have no answer,
    and a stored value this build does not know is ignored, not shown.
    """
    titles: dict[str, str] = {}
    for answer in answers:
        for key, title in answer.titles:
            if len(title) > len(titles.get(key, "")):
                titles[key] = title
    kinds: dict[str, str] = {}
    by_rule = by_reader = 0
    for key in {key for answer in answers for key, _ in answer.pages}:
        ruled = classify_page(key, titles.get(key, ""))
        if ruled is not None:
            kinds[key] = ruled.value
            by_rule += 1
        elif (read := stored.get(key, "")) in _KNOWN_TYPES:
            kinds[key] = read
            by_reader += 1
        else:
            kinds[key] = UNCLASSIFIED
    return _PageKinds(kinds=kinds, by_rule=by_rule, by_reader=by_reader, titles=titles)


def _type_label(kind: str) -> str:
    return PAGE_TYPE_LABELS[PageType(kind)] if kind in _KNOWN_TYPES else _UNCLASSIFIED_LABEL


def _mix_row(
    owner: OwnerKind, name: str, cited: Sequence[tuple[int, str]], kinds: Mapping[str, str]
) -> VisibilityCitationMix:
    """One owner's citations by kind. `cited` is (answer number, page key), each pair once."""
    hits: Counter[str] = Counter()
    per_page: dict[str, Counter[str]] = defaultdict(Counter)
    for _answer, key in cited:
        kind = kinds.get(key, UNCLASSIFIED)
        hits[kind] += 1
        per_page[kind][key] += 1
    total = len(cited)
    types = [
        VisibilityPageType(
            page_type=kind,
            label=_type_label(kind),
            citations=count,
            pages=len(per_page[kind]),
            share=round(count / total, 4),
            examples=[
                key
                for key, _ in sorted(per_page[kind].items(), key=lambda kv: (-kv[1], kv[0]))[
                    :_MIX_EXAMPLES
                ]
            ],
        )
        for kind, count in hits.items()
    ]
    types.sort(key=lambda t: (t.page_type == UNCLASSIFIED, -t.citations, t.label))
    return VisibilityCitationMix(
        owner=owner,
        name=name,
        citations=total,
        pages=len({key for _, key in cited}),
        answers=len({answer for answer, _ in cited}),
        types=types,
    )


def _citation_mix(
    answers: Sequence[_Answer], kinds: Mapping[str, str], brand: str
) -> list[VisibilityCitationMix]:
    """The kinds of page cited: overall, the brand's own, each rival's, everybody else's.

    A citation is a page in an answer: a page linked twice in one answer is one
    citation, and the same page in two answers is two. Every page has exactly
    one owner, so the owners' citations add up to the first row.
    """
    everything: list[tuple[int, str]] = []
    own: list[tuple[int, str]] = []
    others: list[tuple[int, str]] = []
    rivals: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for number, answer in enumerate(answers):
        theirs = dict(answer.rival_pages)
        for key in sorted({key for key, _ in answer.pages}):
            pair = (number, key)
            everything.append(pair)
            if key in answer.client_pages:
                own.append(pair)
            elif key in theirs:
                rivals[theirs[key]].append(pair)
            else:
                others.append(pair)
    if not everything:
        return []
    rows = [_mix_row("all", "All citations", everything, kinds)]
    if own:
        rows.append(_mix_row("client", brand, own, kinds))
    rows.extend(
        _mix_row("competitor", name, cited, kinds)
        for name, cited in sorted(rivals.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    )
    if others:
        rows.append(_mix_row("third_party", "Third parties", others, kinds))
    return rows


def _answers_in_scope(  # noqa: PLR0913 - the scope's four filters, each named
    conn: sqlite3.Connection,
    lob: str,
    run_ids: list[str],
    profile: _Profile,
    *,
    engines: list[str] | None,
    collapse_identical: bool,
) -> tuple[_Pairs, dict[tuple[str, str], dict[str, Any]], int, int]:
    """Every stored answer of the scope, by (prompt, platform).

    Returns the answers, the pair each group came from, the pairs a run planned
    and never answered, and the byte-identical answers folded away. The overview
    and the page reader's work list both start here, so the reader is never
    asked about a page the overview does not show.
    """
    wanted = {e.upper() for e in engines} if engines else None
    by_pair: _Pairs = {}
    heads: dict[tuple[str, str], dict[str, Any]] = {}
    unanswered = collapsed = 0
    for pair in collect(conn, lob, run_ids, collapse_identical=collapse_identical):
        if wanted is not None and str(pair["engine"]).upper() not in wanted:
            continue
        if not pair["samples"]:
            # `collect` emits every prompt on every platform seen in the scope. Only a
            # pair a run planned samples for has failed; the rest were never asked.
            unanswered += int(pair["expected"][0] > 0)
            continue
        key = (str(pair["prompt_id"]), str(pair["engine"]))
        by_pair[key] = [_read_answer(sample, pair, profile) for sample in pair["samples"]]
        heads[key] = pair
        collapsed += int(pair["collapsed"])
    return by_pair, heads, unanswered, collapsed


def _to_the_second(key: SampleKey) -> tuple[str, str, str, str]:
    """An answer's identity with its timestamp cut to the second.

    The judge copies the timestamp from the answer it read, but the two rows are
    written by different processes and only agree to that precision.
    """
    return (key[0], key[1], key[2], key[3][:19])


class ScoredSentence(NamedTuple):
    """One sentence the judge scored about one tracked brand."""

    answer: tuple[str, str, str, str]
    """The answer it is from, as `_to_the_second` spells it."""
    own: bool
    brand: str
    polarity: str
    sentence: str = ""
    phrases: tuple[str, ...] = ()
    """What the judge said the sentence is about, in its own short words."""


def _phrases(stored: object) -> tuple[str, ...]:
    """The judge's phrases for one sentence, as stored. Anything unreadable is no phrase."""
    try:
        found = json.loads(str(stored or "[]"))
    except ValueError:
        return ()
    if not isinstance(found, list):
        return ()
    return tuple(dict.fromkeys(" ".join(str(v).split()) for v in found if str(v).strip()))


def _scored_sentences(
    conn: sqlite3.Connection,
    lob: str,
    run_ids: list[str],
    in_scope: Set[tuple[str, str, str, str]],
    profile: _Profile,
) -> Iterator[ScoredSentence]:
    """Every scored sentence of the answers in scope, once per brand it is about.

    Two spellings of one brand are one brand, so a sentence both spellings
    matched is yielded once. Rows the judge could not score are not a verdict
    and are left out. The brand comparison counts through this too (ADR 0039).
    """
    counted: set[tuple[tuple[str, str, str, str], str, str]] = set()
    for rows in load_judgements(conn, lob, run_ids).values():
        for row in rows:
            answer = _to_the_second(_answer_key(str(row["prompt_id"]), row))
            if str(row["status"]) != "ok" or answer not in in_scope:
                continue
            entity = str(row["entity"])
            own = entity == CLIENT
            brand = profile.client.brand_name if own else profile.label(entity)
            if (answer, brand, str(row["sentence"])) in counted:
                continue
            counted.add((answer, brand, str(row["sentence"])))
            yield ScoredSentence(
                answer,
                own,
                brand,
                str(row["polarity"]),
                str(row["sentence"]),
                _phrases(row["attributes"]),
            )


def _sentiment_rows(
    conn: sqlite3.Connection,
    lob: str,
    run_ids: list[str],
    answers: Sequence[_Answer],
    profile: _Profile,
) -> tuple[list[VisibilitySentiment], int]:
    """How the scored sentences frame each brand, and how many answers hold one.

    Only sentences from the answers in scope count, so a platform filtered out
    or a byte-identical answer folded away adds nothing here, as everywhere else
    on the page.
    """
    in_scope = {_to_the_second(a.key) for a in answers}
    tallies: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    holders: dict[tuple[str, str], set[tuple[str, str, str, str]]] = defaultdict(set)
    scored: set[tuple[str, str, str, str]] = set()
    for row in _scored_sentences(conn, lob, run_ids, in_scope, profile):
        scored.add(row.answer)
        owner_key = ("client" if row.own else "competitor", row.brand)
        tallies[owner_key][row.polarity] += 1
        if row.polarity != NOT_ABOUT:
            holders[owner_key].add(row.answer)
    out: list[VisibilitySentiment] = []
    for (owner, brand), counts in tallies.items():
        about = counts["positive"] + counts["neutral"] + counts["negative"]
        out.append(
            VisibilitySentiment(
                brand=brand,
                owner="client" if owner == "client" else "competitor",
                positive=counts["positive"],
                neutral=counts["neutral"],
                negative=counts["negative"],
                not_about=counts[NOT_ABOUT],
                sentences=about,
                # Worked out here and only here: the page prints these, it does not divide.
                negative_share=round(counts["negative"] / about, 4) if about else None,
                neutral_share=round(counts["neutral"] / about, 4) if about else None,
                positive_share=round(counts["positive"] / about, 4) if about else None,
                answers=len(holders[owner, brand]),
            )
        )
    out.sort(key=lambda r: (r.owner != "client", -r.sentences, r.brand.lower()))
    return out, len(scored)


class UnfiledPage(NamedTuple):
    """A cited page whose address and title do not say what kind of page it is."""

    key: str
    title: str
    citations: int


def unfiled_pages(
    conn: sqlite3.Connection,
    client: ClientProfile,
    *,
    period: str | None = None,
    engines: list[str] | None = None,
    collapse_identical: bool = True,
) -> list[UnfiledPage]:
    """The pages of a scope the rules cannot file, most cited first.

    This is the page reader's work list (ADR 0037). It is built from the same
    answers, page keys and titles as the overview, and it ignores what the
    reader has already stored: the caller decides which of these still need
    asking, so "wanted" and "already read" are both counted from one list.

    Raises:
        ValueError: `period` is none of the three accepted forms.
    """
    runs, _, _ = _resolve_scope(conn, client.lob, period)
    if not runs:
        return []
    by_pair, _, _, _ = _answers_in_scope(
        conn,
        client.lob,
        [run_id for run_id, _ in runs],
        _profile(client, ()),
        engines=engines,
        collapse_identical=collapse_identical,
    )
    answers = [a for group in by_pair.values() for a in group]
    filed = _page_kinds(answers, {})
    cited: Counter[str] = Counter(key for answer in answers for key, _ in answer.pages)
    rows = [
        UnfiledPage(key=key, title=filed.titles.get(key, ""), citations=cited[key])
        for key, kind in filed.kinds.items()
        if kind == UNCLASSIFIED
    ]
    rows.sort(key=lambda row: (-row.citations, row.key))
    return rows


def citation_mix_for_runs(
    conn: sqlite3.Connection,
    client: ClientProfile,
    run_ids: Sequence[str],
    *,
    collapse_identical: bool = True,
    enrichment: Enrichment | None = None,
) -> list[VisibilityCitationMix]:
    """The kinds of page cited over exactly these runs, as the overview counts them.

    The data workbook is scoped by run, not by period. Its "Citation types"
    sheet is built here, from the same owners, page keys and readings as the
    overview, so the sheet and the page cannot disagree about one run.
    """
    if not run_ids:
        return []
    extra = enrichment or Enrichment()
    by_pair, _, _, _ = _answers_in_scope(
        conn,
        client.lob,
        list(run_ids),
        _profile(client, extra.decisions),
        engines=None,
        collapse_identical=collapse_identical,
    )
    answers = [a for group in by_pair.values() for a in group]
    return _citation_mix(answers, _page_kinds(answers, extra.page_types).kinds, client.brand_name)


def build_overview(
    conn: sqlite3.Connection,
    client: ClientProfile,
    *,
    period: str | None = None,
    engines: list[str] | None = None,
    limit: int = DEFAULT_ROW_LIMIT,
    collapse_identical: bool = True,
    enrichment: Enrichment | None = None,
) -> VisibilityOverview:
    """Roll up every stored answer of the client's line of business in `period`.

    Args:
        conn: A connection to the tracker database. Only read.
        client: The project's brand, domains and rivals.
        period: `latest` (default), `all`, or a month `YYYY-MM`.
        engines: Platforms to keep; `None` keeps every platform sampled.
        limit: Rows kept per table. Counters always hold the true totals.
        collapse_identical: Count a byte-identical answer once (ADR 0029).
        enrichment: What the paid passes have stored; `None` when none has run.

    Raises:
        ValueError: `period` is none of the three accepted forms.
    """
    lob = client.lob
    extra = enrichment or Enrichment()
    profile = _profile(client, extra.decisions)
    runs, period_name, months = _resolve_scope(conn, lob, period)
    scope = VisibilityScope(
        lob=lob,
        brand=client.brand_name,
        period=period_name,
        available_periods=months,
        runs=[VisibilityRun(run_id=run_id, started_at=started) for run_id, started in runs],
    )
    empty = VisibilityOverview(
        scope=scope,
        headline=VisibilityHeadline(
            visibility=_rate(0, 0),
            mention_pairs=0,
            citations=_rate(0, 0),
            citation_pairs=0,
            cited_without_mention=0,
            cited_pages=0,
        ),
    )
    if not runs:
        empty.notes.append("No run has been recorded for this line of business yet.")
        return empty

    by_pair, heads, scope.unanswered_pairs, scope.collapsed = _answers_in_scope(
        conn,
        lob,
        [run_id for run_id, _ in runs],
        profile,
        engines=engines,
        collapse_identical=collapse_identical,
    )
    if not by_pair:
        empty.notes.append("The runs in this period hold no answers for the platforms asked for.")
        return empty

    answers = [a for group in by_pair.values() for a in group]
    meta = _prompt_meta(conn, lob)
    prompt_ids = {key[0] for key in by_pair}
    branded = {pid for pid in prompt_ids if meta.get(pid, {}).get("type") == _BRANDED}
    scope.engines = sorted({key[1] for key in by_pair})
    scope.prompts = len(prompt_ids)
    scope.branded_prompts = len(branded)
    scope.pairs = len(by_pair)
    scope.answers = len(answers)
    scope.empty_answers = sum(a.empty for a in answers)
    scope.recovered_mentions = sum(a.recovered for a in answers)

    brands = _brands(answers, extra)
    volumes = _volumes(sorted(prompt_ids), meta, extra)
    platforms = _platform_rows(scope, by_pair, volumes)
    headline = _headline(by_pair, platforms, branded, volumes)
    performing, opportunities, open_field = _prompt_tables(
        by_pair, heads, meta, branded, brands, volumes
    )
    topics = _topic_rows(
        by_pair,
        heads,
        meta,
        {(row.prompt_id, row.engine) for row in opportunities},
        brands,
        volumes,
    )
    performing_topics = sorted(
        (t for t in topics if t.visibility.hits > 0),
        key=lambda t: (-(t.visibility.rate or 0.0), -t.answers, t.topic),
    )
    topic_opportunities = sorted(
        (t for t in topics if t.opportunity_pairs > 0),
        key=lambda t: (-t.opportunity_pairs, -t.prompts, t.topic),
    )
    open_topics = sorted(
        t.topic for t in topics if t.visibility.hits == 0 and t.opportunity_pairs == 0
    )

    # Sources beside the brand, then sources only ever seen where it is absent.
    cited_sources = _source_rows([a for a in answers if a.mentioned], profile, extra.traffic)
    absent = [a for a in answers if not a.present]
    seen_beside_brand = frozenset(row.domain for row in cited_sources)
    own = frozenset(d for a in absent for d in a.domains if _source_kind(d, profile) == "client")
    source_opportunities = _source_rows(
        absent, profile, extra.traffic, skip=seen_beside_brand | own
    )
    page_kinds = _page_kinds(answers, extra.page_types)
    cited_pages = _page_rows(answers, page_kinds.kinds)
    citation_mix = _citation_mix(answers, page_kinds.kinds, client.brand_name)
    discovered = _brand_rows(answers, brands, extra.decisions, _counted_already(client))
    coverage = _coverage(
        answers, brands, volumes, [*cited_sources, *source_opportunities], extra, page_kinds
    )
    sentiment, coverage.answers_scored = _sentiment_rows(
        conn, lob, [run_id for run_id, _ in runs], answers, profile
    )
    coverage.answers_naming = sum(a.mentioned or bool(a.rivals_named) for a in answers)

    cap = max(1, limit)
    return VisibilityOverview(
        scope=scope,
        headline=headline,
        platforms=platforms,
        performing_topics=performing_topics[:cap],
        topic_opportunities=topic_opportunities[:cap],
        performing_prompts=performing[:cap],
        prompt_opportunities=opportunities[:cap],
        cited_sources=cited_sources[:cap],
        source_opportunities=source_opportunities[:cap],
        cited_pages=cited_pages[:cap],
        citation_mix=citation_mix,
        sentiment=sentiment,
        discovered_brands=discovered[:cap],
        enrichment=coverage,
        counters=VisibilityCounters(
            performing_topics=len(performing_topics),
            topic_opportunities=len(topic_opportunities),
            open_field_topics=len(open_topics),
            performing_prompts=len(performing),
            prompt_opportunities=len(opportunities),
            open_field_pairs=open_field,
            cited_sources=len(cited_sources),
            source_opportunities=len(source_opportunities),
            cited_pages=len(cited_pages),
            discovered_brands=len(discovered),
        ),
        notes=_notes(scope, client, headline, answers, coverage, open_topics, citation_mix),
    )


def _coverage(
    answers: list[_Answer],
    brands: _Brands,
    volumes: _Volumes,
    sources: list[VisibilitySource],
    enrichment: Enrichment,
    page_kinds: _PageKinds,
) -> VisibilityEnrichment:
    """How far each paid pass has reached into this scope, and how old its figures are."""
    by_status = Counter(found.status for found in volumes.resolved.values())
    fetched = [f.fetched_at for f in volumes.resolved.values() if f.fetched_at is not None]
    traffic = Counter(row.traffic_status for row in sources)
    used = [
        enrichment.traffic[row.domain].fetched_at
        for row in sources
        if row.domain in enrichment.traffic
    ]
    return VisibilityEnrichment(
        answers_read=len(brands.read),
        answers_readable=sum(not a.empty for a in answers),
        volume_known=by_status["known"],
        volume_no_data=by_status["no_data"],
        volume_pending=by_status["not_looked_up"],
        traffic_known=traffic["known"],
        traffic_no_data=traffic["no_data"],
        traffic_pending=traffic["not_looked_up"],
        volume_as_of=min(fetched) if fetched else None,
        traffic_as_of=min(used) if used else None,
        database=enrichment.database,
        shared_volume_prompts=sum(count for count in volumes.shared.values() if count > 1),
        pages_cited=len(page_kinds.kinds),
        pages_by_rule=page_kinds.by_rule,
        pages_by_reader=page_kinds.by_reader,
        pages_unclassified=page_kinds.unclassified,
    )


def _notes(
    scope: VisibilityScope,
    client: ClientProfile,
    headline: VisibilityHeadline,
    answers: list[_Answer],
    coverage: VisibilityEnrichment,
    open_topics: list[str],
    citation_mix: Sequence[VisibilityCitationMix] = (),
) -> list[str]:
    """Caveats that change how a figure in this scope should be read."""
    notes: list[str] = []
    rivals_seen = any(a.rivals for a in answers)
    if not client.competitor_names and not client.competitor_domains and not rivals_seen:
        notes.append(
            "No competitor is configured. Opportunities need a rival to be present, so both "
            "opportunity tables are empty by construction, not because none exist."
        )
    elif not rivals_seen:
        notes.append(
            "No configured competitor appears in any answer in this period. The rivals the "
            "answers do name may not be the ones set up on the project."
        )
    if open_topics:
        shown = ", ".join(open_topics[:5]) + (" and others" if len(open_topics) > 5 else "")
        notes.append(
            f"{len(open_topics)} section(s) of the prompt set have no answer naming the brand "
            f"and no rival present, so they are in neither topic table: {shown}."
        )
    if len(client.competitor_names) > len(client.competitor_domains) > 0:
        notes.append(
            "More competitor names than competitor domains are configured, so several names "
            "may belong to one company. Counts of rivals count names, not companies."
        )
    if scope.recovered_mentions:
        notes.append(
            f"{scope.recovered_mentions} answer(s) name the brand in their text though the row "
            "stored at capture says they do not. They count as named here; a data workbook "
            "over the same runs still shows the stored verdict and will read lower."
        )
    if 0 < coverage.answers_read < coverage.answers_readable:
        notes.append(
            f"{coverage.answers_read} of {coverage.answers_readable} answers have been read for "
            "brands. Brand counts and the list of unconfigured brands cover those answers only."
        )
    if headline.ai_volume is not None:
        notes.append(
            "AI-adjusted volume is a model, not a measurement: a keyword's monthly search "
            f"volume times a per-platform ratio ({RATIOS_SOURCE}). Audience weights it by "
            "the share of answers that name the brand. Both order demand; neither counts "
            "prompts typed or people reached."
        )
    if coverage.volume_known and (coverage.volume_no_data or coverage.volume_pending):
        notes.append(
            f"Search volume is on file for {coverage.volume_known} of {scope.prompts} prompts "
            f"({coverage.volume_no_data} looked up with no data, {coverage.volume_pending} not "
            "looked up). Volume, AI-adjusted volume and audience cover those prompts only."
        )
    if coverage.shared_volume_prompts:
        notes.append(
            f"{coverage.shared_volume_prompts} prompts take their volume from a keyword that "
            "another prompt shares. That keyword's volume is counted once in every total, so "
            "section totals can add up to more than the headline."
        )
    if 0 < coverage.answers_scored < coverage.answers_naming:
        notes.append(
            f"Sentiment has been scored in {coverage.answers_scored} of "
            f"{coverage.answers_naming} answers that name the brand or a rival. The sentiment "
            "split covers those answers only."
        )
    overall = next((row for row in citation_mix if row.owner == "all"), None)
    unfiled = (
        next((t for t in overall.types if t.page_type == UNCLASSIFIED), None) if overall else None
    )
    if overall and unfiled and unfiled.share >= _UNCLASSIFIED_NOTE_SHARE:
        notes.append(
            f"{unfiled.citations} of {overall.citations} citations ({unfiled.pages} pages) point "
            "at pages whose address and title do not say what kind of page they are. They are "
            "shown as not classified, never guessed; the page reader (`scripts/enrich.py "
            "pages`) files them."
        )
    if scope.unanswered_pairs:
        notes.append(
            f"{scope.unanswered_pairs} prompt and platform pair(s) were planned and hold no "
            "stored answer. They are in no rate on this page."
        )
    if scope.empty_answers:
        notes.append(
            f"{scope.empty_answers} answer(s) came back with no text. They stay in every "
            "denominator, as they do in the workbook."
        )
    if scope.collapsed:
        notes.append(f"{scope.collapsed} byte-identical repeat answer(s) were counted once.")
    if scope.branded_prompts:
        notes.append(
            f"{scope.branded_prompts} of {scope.prompts} prompts contain the brand name; the "
            "non-branded rate leaves them out."
        )
    if len(scope.runs) > 1:
        notes.append(
            f"{len(scope.runs)} runs are pooled. Rates are counts over all their answers, "
            "never a mean of per-run rates."
        )
    if headline.visibility.total and headline.visibility.total < _SMALL_SAMPLE:
        notes.append(
            f"Fewer than {_SMALL_SAMPLE} answers are in scope. Read the interval before the rate."
        )
    return notes
