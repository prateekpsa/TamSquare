"""Connector citations (cite / cite_fact) and how they reach users: fact API and exports."""

from __future__ import annotations

import io
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.estimates.tests.helpers import completed_estimate
from apps.exports.builders import collect
from apps.exports.builders.prov_json import build_prov
from apps.exports.builders.xlsx import build_xlsx
from apps.ledger.models import Fact, PublishedReport
from apps.sources.connectors.base import SeriesQuery
from apps.sources.connectors.census_common import CENSUS_API_NOTICE
from apps.sources.connectors.citations import cite_fact
from apps.sources.models import Dataset, DataSource
from apps.sources.registry import CONNECTORS, get_connector
from tests.factories import DataSourceFactory, FactFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]

RETRIEVED = datetime(2026, 12, 11, 9, 30, tzinfo=UTC)
ACCESSED = "accessed 2026-12-11"


def _fact(slug: str, dataset_id: str, title: str, series_id: str, **fields: Any) -> Fact:
    source = DataSource.objects.get(slug=slug)
    dataset, _ = Dataset.objects.get_or_create(
        source=source, external_id=dataset_id, defaults={"title": title, "frequency": "A"}
    )
    fact: Fact = FactFactory.create(
        source=source, dataset=dataset, series_id=series_id, retrieved_at=RETRIEVED, **fields
    )
    return fact


# (slug, dataset id, dataset title, series id, fact fields, text the citation must contain)
FACT_CASES: list[tuple[str, str, str, str, dict[str, Any], list[str]]] = [
    (
        "census_cbp", "cbp/2023", "County Business Patterns 2023", "ESTAB:NAICS2017=541940",
        {"source_url": "https://www.census.gov/programs-surveys/cbp/data/datasets.html"},
        ["U.S. Census Bureau.", "County Business Patterns 2023.",
         "https://api.census.gov/data/2023/cbp", "variable ESTAB",
         "NAICS2017 code 541940 (2017 NAICS)", "reference year 2023", CENSUS_API_NOTICE],
    ),
    (
        "census_econ", "ecnbasic/2022", "Economic Census, Core Business Statistics 2022",
        "RCPTOT:NAICS2022=541940", {"period_label": "2022"},
        ["Economic Census, Core Business Statistics 2022", "variable RCPTOT",
         "NAICS2022 code 541940 (2022 NAICS)", CENSUS_API_NOTICE],
    ),
    (
        "census_nonemployer", "nonemp/2022", "Nonemployer Statistics 2022",
        "NRCPTOT:NAICS2022=54194", {"period_label": "2022"},
        ["Nonemployer Statistics 2022", "variable NRCPTOT", "NAICS2022 code 54194",
         CENSUS_API_NOTICE],
    ),
    (
        "bea", "GDPbyIndustry/1", "GDP by Industry: Value Added by Industry",
        "GDPbyIndustry/1:54", {"source_url": "https://apps.bea.gov/iTable/?reqid=1603"},
        ["U.S. Bureau of Economic Analysis.", "TableID 1", "BEA industry code 54",
         "year 2023", "Source: U.S. Bureau of Economic Analysis"],
    ),
    (
        "world_bank", "WDI/NY.GDP.MKTP.CD", "World Development Indicators: GDP (current US$)",
        "NY.GDP.MKTP.CD", {"geography": "IN"},
        ["The World Bank.", "World Development Indicators: GDP (current US$) [NY.GDP.MKTP.CD]",
         "country IN", "Licence: CC BY 4.0"],
    ),
    (
        "data_commons", "v2/observation", "Data Commons observations",
        "Count_Person@USCensusPEP_Annual_Population",
        {"source_url": "https://www.census.gov/programs-surveys/popest.html"},
        ["Data Commons (Google).", "statistical variable Count_Person",
         "Data Commons import USCensusPEP_Annual_Population",
         "Available at https://www.census.gov/programs-surveys/popest.html"],
    ),
    (
        "mospi", "asi/getASIData", "Annual Survey of Industries",
        "ASI:Gross Value Added:NIC2008=26", {"geography": "IN", "period_label": "2022-23"},
        ["Ministry of Statistics and Programme Implementation", "Annual Survey of Industries.",
         "indicator Gross Value Added", "NIC 2008 code 26", "year 2022-23",
         "Government Open Data License - India"],
    ),
    (
        "sec_edgar", "companyconcept/us-gaap/Revenues", "XBRL company concept us-gaap:Revenues",
        "CIK0000320193:Revenues",
        {"label": "Apple Inc. revenue (us-gaap:Revenues), fiscal year ending 2024-09-28",
         "period_label": "FY2024", "geography": "WLD",
         "source_url": "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/"},
        ["U.S. Securities and Exchange Commission, EDGAR.", "Apple Inc. revenue",
         "CIK 0000320193", "us-gaap:Revenues", "Form 10-K", "000032019324000123"],
    ),
]  # fmt: skip


