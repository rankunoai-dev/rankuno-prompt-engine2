"""Charts Word draws itself, not pictures (ADR 0038).

python-docx has no chart support, so the chart part is written here: a small,
fixed piece of DrawingML with the numbers stored in it. Word, Google Docs and
LibreOffice render it at any zoom, and a reader can restyle it.
"""

from __future__ import annotations

from typing import Any, Final
from xml.sax.saxutils import escape

from docx.opc.constants import RELATIONSHIP_TYPE
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml

from src.modules.exporting.layout import ChartData, Plot
from src.modules.exporting.schemas import ChartShape
from src.modules.exporting.values import clean

__all__ = ["add_chart", "chart_xml"]

_TYPE: Final = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
_NS: Final = (
    'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
)
_EMU: Final = 12_700


def _format(chart: ChartData) -> str:
    if chart.unit == "percent":
        return "0%"
    if chart.unit == "usd":
        return "$#,##0." + "0" * (chart.decimals or 2)
    return "#,##0" + ("." + "0" * chart.decimals if chart.decimals else "")


def _fill(colour: str) -> str:
    return f'<a:solidFill><a:srgbClr val="{colour.lstrip("#").upper()}"/></a:solidFill>'


def _font(size: int = 800, colour: str = "404856") -> str:
    return (
        f'<c:txPr><a:bodyPr/><a:p><a:pPr><a:defRPr sz="{size}">{_fill(colour)}'
        '<a:latin typeface="Calibri"/></a:defRPr></a:pPr>'
        '<a:endParaRPr lang="en-US"/></a:p></c:txPr>'
    )


def _labels(chart: ChartData, position: str) -> str:
    where = f'<c:dLblPos val="{position}"/>' if position else ""
    ink = _font(800, "FFFFFF") if position == "ctr" else _font()
    return (
        f'<c:dLbls><c:numFmt formatCode="{escape(_format(chart))}" sourceLinked="0"/>'
        f"<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>{ink}{where}"
        '<c:showLegendKey val="0"/><c:showVal val="1"/><c:showCatName val="0"/>'
        '<c:showSerName val="0"/><c:showPercent val="0"/><c:showBubbleSize val="0"/></c:dLbls>'
    )


def _points(chart: ChartData) -> str:
    """One colour per bar or slice."""
    bars = chart.shape is not ChartShape.DONUT
    flag = '<c:invertIfNegative val="0"/>' if bars else ""
    return "".join(
        f'<c:dPt><c:idx val="{i}"/>{flag}<c:bubble3D val="0"/>'
        f"<c:spPr>{_fill(colour)}</c:spPr></c:dPt>"
        for i, colour in enumerate(chart.row_colours)
    )


def _series(chart: ChartData, plot: Plot, index: int) -> str:
    count = len(chart.categories)
    cats = "".join(
        f'<c:pt idx="{i}"><c:v>{escape(clean(name)[:120])}</c:v></c:pt>'
        for i, name in enumerate(chart.categories)
    )
    # A missing point is simply absent: Word then leaves a gap, never a zero.
    values = "".join(
        f'<c:pt idx="{i}"><c:v>{value!r}</c:v></c:pt>'
        for i, value in enumerate(plot.values)
        if value is not None
    )
    name = escape(clean(plot.name))
    own = len(chart.plots) == 1
    if chart.shape is ChartShape.LINE:
        look = f'<c:spPr><a:ln w="22225" cap="rnd">{_fill(plot.colour)}<a:round/></a:ln></c:spPr>'
        look += (
            f'<c:marker><c:symbol val="circle"/><c:size val="5"/><c:spPr>{_fill(plot.colour)}'
            f'<a:ln w="6350">{_fill(plot.colour)}</a:ln></c:spPr></c:marker>'
        )
        labels = ""
    elif chart.shape is ChartShape.DONUT:
        look, labels = _points(chart), _labels(chart, "").replace("404856", "FFFFFF")
    else:
        look = f'<c:spPr>{_fill(plot.colour)}</c:spPr><c:invertIfNegative val="0"/>'
        look += _points(chart) if own else ""
        labels = _labels(chart, "ctr" if chart.shape is ChartShape.STACKED else "outEnd")
    smooth = '<c:smooth val="0"/>' if chart.shape is ChartShape.LINE else ""
    return (
        f'<c:ser><c:idx val="{index}"/><c:order val="{index}"/>'
        f'<c:tx><c:strRef><c:f>s{index}</c:f><c:strCache><c:ptCount val="1"/>'
        f'<c:pt idx="0"><c:v>{name}</c:v></c:pt></c:strCache></c:strRef></c:tx>{look}{labels}'
        f'<c:cat><c:strLit><c:ptCount val="{count}"/>{cats}</c:strLit></c:cat>'
        f"<c:val><c:numLit><c:formatCode>General</c:formatCode>"
        f'<c:ptCount val="{count}"/>{values}</c:numLit></c:val>{smooth}</c:ser>'
    )


