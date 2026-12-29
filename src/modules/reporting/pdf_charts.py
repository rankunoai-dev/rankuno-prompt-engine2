"""The report's charts, drawn with ReportLab's own shapes (ADR 0024).

Like `pdf.py`, this module computes no metric. Every length, angle and label
is a figure the fact sheet already holds: a rate with the band stored beside
it, a count, a share of a whole. A chart that has nothing to draw returns
`None`, and the caller prints no heading for it, so the page never shows an
empty box.

The marks follow the same rules as the app's charts, so the PDF and the screen
read as one system:

* a platform always wears the same colour and sits in the same order;
* text is in the document's inks, never in a series colour;
* a rate nobody measured is left out, never drawn as zero;
* a donut is used only for parts that are exclusive and add up to the whole;
* red and green mean negative and positive and nothing else.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.pdfbase.pdfmetrics import stringWidth

from src.core.platform_style import ENGINE_COLOR
from src.integrations.schemas import Engine
from src.modules.reporting.facts import engine_rank
from src.modules.reporting.schemas import (
    CompetitorFact,
    EngineFact,
    OverlapFact,
    PairStatesFact,
    SentimentFact,
    TrendWindow,
)

__all__ = [
    "ENGINE_COLOURS",
    "ENGINE_SHORT",
    "MAX_COMBINATIONS",
    "MIN_TREND_WINDOWS",
    "overlap_chart",
    "pair_states_chart",
    "rates_chart",
    "sentiment_chart",
    "sources_chart",
    "trend_chart",
]

ENGINE_COLOURS: Final[dict[Engine, colors.Color]] = {
    Engine(name): colors.HexColor(f"#{value}") for name, value in ENGINE_COLOR.items()
}
"""One fixed colour per platform, from the table the workbooks' charts use
(`src/core/platform_style.py`), so a platform is the same colour on screen,
on paper and in a spreadsheet."""

ENGINE_SHORT: Final[dict[Engine, str]] = {
    Engine.GOOGLE_AI_OVERVIEW: "Google AIO",
    Engine.CHATGPT_SEARCH: "ChatGPT",
    Engine.PERPLEXITY: "Perplexity",
    Engine.GEMINI: "Gemini",
    Engine.GOOGLE_AI_MODE: "AI Mode",
    Engine.COPILOT: "Copilot",
}
"""Names short enough to sit beside a mark (`ENGINE_SHORT` in the UI)."""

#: A line needs three points before it says anything about direction.
MIN_TREND_WINDOWS: Final = 3
#: Combination rows drawn for four or more platforms; the caption names the rest.
MAX_COMBINATIONS: Final = 8

_INK: Final = colors.HexColor("#2b3340")
_MUTED: Final = colors.HexColor("#5b6472")
_GRID: Final = colors.HexColor("#d7dce3")
_TRACK: Final = colors.HexColor("#eef1f5")
_RIVAL: Final = colors.HexColor("#5b6474")
_OTHER: Final = colors.HexColor("#b9c2cf")
_NEGATIVE: Final = colors.HexColor("#b3261e")
_POSITIVE: Final = colors.HexColor("#1f7a4d")
_FALLBACK_MARK: Final = colors.HexColor("#1f3a5f")
_FONT: Final = "Helvetica"
_BOLD: Final = "Helvetica-Bold"
_SIZE: Final = 8.0
_LABEL_W: Final = 92.0


def _pct(value: float) -> str:
    """Whole-number percentage, the only rate format the report prints."""
    return f"{round(value * 100)}%"


def _tint(colour: colors.Color, amount: float) -> colors.Color:
    """`colour` mixed towards white: the paler twin of a solid series."""
    return colors.Color(
        colour.red + (1 - colour.red) * amount,
        colour.green + (1 - colour.green) * amount,
        colour.blue + (1 - colour.blue) * amount,
    )


def _mark(primary: colors.Color) -> colors.Color:
    """The client's colour for a mark on white, or a dark stand-in when it is too pale.

    A pale yellow brand reads on the cover band; as a thin bar on white paper
    it disappears, and the brand's own bar is the one the reader looks for.
    """
    luminance = 0.2126 * primary.red + 0.7152 * primary.green + 0.0722 * primary.blue
    return _FALLBACK_MARK if luminance > 0.6 else primary


def _engine_colour(engine: Engine) -> colors.Color:
    """The platform's fixed colour; a platform newer than this table draws grey."""
    return ENGINE_COLOURS.get(engine, _RIVAL)


