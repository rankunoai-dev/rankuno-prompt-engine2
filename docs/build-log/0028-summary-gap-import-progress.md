# Cycle 0028 — Summary and gap sheets, prompt file import, live progress, sibling formats

**Date**: 2026-12-15
**Operator request**: "i want you to include this, also a form where all the
info would be submitted like Client, their aliases, competitiors, samples to be
considered, all the platforms, import option for prompts in multiple format like
.xls or word doc and hence after the processing, also a real time progress bar,
and all the downloadable file formats" — "this" being the Summary and Gap
Analysis sheets that had been added by hand to the SCIEX deliverable.

Decision record: ADR 0031.

## Research findings

- `reports/sciex-us-REPORT.xlsx` has four sheets: `Summary`, `Gap Analysis`,
  `US` (151 x 24) and `Method`. 24 columns is exactly BASE + PAIRED + TAIL, so
  the US sheet came out of `workbook.py` and the other two were bolted on
  afterwards. Summary is 30 x 12, Gap Analysis 151 x 16.
- **The form already existed.** `ui/src/pages/projects/ProjectForm.tsx` already
  collects brand name, line of business, aliases, domains, competitor names and
  domains, seed keywords, subtopics, the engines to query (`EngineCheckboxes`,
  line 452), the interval and `samples_per_engine`. Nothing needed building
  there; the gap was reading a prompt list out of a file.
- **The SCIEX Priority column could not be reproduced.** Tabulated against
  section and gap category: 48 High and 29 Medium in the same category, 30
  Medium and 14 High in another, Comparative splitting 54 High / 36 Medium,
  Informational always Medium, Transactional 15/3. No rule fits. Decided to
  define one explicitly and print it on the Method sheet rather than guess at an
  undocumented heuristic and hand the guess to the next client as reasoning.
- `crawler_hits` is keyed by `(project_id, url_key)`. An access log does not
  record which question a bot was answering, so a per-prompt "read but not
  cited" list would be invented. Made the column project-wide and said so in the
  header.
- `python-docx`, `xlrd` and `pandas` are all absent from the environment;
  `openpyxl` is present. A `.docx` is a ZIP of XML, so Word is readable with
  `zipfile` and `xml.etree` from the standard library. The old binary `.xls`
  is not, so it is refused by name.
- The reports list already polls every two seconds while a row is queued or
  running (`useReports`), so a progress bar needed two columns on the record,
  not a new transport.

## What was built

- **`src/modules/reporting/workbook.py`** — `_write_summary_sheet()` and
  `_write_gap_sheet()`, with `gap_category()`, `gap_priority()`,
  `_organic_ranks()`, `_read_not_cited()`, `_reasons()`, `_claims()`,
  `_first_brand()`, `_by_entity()`, `_rank_text()`. `build_rows()` now returns
  the per-pair facts as a third value so every sheet counts once.
  `build_workbook()` takes `on_progress` and writes
  Summary → Gap Analysis → \<Market\> → Answers → Method.
  `workbook_csv()` and `workbook_json()` produce the sibling formats from the
  same result, never from a second read of the database.
- **The Method sheet** now documents both new sheets: that the Summary counts
  prompts and the market sheet counts answers, that Overall is not a sum, what
  the four buckets mean, how Priority is set, what the organic rank is for, and
  why the read-but-not-cited list is project-wide.
- **`src/modules/control_plane/prompt_files.py`** (new) — reads `.xlsx`,
  `.xlsm`, `.docx`, `.csv`, `.tsv` and `.txt` into the `prompt | keyword |
  subtopic` lines the store already understands. Headers are matched exactly
  against a known list, so a column called `Prompt ID` is not mistaken for the
  prompt. An unheaded list keeps its first row.
- **`POST /api/projects/{id}/prompts/import-file`** — owner write, with
  `preview=true` reading the file without creating anything.
- **`?format=` on the download route** — a `DownloadFormat` enum, checked
  against what the report was asked for.
- **UI** — sheet toggles and format checkboxes in the workbook dialog; a
  progress bar with its step label in place of the state tag while a row builds;
  one download button per format the row has; spreadsheet, Word, CSV and TSV
  upload in the prompts Import card, landing in the existing editable box.
