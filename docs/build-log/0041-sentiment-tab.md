# Cycle 0041 — The Sentiment tab

**Date**: 2027-01-02
**Operator request**: make the sentiment analysis of a client workbook a tab of
its own, move the sentiment already in the app into it, and find out what other
products offer around brand sentiment.

Decision record: ADR 0044. Cycle 0040 and ADR 0043 are on a branch that is not
merged yet.

## Research findings

- Sentiment was on three pages with three scopes: Overview (last three crawls),
  Visibility (every prompt of the line of business), Brand performance (the
  project's own prompts). The workbook uses the last, so the tab does too.
- Vendor help pages read: Semrush, Profound, Peec, AirOps, Otterly, Scrunch,
  AthenaHQ. Most give one score; the formulas differ, and some are unpublished.
  What they share is sentiment by platform, topic and rival, over time, the
  phrases behind it, and the pages cited. All of that is countable from stored
  answers. Fact checking against a client's own facts is not.

## What was built

- `brand/sentiment.py` and `GET .../brand-performance/sentiment`.
- `TrendCell.critical`: the negative share beside the positive one, per period.
- The Sentiment page: headline rates, by brand, by platform, brand by platform,
  by topic, over time, themes, phrases, sites cited, every sentence. Each part
  downloads.
- `ScopeBar`: the filters of Brand performance, now shared by both tabs.
- Removed: the strip and chart on Overview, the chart on Visibility, and the
  chart, column and per-question counts on Brand performance, with the helpers
  and exports only they used. Two notes about scoring coverage moved with them.

## Checked against the workbook

On a copy of the database, every count in the workbook's two sentiment tables
equals the tab's: the client's, its five named rivals', and the three platforms'.

## Found by looking at real data

- The client's tile counted every brand's "meant something else" sentences.
- The tab listed brands that had been scored and are not tracked. It keeps to the
  tracked ones, as Brand performance does.
- One negative sentence in 232 printed as "0%". It prints "<1%", in every chart
  of this kind.
- Phrase examples were sometimes a heading that is only a link. Whole sentences
  go first, and links keep their label only.
- One cut for all phrases would drop the praise of a much-criticised brand.

## Not done

- No check of claims against the client's facts, no alert when sentiment falls.
- No paid pass was run. Themes stay empty until an owner runs theirs.
