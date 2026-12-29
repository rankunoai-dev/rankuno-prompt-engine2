r"""Per-prompt data workbooks over a chosen set of runs (ADR 0029).

The executive report (ADR 0024) is a PDF that says what happened. This is the
other half: the sheet an analyst actually works in, one row per prompt x
platform, with every citation and every answer behind the numbers.

Three rules decide how a rate is computed when more than one run is in scope,
and they are the whole reason this module exists rather than a `--run-id` flag
on a script:

* **Runs pool; percentages are never averaged.** Eight of twelve answers cited
  the brand, so the rate is 67% - not the mean of 50%, 100% and 50%. A mean of
  ratios lets a run that produced one usable answer weigh as much as a run that
  produced six, which is how a crawl that half failed ends up moving a client's
  headline number. This is the same rule ADR 0020 set for the Wilson band and
  ADR 0025 set for stability, and the three figures must agree.
* **The band comes with the rate.** The only reason to pool several runs is to
  narrow the interval, so hiding it would defeat the feature. One answer gets
  no band at all, because one answer is not a sample of anything.
* **Per-run rates stay visible.** Pooling answers the question "what is the
  number"; the per-run column answers "did the runs agree", which is the one an
  analyst needs before quoting the number. A pooled 67% built from 100%, 0% and
  100% is a different finding from one built from three runs at 67%.

Layout follows the scope. Up to two answers per pair keeps the agreed
side-by-side columns ("First Run" / "Second Run"), so a workbook of the same
capture reads exactly as the ones already sent to clients. Past that, two
columns cannot hold six answers: the pair row carries the pooled figures and
the answers move to an `Answers` sheet, one row each, with the run and the
capture time against them. Nothing is dropped either way.

The client brand is highlighted red and named competitors blue inside the cell
text, because nothing should depend on a reader spotting a name in three
thousand characters of prose.
"""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.chart import Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from src.core.domains import registrable_domain, unwrap_redirect
from src.core.logger import get_logger
from src.core.stats import wilson_interval
from src.core.xlsx_charts import (
    CLIENT,
    CLIENT_LIGHT,
    NEUTRAL,
    RIVAL,
    THIRD,
    bar_chart,
    doughnut_chart,
    engine_color,
    engine_rank,
    whole_percent,
)
from src.modules.prompt_tracking.mentions import term_regex

__all__ = [
    "load_judgements",
    "sentiment_columns",
    "MEDIA_DOMAINS",
    "WorkbookOptions",
    "WorkbookResult",
    "build_rows",
    "build_workbook",
    "collect",
    "highlight",
    "resolve_runs",
]

_logger = get_logger("modules.reporting.workbook")

#: Excel refuses a cell longer than this.
CELL_LIMIT: Final = 32_000

#: Past this many usable answers in a pair, two answer columns cannot hold them
#: and the workbook switches to the pooled layout with an `Answers` sheet.
PAIRED_LIMIT: Final = 2

ENGINE_LABEL: Final = {
    "GOOGLE_AI_OVERVIEW": "Google AI Overview",
    "GOOGLE_AI_MODE": "Google AI Mode",
    "CHATGPT_SEARCH": "ChatGPT Search",
    "COPILOT": "Microsoft Copilot",
    "PERPLEXITY": "Perplexity",
    "GEMINI": "Gemini",
}

BRAND_INK: Final = InlineFont(b=True, color="C00000")  # red: the client
RIVAL_INK: Final = InlineFont(b=True, color="1F4E79")  # blue: a named competitor

#: Publishers, comparison sites, broadcasters and forums seen citing in the
#: insurance and retirement category, across Canada, the US and Hong Kong.
#: A named list, not an inference: "publisher or carrier?" cannot be read off a
#: URL. A carrier's own site is never one. Extend per project with
#: `WorkbookOptions.media_domains`.
MEDIA_DOMAINS: frozenset[str] = frozenset(
    {
        # North American personal-finance publishers and comparison sites
        "nerdwallet.com",
        "policygenius.com",
        "ratehub.ca",
        "usnews.com",
        "kiplinger.com",
        "investopedia.com",
        "bankrate.com",
        "morningstar.com",
        "moneysense.ca",
        "wowa.ca",
        "ebsource.com",
        "aeva.ca",
        "goklaim.com",
        "insure.com",
        "valuepenguin.com",
        "smartasset.com",
        "fool.com",
        "lifehappens.org",
        "insurancebusinessmag.com",
        # Hong Kong comparison sites and brokers
        "moneyhero.com.hk",
        "10life.com",
        "bowtie.com.hk",
        "alea.care",
        "brokers.hk",
        "giraffy.com",
        # News and business press
        "wsj.com",
        "forbes.com",
        "cnbc.com",
        "bloomberg.com",
        "reuters.com",
        "ft.com",
        "businessinsider.com",
        "marketwatch.com",
        "thestar.com",
        "theglobeandmail.com",
        "financialpost.com",
        "cbc.ca",
        "ctvnews.ca",
        "bbc.com",
        "scmp.com",
        "hk01.com",
        # Platforms and user-generated sources
        "reddit.com",
        "youtube.com",
        "facebook.com",
        "quora.com",
        "linkedin.com",
        "wikipedia.org",
        "medium.com",
        "yahoo.com",
        "msn.com",
    }
)

#: The columns every workbook carries, in order, with their widths.
BASE_COLUMNS: Final[tuple[tuple[str, int], ...]] = (
    ("Section", 20),
    ("Prompt", 50),
    ("Platform", 17),
    ("Client Brand Cited", 11),
    ("Client Brand Citation rate", 15),
    ("Client Brand Mentioned", 11),
    ("Client Brand Mention rate", 15),
    ("Competitor Brand Cited", 22),
    ("Competitor Brand Citation rate", 15),
    ("Competitor Brand Mentioned", 22),
    ("Competitor Brand Mention rate", 15),
)

#: Added only when two runs are in scope: the familiar side-by-side view.
PAIRED_COLUMNS: Final[tuple[tuple[str, int], ...]] = (
    ("Citations - First Run", 44),
    ("Citations - Second Run", 44),
    ("Citations in Both", 38),
    ("Citation Overlap (%)", 11),
    ("Client Brand Mention Snippet - First Run", 56),
    ("Client Brand Mention Snippet - Second Run", 56),
    ("Competitor Brand Mention Snippet - First Run", 56),
    ("Competitor Brand Mention Snippet - Second Run", 56),
    ("Full Response - First Run", 70),
    ("Full Response - Second Run", 70),
)

#: Added instead when more runs are pooled. "Citations in Every Run" is the
#: generalisation of "Citations in Both"; the answers live on their own sheet.
POOLED_COLUMNS: Final[tuple[tuple[str, int], ...]] = (
    ("Runs in Scope", 11),
    ("Client Citation rate by Run", 46),
    ("Citations - All Runs", 56),
    ("Citations in Every Run", 40),
    ("Citation Stability (%)", 12),
    ("Client Brand Mention Snippets", 60),
    ("Competitor Brand Mention Snippets", 60),
    ("Answers", 16),
)

TAIL_COLUMNS: Final[tuple[tuple[str, int], ...]] = (
    ("Media Outlet Cited?", 11),
    ("Media Outlet", 40),
    ("Note", 48),
)

#: The entity the judge writes against the client's own sentences (ADR 0021).
CLIENT_ENTITY: Final = "client"

#: The judge's verdict when a term matched text that is not about the brand at
#: all - "S3 bucket" for a dealer called S3. These are counted and reported
#: separately rather than dropped, because a term that mostly lands here is a
#: detection fault the analyst has to know about before quoting any rate.
NOT_ABOUT: Final = "not_about_brand"

#: Sentiment columns for the client, which every sheet carries.
SENTIMENT_CLIENT_COLUMNS: Final[tuple[tuple[str, int], ...]] = (
    ("Client Cited vs Mentioned", 24),
    ("Client Mention Sentiment", 18),
    ("Client Sentiment Rate", 38),
    ("Client Mention Attributes", 34),
)


def sentiment_columns(options: WorkbookOptions, *, pooled: bool) -> tuple[tuple[str, int], ...]:
    """Client sentiment columns, then three per named competitor.

    Competitor columns are per rival rather than pooled because "a competitor
    was spoken about warmly" is not an actionable finding: which one decides
    whether anything is done about it. The width is the cost - eight rivals add
    twenty-four columns - so a project that names none gets the client block
    alone.
    """
    columns = list(SENTIMENT_CLIENT_COLUMNS)
    if pooled:
        columns.append(("Client Sentiment Snippets", 60))
    else:
        columns.append(("Client Sentiment Snippet - First Run", 56))
        columns.append(("Client Sentiment Snippet - Second Run", 56))
    for name in options.competitor_names:
        columns.append((f"{name} Sentiment", 20))
        columns.append((f"{name} Attributes", 28))
        columns.append((f"{name} Sentiment Snippet", 56))
    return tuple(columns)


#: Headers of the columns whose text carries brand highlighting.
RICH_HEADERS: Final = frozenset(
    {
        "Citations - First Run",
        "Citations - Second Run",
        "Citations in Both",
        "Citations - All Runs",
        "Citations in Every Run",
        "Client Brand Mention Snippet - First Run",
        "Client Brand Mention Snippet - Second Run",
        "Competitor Brand Mention Snippet - First Run",
        "Competitor Brand Mention Snippet - Second Run",
        "Client Brand Mention Snippets",
        "Competitor Brand Mention Snippets",
        "Client Sentiment Snippet - First Run",
        "Client Sentiment Snippet - Second Run",
        "Client Sentiment Snippets",
        "Full Response - First Run",
        "Full Response - Second Run",
        "Media Outlet",
        "Answer",
        "Top Cited Domains",
        "Sample Citation Claims",
        "Likely Reason & Evidence",
        "Competitors Cited",
        "Competitors Mentioned",
        "First Brand Named",
    }
)


def _is_rich(name: str) -> bool:
    """Does this column carry brand-highlighted text?

    Competitor sentiment headers are built from the rival's own name, so they
    cannot be listed in `RICH_HEADERS` up front and are matched by suffix.
    """
    return name in RICH_HEADERS or name.endswith(("Sentiment Snippet", "Sentiment Snippets"))


#: The four buckets every prompt x platform pair falls into.
GAP_COMPETITORS_WIN: Final = "1. Competitors win (client missing)"
GAP_BOTH: Final = "2. Both client and competitors"
GAP_CLIENT_WINS: Final = "3. Client wins (competitors missing)"
GAP_NEITHER: Final = "4. Neither cited nor mentioned"
GAP_ORDER: Final = (GAP_COMPETITORS_WIN, GAP_BOTH, GAP_CLIENT_WINS, GAP_NEITHER)

PRIORITY_ORDER: Final = {"High": 0, "Medium": 1, "Low": 2}

GAP_COLUMNS: Final[tuple[tuple[str, int], ...]] = (
    ("Priority", 10),
    ("Section", 24),
    ("Prompt", 50),
    ("Platform", 17),
    ("Gap Category", 30),
    ("Client Cited", 11),
    ("Client Mentioned", 11),
    ("Competitors Cited", 26),
    ("Competitors Mentioned", 26),
    ("First Brand Named", 16),
    ("Client Organic Rank", 14),
    ("Competitor Organic Ranks", 26),
    ("Client Pages Read, Never Cited (project-wide)", 30),
    ("Top Cited Domains", 44),
    ("Sample Citation Claims", 60),
    ("Likely Reason & Evidence", 60),
)

