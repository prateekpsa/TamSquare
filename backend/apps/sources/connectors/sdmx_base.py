"""Shared code for the SDMX sources: Eurostat, OECD, ILOSTAT and UNdata (architecture.md §4.4).

Responses are parsed here directly instead of through the `sdmx1` library: every fact must carry
an RFC 6901 pointer to its value inside the stored response, which sdmx1's model objects do not
expose, and sdmx1 does not read SDMX-JSON 2.0 (what ILOSTAT and UNdata return). Two formats:

- SDMX-JSON data messages, versions 1.0 (`data.structure`) and 2.0 (`data.structures[0]`).
  Requests ask for `dimensionAtObservation=AllDimensions`, so a value sits at
  `/data/dataSets/0/observations/<i:j:...>/0`; series-keyed messages are read as well.
- JSON-stat 2.0 (Eurostat's dissemination API): values at `/value/<flat index>`.

Industry codes: Eurostat (NACE Rev. 2) and OECD (ISIC Rev. 4) write activity codes as section
letter + digits (`C1011`, `C101`, `C10`); NACE Rev. 2 and ISIC Rev. 4 share sections and
divisions, so one division → section table serves both.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from apps.sources.connectors.base import (
    BaseConnector,
    ConnectorError,
    FactDraft,
    RawResponse,
    SeriesRef,
    annual_period,
    json_pointer,
)

# Statuses that mean "no data for this query" rather than a broken request.
NO_DATA_STATUSES = frozenset({404})

# ISO 3166-1 alpha-2 → (alpha-3, national currency). The currency is what SDMX "XDC"
# (national currency) means for that country; euro-area members report restated euro series.
COUNTRIES: dict[str, tuple[str, str]] = {
    "AT": ("AUT", "EUR"), "BE": ("BEL", "EUR"), "BG": ("BGR", "EUR"), "HR": ("HRV", "EUR"),
    "CY": ("CYP", "EUR"), "CZ": ("CZE", "CZK"), "DK": ("DNK", "DKK"), "EE": ("EST", "EUR"),
    "FI": ("FIN", "EUR"), "FR": ("FRA", "EUR"), "DE": ("DEU", "EUR"), "GR": ("GRC", "EUR"),
    "HU": ("HUN", "HUF"), "IE": ("IRL", "EUR"), "IT": ("ITA", "EUR"), "LV": ("LVA", "EUR"),
    "LT": ("LTU", "EUR"), "LU": ("LUX", "EUR"), "MT": ("MLT", "EUR"), "NL": ("NLD", "EUR"),
    "PL": ("POL", "PLN"), "PT": ("PRT", "EUR"), "RO": ("ROU", "RON"), "SK": ("SVK", "EUR"),
    "SI": ("SVN", "EUR"), "ES": ("ESP", "EUR"), "SE": ("SWE", "SEK"), "NO": ("NOR", "NOK"),
    "IS": ("ISL", "ISK"), "CH": ("CHE", "CHF"), "LI": ("LIE", "CHF"), "GB": ("GBR", "GBP"),
    "ME": ("MNE", "EUR"), "MK": ("MKD", "MKD"), "AL": ("ALB", "ALL"), "RS": ("SRB", "RSD"),
    "BA": ("BIH", "BAM"), "TR": ("TUR", "TRY"), "UA": ("UKR", "UAH"), "MD": ("MDA", "MDL"),
    "GE": ("GEO", "GEL"), "AM": ("ARM", "AMD"), "US": ("USA", "USD"), "CA": ("CAN", "CAD"),
    "MX": ("MEX", "MXN"), "AU": ("AUS", "AUD"), "NZ": ("NZL", "NZD"), "JP": ("JPN", "JPY"),
    "KR": ("KOR", "KRW"), "CL": ("CHL", "CLP"), "CO": ("COL", "COP"), "CR": ("CRI", "CRC"),
    "IL": ("ISR", "ILS"), "IN": ("IND", "INR"), "CN": ("CHN", "CNY"), "BR": ("BRA", "BRL"),
    "AR": ("ARG", "ARS"), "ZA": ("ZAF", "ZAR"), "ID": ("IDN", "IDR"), "SA": ("SAU", "SAR"),
    "RU": ("RUS", "RUB"), "SG": ("SGP", "SGD"), "AE": ("ARE", "AED"), "HK": ("HKG", "HKD"),
    "MY": ("MYS", "MYR"), "TH": ("THA", "THB"), "PH": ("PHL", "PHP"), "VN": ("VNM", "VND"),
    "EG": ("EGY", "EGP"), "NG": ("NGA", "NGN"), "KE": ("KEN", "KES"), "PK": ("PAK", "PKR"),
    "BD": ("BGD", "BDT"), "LK": ("LKA", "LKR"), "PE": ("PER", "PEN"), "MA": ("MAR", "MAD"),
    "TW": ("TWN", "TWD"), "NP": ("NPL", "NPR"), "GH": ("GHA", "GHS"), "ET": ("ETH", "ETB"),
}  # fmt: skip

# ISIC Rev. 4 / NACE Rev. 2: section letter by division (first two digits).
_SECTION_RANGES: tuple[tuple[str, int, int], ...] = (
    ("A", 1, 3), ("B", 5, 9), ("C", 10, 33), ("D", 35, 35), ("E", 36, 39), ("F", 41, 43),
    ("G", 45, 47), ("H", 49, 53), ("I", 55, 56), ("J", 58, 63), ("K", 64, 66), ("L", 68, 68),
    ("M", 69, 75), ("N", 77, 82), ("O", 84, 84), ("P", 85, 85), ("Q", 86, 88), ("R", 90, 93),
    ("S", 94, 96), ("T", 97, 98), ("U", 99, 99),
)  # fmt: skip

# Industry systems whose codes can be read as ISIC Rev. 4 / NACE Rev. 2 digits. NACE Rev. 2.1 is
# NOT one of them: it renumbers and splits classes (2.1 47.63 is sporting equipment, Rev. 2 47.63
# is music and video recordings), so its codes are translated first (activity_plan).
ISIC_LIKE_SYSTEMS = frozenset({"isic_r4", "nace_r2", "nic_2008", "uk_sic_2007"})


def iso3(geography: str) -> str | None:
    entry = COUNTRIES.get(geography.upper())
    return entry[0] if entry else None


def national_currency(geography: str) -> str | None:
    entry = COUNTRIES.get(geography.upper())
    return entry[1] if entry else None


def section_for_division(division: str) -> str | None:
    if not division.isdigit():
        return None
    number = int(division)
    return next((s for s, lo, hi in _SECTION_RANGES if lo <= number <= hi), None)


def activity_codes(system: str | None, code: str | None) -> list[str]:
    """Our industry code → candidate SDMX activity codes, finest first.

    '10.11' → ['C1011', 'C101', 'C10'];  '6201' (ISIC) → ['J6201', 'J620', 'J62'];  'C' → ['C'].
    Unsupported systems or codes give [].
    """
    if not code or (system is not None and system not in ISIC_LIKE_SYSTEMS):
        return []
    code = code.strip().upper()
    if re.fullmatch(r"[A-U]", code):
        return [code]
    digits = code.replace(".", "")
    if not re.fullmatch(r"\d{2,5}", digits):
        return []
    digits = digits[:4]  # NIC / UK SIC sub-classes → class
    section = section_for_division(digits[:2])
    if section is None:
        return []
    return [f"{section}{digits[:n]}" for n in range(len(digits), 1, -1)]


def activity_notation(sdmx_code: str) -> str:
    """'C1011' → '10.11', 'C101' → '10.1', 'C10' → '10', 'C' → 'C' (official notation)."""
    m = re.fullmatch(r"[A-U](\d{2})(\d*)", sdmx_code)
    if not m:
        return sdmx_code
    division, rest = m.groups()
    return f"{division}.{rest}" if rest else division


def is_requested_code(requested: str | None, sdmx_code: str) -> bool:
    """True when the SDMX activity code is the requested code itself (not a parent)."""
    if not requested:
        return False
    return requested.strip().upper().replace(".", "") == activity_notation(sdmx_code).replace(
        ".", ""
    )


def scale_label(scale: Decimal) -> str:
    return {
        Decimal(1000): "thousands",
        Decimal(10**6): "millions",
        Decimal(10**9): "billions",
    }.get(scale, f"x{scale}")


# --- parsed observations -------------------------------------------------------------------


@dataclass
class Observation:
    dims: dict[str, str]  # dimension id → code (time dimension excluded)
    names: dict[str, str]  # dimension id → code label
    period: str
    value: Decimal  # exactly the stored number (no scaling)
    attrs: dict[str, str] = field(default_factory=dict)  # attribute id → code
    pointer: str = ""

    @property
    def year(self) -> int | None:
        m = re.match(r"(\d{4})", self.period)
        return int(m.group(1)) if m else None


def load_json(content: bytes) -> Any:
    return json.loads(content, parse_float=Decimal)


def _number(cell: Any) -> Decimal | None:
    if cell is None or isinstance(cell, bool):
        return None
    try:
        value = Decimal(str(cell))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _value_id(value: dict[str, Any]) -> str:
    for key in ("id", "value", "name"):
        if value.get(key) not in (None, ""):
            return str(value[key])
    return ""


def _value_name(value: dict[str, Any]) -> str:
    name = value.get("name") or (value.get("names") or {}).get("en") or value.get("id")
    return str(name or "")


def _is_time(dimension: dict[str, Any]) -> bool:
    return dimension.get("id") == "TIME_PERIOD" or "TIME_PERIOD" in (dimension.get("roles") or ())


def _attr_codes(definitions: list[dict[str, Any]], indices: Iterable[Any]) -> dict[str, str]:
    codes: dict[str, str] = {}
    for definition, index in zip(definitions, indices, strict=False):
        values = definition.get("values") or []
        if isinstance(index, int) and 0 <= index < len(values):
            code = _value_id(values[index])
            if code:
                codes[str(definition["id"])] = code
    return codes


def parse_sdmx_json(body: Any) -> list[Observation]:
    """SDMX-JSON 1.0 / 2.0 data message → observations (first data set only)."""
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        return []
    structure = data.get("structure") or next(iter(data.get("structures") or []), None)
    datasets = data.get("dataSets") or []
    if not structure or not datasets:
        return []
    dims = structure.get("dimensions") or {}
    attrs = structure.get("attributes") or {}
    dataset = datasets[0]

    fixed_dims: dict[str, str] = {}
    fixed_names: dict[str, str] = {}
    for dim in dims.get("dataSet") or []:
        if dim.get("values"):
            fixed_dims[dim["id"]] = _value_id(dim["values"][0])
            fixed_names[dim["id"]] = _value_name(dim["values"][0])
    dataset_attrs = _attr_codes(attrs.get("dataSet") or [], dataset.get("attributes") or [])

    def resolve(
        definitions: list[dict[str, Any]], key: str
    ) -> tuple[dict[str, str], dict[str, str], str | None]:
        codes: dict[str, str] = {}
        names: dict[str, str] = {}
        period: str | None = None
        parts = key.split(":") if key else []
        for definition, part in zip(definitions, parts, strict=False):
            values = definition.get("values") or []
            index = int(part)
            if index >= len(values):
                continue
            if _is_time(definition):
                period = _value_id(values[index])
            else:
                codes[definition["id"]] = _value_id(values[index])
                names[definition["id"]] = _value_name(values[index])
        return codes, names, period

    def build(
        obs: list[Any],
        key_codes: tuple[dict[str, str], dict[str, str], str | None],
        series_attrs: dict[str, str],
        pointer: str,
    ) -> Observation | None:
        if not isinstance(obs, list) or not obs:
            return None
        value = _number(obs[0])
        codes, names, period = key_codes
        if value is None or period is None:
            return None
        attributes = {**dataset_attrs, **series_attrs}
        attributes.update(_attr_codes(attrs.get("observation") or [], obs[1:]))
        return Observation(
            dims={**fixed_dims, **codes},
            names={**fixed_names, **names},
            period=period,
            value=value,
            attrs=attributes,
            pointer=pointer,
        )

    results: list[Observation] = []
    obs_dims = dims.get("observation") or []
    for key, obs in (dataset.get("observations") or {}).items():
        built = build(
            obs,
            resolve(obs_dims, key),
            {},
            json_pointer("data", "dataSets", 0, "observations", key, 0),
        )
        if built:
            results.append(built)
    series_dims = dims.get("series") or []
    for series_key, series in (dataset.get("series") or {}).items():
        s_codes, s_names, _ = resolve(series_dims, series_key)
        s_attrs = _attr_codes(attrs.get("series") or [], series.get("attributes") or [])
        for obs_key, obs in (series.get("observations") or {}).items():
            o_codes, o_names, period = resolve(obs_dims, obs_key)
            built = build(
                obs,
                ({**s_codes, **o_codes}, {**s_names, **o_names}, period),
                s_attrs,
                json_pointer(
                    "data", "dataSets", 0, "series", series_key, "observations", obs_key, 0
                ),
            )
            if built:
                results.append(built)
    return results


def parse_jsonstat(body: Any, time_dimension: str = "time") -> list[Observation]:
    """JSON-stat 2.0 dataset (Eurostat) → observations. Status flags go to attrs['status']."""
    if not isinstance(body, dict) or "id" not in body or "dimension" not in body:
        return []
    ids: list[str] = list(body["id"])
    sizes: list[int] = [int(s) for s in body["size"]]
    if any(s == 0 for s in sizes):
        return []
    codes_by_dim: list[list[str]] = []
    labels_by_dim: list[dict[str, str]] = []
    for dim_id in ids:
        category = body["dimension"][dim_id]["category"]
        index = category.get("index")
        if isinstance(index, list):
            ordered = [str(c) for c in index]
        elif isinstance(index, dict):
            ordered = [str(c) for c, _ in sorted(index.items(), key=lambda kv: int(kv[1]))]
        else:
            ordered = list((category.get("label") or {}).keys())
        codes_by_dim.append(ordered)
        labels_by_dim.append({str(k): str(v) for k, v in (category.get("label") or {}).items()})

    values = body.get("value")
    status = body.get("status") or {}
    if isinstance(values, dict):
        items: Iterable[tuple[Any, Any]] = values.items()
    elif isinstance(values, list):
        items = enumerate(values)
    else:
        return []

    results: list[Observation] = []
    for flat_key, cell in items:
        value = _number(cell)
        if value is None:
            continue
        flat = int(flat_key)
        positions = []
        remainder = flat
        for size in reversed(sizes):
            positions.append(remainder % size)
            remainder //= size
        positions.reverse()
        dims: dict[str, str] = {}
        names: dict[str, str] = {}
        period = ""
        for dim_id, pos, codes, labels in zip(
            ids, positions, codes_by_dim, labels_by_dim, strict=True
        ):
            code = codes[pos]
            if dim_id == time_dimension:
                period = code
            else:
                dims[dim_id] = code
                names[dim_id] = labels.get(code, code)
        flag = status.get(str(flat)) if isinstance(status, dict) else None
        if isinstance(status, list) and flat < len(status):
            flag = status[flat]
        results.append(
            Observation(
                dims=dims,
                names=names,
                period=period,
                value=value,
                attrs={"status": str(flag)} if flag else {},
                pointer=json_pointer("value", flat_key),
            )
        )
    return results


def pick_year(observations: Iterable[Observation], year: int | None) -> int | None:
    """The requested year if present, else the latest year at or before it (or overall)."""
    years = {o.year for o in observations if o.year is not None}
    if year is not None:
        years = {y for y in years if y <= year}
    return max(years) if years else None


@dataclass(frozen=True)
class ActivityLink:
    """One activity of the source's own classification that answers for the requested code."""

    code: str  # in the target system's notation: '47.64' (NACE Rev. 2), '4763' (ISIC Rev. 4)
    exact: bool  # same code as requested, or an official one-to-one link
    candidates: tuple[str, ...]  # SDMX codes to look for, finest first (class, group, division)


