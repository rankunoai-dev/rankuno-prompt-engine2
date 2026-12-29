"""An export document as a PDF (ADR 0038)."""

from __future__ import annotations

import io
from typing import Any, Final

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Flowable,
    Frame,
    Image,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from src.core.branding import contrasting_ink, ink_on_paper
from src.modules.exporting.layout import (
    LANDSCAPE,
    PORTRAIT,
    Dress,
    chart_data,
    column_notes,
    column_widths,
    drawing_note,
    hidden_note,
    is_landscape,
    paper_table,
)
from src.modules.exporting.pdf_chart import draw_chart, fit_bars
from src.modules.exporting.schemas import (
    Block,
    Cell,
    ChartBlock,
    Column,
    ExportDocument,
    Figure,
    FiguresBlock,
    HeadingBlock,
    Link,
    ProseBlock,
    ProseStyle,
    TableBlock,
)
from src.modules.exporting.values import clip, latin, printed, safe_url

__all__ = ["render_pdf"]

_MARGIN: Final = 18 * mm
_INK: Final = colors.HexColor("#2b3340")
_MUTED: Final = colors.HexColor("#5b6472")
_RULE: Final = colors.HexColor("#d7dce3")
_PALE: Final = colors.HexColor("#f4f6f9")
_TALL: Final = 500
_LINK: Final = "#1c5fb0"
_RIGHT: Final = frozenset({"number", "percent", "usd"})


def _markup(text: str) -> str:
    """Outside text as data: it may not open a ReportLab tag."""
    text = latin(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return text.replace("\n", "<br/>")


class _Styles:
    """Paragraph styles in the brand's colour, or dark ink when it is too pale."""

    def __init__(self, primary: str) -> None:
        ink = colors.HexColor(ink_on_paper(primary))
        base = ParagraphStyle(
            "body", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=_INK, spaceAfter=5
        )
        self.body = base
        self.small = ParagraphStyle(
            "small", parent=base, fontSize=8, leading=11, textColor=_MUTED, spaceAfter=3
        )
        self.part = ParagraphStyle(
            "part",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=19,
            textColor=ink,
            spaceBefore=12,
        )
        self.block = ParagraphStyle(
            "block", parent=self.part, fontSize=11, leading=14, spaceBefore=12, spaceAfter=3
        )
        self.cell = ParagraphStyle("cell", parent=base, fontSize=8, leading=10.5, spaceAfter=0)
        self.right = ParagraphStyle("right", parent=self.cell, alignment=2)
        self.quote = ParagraphStyle(
            "quote", parent=base, leftIndent=10, borderPadding=0, textColor=_MUTED
        )
        self.bullet = ParagraphStyle("bullet", parent=base, leftIndent=12, bulletIndent=2)
        head = colors.HexColor(contrasting_ink(primary))
        self.head = ParagraphStyle(
            "head", parent=self.cell, fontName="Helvetica-Bold", textColor=head
        )
        self.head_right = ParagraphStyle("headright", parent=self.head, alignment=2)
        self.value = ParagraphStyle(
            "value", parent=base, fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=ink
        )
        self.primary = colors.HexColor(primary)


def _cell(value: Cell, column: Column, styles: _Styles) -> Paragraph:
    style = styles.right if column.kind.value in _RIGHT else styles.cell
    text = _markup(clip(printed(value, column)))
    target = safe_url(value.url) if isinstance(value, Link) else None
    if target:
        href = _markup(target).replace('"', "%22")
        text = f'<link href="{href}" color="{_LINK}">{text}</link>'
    return Paragraph(text, style)


def _grid(table: TableBlock, styles: _Styles, width: float) -> list[Flowable]:
    if not table.rows:
        return [
            Paragraph(_markup(table.empty or "Nothing to show for this selection."), styles.body)
        ]
    paper = paper_table(table)
    head = [
        Paragraph(_markup(c.title), styles.head_right if c.kind.value in _RIGHT else styles.head)
        for c in paper.columns
    ]
    body = [
        [_cell(value, column, styles) for value, column in zip(row, paper.columns, strict=True)]
        for row in paper.rows
    ]
    grid = Table(
        [head, *body],
        colWidths=column_widths(paper, width),
        repeatRows=1,
        # Only a very tall row may break inside itself; the rest move whole.
        splitInRow=int(any(isinstance(v, str) and len(v) > _TALL for r in paper.rows for v in r)),
        hAlign="LEFT",
    )
    grid.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), styles.primary),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PALE]),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, _RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [grid]