ANSWER_COLUMNS: Final[tuple[tuple[str, int], ...]] = (
    ("Prompt", 50),
    ("Platform", 17),
    ("Run", 20),
    ("Captured at (UTC)", 20),
    ("Client Cited", 11),
    ("Citations", 50),
    ("Answer", 90),
)


@dataclass(frozen=True)
class WorkbookOptions:
    """Everything a workbook needs beyond the stored answers.

    Brand and competitor terms drive the highlighting; the domains drive the
    counting. They are separate because a brand is named in prose and cited as
    a domain, and the two lists rarely match.
    """

    project_id: str = ""
    """Needed only to join inbound crawler logs, which are stored per project."""
    market: str = "Report"
    brand_terms: tuple[str, ...] = ()
    client_domains: tuple[str, ...] = ()
    competitor_names: tuple[str, ...] = ()
    competitor_domains: tuple[str, ...] = ()
    media_domains: tuple[str, ...] = ()
    include_summary: bool = True
    """The one-page platform standings and the four gap buckets."""
    include_gap_analysis: bool = True
    """One row per pair with organic rank and the evidence behind the gap."""
    include_sentiment: bool = True
    """Per-sentence sentiment from the judge (ADR 0021), client and rivals."""
    collapse_identical: bool = True
    """Count a byte-identical answer once. An identical answer is one
    observation however many times a vendor served it, and a vendor cache has
    already made a whole market's stability figures meaningless once."""

    @property
    def media(self) -> frozenset[str]:
        """The curated list plus this project's additions."""
        return MEDIA_DOMAINS | {d.lower().lstrip(".") for d in self.media_domains}


@dataclass
class WorkbookResult:
    """The bytes and what went into them, for the record row and the log."""

    data: bytes
    rows: int = 0
    flagged: int = 0
    """Rows carrying a Note: something an analyst must read before quoting."""
    runs: tuple[str, ...] = ()
    answers: int = 0
    pooled: bool = False
    """True when the scope exceeded two answers and the layout switched."""
    first_run_at: datetime | None = None
    last_run_at: datetime | None = None
    engines: tuple[str, ...] = field(default_factory=tuple)
    gaps: dict[str, int] = field(default_factory=dict)
    """Pair counts per gap bucket, for the record row and the UI."""
    facts: list[dict[str, Any]] = field(default_factory=list)
    """Per-pair counts, so another format can be written from the same numbers."""
    headers: tuple[str, ...] = ()
    table: list[list[Any]] = field(default_factory=list)
    """The market sheet as plain values, for the CSV. Carried rather than
    rebuilt: a CSV recomputed from the database could disagree with the
    workbook downloaded beside it."""


# -- run selection --------------------------------------------------------


def resolve_runs(
    conn: sqlite3.Connection,
    lob: str,
    *,
    run_ids: list[str] | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 50,
) -> list[tuple[str, datetime]]:
    """The runs a request selects, oldest first, with their start times.

    Explicit ids win. Failing those, a date window over `started_at`. Failing
    both, the newest run alone: pooling every run a prompt was ever sampled in
    would turn "1 of 2" into "55 of 73" and mix captures taken weeks apart.

    Ids are checked against the database rather than trusted, so a caller
    cannot widen its own scope past this project's line of business by sending
    another project's run id.
    """
    owned = conn.execute(
        "SELECT run_id, started_at FROM runs WHERE lob = ? ORDER BY started_at", (lob,)
    ).fetchall()
    rows = [(str(r[0]), _as_utc(str(r[1]))) for r in owned]

    if run_ids:
        wanted = set(run_ids)
        return [row for row in rows if row[0] in wanted][:limit]
    if date_from or date_to:
        lo = date_from or datetime.min.replace(tzinfo=UTC)
        hi = date_to or datetime.max.replace(tzinfo=UTC)
        return [row for row in rows if lo <= row[1] <= hi][:limit]
    return rows[-1:]


def _as_utc(stamp: str) -> datetime:
    """A stored timestamp as an aware UTC datetime; naive values are read as UTC."""
    try:
        parsed = datetime.fromisoformat(stamp)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


# -- reading stored answers -----------------------------------------------


def _loads(raw: Any) -> list[Any]:
    """A stored JSON list, or an empty one."""
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _pattern(terms: tuple[str, ...]) -> re.Pattern[str] | None:
    """One word-bounded, case-insensitive alternation over `terms`."""
    cleaned = sorted({t.strip() for t in terms if t.strip()}, key=len, reverse=True)
    if not cleaned:
        return None
    return re.compile(rf"(?<!\w)({'|'.join(term_regex(t) for t in cleaned)})(?!\w)", re.IGNORECASE)


def _owned(domain: str, domains: tuple[str, ...]) -> bool:
    """True when `domain` is one of `domains`, or a subdomain of one."""
    d = domain.lower().lstrip(".")
    return any(d == c or d.endswith("." + c) for c in domains)


def highlight(
    text: str, brand: re.Pattern[str] | None, rival: re.Pattern[str] | None
) -> CellRichText | str:
    """`text` with the brand red and competitors blue, as Excel rich text.

    A run of whitespace alone joins the highlighted run beside it. openpyxl
    writes such a run without `xml:space="preserve"`, and Excel then refuses to
    open the whole file: two names with one space between them were enough.
    """
    if not text:
        return ""
    clipped = text[:CELL_LIMIT]
    spans: list[tuple[int, int, InlineFont]] = []
    for pattern, ink in ((brand, BRAND_INK), (rival, RIVAL_INK)):
        if pattern is None:
            continue
        spans.extend((m.start(), m.end(), ink) for m in pattern.finditer(clipped))
    if not spans:
        return clipped
    spans.sort(key=lambda s: s[0])
    rich = CellRichText()
    cursor = 0
    for start, end, ink in spans:
        if start < cursor:  # overlapping match; the first wins
            continue
        lead = clipped[cursor:start]
        if lead.strip():
            rich.append(lead)
            lead = ""
        rich.append(TextBlock(ink, lead + clipped[start:end]))
        cursor = end
    tail = clipped[cursor:]
    if tail.strip():
        rich.append(tail)
    elif tail:
        last = rich.pop()
        rich.append(TextBlock(last.font, last.text + tail))
    return rich


def _citations(sample: Any) -> tuple[list[str], list[str], list[str], int]:
    """Readable lines, bare URLs, the domains behind them, and the unresolved count."""
    lines: list[str] = []
    urls: list[str] = []
    domains: list[str] = []
    unresolved = 0
    for link in _loads(sample["citation_links"]):
        if not isinstance(link, dict):
            continue
        raw = str(link.get("url") or "")
        if not raw:
            continue
        # Recomputed, not trusted from the row: captures taken before the
        # connector learned to unwrap Google's `url?...url=` stored the
        # wrapper's own domain.
        url = unwrap_redirect(raw)
        domain = registrable_domain(url) or str(link.get("domain") or "")
        urls.append(url)
        domains.append(domain)
        mark = ""
        if url == raw and link.get("resolved") is False:
            unresolved += 1
            mark = (
                "  [redirect: domain inferred]"
                if domain != "google.com"
                else "  [redirect: destination unknown]"
            )
        lines.append(f"{link.get('position', len(lines) + 1)}. {domain} - {url}{mark}")
    return lines, urls, domains, unresolved


def _snippets(sample: Any) -> tuple[list[str], list[str], bool, list[str]]:
    """Client sentences, competitor sentences, whether the brand was named, rivals named."""
    client: list[str] = []
    rival: list[str] = []
    named: list[str] = []
    brand_named = False
    for mention in _loads(sample["mentions"]):
        if not isinstance(mention, dict):
            continue
        entity = str(mention.get("entity") or "")
        snippet = str(mention.get("snippet") or "").strip()
        if entity == "client":
            brand_named = True
            if snippet and snippet not in client:
                client.append(snippet)
        elif entity:
            named.append(entity)
            if snippet and snippet not in rival:
                rival.append(snippet)
    return client, rival, brand_named, sorted(set(named))


def collect(
    conn: sqlite3.Connection,
    lob: str,
    run_ids: list[str],
    *,
    collapse_identical: bool = True,
) -> list[dict[str, Any]]:
    """Every prompt x platform pair for `lob`, with its answers in capture order.

    A pair is emitted even when every answer failed, so a prompt never silently
    disappears from a sheet the client counts rows in.
    """
    conn.row_factory = sqlite3.Row
    where = "p.lob = ?"
    params: list[Any] = [lob]
    if run_ids:
        where += f" and s.run_id in ({','.join('?' * len(run_ids))})"
        params.extend(run_ids)
    rows = conn.execute(
        f"""
        select p.prompt_id, p.prompt_text, p.subtopic, p.first_seen,
               s.run_id, s.engine, s.captured_at, s.web_triggered, s.client_cited,
               s.citation_links, s.mentions, s.answer_text, s.answer_excerpt,
               s.citation_claims
        from prompts p join answer_samples s on s.prompt_id = p.prompt_id
        where {where}
        order by p.first_seen, p.prompt_id, s.engine, s.captured_at
        """,  # noqa: S608 - `where` is literals plus `?` placeholders
        params,
    ).fetchall()

    grouped: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    meta: dict[str, sqlite3.Row] = {}
    order: list[str] = []
    for row in rows:
        grouped[(row["prompt_id"], row["engine"])].append(row)
        if row["prompt_id"] not in meta:
            meta[row["prompt_id"]] = row
            order.append(row["prompt_id"])

    expected = _planned_samples(conn, lob, run_ids)
    all_engines = sorted({k[1] for k in grouped} | {k[1] for k in expected})
    out: list[dict[str, Any]] = []
    for prompt_id in order:
        head = meta[prompt_id]
        for engine in all_engines:
            samples = list(grouped[(prompt_id, engine)])
            collapsed = 0
            if collapse_identical and samples:
                unique: list[sqlite3.Row] = []
                seen: set[str] = set()
                for sample in samples:
                    body = str(sample["answer_text"] or sample["answer_excerpt"] or "")
                    if body and body in seen:
                        collapsed += 1
                        continue
                    seen.add(body)
                    unique.append(sample)
                samples = unique
            out.append(
                {
                    "prompt_id": prompt_id,
                    "prompt": head["prompt_text"],
                    "section": head["subtopic"] or "",
                    "engine": engine,
                    "samples": samples,
                    "collapsed": collapsed,
                    "expected": expected.get((prompt_id, engine), (len(samples), 0)),
                }
            )
    return out


