"""Shared evaluation helpers: run one question end to end and check lineage.

Used by ``run_evaluation`` (the Phase 2 gate), ``run_estimate`` and ``run_accuracy`` (the accuracy
benchmark). Scoring and case loading are pure and live in ``apps.agent.benchmark``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from apps.accounts.models import User
from apps.calc.lineage import LineageReport, _check_node
from apps.estimates.models import Estimate, EstimateResult, MethodRun, MethodRunStatus
from apps.ledger.models import Fact
from core.roles import ANALYST

DEFAULT_EMAIL = "eval-gate@tamsquare.local"


@dataclass
class LineageMetrics:
    numbers_total: int = 0
    numbers_resolved: int = 0
    tier_d_central: bool = False
    problems: list[str] = field(default_factory=list)

    @property
    def percent(self) -> Decimal:
        if not self.numbers_total:
            return Decimal(0)
        return (Decimal(100) * self.numbers_resolved / self.numbers_total).quantize(Decimal("0.1"))


def lineage_metrics(estimate: Estimate, revision: int) -> LineageMetrics:
    """Every displayed result number must recompute from facts and assumptions."""
    metrics = LineageMetrics()
    runs = list(
        MethodRun.objects.filter(
            estimate=estimate, revision=revision, status=MethodRunStatus.SUCCEEDED
        ).select_related("output_node")
    )
    resolved: dict[str, list[MethodRun]] = {}
    for run in runs:
        metrics.numbers_total += 3
        report = LineageReport()
        if run.output_node is None:
            metrics.problems.append(f"{run.measure} {run.method}: no output node")
            continue
        _check_node(run.output_node, report, set())
        if run.value_base != run.output_node.value_base:
            report.problems.append("method run differs from its output node")
        if report.problems:
            metrics.problems.extend(f"{run.measure} {run.method}: {p}" for p in report.problems)
            continue
        metrics.numbers_resolved += 3
        resolved.setdefault(run.measure, []).append(run)
        tiers = set(Fact.objects.filter(pk__in=report.facts).values_list("tier", flat=True))
        if run.weight and run.weight > 0 and "D" in tiers:
            metrics.tier_d_central = True
            metrics.problems.append(f"{run.measure} {run.method}: tier D fact with weight > 0")
    for result in EstimateResult.objects.filter(estimate=estimate, revision=revision):
        metrics.numbers_total += 3
        contributing = [r for r in resolved.get(result.measure, []) if r.weight] or resolved.get(
            result.measure, []
        )
        bases = [r.value_base for r in contributing if r.value_base is not None]
        if bases and min(bases) <= result.value_base <= max(bases):
            metrics.numbers_resolved += 3
        else:
            metrics.problems.append(f"result {result.measure} is not backed by its method runs")
    return metrics


def money(value: Decimal | None, currency: str = "") -> str:
    if value is None:
        return "-"
    for scale, suffix in ((Decimal(10**9), "B"), (Decimal(10**6), "M"), (Decimal(10**3), "K")):
        if abs(value) >= scale:
            return f"{currency} {value / scale:,.2f}{suffix}".strip()
    return f"{currency} {value:,.0f}".strip()


def eval_user(email: str) -> User:
    user = User.objects.filter(email=email).first()
    if user is None:
        user = User.objects.create_user(email, display_name="Evaluation run", role=ANALYST)
    return user


def run_question(
    question: str, user: User, confidentiality: str = "internal"
) -> tuple[Estimate, str | None]:
    """Create an estimate for ``question`` and run the whole graph, confirming codes automatically.

    Returns the refreshed estimate and, if the graph raised, a short description of the error
    (the run is reported and the caller carries on with the next question).
    """
    from apps.agent.tasks import run_graph

    estimate = Estimate.objects.create(
        question=question, created_by=user, confidentiality=confidentiality
    )
    exception: str | None = None
    try:
        run_graph(str(estimate.pk), auto_confirm=True)
    except Exception as exc:  # report and continue with the next question
        exception = f"{type(exc).__name__}: {str(exc)[:200]}"
    estimate.refresh_from_db()
    return estimate, exception
