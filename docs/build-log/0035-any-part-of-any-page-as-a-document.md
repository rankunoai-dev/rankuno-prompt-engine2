# Cycle 0035 — Any part of any page as a document

**Date**: 2026-12-29
**Operator request**: "analyze all the table and everything across the app and i
want that each data represented in the different section must be downloable in
the required format like PDF, xls ,doc".

Decision record: ADR 0038.

## Research findings

- Read-only investigators listed every table, chart and tile row on every page,
  with its source, filters and what must not leave the app.
- Many parts repeat one shape: a chart card with a table view. One reader
  (`fromViz.ts`) covers them.
- The "context report maker" named in the request was not found under that name.
  The Content Processor's report builder was taken to be it.

## What was built

- `src/modules/exporting/` and `POST /api/export`: PDF, Word, Excel and CSV.
- `ui/src/components/export/` and `ui/src/lib/exports/`: a download button on
  every part and "Download page" on every page, the Atlas's six views and the
  Battleground answer drawer included.

## Found by using real data

- A chart with sixty bars was taller than a PDF page and the file failed. Tests
  had used three rows. Drawings now fit a page and say what they left out.
- A page with nothing on it offered a download with nothing in it.
- "Higher on the chart is better" was printed under an axis that is not turned
  over in the file.

## Not done

- Costs, Trends, Battleground, Runs, Prompts and Actions get their buttons in the
  next change.

See `docs/KNOWN_GAPS.md`, cycle 0035.
