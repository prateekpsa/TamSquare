"""Deterministic choice of method inputs (no AI).

For each planned method and geography this picks the facts gathered in this run that fill the
formula's data roles, and names the assumption slots the method needs. propose_assumptions
asks the LLM to fill exactly those slots (with the chosen facts as context), and calculate
binds the slots to the created assumptions to build Estimate.spec["method_plan"].

A draft (JSON, kept in the graph state):
    {"method": "bottom_up", "formula_id": "bottom_up.v1", "geography": "US",
     "facts": {"buyers": ["<fact uuid>"]},
     "slots": [{"key": "annual_spend_us", "role": "annual_spend", "required": true}]}
A method is kept only when every geography has the facts it needs (the calculation pipeline
requires methods to cover the same geographies).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes.common import geo_key
from apps.agent.state import FactRef, MappingState, PlannedMethodState
from apps.ledger.models import Fact, FactStatus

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


def _money_rank(currency: str) -> Rank:
    def rank(f: Fact) -> int | None:
        label = _label(f)
        if f.unit != "money" or f.currency != currency or _has(label, MONEY_EXCLUDED):
            return None
        if _has(label, REVENUE_WORDS):
            return 0
        if _has(label, VALUE_ADDED_WORDS):
            return 1
        return None

    return rank


def _production_rank(currency: str) -> Rank:
    money = _money_rank(currency)
    return lambda f: 0 if money(f) == 0 else None


def _household_rank(currency: str) -> Rank:
    def rank(f: Fact) -> int | None:
        label = _label(f)
        if f.unit == "money" and f.currency == currency and "household" in label:
            return 0 if ("consumption" in label or "expenditure" in label) else None
        return None

    return rank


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
                "source"
            )
        }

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
        """Best fact per confirmed code; a code nested in an already chosen one is skipped so
        values are not counted twice."""
        official = self.items(geography, "official")
        chosen: list[tuple[Fact, MappingState]] = []
        for m in mappings:
            if any(m["code"].startswith(c["code"]) or c["code"].startswith(m["code"]) for _, c in chosen):
                continue
            fact = self.best([(r, f) for r, f in official if r["code"] == m["code"]], rank)
            if fact is not None:
                chosen.append((fact, m))
        return chosen


def _labels(facts: Iterable[Fact]) -> str:
    return "; ".join(f.label[:160] for f in facts)


class _Builder:
    def __init__(self, spec: MarketSpec, pool: _Pool, mappings: list[MappingState]) -> None:
        self.spec = spec
        self.pool = pool
        self.mappings = mappings
        self.selection = Selection()

    def _mappings(self, geography: str) -> list[MappingState]:
        rows = [m for m in self.mappings if m["geography"] == geography]
        return sorted(rows, key=lambda m: -float(m["confidence"]))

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
    ) -> dict[str, Any]:
        self.selection.slots.setdefault(
            key,
            {
                "key": key,
                "label": label,
                "unit": unit,
                "currency": self.spec.currency if unit == "money" else None,
                "geography": geography,
                "purpose": purpose,
            },
        )
        return {"key": key, "role": role, "required": required}

    def niche_slot(
        self, geography: str, role: str, used: list[MappingState]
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
            )
        ]

    # Methods ---------------------------------------------------------------------------------
    def bottom_up(self, geography: str) -> dict[str, Any] | str:
        mappings = self._mappings(geography)
        g = geo_key(geography)
        used: list[MappingState] = []
        buyers: list[Fact] = []
        if self.spec.buyer_type == "b2c":
            person = self.pool.best(self.pool.items(geography, "official"), _population_rank)
            buyers = [person] if person else []
        if not buyers:
            chosen = self.pool.per_code(geography, mappings, _count_rank)
            buyers = [f for f, _ in chosen]
            used = [m for _, m in chosen]
        if not buyers:
            return f"no official count of buyers for {geography}"
        slots = [
            self.slot(
                f"annual_spend_{g}",
                "annual_spend",
                label=f"Annual spend per buyer on {self.spec.product[:150]}, {geography}",
                unit="money",
                purpose=f"Multiplied by the number of buyers: {_labels(buyers)}.",
                required=True,
                geography=geography,
            ),
            self.slot(
                f"adoption_share_{g}",
                "adoption_share",
                label=f"Share of buyers that buy or could buy the product, {geography}",
                unit="percent",
                purpose=f"Share of these buyers that buy or could buy {self.spec.product}: "
                f"{_labels(buyers)}.",
                required=False,
                geography=geography,
            ),
            *self.niche_slot(geography, "niche_share", used),
        ]
        return {"facts": {"buyers": [str(f.pk) for f in buyers]}, "slots": slots}

    def top_down(self, geography: str) -> dict[str, Any] | str:
        mappings = self._mappings(geography)
        chosen = self.pool.per_code(geography, mappings, _money_rank(self.spec.currency))
        parents = [f for f, _ in chosen]
        used = [m for _, m in chosen]
        if not parents and self.spec.buyer_type == "b2c":
            household = self.pool.best(
                self.pool.items(geography, "official"), _household_rank(self.spec.currency)
            )
            parents = [household] if household else []
        if not parents:
            return f"no official industry value in {self.spec.currency} for {geography}"
        g = geo_key(geography)
        slots = [
            self.slot(
                f"parent_share_{g}",
                "niche_share",
                label=f"Share of the parent industry value spent on the product, {geography}",
                unit="percent",
                purpose=f"Share of this value that is spent on {self.spec.product}: "
                f"{_labels(parents)}.",
                required=True,
                geography=geography,
            ),
            *self.niche_slot(geography, "segment_share", used),
        ]
        return {"facts": {"parent_market": [str(f.pk) for f in parents]}, "slots": slots}

    def supply_side(self, geography: str) -> dict[str, Any] | str:
        money = _money_rank(self.spec.currency)
        suppliers = [
            f
            for r, f in self.pool.items(geography, "official")
            if r["source"] == "sec_edgar" and money(f) is not None
        ]
        if not suppliers:
            return f"no supplier revenue for {geography}"
        slot = self.slot(
            f"supplier_share_{geo_key(geography)}",
            "product_share",
            label=f"Share of supplier revenue from the product, {geography}",
            unit="percent",
            purpose=f"Share of these revenues that comes from {self.spec.product}: "
            f"{_labels(suppliers)}.",
            required=False,
            geography=geography,
        )
        return {"facts": {"supplier_revenue": [str(f.pk) for f in suppliers]}, "slots": [slot]}

    def trade_flow(self, geography: str) -> dict[str, Any] | str:
        mappings = self._mappings(geography)
        production = [
            f for f, _ in self.pool.per_code(geography, mappings, _production_rank(self.spec.currency))
        ]
        if not production:
            return f"no official production value for {geography}"
        trade = [
            f
            for r, f in self.pool.items(geography, "official")
            if r["source"] == "comtrade" and f.unit == "money" and f.currency == self.spec.currency
        ]
        imports = [f for f in trade if "import" in _label(f)]
        exports = [f for f in trade if "export" in _label(f)]
        facts = {"production": [str(f.pk) for f in production]}
        if imports:
            facts["imports"] = [str(f.pk) for f in imports]
        if exports:
            facts["exports"] = [str(f.pk) for f in exports]
        slot = self.slot(
            f"trade_share_{geo_key(geography)}",
            "product_share",
            label=f"Share of apparent consumption that is the product, {geography}",
            unit="percent",
            purpose=f"Share of production + imports − exports that is {self.spec.product}: "
            f"{_labels(production + imports + exports)}.",
            required=False,
            geography=geography,
        )
        return {"facts": facts, "slots": [slot]}

    def published(self, geography: str) -> dict[str, Any] | str:
        items = [
            (r, f)
            for r, f in self.pool.items(geography, "market_size")
            if f.unit == "money" and f.currency == self.spec.currency
        ]
        ranked = sorted(
            (f for _, f in items),
            key=lambda f: (TIER_RANK.get(f.tier, 9), -f.period_end.toordinal(), str(f.pk)),
        )
        if not ranked:
            return f"no published market size in {self.spec.currency} for {geography}"
        fact = ranked[0]
        slot = self.slot(
            f"scope_adjustment_{geo_key(geography)}",
            "scope_adjustment",
            label=f"Share of the published market figure that matches this market, {geography}",
            unit="percent",
            purpose=f"Scope match between {self.spec.product} and the published figure: "
            f"{fact.label[:200]} (tier {fact.tier}).",
            required=False,
            geography=geography,
        )
        return {"facts": {"published_value": [str(fact.pk)]}, "slots": [slot]}


def select(
    spec: MarketSpec,
    plan: list[PlannedMethodState],
    facts: list[FactRef],
    mappings: list[MappingState],
) -> Selection:
    builder = _Builder(spec, _Pool(facts), mappings)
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
                }
            )
        if drafts:
            selection.drafts.extend(drafts)
        else:
            # Slots added for geographies before the gap are not needed.
            selection.slots = slots_before
    return selection
