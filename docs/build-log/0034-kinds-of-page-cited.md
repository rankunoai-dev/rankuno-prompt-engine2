# Cycle 0034 — Kinds of page cited, and sentiment on answers already stored

**Date**: 2026-12-29
**Operator request**: "i want to group the citation into like listicle,
aggregators , service pages or into blogs pages kind of , also read the
mentions and categorise the sentiments … categorize the citations into
categories and the competitors citation also and the percentage of citation
for the categories", then, after the investigation, "yes build it with those
categories after the commits".

Decision record: ADR 0037.

## Research findings

- **Sources were filed by owner only.** "Publisher" held 85 to 95 percent of
  each project's citations.
- **An address and a title place most pages.** About 99 percent of stored
  citations have a title.
- **Sentiment already existed, for the client, at crawl time.** Nothing scored
  an answer stored earlier or a rival accepted later, and no page listed a
  rival's sentiment.
- **Accepted rivals had no site.** They have a name and no domain, so their
  pages counted as third parties.

## What was built

- `enrichment/page_types.py`: `classify_page(url, title)`, fifteen kinds, pure
  rules. It returns nothing when the address and title do not settle it.
- `enrichment/page_reader.py` and the `page_readings` table: the judge model
  files the pages the rules left, from address and title only, once per page.
  `scripts/enrich.py pages` is a dry run until `--approve-spend`.
- `reporting/visibility.py`: `citation_mix` (all citations, the client's, each
  rival's, third parties'), `page_type` on every cited page, coverage counts,
  a note at a tenth or more unfiled, and rival sites recognised by name.
- `reporting/citation_sheet.py`: a "Citation types" sheet in the data
  workbook, before Method.
- `prompt_tracking/sentiment_backfill.py`, `research/mentions.py`:
  `scripts/research.py sentiment` scores stored answers for the client and
  every rival, accepted ones included. A dry run until `--approve-spend`.
- `VisibilityOverview.sentiment`: negative, neutral and positive sentences per
  brand, with the answers they came from and how far the scoring has reached.
- Visibility page: a "Kinds of page cited" grid (kinds by owner), a "Kind of
  page" column on Cited pages, and "How the answers describe each brand".
- `integrations/serp_api.py`: AI Overview inline links are unwrapped from
  Google's redirect when captured.
- Settings: `PAGE_READER_MAX_PAGES_PER_RUN`, `PAGE_READER_BUDGET_USD`,
  `PAGE_READER_BATCH_SIZE`, `COST_PAGE_READER_CALL_USD`,
  `SENTIMENT_BACKFILL_BUDGET_USD`.

## Decisions made while building

- Two kinds were added to the approved list: support / documentation and
  reference / encyclopedia. Real citations needed both.
- "Not classified" is its own row and is never folded into "Other".
- The reader's verb defaults to every period: a reading is kept for good.
- The rules outrank a stored reading, so a later rule corrects the model.
- An empty cell in the grid is blank, not "0%": a wall of zeros hid the cells
  that say something. `HeatGrid` gained `labelWidth` and `wrapHeads`.
- Sentiment rows count only sentences from answers in scope, joined on the
  capture time to the second, as the workbook joins them.
- The sentiment chart draws the client and eight rivals; the table has all.

## Bugs found while building

- AI Overview inline links were stored as Google redirect addresses, so the
  page behind them was filed under google.com.
- `sciex.com` matched a rule for `x.com` until hosts were matched on a label
  boundary.
- A company's front page is titled like an advertisement and was filed as a
  listicle until the front page was decided before any title is read.
- The first cost estimate for the sentiment pass was wrong. It used a flat
  price per call and left out accepted rivals: 851 sentences, about $0.10.
  The dry run on stored answers gives 1,251 sentences and at most $0.57.
- `npm run gen:types` reads the API description from any server listening on
  port 8787 and overwrites the snapshot with it. A server on older code was
  listening; the snapshot was restored from a fresh dump of the working tree.
  Set `OPENAPI_URL` to an unreachable address to force the snapshot.

- Found by the push gate's data reviewer, after the first commit: once the
  rubric version changes, the sentiment pass would have asked again about
  sentences already scored and replaced their verdicts, model and date. The
  pass now leaves any verdict on file alone. No stored row was affected: the
  rubric has not changed since the pass was written.

