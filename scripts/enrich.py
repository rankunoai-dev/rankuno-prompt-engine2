r"""Search volume and organic traffic for what a project already stored (ADR 0034).

Five verbs, all on prompts and citations a project has already captured:

    plan     what a pass would look up and the most it could bill (spends nothing)
    volumes  look up search volume for the project's prompts (spends, capped)
    traffic  look up organic traffic for its most-cited domains (spends, capped)
    map      assign the keyword a prompt's demand belongs to, or withdraw it
    status   what is on file for the project today

`volumes` and `traffic` are the only verbs that spend. Each prints the worst
case in Semrush units and stops unless `--approve-spend` is given. A pass stops
before the lookup that could take it past `--max-units` (default
`SEMRUSH_ENRICHMENT_MAX_UNITS`). A lookup bills ten units when Semrush has a
row and nothing when it has none, so the worst case is an upper bound.

Usage (from the repository root, with the venv python):
    python scripts/enrich.py plan    --project e0fa6b8ef3fd
    python scripts/enrich.py volumes --project e0fa6b8ef3fd --approve-spend
    python scripts/enrich.py traffic --project e0fa6b8ef3fd --top 50 --approve-spend
    python scripts/enrich.py map     --project e0fa6b8ef3fd --prompt-id 0a1b2c3d4e5f6a7b \
        --keyword "triple quadrupole mass spectrometer"
    python scripts/enrich.py status  --project e0fa6b8ef3fd
"""

from __future__ import annotations

import argparse
import io
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.core.config import Settings, get_settings  # noqa: E402
from src.core.sqlite import connect  # noqa: E402
from src.integrations.semrush import SemrushClient  # noqa: E402
from src.integrations.usage import usage_context  # noqa: E402
from src.modules.control_plane.schemas import Project  # noqa: E402
from src.modules.control_plane.store import ProjectStore  # noqa: E402
from src.modules.enrichment.keywords import candidates, lookup_phrase  # noqa: E402
from src.modules.enrichment.schemas import PassSummary, PromptKeyword, PromptRef  # noqa: E402
from src.modules.enrichment.service import (  # noqa: E402
    UNITS_PER_LOOKUP,
    enrich_traffic,
    enrich_volumes,
    semrush_database,
    traffic_lookups,
    volume_lookups,
)
from src.modules.enrichment.store import EnrichmentStore  # noqa: E402
from src.modules.reporting.visibility import VisibilityOverview, build_overview  # noqa: E402
from src.modules.reporting.visibility_inputs import (  # noqa: E402
    load_enrichment,
    prompt_refs,
    top_cited_domains,
)
from src.modules.research.store import ResearchStore  # noqa: E402

_ALL_ROWS = 1_000_000


class _Loaded:
    """One project, its market, and the stores a verb needs."""

    def __init__(self, project_id: str) -> None:
        self.settings: Settings = get_settings()
        path = self.settings.tracker_db_path
        self.path = path
        self.project: Project = ProjectStore(path).get_project(project_id)
        self.vendor = EnrichmentStore(path)
        self.research = ResearchStore(path)
        self.database = semrush_database(
            self.project.locale.country if self.project.locale else None,
            self.settings.semrush_database,
        )
        listed = {p.prompt_id for p in ProjectStore(path).list_prompts(project_id)}
        with closing(connect(path)) as conn:
            refs = prompt_refs(conn, self.project.client.lob)
        # The prompts the project lists today; the whole line of business when it lists none.
        self.prompts: list[PromptRef] = [r for r in refs if r.prompt_id in listed] or refs

    def overview(self, period: str | None) -> VisibilityOverview:
        """The project's overview with every row, as the page would build it."""
        with closing(connect(self.path)) as conn:
            return build_overview(
                conn,
                self.project.client,
                period=period,
                limit=_ALL_ROWS,
                enrichment=load_enrichment(
                    conn,
                    self.research,
                    project_id=self.project.id,
                    lob=self.project.client.lob,
                    vendor=self.vendor,
                    database=self.database,
                ),
            )

    def wanted_volumes(self) -> list[str]:
        """Phrases a volume pass could still have to ask about, worst case."""
        ids = [p.prompt_id for p in self.prompts]
        mapping = {pid: r.keyword for pid, r in self.vendor.keyword_map(ids).items()}
        stored = self.vendor.volumes(self.database, _phrases(self.prompts, mapping))
        return volume_lookups(
            self.prompts,
            mapping,
            stored,
            now=datetime.now(UTC),
            ttl_days=self.settings.semrush_enrichment_ttl_days,
        )

    def wanted_traffic(self, period: str | None, top: int) -> tuple[list[str], list[str]]:
        """The top cited domains, and those of them with no figure in date."""
        domains = top_cited_domains(self.overview(period), top)
        return domains, traffic_lookups(
            domains,
            self.vendor.traffic(self.database, domains),
            now=datetime.now(UTC),
            ttl_days=self.settings.semrush_enrichment_ttl_days,
        )