def load_judgements(
    conn: sqlite3.Connection, lob: str, run_ids: list[str]
) -> dict[tuple[str, str], list[sqlite3.Row]]:
    """Sentiment judgements per prompt x platform pair, in capture order.

    Read separately from `collect` because judgements are keyed per *sentence*,
    not per answer: one answer can carry several brand sentences, and a pair can
    carry none at all. A project that never ran the judge yields an empty map
    and the sentiment columns stay blank rather than reading as neutral.
    """
    conn.row_factory = sqlite3.Row
    where = "p.lob = ?"
    params: list[Any] = [lob]
    if run_ids:
        where += f" and j.run_id in ({','.join('?' * len(run_ids))})"
        params.extend(run_ids)
    out: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    rows = conn.execute(
        f"""
        select j.prompt_id, j.engine, j.run_id, j.captured_at, j.entity, j.term,
               j.sentence, j.status, j.polarity, j.attributes, j.confidence
        from mention_judgements j join prompts p on p.prompt_id = j.prompt_id
        where {where}
        order by j.captured_at, j.entity, j.sentence_sha1
        """,  # noqa: S608 - `where` is literals plus `?` placeholders
        params,
    ).fetchall()
    for row in rows:
        out[(row["prompt_id"], row["engine"])].append(row)
    return out


def _tally(rows: list[sqlite3.Row]) -> tuple[Counter[str], int]:
    """Polarity counts for the sentences the judge could read, plus the discards.

    `not_about_brand` is pulled out of the counts: it is not a sentiment, it is
    the judge saying the term matched something else entirely.
    """
    counts: Counter[str] = Counter(
        str(row["polarity"]) for row in rows if str(row["status"]) == "ok"
    )
    ignored = counts.pop(NOT_ABOUT, 0)
    return counts, ignored


def _verdict(counts: Counter[str], ignored: int) -> str:
    """`positive`, `negative`, `mixed`, or why there is no verdict at all.

    A tie is reported as "mixed" rather than resolved by an order of
    preference, because picking a winner from two equal counts invents a
    finding the sentences do not support.
    """
    judged = sum(counts.values())
    if not judged:
        return f"no verdict ({ignored} not about the brand)" if ignored else ""
    top = max(counts.values())
    leaders = sorted(polarity for polarity, n in counts.items() if n == top)
    return leaders[0] if len(leaders) == 1 else "mixed"


def _verdict_rate(counts: Counter[str], ignored: int) -> str:
    """`3 positive, 1 neutral of 4 sentences` - pooled counts, never a mean.

    Sentences pool exactly as answers do: four sentences across two answers is
    one denominator of four, not the mean of two per-answer splits.
    """
    judged = sum(counts.values())
    if not judged:
        return f"0 of 0 sentences; {ignored} not about the brand" if ignored else "n/a"
    parts = ", ".join(
        f"{n} {polarity}" for polarity, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    )
    text = f"{parts} of {judged} sentence(s)"
    if ignored:
        text += f"; {ignored} not about the brand"
    return text


def _attribute_text(rows: list[sqlite3.Row]) -> str:
    """`pricing (3), support (1)` - what the sentences were actually about."""
    tally: Counter[str] = Counter()
    for row in rows:
        if str(row["status"]) != "ok" or str(row["polarity"]) == NOT_ABOUT:
            continue
        for attribute in _loads(row["attributes"]):
            if isinstance(attribute, str) and attribute.strip():
                tally[attribute.strip()] += 1
    return ", ".join(
        f"{attribute} ({n})"
        for attribute, n in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))
    )


def _sentiment_snippets(rows: list[sqlite3.Row]) -> str:
    """The judged sentences verbatim, each prefixed with its polarity.

    Verbatim because a sentiment score nobody can check against the sentence
    behind it is not evidence. Repeats are collapsed: the same sentence judged
    on two platforms is one quote, not two.

    Sentences the judge read as being about something else sort to the end.
    They are kept, because an analyst has to be able to see what was discarded,
    but they are not the evidence - and a URL fragment printed above the one
    real sentence in a cell is how a reader concludes there is nothing to read.
    """
    seen: set[str] = set()
    scored: list[str] = []
    discarded: list[str] = []
    for row in rows:
        if str(row["status"]) != "ok":
            continue
        sentence = str(row["sentence"] or "").strip()
        if not sentence or sentence in seen:
            continue
        seen.add(sentence)
        polarity = str(row["polarity"])
        target = discarded if polarity == NOT_ABOUT else scored
        target.append(f"[{polarity}] {sentence}")
    return "\n\n".join(scored + discarded)


def _cited_vs_mentioned(cited: int, named: int, ok: int) -> str:
    """How the brand actually appeared: as a source, in the prose, or both.

    The distinction matters because the two are fixed by different work. Being
    named but never cited is an authority problem; being cited but never named
    means the answer used the client's page without crediting the brand.
    """
    if not ok:
        return "no data"
    if cited and named:
        return "Cited and mentioned"
    if cited:
        return "Cited only (not named in prose)"
    if named:
        return "Mentioned only (not cited)"
    return "Neither"


def _by_capture(
    rows: list[sqlite3.Row], captured: list[str], width: int
) -> list[list[sqlite3.Row]]:
    """Split judgements into one group per answer, in the sheet's run order.

    Matched on the capture timestamp, truncated to seconds: the judge copies it
    from the answer it read, but the two are written by different processes and
    only agree to that precision.
    """
    groups: list[list[sqlite3.Row]] = [[] for _ in range(width)]
    index = {stamp[:19]: i for i, stamp in enumerate(captured)}
    for row in rows:
        position = index.get(str(row["captured_at"] or "")[:19])
        if position is not None and position < width:
            groups[position].append(row)
    return groups


def _sentiment_cells(  # noqa: PLR0913 - one argument per column group
    rows: list[sqlite3.Row],
    options: WorkbookOptions,
    *,
    pooled: bool,
    captured: list[str],
    client_cited: int,
    client_named: int,
    ok: int,
) -> list[Any]:
    """The sentiment cells for one prompt x platform row, in column order."""
    grouped: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        grouped[str(row["entity"]).strip().lower()].append(row)

    client_rows = grouped.get(CLIENT_ENTITY, [])
    counts, ignored = _tally(client_rows)
    cells: list[Any] = [
        _cited_vs_mentioned(client_cited, client_named, ok),
        _verdict(counts, ignored),
        _verdict_rate(counts, ignored),
        _attribute_text(client_rows),
    ]
    if pooled:
        cells.append(_sentiment_snippets(client_rows))
    else:
        cells.extend(_sentiment_snippets(group) for group in _by_capture(client_rows, captured, 2))

    domains = dict(zip(options.competitor_names, options.competitor_domains, strict=False))
    for name in options.competitor_names:
        rival_rows = grouped.get(name.strip().lower(), [])
        if not rival_rows:
            domain = domains.get(name, "")
            rival_rows = grouped.get(domain.strip().lower(), []) if domain else []
        rival_counts, rival_ignored = _tally(rival_rows)
        verdict = _verdict(rival_counts, rival_ignored)
        rate = _verdict_rate(rival_counts, rival_ignored)
        cells.append(f"{verdict} - {rate}" if verdict else rate if rival_ignored else "")
        cells.append(_attribute_text(rival_rows))
        cells.append(_sentiment_snippets(rival_rows))
    return cells


def _planned_samples(
    conn: sqlite3.Connection, lob: str, run_ids: list[str]
) -> dict[tuple[str, str], tuple[int, int]]:
    """Planned and failed sample counts per pair, so a failure can be named."""
    where = "p.lob = ?"
    params: list[Any] = [lob]
    if run_ids:
        where += f" and s.run_id in ({','.join('?' * len(run_ids))})"
        params.extend(run_ids)
    sql = (
        "select s.prompt_id, s.engine, s.samples, s.failed_samples from snapshots s "  # noqa: S608 - literals plus placeholders
        f"join prompts p on p.prompt_id = s.prompt_id where {where}"
    )
    expected: dict[tuple[str, str], tuple[int, int]] = {}
    for snap in conn.execute(sql, params):
        key = (snap["prompt_id"], snap["engine"])
        planned, failed = expected.get(key, (0, 0))
        expected[key] = (planned + (snap["samples"] or 0), failed + (snap["failed_samples"] or 0))
    return expected


# -- rates ----------------------------------------------------------------


def _yes(hits: int, total: int) -> str:
    """Yes / No / no data, from a count of answers."""
    if not total:
        return "no data"
    return "Yes" if hits else "No"


def _rate(hits: int, total: int, *, band: bool = False) -> str:
    """`8 of 12 (67%)`, with the 95% band when asked and earned.

    The band is the point of pooling several runs, so it is shown whenever
    there is more than one answer. One answer gets none: a rate from a single
    observation is not a measurement, and a 3%-97% interval printed beside it
    only dresses that up.
    """
    if not total:
        return "n/a"
    text = f"{hits} of {total} ({round(100 * hits / total)}%)"
    if not band or total < 2:
        return text
    interval = wilson_interval(hits, total)
    if interval is None:
        return text
    low, high = interval
    return f"{text}  likely {round(100 * low)}%-{round(100 * high)}%"


def _per_run(by_run: dict[str, tuple[int, int]], labels: dict[str, str]) -> str:
    """`28 Nov: 1 of 2 (50%); 30 Nov: 2 of 2 (100%)` — did the runs agree?"""
    parts = []
    for run_id, (hits, total) in by_run.items():
        label = labels.get(run_id, run_id[:8])
        parts.append(f"{label}: {_rate(hits, total)}")
    return "; ".join(parts)


def _stability(per_run_urls: list[set[str]]) -> tuple[str, float | None]:
    """Share of cited URLs that every run agreed on, as text and a fraction.

    The two-run case is the intersection over the union - the overlap figure
    the existing workbooks carry. Past two runs it is the same formula over
    every run, which is strictly harsher and the honest reading of "the engine
    returns the same sources each time".
    """
    present = [u for u in per_run_urls if u]
    if len(present) < 2:
        return "n/a", None
    union: set[str] = set().union(*present)
    if not union:
        return "n/a", None
    every = set.intersection(*present)
    share = len(every) / len(union)
    return f"{round(100 * share)}%", share


