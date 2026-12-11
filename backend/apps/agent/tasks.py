"""Celery entry points (Contract 5) and the plain functions behind them.

run_estimate.delay(id)     start the graph; it stops at await_confirmation (codes_proposed)
resume_estimate.delay(id)  continue after services.confirm_codes
retry_estimate.delay(id)   re-run a failed estimate (services.retry_estimate set it active again)
regenerate_narrative.delay(id)   rewrite the report for the current revision after an edit
                                 recalculated it (services.recalculate marked the old one stale)
run_graph(id, auto_confirm=False)   same as run_estimate, synchronous (CLI, tests);
                                    auto_confirm accepts the proposed codes and finishes
"""

from __future__ import annotations

from typing import Any

from celery import shared_task
from django.db import transaction

from apps.agent.graph import INTERRUPT_BEFORE, build_graph, checkpointer
from apps.agent.nodes import deps
from apps.agent.state import initial_state
from apps.audit.services import record_event
from apps.estimates.models import CodeMapping, Estimate, EstimateStatus
from core.logging import get_logger

log = get_logger(__name__)

TERMINAL = frozenset({EstimateStatus.COMPLETED, EstimateStatus.FAILED, EstimateStatus.CANCELLED})


def _thread_id(estimate: Estimate) -> str:
    if not estimate.langgraph_thread_id:
        estimate.langgraph_thread_id = f"estimate-{estimate.pk}"
        estimate.save(update_fields=["langgraph_thread_id", "updated_at"])
    return estimate.langgraph_thread_id


def _waiting_for_codes(snapshot: Any) -> bool:
    return bool(snapshot.next) and tuple(snapshot.next) == INTERRUPT_BEFORE


def auto_confirm_codes(estimate: Estimate) -> None:
    """Accept the agent's proposals as the owner would (CLI --auto-confirm, evaluation)."""
    from apps.agent.nodes.map_codes import most_specific

    rows = list(
        CodeMapping.objects.filter(estimate=estimate).select_related("industry_code__system")
    )
    groups: dict[tuple[str, str], list[str]] = {}
    for m in rows:
        groups.setdefault((m.geography, m.industry_code.system.slug), []).append(
            m.industry_code.code
        )
    keep = {g: most_specific(codes) for g, codes in groups.items()}
    # A code is confirmed only if no more specific code of it is mapped for that geography.
    ids = [
        m.pk
        for m in rows
        if not m.confirmed
        and m.industry_code.code in keep[(m.geography, m.industry_code.system.slug)]
    ]
    with transaction.atomic():
        CodeMapping.objects.filter(pk__in=ids).update(
            confirmed=True, confirmed_by=estimate.created_by
        )
        deps.set_status(estimate, EstimateStatus.RUNNING)
        record_event(
            "estimate.codes_confirmed",
            "estimate",
            str(estimate.pk),
            actor=estimate.created_by,
            data={"auto_confirm": True},
        )


def run_graph(
    estimate_id: str, *, auto_confirm: bool = False, resume: bool = False
) -> dict[str, Any]:
    """Run (or continue) the graph for one estimate; returns the final graph state values.

    Stops at the code-confirmation interrupt unless auto_confirm (or resume, used after
    services.confirm_codes) is set. A run that stopped inside a step resumes from its last
    checkpoint without redoing earlier steps.
    """
    estimate = Estimate.objects.get(pk=estimate_id)
    if estimate.status in TERMINAL:
        log.info("agent_run_skipped", estimate=estimate_id, status=estimate.status)
        return {}
    config = {"configurable": {"thread_id": _thread_id(estimate)}}
    with checkpointer() as saver:
        graph = build_graph(saver)
        snapshot = graph.get_state(config)
        if not snapshot.values:
            graph.invoke(initial_state(str(estimate.pk)), config)
        elif snapshot.next and not _waiting_for_codes(snapshot):
            graph.invoke(None, config)  # continue after a crash inside a step
        snapshot = graph.get_state(config)
        if _waiting_for_codes(snapshot) and (auto_confirm or resume):
            estimate.refresh_from_db()
            if estimate.status == EstimateStatus.AWAITING_CONFIRMATION and auto_confirm:
                auto_confirm_codes(estimate)
            if estimate.status == EstimateStatus.AWAITING_CONFIRMATION and not auto_confirm:
                log.info("agent_resume_waiting", estimate=estimate_id)
                return dict(snapshot.values)
            graph.invoke(None, config)
            snapshot = graph.get_state(config)
        return dict(snapshot.values)


def resume_graph(estimate_id: str) -> dict[str, Any]:
    return run_graph(estimate_id, resume=True)


