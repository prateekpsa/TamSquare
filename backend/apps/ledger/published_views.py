"""/api/v1/published-figures (api_contracts.md §5.2): analysts record a figure quoted from a
large-firm report. The figure becomes a quoted_text fact, tier C if the report discloses its
method, else D, linked to a PublishedReport (one per URL)."""

from __future__ import annotations

import hashlib
import re
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import BaseThrottle, ScopedRateThrottle
from rest_framework.views import APIView

from apps.agent.llm.schemas import GEO_PATTERN
from apps.audit.services import record_event
from apps.calc.units import _NUMBER_WITH_SCALE, parse_scaled_number
from apps.evidence.fetcher import BlockedURL, check_url
from apps.evidence.validate import FigureRejected, looks_like_instruction, parse_period
from apps.ledger.models import ExtractionMethod, PublishedReport
from apps.ledger.serializers import fact_payload
from apps.ledger.services import NewFact, create_fact
from apps.ledger.views import visible_facts
from apps.sources.models import DataSource
from core.exceptions import DependencyUnavailable
from core.models import FactUnit
from core.pagination import EnvelopeCursorPagination
from core.permissions import HasAnyRole, IsAnalystOrAdmin

REPORT_SOURCE = "published_research"


def quote_has_value(quote: str, value: Decimal) -> bool:
    """True if a number in the quote, after scale words ("1.8 billion"), equals value."""
    for match in _NUMBER_WITH_SCALE.finditer(quote):
        try:
            if parse_scaled_number(match.group(0)) == value:
                return True
        except (ValueError, ArithmeticError):
            continue
    return False


class ReportSerializer(serializers.Serializer):
    publisher = serializers.CharField(max_length=200)
    title = serializers.CharField(max_length=500)
    publication_date = serializers.DateField(required=False, allow_null=True)
    url = serializers.URLField(max_length=2048)
    method_disclosed = serializers.BooleanField()
    method_notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_url(self, value: str) -> str:
        try:
            check_url(value)
        except BlockedURL as exc:
            raise serializers.ValidationError(str(exc)) from None
        return value


class FigureSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=300)  # type: ignore[assignment]
    value = serializers.DecimalField(max_digits=30, decimal_places=6, min_value=Decimal(0))
    unit = serializers.ChoiceField(choices=FactUnit.choices)
    currency = serializers.RegexField(r"^[A-Z]{3}$", required=False, allow_null=True)
    period_label = serializers.CharField(max_length=40)
    geography = serializers.RegexField(GEO_PATTERN)
    quote = serializers.CharField(max_length=2000)
    page_ref = serializers.CharField(max_length=50, required=False, allow_blank=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["unit"] == "money" and not attrs.get("currency"):
            raise serializers.ValidationError({"currency": ["Required for money figures."]})
        if attrs["unit"] != "money":
            attrs["currency"] = None
        if looks_like_instruction(attrs["quote"]):
            raise serializers.ValidationError({"quote": ["The quote is not accepted."]})
        if not quote_has_value(attrs["quote"], attrs["value"]):
            raise serializers.ValidationError({"quote": ["The quote must contain the value."]})
        try:
            attrs["period"] = parse_period(attrs["period_label"])
        except FigureRejected as exc:
            raise serializers.ValidationError({"period_label": [str(exc)]}) from None
        return attrs


class PublishedFigureSerializer(serializers.Serializer):
    report = ReportSerializer()
    figure = FigureSerializer()


class FigurePagination(EnvelopeCursorPagination):
    ordering = "-created_at"


class PublishedFiguresView(APIView):
    throttle_scope = "published_figure"

    def get_permissions(self) -> list[BasePermission]:
        return [IsAnalystOrAdmin() if self.request.method == "POST" else HasAnyRole()]

    def get_throttles(self) -> list[BaseThrottle]:
        throttles = list(super().get_throttles())
        if self.request.method == "POST":
            throttles.append(ScopedRateThrottle())
        return throttles

    def get(self, request: Request) -> Response:
        qs = visible_facts(request.user).filter(report__isnull=False, status="active")
        if publisher := request.query_params.get("publisher", "").strip():
            qs = qs.filter(report__publisher__icontains=publisher[:200])
        if q := request.query_params.get("q", "").strip():
            q = q[:200]
            qs = qs.filter(Q(label__icontains=q) | Q(report__title__icontains=q))
        paginator = FigurePagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([fact_payload(f) for f in page or []])

    @extend_schema(request=PublishedFigureSerializer)
    def post(self, request: Request) -> Response:
        body = PublishedFigureSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        rep, fig = body.validated_data["report"], body.validated_data["figure"]
        source = DataSource.objects.filter(slug=REPORT_SOURCE).first()
        if source is None:
            raise DependencyUnavailable("The published-research source is not configured.")
        with transaction.atomic():
            report, _ = PublishedReport.objects.get_or_create(
                url=rep["url"],
                defaults={
                    "publisher": rep["publisher"],
                    "title": rep["title"],
                    "publication_date": rep.get("publication_date"),
                    "method_disclosed": rep["method_disclosed"],
                    "method_notes": rep.get("method_notes", ""),
                    "created_by": request.user,  # type: ignore[misc]
                },
            )
            label, start, end = fig["period"]
            fact, created = create_fact(
                NewFact(
                    label=fig["label"],
                    value=fig["value"],
                    unit=fig["unit"],
                    currency=fig["currency"],
                    period_label=label[:20],
                    period_start=start,
                    period_end=end,
                    geography=fig["geography"],
                    source=source,
                    series_id="url:" + hashlib.sha256(report.url.encode()).hexdigest()[:32],
                    report=report,
                    extraction_method=ExtractionMethod.QUOTED_TEXT,
                    quote=re.sub(r"\s+", " ", fig["quote"]).strip(),
                    page_ref=fig.get("page_ref") or None,
                    source_url=report.url,
                    tier="C" if report.method_disclosed else "D",
                    release_date=report.publication_date,
                    retrieved_at=timezone.now(),
                    created_by=request.user,
                )
            )
            if created:
                record_event(
                    "published_figure.added",
                    "fact",
                    str(fact.pk),
                    request=request,
                    data={"report_id": str(report.pk), "tier": fact.tier},
                )
        code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(fact_payload(fact), status=code)
