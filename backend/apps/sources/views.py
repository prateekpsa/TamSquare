"""/api/v1/sources and the signed snapshot download (api_contracts.md §5.1, §5.3)."""

from __future__ import annotations

import hashlib

from django.core import signing
from django.db import transaction
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record_event
from apps.sources.models import DataSource, RawSnapshot
from apps.sources.serializers import DataSourceSerializer, DataSourceUpdateSerializer
from core.exceptions import ApiError
from core.logging import get_logger
from core.permissions import HasAnyRole, IsAdminRole
from core.storage import get_storage, unsign_download

log = get_logger(__name__)


class SourceListView(APIView):
    permission_classes = [HasAnyRole]

    @extend_schema(responses={200: DataSourceSerializer(many=True)})
    def get(self, request: Request) -> Response:
        sources = DataSource.objects.order_by("slug")
        return Response({"results": DataSourceSerializer(sources, many=True).data})


class SourceDetailView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=DataSourceUpdateSerializer, responses={200: DataSourceSerializer})
    def patch(self, request: Request, slug: str) -> Response:
        serializer = DataSourceUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            source = DataSource.objects.select_for_update().filter(slug=slug).first()
            if source is None:
                raise NotFound()
            old = source.enabled
            source.enabled = serializer.validated_data["enabled"]
            source.save(update_fields=["enabled", "updated_at"])
            record_event(
                "source.enabled" if source.enabled else "source.disabled",
                "data_source",
                source.slug,
                request=request,
                data={"enabled": {"old": old, "new": source.enabled}},
            )
        return Response(DataSourceSerializer(source).data)


class SnapshotIntegrityError(ApiError):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_code = "internal_error"
    default_detail = "The stored response failed its integrity check."


class SnapshotDownloadView(APIView):
    """Serves a raw snapshot for a signed, 5-minute token issued by /facts/{id}/snapshot.

    The token is the credential (like a pre-signed blob URL); the hash is re-verified on
    every download (security.md §10).
    """

    authentication_classes: list[type] = []
    permission_classes = [AllowAny]

    @extend_schema(exclude=True)
    def get(self, request: Request, token: str) -> HttpResponse:
        try:
            key = unsign_download(token)
        except signing.BadSignature:  # includes SignatureExpired
            raise NotFound() from None
        snapshot = RawSnapshot.objects.filter(storage_key=key).first()
        if snapshot is None:
            raise NotFound()
        data = get_storage().get(key)
        if hashlib.sha256(data).hexdigest() != snapshot.content_sha256:
            log.error("snapshot_hash_mismatch", snapshot_id=str(snapshot.id))
            raise SnapshotIntegrityError()
        response = HttpResponse(
            data, content_type=snapshot.content_type or "application/octet-stream"
        )
        response["Content-Disposition"] = f'attachment; filename="snapshot-{snapshot.id}"'
        response["Cache-Control"] = "no-store"
        # Stored pages can be HTML: never let a browser sniff and render them.
        response["X-Content-Type-Options"] = "nosniff"
        return response
