"""Phase 2 gate: run the evaluation questions end to end and report lineage integrity.

    python manage.py run_evaluation                         # data/benchmarks/questions.csv
    python manage.py run_evaluation --only us_vet_pm_software --email eval@tamsquare.local

Per question: status (error code), TAM range and grade, the share of result numbers (results
and method-run values) that resolve to ledger records by recomputation, and whether any
tier D fact fed a method with non-zero weight (which would mean it set a central value).
"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

from apps.accounts.models import User
from apps.calc.lineage import LineageReport, _check_node
from apps.estimates.models import Estimate, EstimateResult, MethodRun, MethodRunStatus
from apps.ledger.models import Fact
from core.roles import ANALYST

DEFAULT_CSV = Path(settings.BASE_DIR) / "data" / "benchmarks" / "questions.csv"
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


class Command(BaseCommand):
    help = "Run the evaluation questions end to end (Phase 2 gate)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--csv", default=str(DEFAULT_CSV))
        parser.add_argument("--email", default=DEFAULT_EMAIL)
        parser.add_argument("--only", nargs="*", default=None, help="Question ids to run.")
        parser.add_argument("--limit", type=int, default=None)
        parser.add_argument(
            "--confidentiality", choices=["public", "internal", "confidential"], default=None
        )
        parser.add_argument("--json-out", default=None, help="Write the report as JSON here.")

    def handle(self, *args: Any, **options: Any) -> None:
        from apps.agent.tasks import run_graph

        with open(options["csv"], newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        if options["only"]:
            rows = [r for r in rows if r["id"] in options["only"]]
        if options["limit"]:
            rows = rows[: options["limit"]]
        user = eval_user(options["email"])
        report: list[dict[str, Any]] = []
        for row in rows:
            self.stdout.write(f"\n=== {row['id']}: {row['question']}")
            estimate = Estimate.objects.create(
                question=row["question"],
                created_by=user,
                confidentiality=options["confidentiality"]
                or row.get("confidentiality")
                or "internal",
            )
            entry: dict[str, Any] = {"id": row["id"], "estimate_id": str(estimate.pk)}
            try:
                run_graph(str(estimate.pk), auto_confirm=True)
            except Exception as exc:  # report and continue with the next question
                entry["exception"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            estimate.refresh_from_db()
            entry.update(self._summarise(estimate, row))
            report.append(entry)
            self._print(entry)
        self._totals(report)
        if options["json_out"]:
            Path(options["json_out"]).write_text(json.dumps(report, indent=2, default=str))

    def _summarise(self, estimate: Estimate, row: dict[str, str]) -> dict[str, Any]:
        out: dict[str, Any] = {"status": estimate.status, "error_code": estimate.error_code}
        codes = [
            f"{m.geography}:{m.industry_code.system.slug}:{m.industry_code.code}"
            for m in estimate.code_mappings.filter(confirmed=True).select_related(
                "industry_code__system"
            )
        ]
        out["codes"] = codes
        hint = (row.get("expected_code_hint") or "").strip()
        out["code_hint_matched"] = bool(hint) and any(
            c.split(":")[-1].startswith(h.strip()) for c in codes for h in hint.split("|")
        )
        revision = estimate.current_revision
        tam = estimate.results.filter(revision=revision, measure="TAM").first()
        if tam is not None:
            out["tam"] = {
                "low": money(tam.value_low, tam.currency),
                "base": money(tam.value_base, tam.currency),
                "high": money(tam.value_high, tam.currency),
                "grade": tam.grade,
                "divergence": tam.divergence_flag,
            }
            metrics = lineage_metrics(estimate, revision)
            out["lineage"] = {**asdict(metrics), "percent": str(metrics.percent)}
        return out

    def _print(self, e: dict[str, Any]) -> None:
        w = self.stdout.write
        w(f"status: {e['status']}" + (f" ({e['error_code']})" if e.get("error_code") else ""))
        if e.get("exception"):
            w(self.style.ERROR(f"exception: {e['exception']}"))
        w(f"codes: {', '.join(e['codes']) or '-'} (hint matched: {e['code_hint_matched']})")
        if "tam" in e:
            t = e["tam"]
            w(f"TAM: {t['low']} / {t['base']} / {t['high']}  grade {t['grade']}")
            lin = e["lineage"]
            w(
                f"lineage: {lin['numbers_resolved']}/{lin['numbers_total']} numbers resolve "
                f"({lin['percent']}%); tier D set a central value: {lin['tier_d_central']}"
            )
            for p in lin["problems"][:5]:
                w(f"  - {p}")

    def _totals(self, report: list[dict[str, Any]]) -> None:
        done = [e for e in report if e["status"] == "completed"]
        total = sum(e["lineage"]["numbers_total"] for e in report if "lineage" in e)
        resolved = sum(e["lineage"]["numbers_resolved"] for e in report if "lineage" in e)
        tier_d = any(e.get("lineage", {}).get("tier_d_central") for e in report)
        pct = f"{100 * resolved / total:.1f}%" if total else "n/a"
        self.stdout.write(
            f"\n{len(done)}/{len(report)} completed; numbers resolving to ledger records: "
            f"{resolved}/{total} ({pct}); tier D set a central value: {tier_d}"
        )
        gate = len(done) == len(report) and total and resolved == total and not tier_d
        style = self.style.SUCCESS if gate else self.style.WARNING
        self.stdout.write(style(f"Phase 2 gate: {'PASS' if gate else 'NOT MET'}"))
