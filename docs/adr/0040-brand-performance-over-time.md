# ADR 0040 — Brand performance over time: one point per period, a gap is not a zero

**Date**: 2026-12-29
**Status**: Accepted (cycle 0037; the operator approved the build order of the
brand performance investigation, whose fourth step is "periods and trends")
**Builds on**: ADR 0020 (rates are pooled counts with a range), ADR 0034 (no
composite score), ADR 0036 (one axis per chart; an unmeasured value is never
drawn as zero), ADR 0038 (downloads), ADR 0039 (one record per answer)

## Context

The Brand performance tab compares brands inside one period. A reader also asks
whether a brand is gaining or losing. Three things make that easy to get wrong
with the data as stored:

- Runs have no fixed cadence. Some weeks hold a run, some hold none.
- The questions asked and the platforms sampled change between runs.
- A platform often returns the same answer word for word in two runs, and the
  reader keeps such an answer once per read.

## Decision

1. **A period is an ISO week or a calendar month, in UTC.** A run belongs to the
   period it started in. A week is written `2026-W51` and runs Monday to Sunday.
2. **A period nobody ran in is a gap, never a zero.** The axis runs from the
   first period with an answer in scope to the last. A period between them with
   no answer has no figure, and the line breaks there.
3. **Each period is read on its own, by the page's own code.** A point is the
   brand table of that period's answers, so a point and the page for that period
   are the same count.
4. **A point says what it was counted over.** Runs, answers, questions and
   platforms travel with each point. Where the questions or the platforms differ
   from the last period that holds an answer, the point carries what changed and
   the chart marks it.
5. **"Same questions only" compares like with like.** It keeps the questions
   asked in every period shown and says how many it left out.
6. **Nothing is stored.** A rival accepted today is counted back through every
   period, because the answers are read again.
7. **The newest 26 periods are shown, 104 at most.** Older periods that hold a
   run are counted in a note.
8. **The page's own period can be a week or a span of days.** `period` accepts a
   week, and `from` and `to` win over `period`.
9. **Five figures, one chart each.** Named in answers, share of mentions,
   average place, favourable sentences, links to its site. Only the client's
   rates carry the 95% range. The client and at most seven rivals are drawn;
   every brand is in the file.
10. **Read-only.** `GET /api/projects/{id}/brand-performance/trend` calls no
    vendor and sits outside the owner guard, like the page's own route.

## Alternatives rejected

- **One read of every run, cut into periods.** The reader keeps a repeated
  answer once per read, so later periods lost answers. On a demo project a
  month came to 380 namings of 501 answers where the page for that month counts
  913 of 1,334.
- **Zero for an empty period, or the last value carried forward.** Both draw a
  measurement nobody took.
- **A stored point per run.** It would need rebuilding after every brand ruling
  and could then disagree with the page.
- **Rolling windows of a fixed number of days.** Points would overlap, and none
  would equal a period the page can show.
- **A change figure beside each point, such as "+3 points".** The difference of
  two sampled rates has its own range, which is not worked out here. The band
  on the chart shows how far a rate can be trusted.

## Consequences

- With one period that holds a run there is no trend, and the page says so
  instead of drawing five single dots.
- The read is one page read per period. Nine weeks of the largest stored
  project took about a second and a half.
- A week that holds two runs pools both. Two periods are comparable only where
  the page says the questions and platforms are the same.
- Sentiment over time exists only for the periods an owner had scored
  (ADR 0037). An unscored period is a gap in that chart, not a zero.
- The counts of questions by standing now come from the server, so a table cut
  at the row limit no longer understates them.