@dataclass(frozen=True)
class ActivityPlan:
    links: tuple[ActivityLink, ...]
    translated: bool  # the requested code was in another classification (NACE Rev. 2.1)
    requested: str  # the requested code, as 'NACE Rev. 2.1 47.63' (for labels)


def activity_plan(system: str | None, code: str | None, target: str) -> ActivityPlan:
    """The activities of `target` ('nace_r2' or 'isic_r4') to ask a source for.

    NACE Rev. 2.1 codes are translated through the stored official correspondence (all linked
    codes, see apps.taxonomy.nace): querying them as if they were Rev. 2 / ISIC codes would
    return another activity. Other systems that read as ISIC / NACE Rev. 2 digits are used as
    they are (NIC 2008 and UK SIC 2007 follow them down to the class)."""
    from apps.taxonomy.nace import linked_codes

    label = f"{system or ''} {code or ''}".strip()
    translated = linked_codes(system, code, target)
    if translated is None:
        candidates = tuple(activity_codes(system, code))
        single = (ActivityLink(code or "", True, candidates),) if candidates else ()
        return ActivityPlan(single, False, label)
    links = tuple(
        ActivityLink(link.code, link.exact, tuple(activity_codes(target, link.code)))
        for link in translated
    )
    return ActivityPlan(
        tuple(link for link in links if link.candidates),
        True,
        f"NACE Rev. 2.1 {code}",
    )


