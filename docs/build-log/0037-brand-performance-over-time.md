# Cycle 0037 — Brand performance over time

**Date**: 2026-12-29
**Operator request**: "check if the UI run finished and push the branch and then
start this", with the build order of the brand performance investigation. Its
fourth step is periods and trends.

Decision record: ADR 0040.

## Research findings

- Everything a trend needs is stored: each answer has its run, and each run has
  the time it started. No new data and no vendor call.
- Runs have no cadence. On the stored projects a week either holds one run or
  none, and two projects hold a single week.
- The questions and platforms of a project change between runs, so two points
  are often not like for like.

## What was built

- `src/modules/brand/periods.py`: weeks and months, the period of a run, and the
  page's period as `latest`, `all`, a month, a week or two days.
- `src/modules/brand/trend.py`: one point per period for every tracked brand,
  each point counted by the page's own brand table.
- `GET /api/projects/{id}/brand-performance/trend` with `grain`, `from`, `to`,
  `engine`, `topic`, `names`, `matched` and `points`. The page's route takes a
  week as `period`, and `from` and `to`.
- UI: an "Over time" section on the Brand performance tab with five line charts,
  a weekly or monthly switch, "Same questions only", a choice of rivals, a table
  view and a download on each card and one for every brand
  (`brands/BrandTrendCharts.tsx`, `lib/brandTrend.ts`). The period list now
  holds months, weeks, all runs and "between two days".

## Found by using real data

- The first version read every run once and cut the result into periods. Later
  periods came out too low, because an answer repeated word for word is kept
  once per read. Each period is now read on its own.
- A note counted the empty weeks before the first point among "older periods
  not shown". It now counts only older periods that hold a run.
- Notes said "1 week(s)". They now say "1 week" and "2 weeks".
- On a demo project a rival with one or two scored sentences a week drew a flat
  line at 100% and another at 0%. The favourable chart now names the brands
  whose points rest on fewer than ten sentences.

## Found by the push reviewers on cycle 0036

- A source link used `rel="noreferrer"` without `noopener`. Fixed.
- The counts on the question filter were taken from the rows on screen, which
  the server cuts at a row limit. The server now sends the counts.

## Checked against the page

On a copy of the live database, for every project: the newest point equals the
Brand performance page for that period, brand by brand, by week and by month.
No vendor was called.

## Not done

See `docs/KNOWN_GAPS.md`, cycle 0037.
