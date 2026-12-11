"""/api/v1/estimates/* (api_contracts.md §4).

Every estimate-scoped route first filters by visibility (a hidden estimate is 404, never 403),
then runs the object permission (`CanViewEstimate` to read, `IsEstimateOwnerOrAdmin` to change).
"""

from __future__ import annotations

import uuid
from typing import Any

from django.core.cache import cache
from django.core.handlers.asgi import ASGIRequest
from django.db.models import Count, Prefetch, QuerySet
from django.http import StreamingHttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.negotiation import BaseContentNegotiation
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import BaseThrottle, ScopedRateThrottle
from rest_framework.views import APIView

from apps.estimates import events, services
from apps.estimates.models import CalcNode, CodeMapping, Estimate, EstimateResult
from apps.estimates.serializers import (
    AssumptionPatchSerializer,
    ConfirmCodesSerializer,
    EstimateCreateSerializer,
    EstimateListQuerySerializer,
    SamSegmentsSerializer,
    SomSettingsSerializer,
    assumption_payload,
    calc_node_tree,
    code_mapping_payload,
    code_roles,
    estimate_detail,
    estimate_list_item,
    method_tree,
    results_for,
)
from apps.ledger.models import Assumption, Fact
from core.decimal_utils import to_api
from core.exceptions import ApiError
from core.models import Measure
from core.pagination import EnvelopeCursorPagination
from core.permissions import CanViewEstimate, IsAnalystOrAdmin, IsEstimateOwnerOrAdmin

IDEMPOTENCY_TTL = 24 * 3600


class PreconditionRequired(ApiError):
    default_code = "validation_error"
    default_detail = 'Send If-Match: "<version>" with assumption edits.'


def _estimate_payload_short(estimate: Estimate) -> dict[str, Any]:
    return {
        "id": str(estimate.pk),
        "status": estimate.status,
        "events_url": f"/api/v1/estimates/{estimate.pk}/events",
        "created_at": estimate.created_at.isoformat().replace("+00:00", "Z"),
    }


class _EstimateView(APIView):
    """Base for /estimates/{id}/…: visibility first (404), then the object permission."""

    permission_classes: list[type[BasePermission]] = [CanViewEstimate]
    edit_throttle_methods: frozenset[str] = frozenset()
    throttle_scope = "estimate_edit"

    def get_throttles(self) -> list[BaseThrottle]:
        throttles = list(super().get_throttles())
        if self.request.method in self.edit_throttle_methods:
            throttles.append(ScopedRateThrottle())
        return throttles

    def get_estimate(self, request: Request, estimate_id: Any) -> Estimate:
        estimate = services.visible_estimates(request.user).filter(pk=estimate_id).first()
        if estimate is None:
            raise NotFound()
        self.check_object_permissions(request, estimate)
        return estimate


class _EditView(_EstimateView):
    permission_classes = [IsEstimateOwnerOrAdmin]


# --- /estimates ----------------------------------------------------------------------------


class EstimatePagination(EnvelopeCursorPagination):
    ordering = ("-created_at", "-id")  # type: ignore[assignment]


class EstimateListCreateView(APIView):
    throttle_scope = "estimate_create"

    def get_permissions(self) -> list[BasePermission]:
        if self.request.method == "POST":
            return [IsAnalystOrAdmin()]
        return [CanViewEstimate()]

    def get_throttles(self) -> list[BaseThrottle]:
        throttles = list(super().get_throttles())
        if self.request.method == "POST":
            throttles.append(ScopedRateThrottle())
        return throttles

    def _queryset(self, request: Request) -> QuerySet[Estimate]:
        params = EstimateListQuerySerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        data = params.validated_data
        qs = services.visible_estimates(request.user).filter(archived_at__isnull=True)
        if data.get("status"):
            qs = qs.filter(status=data["status"])
        if data.get("mine"):
            qs = qs.filter(created_by_id=request.user.pk)
        if data.get("q"):
            qs = qs.filter(question__icontains=data["q"])
        return qs.prefetch_related(
            Prefetch(
                "results",
                queryset=EstimateResult.objects.filter(measure=Measure.TAM).order_by("-revision"),
                to_attr="tam_results",
            )
        )

    @extend_schema(
        parameters=[
            OpenApiParameter("status", str),
            OpenApiParameter("mine", bool),
            OpenApiParameter("q", str),
            OpenApiParameter("cursor", str),
            OpenApiParameter("page_size", int),
        ]
    )
    def get(self, request: Request) -> Response:
        paginator = EstimatePagination()
        page = paginator.paginate_queryset(self._queryset(request), request, view=self)
        return paginator.get_paginated_response([estimate_list_item(e) for e in page or []])

    @extend_schema(request=EstimateCreateSerializer)
    def post(self, request: Request) -> Response:
        key = request.headers.get("Idempotency-Key")
        cache_key = None
        if key:
            try:
                key = str(uuid.UUID(key))
            except ValueError:
                raise ValidationError({"Idempotency-Key": ["Must be a UUID."]}) from None
            cache_key = f"idempotency:estimate_create:{request.user.pk}:{key}"
            if (previous := cache.get(cache_key)) is not None:
                return self._accepted(previous)
        body = EstimateCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        estimate = services.create_estimate(
            user=request.user,
            question=body.validated_data["question"],
            confidentiality=body.validated_data["confidentiality"],
            request=request,
        )
        payload = _estimate_payload_short(estimate)
        if cache_key:
            cache.set(cache_key, payload, IDEMPOTENCY_TTL)
        return self._accepted(payload)

    @staticmethod
    def _accepted(payload: dict[str, Any]) -> Response:
        response = Response(payload, status=status.HTTP_202_ACCEPTED)
        response["Location"] = f"/api/v1/estimates/{payload['id']}"
        return response