def _failure_checkpoint(graph: Any, config: dict[str, Any]) -> Any | None:
    """The checkpoint taken just before the step that failed, or None.

    A failing node ends the graph with `halt` set, so the newest checkpoint that still had a
    step to run (and no halt) is the one whose next step is the failed node. Re-invoking the
    graph from it runs that step again and everything after it; earlier steps are not repeated.
    """
    for snapshot in graph.get_state_history(config):
        if snapshot.next and not snapshot.values.get("halt"):
            return snapshot
    return None


def retry_graph(estimate_id: str) -> dict[str, Any]:
    """Re-run a failed estimate (services.retry_estimate has made it active again).

    1. The run stopped inside a step (no halt): continue from its checkpoint.
    2. A node failed (halt = failed): resume from the checkpoint before that node. Facts are
       recorded once per natural key and each step is safe to run again (the same property
       crash-resume relies on), so no ledger row is duplicated.
    3. No usable checkpoint (nothing stored, or the thread was lost): drop the thread and start
       from scratch. Stored facts are reused through their natural keys.
    Stops at the code-confirmation interrupt like run_graph, unless the codes were confirmed.
    """
    estimate = Estimate.objects.get(pk=estimate_id)
    if estimate.status in TERMINAL:
        log.info("agent_run_skipped", estimate=estimate_id, status=estimate.status)
        return {}
    config = {"configurable": {"thread_id": _thread_id(estimate)}}
    with checkpointer() as saver:
        graph = build_graph(saver)
        snapshot = graph.get_state(config)
        if _waiting_for_codes(snapshot):
            mode = "waiting"
            if CodeMapping.objects.filter(estimate=estimate, confirmed=True).exists():
                deps.set_status(estimate, EstimateStatus.RUNNING)
                graph.invoke(None, config)
            else:
                deps.set_status(estimate, EstimateStatus.AWAITING_CONFIRMATION)
        elif snapshot.values and snapshot.values.get("halt") != "failed" and snapshot.next:
            mode = "continue"
            graph.invoke(None, config)
        else:
            target = _failure_checkpoint(graph, config) if snapshot.values else None
            if target is not None:
                mode = "resume"
                graph.invoke(None, target.config)
            else:
                mode = "restart"
                saver.delete_thread(config["configurable"]["thread_id"])
                if estimate.status != EstimateStatus.QUEUED:
                    deps.set_status(estimate, EstimateStatus.QUEUED)
                graph.invoke(initial_state(str(estimate.pk)), config)
        log.info("agent_retry", estimate=estimate_id, mode=mode)
        snapshot = graph.get_state(config)
        estimate.refresh_from_db()
        # The codes were confirmed before the run failed (status running): pass the interrupt.
        if _waiting_for_codes(snapshot) and estimate.status == EstimateStatus.RUNNING:
            graph.invoke(None, config)
            snapshot = graph.get_state(config)
        return dict(snapshot.values)


def _safely(fn: Any, estimate_id: str) -> None:
    try:
        fn(estimate_id)
    except Exception:
        log.exception("agent_run_failed", estimate=estimate_id)
        estimate = Estimate.objects.filter(pk=estimate_id).first()
        if estimate is not None and estimate.status not in TERMINAL:
            deps.set_status(estimate, EstimateStatus.FAILED, error_code="internal_error")


@shared_task(name="agent.run_estimate")
def run_estimate(estimate_id: str) -> None:
    _safely(run_graph, estimate_id)


@shared_task(name="agent.resume_estimate")
def resume_estimate(estimate_id: str) -> None:
    _safely(resume_graph, estimate_id)


@shared_task(name="agent.retry_estimate")
def retry_estimate(estimate_id: str) -> None:
    _safely(retry_graph, estimate_id)


def regenerate_narrative_for(estimate_id: str) -> dict[str, Any] | None:
    """Write the report for the estimate's current revision from its stored results.

    Stops quietly if the estimate is gone, is not completed, or another edit has moved on to a
    newer revision while the model was writing (that edit queued its own run).
    """
    from apps.agent.nodes import write_report

    estimate = Estimate.objects.filter(pk=estimate_id).first()
    if estimate is None or estimate.status != EstimateStatus.COMPLETED:
        return None
    revision = estimate.current_revision

    def still_current() -> bool:
        return Estimate.objects.filter(pk=estimate_id, current_revision=revision).exists()

    state = write_report.state_from_db(estimate, revision)
    return write_report.write_narrative(estimate, state, revision, still_current)


@shared_task(name="agent.regenerate_narrative")
def regenerate_narrative(estimate_id: str) -> None:
    try:
        regenerate_narrative_for(estimate_id)
    except Exception:
        # The figures are already current; the stale banner stays and the log says why.
        log.exception("narrative_regeneration_failed", estimate=estimate_id)
