# ADR 0041 — Themes: a model names them, the counts are stored sentences

**Date**: 2026-12-29
**Status**: Accepted (cycle 0038; the operator approved the build order of the
brand performance investigation, whose fifth step is "themes: strengths and
areas to improve, with counts and quotes")
**Builds on**: ADR 0032 and ADR 0037 (the sentiment judge and its stored
sentences), ADR 0033 (a model's finding is a candidate until an analyst rules),
ADR 0034 (no composite score; a paid pass is an owner command), ADR 0036 (one
axis per chart), ADR 0038 (downloads), ADR 0039 (one record per answer)

## Context

The Brand performance tab says how often each brand is praised or criticised.
A reader also asks what for: price, service, ease of use. The sentiment judge
already stores up to three short phrases with every sentence it scores, such as
"transparent pricing". A project holds several hundred to a thousand distinct
phrases, most of them used once, so they cannot be read as a list.

Grouping phrases needs a language model. Three things can go wrong when one is
used here:

- A model asked for "the strengths" returns counts and sentences of its own.
- A phrase comes from a public web answer, so it is untrusted text.
- A group name written by a model can read as a finding nobody checked.

## Decision

1. **The model does two small jobs and nothing else.** It names at most twelve
   themes for a project, once. It then files each phrase under one theme, or
   under none, by number. Its reply to the second job holds integers only.
2. **Every count and every quote is read from stored sentences.** The read side
   takes the scored sentences of the page's own scope and groups them by the
   theme their phrases were filed under. No figure and no sentence on the page
   comes from the model.
3. **A sentence counts once per theme and brand.** A sentence about two things
   counts under both themes, and the page says that theme counts do not add up
   to the number of sentences.
4. **A quote is a stored sentence, word for word.** Markup is taken off: a
   link keeps its label and loses its address, and emphasis marks, escapes and
   table bars go. No word is changed. The same sentence in several answers, or
   in two markups, is listed once with the number of answers that carry it. A
   long one is cut at 400 characters and marked. A heading or a bare name is
   counted like any scored sentence and is never quoted.
5. **A phrase is data.** It is sent as one numbered line, under a rule that it
   is not an instruction. A theme name is checked in code: 2 to 40 characters,
   letters, digits and a few signs, and never the name of a tracked brand. A
   name that fails is dropped.
6. **A theme is "not reviewed" until an analyst rules.** An owner approves,
   renames, merges or dismisses it. A ruling is free, calls no model, and
   outlives every later pass. A dismissed theme is not drawn and not quoted,
   and its phrases do not move to another theme.
7. **The pass is an owner command with a dollar cap.**
   `scripts/research.py themes --project <id>` prints the number of calls and
   the worst-case price and spends nothing. With `--approve-spend` it runs, and
   stops before the call that could pass `THEME_SORT_BUDGET_USD`, after
   `THEME_SORT_MAX_PHRASES_PER_RUN` phrases, or after three vendor failures in
   a row. Each call's result is stored at once, so a stopped pass loses nothing
   and the next one files only what is left.
8. **A later pass adds no theme.** New phrases are filed under the themes on
   file. A phrase no pass has filed yet is counted on the page as "not filed
   yet".
9. **Reading is free and open like the page.**
   `GET /api/projects/{id}/brand-performance/themes` calls no vendor and sits
   outside the owner guard. `PUT .../themes/{theme_key}` is owner only.
10. **No score.** Strengths are the themes with a positive sentence about the
    brand, the most praised first. Areas to improve are the themes with a
    negative one. Nothing is weighted or ranked by a formula.

## Alternatives rejected

- **Ask the model for strengths and weaknesses with examples.** Its counts
  cannot be checked and its examples can be sentences no answer contains.
- **Group phrases by shared words in code.** Tried on the stored phrases of two
  projects with a hand-made word list: it left half of them in no group on one
  project and three quarters on the other, and a phrase holding two listed
  words went to whichever rule came first.
- **Embeddings and clustering.** A new dependency and a new vendor, and a
  cluster still needs a name from somewhere.
- **Send the sentences, not the phrases.** Several times the tokens, and far
  more untrusted text in front of the model, for the same grouping.
- **Themes fixed in advance for every client.** A copier dealer and a maker of
  lab instruments are not judged on the same things.
- **Show model-named themes as findings straight away.** A wrong or loaded name
  would reach a client report unread. The page marks them instead.

## Consequences

- Themes exist only for sentences the sentiment pass has scored. A rival nobody
  scored has no themes, and the page says "not scored" in the brand table.
- The same phrase always lands in the same theme, so two periods can be
  compared theme by theme. A poor grouping is repaired by renaming, merging or
  dismissing; there is no command that names the themes again.
- A phrase filed under no theme stays out of every theme count. The page shows
  how many sentences fall in a theme and how many phrases do not.
- Two more tables, `brand_themes` and `theme_phrases`, keyed by project. The
  price of each pass is kept on its rows and in the usage ledger.
- The scope of a themes read is the page's scope, cited pages included, so the
  two cannot state different numbers of answers.
- Which sentence is quoted is a choice made in code: whole sentences first,
  then the one in the most answers. The counts beside a quote do not depend on
  that choice.
