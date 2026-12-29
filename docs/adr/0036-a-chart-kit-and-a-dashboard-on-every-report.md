# ADR 0036 — A chart kit, and a dashboard on every report

**Date**: 2026-12-28
**Status**: Accepted (cycle 0033; the operator asked to "analyze all the
reports of this engine … and then decide that how we can add the dashboard in
each reports and how we can visualize the data in the form of graph, pie
charts, venn diagram and other impressive visualization", and, after the
investigation, said "yes do all the steps one by one")
**Supersedes**: the chart rule in ADR 0015, decision 1 ("`@ant-design/plots`
for the Atlas charts only") and the matching lines of `docs/UI_BUILD_BRIEF.md`
("not a chart wall", "the few charts allowed", "Charts allowed here only",
"three charts only")
**Builds on**: ADR 0015 (the React UI), ADR 0024 (the executive report draws
only what is in the fact sheet), ADR 0025 (rates are pooled counts with a
stored 95% range), ADR 0029 (the data workbook's sheet layouts), ADR 0034 (the
visibility overview)

## Context

The UI was built under one rule: charts on the Atlas only, three of them. The
rule kept the first build small. A year of features later every report is a
set of tiles and tables, and the investigation found the same thing on each:
the data to draw is already in the payload the page loads, and the question a
reader brings ("where do the platforms agree?", "who gets the citations?",
"is this moving?") takes several table rows read together to answer.

Three facts shaped the decision:

- **The three existing charts cannot be tested.** They are G2 canvases
  (`@ant-design/plots`), jsdom has no canvas, so in tests only their table
  twin renders. A dashboard on every page built that way would be untested.
- **Most of what was asked for is not in the library as a safe default.** A
  Venn diagram, combination rows, a flow between two states, a bar with its
  95% range, a column strip that hatches a day no log covers: each needs rules
  the tracker already has (unmeasured is not zero; a rate carries its range;
  no composite score) and a chart library does not.
- **Six platforms have six fixed colours** (`ENGINE_COLOR`), chosen to match
  the vendors. Copilot's was a grey (`#8a8f98`), which reads as "no data"
  beside five hues.

## Decision

1. **A chart kit of our own, in `ui/src/components/viz/`.** Plain HTML and SVG
   React components, no new dependency: `RateBars`, `RankedBars`,
   `StackedBars`, `SegBar`, `DivergingBars`, `RangePlot`, `Funnel`,
   `BulletBars`, `MiniBars`, `Donut`, `Venn` / `ComboBars` / `OverlapChart`,
   `HeatGrid`, `Treemap`, `Flow`, `Bubble`, `Waterfall`, `TimeColumns`,
   `LineChart`, `Spark`, and the frame they sit in, `ChartCard`. They render
   in jsdom, so a page test can read a chart's marks. The three G2 charts on
   the Atlas stay as they are.

2. **Every chart sits in a `ChartCard`, and the card is the contract.** A
   title that names the question; a `basis` sentence saying what is counted
   and over what; a **table view** behind a toggle, holding every number the
   chart draws; an `empty` sentence for when there is nothing to draw; an
   optional `note`. The chart is a `role="group"` with a label; each mark is
   focusable, has an `aria-label` with its value, and a tooltip. No value is
   reachable only by hover or only by colour.

3. **Each page's derivations are pure functions in `ui/src/lib/*Charts.ts`**,
   tested without rendering (`dashboardCharts.test.ts`, `pageCharts.test.ts`).
   A chart component formats and draws; it does not count.

4. **Rules a chart must keep**, because the numbers under them already do:
   - Unmeasured is not zero. A platform with no answer gets no bar; a day no
     log covers is hatched; a line breaks; a card with nothing to draw says
     why instead of drawing an empty axis.
   - A rate is drawn with the 95% range stored beside it. The browser never
     works one out. Where none is stored (a single run, a window consolidated
     before ranges were kept) the chart says so.
   - No composite score, and one axis per chart.
   - A donut only for at most six parts that exclude each other and add up to
     a whole. Sentiment is a diverging bar, not a donut: its three parts have
     a direction.
   - A Venn diagram only for two or three sets, with every count printed and a
     note that circle sizes are not to scale. Four or more sets are drawn as
     combination rows (`OverlapChart` chooses).
   - Vendor figures are estimates and are never drawn as zero when absent.

5. **Colour follows the thing, never its rank.** Platforms keep
   `ENGINE_COLOR` in the fixed order of `ENGINE_ORDER`; vendors keep a fixed
   slot (`VENDOR_ORDER`); "you / a named rival / everyone else" are three role
   colours; a magnitude is one hue, light to dark, reversed in dark mode;
   status colours (success, warning, error) are used only for a state, as in
   the Battleground. Text is never in a series colour.

6. **Copilot's colour changes from `#8a8f98` to `#d99a00`.** Six vendor hues
   cannot all be told apart by a colour-blind reader: after the change the
   closest pair is Copilot and ChatGPT, at ΔE 6.0 under simulated
   colour-vision deficiency (12.4 with full colour vision), below the target
   of 8. This is accepted, on the condition rule 2 already sets: every chart
   prints the platform's name beside its mark and keeps a table view. New
   categorical series (crawler purposes, source types, cost vendors) use the
   validated slots `--viz-s1` to `--viz-s8` in order.

7. **Every page with a report gets a dashboard section** (`<section
   aria-label="Dashboard">`), built from the payloads the page already loads:

   | Page | Charts |
   | :-- | :-- |
   | Projects | a cited-rate column per platform on each card |
   | Overview | cited and named by platform, with ranges; which platforms cite or name you; source mix; sentiment; cited rate by window; moves since the last window |
   | Visibility | named and linked by platform; where mentions come from; named, linked or both; where each prompt stands; topics by size and visibility; sources where you are absent or present; brands the answers name |
   | Battleground | state of each prompt by platform; how cells moved since the window before; linked share by topic and platform; a cited and named line per crawl in the drawer |
   | Prompts | where the prompts stand; linked share by intent and stage; how settled each answer is; calls in the next crawl |
   | Actions | open actions by impact; what became of the actions; where they cluster |
   | Runs | platform calls per run; estimated spend, running total |
   | Crawler logs | fetches per day by purpose or crawler; what the crawlers came for; crawlers by fetches; from fetch to citation; read, cited or both |
   | Costs | spend by vendor; spend per day; what became of the calls; configured price against the price paid |
   | Atlas | which platforms cite you; who each platform's citations go to; which sites each platform cites; pages to create by the prompts they would serve |
   | Trends | share of prompts cited; best position when cited; for one prompt, its rate with the stored range; a marker where a platform's model changed |

8. **The executive PDF draws six charts, from the fact sheet alone**
   (`src/modules/reporting/pdf_charts.py`, ReportLab shapes, no new
   dependency): cited and named rate per platform with ranges; which platforms
   cite you (a Venn for two or three platforms, combination rows for more);
   who the answers cite; sentiment per platform; where each prompt stands;
   cited rate window by window. `FactSheet` gains `citation_overlap`,
   `pair_states` and `trend`; `report_inputs` reads up to eleven earlier
   consolidations for the trend. None of the new fields reaches the narrative
   model or its list of allowed numbers. Two charts differ from what was
   first proposed, both because a donut would have lied:
   - Citation share is drawn as ranked bars. The stored share is the share of
     answers citing each domain, so the shares overlap and are not parts of
     one whole.
   - "Where each prompt stands" is a donut of four pair states, not of the
     workbook's four gap buckets. The buckets need per-answer rival mentions
     that consolidated positions do not hold, and the same label over
     different numbers in two client files would be worse than two labels.

9. **Two things the charts needed from the server.**
   - `GET /api/costs` gains `daily`: calls, failures and actual spend per UTC
     day, split by vendor (`DayCost`). Additive.
   - `GET /reports/prompt-atlas-data.json?lob=…` now takes the brand's and the
     rivals' domains from the projects on that line of business only. It took
     them from every project, so another client's site was labelled as the
     brand's own.

10. **The Atlas lists the platforms its dataset holds** (`AtlasIndex.engines`),
    in product order. A fixed list of four hid every AI Mode and Copilot
    answer.

11. **The workbooks open on a Dashboard sheet, drawn with Excel's own
    charts** (`src/core/xlsx_charts.py`, openpyxl, no new dependency). The
    charts read cells on the sheet beside them, so a reader can click a bar,
    see its number and change the chart in Excel.
    - **Data workbook** (ADR 0029): a first sheet "Dashboard", written
      whenever the Summary is: prompts where you are cited and named, per
      platform; the four gap buckets as a doughnut; you against each rival,
      named and cited; the fifteen most cited domains. It adds nothing to the
      figures: every number on it is one the Summary or Gap analysis sheet
      already prints.
    - **Research workbook**: a first sheet "Dashboard" with the buckets as a
      doughnut, the twelve brands named most, and a brand by topic grid shaded
      with a colour scale.
    - **Robots audit export** (`scripts/export_robots_audit.py`): a last sheet
      "Summary" counting outlets by what their robots.txt tells each AI bot
      and by overall posture.

    Three things differ from the proposal. The per-platform chart counts
    prompts reached, not an answer rate, because the workbook holds prompt
    counts and no range to draw beside a rate. The robots "posture" doughnut
    became ranked bars: the postures do add up to every outlet, but there are
    more than six and the smallest are a handful of outlets, slivers no ring
    can show. The colour scale sits on its own grid on the
    Dashboard, not on the data sheets, whose layouts ADR 0029 fixes.

12. **One table of platform order and colour for everything Python draws**
    (`src/core/platform_style.py`). The fact sheet, the PDF's charts and the
    workbooks' charts read it; `tests/core/test_xlsx_charts.py` holds it to
    the app's own `ENGINE_ORDER` and `ENGINE_COLOR`, and
    `tests/core/test_platform_style.py` holds it to the platforms the tracker
    has. A platform is the same colour, in the same place, on screen, on paper
    and in a spreadsheet.

13. **The data workbook names the brand by its own name.** Its labels ("…
    cited", "… mentioned") took the longest brand term, which for a client
    with product aliases is a product name, and which term won could change
    between two builds. The brand's name now leads the list, and
    `ClientProfile.brand_terms()` returns terms of one length in one order.

## Consequences

- About 3,500 lines of chart code are ours to keep. In return the charts are
  tested like any other component, follow the app's theme without a second
  palette, and add nothing to the bundle's dependencies.
- Two chart systems live on the Atlas until the three G2 charts are redrawn
  with the kit. Until then `@ant-design/plots` stays a dependency.
- The first screen of most pages is now a dashboard, with the tables below
  it. A page with nothing measured shows sentences, not empty axes.
- The old daily strip on Crawler logs is replaced by the "Fetches per day"
  chart; its test selectors moved from `data-covered` to `data-missing`.
- Choosing a bar in "Open actions with the largest impact" opens that card:
  the Actions groups reopen when a link points into them.
- Platform rows in the PDF's fact sheet, and so its platform and sentiment
  tables, follow the fixed platform order instead of the project's order.
  "What changed" appears when there is a trend even with no change to list.
- A chart is only as right as the payload under it. Building the charts
  surfaced faults that were already there. Four were fixed here (the Atlas
  labelling another client's site as the brand's, decision 9; the Atlas
  hiding two platforms, decision 10; the workbook's brand label, decision 13;
  the Crawler logs link into Actions, which opened nothing) and the rest are listed in `docs/KNOWN_GAPS.md` under cycle 0033.

## Alternatives rejected

- **`@ant-design/plots` everywhere.** Already installed, and it draws most
  standard forms. Rejected for the three reasons in the context: untestable in
  jsdom, no Venn, combination rows or range bars without custom shapes, and a
  second colour system to keep in step with the theme.
- **Another chart library (Recharts, visx, ECharts).** A new dependency for
  forms that are a few dozen lines of SVG each, and the same custom work for
  the forms that matter most here.
- **A separate "Dashboards" area.** One more place to look, away from the
  table each chart summarises. The chart belongs above its own numbers.
- **Matplotlib or Plotly images in the PDF.** A heavy dependency in the one
  image the product ships, for six drawings ReportLab's own shapes cover.

## Follow-ups

- Redraw the three G2 charts with the kit and drop `@ant-design/plots`.
- A timeline of alerts by severity on Reports & alerts, once alerts are stored.
- The faults the charts surfaced and this cycle did not fix (see
  `docs/KNOWN_GAPS.md`, cycle 0033).
