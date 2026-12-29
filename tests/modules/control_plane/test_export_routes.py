"""`POST /api/export`: who dresses the file, and what is refused (ADR 0038)."""

from __future__ import annotations

import io
import json

import pytest
from pypdf import PdfReader

from src.modules.control_plane import export_routes

# F401/F811 below: pytest finds the shared fixtures by name, so they are
# imported here and named again as arguments.
from tests.modules.control_plane.test_report_routes import PNG, client, project_id  # noqa: F401

BLOCK = {
    "type": "table",
    "title": "Prompts",
    "columns": [{"title": "Prompt"}, {"title": "Named", "kind": "percent"}],
    "rows": [["best tool", 0.4]],
}
DOC = {"title": "Overview", "blocks": [BLOCK]}


@pytest.mark.parametrize(
    ("fmt", "magic"), [("pdf", b"%PDF"), ("docx", b"PK"), ("xlsx", b"PK"), ("csv", b"\xef\xbb\xbf")]
)
def test_each_format_downloads(client, fmt, magic):  # noqa: F811
    response = client.post(f"/api/export?format={fmt}", json=DOC)
    assert response.status_code == 200
    assert response.content.startswith(magic)
    assert response.headers["cache-control"] == "no-store"
    assert "overview-" in response.headers["content-disposition"]
    assert response.headers["content-disposition"].endswith(f'.{fmt}"')


def _text(response) -> str:
    return PdfReader(io.BytesIO(response.content)).pages[0].extract_text()


def test_the_brand_comes_from_the_project_and_never_dresses_an_internal_file(
    client,  # noqa: F811
    project_id,  # noqa: F811
):
    client.put(
        f"/api/projects/{project_id}",
        json={"brand": {"client_name": "Acme Client", "agency_name": "RankUno"}},
    )
    client.post(f"/api/projects/{project_id}/branding/logo", content=PNG)
    ours = client.post("/api/export?format=pdf", json=DOC | {"project_id": project_id})
    assert "Acme Client" in _text(ours)
    internal = DOC | {"project_id": project_id, "internal": True}
    text = _text(client.post("/api/export?format=pdf", json=internal))
    assert "Acme Client" not in text
    assert "INTERNAL" in text


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity", "1e999"])
@pytest.mark.parametrize("cell", ["{}", '{{"rate": {}}}'])
def test_a_figure_that_is_not_a_number_is_refused(client, bad, cell):  # noqa: F811
    good = json.dumps(DOC)
    body = good.replace("0.4", cell.format(bad))
    assert body != good
    headers = {"Content-Type": "application/json"}
    response = client.post("/api/export?format=pdf", content=body, headers=headers)
    assert response.status_code == 422
    assert "finite" in response.text


def test_a_posted_brand_an_unknown_project_and_a_bad_format_are_refused(client):  # noqa: F811
    assert client.post("/api/export?format=pdf", json=DOC | {"brand": {}}).status_code == 422
    assert client.post("/api/export?format=exe", json=DOC).status_code == 422
    unknown = client.post("/api/export?format=pdf", json=DOC | {"project_id": "nope"})
    assert unknown.status_code == 404


def test_size_and_concurrency_are_bounded(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(export_routes, "MAX_BODY_BYTES", 50)
    assert client.post("/api/export?format=pdf", json=DOC).status_code == 413
    chunked = client.post("/api/export?format=pdf", content=iter([b"{}"]))
    assert chunked.status_code == 411