def _short(engine: Engine) -> str:
    """The platform's short name; never the raw enum value."""
    return ENGINE_SHORT.get(engine, engine.value.replace("_", " ").title())


def _text(
    drawing: Drawing,
    x: float,
    y: float,
    text: str,
    *,
    size: float = _SIZE,
    bold: bool = False,
    colour: colors.Color = _INK,
    anchor: str = "start",
) -> None:
    """One line of text in a document ink."""
    drawing.add(
        String(
            x,
            y,
            text,
            fontName=_BOLD if bold else _FONT,
            fontSize=size,
            fillColor=colour,
            textAnchor=anchor,
        )
    )


def _fit(text: str, room: float, *, size: float = _SIZE, bold: bool = False) -> str:
    """`text`, cut with an ellipsis when it is wider than `room` points."""
    font = _BOLD if bold else _FONT
    if stringWidth(text, font, size) <= room:
        return text
    cut = text
    while cut and stringWidth(cut + "…", font, size) > room:
        cut = cut[:-1]
    return cut + "…"


_Key = tuple[str, colors.Color, str]
"""A legend entry: its words, its colour, and `box`, `line` or `range`."""


def _legend_height(keys: Sequence[_Key], width: float) -> float:
    """The height `_legend` needs for these entries at this width."""
    rows, x = 1, 0.0
    for label, _colour, _kind in keys:
        step = 13 + stringWidth(label, _FONT, _SIZE) + 12
        if x and x + step - 12 > width:
            rows, x = rows + 1, 0.0
        x += step
    return rows * 12.0


def _legend(drawing: Drawing, keys: Sequence[_Key], *, top: float, width: float) -> None:
    """Swatches with their words, left to right from the top, wrapping as needed."""
    x, y = 0.0, top - 9
    for label, colour, kind in keys:
        step = 13 + stringWidth(label, _FONT, _SIZE) + 12
        if x and x + step - 12 > width:
            x, y = 0.0, y - 12
        if kind == "line":
            drawing.add(Line(x, y + 3, x + 9, y + 3, strokeColor=colour, strokeWidth=1.6))
        elif kind == "range":
            drawing.add(Line(x, y + 3, x + 9, y + 3, strokeColor=colour, strokeWidth=0.8))
            for edge in (x, x + 9):
                drawing.add(Line(edge, y + 0.5, edge, y + 5.5, strokeColor=colour, strokeWidth=0.8))
        else:
            drawing.add(Rect(x, y, 7, 7, fillColor=colour, strokeColor=None, rx=1, ry=1))
        _text(drawing, x + 12, y + 0.5, label, colour=_MUTED)
        x += step


def _row_label(drawing: Drawing, y: float, engine: Engine, label: str) -> None:
    """A platform's swatch and name at the left of its row."""
    drawing.add(
        Rect(0, y - 3, 6, 6, fillColor=_engine_colour(engine), strokeColor=None, rx=1, ry=1)
    )
    _text(drawing, 10, y - 3, _fit(label, _LABEL_W - 14))