def _phrases(prompts: list[PromptRef], mapping: dict[str, str]) -> list[str]:
    return sorted({ph for p in prompts for ph, _ in candidates(p, mapping.get(p.prompt_id))})


def _worst(lookups: int) -> str:
    return f"{lookups} lookup(s), at most {lookups * UNITS_PER_LOOKUP} Semrush units"


def _report(summary: PassSummary) -> None:
    print(summary.model_dump_json(indent=1))
    if summary.stopped == "budget":
        print(f"Stopped at the cap. {summary.remaining} lookup(s) are still wanted.")
    elif summary.stopped == "errors":
        print(f"Stopped after repeated failures: {summary.last_error}")


def _plan(args: argparse.Namespace) -> int:
    loaded = _Loaded(args.project)
    volumes = loaded.wanted_volumes()
    domains, traffic = loaded.wanted_traffic(args.period, args.top)
    cap = loaded.settings.semrush_enrichment_max_units
    print(f"{loaded.project.name}: Semrush database '{loaded.database}'")
    print(f"volumes: {len(loaded.prompts)} prompt(s); {_worst(len(volumes))}.")
    print(f"traffic: top {len(domains)} cited domain(s); {_worst(len(traffic))}.")
    print(f"One pass is capped at {cap} units (SEMRUSH_ENRICHMENT_MAX_UNITS). Nothing was spent.")
    return 0


def _client(loaded: _Loaded) -> SemrushClient | None:
    if loaded.settings.semrush_api_key is None:
        print("SEMRUSH_API_KEY is not set.")
        return None
    return SemrushClient(loaded.settings)


def _volumes(args: argparse.Namespace) -> int:
    loaded = _Loaded(args.project)
    wanted = loaded.wanted_volumes()
    cap = loaded.settings.semrush_enrichment_max_units if args.max_units is None else args.max_units
    print(
        f"{len(loaded.prompts)} prompt(s) on database '{loaded.database}': {_worst(len(wanted))}; "
        f"hard cap {cap} units."
    )
    if not args.approve_spend:
        print("Nothing was spent. Re-run with --approve-spend to look them up.")
        return 0
    client = _client(loaded)
    if client is None:
        return 1
    with usage_context(source="enrichment"):
        summary = enrich_volumes(
            loaded.vendor,
            client,
            loaded.prompts,
            database=loaded.database,
            max_units=cap,
            ttl_days=loaded.settings.semrush_enrichment_ttl_days,
            progress=lambda d, t: print(f"  {d}/{t}", flush=True) if d % 25 == 0 else None,
        )
    _report(summary)
    return 0 if not summary.stopped else 2


def _traffic(args: argparse.Namespace) -> int:
    loaded = _Loaded(args.project)
    domains, wanted = loaded.wanted_traffic(args.period, args.top)
    cap = loaded.settings.semrush_enrichment_max_units if args.max_units is None else args.max_units
    print(
        f"top {len(domains)} cited domain(s) on database '{loaded.database}': "
        f"{_worst(len(wanted))}; hard cap {cap} units."
    )
    if not args.approve_spend:
        print("Nothing was spent. Re-run with --approve-spend to look them up.")
        return 0
    client = _client(loaded)
    if client is None:
        return 1
    with usage_context(source="enrichment"):
        summary = enrich_traffic(
            loaded.vendor,
            client,
            domains,
            database=loaded.database,
            max_units=cap,
            ttl_days=loaded.settings.semrush_enrichment_ttl_days,
            progress=lambda d, t: print(f"  {d}/{t}", flush=True) if d % 25 == 0 else None,
        )
    _report(summary)
    return 0 if not summary.stopped else 2