class EstimateDetailView(_EstimateView):
    def get(self, request: Request, estimate_id: uuid.UUID) -> Response:
        return Response(estimate_detail(self.get_estimate(request, estimate_id)))


class EstimateSummaryView(_EstimateView):
    def get(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        return Response(
            {
                "id": str(estimate.pk),
                "status": estimate.status,
                "current_revision": estimate.current_revision,
                "results": results_for(estimate),
            }
        )


# --- Events (SSE) --------------------------------------------------------------------------


class _JsonForErrors(BaseContentNegotiation):
    """The stream is text/event-stream; errors before it starts are the JSON envelope."""

    def select_renderer(self, request: Any, renderers: Any, format_suffix: Any = None) -> Any:
        renderer = renderers[0]
        return renderer, renderer.media_type

    def select_parser(self, request: Any, parsers: Any) -> Any:
        return parsers[0] if parsers else None


def _last_event_id(request: Request) -> int:
    raw = request.headers.get("Last-Event-ID") or request.query_params.get("last_event_id")
    try:
        return max(0, int(str(raw).strip())) if raw else 0
    except ValueError:
        return 0


class EstimateEventsView(_EstimateView):
    """Server-Sent Events: stored events after Last-Event-ID, then live ones (§4.5).

    Under ASGI (uvicorn) the stream is an async generator; under WSGI (tests, runserver)
    a plain generator.
    """

    content_negotiation_class = _JsonForErrors

    @extend_schema(responses={(200, "text/event-stream"): str})
    def get(self, request: Request, estimate_id: uuid.UUID) -> StreamingHttpResponse:
        estimate = self.get_estimate(request, estimate_id)
        last_id = _last_event_id(request)
        if isinstance(request._request, ASGIRequest):
            content: Any = events.stream_async(estimate.pk, last_id)
        else:
            content = events.stream_sync(estimate.pk, last_id)
        response = StreamingHttpResponse(content, content_type="text/event-stream")
        response["Cache-Control"] = "no-cache, no-store"
        response["X-Accel-Buffering"] = "no"
        return response


# --- Code mappings, cancel -----------------------------------------------------------------


class CodeMappingListView(_EstimateView):
    def get(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        rows = (
            CodeMapping.objects.filter(estimate=estimate)
            .select_related("industry_code__system")
            .order_by("geography", "-confidence", "industry_code__code")
        )
        mappings = list(rows)
        roles = code_roles(estimate, mappings)
        return Response({"results": [code_mapping_payload(m, roles) for m in mappings]})


class CodeMappingConfirmView(_EditView):
    @extend_schema(request=ConfirmCodesSerializer)
    def post(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        body = ConfirmCodesSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        estimate = services.confirm_codes(
            estimate=estimate,
            user=request.user,
            mappings=body.validated_data["mappings"],
            spec_overrides=body.validated_data.get("spec_overrides"),
            request=request,
        )
        return Response(_estimate_payload_short(estimate), status=status.HTTP_202_ACCEPTED)


class EstimateCancelView(_EditView):
    @extend_schema(request=None)
    def post(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        estimate = services.cancel_estimate(estimate=estimate, user=request.user, request=request)
        return Response(_estimate_payload_short(estimate), status=status.HTTP_202_ACCEPTED)


class EstimateRetryView(_EditView):
    """Re-run a failed estimate. Throttled with creates (a retry starts a full agent run)."""

    throttle_scope = "estimate_create"
    edit_throttle_methods = frozenset({"POST"})

    @extend_schema(
        request=None,
        parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER)],
    )
    def post(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        key = request.headers.get("Idempotency-Key")
        cache_key = None
        if key:
            try:
                key = str(uuid.UUID(key))
            except ValueError:
                raise ValidationError({"Idempotency-Key": ["Must be a UUID."]}) from None
            # After the visibility check, so a key never reveals another user's estimate.
            cache_key = f"idempotency:estimate_retry:{request.user.pk}:{estimate.pk}:{key}"
            if (previous := cache.get(cache_key)) is not None:
                return Response(previous, status=status.HTTP_202_ACCEPTED)
        estimate = services.retry_estimate(estimate=estimate, user=request.user, request=request)
        payload = _estimate_payload_short(estimate)
        if cache_key:
            cache.set(cache_key, payload, IDEMPOTENCY_TTL)
        return Response(payload, status=status.HTTP_202_ACCEPTED)


# --- Method tree ---------------------------------------------------------------------------


class MethodTreeView(_EstimateView):
    @extend_schema(parameters=[OpenApiParameter("revision", int)])
    def get(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        raw = request.query_params.get("revision")
        if raw is None:
            revision = estimate.current_revision
        else:
            try:
                revision = int(raw)
            except ValueError:
                raise ValidationError({"revision": ["Must be an integer."]}) from None
            if not 0 <= revision <= estimate.current_revision:
                raise NotFound()
        return Response(method_tree(estimate, revision))


class CalcNodeView(_EstimateView):
    def get(self, request: Request, estimate_id: uuid.UUID, node_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        node = CalcNode.objects.filter(estimate=estimate, pk=node_id).first()
        if node is None:
            raise NotFound()
        return Response(calc_node_tree(estimate, node))


# --- Assumptions, SAM, SOM -----------------------------------------------------------------


def _revision_payload(estimate: Estimate) -> dict[str, Any]:
    return {"revision": estimate.current_revision, "results": results_for(estimate)}


def _if_match_version(request: Request) -> int:
    raw = request.headers.get("If-Match")
    if not raw:
        raise PreconditionRequired()
    text = raw.strip()
    if text.startswith("W/"):
        text = text[2:]
    try:
        return int(text.strip().strip('"'))
    except ValueError:
        raise ValidationError({"If-Match": ['Must be the assumption version, e.g. "2".']}) from None


class AssumptionListView(_EstimateView):
    def get(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        rows = (
            Assumption.objects.filter(estimate=estimate)
            .prefetch_related("supporting_facts")
            .order_by("key")
        )
        return Response({"results": [assumption_payload(a) for a in rows]})


class AssumptionDetailView(_EditView):
    edit_throttle_methods = frozenset({"PATCH"})

    @extend_schema(
        request=AssumptionPatchSerializer,
        parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
    )
    def patch(self, request: Request, estimate_id: uuid.UUID, assumption_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        assumption = Assumption.objects.filter(estimate=estimate, pk=assumption_id).first()
        if assumption is None:
            raise NotFound()
        expected = _if_match_version(request)
        body = AssumptionPatchSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        values = body.validated_data["range"]
        updated, estimate = services.update_assumption(
            estimate=estimate,
            assumption=assumption,
            expected_version=expected,
            low=values["low"],
            base=values["base"],
            high=values["high"],
            rationale=body.validated_data["rationale"],
            user=request.user,
            request=request,
        )
        updated.refresh_from_db()
        response = Response(
            {"assumption": assumption_payload(updated), **_revision_payload(estimate)}
        )
        response["ETag"] = f'"{updated.version}"'
        return response


class SamSegmentsView(_EditView):
    edit_throttle_methods = frozenset({"PUT"})

    @extend_schema(request=SamSegmentsSerializer)
    def put(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        body = SamSegmentsSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        estimate = services.set_sam_segments(
            estimate=estimate,
            user=request.user,
            segments=body.validated_data["segments"],
            request=request,
        )
        return Response(_revision_payload(estimate))


class SomSettingsView(_EditView):
    edit_throttle_methods = frozenset({"PUT"})

    @extend_schema(request=SomSettingsSerializer)
    def put(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        body = SomSettingsSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        estimate = services.set_som_settings(
            estimate=estimate,
            user=request.user,
            settings_data=body.validated_data,
            request=request,
        )
        return Response(_revision_payload(estimate))


# --- Top sources for the Excel add-in (api_contracts.md §12) --------------------------------

SOURCES_DEFAULT_LIMIT = 10
SOURCES_MAX_LIMIT = 50


def _sources_limit(request: Request) -> int:
    raw = request.query_params.get("limit")
    if raw is None:
        return SOURCES_DEFAULT_LIMIT
    try:
        limit = int(raw)
    except ValueError:
        raise ValidationError({"limit": ["Must be an integer."]}) from None
    if limit < 1:
        raise ValidationError({"limit": ["Must be at least 1."]})
    return min(limit, SOURCES_MAX_LIMIT)


class EstimateSourcesView(_EstimateView):
    """Facts used by the current revision's calc inputs: by tier, then by number of nodes."""

    @extend_schema(parameters=[OpenApiParameter("limit", int)])
    def get(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = self.get_estimate(request, estimate_id)
        facts = (
            Fact.objects.filter(
                calc_inputs__node__estimate=estimate,
                calc_inputs__node__revision=estimate.current_revision,
            )
            .annotate(uses=Count("calc_inputs__node", distinct=True))
            .select_related("source")
            .order_by("tier", "-uses", "label", "pk")[: _sources_limit(request)]
        )
        return Response(
            {
                "results": [
                    {
                        "fact_id": str(f.pk),
                        "label": f.label,
                        "value": to_api(f.value),
                        "unit": f.unit,
                        "currency": f.currency,
                        "period": f.period_label,
                        "geography": f.geography,
                        "tier": f.tier,
                        "source_name": f.source.name,
                        "source_url": f.source_url,
                    }
                    for f in facts
                ]
            }
        )
