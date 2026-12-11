"""Agent graph with a fake LLM, fake connectors/evidence and an in-memory checkpointer.

The calculation pipeline, events, citation validator and narrative storage are the real ones.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver

from apps.accounts.models import User
from apps.agent import graph, tasks
from apps.agent.nodes import deps
from apps.calc.lineage import verify_lineage
from apps.estimates import services
from apps.estimates.models import CodeMapping, Estimate, EstimateEvent, EstimateStep
from apps.ledger.models import Fact
from apps.sources.connectors.base import ConnectorError, SeriesQuery
from apps.sources.models import DataSource
from apps.taxonomy.models import ClassificationSystem, IndustryCode
from tests.factories import EstimateFactory, FactFactory

pytestmark = pytest.mark.django_db

SPEC = {
    "product": "Veterinary practice-management software",
    "buyer_type": "b2b",
    "buyer_description": "Veterinary clinics",
    "geographies": ["US"],
    "target_year": 2026,
    "currency": "USD",
    "search_terms": ["veterinary services"],
}

ASSUMPTIONS = [
    {"key": "annual_spend_us", "label": "Annual software spend per clinic", "unit": "money",
     "currency": "USD", "low": "2400", "base": "4800", "high": "9600",
     "rationale": "Vendor list prices of USD 200–800 a month."},
    {"key": "adoption_share_us", "label": "Clinics using PM software", "unit": "percent",
     "low": "70", "base": "85", "high": "95", "rationale": "Most clinics run PM software."},
    {"key": "buyer_spend_share_us", "label": "Software share of receipts", "unit": "percent",
     "low": "0.15", "base": "0.3", "high": "0.5", "rationale": "Small IT share of revenue."},
    {"key": "scope_adjustment_us", "label": "Scope match of the published figure",
     "unit": "percent", "low": "80", "base": "90", "high": "100",
     "rationale": "The published figure covers all veterinary software."},
    {"key": "made_up_key", "label": "Not requested", "unit": "percent",
     "low": "1", "base": "2", "high": "3", "rationale": "This key was never requested."},
]  # fmt: skip


@pytest.fixture
def saver() -> Iterator[MemorySaver]:
    memory = MemorySaver()
    graph.use_checkpointer(memory)
    yield memory
    graph.use_checkpointer(None)


@pytest.fixture
def vet_code(db: None) -> IndustryCode:
    system, _ = ClassificationSystem.objects.get_or_create(
        slug="naics_2022",
        defaults={"name": "NAICS 2022", "version": "2022", "source_url": "https://example.org"},
    )
    code, _ = IndustryCode.objects.get_or_create(
        system=system, code="541940", defaults={"title": "Veterinary Services", "level": 6}
    )
    return code


def _fact(slug: str, **kwargs: Any) -> Fact:
    fact: Fact = FactFactory.create(source=DataSource.objects.get(slug=slug), **kwargs)
    return fact


@pytest.fixture
def world(
    sources: None, vet_code: IndustryCode, monkeypatch: pytest.MonkeyPatch, saver: MemorySaver
) -> dict[str, Any]:
    """Official facts for US 541940, web evidence, and call counters."""
    calls: dict[str, Any] = {"ingest": [], "evidence": []}
    facts = {
        "census_cbp": [
            _fact("census_cbp", label="Establishments, NAICS 541940 Veterinary services, 2023",
                  unit="count", value=Decimal(34512), industry_code=vet_code)
        ],
        "census_econ": [
            _fact("census_econ", label="Sales, value of shipments, or revenue, NAICS 541940, 2022",
                  unit="money", currency="USD", value=Decimal(50_000_000_000),
                  period_label="2022", period_start=date(2022, 1, 1),
                  period_end=date(2022, 12, 31), industry_code=vet_code)
        ],
    }  # fmt: skip
    market_size = _fact(
        "published_research",
        label="Veterinary software market, US, 2026",
        unit="money",
        currency="USD",
        value=Decimal(900_000_000),
        period_label="2026",  # the target year: other years need the report's growth rate
        period_start=date(2026, 1, 1),
        period_end=date(2026, 12, 31),
        tier="D",
        extraction_method="quoted_text",
        quote="The US veterinary software market reached USD 900 million in 2026.",
    )

    def ingest(slug: str, query: SeriesQuery) -> list[Fact]:
        calls["ingest"].append(slug)
        if slug == "bea":
            raise ConnectorError("bea: service unavailable")
        return list(world_state["facts"].get(slug, []))

    def evidence(*, estimate: Estimate, requests: list[dict[str, Any]], max_pages: int) -> list:
        calls["evidence"].append(requests[0]["figure_types"])
        return [market_size] if "market_size" in requests[0]["figure_types"] else []

    world_state: dict[str, Any] = {"facts": facts, "calls": calls, "market_size": market_size}
    monkeypatch.setattr(deps, "available_connectors", lambda: {"census_cbp", "census_econ", "bea"})
    monkeypatch.setattr(deps, "ingest_series", ingest)
    monkeypatch.setattr(deps, "gather_evidence", evidence)
    return world_state


def _llm_replies(fake_llm: Any) -> None:
    fake_llm.add("parse_question.v2", {"is_market_question": True, "spec": SPEC})
    fake_llm.add(
        "map_codes.v3",
        {
            "geography": "US",
            "choices": [
                {"system": "naics_2022", "code": "541940", "confidence": "0.9", "is_niche": False},
                {"system": "naics_2022", "code": "999999", "confidence": "0.8", "is_niche": False},
            ],
        },
    )
    fake_llm.add(
        "plan_methods.v1",
        {
            "methods": [
                {"method": "bottom_up", "formula_id": "bottom_up.v1"},
                {"method": "top_down", "formula_id": "top_down.v1"},
                {"method": "top_down", "formula_id": "invented.v9"},
            ]
        },
    )
    fake_llm.add("propose_assumptions.v3", {"assumptions": ASSUMPTIONS})
    fake_llm.add(
        "write_report.v1",
        {"paragraphs": ["About 5 vendors serve {{result:TAM.base}} of demand."]},
        {
            "paragraphs": [
                "The base TAM for 2026 is {{result:TAM.base}} ({{result:TAM.low}} to "
                "{{result:TAM.high}}), assuming {{assumption:annual_spend_us.base}} per clinic."
            ]
        },
    )


def _estimate(analyst: User) -> Estimate:
    estimate: Estimate = EstimateFactory.create(
        created_by=analyst,
        question="TAM for veterinary practice-management software in the US, 2026",
    )
    return estimate


def _steps(estimate: Estimate) -> dict[str, str]:
    return {s.step: s.status for s in EstimateStep.objects.filter(estimate=estimate)}


def test_success_path(world: dict[str, Any], fake_llm: Any, analyst: User) -> None:
    _llm_replies(fake_llm)
    estimate = _estimate(analyst)

    tasks.run_graph(str(estimate.pk))
    estimate.refresh_from_db()
    assert estimate.status == "awaiting_confirmation"
    assert EstimateEvent.objects.filter(estimate=estimate, event_type="codes_proposed").exists()
    # The code outside the search candidates was rejected.
    codes = list(CodeMapping.objects.values_list("industry_code__code", flat=True))
    assert codes == ["541940"]
    detail = EstimateStep.objects.get(estimate=estimate, step="map_codes").detail
    assert detail["geographies"]["US"]["rejected"] == [
        {"system": "naics_2022", "code": "999999", "role": "buyer"}
    ]

    tasks.run_graph(str(estimate.pk), auto_confirm=True)
    estimate.refresh_from_db()
    assert estimate.status == "completed", _steps(estimate)
    assert set(_steps(estimate).values()) == {"succeeded"}
    # One failing source (bea) was recorded and the run continued.
    fetch = EstimateStep.objects.get(estimate=estimate, step="fetch_official").detail
    assert [f["source"] for f in fetch["failures"]] == ["bea"]
    # Only requested assumptions were created.
    keys = set(estimate.assumptions.values_list("key", flat=True))
    assert keys == {
        "annual_spend_us", "adoption_share_us", "buyer_spend_share_us", "scope_adjustment_us"
    }  # fmt: skip
    tam = estimate.results.get(revision=estimate.current_revision, measure="TAM")
    assert Decimal(100_000_000) < tam.value_base < Decimal(200_000_000)
    methods = {r.method: r for r in estimate.method_runs.filter(revision=estimate.current_revision)}
    assert set(methods) == {"bottom_up", "top_down", "published"}
    assert methods["published"].weight == 0  # tier D never sets the central value
    assert verify_lineage(estimate, estimate.current_revision).ok
    narrative = estimate.narratives.get(revision=estimate.current_revision)
    assert "{{result:TAM.base}}" in narrative.template_text  # second draft (first had a digit)
    write = EstimateStep.objects.get(estimate=estimate, step="write_report").detail
    assert write["attempts"] == 2 and not write["template_fallback"]


def test_not_a_market_question(world: dict[str, Any], fake_llm: Any, analyst: User) -> None:
    fake_llm.add("parse_question.v2", {"is_market_question": False, "reason": "A poem request."})
    estimate = _estimate(analyst)
    tasks.run_graph(str(estimate.pk), auto_confirm=True)
    estimate.refresh_from_db()
    assert (estimate.status, estimate.error_code) == ("failed", "unprocessable_question")
    assert _steps(estimate) == {"parse_question": "failed"}


def test_insufficient_data_tier_d_only(world: dict[str, Any], fake_llm: Any, analyst: User) -> None:
    _llm_replies(fake_llm)
    world["facts"].clear()  # no official data: only the tier D published figure remains
    estimate = _estimate(analyst)
    tasks.run_graph(str(estimate.pk), auto_confirm=True)
    estimate.refresh_from_db()
    assert (estimate.status, estimate.error_code) == ("failed", "insufficient_data")
    assert _steps(estimate)["triangulate_and_grade"] == "failed"
    assert not estimate.results.exists()


def test_cancellation_between_steps(
    world: dict[str, Any], fake_llm: Any, analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    _llm_replies(fake_llm)
    estimate = _estimate(analyst)

    def cancel_during_fetch(slug: str, query: SeriesQuery) -> list[Fact]:
        services.cancel_estimate(estimate=Estimate.objects.get(pk=estimate.pk), user=analyst)
        return []

    tasks.run_graph(str(estimate.pk))
    monkeypatch.setattr(deps, "ingest_series", cancel_during_fetch)
    tasks.run_graph(str(estimate.pk), auto_confirm=True)
    estimate.refresh_from_db()
    assert estimate.status == "cancelled"
    steps = _steps(estimate)
    assert steps["fetch_official"] == "skipped"
    assert "gather_evidence" not in steps and not estimate.results.exists()


def test_resume_after_interrupt_from_checkpoint(
    world: dict[str, Any], fake_llm: Any, analyst: User, saver: MemorySaver
) -> None:
    _llm_replies(fake_llm)
    estimate = _estimate(analyst)
    tasks.run_graph(str(estimate.pk))
    config = {
        "configurable": {"thread_id": Estimate.objects.get(pk=estimate.pk).langgraph_thread_id}
    }
    assert graph.build_graph(saver).get_state(config).next == ("await_confirmation",)

    # The user confirms through the service (as the API does); a fresh graph resumes.
    services.confirm_codes(
        estimate=Estimate.objects.get(pk=estimate.pk),
        user=analyst,
        mappings=[{"geography": "US", "system": "naics_2022", "code": "541940", "is_niche": False}],
    )
    tasks.resume_graph(str(estimate.pk))
    estimate.refresh_from_db()
    assert estimate.status == "completed"
    parse_calls = [c for c in fake_llm.calls if c.prompt_id == "parse_question.v2"]
    assert len(parse_calls) == 1  # earlier steps were not redone
    assert EstimateStep.objects.filter(estimate=estimate, step="parse_question").count() == 1


def test_raw_total_method_without_share_is_dropped() -> None:
    from apps.agent.nodes.calculate import build_method_plan

    drafts = [
        {"method": m, "formula_id": f"{m}.v1", "geography": "US", "facts": {role: ["f1"]},
         "slots": [{"key": key, "role": share, "required": False}]}
        for m, role, key, share in (
            ("trade_flow", "production", "trade_share_us", "product_share"),
            ("published", "published_value", "scope_adjustment_us", "scope_adjustment"),
            ("supply_side", "supplier_revenue", "supplier_share_us", "product_share"),
        )
    ]  # fmt: skip
    plan, notes = build_method_plan(drafts, {"supplier_share_us"}, ["US"])
    assert [m["method"] for m in plan["methods"]] == ["supply_side"]
    assert any("trade_flow US: dropped, no HS-coded import or export" in n for n in notes)
    assert any("published US: dropped, no scope_adjustment" in n for n in notes)


def test_parent_and_child_code_keeps_only_child(
    vet_code: IndustryCode, fake_llm: Any, analyst: User
) -> None:
    from apps.agent.llm.schemas import MarketSpec
    from apps.agent.nodes import map_codes
    from apps.taxonomy.services import CodeMatch

    parent = IndustryCode.objects.create(
        system=vet_code.system, code="54194", title="Veterinary Services", level=5
    )
    fake_llm.add(
        "map_codes.v3",
        {
            "geography": "US",
            "choices": [
                {"system": "naics_2022", "code": "54194", "confidence": "0.9", "is_niche": False},
                {"system": "naics_2022", "code": "541940", "confidence": "0.8", "is_niche": False},
            ],
        },
    )
    matches = [
        CodeMatch(parent, Decimal("0.9"), "text"),
        CodeMatch(vet_code, Decimal("0.8"), "text"),
    ]
    found = map_codes.Candidates(buyer=matches, seller=[])
    accepted, rejected, _ = map_codes._rank(
        _estimate(analyst), MarketSpec.model_validate(SPEC), "US", "naics_2022", found
    )
    assert [c.code for c in accepted] == ["541940"]
    assert rejected[0]["code"] == "54194"
    assert map_codes.most_specific(["54194", "541940", "513210"]) == {"541940", "513210"}
