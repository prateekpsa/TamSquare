"""County Business Patterns: establishments, employment and payroll by NAICS code.

CBP 2021–2023 are published with 2017 NAICS codes only: the API's `NAICS2017` is the sole
industry variable for those years (checked against api.census.gov/data/<year>/cbp/variables
on 2026-12-11; CBP 2024 is not yet on the API). Facts are therefore labelled `naics_2017`.
Most 6-digit codes (541940 among them) are the same in NAICS 2022; there is no naics_2017
taxonomy or 2017→2022 concordance loaded yet, so these facts carry no IndustryCode link.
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
