# Architecture — RankUno Prompt Engine

> Status: current, verified state of the code (Step 8 rule: nothing aspirational).
> Decisions with alternatives live in `docs/adr/`. Unimplemented-but-plausible
> items live in `docs/KNOWN_GAPS.md`.

## 1. Dependency direction

```
src/modules/control_plane ──▶ src/modules/crawler_logs ──▶ src/modules/prompt_tracking ──▶ src/integrations ──▶ src/core
```

`core` imports nothing from the other two; `integrations` never imports `modules`.
`research` and `enrichment` sit beside `prompt_tracking`: they import it,
`integrations` and `core`, and nothing above. `reporting` reads both. `brand`
reads `reporting` and `research`, and nothing imports it but `control_plane`.
Inside `modules`, `crawler_logs` may import `prompt_tracking` (it reads
`TimeSeriesDB`) and never `control_plane`; `control_plane` is the only package
that imports everything.

## 2. Layers

### core (domain-agnostic)

| Module | Role |
| :-- | :-- |
| `schemas.py` | `StrictModel` (`extra="forbid"`, `validate_assignment=True`), `RiskClass`, `ApprovalMode`, `ExecutionStatus`, `ToolMetadata`, `ToolResult` |
| `config.py` | `Settings` singleton; the only `os.environ` reader; credentials as `SecretStr` |
| `logger.py` | JSON audit logging to stderr and `AUDIT_LOG_PATH`, trace ids |
| `errors.py` | `RankunoError` hierarchy incl. `UnsafeUrlError`, `UpstreamClientError` |
| `guardrails.py` | Deny-by-default HITL engine; providers: deny, callback, auto (dev only), **budgeted** |
| `rate_limiter.py` | `TokenBucket` (incl. `from_crawl_delay`), `RateLimiterRegistry`, `CostLedger` |
| `retry.py` | tenacity policy; retries `IntegrationError`, never `UpstreamClientError` |
| `circuit_breaker.py` | `CircuitBreaker` (closed → open → half-open) and registry; only transient failures trip it |
| `base_tool.py` | validate → guardrail → rate-limit → charge → execute → validate → audit |
| `registry.py` | explicit tool catalogue |
| `url_safety.py` | `UrlSafetyPolicy.validate()` → `SafeUrl` with resolved IPs (SSRF guard) |
| `robots.py` | `RobotsRules` over stdlib `RobotFileParser`; fail-closed when unavailable |
| `domains.py` | `normalize_domain`, `registrable_domain`, `domain_matches` |
| `platform_style.py` | The one table of platform order and colour for everything Python draws; held to the app's `ENGINE_ORDER` and `ENGINE_COLOR` by a test (ADR 0036) |
| `xlsx_charts.py` | Native Excel charts for the workbooks (openpyxl): `bar_chart`, `doughnut_chart`, role colours |

### integrations (all subclass `BaseAPIClient`)

| Module | Vendor call | Returns |
| :-- | :-- | :-- |
| `base_client.py` | — | `BaseAPIClient`: shared per-vendor rate bucket **and circuit breaker**, retry wrapper, audit log; `available` is False while the breaker is open; re-raises `IntegrationError`/`UpstreamClientError` unwrapped |
| `http.py` | shared `httpx` client factory, `PinnedTransport` (host→resolved IP, SNI kept), status→error mapping | — |
| `schemas.py` | — | `Engine`, `Citation`, `EngineAnswer`, `KeywordRecord`, `KeywordSource`, `SerpSnapshot` |
| `semrush.py` | `GET api.semrush.com/?type=phrase_*` and `type=domain_rank`, each with an optional regional `database` | `list[KeywordRecord]`, `DomainRecord`; per-run unit ceiling; in-band `ERROR` bodies handled; a domain row it cannot read is an error, not a zero |
| `openai_search.py` | `POST /v1/responses` with `tools=[{"type":"web_search", "user_location": ...}]` | `EngineAnswer`; citations = `url_citation` annotations by `start_index` |
| `perplexity.py` | `POST /v1/responses` (Agent API), model `perplexity/sonar`, `web_search` tool forced with `user_location`, 120 s timeout | `EngineAnswer`; sources from the `search_results` output item, ordered by `[n]` markers when present |
| `gemini_search.py` | `POST models/{model}:generateContent` with `google_search` tool, key in header | `EngineAnswer`; `resolved=False` for unresolved redirect links |
| `serp_api.py` | `GET search.json?engine=google` (+ `google_ai_overview` with `page_token`); `gl`/`hl`/`location` from the project locale, `device` fixed | `SerpSnapshot` (AI Overview + `organic_results`) / `EngineAnswer`; `search_and_ask()` returns both from one call |
| `serp_ai_mode.py` | `GET search.json?engine=google_ai_mode`, same key, quota and breaker as `serp_api.py` | `EngineAnswer`; no organic ranking; `resolved=False` for opaque Google links |
| `copilot.py` | `GET api.api.sh/copilot/v1/ask` with `country` | `EngineAnswer`; third-party route, no fan-out queries |
| `url_resolver.py` | HEAD per redirect hop, pinned transport, robots per host | `ResolvedUrl` |
| `slack.py` | `POST` to an incoming webhook, host pinned to `hooks.slack.com` | — (alert delivery; the URL is a credential and is never logged) |
| `email_send.py` | SMTP + STARTTLS via stdlib, not HTTP, so not a `BaseAPIClient` | — (report delivery and alerts; recipients masked in every log line) |

The market a crawl runs from is one `Locale` (`src/core/locale.py`), held on
the project and frozen once it has crawled (ADR 0023). The value object emits
each vendor's own shape; `Engine.honours_locale` records that Gemini's
Developer API has no location field at all, so a Gemini sample follows the
billing account's country. A project without a locale uses `SERP_GL`,
`SERP_HL` and `SERP_LOCATION` as before.

### modules/reporting and modules/alerting

```
InsightsView + PositionsView ─▶ reporting/facts.build_fact_sheet()   (pure)
                             ─▶ reporting/narrative.compose()        (one model call, fact-checked)
                             ─▶ reporting/pdf.render()               (ReportLab)
                             ─▶ reporting/store + worker             (row, file, optional email)

ProjectRunner.run() ─▶ (phase "alerting") ─▶ alerting/triggers.evaluate()   (pure)
                                          ─▶ alerting/dispatch             (rule, cooldown, daily cap)
                                          ─▶ integrations/slack | email_send
```

