"""The brand performance view of one project (ADR 0039 to 0042, 0044).

Every figure is counted on request from stored answers, like the Visibility
overview beside it, and no route here spends anything. Two routes write, both an
owner's ruling and neither a model call: on a theme (approve, rename, merge,
dismiss) and on an advice card (approve, dismiss). The model passes that propose
themes and write advice are commands (`scripts/research.py themes`, `advice`),
never routes.
"""

from __future__ import annotations

from contextlib import closing
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, Query
from fastapi.concurrency import run_in_threadpool

from src.core.sqlite import connect
from src.integrations.schemas import Engine
from src.modules.brand.advice_store import AdviceStore
from src.modules.brand.periods import Grain
from src.modules.brand.priorities import build_brand_advice
from src.modules.brand.rollup import build_brand_performance
from src.modules.brand.schemas import (
    AdviceCard,
    AdviceRuling,
    BrandAdvice,
    BrandPerformance,
    BrandSentimentView,
    BrandTheme,
    BrandThemes,
    BrandTrend,
    QuestionKind,
    ThemeRuling,
)
from src.modules.brand.sentiment import (
    DEFAULT_SENTENCES,
    MAX_SENTENCES,
    build_brand_sentiment,
)
from src.modules.brand.theme_sorter import brand_names, clean_label
from src.modules.brand.theme_store import ThemeStore
from src.modules.brand.themes import DEFAULT_QUOTES, MAX_QUOTES, build_brand_themes
from src.modules.brand.trend import DEFAULT_POINTS, MAX_POINTS, build_brand_trend
from src.modules.control_plane.project_access import ProjectAccessGuard
from src.modules.control_plane.store import ProjectStore
from src.modules.control_plane.visibility_routes import MAX_ROW_LIMIT
from src.modules.enrichment.store import EnrichmentStore
from src.modules.reporting.visibility import DEFAULT_ROW_LIMIT
from src.modules.reporting.visibility_inputs import load_enrichment
from src.modules.research.store import ResearchStore

__all__ = ["register_brand_routes"]


