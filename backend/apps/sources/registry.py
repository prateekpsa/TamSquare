"""Connector registry by source slug."""

from __future__ import annotations

from apps.sources.connectors.adzuna import AdzunaConnector
from apps.sources.connectors.base import BaseConnector
from apps.sources.connectors.bea import BEAConnector
from apps.sources.connectors.bls import BLSConnector
from apps.sources.connectors.census_cbp import CensusCBPConnector
from apps.sources.connectors.census_econ import CensusEconConnector
from apps.sources.connectors.census_nonemployer import CensusNonemployerConnector
from apps.sources.connectors.companies_house import CompaniesHouseConnector
from apps.sources.connectors.comtrade import ComtradeConnector
from apps.sources.connectors.data_commons import DataCommonsConnector
from apps.sources.connectors.data_gov_in import DataGovInConnector
from apps.sources.connectors.eurostat import EurostatConnector
from apps.sources.connectors.gleif import GLEIFConnector
from apps.sources.connectors.ilostat import ILOSTATConnector
from apps.sources.connectors.mospi import MoSPIConnector
from apps.sources.connectors.oecd import OECDConnector
from apps.sources.connectors.openalex import OpenAlexConnector
from apps.sources.connectors.sec_edgar import SECEdgarConnector
from apps.sources.connectors.undata import UNdataConnector
from apps.sources.connectors.world_bank import WorldBankConnector

CONNECTORS: dict[str, type[BaseConnector]] = {
    cls.slug: cls
    for cls in (
        DataCommonsConnector,
        CensusCBPConnector,
        CensusEconConnector,
        CensusNonemployerConnector,
        BEAConnector,
        WorldBankConnector,
        MoSPIConnector,
        SECEdgarConnector,
        EurostatConnector,
        OECDConnector,
        ILOSTATConnector,
        UNdataConnector,
        AdzunaConnector,
        BLSConnector,
        CompaniesHouseConnector,
        ComtradeConnector,
        DataGovInConnector,
        GLEIFConnector,
        OpenAlexConnector,
    )
}


def get_connector(slug: str) -> BaseConnector:
    try:
        return CONNECTORS[slug]()
    except KeyError:
        raise KeyError(f"no connector registered for source {slug!r}") from None