Executive reports (ADR 0024) state only what `FactSheet` contains; the model
sees that object and nothing else, and every number it writes back is checked
against it. Alert rules are pure functions over two consolidation windows, and
the headline rule fires only when the 95% intervals do not overlap. Alert
destinations live in their own table because the project payload is world
readable (ADR 0019): a Slack webhook is a credential and a recipient list is
personal data, so the API returns masked hints only.

### modules/prompt_tracking

```
PipelineInput ─▶ PromptTrackerPipeline (BaseTool, FINANCIAL)
   1 harvest      SemrushClient.phrase_all / phrase_questions   → volumes, questions
                  (skipped when generate_prompts=False: custom prompts only)
   2 generate     PromptGenerator.from_keywords (questions + stage templates)
                  PromptGenerator.from_custom (analyst prompts; gate advisory)
   3 gate         IntentClassifier (L1 reject, L2 score, L3 gate)
   4 select       select_master_set (10 branded + 10 non-branded) + every custom prompt
   5 audit        ThreadPoolExecutor(PIPELINE_MAX_WORKERS) over (prompt × engine):
                    audit.audit_engine — RunPlan.reserve() (call cap + CostLedger) per sample,
                    adaptive early-stop at consensus, breaker-aware, partial outcome on stop
                  snapshot reuse (REUSE_WITHIN_HOURS) bypasses the call entirely
                  Google samples also → build_organic_snapshot(PROMPT)   [no extra call]
                  per distinct seed keyword: SerpApiClient.search → (KEYWORD) [1 call, cached]
   5b analyse     citations.build_snapshot: domains, ranks, full citation links (best
                  position per URL), client URLs, consulted URLs;
                  mentions.detect_mentions: word-bounded brand/alias/competitor matches
                  with the containing sentence (runs on the answer, never on the prompt)
   6 persist      TimeSeriesDB.upsert_prompt / record_snapshot / record_samples /
                  record_organic / record_run; assembly.model_shifts vs previous run
   7 report       assembly.build_record → write_master_sheet (CSV) +
                  write_ui_dataset (JSON, one row per prompt × engine) → TrackerRunSummary
```

Scheduling (`scheduler.py`): `TrackingJob` (client, prompts, engines, interval)
loaded from a jobs file; `Scheduler.run_due()` compares each job's stored
`last_run_at` with its interval and runs what is due through the same
`PromptTrackerPipeline`; `daemon()` polls. State lives in the `jobs` table.

Key contracts: `ClientProfile` (incl. `competitor_names`), `CustomPrompt`,
`PromptCandidate`, `CitationSnapshot` (rates over N samples, best/mean rank,
competitor best ranks, `citation_links`, `client_urls`, `consulted_urls`,
`mention_rate`, `mention_snippets`, `competitor_mentions`, `response_ids`),
`AnswerSample` (one raw answer with links and mentions), `MentionSnippet`,
`OrganicRankSnapshot`
(`RankQueryKind.PROMPT` or `KEYWORD`; best client position across samples,
ranking URL, top-10 domains, competitor positions, device), `MasterPromptRecord`,
`VelocityReport`, `OrganicVelocityReport`, `TrackerRunSummary`. Enums are UPPER
(`SearchIntent`, `DecisionStage`, `PromptType`, `Verdict`, `Engine`, `RankQueryKind`).

Keyword-rank lookups need the real `SerpApiClient`; it is built lazily even when
`GOOGLE_AI_OVERVIEW` is not among the audited engines. An injected stand-in for
that engine (tests) causes the lookup to be skipped, not faked.


### modules/control_plane (UI + API)

```
browser (static/index.html) ──▶ FastAPI app.py ──▶ ProjectStore (projects, project_prompts)
   │ polls /api/jobs/{id}                    ├──▶ JobManager: POST run → RunJob (202), one
   │ every 1 s while active                  │      worker thread, dedupe of identical
   │                                         │      active requests, in-memory history
   │                                         └──▶ ProjectRunner
                                                    planner.due_items: newest snapshot per
                                                      (prompt, platform) older than effective
                                                      interval?  → DueItem[]
                                                    planner.batches: group by (platforms, samples),
                                                      important first
                                                    each batch → PipelineInput(custom_prompts=…)
                                                      → PromptTrackerPipeline(progress=cb)
                                                      PipelineProgress events (per prompt×platform
                                                      check) folded into RunProgress on the job
                                                    results: latest CitationSnapshot per
                                                      prompt × platform + organic ranks + due flags
```

`/docs/prompt-atlas.html` and `/reports/prompt-atlas-data.json` are served by the
same app; the data document is built on each request by
`prompt_tracking/atlas_export.py` (also behind `scripts/export_dashboard.py`).

Contracts: `Project` (client, engines, interval, samples, generation, caps),
`TrackedPrompt` (verbatim text, keyword, subtopic, `important`, `enabled`,
optional `interval`/`engines`/`samples_per_engine` overrides), `RunRequest`
(force, prompt ids, engines), `RunOutcome`, `PromptResult`, `RunJob`
(state queued|running|finished|failed, `RunProgress`, outcome, error). Server:
`python -m src.modules.control_plane [--poll-minutes N] [--approve-spend]`; the
poller queues jobs through the same `JobManager` as the UI.
FastAPI and uvicorn are the `ui` extra; the engine installs without them.

### Capture-everything and insights (cycle 0011)

```
connectors ──▶ EngineAnswer{answer_text, search_queries, citation_claims, source_snippets}
   OpenAI: action.query/queries, url_citation indices → sentence_at()
   Perplexity: search_results.queries, results[].snippet/date, [n] markers → sentences_with_marker()
   Gemini: webSearchQueries, groundingSupports segments → chunk URIs
   SerpApi: AIO block text per inline link, related_searches, organic title/snippet, PAA
assembly.answer_samples ──▶ answer_samples(+answer_text, search_queries, citation_claims, source_snippets)
organic.build_organic_snapshot ──▶ organic_snapshots(+organic_results, paa_questions, related_searches)
control_plane/insights.InsightEngine.build(project, prompts)
   ← PositionStore.positions()/compute(), TimeSeriesDB.samples_for(), prompt_records(), organic_history()
   → InsightsView{basis, health, changes, actions, fanout, claims, trust_profile,
                  read_but_rejected, winning_pages, client_pages, placement, freshness}
control_plane/actions.ActionStateStore ── action_states (status, owner, note, baseline)
routes: GET /api/projects/{id}/insights · PUT /api/projects/{id}/actions/{id} · GET /api/projects/{id}/samples
```

### Per-prompt detail (cycle 0012)

`prompt_id` is minted from `(lob, prompt_text)` at creation and then **frozen**:
editing the text or renaming the LOB keeps it, so the series behind a prompt
survives (ADR 0016). The UI routes on `TrackedPrompt.id`; `prompt_id` is only the
history join key.

