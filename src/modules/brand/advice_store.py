"""Where a project's advice cards live (ADR 0042).

Two tables beside the tracker's own, in the same file:

* `brand_advice`: one row per card a model wrote and the checks let through.
  `status` is `pending` until an analyst approves or dismisses it. A card is
  never rewritten: a later pass adds a card for a new scope and leaves this one,
  with its ruling, where it is.
* `brand_advice_facts`: the facts a card cites, word for word as they read when
  it was written. Today's figures are counted on every read and set beside
  them, so a card can say which of its facts have moved.

No priority is stored. Priorities are counted on request, like the tables they
come from.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, cast, get_args

from src.core.sqlite import connect
from src.modules.brand.schemas import AdviceCard, AdviceFact, AdviceSection, AdviceStatus

__all__ = ["AdviceStore"]

_SCHEMA: Final = """
CREATE TABLE IF NOT EXISTS brand_advice (
    project_id     TEXT NOT NULL,
    advice_id      TEXT NOT NULL,
    period         TEXT NOT NULL,
    scope_hash     TEXT NOT NULL,
    priority_key   TEXT NOT NULL,
    section        TEXT NOT NULL,
    title          TEXT NOT NULL,
    body           TEXT NOT NULL,
    steps          TEXT NOT NULL DEFAULT '[]',
    status         TEXT NOT NULL DEFAULT 'pending',
    model          TEXT NOT NULL DEFAULT '',
    rubric_version TEXT NOT NULL DEFAULT '',
    cost_usd       REAL NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL,
    decided_by     TEXT NOT NULL DEFAULT '',
    decided_at     TEXT,
    PRIMARY KEY (project_id, advice_id)
);
CREATE TABLE IF NOT EXISTS brand_advice_facts (
    project_id      TEXT NOT NULL,
    advice_id       TEXT NOT NULL,
    position        INTEGER NOT NULL,
    fact_id         TEXT NOT NULL,
    statement       TEXT NOT NULL,
    brand           TEXT NOT NULL DEFAULT '',
    platform        TEXT NOT NULL DEFAULT '',
    hits            INTEGER,
    total           INTEGER,
    value           REAL,
    rival_sentiment INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (project_id, advice_id, position)
);
CREATE INDEX IF NOT EXISTS ix_brand_advice_period ON brand_advice (project_id, period);
"""

_COLUMNS: Final = (
    "project_id, advice_id, period, scope_hash, priority_key, section, title, body, steps, "
    "status, model, rubric_version, cost_usd, created_at, decided_by, decided_at"
)
_STATUSES: Final = frozenset(get_args(AdviceStatus))
_SECTIONS: Final = frozenset(get_args(AdviceSection))


def _steps(stored: object) -> list[str]:
    try:
        listed = json.loads(str(stored or "[]"))
    except ValueError:
        return []
    return [str(item) for item in listed] if isinstance(listed, list) else []


def _card(row: tuple[object, ...], facts: list[AdviceFact]) -> AdviceCard:
    status, section = str(row[9]), str(row[5])
    return AdviceCard(
        project_id=str(row[0]),
        advice_id=str(row[1]),
        period=str(row[2]),
        scope_hash=str(row[3]),
        priority_key=str(row[4]),
        section=cast(AdviceSection, section if section in _SECTIONS else "performance"),
        title=str(row[6]),
        body=str(row[7]),
        steps=_steps(row[8]),
        facts=facts,
        status=cast(AdviceStatus, status if status in _STATUSES else "pending"),
        model=str(row[10]),
        rubric_version=str(row[11]),
        cost_usd=float(str(row[12] or 0)),
        created_at=datetime.fromisoformat(str(row[13])),
        decided_by=str(row[14] or ""),
        decided_at=None if row[15] is None else datetime.fromisoformat(str(row[15])),
    )


class AdviceStore:
    """Advice cards and the facts they cite, in the tracker database."""

    def __init__(self, path: Path) -> None:
        """Open (and if needed create) the advice tables in `path`."""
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

    def cards(self, project_id: str) -> list[AdviceCard]:
        """Every card of a project with its facts, oldest first."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM brand_advice WHERE project_id = ? "  # noqa: S608
                "ORDER BY created_at, advice_id",
                (project_id,),
            ).fetchall()
            facts: dict[str, list[AdviceFact]] = {}
            for fact in conn.execute(
                "SELECT advice_id, fact_id, statement, brand, platform, hits, total, value, "
                "rival_sentiment FROM brand_advice_facts WHERE project_id = ? "
                "ORDER BY advice_id, position",
                (project_id,),
            ):
                facts.setdefault(str(fact[0]), []).append(
                    AdviceFact(
                        fact_id=str(fact[1]),
                        statement=str(fact[2]),
                        brand=str(fact[3] or ""),
                        platform=str(fact[4] or ""),
                        hits=None if fact[5] is None else int(fact[5]),
                        total=None if fact[6] is None else int(fact[6]),
                        value=None if fact[7] is None else float(fact[7]),
                        rival_sentiment=bool(fact[8]),
                    )
                )
        return [_card(tuple(row), facts.get(str(row[1]), [])) for row in rows]

    def card(self, project_id: str, advice_id: str) -> AdviceCard | None:
        """One card, or `None`."""
        return next((c for c in self.cards(project_id) if c.advice_id == advice_id), None)

    def spent_usd(self, project_id: str) -> float:
        """What the stored cards cost to write. A refused card is in the usage ledger only."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM brand_advice WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return round(float(row[0]), 6)

    # -- what a pass writes --------------------------------------------------------

    def add(self, card: AdviceCard) -> bool:
        """Store a card with its facts. One that exists is left as it is. True when new."""
        with self._connect() as conn:
            cursor = conn.execute(
                f"INSERT OR IGNORE INTO brand_advice ({_COLUMNS}) "  # noqa: S608
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    card.project_id,
                    card.advice_id,
                    card.period,
                    card.scope_hash,
                    card.priority_key,
                    card.section,
                    card.title,
                    card.body,
                    json.dumps(card.steps, ensure_ascii=False),
                    card.status,
                    card.model,
                    card.rubric_version,
                    card.cost_usd,
                    card.created_at.isoformat(),
                    card.decided_by,
                    None if card.decided_at is None else card.decided_at.isoformat(),
                ),
            )
            if not cursor.rowcount:
                return False
            conn.executemany(
                "INSERT INTO brand_advice_facts (project_id, advice_id, position, fact_id, "
                "statement, brand, platform, hits, total, value, rival_sentiment) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (
                        card.project_id,
                        card.advice_id,
                        position,
                        fact.fact_id,
                        fact.statement,
                        fact.brand,
                        fact.platform,
                        fact.hits,
                        fact.total,
                        fact.value,
                        int(fact.rival_sentiment),
                    )
                    for position, fact in enumerate(card.facts)
                ],
            )
        return True

    # -- rulings -------------------------------------------------------------------

    def rule(
        self,
        project_id: str,
        advice_id: str,
        *,
        status: AdviceStatus,
        decided_by: str = "",
        now: datetime | None = None,
    ) -> AdviceCard | None:
        """Approve a card, dismiss it, or return it to not reviewed. `None` when there is none."""
        stamp = (now or datetime.now(UTC)).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE brand_advice SET status = ?, decided_by = ?, decided_at = ? "
                "WHERE project_id = ? AND advice_id = ?",
                (status, decided_by, stamp, project_id, advice_id),
            )
        return self.card(project_id, advice_id)
