"""The two paid verbs at the command line (ADR 0037): dry unless approved, honest exit codes."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from src.core.config import Settings
from src.modules.enrichment.page_reader import PageToRead, pending_pages
from src.modules.enrichment.store import EnrichmentStore
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from tests.modules.enrichment.test_page_reader import FakeJudge as PageJudge
from tests.modules.enrichment.test_page_reader import kinds, page
from tests.modules.prompt_tracking.test_sentiment import (
    CLIENT,
    MENTIONS,
    _label_all,
    _sample,
)
from tests.modules.prompt_tracking.test_sentiment import FakeJudge as SentimentJudge

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
DONE, NO_KEY, HELD = 0, 1, 2
PAGES = [page("example.com/ten-best", "Ten best tools"), page("example.com/pricing", "Pricing")]
KEYS = [p.key for p in PAGES]


def _script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"script_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# -- scripts/enrich.py pages -----------------------------------------------------------


class _LoadedProject:
    """What `pages` reads off a loaded project, over a real store."""

    def __init__(self, settings: Settings, store: EnrichmentStore) -> None:
        self.settings = settings
        self.project = SimpleNamespace(name="Acme")
        self.vendor = store

    def wanted_pages(
        self, period: str | None
    ) -> tuple[list[PageToRead], Any, list[PageToRead], int]:
        stored = self.vendor.readings(KEYS)
        todo, done = pending_pages(PAGES, stored.values())
        return PAGES, stored, todo, done

    def judge_model(self) -> str:
        return "mystery-model"


@pytest.fixture
def store(tmp_path: Path) -> EnrichmentStore:
    return EnrichmentStore(tmp_path / "tracker.sqlite")


@pytest.fixture
def enrich(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, store: EnrichmentStore
) -> ModuleType:
    module = _script("enrich")
    monkeypatch.setattr(module, "_Loaded", lambda project_id: _LoadedProject(settings, store))
    return module


def _pages_args(**given: Any) -> argparse.Namespace:
    return argparse.Namespace(
        **{"project": "p1", "period": None, "budget": None, "show": 0, "approve_spend": False}
        | given
    )


def test_pages_without_approval_builds_no_judge_and_files_nothing(
    enrich: ModuleType, store: EnrichmentStore, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    built: list[Settings] = []
    monkeypatch.setattr(enrich, "judge_client", built.append)
    assert enrich._pages(_pages_args(show=5)) == DONE
    out = capsys.readouterr().out
    assert "2 to ask" in out
    assert "Nothing was spent" in out
    assert built == []
    assert store.readings(KEYS) == {}


def test_pages_with_approval_and_no_key_stops_before_asking(
    enrich: ModuleType, store: EnrichmentStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(enrich, "judge_client", lambda settings: None)
    assert enrich._pages(_pages_args(approve_spend=True)) == NO_KEY
    assert store.readings(KEYS) == {}


def test_pages_with_approval_asks_once_and_files_what_came_back(
    enrich: ModuleType, store: EnrichmentStore, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    judge = PageJudge(kinds((1, "listicle"), (2, "product_service")))
    monkeypatch.setattr(enrich, "judge_client", lambda settings: judge)
    assert enrich._pages(_pages_args(approve_spend=True)) == DONE
    assert len(judge.calls) == 1
    assert {r.page_type for r in store.readings(KEYS).values()} == {"listicle", "product_service"}
    # A second approved pass finds nothing left and asks nothing.
    assert enrich._pages(_pages_args(approve_spend=True)) == DONE
    assert len(judge.calls) == 1
    assert "Nothing to read" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("share_of_one_call", "said"),
    [(0.0, "Stopped: budget is zero"), (0.5, "wait for the next pass")],
)
def test_pages_says_so_in_the_exit_code_when_the_cap_holds_pages_back(
    enrich: ModuleType,
    store: EnrichmentStore,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
    share_of_one_call: float,
    said: str,
) -> None:
    judge = PageJudge(kinds((1, "listicle"), (2, "product_service")))
    monkeypatch.setattr(enrich, "judge_client", lambda settings: judge)
    budget = settings.cost_page_reader_call_usd * share_of_one_call
    assert enrich._pages(_pages_args(approve_spend=True, budget=budget)) == HELD
    assert judge.calls == []
    assert store.readings(KEYS) == {}
    assert said in capsys.readouterr().out


# -- scripts/research.py sentiment -----------------------------------------------------


@pytest.fixture
def tracker(tmp_path: Path) -> TimeSeriesDB:
    return TimeSeriesDB(tmp_path / "tracker.sqlite")


@pytest.fixture
def research(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tracker: TimeSeriesDB
) -> ModuleType:
    module = _script("research")
    samples = [_sample(MENTIONS[:2])]
    projects = SimpleNamespace(get_project=lambda _: SimpleNamespace(name="Acme", client=CLIENT))
    rulings = SimpleNamespace(decisions=lambda _: [])
    monkeypatch.setattr(module, "get_settings", lambda: settings)
    monkeypatch.setattr(module, "_load", lambda _: (projects, tracker, rulings, ["p1"]))
    monkeypatch.setattr(module, "_samples", lambda _db, _ids: samples)
    monkeypatch.setattr(module, "samples_with_mentions", lambda found, _client, _rulings: found)
    return module


def _sentiment_args(**given: Any) -> argparse.Namespace:
    return argparse.Namespace(
        **{
            "project": "p1",
            "run_id": None,
            "budget": None,
            "max_sentences": 100,
            "approve_spend": False,
        }
        | given
    )


def _verdicts(tracker: TimeSeriesDB) -> list[tuple[str, str]]:
    return [(r.status, r.polarity) for r in tracker.judgements_for(run_ids=["run1"])]


def test_sentiment_without_approval_asks_nothing_and_stores_nothing(
    research: ModuleType,
    tracker: TimeSeriesDB,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    judge = SentimentJudge([_label_all("positive")])
    monkeypatch.setattr(research, "judge_client", lambda settings: judge)
    assert research._sentiment(_sentiment_args()) == DONE
    out = capsys.readouterr().out
    assert "2 to ask" in out
    assert "Nothing was spent" in out
    assert judge.calls == []
    assert _verdicts(tracker) == []


def test_sentiment_with_approval_and_no_key_stops_before_asking(
    research: ModuleType,
    tracker: TimeSeriesDB,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(research, "judge_client", lambda settings: None)
    assert research._sentiment(_sentiment_args(approve_spend=True)) == NO_KEY
    assert _verdicts(tracker) == []


def test_sentiment_with_approval_asks_once_and_stores_the_verdicts(
    research: ModuleType,
    tracker: TimeSeriesDB,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    judge = SentimentJudge([_label_all("positive")])
    monkeypatch.setattr(research, "judge_client", lambda settings: judge)
    assert research._sentiment(_sentiment_args(approve_spend=True)) == DONE
    assert len(judge.calls) == 1
    assert _verdicts(tracker) == [("ok", "positive")] * 2
    # A second approved pass finds every sentence scored and asks nothing.
    assert research._sentiment(_sentiment_args(approve_spend=True)) == DONE
    assert len(judge.calls) == 1
    assert "Nothing to ask" in capsys.readouterr().out


def test_sentiment_says_so_in_the_exit_code_when_the_cap_holds_sentences_back(
    research: ModuleType,
    tracker: TimeSeriesDB,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    judge = SentimentJudge([_label_all("positive")])
    monkeypatch.setattr(research, "judge_client", lambda settings: judge)
    assert research._sentiment(_sentiment_args(approve_spend=True, budget=0.0)) == HELD
    assert judge.calls == []
    assert _verdicts(tracker) == []
    assert "wait for the next pass" in capsys.readouterr().out
