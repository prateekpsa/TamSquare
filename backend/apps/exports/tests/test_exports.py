"""Export builders, the export API flow, and published figures."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from typing import Any

import pytest
from django.utils.html import escape
from openpyxl import load_workbook

from apps.audit.models import AuditEvent
from apps.estimates.models import CalcInput
from apps.estimates.tests.helpers import completed_estimate
from apps.exports.builders import collect
from apps.exports.builders import pdf as pdf_builder
from apps.exports.builders.prov_json import build_prov
from apps.exports.builders.xlsx import build_xlsx
from apps.exports.models import ExportFile
from apps.ledger.models import Fact
from apps.sources.connectors.census_common import CENSUS_API_NOTICE
from apps.sources.connectors.citations import cite_fact
from apps.sources.models import Dataset, DataSource
from tests.factories import FactFactory
from tests.fixtures import csrf_token

pytestmark = pytest.mark.django_db


def _post(client: Any, path: str, body: dict[str, Any], **headers: Any) -> Any:
    return client.post(path, body, format="json", HTTP_X_CSRFTOKEN=csrf_token(client), **headers)


def _built(owner: Any, confidentiality: str = "internal") -> Any:
    built = completed_estimate(owner, confidentiality=confidentiality)
    evil = FactFactory.create(label='=HYPERLINK("https://evil.example")', value="5")
    CalcInput.objects.create(node=built.inner, role="extra", fact=evil)
    return built


def test_xlsx_sheets_sources_and_escaping(analyst: Any) -> None:
    built = _built(analyst)
    data = collect(built.estimate, 1)
    wb = load_workbook(io.BytesIO(build_xlsx(data)))
    assert wb.sheetnames == ["Estimate", "SAM-SOM", "Methods", "Assumptions", "Sources"]
    rows = list(wb["Sources"].iter_rows(min_row=2))
    fact_ids = {str(f.pk) for f in data.facts}
    assert {r[0].value for r in rows} == fact_ids and len(fact_ids) == 2
    for row in rows:
        assert row[11].hyperlink is not None and row[11].hyperlink.target == row[11].value
        assert isinstance(row[2].value, int | float)
    labels = [r[1].value for r in rows]
    assert '\'=HYPERLINK("https://evil.example")' in labels
    assert all(c.data_type != "f" for ws in wb for row in ws.iter_rows() for c in row)
    est = {r[0].value: r[2].value for r in wb["Estimate"].iter_rows() if r[0].value == "TAM"}
    assert est["TAM"] == pytest.approx(12424320)


def test_prov_json_has_every_fact(analyst: Any) -> None:
    built = _built(analyst)
    data = collect(built.estimate, 1)
    prov = json.loads(json.dumps(build_prov(data)))
    fact_ids = set(
        CalcInput.objects.filter(node__estimate=built.estimate, fact__isnull=False).values_list(
            "fact_id", flat=True
        )
    )
    assert {f"tam:fact/{f}" for f in fact_ids} <= set(prov["entity"])
    assert f"tam:calc/{built.root.pk}" in prov["activity"]
    used_entities = {u["prov:entity"] for u in prov["used"].values()}
    assert f"tam:node/{built.inner.pk}" in used_entities
    assert len(prov["wasGeneratedBy"]) == 2


def test_create_ready_and_signed_download(
    analyst: Any,
    client_for: Callable[..., Any],
    django_capture_on_commit_callbacks: Any,
) -> None:
    built = _built(analyst)
    client = client_for(analyst)
    with django_capture_on_commit_callbacks(execute=True):
        r = _post(client, f"/api/v1/estimates/{built.estimate.pk}/exports", {"format": "xlsx"})
    assert r.status_code == 202, r.content
    assert r.json()["status"] == "queued"
    detail = client.get(f"/api/v1/exports/{r.json()['id']}").json()
    assert detail["status"] == "ready" and detail["download_url"]
    download = client_for(None).get(detail["download_url"])
    assert download.status_code == 200
    assert download["Content-Disposition"].startswith("attachment;")
    assert download["Cache-Control"] == "no-store"
    load_workbook(io.BytesIO(download.content))
    actions = set(AuditEvent.objects.values_list("action", flat=True))
    assert {"export.created", "export.downloaded"} <= actions
    assert client_for(None).get(detail["download_url"] + "x").status_code == 404

    with django_capture_on_commit_callbacks(execute=True):
        r = _post(client, f"/api/v1/estimates/{built.estimate.pk}/exports", {"format": "prov_json"})
    detail = client.get(f"/api/v1/exports/{r.json()['id']}").json()
    body = json.loads(client_for(None).get(detail["download_url"]).content)
    assert all(f"tam:fact/{f.pk}" in body["entity"] for f in collect(built.estimate, 1).facts)


def test_viewer_shared_vs_confidential(
    analyst: Any, viewer: Any, client_for: Callable[..., Any]
) -> None:
    shared = completed_estimate(analyst, confidentiality="internal").estimate
    secret = completed_estimate(analyst, confidentiality="confidential").estimate
    client = client_for(viewer)
    assert (
        _post(client, f"/api/v1/estimates/{shared.pk}/exports", {"format": "xlsx"}).status_code
        == 202
    )
    r = _post(client, f"/api/v1/estimates/{secret.pk}/exports", {"format": "xlsx"})
    assert r.status_code == 404
    export = ExportFile.objects.get(estimate=shared)
    assert client_for(viewer).get(f"/api/v1/exports/{export.pk}").status_code == 200
    export.estimate = secret
    export.save()
    assert client_for(viewer).get(f"/api/v1/exports/{export.pk}").status_code == 404


def test_pdf_unavailable_is_clean_503(
    analyst: Any, client_for: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pdf_builder, "_weasyprint", lambda: None)
    built = _built(analyst)
    r = _post(
        client_for(analyst), f"/api/v1/estimates/{built.estimate.pk}/exports", {"format": "pdf"}
    )
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "dependency_unavailable"
    assert not ExportFile.objects.exists()
    assert "Sources and attribution" in pdf_builder.render_report_html(collect(built.estimate, 1))


def test_pdf_html_carries_each_facts_citation_and_attribution(analyst: Any, sources: None) -> None:
    """The PDF Sources table prints the same citation text as the Excel Sources sheet."""
    built = completed_estimate(analyst)
    census = DataSource.objects.get(slug="census_cbp")
    dataset = Dataset.objects.create(
        source=census, external_id="cbp/2023", title="County Business Patterns 2023", frequency="A"
    )
    Fact.objects.filter(pk=built.fact.pk).update(
        source=census, dataset=dataset, series_id="ESTAB:NAICS2017=2"
    )
    data = collect(built.estimate, 1)
    html = pdf_builder.render_report_html(data)

    assert CENSUS_API_NOTICE in cite_fact(Fact.objects.get(pk=built.fact.pk)).text
    assert data.cited_facts
    for fact, citation in data.cited_facts:
        assert escape(citation.text) in html, fact.label
    assert escape(CENSUS_API_NOTICE) in html
    # Same text as the Excel Sources sheet (single code path through ExportData.cited_facts).
    sheet = load_workbook(io.BytesIO(build_xlsx(data)))["Sources"]
    assert {r[-1].value for r in sheet.iter_rows(min_row=2)} == {
        c.text for _, c in data.cited_facts
    }


def test_pdf_html_escapes_fact_text(analyst: Any) -> None:
    built = completed_estimate(analyst)
    Fact.objects.filter(pk=built.fact.pk).update(label="<script>alert(1)</script> & co")
    html = pdf_builder.render_report_html(collect(built.estimate, 1))
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; co" in html


def test_published_figure_add_and_list(
    analyst: Any, viewer: Any, client_for: Callable[..., Any], sources: None
) -> None:
    body: dict[str, Any] = {
        "report": {
            "publisher": "Example Research",
            "title": "Vet software outlook",
            "publication_date": "2025-09-15",
            "url": "https://www.example.com/report",
            "method_disclosed": False,
        },
        "figure": {
            "label": "Global veterinary software market size",
            "value": "1800000000",
            "unit": "money",
            "currency": "USD",
            "period_label": "2025",
            "geography": "WLD",
            "quote": "The global veterinary software market reached $1.8 billion in 2025.",
            "page_ref": "p. 12",
        },
    }
    assert _post(client_for(viewer), "/api/v1/published-figures", body).status_code == 403
    r = _post(client_for(analyst), "/api/v1/published-figures", body)
    assert r.status_code == 201, r.content
    fact = Fact.objects.get(pk=r.json()["id"])
    assert fact.tier == "D" and fact.extraction_method == "quoted_text" and fact.report
    bad = {**body, "figure": {**body["figure"], "value": "2000000000"}}
    assert _post(client_for(analyst), "/api/v1/published-figures", bad).status_code == 400
    listed = client_for(viewer).get("/api/v1/published-figures?publisher=example").json()
    assert [f["id"] for f in listed["results"]] == [str(fact.pk)]
