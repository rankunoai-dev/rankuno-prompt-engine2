"""The visibility overview of one project (ADR 0034).

Read-only, so it sits outside the owner guard like the sampling dry run: it
captures nothing, spends nothing and writes nothing. Every figure is computed
on request from answers already stored, in the project's own line of business.
What a paid pass has stored (brands, volumes, traffic) is read and shown; the
passes themselves are started elsewhere, by an owner, with a stated cost.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query
from fastapi.concurrency import run_in_threadpool

from src.core.sqlite import connect
from src.integrations.schemas import Engine
from src.modules.control_plane.store import ProjectStore
from src.modules.enrichment.service import semrush_database
from src.modules.enrichment.store import EnrichmentStore
from src.modules.reporting.visibility import DEFAULT_ROW_LIMIT, VisibilityOverview, build_overview
from src.modules.reporting.visibility_inputs import load_enrichment
from src.modules.research.store import ResearchStore

__all__ = ["MAX_ROW_LIMIT", "register_visibility_routes"]

MAX_ROW_LIMIT = 1000


def register_visibility_routes(
    app: FastAPI,
    *,
    store: ProjectStore,
    db_path: Path,
    default_database: str = "us",
    project_read: Sequence[Any] | None = None,
) -> None:
    """Install `GET /api/projects/{id}/visibility`.

    Args:
        app: The application to add the route to.
        store: Where projects are read from.
        db_path: The tracker database.
        default_database: `SEMRUSH_DATABASE`, used for a project with no locale.
        project_read: FastAPI dependency list for client-role project isolation.
    """
    # Constructed once, here: opening a store creates its tables, and a read
    # route must not be the thing that changes the schema.
    research = ResearchStore(db_path)
    vendor = EnrichmentStore(db_path)

    def _overview(
        project_id: str, period: str | None, engines: list[Engine] | None, limit: int
    ) -> VisibilityOverview:
        project = store.get_project(project_id)
        with closing(connect(db_path)) as conn:
            return build_overview(
                conn,
                project.client,
                period=period,
                engines=[e.value for e in engines] if engines else None,
                limit=limit,
                enrichment=load_enrichment(
                    conn,
                    research,
                    project_id=project.id,
                    lob=project.client.lob,
                    vendor=vendor,
                    database=semrush_database(
                        project.locale.country if project.locale else None, default_database
                    ),
                ),
            )

    @app.get(
        "/api/projects/{project_id}/visibility",
        response_model=VisibilityOverview,
        dependencies=list(project_read) if project_read else [],
    )
    async def visibility(
        project_id: str,
        period: str | None = Query(
            default=None,
            max_length=7,
            description="`latest` (the newest month with a run), `all`, or a month `YYYY-MM`.",
        ),
        engine: list[Engine] | None = Query(  # noqa: B008 - FastAPI reads the default
            default=None, description="Keep only these platforms; repeat the parameter."
        ),
        limit: int = Query(
            default=DEFAULT_ROW_LIMIT,
            ge=1,
            le=MAX_ROW_LIMIT,
            description="Rows per table. Counters always carry the true totals.",
        ),
    ) -> VisibilityOverview:
        """How often the brand appears, where, beside which sources, and where it is absent."""
        return await run_in_threadpool(_overview, project_id, period, engine, limit)
