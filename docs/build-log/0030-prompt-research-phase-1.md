# Cycle 0030 — Prompt research, phase 1: brand discovery and the competitor matrix

**Date**: 2026-12-28
**Operator request**: "do all recommeded", in answer to four questions: start
Phase 1 beginning with a 50-answer brand-discovery pilot; which SerpApi plan
Phase 2 probes run on; require analyst approval before auto-discovered brands
count as rivals; pilot on Flynn's.

Decision record: ADR 0033.

## Research findings

- **The pilot held.** 50 stored Flynn's answers, one call each to
  `anthropic/claude-haiku-4.5` through OpenRouter: 309 sightings over 74
  brands, no returned name absent from its answer, $0.117 ($0.0023 an answer).
  All 294 stored Flynn's answers project to about $0.69.
- **None of the eight configured competitors is in the 50 answers.** The
  dealers the engines do name are World Trade Copiers (22 of 35 prompts), ASR
  Office Solutions (20), Citywide Business Machines (12), Candlewood Business
  Systems (8), REM Office Solutions (7) and Copier Express (6). The client is
  named for 16.
- **Manufacturers outrank every dealer but one.** Kyocera 20, Xerox 20, Canon
  15. Whether they are rivals to an authorised Xerox agent is not a question
  code can answer, which is the case for the ruling step.
- **The tracking matcher missed typographic apostrophes.** `Flynn’s` did not
  match `Flynn's`. Across all stored Flynn's answers: ChatGPT 9 of 100 stored
  as naming the client, 16 of 100 actually naming it. AI Mode and AI Overview
  were unaffected because every answer there also uses the straight form.
- **A third of a ChatGPT answer is map links.** `[label](https://www.google.com/maps/…)`.
  Sending them cost input tokens and let a brand inside an address count as a
  mention. The extractor's text keeps the label and drops the address.
- **Ahrefs publishes more ratios than the investigation recorded**: AI Overview
  1.00 for a search query and 0.20 for a prompt, AI Mode 0.10 / 0.05, ChatGPT
  0.115, Gemini 0.011, Perplexity 0.01, Copilot 0.0033. No country split.
- **No real project has search volumes on file.** Every imported prompt has
  `search_volume = 0`, so AI-adjusted volume is blank until volumes are pulled.

## What was built

| File | What |
| :-- | :-- |
| `src/modules/research/schemas.py` | `BrandSighting`, `BrandScan`, `DiscoverySummary`, `BrandDecision`, `BrandCandidate` |
| `src/modules/research/brands.py` | Rubric, schema, `clean_text`, `brand_key`, `read_reply` (the text check), `discover_brands` (cap, reuse, outage stop) |
| `src/modules/research/store.py` | `brand_scans`, `brand_sightings`, `brand_decisions`; a failed reading never replaces a good one |
| `src/modules/research/matrix.py` | `classify`, `entities_for`, `candidates`, `answer_facts`, `prompt_rows`, `topic_rows`, `source_rows` |
| `src/modules/research/volume.py` | `ai_adjusted_volume` and the published ratios |
| `src/modules/research/service.py` | `build_view` (pure) and `run_discovery` (skips what was read) |
| `src/modules/research/workbook.py` | Summary, Brands, Topics, Prompts, Prompts by platform, Sources, Method |
| `scripts/research.py` | `brands`, `discover --approve-spend`, `decide`, `export` |
| `src/modules/prompt_tracking/mentions.py` | `term_regex`: an apostrophe matches any apostrophe |
| `src/modules/reporting/workbook.py` | The highlighter uses `term_regex` |
| `src/core/config.py` | `BRAND_DISCOVERY_MAX_ANSWERS_PER_RUN`, `BRAND_DISCOVERY_BUDGET_USD`, `COST_BRAND_DISCOVERY_CALL_USD` |

## Decisions made while building

