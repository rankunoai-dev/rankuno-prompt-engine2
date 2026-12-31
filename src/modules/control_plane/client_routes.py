"""HTTP routes for client authentication and user management (c-deliverable).

Public routes (no auth required):
    POST /api/auth/login — issue a session token

Authenticated routes (Bearer token or Basic auth):
    GET  /api/auth/me     — who am I
    POST /api/auth/logout — invalidate the current token

Admin routes (master role only):
    GET    /api/admin/users          — list all users
    POST   /api/admin/users          — create a user
    GET    /api/admin/users/:id      — get one user
    PUT    /api/admin/users/:id      — update a user
    DELETE /api/admin/users/:id      — delete a user
"""

from __future__ import annotations

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse

from src.core.logger import get_logger
from src.modules.control_plane.client_auth import (
    ClientRole,
    ClientUserCreate,
    ClientUserPublic,
    ClientUserUpdate,
    LoginRequest,
    LoginResponse,
    UserStore,
)
from src.modules.control_plane.project_access import AttemptLimiter
from src.modules.control_plane.store import ProjectStore

__all__ = ["register_client_routes"]

_logger = get_logger("modules.control_plane.client_routes")

# Key under which the middleware stores the authenticated user on request.state
_USER_STATE_KEY = "client_user"


def register_client_routes(
    app: FastAPI,
    users: UserStore,
    *,
    store: ProjectStore,
    demo_project_id: str | None = None,
) -> None:
    """Mount the auth and user-management routes on the app."""
    _login_limiter = AttemptLimiter(max_failures=5, window_seconds=300.0)
    _ip_limiter = AttemptLimiter(max_failures=20, window_seconds=300.0)

    # -- Helpers -----------------------------------------------------------

    def _current_user(request: Request) -> ClientUserPublic | None:
        """The authenticated user, if any (set by ClientAuthMiddleware)."""
        return getattr(request.state, _USER_STATE_KEY, None)

    def _require_user(request: Request) -> ClientUserPublic:
        user = _current_user(request)
        if user is None:
            from fastapi import HTTPException

            raise HTTPException(status_code=401, detail="Authentication required")
        return user

    def _require_master(request: Request) -> ClientUserPublic:
        user = _require_user(request)
        if user.role != ClientRole.MASTER:
            from fastapi import HTTPException

            raise HTTPException(status_code=403, detail="Master access required")
        return user

    # -- Auth routes -------------------------------------------------------

    @app.post("/api/auth/login", response_model=LoginResponse)
    def login(body: LoginRequest, request: Request) -> LoginResponse | JSONResponse:
        client_ip = request.client.host if request.client else "unknown"
        ip_wait = _ip_limiter.retry_after(client_ip)
        if ip_wait is not None:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many login attempts. Try again later."},
                headers={"Retry-After": str(ip_wait)},
            )
        key = f"{body.username}:{client_ip}"
        wait = _login_limiter.retry_after(key)
        if wait is not None:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many login attempts. Try again later."},
                headers={"Retry-After": str(wait)},
            )
        result = users.login(body.username, body.password.get_secret_value())
        if result is None:
            _login_limiter.record_failure(key)
            _ip_limiter.record_failure(client_ip)
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid username or password."},
            )
        _login_limiter.reset(key)
        _ip_limiter.reset(client_ip)
        return result

    @app.get("/api/auth/me", response_model=ClientUserPublic)
    def me(user: ClientUserPublic = Depends(_require_user)) -> ClientUserPublic:  # noqa: B008
        return user

    @app.post("/api/auth/logout", status_code=204)
    def logout(request: Request) -> None:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
            users.logout(token)

    @app.get("/api/auth/config")
    def auth_config() -> JSONResponse:
        """Public: tells the UI which features are active."""
        return JSONResponse(
            {
                "client_auth_enabled": True,
                "has_demo_project": demo_project_id is not None,
            }
        )

    @app.get("/api/demo/project")
    def demo_project(
        user: ClientUserPublic = Depends(_require_user),  # noqa: B008
    ) -> JSONResponse:
        """The demo project — team roles only (analyst or master)."""
        if user.role == ClientRole.CLIENT:
            from fastapi import HTTPException

            raise HTTPException(
                status_code=403, detail="Demo project is not available for client accounts"
            )
        if demo_project_id is None:
            return JSONResponse(status_code=404, content={"detail": "No demo project configured"})
        try:
            project = store.get_project(demo_project_id)
        except KeyError:
            return JSONResponse(status_code=404, content={"detail": "Demo project not found"})
        return JSONResponse(project.model_dump(mode="json"))

    # -- Admin routes ------------------------------------------------------

    @app.get(
        "/api/admin/users",
        response_model=list[ClientUserPublic],
        dependencies=[Depends(_require_master)],
    )
    def list_users() -> list[ClientUserPublic]:
        return [u.public() for u in users.list_users()]

    @app.post(
        "/api/admin/users",
        response_model=ClientUserPublic,
        status_code=201,
        dependencies=[Depends(_require_master)],
    )
    def create_user(body: ClientUserCreate) -> ClientUserPublic | JSONResponse:
        try:
            user = users.create_user(body)
        except ValueError as exc:
            return JSONResponse(status_code=409, content={"detail": str(exc)})
        _logger.info(
            "user_created",
            extra={"user_id": user.id, "username": user.username, "role": user.role},
        )
        return user.public()

    @app.get(
        "/api/admin/users/{user_id}",
        response_model=ClientUserPublic,
        dependencies=[Depends(_require_master)],
    )
    def get_user(user_id: str) -> ClientUserPublic | JSONResponse:
        try:
            return users.get_user(user_id).public()
        except KeyError:
            return JSONResponse(status_code=404, content={"detail": "User not found"})

    @app.put(
        "/api/admin/users/{user_id}",
        response_model=ClientUserPublic,
        dependencies=[Depends(_require_master)],
    )
    def update_user(user_id: str, body: ClientUserUpdate) -> ClientUserPublic | JSONResponse:
        try:
            user = users.update_user(user_id, body)
        except KeyError:
            return JSONResponse(status_code=404, content={"detail": "User not found"})
        except ValueError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        return user.public()

    @app.delete(
        "/api/admin/users/{user_id}",
        status_code=204,
        dependencies=[Depends(_require_master)],
        response_model=None,
    )
    def delete_user(user_id: str) -> Response | JSONResponse:
        try:
            users.delete_user(user_id)
        except KeyError:
            return JSONResponse(status_code=404, content={"detail": "User not found"})
        return Response(status_code=204)
