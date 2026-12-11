"""Formula registry: formula_id → versioned function with typed inputs.

Never change a published formula version; add `v2` (file_structure.md §6).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from apps.calc.ranges import Range

# Units an input role may take.
COUNT_UNITS = frozenset({"count", "persons", "quantity"})
MONEY = frozenset({"money"})
PERCENT = frozenset({"percent"})


@dataclass(frozen=True)
class InputSpec:
    role: str
    label: str
    units: frozenset[str]
    required: bool = True
    multiple: bool = False  # several values of this role are allowed (summed or multiplied)


FormulaFn = Callable[[Mapping[str, list[Range]]], Range]


@dataclass(frozen=True)
class Formula:
    id: str  # e.g. "bottom_up.v1"
    measure: str  # TAM | SAM | SOM
    method: str  # bottom_up | top_down | supply_side | trade_flow | published
    route: str | None  # SAM/SOM route; None for TAM
    label: str
    expression: str  # human-readable, shown in the method tree
    inputs: tuple[InputSpec, ...]
    output_unit: str
    fn: FormulaFn

    def spec(self, role: str) -> InputSpec:
        for s in self.inputs:
            if s.role == role:
                return s
        raise KeyError(f"{self.id} has no input role {role!r}")


REGISTRY: dict[str, Formula] = {}


def register(formula: Formula) -> Formula:
    if formula.id in REGISTRY:
        raise ValueError(f"formula {formula.id} is already registered")
    REGISTRY[formula.id] = formula
    return formula


def get_formula(formula_id: str) -> Formula:
    _load()
    try:
        return REGISTRY[formula_id]
    except KeyError:
        raise KeyError(f"unknown formula {formula_id!r}") from None


def all_formulas() -> dict[str, Formula]:
    _load()
    return dict(REGISTRY)


def _load() -> None:
    # Importing the modules registers their formulas.
    from apps.calc.formulas import aggregate, fx, growth, sam, som, tam  # noqa: F401