def _map(args: argparse.Namespace) -> int:
    loaded = _Loaded(args.project)
    known = {p.prompt_id: p for p in loaded.prompts}
    if args.prompt_id not in known:
        print(f"'{args.prompt_id}' is not a prompt of this project.")
        return 2
    if args.clear:
        removed = loaded.vendor.unmap_keyword(args.prompt_id)
        print("withdrawn" if removed else "no keyword was assigned")
        return 0
    keyword = lookup_phrase(args.keyword or "")
    if not keyword:
        print("Give --keyword (a searchable phrase) or --clear.")
        return 2
    loaded.vendor.map_keyword(
        PromptKeyword(
            prompt_id=args.prompt_id,
            keyword=keyword,
            note=args.note or "",
            decided_by=args.by or "",
            decided_at=datetime.now(UTC),
        )
    )
    print(f"{args.prompt_id}: '{known[args.prompt_id].prompt_text[:70]}' -> '{keyword}'")
    return 0


def _status(args: argparse.Namespace) -> int:
    loaded = _Loaded(args.project)
    overview = loaded.overview(args.period)
    cover, head = overview.enrichment, overview.headline
    print(f"{loaded.project.name}: period {overview.scope.period}, database '{loaded.database}'")
    print(
        f"volume : {cover.volume_known} known, {cover.volume_no_data} no data, "
        f"{cover.volume_pending} not looked up (as of {cover.volume_as_of or 'never'})"
    )
    print(
        f"traffic: {cover.traffic_known} known, {cover.traffic_no_data} no data, "
        f"{cover.traffic_pending} not looked up (as of {cover.traffic_as_of or 'never'})"
    )
    print(
        f"search volume {head.search_volume} over {head.volume_keywords} keyword(s); "
        f"AI-adjusted {head.ai_volume}; audience {head.audience}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run one verb."""
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    verbs = parser.add_subparsers(dest="verb", required=True)

    def scoped(name: str, text: str) -> argparse.ArgumentParser:
        verb = verbs.add_parser(name, help=text)
        verb.add_argument("--project", required=True)
        return verb

    plan = scoped("plan", "What a pass would look up, and the most it could bill.")
    plan.add_argument("--period", help="latest (default), all, or YYYY-MM.")
    plan.add_argument("--top", type=int, default=50, help="Cited domains to consider.")
    plan.set_defaults(run=_plan)

    volumes = scoped("volumes", "Look up search volume for the project's prompts.")
    volumes.add_argument("--max-units", type=int, help="Hard cap in Semrush units for this pass.")
    volumes.add_argument("--approve-spend", action="store_true")
    volumes.set_defaults(run=_volumes)

    traffic = scoped("traffic", "Look up organic traffic for the most-cited domains.")
    traffic.add_argument("--period", help="latest (default), all, or YYYY-MM.")
    traffic.add_argument("--top", type=int, default=50, help="Cited domains to look up.")
    traffic.add_argument("--max-units", type=int, help="Hard cap in Semrush units for this pass.")
    traffic.add_argument("--approve-spend", action="store_true")
    traffic.set_defaults(run=_traffic)

    assign = scoped("map", "Assign the keyword a prompt's demand belongs to.")
    assign.add_argument("--prompt-id", required=True)
    assign.add_argument("--keyword")
    assign.add_argument("--clear", action="store_true", help="Withdraw the assignment.")
    assign.add_argument("--note")
    assign.add_argument("--by", help="Who assigned it.")
    assign.set_defaults(run=_map)

    status = scoped("status", "What is on file for the project today.")
    status.add_argument("--period", help="latest (default), all, or YYYY-MM.")
    status.set_defaults(run=_status)

    args = parser.parse_args(argv)
    return int(args.run(args))


if __name__ == "__main__":
    raise SystemExit(main())
