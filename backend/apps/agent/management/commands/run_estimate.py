"""Run one estimate end to end from the command line.

    python manage.py run_estimate "TAM for veterinary PM software in the US, 2026" \
        --email analyst@example.com --auto-confirm [--confidentiality confidential]
    python manage.py run_estimate --resume <estimate id>      # after confirming codes in the API

Without --auto-confirm the run stops at the code-confirmation checkpoint and prints the
proposed codes.
"""

from __future__ import annotations

import html
import re
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.agent.management.commands.run_evaluation import (
    FRESH_HELP,
    apply_fresh,
    eval_user,
    lineage_metrics,
    money,
)
from apps.calc.lineage import verify_lineage
from apps.estimates.models import Estimate
from apps.estimates.narrative import narrative_html


class Command(BaseCommand):
    help = "Run the estimate agent for one question (Phase 2)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("question", nargs="?", default=None)
        parser.add_argument("--email", default=None, help="Owner (created as analyst if new).")
        parser.add_argument("--auto-confirm", action="store_true", help="Accept proposed codes.")
        parser.add_argument(
            "--confidentiality",
            choices=["public", "internal", "confidential"],
            default="internal",
        )
        parser.add_argument("--resume", default=None, metavar="ESTIMATE_ID")
        parser.add_argument("--fresh", action="store_true", help=FRESH_HELP)

    def handle(self, *args: Any, **options: Any) -> None:
        from apps.agent.tasks import run_graph

        if options["fresh"]:
            apply_fresh()
        if options["resume"]:
            estimate = Estimate.objects.get(pk=options["resume"])
            run_graph(str(estimate.pk), auto_confirm=options["auto_confirm"], resume=True)
        else:
            question = (options["question"] or "").strip()
            if not 10 <= len(question) <= 2000:
                raise CommandError("the question must be 10–2000 characters")
            if not options["email"]:
                raise CommandError("--email is required")
            estimate = Estimate.objects.create(
                question=question,
                created_by=eval_user(options["email"]),
                confidentiality=options["confidentiality"],
            )
            self.stdout.write(f"Estimate {estimate.pk}")
            run_graph(str(estimate.pk), auto_confirm=options["auto_confirm"])
        estimate.refresh_from_db()
        self._print(estimate)
        if estimate.status == "failed":
            raise CommandError(f"estimate failed: {estimate.error_code}")

    def _print(self, estimate: Estimate) -> None:
        w = self.stdout.write
        w(
            f"\nStatus: {estimate.status}"
            + (f" ({estimate.error_code})" if estimate.error_code else "")
        )
        for step in estimate.steps.order_by("id"):
            w(f"  {step.step:<22} {step.status:<10} {step.detail}")
        mappings = estimate.code_mappings.select_related("industry_code__system")
        w("Codes:")
        for m in mappings.order_by("geography", "-confidence"):
            w(
                f"  {m.geography} {m.industry_code.system.slug} {m.industry_code.code} "
                f"{m.industry_code.title} (confidence {m.confidence}, niche {m.is_niche}, "
                f"confirmed {m.confirmed})"
            )
        if estimate.status == "awaiting_confirmation":
            w(
                f"Confirm codes via POST /api/v1/estimates/{estimate.pk}/code-mappings/confirm, "
                f"then: manage.py run_estimate --resume {estimate.pk}"
            )
            return
        revision = estimate.current_revision
        w("Assumptions:")
        for a in estimate.assumptions.order_by("key"):
            w(
                f"  {a.key}: {a.value_low:f} / {a.value_base:f} / {a.value_high:f} "
                f"{a.currency or a.unit} — {a.rationale[:120]}"
            )
        w("Method runs:")
        for r in estimate.method_runs.filter(revision=revision).order_by("measure", "method"):
            w(
                f"  {r.measure} {r.method:<12} {r.status:<17} "
                f"{money(r.value_base, estimate.currency)} weight {r.weight} {r.notes[:120]}"
            )
        w("Results:")
        for res in estimate.results.filter(revision=revision).order_by("measure"):
            w(
                f"  {res.measure}: {money(res.value_low, res.currency)} / "
                f"{money(res.value_base, res.currency)} / {money(res.value_high, res.currency)}"
                f"  grade {res.grade}, divergence {res.divergence_flag}"
            )
        narrative = estimate.narratives.filter(revision=revision).first()
        if narrative is not None:
            # The template keeps placeholders; print the rendered text with the numbers.
            rendered = narrative_html(narrative)
            text = html.unescape(re.sub(r"<[^>]+>", "", rendered.replace("</p>", "\n\n")))
            w(f"Narrative ({narrative.model_name}):\n{text.strip()}")
        if revision:
            report = verify_lineage(estimate, revision)
            metrics = lineage_metrics(estimate, revision)
            style = self.style.SUCCESS if report.ok else self.style.ERROR
            w(
                style(
                    f"Lineage: {'OK' if report.ok else 'FAILED'} — {report.nodes_checked} nodes "
                    f"recomputed, {len(report.facts)} facts, {len(report.assumptions)} "
                    f"assumptions; {metrics.numbers_resolved}/{metrics.numbers_total} result "
                    f"numbers resolve; tier D set a central value: {metrics.tier_d_central}"
                )
            )
            for p in report.problems + metrics.problems:
                w(f"  - {p}")
