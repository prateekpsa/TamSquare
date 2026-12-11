"""Deterministic choice of method inputs (no AI).

For each planned method and geography this picks the facts gathered in this run that fill the
formula's data roles, and names the assumption slots the method needs. propose_assumptions
asks the LLM to fill exactly those slots (with the chosen facts as context), and calculate
binds the slots to the created assumptions to build Estimate.spec["method_plan"].

A draft (JSON, kept in the graph state):
    {"method": "bottom_up", "formula_id": "bottom_up.v1", "geography": "US",
     "facts": {"buyers": ["<fact uuid>"]},
     "slots": [{"key": "annual_spend_us", "role": "annual_spend", "required": true}],
     "fx": [{"from": "INR", "to": "USD", "rate": {"fact": "<uuid>"}, "invert": true}]}
Money facts in another currency are used when the run fetched the official exchange rates
(World Bank, currency per USD) needed to convert them; "fx" lists those conversions.
A method is kept only when every geography has the facts it needs (the calculation pipeline
requires methods to cover the same geographies).

Industry roles (business markets): a confirmed code that matches the market (is_niche false)
is read as the BUYER industry, a broader one (is_niche true) as the SELLER industry (map_codes
sets the flag from the role the model gave each code).
- bottom_up counts buyers: the buyer industry's establishments, or, when no buyer-industry
  code is confirmed (buyers span every industry, e.g. "IT support for SMBs"), the official
  count of all businesses (NAICS 00). Seller-industry establishments are never buyers;
- top_down multiplies the buyer industry's revenue (households' consumption for consumer
  markets) by the share of it spent on the product (buyer_spend_share_<geo>);
- supply_side multiplies the seller industry's revenue by the share of that whole industry
  made up by this product (vertical_share_<geo>), or company revenues from filings. Seller
  codes at different stages of one value chain (maker, wholesaler, retailer) re-count the same
  goods, so only one stage is used (spec["seller_stages"], see value_chain) and the codes left
  out are listed in the selection notes. When the product is the main output of the seller
  industry (spec["principal_codes"]), that share is bounded below as well as above;
- trade_flow is for physical goods only: a goods-producing industry code (agriculture,
  mining, manufacturing) for production and HS-coded Comtrade imports or exports.
Each slot carries the value it multiplies (applies_to), the implied result (implied_value)
and, for shares of a whole industry or of total spending, a hard bound (max_percent) that
propose_assumptions enforces.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes import published_year, value_chain
from apps.agent.nodes.common import geo_key
from apps.agent.state import FactRef, MappingState, PlannedMethodState
from apps.ledger.models import Fact, FactStatus
from apps.sources.connectors.world_bank import INDICATORS, currency_of

# World Bank official exchange rate (local currency per USD), fetched by fetch_official.
FX_SERIES = INDICATORS["exchange_rate"][0]

# Lower is better. Sources not listed rank last.
SOURCE_RANK = {
    "census_cbp": 0,
    "census_econ": 1,
    "eurostat": 1,
    "companies_house": 2,
    "mospi": 2,
    "world_bank": 2,
    "data_gov_in": 3,
    "data_commons": 3,
    "census_nonemployer": 4,
    "oecd": 4,
    "undata": 5,
    "ilostat": 5,
    "bea": 6,
    "bls": 6,
}
TIER_RANK = {"A": 0, "B": 1, "C": 2, "D": 3}

COUNT_WORDS = ("establishment", "enterprise", "firm", "compan", "factor", "business", "outlet")
REVENUE_WORDS = ("receipt", "revenue", "turnover", "sales", "shipment", "output", "production")
VALUE_ADDED_WORDS = ("value added", "gross value")
MONEY_EXCLUDED = (
    "payroll",
    "wage",
    "salar",
    "compensation",
    "emolument",
    "rent",
    "interest",
    "invest",
    "capital",
    "fuel",
    "material",
    "input",
    "tax",
    "per capita",
    "profit",
    "depreciation",
    "gdp",
)

Rank = Callable[[Fact], int | None]

# Hard upper bounds (percent) on proposed shares: one product category is a small part of its
# buyers' revenue, of a whole seller industry, or of all household spending.
MAX_BUYER_SPEND_SHARE = 10
MAX_VERTICAL_SHARE = 10
# When the product is the main output of the seller industry (tractors in "manufacture of
# tractors"), it is most of that industry's revenue, not a slice of it.
MIN_PRINCIPAL_SHARE = 25
MAX_HOUSEHOLD_SPEND_SHARE = 10

HS_SYSTEM = "hs_2022"
# NAICS "00" (Census CBP: total for all sectors): every business, the buyer pool of a business
# market whose buyers are not one industry. fetch_official records these facts with this code.
ALL_SECTORS_CODE = "00"
# Goods-producing activities: agriculture, mining, manufacturing.
NAICS_GOODS_SECTORS = ("11", "21", "31", "32", "33")
ISIC_GOODS_SECTIONS = frozenset("ABC")
ISIC_GOODS_DIVISIONS = range(1, 34)  # divisions 01–33


def goods_producing(system: str, code: str) -> bool:
    """True for HS codes and industry codes of agriculture, mining or manufacturing."""
    if system == HS_SYSTEM:
        return True
    text = code.strip().upper()
    if system.startswith("naics"):
        return text[:2] in NAICS_GOODS_SECTORS
    # ISIC-like systems (ISIC, NACE, NIC, UK SIC): a section letter or a numeric division.
    if text[:1].isalpha():
        if len(text) == 1 or not text[1].isdigit():
            return text[0] in ISIC_GOODS_SECTIONS
        text = text[1:]
    division = text.replace(".", "")[:2]
    return division.isdigit() and int(division) in ISIC_GOODS_DIVISIONS


_SCALES = ((10**12, "T"), (10**9, "B"), (10**6, "M"), (10**3, "K"))


def _amount(value: Decimal) -> str:
    for scale, suffix in _SCALES:
        if abs(value) >= scale:
            return f"{value / scale:,.1f}{suffix}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _quantity(value: Decimal, unit: str, currency: str | None) -> str:
    if unit == "money":
        return f"{currency or ''} {_amount(value)}".strip()
    return f"{value:,.0f} {unit}"


def _magnitude(f: Fact) -> str:
    """'USD 62.8B (Sales of NAICS 541940 Veterinary services, 2022)'."""
    return f"{_quantity(f.value, f.unit, f.currency)} ({f.label[:120]}, {f.period_label})"


def _total(facts: list[Fact]) -> str:
    """Sum of the facts when they share unit and currency, else their values joined by +."""
    if len({(f.unit, f.currency) for f in facts}) == 1:
        first = facts[0]
        return _quantity(sum((f.value for f in facts), Decimal(0)), first.unit, first.currency)
    return " + ".join(_quantity(f.value, f.unit, f.currency) for f in facts)


@dataclass
class Selection:
    drafts: list[dict[str, Any]] = field(default_factory=list)
    slots: dict[str, dict[str, Any]] = field(default_factory=dict)  # key → slot description
    notes: list[str] = field(default_factory=list)


def _label(f: Fact) -> str:
    return f.label.lower()


def _has(text: str, words: Iterable[str]) -> bool:
    return any(w in text for w in words)


def _count_rank(f: Fact) -> int | None:
    if f.unit != "count":
        return None
    return 0 if _has(_label(f), COUNT_WORDS) else 1


def _population_rank(f: Fact) -> int | None:
    label = _label(f)
    if f.unit == "persons" and ("population" in label or "count_person" in label):
        return 0
    return None


def _money_rank(currencies: frozenset[str]) -> Rank:
    def rank(f: Fact) -> int | None:
        label = _label(f)
        if f.unit != "money" or f.currency not in currencies or _has(label, MONEY_EXCLUDED):
            return None
        if _has(label, REVENUE_WORDS):
            return 0
        if _has(label, VALUE_ADDED_WORDS):
            return 1
        return None

    return rank


def _production_rank(currencies: frozenset[str]) -> Rank:
    money = _money_rank(currencies)
    return lambda f: 0 if money(f) == 0 else None


def _household_rank(currencies: frozenset[str]) -> Rank:
    def rank(f: Fact) -> int | None:
        label = _label(f)
        if f.unit == "money" and f.currency in currencies and "household" in label:
            return 0 if ("consumption" in label or "expenditure" in label) else None
        return None

    return rank


def buyer_basis(buyers: list[Fact]) -> str | None:
    """What one buyer is in a bottom-up count: 'persons', 'households' or 'businesses'.
    The annual spend it is multiplied with must be stated on the same basis."""
    if not buyers:
        return None
    if all(f.unit == "persons" for f in buyers):
        return "persons"
    if all("household" in _label(f) for f in buyers):
        return "households"
    return "businesses"


def _order(f: Fact, rank: int) -> tuple[Any, ...]:
    return (rank, SOURCE_RANK.get(f.source.slug, 9), -f.period_end.toordinal(), str(f.pk))


class _Pool:
    """The run's active facts, by geography and category."""

    def __init__(self, refs: list[FactRef]) -> None:
        self.refs = refs
        ids = [r["id"] for r in refs]
        self.facts = {
            str(f.pk): f
            for f in Fact.objects.filter(pk__in=ids, status=FactStatus.ACTIVE).select_related(
                "source", "industry_code__system"
            )
        }

    def fx_rates(self) -> dict[str, Fact]:
        """Official exchange rates in the pool: currency → latest fact (currency per USD)."""
        rates: dict[str, Fact] = {}
        for r in self.refs:
            f = self.facts.get(r["id"])
            if f is None or f.unit != "ratio" or f.series_id != FX_SERIES:
                continue
            currency = currency_of(r["geography"])
            if currency and (currency not in rates or f.period_end > rates[currency].period_end):
                rates[currency] = f
        return rates

    def items(self, geography: str, category: str) -> list[tuple[FactRef, Fact]]:
        return [
            (r, self.facts[r["id"]])
            for r in self.refs
            if r["geography"] == geography and r["category"] == category and r["id"] in self.facts
        ]

    def best(self, items: list[tuple[FactRef, Fact]], rank: Rank) -> Fact | None:
        ranked = [(rk, f) for _, f in items if (rk := rank(f)) is not None]
        return min(ranked, key=lambda x: _order(x[1], x[0]))[1] if ranked else None

    def per_code(
        self, geography: str, mappings: list[MappingState], rank: Rank
    ) -> list[tuple[Fact, MappingState]]:
        """Best fact per confirmed code; the most specific codes are tried first and a code
        overlapping (ancestor or descendant of) an already chosen one is skipped, so values
        are never counted twice in one sum."""
        official = self.items(geography, "official")
        chosen: list[tuple[Fact, MappingState]] = []
        for m in sorted(mappings, key=lambda m: (-len(m["code"]), -float(m["confidence"]))):
            if any(
                m["code"].startswith(c["code"]) or c["code"].startswith(m["code"])
                for _, c in chosen
            ):
                continue
            at_code = [(r, f) for r, f in official if r["code"] == m["code"]]
            fact = self.best(at_code, rank)
            if fact is not None:
                # A NACE Rev. 2.1 code translated to several Rev. 2 / ISIC codes has one fact
                # per linked code: all of them are used (never one picked silently).
                # Two mapped codes can link to the same Rev. 2 code: the same observation (its
                # label names the code that asked for it, so it may be two facts), counted once.
                taken = {_observation(c) for c, _ in chosen}
                chosen.extend(
                    (f, m)
                    for f in correspondence_group(fact, [f for _, f in at_code], rank)
                    if _observation(f) not in taken
                )
        return chosen


