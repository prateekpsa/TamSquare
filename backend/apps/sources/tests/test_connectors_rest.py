"""REST connectors (Phase 2): BLS, UN Comtrade, GLEIF, OpenAlex, Companies House, Census
Nonemployer against recorded responses; data.gov.in and Adzuna (no keys yet) against
hand-written responses shaped like the documented ones.

Cassettes are recorded once against the live APIs with real keys:

    $env:VCR_RECORD_MODE='once'; uv run pytest apps/sources/tests/test_connectors_rest.py

Keys are removed from recorded URLs, headers and POST bodies, and secret values are scrubbed
from response bodies. CI replays with VCR_RECORD_MODE=none, so no network is used.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
import pytest
import vcr

from apps.sources.connectors.adzuna import AdzunaConnector
from apps.sources.connectors.base import BaseConnector, MissingApiKey, SeriesQuery
from apps.sources.connectors.bls import BLSConnector
from apps.sources.connectors.census_nonemployer import CensusNonemployerConnector
from apps.sources.connectors.companies_house import CompaniesHouseConnector
from apps.sources.connectors.comtrade import ComtradeConnector
from apps.sources.connectors.data_gov_in import DataGovInConnector
from apps.sources.connectors.gleif import GLEIFConnector
from apps.sources.connectors.openalex import OpenAlexConnector
from apps.sources.ingest import IngestResult, ingest, verify_fact
from apps.sources.tests.test_connectors import CASSETTES, _scrub_response
from core.http import SourceHttpClient
from core.redaction import known_secret_values, reset_secret_cache
from core.storage import get_storage

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.usefixtures("api_keys", "sources", "rest_keys", "licence_blocks_lifted"),
]

recorder = vcr.VCR(
    cassette_library_dir=str(CASSETTES),
    record_mode=os.environ.get("VCR_RECORD_MODE", "none"),
    match_on=("method", "scheme", "host", "port", "path", "query"),
    filter_query_parameters=[
        "key",
        "UserID",
        "api_key",
        "api-key",
        "app_id",
        "app_key",
        "registrationkey",
        "subscription-key",
        "mailto",
    ],
    filter_headers=["User-Agent", "Ocp-Apim-Subscription-Key", "Authorization", "X-API-Key"],
    filter_post_data_parameters=["registrationkey"],
    before_record_response=_scrub_response,
    decode_compressed_response=True,
)

# Placeholders so connectors can build requests in CI; real keys (backend/.env) win locally.
_PLACEHOLDER_KEYS = {
    "BLS_API_KEY": "test-bls-key-0000",
    "COMTRADE_SUBSCRIPTION_KEY": "test-comtrade-key-0000",
    "OPENALEX_API_KEY": "test-openalex-key-0000",
    "COMPANIES_HOUSE_API_KEY": "test-companies-house-key-0000",
}
_FAKE_KEYS = {
    "DATA_GOV_IN_API_KEY": "fake-datagovin-key-1234",
    "ADZUNA_APP_ID": "fake-adzuna-appid-1234",
    "ADZUNA_APP_KEY": "fake-adzuna-appkey-1234",
}


@pytest.fixture
def rest_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in _PLACEHOLDER_KEYS.items():
        if not os.environ.get(name):
            monkeypatch.setenv(name, value)
    reset_secret_cache()


@pytest.fixture
def licence_blocks_lifted(db: None) -> None:
    """The seed disables Adzuna and UN Comtrade (no commercial licence). These tests check the
    connector mechanics against recorded or hand-written responses, not that policy
    (see test_licence_block.py)."""
    from apps.sources.models import DataSource

    DataSource.objects.filter(slug__in=("adzuna", "comtrade")).update(enabled=True)


@pytest.fixture
def fake_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keys for the sources whose real keys are not set; requests never leave the process."""
    for name, value in _FAKE_KEYS.items():
        monkeypatch.setenv(name, value)
    reset_secret_cache()


