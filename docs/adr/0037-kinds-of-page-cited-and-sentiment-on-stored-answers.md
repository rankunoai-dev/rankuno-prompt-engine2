# ADR 0037 — Kinds of page cited, and sentiment on answers already stored

**Date**: 2026-12-29
**Status**: Accepted (cycle 0034; the operator asked "i want to group the
citation into like listicle, aggregators, service pages or into blogs pages
kind of, also read the mentions and categorise the sentiments … categorize the
citations into categories and the competitors citation also and the percentage
of citation for the categories", and, after the investigation, said "yes build
it with those categories after the commits")
**Builds on**: ADR 0021 (the sentiment judge), ADR 0025 (rates are pooled
counts), ADR 0029 (byte-identical answers count once), ADR 0033 (brands an
analyst accepted), ADR 0034 (the visibility overview), ADR 0036 (the chart kit)

## Context

A cited source was filed by who owns it: the client, a rival, a forum, a
publisher. "Publisher" held 85 to 95 percent of every project's citations, so
the split said almost nothing. The question a content team brings is a
different one: are the engines citing product pages, comparison articles,
PDFs, papers or business listings, and is the mix different for the client
than for its rivals.

Four facts shaped the decision:

- **Every stored citation already has an address, and about 99 percent have a
  title.** Most pages can be filed from those two alone, at no cost.
- **Some cannot.** A page at `/widget-thoughts` titled "Thoughts" is not
  identifiable from its address and title, and a wrong label is worse than
  none.
- **A rival an analyst accepted has a name and no domain on file** (ADR 0033),
  so its own site counted as a third party.
- **Sentiment was scored only during a crawl, and only for the brands
  configured at that moment.** Answers stored before the judge was switched
  on, and every rival accepted afterwards, had no verdict and no way to get
  one without paying for a new crawl.

## Decision

### 1. A page has a kind, read from its address and title by fixed rules

`enrichment/page_types.py` `classify_page(url, title)` is a pure function: no
model, no network. It runs every time a report is built, so improving a rule
re-files every stored citation with no migration. The kinds:

listicle / comparison, review site / directory, product / service page,
blog / article, academic / government, forum / social, video, document (PDF),
news / press, support / documentation, reference / encyclopedia, map /
business listing, shopping listing, homepage, other.

The order of the rules is the design: Google's own surfaces first, then who
publishes the site when that settles it, then the file format, then the front
page, then what the address and title say. A site's identity outranks a
page's wording: "The 10 best LC-MS systems" is a review-site page on a review
site and a listicle on a magazine. Hosts match on a label boundary.

Two kinds were added to the list the operator approved, because real citations
needed them: **support / documentation** and **reference / encyclopedia**.

### 2. What the rules cannot place is "not classified", never "other"

`classify_page` returns `None` when the address and title do not settle it.
The page is reported as **not classified**, with its count, in its own row at
the bottom. "Other" is a kind the rules chose; "not classified" is the absence
of a decision. The overview adds a note when a tenth or more of the citations
are unfiled.

### 3. A paid reader may file the remainder, once per page

`enrichment/page_reader.py` asks the judge model about the pages the rules
left. It sends the address and the title only; it does not fetch the page. The
answer is stored in `page_readings`, keyed by page, with the model and rubric
version. A page with a settled reading under today's rubric is not asked
again, and a failed call never replaces a settled reading. "Unknown" is an
allowed answer and is stored as such. There is one reading per page. After a
rubric change a page goes back on the reader's work list, and its older
reading keeps filing it until a newer one replaces it.

The rules still decide first on every build. A stored reading fills in only
where they have no answer, so a rule added later overrides the model.

`scripts/enrich.py pages --project <id>` is a dry run: it prints the pages,
the calls and the worst-case cost. `--approve-spend` runs it. Guards, each
checked before a call: a dollar cap (`PAGE_READER_BUDGET_USD`, default 0.25)
compared with the spend so far plus the next call's worst case, a page cap
(`PAGE_READER_MAX_PAGES_PER_RUN`), and a stop after three failed calls in a
row. Rows are stored as each call returns.

The verb defaults to the period `all`, not `latest`: a reading is kept for
good, so there is no reason to file one month's pages and leave the rest.

### 4. Shares are per owner, and a page counts once per answer

`VisibilityOverview.citation_mix` has one entry for all citations, one for the
client's pages, one per rival and one for third parties. Each entry lists its
kinds with citations, distinct pages and the share of that owner's citations;
an entry's shares add up to 1. A page linked twice in one answer is one
citation. Byte-identical answers are folded first (ADR 0029).

### 5. A rival's site is recognised by its name when no domain is on file

A configured competitor domain decides first. Failing that, the site's first
label is compared with each rival's name run together (`thermofisher` for
"Thermo Fisher Scientific"), for names of five characters or more. The
client's own sites are never handed to a rival this way.

