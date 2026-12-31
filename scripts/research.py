r"""Competitor and prompt research over stored data, from the command line (ADR 0033, 0035).

Twelve verbs, all on what a project has already captured:

    brands         list the brands the answers name, with each one's ruling
    discover       read stored answers for brands nobody configured (spends, capped)
    decide         rule on a brand: a rival, an alias of another, or ignored
    sentiment      score how stored answers frame the brand and its rivals (spends, capped)
    themes         group what the scored sentences say into themes (spends, capped)
    decide-theme   rule on a theme: approve, dismiss, rename, or merge into another
    advice         list the priorities and write advice about the largest (spends, capped)
    decide-advice  rule on an advice card: approve it, or dismiss it
    prompts        list the prompts the stored Google pages suggest tracking next
    decide-prompt  rule on a suggested prompt: track it, or dismiss it
    volumes        look up search volume for suggested prompts (spends, capped)
    export         write the research workbook

`discover`, `sentiment`, `themes`, `advice` and `volumes` are the only verbs that spend.
Each prints what the pass can cost and stops unless `--approve-spend` is given.
`discover` stops before the call that could take it past `--budget` (default
`BRAND_DISCOVERY_BUDGET_USD`); `volumes` before the lookup that could take it
past `--max-units` (default `SEMRUSH_ENRICHMENT_MAX_UNITS`). `prompts` reads
pages the tracker already stored and spends nothing.

`sentiment` is the crawl's sentiment judge (ADR 0021) run over answers already
stored (ADR 0037): for a project captured before a judge key was set, and for
rivals accepted after the crawl. It reads the stored text again with the
project's rulings applied, asks only about sentences nobody has scored, and
stops before the call that could take it past `--budget` (default
`SENTIMENT_BACKFILL_BUDGET_USD`).

`themes` works on the short phrases the sentiment judge left on each scored
sentence (ADR 0041). The first pass asks the judge model to name the few
themes they fall into; every pass files the phrases nobody has filed under one
of them. Counts and quotes are never the model's: the Brand performance tab
reads them from the stored sentences. Themes start `pending` and a client
report shows only approved ones. It stops before the call that could take it
past `--budget` (default `THEME_SORT_BUDGET_USD`).

`advice` lists the priorities of a period: the gaps the Brand performance
tables show, counted, at no cost (ADR 0042). With `--approve-spend` it asks the
report model for one card about each of the largest gaps that has none. The
model sees numbered facts written by code and nothing else, and a card is kept
only when every figure in it is in a fact it cites. A refused card was paid for
and is not stored; the pass says how many and why. Cards start `pending` and a
client report shows only approved ones. It stops before the call that could
take it past `--budget` (default `ADVICE_BUDGET_USD`).

Usage (from the repository root, with the venv python):
    python scripts/research.py brands   --project cb2a739d20a2
    python scripts/research.py discover --project cb2a739d20a2 --approve-spend
    python scripts/research.py decide   --project cb2a739d20a2 --rival "world trade copiers"
    python scripts/research.py sentiment --project cb2a739d20a2
    python scripts/research.py sentiment --project cb2a739d20a2 --approve-spend
    python scripts/research.py decide   --project cb2a739d20a2 \
        --alias "citywide business systems" --into "citywide business machines"
    python scripts/research.py themes   --project cb2a739d20a2
    python scripts/research.py themes   --project cb2a739d20a2 --approve-spend
    python scripts/research.py decide-theme --project cb2a739d20a2 --approve pricing \
        --rename "support=Service and support" --merge cost --into pricing
    python scripts/research.py advice   --project cb2a739d20a2
    python scripts/research.py advice   --project cb2a739d20a2 --approve-spend
    python scripts/research.py decide-advice --project cb2a739d20a2 --approve 3f9c1a2b7d4e
    python scripts/research.py prompts  --project cb2a739d20a2 --novelty new --limit 30
    python scripts/research.py decide-prompt --project cb2a739d20a2 \
        --track "How much does a copier lease cost?"
    python scripts/research.py volumes  --project cb2a739d20a2 --top 40 --approve-spend
    python scripts/research.py export   --project cb2a739d20a2 --out reports/research.xlsx
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.core.config import Settings, get_settings  # noqa: E402
from src.core.sqlite import connect  # noqa: E402
from src.integrations.openrouter import judge_client  # noqa: E402
from src.integrations.semrush import SemrushClient  # noqa: E402
from src.integrations.usage import usage_context  # noqa: E402
from src.modules.brand.advice import advice_id, chosen, write_advice  # noqa: E402
from src.modules.brand.advice import estimate_usd as advice_estimate_usd  # noqa: E402
from src.modules.brand.advice_store import AdviceStore  # noqa: E402
from src.modules.brand.priorities import SECTION_LABELS, SECTIONS, build_brand_advice  # noqa: E402
from src.modules.brand.schemas import AdviceStatus, ThemeStatus  # noqa: E402
from src.modules.brand.theme_sorter import (  # noqa: E402
    brand_names,
    clean_label,
    estimate_usd,
    pending_phrases,
    sort_phrases,
    stored_phrases,
    theme_key,
)
from src.modules.brand.theme_store import ThemeStore  # noqa: E402
from src.modules.control_plane.schemas import Project, TrackedPrompt  # noqa: E402
from src.modules.control_plane.store import ProjectStore  # noqa: E402
from src.modules.enrichment.keywords import candidates as volume_phrases  # noqa: E402
from src.modules.enrichment.keywords import lookup_phrase, resolve  # noqa: E402
from src.modules.enrichment.schemas import LookupOutcome, PromptRef  # noqa: E402
from src.modules.enrichment.service import (  # noqa: E402
    UNITS_PER_LOOKUP,
    enrich_volumes,
    semrush_database,
    volume_lookups,
)
from src.modules.enrichment.store import EnrichmentStore  # noqa: E402
from src.modules.prompt_tracking.mentions import CLIENT  # noqa: E402
from src.modules.prompt_tracking.schemas import AnswerSample  # noqa: E402
from src.modules.prompt_tracking.sentiment_backfill import (  # noqa: E402
    backfill_sentiment,
    plan_backfill,
)
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB  # noqa: E402
from src.modules.reporting.visibility_inputs import load_enrichment  # noqa: E402
from src.modules.research.brands import RUBRIC_VERSION, brand_key  # noqa: E402
from src.modules.research.harvest import (  # noqa: E402
    Harvest,
    Novelty,
    PromptCandidate,
    from_pages,
    known_brands,
    prompt_candidates,
    prompt_key,
    variant_key,
)
from src.modules.research.matrix import PromptInfo, candidates, entities_for  # noqa: E402
from src.modules.research.mentions import samples_with_mentions  # noqa: E402
from src.modules.research.schemas import (  # noqa: E402
    BrandDecision,
    DecisionStatus,
    PromptDecision,
    PromptDecisionStatus,
)
from src.modules.research.service import build_view, run_discovery  # noqa: E402
from src.modules.research.store import ResearchStore  # noqa: E402
from src.modules.research.workbook import build_research_workbook  # noqa: E402

_FORMULA_LEAD = ("=", "+", "-", "@", "\t", "\r")


def _load(project_id: str) -> tuple[ProjectStore, TimeSeriesDB, ResearchStore, list[str]]:
    settings = get_settings()
    projects = ProjectStore(settings.tracker_db_path)
    prompt_ids = [p.prompt_id for p in projects.list_prompts(project_id)]
    return (
        projects,
        TimeSeriesDB(settings.tracker_db_path),
        ResearchStore(settings.tracker_db_path),
        prompt_ids,
    )


def _samples(db: TimeSeriesDB, prompt_ids: list[str]) -> list[AnswerSample]:
    samples: list[AnswerSample] = []
    for prompt_id in prompt_ids:
        samples.extend(s for s in db.samples_for(prompt_id) if s.answer_text.strip())
    return samples


def _database(project: Project, settings: Settings) -> str:
    """The Semrush regional database for the project's market."""
    return semrush_database(
        project.locale.country if project.locale else None, settings.semrush_database
    )