def build_rows(
    pairs: list[dict[str, Any]],
    options: WorkbookOptions,
    run_labels: dict[str, str],
    *,
    pooled: bool,
    judgements: dict[tuple[str, str], list[sqlite3.Row]] | None = None,
) -> tuple[list[dict[str, Any]], list[list[Any]], list[dict[str, Any]]]:
    """Sheet rows, answer rows, and the per-pair facts behind both.

    Mentions are stored against a competitor's domain, so `competitor_names`
    and `competitor_domains` are zipped in the order given to turn `sunlife.ca`
    back into "Sun Life". An unmapped domain is shown as itself, never dropped.

    The third return value is what the Summary and Gap Analysis sheets are
    built from. They read these counts rather than recomputing them, because
    three sheets of one workbook disagreeing about the same brand is the
    failure this module exists to prevent.
    """
    friendly = dict(zip(options.competitor_domains, options.competitor_names, strict=False))
    media = options.media

    def _name(entity: str) -> str:
        return friendly.get(entity.lower().lstrip("."), entity)

    rows: list[dict[str, Any]] = []
    answer_rows: list[list[Any]] = []
    facts: list[dict[str, Any]] = []
    for pair in pairs:
        samples = pair["samples"]
        planned, failed = pair["expected"]
        ok = len(samples)
        engine_label = ENGINE_LABEL.get(pair["engine"], pair["engine"])

        lines: list[list[str]] = []
        urls: list[list[str]] = []
        client_snips: list[list[str]] = []
        rival_snips: list[list[str]] = []
        answers: list[str] = []
        media_hit: set[str] = set()
        rivals_cited_dom: set[str] = set()
        rivals_named: set[str] = set()
        by_run: dict[str, tuple[int, int]] = {}
        run_urls: dict[str, set[str]] = defaultdict(set)
        all_urls: dict[str, int] = defaultdict(int)
        all_urls_domains: dict[str, int] = defaultdict(int)
        rival_cited_runs: dict[str, int] = defaultdict(int)
        rival_named_runs: dict[str, int] = defaultdict(int)
        captured: list[str] = []
        claims: list[tuple[str, str]] = []
        first_brand = ""
        unresolved = 0
        client_cited = client_named = rival_cited = rival_named_n = no_search = 0
        recovered: set[str] = set()

        for sample in samples:
            run_id = str(sample["run_id"])
            line, url, domains, unres = _citations(sample)
            lines.append(line)
            urls.append(url)
            unresolved += unres
            run_urls[run_id] |= set(url)
            for one in dict.fromkeys(url):
                all_urls[one] += 1
            for one in dict.fromkeys(domains):
                if one:
                    all_urls_domains[one] += 1
            csnip, rsnip, named, entities = _snippets(sample)
            for entity in dict.fromkeys(entities):
                rival_named_runs[entity] += 1
            client_snips.append(csnip)
            rival_snips.append(rsnip)
            client_named += int(named)
            rival_named_n += int(bool(entities))
            rivals_named.update(entities)
            body = str(sample["answer_text"] or sample["answer_excerpt"] or "")
            answers.append(body)
            captured.append(str(sample["captured_at"] or ""))
            if not sample["web_triggered"]:
                no_search += 1

            if options.client_domains:
                owned = {d for d in domains if _owned(d, options.client_domains)}
                if owned and not sample["client_cited"]:
                    recovered |= owned
                hit_client = bool(owned)
            else:
                hit_client = bool(sample["client_cited"])
            client_cited += int(hit_client)
            hits, total = by_run.get(run_id, (0, 0))
            by_run[run_id] = (hits + int(hit_client), total + 1)

            rival_hit = {
                d
                for d in domains
                if options.competitor_domains and _owned(d, options.competitor_domains)
            }
            rival_cited += int(bool(rival_hit))
            rivals_cited_dom |= rival_hit
            for one in rival_hit:
                rival_cited_runs[one] += 1
            media_hit |= {d for d in domains if d in media}
            claims.extend(_claims(sample))
            if not first_brand:
                first_brand = _first_brand(body, options)

            if pooled:
                answer_rows.append(
                    [
                        pair["prompt"],
                        engine_label,
                        run_labels.get(run_id, run_id[:8]),
                        str(sample["captured_at"] or "")[:19],
                        "Yes" if hit_client else "No",
                        "\n".join(line),
                        body,
                    ]
                )

        head: list[Any] = [
            pair["section"],
            pair["prompt"],
            engine_label,
            _yes(client_cited, ok),
            _rate(client_cited, ok, band=True),
            _yes(client_named, ok),
            _rate(client_named, ok, band=True),
            f"Yes - {', '.join(sorted({_name(d) for d in rivals_cited_dom}))}"
            if rivals_cited_dom
            else _yes(0, ok),
            _rate(rival_cited, ok),
            f"Yes - {', '.join(sorted({_name(e) for e in rivals_named}))}"
            if rivals_named
            else _yes(0, ok),
            _rate(rival_named_n, ok),
        ]

        stability_text, stability = _stability(list(run_urls.values()))
        if pooled:
            every = set.intersection(*run_urls.values()) if run_urls else set()
            middle: list[Any] = [
                len(by_run),
                _per_run(by_run, run_labels),
                "\n".join(
                    f"{url}  [{count} of {ok} answer(s)]"
                    for url, count in sorted(all_urls.items(), key=lambda kv: (-kv[1], kv[0]))
                ),
                "\n".join(sorted(every)),
                stability_text,
                "\n\n".join(s for group in client_snips for s in group),
                "\n\n".join(s for group in rival_snips for s in group),
                f"{ok} on the Answers sheet" if ok else "none",
            ]
        else:
            while len(lines) < 2:
                lines.append([])
                urls.append([])
                client_snips.append([])
                rival_snips.append([])
                answers.append("")
            set_a, set_b = set(urls[0]), set(urls[1])
            both = sorted(set_a & set_b)
            union = set_a | set_b
            stability = len(both) / len(union) if union else None
            stability_text = f"{round(100 * stability)}%" if stability is not None else "n/a"
            middle = [
                "\n".join(lines[0]),
                "\n".join(lines[1]),
                "\n".join(both),
                stability_text,
                "\n\n".join(client_snips[0]),
                "\n\n".join(client_snips[1]),
                "\n\n".join(rival_snips[0]),
                "\n\n".join(rival_snips[1]),
                answers[0],
                answers[1],
            ]

        notes = _notes(
            pair,
            ok=ok,
            planned=planned,
            failed=failed,
            client_cited=client_cited,
            client_named=client_named,
            by_run=by_run,
            stability=stability,
            unresolved=unresolved,
            no_search=no_search,
            recovered=recovered,
        )
        sentiment: list[Any] = []
        if options.include_sentiment:
            sentiment = _sentiment_cells(
                (judgements or {}).get((pair.get("prompt_id", ""), pair["engine"]), []),
                options,
                pooled=pooled,
                captured=captured,
                client_cited=client_cited,
                client_named=client_named,
                ok=ok,
            )
        rows.append(
            {
                "cells": [
                    *head,
                    *middle,
                    *sentiment,
                    _yes(len(media_hit), ok),
                    ", ".join(sorted(media_hit)),
                    "; ".join(notes),
                ],
                "flagged": bool(notes),
            }
        )
        facts.append(
            {
                "prompt_id": pair.get("prompt_id", ""),
                "prompt": pair["prompt"],
                "section": pair["section"],
                "engine": pair["engine"],
                "engine_label": engine_label,
                "answers": ok,
                "client_cited": client_cited,
                "client_named": client_named,
                "rival_cited": rival_cited,
                "rival_named": rival_named_n,
                "rivals_cited": {_name(d) for d in rivals_cited_dom},
                "rivals_named": {_name(e) for e in rivals_named},
                "rival_cited_by": _by_entity(rival_cited_runs, _name, ok),
                "rival_named_by": _by_entity(rival_named_runs, _name, ok),
                "domains": dict(all_urls_domains),
                "urls": dict(all_urls),
                "media": set(media_hit),
                "claims": claims,
                "first_brand": first_brand,
            }
        )
    return rows, answer_rows, facts


def _by_entity(counts: dict[str, int], name: Callable[[str], str], answers: int) -> dict[str, str]:
    """`{"Sun Life": "2/2"}` — how often each rival appeared, by its display name."""
    out: dict[str, str] = {}
    for entity, hits in counts.items():
        out[name(entity)] = f"{hits}/{answers}" if answers else "no data"
    return out


def _claims(sample: Any) -> list[tuple[str, str]]:
    """(source, sentence) pairs the engine itself attributed, newest answer first.

    Only some engines return attributed sentences, and only captures made after
    the field was added carry them, so an absent column is normal and means
    "this engine did not say", not an error.
    """
    out: list[tuple[str, str]] = []
    for claim in _loads(_field(sample, "citation_claims")):
        if not isinstance(claim, dict):
            continue
        url = str(claim.get("url") or "").strip()
        sentence = str(claim.get("sentence") or "").strip()
        if url and sentence:
            out.append((registrable_domain(url) or url, sentence))
    return out


def _field(sample: Any, key: str) -> Any:
    """Read a column that older captures may not have, without raising."""
    try:
        return sample[key]
    except (IndexError, KeyError):
        return None


def _first_brand(text: str, options: WorkbookOptions) -> str:
    """Whichever tracked brand the answer names first, or "" if none.

    Order matters commercially: the brand named in the opening sentence is the
    one a reader takes as the recommendation, whatever the rest of the answer
    lists afterwards.
    """
    best: tuple[int, str] | None = None
    candidates: list[tuple[tuple[str, ...], str]] = []
    if options.brand_terms:
        candidates.append((options.brand_terms, options.brand_terms[0]))
    candidates.extend(((name,), name) for name in options.competitor_names if name)
    for terms, label in candidates:
        if not label:
            continue
        pattern = _pattern(tuple(terms))
        if pattern is None:
            continue
        found = pattern.search(text)
        if found and (best is None or found.start() < best[0]):
            best = (found.start(), label)
    return best[1] if best else ""


def gap_category(*, client: bool, rivals: bool) -> str:
    """Which of the four buckets a prompt x platform pair falls in.

    "Present" means cited or named: a brand the engine recommends in prose
    without linking is still in the answer, and treating it as absent would
    call the most common winnable case a total loss.
    """
    if rivals and not client:
        return GAP_COMPETITORS_WIN
    if rivals and client:
        return GAP_BOTH
    if client and not rivals:
        return GAP_CLIENT_WINS
    return GAP_NEITHER


def gap_priority(section: str, category: str, *, organic_rank: int | None) -> str:
    """How much attention this row deserves. The rule, stated rather than felt.

    No priority rule was recorded with the first workbook that carried this
    sheet, so this one is defined here and printed on the Method sheet. Three
    inputs, in order:

    * **Commercial intent.** A comparison or purchase question is where a
      citation converts; an awareness question rarely is.
    * **Whether the gap is winnable.** Competitors present and the client
      absent is the clearest loss. Nobody present at all is an open field,
      which is worth less than a contest being lost.
    * **Organic proximity.** Ranking in Google's top ten and still being
      skipped by the AI answer is a different, usually cheaper fix than not
      ranking at all, so it lifts the row.
    """
    commercial = any(
        word in section.lower()
        for word in ("comparative", "transactional", "purchase", "consideration", "evaluation")
    )
    if category == GAP_CLIENT_WINS:
        return "Low"
    contested = category in {GAP_COMPETITORS_WIN, GAP_BOTH}
    if commercial and contested:
        return "High"
    if contested and organic_rank is not None:
        # Already ranking and still skipped: the page exists, so this is cheap.
        return "High"
    if commercial or contested:
        return "Medium"
    return "Medium" if organic_rank is not None else "Low"


def _organic_ranks(
    conn: sqlite3.Connection, lob: str, run_ids: list[str]
) -> dict[str, tuple[int | None, dict[str, int]]]:
    """Newest organic position per prompt: the client's rank and each rival's.

    Read from the newest snapshot per prompt rather than pooled, because a rank
    is a point observation and averaging two of them describes no day.
    """
    where = "p.lob = ?"
    params: list[Any] = [lob]
    if run_ids:
        where += f" and o.run_id in ({','.join('?' * len(run_ids))})"
        params.extend(run_ids)
    sql = (
        "select o.prompt_id, o.client_position, o.competitor_positions, o.captured_at "  # noqa: S608 - literals plus placeholders
        f"from organic_snapshots o join prompts p on p.prompt_id = o.prompt_id where {where} "
        "order by o.captured_at"
    )
    out: dict[str, tuple[int | None, dict[str, int]]] = {}
    for row in conn.execute(sql, params):
        rivals: dict[str, int] = {}
        raw = row[2]
        try:
            parsed = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            parsed = {}
        if isinstance(parsed, dict):
            for domain, position in parsed.items():
                if isinstance(position, int):
                    rivals[str(domain)] = position
        position = row[1]
        out[str(row[0])] = (int(position) if position is not None else None, rivals)
    return out


