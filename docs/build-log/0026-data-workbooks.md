# Cycle 0026 — Data workbooks in the app, over any set of runs

**Date**: 2026-12-01
**Operator request**: "what ever we did add it as report feature for the same,
like if a person want to generate a report dating a particular date they can
download the reports, also if a report they want to generate for multiple runs
they can do so and the number would be avearge for all those runs, add in the
app UI feature"

Decision record: ADR 0029.

## Research findings

- The three client deliverables (Canada, US, Hong Kong) were all produced by
  `scripts/export_excel.py` with hand-written flags. Every defect of the
  engagement traced to a parameter living in shell history rather than in the
  product: a brand counted on two of its five domains, a pooled scope reported
  as "55 of 73", a 299-row sheet billed as 300, and a stability column reading
  100% because of a vendor cache.
- "Average for all those runs" has two readings, and they disagree materially.
  Measured on the test fixture: a pair reading 0 of 4, then 1 of 1, then 1 of 1
  pools to 33% and means-of-percentages to 67% — a 34-point gap, produced
  entirely by a capture that half failed. ADR 0020 and ADR 0025 had already
  settled the house rule for the band and for stability, and both pool.
- The existing report machinery (ADR 0024) already had everything a second
  artefact needs: a queue off the request thread, a retention window, a purge
  that keeps the row, and a download route that builds its path from an id this
  process minted. Reusing it was less code than a parallel store and removed
  the risk of a workbook outliving the PDF retention window.
- `openpyxl` ships no type information, the same position ReportLab is in.

## What was built

- `src/modules/reporting/workbook.py` (new): `resolve_runs`, `collect`,
  `build_rows`, `build_workbook`, `highlight`, the curated `MEDIA_DOMAINS` list
  extended with the Hong Kong publishers, and the `Method` sheet.
- `src/modules/reporting/schemas.py`: `ExportKind`, `WorkbookRequest`,
  `MAX_RUNS_IN_SCOPE`; `ReportRecord` gains `kind`, `workbook`, `rows`,
  `flagged_rows`, `runs_in_scope`, `answers_in_scope`, `pooled`, `suffix`,
  `media_type`.
- `src/modules/reporting/store.py`: a `kind` column with `ALTER TABLE`
  migrations for the deployed table, `write_pdf` generalised to
  `write_artifact`, `file_path` accepting both suffixes, `list_for(kind=...)`.
- `src/modules/reporting/worker.py`: `WorkbookInputs`, a `_build` that
  dispatches on kind, `_scope_label`.
- `src/modules/control_plane/report_routes.py`: `POST
  /api/projects/{id}/workbooks` (owner write), `kind` filter on the list, the
  download serving the right media type per kind.
- `src/modules/control_plane/app.py`: `workbook_inputs`, which reads the
  client's configured domains, competitors and line of business from the
  project record, and reads a chosen date as a whole UTC day.
- `ui/src/pages/project/WorkbookCard.tsx` (new): the card and the dialog, with
  the three selection modes and the warning that states what the selection will
  pool before anything is queued.
- `ui/src/pages/project/ReportsPage.tsx`: both artefact kinds in one list, with
  the kind's icon, row-and-note counts for a workbook, and the download button
  labelled Excel or PDF.
- `scripts/export_excel.py`: reduced to a CLI over the module, plus
  `--date-from` / `--date-to`.
- `pyproject.toml`: the `openpyxl` mypy override.

## Verification

- `tests/modules/reporting/test_workbook.py` (24 tests), written through
  `TimeSeriesDB` so a schema rename breaks them rather than silently emptying a
  sheet. The pooled-versus-mean case is pinned first and asserts the mean's
  value is absent from the cell.
- `tests/modules/control_plane/test_report_routes.py`: four added — the failure
  row carries its reason, generating needs the owner credential, the list
  narrows to one kind, and a failed artefact refuses its download with 400
  rather than 500.
- `ui/src/pages/project/WorkbookCard.test.tsx` (6 tests), covering the pooling
  warning and the disabled Generate button on an empty selection.
- Regression against the shipped Hong Kong deliverable: 416 rows, 224 carrying
  a note — identical to the file already sent to the client.
- Gate: ruff format and check clean, `mypy --strict` clean, pytest 95.78%
  coverage (floor 85%), `tsc --noEmit` clean, eslint clean, vitest 107 passed.

## Known gaps

- `test_fetched_not_cited_card_reaches_insights` fails, and fails on a clean
  tree: `crawler_cards.cards_for()` uses the default `WINDOW_DAYS` while the
  funnel view accepts any window. Pre-existing, not from this cycle.
- `Citation Stability (%)` past two captures is the share of sources every
  capture agreed on, so it is not comparable across workbooks of different
  widths. The Method sheet explains what it measures but not that caveat.
- ADRs 0027 (Google AI Mode connector) and 0028 (Microsoft Copilot connector)
  are referenced by those modules' docstrings but not yet written.
- A workbook over 8,000 prompts is untested at that size.