@dataclass(frozen=True)
class ActivityPick:
    link: ActivityLink
    sdmx_code: str  # the candidate that has data
    year: int


def pick_activities(
    links: Iterable[ActivityLink],
    observations_at: Callable[[str], list[Observation]],
    year: int | None,
) -> list[ActivityPick]:
    """For each linked activity the finest level with data; one common year across them.

    A pick that is the parent of another pick (a group used because its class has no data,
    next to a class of the same group) is dropped so that nothing is counted twice."""
    picks: list[tuple[ActivityLink, str, set[int]]] = []
    for link in links:
        for candidate in link.candidates:
            at_code = observations_at(candidate)
            if pick_year(at_code, year) is not None:
                years = {o.year for o in at_code if o.year is not None}
                picks.append((link, candidate, {y for y in years if year is None or y <= year}))
                break
    codes = [c for _, c, _ in picks]
    picks = [p for p in picks if not any(o != p[1] and o.startswith(p[1]) for o in codes)]
    common = set.intersection(*(y for _, _, y in picks)) if picks else set()
    return [
        ActivityPick(link, code, max(common) if common else max(years))
        for link, code, years in picks
    ]


def unit_multiplier(obs: Observation) -> Decimal:
    raw = obs.attrs.get("UNIT_MULT", "0")
    try:
        return Decimal(10) ** int(raw)
    except ValueError:
        return Decimal(1)