```
ProjectRunner.prompt_detail(project_id, tracked_id)
   ← TimeSeriesDB.history()/velocity()      per platform, newest first
   ← TimeSeriesDB.organic_history()/organic_velocity()   PROMPT and KEYWORD
   ← TimeSeriesDB.sample_run_ids()          the prompt's own runs, not the project's crawls
   ← TimeSeriesDB.capture_coverage()        which rich layers exist, counted in SQL
   ← PositionStore.positions_for_prompt()   one join across every consolidation
   → PromptDetail{result, engines[PromptEngineDetail], organic_*, run_ids,
                  positions, content_gap, capture, shared_lob_projects}

EngineStatus: has_data | asked_failed | never_asked | not_configured
   a failed call writes a snapshot row and no sample row, so failure is read
   from snapshots.failed_samples — never from a missing sample
PromptEngineDetail carries cited_samples/ok_samples and cited_in_minority because
   CitationSnapshot.client_cited is a >=50% majority verdict, not "cited at all"
insights are NOT assembled here — see the prompt scope below

routes: GET /api/projects/{id}/prompts/{tracked_id} · …/detail
        GET /api/projects/{id}/samples?prompt_id=&engine=&run_id=&limit=  (project-scoped)
```

### Prompt scope (cycle 0013)

```
GET /api/projects/{id}/insights?prompt_id=
   InsightEngine.build(prompt_id=)  — scope applied at the TOP, before aggregation:
      prompts   → the one TrackedPrompt (KeyError → 404 if not tracked)
      positions → _scoped(view.positions), previous likewise
      then _load_samples, clusters, _domain_share, claims dedup and every
      [:50]/[:200]/[:500] cap operate on the scoped set unchanged
   basis.crawls / low_confidence stay window-level; basis.samples is the prompt's
   action-card ids unchanged → scoped and project cards share analyst state

GET /api/costs?project_id=&prompt_id=
   UsageLedger.calls(prompt_id=)  — engine samples only (set in audit.py's usage_context)
   CostReport.attribution = "direct_engine_calls"
   CostReport.unattributed_calls / _actual_usd = null-prompt rows in the same runs
   (harvest, keyword rank, redirects) — reported beside, never amortised

why server-side: client-side filtering of the unscoped view loses rows to the
   project-wide caps and to the claims dedup key (sentence, url, engine), which
   has no prompt component. Both proven in test_insights.py.

UI: docs/UI_SCOPE_BRIEF.md — selector in the project header, ?scope=<tracked_id>,
   project tabs only; Atlas/Trends/Costs untouched.
```

### Consolidation window (positioning)

```
ProjectRunner.run() ─▶ PositionStore.record_project_run()   (one row per crawl, full or partial)
   full crawls since last consolidation >= project.consolidation_runs
      └─▶ PositionStore.consolidate(window=N): snapshots + answer_samples + organic
            by run id ─▶ aggregate_position() per prompt x platform ─▶ consolidations/positions
            each rate carries a 95% Wilson band (src/core/stats.py, ADR 0020)
   after the crawl's samples are stored, before consolidation (ADR 0021):
      runner phase `judging` ─▶ prompt_tracking/sentiment.judge_samples()
        mention sentences (+ neighbours) ─▶ integrations/anthropic_judge (Claude Haiku,
        temperature 0, JSON schema) ─▶ mention_judgements (polarity, attributes, model,
        rubric version); identical sentences reuse a stored verdict; failures = unscored
   GET /api/projects/{id}/insights adds `sentiment` (per engine x entity, negative share
      with band, attributes, worst quotes), `sentiment_coverage`, `mention_context`
      (container, position, sourced-via domain and class, list size) and the
      `negative_claim` action card. The insight engine still calls no vendor.
   analyst: POST /api/projects/{id}/consolidate {window_runs?, note}
   read:    GET /api/projects/{id}/positions[?consolidation_id]  → Results tab (consolidated view)
```

### Usage ledger and costing

```
BaseAPIClient.call() ──▶ UsageLedger.record(ApiCall)  (ok | error | refused, latency, estimate)
   connector.note_usage() ─▶ UsageLedger.update(...)  (model, tokens, searches, units,
                                                        vendor_cost_usd | modelled_cost_usd)
usage_context(source, run_id, prompt_id, engine)  — set by pipeline / audit / jobs / CLI /
   live_check; copied into pool threads by the pipeline
costing.build_cost_report() ──▶ per vendor / run / source + COST_* recommendations
   surfaces: CLI `costs`, GET /api/costs, control-plane Costs tab
```

`pricing.py` holds list prices per model (tokens) and per-search fees, used
only when the vendor does not report cost. Table: `api_calls` in the tracker
SQLite file.

## 3. Governance in the pipeline

- Tool is `RiskClass.FINANCIAL` with a nominal declared cost; actual per-call
  costs (settings `COST_*`) are charged to the shared `CostLedger` before each
  engine call. `BudgetExceededError` ends the audit early with a warning; records
  so far are persisted. `describe_invocation()` shows the projected total.
- Approval paths: `--approve-spend` (CLI callback) or `BudgetedApprovalProvider`
  when `UNATTENDED_SPEND_CAP_USD > 0`. Default is deny.
- Two spend ceilings (cycle 0015): `MAX_SESSION_SPEND_USD` on this process's
  reservations, and `DAILY_SPEND_CAP_USD` on actual spend since 00:00 UTC read
  back from the usage ledger (`CostLedger(spent_today=UsageLedger.spent_since)`),
  so a restart does not re-arm the budget. Semrush reports are reserved at their
  upper bound before the call and the unused part released after
  (`CostLedger.release`).
- Outbound fetches of engine-supplied URLs happen only in `RedirectResolver`,
  under `UrlSafetyPolicy` + pinned transport + robots.

### Serving it (ADR 0018)

`python -m src.modules.control_plane` binds `HOST:PORT` from settings (loopback
by default; a container sets `HOST=0.0.0.0` and the platform injects `PORT`).
With `CONTROL_PLANE_USER`/`_PASSWORD` set, `BasicAuthMiddleware`
(`control_plane/auth.py`) guards every request except `/api/health`; production
refuses to boot without them. `/api/health` probes the store and answers 503 if
it cannot. `JobManager` bounds the waiting queue (50 → 429). One `Dockerfile`
builds `ui/dist` with Node and installs the package *editable* so `REPO_ROOT`
stays under `/app`; `railway.json` pins one replica. Runbook:
`docs/DEPLOY_RAILWAY.md`.

### One key for the language models (ADR 0026)

