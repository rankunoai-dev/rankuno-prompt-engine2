"""The paid verbs at the command line (ADR 0037, 0041, 0042): dry unless approved."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from src.core.config import Settings
from src.core.sqlite import connect
from src.modules.brand.advice import chosen
from src.modules.brand.advice_store import AdviceStore
from src.modules.brand.priorities import build_brand_advice
from src.modules.brand.schemas import Priority
from src.modules.brand.theme_store import ThemeStore
from src.modules.enrichment.page_reader import PageToRead, pending_pages
from src.modules.enrichment.store import EnrichmentStore
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.research.store import ResearchStore
from tests.modules.brand.test_advice import faithful
from tests.modules.brand.test_priorities import criticised
from tests.modules.brand.test_theme_sorter import FakeJudge as ThemeJudge
from tests.modules.brand.test_theme_sorter import filed, judgement, names
from tests.modules.brand.test_themes import ALL as MARKET_PROMPTS
from tests.modules.brand.test_themes import PHRASES as MARKET_PHRASES
from tests.modules.brand.test_themes import THEMES as MARKET_THEMES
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


# -- scripts/research.py advice --------------------------------------------------------

WRITER = "mystery-model"  # no price card: every call costs the flat estimate, one cent


@pytest.fixture
def advised(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> ModuleType:
    """The scored market with its themes on file, in the settings' own database."""
    settings = settings.model_copy(update={"anthropic_report_model": WRITER})
    criticised(settings.tracker_db_path)
    themes = ThemeStore(settings.tracker_db_path)
    themes.add_themes(MARKET_THEMES)
    themes.file(MARKET_PHRASES)
    module = _script("research")
    projects = SimpleNamespace(
        get_project=lambda _: SimpleNamespace(name="Acme", client=MARKET_CLIENT)
    )
    research = ResearchStore(settings.tracker_db_path)
    monkeypatch.setattr(module, "get_settings", lambda: settings)
    monkeypatch.setattr(module, "_load", lambda _: (projects, None, research, MARKET_PROMPTS))
    return module


def _gaps(settings: Settings) -> list[Priority]:
    """The gaps a pass writes about, in the order it asks."""
    with connect(settings.tracker_db_path) as conn:
        view = build_brand_advice(
            conn, MARKET_CLIENT, MARKET_PROMPTS, themes=MARKET_THEMES, phrases=MARKET_PHRASES
        )
    return chosen(view.priorities, 2, 8)


def _advice_args(**given: Any) -> argparse.Namespace:
    blank = {"period": None, "per_section": None, "budget": None, "approve_spend": False}
    return argparse.Namespace(**{"project": THEME_PROJECT} | blank | given)


def _rule_args(**given: Any) -> argparse.Namespace:
    blank = dict.fromkeys(("approve", "dismiss", "pending", "by"))
    return argparse.Namespace(**{"project": THEME_PROJECT} | blank | given)


def _cards(settings: Settings) -> dict[str, str]:
    cards = AdviceStore(settings.tracker_db_path).cards(THEME_PROJECT)
    return {card.priority_key: card.status for card in cards}


