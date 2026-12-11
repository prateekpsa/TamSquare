"""/api/v1/users: admin-managed accounts (no self-registration; ADR AD-13, security.md §4.1).

An admin creates a user with an initial password, changes their role, renames them and
deactivates or reactivates them. Two guards stop lock-outs: an admin cannot deactivate or
demote their own account, and the last active admin cannot be deactivated or demoted.
Deactivating revokes every refresh token, so the person is signed out at once.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q, QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers, status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.auth.reuse import revoke_user_sessions
from apps.accounts.models import User
from apps.audit.services import record_event
from core.exceptions import Duplicate, InvalidState
from core.pagination import EnvelopeCursorPagination
from core.permissions import IsAdminRole
from core.roles import ADMIN, ROLES


def _role_of(user: User) -> str:
    """Highest role, from prefetched groups (no query per row on the list)."""
    names = {g.name for g in user.groups.all()}
    if user.is_superuser:
        names.add(ADMIN)
    for role in reversed(ROLES):
        if role in names:
            return role
    return ROLES[0]


class UserAdminSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "email", "display_name", "role", "is_active", "last_login", "created_at")
        read_only_fields = fields

    def get_role(self, obj: User) -> str:
        return _role_of(obj)


class UserCreateSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    display_name = serializers.CharField(max_length=200)
    role = serializers.ChoiceField(choices=ROLES)
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)

    def validate_email(self, value: str) -> str:
        email = User.objects.normalize_email(value).strip()
        if User.objects.filter(email__iexact=email).exists():
            raise Duplicate("A user with this email already exists.")
        return email

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        candidate = User(email=attrs["email"], display_name=attrs["display_name"])
        try:
            validate_password(attrs["password"], candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class UserUpdateSerializer(serializers.Serializer):
    display_name = serializers.CharField(max_length=200, required=False)
    role = serializers.ChoiceField(choices=ROLES, required=False)
    is_active = serializers.BooleanField(required=False)


class UserListQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=200)
    role = serializers.ChoiceField(choices=ROLES, required=False)
    # ChoiceField, not BooleanField: DRF reads a missing HTML-form boolean as False.
    active = serializers.ChoiceField(choices=("true", "false"), required=False)


class UserPagination(EnvelopeCursorPagination):
    ordering = "email"


def _with_roles() -> QuerySet[User]:
    return User.objects.prefetch_related("groups")


class UserListCreateView(generics.GenericAPIView):
    permission_classes = [IsAdminRole]
    pagination_class = UserPagination
    serializer_class = UserAdminSerializer

    def get_queryset(self) -> QuerySet[User]:
        params = UserListQuerySerializer(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        data = params.validated_data
        qs = _with_roles()
        if data.get("q"):
            qs = qs.filter(Q(email__icontains=data["q"]) | Q(display_name__icontains=data["q"]))
        if "role" in data:
            role_q = Q(groups__name=data["role"])
            if data["role"] == ADMIN:
                role_q |= Q(is_superuser=True)
            qs = qs.filter(role_q).distinct()
        if "active" in data:
            qs = qs.filter(is_active=data["active"] == "true")
        return qs

    @extend_schema(
        parameters=[
            OpenApiParameter("q", str),
            OpenApiParameter("role", str),
            OpenApiParameter("active", bool),
            OpenApiParameter("cursor", str),
            OpenApiParameter("page_size", int),
        ],
        responses={200: UserAdminSerializer(many=True)},
    )
    def get(self, request: Request) -> Response:
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(UserAdminSerializer(page or [], many=True).data)

    @extend_schema(request=UserCreateSerializer, responses={201: UserAdminSerializer})
    def post(self, request: Request) -> Response:
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            user = User.objects.create_user(
                data["email"],
                data["password"],
                display_name=data["display_name"].strip(),
                role=data["role"],
                is_staff=data["role"] == ADMIN,
            )
            record_event(
                "user.created",
                "user",
                str(user.pk),
                request=request,
                data={"role": data["role"], "via": "admin_page"},
            )
        return Response(
            UserAdminSerializer(_with_roles().get(pk=user.pk)).data, status=status.HTTP_201_CREATED
        )


def _other_active_admins(excluding: User) -> int:
    return (
        User.objects.filter(is_active=True)
        .filter(Q(groups__name=ADMIN) | Q(is_superuser=True))
        .exclude(pk=excluding.pk)
        .distinct()
        .count()
    )


class UserDetailView(generics.GenericAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = UserAdminSerializer
    queryset = User.objects.all()

    @extend_schema(request=UserUpdateSerializer, responses={200: UserAdminSerializer})
    def patch(self, request: Request, pk: str) -> Response:
        serializer = UserUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        changes = serializer.validated_data
        with transaction.atomic():
            # Lock the admin rows too, so two admins demoting each other cannot both pass the
            # last-admin check.
            list(
                User.objects.select_for_update(of=("self",))
                .filter(Q(groups__name=ADMIN) | Q(is_superuser=True) | Q(pk=pk))
                .values_list("pk", flat=True)
            )
            user = self.get_object()
            self._apply(request, user, changes)
        return Response(UserAdminSerializer(_with_roles().get(pk=user.pk)).data)

    def _apply(self, request: Request, user: User, changes: dict[str, Any]) -> None:
        was_admin = _role_of(user) == ADMIN
        new_role = changes.get("role", _role_of(user))
        new_active = changes.get("is_active", user.is_active)
        loses_admin = was_admin and new_role != ADMIN
        deactivates = user.is_active and not new_active

        if user.pk == request.user.pk and (loses_admin or deactivates):
            raise InvalidState("You cannot deactivate or demote your own account.")
        if user.is_superuser and new_role != ADMIN:
            raise InvalidState("This account is a superuser and always keeps the admin role.")
        if (loses_admin or (deactivates and was_admin)) and not _other_active_admins(user):
            raise InvalidState("There must be at least one active admin.")

        events: list[tuple[str, dict[str, Any]]] = []
        if "display_name" in changes and changes["display_name"].strip() != user.display_name:
            user.display_name = changes["display_name"].strip()
            events.append(("user.updated", {"fields": ["display_name"]}))
        if new_role != _role_of(user):
            events.append(("user.role_changed", {"from": _role_of(user), "to": new_role}))
            user.groups.set([Group.objects.get_or_create(name=new_role)[0]])
            user.is_staff = new_role == ADMIN
        if new_active != user.is_active:
            user.is_active = new_active
            events.append(("user.activated" if new_active else "user.deactivated", {}))
        user.save()
        if deactivates:
            revoke_user_sessions(str(user.pk))
        for action, data in events:
            record_event(action, "user", str(user.pk), request=request, data=data)
