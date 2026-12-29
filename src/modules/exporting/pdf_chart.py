"""The export's charts, in ReportLab shapes (ADR 0038, rules of ADR 0036).

Value axes start at zero, a rate axis ends at 100%, an unmeasured value is a
gap, and the number is printed on the mark, so nothing depends on colour.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Final

from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String, Wedge
from reportlab.lib import colors
from reportlab.pdfbase.pdfmetrics import stringWidth

from src.modules.exporting.layout import ChartData
from src.modules.exporting.schemas import ChartShape
from src.modules.exporting.values import latin

__all__ = ["draw_chart", "fit_bars", "mark_label"]

_BAR: Final = 11.0
_GROUPED: Final = 8.0
_GAP: Final = 8.0
_TIGHT: Final = 2.0
"""Space between rows: roomy when it fits, tight before any row is dropped."""
_INK: Final = colors.HexColor("#2b3340")
_MUTED: Final = colors.HexColor("#5b6472")
_GRID: Final = colors.HexColor("#e3e7ec")
_SIZE: Final = 8.0
_TALLEST: Final = 420.0
"""What a sideways page has left under a title; a taller drawing fits no page."""


def mark_label(value: float, chart: ChartData) -> str:
    """The number printed on a mark."""
    if chart.unit == "percent":
        return f"{int(value * 100 + 0.5)}%"
    if chart.unit == "usd":
        return f"${value:,.{chart.decimals or 2}f}"
    return f"{value:,.{chart.decimals}f}"


def _tick(value: float, top: float, chart: ChartData) -> str:
    """An axis label: whole dollars once the axis is long enough to need no cents."""
    if chart.unit == "usd" and top >= 5:  # noqa: PLR2004 - five steps of a dollar
        return f"${value:,.0f}" if (top / 5).is_integer() else f"${value:,.2f}"
    return mark_label(value, chart)


def _text(d: Drawing, x: float, y: float, text: str, **kw: object) -> None:
    style = {"fontName": "Helvetica", "fontSize": _SIZE, "fillColor": _INK, **kw}
    d.add(String(x, y, text, **style))


def _fit(text: str, room: float) -> str:
    text = latin(text).replace("\n", " ")
    if stringWidth(text, "Helvetica", _SIZE) <= room:
        return text
    while text and stringWidth(text + "…", "Helvetica", _SIZE) > room:
        text = text[:-1]
    return text.rstrip() + "…"


def _top(chart: ChartData, stacked: bool) -> float:
    if chart.unit == "percent":
        return 1.0
    if stacked:
        peak = max(
            sum(v or 0 for v in row) for row in zip(*(p.values for p in chart.plots), strict=True)
        )
    else:
        peak = max(v or 0 for p in chart.plots for v in p.values)
    if chart.unit == "number" and chart.decimals == 0:
        peak = max(peak, 5)
    step = 10 ** math.floor(math.log10(peak)) if peak > 0 else 1.0
    return next(m * step for m in (1, 2, 3, 4, 5, 10) if m * step >= peak)


def _legend(d: Drawing, items: list[tuple[str, str]], width: float, y: float) -> None:
    x = 0.0
    for name, colour in items:
        label = _fit(name, 150)
        need = 14 + stringWidth(label, "Helvetica", _SIZE) + 14
        if x + need > width and x > 0:
            x, y = 0.0, y - 13
        d.add(Rect(x, y, 8, 8, fillColor=colors.HexColor(colour), strokeColor=None))
        _text(d, x + 12, y + 1, label, fillColor=_MUTED)
        x += need


def _legend_height(items: list[tuple[str, str]], width: float) -> float:
    x, lines = 0.0, 1
    for name, _ in items:
        need = 28 + stringWidth(_fit(name, 150), "Helvetica", _SIZE)
        if x + need > width and x > 0:
            x, lines = 0.0, lines + 1
        x += need
    return lines * 13.0 + 6


def fit_bars(chart: ChartData) -> ChartData:
    """The bars that fit one page, counting the rest as left out.

    Bars over time keep the newest, which `chart_data` puts last.
    """
    if chart.shape is ChartShape.DONUT and len(chart.categories) * 14 > _TALLEST:
        # Cutting a whole would misstate every share, so its parts become bars.
        chart = replace(chart, shape=ChartShape.BARS)
    if chart.shape in {ChartShape.LINE, ChartShape.DONUT}:
        return chart
    each = _BAR if chart.shape is ChartShape.STACKED or len(chart.plots) == 1 else _GROUPED
    most = max(1, int(_TALLEST / (each * _lanes(chart) + _TIGHT)))
    if len(chart.categories) <= most:
        return chart
    keep = slice(-most, None) if chart.dated else slice(0, most)
    return replace(
        chart,
        categories=chart.categories[keep],
        plots=[replace(p, values=p.values[keep]) for p in chart.plots],
        row_colours=chart.row_colours[keep],
        left_out=chart.left_out + len(chart.categories) - most,
    )


def _lanes(chart: ChartData) -> int:
    return 1 if chart.shape is ChartShape.STACKED else len(chart.plots)


def _bars(chart: ChartData, width: float) -> Drawing:
    stacked = chart.shape is ChartShape.STACKED
    many = len(chart.plots) > 1
    keys = [(p.name, p.colour) for p in chart.plots]
    head = _legend_height(keys, width) if many else 0.0
    thick = _BAR if stacked or not many else _GROUPED
    bars = thick * _lanes(chart)
    row = bars + min(_GAP, max(_TIGHT, _TALLEST / len(chart.categories) - bars))
    height = head + row * len(chart.categories) + 16
    longest = max(stringWidth(_fit(c, 190), "Helvetica", _SIZE) for c in chart.categories)
    left = min(longest, 190.0) + 8
    span = width - left - 52
    top = _top(chart, stacked)
    d = Drawing(width, height)
    if many:
        _legend(d, keys, width, height - 9)
    parts = 4 if chart.unit == "percent" else 5
    for i in range(parts + 1):
        x = left + span * i / parts
        d.add(Line(x, 12, x, height - head, strokeColor=_GRID, strokeWidth=0.5))
        tick = _tick(top * i / parts, top, chart)
        _text(d, x, 2, tick, fontSize=7, fillColor=_MUTED, textAnchor="middle")
    for i, name in enumerate(chart.categories):
        y = height - head - row * (i + 1) + (row - bars) / 2
        _text(d, 0, y + bars / 2 - 3, _fit(name, 190))
        at = left
        for j, plot in enumerate(chart.plots):
            value = plot.values[i]
            slot = y if stacked or not many else y + thick * (len(chart.plots) - 1 - j)
            if value is None:
                if not stacked:
                    _text(d, left + 3, slot + 1.5, "not measured", fontSize=6.5, fillColor=_MUTED)
                continue
            size = span * min(max(value, 0) / top, 1.0)
            colour = plot.colour if many else chart.row_colours[i]
            fill = colors.HexColor(colour)
            start = at if stacked else left
            d.add(Rect(start, slot, size, thick - 1, fillColor=fill, strokeColor=None))
            label = mark_label(value, chart)
            if not stacked:
                _text(d, start + size + 3, slot + 1.5, label, fontSize=7)
            elif size > stringWidth(label, "Helvetica-Bold", 7) + 4:
                _text(
                    d,
                    start + size / 2,
                    slot + 2,
                    label,
                    fontSize=7,
                    fontName="Helvetica-Bold",
                    fillColor=colors.white,
                    textAnchor="middle",
                )
            at += size
    return d


def _line(chart: ChartData, width: float) -> Drawing:
    keys = [(p.name, p.colour) for p in chart.plots]
    head = _legend_height(keys, width)
    height = 170.0 + head
    left, bottom, top_y = 38.0, 24.0, height - head - 4
    top = _top(chart, stacked=False)
    d = Drawing(width, height)
    _legend(d, keys, width, height - 9)
    parts = 4 if chart.unit == "percent" else 5
    for i in range(parts + 1):
        y = bottom + (top_y - bottom) * i / parts
        d.add(Line(left, y, width, y, strokeColor=_GRID, strokeWidth=0.5))
        tick = _tick(top * i / parts, top, chart)
        _text(d, left - 4, y - 2.5, tick, fontSize=7, fillColor=_MUTED, textAnchor="end")
    count = len(chart.categories)
    inner = width - left - 24

    def _x(index: int) -> float:
        return left + 12 + inner * index / max(count - 1, 1)

    every = max(1, math.ceil(count * 62 / inner))
    for i in range(0, count, every):
        label = _fit(chart.categories[i], 60)
        _text(d, _x(i), 8, label, fontSize=7, fillColor=_MUTED, textAnchor="middle")
    for plot in chart.plots:
        ink = colors.HexColor(plot.colour)
        run: list[float] = []
        for i, value in enumerate([*plot.values, None]):
            if value is None:
                # A gap ends the stroke: a line across it would claim a reading.
                if len(run) > 2:  # noqa: PLR2004 - two coordinates are one point
                    d.add(PolyLine(run, strokeColor=ink, strokeWidth=1.6))
                run = []
                continue
            y = bottom + (top_y - bottom) * min(value / top, 1.0)
            run += [_x(i), y]
            d.add(Circle(_x(i), y, 2, fillColor=ink, strokeColor=colors.white, strokeWidth=0.5))
    return d


def _donut(chart: ChartData, width: float) -> Drawing:
    values = chart.plots[0].values
    total = sum(v or 0 for v in values)
    rows = len(values)
    height = max(116.0, rows * 14.0 + 12)
    d = Drawing(width, height)
    cx, cy, radius = 58.0, height / 2, 52.0
    angle = 90.0
    for value, colour in zip(values, chart.row_colours, strict=True):
        if not value:
            continue
        sweep = min(360.0 * value / total, 359.99)
        fill = colors.HexColor(colour)
        d.add(Wedge(cx, cy, radius, angle - sweep, angle, fillColor=fill, strokeColor=colors.white))
        angle -= sweep
    d.add(Circle(cx, cy, 30, fillColor=colors.white, strokeColor=None))
    y = cy + rows * 7 - 10
    for name, value, colour in zip(chart.categories, values, chart.row_colours, strict=True):
        d.add(Rect(132, y, 8, 8, fillColor=colors.HexColor(colour), strokeColor=None))
        share = f" · {int(100 * value / total + 0.5)}%" if value and chart.unit != "percent" else ""
        label = "not measured" if value is None else mark_label(value, chart) + share
        _text(d, 146, y + 1, f"{_fit(name, width - 260)}  {label}")
        y -= 14
    return d


def draw_chart(chart: ChartData, width: float) -> Drawing:
    """The chart at `width` points."""
    if chart.shape is ChartShape.LINE:
        return _line(chart, width)
    if chart.shape is ChartShape.DONUT:
        return _donut(chart, width)
    return _bars(chart, width)