def fiscal_period(year: int, start_month: int) -> tuple[str, date, date]:
    """A 12-month fiscal year labelled `year` that starts in `start_month`.

    The year label follows the UN convention of the calendar year holding most of the months:
    a year starting February–June starts in `year`; one starting July–December started in
    `year - 1` (a July–June year is labelled by the year it ends in).
    """
    if start_month == 1:
        return annual_period(year)
    start_year = year if start_month <= 6 else year - 1
    start = date(start_year, start_month, 1)
    end = date.fromordinal(date(start_year + 1, start_month, 1).toordinal() - 1)
    return f"FY{start_year}-{(start_year + 1) % 100:02d}", start, end


# --- connector base -----------------------------------------------------------------------


class SdmxConnector(BaseConnector):
    """GET one SDMX/JSON-stat query per ref; a 404 ("no records") means no facts."""

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref)
        if raw.http_status in NO_DATA_STATUSES:
            return []
        self._expect(raw, 200)
        return [raw]

    @staticmethod
    def time_params(
        year: int | None, *, latest: tuple[tuple[str, str], ...]
    ) -> list[tuple[str, str]]:
        """A five-year window ending at the requested year, or the connector's 'latest' params."""
        if year is None:
            return list(latest)
        return [("startPeriod", str(year - 4)), ("endPeriod", str(year))]

    def draft(
        self,
        raw: RawResponse,
        obs: Observation,
        *,
        label: str,
        unit: str,
        scale: Decimal,
        series_id: str,
        currency: str | None = None,
        period: tuple[str, date, date] | None = None,
        industry_system: str | None = None,
        industry_code: str | None = None,
        notes: dict[str, Any] | None = None,
    ) -> FactDraft:
        if period is None:
            if obs.year is None:
                raise ConnectorError(f"{self.slug}: period {obs.period!r} is not a year")
            period = annual_period(obs.year)
        period_label, start, end = period
        all_notes: dict[str, Any] = {"scale": str(scale)}
        status = obs.attrs.get("OBS_STATUS") or obs.attrs.get("status")
        if status and status not in ("A",):
            all_notes["obs_status"] = status
        all_notes.update(notes or {})
        return FactDraft(
            label=label[:300],
            value=obs.value * scale,
            unit=unit,
            currency=currency,
            price_basis="nominal" if currency else None,
            period_label=period_label,
            period_start=start,
            period_end=end,
            geography=raw.ref.geography,
            series_id=series_id[:200],
            extraction_path=obs.pointer,
            source_url=raw.ref.human_url or raw.ref.url,
            industry_system=industry_system,
            industry_code=industry_code,
            notes=all_notes,
        )