TRANSLATED_SYSTEMS = frozenset({"nace_r2", "isic_r4"})


def _observation(f: Fact) -> tuple[Any, ...]:
    return (f.source_id, f.series_id or str(f.pk), f.period_end)


def correspondence_group(winner: Fact, candidates: list[Fact], rank: Rank) -> list[Fact]:
    """The winner plus the facts of the other activities the same request was translated to.

    Rev. 2 sources (Eurostat SBS) and ISIC sources (OECD) are asked for every code of their
    classification that the official table links to a mapped NACE Rev. 2.1 code; each answer is
    a fact of its own activity (same dataset, measure, year and unit). They are summed, since the
    linked codes are disjoint, and the share assumption covers the partial correspondence."""
    code = winner.industry_code
    if code is None or code.system.slug not in TRANSLATED_SYSTEMS or ":" not in winner.series_id:
        return [winner]
    prefix = winner.series_id.rsplit(":", 1)[0]
    group = [
        f
        for f in candidates
        if f.dataset_id == winner.dataset_id
        and f.series_id.rsplit(":", 1)[0] == prefix
        and f.period_end == winner.period_end
        and (f.unit, f.currency, f.geography) == (winner.unit, winner.currency, winner.geography)
        and f.industry_code is not None
        and f.industry_code.system_id == code.system_id
        and rank(f) == rank(winner)
    ]
    return sorted(group, key=lambda f: (f.industry_code.code if f.industry_code else "", str(f.pk)))


