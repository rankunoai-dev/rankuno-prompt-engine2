"""Where reports, workbooks and brand logos live (ADR 0024, ADR 0029).

Rows go in the tracker database beside every other project table; the PDFs,
workbooks and logos go on the volume under `REPORTS_DIR`, because a database is
the wrong place for a megabyte of binary per month.

Both artefacts share this table deliberately. Retention, purging, the download
route and the list the UI shows are all one implementation, so a workbook
cannot quietly outlive the PDF retention window the operator set.

Two filesystem rules are enforced here and nowhere else:

* Every path is built from an id this module minted, never from caller input.
  `_project_dir` and `logo_path` refuse anything that is not a known-shape id,
  so a crafted `report_id` cannot escape the reports directory.
* Retention deletes the file and marks the row `purged_at`. The row stays: a
  client asking "what did you send me in March" deserves an answer even after
  the artefact is gone.
"""

from __future__ import annotations

import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from src.core.branding import LOGO_ID_PATTERN, Brand
from src.core.logger import get_logger
from src.core.sqlite import connect
from src.modules.reporting.schemas import (
    ExportKind,
    ReportRecord,
    ReportRequest,
    ReportState,
    WorkbookRequest,
)

__all__ = ["ReportStore"]

_logger = get_logger("modules.reporting.store")

_ID: Final = re.compile(r"^[a-f0-9]{8,32}$")

#: Every extension this app will write or serve. A download names one of these
#: or none; nothing from a caller reaches the filesystem.
_SUFFIXES: Final = ("pdf", "xlsx", "csv", "json")

_SCHEMA: Final = """
CREATE TABLE IF NOT EXISTS report_runs (
    id               TEXT PRIMARY KEY,
    project_id       TEXT NOT NULL,
    kind             TEXT NOT NULL DEFAULT 'pdf',
    state            TEXT NOT NULL,
    title            TEXT NOT NULL,
    request          TEXT NOT NULL,
    brand            TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    started_at       TEXT,
    finished_at      TEXT,
    file_name        TEXT,
    size_bytes       INTEGER,
    pages            INTEGER,
    workbook         TEXT,
    rows             INTEGER,
    flagged_rows     INTEGER,
    percent          INTEGER NOT NULL DEFAULT 0,
    step             TEXT NOT NULL DEFAULT '',
    runs_in_scope    INTEGER NOT NULL DEFAULT 0,
    answers_in_scope INTEGER NOT NULL DEFAULT 0,
    pooled           INTEGER NOT NULL DEFAULT 0,
    narrative_source TEXT,
    narrative_model  TEXT,
    spend_usd        REAL NOT NULL DEFAULT 0,
    window_label     TEXT NOT NULL DEFAULT '',
    emailed_to       INTEGER NOT NULL DEFAULT 0,
    error            TEXT,
    purged_at        TEXT
);
CREATE INDEX IF NOT EXISTS ix_report_runs_project ON report_runs (project_id, created_at DESC);
"""

_COLUMNS: Final = (
    "id, project_id, state, title, request, brand, created_at, started_at, finished_at, "
    "file_name, size_bytes, pages, narrative_source, narrative_model, spend_usd, window_label, "
    "emailed_to, error, purged_at, kind, workbook, rows, flagged_rows, runs_in_scope, "
    "answers_in_scope, pooled, percent, step"
)

#: Columns added after the table shipped. SQLite has no "add column if missing",
#: so each is tried and an "duplicate column" error means it is already there.
_MIGRATIONS: Final = (
    "ALTER TABLE report_runs ADD COLUMN kind TEXT NOT NULL DEFAULT 'pdf'",
    "ALTER TABLE report_runs ADD COLUMN workbook TEXT",
    "ALTER TABLE report_runs ADD COLUMN rows INTEGER",
    "ALTER TABLE report_runs ADD COLUMN flagged_rows INTEGER",
    "ALTER TABLE report_runs ADD COLUMN runs_in_scope INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE report_runs ADD COLUMN answers_in_scope INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE report_runs ADD COLUMN pooled INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE report_runs ADD COLUMN percent INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE report_runs ADD COLUMN step TEXT NOT NULL DEFAULT ''",
)


def _parse(value: str | None) -> datetime | None:
    """Read a stored ISO timestamp back."""
    return datetime.fromisoformat(value) if value else None


def _text(value: object) -> str | None:
    """A nullable text column as a string."""
    return None if value is None else str(value)


def _number(value: object) -> int | None:
    """A nullable integer column, whatever SQLite handed back."""
    return None if value is None else int(str(value))


