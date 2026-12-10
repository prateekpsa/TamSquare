from __future__ import annotations

from rest_framework import serializers

from apps.sources.models import DataSource


class DataSourceSerializer(serializers.ModelSerializer):
    health = serializers.CharField(source="last_health_status", allow_null=True, read_only=True)

    class Meta:
        model = DataSource
        fields = (
            "slug",
            "name",
            "publisher",
            "default_tier",
            "enabled",
            "health",
            "last_health_check_at",
            "licence_name",
            "licence_url",
            "attribution_text",
        )
        read_only_fields = fields


class DataSourceUpdateSerializer(serializers.Serializer):
    """Admins may only switch a source on or off; keys are never readable or writable."""

    enabled = serializers.BooleanField()