This changes figures that existed before: a page that was a third party's is
now a rival's, so some pairs move from open field to opportunity.

### 6. A Google redirect link is unwrapped when it is captured

`serp_api._snippet_links` stored AI Overview inline links as
`google.com/url?...&url=<page>`. They are now unwrapped at capture. Links
stored earlier are unwrapped when they are read.

### 7. The workbook gets a "Citation types" sheet

`reporting/citation_sheet.py` writes owner by kind as percentages, then every
owner, kind, count and example as rows with a filter. `build_workbook` takes
`extra_sheets`, written before the Method sheet, so the workbook module does
not import the visibility rollup.

### 8. Sentiment can be scored on answers already stored

`prompt_tracking/sentiment_backfill.py` runs the crawl's judge (ADR 0021: same
rubric, same table, same per-answer limits) over stored answers.
`research/mentions.py` finds the sentences first, from the stored text, for
the client and every rival including accepted ones; nothing is written back to
the answer. A sentence already scored for the same brand is copied, not asked
again, so a second pass asks nothing.

`scripts/research.py sentiment --project <id>` is a dry run that prints
sentences per brand, calls and the worst case. `--approve-spend` runs it under
`SENTIMENT_BACKFILL_BUDGET_USD` (default 0.25) with the same guards as the
page reader.

A verdict on file is never replaced, by a failure or by another verdict. The
key of `mention_judgements` is the sentence of one answer and has no rubric in
it, so a second verdict would erase the first with its model, rubric version
and date. A sentence already scored for an answer is left alone even after the
rubric changes. Scoring stored sentences again under a newer rubric needs the
rubric in the key and is not built.

### 9. The Visibility page shows the split for every brand

`VisibilityOverview.sentiment` has one row per brand: negative, neutral and
positive sentences, sentences that were not about the brand, and the answers
they came from. The client is first, then rivals by sentences. Only sentences
from the answers in scope count. Two spellings of one brand share a row and a
sentence both matched counts once. Sentences are pooled per brand, never
averaged per answer. Each row carries its three shares (`negative_share`,
`neutral_share`, `positive_share`): the count over the sentences about the
brand, worked out by the server and empty when there are none. The page prints
them and does not divide. `enrichment.answers_scored` over `answers_naming` says
how far the scoring has reached, and a note appears when it is partial.

## Consequences

- The page-kind split costs nothing for the pages the rules place, and the
  share they do not place is stated.
- Rival and opportunity counts rise where an accepted brand's own site is
  cited. On the first project measured, opportunity pairs went from 30 to 33.
- A project that lists product names as competitor names gets a sentiment row
  and a citation column per product, not per company.
- The reader's labels rest on an address and a title. They are a model's
  reading, stored with its confidence, and the page says how many pages it
  filed.
- A sentiment share over a handful of sentences moves on one sentence. The
  card prints each brand's sentence count and says so below ten.

## Alternatives rejected

- **Fetch each cited page and classify its content.** More accurate, but it
  adds a crawler, robots handling and a fetch per page for a label the address
  and title give for four pages in five.
- **Ask the model about every page.** Pays for what a rule answers, and the
  answer would change with the model.
- **Fold the unfiled pages into "other".** Hides how much of the split is
  unknown.
- **Match rival sites by a loose substring.** `x.com` would claim `sciex.com`.
- **Score sentiment inside the overview request.** A page load must not spend.

## Follow-ups

- The hand-run `scripts/export_excel.py` has no "Citation types" sheet.
- The workbook's sentiment columns still cover configured competitors only.
- A product name configured as a competitor is counted as a brand.
- The reader's accuracy is unmeasured. Its first live run filed 239 of 240
  pages and was spot-checked by eye only.
