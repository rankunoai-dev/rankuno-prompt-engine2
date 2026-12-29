"""Where discovered brands and the rulings on them live (ADR 0033).

Three tables beside the tracker's own, in the same file:

* `brand_scans`: one row per stored answer read for brands, whatever happened.
  It is how a second pass knows what the first one already paid for.
* `brand_sightings`: the brands each answer names, already checked against
  the answer's text.
* `brand_decisions`: an analyst's ruling per project and brand. Nothing in
  the first two tables changes a number until a row here says `rival`.

And one for prompt research (ADR 0035):

* `prompt_decisions`: an analyst's ruling per project on a prompt the stored
  result pages suggested. The candidates themselves are never stored: they
  are recounted from the pages on every read, so they cannot go stale.

A reading that failed never replaces one that worked: an `unscored` or
`refused` scan is written only where no reading exists yet.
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
from src.integrations.schemas import Engine
from src.modules.research.brands import SampleKey
from src.modules.research.schemas import (
    BrandDecision,
    BrandKind,
    BrandSighting,
    DecisionStatus,
    DiscoveryResult,
    PromptDecision,
    PromptDecisionStatus,
    ScanStatus,
)

__all__ = ["ResearchStore"]

_SCHEMA: Final = """
CREATE TABLE IF NOT EXISTS brand_scans (
    prompt_id      TEXT NOT NULL,
    run_id         TEXT NOT NULL,
    engine         TEXT NOT NULL,
    captured_at    TEXT NOT NULL,
    text_sha1      TEXT NOT NULL,
    status         TEXT NOT NULL,
    brands         INTEGER NOT NULL DEFAULT 0,
    dropped        INTEGER NOT NULL DEFAULT 0,
    truncated      INTEGER NOT NULL DEFAULT 0,
    reused         INTEGER NOT NULL DEFAULT 0,
    cost_usd       REAL NOT NULL DEFAULT 0,
    model          TEXT NOT NULL,
    rubric_version TEXT NOT NULL,
    scanned_at     TEXT NOT NULL,
    PRIMARY KEY (prompt_id, run_id, engine, captured_at)
);
CREATE INDEX IF NOT EXISTS ix_brand_scans_text
    ON brand_scans (text_sha1, model, rubric_version);
