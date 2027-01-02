"""FastAPI application: JSON API plus the single-page control-plane UI.

Routes are thin: validation is done by the `StrictModel`s, persistence by
`ProjectStore`, scheduling and execution by `ProjectRunner`, queuing and
progress by `JobManager`. `KeyError` from the store or job manager becomes 404;
`ValueError` (bad interval, bad import) becomes 400.

A run request returns 202 with a `RunJob` immediately; the page polls
`GET /api/jobs/{id}` for progress and completion.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, time
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.core.config import Settings, get_settings
from src.core.logger import get_logger
from src.integrations.schemas import Engine
from src.integrations.usage import get_usage_ledger
from src.modules.control_plane.auth import BasicAuthMiddleware
from src.modules.control_plane.client_auth import ClientRole, ClientUserPublic, UserStore
from src.modules.control_plane.client_middleware import ClientAuthMiddleware
from src.modules.control_plane.client_routes import register_client_routes
from src.modules.control_plane.crawler_routes import register_crawler_routes
from src.modules.control_plane.export_routes import register_export_routes
from src.modules.control_plane.jobs import JobManager, QueueFull
from src.modules.control_plane.project_access import register_project_access
from src.modules.control_plane.prompt_files import extract_prompts
from src.modules.control_plane.report_routes import register_report_routes
from src.modules.control_plane.runner import ProjectRunner, engine_options
from src.modules.control_plane.sampling_routes import register_sampling_routes
from src.modules.control_plane.schemas import (
    INTERVAL_PRESETS,
    ActionCard,
    ActionUpdate,
    ConsolidatedPosition,
    ConsolidateRequest,
    Consolidation,
    InsightsView,
    PositionsView,
    Project,
    ProjectCreate,
    ProjectRunRecord,
    ProjectUpdate,
    PromptDetail,
    PromptResult,
    RunJob,
    RunRequest,
    TrackedPrompt,
    TrackedPromptCreate,
    TrackedPromptUpdate,
)
from src.modules.control_plane.store import ProjectStore
from src.modules.control_plane.visibility_routes import register_visibility_routes
from src.modules.prompt_tracking.atlas_export import export_atlas
from src.modules.prompt_tracking.costing import CostReport, build_cost_report
from src.modules.prompt_tracking.inputs import parse_prompt_lines
from src.modules.prompt_tracking.schemas import AnswerSample
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.reporting.citation_sheet import citation_sheet_loader
from src.modules.reporting.schemas import MAX_TREND_WINDOWS, WorkbookRequest
from src.modules.reporting.store import ReportStore
from src.modules.reporting.workbook import WorkbookOptions
from src.modules.reporting.worker import ReportInputs, ReportWorker, WorkbookInputs

__all__ = ["STATIC_DIR", "UI_DIST", "create_app"]

STATIC_DIR = Path(__file__).resolve().parent / "static"
_REPO_ROOT = Path(__file__).resolve().parents[3]
# Built React front end (`cd ui && npm run build`). Served at `/` when present;
# the hand-written page stays reachable at `/legacy` until parity is confirmed.
UI_DIST = _REPO_ROOT / "ui" / "dist"


_logger = get_logger(__name__)


def _ui_index() -> Path | None:
    index = UI_DIST / "index.html"
    return index if index.exists() else None


class ImportBody(BaseModel):
    """Prompts-file text posted from the browser (files are read client-side)."""

    text: str = Field(min_length=1, max_length=2_000_000)


class ParsedPrompt(BaseModel):
    """One prompt a file was read as, before anything is stored."""

    prompt_text: str
    keyword: str | None = None
    subtopic: str | None = None


class PromptFileResult(BaseModel):
    """What a file was read as, and what was done with it.

    `added` is empty on a preview. The UI shows the parse first because an
    import that read the wrong column produces three hundred prompts whose ids
    are already minted, and a prompt_id is never recomputed (ADR 0016).
    """

    filename: str
    found: int
    parsed: list[ParsedPrompt]
    added: list[TrackedPrompt] = Field(default_factory=list)
    skipped: int = 0
    """Prompts the project already tracks, or rows too short to be a prompt."""


class RunRow(BaseModel):
    """One row of a project's runs table."""

    run_id: str
    started_at: str
    finished_at: str
    prompts_selected: int
    engine_calls: int
    failed_engine_calls: int
    estimated_cost_usd: float | None = None
    report_path: str | None = None