`LLM_ROUTE` picks, per platform, the vendor's own connector or
`integrations/openrouter.py`: `auto` uses a vendor key when set and OpenRouter
otherwise, `openrouter` forces it, `direct` forbids it. ChatGPT, Perplexity and
Gemini are asked with the provider's native search through OpenRouter's
chat-completions endpoint; sentiment and the report narrative use the same
client for Claude. SerpApi and Semrush always use their own keys, and
`Settings.require()` never substitutes one key for another. OpenRouter's billed
cost is written to the ledger as the vendor cost.

### Who may change a project (ADR 0019)

The site login answers "may this browser reach the app"; on a shared deployment
everyone holds it. **Per-project owner credentials** answer "may this person change
this project": everyone reads every project, and only the holder of a project's
credential may edit it, change its prompts, run it, consolidate it, update its
action cards or delete it.

- Set at creation (`ProjectCreate.credentials`), or later from the project header.
  `control_plane/credentials.py` stores a salted scrypt digest in its own table,
  `project_credentials`; `Project.protected` and `Project.owner` are derived by a
  join on read and never stored in the payload.
- `control_plane/project_access.py`: `ProjectAccessGuard.require_write` is a
  dependency on every mutating `/api/projects/{id}` route. The credential travels
  as `X-Project-Authorization: Basic <owner:password>` (the `Authorization` header
  belongs to the site login). A refusal is **403** with `code` `project_locked` or
  `project_credentials_invalid`, never 401, which would make the browser drop the
  site login. Eight wrong guesses per project in five minutes answer 429.
- `GET /api/projects/{id}/access` reports what the presented credential may do;
  `PUT /api/projects/{id}/credentials` claims an open project or rotates the
  credential of a protected one.
- Projects without a credential stay open (stores older than this cycle have none).
  `PROJECT_ADMIN_PASSWORD` (optional, 16+ characters) is a recovery password that
  unlocks any project.
- UI: `ui/src/lib/projectAuth.ts` keeps the credential in `sessionStorage` per
  project; `api/client.ts` attaches it to writes, and on a 403 opens the unlock
  dialog (`app/ProjectUnlock.tsx`) and retries the write once.

### Prompt stability and the sampling policy (ADR 0025)

| Module | Role |
| :-- | :-- |
| `prompt_tracking/stability.py` | `classify(snapshots, window, min_crawls, now, max_age) -> StabilityReport`: pure; admits the newest crawls on the newest model with ≥ 2 successful samples, pools them, reads the Wilson band. `stable` (band excludes 50%, ≤ 1 verdict flip), `volatile` (straddles 50% or ≥ 2 flips), `failing` (no successful sample), `unknown`. Carries the analyst sentence, `score = 1 − coin_flip(rate)`, `flips`, `streak`. |
| `control_plane/sampling.py` | `plan(project, prompts, db, positions, settings, now, request, policy, classify_all) -> SamplingPlan`: applies the project's `sampling_policy` (`fixed` / `save` / `reallocate`) to every pair, builds `PairOverride`s (interval multiplier capped by `STRETCH_MAX` and `consolidation_runs`; boosted sample count granted most-volatile first within the calls saved this crawl plus the carry from earlier crawl records), calls `planner.due_items(overrides=…)`, and totals expected calls and cost against the fixed baseline (`SamplingSummary`). Starred, overridden, forced, selected, failing and just-unstretched pairs are exempt. |
| `control_plane/planner.py` | unchanged rule for "due", now with `overrides`; `DueItem.boosted` and a `batches()` that splits a prompt whose platforms carry different counts. |
| `control_plane/sampling_routes.py` | `GET /api/projects/{id}/sampling[?policy=]`: `SamplingView`, a read-only dry run with per-pair decisions and warnings. |
| `control_plane/runner.py` | one `plan()` per run, per `results()` call and per dry run; `RunOutcome.sampling`; the idle reason names the stretched pairs and the next due date; `PromptEngineDetail.stability`. |
| `control_plane/positioning.py` | `project_runs.sampling` (nullable JSON, idempotent migration), `recent_sampling()` for the carry. |
| `core/stats.py` | `coin_flip(rate)`, shared with the Overview's per-platform volatility. |

### Inbound crawler logs (ADR 0022) — `src/modules/crawler_logs`

| Module | Role |
| :-- | :-- |
| `bots.py` | `BotSpec` catalogue (name, token, vendor, purpose `training`/`index`/`live_fetch`, engine); one compiled alternation with token boundaries; `classify(ua)`, `spec_for`, `catalogue_out` |
| `normalise.py` | `url_key(host, path)` / `url_key_from_url(url)`: the one canonical key both sides of the join use (no scheme, `www.`, port, query, fragment, trailing slash or index file; path NFC + canonical quoting, case preserved); `url_key_ci` for near misses; `is_asset`, `is_sensitive` |
| `ranges.py` | `BotRanges` over the bundled `ranges.json` (OpenAI, Perplexity, Google, Apple lists with `creationTime`); `verify(vendor, ip) → bool \| None`, `vendor_of(ip)`, `snapshot()`; refreshed by `scripts/refresh_bot_ranges.py` (a `BaseAPIClient`, zero cost) |
| `parser.py` | streaming `iter_hits(chunks, stats)`: gzip by magic (multi-member), incremental UTF-8, format sniff; `combined` incl. vhost prefix, `X-Forwarded-For` at either end, IPv6, `\"`/`\xHH` escapes, absolute-URI and `-`/HTTP-0.9 request lines, CLF or ISO time in any offset; Cloudflare NDJSON/array with ns/µs/ms/s/RFC 3339 timestamps, `VerifiedBotCategory`, `SampleInterval`; caps on decompressed bytes and ratio (`PayloadTooLarge`); `ValueError` for unusable bodies, never echoing a line |
| `ingest.py` | `aggregate(hits, client_domains, ranges, stats)` → per `(day, bot, url_key)` counters, `verified` per vendor union (`None` when unverifiable), stealth per `(day, vendor)`, host and method filters, sensitive keys dropped, minute rounding for live-fetch bots, key cap |
| `store.py` | `CrawlerLogStore` in the tracker DB: `record_import` (one transaction, `DuplicateImport` on the same content per project), `imports` with overlaps, `winners` (per day: most parsed lines, then newest), `hits`, `stealth`, `delete_import`, `delete_project_data`, `purge(retention_days)` keeping import rows with `purged_at` |
| `funnel.py` | `build_view(...)`: samples for the project's prompts and engines in the window (`TimeSeriesDB.samples_since`), citations and consulted URLs keyed with `url_key_from_url`, per page `match` exact/near/none, blocked and redirected buckets, per-bot and per-day summaries with coverage, and `FetchedNotCited` rows (engine-mapped index/live-fetch bots, ≥ 3 ok fetches, engine ≥ 3 samples; never Googlebot or training bots) |
| `schemas.py` | `CrawlerImportResult` (with the `stored` sentence), `CrawlerImportRecord`, `BotSummary`, `CrawlerDay`, `FunnelPage`, `FetchedNotCited`, `CrawlerLogView`, `BotSpecOut`, `RangesSnapshot` |

