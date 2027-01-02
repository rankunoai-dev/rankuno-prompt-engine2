# Known Gaps

Things that are **not yet implemented** but might look like they are. Move an
entry to "Closed" with the build-log cycle number when it is done; never delete.

## Open

- `src/modules/brand/sentiment.py`, the Sentiment tab (cycle 0041, ADR 0044):
  - A page is tied to a sentence only when the platform's link text matches the
    scored sentence. Few platforms link most sentences, so "Linked sentences"
    covers a part of them; the page prints how many.
  - `critical_answers` counts a site in every negative answer that cites it. It
    is not adjusted for how often the site is cited at all.
  - Phrases are as the judge wrote them: "mixed reviews" and "mixed feedback"
    are two. Themes (ADR 0041) group them, after an owner's paid pass.
  - The list holds the first 5,000 sentences (20,000 at most on request). The
    counts cover all of them.
  - There is no check of a claim against the client's own facts.
- `src/modules/brand/`, priorities and advice (cycle 0039, ADR 0042):
  - No paid pass has been run. No stored project has advice until an owner
    runs `scripts/research.py advice --approve-spend`; the tab lists the
    priorities and shows the command until then. The pass has only been
    exercised with a fake model in tests and a dry run on a copy of the
    database, so the share of cards the checks refuse is not known.
  - The rule that a card stays "Not reviewed" until an owner approves it is
    the investigation's recommended default. The operator has not ruled on it.
  - `advice.py` `check_card` — a number written as a word below eleven
    ("three answers") is not checked against the facts. A figure is matched
    as a number, so a card may use a fact's count in a sentence about
    something else.
  - `advice.py` `check_card` — a platform's figure must stand in a sentence
    that names the platform. Honest wording that names it one sentence earlier
    is refused, and the call is still paid for.
  - `advice.py` — a refused card is not asked again in the same pass. The
    next pass asks again and pays again.
  - `advice_store.py` — a card's text cannot be edited. An owner approves it
    as written or dismisses it.
  - `priorities.py` — a gap is found only where a finder exists. The
    thresholds (a gap of three, five answers that place the brand) are
    constants, not settings. One or two negative sentences make no priority,
    however serious the sentence: the sentiment table and the themes show them.
  - `priorities.py` `build_brand_advice` — with a platform, topic or question
    filter on, the cards are left out. There is no advice for a filtered view.
  - `priorities.py` — a theme priority rests on themes filed by a model. It
    is marked when the theme is not reviewed, and a dismissed theme makes none.
  - `control_plane/brand_routes.py` — a ruling made on the page is recorded as
    "owner, in the app"; the command line takes a name with `--by`.
  - `ui/src/pages/project/brands/BrandAdvice.tsx` — the page shows the newest
    card of each gap for the period. Older cards stay stored and are not
    listed. Priorities are not drawn over time.
  - Priorities and advice are not in the executive PDF or the data workbook.
- `src/modules/brand/`, themes (cycle 0038, ADR 0041):
  - No paid pass has been run. No stored project has themes until an owner
    runs `scripts/research.py themes --approve-spend`; the tab shows the
    command until then. The pass has only been exercised with a fake model in
    tests and a dry run on a copy of the database.
  - `theme_sorter.py` `sort_phrases` — the themes are named once, from the 200
    most used phrases. There is no command to name them again: a poor grouping
    is repaired by renaming, merging or dismissing, or by a new rubric version,
    which files every phrase again and is paid for again.
  - `theme_sorter.py` — a phrase is filed under one theme. A phrase that is
    about two things goes to the one the model picks.
  - `themes.py` `build_brand_themes` — a rival has themes only where an owner
    has scored its sentences (`scripts/research.py sentiment`). A sentence the
    judge kept no phrase for is in no theme; the tab prints how many are.
  - `themes.py` `_quotes` — a quote is cut at 400 characters. `_quotable`
    decides what reads as a sentence by its length and its last character, so
    a short heading that ends in a full stop can still be quoted.
  - `reporting/visibility.py` `_scored_sentences` — a sentence stored twice
    for one answer and brand, once plain and once inside a link, counts twice.
    On one stored project that is 6 in 100 scored rows; the others hold none.
    The brand table and the Visibility tab count the same way, so the tabs
    agree with each other and all three overstate that project's sentences.
  - `themes.py` — themes are not drawn over time. The trend charts (ADR 0040)
    do not split by theme.
  - `control_plane/brand_routes.py` — a ruling made on the page is recorded as
    "owner, in the app"; the page knows no person. The command line takes a
    name with `--by`.
  - `ui/src/pages/project/brands/BrandThemes.tsx` — a merge cannot be undone on
    the page. Neutral sentences are counted and exported but not quoted on
    screen. Two quotes a theme are shown and three a tone are in the file;
    `quotes` has no control. The grid draws the client and seven rivals; the
    rest are in its table.
  - Themes are not in the executive PDF or the data workbook.
