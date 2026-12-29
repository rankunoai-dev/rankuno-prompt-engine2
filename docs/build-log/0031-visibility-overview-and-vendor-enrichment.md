# Cycle 0031 — The visibility overview, a `TASK` intent, and Semrush volume and traffic

**Date**: 2026-12-28
**Operator request**: a three-phase plan, then "do all the phases one by one
keep on identifying bugs while implementation , edge cases and breaking points
, use SCIEX". Phase 1: the overview from stored data (topics, sources, cited
pages, platform split, the route and the page). Phase 2: `TASK` on
`SearchIntent`, and brands from stored discovery. Phase 3: search volume for
imported prompts and organic traffic for the most cited domains, from Semrush.

Decision record: ADR 0034.

## Research findings

- **SCIEX had answers and no project.** 300 answers under the line of business
  "Mass Spectrometry" and nothing to read them through. Project `e0fa6b8ef3fd`
  was created, disabled, so it reads history and schedules no crawl.
- **SCIEX, December 2026, from stored answers only**: 50 prompts (1 branded),
  150 prompt and platform pairs, 300 answers, 2 of them empty. Named in 137 of
  300 (46%, band 40 to 51%); 131 of 294 without the branded prompt. ChatGPT 45
  of 100, AI Mode 40 of 100, AI Overview 52 of 100. A client page is linked in
  75 answers, 10 of which do not name the brand. 88 pairs performing, 18
  opportunities, 44 open field. 241 domains cited beside the brand, 91 only
  where it is absent, 332 distinct cited domains in all.
- **Every SCIEX prompt was imported under one keyword**, `mass spectrometry`.
  An exact-phrase lookup for a fifteen-word question will mostly return
  nothing, so the page's demand figure is that one head term, counted once,
  until an analyst maps finer keywords.
- **No SCIEX answer has been read for brands** (0 of 298), so the Brands column
  and the unconfigured-brand table are empty for the pilot until a discovery
  pass is approved. Flynn's (294 of 294 read) exercised that path instead.
- **The Semrush key's balance is 3,073,750 units** (the balance endpoint is
  free). The claude.ai Semrush connector is a different account with no units;
  the column codes for `domain_rank` were therefore checked against the public
  API documentation: `Dn,Rk,Or,Ot`, ten units a line, "NOTHING FOUND" bills
  nothing.
- **Dry runs, nothing spent.** SCIEX volumes: 51 lookups, at most 510 units.
  SCIEX traffic for the 50 most cited domains: at most 500 units. SCIEX brand
  discovery: 298 answers, $0.74 at the configured $0.0025 an answer, against
  a $0.50 cap per pass.

## Bugs, edge cases and breaking points found

Fixed in this cycle:

1. A brand written with a typographic apostrophe was stored as not named. The
   overview counts the stored verdict or the stored text and reports how many
   answers the text added.
2. A brand inside a link address would have counted as a mention. The overview
   matches against the text with addresses removed.
3. Pairs that no run ever planned were reported as failed.
4. A section where neither the brand nor a rival appears was in neither topic
   table and nowhere else. It is now counted and named in a note.
5. `GOOGLE_AI_MODE` and `COPILOT` had no label or colour in the UI.
6. The UI typecheck was red: `include_sentiment` had been added to the workbook
   request type and three call sites did not send it.
7. The intent rules missed inflected words (`buying`, `quotes`, `prices`), so
   a transactional prompt was filed as informational.
8. The branded check escaped the brand name literally, missing the apostrophe
   variants `term_regex` already handles.
9. A missing Semrush key would have been counted as three failed lookups and a
   clean stop. It now raises.
10. A `domain_rank` row with a non-numeric figure would have been stored as
    zero traffic. The parser refuses the row and nothing is stored.
11. A pass counted a reused phrase once per prompt that used it; it now counts
    distinct phrases.
12. Two tables at 1440 px pushed their last columns, the demand figures, out of
    view. They now take the card's width and scroll only below a floor.
13. Every SCIEX section showed the same AI volume with nothing on the row to
    say it was one keyword. Sections now carry `shared_keywords`.