def _prompt_infos(
    db: TimeSeriesDB, vendor: EnrichmentStore, database: str, tracked: list[TrackedPrompt]
) -> dict[str, PromptInfo]:
    """What the tracker holds about each prompt, with the search volume on file for its keyword.

    The store has a record only once a prompt has been run, so one added since
    the last run is described from the project's own list.
    """
    records: dict[str, dict[str, object]] = {
        p.prompt_id: {
            "prompt_text": p.prompt_text,
            "core_keyword": p.keyword or "",
            "subtopic": p.subtopic or "",
        }
        for p in tracked
    }
    records.update(db.prompt_records([p.prompt_id for p in tracked]))
    refs = {
        pid: PromptRef(
            prompt_id=pid,
            prompt_text=str(r.get("prompt_text") or ""),
            core_keyword=str(r.get("core_keyword") or ""),
            stored_volume=int(str(r.get("search_volume") or 0)),
        )
        for pid, r in records.items()
    }
    mapped = {pid: m.keyword for pid, m in vendor.keyword_map(list(refs)).items()}
    phrases = sorted(
        {ph for pid, ref in refs.items() for ph, _ in volume_phrases(ref, mapped.get(pid))}
    )
    stored = vendor.volumes(database, phrases)
    infos: dict[str, PromptInfo] = {}
    for pid, ref in refs.items():
        found = resolve(ref, stored, mapped.get(pid))
        infos[pid] = PromptInfo(
            prompt_text=ref.prompt_text,
            subtopic=str(records[pid].get("subtopic") or ""),
            core_keyword=ref.core_keyword,
            search_volume=found.search_volume or 0,
            volume_keyword=found.keyword if found.search_volume else "",
        )
    return infos


def _candidate_volumes(vendor: EnrichmentStore, database: str, harvest: Harvest) -> dict[str, int]:
    """Search volume on file for each harvested text, by the text's wording key."""
    phrase_of = {prompt_key(h.text): lookup_phrase(h.text) for h in harvest.queries}
    stored = vendor.volumes(database, sorted(set(phrase_of.values())))
    out: dict[str, int] = {}
    for key, phrase in phrase_of.items():
        row = stored.get(phrase)
        if row is not None and row.status is LookupOutcome.OK and row.search_volume > 0:
            out[key] = row.search_volume
    return out