def _title(table: TableBlock, styles: _Styles) -> list[Flowable]:
    out: list[Flowable] = [Paragraph(_markup(table.title), styles.block)]
    if table.basis:
        out.append(Paragraph(_markup(table.basis), styles.small))
    return out


def _foot(table: TableBlock, styles: _Styles) -> list[Flowable]:
    paper = paper_table(table)
    extra = [column_notes(paper), hidden_note(table, paper)] if table.rows else []
    notes = [table.note or "", *extra]
    return [Spacer(1, 3), *(Paragraph(_markup(n), styles.small) for n in notes if n)]


def _chart(block: ChartBlock, styles: _Styles, width: float) -> list[Flowable]:
    data = chart_data(block)
    out = _title(block.table, styles)
    if data is not None:
        # The drawing stays with its title; its table may run over the page.
        data = fit_bars(data)
        parts = [*out, Spacer(1, 3), draw_chart(data, min(width, 560.0))]
        if note := drawing_note(data):
            parts.append(Paragraph(note, styles.small))
        out = [KeepTogether(parts), Spacer(1, 6)]
    return [*out, *_grid(block.table, styles, width), *_foot(block.table, styles)]


def _tile(item: Figure, styles: _Styles) -> list[Flowable]:
    column = Column(title=item.label, kind=item.kind, decimals=item.decimals, blank="Not measured")
    value, _, below = printed(item.value, column).partition("\n")
    notes = [n for n in (below, item.note or "") if n]
    return [
        Paragraph(_markup(item.label), styles.small),
        Paragraph(_markup(value), styles.value if len(value) < 24 else styles.body),  # noqa: PLR2004
        *(Paragraph(_markup(n), styles.small) for n in notes),
    ]


def _figures(block: FiguresBlock, styles: _Styles, width: float) -> list[Flowable]:
    across = min(4 if width < LANDSCAPE else 5, len(block.items))
    tiles: list[Any] = [_tile(item, styles) for item in block.items]
    tiles += [""] * (-len(tiles) % across)
    rows = [tiles[i : i + across] for i in range(0, len(tiles), across)]
    grid = Table(rows, colWidths=[width / across] * across, hAlign="LEFT")
    grid.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _PALE),
                ("INNERGRID", (0, 0), (-1, -1), 4, colors.white),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    out: list[Flowable] = [KeepTogether([Paragraph(_markup(block.title), styles.block), grid])]
    if block.note:
        out += [Spacer(1, 3), Paragraph(_markup(block.note), styles.small)]
    return out


def _prose(block: ProseBlock, styles: _Styles) -> list[Flowable]:
    out: list[Flowable] = []
    if block.title:
        out.append(Paragraph(_markup(block.title), styles.block))
    for text in block.paragraphs:
        if not text.strip():
            continue
        if block.style is ProseStyle.BULLETS:
            out.append(Paragraph(_markup(text), styles.bullet, bulletText="•"))
        else:
            style = styles.quote if block.style is ProseStyle.QUOTE else styles.body
            out.append(Paragraph(_markup(text), style))
    return out


def _block(block: Block, styles: _Styles, width: float) -> list[Flowable]:
    if isinstance(block, HeadingBlock):
        out: list[Flowable] = [CondPageBreak(60 * mm), Paragraph(_markup(block.title), styles.part)]
        if block.intro:
            out.append(Paragraph(_markup(block.intro), styles.body))
        return out
    if isinstance(block, FiguresBlock):
        return _figures(block, styles, width)
    if isinstance(block, ProseBlock):
        return _prose(block, styles)
    lead: list[Flowable] = [CondPageBreak(45 * mm)]
    if isinstance(block, ChartBlock):
        return lead + _chart(block, styles, width)
    return [
        *lead,
        *_title(block, styles),
        *_grid(block, styles, width),
        *_foot(block, styles),
    ]


