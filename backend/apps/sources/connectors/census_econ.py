"""Economic Census (every 5 years): establishments and sales/receipts by 2022 NAICS code."""

from __future__ import annotations

from decimal import Decimal

from apps.sources.connectors.census_common import CensusConnector, Measure


class CensusEconConnector(CensusConnector):
    slug = "census_econ"
    dataset_path = "ecnbasic"
    dataset_title = "Economic Census, Core Business Statistics"
    human_url = "https://www.census.gov/programs-surveys/economic-census/data/tables.html"
    naics_variable_by_year = {2022: "NAICS2022"}
    measures = (
        Measure("ESTAB", "Establishments (employer)", "count"),
        Measure("RCPTOT", "Sales, value of shipments, or revenue", "money", Decimal(1000), "USD"),
        Measure("EMP", "Paid employees", "persons"),
        Measure("PAYANN", "Annual payroll", "money", Decimal(1000), "USD"),
    )