Control plane side: `crawler_routes.py` registers the four routes (import
owner-only with JSON ≤ `CRAWLER_LOG_MAX_JSON_BYTES` or a raw body streamed to a
spooled temp file ≤ `CRAWLER_LOG_MAX_BYTES` decompressed, view, catalogue,
delete owner-only) and maps `DuplicateImport` → 409, `PayloadTooLarge` → 413;
`crawler_cards.py` turns `FetchedNotCited` rows into `fetched_not_cited` action
cards, fed to `InsightEngine` through its `extra_cards` hook so analyst state
applies. Purge runs at start-up and after every import. `delete_project` clears
the project's crawler data.

### Data workbooks (ADR 0029, ADR 0031) — `src/modules/reporting/workbook.py`

The analyst's artefact, beside the executive PDF and sharing its table, queue,
retention and download route (`kind` discriminates the row).

| Piece | Role |
| :-- | :-- |
| `resolve_runs(conn, lob, *, run_ids, date_from, date_to, limit)` | The scope. Explicit ids win, then a UTC-day window over `started_at`, then the newest run alone. Ids are checked against the database rather than trusted, so a caller cannot widen its scope past its own line of business |
| `collect(conn, lob, run_ids, *, collapse_identical)` | Every prompt x platform pair with its answers in capture order. A pair is emitted even when every answer failed, so a prompt never silently vanishes from a sheet whose rows a client counts. Byte-identical answers collapse to one observation |
| `build_rows(pairs, options, labels, *, pooled)` | `(rows, answer_rows, facts)`. **Rates pool the answers; percentages are never averaged** — a mean of ratios lets a half-failed capture move a headline number on its own. `facts` is the per-pair counts, so every sheet reads one set of numbers |
| `gap_category` / `gap_priority` | The four buckets (competitors win / both / client wins / neither), and this tool's own priority rule: commercial intent, winnability, organic proximity. Printed on the Method sheet because no rule could be recovered from the hand-built original |
| `_organic_ranks` / `_read_not_cited` / `_reasons` | The gap sheet's evidence: Google's position for the same wording from the same run, client pages an AI crawler read and no answer cited (**project-wide** — an access log does not say which question a bot was answering), and a note assembled only from what is in the workbook |
| `build_workbook(..., on_progress)` | Summary → Gap Analysis → \<Market\> → Answers → Method. `on_progress(percent, step)` fires once per stage, not per row |
| `workbook_csv` / `workbook_json` | The market sheet flat (with a BOM, or Excel reads UTF-8 as Windows-1252) and the per-pair counts. Both from the same `WorkbookResult`, never a second read of the database |

Control plane side: `workbook_inputs()` in `app.py` builds `WorkbookOptions`
from the **project record** — the structural fix for a hand-run export that
counted a brand on two of its five domains. `POST .../workbooks` is an owner
write (a workbook carries every captured answer verbatim); listing stays open
per ADR 0019. The download route takes a `DownloadFormat` enum checked against
the formats the row was asked for, and `ReportStore` builds every path from the
record's own id plus a suffix from a fixed tuple, sweeping all of them on delete
and purge.

### Competitor research (ADR 0033) — `src/modules/research`

Reads answers that are already stored. It captures nothing and asks the engines
nothing; the only spend is one judge-model call per answer not yet read.

```
stored answer_text ─▶ brands.discover_brands()   one call per unread answer, capped in dollars
                   ─▶ brands.read_reply()        keep a brand only if its spelling is in the text
                   ─▶ store.record()             brand_scans + brand_sightings
analyst ruling     ─▶ store.decide()             brand_decisions: rival | alias | ignored
stored answer_text ─▶ matrix.answer_facts()      exact matcher over client + configured + accepted
                   ─▶ matrix.prompt_rows / topic_rows / source_rows   one classify() for all three
                   ─▶ workbook.build_research_workbook()
```

| Piece | Role |
| :-- | :-- |
| `brands.discover_brands` | Skips answers already read under this model and rubric, copies identical text, stops before the call whose worst case would pass `BRAND_DISCOVERY_BUDGET_USD`, and stops after three vendor failures in a row. Returns rows; never raises |
| `brands.read_reply` | The guard. A returned name with no word-bounded spelling in the cleaned answer is dropped and counted. Ties each brand to the project's own names with the capture-time matcher's rule |
| `store.ResearchStore` | Three tables beside the tracker's. A failed reading never replaces a good one; a new reading replaces that answer's sightings |
| `matrix.classify(client, rival, answers)` | `open / missing / unique / weak / shared / strong` by counts, and `settled` only when the two 95% Wilson intervals do not overlap |
| `matrix.entities_for` | The client, configured competitors, then accepted brands, with aliases folded in. A pending brand is not an entity |
| `volume.ai_adjusted_volume` | Keyword search volume times the published platform ratio; `None`, not zero, when either is unknown |
| `service.build_view` / `run_discovery` | The one assembly every door uses |

**The model never supplies a count.** It proposes which names to look for; the
word-bounded matcher (`mentions.term_regex`, where an apostrophe matches any
apostrophe) counts them over the stored text. Accepting a rival therefore
applies to every stored answer at once and costs nothing.

### New prompts from stored pages (ADR 0035) — `src/modules/research/harvest.py`

Reads the Google pages already stored for a project's prompts. It fetches
nothing and calls no model, so the list is free and is recounted on every read.

```
organic_snapshots ─▶ TimeSeriesDB.organic_pages()   every stored page, both query kinds, every run
                  ─▶ harvest.from_pages()            "People also ask" + related searches
                  ─▶ harvest.prompt_candidates()     one row per wording; new | variant | tracked
analyst ruling    ─▶ store.decide_prompt()           prompt_decisions: track | dismissed
keyword_volumes   ─▶ scripts/research.py             volume on file, resolved in the project's market
                  ─▶ workbook "New prompts" sheet
```

