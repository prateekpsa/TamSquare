"""Official download locations for classification systems and concordances (checked 2026-12-10)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RawFile:
    name: str  # file name under data/taxonomy/raw/
    url: str
    licence: str


RAW_FILES: tuple[RawFile, ...] = (
    RawFile(
        "naics_2022_codes.xlsx",
        "https://www.census.gov/naics/2022NAICS/2-6%20digit_2022_Codes.xlsx",
        "Public domain (U.S. Census Bureau)",
    ),
    RawFile(
        "naics_2022_descriptions.xlsx",
        "https://www.census.gov/naics/2022NAICS/2022_NAICS_Descriptions.xlsx",
        "Public domain (U.S. Census Bureau)",
    ),
    RawFile(
        "naics_2022_to_isic_4.xlsx",
        "https://www.census.gov/naics/concordances/2022_NAICS_to_ISIC_Rev_4.xlsx",
        "Public domain (U.S. Census Bureau)",
    ),
    RawFile(
        "isic_rev4_structure.txt",
        "https://unstats.un.org/unsd/classifications/Econ/Download/In%20Text/"
        "ISIC_Rev_4_english_structure.Txt",
        "United Nations Statistics Division; reuse with attribution",
    ),
    RawFile(
        "nace_r2_1.tsv",
        "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/codelist/ESTAT/NACE_R2_1"
        "?format=TSV&lang=en",
        "Eurostat; reuse with attribution (Commission Decision 2011/833/EU)",
    ),
    RawFile(
        "uk_sic_2007_structure.xlsx",
        "https://www.ons.gov.uk/file?uri=/methodology/classificationsandstandards/"
        "ukstandardindustrialclassificationofeconomicactivities/uksic2007/"
        "publisheduksicsummaryofstructureworksheet.xlsx",
        "Office for National Statistics; Open Government Licence v3.0",
    ),
    RawFile(
        "hs_2022.json",
        "https://comtradeapi.un.org/files/v1/app/reference/H6.json",
        "HS nomenclature © World Customs Organization; via UN Comtrade reference files "
        "(licence to verify before redistribution)",
    ),
)

ALLOWED_HOSTS = frozenset(
    {"www.census.gov", "unstats.un.org", "ec.europa.eu", "www.ons.gov.uk", "comtradeapi.un.org"}
)

SYSTEMS: dict[str, dict[str, str]] = {
    "naics_2022": {
        "name": "North American Industry Classification System",
        "version": "2022",
        "source_url": "https://www.census.gov/naics/",
    },
    "isic_r4": {
        "name": "International Standard Industrial Classification of All Economic Activities",
        "version": "Rev. 4",
        "source_url": "https://unstats.un.org/unsd/classifications/Econ/isic",
    },
    "nic_2008": {
        "name": "National Industrial Classification (India)",
        "version": "2008",
        "source_url": "https://www.mospi.gov.in/national-industrial-classification",
    },
    "nace_r2_1": {
        "name": "Statistical classification of economic activities in the European Community",
        "version": "Rev. 2.1",
        "source_url": "https://ec.europa.eu/eurostat/web/nace",
    },
    "uk_sic_2007": {
        "name": "UK Standard Industrial Classification of Economic Activities",
        "version": "2007",
        "source_url": "https://www.ons.gov.uk/methodology/classificationsandstandards/"
        "ukstandardindustrialclassificationofeconomicactivities/uksic2007",
    },
    "hs_2022": {
        "name": "Harmonized Commodity Description and Coding System",
        "version": "2022",
        "source_url": "https://www.wcoomd.org/en/topics/nomenclature/instrument-and-tools/"
        "hs-nomenclature-2022-edition.aspx",
    },
}
