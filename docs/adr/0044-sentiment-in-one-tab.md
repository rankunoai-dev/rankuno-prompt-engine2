# ADR 0044 — Sentiment has one tab, two rates and no score

**Date**: 2027-01-02
**Status**: Accepted (cycle 0041; the operator asked for the sentiment analysis
of a client workbook as its own tab, with the sentiment already on other pages
moved into it, and for a look at what other products offer)
**Builds on**: ADR 0020 (pooled counts and 95% ranges), ADR 0021 (the judge and
its rubric), ADR 0032 (rival sentiment stays out of a client's report), ADR 0034
(no composite score), ADR 0037 (scoring stored answers), ADR 0039 (one record
per answer), ADR 0040 (over time), ADR 0041 (themes)

ADR 0043 is taken by a branch that is not merged yet.

## Context

Sentiment was on three pages. Overview showed it per platform for the last
window of crawls. Visibility showed it per brand for every prompt of the line of
business. Brand performance showed it per brand for the project's own prompts.
The three scopes differ, so the same brand had three different figures, and no
page listed the sentences.

Other products print one number: 0 to 100, or positive minus negative. Their
formulas differ and several are not published, so two tools disagree about the
same answers and nobody can check either.

## Decision

1. **One tab, one scope.** The Sentiment tab reads the same answers, with the
   same filters, as Brand performance. The strip and the chart on Overview, the
   chart on Visibility, and the chart, column, trend and themes on Brand
   performance are gone from those pages.
2. **Two rates, no score.** Positive and negative sentences are each shown over
   every scored sentence, with the count and the 95% range.
3. **Not scored is not zero.** A brand that is named and has no scored sentence
   is listed by name and never drawn.
4. **Every figure leads to its sentences.** The tab lists every scored sentence,
   the client's criticism first, with its platform, its question and the page
   the platform linked to it.
5. **Cited beside is not caused by.** A site is counted for the scored answers
   that cite it, and how many of those hold a negative sentence. Sentences the
   platform itself linked to the site are a separate count, and the page says
   how many sentences have such a link.
6. **Reading is free.** `GET /api/projects/{id}/brand-performance/sentiment`
   calls no vendor. Scoring stays where it was: after a crawl, or an owner's
   paid pass.
7. **Stored fields stay.** The API fields that carried sentiment on the three
   pages are still sent, because reports, workbooks, alerts and priorities read
   them.

## Alternatives rejected

- **A 0 to 100 score, or positive minus negative.** It hides that most sentences
  are neutral, and invites comparison with tools that count differently.
- **Blaming every cited site for a negative answer.** A site cited in most
  answers is in most negative ones by weight of numbers alone.
- **A link from the old places to the tab.** The tab is beside them already.

## Consequences

- Overview's per-platform sentiment covered the last three crawls. The tab opens
  on the newest month instead, and a period can be chosen.
- Visibility counts prompts other projects of the line of business track. The tab
  does not, so its figures can be lower than the ones that page used to print.
- Checking claims against a client's own facts, and alerts when sentiment falls,
  are not built. The first needs the client's facts and paid model calls.