class _Research:
    """One project with everything the prompt verbs read."""

    def __init__(self, project_id: str) -> None:
        self.settings = get_settings()
        self.projects, self.db, self.research, self.prompt_ids = _load(project_id)
        self.project = self.projects.get_project(project_id)
        self.vendor = EnrichmentStore(self.settings.tracker_db_path)
        self.database = _database(self.project, self.settings)
        self.infos = _prompt_infos(
            self.db, self.vendor, self.database, self.projects.list_prompts(project_id)
        )
        self.harvest = from_pages(self.db.organic_pages(self.prompt_ids))

    def candidates(self) -> list[PromptCandidate]:
        """The suggested prompts, as the workbook lists them."""
        decisions = self.research.decisions(self.project.id)
        entities = entities_for(self.project.client, decisions)
        found = candidates(self.research.sightings(self.prompt_ids), decisions, answers_read=0)
        engines = sorted({s.engine.value for s in _samples(self.db, self.prompt_ids)})
        return prompt_candidates(
            self.harvest,
            self.infos,
            brands=known_brands(
                entities, decisions, found, tracked=[i.prompt_text for i in self.infos.values()]
            ),
            decisions=self.research.prompt_decisions(self.project.id),
            volumes=_candidate_volumes(self.vendor, self.database, self.harvest),
            engines=engines,
        )


def _prompts(args: argparse.Namespace) -> int:
    loaded = _Research(args.project)
    rows = loaded.candidates()
    print(
        f"{loaded.harvest.pages} stored page(s) for {loaded.harvest.prompts} tracked prompt(s): "
        f"{len(rows)} suggested prompt(s). Nothing was spent."
    )
    shown = [
        c
        for c in rows
        if (not args.novelty or c.novelty.value == args.novelty)
        and (not args.status or c.status == args.status)
        and (not args.questions or c.question)
        and (not args.plain or not (c.names or c.flag))
    ]
    if args.limit:
        shown = shown[: args.limit]
    print(f"{'seen':>4} {'of':>3} {'ruling':9} {'new?':8} {'type':8} {'volume':>7}  prompt")
    for c in shown:
        volume = "" if c.search_volume is None else str(c.search_volume)
        extra = "; ".join(x for x in (", ".join(c.names), c.flag) if x)
        print(
            f"{c.seen_on:>4} {c.tracked:>3} {c.status:9} {c.novelty.value:8} "
            f"{'question' if c.question else 'search':8} {volume:>7}  {c.text}"
            + (f"   [{extra}]" if extra else "")
        )
    if args.out:
        # The texts came from a search page. One a spreadsheet would run as a formula is
        # left out of the file, and said so, instead of being rewritten into another prompt.
        safe = [c for c in shown if not c.text.startswith(_FORMULA_LEAD)]
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["Prompt", "Keyword", "Subtopic"])
            writer.writerows([c.text, "", c.topic] for c in safe)
        print(f"wrote {out} ({len(safe)} row(s)), in the form the prompt import reads")
        if len(safe) < len(shown):
            print(f"{len(shown) - len(safe)} row(s) left out: the text starts like a formula.")
    return 0


def _decide_prompt(args: argparse.Namespace) -> int:
    loaded = _Research(args.project)
    by_key = {c.key: c for c in loaded.candidates()}
    if args.withdraw:
        removed = loaded.research.withdraw_prompt(args.project, variant_key(args.withdraw))
        print("withdrawn" if removed else "no ruling to withdraw")
        return 0
    chosen = [(PromptDecisionStatus.TRACK, t) for t in args.track or []]
    chosen += [(PromptDecisionStatus.DISMISSED, t) for t in args.dismiss or []]
    if not chosen:
        print("Give --track, --dismiss or --withdraw.")
        return 2
    for status, raw in chosen:
        found = by_key.get(variant_key(raw)) or by_key.get(raw)
        if found is None:
            print(f"'{raw}' is not among the prompts the stored pages suggest; skipped.")
            continue
        loaded.research.decide_prompt(
            PromptDecision(
                project_id=args.project,
                prompt_key=found.key,
                status=status,
                text=found.text,
                note=args.note or "",
                decided_by=args.by or "",
            )
        )
        print(f"{status.value:9} {found.text}")
    return 0


def _volumes(args: argparse.Namespace) -> int:
    loaded = _Research(args.project)
    wanted = [
        c
        for c in loaded.candidates()
        if c.novelty is Novelty.NEW and c.status != "dismissed" and c.search_volume is None
    ]
    if args.plain:
        wanted = [c for c in wanted if not (c.names or c.flag)]
    refs = [PromptRef(prompt_id=c.key, prompt_text=c.text) for c in wanted[: args.top]]
    phrases = sorted({ph for ref in refs for ph, _ in volume_phrases(ref)})
    lookups = volume_lookups(
        refs,
        {},
        loaded.vendor.volumes(loaded.database, phrases),
        now=datetime.now(UTC),
        ttl_days=loaded.settings.semrush_enrichment_ttl_days,
    )
    cap = loaded.settings.semrush_enrichment_max_units if args.max_units is None else args.max_units
    units = len(lookups) * UNITS_PER_LOOKUP
    print(
        f"{len(refs)} suggested prompt(s) on database '{loaded.database}': {len(lookups)} "
        f"lookup(s), at most {units} Semrush units (about "
        f"${units * loaded.settings.cost_semrush_unit_usd:.4f} at the modelled unit price); "
        f"hard cap {cap} units."
    )
    if not args.approve_spend:
        print("Nothing was spent. Re-run with --approve-spend to look them up.")
        return 0
    if loaded.settings.semrush_api_key is None:
        print("SEMRUSH_API_KEY is not set.")
        return 1
    with usage_context(source="research"):
        summary = enrich_volumes(
            loaded.vendor,
            SemrushClient(loaded.settings),
            refs,
            database=loaded.database,
            max_units=cap,
            ttl_days=loaded.settings.semrush_enrichment_ttl_days,
            progress=lambda d, t: print(f"  {d}/{t}", flush=True) if d % 25 == 0 else None,
        )
    print(summary.model_dump_json(indent=1))
    return 0 if not summary.stopped else 2


