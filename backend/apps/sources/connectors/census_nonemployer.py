"""Nonemployer Statistics: businesses without paid employees, and their receipts.

Published down to 5-digit NAICS; a 6-digit request falls back to its parent and the fact
label says so.
"""

from __future__ import annotations

from decimal import Decimal

from apps.sources.connectors.census_common import CensusConnector, Measure


class CensusNonemployerConnector(CensusConnector):
    slug = "census_nonemployer"
    dataset_path = "nonemp"
    dataset_title = "Nonemployer Statistics"
    human_url = "https://www.census.gov/programs-surveys/nonemployer-statistics/data.html"
    naics_variable_by_year = {2022: "NAICS2022", 2023: "NAICS2022"}
    measures = (
        Measure("NESTAB", "Nonemployer establishments", "count"),
        Measure("NRCPTOT", "Nonemployer receipts", "money", Decimal(1000), "USD"),
    )
    code_fallback_lengths = (5, 4, 3)