def rates_chart(engines: Sequence[EngineFact], width: float) -> Drawing | None:
    """Cited and named rate per platform, each with its stored 95% range.

    Two thin bars a row: the solid one is answers that link the brand, the
    pale one answers that name it. The whisker is the range the fact sheet
    carries beside the rate; a rate stored without one is drawn without one.
    A platform with no answer in the window is left out, not drawn at zero.
    """
    rows = [e for e in engines if e.samples > 0]
    if not rows:
        return None
    keys: list[_Key] = [
        ("Cited with a link", _MUTED, "box"),
        ("Named in the answer", _tint(_MUTED, 0.55), "box"),
        ("95% range", _INK, "range"),
    ]
    legend = _legend_height(keys, width)
    pitch, bar, foot = 24.0, 6.5, 14.0
    height = legend + 6 + len(rows) * pitch + foot
    drawing = Drawing(width, height)
    _legend(drawing, keys, top=height, width=width)
    x0, x1 = _LABEL_W, width - 30
    plot = x1 - x0
    for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
        x = x0 + plot * tick
        drawing.add(Line(x, foot, x, foot + len(rows) * pitch, strokeColor=_GRID, strokeWidth=0.5))
        _text(drawing, x, 2, _pct(tick), size=7, colour=_MUTED, anchor="middle")
    for index, engine in enumerate(rows):
        centre = foot + (len(rows) - index - 0.5) * pitch
        colour = _engine_colour(engine.engine)
        _row_label(drawing, centre, engine.engine, engine.label)
        bars = (
            (engine.cited_rate, engine.cited_rate_low, engine.cited_rate_high, colour, 1.0, True),
            (
                engine.mention_rate,
                engine.mention_rate_low,
                engine.mention_rate_high,
                _tint(colour, 0.55),
                -1.0 - bar,
                False,
            ),
        )
        for rate, low, high, fill, offset, bold in bars:
            y = centre + offset
            drawing.add(Rect(x0, y, plot, bar, fillColor=_TRACK, strokeColor=None))
            if rate > 0:
                drawing.add(Rect(x0, y, plot * rate, bar, fillColor=fill, strokeColor=None))
            if low is not None and high is not None:
                middle = y + bar / 2
                left, right = x0 + plot * low, x0 + plot * high
                drawing.add(Line(left, middle, right, middle, strokeColor=_INK, strokeWidth=0.8))
                for edge in (left, right):
                    drawing.add(
                        Line(edge, y + 0.5, edge, y + bar - 0.5, strokeColor=_INK, strokeWidth=0.8)
                    )
            _text(drawing, width, y + 0.8, _pct(rate), bold=bold, anchor="end")
    return drawing


def sources_chart(
    competitors: Sequence[CompetitorFact], width: float, primary: colors.Color
) -> Drawing | None:
    """The most cited domains as ranked bars, coloured by who owns the site.

    Bars, not a pie: one answer can cite several of these domains, so the
    shares overlap and do not make a whole.
    """
    if not competitors:
        return None
    client = _mark(primary)
    roles: list[_Key] = []
    if any(c.is_client for c in competitors):
        roles.append(("The brand's own site", client, "box"))
    if any(c.is_rival and not c.is_client for c in competitors):
        roles.append(("A named rival", _RIVAL, "box"))
    if any(not c.is_client and not c.is_rival for c in competitors):
        roles.append(("Another source", _OTHER, "box"))
    legend = _legend_height(roles, width) + 6 if len(roles) > 1 else 0.0
    pitch, bar = 15.0, 8.0
    height = legend + len(competitors) * pitch + 2
    drawing = Drawing(width, height)
    if legend:
        _legend(drawing, roles, top=height, width=width)
    label_w = 132.0
    x0, x1 = label_w, width - 34
    top = max(c.share for c in competitors) or 1.0
    for index, row in enumerate(competitors):
        y = height - legend - (index + 1) * pitch + (pitch - bar) / 2
        fill = client if row.is_client else _RIVAL if row.is_rival else _OTHER
        _text(drawing, 0, y + 1.4, _fit(row.domain, label_w - 8), bold=row.is_client)
        drawing.add(
            Rect(
                x0,
                y,
                max(1.0, (x1 - x0) * row.share / top),
                bar,
                fillColor=fill,
                strokeColor=None,
                rx=1.5,
                ry=1.5,
            )
        )
        _text(drawing, width, y + 1.4, _pct(row.share), bold=True, anchor="end")
    return drawing


_VENN: Final[dict[int, tuple[float, float, tuple[tuple[float, float, float, float], ...]]]] = {
    # width, height, then per set: circle x, circle y, name x, name y (y measured down).
    2: (320.0, 180.0, ((122, 100, 100, 18), (198, 100, 220, 18))),
    3: (320.0, 262.0, ((122, 100, 92, 18), (198, 100, 228, 18), (160, 164, 160, 254))),
}
_VENN_REGIONS: Final[dict[int, dict[tuple[int, ...], tuple[float, float]]]] = {
    2: {(0,): (88, 105), (1,): (232, 105), (0, 1): (160, 105)},
    3: {
        (0,): (92, 88),
        (1,): (228, 88),
        (2,): (160, 204),
        (0, 1): (160, 76),
        (0, 2): (116, 146),
        (1, 2): (204, 146),
        (0, 1, 2): (160, 124),
    },
}
_VENN_RADIUS: Final = 70.0


