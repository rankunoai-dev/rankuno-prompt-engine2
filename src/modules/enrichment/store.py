"""Where vendor figures for stored prompts and cited domains live (ADR 0034).

Three tables beside the tracker's own, in the same file:

* `keyword_volumes`: one row per looked-up phrase and regional database, with
  the outcome. A `no_data` row is how a second pass knows not to ask again.
* `domain_traffic`: the same for a cited domain's organic totals.
* `prompt_keywords`: an analyst's ruling on which keyword a prompt's demand
  belongs to. It overrides every automatic rule.

Volumes are deliberately *not* copied onto `prompts.search_volume`. That column
is rewritten by every crawl (`TimeSeriesDB.upsert_prompt`), so a figure put
there would last until the next run; and one keyword shared by fifty prompts
would be stored fifty times, which every per-prompt sum would then count fifty
times. The figure stays with the keyword and is resolved on read.

The latest answer wins: a keyword Semrush dropped from its database is `no_data`
from then on. A lookup that failed is never written, so a failure cannot replace
a figure.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Final

from src.core.sqlite import connect
from src.modules.enrichment.schemas import (
    DomainTraffic,
    KeywordVolume,
    LookupOutcome,
    PromptKeyword,
)

__all__ = ["EnrichmentStore"]

_SCHEMA: Final = """
CREATE TABLE IF NOT EXISTS keyword_volumes (
    keyword       TEXT NOT NULL,
    database      TEXT NOT NULL,
    status        TEXT NOT NULL,
    search_volume INTEGER NOT NULL DEFAULT 0,
    cpc           REAL NOT NULL DEFAULT 0,
    competition   REAL NOT NULL DEFAULT 0,
    fetched_at    TEXT NOT NULL,
    PRIMARY KEY (keyword, database)
);
CREATE TABLE IF NOT EXISTS domain_traffic (
    domain           TEXT NOT NULL,
    database         TEXT NOT NULL,
    status           TEXT NOT NULL,
    organic_traffic  INTEGER NOT NULL DEFAULT 0,
    organic_keywords INTEGER NOT NULL DEFAULT 0,
    rank             INTEGER NOT NULL DEFAULT 0,
    fetched_at       TEXT NOT NULL,
    PRIMARY KEY (domain, database)
);
CREATE TABLE IF NOT EXISTS prompt_keywords (
    prompt_id  TEXT PRIMARY KEY,
    keyword    TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    decided_by TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL
);
"""


class EnrichmentStore:
    """Stored volumes, traffic and keyword rulings. Short-lived connections, as elsewhere."""

    def __init__(self, path: Path) -> None:
        """Open the store and create its tables when they are missing."""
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

    # -- keyword volumes ---------------------------------------------------

    def save_volume(self, row: KeywordVolume) -> None:
        """Store the latest answer for a phrase, replacing any earlier one."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO keyword_volumes (keyword, database, status, search_volume, cpc, "
                "competition, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(keyword, database) DO UPDATE SET status = excluded.status, "
                "search_volume = excluded.search_volume, cpc = excluded.cpc, "
                "competition = excluded.competition, fetched_at = excluded.fetched_at",
                (
                    row.keyword,
                    row.database,
                    row.status.value,
                    row.search_volume,
                    row.cpc,
                    row.competition,
                    row.fetched_at.isoformat(),
                ),
            )

    def volumes(self, database: str, keywords: Sequence[str]) -> dict[str, KeywordVolume]:
        """Stored lookups for `keywords` in one database, by phrase."""
        if not keywords:
            return {}
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT keyword, database, status, search_volume, cpc, competition, fetched_at "
                "FROM keyword_volumes WHERE database = ? "
                "AND keyword IN (SELECT value FROM json_each(?))",
                (database, json.dumps(sorted(set(keywords)))),
            ).fetchall()
        return {
            str(r[0]): KeywordVolume(
                keyword=str(r[0]),
                database=str(r[1]),
                status=LookupOutcome(str(r[2])),
                search_volume=int(r[3] or 0),
                cpc=float(r[4] or 0.0),
                competition=min(1.0, float(r[5] or 0.0)),
                fetched_at=datetime.fromisoformat(str(r[6])),
            )
            for r in rows
        }

    # -- domain traffic ----------------------------------------------------

    def save_traffic(self, row: DomainTraffic) -> None:
        """Store the latest answer for a domain, replacing any earlier one."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO domain_traffic (domain, database, status, organic_traffic, "
                "organic_keywords, rank, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(domain, database) DO UPDATE SET status = excluded.status, "
                "organic_traffic = excluded.organic_traffic, "
                "organic_keywords = excluded.organic_keywords, rank = excluded.rank, "
                "fetched_at = excluded.fetched_at",
                (
                    row.domain,
                    row.database,
                    row.status.value,
                    row.organic_traffic,
                    row.organic_keywords,
                    row.rank,
                    row.fetched_at.isoformat(),
                ),
            )

    def traffic(
        self, database: str, domains: Sequence[str] | None = None
    ) -> dict[str, DomainTraffic]:
        """Stored traffic in one database, by domain; every domain when none is named."""
        sql = (
            "SELECT domain, database, status, organic_traffic, organic_keywords, rank, "
            "fetched_at FROM domain_traffic WHERE database = ?"
        )
        args: tuple[str, ...] = (database,)
        if domains is not None:
            if not domains:
                return {}
            sql += " AND domain IN (SELECT value FROM json_each(?))"
            args = (database, json.dumps(sorted(set(domains))))
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return {
            str(r[0]): DomainTraffic(
                domain=str(r[0]),
                database=str(r[1]),
                status=LookupOutcome(str(r[2])),
                organic_traffic=int(r[3] or 0),
                organic_keywords=int(r[4] or 0),
                rank=int(r[5] or 0),
                fetched_at=datetime.fromisoformat(str(r[6])),
            )
            for r in rows
        }

    # -- keyword rulings ---------------------------------------------------

    def map_keyword(self, ruling: PromptKeyword) -> None:
        """Assign a keyword to a prompt, replacing any earlier ruling."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO prompt_keywords (prompt_id, keyword, note, decided_by, decided_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(prompt_id) DO UPDATE SET "
                "keyword = excluded.keyword, note = excluded.note, "
                "decided_by = excluded.decided_by, decided_at = excluded.decided_at",
                (
                    ruling.prompt_id,
                    ruling.keyword,
                    ruling.note,
                    ruling.decided_by,
                    ruling.decided_at.isoformat(),
                ),
            )

    def unmap_keyword(self, prompt_id: str) -> bool:
        """Withdraw a ruling. True when there was one."""
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM prompt_keywords WHERE prompt_id = ?", (prompt_id,))
            return cursor.rowcount > 0

    def keyword_map(self, prompt_ids: Sequence[str]) -> dict[str, PromptKeyword]:
        """The rulings for `prompt_ids`, by prompt."""
        if not prompt_ids:
            return {}
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT prompt_id, keyword, note, decided_by, decided_at FROM prompt_keywords "
                "WHERE prompt_id IN (SELECT value FROM json_each(?))",
                (json.dumps(list(prompt_ids)),),
            ).fetchall()
        return {
            str(r[0]): PromptKeyword(
                prompt_id=str(r[0]),
                keyword=str(r[1]),
                note=str(r[2] or ""),
                decided_by=str(r[3] or ""),
                decided_at=datetime.fromisoformat(str(r[4])),
            )
            for r in rows
        }
