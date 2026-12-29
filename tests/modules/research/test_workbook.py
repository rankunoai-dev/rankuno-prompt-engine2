"""The competitor-research workbook opens, says what it is, and runs nothing (ADR 0033)."""

from __future__ import annotations

import io

from openpyxl import load_workbook

from src.modules.research.brands import read_reply
from src.modules.research.matrix import PromptInfo
from src.modules.research.schemas import BrandDecision, DecisionStatus
from src.modules.research.service import build_view
from src.modules.research.workbook import _safe, build_research_workbook
from tests.modules.research.conftest import MODEL, NOW, PROMPT_A, brands, make_sample


def test_workbook_carries_every_table_and_its_method(client) -> None:
    text = "World Trade Copiers and Flynn's lease. =HYPERLINK(1) Corp is also named."
    sample = make_sample(text, domains=("yelp.com",), urls=("https://www.yelp.com/a",))
    sightings, _ = read_reply(
        brands(("World Trade Copiers", "company"), ("=HYPERLINK(1) Corp", "company")),
        text,
        sample,
        client,
        model=MODEL,
        now=NOW,
    )
    rival = BrandDecision(
        project_id="p1",
        brand_key="world trade copiers",
        status=DecisionStatus.RIVAL,
        name="World Trade Copiers",
        terms=["World Trade Copiers"],
    )
    view = build_view(
        "Flynn's NYC",
        client,
        [sample, make_sample("Nobody.", minute=1)],
        {PROMPT_A: PromptInfo("copier leasing nyc", "Leasing", "copier leasing nyc", 1000)},
        sightings,
        [rival],
        answers_read=1,
        now=NOW,
    )
    book = load_workbook(io.BytesIO(build_research_workbook(view)))

    assert book.sheetnames == [
        "Dashboard",
        "Summary",
        "Brands",
        "Topics",
        "Prompts",
        "Prompts by platform",
        "New prompts",
        "Sources",
        "Method",
    ]
    summary = {r[0]: r[1] for r in book["Summary"].iter_rows(values_only=True) if r[0]}
    assert summary["Stored answers compared"] == 2  # noqa: PLR2004
    assert summary["Answers read for unlisted brands"] == "1 of 2"
    assert summary["Brands found, awaiting a ruling"] == 1
    # The answer names the client and one rival; the reader returned the rival only.
    assert summary["Mentions the reader found, of those exact matching finds"] == "1 of 2 (50%)"
    assert summary["Rivals accepted by an analyst"] == "World Trade Copiers"
    assert summary["  shared"] == 1

    header = [c.value for c in book["Topics"][1]]
    row = dict(zip(header, [c.value for c in book["Topics"][2]], strict=True))
    assert row["Topic"] == "Leasing"
    assert row["Bucket"] == "shared"
    assert row["Evidence"] == "provisional"
    assert row["Flynn's: rate"] == "50%"
    assert row["World Trade Copiers"] == 1
    assert row["Complete Document Solutions"] == 0  # configured, never named, still a column
    assert row["AI-adjusted search volume"] == 115  # noqa: PLR2004
    assert (
        book["Topics"]
        .cell(row=2, column=header.index("Bucket") + 1)
        .fill.fgColor.rgb.endswith("FFF8D6")
    )

    brand_header = [c.value for c in book["Brands"][1]]
    wtc = next(
        dict(zip(brand_header, r, strict=True))
        for r in book["Brands"].iter_rows(min_row=2, values_only=True)
        if r[0] == "World Trade Copiers"
    )
    assert wtc["Answers (found by reader)"] == 1
    assert wtc["Answers (exact match, ruled brands)"] == 1
    names = [r[0] for r in book["Brands"].iter_rows(min_row=2, values_only=True)]
    assert "'=HYPERLINK(1) Corp" in names  # shown, never run
    assert [r[0] for r in book["Sources"].iter_rows(min_row=2, values_only=True)] == ["yelp.com"]
    method = " ".join(str(r[1]) for r in book["Method"].iter_rows(values_only=True))
    assert "never supplies a count" in method
    assert "'found by reader' columns are a floor" in method
    assert "not a count of prompts" in method
    assert "Ahrefs" in method


def test_safe_neutralises_formula_leads_and_clips() -> None:
    assert _safe("=1+1") == "'=1+1"
    assert _safe("+44 20") == "'+44 20"
    assert _safe("-x") == "'-x"
    assert _safe("@cmd") == "'@cmd"
    assert _safe("Xerox") == "Xerox"
    assert _safe(7) == 7  # noqa: PLR2004
    assert len(_safe("x" * 40_000)) == 32_000  # noqa: PLR2004