def _read_not_cited(
    conn: sqlite3.Connection, options: WorkbookOptions, cited: set[str]
) -> list[str]:
    """Client pages an AI crawler fetched successfully and never cited.

    Project-wide, not per prompt: inbound logs record which URL a bot read, and
    nothing in an access log says which question it was answering. The column
    is labelled accordingly, and a per-prompt reading of it would be invented.

    Empty when no logs have been imported, which reads as "None" rather than as
    a claim that nothing was skipped.
    """
    if not options.project_id or not options.client_domains:
        return []
    try:
        rows = conn.execute(
            "select url_key, sum(s2xx) as ok from crawler_hits where project_id = ? "
            "group by url_key having ok > 0",
            (options.project_id,),
        ).fetchall()
    except sqlite3.Error:
        return []
    cited_paths = {u.lower().rstrip("/") for u in cited}
    skipped: list[str] = []
    for row in rows:
        url = str(row[0] or "")
        if not url:
            continue
        key = url.lower().rstrip("/")
        if any(key in c or c in key for c in cited_paths):
            continue
        skipped.append(url)
    return sorted(skipped)[:5]


def _rank_text(position: int | None, *, tracked: bool = True) -> str:
    """`#3`, or what is actually known about the absence of one.

    A project that does not track keyword rank has no snapshot at all, and
    printing "Not in top 10" for that would state a finding the data does not
    support - on every row, which reads as a site that ranks for nothing.
    """
    if position:
        return f"#{position}"
    return "Not in top 10" if tracked else "Rank not tracked"


def _reasons(
    fact: dict[str, Any],
    *,
    organic_rank: int | None,
    rival_ranks: dict[str, int],
    options: WorkbookOptions,
    tracked: bool = True,
) -> str:
    """Why this row looks the way it does, from evidence in the row itself.

    Every clause is checkable against another column. Nothing here is inferred
    about intent or about why an engine chose a source; the engines do not say,
    and a guess dressed as a finding is worse than a shorter list.
    """
    reasons: list[str] = []
    brand = options.brand_terms[0] if options.brand_terms else "The client"
    if fact["client_cited"] == 0:
        if not tracked:
            # Silence rather than a guess: with no snapshot there is nothing to
            # say about rank, and saying it anyway would read as a finding.
            pass
        elif organic_rank is None:
            reasons.append(f"{brand} not in the Google top 10 read for this prompt")
        else:
            reasons.append(f"{brand} ranks {_rank_text(organic_rank)} organically yet was skipped")
    owned = [
        d
        for d in fact["domains"]
        if options.competitor_domains and _owned(d, options.competitor_domains)
    ]
    if owned:
        reasons.append("competitor-owned pages cited (" + ", ".join(sorted(owned)[:3]) + ")")
    if rival_ranks:
        ranked = ", ".join(
            f"{d} #{r}" for d, r in sorted(rival_ranks.items(), key=lambda kv: kv[1])
        )
        reasons.append(f"competitors rank organically ({ranked})")
    third_party = [
        d
        for d in fact["domains"]
        if not _owned(d, options.client_domains)
        and not (options.competitor_domains and _owned(d, options.competitor_domains))
    ]
    if third_party:
        top = sorted(third_party, key=lambda d: (-fact["domains"][d], d))[:3]
        reasons.append("third-party sources cited (" + ", ".join(top) + ")")
    if fact["first_brand"] and fact["first_brand"] != brand:
        reasons.append(f"{fact['first_brand']} named first in the answer")
    if fact["client_cited"] == 0 and fact["client_named"] > 0:
        reasons.append(f"{brand} named in prose but never linked")
    if not fact["answers"]:
        reasons.append("no usable answer was captured for this pair")
    return "; ".join(reasons)


def _notes(  # noqa: PLR0913 - every argument is one sentence the analyst may need
    pair: dict[str, Any],
    *,
    ok: int,
    planned: int,
    failed: int,
    client_cited: int,
    client_named: int,
    by_run: dict[str, tuple[int, int]],
    stability: float | None,
    unresolved: int,
    no_search: int,
    recovered: set[str],
) -> list[str]:
    """Everything about this row a reader must know before quoting it.

    Deliberately silent about pooling itself. A note on every row is not a
    note: it is a second header, and it costs the column the thing that makes
    it useful, which is that a filled cell means "read me". How a rate is
    computed belongs on the Method sheet; what is odd about *this* row belongs
    here.
    """
    notes: list[str] = []
    if pair["collapsed"]:
        notes.append(
            f"{pair['collapsed']} duplicate answer(s) collapsed - identical text, counted once"
        )
    if failed:
        notes.append(f"{failed} of {planned} answer(s) failed - excluded from the rates")
    if ok < 2:
        notes.append(f"only {ok} usable answer(s); a rate from one answer is not a measurement")
    if ok == 2 and client_cited == 1:
        notes.append("runs disagree - client cited in 1 of 2 (band roughly 3%-97%)")
    if ok == 2 and client_named == 1:
        notes.append("runs disagree - client mentioned in 1 of 2")
    # Across more than two answers the useful signal is not "the runs differ"
    # but by how much: a pair reading 0 of 3 then 3 of 3 is a different finding
    # from one reading 2 of 3 twice, and only the first is worth a second look.
    rates = [hits / total for hits, total in by_run.values() if total]
    if len(rates) > 1 and max(rates) - min(rates) >= 0.5:
        spread = "; ".join(f"{hits} of {total}" for hits, total in by_run.values() if total)
        notes.append(f"runs disagree on citation - {spread}")
    if stability is not None and ok >= 2 and stability < 0.34:
        notes.append(
            f"citation overlap {round(100 * stability)}% - the engine is unstable on this prompt"
        )
    if unresolved:
        notes.append(f"{unresolved} citation(s) behind a redirect; domain inferred or unknown")
    if no_search:
        notes.append(
            f"no AI Overview was rendered on {no_search} answer(s)"
            if pair["engine"] == "GOOGLE_AI_OVERVIEW"
            else f"no web search ran on {no_search} answer(s)"
        )
    if client_cited == 0 and client_named > 0:
        notes.append("named but never linked - convert-mention-to-citation case")
    if recovered:
        notes.append(
            "counted via "
            + ", ".join(sorted(recovered))
            + " - not among the project's configured domains at capture time"
        )
    return notes


# -- writing --------------------------------------------------------------


def _write_sheet(
    workbook: Workbook,
    title: str,
    columns: tuple[tuple[str, int], ...],
    rows: list[list[Any]],
    *,
    brand: re.Pattern[str] | None,
    rival: re.Pattern[str] | None,
    freeze: str,
) -> None:
    """One sheet, with highlighting, frozen headers and a filter row."""
    sheet = workbook.create_sheet(title=title[:31])
    header_fill = PatternFill("solid", fgColor="1F4E79")
    rich = {i for i, (name, _) in enumerate(columns) if _is_rich(name)}
    for column, (name, width) in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=column, value=name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.column_dimensions[get_column_letter(column)].width = width
    sheet.freeze_panes = freeze
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}1"

    for offset, row in enumerate(rows, start=2):
        for column, value in enumerate(row):
            target = sheet.cell(row=offset, column=column + 1)
            if column in rich and isinstance(value, str) and value:
                target.value = highlight(value, brand, rival)
            elif isinstance(value, str):
                # Clipped here too, not only in `highlight`: Excel refuses to
                # open a file holding a cell over its own limit, and a file that
                # will not open is worse than one missing a tail nobody reads.
                target.value = value[:CELL_LIMIT]
            else:
                target.value = value
            target.alignment = Alignment(vertical="top", wrap_text=column in rich)
    sheet.row_dimensions[1].height = 42