- `src/modules/brand/`, Brand performance over time (cycle 0037, ADR 0040):
  - Runs have no schedule. A trend has a point only where somebody ran, so two
    stored projects have one point and no trend. A week that holds two runs
    pools both.
  - `trend.py` `build_brand_trend` — one page read per period, on every
    request, with no cache. Measured at about a second and a half for nine
    weeks of the largest stored project; 104 periods of a large project are
    unmeasured.
  - `trend.py` `_changes` — marks a period whose questions or platforms differ
    from the one before. It does not mark a platform that answered with a
    different model, which the Trends page does.
  - No figure for the change between two points ("+3 points"). The difference
    of two sampled rates has its own range, which nothing here works out.
  - `trend.py` — favourable sentences have a point only in the periods an owner
    had scored with `scripts/research.py sentiment`. Elsewhere a gap.
  - `periods.py` — weeks and months are cut in UTC. A run started near midnight
    local time can fall in the neighbouring period.
  - `ui/src/pages/project/brands/BrandTrendCharts.tsx` — a rival's colour is its
    place among the rivals drawn, so it can change when the choice of rivals
    does. The page always asks for the default 26 periods; `points` has no
    control on screen.
- `src/modules/brand/`, the Brand performance tab (cycle 0036, ADR 0039):
  - Not built from the vendor report it was compared with: advice.
  - `answers.py` `read_answers` — an answer kept only as a cut excerpt is left
    out here and counted on the Visibility tab, so the client's figure differs
    between the two tabs for a project that holds such answers. A project that
    tracks fewer prompts than its line of business differs too. The page prints
    both counts.
  - `answers.py` `_with_sentiment` — scored sentences are matched to an answer
    by a time cut to the second. Two answers to one prompt on one platform in
    the same second would share sentences. The stored data holds none.
  - `answers.py` `_naming_order` — the place is where a listed spelling first
    appears. A brand written only in a spelling nobody listed is not named at
    all, so a rival with a missing short name is undercounted. The page warns
    only where the brand reader has run for the project.
  - `rollup.py` `_sentiment` — a rival has sentiment only after an owner runs
    `scripts/research.py sentiment` for the project. Until then "not scored".
  - `rollup.py` `is_platform_link` — the list of platform links is fixed
    (Google and Bing search, maps and redirect pages). A new platform's own
    links would count as a source until added.
  - `ui/src/app/AppShell.tsx` — at phone width the side rail keeps its full
    width, so every project tab scrolls sideways. This tab's wide tables make
    it worse; the fault is older than the tab.
- Kinds of page cited, sentiment on stored answers (cycle 0034, ADR 0037):
  - `src/modules/enrichment/page_reader.py`, `scripts/enrich.py pages`,
    `scripts/research.py sentiment` — each has run once, on one project. The
    reader's accuracy is unmeasured (a spot check by eye only), and it reads
    an address and a title, not the page. Other projects have no readings and
    no sentiment for accepted rivals until an owner runs the passes for them.
  - `src/modules/prompt_tracking/sentiment_backfill.py` — a sentence scored
    under an older rubric cannot be scored again: the key of
    `mention_judgements` has no rubric in it, so the pass leaves the stored
    verdict alone rather than erase it.
  - `scripts/export_excel.py` — the hand-run export has no "Citation types"
    sheet; only the workbook built through the control plane has one.
  - `src/modules/reporting/workbook.py` — the sentiment columns cover the
    client and configured competitors. A rival an analyst accepted has
    verdicts on file and no column.
  - `src/modules/reporting/visibility.py` — a product name configured as a
    competitor name is a brand of its own: it gets a sentiment row and a
    citation column, and is not folded into its maker.
  - `src/modules/reporting/visibility.py` `rival_owning` — a rival whose site
    is not its name run together (a brand trading on an abbreviation) is not
    recognised without a configured domain.
  - `src/modules/reporting/pdf.py` — the executive PDF does not show kinds of
    page.
  - `ui/scripts/gen-types.mjs` — reads the API description from whatever
    listens on port 8787 and overwrites `openapi.json` with it, so a server on
    older code silently rolls the snapshot back.
- `src/modules/exporting/`, downloads from every page (cycle 0035, ADR 0038):
  - `pdf.py` — the PDF's built-in fonts hold Western letters only. Any other
    script prints as `?`; Word, Excel and CSV keep it.
  - `ui/src/lib/exports/fromViz.ts` — a chart card's figures are read from the
    text on the card unless its column gives a raw `value`, so a share printed
    as a whole percent is exported as a whole percent.
  - `ui/src/lib/exports/misc.ts` — the Trends page names a run by day and month
    without the year, and so do its files.
  - `pdf_chart.py` — a drawing taller than a page keeps the rows that fit and
    says so. The table under it is complete.
  - `ui/src/lib/exports/crawlers.ts` — addresses, raw log lines and user agents
    are never exported (ADR 0022).
