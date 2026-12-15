"""Storage, retention and the generation worker, with no vendor and no SMTP."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.branding import Brand
from src.core.config import Settings
from src.core.errors import IntegrationError
from src.modules.reporting.schemas import (
    ExportFormat,
    ExportKind,
    NarrativeSource,
    ReportRequest,
    ReportState,
    WorkbookRequest,
)
from src.modules.reporting.store import ReportStore
from src.modules.reporting.worker import (
    QueueFull,
    ReportInputs,
    ReportWorker,
    WorkbookInputs,
)

# A real 4x2 PNG: Pillow verifies the CRC, so a hand-written header fails.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000040000000208060000007fa87d63"
    "000000134944415478da6394b78affcf80049818d00000350801bb4db3d45e0000"
    "000049454e44ae426082"
)


@pytest.fixture
def store(tmp_path) -> ReportStore:
    return ReportStore(tmp_path / "cp.sqlite", tmp_path / "reports")


def _inputs(project, insights, positions, previous_positions) -> ReportInputs:
    return ReportInputs(
        project=project,
        insights=insights,
        positions=positions,
        previous_positions=previous_positions,
    )


def _worker(store, inputs, **kwargs) -> ReportWorker:
    settings = kwargs.pop("settings", Settings(anthropic_api_key=None))
    return ReportWorker(
        store, lambda _pid, _cid: inputs, settings=settings, autostart=False, **kwargs
    )


class FakeMailer:
    """Records sends instead of making them."""

    def __init__(self, *, configured: bool = True, error: Exception | None = None) -> None:
        self.configured = configured
        self.error = error
        self.sent: list[dict[str, object]] = []

    def send(self, **kwargs: object) -> int:
        if self.error:
            raise self.error
        self.sent.append(kwargs)
        recipients = kwargs.get("to")
        return len(recipients) if isinstance(recipients, list) else 0


def test_a_report_runs_end_to_end_and_lands_on_disk(
    store, project, insights, positions, previous_positions
):
    """Queued to done, with a file, a page count and the narrative's provenance."""
    worker = _worker(store, _inputs(project, insights, positions, previous_positions))
    record = store.create(project.id, ReportRequest(), project.brand, "September 2026")
    assert record.state is ReportState.QUEUED

    done = worker.generate(record)
    assert done.state is ReportState.DONE
    assert done.pages and done.pages >= 3
    assert done.size_bytes and done.size_bytes > 1000
    assert done.narrative_source is NarrativeSource.TEMPLATE  # no key configured
    assert done.spend_usd == 0.0
    assert done.window_label.endswith("3 crawl(s)")
    path = store.file_path(done)
    assert path is not None and path.exists()
    assert path.read_bytes()[:4] == b"%PDF"
    assert store.get(done.id) is not None and store.list_for(project.id)[0].id == done.id


def test_a_loader_failure_marks_the_row_and_keeps_the_worker_alive(store, project):
    """A broken window is a failed report, not a dead thread."""

    def explode(_pid: str, _cid: str | None) -> ReportInputs:
        msg = "no consolidation"
        raise KeyError(msg)

    worker = ReportWorker(
        store, explode, settings=Settings(anthropic_api_key=None), autostart=False
    )
    record = store.create(project.id, ReportRequest(), project.brand, "t")
    failed = worker.generate(record)
    assert failed.state is ReportState.FAILED
    assert failed.error is not None and "no consolidation" in failed.error
    assert failed.file_name is None


def test_email_delivery_is_optional_and_a_failure_never_loses_the_report(
    store, project, insights, positions, previous_positions
):
    """The PDF exists whether or not the mail server cooperated."""
    inputs = _inputs(project, insights, positions, previous_positions)
    mailer = FakeMailer()
    worker = _worker(store, inputs, mailer=mailer)
    record = store.create(
        project.id, ReportRequest(email_to=["priya@client.com"]), project.brand, "t"
    )
    done = worker.generate(record)
    assert done.state is ReportState.DONE
    assert done.emailed_to == 1
    assert mailer.sent and mailer.sent[0]["to"] == ["priya@client.com"]

    broken = _worker(store, inputs, mailer=FakeMailer(error=IntegrationError("smtp", "refused")))
    second = broken.generate(
        store.create(project.id, ReportRequest(email_to=["priya@client.com"]), project.brand, "t")
    )
    assert second.state is ReportState.DONE
    assert second.emailed_to == 0
    assert second.error is not None and "email failed" in second.error

    unconfigured = _worker(store, inputs, mailer=FakeMailer(configured=False))
    third = unconfigured.generate(
        store.create(project.id, ReportRequest(email_to=["priya@client.com"]), project.brand, "t")
    )
    assert third.state is ReportState.DONE
    assert third.emailed_to == 0
    assert third.error is not None and "SMTP is not configured" in third.error


