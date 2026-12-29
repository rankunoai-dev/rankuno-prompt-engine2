"""Tests for the workbook chart helper (ADR 0036).

A chart in a client's file is read without the app beside it, so the rules the
on-screen charts follow are pinned here once: one platform order, one colour
per platform, a rate axis that always runs 0-100%, and a doughnut only for a
few parts of one whole.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, DoughnutChart, Reference

from src.core.xlsx_charts import (
    DOUGHNUT_PARTS,
    ENGINE_COLOR,
    ENGINE_ORDER,
    NEUTRAL,
    bar_chart,
    doughnut_chart,
    engine_color,
    engine_rank,
    whole_percent,
)
from src.integrations.schemas import Engine

UI = Path(__file__).resolve().parents[2] / "ui" / "src"


def _book() -> tuple[Workbook, Reference, Reference, Reference]:
    """A sheet with one small table: names in A, two measures in B and C."""
    book = Workbook()
    sheet = book.active
    for row in (
        ["Platform", "Cited", "Mentioned"],
        ["Google AI Overview", 0.5, 1.0],
        ["ChatGPT Search", 0.25, 0.75],
        ["Gemini", None, 0.1],
    ):
        sheet.append(row)
    names = Reference(sheet, min_col=1, min_row=2, max_row=4)
    cited = Reference(sheet, min_col=2, min_row=1, max_row=4)
    named = Reference(sheet, min_col=3, min_row=1, max_row=4)
    return book, names, cited, named


def _reopened(book: Workbook) -> list[BarChart | DoughnutChart]:
    """The charts as a reader's Excel would load them: saved, then read back."""
    buffer = io.BytesIO()
    book.save(buffer)
    buffer.seek(0)
    return list(load_workbook(buffer).active._charts)  # noqa: SLF001 - openpyxl keeps charts here


class TestPlatforms:
    def test_every_engine_has_a_place_and_a_colour(self) -> None:
        # A platform added to the tracker without a colour here would be drawn
        # in the neutral grey, which a reader takes for "everyone else".
        assert set(ENGINE_ORDER) == {e.value for e in Engine}
        assert set(ENGINE_COLOR) == set(ENGINE_ORDER)
        assert len(set(ENGINE_COLOR.values())) == len(ENGINE_COLOR)

    def test_the_order_is_the_one_the_charts_on_screen_use(self) -> None:
        source = UI / "components" / "viz" / "palette.ts"
        if not source.exists():
            pytest.skip("the UI source is not in this checkout")
        block = re.search(r"ENGINE_ORDER[^=]*=\s*\[(.*?)\]", source.read_text("utf-8"), re.S)
        assert block is not None
        assert tuple(re.findall(r'"([A-Z_]+)"', block.group(1))) == ENGINE_ORDER

    def test_the_colours_are_the_ones_the_charts_on_screen_use(self) -> None:
        source = UI / "app" / "theme.ts"
        if not source.exists():
            pytest.skip("the UI source is not in this checkout")
        block = re.search(r"ENGINE_COLOR[^=]*=\s*\{(.*?)\}", source.read_text("utf-8"), re.S)
        assert block is not None
        on_screen = {
            name: colour.upper()
            for name, colour in re.findall(r'([A-Z_]+):\s*"#([0-9a-fA-F]{6})"', block.group(1))
        }
        assert on_screen == ENGINE_COLOR

    def test_an_unknown_platform_goes_last_in_neutral(self) -> None:
        assert engine_rank("SOME_NEW_ENGINE") == len(ENGINE_ORDER)
        assert engine_color("SOME_NEW_ENGINE") == NEUTRAL
        assert sorted(["GEMINI", "PERPLEXITY", "GOOGLE_AI_OVERVIEW"], key=engine_rank) == [
            "GOOGLE_AI_OVERVIEW",
            "PERPLEXITY",
            "GEMINI",
        ]


class TestWholePercent:
    def test_it_rounds_by_the_rule_the_sheets_print_with(self) -> None:
        for hits, total in ((1, 3), (2, 3), (1, 8), (5, 8), (7, 40), (0, 9), (9, 9)):
            assert whole_percent(hits, total) == round(100 * hits / total) / 100

    def test_nothing_asked_is_a_blank_not_a_zero(self) -> None:
        assert whole_percent(0, 0) is None
        assert whole_percent(0, 5) == 0