def _axes(chart: ChartData) -> str:
    line = chart.shape is ChartShape.LINE
    top = '<c:max val="1"/>' if chart.unit == "percent" else ""
    order = "minMax" if line else "maxMin"
    grid = f'<c:majorGridlines><c:spPr><a:ln w="6350">{_fill("E3E7EC")}</a:ln></c:spPr>'
    return (
        f'<c:catAx><c:axId val="11"/><c:scaling><c:orientation val="{order}"/></c:scaling>'
        f'<c:delete val="0"/><c:axPos val="{"b" if line else "l"}"/>'
        '<c:numFmt formatCode="General" sourceLinked="0"/><c:majorTickMark val="none"/>'
        f'<c:minorTickMark val="none"/><c:tickLblPos val="low"/>{_font()}'
        '<c:crossAx val="12"/><c:crosses val="autoZero"/></c:catAx>'
        f'<c:valAx><c:axId val="12"/><c:scaling><c:orientation val="minMax"/>{top}'
        f'<c:min val="0"/></c:scaling><c:delete val="0"/><c:axPos val="{"l" if line else "b"}"/>'
        f"{grid}</c:majorGridlines>"
        f'<c:numFmt formatCode="{escape(_format(chart))}" sourceLinked="0"/>'
        '<c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
        f'{_font()}<c:crossAx val="11"/><c:crosses val="{"autoZero" if line else "max"}"/>'
        "</c:valAx>"
    )


def chart_xml(chart: ChartData) -> str:
    """The chart part's XML."""
    series = "".join(_series(chart, plot, i) for i, plot in enumerate(chart.plots))
    ids = '<c:axId val="11"/><c:axId val="12"/>'
    if chart.shape is ChartShape.LINE:
        plot = (
            f'<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>{series}'
            f'<c:marker val="1"/>{ids}</c:lineChart>{_axes(chart)}'
        )
    elif chart.shape is ChartShape.DONUT:
        plot = (
            f'<c:doughnutChart><c:varyColors val="1"/>{series}<c:firstSliceAng val="0"/>'
            '<c:holeSize val="58"/></c:doughnutChart>'
        )
    else:
        stacked = chart.shape is ChartShape.STACKED
        grouping = "stacked" if stacked else "clustered"
        plot = (
            f'<c:barChart><c:barDir val="bar"/><c:grouping val="{grouping}"/>'
            f'<c:varyColors val="0"/>{series}<c:gapWidth val="60"/>'
            f'<c:overlap val="{100 if stacked else -5}"/>{ids}</c:barChart>{_axes(chart)}'
        )
    named = len(chart.plots) > 1 or chart.shape in {ChartShape.DONUT, ChartShape.LINE}
    place = "r" if chart.shape is ChartShape.DONUT else "t"
    legend = (
        f'<c:legend><c:legendPos val="{place}"/><c:overlay val="0"/>{_font()}</c:legend>'
        if named
        else ""
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><c:chartSpace {_NS}>'
        '<c:roundedCorners val="0"/><c:chart><c:autoTitleDeleted val="1"/>'
        f"<c:plotArea><c:layout/>{plot}</c:plotArea>{legend}"
        '<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart>'
        "<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr></c:chartSpace>"
    )


def _height(chart: ChartData) -> float:
    if chart.shape is ChartShape.LINE:
        return 210.0
    if chart.shape is ChartShape.DONUT:
        return 170.0
    each = 15.0 * (1 if chart.shape is ChartShape.STACKED else len(chart.plots)) + 10
    return min(70.0 + each * len(chart.categories), 560.0)


def add_chart(document: Any, chart: ChartData, title: str, index: int, width: float) -> None:
    """Append the chart as an inline drawing in its own paragraph."""
    package = document.part.package
    name = PackURI(f"/word/charts/chart{index}.xml")
    part = Part(name, _TYPE, chart_xml(chart).encode("utf-8"), package)
    rel = document.part.relate_to(part, RELATIONSHIP_TYPE.CHART)
    cx, cy = int(width * _EMU), int(_height(chart) * _EMU)
    label = escape(clean(title), {'"': "&quot;"})
    drawing = parse_xml(
        '<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        f'{_NS}><wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{1000 + index}" name="Chart {index}" '
        f'descr="{label}"/><wp:cNvGraphicFramePr/><a:graphic>'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
        f'<c:chart r:id="{rel}"/></a:graphicData></a:graphic></wp:inline></w:drawing>'
    )
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.keep_with_next = True
    paragraph.add_run()._r.append(drawing)
