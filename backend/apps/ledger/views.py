"""GET /api/v1/facts/{id} and /facts/{id}/snapshot (api_contracts.md §5.1).

Published-figure endpoints arrive in Phase 2 with the safe fetcher they depend on.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Q, QuerySet
from django.http import HttpResponseRedirect
from django.urls import reverse
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record_event
from apps.ledger.models import ExtractionMethod, Fact
from apps.ledger.serializers import fact_payload
from core.permissions import HasAnyRole, IsAnalystOrAdmin, is_admin
from core.storage import sign_download


def visible_facts(user: Any) -> QuerySet[Fact]:
    """Facts from public sources, plus manual entries the caller can see through an estimate.

    A hidden fact returns 404, not 403 (security.md §3).
    """
    qs = Fact.objects.select_related(
        "source", "dataset", "snapshot", "report", "industry_code__system"
    )
    if is_admin(user):
        return qs
    visible_estimates = Q(confidentiality__in=["public", "internal"]) | Q(created_by=user)
    from apps.estimates.models import Estimate  # local import: ledger must not import estimates

    estimate_ids = Estimate.objects.filter(visible_estimates).values("id")
    return qs.filter(
        ~Q(extraction_method=ExtractionMethod.MANUAL_ENTRY)
        | Q(created_by=user)
        | Q(supported_assumptions__estimate_id__in=estimate_ids)
        | Q(calc_inputs__node__estimate_id__in=estimate_ids)
    ).distinct()


def _get_fact(request: Request, fact_id: str) -> Fact:
    fact = visible_facts(request.user).filter(pk=fact_id).first()
    if fact is None:
        raise NotFound()
    return fact


class FactDetailView(APIView):
    permission_classes = [HasAnyRole]

    def get(self, request: Request, fact_id: str) -> Response:
        return Response(fact_payload(_get_fact(request, fact_id)))


class FactSnapshotView(APIView):
    """302 to a 5-minute signed download link for the raw response."""

    permission_classes = [IsAnalystOrAdmin]

    def get(self, request: Request, fact_id: str) -> HttpResponseRedirect:
        fact = _get_fact(request, fact_id)
        if fact.snapshot is None:
            raise NotFound()
        token = sign_download(fact.snapshot.storage_key)
        record_event("snapshot.downloaded", "raw_snapshot", str(fact.snapshot.id), request=request)
        return HttpResponseRedirect(reverse("sources:snapshot-download", args=[token]))