def _check(result: IngestResult) -> IngestResult:
    """Same checks as test_connectors._run: facts, verified pointers, no key stored."""
    assert result.facts, "no facts"
    storage = get_storage()
    secrets = [s.encode() for s in known_secret_values()]
    for fact in result.facts:
        assert fact.extraction_method == "api_field"
        assert verify_fact(fact), f"{fact.label} does not match its snapshot"
        stored = storage.get(fact.snapshot.storage_key)  # type: ignore[union-attr]
        assert not any(s in stored for s in secrets), "a key was stored in a snapshot"
        url = fact.snapshot.request_url_redacted  # type: ignore[union-attr]
        assert not any(s.decode() in url for s in secrets), "a key was stored in a URL"
        params = json.dumps(fact.snapshot.request_params)  # type: ignore[union-attr]
        assert not any(s.decode() in params for s in secrets), "a key was stored in params"
    return result


def _run(connector: BaseConnector, query: SeriesQuery, cassette: str | None = None) -> IngestResult:
    name = f"{cassette or connector.slug}.yaml"
    if os.environ.get("VCR_RECORD_MODE", "none") == "none" and not (CASSETTES / name).exists():
        pytest.skip(f"cassette {name} not recorded yet (record with VCR_RECORD_MODE=once)")
    with recorder.use_cassette(name):
        result = ingest(connector.slug, query, connector=connector)
    return _check(result)


def _mocked(
    connector_cls: type[BaseConnector],
    host: str,
    body: Any,
    seen: list[httpx.Request],
    status: int = 200,
) -> BaseConnector:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    client = SourceHttpClient(
        slug=connector_cls.slug,
        allowed_hosts=frozenset({host}),
        transport=httpx.MockTransport(handler),
    )
    return connector_cls(client=client)


# --- recorded against the live APIs ------------------------------------------------------


def test_bls_qcew() -> None:
    result = _run(BLSConnector(), SeriesQuery("US", "naics_2022", "541940", 2024))
    by_type = {f.series_id[8]: f for f in result.facts}  # ENUUS000<data type>...
    assert set(by_type) == {"1", "2", "3", "5"}
    assert by_type["2"].unit == "count" and by_type["2"].value > 30_000
    assert by_type["1"].unit == "persons"
    wages = by_type["3"]
    assert wages.currency == "USD" and wages.value > Decimal(10**10)  # $1,000s scaled to $
    assert all(f.period_label == "2024" and f.tier == "A" for f in result.facts)


def test_comtrade_trade_by_hs_code() -> None:
    result = _run(ComtradeConnector(), SeriesQuery("US", "hs_2022", "850760", 2023))
    flows = {f.series_id.rsplit("/", 1)[1]: f for f in result.facts}
    assert set(flows) == {"M", "X"}
    assert all(f.currency == "USD" and f.unit == "money" for f in result.facts)
    assert flows["M"].value > flows["X"].value > 0


def test_gleif_entity_count_by_country() -> None:
    result = _run(GLEIFConnector(), SeriesQuery("GB"))
    (fact,) = result.facts
    assert fact.tier == "B" and fact.unit == "count" and fact.value > 10_000


def test_gleif_child_entities() -> None:
    query = SeriesQuery("WLD", entity_id="HWUPKR0MPOU8FGXBT394", measures=("direct_children",))
    result = _run(GLEIFConnector(), query, cassette="gleif_children")
    assert [f.series_id for f in result.facts] == ["lei-records/direct-children"]


def test_openalex_works_by_year() -> None:
    query = SeriesQuery("WLD", year=2024, entity_id="solid-state battery")
    result = _run(OpenAlexConnector(), query)
    assert {f.period_label for f in result.facts} == {str(y) for y in range(2020, 2025)}
    assert all(f.tier == "C" and f.unit == "count" for f in result.facts)


