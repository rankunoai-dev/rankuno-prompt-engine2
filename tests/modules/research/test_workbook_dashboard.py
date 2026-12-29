"""The Dashboard sheet of the competitor-research workbook (ADR 0036).

It draws what the Summary, Brands and Topics sheets already say. So the tests
read those sheets out of the same workbook and hold the Dashboard to them: a
chart that disagrees with the sheet behind it is the failure worth catching.
"""

from __future__ import annotations

import io
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, DoughnutChart
from openpyxl.utils.cell import range_boundaries
from openpyxl.worksheet.worksheet import Worksheet

from src.modules.prompt_tracking.schemas import ClientProfile
from src.modules.research.brands import read_reply
from src.modules.research.matrix import Bucket, PromptInfo
from src.modules.research.schemas import BrandDecision, BrandSighting, DecisionStatus
from src.modules.research.service import ResearchView, build_view
from src.modules.research.workbook import build_research_workbook
from tests.modules.research.conftest import (
    MODEL,
    NOW,
    PROMPT_A,
    PROMPT_B,
    brands,
    make_sample,
)

SHEETS = [
    "Summary",
    "Brands",
    "Topics",
    "Prompts",
    "Prompts by platform",
    "New prompts",
    "Sources",
    "Method",
]

#: (prompt, answer text, the brands the reader returned for it).
ANSWERS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        PROMPT_A,
        "Flynn's and World Trade Copiers lease copiers. Kyocera makes them. "
        "=HYPERLINK(1) Corp is also named.",
        ("Flynn's", "World Trade Copiers", "Kyocera", "=HYPERLINK(1) Corp"),
    ),
    (
        PROMPT_A,
        "World Trade Copiers is the largest. Complete Document Solutions is second.",
        ("World Trade Copiers", "Complete Document Solutions"),
    ),
    (
        PROMPT_B,
        "World Trade Copiers repairs them, and so does Acme Repair. WT Copiers is its short name.",
        ("World Trade Copiers", "Acme Repair", "WT Copiers"),
    ),
    (PROMPT_B, "Nobody in particular.", ()),
)

PROMPTS = {
    PROMPT_A: PromptInfo("copier leasing nyc", "Leasing", "copier leasing nyc", 1000),
    PROMPT_B: PromptInfo("copier repair nyc", "Repair", "copier repair nyc", 500),
}


def _decision(key: str, name: str, status: DecisionStatus, **more: Any) -> BrandDecision:
    return BrandDecision(
        project_id="p1", brand_key=key, status=status, name=name, terms=[name], **more
    )


DECISIONS = [
    _decision("world trade copiers", "World Trade Copiers", DecisionStatus.RIVAL),
    _decision("kyocera", "Kyocera", DecisionStatus.IGNORED),
    _decision("wt copiers", "WT Copiers", DecisionStatus.ALIAS, merged_into="world trade copiers"),
]


def _view(client: ClientProfile, *, read: bool = True, answers: bool = True) -> ResearchView:
    samples = []
    sightings: list[BrandSighting] = []
    for minute, (prompt_id, text, named) in enumerate(ANSWERS if answers else ()):
        sample = make_sample(text, prompt_id=prompt_id, minute=minute)
        samples.append(sample)
        if read:
            found, _ = read_reply(
                brands(*[(name, "company") for name in named]),
                text,
                sample,
                client,
                model=MODEL,
                now=NOW,
            )
            sightings.extend(found)
    return build_view(
        "Flynn's NYC",
        client,
        samples,
        PROMPTS if answers else {},
        sightings,
        DECISIONS if read else [],
        answers_read=len(samples) if read else 0,
        now=NOW,
    )


def _book(view: ResearchView) -> Workbook:
    return load_workbook(io.BytesIO(build_research_workbook(view)))


def _rows(sheet: Worksheet) -> list[list[Any]]:
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


def _table(sheet: Worksheet, title: str) -> tuple[int, list[Any], list[list[Any]]]:
    """A Dashboard table by its title: the header's row number, the header, the rows."""
    rows = _rows(sheet)
    at = next(
        i for i, row in enumerate(rows) if isinstance(row[0], str) and row[0].startswith(title)
    )
    header = [name for name in rows[at + 1] if name is not None]
    body: list[list[Any]] = []
    for row in rows[at + 2 :]:
        if row[0] in (None, ""):
            break
        body.append(row[: len(header)])
    return at + 2, header, body


def _has(sheet: Worksheet, title: str) -> bool:
    return any(isinstance(row[0], str) and row[0].startswith(title) for row in _rows(sheet))


