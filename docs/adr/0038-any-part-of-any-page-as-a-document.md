# ADR 0038 — Any part of any page as a document

**Date**: 2026-12-29
**Status**: Accepted (cycle 0035; the operator asked that "each data
represented in the different section must be downloable in the required format
like PDF, xls ,doc")
**Builds on**: ADR 0022 (what a crawler log may reveal), ADR 0025 (rates are
pooled counts), ADR 0036 (the chart kit)

## Context

The app could make two files: the executive PDF and the data workbook. Both are
fixed reports, built in the background and stored. A person looking at one table
on one tab, with filters set, had no way to take it away except a screenshot.

There are twelve pages and well over a hundred separate tables, charts and tile
rows, and four formats. Writing an exporter for each pair was never an option.

## Decision

1. **The screen posts what it shows.** `POST /api/export` takes one
   `ExportDocument` and returns the file. The server does not recompute the
   figures, so a file always matches the filters and toggles on screen.
2. **One renderer per format, none per page.** A page describes its figures as
   blocks: heading, prose, figures, table, chart.
3. **A chart is columns of its own table.** The drawing cannot disagree with the
   numbers, and every drawing has its numbers under it.
4. **Values are typed, never formatted text.** A rate carries its share, count,
   base and range. PDF and Word print them together; Excel and CSV give each a
   column. A value nobody measured is blank, never zero.
5. **Paper is for reading, a spreadsheet is complete.** Pages leave out columns
   marked `data_only`, rows past 400 and days that hold only zeros, and say what
   they left out and that the Excel and CSV files have it.
6. **Filters and caveats travel.** The page's scope and its "before quoting"
   notes are printed on every file made from it, one part or the whole page.
7. **The brand is looked up, not posted.** The screen sends a project id. Our own
   cost and operations files are marked internal and never carry a client's
   brand. Owners and notes on action cards are staff-only, so they go in a
   separate internal file and never in the Actions download.
8. **Nothing is stored.** The bytes go straight back.

Conventions taken from the Content Processor's report builder: a plain first
sheet that says what the file is, a note on every column whose name does not
explain itself, and technical ids kept off the page.

## Alternatives rejected

- **Rebuild each view on the server.** Every filter and toggle would exist twice,
  in two languages, and drift.
- **Print the page from a browser.** A PDF of a screen has no usable tables, and
  gives nothing for Word or Excel.
- **Build files in the browser.** Three heavy libraries for every visitor, and a
  second set of document rules beside the ones the reports already follow.

## Consequences

- The server trusts the figures it is sent. A file is a copy of a screen, not
  evidence. The stored reports remain the record.
- Cells that a spreadsheet would run as a formula are disarmed, and only http(s)
  links are live, because prompts and answers are outside text.
- A new chart card is downloadable without extra work. A new table needs one
  `ExportButton` and a function listing its columns.
