"""Client authentication: user accounts, sessions and project isolation (c-deliverable).

Two auth layers coexist:

* **Site-wide Basic auth** (``auth.py``) — the shared credential that lets the
  team reach the app at all. Unchanged.
* **Client auth** (this module) — individual accounts with role-based access.
  A ``master`` and ``analyst`` see everything; a ``client`` sees only their
  assigned projects and cannot mutate data.

A session token (``secrets.token_urlsafe``) is issued at login and sent as
``Authorization: Bearer <token>`` on every request. The token is stored in a
SQLite table and expires after a configurable period (default 30 days).

When client auth is active the ASGI middleware accepts *either* a valid Bearer
token or the site-wide Basic credential (which is treated as a master session).
When client auth is not active (no users exist and the feature flag is off) the
app behaves exactly as before.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from pydantic import Field, SecretStr

from src.core.logger import get_logger
from src.core.schemas import StrictModel
from src.modules.control_plane.credentials import CredentialRecord, hash_password, verify_password

__all__ = [
    "ClientRole",
    "ClientSession",
    "ClientUser",
    "ClientUserCreate",
    "ClientUserPublic",
    "ClientUserUpdate",
    "LoginRequest",
    "LoginResponse",
    "UserStore",
]

_logger = get_logger("modules.control_plane.client_auth")

SESSION_LIFETIME_DAYS: Final = 30
TOKEN_BYTES: Final = 32


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class ClientRole:
    """Role constants for the three-tier account hierarchy."""

    CLIENT: Final = "client"
    ANALYST: Final = "analyst"
    MASTER: Final = "master"
    ALL: Final = frozenset({CLIENT, ANALYST, MASTER})


class LoginRequest(StrictModel):
    """POST /api/auth/login body."""

    username: str = Field(min_length=1, max_length=120)
    password: SecretStr = Field(min_length=1)


class LoginResponse(StrictModel):
    """Returned on successful login."""

    token: str
    user: ClientUserPublic
    expires_at: datetime


class ClientUserPublic(StrictModel):
    """What the client sees about themselves — no password fields."""

    id: str
    username: str
    display_name: str
    role: str
    project_ids: list[str]
    created_at: datetime
    updated_at: datetime


class ClientUser(StrictModel):
    """Full user record including credential info (never serialised to the client)."""

    id: str
    username: str
    display_name: str
    role: str = Field(default=ClientRole.CLIENT)
    project_ids: list[str] = Field(default_factory=list)
    scheme: str
    salt: str
    digest: str
    created_at: datetime
    updated_at: datetime

    def public(self) -> ClientUserPublic:
        """Strip internal fields for the API response."""
        return ClientUserPublic(
            id=self.id,
            username=self.username,
            display_name=self.display_name,
            role=self.role,
            project_ids=self.project_ids,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )


class ClientUserCreate(StrictModel):
    """POST /api/admin/users body."""

    username: str = Field(min_length=1, max_length=120)
    password: SecretStr = Field(min_length=12)
    display_name: str = Field(default="", max_length=200)
    role: str = Field(default=ClientRole.CLIENT)
    project_ids: list[str] = Field(default_factory=list)


class ClientUserUpdate(StrictModel):
    """PUT /api/admin/users/:id body. Only supplied fields change."""

    display_name: str | None = None
    role: str | None = None
    project_ids: list[str] | None = None
    password: SecretStr | None = Field(default=None, min_length=12)


class ClientSession(StrictModel):
    """One active session."""

    token: str
    user_id: str
    created_at: datetime
    expires_at: datetime


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------

_SCHEMA = """\
CREATE TABLE IF NOT EXISTS client_users (
    id           TEXT PRIMARY KEY,
    username     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL DEFAULT '',
    role         TEXT NOT NULL DEFAULT 'client' CHECK (role IN ('client', 'analyst', 'master')),
    project_ids  TEXT NOT NULL DEFAULT '[]',
    scheme       TEXT NOT NULL,
    salt         TEXT NOT NULL,
    digest       TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS client_sessions (
    token      TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL REFERENCES client_users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_client_sessions_user ON client_sessions (user_id);
CREATE INDEX IF NOT EXISTS ix_client_sessions_expires ON client_sessions (expires_at);
"""


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return secrets.token_hex(8)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------


class UserStore:
    """User accounts and sessions, backed by the tracker SQLite file."""

    def __init__(self, path: Path) -> None:
        """Open (or create) the user store in the given SQLite file."""
        self._path = path
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self._path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # -- Users -------------------------------------------------------------

    def has_users(self) -> bool:
        """True when at least one user account exists."""
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM client_users").fetchone()
        return bool(row[0] > 0) if row else False

    def list_users(self) -> list[ClientUser]:
        """Every user, newest first."""
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM client_users ORDER BY created_at DESC").fetchall()
        return [self._user_from_row(r) for r in rows]

    def get_user(self, user_id: str) -> ClientUser:
        """Fetch one user by id; raises `KeyError` if missing."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM client_users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise KeyError(user_id)
        return self._user_from_row(row)

    def get_user_by_username(self, username: str) -> ClientUser | None:
        """Case-insensitive lookup; returns ``None`` when not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM client_users WHERE username = ? COLLATE NOCASE",
                (username,),
            ).fetchone()
        return self._user_from_row(row) if row else None

    def create_user(self, body: ClientUserCreate) -> ClientUser:
        """Create a new user account. Raises ValueError on duplicate username."""
        if body.role not in ClientRole.ALL:
            msg = f"Invalid role {body.role!r}; must be one of {sorted(ClientRole.ALL)}"
            raise ValueError(msg)
        existing = self.get_user_by_username(body.username)
        if existing is not None:
            msg = f"Username {body.username!r} is already taken."
            raise ValueError(msg)
        now = _now()
        cred = hash_password(body.username, body.password.get_secret_value())
        user_id = _new_id()
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO client_users "
                    "(id, username, display_name, role, project_ids, scheme, salt, digest, "
                    "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        user_id,
                        body.username,
                        body.display_name,
                        body.role,
                        json.dumps(body.project_ids),
                        cred.scheme,
                        cred.salt,
                        cred.digest,
                        now.isoformat(),
                        now.isoformat(),
                    ),
                )
        except sqlite3.IntegrityError:
            raise ValueError(f"Username {body.username!r} is already taken.") from None
        return self.get_user(user_id)

    def update_user(self, user_id: str, body: ClientUserUpdate) -> ClientUser:
        """Update user fields. Only supplied (non-None) fields change."""
        user = self.get_user(user_id)  # raises KeyError if missing
        now = _now()
        updates: list[str] = []
        params: list[object] = []

        if body.display_name is not None:
            updates.append("display_name = ?")
            params.append(body.display_name)
        demoting_master = False
        if body.role is not None:
            if body.role not in ClientRole.ALL:
                msg = f"Invalid role {body.role!r}"
                raise ValueError(msg)
            demoting_master = body.role != ClientRole.MASTER and user.role == ClientRole.MASTER
            updates.append("role = ?")
            params.append(body.role)
        if body.project_ids is not None:
            updates.append("project_ids = ?")
            params.append(json.dumps(body.project_ids))
        if body.password is not None:
            cred = hash_password(user.username, body.password.get_secret_value())
            updates.extend(["scheme = ?", "salt = ?", "digest = ?"])
            params.extend([cred.scheme, cred.salt, cred.digest])

        if not updates:
            return user

        revoke = body.password is not None or body.role is not None or body.project_ids is not None

        updates.append("updated_at = ?")
        params.append(now.isoformat())
        params.append(user_id)

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if demoting_master:
                count = conn.execute(
                    "SELECT COUNT(*) FROM client_users WHERE role = 'master'"
                ).fetchone()
                if count and count[0] <= 1:
                    conn.execute("ROLLBACK")
                    raise ValueError("Cannot demote the last master account")
            conn.execute(
                f"UPDATE client_users SET {', '.join(updates)} WHERE id = ?",  # noqa: S608
                params,
            )
        if revoke:
            self.logout_all(user_id)
        return self.get_user(user_id)

    def delete_user(self, user_id: str) -> None:
        """Delete a user and all their sessions."""
        user = self.get_user(user_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if user.role == ClientRole.MASTER:
                count = conn.execute(
                    "SELECT COUNT(*) FROM client_users WHERE role = 'master'"
                ).fetchone()
                if count and count[0] <= 1:
                    conn.execute("ROLLBACK")
                    raise ValueError("Cannot delete the last master account")
            conn.execute("DELETE FROM client_sessions WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM client_users WHERE id = ?", (user_id,))

    # -- Sessions ----------------------------------------------------------

    def login(self, username: str, password: str) -> LoginResponse | None:
        """Verify credentials and create a session. Returns None on failure."""
        self.cleanup_expired()
        user = self.get_user_by_username(username)
        if user is None:
            # Constant-time: do a dummy hash so timing doesn't reveal valid usernames.
            hash_password("__dummy__", password)
            _logger.info("client_login_failed")
            return None
        cred = CredentialRecord(
            owner=user.username,
            scheme=user.scheme,
            salt=user.salt,
            digest=user.digest,
        )
        if not verify_password(cred, user.username, password):
            _logger.info("client_login_failed")
            return None

        now = _now()
        token = secrets.token_urlsafe(TOKEN_BYTES)
        expires_at = now + timedelta(days=SESSION_LIFETIME_DAYS)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO client_sessions (token, user_id, created_at, expires_at) "
                "VALUES (?, ?, ?, ?)",
                (_hash_token(token), user.id, now.isoformat(), expires_at.isoformat()),
            )
        _logger.info(
            "client_login_ok",
            extra={"user_id": user.id, "role": user.role},
        )
        return LoginResponse(token=token, user=user.public(), expires_at=expires_at)

    def validate_token(self, token: str) -> ClientUser | None:
        """Return the user for a valid, unexpired token, else None."""
        now = _now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT u.* FROM client_sessions s "
                "JOIN client_users u ON u.id = s.user_id "
                "WHERE s.token = ? AND s.expires_at > ?",
                (_hash_token(token), now.isoformat()),
            ).fetchone()
        return self._user_from_row(row) if row else None

    def logout(self, token: str) -> None:
        """Invalidate one session."""
        with self._connect() as conn:
            conn.execute("DELETE FROM client_sessions WHERE token = ?", (_hash_token(token),))

    def logout_all(self, user_id: str) -> int:
        """Invalidate all sessions of a user. Returns the count."""
        with self._connect() as conn:
            return conn.execute(
                "DELETE FROM client_sessions WHERE user_id = ?", (user_id,)
            ).rowcount

    def cleanup_expired(self) -> int:
        """Remove expired sessions. Called periodically."""
        now = _now()
        with self._connect() as conn:
            count = conn.execute(
                "DELETE FROM client_sessions WHERE expires_at <= ?", (now.isoformat(),)
            ).rowcount
        if count:
            _logger.info("expired_sessions_cleaned", extra={"count": count})
        return count

    # -- Helpers -----------------------------------------------------------

    @staticmethod
    def _user_from_row(row: sqlite3.Row) -> ClientUser:
        return ClientUser(
            id=str(row["id"]),
            username=str(row["username"]),
            display_name=str(row["display_name"]),
            role=str(row["role"]),
            project_ids=json.loads(str(row["project_ids"])),
            scheme=str(row["scheme"]),
            salt=str(row["salt"]),
            digest=str(row["digest"]),
            created_at=datetime.fromisoformat(str(row["created_at"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
        )