- Found by the push gate's frontend reviewer: the sentiment card divided
  negative by sentences in the browser for its "Negative share" column, and
  the bar beside it did the same for its labels. The rule is that a rate is
  worked out once, by the server. `VisibilitySentiment` now carries the three
  shares and the card prints them; `DivergingBars` takes the shares to print
  and still draws from the counts.

## Measured

On a copy of the database, every period, nothing spent:

| | Project A (instruments) | Project B (local services) |
| :-- | --: | --: |
| Citations | 1,810 | 2,153 |
| Distinct pages | 1,107 | 304 |
| Pages filed by rule | 867 | 253 |
| Pages not classified | 240 (401 citations, 22%) | 51 (426 citations) |

- Project A's own pages: product 43%, PDF 18%, blog 13%, video 13%, support 8%.
- Project B: map and business listings are 41% of all citations.
- Recognising rival sites by name moved Project A's opportunity pairs from 30
  to 33 and its open-field pairs from 32 to 29. The headline did not change.
- Page reader dry run, Project A: 240 pages, 6 calls, at most $0.06.
- Sentiment dry run, Project A: 298 answers, 1,251 sentences, 33 calls, at
  most $0.57 against a default cap of $0.25.
- The sentiment pass was rehearsed on a scratch copy with a stand-in judge
  that returns fixed answers and makes no network call: 1,251 sentences stored
  in 33 calls, a second plan asked nothing, and the overview attached them to
  206 of 206 answers naming a tracked brand.

## The two paid passes, run once

The operator approved both for Project A on 2026-12-29 ("yes run both"), the
reader capped at $0.06 and sentiment at $0.40. The database was backed up
first.

| | Asked | Result | Calls | Spent |
| :-- | --: | :-- | --: | --: |
| Page reader | 240 pages | 239 filed, 1 undetermined | 6 | $0.042 |
| Sentiment | 1,251 sentences | 1,251 scored | 33 | $0.358 |

- Pages not classified fell from 240 to 1. All citations are now product 22%,
  academic or government 20%, blog 18%, video 8%, listicle 7%, PDF 7%.
- The client's own pages: product 45%, PDF 18%, blog 13%, video 12%, support
  8%. The largest rival's: product 61%, PDF 22%, listicle 8%.
- Sentiment for the client: 178 positive, 103 neutral, 2 negative over 283
  sentences in 134 answers; 23 more were not about the brand. Four sentences
  in the whole project are negative.
- The sentiment pass cost $0.36, nearer its worst case ($0.57) than expected:
  each call carries the rubric and three sentences of context per item.
- The judge marked 15 of 90 sentences naming one product line as "not about
  the brand", several of them plainly about that product. A product name
  configured as a competitor reads badly as a brand.
- About forty of the reader's 239 labels were read by eye and looked right:
  marketplaces as shopping listings, vendor event pages as other, trade
  articles as blog. That is a spot check, not a measurement.

## Verified

- Backend: the full `pytest` suite passes (1,831 tests, 96% coverage; the new
  modules 99 to 100%) and `mypy src` passes. `ruff check` and
  `ruff format --check` are clean on every file of this cycle.
- UI: type check, `eslint`, prettier and `npm run build` pass, with 226 unit
  tests and the 3 Playwright smoke tests.
- `openapi.json` equals the description built from the code, and the generated
  types match it. The drift check flags only `src/modules/exporting`, which
  belongs to another cycle in progress.
- Both new cards were viewed in a browser on a copy of the database, in light
  and dark, at 1280, 1440 and 1920 pixels.
- No vendor or model call was made while building or testing. The two paid
  passes above are the only spend: $0.40.

## Not done

- **The reader's accuracy is not measured.** Its labels were spot-checked by
  eye, not compared with a hand-labelled set.
- **`scripts\verify.ps1` is red** on files outside this cycle:
  `scripts/export_robots_audit.py`, `scripts/run_target_outlets_audit.py` and
  three files in `learning/`.
- The hand-run `scripts/export_excel.py` has no "Citation types" sheet.
- The workbook's sentiment columns still cover configured competitors only.
- A product name configured as a competitor is counted as a brand.
- The executive PDF does not show kinds of page.
