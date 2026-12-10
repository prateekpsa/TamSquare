from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import User
from core.roles import permissions_for, roles_of


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)


class MeSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "email", "display_name", "roles", "permissions")
        read_only_fields = fields

    def get_roles(self, obj: User) -> list[str]:
        return roles_of(obj)

    def get_permissions(self, obj: User) -> list[str]:
        return permissions_for(obj)