def _write_method_sheet(
    workbook: Workbook,
    runs: list[tuple[str, datetime]],
    labels: dict[str, str],
    *,
    answers: int,
    pooled: bool,
    options: WorkbookOptions,
) -> None:
    """How to read the numbers, travelling with the file.

    A client opens this workbook months later with no chat thread and no email
    beside it. What the rates mean has to be inside the file, and it has to be
    on its own sheet rather than in a note on every row.
    """
    sheet = workbook.create_sheet(title="Method")
    sheet.column_dimensions["A"].width = 32
    sheet.column_dimensions["B"].width = 96
    heading = Font(bold=True, size=12, color="1F4E79")

    lines: list[tuple[str, str]] = [
        ("What this workbook covers", ""),
        ("Market", options.market),
        (
            "Captures pooled",
            f"{len(runs)} ({', '.join(labels[run_id] for run_id, _ in runs)})",
        ),
        ("Answers behind the rates", str(answers)),
        ("Brand counted as the client", ", ".join(options.brand_terms) or "not configured"),
        ("Client domains counted", ", ".join(options.client_domains) or "not configured"),
        ("Competitors counted", ", ".join(options.competitor_names) or "none configured"),
        ("", ""),
        ("How a rate is computed", ""),
        (
            "Answers are pooled",
            "A rate is the share of individual answers that cited or named the brand across "
            "every capture in scope. Eight of twelve answers is 67%. The percentages of the "
            "separate captures are never averaged: that would let a capture which produced one "
            "usable answer weigh as much as one that produced six, so a crawl that half failed "
            "would move the headline number on its own.",
        ),
        (
            "Each capture stays visible",
            "The per-run column shows what each capture found. Use it before quoting the pooled "
            "figure: 67% built from 100%, 0% and 100% is a different finding from 67% built "
            "from three captures that each read 67%.",
        ),
        (
            "The band is the honest range",
            "'likely 39%-86%' is the 95% confidence interval. The true rate is somewhere in "
            "that range; the single percentage is only the best guess inside it. Pooling more "
            "captures is what narrows it. A rate from one answer carries no band, because one "
            "answer is not a sample of anything.",
        ),
        (
            "Identical answers count once"
            if options.collapse_identical
            else "Identical answers are kept",
            "Two byte-identical answers are one observation, however many times the platform "
            "served them, so the duplicate is collapsed and the row says so."
            if options.collapse_identical
            else "Every answer served is counted separately, including byte-identical repeats.",
        ),
        (
            "Failed answers are excluded",
            "An answer that never arrived is left out of both the numerator and the "
            "denominator, and the row's Note says how many were lost.",
        ),
        ("", ""),
        ("The other columns", ""),
        (
            "Citation vs mention",
            "Cited means the platform linked to the brand's own domain. Mentioned means it "
            "named the brand in the text without linking. A brand named but never linked is "
            "the clearest opportunity in the sheet.",
        ),
        (
            "Mentions were decided when the answer was captured",
            "A citation is matched here, when the file is produced, against the domain list "
            "above, so adding a domain and exporting again corrects past captures. A mention "
            "is not: it was detected against the competitor names configured at the time the "
            "answer was captured. A competitor added to the project later shows citations but "
            "no mentions for captures taken before it was added. A brand with a citation rate "
            "and a zero mention rate is almost always this, and it needs the captures re-read "
            "rather than re-exported.",
        ),
        (
            "Citation stability",
            "The share of all cited sources that every capture agreed on. A low figure means "
            "the platform draws from a different set of sources each time it is asked, so a "
            "single capture of that prompt should not be trusted on its own.",
        ),
        (
            "Media outlet",
            "Matched against a curated list of publishers, comparison sites and forums. It is "
            "a named list, not a guess from the URL, and a carrier's own site is never one.",
        ),
        (
            "Note",
            "Anything about that specific row a reader must know before quoting it. An empty "
            "Note means nothing was unusual.",
        ),
    ]
    if options.include_sentiment:
        lines.extend(
            [
                ("", ""),
                ("Sentiment columns", ""),
                (
                    "What was judged",
                    "Every sentence that named the brand was scored on its own by a language "
                    "model against a fixed rubric, which travels with each row. The verdict "
                    "column is the majority polarity of those sentences; the rate column shows "
                    "the split behind it.",
                ),
                (
                    "Sentences pool, exactly as answers do",
                    "'2 positive, 1 negative of 3 sentence(s)' is a count across every answer "
                    "in scope, not the mean of each answer's split. An even split reads "
                    "'mixed' rather than resolving to one side, because two equal counts do "
                    "not support a verdict either way.",
                ),
                (
                    "'not about the brand' is not neutral",
                    "A sentence counted there is one where the brand term matched text about "
                    "something else - a rival called S3 matching a storage bucket, or Sun Life "
                    "matching the life cycle of a star. It is held out of the polarity counts "
                    "and shown beside them. A brand whose matches mostly land there has a "
                    "detection fault, and no rate built on that term should be quoted until "
                    "the term is narrowed.",
                ),
                (
                    "The snippet is the evidence",
                    "Each judged sentence is carried verbatim with its polarity in front of "
                    "it. A score with no sentence behind it cannot be checked, and this is the "
                    "file a client challenges. The same sentence seen on two platforms is "
                    "quoted once.",
                ),
                (
                    "Blank means unjudged",
                    "An empty sentiment cell means no sentence was scored for that brand on "
                    "that prompt, which is not the same as a neutral finding.",
                ),
                (
                    "Competitors are per rival",
                    "Each named competitor has its own sentiment, attributes and snippet "
                    "columns, because which rival was spoken about decides whether anything is "
                    "done about it. The executive PDF reports the client's sentiment only; "
                    "these columns and that report differ on purpose.",
                ),
            ]
        )
    if options.include_summary:
        lines.extend(
            [
                ("", ""),
                ("Summary sheet", ""),
                (
                    "It counts prompts, not answers",
                    "A platform row says how many of the prompts that platform answered reached "
                    "the brand at least once. The market sheet counts individual answers. The "
                    "two are different units and will not match: quoting one as the other is "
                    "how a deck ends up contradicting its own appendix.",
                ),
                (
                    "Overall is not a sum",
                    "The Overall row counts a prompt once if any platform reached the brand, so "
                    "it is never the total of the rows above it.",
                ),
                (
                    "'not configured'",
                    "A citation is matched against a domain list and a mention against a name "
                    "list. Where a list is empty the cell says so rather than printing 0%, "
                    "which would read as a brand that was never cited rather than one nobody "
                    "asked to count. The lists in use are above.",
                ),
            ]
        )
    if options.include_gap_analysis:
        lines.extend(
            [
                ("", ""),
                ("Gap Analysis sheet", ""),
                (
                    "The four buckets",
                    "Every prompt and platform pair lands in exactly one: competitors win and "
                    "the client is absent; both appear; the client wins and competitors are "
                    "absent; neither is cited or named. Cited or named both count as present.",
                ),
                (
                    "How Priority is set",
                    "It is this tool's own rule, not a vendor score. Commercial intent sets the "
                    "base - a comparison or a buying question outranks a definition. Being "
                    "beaten while the client already ranks on page one raises it, because the "
                    "page exists and is being skipped. A pair where neither side appears is "
                    "lowered, because nothing suggests the platform answers it from brand "
                    "sources at all.",
                ),
                (
                    "Organic rank",
                    "The client's and competitors' positions in the Google result for the same "
                    "wording, captured in the same run. It is there to separate 'no page' from "
                    "'a page that is being passed over'. 'Not in top 10' means a capture looked "
                    "and did not find the brand; 'Rank not tracked' means this project does not "
                    "collect keyword rank, so nothing is known either way.",
                ),
                (
                    "Pages read, never cited",
                    "Client URLs an AI crawler fetched that no answer in scope cited. Access "
                    "logs do not record which question a bot was answering, so this list is "
                    "project-wide, not per prompt, and is shown only where the client was not "
                    "cited.",
                ),
                (
                    "Likely reason",
                    "Assembled from what is in this workbook - rank, who was cited, who was "
                    "named first. It is evidence to check, not a diagnosis.",
                ),
            ]
        )
    if pooled:
        lines.append(
            (
                "Answers sheet",
                "More than two answers per prompt and platform cannot fit in two columns, so "
                "every answer is on the Answers sheet with the capture it came from.",
            )
        )

    for row, (label, body) in enumerate(lines, start=1):
        cell = sheet.cell(row=row, column=1, value=label)
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        if label and not body:
            cell.font = heading
        else:
            cell.font = Font(bold=bool(label))
        value = sheet.cell(row=row, column=2, value=body)
        value.alignment = Alignment(vertical="top", wrap_text=True)


def _write_summary_sheet(
    workbook: Workbook,
    facts: list[dict[str, Any]],
    options: WorkbookOptions,
    *,
    answers: int,
) -> dict[str, int]:
    """The one-page read: platform standings, the four buckets, the cited domains.

    Counts here are *prompts reached*, not answer rates, and the headers say so.
    A prompt counts once if any answer in scope cited or named the brand. That
    is a different question from the market sheet's "what share of answers",
    and the two numbers will differ on purpose: a brand cited in one answer of
    four is 25% of answers but 100% of that prompt's reach. Labelling both
    "citation rate" is how a deck ends up contradicting its own appendix.
    """
    sheet = workbook.create_sheet(title="Summary")
    brand = options.brand_terms[0] if options.brand_terms else "Client"
    rivals = list(options.competitor_names)
    has_rival_domains = bool(options.competitor_domains)

    header_fill = PatternFill("solid", fgColor="1F4E79")
    title_font = Font(bold=True, size=14, color="1F4E79")
    head_font = Font(bold=True, color="FFFFFF")
    section_font = Font(bold=True, size=11, color="1F4E79")

    sheet.cell(
        row=1, column=1, value=f"{brand} {options.market} — executive summary"
    ).font = title_font

    columns = [("Platform", 24), ("Prompts", 10)]
    for label in (brand, "Any competitor", *rivals):
        columns += [(f"{label} cited", 16), (f"{label} mentioned", 18)]
    for index, (name, width) in enumerate(columns, start=1):
        cell = sheet.cell(row=3, column=index, value=name)
        cell.font = head_font
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.row_dimensions[3].height = 30

    def _reach(
        rows: list[dict[str, Any]],
        key: Callable[[dict[str, Any]], bool],
        *,
        configured: bool = True,
    ) -> str:
        """Prompts reached out of prompts asked.

        `configured` guards the counting inputs. A citation is matched against a
        domain list and a mention against a name list; with the list empty the
        count is always zero, and printing "0 (0%)" would read as a brand that
        was never cited rather than one nobody asked to be counted.
        """
        if not configured:
            return "not configured"
        prompts = {r["prompt_id"] or r["prompt"] for r in rows}
        hit = {r["prompt_id"] or r["prompt"] for r in rows if key(r)}
        if not prompts:
            return "no data"
        return f"{len(hit)} ({round(100 * len(hit) / len(prompts))}%)"

    def _row(label: str, rows: list[dict[str, Any]], at: int) -> None:
        prompts = {r["prompt_id"] or r["prompt"] for r in rows}
        values: list[Any] = [label, len(prompts)]
        values += [
            _reach(rows, lambda r: r["client_cited"] > 0, configured=bool(options.client_domains)),
            _reach(rows, lambda r: r["client_named"] > 0, configured=bool(options.brand_terms)),
            _reach(rows, lambda r: r["rival_cited"] > 0, configured=has_rival_domains),
            _reach(rows, lambda r: r["rival_named"] > 0, configured=bool(rivals)),
        ]
        for rival in rivals:
            # Bound by name, not captured: a closure over the loop variable
            # would give every rival the last one's column.
            def _cited(r: dict[str, Any], n: str = rival) -> bool:
                return n in r["rivals_cited"]

            def _named(r: dict[str, Any], n: str = rival) -> bool:
                return n in r["rivals_named"]

            values += [
                _reach(rows, _cited, configured=has_rival_domains),
                _reach(rows, _named),
            ]
        for index, value in enumerate(values, start=1):
            sheet.cell(row=at, column=index, value=value)

    engines = sorted({f["engine_label"] for f in facts})
    at = 4
    for label in engines:
        _row(label, [f for f in facts if f["engine_label"] == label], at)
        at += 1
    _row(f"Overall (all {len(engines)} platforms)", facts, at)
    for index in range(1, len(columns) + 1):
        sheet.cell(row=at, column=index).font = Font(bold=True)
    at += 2

    buckets = Counter(
        gap_category(
            client=f["client_cited"] + f["client_named"] > 0,
            rivals=f["rival_cited"] + f["rival_named"] > 0,
        )
        for f in facts
    )
    sheet.cell(
        row=at, column=1, value=f"Gap breakdown ({len(facts)} prompt x platform pairs)"
    ).font = section_font
    sheet.cell(row=at, column=2, value="Count").font = head_font
    sheet.cell(row=at, column=2).fill = header_fill
    sheet.cell(row=at, column=3, value="Share").font = head_font
    sheet.cell(row=at, column=3).fill = header_fill
    at += 1
    for name in GAP_ORDER:
        count = buckets.get(name, 0)
        sheet.cell(row=at, column=1, value=name)
        sheet.cell(row=at, column=2, value=count)
        sheet.cell(
            row=at, column=3, value=f"{round(100 * count / len(facts))}%" if facts else "n/a"
        )
        at += 1
    at += 1

    sheet.cell(
        row=at, column=1, value=f"Top cited domains (across {answers} answers)"
    ).font = section_font
    sheet.cell(row=at, column=2, value="Answers citing").font = head_font
    sheet.cell(row=at, column=2).fill = header_fill
    sheet.cell(row=at, column=3, value="Owner").font = head_font
    sheet.cell(row=at, column=3).fill = header_fill
    at += 1
    totals: Counter[str] = Counter()
    for fact in facts:
        for domain, count in fact["domains"].items():
            totals[domain] += count
    for domain, count in totals.most_common(15):
        if _owned(domain, options.client_domains):
            owner = f"Client ({brand})"
        elif options.competitor_domains and _owned(domain, options.competitor_domains):
            owner = "Tracked competitor"
        elif domain in options.media:
            owner = "Media / comparison site"
        else:
            owner = "Third party"
        sheet.cell(row=at, column=1, value=domain)
        sheet.cell(row=at, column=2, value=count)
        sheet.cell(row=at, column=3, value=owner)
        at += 1
    return dict(buckets)


