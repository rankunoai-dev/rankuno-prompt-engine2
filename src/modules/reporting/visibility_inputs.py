"""What the paid passes have stored about a project, gathered for the overview (ADR 0034).

The overview itself is pure: stored answers and an `Enrichment` in, tables out.
This module is the one place that knows which tables an `Enrichment` is read
from (research's brand tables, enrichment's volume and traffic tables), so a
route, a script and a test all hand `build_overview` the same thing.
Everything here is a read. No vendor is called and no pass is started.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence

from src.modules.enrichment.keywords import candidates
from src.modules.enrichment.schemas import PromptRef
from src.modules.enrichment.store import EnrichmentStore
from src.modules.reporting.visibility import Enrichment, VisibilityOverview
from src.modules.research.brands import SampleKey
from src.modules.research.store import ResearchStore

__all__ = ["load_enrichment", "prompt_refs", "top_cited_domains"]

_READ_STATUSES = ("ok", "empty")


def _read_keys(conn: sqlite3.Connection, prompt_ids: Sequence[str]) -> frozenset[SampleKey]:
    """Answers a discovery pass has read, under any judge model or rubric.

    `ResearchStore.scanned_keys` answers "what may this pass skip" and is
    therefore keyed by model and rubric. Coverage asks a different question:
    has anybody read this answer at all.
    """
    rows = conn.execute(
        "SELECT prompt_id, run_id, engine, captured_at FROM brand_scans "
        "WHERE prompt_id IN (SELECT value FROM json_each(?)) AND status IN (?, ?)",
        (json.dumps(list(prompt_ids)), *_READ_STATUSES),
    ).fetchall()
    return frozenset((str(r[0]), str(r[1]), str(r[2]), str(r[3])) for r in rows)


def prompt_refs(conn: sqlite3.Connection, lob: str) -> list[PromptRef]:
    """Every prompt of a line of business, with what resolving its keyword needs.

    The overview is scoped by line of business, as the workbook is (ADR 0029),
    so its enrichment is read for the same prompts and not only for the ones a
    project tracks today.
    """
    rows = conn.execute(
        "SELECT prompt_id, prompt_text, core_keyword, search_volume FROM prompts "
        "WHERE lob = ? ORDER BY prompt_id",
        (lob,),
    ).fetchall()
    return [
        PromptRef(
            prompt_id=str(row[0]),
            prompt_text=str(row[1] or ""),
            core_keyword=str(row[2] or ""),
            stored_volume=int(row[3] or 0),
        )
        for row in rows
    ]


def load_enrichment(
    conn: sqlite3.Connection,
    research: ResearchStore,
    *,
    project_id: str,
    lob: str,
    vendor: EnrichmentStore | None = None,
    database: str = "",
) -> Enrichment:
    """Everything the paid passes have stored for one project.

    Args:
        conn: A connection to the tracker database. Only read.
        research: The research store over the same file; its tables exist once
            it has been constructed, which is why it is passed in and not built here.
        project_id: Rulings are per project.
        lob: The project's line of business.
        vendor: The store of search volumes and organic traffic, for the same
            reason passed in. `None` leaves every such figure "not looked up".
        database: The Semrush regional database of the project's market. A
            volume fetched for another market is not this project's volume.
    """
    refs = prompt_refs(conn, lob)
    if not refs:
        return Enrichment(database=database)
    prompt_ids = [ref.prompt_id for ref in refs]
    sightings = research.sightings(prompt_ids)
    read = _read_keys(conn, prompt_ids)
    decisions = research.decisions(project_id)
    # What kind of page an address is does not depend on the market, so the stored
    # readings are used with or without a Semrush database.
    page_types = vendor.page_types() if vendor is not None else {}
    if vendor is None or not database:
        return Enrichment(
            sightings=sightings,
            read=read,
            decisions=decisions,
            database=database,
            page_types=page_types,
        )
    keyword_map = {pid: r.keyword for pid, r in vendor.keyword_map(prompt_ids).items()}
    phrases = sorted(
        {phrase for ref in refs for phrase, _ in candidates(ref, keyword_map.get(ref.prompt_id))}
    )
    return Enrichment(
        sightings=sightings,
        read=read,
        decisions=decisions,
        volumes=vendor.volumes(database, phrases),
        keyword_map=keyword_map,
        traffic=vendor.traffic(database),
        database=database,
        page_types=page_types,
    )


def top_cited_domains(overview: VisibilityOverview, top: int) -> list[str]:
    """The cited domains a traffic pass should ask about, most-cited first.

    Both source tables are read, because a domain that only ever appears where
    the brand is absent is exactly the one whose size a reader wants to know.
    A domain is ranked by the answers citing it; on a tie the one seen beside
    the brand comes first. Hosts that are not a domain (an IP address, a bare
    label) are left out: the vendor has no row for them and asking is a wasted
    request.
    """
    ranked = sorted(
        (
            (-row.answers, table, row.domain)
            for table, rows in enumerate((overview.cited_sources, overview.source_opportunities))
            for row in rows
        ),
    )
    out: dict[str, None] = {}
    for _answers, _table, domain in ranked:
        labels = domain.split(".")
        if len(labels) >= 2 and not labels[-1].isdigit() and all(labels):
            out.setdefault(domain)
    return list(out)[: max(0, top)]
