"""The pre-push gate: what it refuses, and that it fails closed."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "push_gate", Path(__file__).resolve().parents[1] / "scripts" / "push_gate.py"
)
gate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gate)

SHA = "a" * 40


@pytest.mark.parametrize(
    ("local", "ref"),
    [
        (SHA, "refs/heads/main"),
        (SHA, "refs/heads/master"),
        (gate.ZERO, "refs/heads/feat/x"),
        (SHA, "refs/tags/v1"),
    ],
)
def test_refuses_protected_deleted_and_non_branch_refs(local, ref):
    with pytest.raises(gate.GateFailure):
        gate.check_refs([(local, ref, gate.ZERO)])


def test_accepts_a_new_feature_branch():
    assert gate.check_refs([(SHA, "refs/heads/feat/x", gate.ZERO)]) == SHA


def test_refuses_when_remote_has_commits_we_do_not(monkeypatch):
    def not_ancestor(*args):
        raise gate.GateFailure("no")

    monkeypatch.setattr(gate, "git", not_ancestor)
    with pytest.raises(gate.GateFailure, match="force-pushing"):
        gate.check_refs([(SHA, "refs/heads/feat/x", "b" * 40)])


def test_refuses_a_dirty_tree(monkeypatch):
    monkeypatch.setattr(gate, "git", lambda *a: SHA if a[0] == "rev-parse" else " M src/x.py")
    with pytest.raises(gate.GateFailure, match="src/x.py"):
        gate.check_tree(SHA)


@pytest.mark.parametrize(
    "path", [".env", ".env.bak-1", "data/x.sqlite", "a/b.pem", "reports/client.xlsx"]
)
def test_forbidden_files(path):
    assert gate.content_problems([path], "")


@pytest.mark.parametrize("path", [".env.example", "src/core/sqlite.py", "docs/x.md"])
def test_allowed_files(path):
    assert not gate.content_problems([path], "")


def test_credentials_are_caught_without_being_echoed():
    key = "sk-" + "proj-" + "a1B2" * 10
    problems = gate.content_problems([], f"+++ b/src/x.py\n+K = '{key}'")
    assert len(problems) == 1
    assert "src/x.py" in problems[0]
    assert key not in problems[0]


def test_ordinary_hyphenated_text_is_not_a_credential():
    assert not gate.content_problems([], "+risk-management-software-for-procurement-teams")


def test_only_a_ui_change_runs_the_ui_checks_and_reviewer():
    assert "UI test" not in [s[0] for s in gate.pipeline_steps(["src/x.py"])]
    assert "UI test" in [s[0] for s in gate.pipeline_steps(["ui/src/x.ts"])]
    assert "review-frontend" not in gate.applicable(["src/x.py"])
    assert "review-security" in gate.applicable(["docs/x.md"])


def test_every_reviewer_has_a_definition():
    agents = Path(__file__).resolve().parents[1] / ".claude" / "agents"
    for name in gate.REVIEWERS:
        assert (agents / f"{name}.md").read_text(encoding="utf-8").startswith("---")


def test_severity_decides_not_the_reviewer():
    findings = [{"severity": s} for s in ("blocker", "major", "minor")]
    assert [f["severity"] for f in gate.blocking({"findings": findings})] == ["blocker", "major"]


@pytest.mark.parametrize(
    "stdout",
    ["", "not json", json.dumps({"result": "ok"}), json.dumps({"structured_output": None})],
)
def test_a_reviewer_that_malfunctions_has_not_approved(monkeypatch, stdout):
    monkeypatch.setattr(gate, "reviewer_prompt", lambda _: "p")
    monkeypatch.setattr(
        gate.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout, "")
    )
    with pytest.raises(gate.GateFailure, match="has not approved"):
        gate.run_reviewer("claude", "review-security", "diff")
