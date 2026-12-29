"""Native Excel charts, drawn to one specification (ADR 0036).

openpyxl writes the chart parts Excel renders itself, so a workbook carries no
image and needs no second dependency. A chart made here reads its numbers from
cells of the same workbook: change a cell and the chart follows, and a reader
can always see the figure a bar stands for.

Every chart follows the rules the app's chart kit follows, so a client meets
one visual language on screen and in the file:

* one value axis per chart, starting at zero; a rate axis is fixed at 0-100%;
* flat fills, no 3-D, no gradient;
* a platform is always the same colour, and platforms are always listed in the
  same order;
* a doughnut only for a few exclusive parts that add up to the whole.

Colours are hex without the leading `#`, which is how openpyxl takes them.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from openpyxl.chart import BarChart, DoughnutChart, Reference
from openpyxl.chart.axis import ChartLines
from openpyxl.chart.data_source import NumFmt
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.layout import Layout, ManualLayout
from openpyxl.chart.marker import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.descriptors import Typed
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.text import CharacterProperties, ParagraphProperties

from src.core.platform_style import (
    ENGINE_COLOR,
    ENGINE_ORDER,
    NEUTRAL,
    engine_color,
    engine_rank,
)

__all__ = [
    "CLIENT",
    "CLIENT_LIGHT",
    "DOUGHNUT_PARTS",
    "ENGINE_COLOR",
    "ENGINE_ORDER",
    "NEUTRAL",
    "RIVAL",
    "THIRD",
    "bar_chart",
    "doughnut_chart",
    "engine_color",
    "engine_rank",
    "whole_percent",
]

# The platform order and colours live in `src/core/platform_style.py`, shared
# with the executive PDF; they are re-exported here for the workbooks.

#: The client, in the workbooks' own heading colour, and its paler twin for a
#: second measure of the same brand.
CLIENT: Final = "1F4E79"
CLIENT_LIGHT: Final = "8FB4DE"
#: A named rival.
RIVAL: Final = "5B6474"
#: A third party worth telling apart (a publisher, a brand not ruled on).
THIRD: Final = "00A888"
#: A doughnut asks the eye to compare angles; past this many parts it cannot.
DOUGHNUT_PARTS: Final = 6

_GRID: Final = "D9D9D9"
_SURFACE: Final = "FFFFFF"
_EMU_PER_PT: Final = 12_700
#: Hides a label whose value is zero: an empty slice or bar prints nothing.
_COUNT_FORMAT: Final = "0;-0;"
_PERCENT_FORMAT: Final = "0%;-0%;"


def whole_percent(hits: int, total: int) -> float | None:
    """`hits / total` as a whole-number percent, held as a fraction.

    Rounded here, by the same rule the sheets print their percentages with, so
    a chart label cannot differ from the cell beside it by a rounding rule.
    None when nothing was asked: an unmeasured share is a blank, never a zero.
    """
    return round(100 * hits / total) / 100 if total else None


def _line(color: str, points: float = 0.75) -> LineProperties:
    return LineProperties(solidFill=color, w=int(points * _EMU_PER_PT))


def _frame(chart: BarChart | DoughnutChart, size: int = 1100) -> None:
    """Give the title and the legend their own room, and square the frame.

    openpyxl leaves `overlay` unset, which Excel reads as "draw the title and
    the legend over the plot": a 100% bar then runs through the title. A chart
    title also defaults to 14pt, which wraps a sentence that names its unit.
    """
    chart.roundedCorners = False
    if chart.legend is not None:
        chart.legend.overlay = False
    title = chart.title
    if title is None or title.tx is None or title.tx.rich is None:
        return
    title.overlay = False
    for paragraph in title.tx.rich.p:
        paragraph.pPr = ParagraphProperties(defRPr=CharacterProperties(sz=size, b=True))
        for run in paragraph.r or []:
            run.rPr = CharacterProperties(sz=size, b=True)


class _Labels(DataLabelList):  # type: ignore[misc]  # openpyxl ships no types
    """Data labels whose number format Excel will use.

    openpyxl writes a label's format code and nothing else. Excel reads a
    format that does not also say `sourceLinked="0"` as "keep the format of
    the cells", so the code that hides the label of a zero was ignored and an
    empty part of a doughnut printed a 0.
    """

    numFmt = Typed(expected_type=NumFmt, allow_none=True)

    # Declared again because openpyxl builds these from the class body alone.
    __elements__ = DataLabelList.__elements__
    __nested__ = tuple(name for name in DataLabelList.__nested__ if name != "numFmt")
    __attrs__ = DataLabelList.__attrs__


def _labels(number_format: str, position: str | None) -> DataLabelList:
    labels = _Labels()
    labels.showVal = True
    labels.showSerName = False
    labels.showCatName = False
    labels.showLegendKey = False
    labels.showPercent = False
    labels.showLeaderLines = False
    labels.numFmt = NumFmt(formatCode=number_format, sourceLinked=False)
    if position:
        labels.position = position
    return labels


def _count_step(largest: float) -> int:
    """A whole tick step for a count axis, so it never prints 0, 0.5, 1."""
    if largest <= 5:  # noqa: PLR2004 - five ticks is the most a small chart carries
        return 1
    raw = largest / 5
    magnitude = 10 ** math.floor(math.log10(raw))
    for multiple in (1, 2, 5, 10):
        if multiple * magnitude >= raw:
            return int(multiple * magnitude)
    return int(10 * magnitude)


def bar_chart(  # noqa: PLR0913 - one argument per thing a reader can see
    *,
    title: str,
    categories: Reference,
    series: Sequence[tuple[Reference, str]],
    percent: bool = False,
    horizontal: bool = False,
    one_bar_per_category: bool = False,
    stacked: bool = False,
    labels: bool = False,
    largest: float | None = None,
    axis_title: str | None = None,
    width: float = 16.0,
    height: float = 9.0,
) -> BarChart:
    """Clustered bars on one axis that starts at zero.

    Each entry of `series` is a column of cells whose first cell is its name,
    and the colour it is drawn in. `percent` fixes the axis at 0-100%.

    `one_bar_per_category` is for a ranked list coloured by group: each group
    is its own series with blanks where it does not apply, and the series are
    laid over one another, so every category shows the one bar that has a
    value and the legend names the groups.

    `stacked` is for exclusive parts of one count per category (each outlet in
    exactly one state): the parts are laid end to end, and a label sits inside
    its own part, because a stack has no free end to print it at. `largest` is
    then the whole a bar adds up to, and the axis ends there.
    """
    chart = BarChart()
    chart.type = "bar" if horizontal else "col"
    chart.grouping = "stacked" if stacked else "clustered"
    chart.title = title
    chart.width = width
    chart.height = height
    chart.gapWidth = 60 if one_bar_per_category or stacked else 80
    chart.overlap = 100 if one_bar_per_category or stacked else -10
    for values, color in series:
        chart.add_data(values, titles_from_data=True)
        drawn = chart.series[-1]
        drawn.graphicalProperties = GraphicalProperties(solidFill=color, ln=_line(color))
        if labels:
            drawn.dLbls = _labels(
                _PERCENT_FORMAT if percent else _COUNT_FORMAT, "ctr" if stacked else "outEnd"
            )
    chart.set_categories(categories)

    value_axis, category_axis = chart.y_axis, chart.x_axis
    # openpyxl 3.1 writes an axis as deleted unless told otherwise.
    value_axis.delete = False
    category_axis.delete = False
    value_axis.scaling.min = 0
    if percent:
        value_axis.scaling.max = 1
        value_axis.majorUnit = 0.25
        value_axis.number_format = "0%"
    else:
        value_axis.number_format = "0"
        if largest is not None:
            value_axis.majorUnit = _count_step(largest)
            if stacked:
                value_axis.scaling.max = largest
    value_axis.majorGridlines = ChartLines(spPr=GraphicalProperties(ln=_line(_GRID)))
    value_axis.title = axis_title
    category_axis.tickLblPos = "low"
    if horizontal:
        # Excel draws the first category at the bottom; a ranked list reads
        # from the top, and the value axis stays underneath.
        category_axis.scaling.orientation = "maxMin"
        value_axis.crosses = "max"
    if len(series) > 1 or one_bar_per_category:
        # A lone group still needs naming: its colour means "whose site".
        chart.legend.position = "b"
    else:
        chart.legend = None
    if labels and percent and not horizontal:
        # The axis stops at 100%, so the label of a full bar sits above the
        # plot. Hold the plot down a little or that label lands on the title.
        chart.layout = Layout(
            manualLayout=ManualLayout(
                layoutTarget="inner", xMode="edge", yMode="edge", x=0.08, y=0.19, w=0.89, h=0.56
            )
        )
    _frame(chart)
    return chart


def doughnut_chart(  # noqa: PLR0913 - one argument per thing a reader can see
    *,
    title: str,
    categories: Reference,
    values: Reference,
    colors: Sequence[str],
    width: float = 16.0,
    height: float = 9.0,
) -> DoughnutChart:
    """One whole split into at most six exclusive parts, each labelled with its count.

    `values` is a column whose first cell is its name. The caller owns the
    promise that the parts add up to the whole; a set of overlapping shares
    belongs in bars.
    """
    if len(colors) > DOUGHNUT_PARTS:
        msg = f"A doughnut holds at most {DOUGHNUT_PARTS} parts; use bars for {len(colors)}."
        raise ValueError(msg)
    chart = DoughnutChart()
    chart.title = title
    chart.width = width
    chart.height = height
    chart.holeSize = 58
    chart.varyColors = True
    chart.add_data(values, titles_from_data=True)
    chart.set_categories(categories)
    drawn = chart.series[0]
    for index, color in enumerate(colors):
        # A white seam keeps two neighbouring parts apart without a border colour.
        drawn.dPt.append(
            DataPoint(
                idx=index,
                spPr=GraphicalProperties(solidFill=color, ln=_line(_SURFACE, 1.5)),
            )
        )
    drawn.dLbls = _labels(_COUNT_FORMAT, None)
    # A count sits on its own part, light or dark; a white plate keeps it legible on both.
    drawn.dLbls.spPr = GraphicalProperties(solidFill=_SURFACE, ln=LineProperties(noFill=True))
    chart.legend.position = "r"
    _frame(chart)
    return chart