def _opening(
    document: ExportDocument, dress: Dress, styles: _Styles, width: float
) -> list[Flowable]:
    """The title band, what was selected, and what to know before quoting it."""
    ink = colors.HexColor(contrasting_ink(dress.brand.primary_colour))
    white = ParagraphStyle("onband", parent=styles.body, textColor=ink, spaceAfter=0)
    big = ParagraphStyle("title", parent=white, fontName="Helvetica-Bold", fontSize=18, leading=22)
    lines: list[Flowable] = [Paragraph(_markup(document.title), big)]
    under = " · ".join(t for t in (dress.client, document.subtitle) if t)
    if document.internal:
        under = f"INTERNAL, NOT FOR CLIENTS{' · ' + under if under else ''}"
    if under:
        lines.append(Paragraph(_markup(under), white))
    band = Table([[lines]], colWidths=[width])
    band.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), styles.primary),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 11),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
            ]
        )
    )
    out: list[Flowable] = []
    if dress.logo:
        wide, high = ImageReader(io.BytesIO(dress.logo)).getSize()
        scale = min(120 / wide, 34 / high)
        logo = Image(io.BytesIO(dress.logo), wide * scale, high * scale, hAlign="LEFT")
        out += [logo, Spacer(1, 6)]
    out += [band, Spacer(1, 8)]
    made = f"{dress.made_at.day} {dress.made_at:%b %Y, %H:%M} UTC"
    pairs = [(s.label, s.value) for s in document.scope] + [("File made", made)]
    text = "&nbsp;&nbsp; ".join(f"<b>{_markup(k)}:</b> {_markup(v)}" for k, v in pairs)
    out.append(Paragraph(text, styles.small))
    if document.notes:
        out.append(Paragraph("Before quoting these figures", styles.block))
        out += [Paragraph(_markup(n), styles.bullet, bulletText="•") for n in document.notes]
    return out


class _Pages(BaseDocTemplate):
    """One page template with a footer, and a bookmark for every heading."""

    def __init__(self, buffer: io.BytesIO, document: ExportDocument, dress: Dress) -> None:
        wide = is_landscape(document)
        size = landscape(A4) if wide else A4
        super().__init__(buffer, pagesize=size, title=latin(document.title), author="")
        self.content_width = LANDSCAPE if wide else PORTRAIT
        self._line = " · ".join(
            latin(t)
            for t in (document.title, dress.brand.agency_name, dress.brand.footer_note)
            if t
        )
        self._marks = 0
        margin = (size[0] - self.content_width) / 2
        frame = Frame(
            margin, _MARGIN, self.content_width, size[1] - 2 * _MARGIN + 6 * mm, 0, 0, 0, 0
        )
        self.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=self._footer)])

    def _footer(self, canvas: Canvas, _doc: BaseDocTemplate) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(_MUTED)
        width = self.pagesize[0]
        canvas.drawString((width - self.content_width) / 2, 10 * mm, self._line[:150])
        edge = (width + self.content_width) / 2
        canvas.drawRightString(edge, 10 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    def afterFlowable(self, flowable: Flowable) -> None:  # noqa: N802 - ReportLab's hook
        """Bookmark each heading, so a long file can be stepped through."""
        name = getattr(getattr(flowable, "style", None), "name", "")
        if name in {"part", "block"}:
            self._marks += 1
            key = f"h{self._marks}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(flowable.getPlainText(), key, 0, 0)


def render_pdf(document: ExportDocument, dress: Dress) -> bytes:
    """The document as PDF bytes."""
    buffer = io.BytesIO()
    pages = _Pages(buffer, document, dress)
    styles = _Styles(dress.brand.primary_colour)
    width = pages.content_width
    story = _opening(document, dress, styles, width)
    for block in document.blocks:
        story += _block(block, styles, width)
    pages.build(story)
    return buffer.getvalue()
