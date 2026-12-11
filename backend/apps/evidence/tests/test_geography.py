"""The geography a market-size figure covers comes from the page, never from the request."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from apps.agent.llm.schemas import ExtractedFigure
from apps.estimates.models import Estimate
from apps.evidence import geography
from apps.evidence.pipeline import EvidenceRequest, gather_evidence
from apps.evidence.tests.conftest import MockWeb, extraction, figure
from tests.factories import EstimateFactory

GLOBAL_QUOTE = "The global POS software market was valued at USD 9.90 billion in 2025."
UK_QUOTE = "The UK coffee shop market was valued at USD 5.10 billion in 2025."
GLOBAL_PAGE = (
    f"<html><body><article><p>{GLOBAL_QUOTE}</p>"
    "<p>CAGR of 10.1% from 2026 to 2033.</p></article></body></html>"
)
UK_PAGE = (
    f"<html><body><article><p>{UK_QUOTE}</p>"
    "<p>The market will grow at a CAGR of 4.0% from 2026 to 2030.</p></article></body></html>"
)


def _figure(**overrides: Any) -> ExtractedFigure:
    raw = figure(
        value_text="USD 9.90 billion", figure_type="market_size", scope="POS software market",
        quote=GLOBAL_QUOTE, geography=None,
    )  # fmt: skip
    return ExtractedFigure.model_validate({**raw, **overrides})


@pytest.mark.parametrize(
    ("overrides", "scope", "code"),
    [
        ({"geography_scope": "worldwide", "geography": "WLD"}, "worldwide", "WLD"),
        ({"geography_scope": "unspecified"}, "unspecified", "UNSPEC"),
        ({"geography_scope": "region", "geography_name": "Europe"}, "region", "REGION"),
        # The quote says global, whatever country the model reported.
        ({"geography_scope": "country", "geography": "US"}, "worldwide", "WLD"),
        # A country without a code cannot be matched.
        ({"geography_scope": "country", "quote": UK_QUOTE}, "unspecified", "UNSPEC"),
        ({"geography_scope": "country", "geography": "UK", "quote": UK_QUOTE}, "country", "GB"),
        # extract_figures.v2 replies carry no scope: the code decides.
        ({"geography": "IN", "quote": UK_QUOTE}, "country", "IN"),
        ({"geography": None, "quote": UK_QUOTE}, "unspecified", "UNSPEC"),
    ],
)
def test_resolve(overrides: dict[str, Any], scope: str, code: str) -> None:
    resolved = geography.resolve(_figure(**overrides))
    assert (resolved.scope, resolved.code) == (scope, code)


def test_matching_and_reasons() -> None:
    assert geography.matches_target("GB", "UK") and geography.matches_target("us", "US")
    assert not geography.matches_target("WLD", "US") and not geography.matches_target(None, "US")
    assert geography.mismatch_reason("US", "US") == ""
    assert "worldwide, not US" in geography.mismatch_reason("WLD", "US")
    assert "no geography stated" in geography.mismatch_reason("UNSPEC", "US")


def test_meta_round_trips_through_extraction_path() -> None:
    meta = geography.FigureMeta("worldwide", "global", "revenue", "USD")
    assert geography.decode_meta(meta.encode()) == meta
    assert geography.decode_meta(None) is None and geography.decode_meta("$.data[0]") is None


@pytest.mark.parametrize(
    ("metric", "kept"),
    [("revenue", "revenue"), ("retail sales", "retail sales"), ("market was valued at", None),
     ("market size", None), ("is projected to reach", None), (None, None)],
)  # fmt: skip
def test_the_wording_around_a_number_is_not_a_metric(metric: str | None, kept: str | None) -> None:
    fig = _figure(metric=metric)
    assert geography.meta_for(fig, geography.resolve(fig)).metric == kept


def test_legacy_fact_whose_quote_says_global_is_worldwide() -> None:
    legacy = SimpleNamespace(geography="US", quote=GLOBAL_QUOTE, extraction_path=None)
    assert geography.effective_geography(legacy) == "WLD"
    assert "global" in geography.fact_mismatch(legacy, "US") or "worldwide" in (
        geography.fact_mismatch(legacy, "US")
    )
    kept = SimpleNamespace(geography="GB", quote=UK_QUOTE, extraction_path=None)
    assert geography.effective_geography(kept) == "GB"


def _gather(
    mock_web: MockWeb,
    fake_llm: Any,
    page: str,
    figures: list[dict[str, Any]],
    geo: str,
    types: tuple[str, ...] = ("market_size", "growth_rate"),
) -> list[Any]:
    mock_web.add_page("https://www.example-research.com/report", page)
    fake_llm.add("evidence_queries.v1", {"queries": ["market size"]})
    fake_llm.add("extract_figures.v3", extraction(*figures, is_published_report=True))
    estimate: Estimate = EstimateFactory.create(target_year=2026)
    return gather_evidence(
        estimate=estimate,
        requests=[EvidenceRequest("market size", types, geo, 2026)],
        fetcher=mock_web.fetcher(),
    )


@pytest.mark.django_db
def test_global_page_is_not_stored_as_the_requested_country(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    size = figure(
        value_text="USD 9.90 billion", figure_type="market_size", scope="POS software market",
        quote=GLOBAL_QUOTE, geography=None, geography_scope="unspecified",
    )  # fmt: skip
    cagr = figure(
        value_text="10.1%", unit="percent", currency=None, figure_type="growth_rate",
        scope="CAGR of POS software market", period="2026 to 2033", geography=None,
        quote="CAGR of 10.1% from 2026 to 2033.",
    )  # fmt: skip
    facts = _gather(mock_web, fake_llm, GLOBAL_PAGE, [size, cagr], "US")
    assert {f.geography for f in facts} == {"UNSPEC"}  # never "US", the geography searched for
    stored = next(f for f in facts if f.unit == "money")
    assert geography.decode_meta(stored.extraction_path) == geography.FigureMeta(
        geography_scope="unspecified", currency="USD"
    )


@pytest.mark.django_db
def test_model_claiming_a_country_for_a_global_quote_is_overruled(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    size = figure(
        value_text="USD 9.90 billion", figure_type="market_size", scope="POS software market",
        quote=GLOBAL_QUOTE, geography="US", geography_scope="country", metric="revenue",
    )  # fmt: skip
    (fact,) = _gather(mock_web, fake_llm, GLOBAL_PAGE, [size], "US")
    assert fact.geography == "WLD"
    meta = geography.decode_meta(fact.extraction_path)
    assert meta and (meta.geography_scope, meta.metric) == ("worldwide", "revenue")


@pytest.mark.django_db
def test_country_page_keeps_its_geography_and_the_growth_rate_follows(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    size = figure(
        value_text="USD 5.10 billion", figure_type="market_size", scope="coffee shop market",
        quote=UK_QUOTE, geography="GB", geography_scope="country", metric="revenue",
    )  # fmt: skip
    cagr = figure(
        value_text="4.0%", unit="percent", currency=None, figure_type="growth_rate",
        scope="CAGR of the coffee shop market", period="2026 to 2030", geography=None,
        quote="The market will grow at a CAGR of 4.0% from 2026 to 2030.",
    )  # fmt: skip
    facts = _gather(mock_web, fake_llm, UK_PAGE, [size, cagr], "UK")
    assert {f.geography for f in facts} == {"GB"}  # the growth rate takes the market's geography
    assert geography.matches_target(facts[0].geography, "UK")


@pytest.mark.django_db
def test_price_figures_keep_the_requested_geography(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    quote = "The Standard plan costs $189 per month per clinic in 2026, billed annually."
    price = figure(geography=None, quote=quote)
    page = f"<html><body><p>{quote}</p></body></html>"
    (fact,) = _gather(mock_web, fake_llm, page, [price], "IN", ("price",))
    assert fact.geography == "IN" and fact.extraction_path is None