- One answer per call, not batches, so the dollar cap is exact.
- `known_as` uses the capture-time matcher's own rule. `Flynn's Xerox Printer
  Leasing` is the client, not a new brand.
- An accepted rival's own site is recognised in Sources when the site's name is
  the brand's name run together (`worldtradecopiers.com`).
- A scan row is written for every answer attempted. Answers held back by the
  cap get no row, so the next pass retries them.

## Verified

- 59 new tests; the full gate result is recorded in the session that closed
  the cycle.
- The pilot's 50 readings were stored through `read_reply` and
  `ResearchStore.record` (no model call), then previewed with six dealers
  treated as rivals without storing a ruling: 294 answers compared; client named
  in 16 of 100 ChatGPT, 41 of 96 AI Mode and 53 of 98 AI Overview answers;
  "Leasing Companies" is the one topic where the gap to World Trade Copiers
  (14 against 31 of 50) is settled.

## After the operator's go-ahead, the same day

"yes do all three": store the rulings, read the remaining answers, correct the
stored mentions and re-issue the tracking report.

- **All 294 Flynn's answers are read.** The second pass made 244 calls for
  $0.580; with the pilot, $0.697 in all, $0.0024 an answer. 1,712 further
  sightings, none rejected by the text check. 186 distinct brands, 72 of them
  seen in one answer only. No two answers had identical text, so nothing was
  reused: citation anchors differ between samples even when the prose does not.
- **Thirteen rulings are stored** for project `cb2a739d20a2`: six rivals (World
  Trade Copiers, ASR Office Solutions, Citywide Business Machines, Candlewood
  Business Systems, REM Office Solutions, Copier Express) and seven ignored
  (Kyocera, Xerox, Canon, Ricoh, Konica Minolta, HP, Yelp). 169 brands are
  still pending.
- **The research workbook** is `reports/Flynns_NYC_Competitor_Research_2026-12-28.xlsx`.
  The client is named in 110 of 294 answers (16 of 100 ChatGPT, 41 of 96 AI
  Mode, 53 of 98 AI Overview). Pooled by prompt: 28 weak, 8 shared, 7 strong,
  6 missing, none open or unique; one prompt and one topic are settled.
- **Stored mentions were recomputed for Flynn's**, the only project with an
  apostrophe in its terms. The old matcher first reproduced all 296 stored
  answers and 150 snapshots exactly; the corrected one changed 23 answer rows
  and 17 snapshots. 27 newly found sentences were scored for sentiment
  ($0.009). Old values: `data/backups/flynns_mentions_before_2026-12-28.json`.
- **The tracking report was re-issued** as
  `reports/Flynns_NYC_AI_Visibility_Report_2026-12-28.xlsx`. ChatGPT: client
  named in 16 of 98 answers (was 9) and 8 of 49 prompt rows (was 5); the gap
  sheet's "Client wins" is 74 (was 71) and "Neither" 67 (was 70). No citation
  or competitor figure moved. The 17 December file is kept.
- **A pass now stores each answer as it is read** (`sink` on
  `discover_brands`). The 244-call pass held its readings in memory until it
  ended; an interruption would have lost answers already paid for.
- `COST_BRAND_DISCOVERY_CALL_USD` default lowered from 0.004 to 0.0025: the
  command line had quoted $0.98 for a pass that cost $0.58.

- **Five more rivals on the operator's word** ("add all five pending dealers as
  rivals and re-export"): eCopier Solutions, Superior Office Solutions, All
  Nations Office Machines, Copier Lease Center, PAL Office Products. Eleven
  accepted rivals, 164 brands pending.
- **The reader's recall was measured, late.** Reading the re-export back showed
  the matcher finding World Trade Copiers in 154 answers where the reader had
  listed it in 140. Over the client and every ruled rival: 738 of 820 mentions
  found, 90%; Candlewood Business Systems 76%, PAL Office Products 100%; most
  misses are on ChatGPT's long lists. The pilot had measured only that no
  returned name was invented. Matrix figures were never at risk, because they
  come from the matcher. The Brands sheet now labels the reader's counts as
  such, shows the exact count for ruled brands, and the Summary and Method
  sheets state the measured recall (`matrix.reader_recall`).

## Not done

- 164 discovered brands have no ruling.
- Nothing raises the reader's recall yet (a second "what did you miss" call, a
  stronger model, or filling sightings in by exact match of known spellings).
- No HTTP route, no screen, no UI brief.
- Search volumes for imported prompts, so AI-adjusted volume is blank.
- Phase 2 (harvest, gate, cluster, score, probe) is not started.
