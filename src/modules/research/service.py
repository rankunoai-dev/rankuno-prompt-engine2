"""One assembly of the research view, for every door onto it (ADR 0033, ADR 0035).

The command line and, later, the control plane both build the same
`ResearchView` from the same stored rows. A figure an analyst sends a client
must not depend on which route produced it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from src.core.config import Settings
from src.modules.prompt_tracking.schemas import AnswerSample, ClientProfile
from src.modules.research.brands import RUBRIC_VERSION, BrandJudge, discover_brands
from src.modules.research.harvest import (
    Harvest,
    PromptCandidate,
    known_brands,
    prompt_candidates,
)
from src.modules.research.matrix import (
    Entity,
    MatrixRow,
    PromptInfo,
    SourceRow,
    answer_facts,
    candidates,
    entities_for,
    prompt_rows,
    reader_recall,
    source_rows,
    topic_rows,
)
from src.modules.research.schemas import (
    BrandCandidate,
    BrandDecision,
    BrandSighting,
    DiscoveryResult,
    DiscoverySummary,
    PromptDecision,
)
from src.modules.research.store import ResearchStore

__all__ = ["ResearchView", "build_view", "run_discovery"]


@dataclass(frozen=True)
class ResearchView:
    """Everything the research workbook and screens show for one project."""

    project: str
    client: ClientProfile
    entities: list[Entity]
    brands: list[BrandCandidate]
    topics: list[MatrixRow]
    prompts: list[MatrixRow]
    prompt_engines: list[MatrixRow]
    sources: list[SourceRow]
    answers: int
    answers_read: int
    reader_found: int = 0
    reader_expected: int = 0
    discovery_spend_usd: float = 0.0
    generated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    new_prompts: list[PromptCandidate] = field(default_factory=list)
    pages: int = 0
    """Stored result pages the new prompts were read from (ADR 0035)."""
    page_prompts: int = 0
    """Tracked prompts that have at least one stored result page."""
    volumes_known: int = 0
    """Tracked prompts with a search volume on file."""
    tracked_prompts: int = 0
    """Prompts on the project, including any added since the last run."""


def build_view(  # noqa: PLR0913 - the stored rows of five tables, each named
    project: str,
    client: ClientProfile,
    samples: Sequence[AnswerSample],
    prompts: Mapping[str, PromptInfo],
    sightings: Sequence[BrandSighting],
    decisions: Sequence[BrandDecision],
    *,
    answers_read: int,
    discovery_spend_usd: float = 0.0,
    now: datetime | None = None,
    harvest: Harvest | None = None,
    prompt_decisions: Sequence[PromptDecision] = (),
    candidate_volumes: Mapping[str, int] | None = None,
) -> ResearchView:
    """Pure assembly: stored answers, pages, sightings and rulings in; every table out.

    Args:
        project: The project's name, for the workbook's title.
        client: Who the research is for.
        samples: The project's stored answers.
        prompts: What the tracker holds about each tracked prompt, by prompt id.
        sightings: Brands the reader found in those answers.
        decisions: The project's rulings on brands.
        answers_read: Stored answers read for brands so far.
        discovery_spend_usd: What that reading has cost.
        now: Clock override for tests.
        harvest: Texts read off the project's stored result pages (ADR 0035).
        prompt_decisions: The project's rulings on harvested prompts.
        candidate_volumes: Search volume on file for a harvested text, by `prompt_key`.
    """
    entities = entities_for(client, decisions)
    facts = answer_facts(samples, entities, sightings=sightings)
    exact = {e.key: sum(1 for f in facts if e.key in f.named) for e in entities}
    found, expected = reader_recall(samples, entities, sightings)
    brands = candidates(sightings, decisions, answers_read=answers_read, exact=exact)
    pages = harvest or Harvest()
    return ResearchView(
        project=project,
        client=client,
        entities=entities,
        brands=brands,
        topics=topic_rows(facts, entities, prompts),
        prompts=prompt_rows(facts, entities, prompts),
        prompt_engines=prompt_rows(facts, entities, prompts, by_engine=True),
        sources=source_rows(facts, entities, client),
        answers=len(facts),
        answers_read=answers_read,
        reader_found=found,
        reader_expected=expected,
        discovery_spend_usd=discovery_spend_usd,
        generated_at=now or datetime.now(UTC),
        new_prompts=prompt_candidates(
            pages,
            prompts,
            brands=known_brands(
                entities, decisions, brands, tracked=[p.prompt_text for p in prompts.values()]
            ),
            decisions=prompt_decisions,
            volumes=candidate_volumes,
            engines=sorted({f.engine for f in facts}),
        ),
        pages=pages.pages,
        page_prompts=pages.prompts,
        volumes_known=sum(1 for info in prompts.values() if info.search_volume > 0),
        tracked_prompts=len(prompts),
    )


def run_discovery(  # noqa: PLR0913 - the pass's inputs and its two limits
    store: ResearchStore,
    judge: BrandJudge,
    samples: Sequence[AnswerSample],
    client: ClientProfile,
    settings: Settings,
    *,
    prompt_texts: Mapping[str, str],
    budget_usd: float | None = None,
    run_id: str | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> DiscoverySummary:
    """Read the answers nobody has read yet, store what they name, and say what it cost.

    Answers read under this judge model and rubric are skipped and identical
    answers are copied, so a second pass pays only for what is new. Each
    answer is stored the moment it is read, so an interrupted pass keeps
    everything it has paid for.
    """
    prompt_ids = sorted({s.prompt_id for s in samples})
    result = discover_brands(
        judge,
        samples,
        client,
        settings,
        prompt_texts=prompt_texts,
        scanned=store.scanned_keys(prompt_ids, model=judge.model, rubric_version=RUBRIC_VERSION),
        known_texts=store.known_texts(prompt_ids, model=judge.model, rubric_version=RUBRIC_VERSION),
        budget_usd=budget_usd,
        run_id=run_id,
        progress=progress,
        sink=lambda scan, found: store.record(DiscoveryResult(scans=[scan], sightings=list(found))),
    )
    return result.summary