def _venn(overlap: OverlapFact, width: float) -> Drawing:
    """Two or three circles on a fixed layout, a count printed in every region.

    The layout is fixed, not area-proportional, on purpose: a region holding
    one prompt still has room for its number, and nobody reads a count off the
    size of a lens. The caption under the chart says so.
    """
    sets = overlap.engines
    box_w, box_h, circles = _VENN[len(sets)]
    scale = min(1.0, width / box_w, 0.74)
    left = (width - box_w * scale) / 2
    drawing = Drawing(width, box_h * scale)

    def at(x: float, y: float) -> tuple[float, float]:
        return left + x * scale, (box_h - y) * scale

    for engine, (cx, cy, _nx, _ny) in zip(sets, circles, strict=True):
        x, y = at(cx, cy)
        colour = _engine_colour(engine)
        drawing.add(
            Circle(
                x,
                y,
                _VENN_RADIUS * scale,
                fillColor=colour,
                fillOpacity=0.18,
                strokeColor=colour,
                strokeWidth=1.2,
            )
        )
    for engine, (_cx, _cy, nx, ny) in zip(sets, circles, strict=True):
        x, y = at(nx, ny)
        name, count = _short(engine), str(overlap.per_engine.get(engine, 0))
        name_w = stringWidth(name, _FONT, _SIZE)
        start = x - (name_w + 4 + stringWidth(count, _BOLD, _SIZE)) / 2
        _text(drawing, start, y - 3, name)
        _text(drawing, start + name_w + 4, y - 3, count, bold=True)
    counts = {tuple(combo.engines): combo.prompts for combo in overlap.combos}
    for members, (rx, ry) in _VENN_REGIONS[len(sets)].items():
        value = counts.get(tuple(sets[i] for i in members), 0)
        x, y = at(rx, ry)
        _text(
            drawing,
            x,
            y - 3.5,
            str(value),
            size=10,
            bold=True,
            colour=_INK if value else _MUTED,
            anchor="middle",
        )
    return drawing


def _combinations(overlap: OverlapFact, width: float) -> Drawing:
    """Four or more platforms: one row per exact combination, largest first.

    A dot marks each platform in the combination; the bar is how many prompts
    share it. Circles stop being readable past three sets.
    """
    sets = overlap.engines
    rows = overlap.combos[:MAX_COMBINATIONS]
    keys: list[_Key] = [(_short(e), _engine_colour(e), "box") for e in sets]
    legend = _legend_height(keys, width)
    pitch, dot = 14.0, 11.0
    height = legend + 6 + max(len(rows), 1) * pitch
    drawing = Drawing(width, height)
    _legend(drawing, keys, top=height, width=width)
    x0 = len(sets) * dot + 8
    x1 = width - 24
    top = max((row.prompts for row in rows), default=1)
    for index, row in enumerate(rows):
        y = height - legend - 6 - (index + 0.5) * pitch
        for column, engine in enumerate(sets):
            member = engine in row.engines
            drawing.add(
                Circle(
                    column * dot + 4,
                    y,
                    3,
                    fillColor=_engine_colour(engine) if member else colors.white,
                    strokeColor=None if member else _GRID,
                    strokeWidth=0.8,
                )
            )
        drawing.add(
            Rect(
                x0,
                y - 3.5,
                max(1.0, (x1 - x0) * row.prompts / top),
                7,
                fillColor=_RIVAL,
                strokeColor=None,
                rx=1.5,
                ry=1.5,
            )
        )
        _text(drawing, width, y - 2.8, str(row.prompts), bold=True, anchor="end")
    return drawing


def overlap_chart(overlap: OverlapFact | None, width: float) -> Drawing | None:
    """Which platforms cite the brand for the same prompt: circles, or rows past three."""
    if overlap is None or len(overlap.engines) < 2 or overlap.prompts <= 0:
        return None
    if len(overlap.engines) <= 3:
        return _venn(overlap, width)
    return _combinations(overlap, width) if overlap.combos else None