def test_the_queue_is_bounded(store, project, insights, positions, previous_positions):
    """Twenty waiting reports is already pathological; the twenty-first is refused."""
    worker = _worker(store, _inputs(project, insights, positions, previous_positions))
    for _ in range(20):
        worker.submit(store.create(project.id, ReportRequest(), project.brand, "t"))
    with pytest.raises(QueueFull):
        worker.submit(store.create(project.id, ReportRequest(), project.brand, "t"))


def test_a_logo_is_stored_under_a_minted_name_and_nothing_else_resolves(store):
    """A caller-supplied path must not reach the filesystem."""
    logo_id = store.save_logo(PNG, "png")
    assert store.logo_path(logo_id).exists()
    for hostile in ("../../etc/passwd", "a.png/../../x", "..\\windows\\win.ini", "x.svg"):
        with pytest.raises(ValueError, match="logo id"):
            store.logo_path(hostile)


def test_a_brand_logo_is_drawn_when_present_and_skipped_when_missing(
    store, project, insights, positions, previous_positions
):
    """A deleted logo file costs the cover its image, never the report."""
    logo_id = store.save_logo(PNG, "png")
    brand = Brand(logo_id=logo_id, agency_name="RankUno")
    inputs = _inputs(project, insights, positions, previous_positions)
    worker = _worker(store, inputs)
    with_logo = worker.generate(store.create(project.id, ReportRequest(), brand, "t"))
    assert with_logo.state is ReportState.DONE

    store.logo_path(logo_id).unlink()
    without = worker.generate(store.create(project.id, ReportRequest(), brand, "t"))
    assert without.state is ReportState.DONE


def test_retention_removes_the_file_and_keeps_the_row(
    store, project, insights, positions, previous_positions
):
    """'What did you send me in March' still has an answer after the purge."""
    worker = _worker(store, _inputs(project, insights, positions, previous_positions))
    done = worker.generate(store.create(project.id, ReportRequest(), project.brand, "t"))
    old = done.model_copy(update={"created_at": datetime.now(UTC) - timedelta(days=500)})
    store.save(old)
    # `save` does not move created_at, so write it directly for the test.
    import sqlite3

    with sqlite3.connect(store._path) as conn:  # noqa: SLF001 - fixing the row's age
        conn.execute(
            "UPDATE report_runs SET created_at=? WHERE id=?",
            ((datetime.now(UTC) - timedelta(days=500)).isoformat(), done.id),
        )

    assert store.purge(400) == 1
    after = store.get(done.id)
    assert after is not None
    assert after.purged_at is not None
    assert after.downloadable is False
    assert not (store.file_path(after) or store.file_path(done)).exists()
    assert store.purge(400) == 0  # already purged rows are skipped


def test_deleting_a_report_and_a_project_removes_the_artefacts(
    store, project, insights, positions, previous_positions
):
    """Nothing is left on the volume after a delete."""
    worker = _worker(store, _inputs(project, insights, positions, previous_positions))
    first = worker.generate(store.create(project.id, ReportRequest(), project.brand, "t"))
    second = worker.generate(store.create(project.id, ReportRequest(), project.brand, "t"))
    assert store.delete(first.id) is True
    assert store.get(first.id) is None
    assert store.delete("nosuchid0") is False

    path = store.file_path(second)
    store.delete_project(project.id)
    assert store.list_for(project.id) == []
    assert path is not None and not path.exists()


# -- sibling formats ------------------------------------------------------


