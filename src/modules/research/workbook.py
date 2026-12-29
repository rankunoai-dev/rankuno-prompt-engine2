"""The competitor-research workbook: brands, topics, prompts and sources (ADR 0033).

One file an analyst can send: who the answers name, where the client stands
against them by topic and by prompt, and which cited domains carry whom. Every
bucket says whether it is settled or provisional, and the Method sheet states
each rule in a sentence, so a reader can check a row by hand.

The New prompts sheet (ADR 0035) lists what the project's stored Google pages
suggest tracking next, each with the count that put it there.

Everything in a cell that came from an answer engine is untrusted. Text that a
spreadsheet would run as a formula is written with a leading apostrophe, and
every cell is clipped to what Excel will open.
"""

from __future__ import annotations

import io
from typing import Any, Final

from openpyxl import Workbook
from openpyxl.chart import Reference
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from src.core.xlsx_charts import CLIENT, NEUTRAL, RIVAL, THIRD, bar_chart, doughnut_chart
from src.modules.research.harvest import Novelty, PromptCandidate
from src.modules.research.matrix import Bucket, MatrixRow, SourceRow
from src.modules.research.schemas import BrandCandidate
from src.modules.research.service import ResearchView
from src.modules.research.volume import RATIOS_SOURCE

__all__ = ["build_research_workbook"]

_CELL_LIMIT: Final = 32_000
_FORMULA_LEAD: Final = ("=", "+", "-", "@", "\t", "\r")
_HEADER: Final = PatternFill("solid", fgColor="1F4E79")
_FILLS: Final = {
    Bucket.MISSING: PatternFill("solid", fgColor="F8D7DA"),
    Bucket.WEAK: PatternFill("solid", fgColor="FCE8D5"),
    Bucket.SHARED: PatternFill("solid", fgColor="FFF8D6"),
    Bucket.STRONG: PatternFill("solid", fgColor="DDF0DD"),
    Bucket.UNIQUE: PatternFill("solid", fgColor="CFE8CF"),
    Bucket.OPEN: PatternFill("solid", fgColor="EDEDED"),
}
_MAX_RIVAL_COLUMNS: Final = 12
_BUCKETS: Final = frozenset(b.value for b in Bucket)


def _safe(value: Any) -> Any:
    """A cell value a spreadsheet will show, never run."""
    if not isinstance(value, str):
        return value
    text = value[:_CELL_LIMIT]
    return "'" + text if text.startswith(_FORMULA_LEAD) else text


def _pct(part: int, whole: int) -> str:
    return f"{part / whole:.0%}" if whole else ""


def _band(low: float, high: float, answers: int) -> str:
    return f"{low:.0%}-{high:.0%}" if answers else ""


def _sheet(
    book: Workbook,
    title: str,
    columns: list[tuple[str, int]],
    rows: list[list[Any]],
    *,
    bucket_column: int | None = None,
) -> None:
    sheet = book.create_sheet(title=title[:31])
    for index, (name, width) in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=index, value=name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = _HEADER
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}1"
    sheet.row_dimensions[1].height = 36
    for offset, row in enumerate(rows, start=2):
        for index, value in enumerate(row, start=1):
            cell = sheet.cell(row=offset, column=index, value=_safe(value))
            cell.alignment = Alignment(vertical="top", wrap_text=index == 1)
            if bucket_column is not None and index == bucket_column and value in _BUCKETS:
                cell.fill = _FILLS[Bucket(value)]


def _rival_labels(view: ResearchView) -> list[str]:
    """Rival columns: the rivals named in most answers first, capped so the sheet stays readable."""
    totals: dict[str, int] = {}
    for row in view.topics:
        for label, count in row.rivals.items():
            totals[label] = totals.get(label, 0) + count
    named = sorted(totals, key=lambda label: (-totals[label], label))
    rest = [e.label for e in view.entities if e.origin != "client" and e.label not in totals]
    return (named + rest)[:_MAX_RIVAL_COLUMNS]