def _ring(
    cx: float, cy: float, outer: float, inner: float, start: float, end: float
) -> list[float]:
    """The outline of a ring segment from `start` to `end` degrees, as polygon points.

    Built point by point rather than with ReportLab's annular `Wedge`, which
    draws its inner arc wrongly for the negative angles a clockwise donut uses.
    """
    steps = max(2, math.ceil(abs(end - start) / 3))
    angles = [math.radians(start + (end - start) * i / steps) for i in range(steps + 1)]
    points: list[float] = []
    for angle in angles:
        points += [cx + outer * math.cos(angle), cy + outer * math.sin(angle)]
    for angle in reversed(angles):
        points += [cx + inner * math.cos(angle), cy + inner * math.sin(angle)]
    return points


def pair_states_chart(
    states: PairStatesFact | None, width: float, primary: colors.Color
) -> Drawing | None:
    """A donut of the four states, which are exclusive and add up to every pair."""
    if states is None or states.total <= 0:
        return None
    client = _mark(primary)
    fills = {
        "cited": client,
        "named": _tint(client, 0.55),
        "rival": _RIVAL,
        "absent": _OTHER,
    }
    outer, inner = 40.0, 26.0
    height = max(2 * outer + 4, len(states.states) * 13.0 + 4)
    drawing = Drawing(width, height)
    cx, cy = outer + 2, height / 2
    drawn = [s for s in states.states if s.pairs > 0]
    angle = 90.0
    for state in drawn:
        fill = fills.get(state.key, _OTHER)
        if len(drawn) == 1:
            drawing.add(
                Circle(
                    cx,
                    cy,
                    (outer + inner) / 2,
                    fillColor=None,
                    strokeColor=fill,
                    strokeWidth=outer - inner,
                )
            )
            break
        sweep = state.share * 360.0
        drawing.add(
            Polygon(
                _ring(cx, cy, outer, inner, angle - sweep, angle),
                fillColor=fill,
                strokeColor=colors.white,
                strokeWidth=1.5,
            )
        )
        angle -= sweep
    _text(drawing, cx, cy - 1, str(states.total), size=13, bold=True, anchor="middle")
    _text(drawing, cx, cy - 10, "pairs", size=7, colour=_MUTED, anchor="middle")
    left = 2 * outer + 16
    top = cy + len(states.states) * 13.0 / 2
    for index, state in enumerate(states.states):
        y = top - (index + 1) * 13.0 + 3
        ink = _INK if state.pairs else _MUTED
        drawing.add(
            Rect(
                left, y, 7, 7, fillColor=fills.get(state.key, _OTHER), strokeColor=None, rx=1, ry=1
            )
        )
        _text(drawing, left + 11, y + 0.5, _fit(state.label, width - left - 11 - 50), colour=ink)
        _text(drawing, width - 24, y + 0.5, _pct(state.share), bold=True, colour=ink, anchor="end")
        _text(drawing, width, y + 0.5, str(state.pairs), colour=_MUTED, anchor="end")
    return drawing


def sentiment_chart(sentiment: Sequence[SentimentFact], width: float) -> Drawing | None:
    """Sentences about the brand per platform, centred on the neutral ones.

    Negative runs left of neutral and positive right, so the eye compares the
    two ends without a shared baseline being in the way. The printed figure is
    the negative share the fact sheet stores; the bar only places the counts.
    """
    rows = [s for s in sentiment if s.positive + s.neutral + s.negative > 0]
    if not rows:
        return None
    keys: list[_Key] = [
        ("Negative", _NEGATIVE, "box"),
        ("Neutral", _OTHER, "box"),
        ("Positive", _POSITIVE, "box"),
    ]
    legend = _legend_height(keys, width)
    pitch, bar = 18.0, 9.0
    height = legend + 6 + len(rows) * pitch
    drawing = Drawing(width, height)
    _legend(drawing, keys, top=height, width=width)
    x0, x1 = _LABEL_W, width - 70
    centre = (x0 + x1) / 2
    reach = max(
        (row.neutral / 2 + max(row.negative, row.positive))
        / (row.positive + row.neutral + row.negative)
        for row in rows
    )
    unit = (x1 - x0) / 2 / reach
    drawing.add(Line(centre, 0, centre, len(rows) * pitch, strokeColor=_GRID, strokeWidth=0.6))
    for index, row in enumerate(rows):
        total = row.positive + row.neutral + row.negative
        middle = (len(rows) - index - 0.5) * pitch
        y = middle - bar / 2
        _row_label(drawing, middle, row.engine, _short(row.engine))
        half = row.neutral / total / 2 * unit
        spans = (
            (centre - half - row.negative / total * unit, centre - half, _NEGATIVE),
            (centre - half, centre + half, _OTHER),
            (centre + half, centre + half + row.positive / total * unit, _POSITIVE),
        )
        for left, right, fill in spans:
            if right - left > 1.2:
                drawing.add(
                    Rect(left + 0.6, y, right - left - 1.2, bar, fillColor=fill, strokeColor=None)
                )
        share = _pct(row.negative_share)
        _text(drawing, x1 + 8, y + 1.6, share, bold=True)
        _text(
            drawing, x1 + 10 + stringWidth(share, _BOLD, _SIZE), y + 1.6, "negative", colour=_MUTED
        )
    return drawing


