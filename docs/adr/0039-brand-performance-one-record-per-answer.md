# ADR 0039 — Brand performance: one record per answer, every tracked brand

**Date**: 2026-12-29
**Status**: Accepted (cycle 0036; the operator compared a vendor's brand
performance report with the app and asked to "build the brand comparison and
the questions and sources tables")
**Builds on**: ADR 0020 (rates are pooled counts with a range), ADR 0033 (a
found brand is a candidate until an analyst rules), ADR 0034 (the Visibility
overview; no composite score), ADR 0036 (the chart kit), ADR 0037 (sentiment on
stored answers), ADR 0038 (downloads)

## Context

The Visibility tab answers one question: how visible is the client. A rival
gets a column there, not a row. A vendor's brand report puts every brand side
by side: who is named most, who is named first, how each is described, which
questions each wins and which sites the answers lean on.

Everything that comparison needs is already stored: the answers, the analyst's
rulings on brands, the scored sentences and the citations. No page read them
brand by brand.

## Decision

1. **One record per answer.** `BrandAnswer` holds which tracked brands an answer
   names, the place each is first named, which it links, and the scored
   sentences about each. Every table and chart on the page counts these records.
2. **The Visibility tab's reader decides who is named.** `read_answers` calls
   `visibility._read_answer`. The client's figure cannot differ between the two
   tabs for the same answers.
3. **The scope is the project's own tracked prompts.** Two projects can share a
   line of business. A question the project does not track is left out and
   counted.
4. **Share of mentions is a plain share.** An answer names a brand once however
   often it repeats it. A brand's share is its answers over the same count
   summed for all tracked brands, so shares add to 100%. Nothing is weighted
   (ADR 0034).
5. **Naming order is its own column.** The mean place among tracked brands, and
   how often first, each with the number of answers behind it.
6. **A tracked brand nobody named stays in the table at zero.** A brand whose
   sentences nobody has read says "not scored", never zero.
7. **Unreviewed names enter no share.** They are counted in a note until an
   analyst accepts them (ADR 0033).
8. **An answer kept only as a cut excerpt is left out and counted.** A rival
   accepted since cannot be looked for in text that was not kept.
9. **A platform's own links are not sources.** Map searches, result pages and
   source viewers are listed apart and enter no share of citations.
10. **Nothing is stored and no vendor is called.**
    `GET /api/projects/{id}/brand-performance` only reads, outside the owner
    guard, like the Visibility route.

## Alternatives rejected

- **A second reader for this page.** Two readers of the same answers drift, and
  the two tabs would then disagree about the client.
- **A weighted "share of voice".** A figure nobody can check by counting.
- **A stored rollup.** The read takes about a second on the largest project. A
  stored copy would need rebuilding after every run and every brand ruling.
- **The whole line of business, as on Visibility.** A project would list
  questions it does not track.

## Consequences

- The client's figure equals the Visibility tab's when the project tracks every
  prompt of its line of business and every answer was kept in full. Otherwise
  the page says how many questions and answers it left out.
- A rival has sentiment only where an owner ran the paid pass (ADR 0037). The
  page counts how many namings have been scored.
- `brand` imports private helpers of `reporting.visibility`, as that module
  imports the workbook's. A change to the reader changes both tabs together,
  which is the point.
- Movement over time, themes in what answers say, and advice are not built.