@pytest.mark.parametrize(
    ("slug", "dataset_id", "title", "series_id", "fields", "expected"),
    FACT_CASES,
    ids=[c[0] for c in FACT_CASES],
)
def test_fact_citation_is_source_specific(
    slug: str,
    dataset_id: str,
    title: str,
    series_id: str,
    fields: dict[str, Any],
    expected: list[str],
) -> None:
    fact = _fact(slug, dataset_id, title, series_id, **fields)
    citation = cite_fact(fact)
    for text in expected:
        assert text in citation.text, f"{text!r} missing from: {citation.text}"
    assert ACCESSED in citation.text
    assert citation.url == fact.source_url
    assert f"Available at {fact.source_url}" in citation.text
    assert fact.source.licence_name in citation.text
    assert citation.text == get_connector(slug).cite_fact(fact).text


# A ref-level citation for each Phase 1 connector, from discover() (no network).
REF_CASES: list[tuple[str, SeriesQuery, list[str]]] = [
    ("census_cbp", SeriesQuery("US", "naics_2022", "541940", 2023),
     ["County Business Patterns 2023", "NAICS2017 code 541940 (2017 NAICS)",
      "variables ESTAB, EMP, PAYANN", CENSUS_API_NOTICE]),
    ("census_econ", SeriesQuery("US", "naics_2022", "541940", 2022),
     ["NAICS2022 code 541940 (2022 NAICS)", CENSUS_API_NOTICE]),
    ("census_nonemployer", SeriesQuery("US", "naics_2022", "541940", 2022),
     ["Nonemployer Statistics 2022", CENSUS_API_NOTICE]),
    ("bea", SeriesQuery("US", "naics_2022", "54", 2023), ["BEA industry code 54", "year 2023"]),
    ("world_bank", SeriesQuery("IN"), ["[NY.GDP.MKTP.CD]", "country IN"]),
    ("data_commons", SeriesQuery("US"), ["place country/USA", "Data Commons (Google)"]),
    ("mospi", SeriesQuery("IN", "nic_2008", "26"), ["NIC 2008 code 26"]),
    ("sec_edgar", SeriesQuery("WLD", entity_id="320193"), ["CIK 0000320193"]),
]  # fmt: skip


@pytest.mark.parametrize(("slug", "query", "expected"), REF_CASES, ids=[c[0] for c in REF_CASES])
def test_series_citation_before_fetching(
    slug: str, query: SeriesQuery, expected: list[str]
) -> None:
    connector = get_connector(slug)
    refs = connector.discover(query)
    assert refs
    citation = connector.cite(refs[0], accessed=date(2026, 12, 11))
    for text in expected:
        assert text in citation.text, f"{text!r} missing from: {citation.text}"
    assert connector.source.publisher in citation.text and ACCESSED in citation.text
    assert citation.url == refs[0].human_url
    assert "key=" not in citation.text  # endpoint parameters (and keys) are never cited