def _row(record: tuple[object, ...]) -> ReportRecord:
    """Rebuild a record from its row."""
    return ReportRecord(
        id=str(record[0]),
        project_id=str(record[1]),
        state=ReportState(str(record[2])),
        title=str(record[3]),
        request=ReportRequest.model_validate_json(str(record[4])),
        brand=Brand.model_validate_json(str(record[5])),
        created_at=datetime.fromisoformat(str(record[6])),
        started_at=_parse(_text(record[7])),
        finished_at=_parse(_text(record[8])),
        file_name=_text(record[9]),
        size_bytes=_number(record[10]),
        pages=_number(record[11]),
        narrative_source=_text(record[12]),
        narrative_model=_text(record[13]),
        spend_usd=float(str(record[14])),
        window_label=str(record[15]),
        emailed_to=int(str(record[16])),
        error=_text(record[17]),
        purged_at=_parse(_text(record[18])),
        kind=ExportKind(str(record[19] or "pdf")),
        workbook=(
            WorkbookRequest.model_validate_json(str(record[20])) if record[20] is not None else None
        ),
        rows=_number(record[21]),
        flagged_rows=_number(record[22]),
        runs_in_scope=int(str(record[23] or 0)),
        answers_in_scope=int(str(record[24] or 0)),
        pooled=bool(record[25]),
        percent=int(str(record[26] or 0)),
        step=str(record[27] or ""),
    )