def register_brand_routes(
    app: FastAPI, *, store: ProjectStore, db_path: Path, guard: ProjectAccessGuard
) -> None:
    """Install `GET /api/projects/{id}/brand-performance` and the views beside it."""
    # Built here, once: opening a store creates its tables, and a read route must not.
    research = ResearchStore(db_path)
    vendor = EnrichmentStore(db_path)
    theme_store = ThemeStore(db_path)
    advice_store = AdviceStore(db_path)
    owner_only = [Depends(guard.require_write)]

    def _view(  # noqa: PLR0913 - the route's own filters
        project_id: str,
        period: str | None,
        days: tuple[date | None, date | None],
        engines: list[Engine] | None,
        topic: str | None,
        names: QuestionKind | None,
        limit: int,
    ) -> BrandPerformance:
        project = store.get_project(project_id)
        tracked = [p.prompt_id for p in store.list_prompts(project_id)]
        with closing(connect(db_path)) as conn:
            return build_brand_performance(
                conn,
                project.client,
                tracked,
                period=period,
                date_from=days[0],
                date_to=days[1],
                engines=[e.value for e in engines] if engines else None,
                topic=topic,
                names=names,
                limit=limit,
                enrichment=load_enrichment(
                    conn,
                    research,
                    project_id=project.id,
                    lob=project.client.lob,
                    vendor=vendor,
                ),
            )

    @app.get("/api/projects/{project_id}/brand-performance", response_model=BrandPerformance)
    async def brand_performance(
        project_id: str,
        period: str | None = Query(
            default=None,
            max_length=8,
            description="`latest` (the newest month with a run), `all`, a month `YYYY-MM` or "
            "an ISO week `YYYY-Www`.",
        ),
        date_from: date | None = Query(  # noqa: B008 - FastAPI reads the default
            default=None, alias="from", description="First day to read. Dates win over `period`."
        ),
        date_to: date | None = Query(  # noqa: B008 - as above
            default=None, alias="to", description="Last day to read."
        ),
        engine: list[Engine] | None = Query(  # noqa: B008 - FastAPI reads the default
            default=None, description="Keep only these platforms; repeat the parameter."
        ),
        topic: str | None = Query(default=None, max_length=300, description="Keep one topic."),
        names: QuestionKind | None = Query(  # noqa: B008 - as above
            default=None, description="Keep questions naming the client, a rival, or neither."
        ),
        limit: int = Query(default=DEFAULT_ROW_LIMIT, ge=1, le=MAX_ROW_LIMIT),
    ) -> BrandPerformance:
        """Every tracked brand compared, with the questions and sources behind it."""
        return await run_in_threadpool(
            _view, project_id, period, (date_from, date_to), engine, topic, names, limit
        )

    def _trend(  # noqa: PLR0913 - the route's own filters
        project_id: str,
        grain: Grain,
        days: tuple[date | None, date | None],
        engines: list[Engine] | None,
        topic: str | None,
        names: QuestionKind | None,
        matched: bool,
        points: int,
    ) -> BrandTrend:
        project = store.get_project(project_id)
        tracked = [p.prompt_id for p in store.list_prompts(project_id)]
        with closing(connect(db_path)) as conn:
            return build_brand_trend(
                conn,
                project.client,
                tracked,
                grain=grain,
                date_from=days[0],
                date_to=days[1],
                engines=[e.value for e in engines] if engines else None,
                topic=topic,
                names=names,
                matched=matched,
                points=points,
                enrichment=load_enrichment(
                    conn,
                    research,
                    project_id=project.id,
                    lob=project.client.lob,
                    vendor=vendor,
                ),
            )

    @app.get("/api/projects/{project_id}/brand-performance/trend", response_model=BrandTrend)
    async def brand_trend(  # noqa: PLR0913 - one query parameter per filter
        project_id: str,
        grain: Grain = Query(  # noqa: B008 - FastAPI reads the default
            default="week", description="One point per `week` or `month`."
        ),
        date_from: date | None = Query(  # noqa: B008 - as above
            default=None, alias="from", description="First day to read."
        ),
        date_to: date | None = Query(  # noqa: B008 - as above
            default=None, alias="to", description="Last day to read."
        ),
        engine: list[Engine] | None = Query(  # noqa: B008 - as above
            default=None, description="Keep only these platforms; repeat the parameter."
        ),
        topic: str | None = Query(default=None, max_length=300, description="Keep one topic."),
        names: QuestionKind | None = Query(  # noqa: B008 - as above
            default=None, description="Keep questions naming the client, a rival, or neither."
        ),
        matched: bool = Query(
            default=False, description="Count only the questions answered in every period shown."
        ),
        points: int = Query(default=DEFAULT_POINTS, ge=1, le=MAX_POINTS),
    ) -> BrandTrend:
        """Every tracked brand period by period. Reads only; a period without a run is a gap."""
        return await run_in_threadpool(
            _trend, project_id, grain, (date_from, date_to), engine, topic, names, matched, points
        )

    def _sentiment(  # noqa: PLR0913 - the route's own filters
        project_id: str,
        period: str | None,
        days: tuple[date | None, date | None],
        engines: list[Engine] | None,
        topic: str | None,
        names: QuestionKind | None,
        limit: int,
    ) -> BrandSentimentView:
        project = store.get_project(project_id)
        tracked = [p.prompt_id for p in store.list_prompts(project_id)]
        with closing(connect(db_path)) as conn:
            return build_brand_sentiment(
                conn,
                project.client,
                tracked,
                decisions=research.decisions(project_id),
                period=period,
                date_from=days[0],
                date_to=days[1],
                engines=[e.value for e in engines] if engines else None,
                topic=topic,
                names=names,
                limit=limit,
            )

    @app.get(
        "/api/projects/{project_id}/brand-performance/sentiment",
        response_model=BrandSentimentView,
    )
    async def brand_sentiment(
        project_id: str,
        period: str | None = Query(
            default=None,
            max_length=8,
            description="`latest` (the newest month with a run), `all`, a month `YYYY-MM` or "
            "an ISO week `YYYY-Www`.",
        ),
        date_from: date | None = Query(  # noqa: B008 - FastAPI reads the default
            default=None, alias="from", description="First day to read. Dates win over `period`."
        ),
        date_to: date | None = Query(  # noqa: B008 - as above
            default=None, alias="to", description="Last day to read."
        ),
        engine: list[Engine] | None = Query(  # noqa: B008 - as above
            default=None, description="Keep only these platforms; repeat the parameter."
        ),
        topic: str | None = Query(default=None, max_length=300, description="Keep one topic."),
        names: QuestionKind | None = Query(  # noqa: B008 - as above
            default=None, description="Keep questions naming the client, a rival, or neither."
        ),
        limit: int = Query(
            default=DEFAULT_SENTENCES, ge=1, le=MAX_SENTENCES, description="Sentences listed."
        ),
    ) -> BrandSentimentView:
        """How answers describe each brand, with every scored sentence. Reads only."""
        return await run_in_threadpool(
            _sentiment, project_id, period, (date_from, date_to), engine, topic, names, limit
        )

    def _themes(  # noqa: PLR0913 - the route's own filters
        project_id: str,
        period: str | None,
        days: tuple[date | None, date | None],
        engines: list[Engine] | None,
        topic: str | None,
        names: QuestionKind | None,
        brand: str | None,
        quotes: int,
    ) -> BrandThemes:
        project = store.get_project(project_id)
        tracked = [p.prompt_id for p in store.list_prompts(project_id)]
        with closing(connect(db_path)) as conn:
            return build_brand_themes(
                conn,
                project.client,
                tracked,
                themes=theme_store.themes(project_id),
                phrases=theme_store.phrases(project_id),
                decisions=research.decisions(project_id),
                period=period,
                date_from=days[0],
                date_to=days[1],
                engines=[e.value for e in engines] if engines else None,
                topic=topic,
                names=names,
                quotes_for=brand,
                quotes=quotes,
            )

    @app.get("/api/projects/{project_id}/brand-performance/themes", response_model=BrandThemes)
    async def brand_themes(  # noqa: PLR0913 - one query parameter per filter
        project_id: str,
        period: str | None = Query(
            default=None,
            max_length=8,
            description="`latest` (the newest month with a run), `all`, a month `YYYY-MM` or "
            "an ISO week `YYYY-Www`.",
        ),
        date_from: date | None = Query(  # noqa: B008 - FastAPI reads the default
            default=None, alias="from", description="First day to read. Dates win over `period`."
        ),
        date_to: date | None = Query(  # noqa: B008 - as above
            default=None, alias="to", description="Last day to read."
        ),
        engine: list[Engine] | None = Query(  # noqa: B008 - as above
            default=None, description="Keep only these platforms; repeat the parameter."
        ),
        topic: str | None = Query(default=None, max_length=300, description="Keep one topic."),
        names: QuestionKind | None = Query(  # noqa: B008 - as above
            default=None, description="Keep questions naming the client, a rival, or neither."
        ),
        brand: str | None = Query(
            default=None, max_length=200, description="The tracked brand to quote; the client."
        ),
        quotes: int = Query(
            default=DEFAULT_QUOTES,
            ge=0,
            le=MAX_QUOTES,
            description="Sentences quoted per theme and polarity.",
        ),
    ) -> BrandThemes:
        """What answers say about each brand, by theme. Reads only; counts are stored sentences."""
        return await run_in_threadpool(
            _themes, project_id, period, (date_from, date_to), engine, topic, names, brand, quotes
        )

    def _rule(project_id: str, theme_key: str, body: ThemeRuling) -> BrandTheme:
        project = store.get_project(project_id)
        if theme_store.theme(project_id, theme_key) is None:
            raise KeyError(theme_key)
        if body.merge_into is not None:
            if body.status is not None or body.label is not None:
                msg = "Merging is a ruling of its own: give `merge_into` alone."
                raise ValueError(msg)
            if body.merge_into == theme_key:
                msg = "A theme cannot be merged into itself."
                raise ValueError(msg)
            kept = theme_store.merge(
                project_id, theme_key, body.merge_into, decided_by=body.decided_by
            )
            if kept is None:
                raise KeyError(body.merge_into)
            return kept
        if body.status is None and body.label is None:
            msg = "Give a status, a new name, or a theme to merge into."
            raise ValueError(msg)
        label = None
        if body.label is not None:
            brands = brand_names(project.client, research.decisions(project_id))
            label = clean_label(body.label, brands)
            if label is None:
                msg = (
                    "A theme name is 2 to 40 letters, digits or spaces, and is not the name "
                    "of a tracked brand."
                )
                raise ValueError(msg)
        ruled = theme_store.rule(
            project_id, theme_key, status=body.status, label=label, decided_by=body.decided_by
        )
        if ruled is None:
            raise KeyError(theme_key)
        return ruled

    @app.put(
        "/api/projects/{project_id}/brand-performance/themes/{theme_key}",
        response_model=BrandTheme,
        dependencies=owner_only,
    )
    async def rule_theme(project_id: str, theme_key: str, body: ThemeRuling) -> BrandTheme:
        """Approve, dismiss, rename or merge one theme. Spends nothing; calls no model."""
        return await run_in_threadpool(_rule, project_id, theme_key, body)

    def _advice(
        project_id: str,
        period: str | None,
        days: tuple[date | None, date | None],
        engines: list[Engine] | None,
        topic: str | None,
        names: QuestionKind | None,
    ) -> BrandAdvice:
        project = store.get_project(project_id)
        tracked = [p.prompt_id for p in store.list_prompts(project_id)]
        with closing(connect(db_path)) as conn:
            return build_brand_advice(
                conn,
                project.client,
                tracked,
                cards=advice_store.cards(project_id),
                themes=theme_store.themes(project_id),
                phrases=theme_store.phrases(project_id),
                enrichment=load_enrichment(
                    conn,
                    research,
                    project_id=project.id,
                    lob=project.client.lob,
                    vendor=vendor,
                ),
                period=period,
                date_from=days[0],
                date_to=days[1],
                engines=[e.value for e in engines] if engines else None,
                topic=topic,
                names=names,
            )

    @app.get("/api/projects/{project_id}/brand-performance/advice", response_model=BrandAdvice)
    async def brand_advice(
        project_id: str,
        period: str | None = Query(
            default=None,
            max_length=8,
            description="`latest` (the newest month with a run), `all`, a month `YYYY-MM` or "
            "an ISO week `YYYY-Www`.",
        ),
        date_from: date | None = Query(  # noqa: B008 - FastAPI reads the default
            default=None, alias="from", description="First day to read. Dates win over `period`."
        ),
        date_to: date | None = Query(  # noqa: B008 - as above
            default=None, alias="to", description="Last day to read."
        ),
        engine: list[Engine] | None = Query(  # noqa: B008 - as above
            default=None, description="Keep only these platforms; repeat the parameter."
        ),
        topic: str | None = Query(default=None, max_length=300, description="Keep one topic."),
        names: QuestionKind | None = Query(  # noqa: B008 - as above
            default=None, description="Keep questions naming the client, a rival, or neither."
        ),
    ) -> BrandAdvice:
        """The scope's priorities, counted, and the stored advice. Reads only; calls no model."""
        return await run_in_threadpool(
            _advice, project_id, period, (date_from, date_to), engine, topic, names
        )

    def _rule_advice(project_id: str, advice_id: str, body: AdviceRuling) -> AdviceCard:
        store.get_project(project_id)
        ruled = advice_store.rule(
            project_id, advice_id, status=body.status, decided_by=body.decided_by
        )
        if ruled is None:
            raise KeyError(advice_id)
        return ruled

    @app.put(
        "/api/projects/{project_id}/brand-performance/advice/{advice_id}",
        response_model=AdviceCard,
        dependencies=owner_only,
    )
    async def rule_advice(project_id: str, advice_id: str, body: AdviceRuling) -> AdviceCard:
        """Approve or dismiss one advice card. Spends nothing; calls no model."""
        return await run_in_threadpool(_rule_advice, project_id, advice_id, body)