def test_companies_house_active_companies_by_sic() -> None:
    result = _run(CompaniesHouseConnector(), SeriesQuery("GB", "uk_sic_2007", "75000"))
    (fact,) = result.facts
    assert fact.tier == "B" and fact.geography == "GB" and fact.value > 1_000


def test_census_nonemployer() -> None:
    query = SeriesQuery("US", "naics_2022", "541940", 2022)
    result = _run(CensusNonemployerConnector(), query)
    measures = {f.series_id.split(":")[0]: f for f in result.facts}
    assert measures["NESTAB"].unit == "count"
    assert measures["NRCPTOT"].currency == "USD"
    assert "parent of 541940" in measures["NESTAB"].label  # published at 5 digits only


# --- hand-written responses (keys not set) -----------------------------------------------

_DATA_GOV_IN_BODY = {
    "index_name": "9ef84268-d588-465a-a308-a864a43d0070",
    "title": "Current Daily Price of Various Commodities from Various Markets (Mandi)",
    "org": ["Ministry of Agriculture and Farmers Welfare"],
    "field": [
        {"id": "state", "name": "State", "type": "keyword"},
        {"id": "arrival_date", "name": "Arrival_Date", "type": "date"},
        {"id": "modal_price", "name": "Modal_Price", "type": "double"},
    ],
    "status": "ok",
    "message": "Resource detail",
    "total": 4,
    "count": 4,
    "limit": "500",
    "offset": "0",
    "records": [
        {"state": "Maharashtra", "district": "Pune", "market": "Pune", "commodity": "Onion",
         "variety": "Red", "arrival_date": "09/12/2026", "modal_price": "2150"},
        {"state": "Uttar Pradesh", "district": "Agra", "market": "Agra", "commodity": "Potato",
         "variety": "Desi", "arrival_date": "09/12/2026", "modal_price": 1180.5},
        {"state": "Kerala", "district": "Kollam", "market": "Kollam", "commodity": "Banana",
         "variety": "Nendra", "arrival_date": "09/12/2026", "modal_price": "NA"},
        {"state": "Atlantis", "district": "X", "market": "X", "commodity": "Rice",
         "variety": "Other", "arrival_date": "09/12/2026", "modal_price": "3000"},
    ],
}  # fmt: skip


@pytest.mark.usefixtures("fake_keys")
def test_data_gov_in_normalise() -> None:
    seen: list[httpx.Request] = []
    connector = _mocked(DataGovInConnector, "api.data.gov.in", _DATA_GOV_IN_BODY, seen)
    result = _check(ingest("data_gov_in", SeriesQuery("IN", entity_id="mandi_prices"), connector))
    assert seen[0].url.params["api-key"] == _FAKE_KEYS["DATA_GOV_IN_API_KEY"]
    facts = {f.geography: f for f in result.facts}
    assert set(facts) == {"IN-MH", "IN-UP"}  # "NA" price and unknown state skipped
    assert facts["IN-UP"].value == Decimal("1180.5") and facts["IN-UP"].currency == "INR"
    assert facts["IN-MH"].period_label == "2026-12-09"
    assert all(f.tier == "A" for f in result.facts)


@pytest.mark.usefixtures("fake_keys")
def test_data_gov_in_state_filter_and_unknown_resource() -> None:
    connector = DataGovInConnector()
    (ref,) = connector.discover(SeriesQuery("IN-MH", entity_id="mandi_prices"))
    assert ("filters[state.keyword]", "Maharashtra") in ref.params
    assert connector.discover(SeriesQuery("IN", entity_id="not-a-resource")) == []


_COMPANIES_HOUSE_BODY = {
    "etag": "0f1e2d3c",
    "kind": "search#advanced-search",
    "hits": 5820,
    "top_hit": {"company_name": "EXAMPLE VETS LTD", "company_number": "01234567",
                "company_status": "active", "sic_codes": ["75000"]},
    "items": [{"company_name": "EXAMPLE VETS LTD", "company_number": "01234567",
               "company_status": "active", "sic_codes": ["75000"]}],
}  # fmt: skip