def _labels(facts: Iterable[Fact]) -> str:
    return "; ".join(f.label[:160] for f in facts)


class _Builder:
    def __init__(
        self,
        spec: MarketSpec,
        pool: _Pool,
        mappings: list[MappingState],
        principal: frozenset[str] = frozenset(),
        stages: Mapping[str, str] | None = None,
    ) -> None:
        self.spec = spec
        self.principal = principal
        self.stages = dict(stages or {})
        self.pool = pool
        self.mappings = mappings
        self.selection = Selection()
        self.rates = pool.fx_rates()
        self.currencies = frozenset(
            {spec.currency} | {c for c in {*self.rates, "USD"} if self.fx_entries(c) is not None}
        )

    def fx_entries(self, currency: str) -> list[dict[str, Any]] | None:
        """Plan fx entries converting `currency` into the estimate currency (None: no rate).

        Rates are official currency-per-USD facts: X→USD inverts X's rate, USD→Y uses Y's
        rate as is, and X→Y goes through USD in two traced steps."""
        target = self.spec.currency
        if currency == target:
            return []
        legs: list[dict[str, Any]] = []
        if currency != "USD":
            if currency not in self.rates:
                return None
            legs.append({"from": currency, "to": "USD", "fact": self.rates[currency]})
        if target != "USD":
            if target not in self.rates:
                return None
            legs.append({"from": "USD", "to": target, "fact": self.rates[target]})
        return [
            {
                "from": leg["from"],
                "to": leg["to"],
                "rate": {"fact": str(leg["fact"].pk)},
                "invert": leg["to"] == "USD",
            }
            for leg in legs
        ]

    def fx_for(self, fact_ids: Iterable[str]) -> list[dict[str, Any]]:
        """fx entries for the foreign-currency money facts among these."""
        entries: list[dict[str, Any]] = []
        for fid in fact_ids:
            f = self.pool.facts.get(fid)
            if f is None or f.unit != "money" or not f.currency:
                continue
            for entry in self.fx_entries(f.currency) or []:
                if entry not in entries:
                    entries.append(entry)
        return entries

    def _mappings(self, geography: str) -> list[MappingState]:
        rows = [m for m in self.mappings if m["geography"] == geography]
        return sorted(rows, key=lambda m: -float(m["confidence"]))

    def _buyer_mappings(self, geography: str) -> list[MappingState]:
        """Codes of the buyers' industry (business markets): those matching the market."""
        if self.spec.buyer_type == "b2c":
            return []
        rows = self._mappings(geography)
        sellers = [m["code"] for m in rows if m["is_niche"]]
        # A code that is, or nests with, a seller-industry code is the sellers' own industry:
        # counting those establishments as customers would make the market absurdly small.
        return [
            m
            for m in rows
            if not m["is_niche"]
            and not any(m["code"].startswith(c) or c.startswith(m["code"]) for c in sellers)
        ]

    def _seller_mappings(self, geography: str) -> list[MappingState]:
        """Codes of the sellers' industry: the broader (niche) codes of a business market;
        every code of a consumer market (mapped to the industry that makes or sells it)."""
        rows = self._mappings(geography)
        return rows if self.spec.buyer_type == "b2c" else [m for m in rows if m["is_niche"]]

    def _one_stage(
        self, geography: str, chosen: list[tuple[Fact, MappingState]]
    ) -> tuple[list[tuple[Fact, MappingState]], str]:
        """Keeps the seller codes of ONE value-chain stage (the earliest present): the maker,
        the wholesaler and the retailer of the same goods book the same dollars. Returns the
        kept (fact, mapping) pairs and a sentence for the slot purpose; the full explanation of
        what was left out goes to the selection notes."""
        described = {
            m["code"]: value_chain.stage_of(self.stages, geography, m["code"], m["title"])
            for _, m in chosen
        }
        kept, excluded, note = value_chain.one_stage(list(described.values()))
        if note is None:
            return chosen, ""
        self.selection.notes.append(f"supply_side {geography}: {note}")
        keep = {c.code for c in kept}
        text = (
            f" Only {value_chain.STAGE_LABEL.get(kept[0].stage, kept[0].stage)} is counted; "
            f"{', '.join(c.code + ' ' + c.title for c in excluded)} (later stage of the same "
            "value chain, re-counts the same goods) is not included in this revenue."
        )
        return [(f, m) for f, m in chosen if m["code"] in keep], text

    def slot(
        self,
        key: str,
        role: str,
        *,
        label: str,
        unit: str,
        purpose: str,
        required: bool,
        geography: str | None = None,
        applies_to: str | None = None,
        implied_value: str | None = None,
        max_percent: int | None = None,
        min_percent: int | None = None,
        buyer_basis: str | None = None,
    ) -> dict[str, Any]:
        description: dict[str, Any] = {
            "key": key,
            "label": label,
            "unit": unit,
            "currency": self.spec.currency if unit == "money" else None,
            "geography": geography,
            "purpose": purpose,
        }
        if buyer_basis:
            description["buyer_basis"] = buyer_basis
        if applies_to:
            description["applies_to"] = applies_to[:400]
        if implied_value:
            description["implied_value"] = implied_value[:300]
        if max_percent is not None:
            description["max_percent"] = max_percent
        if min_percent is not None:
            description["min_percent"] = min_percent
        self.selection.slots.setdefault(key, description)
        return {"key": key, "role": role, "required": required}

    def niche_slot(
        self, geography: str, role: str, used: list[MappingState], buyers: list[Fact]
    ) -> list[dict[str, Any]]:
        niche = [m for m in used if m["is_niche"]]
        if not niche:
            return []
        titles = ", ".join(f"{m['system']} {m['code']} {m['title']}" for m in niche)
        return [
            self.slot(
                f"niche_share_{geo_key(geography)}",
                role,
                label=f"Share of {titles[:200]} that is the target market, {geography}",
                unit="percent",
                purpose=f"The industry code(s) {titles} are broader than the market for "
                f"{self.spec.product}; this is the share of them that belongs to it.",
                required=True,
                geography=geography,
                applies_to=" + ".join(_magnitude(f) for f in buyers),
            )
        ]

    # Methods ---------------------------------------------------------------------------------
    def bottom_up(self, geography: str) -> dict[str, Any] | str:
        g = geo_key(geography)
        used: list[MappingState] = []
        buyers: list[Fact] = []
        economy_wide = False
        if self.spec.buyer_type == "b2c":
            person = self.pool.best(self.pool.items(geography, "official"), _population_rank)
            buyers = [person] if person else []
        else:
            # Seller-industry establishments are never buyers: counting the firms that sell
            # the product as its customers makes the market absurdly small.
            chosen = self.pool.per_code(geography, self._buyer_mappings(geography), _count_rank)
            buyers = [f for f, _ in chosen]
            used = list({m["id"]: m for _, m in chosen}.values())
            if not buyers and not self._buyer_mappings(geography):
                every = [
                    (r, f)
                    for r, f in self.pool.items(geography, "official")
                    if r["code"] == ALL_SECTORS_CODE
                ]
                best = self.pool.best(every, _count_rank)
                buyers, economy_wide = ([best], True) if best else ([], False)
        if not buyers:
            return (
                f"no official count of buyers for {geography} (seller-industry establishments "
                "are not buyers)"
            )
        niche = self.niche_slot(geography, "niche_share", used, buyers)
        segment = self.spec.buyer_description or "the target buyers"
        if economy_wide:
            # All businesses → first the target segment (e.g. SMBs), then the share of that
            # segment that buys: two separate, separately justified numbers.
            niche = [
                self.slot(
                    f"segment_share_{g}",
                    "niche_share",
                    label=f"Share of all {geography} business establishments that are "
                    f"{segment[:120]}",
                    unit="percent",
                    purpose=f"The buyer count is ALL business establishments in every industry: "
                    f"{_labels(buyers)}. Establishments are locations, not companies (a "
                    f"company with several locations counts more than once). This is the "
                    f"share of them that are {segment}. Only who they are, not whether they "
                    f"buy {self.spec.product} (that is adoption_share_{g}).",
                    required=True,
                    geography=geography,
                    applies_to=" + ".join(_magnitude(f) for f in buyers),
                )
            ]
        count = f"{sum((f.value for f in buyers), Decimal(0)):,.0f}"
        per_person = (
            " The buyers are PERSONS (the population), not households or businesses: state the "
            "spend per PERSON per year and the share of PERSONS that buy. A household figure "
            "must be divided by the average household size before it is used here."
            if buyers and all(f.unit == "persons" for f in buyers)
            else ""
        )
        shares = f" × adoption_share_{g} / 100" + (f" × niche_share_{g} / 100" if niche else "")
        implied = f"TAM = {count} buyers{shares} × annual_spend_{g}"
        slots = [
            self.slot(
                f"annual_spend_{g}",
                "annual_spend",
                label=f"Annual spend per buyer on {self.spec.product[:150]}, {geography}",
                unit="money",
                purpose=f"Multiplied by the number of buyers: {_labels(buyers)}.{per_person}",
                required=True,
                geography=geography,
                applies_to=" + ".join(_magnitude(f) for f in buyers),
                implied_value=implied,
                buyer_basis=buyer_basis(buyers),
            ),
            self.slot(
                f"adoption_share_{g}",
                "adoption_share",
                label=(
                    f"Share of {segment[:100]} that buy or could buy the product, {geography}"
                    if economy_wide
                    else f"Share of buyers that buy or could buy the product, {geography}"
                ),
                unit="percent",
                purpose=(
                    f"Of the {segment} (segment_share_{g} of all establishments), the share "
                    f"that buy or could buy {self.spec.product}."
                    if economy_wide
                    else f"Share of these buyers that buy or could buy {self.spec.product}: "
                    f"{_labels(buyers)}.{per_person}"
                ),
                required=economy_wide,  # all businesses are never all buyers
                geography=geography,
                applies_to=" + ".join(_magnitude(f) for f in buyers),
                implied_value=implied,
            ),
            *niche,
        ]
        return {"facts": {"buyers": [str(f.pk) for f in buyers]}, "slots": slots}

    def top_down(self, geography: str) -> dict[str, Any] | str:
        """Buyer industry revenue (or household consumption) × share spent on the product.

        The seller industry is not a parent market here: a vertical product is a tiny,
        hard-to-guess share of all of it (supply_side uses it, with its own bound)."""
        g = geo_key(geography)
        product = self.spec.product[:150]
        if self.spec.buyer_type == "b2c":
            household = self.pool.best(
                self.pool.items(geography, "official"), _household_rank(self.currencies)
            )
            if household is None:
                return f"no official household consumption in {self.spec.currency} for {geography}"
            parents = [household]
            key, max_percent = f"household_spend_share_{g}", MAX_HOUSEHOLD_SPEND_SHARE
            label = f"Share of {geography} household consumption spent on {product}"
        else:
            chosen = self.pool.per_code(
                geography, self._buyer_mappings(geography), _money_rank(self.currencies)
            )
            if not chosen:
                return (
                    f"no official revenue of the buyer industry in {self.spec.currency} for "
                    f"{geography} (seller-industry codes feed supply_side, not top_down)"
                )
            parents = [f for f, _ in chosen]
            titles = ", ".join(dict.fromkeys(m["title"] for _, m in chosen))
            key, max_percent = f"buyer_spend_share_{g}", MAX_BUYER_SPEND_SHARE
            label = f"Share of {geography} {titles[:120]} revenue spent on {product}"
        parent = _total(parents)
        slot = self.slot(
            key,
            "niche_share",
            label=label,
            unit="percent",
            purpose=f"Share of the buyers' total value that is spent on {self.spec.product}: "
            f"{_labels(parents)}. A single product category is usually a small share "
            f"(well under 2% of a business's revenue for one software category).",
            required=True,
            geography=geography,
            applies_to=" + ".join(_magnitude(f) for f in parents),
            implied_value=f"TAM = {parent} × {key} / 100",
            max_percent=max_percent,
        )
        return {"facts": {"parent_market": [str(f.pk) for f in parents]}, "slots": [slot]}

    def supply_side(self, geography: str) -> dict[str, Any] | str:
        """Seller industry revenue × share of that whole industry made up by the product;
        company revenues from filings when there is no seller-industry value."""
        g = geo_key(geography)
        product = self.spec.product[:150]
        money = _money_rank(self.currencies)
        chosen = self.pool.per_code(geography, self._seller_mappings(geography), money)
        chain_note = ""
        if chosen:
            chosen, chain_note = self._one_stage(geography, chosen)
        if chosen:
            suppliers = [f for f, _ in chosen]
            titles = ", ".join(dict.fromkeys(m["title"] for _, m in chosen))
            min_percent = None
            principal = self.spec.buyer_type != "b2c" and all(
                f"{geography}:{m['code']}" in self.principal for _, m in chosen
            )
            if self.spec.buyer_type == "b2c":
                key, max_percent = f"seller_product_share_{g}", None
                label = f"Share of {geography} {titles[:120]} revenue from {product}"
            elif principal:
                key, max_percent, min_percent = f"vertical_share_{g}", 100, MIN_PRINCIPAL_SHARE
                label = f"Share of all {geography} {titles[:120]} revenue made up by {product}"
            else:
                key, max_percent = f"vertical_share_{g}", MAX_VERTICAL_SHARE
                label = f"Share of all {geography} {titles[:120]} revenue made up by {product}"
            purpose = (
                f"Share of the whole seller industry's revenue that comes from "
                f"{self.spec.product}: {_labels(suppliers)}.{chain_note}"
            )
            if principal:
                purpose += (
                    f" {self.spec.product} is the main output of this industry, so it is most "
                    f"of the industry's revenue (not a small slice)."
                )
        else:
            suppliers = [
                f
                for r, f in self.pool.items(geography, "official")
                if r["source"] == "sec_edgar" and money(f) is not None
            ]
            if not suppliers:
                return f"no seller-industry or supplier revenue for {geography}"
            key, max_percent = f"supplier_share_{g}", None
            label = f"Share of supplier revenue from {product}, {geography}"
            purpose = (
                f"Share of these revenues that comes from {self.spec.product}: "
                f"{_labels(suppliers)}."
            )
        slot = self.slot(
            key,
            "product_share",
            label=label,
            unit="percent",
            purpose=purpose,
            required=True,  # industry or company revenue is never the market itself
            geography=geography,
            applies_to=" + ".join(_magnitude(f) for f in suppliers),
            implied_value=f"TAM = {_total(suppliers)} × {key} / 100",
            max_percent=max_percent,
            min_percent=min_percent,
        )
        return {"facts": {"supplier_revenue": [str(f.pk) for f in suppliers]}, "slots": [slot]}

    def trade_flow(self, geography: str) -> dict[str, Any] | str:
        """Physical goods only: production of a goods-producing industry + HS-coded imports −
        exports. Services and software have no meaningful production + trade balance."""
        goods = [m for m in self._mappings(geography) if goods_producing(m["system"], m["code"])]
        if not goods:
            return (
                f"not a physical good in {geography}: no agriculture, mining or manufacturing "
                "code is mapped (trade flow needs HS-coded goods)"
            )
        trade = [
            f
            for r, f in self.pool.items(geography, "official")
            if r["source"] == "comtrade"
            and f.unit == "money"
            and f.currency in self.currencies
            and f.industry_code is not None
            and f.industry_code.system.slug == HS_SYSTEM
        ]
        imports = [f for f in trade if "import" in _label(f)]
        exports = [f for f in trade if "export" in _label(f)]
        if not imports and not exports:
            return f"no HS-coded import or export value for {geography}"
        production = [
            f for f, _ in self.pool.per_code(geography, goods, _production_rank(self.currencies))
        ]
        if not production:
            return f"no official production value of a goods-producing industry for {geography}"
        facts = {"production": [str(f.pk) for f in production]}
        if imports:
            facts["imports"] = [str(f.pk) for f in imports]
        if exports:
            facts["exports"] = [str(f.pk) for f in exports]
        key = f"trade_share_{geo_key(geography)}"
        flows = f"({_total(production)} + {_total(imports) if imports else '0'} − "
        flows += f"{_total(exports) if exports else '0'})"
        slot = self.slot(
            key,
            "product_share",
            label=f"Share of apparent consumption that is the product, {geography}",
            unit="percent",
            purpose=f"Share of production + imports − exports that is {self.spec.product}: "
            f"{_labels(production + imports + exports)}.",
            required=True,  # industry output is broader than the product market
            geography=geography,
            applies_to=" ; ".join(_magnitude(f) for f in production + imports + exports),
            implied_value=f"TAM = {flows} × {key} / 100",
        )
        return {"facts": facts, "slots": [slot]}

    def published(self, geography: str) -> dict[str, Any] | str:
        """A published market size for the TARGET year: a figure for another year is brought to
        it with the report's stated growth rate (a traced step), see published_year."""
        items = [f for _, f in self.pool.items(geography, "market_size")]
        figures = [f for f in items if f.unit == "money" and f.currency in self.currencies]
        growth = [f for f in items if published_year.is_growth_fact(f)]
        if not figures:
            return f"no published market size in {self.spec.currency} for {geography}"
        target = self.spec.target_year
        choices, reasons = published_year.choose(figures, growth, target)
        if not choices:
            return f"no published market size usable for {target} in {geography}: " + "; ".join(
                reasons[:3]
            )
        choice = choices[0]
        fact = choice.fact
        g = geo_key(geography)
        year = fact.period_end.year
        slot = self.slot(
            f"scope_adjustment_{g}",
            "scope_adjustment",
            label=f"Share of the published market figure that matches this market, {geography}",
            unit="percent",
            purpose=f"Scope match between {self.spec.product} and the published figure: "
            f"{fact.label[:200]} (tier {choice.tier}, figure for {year}"
            + (f", brought to {target} with the report's growth rate" if choice.adjusted else "")
            + (f"; {choice.note}" if choice.gap and not choice.adjusted else "")
            + "). Judge only the scope (product, buyers, geography), not the year.",
            required=True,  # a published figure rarely has exactly this scope
            geography=geography,
            applies_to=_magnitude(fact),
        )
        draft: dict[str, Any] = {"facts": {"published_value": [str(fact.pk)]}, "slots": [slot]}
        if choice.adjusted and choice.growth is not None:
            draft["adjust"] = {
                "fact": str(fact.pk),
                "growth": str(choice.growth.pk),
                "years": choice.years,
                "years_key": f"year_offset_{g}",
                "figure_year": year,
                "target_year": target,
            }
        return draft