def _workbook_record(store, project):
    """A done workbook row with its three files on disk."""
    record = store.create(
        project.id,
        ReportRequest(),
        project.brand,
        "Workbook",
        kind=ExportKind.WORKBOOK,
        workbook=WorkbookRequest(formats=[ExportFormat.XLSX, ExportFormat.CSV, ExportFormat.JSON]),
    )
    record.file_name = store.write_artifact(record, b"xlsx-bytes")
    store.write_artifact(record, b"csv,bytes", "csv")
    store.write_artifact(record, b'{"a":1}', "json")
    record.state = ReportState.DONE
    store.save(record)
    return record


def test_every_requested_format_is_written_under_the_record_id(store, project):
    record = _workbook_record(store, project)
    for suffix, expected in (("xlsx", b"xlsx-bytes"), ("csv", b"csv,bytes"), ("json", b'{"a":1}')):
        path = store.file_path(record, suffix)
        assert path is not None and path.name == f"{record.id}.{suffix}"
        assert path.read_bytes() == expected


def test_a_format_this_app_does_not_write_is_refused_before_a_path_is_built(store, project):
    """The suffix is checked against a fixed set, never used as given."""
    record = _workbook_record(store, project)
    for bad in ("exe", "../../etc/passwd", "xlsx.exe", ""):
        with pytest.raises(ValueError, match="not a format"):
            store.file_path(record, bad)
        with pytest.raises(ValueError, match="not a format"):
            store.write_artifact(record, b"x", bad)


def test_deleting_sweeps_every_sibling_format(store, project):
    """A CSV left behind after the row says it is gone is a data leak."""
    record = _workbook_record(store, project)
    paths = [store.file_path(record, s) for s in ("xlsx", "csv", "json")]
    assert all(p is not None and p.exists() for p in paths)
    assert store.delete(record.id) is True
    assert not any(p.exists() for p in paths if p is not None)


def test_purging_sweeps_every_sibling_format(store, project):
    import sqlite3

    record = _workbook_record(store, project)
    paths = [store.file_path(record, s) for s in ("xlsx", "csv", "json")]
    with sqlite3.connect(store._path) as conn:  # noqa: SLF001 - fixing the row's age
        conn.execute(
            "UPDATE report_runs SET created_at=? WHERE id=?",
            ((datetime.now(UTC) - timedelta(days=500)).isoformat(), record.id),
        )
    assert store.purge(400) == 1
    assert not any(p.exists() for p in paths if p is not None)


def test_the_record_lists_only_the_formats_it_was_asked_for(store, project):
    record = _workbook_record(store, project)
    assert record.formats() == ("xlsx", "csv", "json")

    csv_only = store.create(
        project.id,
        ReportRequest(),
        project.brand,
        "Workbook",
        kind=ExportKind.WORKBOOK,
        workbook=WorkbookRequest(formats=[ExportFormat.CSV]),
    )
    # Excel is always present: it is the workbook itself, not an extra.
    assert csv_only.formats() == ("xlsx", "csv")


def test_a_pdf_report_offers_only_a_pdf(store, project, insights, positions, previous_positions):
    worker = _worker(store, _inputs(project, insights, positions, previous_positions))
    done = worker.generate(store.create(project.id, ReportRequest(), project.brand, "t"))
    assert done.formats() == ("pdf",)
    assert done.media_type == "application/pdf"


# -- the worker's workbook path -------------------------------------------


@pytest.fixture
def workbook_db(tmp_path):
    """A real time-series database with one capture, built through the store.

    Reuses the workbook tests' fixture rather than writing rows by hand, so a
    schema rename breaks this test too.
    """
    from tests.modules.reporting.test_workbook import LOB, RUN_C, seed_time_series

    return LOB, RUN_C, seed_time_series(tmp_path / "ts.sqlite").path


def _workbook_worker(store, project, lob, db_path, request_formats):
    from src.modules.reporting.workbook import WorkbookOptions

    def loader(_project_id: str, request: WorkbookRequest) -> WorkbookInputs:
        assert request.formats == request_formats
        return WorkbookInputs(
            lob=lob,
            db_path=db_path,
            options=WorkbookOptions(market="Canada", brand_terms=("Manulife",)),
            run_ids=list(request.run_ids),
        )

    return ReportWorker(
        store,
        lambda _pid, _cid: None,  # type: ignore[arg-type,return-value]
        workbook_loader=loader,
        settings=Settings(anthropic_api_key=None),
        autostart=False,
    )


