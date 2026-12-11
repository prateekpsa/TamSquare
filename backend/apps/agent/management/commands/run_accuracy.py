"""Accuracy benchmark: run the reference cases end to end and score the TAM against them.

    python manage.py run_accuracy --label baseline --include-unreviewed
    python manage.py run_accuracy --only us_pet_food_treats_2025 gb_legal_services_revenue_2024

Reads ``data/benchmarks/cases.csv`` (a published market size per case). Per case it runs the whole
graph, then reports log10 error, whether the base value is within a factor of two, and whether
the tool's range contains the published value. Rows that a person has not reviewed
(``reviewed_by`` and ``reviewed_on``) are skipped unless ``--include-unreviewed`` is given, and any
run that includes them is marked provisional. Output goes to ``data/benchmarks/results/`` as JSON
and markdown. See ``docs/accuracy_plan.md`` (workstream A) and ``data/benchmarks/README.md``.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.agent.benchmark import (
    Case,
    CaseFileError,
    CaseScore,
    RunMeta,
    load_cases,
    markdown_report,
    score_case,
    summarise,
)
from apps.agent.evaluation import DEFAULT_EMAIL, eval_user, money, run_question
from apps.estimates.models import Estimate

BENCHMARKS = Path(settings.BASE_DIR) / "data" / "benchmarks"
DEFAULT_CSV = BENCHMARKS / "cases.csv"
DEFAULT_OUT = BENCHMARKS / "results"


def score_estimate(case: Case, estimate: Estimate) -> CaseScore:
    """Read the TAM of the estimate's current revision and score it."""
    tam = estimate.results.filter(revision=estimate.current_revision, measure="TAM").first()
    if tam is None:
        return score_case(
            case,
            base=None,
            low=None,
            high=None,
            currency=None,
            status=estimate.status,
            estimate_year=estimate.target_year,
        )
    return score_case(
        case,
        base=tam.value_base,
        low=tam.value_low,
        high=tam.value_high,
        currency=tam.currency,
        grade=tam.grade or "",
        status=estimate.status,
        estimate_year=estimate.target_year,
    )


class Command(BaseCommand):
    help = "Run the benchmark cases and score the estimates against published figures."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--csv", default=str(DEFAULT_CSV))
        parser.add_argument(
            "--label", default="run", help="Short name for this run, e.g. baseline."
        )
        parser.add_argument("--only", nargs="*", default=None, help="Case names to run.")
        parser.add_argument("--limit", type=int, default=None)
        parser.add_argument(
            "--include-unreviewed",
            action="store_true",
            help="Also run rows nobody has reviewed. The run is marked provisional.",
        )
        parser.add_argument("--email", default=DEFAULT_EMAIL)
        parser.add_argument(
            "--confidentiality", choices=["public", "internal", "confidential"], default="internal"
        )
        parser.add_argument("--out-dir", default=str(DEFAULT_OUT))

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            cases, skipped = load_cases(
                options["csv"],
                include_unreviewed=options["include_unreviewed"],
                only=options["only"],
            )
        except CaseFileError as exc:
            raise CommandError(str(exc)) from exc
        if options["limit"]:
            cases = cases[: options["limit"]]
        if not cases:
            raise CommandError(
                "No cases to run: review the rows first, or pass --include-unreviewed."
            )
        user = eval_user(options["email"])
        started = datetime.now(UTC)
        scores: list[CaseScore] = []
        details: list[dict[str, Any]] = []
        for case in cases:
            self.stdout.write(f"\n=== {case.name}: {case.question}")
            estimate, exception = run_question(case.question, user, options["confidentiality"])
            score = score_estimate(case, estimate)
            scores.append(score)
            details.append(
                {
                    **score.as_dict(),
                    "estimate_id": str(estimate.pk),
                    "error_code": estimate.error_code,
                    "estimate_year": estimate.target_year,
                    "estimate_currency": estimate.currency,
                    "exception": exception,
                }
            )
            self._print(case, score, exception)

        meta = RunMeta(
            label=options["label"],
            started=started.isoformat(timespec="seconds"),
            cases_file=str(Path(options["csv"]).name),
            included_unreviewed=options["include_unreviewed"],
            skipped_unreviewed=skipped,
            confidentiality=options["confidentiality"],
        )
        summary = summarise(scores)
        self._write(meta, scores, details, summary, Path(options["out_dir"]), started)
        g = summary["all"]
        self.stdout.write(
            f"\n{g['scored']}/{g['cases']} scored; within x2 (of all cases): "
            f"{g['within_x2_of_all']}; median abs log10 error: {g['median_abs_log10_error']}; "
            f"range contains published: {g['range_contains_published']}"
        )
        if summary["unreviewed_cases"]:
            self.stdout.write(
                self.style.WARNING(
                    f"Provisional: {summary['unreviewed_cases']} cases are not yet reviewed."
                )
            )

    def _print(self, case: Case, score: CaseScore, exception: str | None) -> None:
        w = self.stdout.write
        w(f"status: {score.status}")
        if exception:
            w(self.style.ERROR(f"exception: {exception}"))
        if not score.scored:
            w(self.style.WARNING(f"not scored: {score.reason}"))
            return
        verdict = "within x2" if score.within_x2 else "outside x2"
        w(
            f"published {money(score.published, case.currency)} · base "
            f"{money(score.base, case.currency)} · log10 error {score.log10_error:+.2f} · "
            f"{verdict} · range contains published: {score.range_contains} · grade {score.grade}"
        )

    def _write(
        self,
        meta: RunMeta,
        scores: list[CaseScore],
        details: list[dict[str, Any]],
        summary: dict[str, Any],
        out_dir: Path,
        started: datetime,
    ) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        label = re.sub(r"[^A-Za-z0-9_-]+", "-", meta.label).strip("-") or "run"
        stem = f"{started.strftime('%Y%m%dT%H%M%SZ')}_{label}"
        payload = {"meta": meta.__dict__, "summary": summary, "cases": details}
        (out_dir / f"{stem}.json").write_text(
            json.dumps(payload, indent=2, default=str), encoding="utf-8"
        )
        (out_dir / f"{stem}.md").write_text(
            markdown_report(meta, scores, summary), encoding="utf-8"
        )
        self.stdout.write(f"Wrote {out_dir / (stem + '.json')} and .md")
