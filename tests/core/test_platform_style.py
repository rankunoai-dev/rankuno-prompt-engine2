"""The one table of platform order and colour (ADR 0036).

`tests/core/test_xlsx_charts.py` holds the table to the app's own files. These
tests hold it to the platforms the tracker actually has, and hold the PDF and
the fact sheet to the table.
"""

from __future__ import annotations

from src.core import platform_style
from src.integrations.schemas import Engine
from src.modules.reporting import facts, pdf_charts


def test_every_platform_has_a_place_and_a_colour() -> None:
    names = {engine.value for engine in Engine}

    assert set(platform_style.ENGINE_ORDER) == names
    assert set(platform_style.ENGINE_COLOR) == names
    assert len(set(platform_style.ENGINE_COLOR.values())) == len(names)


def test_an_unknown_platform_goes_last_and_is_neutral() -> None:
    assert platform_style.engine_rank("SOMETHING_NEW") == len(platform_style.ENGINE_ORDER)
    assert platform_style.engine_color("SOMETHING_NEW") == platform_style.NEUTRAL


def test_the_fact_sheet_and_the_pdf_read_the_same_table() -> None:
    assert tuple(engine.value for engine in facts.ENGINE_ORDER) == platform_style.ENGINE_ORDER
    for engine in Engine:
        drawn = pdf_charts.ENGINE_COLOURS[engine].hexval()
        assert drawn == f"0x{platform_style.ENGINE_COLOR[engine.value].lower()}"
        assert facts.engine_rank(engine) == platform_style.engine_rank(engine.value)