class TestBarChart:
    def test_a_rate_axis_is_fixed_at_zero_to_a_hundred_percent(self) -> None:
        book, names, cited, named = _book()
        book.active.add_chart(
            bar_chart(
                title="Prompts where the brand is cited, by platform",
                categories=names,
                series=[(cited, "1F4E79"), (named, "8FB4DE")],
                percent=True,
                labels=True,
            ),
            "E2",
        )
        (chart,) = _reopened(book)
        assert isinstance(chart, BarChart)
        assert (chart.y_axis.scaling.min, chart.y_axis.scaling.max) == (0, 1)
        assert chart.y_axis.numFmt.formatCode == "0%"
        assert chart.grouping == "clustered"

    def test_both_axes_are_drawn_and_nothing_sits_on_the_plot(self) -> None:
        # openpyxl writes an axis as deleted and leaves the overlay flags
        # unset, which Excel reads as "no axes, title over the bars".
        book, names, cited, named = _book()
        book.active.add_chart(
            bar_chart(
                title="Cited", categories=names, series=[(cited, "1F4E79"), (named, "8FB4DE")]
            ),
            "E2",
        )
        (chart,) = _reopened(book)
        assert chart.x_axis.delete is False
        assert chart.y_axis.delete is False
        assert chart.title.overlay is False
        assert chart.legend.overlay is False

    def test_each_series_takes_its_name_and_its_colour(self) -> None:
        book, names, cited, named = _book()
        book.active.add_chart(
            bar_chart(
                title="Cited", categories=names, series=[(cited, "1F4E79"), (named, "8FB4DE")]
            ),
            "E2",
        )
        (chart,) = _reopened(book)
        assert [s.tx.strRef.f for s in chart.series] == ["'Sheet'!B1", "'Sheet'!C1"]
        assert [s.spPr.solidFill.srgbClr for s in chart.series] == ["1F4E79", "8FB4DE"]

    def test_one_series_needs_no_legend(self) -> None:
        book, names, cited, _ = _book()
        chart = bar_chart(title="Cited", categories=names, series=[(cited, "1F4E79")])
        assert chart.legend is None

    def test_a_ranked_list_reads_from_the_top_and_names_its_groups(self) -> None:
        book, names, cited, named = _book()
        chart = bar_chart(
            title="Most cited domains",
            categories=names,
            series=[(cited, "1F4E79"), (named, "B8BFCA")],
            horizontal=True,
            one_bar_per_category=True,
            labels=True,
            largest=88,
        )
        assert chart.barDir == "bar"
        assert chart.x_axis.scaling.orientation == "maxMin"
        assert chart.overlap == 100
        assert chart.legend is not None
        # 88 answers on five ticks is a step of 20, never 17.6.
        assert chart.y_axis.majorUnit == 20

    def test_a_stack_ends_at_its_whole_and_labels_its_own_parts(self) -> None:
        # A label at the free end of a bar is not a position a stack has, and
        # Excel repairs a file that asks for one.
        book, names, cited, named = _book()
        book.active.add_chart(
            bar_chart(
                title="Outlets by state",
                categories=names,
                series=[(cited, "3F9B4F"), (named, "C0504D")],
                horizontal=True,
                stacked=True,
                labels=True,
                largest=1014,
            ),
            "E2",
        )
        (chart,) = _reopened(book)
        assert chart.grouping == "stacked"
        assert chart.overlap == 100  # noqa: PLR2004 - the parts share one bar
        assert {s.dLbls.dLblPos for s in chart.series} == {"ctr"}
        assert (chart.y_axis.scaling.min, chart.y_axis.scaling.max) == (0, 1014)

    def test_a_hidden_zero_label_is_not_overridden_by_the_cells_format(self) -> None:
        # Excel ignores a label's own format unless it also says the format is
        # not the source cells'; an empty part then prints a 0.
        book, names, cited, _ = _book()
        book.active.add_chart(
            bar_chart(title="Cited", categories=names, series=[(cited, "1F4E79")], labels=True),
            "E2",
        )
        buffer = io.BytesIO()
        book.save(buffer)
        with zipfile.ZipFile(buffer) as archive:
            part = archive.read("xl/charts/chart1.xml").decode("utf-8")
        assert re.search(r'<numFmt formatCode="0;-0;" sourceLinked="0"\s*/>', part)

    def test_a_count_axis_never_steps_by_a_fraction(self) -> None:
        book, names, cited, _ = _book()
        for largest, step in ((1, 1), (4, 1), (7, 2), (22, 5), (300, 100)):
            chart = bar_chart(
                title="Answers", categories=names, series=[(cited, "1F4E79")], largest=largest
            )
            assert chart.y_axis.majorUnit == step


class TestDoughnutChart:
    def test_parts_keep_their_colours_and_their_counts(self) -> None:
        book, names, cited, _ = _book()
        colours = ["5B6474", "8FB4DE", "1F4E79"]
        book.active.add_chart(
            doughnut_chart(title="Pairs", categories=names, values=cited, colors=colours), "E2"
        )
        (chart,) = _reopened(book)
        assert isinstance(chart, DoughnutChart)
        (drawn,) = chart.series
        assert [point.spPr.solidFill.srgbClr for point in drawn.dPt] == colours
        assert drawn.dLbls.showVal is True
        assert drawn.dLbls.showPercent is False, "Excel would round the share its own way"

    def test_more_parts_than_the_eye_can_compare_is_refused(self) -> None:
        book, names, cited, _ = _book()
        with pytest.raises(ValueError, match="at most"):
            doughnut_chart(
                title="Too many",
                categories=names,
                values=cited,
                colors=["000000"] * (DOUGHNUT_PARTS + 1),
            )