def test_the_worker_builds_a_workbook_with_every_requested_format(store, project, workbook_db):
    lob, run_id, db_path = workbook_db
    formats = [ExportFormat.XLSX, ExportFormat.CSV, ExportFormat.JSON]
    worker = _workbook_worker(store, project, lob, db_path, formats)
    record = store.create(
        project.id,
        ReportRequest(),
        project.brand,
        "Canada data workbook",
        kind=ExportKind.WORKBOOK,
        workbook=WorkbookRequest(market="Canada", run_ids=[run_id], formats=formats),
    )

    done = worker.generate(record)

    assert done.state is ReportState.DONE, done.error
    assert done.rows and done.rows > 0
    assert done.answers_in_scope > 0
    assert done.runs_in_scope == 1
    assert done.percent == 100 and done.step == "Ready"
    for suffix in ("xlsx", "csv", "json"):
        path = store.file_path(done, suffix)
        assert path is not None and path.exists(), f"no .{suffix} was written"
        assert path.stat().st_size > 0


def test_a_format_that_was_not_asked_for_is_not_written(store, project, workbook_db):
    lob, run_id, db_path = workbook_db
    formats = [ExportFormat.XLSX]
    worker = _workbook_worker(store, project, lob, db_path, formats)
    record = store.create(
        project.id,
        ReportRequest(),
        project.brand,
        "Canada data workbook",
        kind=ExportKind.WORKBOOK,
        workbook=WorkbookRequest(market="Canada", run_ids=[run_id], formats=formats),
    )

    done = worker.generate(record)

    assert done.state is ReportState.DONE, done.error
    assert store.file_path(done, "xlsx").exists()  # type: ignore[union-attr]
    assert not store.file_path(done, "csv").exists()  # type: ignore[union-attr]


def test_progress_is_saved_as_the_build_runs(store, project, workbook_db):
    """The browser polls the row, so the row has to carry the stage."""
    lob, run_id, db_path = workbook_db
    worker = _workbook_worker(store, project, lob, db_path, [ExportFormat.XLSX])
    record = store.create(
        project.id,
        ReportRequest(),
        project.brand,
        "Canada data workbook",
        kind=ExportKind.WORKBOOK,
        workbook=WorkbookRequest(market="Canada", run_ids=[run_id]),
    )
    seen: list[tuple[int, str]] = []
    original = store.save

    def spy(row):
        seen.append((row.percent, row.step))
        return original(row)

    store.save = spy  # type: ignore[method-assign]
    try:
        worker.generate(record)
    finally:
        store.save = original  # type: ignore[method-assign]

    percents = [p for p, _ in seen]
    assert percents == sorted(percents), "progress must not go backwards"
    assert percents[-1] == 100
    assert any(step and step != "Ready" for _, step in seen), "a bar with no label says nothing"


def test_a_pdf_reports_its_stages_too(store, project, insights, positions, previous_positions):
    """A bar stuck at 0% while the state says 'running' is worse than a tag."""
    worker = _worker(store, _inputs(project, insights, positions, previous_positions))
    record = store.create(project.id, ReportRequest(narrative=False), project.brand, "t")
    seen: list[tuple[int, str]] = []
    original = store.save

    def spy(row):
        seen.append((row.percent, row.step))
        return original(row)

    store.save = spy  # type: ignore[method-assign]
    try:
        done = worker.generate(record)
    finally:
        store.save = original  # type: ignore[method-assign]

    assert done.state is ReportState.DONE, done.error
    percents = [p for p, _ in seen]
    assert percents == sorted(percents)
    assert percents[-1] == 100
    assert done.step == "Ready"
    assert any(step not in {"", "Ready"} for _, step in seen)


def test_a_workbook_without_a_loader_fails_the_row_rather_than_the_process(store, project):
    """A process built without workbook support says so instead of crashing."""
    worker = _worker(store, None)
    record = store.create(
        project.id,
        ReportRequest(),
        project.brand,
        "Canada data workbook",
        kind=ExportKind.WORKBOOK,
        workbook=WorkbookRequest(market="Canada"),
    )
    done = worker.generate(record)
    assert done.state is ReportState.FAILED
    assert "without workbook support" in (done.error or "")
