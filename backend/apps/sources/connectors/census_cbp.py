"""County Business Patterns: establishments, employment and payroll by NAICS code.

CBP 2017–2023 are published with 2017 NAICS codes (`NAICS2017`); most 6-digit codes are the
same in NAICS 2022, and the fact records the vintage in its series ID.
"""

from __future__ import annotations

from decimal import Decimal

from apps.sources.connectors.census_common import CensusConnector, Measure


class CensusCBPConnector(CensusConnector):
    slug = "census_cbp"
    dataset_path = "cbp"
    dataset_title = "County Business Patterns"
    human_url = "https://www.census.gov/programs-surveys/cbp/data/datasets.html"
    naics_variable_by_year = {2021: "NAICS2017", 2022: "NAICS2017", 2023: "NAICS2017"}
    measures = (
        Measure("ESTAB", "Establishments", "count"),
        Measure("EMP", "Paid employees (mid-March)", "persons"),
        Measure("PAYANN", "Annual payroll", "money", Decimal(1000), "USD"),
    )
