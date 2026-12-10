"""Graph state for the estimate agent (architecture.md §4.3).

Only JSON-friendly values (str, int, bool, list, dict, None) live in the state, so the
PostgreSQL checkpointer can store it without custom serialisers. Records (facts, assumptions,
code mappings) are referenced by id and re-read from the database by each node.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

Halt = Literal["failed", "cancelled"]


class MappingState(TypedDict):
    """A code mapping as the agent proposed or the user confirmed it."""

    id: str
    geography: str
    system: str
    code: str
    title: str
    confidence: str
    is_niche: bool


class FactRef(TypedDict):
    """A fact gathered during this run and why it was gathered.

    category: "official" (connector), or an evidence category ("price", "adoption",
    "market_size"). code: the mapped industry code the query used (None for global series).
    """

    id: str
    geography: str
    category: str
    source: str
    code: str | None


class PlannedMethodState(TypedDict):
    method: str
    formula_id: str
    rationale: str


class AgentState(TypedDict, total=False):
    estimate_id: str
    # MarketSpec as JSON (api_contracts.md §4.2); method_plan lives on Estimate.spec, not here.
    spec: dict[str, Any] | None
    mappings: list[MappingState]
    method_plan: list[PlannedMethodState]
    facts: list[FactRef]
    # Method drafts: facts chosen per role and assumption slots (see nodes/binding.py).
    selection: list[dict[str, Any]]
    assumption_keys: list[str]
    revision: int | None
    results: dict[str, dict[str, Any]]
    insufficient: str | None  # reason when no method can set a central value
    errors: Annotated[list[str], operator.add]  # non-fatal problems, appended by every node
    halt: Halt | None
    error_code: str | None


def initial_state(estimate_id: str) -> AgentState:
    return AgentState(
        estimate_id=estimate_id,
        spec=None,
        mappings=[],
        method_plan=[],
        facts=[],
        selection=[],
        assumption_keys=[],
        revision=None,
        results={},
        insufficient=None,
        errors=[],
        halt=None,
        error_code=None,
    )
