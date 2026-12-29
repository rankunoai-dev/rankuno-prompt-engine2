# ADR 0033 — Brand discovery over stored answers, and the competitor matrix

**Date**: 2026-12-28
**Status**: Accepted (cycle 0030; the operator approved "Phase 1" of the prompt
research investigation, "beginning with a 50-answer brand-discovery pilot",
with analyst approval required before a discovered brand counts as a rival and
Flynn's as the pilot client)
**Builds on**: ADR 0021 (the judge transport and the untrusted-text rubric),
ADR 0020 (Wilson bands), ADR 0029 (pooled rates, never averaged percentages),
ADR 0026 (the OpenRouter route), ADR 0016 (`prompt_id` is minted once)

## Context

Tracking counts the client and the competitors a project lists. On the Flynn's
project the eight listed competitors appear in almost no answer: 6 of 150
snapshots carry any competitor mention, and the delivered workbook showed 0 of
147 rows with a rival. The answers are not empty of competition. They name
companies nobody listed.

The market's competitor-research reports (Semrush's is the reference) sort
topics, prompts and sources into missing / weak / shared / strong / unique. The
investigation found three defects in that report that follow from its method:
brands are discovered with no relevance gate, one mention opens a "gap", and a
name fragment is matched to the wrong company (`lapetitegrocery.com` counted as
a childcare chain's source).

A 50-answer pilot on stored Flynn's answers (17 ChatGPT, 17 AI Mode, 16 AI
Overview; 35 of 49 prompts) measured the alternative before anything was built
around it:

| Measure | Result |
| :-- | :-- |
| Brand sightings | 309, over 74 distinct brands |
| Returned names not found in the answer text | 0 |
| Cost | $0.117, $0.0023 an answer, flat across platforms |
| Configured competitors among the sightings | 0 |
| Brands named for more prompts than the client (16 of 35) | World Trade Copiers 22, Kyocera 20, ASR Office Solutions 20, Xerox 20 |
| Brands seen in one answer only | 33 of 74 |
| Mentions the reader also found, of those exact matching finds (measured later, all 294 answers, client and ruled rivals) | 738 of 820 (90%) |

The pilot also found a defect in tracking itself. The exact matcher compiled
`Flynn's` with a straight apostrophe; ChatGPT prints `Flynn’s`. Seven of the
sixteen ChatGPT answers that name the client were stored as not naming it.

## Decision

1. **A model proposes brands; the answer's text decides.** `research/brands.py`
   sends one stored answer per call to the judge model under a rubric that
   treats the answer as data, constrains the reply to a JSON schema, and
   returns for each brand a short name, a kind (`company`, `product`, `source`)
   and the spellings it saw. A brand is kept only when one of those spellings
   occurs in the cleaned answer text, word-bounded. Everything else is dropped
   and counted.

2. **A discovered brand is a candidate until an analyst rules.** Rulings live in
   `brand_decisions`, per project: `rival`, `alias` (of another brand or of the
   client) or `ignored`. A brand with no ruling is listed and counts for
   nothing. This is the answer to the name-collision defect: no automatic rule
   decides that two names are one company, or that a company is a competitor.

3. **Counting is done by the exact matcher, never by the model.** Once a brand
   is accepted, its spellings are matched over stored `answer_text` by the same
   word-bounded rule tracking uses. Accepting a rival therefore applies to
   every stored answer at once, including answers discovery never read, and
   costs nothing.

4. **One classifier, with the market's rule and our threshold.** For any set of
   answers: `open` (nobody named), `missing`, `unique`, and when both are named
   `weak` / `shared` / `strong` by which is named in more answers. Each row
   also says `settled` or `provisional`: settled only when the 95% Wilson
   intervals of the client's rate and the top rival's rate do not overlap. The
   same function sorts prompts, prompts by platform, topics and cited domains.

5. **The pass has its own hard dollar cap.** `BRAND_DISCOVERY_BUDGET_USD`
   (default 0.50) is enforced inside the pass: before each call, that call's
   worst case (every input character priced, every output token used) is added
   to spend, and the pass stops if the sum would pass the cap. A reading is
   stored per answer, so a later pass skips what was read, and identical answer
   text is read once.

6. **An apostrophe in a term matches any apostrophe.** `mentions.term_regex` is
   now the one place a brand term becomes a pattern; capture, the workbook
   highlighter and research all use it.

7. **"AI-adjusted search volume", labelled as an estimate.** Search volume of
   the prompt's keyword times the platform ratio Ahrefs publishes. Blank when
   no search volume is on file.

## Alternatives considered

- **Count what the model returns.** Rejected. The count would rest on a model's
  say-so, drift with the model, and could not be checked by hand. The model's
  output is used only to learn which names to look for.
- **Accept discovered brands automatically above a threshold.** Rejected by the
  operator and by the pilot: Kyocera and Xerox are named more than any dealer,
  and whether a manufacturer is a rival to its own authorised agent is a
  commercial judgement. `Citywide Business Machines` and `Citywide Business
  Systems` may or may not be one company.
- **Named-entity recognition without a model.** Not built. It cannot tell a
  provider from a source or a product from its maker, and the pilot's cost
  ($0.69 projected for all 294 Flynn's answers) does not justify the loss.
- **Assign a bucket only when settled.** Rejected: with two samples per
  platform nearly every prompt would have no bucket. Showing the count-based
  bucket with its evidence level keeps the row useful and honest.
- **Rewrite stored `mentions` with the corrected matcher as part of the
  change.** Not automatic: rewriting stored tracking rows changes delivered
  numbers and is the operator's decision. The operator approved it for Flynn's
  the same day (build log 0030); the research views read `answer_text` and
  were correct either way.
- **Batch several answers into one call.** Rejected for now: one answer per call
  keeps cost per answer exact, makes the cap exact, and means a truncated reply
  loses one answer. The rubric is about 13% of the input.

## Consequences

- **The reader is precise and not complete.** No returned name was absent from
  its answer, but it skipped about one mention in ten that exact matching
  finds (per brand, 76% to 100%; worst on long ChatGPT lists). Nothing counted
  by the matcher is affected, which is the point of decision 3. The candidate
  list is: its "found by reader" counts are a floor, and a brand named in one
  or two answers can be missing from it. The view reports the measured figure
  (`reader_recall`), and a ruled brand shows its exact count beside the
  reader's.
- A new package, `src/modules/research/`, and three tables in the tracker
  database: `brand_scans`, `brand_sightings`, `brand_decisions`. Nothing in the
  existing tables changes.
- Mention counts for answers captured from now on are higher wherever an engine
  prints a typographic apostrophe in a brand name. Only one project has an
  apostrophe in its terms; its stored rows were recomputed on 2026-12-28.
- Discovery spends on the judge model outside the session and daily caps, like
  the sentiment judge; its own cap is the bound.
- The research workbook neutralises formula-leading text in every cell. The
  data workbook (ADR 0029) does not yet.
- No HTTP route or screen exists yet; `scripts/research.py` is the only door.

## Follow-ups

- Control-plane routes and a rulings screen (owner-only for `discover` and
  `decide`).
- Search volumes for imported prompts, without which AI-adjusted volume is blank.
- Phase 2 of the investigation: harvest, gate, cluster, score, probe.
