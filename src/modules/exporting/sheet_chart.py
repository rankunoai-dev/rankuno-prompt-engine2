"""The workbook's native charts, which read the cells of the table beside them."""

from __future__ import annotations

from typing import Any

from openpyxl.chart import LineChart, Reference
from openpyxl.chart.data_source import StrRef
from openpyxl.chart.series import SeriesLabel
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.utils import get_column_letter

from src.core.xlsx_charts import DOUGHNUT_PARTS, bar_chart, doughnut_chart
from src.modules.exporting.flat import FlatColumn, number_format
from src.modules.exporting.layout import ChartData, is_dated
from src.modules.exporting.schemas import ChartBlock, ChartShape
from src.modules.exporting.values import clean

__all__ = ["add_sheet_chart"]


def add_sheet_chart(
    sheet: Any, block: ChartBlock, data: ChartData, columns: list[FlatColumn], head: int
) -> None:
    """A native chart beside the table, reading the table's own cells."""

    def _at(source: int) -> int:
        return next(i for i, c in enumerate(columns, start=1) if c.source == source)

    shown = len(data.categories)
    first = head + 1 + (data.left_out if data.shape is ChartShape.LINE else 0)
    names = Reference(sheet, min_col=_at(block.category), min_row=first, max_row=first + shown - 1)
    refs = [
        (Reference(sheet, min_col=_at(s.column), min_row=head, max_row=first + shown - 1), p)
        for s, p in zip(block.series, data.plots, strict=True)
    ]
    title = clean(block.table.title)
    tall = min(6.0 + 0.7 * shown * (len(refs) if data.shape is ChartShape.BARS else 1), 24.0)
    chart: Any
    if data.shape is ChartShape.LINE:
        chart = _line(sheet, block, data, columns, head, first)
    elif data.shape is ChartShape.DONUT and shown <= DOUGHNUT_PARTS:
        tints = [c.lstrip("#") for c in data.row_colours]
        chart = doughnut_chart(title=title, categories=names, values=refs[0][0], colors=tints)
    else:
        dated = is_dated(block)
        peak = max(v or 0 for p in data.plots for v in p.values)
        stacked = data.shape is ChartShape.STACKED
        if stacked:
            peak = max(sum(p.values[i] or 0 for p in data.plots) for i in range(shown))
        chart = bar_chart(
            title=title,
            categories=names,
            series=[(ref, plot.colour.lstrip("#")) for ref, plot in refs],
            percent=data.unit == "percent",
            horizontal=not dated,
            stacked=stacked,
            labels=data.unit != "usd" and not dated,
            largest=peak if data.unit == "number" and peak >= 1 else None,
            height=9.0 if dated else tall,
        )
    sheet.add_chart(chart, f"{get_column_letter(len(columns) + 2)}{head}")


def _line(  # noqa: PLR0913 - the ranges a line is read from
    sheet: Any,
    block: ChartBlock,
    data: ChartData,
    columns: list[FlatColumn],
    head: int,
    first: int,
) -> Any:
    chart = LineChart()
    chart.title = clean(block.table.title)
    chart.width, chart.height = 20.0, 9.0
    last = first + len(data.categories) - 1
    for series, plot in zip(block.series, data.plots, strict=True):
        at = next(i for i, c in enumerate(columns, start=1) if c.source == series.column)
        chart.add_data(Reference(sheet, min_col=at, min_row=first, max_row=last))
        drawn = chart.series[-1]
        drawn.tx = _title_ref(sheet, at, head)
        tint = plot.colour.lstrip("#")
        drawn.graphicalProperties = GraphicalProperties(ln=LineProperties(solidFill=tint, w=22225))
        drawn.marker.symbol, drawn.marker.size = "circle", 5
        drawn.marker.graphicalProperties = GraphicalProperties(solidFill=tint)
        drawn.smooth = False
    at = next(i for i, c in enumerate(columns, start=1) if c.source == block.category)
    chart.set_categories(Reference(sheet, min_col=at, min_row=first, max_row=last))
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.x_axis.number_format = "yyyy-mm-dd"
    chart.y_axis.scaling.min = 0
    chart.y_axis.number_format = number_format(data.unit, data.decimals)
    if data.unit == "percent":
        chart.y_axis.scaling.max, chart.y_axis.number_format = 1, "0%"
    chart.dispBlanksAs = "gap"
    chart.title.overlay = False
    chart.legend.position, chart.legend.overlay = "b", False
    return chart


def _title_ref(sheet: Any, column: int, head: int) -> Any:
    return SeriesLabel(strRef=StrRef(f"'{sheet.title}'!${get_column_letter(column)}${head}"))