def _brands(args: argparse.Namespace) -> int:
    _, _, research, prompt_ids = _load(args.project)
    coverage = research.coverage(prompt_ids)
    rows = candidates(
        research.sightings(prompt_ids),
        research.decisions(args.project),
        answers_read=int(coverage["read"]),
    )
    print(f"{int(coverage['read'])} answer(s) read, ${coverage['spent_usd']:.4f} spent so far")
    print(f"{'key':38} {'status':10} {'kind':8} {'prompts':>7} {'answers':>7}  name")
    for c in rows:
        if args.status and c.status != args.status:
            continue
        print(
            f"{c.brand_key[:38]:38} {c.status:10} {c.kind.value:8} {c.prompts:>7} "
            f"{c.answers:>7}  {c.name}"
        )
    return 0


_SENTENCES_PER_PASS = 2000


def _sentiment(args: argparse.Namespace) -> int:
    settings = get_settings()
    projects, db, research, prompt_ids = _load(args.project)
    project = projects.get_project(args.project)
    samples = _samples(db, prompt_ids)
    if args.run_id:
        samples = [s for s in samples if s.run_id in set(args.run_id)]
    prepared = samples_with_mentions(samples, project.client, research.decisions(args.project))
    judge = judge_client(settings)
    model = str(judge.model) if judge is not None else settings.anthropic_judge_model
    budget = settings.sentiment_backfill_budget_usd if args.budget is None else args.budget
    plan = plan_backfill(
        db, prepared, project.client, settings, model=model, max_sentences=args.max_sentences
    )
    by_brand = Counter(m.entity for s in prepared for m in s.mentions)
    print(
        f"{project.name}: {len(prepared)} stored answer(s), {plan.sentences} mention "
        f"sentence(s) after the per-answer limits; {plan.settled} already scored, "
        f"{plan.to_ask} to ask."
    )
    for entity, count in by_brand.most_common():
        name = project.client.brand_name if entity == CLIENT else entity
        print(f"  {count:>5}  {name}")
    print(
        f"{plan.calls} call(s) to {model}: at most ${plan.worst_usd:.4f}; hard cap ${budget:.2f}."
    )
    if plan.over_cap:
        print(f"{plan.over_cap} sentence(s) are over --max-sentences and wait.")
    if plan.worst_usd > budget:
        print("The cap is below the worst case: the pass may stop early and the rest wait.")
    if not plan.to_ask:
        print("Nothing to ask. Nothing was spent.")
        return 0
    if not args.approve_spend:
        print("Nothing was spent. Re-run with --approve-spend to score them.")
        return 0
    if judge is None:
        print("No judge model is configured (ANTHROPIC_API_KEY or OPENROUTER_API_KEY).")
        return 1
    summary = backfill_sentiment(
        db,
        judge,
        prepared,
        project.client,
        settings,
        budget_usd=budget,
        max_sentences=args.max_sentences,
        run_id=f"sentiment-{datetime.now(UTC):%Y%m%dT%H%M%S}",
        progress=lambda d, t: print(f"  {d}/{t}", flush=True),
    )
    print(summary.model_dump_json(indent=1))
    rows = db.judgements_for(
        run_ids=sorted({s.run_id for s in prepared}),
        prompt_ids=sorted({s.prompt_id for s in prepared}),
    )
    split: dict[str, Counter[str]] = {}
    for row in rows:
        if row.status == "ok":
            split.setdefault(row.entity, Counter())[row.polarity] += 1
    print("  positive  neutral  negative  not about  brand")
    for entity, _ in by_brand.most_common():
        tally = split.get(entity, Counter())
        name = project.client.brand_name if entity == CLIENT else entity
        print(
            f"  {tally['positive']:>8}  {tally['neutral']:>7}  {tally['negative']:>8}  "
            f"{tally['not_about_brand']:>9}  {name}"
        )
    held = summary.held_for_budget + summary.held_for_cap + summary.held_for_outage
    if summary.skipped_reason:
        print(f"Stopped: {summary.skipped_reason}.")
    if held:
        print(f"{held} sentence(s) were not asked about and wait for the next pass.")
    return 0 if not held and not summary.skipped_reason else 2


