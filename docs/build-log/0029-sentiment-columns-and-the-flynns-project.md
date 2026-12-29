# Cycle 0029 — Sentiment columns on the workbook, and the Flynn's NYC project

**Date**: 2026-12-17
**Operator request**: "you have extract the senmtiment of the mention also how
our client is cited or mentioned sentiment and sentiment snippet … the platform
where you have to take into account is Ai mode, AIO and gpt on default web
search model and here is the hong kong re[ort which we done previopsuly on
local … i want same analysis for flynns with some additonal sentiments fields"

Decision record: ADR 0032.

## Research findings

- **The Hong Kong report came out of this repository.** `manulife-hongkong-REPORT
  (1) (1).xlsx` is one sheet, 417 x 24 — exactly `BASE_COLUMNS + PAIRED_COLUMNS
  + TAIL_COLUMNS`. 104 prompts x 4 platforms, two samples each. So "the same
  analysis" is configuration and a capture, not a rebuild.
- **The judge's output had never been exported.** `mention_judgements` has
  carried per-sentence polarity, attributes and confidence since September —
  4,777 rows over six entities on the procurement project — and `workbook.py`
  contained no reference to any of it. `facts.py:206` discards competitor
  sentiment deliberately, which is right for the client PDF and wrong for the
  comparison workbook.
- **The attribute vocabulary is effectively closed.** Eight phrases over 7,415
  uses with zero singletons (`integration` 1424, `implementation` 1305, `ai
  capability` 1276, `usability` 871, `support` 687, `analytics` 672, `pricing`
  634, `scale` 546). The attributes panel is therefore a tally, not clustering.
- **New York is already supported per project.** `Locale` feeds
  `user_location` to ChatGPT Search and SerpApi's `location` to both Google
  surfaces; `serp_location` is kept verbatim because SerpApi rejects names
  outside its own database.
- **The config's cost defaults overstate by ~3x.** Against 8,400 billed calls
  in `api_calls` ($92.51 lifetime), ChatGPT Search costs $0.0105–$0.0119 per
  call where `cost_openai_search_call_usd` reserves $0.03. SerpApi is a flat
  $0.0100. **AI Overview costs two SerpApi calls, not one**: 820 `google_search`
  produced 796 `google_ai_overview` follow-ups, so ~97% chain.
- **`not_about_brand` is 199 of 4,777 rows** — already the signal that a brand
  term over-matches, and the reason it is reported rather than folded away.

## What was built

`src/modules/reporting/workbook.py`

- `load_judgements` — judgements per prompt x platform, read apart from
  `collect` because they are keyed per sentence, not per answer.
- `_tally`, `_verdict`, `_verdict_rate` — pooled sentence counts, a tie as
  `mixed`, `not_about_brand` held out and reported beside the counts.
- `_attribute_text`, `_sentiment_snippets`, `_cited_vs_mentioned`, `_by_capture`.
- `sentiment_columns(options, pooled=)` — the client block plus three columns
  per named competitor; `_is_rich` matches the rival snippet headers by suffix
  since they are built from the rival's own name.
- Six Method-sheet entries stating every rule above, so the file explains
  itself months later.
- `WorkbookOptions.include_sentiment` / `WorkbookRequest.include_sentiment`,
  wired through `app.py`.

`tests/modules/reporting/test_workbook_sentiment.py` — 14 tests. The fixture
seeds a rival mention beside a match on "the sun life cycle", which is the
`not_about_brand` case the New York project will hit for real.

## The Flynn's project

Created as `cb2a739d20a2`, configuration only:

- Client `Flynn's` (flynns.com, an authorised Xerox agent in Manhattan), four
  aliases, LOB `Copier Leasing NYC`.
- Eight rivals, one canonical name each: Complete Document Solutions, TEC
  Document Solutions, CARR, LDI, Atlantic Tomorrow's Office, TGI, S3,
  Xerographic Document Solutions.
- 49 prompts over five sections — General Leasing 24, Local / Near Me 9,
  Leasing Companies 8, Business & Commercial 6, Small Business 2.
- Locale New York / New York / America/New_York, SerpApi location
  "New York, New York, United States".
- Three platforms, two samples each, `sentiment` on, `fixed` sampling.

## What blocked

**SerpApi has no searches left.** A one-prompt smoke test captured ChatGPT
Search cleanly (2 samples, 2,094 and 1,611 characters, web triggered) and
returned HTTP 429 "Your account has run out of searches" on every Google call.
The account reads Developer Plan, 5,000 of 5,000 used, 0 extra credits,
**renewal 2026-12-23**. The whole Flynn's capture needs about 300 searches, so
this is a timing problem, not a sizing one.

Google AI Mode and Google AI Overview are therefore uncapturable until the plan
renews or credits are bought. The export chain itself is proven: a workbook
built from the smoke-test run carries 54 columns — the 24 Hong Kong columns
plus six client sentiment and twenty-four competitor sentiment.

## Findings from the one captured prompt

For "copier leasing companies" on ChatGPT Search, Flynn's was neither cited nor
mentioned in either sample, and neither was any of the eight rivals. Both
answers cited Google Maps search URLs rather than dealer websites, and the
citation overlap between the two samples was 80%.

## The capture, once SerpApi was topped up

A replacement key arrived mid-cycle (Starter Plan, 1,000/month, 200/hour), so
the capture ran in two chunks of 25 and 24 prompts to respect the hourly cap.
**49 of 49 prompts, 294 answers, zero failed samples on any platform.**

| Platform | Samples | Cited flynns.com | Mentioned in prose |
| :-- | --: | --: | --: |
| Google AI Overview | 98 | 74 (76%) | 53 |
| Google AI Mode | 98 | 23 (23%) | 41 |
| ChatGPT Search | 98 | **0** | 9 |

The judge was blocked for both chunks by a revoked `OPENROUTER_API_KEY` (HTTP
401 "User not found"); 180 sentences were stored `unscored`. A second key fixed
it and all 180 scored on a re-judge over the stored answers — no re-capture,
$0.06. That the `unscored` rows did not poison the cache is by design:
`cached_judgements` reuses `status = 'ok'` rows only.

Client sentiment: **93 positive, 66 neutral, 0 negative, 12 not about the
brand.** Rivals barely register — CARR 4 positive and 2 neutral, Complete
Document Solutions 2 positive, TGI 1 neutral, the other five nothing.

## Two findings that change the configuration

**The tracked competitor set is wrong for AI search.** None of the eight named
dealers is cited in a single answer, while ten other NYC copier businesses
dominate the citations — worldtradecopiers.com (69 answers), asrofficesolutions.com
(48), ecopiersolutions.com (43), emeralddocument.com (43), nyccopierguy.com (41),
copierleasecenter.com (40), allnations.net (38), absolutetoner.com (31),
finestar.com (30), copierexpress.com (30). Re-exporting with those ten in place
of the eight moves "a rival was cited" from **0 of 147 rows to 81 of 147**,
while mentions stay at 6 either way.

That is ADR 0029's citation/mention asymmetry demonstrated on live data: a
citation re-matches against the domain list when the file is produced, a mention
was fixed when the answer was captured. It is also the sharpest argument yet for
the open mention-basis decision.

**The attribute vocabulary is not closed.** The procurement project's eight
phrases over 7,415 uses with zero singletons is a property of *that* history,
not of the judge. Flynn's produced 98 distinct phrases over 180 sentences, most
of them singletons and many near-duplicates ("authorized xerox agent",
"authorized dealer", "xerox authorized sales agent"). The head is usable as the
"strengths to amplify" panel — flexible lease plans 23, authorized xerox agent
22, manhattan 19, 5.0 star rating 16, trusted partner 16 — and the tail is
noise. Normalising it is not done and is not in this cycle.

The acronym risk did not materialise: S3, LDI and TGI produced no false
positives. Every `not_about_brand` verdict was a URL fragment matching "Flynns"
inside a `flynns.com` link or a Google Maps directions URL, which is why those
snippets now sort to the end of the cell.

## Still open

- The mention basis (competitor mentions are counted with the list configured
  at capture time) is unchanged and still the open decision from the topics
  discussion.
- ADRs 0027 and 0028 remain unwritten; build logs 0024 and 0025 remain absent.
  Not renumbered.
