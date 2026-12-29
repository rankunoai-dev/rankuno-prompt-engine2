# Cycle 0033 — A chart kit, and a dashboard on every report

**Date**: 2026-12-28
**Operator request**: "analyze all the reports of this engine and take the
whole nature and information of the reports and then decide that how we can add
the dashboard in each reports and how we can visualize the data in the form of
graph , pie charts , venn diagram and other impressive visualization", then,
after the investigation, "yes do all the steps one by one".

Decision record: ADR 0036.

## Research findings

- **The data was already there.** Nearly every chart draws from a payload its
  page already loads. Only spend per day needed a new field.
- **The existing charts could not be tested.** They are canvases, and jsdom
  has none.
- **Clients have little history.** Flynn's has three crawls on one day and
  SCIEX one, so trend charts stay empty for them until more crawls run.
- **Some requested forms would mislead.** Citation shares overlap, so they are
  not parts of a pie. Sentiment has a direction. A Venn diagram stops working
  above three sets.

## What was built

- `ui/src/components/viz/`: the chart kit. Every chart has a stated basis, a
  table view and a sentence for when there is nothing to draw.
- Dashboards on Overview, Visibility, Battleground (and its drawer), Prompts,
  Actions, Runs, Crawler logs, Costs, Atlas and Trends, and a small platform
  chart on each project card. The counting is in `ui/src/lib/*Charts.ts`.
- `reporting/pdf_charts.py`: six charts in the executive PDF. `FactSheet`
  gains `citation_overlap`, `pair_states` and `trend`.
- `core/xlsx_charts.py`: a "Dashboard" first sheet in the data and research
  workbooks, and a Summary sheet in `scripts/export_robots_audit.py`.
- `core/platform_style.py`: one table of platform order and colour.
- `GET /api/costs` gains `daily`.
- Fixed on the way: the Atlas labelling other clients' sites as the brand's;
  the Atlas hiding AI Mode and Copilot; the workbook naming the brand by a
  product alias; the Crawler logs link into Actions; the SCIEX data workbook
  that Excel would not open; the PDF printing 0% where nothing was measured.

## Decisions made while building

- Copilot's colour changed from grey to amber: grey read as "no data".
- Four or more platforms are drawn as combination rows, two or three as a Venn.
- The PDF's citation share is ranked bars, and its donut shows four pair
  states, not the workbook's gap buckets, which it cannot compute.
- The old daily strip on Crawler logs was replaced, not kept beside the new one.
- Zero on a project card is an empty track, so it cannot pass for a small value.

## Verified

- Backend: the full `pytest` suite and `mypy src` pass. `ruff check` and
  `ruff format --check` are clean on every file of this cycle except
  `scripts/export_robots_audit.py`.
- UI: type check, `eslint src`, prettier, `npm run build`, 190 unit tests and
  the 3 Playwright smoke tests pass.
- `openapi.json` equals the description built from the code, and the generated
  types match it.
- Pages were viewed with real data on a copy of the database, in light and
  dark. PDF samples were rendered; workbook samples were opened in Excel.
- No vendor call was made.

## Not done

- **`scripts\verify.ps1` is red.** Files outside this cycle fail ruff:
  `scripts/export_robots_audit.py`, `scripts/run_target_outlets_audit.py` and
  three files in `learning/`.
- No chart on Reports & alerts: no alert is stored.
- The three older Atlas charts were not redrawn with the kit.
- The other faults found are in `docs/KNOWN_GAPS.md`.
