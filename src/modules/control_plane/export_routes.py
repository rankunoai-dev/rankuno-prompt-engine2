"""`POST /api/export`: a screen, saved as a file (ADR 0038).

Three decisions here are about safety rather than plumbing:

* **It needs no owner credential.** The caller already read these numbers
  through open reads (ADR 0019) and gets back only what they sent. It sits
  outside `/api/projects/{id}` for that reason.
* **The brand is looked up, never posted.** A caller names a project; the
  colour, names and logo come from the store. An internal document (costs,
  runs) is never dressed as a client's.
* **Size and concurrency are bounded.** Rendering is real CPU work in the one
  process that also runs the crawls (ADR 0018).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any, Final

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute

from src.core.branding import Brand
from src.core.logger import get_logger
from src.modules.control_plane.store import ProjectStore
from src.modules.exporting.layout import Dress
from src.modules.exporting.render import file_name, render
from src.modules.exporting.schemas import MEDIA_TYPES, ExportDocument, FileFormat
from src.modules.reporting.store import ReportStore

__all__ = ["MAX_BODY_BYTES", "register_export_routes"]

_logger = get_logger("modules.control_plane.export_routes")

MAX_BODY_BYTES: Final = 25_000_000
_AT_ONCE: Final = 2
_WAIT_SECONDS: Final = 30.0


class _CappedRoute(APIRoute):
    """Bounds the size of a body, and how many are parsed and rendered at once.

    The wait for a turn happens here, on the event loop, so a queue of exports
    holds none of the worker threads the other routes run in.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        """Wrap the normal handler with the size check."""
        inner = super().get_route_handler()

        async def _handler(request: Request) -> Response:
            length = request.headers.get("content-length", "")
            if not length.isdigit():
                return JSONResponse(
                    status_code=411, content={"detail": "Content-Length is needed."}
                )
            if int(length) > MAX_BODY_BYTES:
                detail = "This selection is too large for one file. Narrow the filters and retry."
                return JSONResponse(status_code=413, content={"detail": detail})
            slots: asyncio.Semaphore = request.app.state.export_slots
            # Read first (it is kept on the request), so a slow upload holds no slot.
            await request.body()
            try:
                await asyncio.wait_for(slots.acquire(), timeout=_WAIT_SECONDS)
            except TimeoutError:
                detail = "Other files are being made. Try again in a moment."
                return JSONResponse(status_code=429, content={"detail": detail})
            try:
                return await inner(request)
            except RequestValidationError as exc:
                # The default reply echoes the posted value, which may be a whole
                # table, or a NaN that cannot be written as JSON.
                errors = [{k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()]
                return JSONResponse(status_code=422, content={"detail": errors[:20]})
            finally:
                slots.release()

        return _handler


def _dress(document: ExportDocument, store: ProjectStore, reports: ReportStore) -> Dress:
    """The brand of the named project, or the house style."""
    now = datetime.now(UTC)
    if document.project_id is None or document.internal:
        return Dress(brand=Brand(), client=None, logo=None, made_at=now)
    project = store.get_project(document.project_id)
    brand = project.brand
    logo = None
    if brand.logo_id:
        path = reports.logo_path(brand.logo_id)
        logo = path.read_bytes() if path.exists() else None
    client = brand.client_name or project.client.brand_name
    return Dress(brand=brand, client=client, logo=logo, made_at=now)


def register_export_routes(app: FastAPI, *, store: ProjectStore, reports: ReportStore) -> None:
    """Install the export route."""
    # On the app, not in the route: FastAPI may build a route's handler per request.
    app.state.export_slots = asyncio.Semaphore(_AT_ONCE)
    router = APIRouter(route_class=_CappedRoute)

    # A plain `def`: FastAPI runs it in a worker thread, so a long file does
    # not hold up every other request.
    @router.post("/api/export", response_class=Response)
    def export_document(body: ExportDocument, format: FileFormat, request: Request) -> Response:
        """Render the posted document and return the file."""
        from src.modules.control_plane.client_auth import ClientRole, ClientUserPublic

        client_user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        if (
            body.project_id is not None
            and client_user is not None
            and client_user.role == ClientRole.CLIENT
            and body.project_id not in client_user.project_ids
        ):
            raise KeyError(body.project_id)
        dress = _dress(body, store, reports)
        data = render(body, format, dress)
        _logger.info(
            "export_rendered",
            extra={
                "project_id": body.project_id,
                "format": format.value,
                "blocks": len(body.blocks),
                "bytes": len(data),
            },
        )
        name = file_name(body, format, dress)
        return Response(
            content=data,
            media_type=MEDIA_TYPES[format],
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
            },
        )

    app.include_router(router)