| Piece | Role |
| :-- | :-- |
| `harvest.variant_key` | What two wordings of one question share: case, punctuation, word order, plurals, `-ing` and filler set aside. Synonyms are not folded. Also the key a ruling is stored under |
| `harvest.prompt_candidates` | Orders by the number of tracked prompts whose page showed the text. A count, not a score. Never drops a row: a brand named or a noise shape is a column |
| `harvest.known_brands` | Client, rivals, ignored brands, then pending ones. A pending name counts only on a spelling holding a word the tracked prompts never use |
| `store.decide_prompt` | `track` records that an analyst wants the prompt; adding it stays with the prompt import, where `prompt_id` is minted and the cost of later runs is decided |
| `scripts/research.py volumes` | Looks candidates up through enrichment's capped pass, behind `--approve-spend` |

The research package imports nothing from `src/modules/enrichment`; the script
passes resolved volumes in. `matrix.topic_rows` counts a keyword that several
prompts share once.

### Visibility overview and vendor figures (ADR 0034) — `src/modules/reporting/visibility.py`, `src/modules/enrichment`

One pass over the stored answers of a line of business in a period, read
through the workbook's own readers so a page and a sheet cannot disagree.

```
stored answers ─▶ workbook.collect()                 pairs of prompt x platform, identical repeats once
               ─▶ visibility._read_answer()          named (stored verdict or stored text), cited (host match)
brand tables   ─▶ visibility_inputs.load_enrichment  sightings, read answers, rulings        (ADR 0033)
vendor tables  ─▶ visibility_inputs.load_enrichment  keyword volumes, keyword rulings, domain traffic
               ─▶ enrichment.keywords.resolve()      prompt -> keyword: mapped | pipeline | prompt | seed
               ─▶ visibility.build_overview()        headline, platforms, topics, prompts, sources, pages, brands
GET /api/projects/{id}/visibility                    read-only, outside the owner guard

scripts/enrich.py volumes|traffic --approve-spend ─▶ enrichment.service ─▶ SemrushClient ─▶ enrichment.store
```

| Piece | Role |
| :-- | :-- |
| `visibility.build_overview` | Pure: a connection and an `Enrichment` in, `VisibilityOverview` out. Pooled counts with Wilson bands; performing / opportunity / open field; counters carry true totals when a table is cut at the row limit; `notes` lists what a reader must know before quoting a figure |
| `visibility._Volumes.total` | Demand behind a set of pairs with each keyword counted once (once per platform for AI-adjusted volume and audience) |
| `visibility_inputs.load_enrichment` | The one place that knows which tables an `Enrichment` is read from. Reads only |
| `enrichment.keywords.lookup_phrase` / `resolve` | A phrase as it would be typed; then the fixed order `mapped`, `pipeline`, `prompt`, `seed`, a later rule only once the earlier ones are known to hold nothing |
| `enrichment.store.EnrichmentStore` | `keyword_volumes`, `domain_traffic` (per regional database, with outcome `ok` or `no_data` and a fetch date) and `prompt_keywords`. `prompts.search_volume` is not written |
| `enrichment.service.enrich_volumes` / `enrich_traffic` | Unit cap checked before every lookup, stored answers reused inside the TTL, a failed lookup never stored, three failures in a row end the pass. Returns a `PassSummary`; a missing key raises |
| `enrichment.service.semrush_database` | The project locale's country as a Semrush database (`GB` is `uk`) |

**No figure is invented.** A volume nobody fetched is a dash, one the vendor
does not have is "no data", and neither is drawn as zero. AI-adjusted volume
and audience are labelled as models on the page, with the source of the ratios.

### Kinds of page cited, and sentiment on stored answers (ADR 0037)

```
answer_samples.citation_links ─▶ visibility._read_answer()     page key, owner (client | rival | third party), title
                              ─▶ page_types.classify_page()    kind from address and title, or none
page_readings (paid, optional)─▶ visibility._page_kinds()      fills in only where the rules have no answer
                              ─▶ visibility._citation_mix()    kinds by owner; a page once per answer; shares add to 1
mention_judgements            ─▶ visibility._sentiment_rows()  sentences per brand, for the answers in scope
GET /api/projects/{id}/visibility                              citation_mix, sentiment, page_type on cited pages
data workbook                 ─▶ citation_sheet                "Citation types", before Method

scripts/enrich.py pages --approve-spend        ─▶ visibility.unfiled_pages ─▶ page_reader.read_pages ─▶ page_readings
scripts/research.py sentiment --approve-spend  ─▶ research.mentions ─▶ sentiment_backfill ─▶ mention_judgements
```

| Piece | Role |
| :-- | :-- |
| `enrichment.page_types.classify_page` | Pure rules, in a fixed order: Google's own surfaces, who publishes the site, the file format, the front page, then what the address and title say. Returns nothing when they do not settle it |
| `enrichment.page_reader.read_pages` | Sends address and title only. One stored reading per page; a page settled under today's rubric is not asked again, and a failed call never replaces a settled reading. Worst-case cost checked against the cap before every call |
| `visibility._Profile.rival_owning` | A configured domain first; failing that, the site's first label against each rival's name run together, so an accepted brand owns its own site. The client's sites are never handed over |
| `visibility.unfiled_pages` | The reader's work list, built from the same scope as the overview, so the reader is never asked about a page the overview does not show |
| `research.mentions.samples_with_mentions` | Sentences naming the client or a rival, re-derived from stored text with the analyst's rulings applied. Nothing is written back |
| `prompt_tracking.sentiment_backfill` | The crawl's judge over stored answers: same rubric, table and per-answer limits. A verdict on file is never replaced, even after a rubric change; a sentence scored for a brand in another answer is copied, not asked again |
| `visibility._sentiment_rows` | Pooled sentence counts per brand. A sentence two spellings matched counts once; a row the judge could not score is not a verdict |

`reporting` reads `enrichment` and `research`; `sentiment_backfill` stays in
`prompt_tracking` and is handed its sentences by the script, so
`prompt_tracking` still imports neither.

### Brand performance (ADR 0039) — `src/modules/brand`

Every tracked brand side by side, for the project's own tracked prompts.

```
stored answers ─▶ workbook.collect()            the same pairs the Visibility tab reads
               ─▶ visibility._read_answer()     who is named and linked: one reader for both tabs
               ─▶ brand.answers.read_answers()  + place each brand is first named, + scored sentences
               ─▶ brand.rollup                  brands, questions, topics, sites, pages
GET /api/projects/{id}/brand-performance        read-only, outside the owner guard, no vendor
```

