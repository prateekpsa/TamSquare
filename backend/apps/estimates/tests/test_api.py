"""Estimate endpoints (api_contracts.md §4): one happy path each plus the key error cases."""

from __future__ import annotations

import itertools
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.agent.llm.schemas import NarrativeDraft
from apps.audit.models import AuditEvent
from apps.estimates import narrative
from apps.estimates.models import (
    CalcInput,
    CodeMapping,
    Estimate,
    EstimateStatus,
    SamSegment,
    SomSetting,
)
from apps.estimates.tests.helpers import (
    Built,
    completed_estimate,
    industry_code,
    node,
    patch_background,
)
from tests.factories import EstimateFactory
from tests.fixtures import csrf_token

pytestmark = pytest.mark.django_db

Client = Callable[[User | None], APIClient]


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    return patch_background(monkeypatch)


@pytest.fixture
def built(analyst: User) -> Built:
    return completed_estimate(analyst)


def url(estimate: Estimate, suffix: str = "") -> str:
    return f"/api/v1/estimates/{estimate.pk}{suffix}"


def send(client: APIClient, method: str, path: str, body: Any = None, **headers: Any) -> Any:
    token = csrf_token(client)
    return getattr(client, method)(path, body, format="json", HTTP_X_CSRFTOKEN=token, **headers)


# --- Create / list / detail ----------------------------------------------------------------


def test_create_returns_202_with_location_and_enqueues_run(
    analyst: User,
    client_for: Client,
    queued: list[tuple[str, str]],
    django_capture_on_commit_callbacks: Any,
) -> None:
    client = client_for(analyst)
    with django_capture_on_commit_callbacks(execute=True):
        response = send(
            client,
            "post",
            "/api/v1/estimates",
            {"question": "TAM for veterinary software in the US, 2026"},
        )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"
    assert response["Location"] == f"/api/v1/estimates/{body['id']}"
    assert body["events_url"] == f"/api/v1/estimates/{body['id']}/events"
    estimate = Estimate.objects.get(pk=body["id"])
    assert estimate.created_by == analyst and estimate.confidentiality == "internal"
    assert queued == [("run_estimate", body["id"])]
    assert AuditEvent.objects.filter(action="estimate.created", object_id=body["id"]).exists()