def create_app(
    store: ProjectStore,
    db: TimeSeriesDB,
    runner: ProjectRunner,
    jobs: JobManager | None = None,
    settings: Callable[[], Settings] | None = None,
) -> FastAPI:
    """Build the application with injected collaborators.

    `settings` supplies the configuration the costing report compares against
    and the Basic-auth credential; tests inject a hermetic one. With
    `CONTROL_PLANE_USER`/`CONTROL_PLANE_PASSWORD` set, every request except
    `/api/health` must carry them (ADR 0018).
    """
    app = FastAPI(title="RankUno Prompt Engine - Control Plane", version="0.3.0")
    manager = jobs or JobManager(runner, store)
    store_settings = settings or get_settings
    active = store_settings()

    # -- Auth middleware: client auth (Bearer+Basic) or plain Basic auth ----
    users: UserStore | None = None
    if active.client_auth_enabled:
        users = UserStore(active.tracker_db_path)
        users.cleanup_expired()
        bootstrap_secret = active.client_bootstrap_password
        if bootstrap_secret and not users.has_users():
            bootstrap_pw = bootstrap_secret.get_secret_value()
            if len(bootstrap_pw) < 12:
                _logger.error(
                    "bootstrap_password_too_short",
                    extra={"min_length": 12},
                )
            else:
                from src.modules.control_plane.client_auth import ClientUserCreate

                try:
                    users.create_user(
                        ClientUserCreate(
                            username="admin",
                            password=bootstrap_pw,
                            display_name="Bootstrap admin",
                            role=ClientRole.MASTER,
                        )
                    )
                    _logger.info("bootstrap_master_created")
                except ValueError as exc:
                    _logger.warning("bootstrap_master_exists", extra={"detail": str(exc)})
        basic_user = str(active.control_plane_user) if active.basic_auth_configured else None
        basic_pw = (
            active.control_plane_password.get_secret_value()
            if active.control_plane_password is not None
            else None
        )
        app.add_middleware(
            ClientAuthMiddleware,
            users=users,
            basic_user=basic_user,
            basic_password=basic_pw,
        )
    elif active.basic_auth_configured and active.control_plane_password is not None:
        app.add_middleware(
            BasicAuthMiddleware,
            user=str(active.control_plane_user),
            password=active.control_plane_password.get_secret_value(),
        )

    @app.exception_handler(KeyError)
    async def _not_found(_: Request, exc: KeyError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": f"Not found: {exc.args[0]}"})

    @app.exception_handler(ValueError)
    async def _bad_request(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(QueueFull)
    async def _too_many(_: Request, exc: QueueFull) -> JSONResponse:
        return JSONResponse(
            status_code=429, content={"detail": str(exc)}, headers={"Retry-After": "60"}
        )

    # Client-role project isolation: a CLIENT user may only reach projects in
    # their `project_ids` list.  Applied to every `/api/projects/{project_id}`
    # route — both reads and writes — so that knowing an id is not enough.
    def _project_isolation(request: Request, project_id: str) -> None:
        client_user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        if (
            client_user is not None
            and client_user.role == ClientRole.CLIENT
            and project_id not in client_user.project_ids
        ):
            raise KeyError(project_id)

    def _is_client(request: Request) -> bool:
        """True when the caller is a CLIENT-role user."""
        user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        return user is not None and user.role == ClientRole.CLIENT

    project_read = [Depends(_project_isolation)]

    def _reject_client(request: Request) -> None:
        """Block CLIENT users from mutating routes — they are read-only."""
        client_user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        if client_user is not None and client_user.role == ClientRole.CLIENT:
            raise HTTPException(status_code=403, detail="Client accounts are read-only")

    # Everyone reads; changing, running or deleting a protected project needs its
    # owner credential (ADR 0019). Applied to every mutating project route below.
    guard = register_project_access(
        app,
        store,
        store_settings,
        project_read=project_read,
        reject_client=Depends(_reject_client),
    )
    project_write = [
        Depends(_project_isolation),
        Depends(_reject_client),
        Depends(guard.require_write),
    ]

    # -- UI --------------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        ui = _ui_index()
        return FileResponse(ui if ui is not None else STATIC_DIR / "index.html")

    @app.get("/legacy", include_in_schema=False)
    async def legacy_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    if (UI_DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=UI_DIST / "assets"), name="ui-assets")

    @app.get("/docs/prompt-atlas.html", include_in_schema=False)
    async def atlas_ui() -> FileResponse:
        return FileResponse(_REPO_ROOT / "docs" / "prompt-atlas.html")

    @app.get("/reports/prompt-atlas-data.json", include_in_schema=False)
    @app.get("/docs/prompt-atlas-data.json", include_in_schema=False)
    async def atlas_data(request: Request, lob: str | None = None) -> JSONResponse:
        """Prompt Atlas dataset built live from the tracker store (never stale).

        With `lob` given, only the projects on that line of business say which
        domains are the brand's and which are rivals. Taking them from every
        project labelled another client's site as the brand's own.
        """
        client_user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        if users is not None and client_user is None:
            return JSONResponse(status_code=401, content={"detail": "Authentication required"})
        projects = [p for p in store.list_projects() if lob is None or p.client.lob == lob]
        if client_user is not None and client_user.role == ClientRole.CLIENT:
            raise HTTPException(status_code=403, detail="Client accounts cannot access atlas data")
        domains = sorted({d for p in projects for d in p.client.domains})
        competitors = sorted({d for p in projects for d in p.client.competitor_domains})
        try:
            document = export_atlas(db.path, domains=domains, competitors=competitors, lob=lob)
        except FileNotFoundError:
            return JSONResponse(status_code=404, content={"detail": "No tracker database yet."})
        return JSONResponse(document)

    @app.get("/api/health")
    async def health() -> JSONResponse:
        """Liveness plus a one-statement probe of the tracker store.

        A broken or unmounted volume must fail the platform health check rather
        than report `ok` on an instance that cannot persist anything.
        """
        body: dict[str, object] = {"status": "ok", "active_jobs": len(manager.active())}
        try:
            db.ping()
        except Exception as exc:  # noqa: BLE001 - any storage failure is "degraded"
            body["status"] = "degraded"
            body["storage"] = str(exc)[:200]
            return JSONResponse(status_code=503, content=body)
        return JSONResponse(body)

    @app.get("/api/options")
    async def options() -> dict[str, object]:
        return {
            "engines": engine_options(),
            "intervals": [{"value": v, "label": label} for v, label in INTERVAL_PRESETS],
            "models": {
                # Bare vendor ids work on both routes: the OpenRouter route maps them
                # (ADR 0026). gpt-4o models have no native search on OpenRouter, so
                # there they run OPENROUTER_CHATGPT_MODEL instead. Every entry has a
                # price card, so the ledger never records an unknown model at zero.
                "CHATGPT_SEARCH": [
                    {
                        "value": "gpt-4o-mini",
                        "label": "GPT-4o Mini (direct key; OpenRouter uses GPT-5 Mini)",
                    },
                    {"value": "gpt-4o", "label": "GPT-4o (direct key; OpenRouter uses GPT-5 Mini)"},
                    {"value": "gpt-5-mini", "label": "GPT-5 Mini (default on OpenRouter)"},
                    {"value": "gpt-5", "label": "GPT-5"},
                ],
                "PERPLEXITY": [
                    {"value": "sonar-pro", "label": "Perplexity Sonar Pro"},
                    {"value": "sonar", "label": "Perplexity Sonar"},
                    {"value": "sonar-reasoning", "label": "Perplexity Sonar Reasoning"},
                ],
                "GEMINI": [
                    {"value": "gemini-3.6-flash", "label": "Gemini 3.6 Flash"},
                    {"value": "gemini-1.5-pro", "label": "Gemini 1.5 Pro"},
                    {"value": "gemini-2.0-flash", "label": "Gemini 2.0 Flash"},
                ],
                "GOOGLE_AI_OVERVIEW": [
                    {"value": "default-desktop", "label": "Google SERP Desktop"},
                    {"value": "google-mobile", "label": "Google SERP Mobile"},
                ],
            },
        }

    # -- projects ----------------------------------------------------------------

    @app.get("/api/projects", response_model=list[Project])
    async def list_projects(request: Request) -> list[Project]:
        all_projects = store.list_projects()
        client_user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        if client_user is not None and client_user.role == ClientRole.CLIENT:
            allowed = set(client_user.project_ids)
            return [p for p in all_projects if p.id in allowed]
        return all_projects

    @app.post(
        "/api/projects",
        response_model=Project,
        status_code=201,
        dependencies=[Depends(_reject_client)],
    )
    async def create_project(body: ProjectCreate) -> Project:
        return store.create_project(body)

    @app.get("/api/projects/{project_id}", response_model=Project, dependencies=project_read)
    async def get_project(project_id: str) -> Project:
        return store.get_project(project_id)

    @app.put("/api/projects/{project_id}", response_model=Project, dependencies=project_write)
    async def update_project(project_id: str, body: ProjectUpdate) -> Project:
        if body.locale is not None:
            current = store.get_project(project_id)
            if body.locale != current.locale and runner.crawls(project_id):
                msg = (
                    "Locale is frozen once a project has crawled: every stored snapshot was "
                    "captured from the old market. Create a second project for another market."
                )
                raise ValueError(msg)
        return store.update_project(project_id, body)

    @app.delete("/api/projects/{project_id}", status_code=204, dependencies=project_write)
    async def delete_project(project_id: str) -> Response:
        store.delete_project(project_id)
        runner.crawler_logs.delete_project_data(project_id)  # no FK reaches across stores
        return Response(status_code=204)

    # -- prompts -----------------------------------------------------------------

    @app.get(
        "/api/projects/{project_id}/prompts",
        response_model=list[TrackedPrompt],
        dependencies=project_read,
    )
    async def list_prompts(project_id: str) -> list[TrackedPrompt]:
        store.get_project(project_id)
        return store.list_prompts(project_id)

    @app.post(
        "/api/projects/{project_id}/prompts",
        response_model=TrackedPrompt,
        status_code=201,
        dependencies=project_write,
    )
    async def add_prompt(project_id: str, body: TrackedPromptCreate) -> TrackedPrompt:
        return store.add_prompt(project_id, body)

    @app.post(
        "/api/projects/{project_id}/prompts/import",
        response_model=list[TrackedPrompt],
        dependencies=project_write,
    )
    async def import_prompts(project_id: str, body: ImportBody) -> list[TrackedPrompt]:
        store.get_project(project_id)
        return store.import_prompts(project_id, body.text)

    @app.post(
        "/api/projects/{project_id}/prompts/import-file",
        response_model=PromptFileResult,
        dependencies=project_write,
    )
    async def import_prompt_file(
        project_id: str,
        request: Request,
        filename: str = "prompts.xlsx",
        preview: bool = False,
    ) -> PromptFileResult:
        """Read prompts out of an uploaded .xlsx, .docx, .csv or .txt.

        The body is the file's bytes; `filename` only chooses the reader and
        never becomes a path. With `preview=true` nothing is written, so an
        analyst can check the parse before three hundred prompt ids are minted.
        """
        store.get_project(project_id)
        raw = bytes(await request.body())
        text = extract_prompts(filename, raw)
        parsed = [
            ParsedPrompt(
                prompt_text=custom.prompt_text, keyword=custom.keyword, subtopic=custom.subtopic
            )
            for custom in parse_prompt_lines(text)
        ]
        if preview:
            return PromptFileResult(filename=filename, found=len(parsed), parsed=parsed)
        existing = {p.prompt_text.strip().lower() for p in store.list_prompts(project_id)}
        fresh = [p for p in parsed if p.prompt_text.strip().lower() not in existing]
        added = store.import_prompts(
            project_id,
            "\n".join(f"{p.prompt_text} | {p.keyword or ''} | {p.subtopic or ''}" for p in fresh),
        )
        _logger.info(
            "prompt_file_imported",
            extra={
                "project_id": project_id,
                "bytes": len(raw),
                "found": len(parsed),
                "added": len(added),
            },
        )
        return PromptFileResult(
            filename=filename,
            found=len(parsed),
            parsed=parsed,
            added=added,
            skipped=len(parsed) - len(added),
        )

    @app.get(
        "/api/projects/{project_id}/prompts/{tracked_id}",
        response_model=TrackedPrompt,
        dependencies=project_read,
    )
    async def get_prompt(project_id: str, tracked_id: str) -> TrackedPrompt:
        return store.get_prompt(project_id, tracked_id)

    @app.get(
        "/api/projects/{project_id}/prompts/{tracked_id}/detail",
        response_model=PromptDetail,
        dependencies=project_read,
    )
    async def prompt_detail(project_id: str, tracked_id: str) -> PromptDetail:
        return runner.prompt_detail(project_id, tracked_id)

    @app.put(
        "/api/projects/{project_id}/prompts/{tracked_id}",
        response_model=TrackedPrompt,
        dependencies=project_write,
    )
    async def update_prompt(
        project_id: str, tracked_id: str, body: TrackedPromptUpdate
    ) -> TrackedPrompt:
        return store.update_prompt(project_id, tracked_id, body)

    @app.delete(
        "/api/projects/{project_id}/prompts/{tracked_id}",
        status_code=204,
        dependencies=project_write,
    )
    async def delete_prompt(project_id: str, tracked_id: str) -> Response:
        store.delete_prompt(project_id, tracked_id)
        return Response(status_code=204)

    # -- runs, jobs & results ----------------------------------------------------

    @app.get(
        "/api/projects/{project_id}/results",
        response_model=list[PromptResult],
        dependencies=project_read,
    )
    async def results(project_id: str) -> list[PromptResult]:
        return runner.results(project_id)

    @app.post(
        "/api/projects/{project_id}/run",
        response_model=RunJob,
        status_code=202,
        dependencies=project_write,
    )
    async def run(project_id: str, body: RunRequest | None = None) -> RunJob:
        return manager.submit(project_id, body or RunRequest())

    @app.get(
        "/api/projects/{project_id}/jobs",
        response_model=list[RunJob],
        dependencies=project_read,
    )
    async def project_jobs(project_id: str, limit: int = 20) -> list[RunJob]:
        store.get_project(project_id)
        return manager.list_jobs(project_id, limit=max(1, min(limit, 200)))

    @app.get("/api/jobs", response_model=list[RunJob])
    async def all_jobs(request: Request, active: bool = False, limit: int = 50) -> list[RunJob]:
        capped = max(1, min(limit, 200))
        client_user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        if client_user is not None and client_user.role == ClientRole.CLIENT:
            allowed = set(client_user.project_ids)
            jobs = manager.active() if active else manager.list_jobs(limit=10_000)
            return [j for j in jobs if j.project_id in allowed][:capped]
        return manager.active() if active else manager.list_jobs(limit=capped)

    @app.get("/api/jobs/{job_id}", response_model=RunJob)
    async def get_job(request: Request, job_id: str) -> RunJob:
        job = manager.get(job_id)
        client_user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        if (
            client_user is not None
            and client_user.role == ClientRole.CLIENT
            and job.project_id not in client_user.project_ids
        ):
            raise KeyError(job_id)
        return job

    @app.post(
        "/api/projects/{project_id}/consolidate",
        response_model=Consolidation,
        dependencies=project_write,
    )
    async def consolidate(project_id: str, body: ConsolidateRequest | None = None) -> Consolidation:
        """Recompute the project's positions now, over its window (or a custom one)."""
        return runner.consolidate(project_id, body or ConsolidateRequest())

    @app.get(
        "/api/projects/{project_id}/positions",
        response_model=PositionsView,
        dependencies=project_read,
    )
    async def positions(project_id: str, consolidation_id: str | None = None) -> PositionsView:
        return runner.positions(project_id, consolidation_id)

    @app.get(
        "/api/projects/{project_id}/crawls",
        response_model=list[ProjectRunRecord],
        dependencies=project_read,
    )
    async def crawls(request: Request, project_id: str) -> list[ProjectRunRecord]:
        records = runner.crawls(project_id)
        if _is_client(request):
            for rec in records:
                if rec.sampling is not None:
                    rec.sampling.est_cost_planned_usd = None
                    rec.sampling.est_cost_baseline_usd = None
        return records

    @app.get(
        "/api/projects/{project_id}/insights",
        response_model=InsightsView,
        dependencies=project_read,
    )
    async def insights(
        project_id: str, consolidation_id: str | None = None, prompt_id: str | None = None
    ) -> InsightsView:
        """Verdicts, what changed, action cards, fan-out, claims, trust, pages.

        `prompt_id` scopes the whole view to one prompt, applied before the
        project-wide caps so nothing is lost.
        """
        return runner.insights(project_id, consolidation_id, prompt_id=prompt_id)

    @app.put(
        "/api/projects/{project_id}/actions/{action_id}",
        response_model=ActionCard,
        dependencies=project_write,
    )
    async def update_action(project_id: str, action_id: str, body: ActionUpdate) -> ActionCard:
        return runner.update_action(project_id, action_id, body)

    @app.get(
        "/api/projects/{project_id}/samples",
        response_model=list[AnswerSample],
        dependencies=project_read,
    )
    async def samples(
        project_id: str,
        prompt_id: str,
        engine: Engine | None = None,
        run_id: str | None = None,
        limit: int = 200,
    ) -> list[AnswerSample]:
        """Raw answer samples with full text, the engine's queries, claims and snippets."""
        return runner.samples(project_id, prompt_id, engine, run_id, limit=limit)

    @app.get("/api/costs", response_model=CostReport)
    async def costs(
        request: Request,
        project_id: str | None = None,
        days: int | None = None,
        exclude_source: str | None = None,
        prompt_id: str | None = None,
    ) -> CostReport:
        """Spend and volume per vendor; `project_id` narrows to that client's runs.

        `exclude_source=demo` leaves seeded demonstration rows out of the totals.
        `prompt_id` (with `project_id`) narrows to that prompt's direct engine
        calls and reports the run-level remainder separately.
        """
        client_user: ClientUserPublic | None = getattr(request.state, "client_user", None)
        if client_user is not None and client_user.role == ClientRole.CLIENT:
            raise HTTPException(
                status_code=403, detail="Cost data is not available for client accounts"
            )
        run_ids: list[str] | None = None
        if project_id is not None:
            project = store.get_project(project_id)
            run_ids = [str(r["run_id"]) for r in db.runs_for(project.client.lob, limit=1000)]
            if prompt_id is not None and not any(
                p.prompt_id == prompt_id for p in store.list_prompts(project_id)
            ):
                raise KeyError(prompt_id)
        elif prompt_id is not None:
            raise ValueError("prompt_id requires project_id.")
        active = store_settings()
        return build_cost_report(
            get_usage_ledger(active),
            active,
            days=days,
            run_ids=run_ids,
            exclude_sources=[exclude_source] if exclude_source else None,
            prompt_id=prompt_id,
        )

    @app.get(
        "/api/projects/{project_id}/runs",
        response_model=list[RunRow],
        dependencies=project_read,
    )
    async def runs(request: Request, project_id: str) -> list[RunRow]:
        project = store.get_project(project_id)
        rows = [RunRow.model_validate(row) for row in db.runs_for(project.client.lob, limit=50)]
        if _is_client(request):
            for r in rows:
                r.estimated_cost_usd = None
                r.report_path = None
        return rows

    @app.get("/api/projects/{project_id}/export", dependencies=project_read)
    async def export(project_id: str) -> JSONResponse:
        project = store.get_project(project_id)
        prompts = store.list_prompts(project_id)
        return JSONResponse(
            {
                "project": project.model_dump(mode="json"),
                "prompts": [p.model_dump(mode="json") for p in prompts],
            }
        )

    # Crawler-log imports and the fetch-to-citation funnel (ADR 0022) live on
    # their own module; retention is enforced once here at start-up as well as
    # on every import, so an idle project still honours the window.
    register_crawler_routes(
        app,
        store=store,
        db=db,
        crawler_logs=runner.crawler_logs,
        guard=guard,
        settings=store_settings,
        project_read=project_read,
        project_write=project_write,
    )
    runner.crawler_logs.purge(active.crawler_log_retention_days)
    register_sampling_routes(app, runner=runner, project_read=project_read)
    register_visibility_routes(
        app,
        store=store,
        db_path=db.path,
        default_database=active.semrush_database,
        project_read=project_read,
    )

    # Executive reports and alert destinations (ADR 0024). The report worker is
    # a thread of its own rather than the crawl queue: a PDF must not wait
    # behind a twenty-minute crawl, and it spends no engine quota.
    # `db` is authoritative, not the settings path: tests inject their own
    # database, and the reports must live in the same file as everything else.
    report_store = ReportStore(db.path, active.reports_dir)

    def report_inputs(project_id: str, consolidation_id: str | None) -> ReportInputs:
        """Gather one window for the report worker."""
        project = store.get_project(project_id)
        positions = runner.positions(project_id, consolidation_id)
        insights = runner.insights(project_id, consolidation_id=consolidation_id)
        previous: list[ConsolidatedPosition] = []
        history = positions.history
        if len(history) > 1:
            previous = runner.positions(project_id, history[1].id).positions
        # The trend line: the windows consolidated before the one reported,
        # newest first in `history`. One read per window, capped by the sheet.
        earlier: list[PositionsView] = []
        head = positions.consolidation
        if head is not None:
            older = [
                c for c in history if c.id != head.id and c.consolidated_at <= head.consolidated_at
            ]
            earlier = [runner.positions(project_id, c.id) for c in older[: MAX_TREND_WINDOWS - 1]]
        spend: float | None = None
        if project.brand.show_spend:
            run_ids = [str(row["run_id"]) for row in db.runs_for(project.client.lob, limit=1000)]
            report = build_cost_report(
                get_usage_ledger(active), active, run_ids=run_ids, exclude_sources=["demo"]
            )
            spend = report.total_actual_usd or report.total_estimated_usd
        return ReportInputs(
            project=project,
            insights=insights,
            positions=positions,
            previous_positions=previous,
            spend_usd=spend,
            earlier_windows=tuple(earlier),
        )

    citation_sheets = citation_sheet_loader(db.path)

    def workbook_inputs(project_id: str, request: WorkbookRequest) -> WorkbookInputs:
        """Resolve one workbook's scope from the project and the request.

        The project's own configured domains drive the counting, which is the
        structural fix for a hand-run export that under-counted a brand owning
        five domains because only two were passed on the command line.
        """
        project = store.get_project(project_id)
        client = project.client
        start, end = request.window
        return WorkbookInputs(
            lob=client.lob,
            db_path=db.path,
            options=WorkbookOptions(
                project_id=project_id,
                market=request.market or client.lob,
                # The workbook prints the first term as the brand. The longest
                # alias came first, so a file was headed "GEP SMART" for GEP.
                brand_terms=tuple(dict.fromkeys([client.brand_name, *client.brand_terms()])),
                client_domains=tuple(d.lower().lstrip(".") for d in client.domains),
                competitor_names=tuple(client.competitor_names),
                competitor_domains=tuple(d.lower().lstrip(".") for d in client.competitor_domains),
                media_domains=tuple(request.extra_media_domains),
                include_summary=request.include_summary,
                include_gap_analysis=request.include_gap_analysis,
                include_sentiment=request.include_sentiment,
                collapse_identical=request.collapse_identical,
            ),
            run_ids=list(request.run_ids),
            # A date names a whole UTC day: a crawl that started at 23:40 is on
            # the day the operator picked, not excluded by a midnight boundary.
            date_from=datetime.combine(start, time.min, tzinfo=UTC) if start else None,
            date_to=datetime.combine(end, time.max, tzinfo=UTC) if end else None,
            extra_sheets=citation_sheets(project_id, client, request.collapse_identical),
        )

    if users is not None:
        register_client_routes(app, users, store=store, demo_project_id=active.demo_project_id)

    register_report_routes(
        app,
        store=store,
        reports=report_store,
        worker=ReportWorker(
            report_store, report_inputs, workbook_loader=workbook_inputs, settings=active
        ),
        alerts=runner.alerts,
        guard=guard,
        settings=store_settings,
        project_read=project_read,
        project_write=project_write,
    )
    register_export_routes(app, store=store, reports=report_store)
    report_store.purge(active.report_retention_days)

    # Registered last: React Router deep links (`/projects/<id>/overview`) resolve
    # to the SPA shell; API, report and asset paths never fall through to it.
    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    async def spa_fallback(path: str) -> FileResponse | JSONResponse:
        ui = _ui_index()
        if ui is None or path.startswith(("api/", "reports/", "docs/", "assets/")):
            return JSONResponse(status_code=404, content={"detail": f"Not found: /{path}"})
        return FileResponse(ui)

    return app
