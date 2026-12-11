"""Connector-level behaviour of the response cache: ingest, snapshots and dedupe as on live."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from django.core.cache import cache

from apps.sources.connectors.base import SeriesQuery
from apps.sources.connectors.data_gov_in import DataGovInConnector
from apps.sources.ingest import ingest, verify_fact
from apps.sources.models import RawSnapshot
from apps.sources.tests.test_connectors_rest import _DATA_GOV_IN_BODY
from core.http import SourceHttpClient
from core.redaction import reset_secret_cache

pytestmark = pytest.mark.django_db

KEY = "fake-datagovin-key-1234"


@pytest.fixture(autouse=True)
def _setup(monkeypatch: pytest.MonkeyPatch, settings: Any, sources: None) -> None:
    cache.clear()
    settings.SOURCE_RESPONSE_CACHE_TTL_SECONDS = 3600
    settings.SOURCE_RESPONSE_CACHE_BYPASS = False
    monkeypatch.setenv("DATA_GOV_IN_API_KEY", KEY)
    reset_secret_cache()


def _connector(seen: list[httpx.Request]) -> DataGovInConnector:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_DATA_GOV_IN_BODY)

    client = SourceHttpClient(
        slug="data_gov_in",
        allowed_hosts=frozenset({"api.data.gov.in"}),
        transport=httpx.MockTransport(handler),
        cache_responses=True,
    )
    return DataGovInConnector(client=client)


def test_cached_ingest_matches_live_and_dedupes_snapshots() -> None:
    seen: list[httpx.Request] = []
    connector = _connector(seen)
    query = SeriesQuery("IN", entity_id="mandi_prices")
    live = ingest("data_gov_in", query, connector)
    snapshots = RawSnapshot.objects.count()
    cached = ingest("data_gov_in", query, connector)
    assert len(seen) == 1  # the second ingest never reached the network
    assert RawSnapshot.objects.count() == snapshots  # same sha, so the snapshot is reused
    assert {(f.geography, f.value) for f in cached.facts} == {
        (f.geography, f.value) for f in live.facts
    }
    assert all(verify_fact(f) for f in cached.facts)
    assert KEY not in "".join(s.request_url_redacted for s in RawSnapshot.objects.all())


def test_bypass_refetches_but_still_dedupes() -> None:
    seen: list[httpx.Request] = []
    connector = _connector(seen)
    query = SeriesQuery("IN", entity_id="mandi_prices")
    ingest("data_gov_in", query, connector)
    count = RawSnapshot.objects.count()
    connector.client.cache_responses = False  # same effect as TTL 0 for this client
    ingest("data_gov_in", query, connector)
    assert len(seen) == 2
    assert RawSnapshot.objects.count() == count
