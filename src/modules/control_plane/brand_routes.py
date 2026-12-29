"""The brand performance view of one project (ADR 0039).

Read-only, like the Visibility overview beside it: every figure is counted on
request from stored answers. It spends nothing and writes nothing.
"""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.concurrency import run_in_threadpool

from src.core.sqlite import connect
from src.integrations.schemas import Engine
from src.modules.brand.rollup import build_brand_performance
from src.modules.brand.schemas import BrandPerformance, QuestionKind
from src.modules.control_plane.store import ProjectStore
from src.modules.control_plane.visibility_routes import MAX_ROW_LIMIT
from src.modules.enrichment.store import EnrichmentStore
from src.modules.reporting.visibility import DEFAULT_ROW_LIMIT
from src.modules.reporting.visibility_inputs import load_enrichment
from src.modules.research.store import ResearchStore

__all__ = ["register_brand_routes"]


def register_brand_routes(app: FastAPI, *, store: ProjectStore, db_path: Path) -> None:
    """Install `GET /api/projects/{id}/brand-performance`."""
    # Built here, once: opening a store creates its tables, and a read route must not.
    research = ResearchStore(db_path)
    vendor = EnrichmentStore(db_path)

    def _view(
        project_id: str,
        period: str | None,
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
            max_length=7,
            description="`latest` (the newest month with a run), `all`, or a month `YYYY-MM`.",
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
        return await run_in_threadpool(_view, project_id, period, engine, topic, names, limit)