def _matrix_rows(rows: list[MatrixRow], rivals: list[str], *, topic: bool) -> list[list[Any]]:
    out: list[list[Any]] = []
    for r in rows:
        lead: list[Any] = [r.label] if topic else [r.label, r.subtopic, r.engine]
        out.append(
            [
                *lead,
                *([r.prompts] if topic else []),
                r.answers,
                r.bucket.value,
                "settled" if r.settled else "provisional",
                r.client,
                _pct(r.client, r.answers),
                _band(r.client_low, r.client_high, r.answers),
                r.top_rival,
                r.top_rival_answers,
                *[r.rivals.get(label, 0) for label in rivals],
                "" if r.brands_per_answer is None else r.brands_per_answer,
                r.sources,
                r.search_volume or "",
                "" if r.ai_volume is None else r.ai_volume,
            ]
        )
    return out


def _matrix_columns(client: str, rivals: list[str], *, topic: bool) -> list[tuple[str, int]]:
    lead = (
        [("Topic", 34), ("Prompts", 9)]
        if topic
        else [("Prompt", 46), ("Topic", 22), ("Platform", 20)]
    )
    return [
        *lead,
        ("Answers", 9),
        ("Bucket", 11),
        ("Evidence", 12),
        (f"{client}: answers naming", 14),
        (f"{client}: rate", 10),
        (f"{client}: 95% band", 13),
        ("Rival named most", 26),
        ("Rival: answers naming", 12),
        *[(label, 14) for label in rivals],
        ("Brands per answer", 11),
        ("Cited domains", 10),
        ("Search volume", 11),
        ("AI-adjusted search volume", 14),
    ]


def _brand_rows(brands: list[BrandCandidate]) -> list[list[Any]]:
    return [
        [
            b.name,
            b.status,
            b.kind.value,
            b.prompts,
            b.answers,
            "" if b.answers_exact is None else b.answers_exact,
            f"{b.share:.0%}",
            f"{b.share_low:.0%}-{b.share_high:.0%}",
            b.occurrences,
            b.mean_order,
            ", ".join(b.engines),
            " | ".join(b.spellings),
            b.known_as,
            b.merged_into or "",
            b.brand_key,
        ]
        for b in brands
    ]


def _source_rows(sources: list[SourceRow], rivals: list[str]) -> list[list[Any]]:
    return [
        [
            s.domain,
            s.owner,
            s.answers,
            s.prompts,
            s.urls,
            s.bucket.value,
            "settled" if s.settled else "provisional",
            s.client,
            _pct(s.client, s.answers),
            s.top_rival,
            s.top_rival_answers,
            *[s.rivals.get(label, 0) for label in rivals],
        ]
        for s in sources
    ]


_NEW_PROMPT_COLUMNS: Final = [
    ("Prompt", 56),
    ("Ruling", 11),
    ("New or tracked", 11),
    ("Variant of (tracked prompt)", 34),
    ("Type", 11),
    ("Seen on (tracked prompts' pages)", 12),
    ("Share of tracked prompts", 11),
    ("Pages", 8),
    ("Runs", 7),
    ("Suggested topic", 24),
    ("Intent", 15),
    ("Stage", 15),
    ("Names a brand", 32),
    ("Check before tracking", 24),
    ("Search volume", 11),
    ("AI-adjusted search volume", 12),
    ("Shown beside (tracked prompts)", 60),
    ("Other wordings", 50),
    ("First seen", 12),
    ("Last seen", 12),
    ("Note", 30),
    ("Key", 30),
]
_SHOWN_BESIDE: Final = 5
_NOVELTY_FILLS: Final = {
    Novelty.NEW: PatternFill("solid", fgColor="DDF0DD"),
    Novelty.VARIANT: PatternFill("solid", fgColor="FFF8D6"),
    Novelty.TRACKED: PatternFill("solid", fgColor="EDEDED"),
}