def test_advice_without_approval_asks_nothing_and_stores_nothing(
    advised: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    judge = ThemeJudge()
    monkeypatch.setattr(advised, "judge_client", lambda settings: judge)
    assert advised._advice(_advice_args()) == DONE
    out = capsys.readouterr().out
    assert "How the brand is described" in out
    assert out.count("(to write)") == 3  # noqa: PLR2004
    assert f"3 call(s) to {WRITER}: at most $0.0300; hard cap $0.25." in out
    assert "Nothing was spent. Re-run with --approve-spend to write them." in out
    assert judge.calls == []
    assert _cards(settings) == {}


def test_advice_says_which_gaps_the_caps_leave_unwritten(
    advised: ModuleType, settings: Settings, capsys
) -> None:
    assert advised._advice(_advice_args(per_section=1, budget=0.01)) == DONE
    out = capsys.readouterr().out
    assert (out.count("(to write)"), out.count("  (-)")) == (2, 1)
    assert "2 call(s)" in out
    assert "The cap is below the worst case" in out


def test_advice_with_approval_and_no_key_stops_before_asking(
    advised: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(advised, "judge_client", lambda settings: None)
    assert advised._advice(_advice_args(approve_spend=True)) == NO_KEY
    assert _cards(settings) == {}


def test_advice_with_approval_writes_a_card_for_each_gap_once(
    advised: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    gaps = _gaps(settings)
    judge = ThemeJudge(*(faithful(gap) for gap in gaps))
    monkeypatch.setattr(advised, "judge_client", lambda settings: judge)
    assert advised._advice(_advice_args(approve_spend=True)) == DONE
    assert len(judge.calls) == 3  # noqa: PLR2004 - one call a gap
    assert {call["model"] for call in judge.calls} == {WRITER}
    assert _cards(settings) == dict.fromkeys((gap.key for gap in gaps), "pending")
    assert "not reviewed until an analyst rules" in capsys.readouterr().out
    # A second approved pass finds a card for every gap and asks nothing.
    assert advised._advice(_advice_args(approve_spend=True)) == DONE
    assert len(judge.calls) == 3  # noqa: PLR2004 - still three
    out = capsys.readouterr().out
    assert out.count("(pending [") == 3  # noqa: PLR2004
    assert "Nothing to write. Nothing was spent." in out


def test_advice_says_so_in_the_exit_code_when_a_card_is_refused(
    advised: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    first, *rest = _gaps(settings)
    invented = faithful(first, body="Acme is named in 977 answers.")
    judge = ThemeJudge(invented, *(faithful(gap) for gap in rest))
    monkeypatch.setattr(advised, "judge_client", lambda settings: judge)
    assert advised._advice(_advice_args(approve_spend=True)) == HELD
    assert _cards(settings) == dict.fromkeys((gap.key for gap in rest), "pending")
    out = capsys.readouterr().out
    assert f"refused  {first.key}: 977 is in no fact the card cites" in out
    assert "1 priority(ies) have no card and wait for the next pass." in out


def test_advice_says_so_in_the_exit_code_when_the_cap_holds_cards_back(
    advised: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    judge = ThemeJudge()
    monkeypatch.setattr(advised, "judge_client", lambda settings: judge)
    assert advised._advice(_advice_args(approve_spend=True, budget=0.0)) == HELD
    assert judge.calls == []
    assert _cards(settings) == {}
    assert "Stopped: budget is zero." in capsys.readouterr().out


def test_advice_for_a_period_with_nothing_to_say_spends_nothing(
    advised: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setattr(advised, "judge_client", lambda settings: pytest.fail("no model here"))
    assert advised._advice(_advice_args(period="2020-01", approve_spend=True)) == DONE
    assert "Nothing to write. Nothing was spent." in capsys.readouterr().out
    assert advised._advice(_advice_args(period="soon", approve_spend=True)) == HELD
    assert _cards(settings) == {}


def test_decide_advice_rules_without_a_model(
    advised: ModuleType, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    gaps = _gaps(settings)
    judge = ThemeJudge(*(faithful(gap) for gap in gaps))
    monkeypatch.setattr(advised, "judge_client", lambda settings: judge)
    assert advised._advice(_advice_args(approve_spend=True)) == DONE
    monkeypatch.setattr(advised, "judge_client", lambda settings: pytest.fail("no model here"))
    store = AdviceStore(settings.tracker_db_path)
    ids = {card.priority_key: card.advice_id for card in store.cards(THEME_PROJECT)}
    one, two, three = (ids[gap.key] for gap in gaps)

    assert advised._decide_advice(_rule_args()) == HELD
    assert advised._decide_advice(_rule_args(approve=["nope"])) == HELD
    assert set(_cards(settings).values()) == {"pending"}
    capsys.readouterr()

    done = advised._decide_advice(_rule_args(approve=[one, "nope"], dismiss=[f" {two} "], by="ana"))
    assert done == DONE
    assert "'nope' is not an advice card of this project; skipped." in capsys.readouterr().out
    assert [_cards(settings)[gap.key] for gap in gaps] == ["approved", "dismissed", "pending"]
    kept = store.card(THEME_PROJECT, one)
    assert kept is not None
    assert (kept.decided_by, kept.title) == ("ana", gaps[0].title)

    assert advised._decide_advice(_rule_args(pending=[one, three])) == DONE
    assert [_cards(settings)[gap.key] for gap in gaps] == ["pending", "dismissed", "pending"]
