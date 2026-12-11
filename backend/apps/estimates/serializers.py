"""Request validation and response shapes for /api/v1/estimates (api_contracts.md §4)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.agent.llm.schemas import GEO_PATTERN
from apps.estimates.models import (
    CalcInput,
    CalcNode,
    CodeMapping,
    Estimate,
    EstimateResult,
    EstimateStatus,
    EstimateStep,
    MethodRun,
    Narrative,
    SegmentDimension,
)
from apps.ledger.models import Assumption, AssumptionHistory, Fact
from core.decimal_utils import to_api, to_decimal
from core.models import Confidentiality, Measure

MAX_TREE_DEPTH = 6

# --- Shared fields -------------------------------------------------------------------------


class DecimalTextField(serializers.Field):
    """Numbers arrive as strings (or JSON numbers) and become Decimal without float maths."""

    def to_internal_value(self, data: Any) -> Decimal:
        try:
            return to_decimal(data)
        except (TypeError, ValueError):
            raise serializers.ValidationError("Must be a number.") from None

    def to_representation(self, value: Any) -> str | None:
        return to_api(value)


class RangeSerializer(serializers.Serializer):
    low = DecimalTextField()
    base = DecimalTextField()
    high = DecimalTextField()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs["low"] <= attrs["base"] <= attrs["high"]:
            raise serializers.ValidationError("Range must satisfy low ≤ base ≤ high.")
        return attrs


class MoneyRangeSerializer(RangeSerializer):
    currency = serializers.RegexField(r"^[A-Z]{3}$", required=False)


def range_payload(obj: Any) -> dict[str, str | None] | None:
    if obj.value_base is None:
        return None
    return {
        "low": to_api(obj.value_low),
        "base": to_api(obj.value_base),
        "high": to_api(obj.value_high),
    }


# --- Requests ------------------------------------------------------------------------------


class EstimateCreateSerializer(serializers.Serializer):
    question = serializers.CharField(min_length=10, max_length=2000, trim_whitespace=True)
    confidentiality = serializers.ChoiceField(
        choices=Confidentiality.values, default=Confidentiality.INTERNAL
    )
    template_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_template_id(self, value: Any) -> Any:
        if value is not None:
            raise serializers.ValidationError("Industry templates are not available yet.")
        return value


class EstimateListQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=EstimateStatus.values, required=False)
    mine = serializers.BooleanField(required=False, default=False)
    q = serializers.CharField(required=False, max_length=200, trim_whitespace=True)


class MappingSerializer(serializers.Serializer):
    geography = serializers.CharField(max_length=10)
    system = serializers.SlugField(max_length=40)
    code = serializers.CharField(max_length=20)
    is_niche = serializers.BooleanField(default=False)

    def validate_geography(self, value: str) -> str:
        value = value.strip().upper()
        if not GEO_PATTERN.match(value):
            raise serializers.ValidationError("Invalid geography code.")
        return value


class ConfirmCodesSerializer(serializers.Serializer):
    mappings = MappingSerializer(many=True, allow_empty=False, max_length=50)  # type: ignore[call-arg]
    spec_overrides = serializers.DictField(required=False, allow_null=True)


class AssumptionPatchSerializer(serializers.Serializer):
    range = RangeSerializer()
    rationale = serializers.CharField(min_length=10, max_length=2000, trim_whitespace=True)


class SamSegmentInputSerializer(serializers.Serializer):
    dimension = serializers.ChoiceField(choices=SegmentDimension.values)
    values = serializers.ListField(
        child=serializers.CharField(max_length=100), allow_empty=False, max_length=50
    )
    share = RangeSerializer(required=False)
    rationale = serializers.CharField(
        min_length=10, max_length=2000, required=False, trim_whitespace=True
    )


class SamSegmentsSerializer(serializers.Serializer):
    segments = SamSegmentInputSerializer(many=True, allow_empty=True, max_length=10)  # type: ignore[call-arg]

    def validate_segments(self, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        dims = [s["dimension"] for s in value]
        if len(dims) != len(set(dims)):
            raise serializers.ValidationError("Each dimension may appear once.")
        return value


class SomSettingsSerializer(serializers.Serializer):
    horizon_years = serializers.IntegerField(min_value=1, max_value=10)
    share = RangeSerializer(required=False)
    conversion_rate = RangeSerializer(required=False)
    revenue_per_customer = MoneyRangeSerializer(required=False)
    rationale = serializers.CharField(
        min_length=10, max_length=2000, required=False, trim_whitespace=True
    )


# --- Responses -----------------------------------------------------------------------------


def user_ref(user: Any) -> dict[str, Any]:
    return {"id": str(user.pk), "display_name": user.display_name}


def _ts(value: Any) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value else None


def result_payload(result: EstimateResult) -> dict[str, Any]:
    body: dict[str, Any] = {
        "measure": result.measure,
        "revision": result.revision,
        "range": range_payload(result),
        "currency": result.currency,
        "grade": result.grade,
        "divergence_flag": result.divergence_flag,
        "divergence_driver": result.divergence_driver,
    }
    if result.measure == Measure.SOM:
        body["horizon_years"] = result.horizon_years
    return body


_MEASURE_ORDER: dict[str, int] = {"TAM": 0, "SAM": 1, "SOM": 2}


def results_for(estimate: Estimate, revision: int | None = None) -> list[dict[str, Any]]:
    rows = EstimateResult.objects.filter(
        estimate=estimate, revision=revision if revision is not None else estimate.current_revision
    )
    return [result_payload(r) for r in sorted(rows, key=lambda r: _MEASURE_ORDER.get(r.measure, 9))]


def headline(estimate: Estimate) -> dict[str, Any] | None:
    rows: list[EstimateResult] = getattr(estimate, "tam_results", None) or list(
        EstimateResult.objects.filter(estimate=estimate, measure=Measure.TAM).order_by("-revision")
    )
    current = [r for r in rows if r.revision == estimate.current_revision] or rows[:1]
    if not current:
        return None
    r = current[0]
    return {
        "measure": r.measure,
        "base": to_api(r.value_base),
        "currency": r.currency,
        "grade": r.grade,
    }


def estimate_list_item(estimate: Estimate) -> dict[str, Any]:
    return {
        "id": str(estimate.pk),
        "question": estimate.question,
        "status": estimate.status,
        "confidentiality": estimate.confidentiality,
        "current_revision": estimate.current_revision,
        "headline": headline(estimate),
        "created_by": user_ref(estimate.created_by),
        "created_at": _ts(estimate.created_at),
        "completed_at": _ts(estimate.completed_at),
    }


def public_spec(spec: dict[str, Any] | None) -> dict[str, Any] | None:
    """The MarketSpec part of `Estimate.spec` (method plans and search terms stay internal)."""
    if spec is None:
        return None
    from apps.estimates.services import market_spec_fields

    shown = set(market_spec_fields()) - {"search_terms"}
    return {k: v for k, v in spec.items() if k in shown}


def step_payload(step: EstimateStep) -> dict[str, Any]:
    return {
        "step": step.step,
        "attempt": step.attempt,
        "status": step.status,
        "started_at": _ts(step.started_at),
        "finished_at": _ts(step.finished_at),
        "detail": step.detail,
    }


def narrative_payload(estimate: Estimate) -> dict[str, Any] | None:
    narrative = Narrative.objects.filter(estimate=estimate).order_by("-revision").first()
    if narrative is None:
        return None
    from apps.estimates.narrative import render_html

    return {
        "html": render_html(estimate, narrative.revision, narrative.template_text),
        "revision": narrative.revision,
        "stale": narrative.stale or narrative.revision != estimate.current_revision,
    }


def published_comparisons(estimate: Estimate) -> list[dict[str, Any]]:
    """Published (large-firm report) figures this revision used or cites."""
    revision = estimate.current_revision
    facts = (
        Fact.objects.filter(report__isnull=False)
        .filter(
            pk__in=CalcInput.objects.filter(
                node__estimate=estimate, node__revision=revision, fact__isnull=False
            ).values("fact_id")
        )
        .select_related("report")
        .distinct()
    )
    supporting = Fact.objects.filter(
        report__isnull=False, supported_assumptions__estimate=estimate
    ).select_related("report")
    seen: dict[str, Fact] = {}
    for fact in [*facts, *supporting]:
        seen.setdefault(str(fact.pk), fact)
    return [
        {
            "fact_id": fid,
            "publisher": f.report.publisher if f.report else None,
            "title": f.report.title if f.report else None,
            "value": to_api(f.value),
            "unit": f.unit,
            "currency": f.currency,
            "period": f.period_label,
            "geography": f.geography,
            "tier": f.tier,
            "scope_match": None,
        }
        for fid, f in seen.items()
    ]


def estimate_detail(estimate: Estimate) -> dict[str, Any]:
    from apps.estimates.services import max_retries, retry_count

    return {
        **estimate_list_item(estimate),
        "spec": public_spec(estimate.spec),
        "target_year": estimate.target_year,
        "currency": estimate.currency,
        "error_code": estimate.error_code,
        "retry_count": retry_count(estimate),
        "max_retries": max_retries(),
        "events_url": f"/api/v1/estimates/{estimate.pk}/events",
        "steps": [step_payload(s) for s in estimate.steps.order_by("id")],
        "results": results_for(estimate),
        "narrative": narrative_payload(estimate),
        "published_comparisons": published_comparisons(estimate),
    }


def code_roles(estimate: Estimate, mappings: Sequence[CodeMapping]) -> dict[str, Any]:
    """What the code mapper decided about each proposed code, read once per estimate: the buyer
    or seller role per geography (map_codes step), the value-chain stage of each seller code
    (Estimate.spec) and the seller codes of each geography. Nothing new is stored: it is read
    back from those records."""
    step = estimate.steps.filter(step="map_codes", status="succeeded").order_by("-id").first()
    geographies = ((step.detail or {}).get("geographies") or {}) if step else {}
    spec = estimate.spec if isinstance(estimate.spec, dict) else {}
    sellers: dict[str, list[tuple[str, str]]] = {}
    for m in mappings:
        role = ((geographies.get(m.geography) or {}).get("roles") or {}).get(m.industry_code.code)
        if role == "seller":
            sellers.setdefault(m.geography, []).append(
                (m.industry_code.code, m.industry_code.title)
            )
    return {
        "geographies": geographies,
        "stages": spec.get("seller_stages") or {},
        "sellers": sellers,
    }


def _explain(role: str | None, stage: str | None, counted: bool | None) -> str:
    if role == "buyer":
        return (
            "Buyer industry: the businesses that buy the product. Its establishment count or "
            "revenue sizes the demand."
        )
    if role == "seller" and counted is False:
        return (
            f"Seller industry at the {stage} stage. Not counted in the supply-side method: a "
            "code that makes the product covers the same goods, so adding its revenue would "
            "count the same value twice."
        )
    if role == "seller":
        what = "makes the product" if stage in (None, "producer", "unspecified") else f"{stage}"
        return f"Seller industry ({what}): its revenue feeds the supply-side method."
    return "Added by you: used as given, with no buyer or seller role from the code mapper."


def code_mapping_payload(
    mapping: CodeMapping, roles: dict[str, Any] | None = None
) -> dict[str, Any]:
    """`roles` (from code_roles) adds why the code was proposed: role, stage, counted, why."""
    code = mapping.industry_code
    payload = {
        "id": str(mapping.pk),
        "geography": mapping.geography,
        "system": code.system.slug,
        "code": code.code,
        "title": code.title,
        "confidence": f"{mapping.confidence:.3f}",
        "is_niche": mapping.is_niche or mapping.niche_share_assumption_id is not None,
        "niche_share_assumption_id": (
            str(mapping.niche_share_assumption_id) if mapping.niche_share_assumption_id else None
        ),
        "proposed_by": mapping.proposed_by,
        "confirmed": mapping.confirmed,
    }
    if roles is not None:
        payload.update(_role_fields(mapping, roles))
    return payload


def _role_fields(mapping: CodeMapping, roles: dict[str, Any]) -> dict[str, Any]:
    from apps.agent.nodes import value_chain

    code = mapping.industry_code
    geo = (roles["geographies"].get(mapping.geography) or {}).get("roles") or {}
    role = geo.get(code.code)
    stage: str | None = None
    counted: bool | None = None
    if role == "seller":
        stage = value_chain.stage_of(
            roles["stages"], mapping.geography, code.code, code.title
        ).stage
        siblings = [
            value_chain.stage_of(roles["stages"], mapping.geography, c, t)
            for c, t in roles["sellers"].get(mapping.geography, [])
        ]
        kept, _, _ = value_chain.one_stage(siblings)
        counted = any(k.code == code.code for k in kept) if siblings else True
    return {
        "role": role,
        "stage": stage,
        "counted": counted,
        "why": _explain(role, stage, counted),
    }


def assumption_payload(assumption: Assumption) -> dict[str, Any]:
    return {
        "id": str(assumption.pk),
        "key": assumption.key,
        "label": assumption.label,
        "unit": assumption.unit,
        "currency": assumption.currency,
        "range": range_payload(assumption),
        "rationale": assumption.rationale,
        "origin": assumption.origin,
        "version": assumption.version,
        "supporting_fact_ids": [str(f.pk) for f in assumption.supporting_facts.all()],
        "updated_at": _ts(assumption.updated_at),
    }


# --- Method tree ---------------------------------------------------------------------------


class TreeBuilder:
    """Builds the method tree of one revision from two queries (nodes and inputs)."""

    def __init__(self, estimate: Estimate, revision: int) -> None:
        self.revision = revision
        self.nodes: dict[str, CalcNode] = {
            str(n.pk): n for n in CalcNode.objects.filter(estimate=estimate, revision=revision)
        }
        self.inputs: dict[str, list[CalcInput]] = defaultdict(list)
        inputs = CalcInput.objects.filter(node__in=list(self.nodes.values())).select_related(
            "fact", "assumption"
        )
        for item in inputs.order_by("id"):
            self.inputs[str(item.node_id)].append(item)
        pairs: set[tuple[Any, int]] = {
            (i.assumption.pk, i.assumption_version)
            for items in self.inputs.values()
            for i in items
            if i.assumption is not None
            and i.assumption_version is not None
            and i.assumption_version != i.assumption.version
        }
        self.history: dict[tuple[Any, int], AssumptionHistory] = {}
        for assumption_id, version in pairs:
            row = AssumptionHistory.objects.filter(
                assumption_id=assumption_id, version=version
            ).first()
            if row is not None:
                self.history[(assumption_id, version)] = row

    def node(self, node: CalcNode, depth: int = 1) -> dict[str, Any]:
        return {
            "node_id": str(node.pk),
            "key": node.key,
            "label": node.label,
            "formula_id": node.formula_id,
            "expression": node.expression,
            "unit": node.unit,
            "currency": node.currency,
            "range": range_payload(node),
            "inputs": [self._input(i, depth) for i in self.inputs.get(str(node.pk), [])],
        }

    def _input(self, item: CalcInput, depth: int) -> dict[str, Any]:
        if item.fact is not None:
            fact = item.fact
            return {
                "role": item.role,
                "kind": "fact",
                "id": str(fact.pk),
                "label": fact.label,
                "value": to_api(fact.value),
                "unit": fact.unit,
                "currency": fact.currency,
                "period": fact.period_label,
                "geography": fact.geography,
                "tier": fact.tier,
            }
        if item.assumption is not None:
            assumption = item.assumption
            values: Any = self.history.get((assumption.pk, item.assumption_version or 0))
            return {
                "role": item.role,
                "kind": "assumption",
                "id": str(assumption.pk),
                "key": assumption.key,
                "label": assumption.label,
                "unit": assumption.unit,
                "currency": assumption.currency,
                "range": range_payload(values or assumption),
                "version": item.assumption_version,
                "current_version": assumption.version,
            }
        child = self.nodes.get(str(item.input_node_id))
        body: dict[str, Any] = {"role": item.role, "kind": "node", "id": str(item.input_node_id)}
        if child is None:
            return {**body, "truncated": True}
        body["label"] = child.label
        if depth >= MAX_TREE_DEPTH:
            return {**body, "range": range_payload(child), "truncated": True}
        return {**body, **self.node(child, depth + 1), "truncated": False}


def method_tree(estimate: Estimate, revision: int) -> dict[str, Any]:
    builder = TreeBuilder(estimate, revision)
    runs = MethodRun.objects.filter(estimate=estimate, revision=revision).order_by(
        "measure", "method", "route"
    )
    by_measure: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        root = builder.nodes.get(str(run.output_node_id)) if run.output_node_id else None
        by_measure[run.measure].append(
            {
                "id": str(run.pk),
                "method": run.method,
                "route": run.route,
                "formula_id": run.formula_id,
                "status": run.status,
                "range": range_payload(run),
                "weight": f"{run.weight:.5f}" if run.weight is not None else None,
                "grade": run.grade,
                "notes": run.notes,
                "root": builder.node(root) if root is not None else None,
            }
        )
    measures = sorted(by_measure, key=lambda m: _MEASURE_ORDER.get(m, 9))
    return {
        "revision": revision,
        "measures": [{"measure": m, "methods": by_measure[m]} for m in measures],
    }


def calc_node_tree(estimate: Estimate, node: CalcNode) -> dict[str, Any]:
    return {"revision": node.revision, **TreeBuilder(estimate, node.revision).node(node)}