def _new_prompt_rows(candidates: list[PromptCandidate]) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for c in candidates:
        beside = list(c.surfaced_by[:_SHOWN_BESIDE])
        if len(c.surfaced_by) > _SHOWN_BESIDE:
            beside.append(f"and {len(c.surfaced_by) - _SHOWN_BESIDE} more")
        rows.append(
            [
                c.text,
                c.status,
                c.novelty.value,
                c.variant_of,
                "Question" if c.question else "Search",
                c.seen_on,
                _pct(c.seen_on, c.tracked),
                c.pages,
                c.runs,
                c.topic,
                c.intent.replace("_", " ").capitalize(),
                c.stage.replace("_", " ").capitalize(),
                ", ".join(c.names),
                c.flag,
                "" if c.search_volume is None else c.search_volume,
                "" if c.ai_volume is None else c.ai_volume,
                " | ".join(beside),
                " | ".join(c.spellings),
                c.first_seen.strftime("%Y-%m-%d"),
                c.last_seen.strftime("%Y-%m-%d"),
                c.note,
                c.key,
            ]
        )
    return rows


def _new_prompts_sheet(book: Workbook, candidates: list[PromptCandidate]) -> None:
    _sheet(book, "New prompts", _NEW_PROMPT_COLUMNS, _new_prompt_rows(candidates))
    sheet = book["New prompts"]
    for offset, candidate in enumerate(candidates, start=2):
        sheet.cell(row=offset, column=3).fill = _NOVELTY_FILLS[candidate.novelty]


def _new_prompt_lines(view: ResearchView) -> list[tuple[str, Any]]:
    """The Summary sheet's block on what the stored pages suggest."""
    found = view.new_prompts
    new = [c for c in found if c.novelty is Novelty.NEW]
    plain = [c for c in new if not c.names and not c.flag]
    return [
        ("", ""),
        ("New prompts from stored Google pages", ""),
        (
            "  result pages read",
            f"{view.pages} page(s) for {view.page_prompts} tracked prompt(s)"
            if view.pages
            else "none stored",
        ),
        ("  new prompts", len(new)),
        ("  of which questions", sum(1 for c in new if c.question)),
        ("  of which name no brand and carry no check", len(plain)),
        (
            "  close variants of a tracked prompt",
            sum(1 for c in found if c.novelty is Novelty.VARIANT),
        ),
        ("  already tracked", sum(1 for c in found if c.novelty is Novelty.TRACKED)),
        ("  marked to track", sum(1 for c in found if c.status == "track")),
        ("  dismissed", sum(1 for c in found if c.status == "dismissed")),
        (
            "Tracked prompts with a search volume on file",
            f"{view.volumes_known} of {view.tracked_prompts}",
        ),
        (
            "Tracked prompts not yet run (no row on the other sheets)",
            view.tracked_prompts - len(view.prompts),
        ),
    ]


def _summary(book: Workbook, view: ResearchView) -> None:
    sheet = book.create_sheet(title="Summary")
    sheet.column_dimensions["A"].width = 44
    sheet.column_dimensions["B"].width = 70
    pending = sum(1 for b in view.brands if b.status == "pending")
    accepted = [e.label for e in view.entities if e.origin == "accepted"]
    configured = [e.label for e in view.entities if e.origin == "configured"]
    counts = dict.fromkeys(Bucket, 0)
    for row in view.prompts:
        counts[row.bucket] += 1
    lines: list[tuple[str, Any]] = [
        ("Competitor research", view.project),
        ("Generated", view.generated_at.strftime("%Y-%m-%d %H:%M UTC")),
        ("Client", view.client.brand_name),
        ("Stored answers compared", view.answers),
        ("Answers read for unlisted brands", f"{view.answers_read} of {view.answers}"),
        ("Brands found, awaiting a ruling", pending),
        (
            "Mentions the reader found, of those exact matching finds",
            f"{view.reader_found} of {view.reader_expected} "
            f"({view.reader_found / view.reader_expected:.0%})"
            if view.reader_expected
            else "not measured",
        ),
        ("Rivals accepted by an analyst", ", ".join(accepted) or "none yet"),
        ("Rivals configured on the project", ", ".join(configured) or "none"),
        ("", ""),
        ("Prompts by bucket (all platforms pooled)", ""),
        *[(f"  {bucket.value}", counts[bucket]) for bucket in Bucket],
        ("  of which settled", sum(1 for r in view.prompts if r.settled)),
        *_new_prompt_lines(view),
    ]
    for offset, (label, value) in enumerate(lines, start=1):
        sheet.cell(row=offset, column=1, value=_safe(label)).font = Font(bold=offset == 1)
        sheet.cell(row=offset, column=2, value=_safe(value))


