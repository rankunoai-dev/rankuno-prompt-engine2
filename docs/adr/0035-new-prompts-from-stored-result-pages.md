# ADR 0035 — New prompts from stored result pages, and research volume read from the keyword store

**Date**: 2026-12-28
**Status**: Accepted (cycle 0032; the operator asked to "start if not
implemented" Phase 2 of the prompt research investigation, "where we mine
Google's People Also Ask questions to find new prompts Flynn's should target",
and reported search volume blank on the research workbook)
**Builds on**: ADR 0033 (brand rulings and the research workbook), ADR 0034
(vendor figures kept with the keyword), ADR 0016 (`prompt_id` is minted once),
ADR 0023 (the project locale)

## Context

Every Google page the tracker captures for a prompt is stored whole in
`organic_snapshots`, including two lists nothing reads: the "People also ask"
questions and the related searches. The investigation counted 3,618 such texts
across real projects that are not tracked prompts. They are already paid for.

Measured on the Flynn's project before anything was built:

| Measure | Result |
| :-- | :-- |
| Stored pages | 98, for 49 tracked prompts, over two runs |
| Texts on them | 1,006 (394 questions, 612 related searches) |
| Distinct wordings | 221 (29 questions, 192 searches) |
| Questions already tracked | 0 of 29 |
| The widest-seen question | "How much does a copier lease cost?", on the pages of 38 of 49 tracked prompts |
| Kept by the existing intent gate (`IntentClassifier.decide`) | 15 of 143 new candidates |

The last row decided the design. The gate scores software vocabulary
(`platform`, `pricing`, `integration`): it keeps a copier candidate only when
the text says `cost` or `solutions`, and rejects "Is it better to lease or buy
a copier?". One of its rejection patterns (`companies in <place>`) rejects
"Copier leasing companies in usa", the shape of this client's core prompts.

Two more things were found while building:

- Wordings repeat. "How does a copier lease work?" and "How do copier leases
  work?" are one question on different pages, and related searches are mostly
  one keyword with its words reordered.
- The reader of answers (ADR 0033) sometimes returns a phrase of the market as
  a brand. `Copier Lease`, a pending "brand", matched more than twenty
  candidates when pending names were matched as they stand.

Separately, ADR 0034 moved search volume out of `prompts.search_volume` into
`keyword_volumes`, resolved on read. The research workbook still read the old
column, so it would have stayed blank after a volume lookup, and it summed a
keyword shared by several prompts once per prompt.

## Decision

1. **The candidates are recounted from stored pages on every read; nothing is
   harvested into a table.** `TimeSeriesDB.organic_pages` returns every stored
   page for a set of prompts; `research/harvest.py` reads the two lists off
   them. No vendor and no model is called, so the list costs nothing and cannot
   go stale against the pages it came from.

2. **One candidate per wording.** `variant_key` sets aside case, punctuation,
   word order, plurals, `-ing` forms, a final `e` and a short list of filler
   words. Question words and modals stay, because they change the question.
   Synonyms are not folded: `copier` and `photocopier` remain two candidates.
   Deciding they are one takes knowledge of the trade, which belongs to an
   analyst or, later, a model whose output an analyst confirms.

3. **New is measured against the tracked set, with the same key.** `tracked`:
   a wording is a tracked prompt. `variant`: it differs from one only in the
   ways rule 2 sets aside, and the row names the prompt. `new`: everything
   else.

4. **Evidence is a count, not a score.** A candidate is ordered by the number
   of tracked prompts whose page showed it, then by pages. No weights, so
   nothing to tune and nothing to take on trust. The count says how central a
   question is to what the client already tracks. It is not demand (that is
   search volume) and it is not a gap (that takes asking an engine).

5. **The software intent gate is not applied, and nothing is dropped.** A
   candidate that names a brand says which and what the project thinks of it
   (client, rival, ignored, not ruled on). One that reads like a job hunt, an
   investor query, a course or a forum lookup says so. Both stay listed. The
   stored classifier's `search_intent` and `decision_stage` are shown as
   columns, where a wrong label costs nothing.

6. **A brand nobody has ruled on is matched only on a spelling that holds a
   word the tracked prompts never use.** `Pahoda Copiers` passes on `pahoda`;
   `Copier Lease` holds only the market's own words and is not treated as a
   name. Ruled brands are matched on their terms as an analyst accepted them.

7. **An analyst rules; a ruling adds nothing to the project.** `prompt_decisions`
   holds `track` or `dismissed` per project, stored under the variant key so a
   second wording found later is already ruled on. `track` records intent.
   Adding the prompt stays with the existing import, because a tracked prompt
   is paid for on every later run and `prompt_id` is minted there once.
   `scripts/research.py prompts --out` writes the listed rows in the form that
   import reads. A row whose text a spreadsheet would run as a formula is left
   out of that file and counted, not rewritten into a different prompt.

8. **Research volume is read from the keyword store.** `scripts/research.py`
   resolves each tracked prompt through `enrichment.keywords.resolve` in the
   project's own Semrush database and passes the figure, with its keyword, into
   the view. `matrix.topic_rows` counts a keyword once per topic. A candidate
   shows a volume when its own text has one on file. The `volumes` verb looks
   candidates up through the same capped pass ADR 0034 built, behind
   `--approve-spend`.

9. **The research package still imports nothing from enrichment.** The script
   is where the two meet. `reporting/visibility.py` already imports both, and
   a second direction would make them one package.

## Consequences

- One table, `prompt_decisions`, one read on `TimeSeriesDB`, one sheet ("New
  prompts"), three verbs (`prompts`, `decide-prompt`, `volumes`). No setting.
- On Flynn's: 153 candidates from 221 wordings. 143 new (27 questions), 2
  variants, 8 already tracked. 17 of the new ones name a brand or carry a
  check. 18 were shown on five or more tracked prompts' pages; 82 on one.
- The ordering favours what is near the tracked set. A question nobody is
  tracking anything close to cannot appear at all. That is what a probe of
  fresh pages is for.
- Near-duplicates by synonym stay separate rows ("How much does a copier lease
  cost?", "How much to lease a photocopier?"). An analyst picks one.
- A candidate's text came from a search engine's page. It is compared, counted
  and written to a cell with formula leads neutralised. It is sent to an engine
  only after an analyst has read it and imported it.
- Search volume on the research workbook fills the moment `keyword_volumes`
  holds a figure for the prompt's keyword, whichever script looked it up.
- No HTTP route or screen; `scripts/research.py` remains the only door.

## Follow-ups

- The probe: ask the engines each `track` candidate once before it is added, to
  see whether the client or a rival is named. At modelled prices one candidate
  on ChatGPT, AI Mode and AI Overview is about $0.06 and three SerpApi searches.
- Fresh pages for a seed the project does not track yet (SerpApi, paid).
- Folding synonyms, with a model proposing and an analyst confirming.
- Routes and a screen for both kinds of ruling.
