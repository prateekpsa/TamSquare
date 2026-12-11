"""LangGraph wiring (architecture.md §4.3): ten nodes in order, interrupt before
await_confirmation, PostgreSQL checkpointing keyed by Estimate.langgraph_thread_id.

A failed or cancelled node sets `halt` and the graph ends. Tests install a MemorySaver with
use_checkpointer(); otherwise settings.AGENT_CHECKPOINTER ("postgres", default, or "memory")
decides.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from django.conf import settings
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from apps.agent.nodes import (
    await_confirmation,
    calculate,
    fetch_official,
    gather_evidence,
    map_codes,
    parse_question,
    plan_methods,
    propose_assumptions,
    triangulate_and_grade,
    write_report,
)
from apps.agent.nodes.common import as_node
from apps.agent.state import AgentState
from apps.estimates.models import StepName

NODES: tuple[tuple[str, Callable[..., Any]], ...] = (
    (StepName.PARSE_QUESTION, parse_question.run),
    (StepName.MAP_CODES, map_codes.run),
    (StepName.AWAIT_CONFIRMATION, await_confirmation.run),
    (StepName.PLAN_METHODS, plan_methods.run),
    (StepName.FETCH_OFFICIAL, fetch_official.run),
    (StepName.GATHER_EVIDENCE, gather_evidence.run),
    (StepName.PROPOSE_ASSUMPTIONS, propose_assumptions.run),
    (StepName.CALCULATE, calculate.run),
    (StepName.TRIANGULATE_AND_GRADE, triangulate_and_grade.run),
    (StepName.WRITE_REPORT, write_report.run),
)
INTERRUPT_BEFORE = (str(StepName.AWAIT_CONFIRMATION),)


def _route(next_node: str) -> Callable[[AgentState], str]:
    def route(state: AgentState) -> str:
        return END if state.get("halt") else next_node

    return route


def build_graph(checkpointer: BaseCheckpointSaver[Any]) -> Any:
    graph = StateGraph(AgentState)
    names = [str(name) for name, _ in NODES]
    for name, fn in NODES:
        graph.add_node(str(name), as_node(str(name), fn))  # type: ignore[call-overload]
    graph.add_edge(START, names[0])
    for current, following in zip(names, [*names[1:], END], strict=True):
        if following == END:
            graph.add_edge(current, END)
        else:
            graph.add_conditional_edges(current, _route(following), [following, END])
    return graph.compile(checkpointer=checkpointer, interrupt_before=list(INTERRUPT_BEFORE))


_override: BaseCheckpointSaver[Any] | None = None
_memory: MemorySaver | None = None
_postgres_ready = False


def use_checkpointer(saver: BaseCheckpointSaver[Any] | None) -> None:
    """Install a checkpointer for this process (tests). None restores the configured one."""
    global _override
    _override = saver


def postgres_conninfo(alias: str = "default") -> str:
    from psycopg.conninfo import make_conninfo

    db = settings.DATABASES[alias]
    params = {
        "dbname": db.get("NAME"),
        "user": db.get("USER"),
        "password": db.get("PASSWORD"),
        "host": db.get("HOST"),
        "port": str(db.get("PORT") or ""),
    }
    options = db.get("OPTIONS") or {}
    if options.get("sslmode"):
        params["sslmode"] = options["sslmode"]
    return make_conninfo(**{k: v for k, v in params.items() if v})


@contextmanager
def checkpointer() -> Iterator[BaseCheckpointSaver[Any]]:
    global _memory, _postgres_ready
    if _override is not None:
        yield _override
        return
    if getattr(settings, "AGENT_CHECKPOINTER", "postgres") == "memory":
        _memory = _memory or MemorySaver()
        yield _memory
        return
    from langgraph.checkpoint.postgres import PostgresSaver

    if not _postgres_ready:
        # setup() runs CREATE TABLE IF NOT EXISTS, which needs CREATE on the schema even when
        # the table exists. The runtime role has no DDL rights, so use the owner connection
        # when one is configured (DATABASE_OWNER_URL).
        setup_alias = "owner" if "owner" in settings.DATABASES else "default"
        with PostgresSaver.from_conn_string(postgres_conninfo(setup_alias)) as setup_saver:
            setup_saver.setup()
        _postgres_ready = True
    with PostgresSaver.from_conn_string(postgres_conninfo()) as saver:
        yield saver