- Faults the downloads surfaced on the Atlas screens and cycle 0035 did not fix:
  - Failed answers count as a 0% citation rate in the Atlas averages. The files'
    "At a glance" averages copy the screen, so they do too; the rows per prompt
    leave a failed answer blank.
  - Two runs on one day share one point on the Atlas trend; the file lists both.
  - The prompt drawer says "No consolidated position" and "not ranked" where a
    position exists.
- `ui/src/components/viz/`, the page dashboards (cycle 0033, ADR 0036) — the
  three older Atlas charts are still `@ant-design/plots` canvases, so the Atlas
  carries two chart systems and those three are not drawn in tests. Reports &
  alerts has no chart: no alert is stored to draw. Copilot's and ChatGPT's
  colours are closer than the target for a colour-blind reader (ΔE 6.0); the
  printed name and the table view carry the identity. A single prompt's rate
  on Trends has a 95% range only for windows consolidated since ranges were
  kept; older windows draw a bare point and say so. Battleground movement
  compares the window on screen with the one before it and nothing older. The
  Dashboard sheets in the workbooks show counts of prompts, not answer rates.
- Faults the charts surfaced and cycle 0033 did not fix:
  - `src/modules/reporting/pdf.py`, `facts.py` — the "Share of citations" tile's
    note does not describe what the tile computes. The demo's "worst
    quote" is a favourable sentence.
  - `src/modules/control_plane/app.py` `report_inputs`,
    `WindowFact.previous_consolidation_id` — "the previous window" is
    `history[1]`, the second newest, whichever window is being reported. A
    report on an older consolidation compares it with the wrong one.
  - `src/modules/reporting/workbook.py` Summary — a rival whose name starts
    with `=` is written to a header cell as a formula.
  - `src/modules/crawler_logs/funnel.py` — every day returned is marked
    `covered: true`; a day inside the range that no log covers is simply
    absent, and the page infers the gap from the missing date.
  - `ui/src/pages/atlas/AtlasOverview.tsx` — the platform cards read a CSS
    variable `--pe-engine` nothing sets, so every card has the same grey top
    border. The Atlas "verdict" filter never matches a row.
  - `ui/src/components/ActionCardView.tsx` — the impact tooltip names a
    "platform weight" the score's formula does not contain.
  - Alert text title-cases platform names ("Google_Ai_Overview").
  - `scripts/export_robots_audit.py` (untracked, another session's script;
    cycle 0033 added its Summary sheet) — fails `ruff check` on its original
    lines (unused imports, missing annotations, a hard-coded path over the
    line limit), so `scripts\verify.ps1` is red while the file sits in the
    tree. It fills "Unverified" and "Blocked by WAF" rows red like a block,
    and loads no earned or paid mappings from its input.
- `src/modules/reporting/visibility.py`, `src/modules/enrichment/` (cycle 0031,
  ADR 0034) — the overview is scoped by line of business, so two projects on
  one line of business show the same figures, including platforms one of them
  does not track. Enrichment has no HTTP route and no button: volumes, traffic
  and keyword mappings are run from `scripts/enrich.py`. A question nobody
  types has no volume of its own and takes its core keyword's; where every
  prompt was imported under one keyword (SCIEX: 50 under `mass spectrometry`)
  the headline demand is one head term until an analyst maps finer keywords,
  and no model proposes them. Pairs that name neither the brand nor a rival
  are counted but not listed. Topics with a citation and no mention are not
  "performing". Trend over months, share of voice against named rivals and
  sentiment are not on the page. Lookups are one request per phrase; the batch
  report is not used. Stored `search_intent` values were not recomputed when
  `TASK` and the inflected transactional words were added.
- `src/modules/research/harvest.py` (cycle 0032, ADR 0035) — new prompts come
  only from pages already stored, so a question far from the tracked set
  cannot appear; no fresh page is fetched. No engine is asked about a
  candidate, so whether the client is named for it is unknown (the probe is not
  built). Synonyms are not folded: `copier` and `photocopier` versions of one
  question are separate rows. A place name is not recognised, so a search for
  another city is listed like any other. `track` is a ruling only; the prompt
  is added through the existing import. Command line only. `matrix.prompt_rows`
  still shows a shared keyword's volume on each prompt's own row; only the
  topic total de-duplicates.
- `src/modules/prompt_tracking/pipeline.py` — keyword research and the stored
  `search_volume` use the one configured `SEMRUSH_DATABASE` whatever the
  project's locale; only enrichment (ADR 0034) asks the project's own market.
  `upsert_prompt` overwrites `search_volume` on every crawl, including with 0.
