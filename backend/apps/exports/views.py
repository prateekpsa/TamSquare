"""Exports API (api_contracts.md §7): create, status, and the signed download."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.db import transaction
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import BaseThrottle, ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.services import record_event
from apps.estimates.services import visible_estimates
from apps.exports.models import ExportFile, ExportFormat, ExportStatus
from apps.exports.tasks import EXTENSIONS, build_export
from core.exceptions import InvalidState
from core.permissions import CanViewEstimate, can_view_estimate
from core.storage import get_storage, sign_download, unsign_download

IDEMPOTENCY_TTL = 24 * 3600
CONTENT_TYPES: dict[str, str] = {
    ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ExportFormat.PDF: "application/pdf",
    ExportFormat.PROV_JSON: "application/json",
}


def _retention() -> timedelta:
    return timedelta(days=getattr(settings, "EXPORT_RETENTION_DAYS", 7))


def _ts(value: Any) -> str:
    return str(value.isoformat().replace("+00:00", "Z"))


class ExportCreateSerializer(serializers.Serializer):
    format = serializers.ChoiceField(choices=ExportFormat.choices)
    revision = serializers.IntegerField(required=False, min_value=1)


def export_payload(export: ExportFile) -> dict[str, Any]:
    state = export.status
    if state == ExportStatus.READY and export.expires_at <= timezone.now():
        state = ExportStatus.EXPIRED
    body: dict[str, Any] = {
        "id": str(export.pk),
        "estimate_id": str(export.estimate_id),
        "revision": export.revision,
        "status": state,
        "format": export.format,
        "byte_size": export.byte_size,
        "download_url": None,
        "expires_at": _ts(export.expires_at),
        "created_at": _ts(export.created_at),
    }
    if state == ExportStatus.READY and export.storage_key:
        token = sign_download(export.storage_key)
        body["download_url"] = reverse("exports:export-download", args=[token])
    return body


class EstimateExportCreateView(APIView):
    """POST /estimates/{id}/exports — any role that can view the estimate."""

    permission_classes = [CanViewEstimate]
    throttle_scope = "export"

    def get_throttles(self) -> list[BaseThrottle]:
        return [*super().get_throttles(), ScopedRateThrottle()]

    @extend_schema(request=ExportCreateSerializer)
    def post(self, request: Request, estimate_id: uuid.UUID) -> Response:
        estimate = visible_estimates(request.user).filter(pk=estimate_id).first()
        if estimate is None:
            raise NotFound()
        self.check_object_permissions(request, estimate)
        cache_key = None
        if key := request.headers.get("Idempotency-Key"):
            try:
                key = str(uuid.UUID(key))
            except ValueError:
                raise ValidationError({"Idempotency-Key": ["Must be a UUID."]}) from None
            cache_key = f"idempotency:export_create:{request.user.pk}:{estimate.pk}:{key}"
            if (previous := cache.get(cache_key)) is not None:
                return Response(previous, status=status.HTTP_202_ACCEPTED)
        body = ExportCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        fmt = body.validated_data["format"]
        revision = body.validated_data.get("revision") or estimate.current_revision
        if estimate.current_revision < 1:
            raise InvalidState("The estimate has no results to export yet.")
        if revision > estimate.current_revision:
            raise ValidationError({"revision": ["No such revision."]})
        if fmt == ExportFormat.PDF:
            from apps.exports.builders.pdf import require_pdf

            require_pdf()
        export = ExportFile.objects.create(
            estimate=estimate,
            revision=revision,
            format=fmt,
            status=ExportStatus.QUEUED,
            requested_by=request.user,  # type: ignore[misc]
            expires_at=timezone.now() + _retention(),
        )
        record_event(
            "export.created",
            "export_file",
            str(export.pk),
            request=request,
            data={"estimate_id": str(estimate.pk), "format": fmt, "revision": revision},
        )
        export_id = str(export.pk)
        transaction.on_commit(lambda: build_export.delay(export_id))
        payload = {"id": export_id, "status": export.status}
        if cache_key:
            cache.set(cache_key, payload, IDEMPOTENCY_TTL)
        response = Response(payload, status=status.HTTP_202_ACCEPTED)
        response["Location"] = f"/api/v1/exports/{export_id}"
        return response


class ExportDetailView(APIView):
    """GET /exports/{id} — visible while the caller can still view the estimate."""

    permission_classes = [CanViewEstimate]

    def get(self, request: Request, export_id: uuid.UUID) -> Response:
        export = ExportFile.objects.select_related("estimate").filter(pk=export_id).first()
        if export is None or not can_view_estimate(request.user, export.estimate):
            raise NotFound()
        response = Response(export_payload(export))
        response["Cache-Control"] = "no-store"
        return response


class ExportDownloadView(APIView):
    """Serves a ready export for a signed 5-minute token (the token is the credential)."""

    authentication_classes: list[type] = []
    permission_classes = [AllowAny]

    @extend_schema(exclude=True)
    def get(self, request: Request, token: str) -> HttpResponse:
        try:
            key = unsign_download(token)
        except signing.BadSignature:  # includes SignatureExpired
            raise NotFound() from None
        export = ExportFile.objects.filter(
            storage_key=key, status=ExportStatus.READY, expires_at__gt=timezone.now()
        ).first()
        if export is None:
            raise NotFound()
        data = get_storage().get(key)
        record_event(
            "export.downloaded",
            "export_file",
            str(export.pk),
            request=request,
            data={"estimate_id": str(export.estimate_id), "format": export.format},
        )
        response = HttpResponse(data, content_type=CONTENT_TYPES[export.format])
        name = f"tamsquare-{export.estimate_id}-r{export.revision}.{EXTENSIONS[export.format]}"
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        response["Cache-Control"] = "no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