def _themes(args: argparse.Namespace) -> int:
    settings = get_settings()
    projects, _, research, prompt_ids = _load(args.project)
    project = projects.get_project(args.project)
    store = ThemeStore(settings.tracker_db_path)
    with closing(connect(settings.tracker_db_path)) as conn:
        phrases = stored_phrases(conn, prompt_ids)
    themes = store.themes(args.project)
    stored = store.phrases(args.project)
    judge = judge_client(settings)
    model = str(judge.model) if judge is not None else settings.anthropic_judge_model
    budget = settings.theme_sort_budget_usd if args.budget is None else args.budget
    todo, done = pending_phrases(phrases, stored, themes)
    cap = settings.theme_sort_max_phrases_per_run
    calls, worst = estimate_usd(
        phrases, todo[:cap], settings, model, labels=[t.label for t in themes]
    )
    print(
        f"{project.name}: {len(phrases)} distinct phrase(s) on scored sentences; "
        f"{done} already filed, {len(todo)} to file."
    )
    if themes:
        by_status = Counter(t.status for t in themes)
        print(
            f"{len(themes)} theme(s) on file ({by_status['approved']} approved, "
            f"{by_status['pending']} not reviewed, {by_status['dismissed']} dismissed). "
            "New phrases are filed under them; no theme is added."
        )
    elif todo:
        print("No theme on file: the first call asks the model to name them.")
    print(f"{calls} call(s) to {model}: at most ${worst:.4f}; hard cap ${budget:.2f}.")
    if len(todo) > cap:
        print(f"{len(todo) - cap} phrase(s) are over THEME_SORT_MAX_PHRASES_PER_RUN and wait.")
    if worst > budget:
        print("The cap is below the worst case: the pass may stop early and the rest wait.")
    if not todo:
        print("Nothing to file. Nothing was spent.")
        return 0
    if not args.approve_spend:
        print("Nothing was spent. Re-run with --approve-spend to build them.")
        return 0
    if judge is None:
        print("No judge model is configured (ANTHROPIC_API_KEY or OPENROUTER_API_KEY).")
        return 1
    summary = sort_phrases(
        judge,
        phrases,
        settings,
        project_id=args.project,
        themes=themes,
        stored=stored,
        brands=brand_names(project.client, research.decisions(args.project)),
        budget_usd=budget,
        run_id=f"themes-{datetime.now(UTC):%Y%m%dT%H%M%S}",
        save_themes=store.add_themes,
        sink=store.file,
        progress=lambda d, t: print(f"  {d}/{t}", flush=True),
    )
    print(summary.model_dump_json(indent=1))
    counts = Counter(p.theme_key for p in store.phrases(args.project))
    for theme in store.themes(args.project):
        print(
            f"  {counts[theme.theme_key]:>5}  {theme.status:9}  {theme.label}  [{theme.theme_key}]"
        )
    print(f"  {counts['']:>5}  no theme fits")
    held = (
        summary.held_for_budget
        + summary.held_for_cap
        + summary.held_for_outage
        + summary.held_without_themes
    )
    if summary.skipped_reason:
        print(f"Stopped: {summary.skipped_reason}.")
    if held or summary.unsorted:
        print(f"{held + summary.unsorted} phrase(s) were not filed and wait for the next pass.")
    print("Themes are not reviewed until an analyst rules on them (decide-theme, or the tab).")
    return 0 if not held and not summary.unsorted and not summary.skipped_reason else 2


def _decide_theme(args: argparse.Namespace) -> int:
    settings = get_settings()
    projects, _, research, _ = _load(args.project)
    project = projects.get_project(args.project)
    store = ThemeStore(settings.tracker_db_path)
    known = {t.theme_key: t for t in store.themes(args.project)}

    def find(raw: str) -> str | None:
        key = raw.strip() if raw.strip() in known else theme_key(raw)
        if key in known:
            return key
        by_label = [k for k, t in known.items() if t.label.casefold() == raw.strip().casefold()]
        return by_label[0] if by_label else None

    by = args.by or ""
    changed = 0
    if args.merge and not args.into:
        print("--merge needs --into: the theme that takes its phrases.")
        return 2
    chosen: list[tuple[ThemeStatus, str]] = [("approved", raw) for raw in args.approve or []]
    chosen += [("dismissed", raw) for raw in args.dismiss or []]
    chosen += [("pending", raw) for raw in args.pending or []]
    if not chosen and not args.rename and not args.merge:
        print("Give --approve, --dismiss, --pending, --rename or --merge.")
        return 2
    for status, raw in chosen:
        key = find(raw)
        if key is None:
            print(f"'{raw}' is not a theme of this project; skipped.")
            continue
        store.rule(args.project, key, status=status, decided_by=by)
        print(f"{status:9} {known[key].label}")
        changed += 1
    brands = brand_names(project.client, research.decisions(args.project))
    for pair in args.rename or []:
        raw, _, wanted = pair.partition("=")
        key = find(raw)
        label = clean_label(wanted, brands)
        if key is None or label is None:
            print(
                f"'{pair}' was skipped: give THEME=New name, 2 to 40 letters, digits or "
                "spaces, not a tracked brand's name."
            )
            continue
        store.rule(args.project, key, label=label, decided_by=by)
        print(f"renamed   {known[key].label} -> {label}")
        changed += 1
    for raw in args.merge or []:
        key, into = find(raw), find(args.into)
        kept = store.merge(args.project, key, into, decided_by=by) if key and into else None
        if kept is None:
            print(f"'{raw}' was not merged: both themes must exist and differ.")
            continue
        print(f"merged    {known[key].label if key else raw} -> {kept.label}")
        changed += 1
    return 0 if changed else 2