_METHOD: Final = (
    (
        "What this is",
        "A comparison built only from answers already captured for this project. "
        "Nothing here asked an engine a new question.",
    ),
    (
        "Who counts as a rival",
        "The competitors configured on the project, plus brands found in the answers that an "
        "analyst accepted. A brand that was found but not ruled on is listed on the Brands "
        "sheet as pending and counts for nothing.",
    ),
    (
        "How brands are found",
        "A language model reads each stored answer and lists the brands it names. A brand is "
        "kept only if a spelling it returned occurs in the answer text, word for word. The "
        "model proposes names; it never supplies a count.",
    ),
    (
        "How complete the reader is",
        "The model that reads answers skips some names. The Summary sheet states how many "
        "of the mentions found by exact matching it also found, measured on the client and "
        "the ruled rivals. So on the Brands sheet the 'found by reader' columns are a floor, "
        "and a brand named in only one or two answers may be absent from the list. Every "
        "figure on the Topics, Prompts and Sources sheets is by exact match and is not "
        "affected.",
    ),
    (
        "How brands are counted",
        "By exact, word-bounded, case-insensitive match of the accepted spellings in the "
        "stored answer text, the same matcher tracking uses. An apostrophe matches any "
        "apostrophe, so Flynn's and Flynn\u2019s are one name.",
    ),
    (
        "Buckets",
        "open: nobody named. missing: a rival is named, the client is not. unique: the client "
        "is named, no rival is. weak / strong / shared: both are named, the client in fewer / "
        "more / the same number of answers than the rival named most.",
    ),
    (
        "Settled or provisional",
        "Settled means the 95% Wilson intervals of the client's rate and the top rival's rate "
        "do not overlap. Two answers cannot settle anything, so most single prompts are "
        "provisional; read the Topics sheet, which pools every answer in a topic, first.",
    ),
    (
        "Rates",
        "Answers naming the brand divided by answers compared, pooled. Percentages are never "
        "averaged across prompts or platforms.",
    ),
    (
        "Brands per answer",
        "Mean number of distinct brands the reader found per answer, over the answers that "
        "were read. A floor, for the reason above; a measure of how crowded the answer is.",
    ),
    (
        "Sources",
        "One row per cited domain. A brand's figure is the number of answers that cite the "
        "domain and name the brand: where the client's rivals are talked about and the client "
        "is not, the domain is a place to earn a mention.",
    ),
    (
        "AI-adjusted search volume",
        "Monthly Google search volume of the prompt's keyword times a published platform "
        "ratio, summed over the platforms compared. A scaled search estimate, not a count of "
        "prompts. Blank when no search volume is on file. Ratios: " + RATIOS_SOURCE + ".",
    ),
    (
        "Search volume",
        "Monthly searches for the prompt's keyword in the project's market, looked up from "
        "Semrush and kept with the keyword. Blank until the keyword has been looked up, and "
        "blank when the vendor holds no figure: an unknown is not a zero. A keyword shared by "
        "several prompts is counted once in a topic's total.",
    ),
    (
        "New prompts",
        "Every Google page captured for a tracked prompt lists 'People also ask' questions "
        "and related searches. The New prompts sheet is those lists, read from pages already "
        "stored: no engine was asked anything to build it. Two texts are one row when they "
        "hold the same words once case, punctuation, word order, plurals and filler words are "
        "set aside; synonyms are not merged. 'tracked' means the wording is a tracked prompt, "
        "'variant' that it differs from one only in those ways, 'new' everything else.",
    ),
    (
        "How new prompts are ordered",
        "By the number of tracked prompts whose page showed the text. That is a count taken "
        "from stored pages, not a score, and not a measure of demand: it says how central the "
        "question is to what is already tracked. It does not say whether an answer engine "
        "names the client for it; that takes asking the engine, which costs money and has not "
        "been done for any row here.",
    ),
    (
        "Rulings on new prompts",
        "'track' records that an analyst wants the prompt tracked; it does not add it to the "
        "project. 'dismissed' sets it aside. A row that names a brand, or that reads like a "
        "job hunt or a forum lookup, says so in its own column and is never removed by a rule.",
    ),
)


