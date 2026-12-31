# Cycle 0038 — Themes: strengths and areas to improve

**Date**: 2026-12-29
**Operator request**: "check if the UI run finished and push the branch and then
start this", with the build order of the brand performance investigation. Its
fifth step is "Themes: strengths and areas to improve, with counts and quotes",
a paid model step built with a dry run.

Decision record: ADR 0041.

## Research findings

- The sentiment judge already stores up to three short phrases with every
  sentence it scores. Nothing read them until now.
- On the two largest stored projects there are about 700 and about 1,000
  distinct phrases. Three in five are used once. A phrase is at most 40
  characters.
- The judge client's structured replies accept a small part of JSON Schema:
  types, properties, `required`, `additionalProperties: false` and `enum`.
  Number and length limits are not accepted, so they are checked in code.

## What was built

- `src/modules/brand/theme_sorter.py`: the paid pass. One call names at most
  twelve themes from the 200 most used phrases. Further calls file the phrases
  in batches of `THEME_SORT_BATCH_SIZE`, each reply a list of integers. It
  stops at the dollar cap, the phrase cap, or three vendor failures in a row.
- `src/modules/brand/theme_store.py`: tables `brand_themes` and `theme_phrases`,
  rulings, and a merge that moves phrases and keeps the price paid.
- `src/modules/brand/themes.py`: the read side. Counts and quotes come from the
  stored sentences of the page's own scope.
- `GET /api/projects/{id}/brand-performance/themes` and the owner-only
  `PUT /api/projects/{id}/brand-performance/themes/{theme_key}`.
- `scripts/research.py themes` (a dry run until `--approve-spend`) and
  `scripts/research.py decide-theme` (approve, dismiss, rename, merge).
- UI: a "What the answers say" section on the Brand performance tab
  (`brands/BrandThemes.tsx`, `lib/brandThemes.ts`): sentences by theme for the
  brand chosen, a grid of themes against brands, strengths, areas to improve,
  what rivals are praised for where nothing is said of the client, and a review
  table. Each part has a table view and a download.
- Settings `THEME_SORT_MAX_PHRASES_PER_RUN`, `THEME_SORT_BUDGET_USD`,
  `THEME_SORT_BATCH_SIZE` and `COST_THEME_SORT_CALL_USD`.

## Tests that feed the model's side bad input

A reply with a theme named after a tracked brand, a name with markup, a name
over 40 characters, more than twelve names, a refusal, a reply cut at the token
limit, a reply that fails its schema, and a phrase that holds an instruction.
Each is dropped or asked again; none reaches a stored theme name or a count.

## Found by using real data

No model was called for this. On a copy of the database, the stored phrases of
each project were filed under hand-named themes by a word list, and the result
was read through the route.

- The scope of the themes read said 0 cited pages where the page said the true
  number. Cited pages are now counted where the scope is read, so both state
  the same figure.
- The dry run priced each call with a flat allowance of one cent, which
  outweighed the tokens and overstated the worst case by about three quarters.
  The allowance is now half a cent. For the largest project the dry run prints
  19 calls and at most 11 cents.
- Quotes carried the answer's markup: link syntax with long addresses,
  backslash escapes in about three in ten sentences of the real projects, and
  table bars. A quote now shows the same words without the markup.
- The same sentence came up two or three times in a list, once plain and once
  inside a link or with a curly apostrophe. Quotes are now matched on their
  words.
- Headings and bare product names are scored like sentences, and the shortest
  were quoted first. A quote is now a whole sentence, or a clause of six words
  or more, and whole sentences come first.
- With twenty tracked brands the grid of themes against brands could not be
  read. It now has brands as rows, the client and the seven rivals most talked
  about, and says how many are left to the table.
- The review table pushed its buttons off the screen. The phrases now wrap.
- On one stored project 6 in 100 scored rows repeat a sentence of the same
  answer and brand in other markup, so that sentence is counted twice, here,
  in the brand table and on the Visibility tab. The other projects hold none.
  Not changed in this cycle: the count belongs to the reader the tabs share,
  and changing it moves figures already on screen.
- A read of the largest project took about one second.
- The word list left half to three quarters of the phrases in no theme, which
  is why the grouping is a model's job.

## Found while testing the page

- A new variable in the read side took the name of a function argument, and
  the count of sentences in a theme came out wrong. A test of that count
  caught it before the page was looked at.
- Rendering the whole app for every case made one test file take over eight
  minutes. Six of its seven cases now render the section alone.
- A ruling has to say who made it and the page knows no person, so a ruling
  made on the page is recorded as "owner, in the app".

## Not done

No paid pass has been run: no project has themes until an owner starts one.
See `docs/KNOWN_GAPS.md`, cycle 0038.