def _advice(args: argparse.Namespace) -> int:  # noqa: PLR0911, PLR0915 - one verb, said in order
    settings = get_settings()
    projects, _, research, prompt_ids = _load(args.project)
    project = projects.get_project(args.project)
    themes = ThemeStore(settings.tracker_db_path)
    store = AdviceStore(settings.tracker_db_path)
    stored = store.cards(args.project)
    try:
        with closing(connect(settings.tracker_db_path)) as conn:
            view = build_brand_advice(
                conn,
                project.client,
                prompt_ids,
                cards=stored,
                themes=themes.themes(args.project),
                phrases=themes.phrases(args.project),
                enrichment=load_enrichment(
                    conn,
                    research,
                    project_id=args.project,
                    lob=project.client.lob,
                    vendor=EnrichmentStore(settings.tracker_db_path),
                ),
                period=args.period,
            )
    except ValueError as exc:
        print(exc)
        return 2
    scope = view.scope
    print(
        f"{project.name}: {scope.answers} answer(s) to {scope.prompts} question(s), "
        f"period {scope.period}."
    )
    if not view.priorities:
        print(view.notes[0] if view.notes else "No priority in this period.")
        print("Nothing to write. Nothing was spent.")
        return 0
    per_section = (
        settings.advice_cards_per_section if args.per_section is None else args.per_section
    )
    budget = settings.advice_budget_usd if args.budget is None else args.budget
    ids = {
        p.key: advice_id(args.project, scope.period, view.scope_hash, p.key)
        for p in view.priorities
    }
    have = {card.advice_id: card for card in stored}
    picked = chosen(view.priorities, per_section, settings.advice_max_cards_per_run)
    todo = [p for p in picked if ids[p.key] not in have]
    for section in SECTIONS:
        rows = [p for p in view.priorities if p.section == section]
        if rows:
            print(SECTION_LABELS[section])
        for p in rows:
            card = have.get(ids[p.key])
            state = (
                f"{card.status} [{card.advice_id}]" if card else "to write" if p in todo else "-"
            )
            print(f"  {p.rank:>2}  {p.size:>5} {p.unit:9}  {p.title}  ({state})")
    calls, worst = advice_estimate_usd(todo, project.client.brand_name, scope, settings)
    print(
        f"{calls} call(s) to {settings.anthropic_report_model}: at most ${worst:.4f}; "
        f"hard cap ${budget:.2f}."
    )
    if worst > budget:
        print("The cap is below the worst case: the pass may stop early and the rest wait.")
    if not todo:
        print("Nothing to write. Nothing was spent.")
        return 0
    if not args.approve_spend:
        print("Nothing was spent. Re-run with --approve-spend to write them.")
        return 0
    judge = judge_client(settings)
    if judge is None:
        print("No judge model is configured (ANTHROPIC_API_KEY or OPENROUTER_API_KEY).")
        return 1
    summary = write_advice(
        judge,
        view.priorities,
        scope,
        settings,
        project_id=args.project,
        client=project.client.brand_name,
        fingerprint=view.scope_hash,
        stored=stored,
        budget_usd=budget,
        per_section=per_section,
        run_id=f"advice-{datetime.now(UTC):%Y%m%dT%H%M%S}",
        sink=store.add,
        progress=lambda d, t: print(f"  {d}/{t}", flush=True),
    )
    print(summary.model_dump_json(indent=1))
    for reason in summary.reasons:
        print(f"  refused  {reason}")
    held = summary.held_for_budget + summary.held_for_outage
    if summary.skipped_reason:
        print(f"Stopped: {summary.skipped_reason}.")
    if held or summary.rejected or summary.failed:
        print(
            f"{held + summary.rejected + summary.failed} priority(ies) have no card and wait "
            "for the next pass."
        )
    print("A card is not reviewed until an analyst rules on it (decide-advice, or the tab).")
    clean = not held and not summary.rejected and not summary.failed and not summary.skipped_reason
    return 0 if clean else 2


def _decide_advice(args: argparse.Namespace) -> int:
    settings = get_settings()
    store = AdviceStore(settings.tracker_db_path)
    known = {card.advice_id: card for card in store.cards(args.project)}
    rulings: list[tuple[AdviceStatus, str]] = [("approved", raw) for raw in args.approve or []]
    rulings += [("dismissed", raw) for raw in args.dismiss or []]
    rulings += [("pending", raw) for raw in args.pending or []]
    if not rulings:
        print("Give --approve, --dismiss or --pending.")
        return 2
    changed = 0
    for status, raw in rulings:
        card = known.get(raw.strip())
        if card is None:
            print(f"'{raw}' is not an advice card of this project; skipped.")
            continue
        store.rule(args.project, card.advice_id, status=status, decided_by=args.by or "")
        print(f"{status:9} {card.title}")
        changed += 1
    return 0 if changed else 2


