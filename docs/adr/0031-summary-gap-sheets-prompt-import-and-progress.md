# ADR 0031 — Summary and gap sheets, file-based prompt import, live progress, sibling formats

**Date**: 2026-12-15
**Status**: Accepted (cycle 0028; the operator asked for the two sheets that had
been built by hand for the SCIEX report, plus "a form where all the info would
be submitted like Client, their aliases, competitiors, samples to be considered,
all the platforms, import option for prompts in multiple format like .xls or
word doc and hence after the processing, also a real time progress bar, and all
the downloadable file formats")
**Builds on**: ADR 0029 (data workbooks and the pooled-rate rule), ADR 0024
(executive reports and the artefact store), ADR 0019 (per-project owner
credentials), ADR 0016 (`prompt_id` is minted once and never recomputed),
ADR 0022 (inbound crawler logs are keyed per project)

## Context

The workbook feature shipped in cycle 0026 produced the market sheet, the
answers and the method. The SCIEX deliverable that went to a client carried two
more sheets — a **Summary** and a **Gap Analysis** — which were built by hand in
Excel on top of the exported file. The same gap as last cycle, one layer up:
the deliverable was better than the product, and the difference lived in
somebody's spreadsheet rather than in code.

Four other things were asked for in the same breath. One of them already
existed: the project form (`ui/src/pages/projects/ProjectForm.tsx`) already
collects brand name, aliases, domains, competitor names and domains, seed
keywords, subtopics, the engines to query and the samples per engine. What it
could not do was read a prompt list out of the file a client actually sends.

## Decision

### A. The Summary counts prompts reached; the market sheet counts answers

A platform row on the Summary says how many of the prompts that platform
answered reached the brand **at least once**. The market sheet's rates are the
share of individual answers. These are different units and will not match.

Both are useful and neither is wrong, so rather than pick one, the headers name
what they count (`{brand} cited`, `Prompts`) and the Method sheet states the
difference. Labelling both "citation rate" is how a deck ends up contradicting
its own appendix.

The Overall row counts a prompt once if **any** platform reached it, so it is
never the sum of the rows above it. That is also written on the Method sheet,
because a reader who adds the column and gets a different number will assume
the tool is broken before assuming the row means something else.

### B. One set of counts feeds every sheet

`build_rows()` returns the per-pair facts as a third value, and the Summary and
Gap sheets read those counts rather than recomputing them from the samples.
Three sheets of one workbook disagreeing about the same brand is the specific
failure this module exists to prevent, and two code paths counting the same
thing is how that happens.

### C. Four gap buckets, one pair in exactly one of them

Competitors win and the client is absent; both appear; the client wins and
competitors are absent; neither is cited nor named. "Present" means cited **or**
named, because a brand recommended in prose without a link is still being
recommended. A test asserts the buckets sum to the row count: a pair counted
twice would make the Summary's shares disagree with the sheet whose rows the
client counts.

### D. Priority is this tool's own rule, stated rather than inferred

No priority rule was recorded with the hand-built SCIEX sheet. Its Priority
column was tabulated against section and category and **no rule fit** — 48 High
and 29 Medium shared one category, Comparative split 54/36. Rather than guess at
an undocumented heuristic and present the guess as the client's own, the rule is
defined in `gap_priority()` from three inputs and printed on the Method sheet:

* commercial intent — a comparison or buying question outranks a definition;
* winnability — a contest being lost outranks an open field nobody has reached;
* organic proximity — ranking on page one and still being skipped is a cheaper
  fix than having no page at all, so it lifts the row.

### E. "Read but never cited" is project-wide, and says so

`crawler_hits` is keyed by project and URL. Nothing in an access log records
which question a bot was answering, so a per-prompt figure would be invented.
The column is computed per project, shown only on rows where the client was not
cited, and named **"Client Pages Read, Never Cited (project-wide)"**. The
alternative — a plausible per-prompt list — is worse than no column.

### F. A prompt file is parsed on the server, previewed before it is written

`.xlsx` and `.docx` are ZIPs of XML and cannot be read in the browser, so they
are posted to `POST /api/projects/{id}/prompts/import-file`, which returns what
it read. The UI calls it with `preview=true`, puts the result in the existing
editable text box, and writes nothing until Import is pressed.

CSV and TSV go the same way even though the browser *can* read them, because
they have headers and delimiters: reading one locally put its `Prompt` header
row in the box as a prompt. Plain text still stays local — it is already the
format the box expects.

The preview is not politeness. A `prompt_id` is minted once and never
recomputed (ADR 0016), so an import that read the wrong column has already
created three hundred prompts whose ids cannot be repaired — only deleted. The
parse has to be checked before the write, not after it.

The old binary `.xls` is **refused by name**, not mis-parsed: reading it needs a
dependency this project does not carry, so the error says to save the file as
`.xlsx` or `.csv` instead. Detection is by the OLE2 magic bytes, not the
extension, so a `.xls` renamed to `.xlsx` is still recognised.

An upload is untrusted input and is read under hard bounds: 8 MB on the file,
64 MB on what a ZIP may *declare* it expands to (checked against the archive
directory before a single byte is decompressed), 5,000 rows, and the store's own
1,000-character prompt limit per cell. A pipe inside a cell becomes a slash, so
one prompt cannot split into two fields. A file that trips a bound is refused
with the reason, never silently truncated into a shorter list than the client
sent.

### G. Progress is reported per stage, not per row

`build_workbook()` takes `on_progress(percent, step)` and the worker writes each
call to the record's `percent` and `step` columns. The reports list already
polls every two seconds while a row is building, so no new channel was needed.
One small UPDATE per stage, not per row: a write per row would make the progress
bar the slowest part of producing the file. The label matters as much as the
number — "running" for ninety seconds tells an analyst nothing about whether the
build is nearly done or stuck. The PDF path reports its stages on the same two
columns, so a bar is never shown sitting at zero.

### H. Other formats are extracts of the one workbook, carried not recomputed

CSV is the market sheet flat; JSON is the per-pair counts every sheet was drawn
from. Both are produced from the `WorkbookResult` the Excel file was written
from, never by reading the database again, so a chart built from the JSON cannot
drift from the workbook downloaded beside it. The CSV carries a BOM, because
Excel reads a BOM-less UTF-8 CSV as Windows-1252 and turns every accented
publisher name into mojibake.

Excel is always produced: it is the workbook, and the others are extracts of it.

### I. A download format is a different type from a workbook format

`ExportFormat` (xlsx/csv/json) says what a workbook request may ask to be built.
`DownloadFormat` (pdf/xlsx/csv/json) says what a download route will serve.
Keeping them apart is what stops `formats: ["pdf"]` on a workbook from
type-checking, and it means the download parameter is validated by an enum
before any path is built. The suffix is then checked against the formats the
report was actually asked for, so a caller cannot probe for files a report never
wrote. Paths are still built from the record's own id plus a suffix from a fixed
tuple, never from caller input, and delete and purge now sweep every sibling:
a CSV left on the volume after the row says it is gone is a data leak.

## Consequences

* The two sheets that were built by hand are now part of every workbook, and
  can be turned off per request.
* The Priority column is defensible and documented, rather than reproduced.
* A client's prompt spreadsheet can be imported without retyping, and a bad
  parse is visible before it mints ids that cannot be repaired.
* The gap analysis is only as good as the organic snapshot behind it, so the
  sheet distinguishes "Not in top 10" (a capture looked and did not find the
  brand) from "Rank not tracked" (this project collects no rank, so nothing is
  known), and the reason column stays silent on rank in the second case.
* `WorkbookResult` now carries the market table, so a large workbook holds its
  rows in memory twice while the siblings are written. At 416 rows that is
  nothing; at 50,000 it would need streaming.

## Alternatives rejected

* **Reproducing the SCIEX Priority column by fitting its data.** No rule fit,
  and a fitted rule would have been presented to the next client as reasoning.
* **Averaging each capture's percentage**, settled in ADR 0029 and unchanged:
  on the test fixture pooled is 33% where the mean of percentages is 67%.
* **Parsing `.xls` with `xlrd`.** A dependency for a format Excel has been able
  to replace with one menu click since 2007.
* **Reading uploads in the browser with SheetJS.** A parser in the client is a
  parser that cannot be bounded by the server, and it would put a megabyte of
  library in front of a feature used once per project.
* **A WebSocket for progress.** The list already polls. A second transport for
  eight integers is not worth the reconnection logic.