def _write_gap_sheet(
    workbook: Workbook,
    facts: list[dict[str, Any]],
    options: WorkbookOptions,
    ranks: dict[str, tuple[int | None, dict[str, int]]],
    not_cited: list[str],
    *,
    brand_re: re.Pattern[str] | None,
    rival_re: re.Pattern[str] | None,
) -> None:
    """One row per pair, ordered worst-first, with the evidence behind each.

    Sorted by priority then category so the top of the sheet is the work. An
    analyst opening this should not have to filter before reading.
    """
    rows: list[list[Any]] = []
    for fact in facts:
        tracked = str(fact["prompt_id"]) in ranks
        rank, rival_ranks = ranks.get(str(fact["prompt_id"]), (None, {}))
        category = gap_category(
            client=fact["client_cited"] + fact["client_named"] > 0,
            rivals=fact["rival_cited"] + fact["rival_named"] > 0,
        )
        priority = gap_priority(fact["section"], category, organic_rank=rank)
        answers = fact["answers"]
        claims = "  |  ".join(f"{src}: {text}" for src, text in fact["claims"][:3]) or "None"
        rows.append(
            [
                priority,
                fact["section"],
                fact["prompt"],
                fact["engine_label"],
                category,
                f"{fact['client_cited']}/{answers}" if answers else "no data",
                f"{fact['client_named']}/{answers}" if answers else "no data",
                ", ".join(f"{n} ({v})" for n, v in sorted(fact["rival_cited_by"].items()))
                or "None",
                ", ".join(f"{n} ({v})" for n, v in sorted(fact["rival_named_by"].items()))
                or "None",
                fact["first_brand"] or "None",
                _rank_text(rank, tracked=tracked),
                ", ".join(f"{d} #{r}" for d, r in sorted(rival_ranks.items(), key=lambda kv: kv[1]))
                or ("None in top 10" if tracked else "Rank not tracked"),
                ", ".join(not_cited) if not_cited and fact["client_cited"] == 0 else "None",
                ", ".join(sorted(fact["domains"], key=lambda d: (-fact["domains"][d], d))[:5])
                or "None",
                claims,
                _reasons(
                    fact,
                    organic_rank=rank,
                    rival_ranks=rival_ranks,
                    options=options,
                    tracked=tracked,
                ),
            ]
        )
    rows.sort(key=lambda r: (PRIORITY_ORDER.get(str(r[0]), 9), GAP_ORDER.index(str(r[4])), r[2]))
    _write_sheet(
        workbook,
        "Gap Analysis",
        GAP_COLUMNS,
        rows,
        brand=brand_re,
        rival=rival_re,
        freeze="E2",
    )


# -- the dashboard --------------------------------------------------------

DASHBOARD_SHEET: Final = "Dashboard"

#: Rivals a comparison chart draws beside the client. Past this the bars are
#: too thin to read; the table under the chart still lists every rival.
DASHBOARD_RIVALS: Final = 8

#: Cited domains the dashboard ranks: the same fifteen the Summary sheet lists.
TOP_DOMAINS: Final = 15

#: The first row a chart may start on, under the title and the two note lines.
_DASHBOARD_TOP: Final = 5
#: Rows one band of charts takes at the default row height, gap included.
_CHART_BAND: Final = 19
#: The column the right-hand chart of a band starts in.
_RIGHT_CHART: Final = "E"
#: Characters of a wrapped table header that fit on one line of a narrow column.
_HEADER_LINE: Final = 12

_GAP_COLOR: Final = {
    GAP_COMPETITORS_WIN: RIVAL,
    GAP_BOTH: CLIENT_LIGHT,
    GAP_CLIENT_WINS: CLIENT,
    GAP_NEITHER: NEUTRAL,
}


def _inert(value: Any) -> Any:
    """A cell value a spreadsheet will show, never run.

    The dashboard writes names that came out of an answer engine's citations
    next to charts a client opens first, so a leading `=` is neutralised here.
    """
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value[:CELL_LIMIT]
    return value[:CELL_LIMIT] if isinstance(value, str) else value


def _reached(rows: list[dict[str, Any]], key: Callable[[dict[str, Any]], bool]) -> tuple[int, int]:
    """Prompts reached and prompts asked: the count the Summary sheet prints."""
    prompts = {r["prompt_id"] or r["prompt"] for r in rows}
    hit = {r["prompt_id"] or r["prompt"] for r in rows if key(r)}
    return len(hit), len(prompts)


def _domain_owner(domain: str, options: WorkbookOptions, brand: str) -> str:
    """Whose site a cited domain is, in the Summary sheet's own words."""
    if _owned(domain, options.client_domains):
        return f"Client ({brand})"
    if options.competitor_domains and _owned(domain, options.competitor_domains):
        return "Tracked competitor"
    if domain in options.media:
        return "Media / comparison site"
    return "Third party"


