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
from dataclasses import asdict
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

# eval_user, lineage_metrics and money moved to apps.agent.evaluation; run_estimate and older
# scripts still import them from here.
from apps.agent.evaluation import (  # noqa: F401
    DEFAULT_EMAIL,
    LineageMetrics,
    eval_user,
    lineage_metrics,
    money,
    run_question,
)
from apps.estimates.models import Estimate

DEFAULT_CSV = Path(settings.BASE_DIR) / "data" / "benchmarks" / "questions.csv"

FRESH_HELP = (
    "Skip the LLM reply cache and the search/page caches for this run (no reads, no writes), "
    "so every step is computed anew."
)


def apply_fresh() -> None:
    """--fresh: switch the reply and evidence caches off for this process only."""
    settings.LLM_CACHE_ENABLED = False
    settings.EVIDENCE_CACHE_ENABLED = False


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
        parser.add_argument("--fresh", action="store_true", help=FRESH_HELP)

    def handle(self, *args: Any, **options: Any) -> None:
        if options["fresh"]:
            apply_fresh()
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
            estimate, exception = run_question(
                row["question"],
                user,
                options["confidentiality"] or row.get("confidentiality") or "internal",
            )
            entry: dict[str, Any] = {"id": row["id"], "estimate_id": str(estimate.pk)}
            if exception:
                entry["exception"] = exception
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
