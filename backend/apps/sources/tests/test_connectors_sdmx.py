"""SDMX connectors (Eurostat, OECD, ILOSTAT, UNdata) against recorded responses, plus the
non-trivial parsing in sdmx_base (JSON-stat flat indices, series-keyed SDMX-JSON, codes).

None of these sources needs a key. Cassettes are recorded once against the live APIs:

    $env:VCR_RECORD_MODE='once'; uv run pytest apps/sources/tests/test_connectors_sdmx.py

CI replays with VCR_RECORD_MODE=none; a missing cassette skips its test.
"""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal

import pytest

from apps.sources import ingest as ingest_module
from apps.sources.connectors.base import BaseConnector, SeriesQuery
from apps.sources.connectors.eurostat import EurostatConnector
from apps.sources.connectors.ilostat import ILOSTATConnector
from apps.sources.connectors.oecd import OECDConnector
from apps.sources.connectors.sdmx_base import (
    activity_codes,
    fiscal_period,
    parse_jsonstat,
    parse_sdmx_json,
)
from apps.sources.connectors.undata import UNdataConnector
from apps.sources.ingest import IngestResult, ingest, verify_fact
from apps.sources.tests.test_connectors import CASSETTES, recorder
from apps.taxonomy.tests.links import link


@pytest.fixture
def million_scale(monkeypatch: pytest.MonkeyPatch) -> None:
    """SDMX sources publish money in millions (unit multiplier 6, Eurostat 'million euro').
    Until ingest.KNOWN_SCALES lists 10**6, add it here so verify_fact can re-check facts."""
    if Decimal(10**6) not in ingest_module.KNOWN_SCALES:
        monkeypatch.setattr(
            ingest_module, "KNOWN_SCALES", (*ingest_module.KNOWN_SCALES, Decimal(10**6))
        )


def _run(connector: BaseConnector, query: SeriesQuery) -> IngestResult:
    name = f"{connector.slug}.yaml"
    if os.environ.get("VCR_RECORD_MODE", "none") == "none" and not (CASSETTES / name).exists():
        pytest.skip(f"cassette {name} not recorded yet (record with VCR_RECORD_MODE=once)")
    with recorder.use_cassette(name):
        result = ingest(connector.slug, query, connector=connector)
    assert result.facts, f"{connector.slug} returned no facts"
    for fact in result.facts:
        assert fact.extraction_method == "api_field"
        assert fact.tier == "A"
        assert verify_fact(fact), f"{fact.label} does not match its snapshot"
        if fact.unit == "money":
            assert fact.currency and fact.price_basis == "nominal"
    return result


# --- recorded against the live APIs ---------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.usefixtures("sources", "million_scale")
def test_eurostat_sbs_nace_class() -> None:
    link("nace_r2_1", "10.11", "nace_r2", {"10.11": "exact"})  # Rev. 2.1 → the Rev. 2 class
    result = _run(EurostatConnector(), SeriesQuery("DE", "nace_r2_1", "10.11", 2023))
    by_measure = {f.series_id.split(":")[1]: f for f in result.facts}
    assert by_measure["ENT_NR"].unit == "count" and by_measure["ENT_NR"].value > 100
    turnover = by_measure["NETTUR_MEUR"]
    assert turnover.unit == "money" and turnover.currency == "EUR"
    assert turnover.value > Decimal(10**9)  # billions of euro, converted from million EUR
    assert "million EUR in source" in turnover.label
    assert {f.period_label for f in result.facts} == {"2023"}
    assert all(f.geography == "DE" for f in result.facts)


@pytest.mark.django_db
@pytest.mark.usefixtures("sources", "million_scale")
def test_oecd_sdbs_isic() -> None:
    result = _run(OECDConnector(), SeriesQuery("FR", "isic_r4", "6201", 2023))
    by_measure = {f.series_id.split(":")[1]: f for f in result.facts}
    assert by_measure["ENTR"].unit == "count"
    assert by_measure["EMPE"].unit == "persons"
    turnover = by_measure["TUTT"]
    assert turnover.currency == "EUR" and turnover.value > Decimal(10**9)
    # France publishes class 62.01 only up to 2020: the finest level with data wins, at its
    # latest year within the requested window (the label and period say which year).
    assert {f.period_label for f in result.facts} == {"2020"}
    assert all("ISIC Rev. 4 62.01" in f.label for f in result.facts)