def _axis_top(peak: float) -> tuple[float, tuple[float, ...]]:
    """The top of a rate axis and its ticks: quarters, or fives under a quarter."""
    if peak <= 0.25:
        return 0.25, (0.0, 0.05, 0.10, 0.15, 0.20, 0.25)
    top = 0.5 if peak <= 0.5 else 0.75 if peak <= 0.75 else 1.0
    return top, tuple(step / 4 for step in range(round(top * 4) + 1))


def trend_chart(trend: Sequence[TrendWindow], width: float) -> Drawing | None:
    """The cited rate per platform across consolidation windows.

    Drawn from three windows up. A platform with no answer in a window leaves
    a gap in its line: joining across it would claim a rate nobody measured.
    """
    if len(trend) < MIN_TREND_WINDOWS:
        return None
    engines = sorted({e for window in trend for e in window.cited_rate}, key=engine_rank)
    if not engines:
        return None
    keys: list[_Key] = [(_short(e), _engine_colour(e), "line") for e in engines]
    legend = _legend_height(keys, width)
    plot_h, foot, left, right = 110.0, 16.0, 30.0, 10.0
    height = legend + 8 + plot_h + foot
    drawing = Drawing(width, height)
    _legend(drawing, keys, top=height, width=width)
    top, ticks = _axis_top(max(rate for window in trend for rate in window.cited_rate.values()))
    plot_w = width - left - right

    def x_at(index: int) -> float:
        return left + plot_w * index / (len(trend) - 1)

    def y_at(rate: float) -> float:
        return foot + plot_h * min(rate, top) / top

    for tick in ticks:
        y = y_at(tick)
        drawing.add(
            Line(
                left, y, width - right, y, strokeColor=_GRID, strokeWidth=0.8 if tick == 0 else 0.5
            )
        )
        _text(drawing, left - 5, y - 2.5, _pct(tick), size=7, colour=_MUTED, anchor="end")
    # Counted back from the newest window, so the one being reported is always dated.
    step = 1 if len(trend) <= 8 else 2
    for index, window in enumerate(trend):
        last = index == len(trend) - 1
        if (len(trend) - 1 - index) % step:
            continue
        anchor = "start" if index == 0 else "end" if last else "middle"
        label = f"{window.consolidated_at.day} {window.consolidated_at.strftime('%b')}"
        _text(drawing, x_at(index), 3, label, size=7, colour=_MUTED, anchor=anchor)
    for engine in engines:
        colour = _engine_colour(engine)
        run: list[float] = []
        for index, window in enumerate(trend):
            rate = window.cited_rate.get(engine)
            if rate is None:
                if len(run) >= 4:
                    drawing.add(PolyLine(run, strokeColor=colour, strokeWidth=1.6))
                run = []
                continue
            run += [x_at(index), y_at(rate)]
        if len(run) >= 4:
            drawing.add(PolyLine(run, strokeColor=colour, strokeWidth=1.6))
        for index, window in enumerate(trend):
            rate = window.cited_rate.get(engine)
            if rate is not None:
                drawing.add(
                    Circle(
                        x_at(index),
                        y_at(rate),
                        2.3,
                        fillColor=colour,
                        strokeColor=colors.white,
                        strokeWidth=0.8,
                    )
                )
    return drawing
