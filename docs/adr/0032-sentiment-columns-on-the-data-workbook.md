# ADR 0032 — Sentiment columns on the data workbook

**Date**: 2026-12-17
**Status**: Accepted (cycle 0029; the operator asked, for a New York copier-leasing
client, to "extract the sentiment of the mention also how our client is cited or
mentioned sentiment and sentiment snippet", as the Hong Kong report "with some
additional sentiments fields")
**Builds on**: ADR 0021 (the mention judge and its rubric), ADR 0029 (data
workbooks and the pooled-rate rule), ADR 0031 (Summary and Gap sheets),
ADR 0020 (Wilson bands), ADR 0016 (`prompt_id` is minted once)

## Context

The judge has written per-sentence polarity, attributes and confidence into
`mention_judgements` since September — 4,777 rows across six entities on the
procurement project alone. None of it reached the sheet an analyst works in.
The workbook carried mention *snippets* (the sentence a brand appeared in) but
no verdict on how the brand was framed inside them, and `facts.py` deliberately
discarded competitor sentiment on the grounds that "competitors are not a
client-report topic".

That was right for the executive PDF, which is written for the client about the
client. It is wrong for the data workbook, whose entire purpose is the
comparison. A copier dealer in Manhattan competing with eight named rivals
needs to know not only that a rival was mentioned, but whether the answer spoke
well of it — and on which attribute.

So the data existed, the capture cost nothing more, and the gap was purely one
of export.

## Decision

### A. Sentences pool; they are never averaged

A pair's sentiment rate is the count of judged sentences across every answer in
scope over the total of those sentences — `2 positive, 1 negative of 3
sentence(s)`. Two answers carrying three sentences is one denominator of three,
not the mean of two per-answer splits.

This is the same rule ADR 0029 set for citation rates and ADR 0025 set for
stability, and for the same reason: a mean of ratios lets an answer that
produced one sentence weigh as much as one that produced six. A sheet whose
citation rate pools and whose sentiment rate averages would be two different
statistics under one heading.

### B. A tie is reported as a tie

Equal counts read `mixed`. There is no order of preference that breaks the tie,
because picking a winner from two equal counts invents a finding the sentences
do not support. An analyst who sees `mixed` reads the snippet column; one who
sees `positive` quotes it.

### C. `not_about_brand` is counted apart, never as neutral

The judge's fourth verdict means the term matched text that is not about the
brand at all. These are pulled out of the polarity counts and reported beside
them — `positive - 1 positive of 1 sentence(s); 1 not about the brand`.

Folding them into "neutral" would be the worse of the two available errors. A
neutral mention is a real mention that said nothing either way; a
`not_about_brand` match is the detection failing, and it is the only signal the
sheet carries that a brand term is unsafe. The New York project is precisely
where this bites: four of the eight rivals are the acronyms **CARR**, **TGI**,
**LDI** and **S3**, and "Sun Life" already collides with the life cycle of a
star. A term that mostly lands in this bucket is a configuration fault the
analyst has to see before quoting any rate built on it.

### D. Competitor columns are per rival, not pooled

Three columns per named competitor — sentiment, attributes, snippet — rather
than one pooled competitor block.

"A competitor was spoken about warmly" is not an actionable finding; which one
decides whether anything is done about it. The cost is width: eight rivals add
twenty-four columns. That is accepted because the workbook is already a
filtering surface, not a reading surface, and a project that names no
competitors gets the client block alone.

### E. "Cited" and "mentioned" are reported apart

A new column says which of the two happened: cited and mentioned, cited only,
mentioned only, or neither.

The distinction is kept because the two are fixed by different work. Named but
never cited is an authority problem — the model knows the brand and does not
trust the page. Cited but never named means the answer used the client's page
without crediting the brand, which is a content and markup problem. Collapsing
them into one "visible" flag loses the only part that says what to do next.

### F. The snippet is always carried verbatim

Each judged sentence appears prefixed with its polarity. A sentiment score that
cannot be checked against the sentence behind it is not evidence, and this
workbook is the artefact a client challenges. Repeats collapse: the same
sentence judged on two platforms is one quote.

Sentences marked `not_about_brand` sort to the end of the cell rather than
appearing in capture order. They are kept — the analyst has to be able to see
what was discarded — but they are not the evidence. The first Flynn's capture
showed why: the detector matched "Flynns" inside a `flynns.com` URL and a Google
Maps directions link, so the cell opened with a URL fragment and the one real
sentence sat below it, which reads as "nothing here".

## Consequences

The columns are computed at export time from stored judgements, so no new
capture, no vendor call and no new storage. A project that never ran the judge
gets blank cells rather than a sheet of neutrals — blank is the honest reading
of "nothing was judged".

Judgements are joined to answers on the capture timestamp truncated to seconds,
because the judge copies it from the answer it read but the two are written by
different processes and agree only to that precision. A judgement that cannot
be placed in a run still counts toward the pooled rate; it just carries no
first/second-run snippet.

`facts.py` keeps discarding competitor sentiment for the PDF. The two surfaces
now differ on purpose, and the Method sheet says so.

What this does **not** do is fix the mention basis: competitor mentions are
still counted with the competitor list as configured when the run happened, so
a rival added later reads as absent from history. That is the open decision
carried from the topics discussion and is not changed here.
