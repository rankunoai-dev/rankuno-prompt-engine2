# Cycle 0032 — Prompt research, phase 2: new prompts from stored pages

**Date**: 2026-12-28
**Operator request**: "fold the AllNations spellings in and re-export / Search
Volume is still blank in the research sheet because these 49 prompts were
imported without Google search volume data yet. / Phase 2 (Finding brand-new
prompts) hasn't started yet—that's where we mine Google's "People Also Ask"
questions to find new prompts Flynn's should target. also start if not
implemented"

Decision record: ADR 0035.

## Research findings

- **The questions are already stored.** Flynn's has 98 stored Google pages for
  its 49 prompts, carrying 394 "People also ask" entries and 612 related
  searches: 221 distinct wordings, none of the 29 questions tracked.
- **The intent gate does not fit this client.** `IntentClassifier.decide`
  keeps 15 of 143 new candidates and rejects "Is it better to lease or buy a
  copier?"; it scores software vocabulary. It was not applied.
- **A third of the wordings are the same question again.** 221 wordings fold
  to 153 candidates on word order, plurals and filler alone.
- **A pending "brand" can be a phrase.** `Copier Lease`, returned by the
  reader as a brand and never ruled on, matched more than twenty candidates.
- **The research workbook could not have shown a volume.** It read
  `prompts.search_volume`; ADR 0034 keeps figures in `keyword_volumes`.
- **No volume is on file for Flynn's.** `scripts/enrich.py plan`: 49 lookups,
  at most 490 Semrush units. Not run: a paid lookup waits for the operator.

## What was built

- `src/modules/research/harvest.py`: `from_pages`, `variant_key`,
  `prompt_key`, `known_brands`, `prompt_candidates`. Pure; no vendor, no model.
- `TimeSeriesDB.organic_pages`: every stored page for a set of prompts.
- `research/schemas.py`: `PromptDecision`, `PromptDecisionStatus`.
  `research/store.py`: table `prompt_decisions`, `decide_prompt`,
  `withdraw_prompt`, `prompt_decisions`.
- `research/service.py`: the view carries `new_prompts`, `pages`,
  `page_prompts`, `volumes_known`. `research/workbook.py`: a "New prompts"
  sheet, a Summary block, four Method entries.
- `research/matrix.py`: `PromptInfo.volume_keyword`; a topic counts a shared
  keyword once.
- `scripts/research.py`: verbs `prompts`, `decide-prompt`, `volumes`; `export`
  resolves search volume from the keyword store in the project's database.

## Decisions made while building

- Candidates are not stored. They are a count over stored pages, and a stored
  copy would be a second thing to keep in step.
- Ordering is the count of tracked prompts whose page showed the text. A
  composite score was considered and dropped: its weights would be invented.
- A ruling is stored under the variant key, not the text, so it survives the
  page showing another wording next month.
- `track` does not add the prompt. Adding changes what every later run costs.
- Pages per prompt, not texts per prompt, order the "shown beside" column: one
  page listing two wordings of a question is one page.

## Verified

- `ruff format --check`, `ruff check` and `mypy` clean on the changed paths.
- Research tests: 15 new test functions (19 cases) in
  `tests/modules/research/test_harvest.py`;
  `harvest.py` fully covered.
- Flynn's, from the stored database: 153 candidates (143 new, 2 variants, 8
  tracked), read back from the exported workbook's "New prompts" sheet (154
  rows with the header) and Summary block.
- All Nations after the six alias rulings: 50 answers by exact match (48
  before; the one-word spelling `AllNations` adds two).

## After the operator's go-ahead, the same day

"yes run the volume lookup and re-export", in answer to the two stated costs.

- `scripts/enrich.py volumes --max-units 490 --approve-spend`: 49 lookups, 49
  found, 490 Semrush units. Every tracked Flynn's prompt has a volume: 15,470
  searches a month in total, from 1,900 (`copier lease`) to 30 (`lease
  photocopier`). No two prompts share a keyword, so topic totals add up to it.
- `scripts/research.py volumes --top 40 --plain --max-units 400
  --approve-spend`: 40 lookups, 10 found, 30 with no figure, 140 units.
- Ledger (`api_calls`): 630 units, $0.00315 at the modelled unit price.
- **A question has almost no volume of its own.** "How much does a copier
  lease cost?", shown on 38 of 49 pages, is 10 searches a month as typed. The
  demand sits on a shorter keyword, which is ADR 0034's point about prompts.
  For questions the page count is the better order; volume is the better order
  for searches.
- **The searches with volume are about printers.** "Commercial printer for
  small business" 390, "Commercial printer lease near me" 320 (on 30 of 49
  pages), "Printer leasing near me" 260. None is tracked.
- The workbook was re-exported and read back: 49 of 49 tracked prompts and 16
  of 153 candidates carry a volume (10 new, 6 already tracked).

## First rulings, the same day

- The operator asked for "the printer prompts and top questions". Read as 12
  candidates: the five searches with volume reported above as the printer group
  (one of them, "Commercial copy machine price", is about copiers), and the
  seven questions shown on nine or more tracked prompts' pages in both runs.
  The next question down was on six pages, in one run.
- Workbook re-exported and read back: 12 `track`, 141 `pending`. The importable
  list was parsed with the import's own reader: 12 prompts, topics intact.

## The 12 added to the project, the same day

- On the operator's go-ahead all 12 were imported: Flynn's has 61 prompts, the
  four printer ones under a new topic, "Printer Leasing". The 49 earlier rows
  were saved first in `data/backups/`.
- The export read prompt texts only from the tracker's own records, which exist
  once a prompt has run, so it still called the 12 "new". It now describes a
  prompt that has not run from the project's list, and the Summary counts them.
- A prompt that has never run is due at once, not at the next monthly date.

## Not done

- No keyword was mapped to a question, so a question's volume is its own text's
  and understates it. 103 new candidates were not looked up.
- 141 candidates are still pending a ruling.
- No engine was asked about any candidate. Whether Flynn's is named for a new
  prompt is unknown.
- No fresh pages were fetched. The list is limited to what the two stored runs
  happened to show.
- Synonyms are not folded.
- No route, no screen.