# -- the dashboard --------------------------------------------------------

_DASHBOARD: Final = "Dashboard"
#: Brands the ranked chart draws; past this the names are too small to read.
_TOP_BRANDS: Final = 12
#: The first row a chart may start on, under the title and the two note lines.
_CHARTS_TOP: Final = 5
#: Rows the band of charts takes at the default row height, gap included.
_CHART_BAND: Final = 20
#: The column the right-hand chart starts in.
_RIGHT_CHART: Final = "E"
#: Characters of a wrapped table header that fit on one line of a narrow column.
_HEADER_LINE: Final = 12
_INK: Final = "1F4E79"
_NOTE: Final = "595959"

#: The bucket fills of the sheets, at the strength a chart part needs.
_BUCKET_COLOR: Final = {
    Bucket.OPEN: NEUTRAL,
    Bucket.MISSING: "C0504D",
    Bucket.WEAK: "F2A86B",
    Bucket.SHARED: "F2D675",
    Bucket.STRONG: "8CC68C",
    Bucket.UNIQUE: "3F9B4F",
}
#: A bucket and what it says, so the chart can be read without the Method sheet.
_BUCKET_READS: Final = {
    Bucket.OPEN: "open: nobody named",
    Bucket.MISSING: "missing: a rival named, not the client",
    Bucket.WEAK: "weak: client named less than top rival",
    Bucket.SHARED: "shared: client and top rival level",
    Bucket.STRONG: "strong: client named more than top rival",
    Bucket.UNIQUE: "unique: only the client named",
}
#: One hue for the brand by topic grid: white is no answer, this is every answer.
_HEAT: Final = "6AABF1"

_CLIENT_GROUP: Final = "Client"
_RIVAL_GROUP: Final = "Rival"
_PENDING_GROUP: Final = "Not ruled on"
_BRAND_GROUPS: Final = (
    (_CLIENT_GROUP, CLIENT),
    (_RIVAL_GROUP, RIVAL),
    (_PENDING_GROUP, THIRD),
)


def _brand_group(brand: BrandCandidate) -> str:
    """Whose bar a discovered brand is: the client's, a rival's, or nobody's yet."""
    if brand.known_as == "client":
        return _CLIENT_GROUP
    if brand.status in ("rival", "configured"):
        return _RIVAL_GROUP
    return _PENDING_GROUP


def _top_brands(brands: list[BrandCandidate]) -> list[BrandCandidate]:
    """The brands found in the most answers, by the Brands sheet's own count.

    A brand an analyst ruled out, or merged into another as an alias, is on
    the Brands sheet and not here: the chart is of who the answers name.
    """
    kept = [b for b in brands if b.status not in ("ignored", "alias") and b.answers > 0]
    return sorted(kept, key=lambda b: (-b.answers, b.name.casefold()))[:_TOP_BRANDS]


