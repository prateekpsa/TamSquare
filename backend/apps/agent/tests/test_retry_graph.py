"""retry_graph: a failed estimate resumes from the checkpoint before the failed step.

The ten real nodes are replaced by counters with the real step names, so what is tested is the
runner (apps.agent.tasks), the checkpoints (in memory) and the real event/status code.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from django.test import TestCase
from langgraph.checkpoint.memory import MemorySaver

from apps.accounts.models import User
from apps.agent import graph, tasks
from apps.agent.nodes.common import NodeFailure, StepOutput
from apps.estimates import services
from apps.estimates.models import Estimate, EstimateEvent, EstimateStatus, StepName
from apps.estimates.tests.helpers import patch_background
from tests.factories import EstimateFactory

pytestmark = pytest.mark.django_db

ORDER = [str(name) for name, _ in graph.NODES]


class Script:
    """Counts node runs; a step in `failures` raises NodeFailure that many more times."""

    def __init__(self) -> None:
        self.calls: Counter[str] = Counter()
        self.failures: Counter[str] = Counter()
        self.crash: set[str] = set()

    def node(self, step: str) -> Callable[[Estimate, Any], StepOutput]:
        def run(estimate: Estimate, state: Any) -> StepOutput:
            self.calls[step] += 1
            if step in self.crash:
                self.crash.discard(step)
                raise KeyboardInterrupt  # the worker is killed: not caught as a step failure
            if self.failures[step] > 0:
                self.failures[step] -= 1
                raise NodeFailure("dependency_unavailable", f"{step} is down")
            if step == StepName.MAP_CODES:
                return StepOutput(status_after=EstimateStatus.AWAITING_CONFIRMATION)
            if step == StepName.AWAIT_CONFIRMATION:
                if estimate.status != EstimateStatus.RUNNING:
                    from apps.estimates import events

                    events.set_status(estimate, EstimateStatus.RUNNING)
                return StepOutput()
            if step == StepName.WRITE_REPORT:
                return StepOutput(status_after=EstimateStatus.COMPLETED)
            return StepOutput()

        return run


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch) -> Iterator[Script]:
    memory = MemorySaver()
    graph.use_checkpointer(memory)
    s = Script()
    monkeypatch.setattr(graph, "NODES", tuple((name, s.node(str(name))) for name in ORDER))
    s.saver = memory  # type: ignore[attr-defined]
    yield s
    graph.use_checkpointer(None)


@pytest.fixture
def estimate(analyst: User) -> Estimate:
    return EstimateFactory.create(created_by=analyst, status=EstimateStatus.QUEUED)


def start(estimate: Estimate) -> Estimate:
    tasks.run_graph(str(estimate.pk), auto_confirm=True)
    estimate.refresh_from_db()
    return estimate


def retry(estimate: Estimate, analyst: User, monkeypatch: pytest.MonkeyPatch) -> Estimate:
    """What the API does (status, events, audit), then the worker task body."""
    patch_background(monkeypatch)
    with TestCase.captureOnCommitCallbacks(execute=False):
        services.retry_estimate(estimate=estimate, user=analyst)
    tasks.retry_graph(str(estimate.pk))
    estimate.refresh_from_db()
    return estimate


def test_resumes_at_the_failed_step_without_repeating_earlier_ones(
    script: Script, estimate: Estimate, analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    script.failures[StepName.CALCULATE] = 1
    start(estimate)
    assert estimate.status == EstimateStatus.FAILED
    assert estimate.error_code == "dependency_unavailable"
    assert script.calls[StepName.GATHER_EVIDENCE] == 1

    retry(estimate, analyst, monkeypatch)

    assert estimate.status == EstimateStatus.COMPLETED
    assert estimate.error_code is None
    assert script.calls[StepName.CALCULATE] == 2
    # Every step before the failure ran once; the ones after it ran once.
    assert {s: script.calls[s] for s in ORDER if s != StepName.CALCULATE} == dict.fromkeys(
        (s for s in ORDER if s != StepName.CALCULATE), 1
    )


def test_failure_in_the_first_step_resumes_from_the_start(
    script: Script, estimate: Estimate, analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    script.failures[StepName.PARSE_QUESTION] = 1
    start(estimate)
    assert estimate.status == EstimateStatus.FAILED

    retry(estimate, analyst, monkeypatch)

    # Parsed again, then the run waits for the user at the code-confirmation step.
    assert script.calls[StepName.PARSE_QUESTION] == 2
    assert script.calls[StepName.MAP_CODES] == 1
    assert estimate.status == EstimateStatus.AWAITING_CONFIRMATION


def test_failure_after_confirmation_does_not_ask_for_the_codes_again(
    script: Script, estimate: Estimate, analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    script.failures[StepName.AWAIT_CONFIRMATION] = 1
    start(estimate)
    assert estimate.status == EstimateStatus.FAILED

    retry(estimate, analyst, monkeypatch)

    assert estimate.status == EstimateStatus.COMPLETED
    assert script.calls[StepName.AWAIT_CONFIRMATION] == 2
    assert script.calls[StepName.MAP_CODES] == 1


def test_two_failures_in_a_row_can_each_be_retried(
    script: Script, estimate: Estimate, analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    script.failures[StepName.FETCH_OFFICIAL] = 2
    start(estimate)

    retry(estimate, analyst, monkeypatch)
    assert estimate.status == EstimateStatus.FAILED  # failed again, on the same step
    retry(estimate, analyst, monkeypatch)

    assert estimate.status == EstimateStatus.COMPLETED
    assert script.calls[StepName.FETCH_OFFICIAL] == 3
    assert script.calls[StepName.PLAN_METHODS] == 1
    assert services.retry_count(estimate) == 2


def test_a_worker_crash_marked_failed_continues_from_its_checkpoint(
    script: Script, estimate: Estimate, analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    script.crash.add(StepName.CALCULATE)
    with pytest.raises(KeyboardInterrupt):
        start(estimate)
    # What tasks._safely does when the run raises: the estimate is marked failed.
    from apps.estimates import events

    estimate.refresh_from_db()
    events.set_status(estimate, EstimateStatus.FAILED, error_code="internal_error")

    retry(estimate, analyst, monkeypatch)

    assert estimate.status == EstimateStatus.COMPLETED
    assert script.calls[StepName.CALCULATE] == 2
    assert script.calls[StepName.PARSE_QUESTION] == 1


def test_without_a_checkpoint_the_graph_restarts_from_scratch(
    script: Script, estimate: Estimate, analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Failed, but the checkpoints are gone (thread lost, or the failure came before any).
    estimate.status = EstimateStatus.FAILED
    estimate.error_code = "internal_error"
    estimate.save()

    retry(estimate, analyst, monkeypatch)

    assert script.calls[StepName.PARSE_QUESTION] == 1
    assert estimate.status == EstimateStatus.AWAITING_CONFIRMATION


def test_status_events_let_sse_clients_follow_the_restart(
    script: Script, estimate: Estimate, analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    script.failures[StepName.PLAN_METHODS] = 1
    start(estimate)
    retry(estimate, analyst, monkeypatch)

    kinds = list(
        EstimateEvent.objects.filter(estimate=estimate)
        .order_by("id")
        .values_list("event_type", flat=True)
    )
    assert kinds.index("failed") < kinds.index("retried") < len(kinds) - 1
    after = kinds[kinds.index("retried") :]
    assert "step_started" in after and after[-1] == "completed"


def test_retry_of_a_finished_estimate_is_skipped(script: Script, estimate: Estimate) -> None:
    start(estimate)
    assert estimate.status == EstimateStatus.COMPLETED
    before = dict(script.calls)
    assert tasks.retry_graph(str(estimate.pk)) == {}
    assert dict(script.calls) == before