def select(
    spec: MarketSpec,
    plan: list[PlannedMethodState],
    facts: list[FactRef],
    mappings: list[MappingState],
    principal: Iterable[str] = (),
    stages: Mapping[str, str] | None = None,
) -> Selection:
    """principal: "<geography>:<code>" of seller codes that are the product's own industry.
    stages: "<geography>:<code>" → value-chain stage of seller codes (see value_chain)."""
    builder = _Builder(spec, _Pool(facts), mappings, frozenset(principal), stages)
    selection = builder.selection
    for planned in plan:
        build = getattr(builder, planned["method"], None)
        if build is None:
            selection.notes.append(f"{planned['method']}: no input rules for this method")
            continue
        drafts: list[dict[str, Any]] = []
        slots_before = dict(selection.slots)
        for geography in spec.geographies:
            result = build(geography)
            if isinstance(result, str):
                selection.notes.append(f"{planned['method']} skipped: {result}")
                drafts = []
                break
            drafts.append(
                {
                    "method": planned["method"],
                    "formula_id": planned["formula_id"],
                    "geography": geography,
                    **result,
                    # Conversions for foreign-currency money facts (calculate puts them in
                    # method_plan["fx"]).
                    "fx": builder.fx_for(fid for ids in result["facts"].values() for fid in ids),
                }
            )
        if drafts:
            selection.drafts.extend(drafts)
        else:
            # Slots added for geographies before the gap are not needed.
            selection.slots = slots_before
    return selection