- **The PDF path reports its stages too** — reading the figures, writing the
  summary (the model call, the slow one, named so a bar that sits still says
  why), laying out the pages. A PDF mid-build would otherwise have shown a 0%
  bar, which is worse than the tag it replaced.

## Checks

- `ruff format` + `ruff check` + `mypy --strict src`: clean (102 source files).
  Two untracked audit scripts from a parallel session carry 65 lint errors and
  were left alone.
- Backend tests: all pass. New: 21 in `tests/modules/control_plane/
  test_prompt_files.py`, 25 added to `test_workbook.py`, 11 to
  `test_store_and_worker.py`, 5 to `test_report_routes.py`, 3 to `test_app.py`.
  Two of the route tests are the whole path through the real worker thread:
  generate, then download the .xlsx, the .csv and the .json, then delete and
  confirm the siblings are gone. `src/modules/reporting/worker.py` went from
  78% to 95% coverage, `workbook.py` from 86% to 91%; `prompt_files.py` lands
  at 92%. Whole-suite coverage 95.9%, gate floor 85%.
- The workbook fixture became a function (`seed_time_series`) so the worker and
  route tests build the same database the sheet tests read, rather than a
  hand-written row that a schema rename would not break.
- UI: `tsc --noEmit` and `eslint` clean; 113 vitest tests pass (was 107).
- **Regression against the shipped Hong Kong deliverable: 416 rows, 224 carrying
  a note — identical to the file already sent to the client**, rebuilt through
  the refactored `build_rows` and the new three-value return.

## Defects found and fixed while building

- **`collect()` never selected `citation_claims`.** The gap sheet's sample
  claims raised `IndexError: No item with that key` on the first real rebuild.
  Added the column to the query and made the read tolerant of its absence:
  only some engines return attributed sentences, and only captures made after
  the field was added carry them.
- **`write_artifact(record, data, "")` wrote the default format.** `suffix or
  record.suffix` treats an empty string as "use the default", so a caller's
  mistake would have put the workbook's own bytes where a sibling was meant to
  go. Now `record.suffix if suffix is None else suffix`, and a test asserts
  `""`, `"exe"` and `"../../etc/passwd"` are all refused before a path exists.
- **A `File` posted from the browser arrived as the string "[object File]".**
  `body instanceof Blob` is false for a File created in another realm, and
  `file.arrayBuffer()` is missing from the DOM implementation the tests run
  against. The file is now read with `FileReader.readAsArrayBuffer` in the
  component and the endpoint takes bytes, so neither quirk can recur silently.
- **Two tests asserted things the code does not claim.** `gap_priority` does not
  distinguish by rank for a commercial contested row (intent alone makes it
  High), and the Summary's platform block had to be bounded before its counts
  could be summed, because the gap breakdown below it counts pairs rather than
  prompts. Both tests were wrong, not the code.

- **A competitor nobody configured read as a competitor never cited.** Citations
  are matched against a domain list, so with no competitor domains every cited
  column printed "0 (0%)" — which on a client deck is a finding, not a blank.
  Found by rebuilding Hong Kong without `--competitor-domain`. Those cells now
  say "not configured", and the Method sheet explains the wording.
- **Every gap row claimed the client ranked nowhere.** With no organic snapshot
  the rank lookup returns `None`, which printed "Not in top 10" — the same text
  a capture that looked and found nothing produces. On a project that does not
  track keyword rank that is a finding on every row, and the data does not
  support it. Now "Rank not tracked", with the reason column silent rather than
  guessing, and the Method sheet stating the difference.

## Open

- **Citations are matched at export time; mentions were matched at capture
  time.** Adding a client or competitor *domain* and re-exporting corrects past
  captures. Adding a competitor *name* does not: mention snippets are written
  by the pipeline against the names configured when the answer was captured.
  Rebuilding Hong Kong with AIA as a competitor shows this plainly — AIA cited
  22%, AIA mentioned 0%. The Method sheet now states it, and says a re-read is
  needed rather than a re-export.
  Fixing it properly means counting mentions by searching the stored answer
  text, which is possible (the text is stored, and `_first_brand` already
  searches it) but **would change figures already sent to a client**, so it is
  a decision rather than a defect to quietly patch.
- The non-preview branch of `import-file` is exercised by tests and the API but
  not by the UI, which uses preview plus the existing text import. Fine for now;
  it is the documented path for a scripted import.
