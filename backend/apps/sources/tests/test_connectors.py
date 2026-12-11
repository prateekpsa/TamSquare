"""Connector round trips against recorded responses (VCR cassettes).

Cassettes are recorded once against the live APIs with real keys:

    $env:VCR_RECORD_MODE='once'; uv run pytest apps/sources/tests/test_connectors.py

Keys are removed from recorded URLs and headers, and secret values are scrubbed from bodies
(BEA echoes the UserID back). CI replays with VCR_RECORD_MODE=none, so no network is used.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
import vcr

from apps.sources.connectors.base import SeriesQuery
from apps.sources.connectors.census_common import CENSUS_API_NOTICE
from apps.sources.connectors.citations import cite_fact
from apps.sources.ingest import DisabledSource, IngestResult, ingest, verify_fact
from apps.sources.models import DataSource
from core.redaction import known_secret_values, redact_bytes
from core.storage import get_storage

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("api_keys", "sources")]

CASSETTES = Path(__file__).parent / "cassettes"


def _scrub_response(response: dict[str, Any]) -> dict[str, Any]:
    body = response.get("body", {})
    if isinstance(body.get("string"), bytes):
        body["string"] = redact_bytes(body["string"])
    return response


recorder = vcr.VCR(
    cassette_library_dir=str(CASSETTES),
    record_mode=os.environ.get("VCR_RECORD_MODE", "none"),
    match_on=("method", "scheme", "host", "port", "path", "query"),
    filter_query_parameters=["key", "UserID", "api_key"],
    filter_headers=["User-Agent", "Ocp-Apim-Subscription-Key", "Authorization", "X-API-Key"],
    before_record_response=_scrub_response,
    decode_compressed_response=True,
)


def _run(slug: str, query: SeriesQuery) -> IngestResult:
    with recorder.use_cassette(f"{slug}.yaml"):
        result = ingest(slug, query)
    assert result.facts, f"{slug} returned no facts"
    storage = get_storage()
    secrets = [s.encode() for s in known_secret_values()]
    for fact in result.facts:
        assert fact.extraction_method == "api_field"
        assert verify_fact(fact), f"{fact.label} does not match its snapshot"
        stored = storage.get(fact.snapshot.storage_key)  # type: ignore[union-attr]
        assert not any(s in stored for s in secrets), "a key was stored in a snapshot"
        url = fact.snapshot.request_url_redacted  # type: ignore[union-attr]
        assert not any(s.decode() in url for s in secrets), "a key was stored in a URL"
        citation = cite_fact(fact)
        assert fact.source.publisher in citation.text and citation.url == fact.source_url
        assert not any(s.decode() in citation.text for s in secrets)
    assert result.citations, "ingest returned no series citation"
    assert all(fact.source.publisher in c.text for c in result.citations)
    return result


def test_census_cbp() -> None:
    result = _run("census_cbp", SeriesQuery("US", "naics_2022", "541940", 2023))
    labels = {f.series_id.split(":")[0]: f for f in result.facts}
    assert labels["ESTAB"].value > 30_000
    assert labels["PAYANN"].unit == "money" and labels["PAYANN"].currency == "USD"
    # CBP 2023 is published in 2017 NAICS only: the label says so, and no naics_2022 code link.
    assert all("2017 NAICS 541940" in f.label and f.industry_code is None for f in result.facts)
    assert labels["ESTAB"].series_id == "ESTAB:NAICS2017=541940"
    assert CENSUS_API_NOTICE in result.citations[0].text
    assert "NAICS2017 code 541940 (2017 NAICS)" in cite_fact(labels["ESTAB"]).text


def test_census_economic_census() -> None:
    result = _run("census_econ", SeriesQuery("US", "naics_2022", "541940", 2022))
    assert any(f.series_id.startswith("RCPTOT:") for f in result.facts)


def test_bea_gdp_by_industry() -> None:
    result = _run("bea", SeriesQuery("US", "naics_2022", "54"))
    assert all(f.currency == "USD" for f in result.facts)


def test_world_bank() -> None:
    result = _run("world_bank", SeriesQuery("IN"))
    assert {f.geography for f in result.facts} == {"IN"}


def test_data_commons() -> None:
    result = _run("data_commons", SeriesQuery("US"))
    assert any(f.unit == "persons" for f in result.facts)


def test_mospi_asi() -> None:
    result = _run("mospi", SeriesQuery("IN", "nic_2008", "26"))
    money = [f for f in result.facts if f.unit == "money"]
    assert money and all(f.currency == "INR" for f in money)


def test_sec_edgar_company_revenue() -> None:
    result = _run("sec_edgar", SeriesQuery("WLD", entity_id="320193"))
    assert all(f.tier == "B" and f.currency == "USD" for f in result.facts)


def test_disabled_source_is_refused() -> None:
    DataSource.objects.filter(slug="world_bank").update(enabled=False)
    with pytest.raises(DisabledSource):
        ingest("world_bank", SeriesQuery("IN"))
