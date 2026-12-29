"""An export document as an editable Word file (ADR 0038).

Real headings, real tables with a repeating header row and charts Word draws,
so the reader can restyle the file, build a contents page from it, or paste a
table into their own report.
"""

from __future__ import annotations

import io
from typing import Any, Final

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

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
from src.modules.exporting.schemas import (
    Block,
    ChartBlock,
    Column,
    ExportDocument,
    FiguresBlock,
    HeadingBlock,
    Link,
    ProseBlock,
    ProseStyle,
    TableBlock,
)
from src.modules.exporting.values import clean, clip, printed, safe_url
from src.modules.exporting.word_chart import add_chart

__all__ = ["render_docx"]

_MUTED: Final = "5B6472"
_RIGHT: Final = frozenset({"number", "percent", "usd"})
_WHITE_ROW: Final = "FFFFFF"
_PALE: Final = "F4F6F9"


def _rgb(colour: str) -> RGBColor:
    return RGBColor.from_string(colour.lstrip("#").upper())


def _shade(cell: Any, colour: str) -> None:
    fill = OxmlElement("w:shd")
    fill.set(qn("w:val"), "clear")
    fill.set(qn("w:color"), "auto")
    fill.set(qn("w:fill"), colour.lstrip("#").upper())
    cell._tc.get_or_add_tcPr().append(fill)


def _flag(row: Any, tag: str) -> None:
    row._tr.get_or_add_trPr().append(OxmlElement(tag))


def _link(paragraph: Any, text: str, url: str, size: float) -> None:
    rel = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    holder = OxmlElement("w:hyperlink")
    holder.set(qn("r:id"), rel)
    run = paragraph.add_run(text)
    run.font.size = Pt(size)
    run.font.color.rgb = _rgb("1C5FB0")
    holder.append(run._r)
    paragraph._p.append(holder)


