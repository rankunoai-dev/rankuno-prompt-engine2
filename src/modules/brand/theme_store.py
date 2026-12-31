"""Where a project's themes and the phrases filed under them live (ADR 0041).

Two tables beside the tracker's own, in the same file:

* `brand_themes`: one row per project and theme. The name is a model's until
  an analyst approves, renames, merges or dismisses it, and `status` says
  which. A pass never replaces a row that exists: a ruling outlives every
  later pass.
* `theme_phrases`: where the model filed each phrase the sentiment judge left
  on a sentence. An empty `theme_key` means the model said no theme fits, which
  is an answer and is not asked again.

No count is stored. Sentences, polarity and quotes are read from the tracker's
own rows on every request, so a theme cannot disagree with the page above it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, cast, get_args

from src.core.sqlite import connect
from src.modules.brand.schemas import BrandTheme, ThemePhrase, ThemeStatus

__all__ = ["ThemeStore"]

_SCHEMA: Final = """
CREATE TABLE IF NOT EXISTS brand_themes (
    project_id     TEXT NOT NULL,
    theme_key      TEXT NOT NULL,
    label          TEXT NOT NULL,
    proposed_label TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pending',
    model          TEXT NOT NULL DEFAULT '',
    rubric_version TEXT NOT NULL DEFAULT '',
    cost_usd       REAL NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL,
    decided_by     TEXT NOT NULL DEFAULT '',
    decided_at     TEXT,
    PRIMARY KEY (project_id, theme_key)
);
CREATE TABLE IF NOT EXISTS theme_phrases (
    project_id     TEXT NOT NULL,
    phrase         TEXT NOT NULL,
    theme_key      TEXT NOT NULL DEFAULT '',
    model          TEXT NOT NULL DEFAULT '',
    rubric_version TEXT NOT NULL DEFAULT '',
    cost_usd       REAL NOT NULL DEFAULT 0,
    sorted_at      TEXT NOT NULL,
    PRIMARY KEY (project_id, phrase)
);
CREATE INDEX IF NOT EXISTS ix_theme_phrases_theme ON theme_phrases (project_id, theme_key);
"""

_THEME_COLUMNS: Final = (
    "project_id, theme_key, label, proposed_label, status, model, rubric_version, cost_usd, "
    "created_at, decided_by, decided_at"
)
_STATUSES: Final = frozenset(get_args(ThemeStatus))


def _theme(row: tuple[object, ...]) -> BrandTheme:
    status = str(row[4])
    return BrandTheme(
        project_id=str(row[0]),
        theme_key=str(row[1]),
        label=str(row[2]),
        proposed_label=str(row[3]),
        status=cast(ThemeStatus, status if status in _STATUSES else "pending"),
        model=str(row[5]),
        rubric_version=str(row[6]),
        cost_usd=float(str(row[7] or 0)),
        created_at=datetime.fromisoformat(str(row[8])),
        decided_by=str(row[9] or ""),
        decided_at=None if row[10] is None else datetime.fromisoformat(str(row[10])),
    )


class ThemeStore:
    """Themes and filed phrases in the tracker database."""

    def __init__(self, path: Path) -> None:
        """Open (and if needed create) the theme tables in `path`."""
        self._path = path
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = connect(self._path)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # -- reads ---------------------------------------------------------------------

    def themes(self, project_id: str) -> list[BrandTheme]:
        """Every theme of a project, oldest first."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_THEME_COLUMNS} FROM brand_themes WHERE project_id = ? "  # noqa: S608
                "ORDER BY created_at, theme_key",
                (project_id,),
            ).fetchall()
        return [_theme(tuple(row)) for row in rows]

    def theme(self, project_id: str, theme_key: str) -> BrandTheme | None:
        """One theme, or `None`."""
        return next((t for t in self.themes(project_id) if t.theme_key == theme_key), None)

    def phrases(self, project_id: str) -> list[ThemePhrase]:
        """Every phrase a pass has filed for a project."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT project_id, phrase, theme_key, model, rubric_version, cost_usd, "
                "sorted_at FROM theme_phrases WHERE project_id = ? ORDER BY phrase",
                (project_id,),
            ).fetchall()
        return [
            ThemePhrase(
                project_id=str(r[0]),
                phrase=str(r[1]),
                theme_key=str(r[2] or ""),
                model=str(r[3]),
                rubric_version=str(r[4]),
                cost_usd=float(str(r[5] or 0)),
                sorted_at=datetime.fromisoformat(str(r[6])),
            )
            for r in rows
        ]

    def spent_usd(self, project_id: str) -> float:
        """What the stored themes and filed phrases cost to make."""
        with self._connect() as conn:
            themes = conn.execute(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM brand_themes WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            phrases = conn.execute(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM theme_phrases WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return round(float(themes[0]) + float(phrases[0]), 6)

    # -- what a pass writes --------------------------------------------------------

    def add_themes(self, themes: Sequence[BrandTheme]) -> int:
        """Store proposed themes. One that exists is left as it is. Returns how many were new."""
        added = 0
        with self._connect() as conn:
            for theme in themes:
                cursor = conn.execute(
                    f"INSERT OR IGNORE INTO brand_themes ({_THEME_COLUMNS}) "  # noqa: S608
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        theme.project_id,
                        theme.theme_key,
                        theme.label,
                        theme.proposed_label,
                        theme.status,
                        theme.model,
                        theme.rubric_version,
                        theme.cost_usd,
                        theme.created_at.isoformat(),
                        theme.decided_by,
                        None if theme.decided_at is None else theme.decided_at.isoformat(),
                    ),
                )
                added += cursor.rowcount
        return added

    def file(self, rows: Sequence[ThemePhrase]) -> None:
        """Record where phrases were filed, replacing an earlier filing of the same phrase."""
        with self._connect() as conn:
            conn.executemany(
                "INSERT INTO theme_phrases (project_id, phrase, theme_key, model, "
                "rubric_version, cost_usd, sorted_at) VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(project_id, phrase) DO UPDATE SET theme_key = excluded.theme_key, "
                "model = excluded.model, rubric_version = excluded.rubric_version, "
                "cost_usd = theme_phrases.cost_usd + excluded.cost_usd, "
                "sorted_at = excluded.sorted_at",
                [
                    (
                        r.project_id,
                        r.phrase,
                        r.theme_key,
                        r.model,
                        r.rubric_version,
                        r.cost_usd,
                        r.sorted_at.isoformat(),
                    )
                    for r in rows
                ],
            )

    # -- rulings -------------------------------------------------------------------

    def rule(
        self,
        project_id: str,
        theme_key: str,
        *,
        status: ThemeStatus | None = None,
        label: str | None = None,
        decided_by: str = "",
        now: datetime | None = None,
    ) -> BrandTheme | None:
        """Set a theme's status, its name, or both. `None` when there is no such theme."""
        stamp = (now or datetime.now(UTC)).isoformat()
        with self._connect() as conn:
            if status is not None:
                conn.execute(
                    "UPDATE brand_themes SET status = ?, decided_by = ?, decided_at = ? "
                    "WHERE project_id = ? AND theme_key = ?",
                    (status, decided_by, stamp, project_id, theme_key),
                )
            if label is not None:
                conn.execute(
                    "UPDATE brand_themes SET label = ?, decided_by = ?, decided_at = ? "
                    "WHERE project_id = ? AND theme_key = ?",
                    (label, decided_by, stamp, project_id, theme_key),
                )
        return self.theme(project_id, theme_key)

    def merge(
        self,
        project_id: str,
        theme_key: str,
        into: str,
        *,
        decided_by: str = "",
        now: datetime | None = None,
    ) -> BrandTheme | None:
        """Move one theme's phrases under another and remove it. Returns the theme kept.

        `None` when either theme is missing or they are the same; nothing changes then.
        """
        if theme_key == into:
            return None
        stamp = (now or datetime.now(UTC)).isoformat()
        with self._connect() as conn:
            known = {
                str(row[0])
                for row in conn.execute(
                    "SELECT theme_key FROM brand_themes WHERE project_id = ? "
                    "AND theme_key IN (?, ?)",
                    (project_id, theme_key, into),
                )
            }
            if known != {theme_key, into}:
                return None
            conn.execute(
                "UPDATE theme_phrases SET theme_key = ? WHERE project_id = ? AND theme_key = ?",
                (into, project_id, theme_key),
            )
            conn.execute(
                "UPDATE brand_themes SET cost_usd = cost_usd + (SELECT cost_usd FROM "
                "brand_themes WHERE project_id = ? AND theme_key = ?), decided_by = ?, "
                "decided_at = ? WHERE project_id = ? AND theme_key = ?",
                (project_id, theme_key, decided_by, stamp, project_id, into),
            )
            conn.execute(
                "DELETE FROM brand_themes WHERE project_id = ? AND theme_key = ?",
                (project_id, theme_key),
            )
        return self.theme(project_id, into)