def test_create_is_idempotent_and_validates(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    client = client_for(analyst)
    key = str(uuid.uuid4())
    payload = {"question": "TAM for drone crop spraying in India", "confidentiality": "public"}
    first = send(client, "post", "/api/v1/estimates", payload, HTTP_IDEMPOTENCY_KEY=key)
    again = send(client, "post", "/api/v1/estimates", payload, HTTP_IDEMPOTENCY_KEY=key)
    assert first.status_code == again.status_code == 202
    assert first.json()["id"] == again.json()["id"]
    assert Estimate.objects.count() == 1

    short = send(client, "post", "/api/v1/estimates", {"question": "too short"})
    assert short.status_code == 400
    assert short.json()["error"]["code"] == "validation_error"
    assert "question" in short.json()["error"]["details"]


def test_list_filters_visibility_and_headline(
    analyst: User, make_user: Callable[..., User], client_for: Client
) -> None:
    mine = completed_estimate(analyst)
    other = make_user("analyst")
    EstimateFactory.create(created_by=other, confidentiality="confidential")
    shared = EstimateFactory.create(
        created_by=other, question="SAM for dental clinic software in Germany"
    )

    client = client_for(analyst)
    body = client.get("/api/v1/estimates").json()
    ids = [item["id"] for item in body["results"]]
    assert set(ids) == {str(mine.estimate.pk), str(shared.pk)}  # confidential one hidden
    assert set(body) == {"results", "next_cursor", "previous_cursor"}
    item = next(i for i in body["results"] if i["id"] == str(mine.estimate.pk))
    assert item["headline"] == {
        "measure": "TAM",
        "base": "12424320.000000",
        "currency": "USD",
        "grade": "B",
    }
    assert item["created_by"]["display_name"] == analyst.display_name

    assert [i["id"] for i in client.get("/api/v1/estimates?mine=true").json()["results"]] == [
        str(mine.estimate.pk)
    ]
    assert [i["id"] for i in client.get("/api/v1/estimates?q=dental").json()["results"]] == [
        str(shared.pk)
    ]
    completed = client.get("/api/v1/estimates?status=completed").json()["results"]
    assert [i["id"] for i in completed] == [str(mine.estimate.pk)]
    assert client.get("/api/v1/estimates?status=bogus").status_code == 400


def test_detail_with_results_narrative_and_steps(
    built: Built, analyst: User, client_for: Client
) -> None:
    estimate = built.estimate
    draft = NarrativeDraft(
        paragraphs=[
            "The US market is {{result:TAM.base}} in 2026 <script>alert('x')</script>.",
            "It assumes {{assumption:adoption_share.base}} adoption across "
            "{{fact:" + str(built.fact.pk) + "}} clinics.",
        ]
    )
    narrative.store_narrative(estimate, 1, draft, model_name="fake")

    body = client_for(analyst).get(url(estimate)).json()
    assert body["status"] == "completed"
    assert body["spec"]["product"].startswith("Veterinary")
    assert "search_terms" not in body["spec"]
    assert body["results"][0]["range"]["base"] == "12424320.000000"
    html = body["narrative"]["html"]
    assert '<span data-ref="result:TAM.base">USD 12.4M</span>' in html
    assert '<span data-ref="assumption:adoption_share.base">30%</span>' in html
    assert f'<span data-ref="fact:{built.fact.pk}">34,512</span>' in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert body["narrative"]["stale"] is False
    assert body["published_comparisons"] == []
    assert isinstance(body["steps"], list)


def test_summary(built: Built, viewer: User, client_for: Client) -> None:
    body = client_for(viewer).get(url(built.estimate, "/summary")).json()
    assert body["id"] == str(built.estimate.pk)
    assert [r["measure"] for r in body["results"]] == ["TAM"]


def test_invisible_or_missing_estimate_is_404(
    analyst: User, make_user: Callable[..., User], client_for: Client
) -> None:
    hidden = completed_estimate(make_user("analyst"), confidentiality="confidential").estimate
    client = client_for(analyst)
    for suffix in ("", "/summary", "/assumptions", "/method-tree"):
        response = client.get(url(hidden, suffix))
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert client.get(f"/api/v1/estimates/{uuid.uuid4()}").status_code == 404


# --- Code mappings, cancel -----------------------------------------------------------------


def _awaiting(owner: User) -> Estimate:
    from apps.estimates.tests.helpers import SPEC

    estimate = EstimateFactory.create(
        created_by=owner, status=EstimateStatus.AWAITING_CONFIRMATION, spec=dict(SPEC)
    )
    CodeMapping.objects.create(
        estimate=estimate,
        industry_code=industry_code(),
        geography="US",
        confidence="0.910",
        proposed_by="agent",
        is_niche=True,
    )
    return estimate


def test_code_mappings_list(analyst: User, client_for: Client) -> None:
    estimate = _awaiting(analyst)
    body = client_for(analyst).get(url(estimate, "/code-mappings")).json()
    assert body["results"] == [
        {
            "id": body["results"][0]["id"],
            "geography": "US",
            "system": "naics_2022",
            "code": "541940",
            "title": "Veterinary Services",
            "confidence": "0.910",
            "is_niche": True,
            "niche_share_assumption_id": None,
            "proposed_by": "agent",
            "confirmed": False,
        }
    ]


def test_confirm_codes_sets_running_and_resumes(
    analyst: User,
    client_for: Client,
    queued: list[tuple[str, str]],
    django_capture_on_commit_callbacks: Any,
) -> None:
    estimate = _awaiting(analyst)
    industry_code("naics_2022", "541511")
    with django_capture_on_commit_callbacks(execute=True):
        response = send(
            client_for(analyst),
            "post",
            url(estimate, "/code-mappings/confirm"),
            {
                "mappings": [
                    {"geography": "US", "system": "naics_2022", "code": "541940", "is_niche": True},
                    {"geography": "us", "system": "naics_2022", "code": "541511"},
                ],
                "spec_overrides": {"target_year": 2027},
            },
        )
    assert response.status_code == 202, response.json()
    assert response.json()["status"] == "running"
    estimate.refresh_from_db()
    assert estimate.status == "running" and estimate.target_year == 2027
    assert estimate.spec is not None and estimate.spec["target_year"] == 2027
    rows = CodeMapping.objects.filter(estimate=estimate, confirmed=True)
    assert {r.industry_code.code for r in rows} == {"541940", "541511"}
    assert all(r.confirmed_by == analyst for r in rows)
    assert queued == [("resume_estimate", str(estimate.pk))]


def test_confirm_codes_errors(analyst: User, client_for: Client, built: Built) -> None:
    client = client_for(analyst)
    estimate = _awaiting(analyst)
    unknown = send(
        client,
        "post",
        url(estimate, "/code-mappings/confirm"),
        {"mappings": [{"geography": "US", "system": "naics_2022", "code": "999999"}]},
    )
    assert unknown.status_code == 400
    assert "mappings" in unknown.json()["error"]["details"]

    bad_spec = send(
        client,
        "post",
        url(estimate, "/code-mappings/confirm"),
        {
            "mappings": [{"geography": "US", "system": "naics_2022", "code": "541940"}],
            "spec_overrides": {"target_year": 1800},
        },
    )
    assert bad_spec.status_code == 400

    wrong_state = send(
        client,
        "post",
        url(built.estimate, "/code-mappings/confirm"),
        {"mappings": [{"geography": "US", "system": "naics_2022", "code": "541940"}]},
    )
    assert wrong_state.status_code == 409
    assert wrong_state.json()["error"]["code"] == "invalid_state"


def test_cancel(analyst: User, client_for: Client, built: Built) -> None:
    client = client_for(analyst)
    running = EstimateFactory.create(created_by=analyst, status=EstimateStatus.RUNNING)
    response = send(client, "post", url(running, "/cancel"))
    assert response.status_code == 202
    running.refresh_from_db()
    assert running.status == "cancelled"
    assert AuditEvent.objects.filter(action="estimate.cancelled").exists()

    conflict = send(client, "post", url(built.estimate, "/cancel"))
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "invalid_state"


# --- Method tree, calc nodes ---------------------------------------------------------------


def test_method_tree(built: Built, viewer: User, client_for: Client) -> None:
    body = client_for(viewer).get(url(built.estimate, "/method-tree")).json()
    assert body["revision"] == 1
    method = body["measures"][0]["methods"][0]
    assert body["measures"][0]["measure"] == "TAM"
    assert method["method"] == "bottom_up" and method["weight"] == "1.00000"
    root = method["root"]
    assert root["node_id"] == str(built.root.pk)
    kinds = {i["kind"]: i for i in root["inputs"]}
    assert kinds["assumption"]["range"]["base"] == "1200.000000"
    child = kinds["node"]
    assert child["truncated"] is False
    fact_input = next(i for i in child["inputs"] if i["kind"] == "fact")
    assert fact_input == {
        "role": "buyers",
        "kind": "fact",
        "id": str(built.fact.pk),
        "label": "Veterinary establishments",
        "value": "34512.000000",
        "unit": "count",
        "currency": None,
        "period": "2023",
        "geography": "US",
        "tier": "A",
    }


def test_method_tree_truncates_below_depth_six(
    built: Built, analyst: User, client_for: Client
) -> None:
    chain = [node(built.estimate, f"chain_{i}", "count", "10") for i in range(8)]
    for parent, child in itertools.pairwise(chain):
        CalcInput.objects.create(node=parent, role="part", input_node=child)
    client = client_for(analyst)
    body = client.get(url(built.estimate, f"/calc-nodes/{chain[0].pk}")).json()
    depth, current = 1, body
    while not current["inputs"][0].get("truncated"):
        current = current["inputs"][0]
        depth += 1
    assert depth == 6
    deepest = current["inputs"][0]
    assert deepest["id"] == str(chain[6].pk) and "inputs" not in deepest

    follow = client.get(url(built.estimate, f"/calc-nodes/{deepest['id']}")).json()
    assert follow["node_id"] == str(chain[6].pk)
    assert follow["inputs"][0]["id"] == str(chain[7].pk)

    other = completed_estimate(analyst)
    assert client.get(url(other.estimate, f"/calc-nodes/{chain[0].pk}")).status_code == 404


# --- Assumptions, SAM, SOM -----------------------------------------------------------------


def test_assumptions_list(built: Built, viewer: User, client_for: Client) -> None:
    body = client_for(viewer).get(url(built.estimate, "/assumptions")).json()
    keys = {a["key"]: a for a in body["results"]}
    assert set(keys) == {"adoption_share", "annual_spend"}
    assert keys["adoption_share"]["range"] == {
        "low": "20.000000",
        "base": "30.000000",
        "high": "40.000000",
    }
    assert len(keys["adoption_share"]["supporting_fact_ids"]) == 1


def test_patch_assumption_recalculates(
    built: Built, analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    client = client_for(analyst)
    path = url(built.estimate, f"/assumptions/{built.share.pk}")
    body = {
        "range": {"low": "20", "base": "25", "high": "45"},
        "rationale": "Our India sales team reports lower cloud readiness.",
    }
    response = send(client, "patch", path, body, HTTP_IF_MATCH='"1"')
    assert response.status_code == 200, response.json()
    data = response.json()
    assert data["assumption"]["version"] == 2
    assert data["assumption"]["origin"] == "user"
    assert response["ETag"] == '"2"'
    assert data["revision"] == 2 and data["results"][0]["revision"] == 2
    assert AuditEvent.objects.filter(action="assumption.updated").exists()

    stale = send(client, "patch", path, body, HTTP_IF_MATCH='"1"')
    assert stale.status_code == 412
    assert stale.json()["error"]["code"] == "version_mismatch"

    missing = send(client, "patch", path, body)
    assert missing.status_code == 400

    bad = send(
        client,
        "patch",
        path,
        {**body, "range": {"low": "50", "base": "25", "high": "45"}},
        HTTP_IF_MATCH='"2"',
    )
    assert bad.status_code == 400


def test_put_sam_segments(
    built: Built, analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    response = send(
        client_for(analyst),
        "put",
        url(built.estimate, "/sam-segments"),
        {
            "segments": [
                {
                    "dimension": "size_class",
                    "values": ["1-4", "5-9"],
                    "share": {"low": "40", "base": "55", "high": "70"},
                },
                {"dimension": "geography", "values": ["US-CA", "US-TX"]},
            ]
        },
    )
    assert response.status_code == 200, response.json()
    assert response.json()["revision"] == 2
    segments = {s.dimension: s for s in SamSegment.objects.filter(estimate=built.estimate)}
    assert segments["size_class"].values == ["1-4", "5-9"]
    share = segments["size_class"].share_assumption
    assert share is not None and share.key == "sam_share_size_class" and share.origin == "user"
    assert segments["geography"].share_assumption is None


def test_put_som_settings(
    built: Built, admin_user: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    response = send(
        client_for(admin_user),
        "put",
        url(built.estimate, "/som-settings"),
        {
            "horizon_years": 3,
            "share": {"low": "1", "base": "3", "high": "6"},
            "conversion_rate": {"low": "5", "base": "10", "high": "15"},
            "revenue_per_customer": {
                "low": "900",
                "base": "1200",
                "high": "1500",
                "currency": "USD",
            },
        },
    )
    assert response.status_code == 200, response.json()
    setting = SomSetting.objects.get(estimate=built.estimate)
    assert setting.horizon_years == 3
    assert setting.share_assumption is not None
    assert setting.conversion_assumption is not None
    revenue = setting.revenue_per_customer_assumption
    assert revenue is not None and revenue.currency == "USD"


def test_edits_need_a_completed_estimate(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    running = completed_estimate(analyst, status=EstimateStatus.RUNNING)
    response = send(
        client_for(analyst),
        "put",
        url(running.estimate, "/som-settings"),
        {"horizon_years": 5},
    )
    assert response.status_code == 409