@pytest.mark.django_db
@pytest.mark.usefixtures("sources", "million_scale")
def test_ilostat_employment_by_division() -> None:
    link("nace_r2_1", "62.10", "isic_r4", {"6201": "exact"})  # Rev. 2.1 62.10 → ISIC 6201
    result = _run(ILOSTATConnector(), SeriesQuery("FR", "nace_r2_1", "62.10"))
    (fact,) = result.facts
    assert fact.unit == "persons" and fact.currency is None
    assert fact.value > 100_000  # published in thousands, stored in persons
    assert "62" in fact.label and "thousands of persons in source" in fact.label


@pytest.mark.django_db
@pytest.mark.usefixtures("sources", "million_scale")
def test_undata_national_accounts() -> None:
    result = _run(UNdataConnector(), SeriesQuery("IN"))
    by_sto = {f.series_id.split(":")[1]: f for f in result.facts}
    gdp = by_sto["B1GQ"]
    assert gdp.currency == "INR" and gdp.value > Decimal(10**14)
    assert gdp.period_start.month == 4  # India reports on an April–March fiscal year
    assert by_sto["P31"].currency == "INR"
    assert by_sto["POP"].unit == "persons" and by_sto["POP"].value > 10**9


def test_missing_codes_and_geographies_give_no_refs() -> None:
    assert EurostatConnector().discover(SeriesQuery("US", "nace_r2_1", "10.11")) == []
    assert EurostatConnector().discover(SeriesQuery("DE", "naics_2022", "541940")) == []
    assert OECDConnector().discover(SeriesQuery("DE")) == []
    assert UNdataConnector().discover(SeriesQuery("WLD")) == []
    (ref,) = EurostatConnector().discover(SeriesQuery("GR", "isic_r4", "6201"))
    assert ("geo", "EL") in ref.params and ("nace_r2", "J620") in ref.params


# --- parsing ---------------------------------------------------------------------------------


def test_activity_codes() -> None:
    assert activity_codes("nace_r2", "10.11") == ["C1011", "C101", "C10"]
    assert (
        activity_codes("nace_r2_1", "10.11") == []
    )  # Rev. 2.1 is translated, never read as Rev. 2
    assert activity_codes("isic_r4", "6201") == ["J6201", "J620", "J62"]
    assert activity_codes("nic_2008", "62011") == ["J6201", "J620", "J62"]
    assert activity_codes("isic_r4", "K") == ["K"]
    assert activity_codes("naics_2022", "541940") == []


def test_jsonstat_flat_index_and_status() -> None:
    body = {
        "id": ["indic", "geo", "time"],
        "size": [2, 1, 2],
        "dimension": {
            "indic": {"category": {"index": {"A": 0, "B": 1}, "label": {"A": "a", "B": "b"}}},
            "geo": {"category": {"index": {"DE": 0}, "label": {"DE": "Germany"}}},
            "time": {"category": {"index": {"2022": 0, "2023": 1}}},
        },
        "value": {"1": 5, "2": 7.5},
        "status": {"2": "p"},
    }
    first, second = parse_jsonstat(body)
    assert (first.dims["indic"], first.period, first.value) == ("A", "2023", 5)
    assert (second.dims["indic"], second.period, second.attrs) == ("B", "2022", {"status": "p"})
    assert second.pointer == "/value/2"


def test_sdmx_json_series_keyed_message() -> None:
    body = {
        "data": {
            "structure": {
                "dimensions": {
                    "series": [{"id": "REF_AREA", "values": [{"id": "FRA", "name": "France"}]}],
                    "observation": [{"id": "TIME_PERIOD", "values": [{"id": "2021"}]}],
                },
                "attributes": {
                    "series": [{"id": "UNIT_MULT", "values": [{"id": "6"}]}],
                    "observation": [{"id": "OBS_STATUS", "values": [{"id": "P"}]}],
                },
            },
            "dataSets": [{"series": {"0": {"attributes": [0], "observations": {"0": [1.5, 0]}}}}],
        }
    }
    (obs,) = parse_sdmx_json(body)
    assert obs.dims == {"REF_AREA": "FRA"} and obs.period == "2021"
    assert obs.attrs == {"UNIT_MULT": "6", "OBS_STATUS": "P"}
    assert obs.pointer == "/data/dataSets/0/series/0/observations/0/0"


def test_fiscal_period() -> None:
    assert fiscal_period(2022, 4) == ("FY2022-23", date(2022, 4, 1), date(2023, 3, 31))
    assert fiscal_period(2023, 7) == ("FY2022-23", date(2022, 7, 1), date(2023, 6, 30))
    assert fiscal_period(2023, 1) == ("2023", date(2023, 1, 1), date(2023, 12, 31))