def _top_domains(facts: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """The most cited domains and the answers citing each, as the Summary ranks them."""
    totals: Counter[str] = Counter()
    for fact in facts:
        for domain, count in fact["domains"].items():
            totals[domain] += count
    return totals.most_common(TOP_DOMAINS)


def _write_dashboard_sheet(  # noqa: PLR0915 - one sheet, top to bottom, like the Summary
    workbook: Workbook,
    facts: list[dict[str, Any]],
    options: WorkbookOptions,
    buckets: dict[str, int],
    *,
    answers: int,
) -> None:
    """The Summary sheet, drawn (ADR 0036). It is the first sheet a reader sees.

    Every chart reads cells of this sheet, and every one of those cells holds a
    figure the Summary sheet prints: prompts reached per platform, the four gap
    buckets, the most cited domains. Nothing is measured here that is not
    measured there, so the two sheets cannot disagree, and a percentage is
    rounded by the same rule before it is written rather than by Excel.

    A figure the project is not configured to count is left blank. Excel draws
    a blank as no bar; a zero would read as a brand that was looked for and
    never found. The existing sheets are not touched (ADR 0029): the layout
    already in client hands stays as it is, with this sheet in front of it.
    """
    sheet = workbook.create_sheet(title=DASHBOARD_SHEET, index=0)
    sheet.sheet_view.showGridLines = False
    brand = options.brand_terms[0] if options.brand_terms else "Client"
    rivals = list(options.competitor_names)
    counts_citations = bool(options.client_domains)
    counts_mentions = bool(options.brand_terms)
    counts_rival_citations = bool(options.competitor_domains)

    by_engine: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fact in facts:
        by_engine[str(fact["engine"])].append(fact)
    engines = sorted(by_engine, key=lambda e: (engine_rank(e), e))
    label = {e: str(by_engine[e][0]["engine_label"]) for e in engines}
    top = _top_domains(facts)

    bands = 1 + int(bool(rivals)) + int(bool(top))
    at = _DASHBOARD_TOP + bands * _CHART_BAND + 1

    header_fill = PatternFill("solid", fgColor="1F4E79")
    head_font = Font(bold=True, color="FFFFFF")
    section_font = Font(bold=True, size=11, color="1F4E79")
    note_font = Font(color="595959")

    asked = len({f["prompt_id"] or f["prompt"] for f in facts})
    sheet.cell(row=1, column=1, value=f"{brand} {options.market} — dashboard").font = Font(
        bold=True, size=14, color="1F4E79"
    )
    sheet.cell(
        row=2,
        column=1,
        value=f"{asked} prompts on {len(engines)} platforms: {len(facts)} prompt x platform "
        f"pairs, {answers} answers. A prompt counts for a platform when any answer in scope "
        "cited or mentioned the brand, the count the Summary sheet prints.",
    ).font = note_font
    notes = [f"The figures behind each chart are in the tables from row {at}."]
    if not counts_citations:
        notes.append("No client domain is configured, so citations of the brand are not counted.")
    if not counts_mentions:
        notes.append("No brand term is configured, so mentions of the brand are not counted.")
    if rivals and not counts_rival_citations:
        notes.append("No competitor domain is configured, so rival citations are not counted.")
    sheet.cell(row=3, column=1, value=" ".join(notes)).font = note_font

    def _table(
        title: str, headers: list[str], rows: list[list[Any]], *, percent: frozenset[int]
    ) -> tuple[int, int]:
        """Write one table at `at`; return its header row and its last row."""
        nonlocal at
        sheet.cell(row=at, column=1, value=title).font = section_font
        head = at + 1
        for index, name in enumerate(headers, start=1):
            cell = sheet.cell(row=head, column=index, value=_inert(name))
            cell.font = head_font
            cell.fill = header_fill
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        # Tall enough for the longest header, which names a brand and a unit.
        lines = max(-(-len(str(name)) // _HEADER_LINE) for name in headers[1:])
        sheet.row_dimensions[head].height = 15 * min(max(lines, 2), 5)
        for offset, row in enumerate(rows, start=head + 1):
            for index, value in enumerate(row, start=1):
                cell = sheet.cell(row=offset, column=index, value=_inert(value))
                if index in percent:
                    cell.number_format = "0%"
        last = head + len(rows)
        at = last + 2
        return head, last

    def _column(column: int, head: int, last: int) -> Reference:
        """A series: its name in the header row, then its values."""
        return Reference(sheet, min_col=column, min_row=head, max_row=last)

    def _names(head: int, last: int) -> Reference:
        return Reference(sheet, min_col=1, min_row=head + 1, max_row=last)

    def _place(chart: Any, band: int, *, right: bool = False) -> None:
        row = _DASHBOARD_TOP + band * _CHART_BAND
        sheet.add_chart(chart, f"{_RIGHT_CHART if right else 'A'}{row}")

    def _share(
        rows: list[dict[str, Any]], key: Callable[[dict[str, Any]], bool], *, counted: bool
    ) -> float | None:
        return whole_percent(*_reached(rows, key)) if counted else None

    def _cited(r: dict[str, Any]) -> bool:
        return bool(r["client_cited"] > 0)

    def _named(r: dict[str, Any]) -> bool:
        return bool(r["client_named"] > 0)

    # -- prompts reached by platform -------------------------------------
    def _platform_row(name: str, rows: list[dict[str, Any]]) -> list[Any]:
        cited, prompts = _reached(rows, _cited)
        named, _ = _reached(rows, _named)
        return [
            name,
            prompts,
            cited if counts_citations else None,
            _share(rows, _cited, counted=counts_citations),
            named if counts_mentions else None,
            _share(rows, _named, counted=counts_mentions),
        ]

    head, last = _table(
        "Prompts reached, by platform",
        [
            "Platform",
            "Prompts",
            f"{brand} cited (prompts)",
            f"{brand} cited (% of prompts)",
            f"{brand} mentioned (prompts)",
            f"{brand} mentioned (% of prompts)",
        ],
        [
            *[_platform_row(label[e], by_engine[e]) for e in engines],
            _platform_row(f"Overall (all {len(engines)} platforms)", facts),
        ],
        percent=frozenset({4, 6}),
    )
    platforms_end = last - 1  # the Overall row is in the table and not in the chart
    reach = []
    if counts_citations:
        reach.append((_column(4, head, platforms_end), CLIENT))
    if counts_mentions:
        reach.append((_column(6, head, platforms_end), CLIENT_LIGHT))
    if reach:
        _place(
            bar_chart(
                title=f"Prompts where {brand} is cited or mentioned, by platform",
                categories=_names(head, platforms_end),
                series=reach,
                percent=True,
                labels=True,
            ),
            0,
        )

    # -- the four gap buckets --------------------------------------------
    head, last = _table(
        f"Gap breakdown ({len(facts)} prompt x platform pairs)",
        ["Gap category", "Pairs", "Share of pairs"],
        [
            [name, buckets.get(name, 0), whole_percent(buckets.get(name, 0), len(facts))]
            for name in GAP_ORDER
        ],
        percent=frozenset({3}),
    )
    # Every pair is in exactly one bucket, so the four parts are one whole.
    _place(
        doughnut_chart(
            title=f"Who appears in each prompt x platform pair ({len(facts)} pairs)",
            categories=_names(head, last),
            values=_column(2, head, last),
            colors=[_GAP_COLOR[name] for name in GAP_ORDER],
        ),
        0,
        right=True,
    )

    # -- the brand against each rival ------------------------------------
    band = 1
    if rivals:

        def _rival_named(rival: str) -> Callable[[dict[str, Any]], bool]:
            return lambda r: rival in r["rivals_named"]

        def _rival_cited(rival: str) -> Callable[[dict[str, Any]], bool]:
            return lambda r: rival in r["rivals_cited"]

        # Most mentioned first, so the chart's cut keeps the rivals that matter.
        ranked = sorted(rivals, key=lambda n: -_reached(facts, _rival_named(n))[0])
        shown = min(len(ranked), DASHBOARD_RIVALS)
        cut = (
            f": {brand} and the {shown} rivals mentioned most"
            if len(ranked) > DASHBOARD_RIVALS
            else ""
        )

        def _brand_rows(
            client: Callable[[dict[str, Any]], bool],
            rival: Callable[[str], Callable[[dict[str, Any]], bool]],
            *,
            client_counted: bool,
        ) -> list[list[Any]]:
            def _across(key: Callable[[dict[str, Any]], bool], *, counted: bool) -> list[Any]:
                return [
                    *[_share(by_engine[e], key, counted=counted) for e in engines],
                    _share(facts, key, counted=counted),
                ]

            return [
                [brand, *_across(client, counted=client_counted)],
                *[[name, *_across(rival(name), counted=True)] for name in ranked],
            ]

        brand_headers = ["Brand", *[label[e] for e in engines], "Overall"]
        shares = frozenset(range(2, len(engines) + 3))
        comparisons = [
            (
                "mentioned",
                _brand_rows(_named, _rival_named, client_counted=counts_mentions),
                True,
            ),
            (
                "cited",
                _brand_rows(_cited, _rival_cited, client_counted=counts_citations),
                counts_rival_citations,
            ),
        ]
        slot = 0
        for verb, rows, counted in comparisons:
            if not counted:
                continue
            head, last = _table(
                f"Prompts where each brand is {verb}, by platform (% of prompts)",
                brand_headers,
                rows,
                percent=shares,
            )
            drawn_to = head + 1 + shown
            _place(
                bar_chart(
                    title=f"Prompts where each brand is {verb}, by platform{cut}",
                    categories=_names(head, drawn_to),
                    series=[
                        (_column(2 + i, head, drawn_to), engine_color(e))
                        for i, e in enumerate(engines)
                    ],
                    percent=True,
                ),
                band,
                right=slot == 1,
            )
            slot += 1
        band += 1

    # -- the most cited domains ------------------------------------------
    if top:
        owners = [
            (f"Client ({brand})", CLIENT),
            ("Tracked competitor", RIVAL),
            ("Media / comparison site", THIRD),
            ("Third party", NEUTRAL),
        ]
        owned = [(domain, count, _domain_owner(domain, options, brand)) for domain, count in top]
        present = [(name, color) for name, color in owners if any(o == name for _, _, o in owned)]
        head, last = _table(
            f"Top cited domains (across {answers} answers)",
            ["Domain", "Answers citing", "Owner", *[name for name, _ in present]],
            [
                [domain, count, owner, *[count if owner == name else None for name, _ in present]]
                for domain, count, owner in owned
            ],
            percent=frozenset(),
        )
        _place(
            bar_chart(
                title=f"Most cited domains: answers citing each, of {answers} answers",
                categories=_names(head, last),
                series=[
                    (_column(4 + i, head, last), color) for i, (_, color) in enumerate(present)
                ],
                horizontal=True,
                one_bar_per_category=True,
                labels=True,
                largest=max(count for _, count in top),
                width=24.0,
                height=9.5,
            ),
            band,
        )

    sheet.column_dimensions["A"].width = 36
    # Wide enough for the widest table and for both charts of a band.
    for index in range(2, max(len(engines) + 2, 12) + 1):
        sheet.column_dimensions[get_column_letter(index)].width = 14
    # The owner of a cited domain is a phrase, not a figure.
    sheet.column_dimensions["C"].width = 24
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True


def build_workbook(
    conn: sqlite3.Connection,
    lob: str,
    runs: list[tuple[str, datetime]],
    options: WorkbookOptions,
    *,
    on_progress: Callable[[int, str], None] | None = None,
    extra_sheets: Sequence[Callable[[Workbook], None]] = (),
) -> WorkbookResult:
    """Build one workbook over `runs` and return its bytes with what went in.

    `runs` is the already-resolved scope, oldest first, so this never decides
    for itself which captures a client is looking at.

    `extra_sheets` are written after the standard sheets and before Method.
    Each is handed the open workbook. They exist for sheets whose figures need
    more than this module is given, such as the project's accepted rivals
    (ADR 0037's "Citation types").

    `on_progress(percent, step)` is called as each stage completes, so the UI
    can show real progress rather than a spinner that says nothing. Drawing
    three hundred rows of rich text is the slow part, not the query.
    """

    def _step(percent: int, label: str) -> None:
        if on_progress is not None:
            on_progress(percent, label)

    _step(5, "Reading the stored answers")
    run_ids = [run_id for run_id, _ in runs]
    labels = _run_labels(runs)
    pairs = collect(conn, lob, run_ids, collapse_identical=options.collapse_identical)
    if not pairs:
        msg = (
            f"No answers are stored for {lob!r} in the selected run(s). "
            "Pick a date or a run that has finished capturing."
        )
        raise ValueError(msg)

    answers = sum(len(p["samples"]) for p in pairs)
    widest = max((len(p["samples"]) for p in pairs), default=0)
    pooled = widest > PAIRED_LIMIT
    _step(25, "Counting citations and mentions")
    judgements = load_judgements(conn, lob, run_ids) if options.include_sentiment else {}
    rows, answer_rows, facts = build_rows(
        pairs, options, labels, pooled=pooled, judgements=judgements
    )

    columns = BASE_COLUMNS + (POOLED_COLUMNS if pooled else PAIRED_COLUMNS)
    if options.include_sentiment:
        columns += sentiment_columns(options, pooled=pooled)
    columns += TAIL_COLUMNS
    workbook = Workbook()
    workbook.remove(workbook.active)
    brand_re = _pattern(options.brand_terms)
    rival_re = _pattern(options.competitor_names)

    buckets: dict[str, int] = {}
    if options.include_summary:
        _step(40, "Building the summary")
        buckets = _write_summary_sheet(workbook, facts, options, answers=answers)
        _step(45, "Drawing the dashboard")
        _write_dashboard_sheet(workbook, facts, options, buckets, answers=answers)
    if options.include_gap_analysis:
        _step(55, "Building the gap analysis")
        _write_gap_sheet(
            workbook,
            facts,
            options,
            _organic_ranks(conn, lob, run_ids),
            _read_not_cited(conn, options, {u for f in facts for u in f["urls"]}),
            brand_re=brand_re,
            rival_re=rival_re,
        )

    _step(70, f"Writing {len(rows)} rows")
    _write_sheet(
        workbook,
        options.market,
        columns,
        [row["cells"] for row in rows],
        brand=brand_re,
        rival=rival_re,
        freeze="D2",
    )
    if pooled:
        _step(85, f"Writing {len(answer_rows)} answers")
        _write_sheet(
            workbook,
            "Answers",
            ANSWER_COLUMNS,
            answer_rows,
            brand=brand_re,
            rival=rival_re,
            freeze="C2",
        )
    for write_extra in extra_sheets:
        write_extra(workbook)
    _write_method_sheet(workbook, runs, labels, answers=answers, pooled=pooled, options=options)

    _step(95, "Saving the file")
    buffer = io.BytesIO()
    workbook.save(buffer)
    result = WorkbookResult(
        data=buffer.getvalue(),
        rows=len(rows),
        flagged=sum(1 for row in rows if row["flagged"]),
        runs=tuple(run_ids),
        answers=answers,
        pooled=pooled,
        first_run_at=runs[0][1] if runs else None,
        last_run_at=runs[-1][1] if runs else None,
        engines=tuple(sorted({str(p["engine"]) for p in pairs})),
        gaps=buckets,
        facts=facts,
        headers=tuple(name for name, _ in columns),
        table=[row["cells"] for row in rows],
    )
    _step(100, "Ready")
    _logger.info(
        "workbook_built",
        extra={
            "lob": lob,
            "runs": len(run_ids),
            "rows": result.rows,
            "answers": answers,
            "pooled": pooled,
            "bytes": len(result.data),
        },
    )
    return result


# -- sibling formats ------------------------------------------------------


def workbook_csv(result: WorkbookResult) -> bytes:
    """The market sheet as CSV, for a spreadsheet that is not Excel.

    A BOM, because Excel reads a BOM-less UTF-8 CSV as Windows-1252 and turns
    every accented publisher name into mojibake. Newlines inside an answer are
    kept and quoted: dropping them would change what the vendor said.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(result.headers)
    for row in result.table:
        writer.writerow(["" if value is None else str(value) for value in row])
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")


def workbook_json(result: WorkbookResult) -> bytes:
    """The counts behind every sheet, for a dashboard that wants the numbers.

    This is the same `facts` the sheets are drawn from, not a re-reading of
    the database, so a chart built from it cannot drift from the workbook.
    """
    payload = {
        "runs": list(result.runs),
        "answers": result.answers,
        "rows": result.rows,
        "pooled": result.pooled,
        "engines": list(result.engines),
        "gaps": result.gaps,
        "first_run_at": result.first_run_at.isoformat() if result.first_run_at else None,
        "last_run_at": result.last_run_at.isoformat() if result.last_run_at else None,
        "pairs": result.facts,
    }
    return json.dumps(payload, indent=2, sort_keys=True, default=_jsonable).encode("utf-8")


def _jsonable(value: Any) -> Any:
    """Sets become sorted lists; anything else becomes its text."""
    if isinstance(value, (set, frozenset)):
        return sorted(str(item) for item in value)
    return str(value)


def _run_labels(runs: list[tuple[str, datetime]]) -> dict[str, str]:
    """A short, human label per run: the date, disambiguated when a day repeats."""
    by_day: dict[str, list[str]] = defaultdict(list)
    for run_id, started in runs:
        by_day[started.strftime("%d %b %Y")].append(run_id)
    labels: dict[str, str] = {}
    for run_id, started in runs:
        day = started.strftime("%d %b %Y")
        labels[run_id] = day if len(by_day[day]) == 1 else f"{day} {started:%H:%M}"
    return labels
