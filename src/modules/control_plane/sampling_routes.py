"""The sampling dry run: what the next crawl will do and cost (ADR 0025).

Read-only, so it sits outside the owner guard; the policy itself is a project
field changed through `PUT /api/projects/{id}`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.concurrency import run_in_threadpool

from src.modules.control_plane.client_auth import ClientRole, ClientUserPublic
from src.modules.control_plane.runner import ProjectRunner
from src.modules.control_plane.schemas import SamplingView

__all__ = ["register_sampling_routes"]


def register_sampling_routes(
    app: FastAPI,
    *,
    runner: ProjectRunner,
    project_read: Sequence[Any] | None = None,
) -> None:
    """Install `GET /api/projects/{id}/sampling`."""

    @app.get(
        "/api/projects/{project_id}/sampling",
        response_model=SamplingView,
        dependencies=list(project_read) if project_read else [],
    )
    async def sampling(
        request: Request,
        project_id: str,
        policy: str | None = Query(default=None, pattern="^(fixed|save|reallocate)$"),
    ) -> SamplingView:
        """Every pair's stability and the next crawl's plan; `?policy=` simulates."""
        view = await run_in_threadpool(runner.sampling_view, project_id, policy)
        client_user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        if client_user is not None and client_user.role == ClientRole.CLIENT:
            view.summary.est_cost_planned_usd = None
            view.summary.est_cost_baseline_usd = None
        return view