14. A project with many accepted rivals (Flynn's has eleven) made every row a
    dozen lines tall. A cell shows the first few names and folds the rest
    into "+N more".

Found, recorded in `docs/KNOWN_GAPS.md`, not fixed here:

15. `workbook_inputs` lower-cases configured domains and does nothing else, so
    a project that lists `https://www.x.com/` is never counted as cited in a
    workbook. The overview normalises hosts; the workbook does not yet.
16. The workbook pairs competitor domains with competitor names by position.
    With 3 domains and 10 names (SCIEX) the labels are wrong.
17. `upsert_prompt` rewrites `prompts.search_volume` on every crawl. This is
    why vendor figures are kept in their own tables.
18. The prompt pipeline reads volumes from the global `SEMRUSH_DATABASE`
    whatever the project's market (the GEP demo, locale `IN`, holds US
    figures). Enrichment uses the project's market; the pipeline does not.
19. The research workbook sums `prompts.search_volume` per prompt with no
    de-duplication and does not read `keyword_volumes`.
20. Two projects that share a line of business share history and figures.
21. Stored intents are not recomputed, so no stored prompt is `TASK` yet.
22. The Semrush key travels in the query string (the vendor's design). Error
    text from a pass has key-like strings removed before it is logged.

## What was built

| File | What |
| :-- | :-- |
| `src/modules/reporting/visibility.py` | The rollup: headline, platforms, topics, prompts, sources, pages, brands, coverage and notes; `build_overview` |
| `src/modules/reporting/visibility_inputs.py` | `prompt_refs`, `load_enrichment`, `top_cited_domains` |
| `src/modules/control_plane/visibility_routes.py` | `GET /api/projects/{id}/visibility` (period, repeated `engine`, `limit`) |
| `src/modules/enrichment/schemas.py` | `KeywordVolume`, `DomainTraffic`, `PromptKeyword`, `PromptRef`, `Resolved`, `PassSummary` |
| `src/modules/enrichment/keywords.py` | `lookup_phrase`, `candidates`, `resolve`: which keyword stands behind a prompt |
| `src/modules/enrichment/store.py` | `keyword_volumes`, `domain_traffic`, `prompt_keywords` |
| `src/modules/enrichment/service.py` | `semrush_database`, `enrich_volumes`, `enrich_traffic`: cap, reuse, outage stop |
| `scripts/enrich.py` | `plan`, `volumes --approve-spend`, `traffic --approve-spend`, `map`, `status` |
| `src/integrations/semrush.py` | `database` per call; `domain_rank`; a parser that refuses unreadable rows |
| `src/integrations/schemas.py` | `DomainRecord` |
| `src/modules/prompt_tracking/schemas.py`, `intent_filter.py` | `SearchIntent.TASK`; inflected transactional words; `term_regex` in the branded check |
| `src/core/config.py`, `.env.example` | `SEMRUSH_ENRICHMENT_MAX_UNITS` (1000), `SEMRUSH_ENRICHMENT_TTL_DAYS` (30) |
| `src/modules/control_plane/app.py` | Registers the route |
| `ui/src/pages/project/VisibilityPage.tsx` | The page: tiles, platform table, topics, prompts, sources, cited pages, brands |
| `ui/src/api/*`, `ui/src/mocks/*`, `ui/src/app/theme.ts`, `ui/src/lib/atlas.ts` | Types from the OpenAPI snapshot, the query, the fixture, engine labels, `TASK` |
| `docs/prompt-atlas.html` | `TASK` in the intent filter |

## Decisions made while building

- The three enrichment tables are created when a store is constructed, at
  route registration or on the command line, never inside a GET.
- A lookup that failed is not stored, so the next pass retries it. A lookup the
  vendor answered with nothing is stored as `no_data` and is not asked again
  until it ages out.
- The unit cap is checked before each lookup, so a pass cannot overshoot it by
  one call.
- A domain looked up for one project is reused by the next: traffic is keyed by
  domain and database, not by project.
- A prompt's keyword can be assigned by hand (`scripts/enrich.py map`). A
  mapped prompt consults nothing else, so an analyst's choice is never
  overridden by a later lookup.
- Audience is shown beside AI volume and never alone, and both are labelled as
  estimates on the tile, in the column tooltips and in a note.
- The page was checked against a copy of the database holding invented vendor
  figures, kept outside the repository. No invented figure was written to the
  real database, and none is in a fixture: the UI fixture is the synthetic GEP
  project.

## Verified

- **Backend**: `pytest --cov=src` exit 0, 1,448 tests, coverage 96.54%.
  202 of them are new: 82 for the rollup, 14 for the route, 59 for enrichment,
  12 for the Semrush client, 35 for intent rules. `visibility.py` is at 98%;
  every enrichment file, `visibility_inputs.py` and the route are at 100%.
  `mypy src` clean over 118 files. `scripts/drift_check.py` reports no drift.
- **The format and lint steps of the gate are red, and not from this cycle.**
  `ruff format --check .` names five files and `ruff check .` reports 65
  errors, all in untracked files that belong to other work:
  `learning/module-01`, `-02` and `-04` (`.md`), `scripts/export_robots_audit.py`
  and `scripts/run_target_outlets_audit.py`. With those five set aside, both
  steps pass.
- **UI**: `npm run lint`, `typecheck` and `build` clean; `vitest` 25 files,
  124 tests (11 for this page); `npm run e2e` 3 passed.
- **Against real data, read-only**: the overview was built for every project
  in the local database without an error, the slowest in about 0.6 s. SCIEX
  figures are in "Research findings". The GEP demo (locale `IN`) resolved to
  the `in` database; a project whose prompts share three keywords summed them
  once.
- **The passes, with a scripted vendor and a copy of the database**: SCIEX
  volumes looked up 51 phrases; a traffic pass capped at 400 units stopped with
  7 domains left and stored nothing past the cap; a second project reused 3
  domains the first had fetched.
- **In a browser**, on that copy: the SCIEX page at 1280, 1440 and 1920 px has
  no table wider than its card and no console error. Below about 1024 px the
  platform and prompt tables scroll sideways.

## After the operator's go-ahead, the same day

"yes run all three for SCIEX": the volume pass, the traffic pass and brand
discovery with its cap raised to $0.75.

- **Volumes: 51 lookups, 10 units.** Only the shared keyword has a figure:
  `mass spectrometry`, 18,100 monthly searches in the US. All 50 prompts, asked
  as exact phrases, returned nothing, as predicted. Headline: 18,100 searches
  over 1 keyword, AI-adjusted volume 6,607 (ChatGPT 2,082, AI Mode 905,
  AI Overview 3,620), estimated audience 3,181.
- **Traffic: 50 lookups, 50 found, 500 units.** `sciex.com` 8,129 monthly
  organic visits against `thermofisher.com` 986,157, `agilent.com` 158,066 and
  `waters.com` 40,631. 282 of the 332 cited domains are not looked up.
- **The Semrush balance fell by exactly 510 units** (3,011,990 to 3,011,480),
  read from the free balance endpoint before and after.
- **Discovery: 298 answers read in 298 calls for $0.642** ($0.0022 an answer).
  1,386 sightings kept, 28 names dropped by the text check, 401 distinct names;
  199 are neither the client nor a configured rival and wait for a ruling.
- **The most-named company in SCIEX's answers was never configured.** Thermo
  Fisher is named in 151 of 298 answers, more than SCIEX itself (137 of 300),
  and in 177 counting its instrument names (Orbitrap, Q Exactive, TSQ,
  Vanquish). Counting product names the same way, Bruker is in 44,
  PerkinElmer in 26 and Roche in 15. The page's 18
  opportunity pairs count Agilent, Shimadzu and Waters only, so they understate
  where SCIEX is absent and a competitor is present.
- **One company, four rows.** Discovery keeps `Thermo Fisher Scientific` (73
  answers), `Thermo Fisher` (41), `Thermo Scientific` (38) and `Thermo` (5)
  apart, so no row shows the 151. They become one brand only when an analyst
  rules the three shorter names aliases of the first.
- **A parent company is not a rival.** Danaher, which owns SCIEX, is named in
  19 answers and is listed as pending like any other name.
- The real SCIEX page was opened in a browser at 1280 and 1440 px against a
  copy of the database: no table wider than its card, no console error.

## The rulings, the same day

"yes store those rulings for SCIEX". Eight rulings went into `brand_decisions`
through `scripts/research.py decide`, attributed as the Flynn's rulings are
(`operator`, "Approved by the operator in session, 2026-12-28"). Rulings cost
nothing and `decide --withdraw` returns a brand to pending.

| Ruling | Brand |
| :-- | :-- |
| rival | Thermo Fisher Scientific, Bruker, PerkinElmer |
| alias of Thermo Fisher Scientific | Thermo Fisher, Thermo Scientific, Thermo |
| ignored | Danaher, Danaher Life Sciences (SCIEX's parent) |

- **Rehearsed on a copy first.** The copy took the rulings, the page was read
  before and after, and only then was the live database written. The copy is
  deleted.
- **The one-word spelling was checked before it was stored.** An alias adds
  its spellings to the matcher, and `Thermo` alone is short enough to worry
  about. Word-bounded, it matches 146 of the 298 answers; in 19 places it is
  not followed by "Fisher" or "Scientific", and every one is a Thermo
  instrument ("Thermo Orbitrap Exploris", "Thermo TSQ Altis", "Thermo LCQ
  Deca"). No false match. `PerkinElmer` is never written with a space in these
  answers.
- **What moved on SCIEX's page.** Opportunity pairs 18 to 30 and open-field
  pairs 44 to 32; the 88 performing pairs, visibility (137 of 300), citations
  (75 of 300) and audience (3,181) did not move, as a ruling about a rival
  must not move the client's own figures. By section: Comparative -
  Consideration 10 to 18 pairs, Informational - Awareness 4 to 7,
  Transactional - Purchase 2 to 3, Informational - Post-purchase unchanged at
  2. Thermo Fisher is a rival in 22 of the 30 opportunity pairs, ahead of
  Agilent (14), PerkinElmer and Waters (7 each), Shimadzu (6) and Bruker (2),
  and is named beside 42 of the 91 opportunity domains.
- **The brands table.** 199 rows became 194: three accepted, 191 pending.
  Thermo Fisher Scientific is in 151 of the 298 answers read, across 36 of the
  50 prompts, and SCIEX is absent from 48 of those answers. Bruker is in 43
  (absent from 7), PerkinElmer in 26 (absent from 11). The matcher, working
  from the stored spellings, finds them in 152, 44 and 27.

One more bug, found by reading the page after the rulings and fixed:

23. **A merged brand kept only its own answers.** A spelling ruled an alias
    lost its row, as it should, and its answers with it: Thermo Fisher
    Scientific still showed 73 of 298, the figure for that one spelling, while
    the opportunity tables beside it counted all four. `_brand_rows` now counts
    a folded spelling's answers in the row of the brand it belongs to, each
    answer once, at the earlier of two spellings for the order. A fold through
    a second alias reaches the brand; two rulings that point at each other list
    neither; a spelling folded into the client or a listed rival stays out of
    the table; a fold into a name nobody found keeps its answers on the page
    instead of losing them. Thirteen tests.

Found and left, because the code belongs to the research cycle (ADR 0033):

24. `decide --into` accepts any text. A mistyped target stores an alias that
    points at no brand, and the matcher then counts those spellings for nobody.
25. `entities_for` follows one alias, not two. The page's brand row follows the
    whole chain, so a spelling folded through a second alias is in the row and
    not in the opportunity pairs.
26. `research.py brands --status rival` lists a rival at its own spelling's
    count (73 for Thermo Fisher Scientific) and its aliases on their own rows.
    That is a listing of keys and not wrong, but it is not the merged figure.

Still pending for SCIEX, by choice: Roche and Roche Diagnostics, and every
product name. Orbitrap alone is in 40 answers, so the 151 is Thermo by company
name only; with its instruments it is 177. `Bruker Daltonics` (one answer) and
six product rows that begin with Thermo's name (one answer each) keep rows of
their own; the matcher already counts those answers for the company, since the
company's name is inside them.

Checked after the change: `ruff format`, `ruff check` and `mypy src` clean on
the files touched (121 source files); `drift_check.py` clean. The real SCIEX
page was opened in a browser against a copy of the database at 1280, 1440 and
1920 px: Thermo Fisher Scientific reads "accepted rival, 151 of 298", no table
is wider than its card, no console error. The full suite, run again on top of
the research cycle's later edits: 1,553 tests pass, coverage 96.63%
(`visibility.py` 98%).

## Not done

- **191 discovered brands are still pending for SCIEX**, Roche and every
  product name among them. Product names are not folded into their makers, so
  Orbitrap, Q Exactive and timsTOF are counted for nobody.
- The page cannot start a pass, rule on a brand or map a keyword. All three
  are command-line only.
- No finer keyword is mapped for any SCIEX prompt, so its demand figure is one
  head term, and every section shows the same volume.
- 282 SCIEX cited domains have no traffic figure.
- The overview has no export (workbook or PDF) and no month-over-month view:
  one period at a time.
- Stored intents are not recomputed; `TASK` applies to prompts classified from
  now on.
- Nothing suggests merging spellings of one company, or flags a client's
  parent company.
- Items 15 to 22 and 24 to 26 above.
- Nothing is committed. The SCIEX project stays disabled.