def _charts(book: Workbook) -> list[Any]:
    return list(book["Dashboard"]._charts)  # noqa: SLF001 - openpyxl keeps charts here


def _title(chart: Any) -> str:
    return "".join(run.t for p in chart.title.tx.rich.p for run in (p.r or []))


def _cells(book: Workbook, formula: str) -> list[Any]:
    name, _, span = formula.rpartition("!")
    sheet = book[name.strip("'")]
    min_col, min_row, max_col, max_row = range_boundaries(span.replace("$", ""))
    return [
        sheet.cell(row=row, column=column).value
        for row in range(min_row, max_row + 1)
        for column in range(min_col, max_col + 1)
    ]


def _categories(book: Workbook, series: Any) -> list[Any]:
    return _cells(book, (series.cat.numRef or series.cat.strRef).f)


def test_it_is_the_first_sheet_and_the_others_are_as_they_were(
    client: ClientProfile, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = _view(client)
    book = _book(view)
    monkeypatch.setattr("src.modules.research.workbook._dashboard", lambda *_: None)
    before = _book(view)

    assert before.sheetnames == SHEETS
    assert book.sheetnames == ["Dashboard", *SHEETS]
    for name in SHEETS:
        was, now = before[name], book[name]
        assert _rows(now) == _rows(was), f"{name}: a cell changed"
        assert now.freeze_panes == was.freeze_panes
        assert now.auto_filter.ref == was.auto_filter.ref
        assert {k: d.width for k, d in now.column_dimensions.items()} == {
            k: d.width for k, d in was.column_dimensions.items()
        }
        assert not now.conditional_formatting, f"{name}: shading belongs on the Dashboard"
        assert not now._charts, f"{name}: charts belong on the Dashboard"  # noqa: SLF001


def test_the_two_charts_are_drawn_and_say_what_they_count(client: ClientProfile) -> None:
    charts = _charts(_book(_view(client)))
    assert [type(c) for c in charts] == [DoughnutChart, BarChart]
    assert [_title(c) for c in charts] == [
        "Where Flynn's stands, prompt by prompt (2 prompts)",
        "Brands found in the most answers: answers naming each, of 4 read",
    ]


def test_every_series_reads_cells_that_hold_its_figures(client: ClientProfile) -> None:
    book = _book(_view(client))
    for chart in _charts(book):
        for series in chart.series:
            assert series.val.numRef.f.startswith("'Dashboard'!")
            values = _cells(book, series.val.numRef.f)
            names = _categories(book, series)
            assert len(values) == len(names) > 0
            assert all(isinstance(name, str) and name for name in names)
            assert all(v is None or isinstance(v, int) for v in values)
            (name,) = _cells(book, series.tx.strRef.f)
            assert isinstance(name, str) and name
        drawn = [v for s in chart.series for v in _cells(book, s.val.numRef.f)]
        assert any(drawn), f"{_title(chart)}: nothing to draw"


def test_the_doughnut_is_the_summary_sheets_prompts_by_bucket(client: ClientProfile) -> None:
    book = _book(_view(client))
    summary = {r[0]: r[1] for r in book["Summary"].iter_rows(values_only=True) if r[0]}
    _, header, parts = _table(book["Dashboard"], "Prompts by bucket")
    assert header == ["Bucket", "Prompts"]
    assert [name.split(":")[0] for name, _ in parts] == [bucket.value for bucket in Bucket]
    assert [count for _, count in parts] == [summary[f"  {bucket.value}"] for bucket in Bucket]
    # One prompt, one bucket: the parts of a doughnut have to be one whole.
    assert sum(count for _, count in parts) == len(PROMPTS)

    (ring,) = _charts(book)[0].series
    assert _cells(book, ring.val.numRef.f) == [count for _, count in parts]
    assert _categories(book, ring) == [name for name, _ in parts]
    assert len(ring.dPt) == len(Bucket)
    assert len({point.spPr.solidFill.srgbClr for point in ring.dPt}) == len(Bucket)


def test_the_ranked_bars_are_the_brands_sheets_answers(client: ClientProfile) -> None:
    book = _book(_view(client))
    listed = {
        row[0]: {"answers": row[4], "status": row[1]}
        for row in book["Brands"].iter_rows(min_row=2, values_only=True)
    }
    assert {listed["Kyocera"]["status"], listed["WT Copiers"]["status"]} == {"ignored", "alias"}

    _, header, rows = _table(book["Dashboard"], "Brands found in the most answers")
    assert header == [
        "Brand",
        "Answers (found by reader)",
        "Status",
        "Client",
        "Rival",
        "Not ruled on",
    ]
    names = [row[0] for row in rows]
    # Ruled out, or folded into another brand: on the Brands sheet, not drawn.
    assert "Kyocera" not in names
    assert "WT Copiers" not in names
    assert names[0] == "World Trade Copiers", "found in the most answers"
    assert [row[1] for row in rows] == sorted((row[1] for row in rows), reverse=True)
    for name, answers, status, *_ in rows:
        assert {"answers": answers, "status": status} == listed[name]

    by_name = {row[0]: dict(zip(header, row, strict=True)) for row in rows}
    assert by_name["Flynn's"]["Client"] == by_name["Flynn's"]["Answers (found by reader)"]
    assert by_name["World Trade Copiers"]["Rival"] == 3  # noqa: PLR2004 - three answers name it
    assert by_name["Complete Document Solutions"]["Rival"] == 1
    assert by_name["Acme Repair"]["Not ruled on"] == 1
    for row in by_name.values():
        placed = [row["Client"], row["Rival"], row["Not ruled on"]]
        assert sum(v is not None for v in placed) == 1, "one brand, one group, one bar"

    chart = _charts(book)[1]
    assert [_cells(book, s.tx.strRef.f)[0] for s in chart.series] == header[3:]
    assert _categories(book, chart.series[0]) == names


def test_the_grid_repeats_the_topics_sheet(client: ClientProfile) -> None:
    book = _book(_view(client))
    topics = _rows(book["Topics"])
    printed = [dict(zip(topics[0], row, strict=True)) for row in topics[1:]]
    _, header, grid = _table(book["Dashboard"], "Answers naming each brand, by topic")
    assert header[:3] == ["Topic", "Answers", "Flynn's"]
    assert header[3:] == ["World Trade Copiers", "Complete Document Solutions"]
    assert [row[0] for row in grid] == [row["Topic"] for row in printed]
    for row, sheet_row in zip(grid, printed, strict=True):
        shown = dict(zip(header, row, strict=True))
        assert shown["Answers"] == sheet_row["Answers"]
        assert shown["Flynn's"] == sheet_row["Flynn's: answers naming"]
        for rival in header[3:]:
            assert shown[rival] == sheet_row[rival]
    assert any(v for row in grid for v in row[2:]), "a grid of zeros would prove nothing"


def test_the_grid_is_shaded_in_one_hue_a_row_at_a_time(client: ClientProfile) -> None:
    # One scale over raw counts would paint a large topic dark and a small one
    # pale whatever their rates. Each row runs from no answer to all of its own.
    sheet = _book(_view(client))["Dashboard"]
    head, header, grid = _table(sheet, "Answers naming each brand, by topic")
    shaded = {str(block.sqref): block.rules for block in sheet.conditional_formatting}
    assert len(shaded) == len(grid)
    for offset, row in enumerate(grid, start=head + 1):
        (rule,) = shaded[f"C{offset}:{chr(ord('A') + len(header) - 1)}{offset}"]
        scale = rule.colorScale
        assert rule.type == "colorScale"
        assert [(c.type, c.val) for c in scale.cfvo] == [("num", 0), ("num", row[1])]
        low, high = (colour.rgb for colour in scale.color)
        assert low.endswith("FFFFFF")
        assert not high.endswith("FFFFFF")


def test_a_brand_named_like_a_formula_is_shown_not_run(client: ClientProfile) -> None:
    sheet = _book(_view(client))["Dashboard"]
    assert not [c.coordinate for row in sheet.iter_rows() for c in row if c.data_type == "f"]
    _, _, rows = _table(sheet, "Brands found in the most answers")
    assert "'=HYPERLINK(1) Corp" in [row[0] for row in rows]


def test_with_nothing_read_there_is_no_brand_chart(client: ClientProfile) -> None:
    book = _book(_view(client, read=False))
    sheet = book["Dashboard"]
    assert [type(c) for c in _charts(book)] == [DoughnutChart]
    assert not _has(sheet, "Brands found in the most answers")
    assert "No brand has been found by the reader yet" in str(sheet["A3"].value)


def test_a_project_with_no_answers_still_builds(client: ClientProfile) -> None:
    book = _book(_view(client, answers=False))
    sheet = book["Dashboard"]
    assert book.sheetnames == ["Dashboard", *SHEETS]
    assert not _charts(book)
    assert not sheet.conditional_formatting
    assert "no chart is drawn" in str(sheet["A3"].value)