CREATE TABLE IF NOT EXISTS brand_sightings (
    prompt_id      TEXT NOT NULL,
    run_id         TEXT NOT NULL,
    engine         TEXT NOT NULL,
    captured_at    TEXT NOT NULL,
    brand_key      TEXT NOT NULL,
    name           TEXT NOT NULL,
    kind           TEXT NOT NULL,
    as_written     TEXT NOT NULL DEFAULT '[]',
    occurrences    INTEGER NOT NULL,
    first_offset   INTEGER NOT NULL,
    position       INTEGER NOT NULL,
    known_as       TEXT NOT NULL DEFAULT '',
    model          TEXT NOT NULL,
    rubric_version TEXT NOT NULL,
    extracted_at   TEXT NOT NULL,
    PRIMARY KEY (prompt_id, run_id, engine, captured_at, brand_key)
);
CREATE INDEX IF NOT EXISTS ix_brand_sightings_key ON brand_sightings (brand_key);
CREATE TABLE IF NOT EXISTS brand_decisions (
    project_id  TEXT NOT NULL,
    brand_key   TEXT NOT NULL,
    status      TEXT NOT NULL,
    name        TEXT NOT NULL,
    terms       TEXT NOT NULL DEFAULT '[]',
    merged_into TEXT,
    note        TEXT NOT NULL DEFAULT '',
    decided_by  TEXT NOT NULL DEFAULT '',
    decided_at  TEXT NOT NULL,
    PRIMARY KEY (project_id, brand_key)
);
CREATE TABLE IF NOT EXISTS prompt_decisions (
    project_id TEXT NOT NULL,
    prompt_key TEXT NOT NULL,
    status     TEXT NOT NULL,
    text       TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    decided_by TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL,
    PRIMARY KEY (project_id, prompt_key)
);
"""

_READ: Final = (ScanStatus.OK.value, ScanStatus.EMPTY.value)
_SIGHTING_COLUMNS: Final = (
    "prompt_id, run_id, engine, captured_at, brand_key, name, kind, as_written, occurrences, "
    "first_offset, position, known_as, model, rubric_version, extracted_at"
)


def _sighting(row: tuple[object, ...]) -> BrandSighting:
    return BrandSighting(
        prompt_id=str(row[0]),
        run_id=str(row[1]),
        engine=Engine(str(row[2])),
        captured_at=datetime.fromisoformat(str(row[3])),
        brand_key=str(row[4]),
        name=str(row[5]),
        kind=BrandKind(str(row[6])),
        as_written=[str(v) for v in json.loads(str(row[7]))],
        occurrences=int(str(row[8])),
        first_offset=int(str(row[9])),
        order=int(str(row[10])),
        known_as=str(row[11]),
        model=str(row[12]),
        rubric_version=str(row[13]),
        extracted_at=datetime.fromisoformat(str(row[14])),
    )


class ResearchStore:
    """Sightings, scans and rulings in the tracker database."""

    def __init__(self, path: Path) -> None:
        """Open (and if needed create) the research tables in `path`."""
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

    # -- discovery ----------------------------------------------------------------

    def record(self, result: DiscoveryResult) -> None:
        """Store one pass. A reading replaces the answer's earlier one; a failure never does."""
        by_answer: dict[tuple[str, str, str, str], list[BrandSighting]] = {}
        for s in result.sightings:
            key = (s.prompt_id, s.run_id, s.engine.value, s.captured_at.isoformat())
            by_answer.setdefault(key, []).append(s)
        with self._connect() as conn:
            for scan in result.scans:
                key = (
                    scan.prompt_id,
                    scan.run_id,
                    scan.engine.value,
                    scan.captured_at.isoformat(),
                )
                values = (
                    *key,
                    scan.text_sha1,
                    scan.status.value,
                    scan.brands,
                    scan.dropped,
                    int(scan.truncated),
                    int(scan.reused),
                    scan.cost_usd,
                    scan.model,
                    scan.rubric_version,
                    scan.scanned_at.isoformat(),
                )
                if scan.status.value not in _READ:
                    conn.execute(
                        "INSERT OR IGNORE INTO brand_scans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        values,
                    )
                    continue
                conn.execute(
                    "INSERT OR REPLACE INTO brand_scans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    values,
                )
                conn.execute(
                    "DELETE FROM brand_sightings WHERE prompt_id = ? AND run_id = ? "
                    "AND engine = ? AND captured_at = ?",
                    key,
                )
                conn.executemany(
                    f"INSERT OR REPLACE INTO brand_sightings ({_SIGHTING_COLUMNS}) "  # noqa: S608 - constant columns, bound values
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    [
                        (
                            *key,
                            s.brand_key,
                            s.name,
                            s.kind.value,
                            json.dumps(s.as_written, ensure_ascii=False),
                            s.occurrences,
                            s.first_offset,
                            s.order,
                            s.known_as,
                            s.model,
                            s.rubric_version,
                            s.extracted_at.isoformat(),
                        )
                        for s in by_answer.get(key, [])
                    ],
                )

    def scanned_keys(
        self, prompt_ids: Sequence[str], *, model: str, rubric_version: str
    ) -> set[SampleKey]:
        """Answers already read under this model and rubric; a pass skips them."""
        if not prompt_ids:
            return set()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT prompt_id, run_id, engine, captured_at FROM brand_scans "
                "WHERE prompt_id IN (SELECT value FROM json_each(?)) AND model = ? "
                "AND rubric_version = ? AND status IN (?, ?)",
                (json.dumps(list(prompt_ids)), model, rubric_version, *_READ),
            ).fetchall()
        return {(str(r[0]), str(r[1]), str(r[2]), str(r[3])) for r in rows}

    def known_texts(
        self, prompt_ids: Sequence[str], *, model: str, rubric_version: str
    ) -> dict[str, list[BrandSighting]]:
        """What earlier readings found, by the key of the cleaned answer text."""
        if not prompt_ids:
            return {}
        with self._connect() as conn:
            scans = conn.execute(
                "SELECT prompt_id, run_id, engine, captured_at, text_sha1 FROM brand_scans "
                "WHERE prompt_id IN (SELECT value FROM json_each(?)) AND model = ? "
                "AND rubric_version = ? AND status IN (?, ?) ORDER BY scanned_at",
                (json.dumps(list(prompt_ids)), model, rubric_version, *_READ),
            ).fetchall()
        by_answer: dict[tuple[str, str, str, str], list[BrandSighting]] = {}
        for s in self.sightings(prompt_ids):
            key = (s.prompt_id, s.run_id, s.engine.value, s.captured_at.isoformat())
            by_answer.setdefault(key, []).append(s)
        known: dict[str, list[BrandSighting]] = {}
        for row in scans:
            key = (str(row[0]), str(row[1]), str(row[2]), str(row[3]))
            known.setdefault(str(row[4]), by_answer.get(key, []))
        return known

    def sightings(self, prompt_ids: Sequence[str]) -> list[BrandSighting]:
        """Every stored sighting for these prompts, in answer then appearance order."""
        if not prompt_ids:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_SIGHTING_COLUMNS} FROM brand_sightings "  # noqa: S608 - constant columns, bound values
                "WHERE prompt_id IN (SELECT value FROM json_each(?)) "
                "ORDER BY captured_at, prompt_id, engine, position",
                (json.dumps(list(prompt_ids)),),
            ).fetchall()
        return [_sighting(r) for r in rows]

    def coverage(self, prompt_ids: Sequence[str]) -> dict[str, float]:
        """How many of these prompts' answers have been read, and what it cost."""
        if not prompt_ids:
            return {"read": 0, "failed": 0, "spent_usd": 0.0}
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(status IN (?, ?)), 0), "
                "COALESCE(SUM(status NOT IN (?, ?)), 0), "
                "COALESCE(SUM(cost_usd), 0) FROM brand_scans "
                "WHERE prompt_id IN (SELECT value FROM json_each(?))",
                (*_READ, *_READ, json.dumps(list(prompt_ids))),
            ).fetchone()
        return {
            "read": int(row[0]),
            "failed": int(row[1]),
            "spent_usd": round(float(row[2]), 6),
        }

    # -- rulings ------------------------------------------------------------------

    def decide(self, decision: BrandDecision) -> None:
        """Record or replace the ruling on one brand for one project."""
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO brand_decisions (project_id, brand_key, status, name, "
                "terms, merged_into, note, decided_by, decided_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    decision.project_id,
                    decision.brand_key,
                    decision.status.value,
                    decision.name,
                    json.dumps(decision.terms, ensure_ascii=False),
                    decision.merged_into,
                    decision.note,
                    decision.decided_by,
                    decision.decided_at.isoformat(),
                ),
            )

    def withdraw(self, project_id: str, brand_key: str) -> bool:
        """Return a brand to pending. True when there was a ruling to remove."""
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM brand_decisions WHERE project_id = ? AND brand_key = ?",
                (project_id, brand_key),
            )
        return cursor.rowcount > 0

    def decisions(self, project_id: str) -> list[BrandDecision]:
        """Every ruling for a project, oldest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT project_id, brand_key, status, name, terms, merged_into, note, "
                "decided_by, decided_at FROM brand_decisions WHERE project_id = ? "
                "ORDER BY decided_at, brand_key",
                (project_id,),
            ).fetchall()
        return [
            BrandDecision(
                project_id=str(r[0]),
                brand_key=str(r[1]),
                status=DecisionStatus(str(r[2])),
                name=str(r[3]),
                terms=[str(v) for v in json.loads(str(r[4]))],
                merged_into=None if r[5] is None else str(r[5]),
                note=str(r[6]),
                decided_by=str(r[7]),
                decided_at=datetime.fromisoformat(str(r[8])),
            )
            for r in rows
        ]

    # -- rulings on harvested prompts (ADR 0035) ----------------------------

    def decide_prompt(self, decision: PromptDecision) -> None:
        """Store a ruling on a harvested prompt, replacing any earlier one."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO prompt_decisions (project_id, prompt_key, status, text, note, "
                "decided_by, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(project_id, prompt_key) DO UPDATE SET status = excluded.status, "
                "text = excluded.text, note = excluded.note, decided_by = excluded.decided_by, "
                "decided_at = excluded.decided_at",
                (
                    decision.project_id,
                    decision.prompt_key,
                    decision.status.value,
                    decision.text,
                    decision.note,
                    decision.decided_by,
                    decision.decided_at.isoformat(),
                ),
            )

    def withdraw_prompt(self, project_id: str, prompt_key: str) -> bool:
        """Return a harvested prompt to pending. True when there was a ruling."""
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM prompt_decisions WHERE project_id = ? AND prompt_key = ?",
                (project_id, prompt_key),
            )
            return cursor.rowcount > 0

    def prompt_decisions(self, project_id: str) -> list[PromptDecision]:
        """Every ruling on a harvested prompt for one project, oldest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT project_id, prompt_key, status, text, note, decided_by, decided_at "
                "FROM prompt_decisions WHERE project_id = ? ORDER BY decided_at, prompt_key",
                (project_id,),
            ).fetchall()
        return [
            PromptDecision(
                project_id=str(r[0]),
                prompt_key=str(r[1]),
                status=PromptDecisionStatus(str(r[2])),
                text=str(r[3]),
                note=str(r[4] or ""),
                decided_by=str(r[5] or ""),
                decided_at=datetime.fromisoformat(str(r[6])),
            )
            for r in rows
        ]