- `src/modules/control_plane/app.py` (`workbook_inputs`) — client and
  competitor domains are lower-cased and nothing else, so a project configured
  with a URL, a `www.` form or a subdomain is never counted as cited in a
  workbook; and competitor domains are zipped with competitor names, which
  mislabels rivals when the two lists differ in length. The overview handles
  both; the workbook does not.
- `src/modules/research/` (cycle 0030, ADR 0033) — command line only:
  `scripts/research.py` is the single door; there is no HTTP route, no screen
  and no UI brief, so rulings on discovered brands are made from a terminal.
  Discovery spends on the judge model outside the session and daily caps (its
  own `BRAND_DISCOVERY_BUDGET_USD` is the bound). Search volume is blank until
  a project's keywords have been looked up (`scripts/enrich.py volumes`).
  Brand keys join spellings but never merge companies: `Citywide Business
  Machines` and `Citywide Business Systems` stay two candidates until an
  analyst rules. Topics are the project's subtopics; no clustering is done.
  The reader finds about 90% of the mentions exact matching finds (738 of 820
  on Flynn's), so candidate counts are a floor and a brand named once or twice
  can be missing from the list; nothing is done yet to raise that.
- `src/modules/reporting/workbook.py` — cells are clipped but text that a
  spreadsheet would run as a formula is not neutralised; the research workbook
  (`research/workbook.py`) does this, the data workbook does not yet.
- `src/modules/control_plane/sampling.py` (cycle 0022, ADR 0025) — stability is
  read from the pair's shared `(lob, text)` history, so a second project on the
  same line of business with the same prompt contributes crawls to the first
  project's window and stretch clock; restricting `classify()` to the project's
  own run ids is not done. Boosts are budget-neutral in *expected* calls (a
  stable pair is assumed to early-stop at `MIN_SAMPLES`); actual spend can
  differ when a stable pair disagrees with itself. A stretched pair pools fewer
  samples per consolidation, so its band widens and the `defend` / outcome
  thresholds that compare pooled rates get noisier; band-aware change detection
  (ADR 0020 §4) is still open. Rank movement is not part of the verdict. The
  policy is set through `PUT /api/projects/{id}`; the UI control and the
  sampling tab are specified in `docs/UI_SAMPLING_BRIEF.md` and not yet built.
- `src/modules/crawler_logs/` (cycle 0020, ADR 0022) — logs are uploaded by
  hand; there is no push endpoint for Cloudflare Logpush or a server agent,
  because that needs per-source rate limiting and a credential on the
  customer's server first. Only `combined`, `vhost_combined` (a leading
  `host[:port]`), an optional `X-Forwarded-For` list at either end, and
  Cloudflare NDJSON or arrays are recognised; no custom `log_format` DSL. A
  combined log with no host field is attributed to the project's domains, so a
  server that writes several sites into one file needs the vhost format.
  Overlapping imports are resolved per day (most parsed lines wins, then the
  newest), not per line. Aggregates are stored, not lines, so a catalogue
  change does not re-classify history until the file is re-uploaded. The
  bundled IP ranges (`ranges.json`) go stale between refreshes and the view
  shows their dates; `scripts/refresh_bot_ranges.py` refetches them.
  Fetches by headless browsers that render JavaScript and fetches through
  third-party search APIs carry no crawler token and are invisible. No GA4 or
  referral side of the funnel (roadmap §5).
- `src/modules/prompt_tracking/intent_filter.py` — Layer 3 is a threshold on the
  rule-based score. No LLM judge for borderline prompts (score 0.45–0.75).
- `src/modules/prompt_tracking/prompt_generator.py` — branded prompts come from
  fixed templates, not from an LLM or from real branded keyword data. Subtopics
  default to the seed keyword unless the analyst supplies them.
- `src/modules/prompt_tracking/url_mapper.py` — landing pages must be supplied
  (`--landing-pages` file). No sitemap or crawl ingestion connector exists.
- `src/modules/prompt_tracking/pipeline.py` — parallelism is a thread pool over
  synchronous connectors, not asyncio; throughput is bounded by
  `PIPELINE_MAX_WORKERS` and each vendor's rate bucket.
