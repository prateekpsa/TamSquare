"""GET /api/v1/audit-events — admin only (api_contracts.md §9)."""

from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from rest_framework import generics, serializers

from apps.audit.models import AuditEvent
from core.pagination import EnvelopeCursorPagination
from core.permissions import IsAdminRole


class AuditEventSerializer(serializers.ModelSerializer):
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = AuditEvent
        fields = (
            "id",
            "occurred_at",
            "actor_id",
            "action",
            "object_type",
            "object_id",
            "request_id",
            "data",
        )
        read_only_fields = fields


class AuditPagination(EnvelopeCursorPagination):
    ordering = "-occurred_at"


class AuditEventListView(generics.ListAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = AuditEventSerializer
    pagination_class = AuditPagination

    def get_queryset(self) -> QuerySet[AuditEvent]:
        qs = AuditEvent.objects.all()
        params: Any = self.request.query_params
        for field in ("object_type", "object_id", "action"):
            value = params.get(field)
            if value:
                qs = qs.filter(**{field: value[:64]})
        return qs