def test_companies_house_normalise() -> None:
    seen: list[httpx.Request] = []
    connector = _mocked(
        CompaniesHouseConnector,
        "api.company-information.service.gov.uk",
        _COMPANIES_HOUSE_BODY,
        seen,
    )
    result = _check(ingest("companies_house", SeriesQuery("GB", "uk_sic_2007", "75000"), connector))
    (fact,) = result.facts
    assert fact.value == 5820 and fact.unit == "count" and fact.tier == "B"
    assert seen[0].headers["Authorization"].startswith("Basic ")
    assert seen[0].url.params["sic_codes"] == "75000"


def test_companies_house_no_matches_is_empty() -> None:
    seen: list[httpx.Request] = []
    connector = _mocked(
        CompaniesHouseConnector, "api.company-information.service.gov.uk", {}, seen, status=404
    )
    result = ingest("companies_house", SeriesQuery("GB", "uk_sic_2007", "12345"), connector)
    assert result.facts == [] and result.snapshots == 0


_ADZUNA_BODY = {
    "__CLASS__": "Adzuna::API::Response::JobSearchResults",
    "count": 1342,
    "mean": 41235.67,
    "results": [
        {"__CLASS__": "Adzuna::API::Response::Job", "id": "4321", "title": "Practice Manager",
         "location": {"display_name": "Leeds, West Yorkshire"}, "salary_min": 38000,
         "salary_max": 42000, "salary_is_predicted": "0", "created": "2026-12-08T10:00:00Z"},
    ],
}  # fmt: skip


@pytest.mark.usefixtures("fake_keys")
def test_adzuna_normalise() -> None:
    seen: list[httpx.Request] = []
    connector = _mocked(AdzunaConnector, "api.adzuna.com", _ADZUNA_BODY, seen)
    query = SeriesQuery("GB", entity_id="veterinary practice manager")
    result = _check(ingest("adzuna", query, connector))
    by_unit = {f.unit: f for f in result.facts}
    assert by_unit["count"].value == 1342
    assert by_unit["money"].value == Decimal("41235.67") and by_unit["money"].currency == "GBP"
    assert all(f.tier == "C" for f in result.facts)
    params = seen[0].url.params
    assert params["app_id"] == _FAKE_KEYS["ADZUNA_APP_ID"]
    assert params["what_phrase"] == "veterinary practice manager"
    assert seen[0].url.path == "/v1/api/jobs/gb/search/1"


@pytest.mark.parametrize(
    ("connector_cls", "query", "unset"),
    [
        (DataGovInConnector, SeriesQuery("IN", entity_id="mandi_prices"), "DATA_GOV_IN_API_KEY"),
        (AdzunaConnector, SeriesQuery("GB", entity_id="data engineer"), "ADZUNA_APP_ID"),
        (AdzunaConnector, SeriesQuery("GB", entity_id="data engineer"), "ADZUNA_APP_KEY"),
        (
            CompaniesHouseConnector,
            SeriesQuery("GB", "uk_sic_2007", "75000"),
            "COMPANIES_HOUSE_API_KEY",
        ),
    ],
)
@pytest.mark.usefixtures("fake_keys")
def test_missing_api_key(
    monkeypatch: pytest.MonkeyPatch,
    connector_cls: Callable[..., BaseConnector],
    query: SeriesQuery,
    unset: str,
) -> None:
    monkeypatch.delenv(unset, raising=False)

    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request may be sent without a key")

    client = SourceHttpClient(
        slug="test", allowed_hosts=frozenset(), transport=httpx.MockTransport(refuse)
    )
    connector = connector_cls(client=client)
    with pytest.raises(MissingApiKey) as excinfo:
        ingest(connector.slug, query, connector)
    assert unset in str(excinfo.value)