def _discover(args: argparse.Namespace) -> int:
    settings = get_settings()
    projects, db, research, prompt_ids = _load(args.project)
    project = projects.get_project(args.project)
    samples = _samples(db, prompt_ids)
    if args.limit:
        samples = samples[: args.limit]
    judge = judge_client(settings)
    if judge is None:
        print("No judge model is configured (ANTHROPIC_API_KEY or OPENROUTER_API_KEY).")
        return 1
    done = research.scanned_keys(prompt_ids, model=judge.model, rubric_version=RUBRIC_VERSION)
    budget = settings.brand_discovery_budget_usd if args.budget is None else args.budget
    unread = max(len(samples) - len(done), 0)
    estimate = unread * settings.cost_brand_discovery_call_usd
    print(
        f"{len(samples)} stored answer(s), {unread} not yet read. Estimated ${estimate:.2f} "
        f"at ${settings.cost_brand_discovery_call_usd:.4f} an answer; hard cap ${budget:.2f}."
    )
    if not args.approve_spend:
        print("Nothing was spent. Re-run with --approve-spend to read them.")
        return 0
    records = db.prompt_records(prompt_ids)
    summary = run_discovery(
        research,
        judge,
        samples,
        project.client,
        settings,
        prompt_texts={pid: str(r.get("prompt_text") or "") for pid, r in records.items()},
        budget_usd=budget,
        progress=lambda d, t: print(f"  {d}/{t}", flush=True) if d % 25 == 0 else None,
    )
    print(summary.model_dump_json(indent=1))
    return 0


def _decide(args: argparse.Namespace) -> int:
    _, _, research, prompt_ids = _load(args.project)
    if args.withdraw:
        removed = research.withdraw(args.project, brand_key(args.withdraw))
        print("withdrawn" if removed else "no ruling to withdraw")
        return 0
    chosen = [(DecisionStatus.RIVAL, k) for k in args.rival or []]
    chosen += [(DecisionStatus.IGNORED, k) for k in args.ignore or []]
    chosen += [(DecisionStatus.ALIAS, k) for k in args.alias or []]
    if not chosen:
        print("Give --rival, --ignore, --alias or --withdraw.")
        return 2
    if args.alias and not args.into:
        print("--alias needs --into: the brand it is another name for, or 'client'.")
        return 2
    known = {
        c.brand_key: c
        for c in candidates(
            research.sightings(prompt_ids), research.decisions(args.project), answers_read=0
        )
    }
    for status, raw in chosen:
        key = brand_key(raw)
        found = known.get(key)
        if found is None:
            print(f"'{raw}' is not among the brands found for this project; skipped.")
            continue
        target = None
        if status is DecisionStatus.ALIAS:
            target = CLIENT if args.into.strip().casefold() == CLIENT else brand_key(args.into)
        terms = [t.strip() for t in args.terms.split("|")] if args.terms else found.spellings
        research.decide(
            BrandDecision(
                project_id=args.project,
                brand_key=key,
                status=status,
                name=found.name,
                terms=[t for t in terms if t][:12],
                merged_into=target,
                note=args.note or "",
                decided_by=args.by or "",
            )
        )
        print(f"{status.value:8} {found.name}" + (f" -> {target}" if target else ""))
    return 0


