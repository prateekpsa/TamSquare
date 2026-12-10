"""World Bank official exchange rate (PA.NUS.FCRF) against a recorded response.

Recorded once with VCR_RECORD_MODE=once (cassette world_bank_fx.yaml); replayed offline.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.sources.connectors.base import SeriesQuery
from apps.sources.connectors.world_bank import EXCHANGE_RATE, country_for_currency, currency_of
from apps.sources.ingest import ingest, verify_fact
from apps.sources.tests.test_connectors import recorder

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("api_keys", "sources")]


def test_world_bank_exchange_rate_latest_year_not_after_target() -> None:
    with recorder.use_cassette("world_bank_fx.yaml"):
        result = ingest("world_bank", SeriesQuery("IN", year=2026, measures=(EXCHANGE_RATE,)))
    assert len(result.facts) == 1
    fact = result.facts[0]
    assert fact.unit == "ratio" and fact.currency is None and fact.tier == "A"
    assert fact.series_id == "PA.NUS.FCRF"
    assert "INR per USD, period average" in fact.label
    assert fact.period_end.year <= 2026
    assert Decimal(60) < fact.value < Decimal(120)  # rupees per dollar
    assert verify_fact(fact)


def test_currency_table() -> None:
    assert currency_of("IN") == "INR" and currency_of("UK") == "GBP"
    assert currency_of("FR") == "EUR" and currency_of("US-CA") == "USD"
    assert currency_of("ZZ") is None
    assert country_for_currency("EUR") == "DE" and country_for_currency("INR") == "IN"
