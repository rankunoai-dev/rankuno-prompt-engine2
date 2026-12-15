# ADR 0029 — Data workbooks over a chosen set of runs, with pooled rates

**Date**: 2026-12-01
**Status**: Accepted (cycle 0026; the operator asked that the hand-run Manulife
exports become a feature of the app: "if a person want to generate a report
dating a particular date they can download the reports, also if a report they
want to generate for multiple runs they can do so and the number would be
average for all those runs")
**Builds on**: ADR 0024 (executive reports and the artefact store), ADR 0020
(Wilson band on every rate), ADR 0025 (stability from the pooled band), ADR 0019
(per-project owner credentials)

## Context

Three client deliverables — Canada, the US and Hong Kong — were produced by
running `scripts/export_excel.py` by hand with a dozen flags. That worked, and
it was also where every defect of the engagement came from:

* The Canada citation rate was understated because Manulife owns five domains
  and only two were passed on the command line. The project record held all
  five.
* The first Canada export pooled every run the prompts had ever appeared in and
  reported "55 of 73" where the client was told "1 of 2".
* A fully-failed pair vanished from the sheet, so a 300-row deliverable shipped
  with 299 rows.
* Two runs of the same prompts were byte-identical because of a vendor cache,
  and the stability column read 100% when the real figure was 21–53%.

None of those were failures of judgement at the keyboard. They were all the
consequence of the parameters living in a shell history rather than in the
product, which is the argument for making this a feature rather than writing a
better runbook.

The operator's request contains one word that needed deciding rather than
implementing: "average". Across several captures there are two different
numbers that could be called that, and they disagree by enough to matter.

## Decision

### A. Rates pool the answers; percentages are never averaged

A rate is successes over the total successful answers in scope. Eight of twelve
answers is 67%. The alternative — the arithmetic mean of each capture's own
percentage — is rejected, and the rejection is load-bearing rather than
pedantic.

In the test fixture a pair reads 0 of 4 in the first capture and 1 of 1 in each
of the next two. Pooled, that is 2 of 6 = 33%. The mean of the three captures'
rates (0%, 100%, 100%) is 67%. The gap is 34 points, and it comes entirely from
letting a capture that produced one usable answer weigh as much as a capture
that produced four. Since a half-failed crawl is exactly the case that produces
lopsided answer counts, the mean would let an operational failure move a
client's headline number on its own.

This is also the rule ADR 0020 already set for the Wilson band and ADR 0025 set
for stability, both of which pool. Three figures on the same screen computed
three different ways is not a defensible product.

### B. The band travels with every pooled rate

The only reason to pool several captures is to narrow the interval, so the rate
cell reads `8 of 12 (67%)  likely 39%-86%`. A rate from a single answer carries
no band: one observation is not a sample, and printing a 3%–97% interval beside
it dresses that up rather than disclosing it.

### C. Each capture keeps its own column

`Client Citation rate by Run` shows what each capture found. Pooling answers
"what is the number"; this column answers "did the captures agree", which is
the question to settle before quoting the number. A pooled 33% built from 0%,
100% and 100% is a different finding from one built from three captures that
each read 33%.

### D. The layout follows the scope, and nothing is dropped to fit

Up to two answers per prompt × platform the sheet keeps the columns already
sent to clients, down to the `First Run` / `Second Run` headers. Three Hong
Kong and Canada deliverables are already in client hands in that shape and
must not change under them.

Past two answers, two columns cannot hold six. The pair row carries the pooled
figures, `Citations in Both` generalises to `Citations in Every Run`, and the
answers move to an `Answers` sheet, one row each with its capture and capture
time. The alternative — truncating to the first two answers — would mean a
workbook silently reporting on less than it pooled.

### E. One artefact table, not two

The workbook is a row in `report_runs` with `kind = 'workbook'`, not a new
table. Retention, purging, the download route and the list the UI shows are all
the code already audited for the PDF, so a workbook cannot outlive the
retention window an operator set, and the path-building rule that keeps the
download route safe is enforced in one place.

The cost accepted: `ReportRecord` now carries two request objects, one per kind,
with the unused one left at its defaults. A discriminated union would be
cleaner in isolation and would have forced a migration of stored JSON and a
change to every existing reader for no behavioural gain.

### F. Generating is an owner write

Reading the list is open like every other read (ADR 0019); generating is not. A
workbook carries every captured answer verbatim, which is the most sensitive
thing this product stores. It spends no vendor money, so the restriction is
about disclosure, not cost.

### G. The method travels inside the file

Every workbook carries a `Method` sheet stating how a rate is computed, what
the band means, what collapsing identical answers does and what stability
measures. A client opens the file months later with no chat thread and no email
beside it.

This replaced a per-row note saying the row was pooled. That note fired on
every row, which made 300 of 300 rows "flagged" and cost the Note column the
one thing that makes it useful: that a filled cell means "read me". A note on
every row is a second header. What is odd about a particular row belongs in the
Note; how the sheet works belongs on the Method sheet.

### H. The script becomes a wrapper

`scripts/export_excel.py` now calls `src/modules/reporting/workbook.py` and
does nothing else. A sheet an analyst sends a client must not depend on which
of the two doors produced it. Verified against the shipped Hong Kong
deliverable: 416 rows, 224 carrying a note, identical to the file already sent.

## Consequences

- The defects listed above are now structurally unavailable rather than
  remembered. Client domains, competitor names and the line of business come
  from the project record, so an export cannot be run against a subset of the
  brand's domains.
- `openpyxl` ships no type information, so it joins ReportLab under a mypy
  override, contained to the one module that touches it.
- A workbook over 8,000 prompts will be large and slow to draw. It rides the
  report queue, which is bounded at 20, and the worker is a thread of its own,
  so it cannot block a crawl. If that becomes the pacing item the answer is
  streaming the sheet, not a second queue.
- `Citation Stability (%)` is harsher past two captures: it is the share of
  sources that *every* capture agreed on, so a third capture can only lower it.
  That is the honest reading of "the platform returns the same sources each
  time", and it means the figure is not comparable across workbooks of
  different widths. The Method sheet says what it measures; it does not yet say
  that.