| Piece | Role |
| :-- | :-- |
| `answers.read_answers` | One `BrandAnswer` per stored answer. Drops prompts the project does not track and answers kept only as a cut excerpt, and counts both |
| `answers._naming_order` | Place among tracked brands by where each one's first listed spelling starts |
| `rollup._brand_table` | Named in, share of mentions, naming order, linked, sentiment, per platform. A brand at zero stays |
| `rollup._question_rows` | Each question with its outcome (`research.matrix.classify`), the leading rival and every brand's count; losing questions first |
| `rollup._Sources` | Sites and pages with owner, kind and share of citations. `is_platform_link` keeps a platform's own links apart |
| `rollup._notes` | What a reader must know before quoting: what was left out, how much rival sentiment is scored, a brand whose spellings miss most of its mentions |
| `reporting.visibility._scored_sentences` | The scored sentences of a set of answers, shared with the Visibility tab |

Counters carry true totals when a table is cut at the row limit, and so do the
counts of questions by standing (`question_outcomes`). Nothing is stored: a
ruling or a new run shows on the next read.

### Brand performance over time (ADR 0040) — `src/modules/brand`

```
runs ─▶ periods.bucket_of()              the ISO week or month a run started in (UTC)
     ─▶ answers.read_answers()           once per period, never one read cut into periods
     ─▶ rollup._brand_table()            the page's own table, so a point equals the page
     ─▶ trend.build_brand_trend()        points, a line of cells per brand, changes, notes
GET /api/projects/{id}/brand-performance/trend    read-only, outside the owner guard, no vendor
```

| Piece | Role |
| :-- | :-- |
| `periods.resolve_period` | The page's period: `latest`, `all`, a month, a week (`2026-W51`), or `from` and `to`, which win |
| `periods.buckets_between` | Every period from the first to the last, so an empty one is on the axis as a gap |
| `trend.build_brand_trend` | The newest periods (26 by default, 104 at most), each read on its own. A cell is `None` where the period holds no answer |
| `trend._changes` | Questions and platforms added or dropped since the last period that holds an answer |
| `trend._same_questions` | `matched`: only the questions asked in every period shown |
| `trend._notes` | Gaps, changed questions or platforms, answers left out, older periods not shown |

A period is read by the same code as the page, so the newest point and the page
for that period cannot disagree. The cost is one page read per period.

### Themes (ADR 0041) — `src/modules/brand`

What each brand is praised or criticised for. A model names the themes and
files phrases; every count and quote is read from stored sentences.

```
mention_judgements.attributes ─▶ theme_sorter.stored_phrases()    the short phrases the sentiment judge kept
scripts/research.py themes --approve-spend
                              ─▶ theme_sorter.sort_phrases()      one call names the themes, the rest file phrases by number
                              ─▶ theme_store                      brand_themes, theme_phrases; a ruling outlives a pass
rollup.read_scope()           ─▶ themes.build_brand_themes()      the page's scope; sentences grouped by their phrases' theme
GET /api/projects/{id}/brand-performance/themes               read-only, outside the owner guard, no vendor
PUT /api/projects/{id}/brand-performance/themes/{theme_key}   owner only; approve, rename, merge, dismiss; no model
```

| Piece | Role |
| :-- | :-- |
| `theme_sorter.clean_label` | A theme name is 2 to 40 plain characters and never a tracked brand's name; anything else is dropped |
| `theme_sorter._assign_schema` | The filing reply can hold only the numbers of the phrases and themes it was shown |
| `theme_sorter.estimate_usd` | Calls and worst-case price, printed by the dry run before anything is spent |
| `theme_sorter.sort_phrases` | Stops before the call that could pass the dollar cap, at the phrase cap, or after three failures in a row. Each call's result is stored at once |
| `theme_sorter.pending_phrases` | What is left to file: the most used first; a phrase filed under the current rubric is not asked again |
| `theme_store.add_themes` | Insert only. A theme on file keeps its name and its ruling whatever a later pass returns |
| `theme_store.merge` | Moves the phrases, adds the price paid, removes the source theme |
| `themes.build_brand_themes` | One tally per theme and brand; a sentence counts once per theme and brand. Quotes are stored sentences, deduplicated, with the answers that carry each |
| `themes._readable` | A quote without its markup: a link keeps its label, escapes and table bars go, no word changes |
| `themes._quotable` | A heading or a bare name is counted and never quoted; whole sentences come before long clauses |
| `rollup.read_scope` | The scope both the page and the themes read, cited pages included |

A phrase is untrusted text from a public answer. It reaches the model as one
numbered line under a rule that it is data, and nothing the model writes about
it is kept except a theme number.

### Sentiment (ADR 0044) — `src/modules/brand`

How the answers describe each brand. Nothing is judged on a read.

```
rollup.read_scope()           ─▶ sentiment.build_brand_sentiment()   the page's scope; each scored sentence with its answer
answer_samples.citation_claims ─▶ sentiment._linked()                 the page a platform linked to a sentence
GET /api/projects/{id}/brand-performance/sentiment            read-only, outside the owner guard, no vendor
```

| Piece | Role |
| :-- | :-- |
| `sentiment._tally` | Positive, neutral and negative counts with two rates over the scored sentences |
| `sentiment._shortlist` | The phrases most used in criticism and in praise, cut apart so one cannot push out the other |
| `sentiment._sources` | Sites cited in the scored answers; platform links left out. Linked sentences are counted apart |
| `sentiment._notes` | How many answers naming the brand, and its rivals, have been scored |
| `ui/.../brands/ScopeBar.tsx` | The filters this tab and Brand performance share |

### Priorities and advice (ADR 0042) — `src/modules/brand`

Which gaps are the largest, and what to do about each. Code finds and ranks
the gaps; a model words the advice from numbered facts; code checks the words.

```
rollup.read_scope()           ─▶ rollup.performance_of()          the page's tables, every question kept
                              ─▶ themes.themes_of()               the themes of the same scope
                              ─▶ priorities.find_priorities()     gaps with their facts, ranked inside four sections
scripts/research.py advice --approve-spend
                              ─▶ advice.write_advice()            one call a gap to the report model; checked, capped
                              ─▶ advice_store                     brand_advice, brand_advice_facts; a ruling outlives a pass
priorities.build_brand_advice()                                   stored cards set beside today's facts
GET /api/projects/{id}/brand-performance/advice               read-only, outside the owner guard, no vendor
PUT /api/projects/{id}/brand-performance/advice/{advice_id}   owner only; approve, dismiss, back to not reviewed; no model
```