@pytest.mark.parametrize("slug", sorted(CONNECTORS))
def test_every_connector_cites_a_fact_with_attribution_and_licence(slug: str) -> None:
    fact = _fact(slug, "some/dataset", "Some dataset", "SERIES.1")
    citation = cite_fact(fact)
    source = fact.source
    assert 0 <= citation.text.find(source.publisher) < 20  # the publisher leads
    assert source.licence_name in citation.text
    if source.attribution_text:
        assert source.attribution_text.rstrip(".") in citation.text
    assert ACCESSED in citation.text and citation.url == fact.source_url


def test_census_notice_is_kept_even_if_the_attribution_text_loses_it() -> None:
    DataSource.objects.filter(slug="census_cbp").update(attribution_text="Source: Census")
    fact = _fact("census_cbp", "cbp/2023", "County Business Patterns 2023", "EMP:NAICS2017=54")
    text = cite_fact(fact).text
    assert "Source: Census." in text and CENSUS_API_NOTICE in text


def test_report_figure_is_cited_by_its_report() -> None:
    source = DataSource.objects.get(slug="published_research")
    report = PublishedReport.objects.create(
        publisher="Example Research",
        title="Pet care market outlook",
        publication_date=date(2025, 3, 1),
        url="https://research.example.org/pet-care",
        method_disclosed=False,
    )
    fact = FactFactory.create(
        source=source,
        report=report,
        snapshot=None,
        extraction_method="quoted_text",
        extraction_path=None,
        quote="The market was $1.2bn in 2024.",
        page_ref="p. 4",
        tier="D",
        source_url=report.url,
        retrieved_at=RETRIEVED,
    )
    citation = cite_fact(fact)
    assert citation.text.startswith("Example Research. Pet care market outlook (2025-03-01; p. 4).")
    assert "method not disclosed" in citation.text and ACCESSED in citation.text
    assert citation.url == report.url


def test_fact_without_a_connector_or_with_an_odd_series_id_still_gets_a_citation() -> None:
    plain = FactFactory.create(source=DataSourceFactory.create(publisher="Plain Publisher"))
    text = cite_fact(plain).text
    assert text.startswith("Plain Publisher.") and plain.label in text
    assert "Licence: Public domain" in text

    odd = _fact("mospi", "asi/getASIData", "Annual Survey of Industries", "ASI:no-code")
    text = cite_fact(odd).text  # MoSPI cannot parse it: falls back, never raises
    assert text.startswith("Ministry of Statistics") and odd.label in text


# --- wiring: the citation reaches users ---------------------------------------------------------


def test_fact_api_returns_the_citation(
    viewer: User, client_for: Callable[[User | None], APIClient]
) -> None:
    fact = _fact("census_cbp", "cbp/2023", "County Business Patterns 2023", "ESTAB:NAICS2017=1")
    body = client_for(viewer).get(f"/api/v1/facts/{fact.pk}").json()
    assert body["citation"] == {"text": cite_fact(fact).text, "url": fact.source_url}
    assert CENSUS_API_NOTICE in body["citation"]["text"]


def test_exports_carry_each_facts_citation(analyst: User) -> None:
    built = completed_estimate(analyst)
    census = _fact("census_cbp", "cbp/2023", "County Business Patterns 2023", "ESTAB:NAICS2017=2")
    Fact.objects.filter(pk=built.fact.pk).update(
        source=census.source, dataset=census.dataset, series_id=census.series_id
    )
    data = collect(built.estimate, 1)
    expected = {str(f.pk): cite_fact(f).text for f in data.facts}
    assert any(CENSUS_API_NOTICE in text for text in expected.values())

    ws = load_workbook(io.BytesIO(build_xlsx(data)))["Sources"]
    header = [c.value for c in ws[1]]
    assert header[-1] == "Citation" and header[11] == "Source URL"
    rows = {r[0].value: r[-1].value for r in ws.iter_rows(min_row=2)}
    assert rows == expected

    entities = build_prov(data)["entity"]
    assert {k: entities[f"tam:fact/{k}"]["tam:citation"] for k in expected} == expected