def _dashboard(book: Workbook, view: ResearchView, rivals: list[str]) -> None:
    """The Summary, Brands and Topics sheets, drawn (ADR 0036). The first sheet.

    Nothing is measured here. The doughnut is the Summary sheet's prompts by
    bucket, the ranked bars are the Brands sheet's "Answers (found by reader)",
    and the grid repeats the Topics sheet's answers naming each brand. Every
    chart reads cells of this sheet, so a reader can see the figure behind a
    bar, and the other sheets are left exactly as they were.

    The grid is shaded one row at a time, from white at no answer to full
    colour at every answer the topic has: a topic with 18 answers and a topic
    with 180 are then read on the same scale, which one scale over the raw
    counts would not allow.
    """
    sheet = book.create_sheet(title=_DASHBOARD, index=0)
    sheet.sheet_view.showGridLines = False
    client = view.client.brand_name
    section_font = Font(bold=True, size=11, color=_INK)
    note_font = Font(color=_NOTE)
    at = _CHARTS_TOP + _CHART_BAND

    def _table(title: str, headers: list[str], rows: list[list[Any]]) -> tuple[int, int]:
        """Write one table at `at`; return its header row and its last row."""
        nonlocal at
        sheet.cell(row=at, column=1, value=_safe(title)).font = section_font
        head = at + 1
        for index, name in enumerate(headers, start=1):
            cell = sheet.cell(row=head, column=index, value=_safe(name))
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = _HEADER
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        # Tall enough for the longest header, which is a brand's full name.
        lines = max(-(-len(name) // _HEADER_LINE) for name in headers[1:])
        sheet.row_dimensions[head].height = 15 * min(max(lines, 2), 5)
        for offset, row in enumerate(rows, start=head + 1):
            for index, value in enumerate(row, start=1):
                sheet.cell(row=offset, column=index, value=_safe(value))
        last = head + len(rows)
        at = last + 2
        return head, last

    def _column(column: int, head: int, last: int) -> Reference:
        """A series: its name in the header row, then its values."""
        return Reference(sheet, min_col=column, min_row=head, max_row=last)

    def _names(head: int, last: int) -> Reference:
        return Reference(sheet, min_col=1, min_row=head + 1, max_row=last)

    notes: list[str] = []

    # -- answers naming each brand, by topic: the grid ---------------------
    if view.topics:
        labels = [client, *rivals]
        head, last = _table(
            "Answers naming each brand, by topic (shaded by the share of the topic's answers)",
            ["Topic", "Answers", *labels],
            [
                [r.label, r.answers, r.client, *[r.rivals.get(label, 0) for label in rivals]]
                for r in view.topics
            ],
        )
        end = get_column_letter(2 + len(labels))
        for offset, row in enumerate(view.topics, start=head + 1):
            if not row.answers:
                continue  # nothing was compared, so there is no share to shade
            sheet.conditional_formatting.add(
                f"C{offset}:{end}{offset}",
                ColorScaleRule(
                    start_type="num",
                    start_value=0,
                    start_color="FFFFFF",
                    end_type="num",
                    end_value=row.answers,
                    end_color=_HEAT,
                ),
            )
        notes.append(
            f"The grid from row {head - 1} is shaded row by row: white is no answer of the "
            "topic, full colour is every one."
        )

    # -- prompts by bucket -------------------------------------------------
    counts = dict.fromkeys(Bucket, 0)
    for prompt in view.prompts:
        counts[prompt.bucket] += 1
    if view.prompts:
        head, last = _table(
            f"Prompts by bucket ({len(view.prompts)} prompts, all platforms pooled)",
            ["Bucket", "Prompts"],
            [[_BUCKET_READS[bucket], counts[bucket]] for bucket in Bucket],
        )
        # A prompt is in exactly one bucket, so the six parts are one whole.
        sheet.add_chart(
            doughnut_chart(
                title=f"Where {client} stands, prompt by prompt ({len(view.prompts)} prompts)",
                categories=_names(head, last),
                values=_column(2, head, last),
                colors=[_BUCKET_COLOR[bucket] for bucket in Bucket],
            ),
            f"A{_CHARTS_TOP}",
        )
    else:
        notes.append("No prompt has stored answers to compare yet, so no chart is drawn.")

    # -- the brands found in the most answers ------------------------------
    top = _top_brands(view.brands)
    if top:
        present = [
            (name, color)
            for name, color in _BRAND_GROUPS
            if any(_brand_group(b) == name for b in top)
        ]
        head, last = _table(
            f"Brands found in the most answers (of {view.answers_read} answers read)",
            ["Brand", "Answers (found by reader)", "Status", *[name for name, _ in present]],
            [
                [
                    b.name,
                    b.answers,
                    b.status,
                    *[b.answers if _brand_group(b) == name else None for name, _ in present],
                ]
                for b in top
            ],
        )
        sheet.add_chart(
            bar_chart(
                title="Brands found in the most answers: answers naming each, "
                f"of {view.answers_read} read",
                categories=_names(head, last),
                series=[
                    (_column(4 + i, head, last), color) for i, (_, color) in enumerate(present)
                ],
                horizontal=True,
                one_bar_per_category=True,
                labels=True,
                largest=max(b.answers for b in top),
                width=19.0,
                height=9.0,
            ),
            f"{_RIGHT_CHART if view.prompts else 'A'}{_CHARTS_TOP}",
        )
        notes.append(
            "A brand's count is what the reader found, a floor (Method: How complete the "
            "reader is); brands ruled out or merged as an alias are not drawn."
        )
    elif view.prompts:
        notes.append("No brand has been found by the reader yet, so the brand chart is not drawn.")

    sheet.cell(
        row=1, column=1, value=_safe(f"{view.project} — competitor research dashboard")
    ).font = Font(bold=True, size=14, color=_INK)
    sheet.cell(
        row=2,
        column=1,
        value=_safe(
            f"{len(view.prompts)} prompts, {view.answers} stored answers compared, "
            f"{view.answers_read} read for unlisted brands. Every figure here is one the "
            "Summary, Brands or Topics sheet prints; the tables behind the charts start at "
            f"row {_CHARTS_TOP + _CHART_BAND}."
        ),
    ).font = note_font
    sheet.cell(row=3, column=1, value=_safe(" ".join(notes))).font = note_font

    sheet.column_dimensions["A"].width = 44
    for index in range(2, max(len(rivals) + 3, 12) + 1):
        sheet.column_dimensions[get_column_letter(index)].width = 14
    sheet.column_dimensions["C"].width = 16
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True


def build_research_workbook(view: ResearchView) -> bytes:
    """The workbook for `view`, as bytes ready to write or serve."""
    book = Workbook()
    book.remove(book.active)
    rivals = _rival_labels(view)
    client = view.client.brand_name
    _summary(book, view)
    _sheet(
        book,
        "Brands",
        [
            ("Brand", 34),
            ("Status", 12),
            ("Kind", 10),
            ("Prompts (found by reader)", 11),
            ("Answers (found by reader)", 11),
            ("Answers (exact match, ruled brands)", 14),
            ("Share of answers read", 12),
            ("95% band", 12),
            ("Occurrences", 11),
            ("Mean position", 10),
            ("Platforms", 34),
            ("Spellings found", 50),
            ("Configured as", 16),
            ("Alias of", 16),
            ("Key", 30),
        ],
        _brand_rows(view.brands),
    )
    _sheet(
        book,
        "Topics",
        _matrix_columns(client, rivals, topic=True),
        _matrix_rows(view.topics, rivals, topic=True),
        bucket_column=4,
    )
    _sheet(
        book,
        "Prompts",
        _matrix_columns(client, rivals, topic=False),
        _matrix_rows(view.prompts, rivals, topic=False),
        bucket_column=5,
    )
    _sheet(
        book,
        "Prompts by platform",
        _matrix_columns(client, rivals, topic=False),
        _matrix_rows(view.prompt_engines, rivals, topic=False),
        bucket_column=5,
    )
    _new_prompts_sheet(book, view.new_prompts)
    _sheet(
        book,
        "Sources",
        [
            ("Cited domain", 34),
            ("Owned by", 16),
            ("Answers citing", 9),
            ("Prompts", 9),
            ("URLs", 8),
            ("Bucket", 11),
            ("Evidence", 12),
            (f"{client}: answers naming", 14),
            (f"{client}: rate", 10),
            ("Rival named most", 26),
            ("Rival: answers naming", 12),
            *[(label, 14) for label in rivals],
        ],
        _source_rows(view.sources, rivals),
        bucket_column=6,
    )
    method = book.create_sheet(title="Method")
    method.column_dimensions["A"].width = 30
    method.column_dimensions["B"].width = 110
    for offset, (label, text) in enumerate(_METHOD, start=1):
        method.cell(row=offset, column=1, value=label).font = Font(bold=True)
        cell = method.cell(row=offset, column=2, value=text)
        cell.alignment = Alignment(vertical="top", wrap_text=True)
    _dashboard(book, view, rivals)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