class ReportStore:
    """Rows in SQLite, artefacts on the volume."""

    def __init__(self, db_path: Path, reports_dir: Path) -> None:
        """Create the schema. Directories are made when something is written.

        Constructing a store must not leave folders on a volume that may hold
        no reports at all: the control plane builds one on every start.
        """
        self._path = db_path
        self._root = reports_dir
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            for statement in _MIGRATIONS:
                try:
                    conn.execute(statement)
                except sqlite3.OperationalError as error:
                    if "duplicate column" not in str(error).lower():
                        raise

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open the tracker database, commit, and always close.

        `connect()` hands back a raw connection: `with` on it commits, but it
        does not close, so a `with connect(...)` here would leak a handle per
        call and leave the file's WAL behind. Same shape as every other store.
        """
        conn = connect(self._path)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # -- paths ------------------------------------------------------------

    def _project_dir(self, project_id: str) -> Path:
        """The folder holding one project's PDFs, created on demand."""
        if not _ID.match(project_id):
            msg = f"{project_id!r} is not a project id."
            raise ValueError(msg)
        path = self._root / "projects" / project_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def file_path(self, record: ReportRecord, suffix: str | None = None) -> Path | None:
        """Where `record`'s artefact is, or None when there is nothing to serve.

        `suffix` picks one of the sibling formats a workbook wrote. It is
        checked against a fixed set rather than used as given, so a caller
        cannot name a path: the name is always this record's id plus a suffix
        this module recognises.
        """
        if record.file_name is None:
            return None
        if suffix is not None and suffix not in _SUFFIXES:
            msg = f"{suffix!r} is not a format this app writes."
            raise ValueError(msg)
        wanted = record.suffix if suffix is None else suffix
        stem = record.file_name
        for known in _SUFFIXES:
            stem = stem.removesuffix(f".{known}")
        if not _ID.match(stem):
            msg = "stored file name is not a report id."
            raise ValueError(msg)
        return self._project_dir(record.project_id) / f"{stem}.{wanted}"

    def logo_path(self, logo_id: str) -> Path:
        """Where a stored logo is; refuses any name this app did not mint."""
        if not LOGO_ID_PATTERN.match(logo_id):
            msg = "logo id must be a stored logo name."
            raise ValueError(msg)
        return self._root / "branding" / logo_id

    def save_logo(self, data: bytes, suffix: str) -> str:
        """Write a validated image and return its id."""
        logo_id = f"{uuid.uuid4().hex[:16]}.{suffix}"
        path = self.logo_path(logo_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return logo_id

    # -- rows -------------------------------------------------------------

    def create(
        self,
        project_id: str,
        request: ReportRequest,
        brand: Brand,
        title: str,
        *,
        kind: ExportKind = ExportKind.PDF,
        workbook: WorkbookRequest | None = None,
    ) -> ReportRecord:
        """Queue a report or a workbook and return its row."""
        record = ReportRecord(
            id=uuid.uuid4().hex[:16],
            project_id=project_id,
            kind=kind,
            state=ReportState.QUEUED,
            request=request,
            workbook=workbook,
            brand=brand,
            title=title,
            created_at=datetime.now(UTC),
        )
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO report_runs ({_COLUMNS}) VALUES "  # noqa: S608 - constant columns, bound values
                "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    record.id,
                    record.project_id,
                    record.state.value,
                    record.title,
                    record.request.model_dump_json(),
                    record.brand.model_dump_json(),
                    record.created_at.isoformat(),
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    0.0,
                    "",
                    0,
                    None,
                    None,
                    record.kind.value,
                    record.workbook.model_dump_json() if record.workbook else None,
                    None,
                    None,
                    0,
                    0,
                    0,
                    0,
                    "",
                ),
            )
        return record

    def save(self, record: ReportRecord) -> ReportRecord:
        """Write every mutable column of `record` back."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE report_runs SET state=?, started_at=?, finished_at=?, file_name=?, "
                "size_bytes=?, pages=?, narrative_source=?, narrative_model=?, spend_usd=?, "
                "window_label=?, emailed_to=?, error=?, purged_at=?, rows=?, flagged_rows=?, "
                "runs_in_scope=?, answers_in_scope=?, pooled=?, percent=?, step=? "
                "WHERE id=?",
                (
                    record.state.value,
                    record.started_at.isoformat() if record.started_at else None,
                    record.finished_at.isoformat() if record.finished_at else None,
                    record.file_name,
                    record.size_bytes,
                    record.pages,
                    record.narrative_source.value if record.narrative_source else None,
                    record.narrative_model,
                    record.spend_usd,
                    record.window_label,
                    record.emailed_to,
                    record.error,
                    record.purged_at.isoformat() if record.purged_at else None,
                    record.rows,
                    record.flagged_rows,
                    record.runs_in_scope,
                    record.answers_in_scope,
                    int(record.pooled),
                    record.percent,
                    record.step,
                    record.id,
                ),
            )
        return record

    def write_artifact(self, record: ReportRecord, data: bytes, suffix: str | None = None) -> str:
        """Store the artefact and return the file name to record.

        The name is built from the record's own id and a suffix this module
        recognises, never from anything a caller sent, which is what keeps the
        download route safe.
        """
        # `is None` rather than falsy: an empty suffix is a caller's mistake, not
        # a request for the default, and silently writing the default would put
        # the workbook's own bytes where a sibling format was meant to go.
        wanted = record.suffix if suffix is None else suffix
        if wanted not in _SUFFIXES:
            msg = f"{wanted!r} is not a format this app writes."
            raise ValueError(msg)
        name = f"{record.id}.{wanted}"
        (self._project_dir(record.project_id) / name).write_bytes(data)
        return name

    def _unlink_all(self, record: ReportRecord) -> None:
        """Remove every format written for one record, not just the main one.

        A workbook can have written a CSV and a JSON beside its sheet. Deleting
        only the primary file would leave the rest on the volume after the row
        said they were gone.
        """
        for suffix in _SUFFIXES:
            path = self.file_path(record, suffix)
            if path is not None and path.exists():
                path.unlink()

    def get(self, report_id: str) -> ReportRecord | None:
        """One report, or None."""
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {_COLUMNS} FROM report_runs WHERE id=?",  # noqa: S608 - constant columns
                (report_id,),
            ).fetchone()
        return _row(row) if row else None

    def list_for(
        self, project_id: str, limit: int = 50, *, kind: ExportKind | None = None
    ) -> list[ReportRecord]:
        """A project's artefacts, newest first; one kind when asked for."""
        clause = "" if kind is None else " AND kind=?"
        params: tuple[object, ...] = (
            (project_id, limit) if kind is None else (project_id, kind.value, limit)
        )
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM report_runs WHERE project_id=?{clause} "  # noqa: S608 - constant columns
                "ORDER BY created_at DESC LIMIT ?",
                params,
            ).fetchall()
        return [_row(row) for row in rows]

    def delete(self, report_id: str) -> bool:
        """Remove a report and its file; True when something was deleted."""
        record = self.get(report_id)
        if record is None:
            return False
        self._unlink_all(record)
        with self._connect() as conn:
            conn.execute("DELETE FROM report_runs WHERE id=?", (report_id,))
        return True

    def delete_project(self, project_id: str) -> None:
        """Drop every row and file for a project, when the project goes."""
        for record in self.list_for(project_id, limit=10_000):
            self._unlink_all(record)
        with self._connect() as conn:
            conn.execute("DELETE FROM report_runs WHERE project_id=?", (project_id,))

    def purge(self, retention_days: int) -> int:
        """Delete artefacts older than the window; keep the rows. Returns the count."""
        cutoff = datetime.now(UTC) - timedelta(days=retention_days)
        purged = 0
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM report_runs WHERE purged_at IS NULL "  # noqa: S608 - constant columns
                "AND file_name IS NOT NULL AND created_at < ?",
                (cutoff.isoformat(),),
            ).fetchall()
        for row in rows:
            record = _row(row)
            self._unlink_all(record)
            record.purged_at = datetime.now(UTC)
            self.save(record)
            purged += 1
        if purged:
            _logger.info("reports_purged", extra={"count": purged, "days": retention_days})
        return purged
