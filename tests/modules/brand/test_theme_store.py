"""Where themes and filed phrases are kept (ADR 0041): a ruling outlives every later pass."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.modules.brand.schemas import BrandTheme, ThemePhrase
from src.modules.brand.theme_store import ThemeStore

NOW = datetime(2026, 12, 29, 9, tzinfo=UTC)
LATER = datetime(2026, 12, 30, 9, tzinfo=UTC)
P = "p1"


def theme(key: str, label: str, *, project: str = P, cost: float = 0.0) -> BrandTheme:
    return BrandTheme(
        project_id=project,
        theme_key=key,
        label=label,
        proposed_label=label,
        model="m",
        rubric_version="r1",
        cost_usd=cost,
        created_at=NOW,
    )


def phrase(text: str, key: str = "", *, project: str = P, cost: float = 0.001) -> ThemePhrase:
    return ThemePhrase(
        project_id=project,
        phrase=text,
        theme_key=key,
        model="m",
        rubric_version="r1",
        cost_usd=cost,
        sorted_at=NOW,
    )


@pytest.fixture
def store(tmp_path: Path) -> ThemeStore:
    return ThemeStore(tmp_path / "tracker.sqlite")


def test_themes_and_phrases_are_kept_per_project(store: ThemeStore) -> None:
    assert store.add_themes([theme("pricing", "Pricing"), theme("service", "Service")]) == 2  # noqa: PLR2004
    store.add_themes([theme("pricing", "Cost", project="other")])
    store.file([phrase("fair pricing", "pricing"), phrase("manhattan")])
    store.file([phrase("cheap", "pricing", project="other")])

    assert [(t.theme_key, t.label, t.status) for t in store.themes(P)] == [
        ("pricing", "Pricing", "pending"),
        ("service", "Service", "pending"),
    ]
    assert {r.phrase: r.theme_key for r in store.phrases(P)} == {
        "fair pricing": "pricing",
        "manhattan": "",
    }
    assert [t.label for t in store.themes("other")] == ["Cost"]
    assert store.themes("nobody") == []
    assert store.theme(P, "nope") is None


def test_a_later_pass_never_replaces_a_ruled_theme(store: ThemeStore) -> None:
    store.add_themes([theme("pricing", "Pricing")])
    ruled = store.rule(P, "pricing", status="approved", label="Price and value", decided_by="ana")
    assert ruled is not None
    assert (ruled.status, ruled.label, ruled.proposed_label) == (
        "approved",
        "Price and value",
        "Pricing",
    )
    assert store.add_themes([theme("pricing", "Pricing"), theme("service", "Service")]) == 1
    kept = store.theme(P, "pricing")
    assert kept is not None
    assert (kept.status, kept.label, kept.decided_by) == ("approved", "Price and value", "ana")


def test_a_ruling_is_stamped_and_can_be_undone(store: ThemeStore) -> None:
    store.add_themes([theme("pricing", "Pricing")])
    first = store.rule(P, "pricing", status="dismissed", decided_by="ana", now=NOW)
    assert first is not None
    assert (first.status, first.decided_at, first.label) == ("dismissed", NOW, "Pricing")
    again = store.rule(P, "pricing", status="pending", decided_by="ben", now=LATER)
    assert again is not None
    assert (again.status, again.decided_by, again.decided_at) == ("pending", "ben", LATER)
    assert store.rule(P, "nope", status="approved") is None


def test_filing_a_phrase_again_moves_it_and_adds_what_it_cost(store: ThemeStore) -> None:
    store.add_themes([theme("pricing", "Pricing", cost=0.004)])
    store.file([phrase("fair pricing", "", cost=0.001)])
    store.file([phrase("fair pricing", "pricing", cost=0.002)])
    rows = store.phrases(P)
    assert [(r.phrase, r.theme_key) for r in rows] == [("fair pricing", "pricing")]
    assert rows[0].cost_usd == pytest.approx(0.003)
    assert store.spent_usd(P) == pytest.approx(0.007)
    assert store.spent_usd("nobody") == 0


def test_merging_moves_the_phrases_and_removes_the_theme(store: ThemeStore) -> None:
    store.add_themes([theme("pricing", "Pricing", cost=0.002), theme("cost", "Cost", cost=0.003)])
    store.rule(P, "pricing", status="approved")
    store.file([phrase("cheap", "cost"), phrase("fair pricing", "pricing"), phrase("manhattan")])
    kept = store.merge(P, "cost", "pricing", decided_by="ana", now=LATER)
    assert kept is not None
    assert (kept.theme_key, kept.status, kept.decided_by) == ("pricing", "approved", "ana")
    assert kept.cost_usd == pytest.approx(0.005)
    assert [t.theme_key for t in store.themes(P)] == ["pricing"]
    assert {r.phrase: r.theme_key for r in store.phrases(P)} == {
        "cheap": "pricing",
        "fair pricing": "pricing",
        "manhattan": "",
    }


def test_a_merge_that_cannot_be_done_changes_nothing(store: ThemeStore) -> None:
    store.add_themes([theme("pricing", "Pricing")])
    store.file([phrase("fair pricing", "pricing")])
    assert store.merge(P, "pricing", "pricing") is None
    assert store.merge(P, "pricing", "nope") is None
    assert store.merge(P, "nope", "pricing") is None
    assert [t.theme_key for t in store.themes(P)] == ["pricing"]
    assert store.phrases(P)[0].theme_key == "pricing"


def test_an_unknown_stored_status_reads_as_not_reviewed(store: ThemeStore, tmp_path: Path) -> None:
    import sqlite3  # noqa: PLC0415 - one test writes a row the store never would

    store.add_themes([theme("pricing", "Pricing")])
    with sqlite3.connect(tmp_path / "tracker.sqlite") as conn:
        conn.execute("UPDATE brand_themes SET status = 'published'")
    assert store.themes(P)[0].status == "pending"