def _export(args: argparse.Namespace) -> int:
    loaded = _Research(args.project)
    research, prompt_ids = loaded.research, loaded.prompt_ids
    coverage = research.coverage(prompt_ids)
    view = build_view(
        loaded.project.name,
        loaded.project.client,
        _samples(loaded.db, prompt_ids),
        loaded.infos,
        research.sightings(prompt_ids),
        research.decisions(args.project),
        answers_read=int(coverage["read"]),
        discovery_spend_usd=float(coverage["spent_usd"]),
        harvest=loaded.harvest,
        prompt_decisions=research.prompt_decisions(args.project),
        candidate_volumes=_candidate_volumes(loaded.vendor, loaded.database, loaded.harvest),
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(build_research_workbook(view))
    new = sum(1 for c in view.new_prompts if c.novelty is Novelty.NEW)
    print(
        f"wrote {out} ({view.answers} answers, {len(view.brands)} brands, "
        f"{len(view.sources)} cited domains, {new} new prompts from {view.pages} stored pages, "
        f"search volume on file for {view.volumes_known} of {view.tracked_prompts} prompts)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run one verb."""
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    verbs = parser.add_subparsers(dest="verb", required=True)

    brands = verbs.add_parser("brands", help="List discovered brands and their rulings.")
    brands.add_argument("--project", required=True)
    brands.add_argument("--status", choices=["pending", "rival", "ignored", "alias", "configured"])
    brands.set_defaults(run=_brands)

    discover = verbs.add_parser("discover", help="Read stored answers for unlisted brands.")
    discover.add_argument("--project", required=True)
    discover.add_argument("--budget", type=float, help="Hard cap in USD for this pass.")
    discover.add_argument("--limit", type=int, help="Read at most this many answers.")
    discover.add_argument("--approve-spend", action="store_true")
    discover.set_defaults(run=_discover)

    sentiment = verbs.add_parser(
        "sentiment", help="Score how stored answers frame the brand and its rivals."
    )
    sentiment.add_argument("--project", required=True)
    sentiment.add_argument("--run-id", action="append", help="Only this run; repeatable.")
    sentiment.add_argument("--budget", type=float, help="Hard cap in USD for this pass.")
    sentiment.add_argument(
        "--max-sentences",
        type=int,
        default=_SENTENCES_PER_PASS,
        help=f"Most sentences sent in this pass (default {_SENTENCES_PER_PASS}).",
    )
    sentiment.add_argument("--approve-spend", action="store_true")
    sentiment.set_defaults(run=_sentiment)

    themes = verbs.add_parser("themes", help="Group what the scored sentences say into themes.")
    themes.add_argument("--project", required=True)
    themes.add_argument("--budget", type=float, help="Hard cap in USD for this pass.")
    themes.add_argument("--approve-spend", action="store_true")
    themes.set_defaults(run=_themes)

    theme = verbs.add_parser("decide-theme", help="Rule on themes.")
    theme.add_argument("--project", required=True)
    theme.add_argument("--approve", action="append", help="Theme key or name; repeatable.")
    theme.add_argument("--dismiss", action="append", help="Theme key or name; repeatable.")
    theme.add_argument("--pending", action="append", help="Return a theme to not reviewed.")
    theme.add_argument("--rename", action="append", help="THEME=New name; repeatable.")
    theme.add_argument("--merge", action="append", help="Theme whose phrases move; repeatable.")
    theme.add_argument("--into", help="With --merge: the theme that takes them.")
    theme.add_argument("--by", help="Who ruled.")
    theme.set_defaults(run=_decide_theme)

    decide = verbs.add_parser("decide", help="Rule on discovered brands.")
    decide.add_argument("--project", required=True)
    decide.add_argument("--rival", action="append", help="Brand name or key; repeatable.")
    decide.add_argument("--ignore", action="append", help="Brand name or key; repeatable.")
    decide.add_argument("--alias", action="append", help="Brand that is another's name.")
    decide.add_argument("--into", help="With --alias: the brand it belongs to, or 'client'.")
    decide.add_argument("--withdraw", help="Return one brand to pending.")
    decide.add_argument("--terms", help="Spellings to count, separated by |. Default: as found.")
    decide.add_argument("--note")
    decide.add_argument("--by", help="Who ruled.")
    decide.set_defaults(run=_decide)

    prompts = verbs.add_parser("prompts", help="List prompts the stored Google pages suggest.")
    prompts.add_argument("--project", required=True)
    prompts.add_argument("--novelty", choices=[n.value for n in Novelty])
    prompts.add_argument("--status", choices=["pending", "track", "dismissed"])
    prompts.add_argument("--questions", action="store_true", help="Only 'People also ask'.")
    prompts.add_argument("--plain", action="store_true", help="Leave out rows naming a brand.")
    prompts.add_argument("--limit", type=int)
    prompts.add_argument("--out", help="Also write the listed rows as an importable CSV.")
    prompts.set_defaults(run=_prompts)

    rule = verbs.add_parser("decide-prompt", help="Rule on suggested prompts.")
    rule.add_argument("--project", required=True)
    rule.add_argument("--track", action="append", help="Prompt text or key; repeatable.")
    rule.add_argument("--dismiss", action="append", help="Prompt text or key; repeatable.")
    rule.add_argument("--withdraw", help="Return one prompt to pending.")
    rule.add_argument("--note")
    rule.add_argument("--by", help="Who ruled.")
    rule.set_defaults(run=_decide_prompt)

    volumes = verbs.add_parser("volumes", help="Look up search volume for suggested prompts.")
    volumes.add_argument("--project", required=True)
    volumes.add_argument("--top", type=int, default=40, help="The widest-seen new prompts.")
    volumes.add_argument("--plain", action="store_true", help="Leave out rows naming a brand.")
    volumes.add_argument("--max-units", type=int, help="Hard cap in Semrush units for this pass.")
    volumes.add_argument("--approve-spend", action="store_true")
    volumes.set_defaults(run=_volumes)

    advice = verbs.add_parser("advice", help="List the priorities and write advice about them.")
    advice.add_argument("--project", required=True)
    advice.add_argument("--period", help="latest (default), all, YYYY-MM or YYYY-Www.")
    advice.add_argument("--per-section", type=int, help="Gaps written about per section.")
    advice.add_argument("--budget", type=float, help="Hard cap in USD for this pass.")
    advice.add_argument("--approve-spend", action="store_true")
    advice.set_defaults(run=_advice)

    ruling = verbs.add_parser("decide-advice", help="Rule on advice cards.")
    ruling.add_argument("--project", required=True)
    ruling.add_argument("--approve", action="append", help="Card id; repeatable.")
    ruling.add_argument("--dismiss", action="append", help="Card id; repeatable.")
    ruling.add_argument("--pending", action="append", help="Return a card to not reviewed.")
    ruling.add_argument("--by", help="Who ruled.")
    ruling.set_defaults(run=_decide_advice)

    export = verbs.add_parser("export", help="Write the research workbook.")
    export.add_argument("--project", required=True)
    export.add_argument("--out", required=True)
    export.set_defaults(run=_export)

    args = parser.parse_args(argv)
    return int(args.run(args))


if __name__ == "__main__":
    raise SystemExit(main())
