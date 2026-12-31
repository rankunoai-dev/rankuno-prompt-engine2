"""The paid verbs at the command line (ADR 0037, 0041): dry unless approved, honest exit codes."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from src.core.config import Settings
from src.modules.brand.theme_store import ThemeStore
from src.modules.enrichment.page_reader import PageToRead, pending_pages
from src.modules.enrichment.store import EnrichmentStore
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from tests.modules.brand.test_theme_sorter import FakeJudge as ThemeJudge
from tests.modules.brand.test_theme_sorter import filed, judgement, names
from tests.modules.enrichment.test_page_reader import FakeJudge as PageJudge
from tests.modules.enrichment.test_page_reader import kinds, page
from tests.modules.prompt_tracking.test_sentiment import (
    CLIENT,
    MENTIONS,
    _label_all,
    _sample,
)
from tests.modules.prompt_tracking.test_sentiment import FakeJudge as SentimentJudge
from tests.modules.reporting.test_visibility import CLIENT as MARKET_CLIENT
from tests.modules.reporting.test_visibility import P3, seed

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


# -- scripts/research.py themes --------------------------------------------------------

THEME_PROJECT = "p1"


@pytest.fixture
def themed(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> ModuleType:
    """A project whose stored sentences carry three phrases, in the settings' own database."""
    seeded = seed(settings.tracker_db_path)
    seeded.record_judgements(
        [
            judgement(P3, "Flynn's has fair prices.", "positive", ["fair pricing", "service"]),
            judgement(P3, "Flynn's is far away.", "negative", ["distance"]),
        ]
    )
    module = _script("research")
    projects = SimpleNamespace(
        get_project=lambda _: SimpleNamespace(name="Acme", client=MARKET_CLIENT)
    )
    rulings = SimpleNamespace(decisions=lambda _: [])
    monkeypatch.setattr(module, "get_settings", lambda: settings)
    monkeypatch.setattr(module, "_load", lambda _: (projects, seeded, rulings, [P3]))
    return module


def _themes_args(**given: Any) -> argparse.Namespace:
    return argparse.Namespace(
        **{"project": THEME_PROJECT, "budget": None, "approve_spend": False} | given
    )


def _decide_args(**given: Any) -> argparse.Namespace:
    blank = dict.fromkeys(("approve", "dismiss", "pending", "rename", "merge", "into", "by"))
    return argparse.Namespace(**{"project": THEME_PROJECT} | blank | given)


def _on_file(settings: Settings) -> tuple[dict[str, str], dict[str, str]]:
    store = ThemeStore(settings.tracker_db_path)
    return (
        {t.theme_key: t.status for t in store.themes(THEME_PROJECT)},
        {p.phrase: p.theme_key for p in store.phrases(THEME_PROJECT)},
    )


def test_themes_without_approval_asks_nothing_and_stores_nothing(
    themed: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    judge = ThemeJudge(names("pricing"), filed((1, 1)))
    monkeypatch.setattr(themed, "judge_client", lambda settings: judge)
    assert themed._themes(_themes_args()) == DONE
    out = capsys.readouterr().out
    assert "3 distinct phrase(s)" in out
    assert "3 to file" in out
    assert "2 call(s) to mystery-model" in out
    assert "Nothing was spent" in out
    assert judge.calls == []
    assert _on_file(settings) == ({}, {})


def test_themes_with_approval_and_no_key_stops_before_asking(
    themed: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(themed, "judge_client", lambda settings: None)
    assert themed._themes(_themes_args(approve_spend=True)) == NO_KEY
    assert _on_file(settings) == ({}, {})


def test_themes_with_approval_names_them_once_and_files_every_phrase(
    themed: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    # Most used first, then by name: distance, fair pricing, service.
    judge = ThemeJudge(names("pricing", "service"), filed((1, 0), (2, 1), (3, 2)))
    monkeypatch.setattr(themed, "judge_client", lambda settings: judge)
    assert themed._themes(_themes_args(approve_spend=True)) == DONE
    assert len(judge.calls) == 2  # noqa: PLR2004 - one names the themes, one files the phrases
    assert _on_file(settings) == (
        {"pricing": "pending", "service": "pending"},
        {"distance": "", "fair pricing": "pricing", "service": "service"},
    )
    assert "not reviewed until an analyst rules" in capsys.readouterr().out
    # A second approved pass finds every phrase filed and asks nothing.
    assert themed._themes(_themes_args(approve_spend=True)) == DONE
    assert len(judge.calls) == 2  # noqa: PLR2004 - still two
    assert "Nothing to file" in capsys.readouterr().out


def test_themes_says_so_in_the_exit_code_when_the_cap_holds_phrases_back(
    themed: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    judge = ThemeJudge(names("pricing"), filed((1, 1)))
    monkeypatch.setattr(themed, "judge_client", lambda settings: judge)
    assert themed._themes(_themes_args(approve_spend=True, budget=0.0)) == HELD
    assert judge.calls == []
    assert _on_file(settings) == ({}, {})
    assert "Stopped: budget is zero." in capsys.readouterr().out


def test_themes_says_so_when_a_phrase_came_back_unfiled(
    themed: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    judge = ThemeJudge(names("pricing"), filed((2, 1)))
    monkeypatch.setattr(themed, "judge_client", lambda settings: judge)
    assert themed._themes(_themes_args(approve_spend=True)) == HELD
    assert _on_file(settings)[1] == {"fair pricing": "pricing"}
    assert "2 phrase(s) were not filed and wait for the next pass." in capsys.readouterr().out


def test_decide_theme_rules_without_a_model(
    themed: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    judge = ThemeJudge(names("pricing", "service", "cost"), filed((1, 3), (2, 1), (3, 2)))
    monkeypatch.setattr(themed, "judge_client", lambda settings: judge)
    assert themed._themes(_themes_args(approve_spend=True)) == DONE
    monkeypatch.setattr(themed, "judge_client", lambda settings: pytest.fail("no model here"))

    assert themed._decide_theme(_decide_args()) == HELD
    assert themed._decide_theme(_decide_args(merge=["cost"])) == HELD
    assert themed._decide_theme(_decide_args(approve=["nope"])) == HELD
    assert themed._decide_theme(_decide_args(rename=["pricing=CARR prices"])) == HELD
    assert _on_file(settings)[0] == dict.fromkeys(("pricing", "service", "cost"), "pending")

    done = themed._decide_theme(
        _decide_args(
            approve=["Pricing"],
            dismiss=["service"],
            rename=["pricing=Price and value"],
            merge=["cost"],
            into="pricing",
            by="ana",
        )
    )
    assert done == DONE
    themes, phrases = _on_file(settings)
    assert themes == {"pricing": "approved", "service": "dismissed"}
    assert phrases == {"distance": "pricing", "fair pricing": "pricing", "service": "service"}
    kept = ThemeStore(settings.tracker_db_path).theme(THEME_PROJECT, "pricing")
    assert kept is not None
    assert (kept.label, kept.decided_by) == ("Price and value", "ana")
    assert "merged" in capsys.readouterr().out
    assert themed._decide_theme(_decide_args(pending=["service"])) == DONE
    assert _on_file(settings)[0]["service"] == "pending"
