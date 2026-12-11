"""Official download locations for classification systems and concordances (2026-12-10/11)."""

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
    # --- Correspondence tables (checked 2026-12-11) ---
    RawFile(
        "nace_r2_1_to_nace_r2.tsv",
        "https://showvoc.op.europa.eu/semanticturkey/it.uniroma2.art.semanticturkey/"
        "st-core-services/Download/getFile?fileName=NACE_Rev.2.1_NACE_Rev.2_%20"
        "CorrespondenceTable.tsv&ctx_project=ESTAT_Statistical_Classification_of_Economic_"
        "Activities_in_the_European_Community_Rev._2.1._%28NACE_2.1%29",
        "Eurostat (ShowVoc download of the NACE Rev. 2.1 – NACE Rev. 2 correspondence table); "
        "reuse with attribution (Commission Decision 2011/833/EU)",
    ),
    RawFile(
        "nace_r2_to_isic_4.txt",
        "https://unstats.un.org/unsd/classifications/Econ/tables/ISIC/NACE2_ISIC4/NACE2_ISIC4.txt",
        "United Nations Statistics Division; reuse with attribution",
    ),
    RawFile(
        "hs_2022_to_hs_2017.xlsx",
        "https://unstats.un.org/unsd/classifications/Econ/tables/"
        "HS2022toHS2017ConversionAndCorrelationTables.xlsx",
        "United Nations Statistics Division; reuse with attribution (HS codes only, no text)",
    ),
    RawFile(
        "cpc_2_1_to_hs_2017.csv",
        "https://unstats.un.org/unsd/classifications/Econ/tables/CPC/CPCv21_HS2017/CPC21-HS2017.csv",
        "United Nations Statistics Division; reuse with attribution",
    ),
    RawFile(
        "cpc_2_1_to_isic_4.txt",
        "https://unstats.un.org/unsd/classifications/Econ/tables/CPC/CPCv21_ISIC4/cpc21-isic4.txt",
        "United Nations Statistics Division; reuse with attribution",
    ),
    RawFile(
        "nic_2008.pdf",
        "https://www.mospi.gov.in/sites/default/files/main_menu/national_industrial_classification/"
        "nic_2008_17apr09.pdf",
        "Ministry of Statistics and Programme Implementation (Government of India); the MoSPI "
        "website policy allows free reproduction after permission is requested by e-mail "
        "(permission not yet obtained: verify before redistribution)",
    ),
)

ALLOWED_HOSTS = frozenset(
    {
        "www.census.gov",
        "unstats.un.org",
        "ec.europa.eu",
        "showvoc.op.europa.eu",
        "www.ons.gov.uk",
        "comtradeapi.un.org",
        "www.mospi.gov.in",
    }
)

_UNSD_TABLES = "https://unstats.un.org/unsd/classifications/Econ/tables/"

# Where each concordance file comes from (stored on CodeConcordance.source_url). Chained tables
# point at the first official table of the chain; data/taxonomy/README.md lists the whole chain.
CONCORDANCE_SOURCES: dict[str, str] = {
    "naics_2022__isic_r4": "https://www.census.gov/naics/concordances/2022_NAICS_to_ISIC_Rev_4.xlsx",
    "isic_r4__naics_2022": "https://www.census.gov/naics/concordances/2022_NAICS_to_ISIC_Rev_4.xlsx",
    "nace_r2_1__nace_r2": "https://ec.europa.eu/eurostat/web/nace/correspondence-tables",
    "nace_r2__nace_r2_1": "https://ec.europa.eu/eurostat/web/nace/correspondence-tables",
    "nace_r2_1__isic_r4": "https://ec.europa.eu/eurostat/web/nace/correspondence-tables",
    "isic_r4__nace_r2_1": "https://ec.europa.eu/eurostat/web/nace/correspondence-tables",
    "uk_sic_2007__nace_r2_1": "https://ec.europa.eu/eurostat/web/nace/correspondence-tables",
    "nace_r2_1__uk_sic_2007": "https://ec.europa.eu/eurostat/web/nace/correspondence-tables",
    "uk_sic_2007__isic_r4": _UNSD_TABLES + "ISIC/NACE2_ISIC4/NACE2_ISIC4.txt",
    "isic_r4__uk_sic_2007": _UNSD_TABLES + "ISIC/NACE2_ISIC4/NACE2_ISIC4.txt",
    "hs_2022__isic_r4": _UNSD_TABLES + "HS2022toHS2017ConversionAndCorrelationTables.xlsx",
    "isic_r4__hs_2022": _UNSD_TABLES + "HS2022toHS2017ConversionAndCorrelationTables.xlsx",
}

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
    "nace_r2": {
        "name": "Statistical classification of economic activities in the European Community",
        "version": "Rev. 2",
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