class _Writer:
    """Writes blocks into one document, in order."""

    def __init__(self, document: ExportDocument, dress: Dress) -> None:
        self.source = document
        self.dress = dress
        self.doc: Any = Document()
        self.primary = dress.brand.primary_colour
        self.wide = is_landscape(document)
        self.width = LANDSCAPE if self.wide else PORTRAIT
        self.charts = 0
        self._page()
        self._styles()

    def _page(self) -> None:
        section = self.doc.sections[0]
        short, long = Mm(210), Mm(297)
        section.orientation = WD_ORIENT.LANDSCAPE if self.wide else WD_ORIENT.PORTRAIT
        section.page_width, section.page_height = (long, short) if self.wide else (short, long)
        side = (section.page_width - Pt(self.width)) // 2
        section.left_margin = section.right_margin = side
        section.top_margin = section.bottom_margin = Mm(18)
        brand = self.dress.brand
        line = " · ".join(t for t in (self.source.title, brand.agency_name, brand.footer_note) if t)
        foot = section.footer.paragraphs[0]
        self._run(foot, f"{line} · Page ", 7.5, _MUTED)
        run = foot.add_run()
        run.font.size = Pt(7.5)
        for kind, text in (("begin", ""), ("", "PAGE"), ("end", "")):
            if kind:
                node = OxmlElement("w:fldChar")
                node.set(qn("w:fldCharType"), kind)
            else:
                node = OxmlElement("w:instrText")
                node.text = text
            run._r.append(node)

    def _styles(self) -> None:
        styles = self.doc.styles
        normal = styles["Normal"]
        normal.font.name, normal.font.size = "Calibri", Pt(10)
        normal.paragraph_format.space_after = Pt(5)
        ink = _rgb(ink_on_paper(self.primary))
        for name, size, before in (("Title", 20, 0), ("Heading 1", 15, 14), ("Heading 2", 12, 12)):
            style = styles[name]
            style.font.name, style.font.size, style.font.bold = "Calibri", Pt(size), True
            style.font.color.rgb = ink
            # The theme font would win over the name set above.
            fonts = style.element.rPr.rFonts
            for key in list(fonts.attrib):
                if "Theme" in key:
                    del fonts.attrib[key]
            style.paragraph_format.space_before = Pt(before)
            style.paragraph_format.space_after = Pt(3)

    def _run(self, paragraph: Any, text: str, size: float, colour: str | None = None) -> Any:
        run = paragraph.add_run(clean(text))
        run.font.size = Pt(size)
        if colour:
            run.font.color.rgb = _rgb(colour)
        return run

    def small(self, text: str, *, keep: bool = False) -> None:
        """A quiet line: a basis, a caveat."""
        paragraph = self.doc.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(3)
        paragraph.paragraph_format.keep_with_next = keep
        self._run(paragraph, text, 8.5, _MUTED)

    def opening(self) -> None:
        """Title, scope, and what to know before quoting a figure."""
        source, dress = self.source, self.dress
        if dress.logo:
            self.doc.add_picture(io.BytesIO(dress.logo), height=Pt(32))
        self.doc.add_paragraph(clean(source.title), style="Title")
        under = [t for t in (dress.client, source.subtitle) if t]
        if source.internal:
            under.insert(0, "INTERNAL, NOT FOR CLIENTS")
        if under:
            self._run(self.doc.add_paragraph(), " · ".join(under), 11, _MUTED)
        made = f"{dress.made_at.day} {dress.made_at:%b %Y, %H:%M} UTC"
        paragraph = self.doc.add_paragraph()
        for label, value in [*((s.label, s.value) for s in source.scope), ("File made", made)]:
            self._run(paragraph, f"{label}: ", 8.5, _MUTED).bold = True
            self._run(paragraph, f"{value}   ", 8.5, _MUTED)
        if source.notes:
            self.doc.add_heading("Before quoting these figures", 2)
            for note in source.notes:
                self.doc.add_paragraph(clean(note), style="List Bullet")

    def grid(self, table: TableBlock) -> None:
        """The table, or the sentence that explains why it is empty."""
        if not table.rows:
            self.doc.add_paragraph(clean(table.empty or "Nothing to show for this selection."))
            return
        paper = paper_table(table)
        widths = column_widths(paper, self.width)
        grid = self.doc.add_table(rows=0, cols=len(paper.columns))
        grid.autofit = False
        for column, width in zip(grid.columns, widths, strict=True):
            column.width = Pt(width)
        head = grid.add_row()
        _flag(head, "w:tblHeader")
        ink = contrasting_ink(self.primary)
        for cell, column, width in zip(head.cells, paper.columns, widths, strict=True):
            cell.width = Pt(width)
            _shade(cell, self.primary)
            paragraph = self._tight(cell, column)
            self._run(paragraph, column.title, 8.5, ink).bold = True
        for index, row in enumerate(paper.rows):
            line = grid.add_row()
            _flag(line, "w:cantSplit")
            for cell, column, width, value in zip(
                line.cells, paper.columns, widths, row, strict=True
            ):
                cell.width = Pt(width)
                _shade(cell, _PALE if index % 2 else _WHITE_ROW)
                paragraph = self._tight(cell, column)
                text = clip(printed(value, column))
                target = safe_url(value.url) if isinstance(value, Link) else None
                if target:
                    _link(paragraph, text, target, 8.5)
                else:
                    self._run(paragraph, text, 8.5)

    def _tight(self, cell: Any, column: Column) -> Any:
        paragraph = cell.paragraphs[0]
        paragraph.paragraph_format.space_after = Pt(2)
        paragraph.paragraph_format.space_before = Pt(2)
        if column.kind.value in _RIGHT:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        return paragraph

    def table(self, table: TableBlock, chart: ChartBlock | None = None) -> None:
        """A titled table, with its drawing above it when it has one."""
        self.doc.add_heading(clean(table.title), 2)
        if table.basis:
            self.small(table.basis, keep=True)
        data = chart_data(chart) if chart else None
        if data is not None:
            self.charts += 1
            add_chart(self.doc, data, table.title, self.charts, min(self.width, 560.0))
            if note := drawing_note(data):
                self.small(note)
        self.grid(table)
        if table.note:
            self.small(table.note)
        paper = paper_table(table)
        for text in (column_notes(paper), hidden_note(table, paper)) if table.rows else ():
            if text:
                self.small(text)

    def figures(self, block: FiguresBlock) -> None:
        """Headline numbers as a borderless row of tiles."""
        self.doc.add_heading(clean(block.title), 2)
        across = min(4, len(block.items))
        grid = self.doc.add_table(rows=-(-len(block.items) // across), cols=across)
        for index, item in enumerate(block.items):
            cell = grid.cell(index // across, index % across)
            _shade(cell, _PALE)
            column = Column(
                title=item.label, kind=item.kind, decimals=item.decimals, blank="Not measured"
            )
            value, _, below = printed(item.value, column).partition("\n")
            self._run(cell.paragraphs[0], item.label, 8.5, _MUTED)
            big = 15.0 if len(value) < 24 else 10.0  # noqa: PLR2004 - longer is a sentence
            self._run(cell.add_paragraph(), value, big, ink_on_paper(self.primary)).bold = True
            for note in (below, item.note):
                if note:
                    self._run(cell.add_paragraph(), note, 8, _MUTED)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(1)
        if block.note:
            self.small(block.note)

    def prose(self, block: ProseBlock) -> None:
        """Running text."""
        if block.title:
            self.doc.add_heading(clean(block.title), 2)
        style = {
            ProseStyle.BODY: "Normal",
            ProseStyle.BULLETS: "List Bullet",
            ProseStyle.QUOTE: "Quote",
        }[block.style]
        for text in block.paragraphs:
            if text.strip():
                self.doc.add_paragraph(clean(text), style=style)

    def block(self, block: Block) -> None:
        """Write one block."""
        if isinstance(block, HeadingBlock):
            self.doc.add_heading(clean(block.title), 1)
            if block.intro:
                self.doc.add_paragraph(clean(block.intro))
        elif isinstance(block, FiguresBlock):
            self.figures(block)
        elif isinstance(block, ProseBlock):
            self.prose(block)
        elif isinstance(block, ChartBlock):
            self.table(block.table, block)
        else:
            self.table(block)


def render_docx(document: ExportDocument, dress: Dress) -> bytes:
    """The document as .docx bytes."""
    writer = _Writer(document, dress)
    writer.opening()
    for block in document.blocks:
        writer.block(block)
    writer.doc.core_properties.title = clean(document.title)[:250]
    writer.doc.core_properties.author = dress.brand.agency_name or ""
    writer.doc.core_properties.comments = ""
    buffer = io.BytesIO()
    writer.doc.save(buffer)
    return buffer.getvalue()
