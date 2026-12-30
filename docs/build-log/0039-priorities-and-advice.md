# Cycle 0039 — Priorities and advice

**Date**: 2026-12-30
**Operator request**: "check if the UI run finished and push the branch and then
start this", with the build order of the brand performance investigation. Its
sixth step is "Priorities & advice", a paid model step built with a dry run.

Decision record: ADR 0042.

## Research findings

- Every figure a priority needs is already in the tables the Brand performance
  tab reads: brands, platforms, naming order, own-site links, questions,
  cited sites, sentiment, themes and topics. No new read of the database was
  needed.
- The report model answers through the same judge client as the other passes,
  with a model override. Its structured replies accept types, properties,
  `required`, `additionalProperties: false` and `enum`; length limits are not
  accepted, so they are checked in code.
- Reading the page's scope takes most of the time of a read. Counting the
  tables and the themes from it takes a few hundredths of a second, so the
  read and the count were split: the advice read reads the scope once and
  counts both from it.

## What was built

- `src/modules/brand/priorities.py`: twelve finders over the page's tables
  (thirteen kinds of gap), each returning a gap with the facts behind it; the
  ranking inside a section;
  the scope fact and the scope fingerprint; and the read that sets stored
  cards beside today's facts.
- `src/modules/brand/advice.py`: the paid pass. One call a priority to the
  report model, the checks on what comes back, and the caps.
- `src/modules/brand/advice_store.py`: tables `brand_advice` and
  `brand_advice_facts`, and rulings. A card that exists is never written over.
- `rollup.performance_of` and `themes.themes_of`: the counting halves of the
  two page reads, so one scope read can feed both.
- `GET /api/projects/{id}/brand-performance/advice` and the owner-only
  `PUT /api/projects/{id}/brand-performance/advice/{advice_id}`.
- `scripts/research.py advice` (a dry run until `--approve-spend`) and
  `scripts/research.py decide-advice` (approve, dismiss, back to not reviewed).
- UI: a "Priorities and advice" section on the Brand performance tab
  (`brands/BrandAdvice.tsx`, `lib/brandAdvice.ts`): each section's gaps with
  their size and their evidence, the card written about each, its review, what
  has moved since it was written, and the facts it was written from. One
  download holds the priorities and the cards.
- Settings `ADVICE_MAX_CARDS_PER_RUN`, `ADVICE_CARDS_PER_SECTION`,
  `ADVICE_BUDGET_USD` and `COST_ADVICE_CALL_USD`.

## Tests that feed the model's side bad input

A card with a figure no cited fact holds. A card that states one platform's
figure without naming the platform, in three wordings. A question whose text
holds an instruction and a web address, followed by the model, and the same
question quoted back word for word. A card with markup, with a quantity in
words, with a fact number it was not shown, with no fact of its finding, with
steps that are not a list, a refusal, and a reply cut at the token limit. Each
is refused with its reason, paid for, and not stored.

On the page, a stored card whose title, body and steps hold tags and a script
is printed as text.

## Found by using real data

No model was called for this. The command's dry run was read on a copy of the
database, with themes filed by hand as in cycle 0038. The pass was then run on
that copy with a stand-in for the model that restates the facts it is shown,
so the real checks read cards made of real figures.

- The dry run printed five to eight calls a project, at most five to eight
  cents each time, under the cap of 25 cents.
- One title said a brand "is rarely the first brand named" where the count
  only says it is named after another brand more often than first. The title
  now says what was counted.
- A fact read "6 of them name X and 1 name Y". It now reads "X is named in 6
  of them and Y in 1".
- Three facts read wrong for a count of one ("1 questions"). Each now has its
  singular.
- The first timing of the read was four seconds, taken while a test suite was
  running. Alone it is under a second on the largest stored project.
- Two of the stand-in's cards were refused on one project. A tracked question
  there holds the word "triple" as part of a product's name, and the check
  for quantities in words read it as a sum. A card may now repeat such a word
  when a fact it cites holds it; another form of the word is still refused.
  After that, every card the stand-in wrote passed, on four projects.
- Read in a browser, one project listed "some answers criticise the brand"
  on the strength of one sentence, and a pass would have paid for a card
  about it. A gap of one or two answers or sentences is no longer listed.

## Found while testing

- A test that had been written loosely was made exact, and showed that a card
  about a gap no longer listed was not marked when its facts still existed.
  A card now says when its gap is gone.
- A model that restates its facts word for word is refused when a question's
  text holds a web address, because the card would then hold it too. That is
  the intended result and now has its own test.
- A step list inside a list of gaps made a test read the wrong items. The
  test now reads the card's own steps.

## Not done

No paid pass has been run: no project has advice until an owner starts one.
See `docs/KNOWN_GAPS.md`, cycle 0039.