- `src/modules/prompt_tracking/scheduler.py` — intervals are elapsed-time
  based (`daily` = 24h after the last run), not calendar-anchored ("every day at
  06:00"). Anchor the first run with Task Scheduler / cron if wall-clock timing
  matters. `monthly` is 30 days.
- `src/modules/prompt_tracking/mentions.py` — mention detection is exact,
  word-bounded matching on brand, aliases and competitor names. No fuzzy or
  possessive handling ("GEP's" matches; "G.E.P." does not) and no sentiment.
  Competitor terms derived from domain labels can miss brands whose domain
  differs from their name (e.g. `ariba.com` vs "SAP Ariba"); set
  `competitor_names` for those.
- `src/modules/prompt_tracking/report.py` — the JSON dataset is written per run
  and not merged across runs; the Prompt Atlas page reads the SQLite export
  instead (live via the control plane, or `scripts/export_dashboard.py`).
- `docs/prompt-atlas.html` — shows citation and mention rates, snippets and
  cited domains, but not the per-link citation list, consulted URLs or organic
  ranks that the export now carries; the control-plane Results tab does.
- `src/modules/prompt_tracking/sentiment.py` — sentiment is scored by an LLM judge
  (cycle 0018, ADR 0021) on the sentences that name the client or a competitor;
  English-first, no translation, no narrative trend over time, no re-scoring of
  history when the rubric version changes (older rows count as unscored), and
  nothing acts on it automatically. Without `ANTHROPIC_API_KEY` the step is
  skipped and the Overview says so. The Atlas share-of-voice view does not yet
  split mentions by context; the Inspection Drawer and the API do.
- `src/modules/control_plane/` — per-project owner credentials (cycle 0016, ADR
  0019) separate readers from the one person who may change a project, but this
  is access control between colleagues behind a shared login, **not tenant
  isolation**: every reader sees every project's data, anyone who can reach the
  app may create a project, projects created without a credential (and every
  project older than cycle 0016) stay open until claimed, there is no password
  reset (only the optional `PROJECT_ADMIN_PASSWORD`), and the `/legacy` page
  cannot unlock a protected project. HTTP Basic auth (cycle 0015)
  covers every route but `/api/health` once `CONTROL_PLANE_USER`/`_PASSWORD`
  are set, and production refuses to boot without them; **without them the
  app is open**, so local runs still rely on the loopback bind. No per-IP
  inbound rate limiting — only the bounded job queue (50 waiting → 429).
  Single replica by design: job state is in memory, the store is one SQLite
  volume, the spend ceilings are per process.
- `src/core/logger.py` — no redaction filter. SerpApi and Semrush send their
  keys as query-string parameters; the designed error path logs only a body
  excerpt, but a URL reaching a log line would carry the key. Scrub
  `api_key=`/`key=` before any log sink that leaves the box.
- `src/core/guardrails.py` — `BudgetedApprovalProvider` compares its cap with
  `ToolMetadata.estimated_cost_usd`, which for the pipeline is a nominal $0.01,
  not the projected spend `describe_invocation` computes. Any non-zero
  `UNATTENDED_SPEND_CAP_USD` therefore approves runs of any size. Not on the
  deployed path (`--approve-spend` is used), but real.
- `src/modules/control_plane/store.py` — `DELETE` routes hard-delete with no
  confirmation or soft-delete column; history is orphaned (prompt ids carry
  no project component). Auth closes the anonymous case, not the operator one.
- `src/modules/control_plane/jobs.py` — job state (queue, progress, outcome)
  is in memory; a server restart forgets queued jobs and their progress. The
  `runs` table remains the durable record. No cancellation: a queued or running
  job cannot be stopped from the UI (the call cap and budget ceiling still
  bound it). Progress is polled (1 s) rather than pushed. The waiting queue is
  bounded at 50 (cycle 0015); the session ceiling `MAX_SESSION_SPEND_USD` still
  resets on restart, but `DAILY_SPEND_CAP_USD` is read back from the ledger
  and does not.
- `src/modules/prompt_tracking/pipeline.py` — progress is reported per finished
  prompt × platform check, not per engine call, so a single slow check shows no
  movement until it completes.
- `src/modules/control_plane/insights.py` — action rules are thresholds
  (mention ≥ 40 % and cited ≤ 10 %, competitor share ≥ 30 %, third-party source
  share ≥ 30 %, drop ≥ 20 points, freshness gap > 365 days); no learning from
  outcomes yet. Domain classes are a hand-kept list (`_AGGREGATORS`, `_FORUMS`,
  …) — a review site not on it is classed `publisher` and does not count toward
  earned placement. Samples recorded before cycle 0011 have empty
  fan-out/claims/snippets, so cards over them are sparser.
- `src/integrations/openai_search.py` — claim spans are computed on the joined
  text before the final strip; with leading whitespace the offsets shift by
  that amount (sentence text is exact regardless).
- `src/modules/control_plane/positioning.py` — consolidated positions live in
  the control plane only; Prompt Atlas still shows per-run snapshots. The
  window counts full crawls, not calendar days; a crawl that ran nothing
  (nothing due) is not recorded and does not count.
- `src/modules/control_plane/planner.py` — intervals are elapsed-time per
  (prompt, platform); no calendar anchoring ("every Monday 06:00").
- `src/modules/control_plane/store.py` — `prompt_id` is minted from
  `(lob, prompt_text)` and then frozen (ADR 0016), so it has no project
  component. Two projects on the same line of business still produce the same
  id for the same prompt text and **share one history**; `runner.results` reads
  snapshots globally by `prompt_id`, so each would show the other's samples.
  `PromptDetail.shared_lob_projects` names the other projects so the UI can warn,
  but nothing prevents the merge. Deleting a prompt also keeps its rows, so
  re-adding the same text in the same LOB resurrects the old series.
- `src/modules/prompt_tracking/schemas.py` — `CitationSnapshot.client_cited` is a
  **majority verdict** (`client_citation_rate >= 0.5`), not "cited at all". 482
  snapshots in the current store hold a real `client_best_rank` while storing
  `client_cited = 0`. `PromptEngineDetail` exposes `cited_samples` / `ok_samples`
  and a `cited_in_minority` flag; the React UI's `promptView.ts` still derives
  `linkedOn` from `client_cited` alone and renders those as absent.
- `src/modules/control_plane/runner.py` — `prompt_detail` issues one `history`
  call per platform plus a `velocity` call that re-reads the same series. Fine
  for one prompt on demand; do not call it in a loop over a project.
- `src/modules/control_plane/insights.py` — under `prompt_id` scope, action
  cards keep their project-wide ids (`_action_id` has no prompt component), so a
  scoped card and the project card for the same (subtopic × engine) cluster
  **share analyst state**. Intended — same prescription — but `impact_score` is
  not comparable across scopes. `freshness` cards almost never fire for one
  prompt (both medians are usually `None`). `EngineHealth.prompts`,
  `FanoutQuery.prompts` and `PageInventory.prompts` are always 1 under scope.
- `src/modules/prompt_tracking/costing.py` — per-prompt spend is **direct engine
  calls only**. Harvest (Semrush), keyword rank and redirect resolution are
  recorded with no `prompt_id` and reported as `unattributed_*` beside the
  figure, never divided. A prompt's true share of run cost is therefore unknown.
  `/api/costs` also narrows by LOB, not project (`app.py`), so two projects on
  one LOB share a cost figure.
- `src/modules/prompt_tracking/audit.py` — adaptive early-stop uses agreement
  on *client cited or not*; it does not test agreement on rank position.
- `src/modules/prompt_tracking/time_series_db.py` — single-tenant SQLite. No
  migrations framework; schema changes require a manual migration.
- `src/integrations/url_resolver.py` — `PinnedTransport` pins to the first
  resolved address only; no retry across the other addresses.
- `src/integrations/gemini_search.py` — redirect resolution is opt-in
  (`--resolve-redirects`). Without it Gemini citations whose payload lacks
  `web.domain` are attributed by `title` heuristics and flagged `resolved=False`.
- `src/integrations/semrush.py` — unit costs per row (40/10/40) are declared
  constants from the vendor price list and are not verified against the live
  `countapiunits` balance endpoint.
- `src/core/config.py` — per-call `COST_*` estimates are still operator-set
  constants at reservation time. The usage ledger (cycle 0009) records the
  vendor-reported or modelled cost per call and proposes new values; the
  operator copies them into `.env`. Live charging of actual cost is not done.
- `src/integrations/pricing.py` — list prices are hand-maintained and dated;
  unknown models borrow their family card. OpenAI and Gemini do not report
  cost per response, so their "actual" is modelled until the operator checks
  the vendor invoice against the ledger totals.
- `src/integrations/usage.py` — ledger rows tagged `backfill` for calls made
  before the ledger existed carry estimates (or saved vendor costs) and notes;
  one Perplexity probe that timed out client-side has unknown billing.
- `src/integrations/gemini_search.py` — the operator's Google AI Studio project
  reports `RESOURCE_EXHAUSTED` (prepaid credits depleted, 2026-09-17); Gemini
  samples fail until billing is topped up. The failure text is now in the log.
- `src/modules/control_plane/app.py` — the per-project model list (added by a
  parallel session) still offers retired Perplexity names and a Gemini model
  under the Perplexity engine; retired names are mapped to `perplexity/sonar`,
  but a third-party model there would not measure Perplexity.
- Snapshots recorded on 2026-09-17 before cycle 0008 under-report citations for
  ChatGPT Search, Perplexity and Google AI Overview (ADR 0011). History is
  append-only; they are not rewritten.
- `.agents/rules/coding_standards.md` §9 names `AsyncTokenBucket.from_crawl_delay()`;
  the codebase is synchronous and provides `TokenBucket.from_crawl_delay()`
  instead. Same guarantee, sync API.
- `src/core/base_tool.py` — `run()` returns `ToolResult[BaseModel]`, so
  `model_dump_json()` on a result serialises `data` as `{}` unless callers pass
  `serialize_as_any=True` (the CLI does). Returning `ToolResult[OutputT]` would
  fix every consumer.
- `src/core/retry.py` — `retry_policy()` reads `get_settings()` for the default
  attempt count rather than injected `Settings`; `BaseAPIClient.call()` now
  passes `max_attempts` explicitly, but other callers of `with_retries()` still
  see global settings.
- No live integration test suite (`@pytest.mark.integration`) yet; every engine
  payload shape in tests is a fixture modelled on vendor docs, not a recording.
  A manual live check script exists in the operator's scratch area only; cycle
  0008 showed fixtures alone missed four real faults.

- `src/core/locale.py` — one market per project (ADR 0023). Several locales
  inside one project are not possible: every stored row is keyed by
  `(prompt_id, run_id, engine)`, so a second market is a second project, with a
  second crawl's spend.
- `src/integrations/gemini_search.py` — Gemini cannot be localised. The
  Developer API's `google_search` tool takes an empty object and has no
  location field, so a Gemini sample follows the billing account's country
  whatever the project's locale says. `Engine.honours_locale` is false for it
  and the UI badge says so.
- `src/integrations/perplexity.py` — `user_location` is documented by
  Perplexity as a hint that steers results, not a guarantee. A Perplexity
  sample is labelled with the requested market, never a verified one.
- `src/core/locale.py` — `serp_location` is stored verbatim because SerpApi
  rejects names outside its own database. Nothing derives a canonical location
  string from `city`, and an unknown string fails in the connector, not in
  validation.
- Device remains tracker-wide (`SERP_DEVICE`); mobile versus desktop is not
  part of the project's market and would double every crawl.
- A locale sets `hl`, not the prompts. A French market needs prompts authored
  in French; `src/modules/prompt_tracking/prompt_generator.py` writes English.

- `src/modules/alerting/triggers.py` — the `spend` and `crawl_failed` rules are
  defined and selectable but nothing raises them yet; they need the usage
  ledger and the run outcome wired into the alerting phase. A project that
  ticks them today hears nothing.
- `src/modules/reporting/` — reports are generated on request only. There is no
  schedule, so "send the client a PDF on the 1st" is still a human action.
- `src/modules/reporting/facts.py` — `show_spend` prints the project's whole
  tracked vendor spend, not the spend of the crawls in the reported window: the
  usage ledger is not keyed by consolidation.
- `src/modules/reporting/pdf.py` — the report is English only whatever the
  project's locale says. (The missing trend chart was closed in cycle 0033.)
- `src/modules/alerting/triggers.py` — the citation-drop rule deliberately
  misses real drops in small windows: it needs ten answered samples a side and
  non-overlapping 95% intervals. Quiet by design (ADR 0024).
- `src/integrations/email_send.py` — SMTP only, one message per call, no
  bounce handling and no unsubscribe: alerts and reports go to addresses an
  operator typed, not to a list.
- `ui/public/mockServiceWorker.js` is absent, so `VITE_MOCK=1` in a browser
  cannot register MSW; the node-side test server is unaffected.
- No `conftest.py` socket guard: "every external call is mocked" is a
  convention. Cycle 0021 found one test that really posted to Slack.

## Closed

- (cycle 0039) The Brand performance tab listed no priorities and gave no
  advice. Gaps are now counted from the tab's tables and ranked inside four
  sections, and a capped pass has the report model write a card a gap from
  numbered facts, checked in code (`brand/priorities.py`, `brand/advice.py`,
  ADR 0042).
- (cycle 0038) The Brand performance tab had no themes in what answers say
  about a brand. A capped pass has the judge model name the themes and file the
  stored phrases; counts and quotes are read from stored sentences
  (`brand/theme_sorter.py`, `brand/themes.py`, ADR 0041).
- (cycle 0033) With a pale brand colour the executive PDF's titles and headline
  numbers were unreadable, on white pages and on the cover band. On white they
  fall back to dark ink below 3:1 contrast (`branding.ink_on_paper`); on the
  cover the tiles take the band's own contrasting ink.
- (cycle 0033) The executive PDF's table headings were near-black on the brand
  colour, unreadable on a dark one. `pdf._table` sets them in black or white,
  whichever reads (`contrasting_ink`).
- (cycle 0033) The SCIEX data workbook did not open in Excel (0x800A03EC).
  Two highlighted names with only a space between them left a rich-text run of
  whitespace, which openpyxl writes without `xml:space="preserve"` and Excel
  refuses. `workbook.highlight` joins it to the highlighted run beside it. The
  SCIEX and Flynn's data workbooks were rebuilt and opened in Excel.
- (cycle 0033) With no consolidated window the executive PDF printed 0% in its
  tiles, headline and platform table. `Kpi.value` is None when nothing was
  measured and prints as "Not measured"; a platform with no answer has no
  verdict; no model is paid to write about an unmeasured window.
- (cycle 0033) The executive PDF had no trend across consolidations. It now
  draws the cited rate window by window, from up to twelve consolidations
  (`FactSheet.trend`, `pdf_charts.trend_chart`), and five more charts from the
  fact sheet (ADR 0036).
- (cycle 0033) The Atlas for one line of business labelled other clients'
  sites as the brand's own ("flynns.com (you)" on SCIEX): `atlas_data` took
  brand and rival domains from every project. It now reads only the projects
  on that line of business.
- (cycle 0033) The Atlas listed four platforms whatever its dataset held, so
  AI Mode and Copilot answers were never shown. It lists the platforms
  present (`AtlasIndex.engines`).
- (cycle 0033) The data workbook's labels used the longest brand term, a
  product name for a client with aliases ("GEP SMART cited"), and which term
  won could differ between two builds. The brand's own name leads now and
  `ClientProfile.brand_terms()` orders equal-length terms.
- (cycle 0033) The Crawler logs page linked to `/actions?type=…`, which the
  Actions page ignored. The Actions page now opens the group the link names.
- (cycle 0033) Platform order and colour were written out three times on the
  Python side (fact sheet, PDF charts, workbook charts). One table now:
  `src/core/platform_style.py`, held to the app's by a test.
- (cycle 0033) The UI had charts on the Atlas only (ADR 0015). Every report
  page now opens on a dashboard built from the payload it already loads
  (ADR 0036).
- (cycle 0032) The research workbook read `prompts.search_volume` and summed a
  shared keyword once per prompt, so it could not show a figure kept in
  `keyword_volumes`. `scripts/research.py` now resolves each prompt through
  `enrichment.keywords.resolve` in the project's Semrush database, and
  `matrix.topic_rows` counts a keyword once per topic (ADR 0035).
- (cycle 0030) The mention matcher missed typographic apostrophes, so a brand
  listed as `Flynn's` was not found where an engine printed `Flynn’s` —
  `mentions.term_regex` (ADR 0033). Stored rows were recomputed on 2026-12-28
  for the one project with an apostrophe in its terms (Flynn's: 23 answer rows,
  17 snapshots; ChatGPT 9 -> 16 answers naming the client), after proving the old
  matcher reproduced all 296 stored answers exactly. Old values are kept in
  `data/backups/flynns_mentions_before_2026-12-28.json`.
- (cycle 0014) `earned_placement` cards showed shares above 100% (338% on the
  demo project) because per-domain answer shares were summed, and the same sum
  inflated the impact score so those cards outranked everything — the share is
  now the fraction of cited sources that are third-party, and the impact is
  scaled by the gap to target like every other card.
- (cycle 0003) No circuit breaker — `src/core/circuit_breaker.py`, wired into
  `BaseAPIClient.call()`.
- (cycle 0003) Runs sequential, no scheduler — thread pool in `pipeline.py`,
  `scheduler.py` + `schedule` CLI subcommands.
- (cycle 0011) Responses were discarded beyond citations and a 300-char excerpt;
  nothing turned measurement into action — capture-everything connectors,
  `insights.py`, action cards with outcomes (ADR 0014).
- (cycle 0009) No per-call volume or cost record; estimates could not be
  corrected from evidence — `api_calls` ledger, `costing.py`, CLI `costs`,
  `/api/costs`, Costs tab (ADR 0012).
- (cycle 0008) Structured log fields (`extra=`) were silently dropped by the
  logger adapter — `_MergingAdapter` in `core/logger.py`.
- (cycle 0008) ChatGPT/Perplexity samples answered without searching; Google
  AI Overview inline sources ignored — ADR 0011.
- (cycle 0007) Prompt Atlas showed only the citation rate and read a stale
  file — `atlas_export.py` served live by the control plane; mention rate
  beside citation rate in every engine cell, tile and engine table.
- (cycle 0006) Control-plane runs blocked the HTTP request with no progress —
  `jobs.py` background worker, `PipelineProgress`/`RunProgress`, progress bar
  and completion notifications in the UI (ADR 0010).

- `src/integrations/openrouter.py` — on the OpenRouter route (ADR 0026) replies
  are normalised to text plus citations: consulted-but-not-cited pages, fan-out
  queries and source dates are not captured, so read-but-rejected and freshness
  cards stay quiet for platforms on that route. ChatGPT there runs
  `openai/gpt-5-mini` (gpt-4o-mini has no native search on OpenRouter), no
  locale is sent, and one breaker covers all three platforms. Whether
  gpt-5-mini and Gemini return citation annotations through OpenRouter was not
  yet measured at the time of writing.
