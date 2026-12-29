# ADR 0034 — The visibility overview, and vendor figures kept with the keyword

**Date**: 2026-12-28
**Status**: Accepted (cycle 0031; the operator approved a three-phase plan:
the overview from stored data, a `TASK` intent plus brands from stored
discovery, then Semrush volume and traffic, "use SCIEX")
**Builds on**: ADR 0029 (pooled rates and the workbook's readers), ADR 0020
(Wilson bands), ADR 0033 (brand discovery, rulings, AI-adjusted volume),
ADR 0023 (the project locale), ADR 0016 (`prompt_id` is minted once), ADR 0019
(who may change a project)

## Context

The engine could answer "what happened on this prompt" (the workbook) and had
no page for the question a client asks first: across everything tracked, how
often does the brand appear, on which platform, beside which sources, and where
is it absent while a rival is present. The commercial trackers lead with that
page; Semrush's Visibility Overview was the reference.

SCIEX was the pilot: 50 prompts on ChatGPT, AI Mode and AI Overview, two
samples each, 300 answers already stored under the line of business "Mass
Spectrometry", and no project to read them through. Measurements taken before
and while building decided most of what follows:

| Measured | Result |
| :-- | :-- |
| SCIEX answers where the stored verdict and today's matcher disagree | 0 of 300 |
| Flynn's answers stored as silent that name the brand (typographic apostrophe) | 7 |
| Answers in an older market with no stored text at all | 283 |
| Stored citation query strings that are `utm_source` alone | 4,999 of 6,615 |
| Prompt and platform pairs `collect` emits that no run ever planned | counted as failed before the fix |
| Real projects with a search volume on any imported prompt | none |
| SCIEX prompts sharing the one core keyword `mass spectrometry` | 50 of 50 |
| Prompts in the "supply chain" market sharing three core keywords | 20 |
| Projects whose Semrush lookups used the project's own market | none: one global `SEMRUSH_DATABASE` |

Three kinds of data feed the page, with three costs: stored answers (free),
stored brand-discovery rows (paid for once, ADR 0033), and vendor figures
nobody had fetched (Semrush, billed per row).

## Decision

1. **One rollup, built from the workbook's readers.** `reporting/visibility.py`
   reads answers through `collect`, `_citations` and `_snippets`, not through a
   second query, so a page, a sheet and a PDF cannot disagree about the same
   answer for a reason nobody chose. The scope is the project's line of
   business and a period: the newest month that holds a run by default, a named
   month, or every run. Counts are pooled, never a mean of per-run rates.

2. **The headline is a rate a reader can check.** "Named in 137 of 300 answers,
   46% (40 to 51%)". The plain mean of the platform rates is shown beside it
   when the two differ, because that is how the reference product totals its
   score. Branded prompts are reported apart. There is no 0 to 100 composite: no
   vendor publishes the weights of one, and a figure that cannot be recomputed
   from the answers is not evidence.

3. **Named is the stored verdict or the stored text.** An answer counts as
   naming the brand when capture said so, or when today's matcher finds the
   brand in the stored text with link addresses removed. The second half only
   ever adds; how many answers it added is reported as `recovered_mentions`, so
   the gap between this page and a workbook over the same runs is a number.

4. **Cited compares hosts.** The link's own host is compared with the configured
   domains after both are normalised. A project that lists `https://www.x.com/`
   is still counted; a client that owns `x.substack.com` does not own
   `substack.com`; `notx.com` is not `x.com`.

5. **Three places a pair can be.** Performing: the brand is named or linked.
   Opportunity: a rival is named or linked and the brand is neither. Open
   field: neither. Sources follow the same line: "cited beside you" is the
   domains in answers that name the brand, "opportunities" the domains seen only
   where the brand is absent. A section in neither topic table, and a pair that
   was planned and holds no answer, are counted and said in a note; a pair no
   run ever planned is not a failure and is not counted.

6. **Brands come from what discovery already stored.** The page reads
   `brand_scans`, `brand_sightings` and `brand_decisions`; it starts no pass. An
   accepted brand becomes a rival everywhere through `entities_for`, an alias
   folds into the brand it names, and a brand nobody has ruled on is listed with
   how often it appears where the client does not, and moves no other figure. A
   folded spelling has no row of its own: its answers are counted in the row of
   the brand it belongs to, each answer once, so a merged brand shows the union
   of its spellings and not the first one's count. A
   pair nobody has read shows no brand count; a pair read and found empty shows
   zero.

7. **`TASK` is an intent.** A prompt that asks the engine to produce something
   (`Draft an RFP template for...`) is not a search for information. The rule
   is a verb list with an object, checked before the other intents, and the
   prompt's subject still decides its decision stage. Stored intents are not
   rewritten.

8. **A vendor figure lives with the keyword, not on the prompt.**
   `enrichment/store.py` keeps `keyword_volumes` and `domain_traffic`, keyed by
   the looked-up phrase or domain and the Semrush regional database, each with
   an outcome and a fetch date. `prompts.search_volume` is not written:
   `upsert_prompt` rewrites that column on every crawl, so a figure put there
   lasts until the next run, and a keyword fifty prompts share would be stored
   fifty times for every per-prompt sum to count fifty times. Three states stay
   distinct on the page: a figure, "no data" (asked, the vendor has none), and
   a dash (never asked).

9. **A prompt resolves to a keyword in a fixed order, and says which rule
   won.** `mapped` (an analyst assigned it; nothing else is consulted),
   `pipeline` (the volume the prompt pipeline stored), `prompt` (its own text,
   normalised the way it would be typed), `seed` (its core keyword). A later
   rule applies only once the earlier ones are known to hold nothing, so a
   figure does not change under a reader between two passes.

10. **Every total counts a keyword once.** Search volume is summed over distinct
    keywords. AI-adjusted volume (ADR 0033) is summed over distinct keyword and
    platform pairs. Audience is that figure times the pooled share of answers
    naming the brand for that keyword on that platform. The page says in words
    that both are models, with the source of the ratios, and that section
    totals can exceed the headline when sections share a keyword. Each section
    row carries how many of its keywords another section also resolves to
    (`shared_keywords` of `volume_keywords`), so the overlap is on the row and
    not only in a note.

11. **A project is read against its own market.** The Semrush database comes
    from the project locale's country (`GB` is `uk`), falling back to
    `SEMRUSH_DATABASE` for a project with none. `SemrushClient` takes
    `database` per call and gained `domain_rank` (ten units a line), whose
    parser refuses a row it cannot read instead of storing a zero.

12. **Reading is free and open; spending is an owner's command.** The route is
    read-only and sits outside the owner guard. Its stores are constructed when
    the route is registered, so a GET never changes the schema. Lookups are
    started only by `scripts/enrich.py volumes|traffic --approve-spend`, which
    prints the worst case in units first. A pass stops before the lookup that
    could pass `SEMRUSH_ENRICHMENT_MAX_UNITS`, reuses any stored answer younger
    than `SEMRUSH_ENRICHMENT_TTL_DAYS` (a "no data" included), never stores a
    failed lookup, and ends after three failures in a row.

## Consequences

- SCIEX has a page: 46% visibility (137 of 300), three platforms within twelve
  points of each other, 18 opportunity pairs against Agilent, Shimadzu and
  Waters, 91 domains cited only where SCIEX is absent.
- This page and a data workbook over the same runs can differ by the recovered
  mentions. The page says how many. The workbook still shows the stored verdict.
- The research workbook (ADR 0033) still reads `prompts.search_volume` and sums
  it per prompt. It does not see `keyword_volumes` and does not de-duplicate.
- Volumes the prompt pipeline stored were fetched from the configured database
  whatever the project's market. They are shown as `pipeline` figures.
- A question nobody types has no volume of its own. On SCIEX every prompt will
  resolve to `mass spectrometry` until an analyst maps finer keywords, and the
  headline demand is then one head term counted once.
- Three more tables are created in the tracker file when the app or the script
  first opens the store. They hold vendor estimates and no client text.

## Alternatives rejected

- **A composite visibility score.** Cannot be recomputed from the answers.
- **Writing volumes onto the prompt row.** Lost on the next crawl, and wrong in
  every sum when a keyword is shared.
- **Giving each prompt its seed keyword's full volume in totals.** Fifty
  questions under one keyword would report fifty times the market.
- **Showing the seed's volume while the prompt's own text is unasked.** The
  figure would move after the next pass for no reason a reader could see.
- **A model choosing each prompt's keyword.** Deferred until the exact-lookup
  hit rate on a real project is known; an analyst's mapping covers it today.
- **Semrush's batch report (`phrase_these`).** One request for 100 keywords, but
  rows come back under the vendor's spelling and would have to be matched to
  what was asked. One phrase per call keeps the attribution exact; at 60
  requests a minute the pass is still short.
- **Starting a pass from the page.** A read-only route that can spend is the
  failure ADR 0019 guards against.
