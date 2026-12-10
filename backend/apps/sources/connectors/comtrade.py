"""UN Comtrade+ (comtradeapi.un.org): annual goods trade by HS code, reporter and flow.

Values are `primaryValue` in current US dollars (imports CIF, exports FOB, as reported),
against partner World (code 0), all customs procedures and all modes of transport.
The subscription key travels in the Ocp-Apim-Subscription-Key header only.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

from apps.sources.connectors.base import (
    BaseConnector,
    ConnectorError,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    annual_period,
    json_pointer,
)

API_URL = "https://comtradeapi.un.org/data/v1/get/C/A/HS"
HUMAN_URL = "https://comtradeplus.un.org/TradeFlow"
FLOWS = {"imports": "M", "exports": "X"}
FLOW_NAMES = {"M": "Imports", "X": "Exports"}

# ISO 3166-1 alpha-2 → Comtrade reporter code (Comtrade reference Reporters.json, current
# non-group entries). Comtrade's codes differ from M49 for a few reporters (USA 842,
# France 251, India 699, Switzerland 757, Norway 579).
REPORTER_CODES: dict[str, int] = {
    "AD": 20, "AE": 784, "AF": 4, "AG": 28, "AI": 660, "AL": 8, "AM": 51, "AO": 24, "AR": 32,
    "AT": 40, "AU": 36, "AW": 533, "AZ": 31, "BA": 70, "BB": 52, "BD": 50, "BE": 56, "BF": 854,
    "BG": 100, "BH": 48, "BI": 108, "BJ": 204, "BL": 652, "BM": 60, "BN": 96, "BO": 68,
    "BQ": 535, "BR": 76, "BS": 44, "BT": 64, "BW": 72, "BY": 112, "BZ": 84, "CA": 124,
    "CD": 180, "CF": 140, "CG": 178, "CH": 757, "CI": 384, "CK": 184, "CL": 152, "CM": 120,
    "CN": 156, "CO": 170, "CR": 188, "CU": 192, "CV": 132, "CW": 531, "CY": 196, "CZ": 203,
    "DE": 276, "DJ": 262, "DK": 208, "DM": 212, "DO": 214, "DZ": 12, "EC": 218, "EE": 233,
    "EG": 818, "ER": 232, "ES": 724, "ET": 231, "FI": 246, "FJ": 242, "FK": 238, "FM": 583,
    "FO": 234, "FR": 251, "GA": 266, "GB": 826, "GD": 308, "GE": 268, "GH": 288, "GI": 292,
    "GL": 304, "GM": 270, "GN": 324, "GQ": 226, "GR": 300, "GT": 320, "GW": 624, "GY": 328,
    "HK": 344, "HN": 340, "HR": 191, "HT": 332, "HU": 348, "ID": 360, "IE": 372, "IL": 376,
    "IN": 699, "IQ": 368, "IR": 364, "IS": 352, "IT": 380, "JM": 388, "JO": 400, "JP": 392,
    "KE": 404, "KG": 417, "KH": 116, "KI": 296, "KM": 174, "KN": 659, "KP": 408, "KR": 410,
    "KW": 414, "KY": 136, "KZ": 398, "LA": 418, "LB": 422, "LC": 662, "LK": 144, "LR": 430,
    "LS": 426, "LT": 440, "LU": 442, "LV": 428, "LY": 434, "MA": 504, "MD": 498, "ME": 499,
    "MG": 450, "MH": 584, "MK": 807, "ML": 466, "MM": 104, "MN": 496, "MO": 446, "MP": 580,
    "MQ": 474, "MR": 478, "MS": 500, "MT": 470, "MU": 480, "MV": 462, "MW": 454, "MX": 484,
    "MY": 458, "MZ": 508, "NA": 516, "NC": 540, "NE": 562, "NG": 566, "NI": 558, "NL": 528,
    "NO": 579, "NP": 524, "NR": 520, "NU": 570, "NZ": 554, "OM": 512, "PA": 591, "PE": 604,
    "PF": 258, "PG": 598, "PH": 608, "PK": 586, "PL": 616, "PM": 666, "PS": 275, "PT": 620,
    "PW": 585, "PY": 600, "QA": 634, "RO": 642, "RS": 688, "RU": 643, "RW": 646, "SA": 682,
    "SB": 90, "SC": 690, "SD": 729, "SE": 752, "SG": 702, "SH": 654, "SI": 705, "SK": 703,
    "SL": 694, "SM": 674, "SN": 686, "SO": 706, "SR": 740, "SS": 728, "ST": 678, "SV": 222,
    "SX": 534, "SY": 760, "SZ": 748, "TC": 796, "TD": 148, "TG": 768, "TH": 764, "TJ": 762,
    "TK": 772, "TL": 626, "TM": 795, "TN": 788, "TO": 776, "TR": 792, "TT": 780, "TV": 798,
    "TZ": 834, "UA": 804, "UG": 800, "US": 842, "UY": 858, "UZ": 860, "VA": 336, "VC": 670,
    "VE": 862, "VG": 92, "VN": 704, "VU": 548, "WF": 876, "WS": 882, "YE": 887, "ZA": 710,
    "ZM": 894, "ZW": 716,
}  # fmt: skip


class ComtradeConnector(BaseConnector):
    slug = "comtrade"
    default_tier = "A"

    @staticmethod
    def latest_year() -> int:
        return date.today().year - 2  # most reporters complete a year about 18 months later

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        if query.industry_system not in (None, "hs_2022") or not query.industry_code:
            return []
        code = query.industry_code.replace(".", "")
        reporter = REPORTER_CODES.get(query.geography)
        if reporter is None or not code.isdigit() or len(code) not in (2, 4, 6):
            return []
        flows = [FLOWS[m] for m in (query.measures or ("imports", "exports")) if m in FLOWS]
        if not flows:
            return []
        year = query.year or self.latest_year()
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id=f"C/A/HS/{reporter}/{code}",
                dataset_title="UN Comtrade annual goods trade (HS)",
                url=API_URL,
                params=(
                    ("reporterCode", str(reporter)),
                    ("period", str(year)),
                    ("partnerCode", "0"),
                    ("partner2Code", "0"),
                    ("cmdCode", code),
                    ("flowCode", ",".join(flows)),
                    ("customsCode", "C00"),
                    ("motCode", "0"),
                    ("includeDesc", "true"),
                ),
                geography=query.geography,
                period_label=str(year),
                industry_system="hs_2022",
                industry_code=code,
                human_url=HUMAN_URL,
                extra=(("year", year),),
            )
        ]

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        key = self.api_key() or ""
        raw = self._get(ref, headers={"Ocp-Apim-Subscription-Key": key})
        self._expect(raw, 200)
        error = json.loads(raw.content).get("error")
        if error:
            raise ConnectorError(f"comtrade: {str(error)[:300]}")
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        rows: list[dict[str, Any]] = body.get("data") or []
        drafts: list[FactDraft] = []
        for i, row in enumerate(rows):
            value = row.get("primaryValue")
            flow = row.get("flowCode")
            if value is None or flow not in FLOW_NAMES:
                continue
            if row.get("partnerCode") != 0 or row.get("freqCode") != "A":
                continue
            year = int(row["refYear"])
            period, start, end = annual_period(year)
            code = str(row.get("cmdCode", ""))
            basis = "CIF" if flow == "M" else "FOB"
            drafts.append(
                FactDraft(
                    label=(
                        f"{FLOW_NAMES[flow]} of HS {code} {row.get('cmdDesc', '')}".rstrip()
                        + f", {row.get('reporterDesc', raw.ref.geography)} from/to World, "
                        f"{year} (US$, {basis} as reported)"
                    ),
                    value=Decimal(str(value)),
                    unit="money",
                    currency="USD",
                    price_basis="nominal",
                    period_label=period,
                    period_start=start,
                    period_end=end,
                    geography=raw.ref.geography,
                    series_id=f"HS/{row.get('reporterCode')}/{code}/{flow}",
                    extraction_path=json_pointer("data", i, "primaryValue"),
                    source_url=raw.ref.human_url,
                    industry_system="hs_2022",
                    industry_code=code,
                    notes={
                        "classification": row.get("classificationCode"),
                        "is_reported": row.get("isReported"),
                    },
                )
            )
        return drafts
