"""Connector registry by source slug."""

from __future__ import annotations

from apps.sources.connectors.base import BaseConnector
from apps.sources.connectors.bea import BEAConnector
from apps.sources.connectors.census_cbp import CensusCBPConnector
from apps.sources.connectors.census_econ import CensusEconConnector
from apps.sources.connectors.census_nonemployer import CensusNonemployerConnector
from apps.sources.connectors.data_commons import DataCommonsConnector
from apps.sources.connectors.mospi import MoSPIConnector
from apps.sources.connectors.sec_edgar import SECEdgarConnector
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
    )
}


def get_connector(slug: str) -> BaseConnector:
    try:
        return CONNECTORS[slug]()
    except KeyError:
        raise KeyError(f"no connector registered for source {slug!r}") from None