| Piece | Role |
| :-- | :-- |
| `priorities.find_priorities` | Twelve finders over the page's tables. A comparison of two rates is listed only when their 95% ranges do not overlap, and no gap under three answers or sentences is listed. Ranked by a count inside a section; no score |
| `priorities.scope_fact` | One line that states the answers, questions and platforms read. It holds no date, so a card can quote none |
| `priorities.scope_hash` | A fingerprint of period, runs, answers, platforms and tracked brands. A card written from other answers says so |
| `priorities.build_brand_advice` | Reads the scope once. Shows the newest card of each gap for the period, with the facts that moved and whether the gap is still listed. With a filter on, cards are left out |
| `advice.card_payload` | What the model sees: the brand, the scope line, the finding and its facts, one numbered line each. No answer text, no quote, no cited page |
| `advice._schema` | The reply can cite only the numbers of the facts it was shown |
| `advice.check_card` | Every figure is in a cited fact; a platform's figure is in a sentence naming the platform; no quantity in words, web address or markup; length limits |
| `advice.estimate_usd` | Calls and worst-case price, printed by the dry run before anything is spent |
| `advice.write_advice` | Stops before the call that could pass the dollar cap, at the card caps, or after three failures in a row. A refused card is paid for, counted with its reason and not stored |
| `advice_store.add` | Insert only. A card on file keeps its words and its ruling whatever a later pass returns |
| `rollup.performance_of`, `themes.themes_of` | The counting halves of the two page reads, so one scope read feeds the page's tables, the themes and the priorities |

A question's text and a site's name are untrusted. Each reaches the model
inside one fact line, under a rule that facts are data. If the model follows
an instruction hidden in one, the card it writes fails a check and is not
stored. A card's words are a model's: the page prints them as text, marks them
"Not reviewed" until an owner rules, and never renders them as markup.

### Charts and dashboards (ADR 0036)

One rule set, three media. A chart never shows an unmeasured value as zero,
draws a rate with the 95% range stored beside it and never works one out,
keeps one axis, and uses a donut only for a handful of parts that add up to a
whole. A platform has one colour and one place in the order everywhere.

| Where | What draws | Reads |
| :-- | :-- | :-- |
| The app | `ui/src/components/viz/` (HTML and SVG React components, each in a `ChartCard` with a table view); a `…Charts.tsx` section per page, its counting in `ui/src/lib/*Charts.ts` | The payload the page already loads |
| Executive PDF | `reporting/pdf_charts.py` (ReportLab shapes), six charts | `FactSheet` only: `citation_overlap`, `pair_states`, `trend` and the per-platform facts |
| Workbooks | `core/xlsx_charts.py` (Excel's own charts); a "Dashboard" first sheet in the data and research workbooks | Cells on the Dashboard sheet, copied from the figures the other sheets print |

The kit's colours are CSS variables scoped to the class `pe-viz`, which
`ChartCard` sets. A chart used outside a card needs that class on a parent.
The three older Atlas charts (`ui/src/components/charts/`) are still
`@ant-design/plots` canvases.

### Downloads from any page (ADR 0038) — `src/modules/exporting/`

```
page ─▶ ExportPage (title, filters, caveats)
     ─▶ ExportButton / ChartCard, one per part ─▶ blocks from ui/src/lib/exports/
     ─▶ POST /api/export?format=pdf|docx|xlsx|csv ─▶ exporting.render ─▶ file bytes, nothing stored
```

The screen says what the figures are; the server says how each format shows
them. One `ExportDocument` holds headings, prose, figures, tables and charts. A
chart names columns of the table it carries, so a drawing cannot disagree with
the numbers under it.

| Piece | Role |
| :-- | :-- |
| `exporting.schemas` | The document and its limits. A row of the wrong length, or a chart of a text column, is refused |
| `exporting.layout` | What both page formats decide alike: columns kept off the page, page orientation, what a drawing holds and what it says it left out |
| `exporting.pdf`, `word` | A branded page. Word charts are Word's own, not pictures |
| `exporting.sheet`, `csv_file`, `flat` | Every row and column, as numbers and dates. A rate becomes share, count, base and range columns |
| `control_plane.export_routes` | Takes a project id and looks its brand up; a file marked internal never carries a client's brand |
| `ui/src/components/export/` | The buttons. "Download page" holds what the page's own buttons hold, in reading order |
| `ui/src/lib/exports/fromViz.ts` | A chart card's table view as typed columns, so a card is described once |

### Prompt file import (ADR 0031) — `src/modules/control_plane/prompt_files.py`

`extract_prompts(filename, data)` reduces `.xlsx`, `.xlsm`, `.docx`, `.csv`,
`.tsv` and `.txt` to the `prompt | keyword | subtopic` lines `parse_prompt_lines`
already understands; the store still decides what a prompt is. Headers are
matched exactly against a known list, so `Prompt ID` is not read as the prompt,
and an unheaded list keeps its first row. A `.docx` is read as the ZIP of XML it
is, with `zipfile` and `xml.etree` — paragraphs and table rows, each paragraph
read once. The old binary `.xls` is refused by its OLE2 magic bytes with
instructions, not mis-parsed.

An upload is untrusted: 8 MB on the file, 64 MB on what the archive *declares*
it expands to (checked against the ZIP directory before any decompression),
5,000 rows, 1,000 characters a cell. A pipe inside a cell becomes a slash so one
prompt cannot split into two fields. `POST .../prompts/import-file` is an owner
write and takes `preview=true`, which reads without creating anything — a
`prompt_id` is minted once and never recomputed (ADR 0016), so a wrong parse has
to be caught before the write.

## 4. Storage

SQLite at `TRACKER_DB_PATH` (ADR 0003). Tables: `prompts`, `snapshots`,
`projects`, `project_prompts` (control-plane configuration, JSON payloads),
`answer_samples` (one row per raw engine answer: model, response id, verdict),
`organic_snapshots`, `runs`, `jobs` (scheduler state), `report_runs` (one row
per artefact, PDF or workbook, with its progress and the request it was built
from), and the crawler-log
aggregates `crawler_imports`, `crawler_import_days`, `crawler_hits`,
`crawler_stealth` (per-day counts only; no addresses or lines). Column additions after
first release are applied idempotently by `_migrate()`. Enrichment adds
`keyword_volumes`, `domain_traffic` and `prompt_keywords` (ADR 0034): vendor
estimates per regional database and an analyst's keyword per prompt, created
when the store is first opened. Every connection goes
through `core/sqlite.connect()` — WAL journal, 30 s busy timeout, foreign keys —
so the polling UI and the worker do not block each other. `velocity(prompt_id, engine, window_days)` compares
the mean citation rate and best rank of the latest window against the one before
it; `organic_velocity(prompt_id, kind, window_days)` does the same for the best
organic position.

## 5. Quality gate

`scripts/verify.ps1`: ruff format, ruff check, mypy strict, pytest ≥85% coverage.
`scripts/drift_check.py`: modules, connectors and settings must be documented
here or in `README.md` / `.env.example`.
