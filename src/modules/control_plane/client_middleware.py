"""ASGI middleware that layers client Bearer-token auth on top of Basic auth.

Order of precedence on each request:

1. ``Authorization: Bearer <token>`` — validated against ``UserStore``.
   If the token is valid, the request proceeds with the user set on
   ``request.state.client_user``. If invalid or expired, **401**.

2. ``Authorization: Basic <encoded>`` — checked against the site-wide
   ``CONTROL_PLANE_USER / CONTROL_PLANE_PASSWORD``. If valid, the request
   proceeds as a master user (``request.state.client_user`` is set to a
   synthetic master). Basic auth works from API clients (curl, scripts) but
   not from the browser UI, which only shows the Bearer login page.

3. No header or unrecognised scheme:
   - ``/api/auth/login`` and ``/api/health`` are exempt — always pass.
   - Everything else gets **401**.

When client auth is **not active** (``UserStore`` has no users and the feature
flag is off) this middleware is not mounted and the app falls through to the
existing ``BasicAuthMiddleware`` unchanged.
"""

from __future__ import annotations

import json as _json
from collections.abc import Awaitable, Callable, MutableMapping
from datetime import UTC, datetime
from typing import Any

from src.core.logger import get_logger
from src.modules.control_plane.auth import HEALTH_PATH, credentials_match
from src.modules.control_plane.client_auth import ClientRole, ClientUserPublic, UserStore

__all__ = ["ClientAuthMiddleware"]

_logger = get_logger("modules.control_plane.client_middleware")

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

# Paths that never require authentication.
_PUBLIC_PATHS: frozenset[str] = frozenset({HEALTH_PATH, "/api/auth/login"})


def _synthetic_master() -> ClientUserPublic:
    """A synthetic master-role user for Basic-auth sessions (the team)."""
    now = datetime.now(UTC)
    return ClientUserPublic(
        id="__basic_auth__",
        username="admin",
        display_name="Site administrator",
        role=ClientRole.MASTER,
        project_ids=[],
        created_at=now,
        updated_at=now,
    )


class ClientAuthMiddleware:
    """Accept Bearer tokens (clients) or Basic auth (team), reject the rest."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        users: UserStore,
        basic_user: str | None = None,
        basic_password: str | None = None,
    ) -> None:
        """Wire the token store and optional Basic-auth credentials."""
        self._app = app
        self._users = users
        self._basic_user = basic_user
        self._basic_password = basic_password

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Authenticate the request and stash the user on the ASGI scope."""
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return

        path: str = scope.get("path", "")

        # Public paths pass without any credential.
        if path in _PUBLIC_PATHS:
            await self._app(scope, receive, send)
            return

        # Static assets (UI bundle) pass without auth so the login page loads.
        if path.startswith("/assets/") or path == "/favicon.ico":
            await self._app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        auth_header = headers.get(b"authorization", b"").decode("latin-1")

        user: ClientUserPublic | None = None

        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
            client_user = self._users.validate_token(token)
            if client_user is not None:
                user = client_user.public()
            else:
                await self._send_401(send, "Invalid or expired token")
                return

        elif auth_header.lower().startswith("basic "):
            if (
                self._basic_user
                and self._basic_password
                and credentials_match(auth_header, self._basic_user, self._basic_password)
            ):
                user = _synthetic_master()
            else:
                await self._send_401(send, "Invalid credentials")
                return

        else:
            # No auth header — allow the UI root so the login page can load.
            if self._is_ui_path(path):
                await self._app(scope, receive, send)
                return
            await self._send_401(send, "Authentication required")
            return

        # Stash the user on the scope so FastAPI can read it from request.state.
        scope.setdefault("state", {})["client_user"] = user
        await self._app(scope, receive, send)

    @staticmethod
    def _is_ui_path(path: str) -> bool:
        """True only for the SPA shell (login page) — nothing else passes unauthenticated."""
        # Only the root (SPA entry) passes without auth so the login page loads.
        # /docs/*, /openapi.json, /reports/*, /legacy are data-bearing and must
        # stay behind auth.
        return path == "/" or (
            not path.startswith("/api/")
            and not path.startswith("/assets/")
            and not path.startswith("/reports/")
            and not path.startswith("/docs")
            and not path.startswith("/legacy")
            and not path.startswith("/redoc")
            and path != "/openapi.json"
            and "." not in path.split("/")[-1]
        )

    @staticmethod
    async def _send_401(send: Send, detail: str) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"cache-control", b"no-store"),
                    (b"www-authenticate", b"Bearer"),
                ],
            }
        )
        body = _json.dumps({"detail": detail}).encode()
        await send({"type": "http.response.body", "body": body})
