# Cycle 0036 — Brand performance: brands, questions and sources side by side

**Date**: 2026-12-29
**Operator request**: "go through the whole brand Brand Performance … compare
what everything is there … accumulate all the new things we need ton
incorporate", then "yes build the brand comparison and the questions and
sources tables".

Decision record: ADR 0039.

## Research findings

- A vendor's 42-page brand report was read page by page and set against what the
  app already stores. Most of it needs no new data: answers, rulings, scored
  sentences and citations are on file.
- Its headline figure weights a mention by its place in the answer. That is a
  composite score (ADR 0034 rules it out), so share and naming order are shown
  as two columns.
- Its trend pages need runs on a fixed cadence, and its advice pages need a
  person to approve what is said. Neither was built.

## What was built

- `src/modules/brand/`: `answers` (one record per stored answer), `rollup`
  (brand table, questions, topics, sources), `schemas`.
- `GET /api/projects/{id}/brand-performance`, read-only, with period, platform,
  topic and question-kind filters.
- `reporting.visibility._scored_sentences`: the sentiment rows as a generator,
  so both tabs read the same sentences. `_sentiment_rows` counts through it and
  returns what it did before.
- UI: a "Brand performance" tab with four charts, three tables and a download
  on each (`pages/project/BrandPerformancePage.tsx`, `brands/BrandCharts.tsx`,
  `lib/brandView.ts`, `lib/exports/brands.ts`).

## Found by using real data

- On a local business, Google's own map and search links were the top rows of
  the sources table. They are now listed apart and are in no share.
- One project held answers kept only as a cut excerpt. A rival accepted later
  could never be found in them and sat at zero beside a client counted from its
  stored verdict. Those answers are left out and counted.
- One rival was found by the reader in four times as many answers as its listed
  spellings match. The page now says a brand like that is probably undercounted.
- A note counted brand-and-answer pairs and called them answers.
- With one answer in scope the page said "1 answers".

## Checked against the Visibility tab

On a copy of the live database, for every project whose answers are kept in
full: the client's named, total and cited counts equal the Visibility tab's;
shares add to one; a brand's per-platform counts add to its total; sentiment
counts are equal brand by brand. No vendor was called.

## Not done

See `docs/KNOWN_GAPS.md`, cycle 0036.
