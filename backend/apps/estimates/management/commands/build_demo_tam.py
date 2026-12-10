"""Phase 1 gate: a two-method US TAM built only from ledger facts and stated assumptions.

    python manage.py build_demo_tam              # uses cached facts; fetches any that are missing
    python manage.py build_demo_tam --offline    # cached facts only; fails if one is missing

Market: veterinary practice-management software, US, 2026 (NAICS 541940 buyers).
  Bottom-up: CBP 2023 establishments × adoption share × annual software spend per clinic
  Top-down:  Economic Census 2022 receipts × software share of receipts

The three assumptions are placeholders with wide ranges, labelled as such. In Phase 2 the
agent proposes them from cited evidence. Every number printed traces to a fact or one of
these assumptions; the command exits non-zero if lineage verification finds any gap.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.services import record_event
from apps.calc.engine import NodeResult, run_formula
from apps.calc.grading import grade
from apps.calc.lineage import verify_lineage
from apps.calc.persist import LineageWriter, assumption_value, fact_value, new_revision
from apps.calc.triangulate import MethodOutcome, triangulate
from apps.estimates.models import Estimate, EstimateStatus
from apps.ledger.models import Fact, FactStatus
from apps.ledger.services import create_assumption
from apps.sources.connectors.base import SeriesQuery
from apps.sources.ingest import ingest
from core.roles import ANALYST

QUESTION = "TAM for veterinary practice-management software in the United States, 2026"
DEMO_EMAIL = "demo-gate@tamsquare.local"
TARGET_YEAR = 2026

# (source slug, series prefix, query) for each fact the demo needs.
FACTS = {
    "clinics": ("census_cbp", "ESTAB:", SeriesQuery("US", "naics_2022", "541940", 2023)),
    "receipts": ("census_econ", "RCPTOT:", SeriesQuery("US", "naics_2022", "541940", 2022)),
}

ASSUMPTIONS: list[dict[str, Any]] = [
    {
        "key": "adoption_share",
        "label": "Share of veterinary establishments that use practice-management software",
        "unit": "percent",
        "low": Decimal(70),
        "base": Decimal(85),
        "high": Decimal(95),
        "rationale": "Demo placeholder (Phase 1 gate). Most clinics run PM software; the "
        "range is wide on purpose. Phase 2 replaces it with a cited estimate.",
    },
    {
        "key": "annual_spend",
        "label": "Annual practice-management software spend per establishment",
        "unit": "money",
        "currency": "USD",
        "low": Decimal(2400),
        "base": Decimal(4800),
        "high": Decimal(9600),
        "rationale": "Demo placeholder (Phase 1 gate): USD 200–800 a month per practice, "
        "an illustrative subscription range. Phase 2 replaces it with vendor price evidence.",
    },
    {
        "key": "software_share",
        "label": "Practice-management software spend as a share of veterinary receipts",
        "unit": "percent",
        "low": Decimal("0.15"),
        "base": Decimal("0.30"),
        "high": Decimal("0.50"),
        "rationale": "Demo placeholder (Phase 1 gate): a small IT-software share of practice "
        "revenue, wide range. Phase 2 replaces it with a cited estimate.",
    },
]


def _money(value: Decimal) -> str:
    return f"${value / Decimal(10**6):,.1f}M"


class Command(BaseCommand):
    help = "Build and verify the Phase 1 demo TAM (US veterinary PM software)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--offline", action="store_true", help="Use cached facts only.")

    def handle(self, *args: Any, **options: Any) -> None:
        facts = {name: self._fact(name, offline=options["offline"]) for name in FACTS}
        estimate, revision, nodes, tri, g = self._build(facts)
        report = verify_lineage(estimate, revision)
        self._print(estimate, revision, facts, nodes, tri, g, report)
        if not report.ok:
            raise CommandError("lineage verification failed: " + "; ".join(report.problems))

    # --- facts ------------------------------------------------------------------------------
    def _fact(self, name: str, *, offline: bool) -> Fact:
        slug, prefix, query = FACTS[name]

        def cached() -> Fact | None:
            return (
                Fact.objects.filter(
                    source__slug=slug,
                    series_id__startswith=prefix,
                    geography=query.geography,
                    period_label=str(query.year),
                    status=FactStatus.ACTIVE,
                    series_id__endswith=f"={query.industry_code}",
                )
                .order_by("-retrieved_at")
                .first()
            )

        fact = cached()
        if fact is None and not offline:
            self.stdout.write(f"Fetching {slug} {query.industry_code} {query.year}…")
            ingest(slug, query)
            fact = cached()
        if fact is None:
            raise CommandError(
                f"no cached {slug} fact {prefix}{query.industry_code}; run without --offline"
            )
        return fact

    # --- calculation --------------------------------------------------------------------------
    @transaction.atomic
    def _build(self, facts: dict[str, Fact]) -> tuple[Estimate, int, list[NodeResult], Any, Any]:
        user = User.objects.filter(email=DEMO_EMAIL).first() or User.objects.create_user(
            DEMO_EMAIL, display_name="Phase 1 gate (demo)", role=ANALYST
        )
        estimate = Estimate.objects.create(
            question=QUESTION,
            created_by=user,
            target_year=TARGET_YEAR,
            currency="USD",
            status=EstimateStatus.RUNNING,
            spec={
                "geography": "US",
                "industry": {"system": "naics_2022", "code": "541940"},
                "measures": ["TAM"],
                "demo": True,
            },
        )
        a = {spec["key"]: create_assumption(estimate=estimate, **spec) for spec in ASSUMPTIONS}
        revision = new_revision(estimate)
        bottom_up = run_formula(
            "bottom_up.v1",
            {
                "buyers": [fact_value(facts["clinics"])],
                "adoption_share": [assumption_value(a["adoption_share"])],
                "annual_spend": [assumption_value(a["annual_spend"])],
            },
            key="tam.bottom_up",
            label="TAM, bottom-up",
            currency="USD",
        )
        top_down = run_formula(
            "top_down.v1",
            {
                "parent_market": [fact_value(facts["receipts"])],
                "niche_share": [assumption_value(a["software_share"])],
            },
            key="tam.top_down",
            label="TAM, top-down",
            currency="USD",
        )
        nodes = [bottom_up, top_down]
        tri = triangulate(
            [MethodOutcome("bottom_up", bottom_up), MethodOutcome("top_down", top_down)],
            TARGET_YEAR,
        )
        g = grade(tri)
        writer = LineageWriter(estimate, revision)
        weights = {m.method: m.weight for m in tri.methods}
        for node, method in ((bottom_up, "bottom_up"), (top_down, "top_down")):
            writer.save_method_run(
                measure="TAM",
                method=method,
                route=None,
                formula_id=node.formula_id,
                node=node,
                weight=weights[method],
                grade=g.grade,
            )
        writer.save_result(measure="TAM", triangulation=tri, grade=g, currency="USD")
        estimate.status = EstimateStatus.COMPLETED
        estimate.completed_at = timezone.now()
        estimate.save(update_fields=["status", "completed_at", "updated_at"])
        record_event(
            "estimate.demo_built",
            "estimate",
            str(estimate.pk),
            actor=user,
            data={"revision": revision},
        )
        return estimate, revision, nodes, tri, g

    # --- report ---------------------------------------------------------------------------------
    def _print(
        self,
        estimate: Estimate,
        revision: int,
        facts: dict[str, Fact],
        nodes: list[NodeResult],
        tri: Any,
        g: Any,
        report: Any,
    ) -> None:
        w = self.stdout.write
        w(f"\n{QUESTION}\nEstimate {estimate.pk}, revision {revision}\n")
        w("Facts (tier, period, source):")
        for f in facts.values():
            w(
                f"  [{f.tier}] {f.label}\n      = {f.value:,f} {f.currency or f.unit}"
                f"  · {f.source.name} · {f.source_url}\n      fact {f.pk}, snapshot sha256 "
                f"{f.snapshot.content_sha256[:12] if f.snapshot else '-'}…"
            )
        w("Assumptions (low / base / high):")
        for a in estimate.assumptions.order_by("key"):
            w(
                f"  {a.label}: {a.value_low:f} / {a.value_base:f} / {a.value_high:f} "
                f"{a.currency or a.unit}  (v{a.version})"
            )
        w("Methods:")
        for n in nodes:
            w(
                f"  {n.label}: {n.expression}\n      = {_money(n.range.low)} / "
                f"{_money(n.range.base)} / {_money(n.range.high)}"
            )
        for m in tri.methods:
            w(f"  weight {m.method}: {m.weight:.3f} (tier {m.tier}, data age {m.age_years} y)")
        r = tri.range
        w(
            f"\nTAM {TARGET_YEAR}: {_money(r.low)} / {_money(r.base)} / {_money(r.high)} "
            f"— grade {g.grade} ({'; '.join(g.reasons)})"
        )
        w(
            f"Method spread {tri.spread_ratio:.2f}×; divergence flag: {tri.divergence_flag}"
            + (f" (driver: {tri.divergence_driver})" if tri.divergence_driver else "")
        )
        status = self.style.SUCCESS("OK") if report.ok else self.style.ERROR("FAILED")
        w(
            f"Lineage: {status} — {report.nodes_checked} nodes recomputed, {len(report.facts)} "
            f"facts, {len(report.assumptions)} assumptions"
        )
